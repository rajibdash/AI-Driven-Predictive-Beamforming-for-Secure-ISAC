#!/usr/bin/env python3
# Author: Rajib Dash
"""Training of a network (docs/specs/predictor.md, Training).

Each run writes its model, settings, and Git commit to a new folder, and one row to the run
log, also if it fails or is stopped (AGENTS.md, Run log).
"""
import argparse
import json
import os
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import yaml

from .. import config, seeds
from ..evaluation import quality
from ..predictors.network import Adam, Network
from ..predictors.trained import NETWORKS, save_weights
from ..records import checksum, save_run
from ..studies.forecast_study import check_no_test_data
from .trajectory_set import TrajectorySet

VALIDATION_SEED = 0  # the same validation samples in every epoch and run


@dataclass
class Result:
    """A trained network, and how it got there."""

    network: Network | None
    scale: float = 1.0
    losses: list = field(default_factory=list)   # training and validation loss of each epoch
    best_epoch: int = 0
    error_std: float = float("nan")              # ML12, before the calibration


def validation_loss(network: Network, batches):
    """Mean loss over all samples."""
    total, number = 0.0, 0
    for s in batches:
        mean, log_variance = network.forward(s.history, s.horizon_s)
        value, _, _ = network.loss(mean, log_variance, s.target_dbm, s.best_beam)
        total, number = total + float(value.sum()), number + len(value)
    return total / number


def calibrate(network: Network, batches, statistics: config.Statistics):
    """One factor for all deviations, so that the normalized error has a deviation of 1."""
    mean, std, truth = [], [], []
    for s in batches:
        m, log_variance = network.forward(s.history, s.horizon_s)
        mean.append(m)
        std.append(network.std(log_variance))
        truth.append(s.target_dbm)
    return quality.normalized_error_std(np.concatenate(mean), np.concatenate(std),
                                        np.concatenate(truth), statistics)


def save_checkpoint(path, network: Network, adam: Adam, best, rng, result: Result):
    """Replace the checkpoint in one step, so a power cut leaves the old or the new one."""
    arrays = {f"{kind}/{name}": value
              for kind, group in (("now", network.parameters), ("first", adam.first),
                                  ("second", adam.second), ("best", best))
              for name, value in group.items()}
    state = {"step": adam.step, "losses": result.losses, "best_epoch": result.best_epoch,
             "random": rng.bit_generator.state}
    part = Path(path).with_suffix(".part")
    with part.open("wb") as file:
        np.savez(file, state=np.array(json.dumps(state)), **arrays)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)


def load_checkpoint(path, network: Network, adam: Adam, rng, result: Result):
    """Continue after the last complete epoch. Returns the parameters of the best epoch."""
    with np.load(path, allow_pickle=False) as data:
        groups = {kind: {name: data[f"{kind}/{name}"] for name in network.parameters}
                  for kind in ("now", "first", "second", "best")}
        state = json.loads(str(data["state"]))
    for kind, own in (("now", network.parameters), ("first", adam.first),
                      ("second", adam.second)):
        type(network)(network.settings, groups[kind])  # refuses a wrong shape or value
        for name, value in groups[kind].items():
            own[name][...] = value
    adam.step, result.best_epoch = state["step"], state["best_epoch"]
    result.losses[:] = [tuple(pair) for pair in state["losses"]]
    rng.bit_generator.state = state["random"]
    return groups["best"]


def train(training: TrajectorySet, validation: TrajectorySet, settings: config.Predictor,
          statistics: config.Statistics, seed: int, report=lambda text: None, result=None,
          checkpoint=None):
    """Train until the validation loss no longer falls. The best epoch is kept.

    With a checkpoint, each epoch is stored, and an existing one is continued. The result is
    then the same as without the interruption.
    """
    t = settings.training
    network = NETWORKS[settings.method].create(settings, seeds.generator(seed, "training/start"))
    result = result or Result(network)
    adam = Adam(network.parameters, t.learning_rate)
    rng = seeds.generator(seed, "training/samples")
    best = None
    if checkpoint and Path(checkpoint).exists():
        best = load_checkpoint(checkpoint, network, adam, rng, result)
        report(f"continues after epoch {len(result.losses)}")

    def check_batches():
        return validation.batches(settings, seeds.generator(VALIDATION_SEED, "validation"),
                                  t.decisions_per_trajectory, t.batch_size)

    lowest = result.losses[result.best_epoch - 1][1] if best else np.inf
    for epoch in range(len(result.losses) + 1, t.max_epochs + 1):
        if best and epoch - 1 - result.best_epoch >= t.patience:
            break
        begin, total, number = time.monotonic(), 0.0, 0
        for s in training.batches(settings, rng, t.decisions_per_trajectory, t.batch_size):
            value, gradients = network.gradients(s.history, s.horizon_s, s.target_dbm,
                                                 s.best_beam)
            if not np.isfinite(value):
                raise FloatingPointError(f"the loss is not a number in epoch {epoch}")
            adam.update(gradients)
            total, number = total + value * len(s.best_beam), number + len(s.best_beam)
        loss = validation_loss(network, check_batches())
        result.losses.append((total / number, loss))
        report(f"epoch {epoch}: training {total / number:.4f}, validation {loss:.4f}, "
               f"{time.monotonic() - begin:.0f} s")
        if loss < lowest:
            lowest, result.best_epoch = loss, epoch
            best = {k: v.copy() for k, v in network.parameters.items()}
        if best is None:
            raise FloatingPointError("the validation loss is not a number")
        if checkpoint:
            save_checkpoint(checkpoint, network, adam, best, rng, result)
    result.network = type(network)(settings, best)
    result.error_std = result.scale = calibrate(result.network, check_batches(), statistics)
    return result


@dataclass(frozen=True)
class Run:
    """Everything that decides the result of a run, apart from the code."""

    seed: int
    settings: config.Predictor
    data: dict  # SHA-256 of each data file

    @property
    def weights_file(self):
        """Name of the file of weights. A finished run has one."""
        return f"{self.settings.method}.npz"


def check_same_run(folder: Path, run: Run, commit: str):
    """Refuse to continue a finished run, or one with other code, settings, or data."""
    if (folder / run.weights_file).exists():
        raise FileExistsError(f"{folder} is finished")
    old = yaml.safe_load((folder / "run.yaml").read_text("utf-8"))
    new = json.loads(json.dumps(asdict(run)))  # lists in place of tuples
    if old["git_commit"] != commit or old["configuration"] != new:
        raise ValueError(f"{folder} was started with other code, settings, or data")


def save_result(folder: Path, weights: Path, result: Result):
    """Losses of all epochs, and the checksum that links them to the weights."""
    data = {"weights_sha256": checksum(weights), "best_epoch": result.best_epoch,
            "calibration": float(result.scale),
            "error_std_before_calibration": float(result.error_std),
            "training_loss": [float(a) for a, _ in result.losses],
            "validation_loss": [float(b) for _, b in result.losses]}
    with (folder / "result.yaml").open("x", encoding="utf-8") as file:
        yaml.safe_dump(data, file, sort_keys=False)


def log_row(path, run, commit, reason, change, seed, result, outcome):
    """Add one row to the run log. Regret follows from secure_isac.forecast_study."""
    path = Path(path)
    if not path.exists():
        path.write_text("| Run | Date | Commit | Reason | Change | Seed | Epochs (best) "
                        "| Validation loss | Calibration | Outcome |\n"
                        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |\n",
                        "utf-8")
    loss = f"{result.losses[result.best_epoch - 1][1]:.4f}" if result.best_epoch else "None"
    cells = [run, time.strftime("%Y-%m-%d"), commit[:10], reason, change, seed,
             f"{len(result.losses)} ({result.best_epoch})", loss, f"{result.scale:.3f}", outcome]
    with path.open("a", encoding="utf-8") as file:
        file.write("| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |\n")


def main(arguments=None):
    """Train one seed: python -m secure_isac.training.train_network RUN --seed 0 --reason "..." """
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("run", help="name of the new folder in the results")
    parser.add_argument("--method", choices=NETWORKS, default="gru")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--reason", required=True, help="what is expected, in one sentence")
    parser.add_argument("--change", default="None", help="setting that differs from the last run")
    parser.add_argument("--resume", action="store_true", help="continue a stopped run")
    parser.add_argument("--configs", type=Path, default=Path("configs"))
    parser.add_argument("--data", type=Path, default=Path("data/generated"))
    parser.add_argument("--results", type=Path, default=Path("results"))
    options = parser.parse_args(arguments)
    settings = config.load_predictor(options.configs / "predictor" / f"{options.method}.yaml")
    experiment = config.load_experiment(options.configs / "experiment" / "h1_prediction.yaml")
    sets = config.load_datasets(options.configs / "dataset" / "road.yaml")
    if options.seed not in settings.training.seeds:
        parser.error(f"--seed must be one of {settings.training.seeds}")
    files = {name: options.data / f"{name}.npz" for name in ("training", "validation")}
    run = Run(options.seed, settings, {name: checksum(path) for name, path in files.items()})
    training, validation = (TrajectorySet.load(path) for path in files.values())
    for data in (training, validation):
        check_no_test_data(data, sets)
    if np.intersect1d(training.trajectory_id, validation.trajectory_id).size:
        raise ValueError("training and validation share a trajectory")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True,
                            text=True).stdout.strip()
    folder = options.results / options.run
    if options.resume:
        check_same_run(folder, run, commit)
    else:
        folder.mkdir(parents=True)  # an existing run is never replaced
        save_run(folder / "run.yaml", run, commit)
    result, outcome = Result(None), "failed"
    try:
        train(training, validation, settings, experiment.statistics, options.seed,
              lambda text: print(text, flush=True), result, folder / "checkpoint.npz")
        assert result.network is not None  # set by train
        weights = folder / run.weights_file
        save_weights(weights, result.network, result.scale, options.seed)
        save_result(folder, weights, result)
        outcome = "finished"
    except KeyboardInterrupt:
        outcome = "stopped"
        raise
    finally:
        log_row(options.results / "training_log.md", options.run, commit, options.reason,
                options.change, options.seed, result, outcome)


if __name__ == "__main__":
    main()

# Author: Rajib Dash
"""Calibrates the stated beam probability of a model, and compares two error models (ML13).

The specified policy draws the errors of the 64 beams independently. In truth they are
correlated: shadowing moves all beams together, and neighbours share their reflections. The
alternative draws them from a low-rank covariance (docs/design-review.md, P3):

    error = deviation * (L f + sqrt(1 - |L|^2) e)

f holds a few values that all beams share, e one value per beam, and L is fitted on training
data. Both error models are compared with and without the calibration. The calibration is fitted
on one half of the trajectories and judged on the other half, in both directions.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import yaml

from . import config, seeds
from .evaluation import quality
from .forecast_study import check_no_test_data
from .policies.conventional import SHORTLIST
from .policies.probability import Calibration, Logistic, log_odds
from .predictors import METHODS, create
from .records import checksum
from .simulation import with_period
from .training_data import INTERVAL_MS, TrajectorySet

CHUNK = 256  # decisions at once, which limits the memory


@dataclass(frozen=True, eq=False)
class Forecasts:
    """Forecasts of one model at many decisions, and the truth."""

    model_id: str
    trajectory_id: np.ndarray
    mean: np.ndarray
    std: np.ndarray
    truth: np.ndarray

    @classmethod
    def join(cls, parts):
        """Forecasts of several periods together: the factors are fitted once per model."""
        parts = list(parts)
        return cls(parts[0].model_id, *(np.concatenate([getattr(p, n) for p in parts])
                                        for n in ("trajectory_id", "mean", "std", "truth")))


def forecasts(data: TrajectorySet, settings: config.Predictor, radio: config.Radio, every=1,
              weights=None):
    """Forecasts for all decisions of a data set at one period, or for every n-th one."""
    predictor, period = create(settings, radio, weights), radio.measurement.period_ms
    owner, target, k = data.decisions(radio)[:, ::every]
    horizon = (k * INTERVAL_MS + settings.next_ms) / 1000
    mean, std = [], []
    for first in range(0, len(owner), CHUNK):
        part = slice(first, first + CHUNK)
        rsrp, mask, _ = data.reports(settings, period, owner[part], (target - k)[part])
        m, s = predictor.predict(rsrp, mask, horizon[part])
        mean.append(m)
        std.append(s)
    return Forecasts(predictor.model_id, data.trajectory_id[owner], np.concatenate(mean),
                     np.concatenate(std),
                     data.truth_dbm[data.start[owner] + target].astype(float))


def low_rank(f: Forecasts, rank: int, steps=50):
    """Factors L (64 x rank) of the correlation between the errors of the beams.

    Principal factors: the part of each beam that no other beam shares is estimated, removed
    from the diagonal, and estimated again.
    """
    error = (f.truth - f.mean) / f.std
    correlation = np.corrcoef(error, rowvar=False)
    shared = np.full(len(correlation), 0.5)
    for _ in range(steps):
        reduced = correlation.copy()
        np.fill_diagonal(reduced, shared)
        value, vector = np.linalg.eigh(reduced)
        factors = vector[:, -rank:] * np.sqrt(np.maximum(value[-rank:], 0))
        shared = np.minimum((factors**2).sum(axis=1), 0.995)  # a beam always has its own error
    size = np.sqrt((factors**2).sum(axis=1))
    return factors * np.minimum(1, np.sqrt(0.995) / size)[:, None]


def stated(f: Forecasts, samples: int, factors=None):
    """Share of samples for Top-1 and Top-4, and if they were right: two arrays, 2 x decisions.

    Without factors, this is the rule of docs/specs/policy.md.
    """
    rng = seeds.generator(0, "probability_study")
    share, right = np.empty((2, len(f.mean))), np.empty((2, len(f.mean)), bool)
    for first in range(0, len(f.mean), CHUNK):
        part = slice(first, first + CHUNK)
        mean, std, truth = f.mean[part], f.std[part], f.truth[part]
        error = rng.standard_normal((samples, *mean.shape), np.float32)
        if factors is not None:
            own = np.sqrt(1 - (factors**2).sum(axis=1)).astype(np.float32)
            common = rng.standard_normal((samples, len(mean), factors.shape[1]), np.float32)
            error = error * own + common @ factors.T.astype(np.float32)
        best = (mean.astype(np.float32) + std.astype(np.float32) * error).argmax(axis=2)
        shortlist = np.argsort(-mean, axis=1, kind="stable")[:, :SHORTLIST]
        true = truth.argmax(axis=1)
        for i, number in enumerate((1, SHORTLIST)):
            share[i, part] = (best[..., None] == shortlist[:, :number]).any(axis=2).mean(axis=0)
            right[i, part] = (true[:, None] == shortlist[:, :number]).any(axis=1)
    return share, right


def fit_logistic(share, right, samples: int):
    """Slope and offset with the highest likelihood, by Newton's method."""
    right = np.asarray(right, dtype=float)
    if right.min() == right.max():
        raise ValueError("the calibration needs right and wrong decisions")
    x = np.stack([log_odds(share, samples), np.ones(len(right))])

    def loss(w):
        z = w @ x
        return float((np.logaddexp(0, z) - right * z).sum())
    w = np.array([1.0, 0.0])
    for _ in range(100):
        p = 1 / (1 + np.exp(-(w @ x)))
        gradient = x @ (p - right)
        # A small number on the diagonal covers the case that all shares are equal
        step = np.linalg.solve((x * (p * (1 - p))) @ x.T + 1e-9 * np.eye(2), gradient)
        size = 1.0
        while loss(w - size * step) > loss(w) and size > 1e-6:
            size /= 2
        w = w - size * step
        if np.abs(size * step).max() < 1e-10:
            break
    # A falling curve would mean that the stated probability tells nothing
    return Logistic(float(w[0]), float(w[1])) if w[0] >= 0 else Logistic(
        0.0, float(np.log(right.mean() / (1 - right.mean()))))


def judged(share, right, owner, samples: int):
    """Calibrated probabilities. Each half of the trajectories uses the fit of the other half."""
    first = np.isin(owner, np.unique(owner)[::2])
    result = np.empty(len(share))
    for half in (first, ~first):
        result[half] = fit_logistic(share[~half], right[~half], samples)(share[half], samples)
    return result


def log_loss(stated_probability, right):
    """Mean negative log-likelihood. Lower is better, and a false certainty is punished."""
    p = np.clip(stated_probability, 1e-6, 1 - 1e-6)
    return float(-np.where(right, np.log(p), np.log(1 - p)).mean())


def compare(training: Forecasts, validation: Forecasts, samples: int,
            statistics: config.Statistics, ranks=(1, 3, 8)):
    """Table of all error models, and the calibration of the specified one."""
    rows = ["| Errors of the beams | Probability | Right | Stated | ML13 | After calibration "
            "| Log loss | After calibration |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    calibration = None
    for rank in (None, *ranks):
        factors = None if rank is None else low_rank(training, rank)
        share, right = stated(validation, samples, factors)
        name = "Independent" if rank is None else f"{rank} shared"
        for i, label in enumerate(("Top-1", "Top-4")):
            own = judged(share[i], right[i], validation.trajectory_id, samples)
            raw = Logistic()(share[i], samples)
            rows.append(
                f"| {name} | {label} | {right[i].mean():.1%} | {share[i].mean():.1%} "
                f"| {quality.probability_error(raw, right[i], statistics):.3f} "
                f"| {quality.probability_error(own, right[i], statistics):.3f} "
                f"| {log_loss(raw, right[i]):.3f} | {log_loss(own, right[i]):.3f} |")
        if rank is None:
            calibration = Calibration(*(fit_logistic(s, r, samples)
                                        for s, r in zip(share, right, strict=True)))
    assert calibration is not None
    return "\n".join(rows), calibration


def save_calibration(path, model_id: str, calibration: Calibration):
    """Write the factors of a model to a new file."""
    with Path(path).open("x", encoding="utf-8") as file:
        yaml.safe_dump({"model_id": model_id, **asdict(calibration)}, file, sort_keys=False)


def load_calibration(path, model_id: str):
    """Read the factors. Those of another model are refused."""
    values = yaml.safe_load(Path(path).read_text("utf-8"))
    if values["model_id"] != model_id:
        raise ValueError(f"the calibration belongs to {values['model_id']}, not to {model_id}")
    return Calibration(Logistic(**values["top1"]), Logistic(**values["top4"]))


def _forecasts(job):
    path, settings, radio, every, weights = job
    return forecasts(TrajectorySet.load(path), settings, radio, every, weights)


def main(arguments=None):
    """Calibrate one model: python -m secure_isac.probability_study bayes"""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("method", choices=[*METHODS, "gru"])
    parser.add_argument("--configs", type=Path, default=Path("configs"))
    parser.add_argument("--data", type=Path, default=Path("data/generated"))
    parser.add_argument("--set", default="validation", help="data set for the calibration")
    parser.add_argument("--every", type=int, default=23, help="use every n-th decision")
    parser.add_argument("--weights", type=Path, help="trained GRU")
    parser.add_argument("--output", type=Path, help="new file for the factors")
    parser.add_argument("--workers", type=int, default=3)
    options = parser.parse_args(arguments)
    if options.every % 2 == 0:
        parser.error("--every must be odd")  # an even step would meet only some horizons
    experiment = config.load_experiment(options.configs / "experiment" / "h1_prediction.yaml")
    settings = config.load_predictor(options.configs / "predictor" / f"{options.method}.yaml")
    sets = config.load_datasets(options.configs / "dataset" / "road.yaml")
    paths = [options.data / f"{name}.npz" for name in ("training", options.set)]
    sizes = []
    for path in paths:
        data = TrajectorySet.load(path)
        check_no_test_data(data, sets)
        sizes.append(len(data.trajectory_id))
        print(f"{path.name}: SHA-256 {checksum(path)}")
        del data
    # The training set is larger. About the same number of decisions of it is enough for L
    ratio = max(1, sizes[0] // sizes[1])
    jobs = [(path, settings, with_period(experiment.radio, period), step, options.weights)
            for path, step in zip(paths, (options.every * ratio | 1, options.every), strict=True)
            for period in config.MEASUREMENT_PERIODS_MS]
    with ProcessPoolExecutor(options.workers) as pool:
        parts = list(pool.map(_forecasts, jobs))
    number = len(config.MEASUREMENT_PERIODS_MS)
    training, validation = Forecasts.join(parts[:number]), Forecasts.join(parts[number:])
    policy = next(p for p in experiment.policies if p.name == "P1")
    text, calibration = compare(training, validation, policy.probability_samples,
                                experiment.statistics)
    print(f"{validation.model_id}: {len(validation.mean)} decisions\n\n{text}\n\n{calibration}")
    if options.output:
        save_calibration(options.output, validation.model_id, calibration)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# Author: Rajib Dash
"""Compares predictors on a data set, without a beam policy (ML10, ML12).

At each decision, the beam with the highest forecast is compared with the true best beam in the
middle of its interval. The switching margin, the 8 active beams, and the time to activate a
beam are not included. They follow with the closed loop of P1 (M1.5).
"""
import argparse
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np

from .. import config
from ..evaluation import metrics, quality
from ..evaluation.intervals import mean_interval, paired_interval
from ..predictors import METHODS, create
from ..predictors.trained import method_of
from ..radio import link
from ..records import checksum
from ..records.types import INTERVAL_MS
from ..simulation.closed_loop import with_period
from ..training.trajectory_set import TrajectorySet

CHUNK = 2048  # decisions at once, which limits the memory


@dataclass(frozen=True)
class Study:
    """Quality of one predictor at one measurement period."""

    method: str
    period_ms: int
    regret: dict        # mean of each trajectory, by its ID
    top_1: float        # share of decisions whose strongest forecast beam is the best
    top_4: float
    within_1_db: float  # share with a loss of at most 1 dB (TR 38.843)
    error_std: float    # ML12: 1 if the stated deviation is right
    seed: int | None = None  # training seed of a network
    seeds: int = 1           # number of networks that this is the mean of

    @property
    def mean_regret(self):
        """Every trajectory has the same weight."""
        return float(np.mean(list(self.regret.values())))

    @property
    def label(self):
        """Name in a table."""
        if self.seeds > 1:
            return f"{self.method}, mean of {self.seeds} seeds"
        return self.method if self.seed is None else f"{self.method} seed {self.seed}"


def forecast_all(data: TrajectorySet, settings: config.Predictor, radio: config.Radio, every=1,
                 weights=None):
    """Forecasts for all decisions of a data set, or for every n-th one.

    Returns the ID of the model, and for each decision its trajectory, the mean, the deviation,
    and the true RSRP of the 64 beams.
    """
    return _forecast_all(data, create(settings, radio, weights), settings, radio, every)


def _forecast_all(data, predictor, settings, radio, every):
    owner, target, k = data.decisions(radio)[:, ::every]
    horizon = (k * INTERVAL_MS + settings.next_ms) / 1000
    truth = data.truth_dbm[data.start[owner] + target].astype(float)
    mean, std = np.empty_like(truth), np.empty_like(truth)
    for first in range(0, len(owner), CHUNK):
        part = slice(first, first + CHUNK)
        rsrp, mask, _ = data.reports(settings, radio.measurement.period_ms, owner[part],
                                     (target - k)[part])
        mean[part], std[part] = predictor.predict(rsrp, mask, horizon[part])
    return predictor.model_id, data.trajectory_id[owner], mean, std, truth


def study(data: TrajectorySet, settings: config.Predictor, radio: config.Radio,
          statistics: config.Statistics, every=1, weights=None):
    """Quality of the forecasts for all decisions of a data set, or for every n-th one."""
    predictor = create(settings, radio, weights)
    _, trajectory_id, mean, std, truth = _forecast_all(data, predictor, settings, radio, every)
    rate = link.spectral_efficiency(truth - radio.measurement.noise_dbm_per_re, radio.carrier)
    chosen = rate[np.arange(len(rate)), mean.argmax(axis=1)]
    regret = 1 - chosen / rate.max(axis=1)
    return Study(
        method=settings.method, period_ms=radio.measurement.period_ms,
        regret=metrics.per_trajectory(trajectory_id, regret),
        top_1=quality.top_k_accuracy(mean, truth, 1), top_4=quality.top_k_accuracy(mean, truth, 4),
        within_1_db=quality.margin_accuracy(mean, truth, 1.0),
        error_std=quality.normalized_error_std(mean, std, truth, statistics),
        seed=getattr(predictor, "seed", None))


def mean_of_seeds(studies):
    """Mean over the networks of each period: every trajectory keeps one value."""
    result = []
    for period in dict.fromkeys(s.period_ms for s in studies):
        own = [s for s in studies if s.period_ms == period and s.seed is not None]
        for s in own:
            if sum(s.seed == other.seed for other in own) > 1:
                raise ValueError(f"seed {s.seed} occurs twice")
            if s.regret.keys() != own[0].regret.keys():
                raise ValueError("all seeds must be evaluated on the same trajectories")
        if len(own) < 2:
            continue
        result.append(replace(
            own[0], seed=None, seeds=len(own),
            regret={i: float(np.mean([s.regret[i] for s in own])) for i in own[0].regret},
            **{name: float(np.mean([getattr(s, name) for s in own]))
               for name in ("top_1", "top_4", "within_1_db", "error_std")}))
    return result


def check_no_test_data(data: TrajectorySet, sets: config.DataSets):
    """Refuse trajectories of a test set: models are chosen on validation data only (ML8)."""
    first = min(getattr(sets, f.name).first_seed for f in fields(sets)
                if f.name.startswith("test"))
    if (data.trajectory_id >= first).any():
        raise PermissionError("the data contains trajectories of a test set")


def _study(job):
    path, settings, radio, statistics, every, weights = job
    return study(TrajectorySet.load(path), settings, radio, statistics, every, weights)


def table(studies, statistics: config.Statistics, reference=None):
    """Markdown table. One column compares each method with the reference, in pairs.

    Without a name, the reference is the best simple method of each period, as in ML11.
    """
    rows = ["| Period | Method | Regret (95% interval) | Difference from the reference "
            "| Top-1 | Top-4 | Within 1 dB | Error / stated deviation |",
            "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: |"]
    base = {}
    for s in sorted(studies, key=lambda s: -s.mean_regret):  # the lowest regret is the last one
        if s.method == reference or reference is None and s.method in METHODS:
            base[s.period_ms] = s
    for s in studies:
        # The same random numbers in each row, so that the order of the rows has no effect
        low, high = mean_interval(list(s.regret.values()), statistics, np.random.default_rng(0))
        difference, other = "Reference", base[s.period_ms]
        if s is not other:
            a, b = paired_interval(s.regret, other.regret, statistics, np.random.default_rng(0))
            change = s.mean_regret - other.mean_regret
            difference = f"{100 * change:+.1f} ({100 * a:+.1f} to {100 * b:+.1f}) points"
        rows.append(f"| {s.period_ms} ms | {s.label} | {100 * s.mean_regret:.1f}% "
                    f"({100 * low:.1f} to {100 * high:.1f}) | {difference} | {s.top_1:.0%} "
                    f"| {s.top_4:.0%} | {s.within_1_db:.0%} | {s.error_std:.2f} |")
    return "\n".join(rows)


def main(arguments=None):
    """Compare the predictors: python -m secure_isac.studies.forecast_study validation_primary"""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("name", help="a set made by secure_isac.training.trajectory_set")
    parser.add_argument("--configs", type=Path, default=Path("configs"))
    parser.add_argument("--data", type=Path, default=Path("data/generated"))
    parser.add_argument("--methods", nargs="+", default=list(METHODS))
    parser.add_argument("--periods", nargs="+", type=int, default=[20, 40, 80, 160])
    parser.add_argument("--every", type=int, default=1, help="use every n-th decision")
    parser.add_argument("--weights", type=Path, nargs="+", default=[],
                        help="trained networks, which are then compared too")
    parser.add_argument("--reference", choices=METHODS,
                        help="default: the best simple method of each period")
    parser.add_argument("--workers", type=int)
    options = parser.parse_args(arguments)
    if options.every % 2 == 0:
        # An even step would meet only some of the decisions between two measurements
        parser.error("--every must be odd")
    if options.reference and options.reference not in options.methods:
        parser.error("the reference must be one of the methods")
    any_method = config.load_predictor(options.configs / "predictor" / "gru.yaml")
    models = ([(m, None) for m in options.methods]
              + [(method_of(w, any_method), w) for w in options.weights])
    experiment = config.load_experiment(options.configs / "experiment" / "h1_prediction.yaml")
    path = options.data / f"{options.name}.npz"
    check_no_test_data(TrajectorySet.load(path),
                       config.load_datasets(options.configs / "dataset" / "road.yaml"))
    jobs = [(path, config.load_predictor(options.configs / "predictor" / f"{method}.yaml"),
             with_period(experiment.radio, period), experiment.statistics, options.every,
             weights)
            for period in options.periods for method, weights in models]
    # The checksums show later which files led to the table
    for file in (path, *options.weights):
        print(f"{file.name}: SHA-256 {checksum(file)}")
    print()
    with ProcessPoolExecutor(options.workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
        studies = list(pool.map(_study, jobs))
    studies += mean_of_seeds(studies)
    studies.sort(key=lambda s: options.periods.index(s.period_ms))  # keeps the order of a period
    print(table(studies, experiment.statistics, options.reference))


if __name__ == "__main__":
    main()

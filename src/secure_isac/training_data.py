# Author: Rajib Dash
"""Samples for training and validation (docs/specs/predictor.md).

Every 20 ms, a trajectory is stored as the beam report and the true RSRP of the next target.
A sample of any measurement period and horizon can be put together from these rows, so the
channel is simulated only once. The true values are used as the target, and never as an input.
"""
import argparse
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from . import config, seeds
from .observations import BeamMeasurement
from .predictors import history_features
from .radio import link
from .records import save_run
from .records.base import BEAMS
from .scenarios import datasets, make_trajectory
from .simulation import random_start

INTERVAL_MS = 20          # between two rows: the decision interval, docs/specs/README.md
SLOTS_PER_INTERVAL = 160  # of 0.125 ms


@dataclass(frozen=True, eq=False)
class MeasuredTrajectory:
    """One trajectory, with a row for each multiple of 20 ms."""

    trajectory_id: int
    first: int             # first row in the evaluated path. Rows before it are history only
    beams: np.ndarray      # rows x 4, reported narrow beams
    rsrp_dbm: np.ndarray   # rows x 4, reported values
    truth_dbm: np.ndarray  # rows x 64, true RSRP 14 ms after the time of the row


@dataclass(frozen=True, eq=False)
class Samples:
    """Samples with the same measurement period."""

    period_ms: int
    trajectory_id: np.ndarray
    measured_slot: np.ndarray  # time of the last measurement
    horizon_s: np.ndarray      # from the last measurement to the target
    history: np.ndarray        # samples x steps x 129, the input of P1
    target_dbm: np.ndarray     # samples x 64, with the floor of the specification
    best_beam: np.ndarray      # true best beam at the target time


def measure_trajectory(radio: config.Radio, predictor: config.Predictor,
                       scenario: config.Scenario, seed: int):
    """Simulate a trajectory, and keep its reports and targets.

    The true RSRP between two steps of 5 ms is interpolated in dB.
    """
    trajectory = make_trajectory(radio, scenario, seed)
    # The same generator as in the closed loop, so the reports are equal to those of P0
    sensor = BeamMeasurement(radio, trajectory, seeds.generator(seed, "observations/beams"))
    if round(radio.decision_interval_ms / radio.carrier.slot_ms) != SLOTS_PER_INTERVAL:
        raise ValueError("the rows need a decision interval of 20 ms with 160 slots")
    ahead = round(predictor.next_ms / radio.carrier.slot_ms)
    slots = np.arange(0, trajectory.slot[-1] - ahead + 1, SLOTS_PER_INTERVAL)
    reports = [sensor.search(int(s)).narrow for s in slots]

    step = trajectory.slot[1] - trajectory.slot[0]
    before, rest = np.divmod(slots + ahead, step)
    after = np.minimum(before + 1, len(trajectory.slot) - 1)
    share = (rest / step)[:, None]
    truth = link.rsrp_dbm((1 - share) * trajectory.sinr_db[before]
                          + share * trajectory.sinr_db[after], radio.measurement)
    begin = trajectory.slot[trajectory.first_step]
    return MeasuredTrajectory(
        trajectory_id=seed, first=int(np.searchsorted(slots, begin)),
        beams=np.array([r.beams for r in reports], np.int8),
        rsrp_dbm=np.array([r.rsrp_dbm for r in reports], np.float32),
        truth_dbm=truth.astype(np.float32))


@dataclass(frozen=True, eq=False)
class TrajectorySet:
    """Many trajectories, with their rows one after the other."""

    trajectory_id: np.ndarray
    start: np.ndarray      # first row of each trajectory, and the end of the last one
    first: np.ndarray      # rows of history at the start of each trajectory
    beams: np.ndarray
    rsrp_dbm: np.ndarray
    truth_dbm: np.ndarray

    @classmethod
    def join(cls, trajectories):
        """Combine measured trajectories. None may occur twice."""
        ids = np.array([t.trajectory_id for t in trajectories])
        if len(np.unique(ids)) != len(ids):
            raise ValueError("a trajectory occurs twice")
        return cls(ids, np.cumsum([0] + [len(t.beams) for t in trajectories]),
                   np.array([t.first for t in trajectories]),
                   *(np.concatenate([getattr(t, n) for t in trajectories])
                     for n in ("beams", "rsrp_dbm", "truth_dbm")))

    def save(self, path):
        """Write a new file. An existing one is never replaced."""
        path = Path(path)
        if path.exists():
            raise FileExistsError(f"{path} exists and is not replaced")
        part = path.with_name(path.name + ".part")
        with part.open("wb") as file:
            np.savez(file, **{f.name: getattr(self, f.name) for f in fields(self)})
        part.rename(path)

    @classmethod
    def load(cls, path):
        """Read a file written by save. Files that contain program code are refused."""
        with np.load(path, allow_pickle=False) as data:
            return cls(**{f.name: data[f.name] for f in fields(cls)})

    def _plan(self, rng, per_trajectory: int):
        """Period, trajectory, target row, and horizon of random samples, for each period.

        Each trajectory gives the same number, drawn with replacement. The period, and the
        horizon k from 0 to T_m / 20 ms, are drawn with equal probability.
        """
        number = len(self.trajectory_id) * per_trajectory
        owner = np.repeat(np.arange(len(self.trajectory_id)), per_trajectory)
        rows = self.start[owner + 1] - self.start[owner]
        # The row of the target time lies in the evaluated path.
        target = rng.integers(self.first[owner], rows)
        periods = np.array(config.MEASUREMENT_PERIODS_MS)
        period = periods[rng.integers(len(periods), size=number)]
        horizon = rng.integers(0, period // INTERVAL_MS + 1)
        result = []
        for p in config.MEASUREMENT_PERIODS_MS:
            own = np.flatnonzero(period == p)
            result.append((p, owner[own], target[own], horizon[own]))
        return result

    def draw(self, settings: config.Predictor, rng, per_trajectory: int):
        """Random samples, grouped by measurement period."""
        return [self._samples(settings, *group) for group in self._plan(rng, per_trajectory)]

    def batches(self, settings: config.Predictor, rng, per_trajectory: int, size: int):
        """The same samples in batches and in random order, built one after the other.

        All samples of a batch have the same period, because their number of steps is equal.
        One epoch at once would need several GB.
        """
        found = []
        for period, *group in self._plan(rng, per_trajectory):
            order = rng.permutation(len(group[0]))
            found += [(period, *(a[order[i:i + size]] for a in group))
                      for i in range(0, len(order), size)]
        for i in rng.permutation(len(found)):
            yield self._samples(settings, *found[i])

    def decisions(self, radio: config.Radio):
        """Every decision in the evaluated path, as in the closed loop.

        Returns the index of the trajectory, the row of the target, and the number of rows
        since the last measurement. The measurements start as in the closed loop (D37).
        """
        spacing = radio.measurement.period_ms // INTERVAL_MS
        found = []
        for i, seed in enumerate(self.trajectory_id):
            begin = random_start(radio, int(seed)) // SLOTS_PER_INTERVAL
            target = np.arange(self.first[i], self.start[i + 1] - self.start[i])
            found.append(np.stack([np.full(len(target), i), target, (target - begin) % spacing]))
        return np.concatenate(found, axis=1)

    def reports(self, settings: config.Predictor, period_ms: int, owner, last):
        """Reports of the last 1.28 s before a row: RSRP, mask, and age in rows."""
        spacing = period_ms // INTERVAL_MS
        steps = settings.history_ms // period_ms
        back = spacing * np.arange(steps)[::-1]           # oldest measurement first
        rows = self.start[owner][:, None] + last[:, None] - back
        rsrp = np.zeros((*rows.shape, BEAMS), np.float32)
        mask = np.zeros((*rows.shape, BEAMS), bool)
        beams = self.beams[rows].astype(np.int64)
        np.put_along_axis(rsrp, beams, self.rsrp_dbm[rows], axis=-1)
        np.put_along_axis(mask, beams, True, axis=-1)
        return rsrp, mask, back

    def _samples(self, settings, period_ms, owner, target, k):
        """Samples whose last measurement is k rows before the row of the target."""
        last = target - k
        rsrp, mask, back = self.reports(settings, period_ms, owner, last)
        horizon_s = (k * INTERVAL_MS + settings.next_ms) / 1000
        age_s = horizon_s[:, None] + back * INTERVAL_MS / 1000
        truth = self.truth_dbm[self.start[owner] + target]
        return Samples(
            period_ms=period_ms, trajectory_id=self.trajectory_id[owner],
            measured_slot=last * SLOTS_PER_INTERVAL, horizon_s=horizon_s,
            history=history_features(settings, rsrp, mask, age_s),
            target_dbm=np.maximum(truth, settings.rsrp_floor_dbm), best_beam=truth.argmax(axis=1))


def _measure(job):
    return measure_trajectory(*job)


@dataclass(frozen=True)
class Generation:
    """Settings that lead to a data set, stored next to it."""

    name: str
    radio: config.Radio
    scenario: config.Scenario
    predictor: config.Predictor
    datasets: config.DataSets


def generate(radio: config.Radio, predictor: config.Predictor, members, workers=None):
    """Measure all trajectories of a data set. The number of processes changes no value."""
    jobs = [(radio, predictor, scenario, seed) for seed, scenario in members]
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
        return TrajectorySet.join(list(pool.map(_measure, jobs, chunksize=8)))


def main(arguments=None):
    """Generate one data set, for example: python -m secure_isac.training_data training"""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("name", help="name of the set in configs/dataset/road.yaml")
    parser.add_argument("--configs", type=Path, default=Path("configs"))
    parser.add_argument("--output", type=Path, default=Path("data/generated"))
    parser.add_argument("--workers", type=int)
    options = parser.parse_args(arguments)
    settings = config.load_datasets(options.configs / "dataset" / "road.yaml")
    base = config.load_scenario(options.configs / "scenario" / "primary.yaml")
    radio = config.load_radio(options.configs / "radio" / "main.yaml")
    predictor = config.load_predictor(options.configs / "predictor" / "gru.yaml")
    # Test sets are refused here. Only an approved test run may create them.
    members = datasets.members(settings, base, options.name)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True,
                            text=True).stdout.strip()
    options.output.mkdir(parents=True, exist_ok=True)
    # The description comes first: it refuses an existing set before the long calculation.
    save_run(options.output / f"{options.name}.yaml",
             Generation(options.name, radio, base, predictor, settings), commit)
    data = generate(radio, predictor, members, options.workers)
    data.save(options.output / f"{options.name}.npz")
    print(f"{len(data.trajectory_id)} trajectories with {len(data.beams)} rows")


if __name__ == "__main__":
    main()

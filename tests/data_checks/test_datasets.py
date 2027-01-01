# Author: Rajib Dash
"""The data sets share no trajectory, and samples contain no future data (ML7, ML8)."""
import itertools
import shutil
from dataclasses import replace

import numpy as np
import pytest
import yaml

from secure_isac import seeds, training_data
from secure_isac.config import (
    ConfigError,
    load_datasets,
    load_experiment,
    load_predictor,
    load_scenario,
)
from secure_isac.observations import BeamMeasurement, observe
from secure_isac.predictors import observation_features
from secure_isac.scenarios import datasets, make_trajectory
from secure_isac.training_data import TrajectorySet, measure_trajectory

NAMES = ("training", "validation", "validation_primary", "validation_blockage", "test",
         "test_primary", "test_blockage")


@pytest.fixture(scope="module")
def settings(configs):
    return load_datasets(configs / "dataset" / "road.yaml")


@pytest.fixture(scope="module")
def base(configs):
    return load_scenario(configs / "scenario" / "primary.yaml")


@pytest.fixture(scope="module")
def radio(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml").radio


@pytest.fixture(scope="module")
def predictor(configs):
    return load_predictor(configs / "predictor" / "gru.yaml")


# Sets -----------------------------------------------------------------------------------

def test_46_conditions(settings, base):  # specs/scenario.md, Trajectories
    found = datasets.conditions(settings, base, "all")
    keys = [(s.distance_m, s.speed_kmh, s.propagation, s.blockage) for s in found]
    assert len(set(keys)) == len(keys) == 46
    assert sum(k[3] for k in keys) == 22 and sum(k[2] == "LOS" for k in keys) == 23
    assert not [k for k in keys if k[0] == 25 and k[1] == 120 and k[3]]


def test_special_conditions(settings, base, configs):
    primary, = datasets.conditions(settings, base, "primary")
    blockage, = datasets.conditions(settings, base, "blockage")
    assert primary == base
    assert blockage == load_scenario(configs / "scenario" / "blockage.yaml")


def test_no_shared_trajectory(settings, base):
    members = {n: datasets.members(settings, base, n, approved_by_owner=True) for n in NAMES}
    numbers = [len(members[n]) for n in NAMES]
    assert numbers == [4600, 920, 250, 250, 2300, 1000, 1000]
    for a, b in itertools.combinations(NAMES, 2):
        assert not {s for s, _ in members[a]} & {s for s, _ in members[b]}
    seeds = [s for s, _ in members["training"]]
    assert seeds == list(range(4600))
    # Every condition has the same number of trajectories
    training = [s for _, s in members["training"]]
    assert all(training[i] == training[100 * (i // 100)] for i in range(4600))


def test_overlapping_sets_are_refused(settings):
    for name, seed in (("validation", 4599), ("training", 99_000), ("test_primary", 200_001)):
        with pytest.raises(ConfigError, match="share"):
            replace(settings, **{name: replace(getattr(settings, name), first_seed=seed)})
    # One after the last seed is allowed
    replace(settings, validation=replace(settings.validation, first_seed=4600))


@pytest.mark.parametrize("name", ["test", "test_primary", "test_blockage"])
def test_test_sets_need_approval(settings, base, name):  # AGENTS.md, rule 1
    with pytest.raises(PermissionError, match="owner"):
        datasets.members(settings, base, name)


def test_unknown_set(settings, base):
    with pytest.raises(ValueError, match="tuning"):
        datasets.members(settings, base, "tuning")


# Samples --------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def measured(radio, predictor, base):
    """Three trajectories of different length."""
    return [measure_trajectory(radio, predictor, replace(base, speed_kmh=v), s)
            for s, v in ((11, 120.0), (12, 60.0), (13, 120.0))]


@pytest.fixture(scope="module")
def samples(measured, predictor):
    data = TrajectorySet.join(measured)
    return data, data.draw(predictor, np.random.default_rng(1), per_trajectory=100)


def test_size_of_a_draw(samples):  # specs/predictor.md, Input and Training
    _, groups = samples
    assert sum(len(g.target_dbm) for g in groups) == 300
    assert {g.period_ms: g.history.shape[1:] for g in groups} == {
        20: (64, 129), 40: (32, 129), 80: (16, 129), 160: (8, 129)}
    ids = np.concatenate([g.trajectory_id for g in groups])
    assert np.array_equal(np.unique(ids, return_counts=True), [[11, 12, 13], [100] * 3])


def test_horizons(measured, predictor):
    """20 k + 14 ms, k from 0 to T_m / 20 ms, with equal probability."""
    groups = TrajectorySet.join(measured).draw(predictor, np.random.default_rng(2), 4000)
    assert sum(len(g.target_dbm) for g in groups) == 12_000
    for g in groups:
        assert 2800 < len(g.target_dbm) < 3200
        values, counts = np.unique(np.round(1000 * g.horizon_s), return_counts=True)
        number = g.period_ms // 20 + 1
        assert list(values) == [20 * k + 14 for k in range(number)]
        assert counts.min() > 0.8 * counts.mean()


def test_samples_equal_the_closed_loop(radio, base, predictor, measured):
    """A training sample is what a predictor receives in operation, for the same times.

    Both ways of calculation are separate: one uses stored reports, the other an Observation.
    """
    data = TrajectorySet.join(measured[:1])
    path = make_trajectory(radio, base, 11)
    sensor = BeamMeasurement(radio, path, seeds.generator(11, "observations/beams"))
    compared = 0
    for g in data.draw(predictor, np.random.default_rng(3), 60):
        period = g.period_ms * 8
        for i in range(len(g.target_dbm)):
            last = int(g.measured_slot[i])
            steps = 1280 // g.period_ms
            searches = [sensor.search(last - period * n) for n in reversed(range(steps))]
            target = last + round(g.horizon_s[i] * 8000)
            o = observe(with_period(radio, g.period_ms), 11, last, searches, current_beam=0)
            assert observation_features(predictor, radio.carrier, o, target) == pytest.approx(
                g.history[i], abs=1e-5)
            # The true value between the steps before and after the target
            j = target // 40
            truth = (0.2 * path.sinr_db[j] + 0.8 * path.sinr_db[j + 1]) - 113
            assert g.best_beam[i] == truth.argmax()
            assert g.target_dbm[i] == pytest.approx(np.maximum(truth, -125), abs=1e-3)
            compared += 1
    assert compared == 60


def with_period(radio, period):
    return replace(radio, measurement=replace(radio.measurement, period_ms=period))


def test_no_future_data_in_samples(radio, base, predictor, monkeypatch):
    """A change of the channel after the last measurement changes only the target."""
    path = make_trajectory(radio, base, 11)
    cut = 480
    sinr, wide = path.sinr_db.copy(), path.wide_sinr_db.copy()
    sinr[cut:], wide[cut:] = sinr[cut:, ::-1], wide[cut:, ::-1]
    monkeypatch.setattr(training_data, "make_trajectory", lambda *_: path)
    a = TrajectorySet.join([measure_trajectory(radio, predictor, base, 11)])
    monkeypatch.setattr(training_data, "make_trajectory",
                        lambda *_: replace(path, sinr_db=sinr, wide_sinr_db=wide))
    b = TrajectorySet.join([measure_trajectory(radio, predictor, base, 11)])
    earlier = later = 0
    for x, y in zip(*(d.draw(predictor, np.random.default_rng(4), 500) for d in (a, b)),
                    strict=True):
        before = x.measured_slot < path.slot[cut]
        assert np.array_equal(x.history[before], y.history[before])
        target = x.measured_slot + np.round(x.horizon_s * 8000)
        changed = before & (target >= path.slot[cut])
        assert (x.target_dbm[changed] != y.target_dbm[changed]).any(axis=1).all()
        earlier, later = earlier + before.sum(), later + changed.sum()
    assert earlier > 100 and later > 5


def test_targets_are_in_the_evaluated_path(samples, measured):
    _, groups = samples
    for g in groups:
        target = g.measured_slot + np.round(g.horizon_s * 8000)
        assert target.min() >= 10_240  # the lead-in of 1.28 s is history only
        assert g.measured_slot.min() - (1280 - g.period_ms) * 8 >= 0


def test_same_generator_gives_the_same_samples(samples, predictor):
    data, first = samples
    again = data.draw(predictor, np.random.default_rng(1), per_trajectory=100)
    other = data.draw(predictor, np.random.default_rng(2), per_trajectory=100)
    assert all(np.array_equal(a.history, b.history) for a, b in zip(first, again, strict=True))
    assert not all(a.history.shape == b.history.shape and np.array_equal(a.history, b.history)
                   for a, b in zip(first, other, strict=True))


def test_storage(samples, tmp_path):
    data, _ = samples
    data.save(tmp_path / "a.npz")
    back = TrajectorySet.load(tmp_path / "a.npz")
    for name in ("trajectory_id", "start", "first", "beams", "rsrp_dbm", "truth_dbm"):
        assert np.array_equal(getattr(back, name), getattr(data, name))
    with pytest.raises(FileExistsError):
        data.save(tmp_path / "a.npz")


def test_join_refuses_a_trajectory_twice(measured):
    with pytest.raises(ValueError, match="twice"):
        TrajectorySet.join([measured[0], measured[1], measured[0]])


def test_generate_command(configs, tmp_path, capsys):
    """The command writes the samples, the settings, and the commit."""
    folder = tmp_path / "configs"
    shutil.copytree(configs, folder)
    path = folder / "dataset" / "road.yaml"
    path.write_text(path.read_text("utf-8").replace("per_condition: 250, first_seed: 150000",
                                                    "per_condition: 3, first_seed: 150000"))
    arguments = ["validation_primary", "--configs", str(folder), "--output", str(tmp_path)]
    training_data.main([*arguments, "--workers", "2"])
    assert "3 trajectories" in capsys.readouterr().out
    data = TrajectorySet.load(tmp_path / "validation_primary.npz")
    assert list(data.trajectory_id) == [150_000, 150_001, 150_002]
    run = yaml.safe_load((tmp_path / "validation_primary.yaml").read_text("utf-8"))
    assert len(run["git_commit"]) in (40, 64)
    assert run["configuration"]["name"] == "validation_primary"
    assert set(run["configuration"]) == {"name", "radio", "scenario", "predictor", "datasets"}
    with pytest.raises(PermissionError):
        training_data.main(["test_primary", *arguments[1:]])
    assert not (tmp_path / "test_primary.npz").exists()


def test_rows_need_the_specified_decision_interval(radio, predictor, base):
    """The rows are 20 ms apart, so another interval would give wrong targets."""
    with pytest.raises(ValueError, match="decision interval"):
        measure_trajectory(replace(radio, decision_interval_ms=10), predictor, base, 1)

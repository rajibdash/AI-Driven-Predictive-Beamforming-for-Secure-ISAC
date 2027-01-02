#!/usr/bin/env python3
# Author: Rajib Dash
"""Comparison of predictors on a data set (docs/evaluation.md)."""
import hashlib
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_datasets, load_predictor
from secure_isac.predictors.network import GruNetwork
from secure_isac.predictors.trained import save_weights
from secure_isac.simulation.closed_loop import random_start, run_policy, with_period
from secure_isac.studies import forecast_study
from secure_isac.studies.forecast_study import (
    Study,
    check_no_test_data,
    mean_of_seeds,
    study,
    table,
)
from secure_isac.training import trajectory_set


@pytest.fixture(scope="module")
def last_best(configs):
    return load_predictor(configs / "predictor" / "last_best.yaml")


@pytest.fixture(scope="module")
def data(h1, last_best):
    parts = [trajectory_set.measure_trajectory(h1.radio, last_best, h1.scenario, i)
             for i in range(3)]
    return trajectory_set.TrajectorySet.join(parts)


def test_decisions_are_those_of_the_closed_loop(data, h1):
    radio = with_period(h1.radio, 160)
    owner, target, k = data.decisions(radio)
    for i, seed in enumerate(data.trajectory_id):
        rows = target[owner == i]
        assert list(rows) == list(range(data.first[i], data.start[i + 1] - data.start[i]))
        # A measurement takes place where k is 0, at the random start plus whole periods
        measured = rows[k[owner == i] == 0] * 160
        assert ((measured - random_start(radio, int(seed))) % 1280 == 0).all()
        assert len(measured) >= len(rows) // 8
    assert k.min() == 0 and k.max() == 7


def test_perfect_and_wrong_forecast(data, h1, last_best, monkeypatch):
    radio = with_period(h1.radio, 160)
    owner, target, _ = data.decisions(radio)
    truth = data.truth_dbm[data.start[owner] + target].astype(float)

    class Oracle:
        model_id = "oracle"

        sign = 1
        done = 0

        def predict(self, rsrp, mask, horizon):
            own = truth[self.done:self.done + len(rsrp)]
            self.done += len(rsrp)
            return self.sign * own, np.ones_like(own)

    monkeypatch.setattr(forecast_study, "create", lambda *_, **__: Oracle())
    s = study(data, last_best, radio, h1.statistics)
    assert s.mean_regret == 0 and s.top_1 == s.top_4 == s.within_1_db == 1
    assert s.regret.keys() == set(data.trajectory_id)
    Oracle.sign = -1
    s = study(data, last_best, radio, h1.statistics)
    assert s.mean_regret > 0.9 and s.top_1 == 0


def test_quality_of_an_imperfect_forecast(data, h1, last_best, monkeypatch):
    """All values again for each decision, with a forecast that is often wrong."""
    radio = with_period(h1.radio, 160)
    owner, target, k = data.decisions(radio)
    truth = data.truth_dbm[data.start[owner] + target].astype(float)
    guess = truth + np.random.default_rng(1).normal(0, 6, truth.shape)
    horizons = []

    class Noisy:
        model_id = "noisy"

        def predict(self, rsrp, mask, horizon):
            first = sum(len(h) for h in horizons)
            horizons.append(horizon)
            return guess[first:first + len(rsrp)], np.full((len(rsrp), 64), 3.0)

    monkeypatch.setattr(forecast_study, "create", lambda *_, **__: Noisy())
    s = study(data, last_best, radio, h1.statistics)
    # The target is 14 ms after the decision, which is k x 20 ms after the measurement
    assert np.concatenate(horizons) == pytest.approx(0.02 * k + 0.014)
    best = truth.argmax(axis=1)
    order = [list(np.argsort(-g)) for g in guess]
    assert s.top_1 == np.mean([o[0] == b for o, b in zip(order, best, strict=True)])
    assert s.top_4 == np.mean([b in o[:4] for o, b in zip(order, best, strict=True)])
    assert s.top_1 < s.top_4 < 1
    loss = [t.max() - t[o[0]] for t, o in zip(truth, order, strict=True)]
    assert s.within_1_db == np.mean([x <= 1 for x in loss])
    counted = truth > h1.statistics.min_rsrp_dbm
    assert s.error_std == pytest.approx(np.std((guess - truth)[counted]) / 3)
    horizons.clear()
    fewer = study(data, last_best, radio, h1.statistics, every=len(owner))
    assert list(fewer.regret) == [data.trajectory_id[0]]


def test_result_is_close_to_the_closed_loop(data, h1, last_best):
    """Without margin and activation delay, the regret is near to that of P0, and not above."""
    from secure_isac.scenarios import make_trajectory
    radio = with_period(h1.radio, 160)
    s = study(data, last_best, radio, h1.statistics)
    assert 0 < s.mean_regret < 0.25
    policy = next(p for p in h1.policies if p.name == "P0")
    run = run_policy(radio, policy, make_trajectory(radio, h1.scenario, 0),
                     random_start(radio, 0))
    p0 = np.mean([e.regret for e in run.evaluations])
    assert s.regret[0] == pytest.approx(p0, abs=0.06)


def one(method, *regret, period=160, seed=None, error_std=1.0):
    return Study(method, period, dict(enumerate(regret)), 0.5, 0.75, 0.6, error_std, seed)


def test_table(h1):
    text = table([one("last_best", 0.10, 0.20), one("bayes", 0.05, 0.15)], h1.statistics,
                 "last_best")
    first, second = text.splitlines()[2:]
    assert "| 15.0% (10.0 to 20.0) | Reference | 50% | 75% | 60% | 1.00 |" in first
    assert "| 10.0% (5.0 to 15.0) | -5.0 (-5.0 to -5.0) points |" in second


def test_best_simple_method_is_chosen_for_each_period(h1):
    """ML11 compares the GRU with the best simple method of the same period, never with itself."""
    studies = [one("last_best", 0.1, 0.2, period=20), one("bayes", 0.2, 0.3, period=20),
               one("gru", 0.0, 0.1, period=20, seed=3),
               one("last_best", 0.3, 0.4), one("bayes", 0.2, 0.3), one("gru", 0.1, 0.2, seed=3)]
    rows = table(studies, h1.statistics).splitlines()[2:]
    assert ["Reference" in r for r in rows] == [True, False, False, False, True, False]
    assert all("| gru seed 3 |" in rows[i] and "-10.0 (-10.0 to -10.0) points" in rows[i]
               for i in (2, 5))


def test_mean_of_seeds(h1):
    """Each trajectory counts once, with the mean of its regret over the seeds."""
    studies = [one("bayes", 0.5, 0.5), one("gru", 0.0, 0.2, seed=0, error_std=0.9),
               one("gru", 0.2, 0.4, seed=1, error_std=1.2), one("gru", 0.6, 0.6, period=20, seed=0)]
    (mean,) = mean_of_seeds(studies)  # one seed alone needs no mean
    assert (mean.label, mean.period_ms) == ("gru, mean of 2 seeds", 160)
    assert mean.regret == pytest.approx({0: 0.1, 1: 0.3})
    assert mean.error_std == pytest.approx(1.05)
    with pytest.raises(ValueError, match="same trajectories"):
        mean_of_seeds([one("gru", 0.1, seed=0), one("gru", 0.1, 0.2, seed=1)])
    with pytest.raises(ValueError, match="seed 1 occurs twice"):
        mean_of_seeds([one("gru", 0.1, seed=1), one("gru", 0.1, seed=1)])


def test_test_data_is_refused(data, configs):
    sets = load_datasets(configs / "dataset" / "road.yaml")
    check_no_test_data(data, sets)
    check_no_test_data(replace(data, trajectory_id=np.array([0, 1, 199_999])), sets)
    with pytest.raises(PermissionError, match="test set"):
        check_no_test_data(replace(data, trajectory_id=np.array([0, 1, 200_000])), sets)


def test_command(data, tmp_path, configs, capsys):
    data.save(tmp_path / "small.npz")
    arguments = ["small", "--configs", str(configs), "--data", str(tmp_path), "--workers", "1",
                 "--periods", "160", "--methods", "last_best", "kalman", "--every"]
    forecast_study.main([*arguments, "5"])
    lines = capsys.readouterr().out.splitlines()
    digest = hashlib.sha256((tmp_path / "small.npz").read_bytes()).hexdigest()
    assert lines[0] == f"small.npz: SHA-256 {digest}" and len(lines) == 6
    with pytest.raises(SystemExit):
        forecast_study.main([*arguments, "4"])


def test_command_with_several_networks(data, tmp_path, configs, capsys):
    """Two seeds, their mean, and the best simple method as the reference."""
    settings = load_predictor(configs / "predictor" / "gru.yaml")
    data.save(tmp_path / "small.npz")
    files = []
    for seed in (0, 1):
        files.append(str(tmp_path / f"{seed}.npz"))
        save_weights(files[-1], GruNetwork.create(settings, np.random.default_rng(seed)), 1.0, seed)
    forecast_study.main(["small", "--configs", str(configs), "--data", str(tmp_path), "--workers",
                         "1", "--periods", "160", "--methods", "last_best", "--every", "25",
                         "--weights", *files])
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines[:3]] == ["small.npz", "0.npz", "1.npz"]
    assert [line.split(" | ")[1] for line in lines[6:]] == [
        "last_best", "gru seed 0", "gru seed 1", "gru, mean of 2 seeds"]

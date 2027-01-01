#!/usr/bin/env python3
# Author: Rajib Dash
"""Calibration of the beam probability, with errors whose distribution is known."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_predictor
from secure_isac.policies import Calibration, Logistic
from secure_isac.policies.probability import shares
from secure_isac.studies import probability_study as study
from secure_isac.training import trajectory_set

SAMPLES = 256


def made(number, factors, seed=0):
    """Forecasts that are right about mean and deviation, and have known shared errors."""
    rng = np.random.default_rng(seed)
    mean = -100 + 4 * rng.normal(size=(number, 64))
    own = np.sqrt(1 - (factors**2).sum(axis=1))
    error = (rng.normal(size=(number, 64)) * own
             + rng.normal(size=(number, factors.shape[1])) @ factors.T)
    std = np.full((number, 64), 3.0)
    return study.Forecasts("made", np.arange(number) // 10, mean, std, mean + std * error)


@pytest.fixture(scope="module")
def shadowing():
    """One error that all beams share, with 80% of the variance."""
    return np.full((64, 1), np.sqrt(0.8))


def test_low_rank_finds_the_shared_errors():
    rng = np.random.default_rng(1)
    factors = rng.uniform(-0.6, 0.6, (64, 3))
    found = study.low_rank(made(40_000, factors), 3)
    # L is known only up to a rotation, and the correlation L L^T is not
    assert np.abs(found @ found.T - factors @ factors.T).max() < 0.05


def test_low_rank_leaves_an_own_error_to_each_beam():
    same = np.full((64, 1), np.sqrt(0.9999))
    found = study.low_rank(made(2000, same), 1)
    assert (found**2).sum(axis=1).max() <= 0.995 + 1e-9


def test_shared_errors_do_not_change_the_order(shadowing):
    """F7: with independent errors, the stated probability is too low. L corrects this."""
    f = made(6000, shadowing)
    independent, right = study.stated(f, SAMPLES)
    shared, _ = study.stated(f, SAMPLES, shadowing)
    assert independent[0].mean() < right[0].mean() - 0.1
    assert shared[0].mean() == pytest.approx(right[0].mean(), abs=0.02)


def test_stated_equals_the_rule_of_the_policy():
    """Both programs estimate the same probability, with different random values."""
    f = made(5, np.zeros((64, 1)))
    many = 20_000
    share, _ = study.stated(f, many)
    normals = np.random.default_rng(5).normal(size=(many, 64))
    for i in range(5):
        shortlist = np.argsort(-f.mean[i])[:4]
        assert shares(f.mean[i], f.std[i], normals, shortlist) == pytest.approx(
            share[:, i], abs=0.02)


def test_fit_finds_known_factors():
    rng = np.random.default_rng(2)
    share = rng.uniform(0.02, 0.98, 200_000)
    truth = Logistic(1.7, 0.6)
    found = study.fit_logistic(share, rng.random(len(share)) < truth(share, SAMPLES), SAMPLES)
    assert (found.slope, found.offset) == pytest.approx((1.7, 0.6), abs=0.03)


def test_fit_in_difficult_cases():
    share = np.tile([0.0, 1.0], 50)
    with pytest.raises(ValueError, match="right and wrong"):
        study.fit_logistic(share, np.ones(100, bool), SAMPLES)
    useless = study.fit_logistic(share, share < 0.5, SAMPLES)        # always the wrong way
    assert useless.slope == 0 and useless(0.3, SAMPLES) == pytest.approx(0.5)
    equal = study.fit_logistic(np.full(100, 0.5), np.arange(100) < 80, SAMPLES)
    assert equal(0.5, SAMPLES) == pytest.approx(0.8, abs=1e-6)


def test_halves_do_not_judge_themselves():
    """The result of a trajectory does not depend on its own outcomes."""
    rng = np.random.default_rng(3)
    owner, share = np.arange(400) // 4, rng.random(400)
    right = rng.random(400) < share
    before = study.judged(share, right, owner, SAMPLES)
    first = owner % 2 == 0
    after = study.judged(share, np.where(first, ~right, right), owner, SAMPLES)
    np.testing.assert_array_equal(before[first], after[first])
    assert (before[~first] != after[~first]).any()


def test_log_loss():
    assert study.log_loss(np.array([0.5, 0.5]), np.array([True, False])) == pytest.approx(
        np.log(2))
    assert study.log_loss(np.array([1.0]), np.array([False])) == pytest.approx(-np.log(1e-6))


def test_comparison(h1, shadowing):
    """ML13 improves with the calibration, and the factors belong to the specified rule."""
    training, validation = made(4000, shadowing), made(4000, shadowing, seed=1)
    text, calibration = study.compare(training, validation, SAMPLES, h1.statistics, ranks=(1,))
    rows = [[c.strip() for c in row.split("|")[1:-1]] for row in text.splitlines()[2:]]
    assert [(r[0], r[1]) for r in rows] == [
        ("Independent", "Top-1"), ("Independent", "Top-4"), ("1 shared", "Top-1"),
        ("1 shared", "Top-4")]
    top1, shared = rows[0], rows[2]
    assert float(top1[4]) > 0.05 > float(top1[5])
    assert float(shared[4]) < 0.05
    share, right = study.stated(validation, SAMPLES)
    assert calibration.top1 == study.fit_logistic(share[0], right[0], SAMPLES)


def test_calibration_file(tmp_path):
    path, values = tmp_path / "p.yaml", Calibration(Logistic(1.2, 0.3), Logistic(0.9, -0.1))
    study.save_calibration(path, "bayes", values)
    assert study.load_calibration(path, "bayes") == values
    with pytest.raises(ValueError, match="belongs to bayes"):
        study.load_calibration(path, "gru-1")
    with pytest.raises(FileExistsError):
        study.save_calibration(path, "bayes", values)


@pytest.mark.parametrize("text", [
    None, "", "- 1", "model_id: bayes", "{", "{model_id: bayes, top1: {slope: 1}, top4: 3}"])
def test_broken_calibration_file(tmp_path, text):
    """Every error names the file, also if it is missing or has other content."""
    path = tmp_path / "p.yaml"
    if text is not None:
        path.write_text(text, "utf-8")
    with pytest.raises(ValueError, match=r"p\.yaml holds no calibration"):
        study.load_calibration(path, "bayes")


@pytest.fixture(scope="module")
def data_folder(h1, configs, tmp_path_factory):
    """Small training and validation sets, and one with a trajectory of a test set."""
    folder = tmp_path_factory.mktemp("data")
    settings = load_predictor(configs / "predictor" / "last_best.yaml")
    parts = [trajectory_set.measure_trajectory(h1.radio, settings, h1.scenario, i)
             for i in range(4)]
    trajectory_set.TrajectorySet.join(parts[:2]).save(folder / "training.npz")
    trajectory_set.TrajectorySet.join(parts[2:]).save(folder / "validation.npz")
    secret = replace(parts[0], trajectory_id=200_000)
    trajectory_set.TrajectorySet.join([secret]).save(folder / "secret.npz")
    return folder


def run(configs, data_folder, *more):
    study.main(["last_best", "--configs", str(configs), "--data", str(data_folder),
                "--workers", "1", *more])


def test_calibration_as_a_program(configs, data_folder, tmp_path, capsys):
    output = tmp_path / "p.yaml"
    run(configs, data_folder, "--every", "3", "--output", str(output))
    text = capsys.readouterr().out
    assert "validation.npz: SHA-256" in text and "| Independent | Top-4 |" in text
    assert study.load_calibration(output, "last_best").top1.slope >= 0


def test_program_refuses_wrong_input(configs, data_folder, capsys):
    with pytest.raises(SystemExit):
        run(configs, data_folder, "--every", "4")
    assert "must be odd" in capsys.readouterr().err
    with pytest.raises(PermissionError, match="test set"):
        run(configs, data_folder, "--set", "secret")

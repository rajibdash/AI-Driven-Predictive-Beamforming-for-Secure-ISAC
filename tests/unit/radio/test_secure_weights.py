#!/usr/bin/env python3
# Author: Rajib Dash
"""Free weights, compared with closed solutions, numeric derivatives, and the fixed beams."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import Weights, load_weights
from secure_isac.radio import codebook, secure_weights
from secure_isac.radio.secure_weights import Links


@pytest.fixture(scope="module")
def settings(configs):
    return load_weights(configs / "weights" / "main.yaml")


def gaussian(rng, *shape):
    return (rng.normal(size=shape) + 1j * rng.normal(size=shape)) / np.sqrt(2)


def links(rng, users=1, eavesdroppers=1, samples=1, elements=8, scale=3.0, **values):
    targets = gaussian(rng, eavesdroppers, elements)
    targets /= np.linalg.norm(targets, axis=1, keepdims=True)
    return Links(**{"users": scale * gaussian(rng, samples, users, elements),
                    "eavesdroppers": scale * gaussian(rng, samples, eavesdroppers, elements),
                    "targets": targets, "echo_snr": np.full(eavesdroppers, 300.0),
                    "echo_limit": 1000.0, "max_rate": 1e9, **values})


def best_known_rate(h, g):
    """Highest secrecy rate of one user and one eavesdropper: largest generalized eigenvalue."""
    eye = np.eye(len(h))
    a, b = eye + np.outer(h, h.conj()), eye + np.outer(g, g.conj())
    return np.log2(np.linalg.eigvals(np.linalg.solve(b, a)).real.max())


def test_rates_written_out():
    """Two users, one eavesdropper, and one sensing stream, with four real elements."""
    users = np.array([[[2, 0, 0, 0], [0, 3, 0, 0]]], complex)
    eavesdropper = np.array([[[1, 1, 0, 1]]], complex)
    w = np.array([[0.5, 0.1, 0], [0.2, 0.5, 0], [0, 0, 0.3], [0, 0, 0.4]])
    target = np.array([[0, 0, 0, 1]], complex)
    p = Links(users, eavesdropper, target, np.array([4.0]), 16.0, 1e9)
    own = np.log2([1 + 1.0 / (1 + 0.04), 1 + 2.25 / (1 + 0.36)])
    leaked = np.log2([1 + 0.49 / (1 + 0.36 + 0.16), 1 + 0.36 / (1 + 0.49 + 0.16)])
    assert secure_weights.worst_secrecy_rate(p, w) == pytest.approx(min(own - leaked))
    expected = np.sqrt((1 / (4 * 0.16) + 1 / 16) / (1 / 4 + 1 / 16))
    assert secure_weights.sensing_error(p, w) == pytest.approx(expected)
    limited = replace(p, max_rate=0.5)
    assert secure_weights.worst_secrecy_rate(limited, w) == pytest.approx(
        max(min(0.5 - leaked), 0))


@pytest.mark.parametrize("users, eavesdroppers, streams, rho, max_rate",
                         [(1, 1, 1, 1, 1e9), (3, 2, 3, 0.5, 1e9), (2, 2, 4, 0.3, 1.0),
                          (2, 1, 2, 0, 1e9)])
def test_gradient_is_the_numeric_derivative(settings, users, eavesdroppers, streams, rho,
                                            max_rate):
    rng = np.random.default_rng(1)
    p = links(rng, users, eavesdroppers, samples=3, max_rate=max_rate)
    w = gaussian(rng, 8, streams)
    w /= np.linalg.norm(w)
    _, gradient = secure_weights.objective(p, w, rho, settings)
    for _ in range(5):
        d = gaussian(rng, 8, streams)
        up, down = (secure_weights.objective(p, w + s * d, rho, settings)[0]
                    for s in (1e-6, -1e-6))
        assert 2 * np.vdot(gradient, d).real == pytest.approx((up - down) / 2e-6, rel=1e-4)


def test_smooth_minimum_is_close_and_never_above(settings):
    p = links(np.random.default_rng(2), 3, 2, scale=8.0)
    w = secure_weights.leakage_start(p)
    exact = secure_weights._differences(p, w).min()
    free = replace(settings, penalty=0)
    smooth = -secure_weights.objective(p, w, 1, free)[0]
    assert exact - np.log(6) / settings.sharpness <= smooth <= exact


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("scale", [0.5, 3, 30])
def test_one_user_and_one_eavesdropper_reach_the_closed_solution(settings, seed, scale):
    p = links(np.random.default_rng(seed), scale=scale)
    expected = best_known_rate(p.users[0, 0], p.eavesdroppers[0, 0])
    start = secure_weights.leakage_start(p)
    assert secure_weights.worst_secrecy_rate(p, start) == pytest.approx(expected, rel=1e-9)
    found = secure_weights.worst_secrecy_rate(p, secure_weights.optimize(p, 1, settings))
    assert found == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("seed", range(3))
def test_descent_finds_the_closed_solution_from_a_poor_start(settings, seed):
    rng = np.random.default_rng(seed)
    p = links(rng)
    start = gaussian(rng, 8, 1)
    _, w = secure_weights._descend(p, start / np.linalg.norm(start), 1, settings)
    expected = best_known_rate(p.users[0, 0], p.eavesdroppers[0, 0])
    assert secure_weights.worst_secrecy_rate(p, w) == pytest.approx(expected, rel=1e-3)


def test_sensing_alone_sends_all_power_to_the_target(settings):
    p = links(np.random.default_rng(3))
    w = secure_weights.optimize(p, 0, replace(settings, penalty=0))
    assert secure_weights.sensing_error(p, w) == pytest.approx(1, abs=1e-5)


def test_more_weight_on_secrecy_raises_it_and_costs_accuracy(settings):
    p = links(np.random.default_rng(4), 2, 2, elements=16)
    w = [secure_weights.optimize(p, rho, settings) for rho in (0.1, 0.5, 0.9)]
    secrecy = [secure_weights.worst_secrecy_rate(p, v) for v in w]
    error = [secure_weights.sensing_error(p, v) for v in w]
    assert secrecy == sorted(secrecy) and error == sorted(error)
    assert secrecy[2] > secrecy[0] and error[2] > error[0]
    assert all(np.linalg.norm(v) <= 1 + 1e-9 for v in w)


def test_less_power_is_used_if_the_user_is_at_the_highest_mcs(settings):  # system-budgets.md
    """More power than the highest MCS needs only helps an eavesdropper in the same direction."""
    h = np.ones((1, 1, 4), complex) * 10
    p = Links(h, h / 4, np.ones((1, 4)) / 2, np.ones(1), 1.0, 2.0)
    w = secure_weights.optimize(p, 1, settings)
    user = (np.abs(h[0].conj() @ w)**2).item()
    assert user == pytest.approx(3, rel=0.01)  # log2(1 + 3) = 2
    assert np.linalg.norm(w) < 0.2


def test_sensing_stream_helps_if_the_target_is_the_eavesdropper(settings):
    """It lights up the target and disturbs the eavesdropper at the same time."""
    rng = np.random.default_rng(6)
    p = links(rng, scale=6.0)
    target = p.eavesdroppers[0] / np.linalg.norm(p.eavesdroppers[0])
    p = replace(p, targets=target)
    value = [secure_weights.objective(p, secure_weights.optimize(
        p, 0.5, settings, sensing_streams=s), 0.5, settings)[0] for s in (0, 1)]
    assert value[1] < value[0] - 0.01


def test_mean_over_uncertain_channels_is_safer_than_one_guess(settings, radio):
    """The eavesdropper is somewhere in a small range of angles, and only its mean is known."""
    u = np.linspace(0.12, 0.32, 9)
    a = codebook.steering(radio.array, u[:, None], 0.0)[:, None]
    user = np.repeat(codebook.steering(radio.array, np.zeros((1, 1)), 0.0)[None], len(u), 0)
    p = Links(user, a, a[4] / 8, np.ones(1), 1.0, 1e9)
    guess = replace(p, users=user[:1], eavesdroppers=a[4:5])
    robust, single = (secure_weights.worst_secrecy_rate(p, secure_weights.optimize(
        q, 1, settings)) for q in (p, guess))
    assert robust > single + 0.1


def test_free_weights_are_never_worse_than_the_best_fixed_beam(settings, radio):
    beams = np.stack([codebook.beam_weights(radio.array, b) for b in range(64)], axis=1)
    user, other = (codebook.steering(radio.array, u, 0.25)[None, None] for u in (0.03, 0.08))
    p = Links(user, other, other[0] / 8, np.array([1e5]), 1000.0, 7.4)
    for rho in (0.2, 0.8, 1):
        beam = secure_weights.best_beam(p, rho, settings, beams)
        fixed = secure_weights.objective(p, beam, rho, settings)[0]
        full_power = min(secure_weights.objective(p, beams[:, [b]], rho, settings)[0]
                         for b in range(64))
        assert fixed <= full_power
        w = secure_weights.optimize(p, rho, settings, beams=beams)
        assert secure_weights.objective(p, w, rho, settings)[0] <= fixed


def test_target_without_any_illumination():
    """The error is infinite, and does not matter if only secrecy counts."""
    p = Links(np.array([[[1, 0]]], complex), np.array([[[0, 1]]], complex),
              np.array([[0, 1]], complex), np.ones(1), 1.0, 1e9)
    s = secure_weights
    w = np.array([[1], [0]], complex)
    assert s.sensing_error(p, w) == np.inf
    settings = Weights(0.0, 10.0, 20.0, 100, 10, 1e-6)
    assert s.objective(p, w, 0.5, settings)[0] == np.inf
    assert s.objective(p, w, 1, settings)[0] == pytest.approx(-1)
    assert np.isfinite(s.sensing_error(p, s.optimize(p, 0.5, settings)))


def test_wrong_input_is_refused(settings):
    rng = np.random.default_rng(7)
    p = links(rng)
    wrong = [{"users": p.users[0]}, {"users": p.users[:, :0]},
             {"users": np.repeat(p.users, 2, 0)}, {"targets": p.targets[:, :4]},
             {"echo_snr": np.ones(2)}, {"users": p.users * np.nan}, {"echo_snr": np.zeros(1)},
             {"echo_limit": 0.0}, {"max_rate": 0.0}]
    for change in wrong:
        with pytest.raises(ValueError):
            replace(p, **change)
    for rho, streams, text in ((1.1, 0, "rho"), (-0.1, 0, "rho"), (1, -1, "streams")):
        with pytest.raises(ValueError, match=text):
            secure_weights.optimize(p, rho, settings, streams)
    empty = replace(p, targets=p.targets[:0], echo_snr=np.ones(0))
    with pytest.raises(ValueError, match="target"):
        secure_weights.optimize(empty, 0.5, settings)
    assert secure_weights.optimize(empty, 1, settings).shape == (8, 1)
    with pytest.raises(ValueError, match="one row"):
        secure_weights.worst_secrecy_rate(p, np.ones((7, 1)))
    with pytest.raises(ValueError, match="one user"):
        secure_weights.best_beam(links(rng, users=2), 1, settings, np.eye(8))

#!/usr/bin/env python3
# Author: Rajib Dash
"""Error bounds of a target, compared with a simulated signal and with a batch solution."""
import numpy as np
import pytest

from secure_isac.radio import echo, target_bound


def test_angle_equals_the_bound_of_the_system_budgets(h3):  # cross-layer-model.md
    radio, sensing = h3.radio, h3.sensing
    for sinr in (13, 20, 30):
        for angle in (0, 30):
            std = target_bound.measurement_std(radio, sensing, sinr, np.radians(angle))
            expected = echo.angle_bound_deg(sinr, radio.array.columns, angle)
            assert np.degrees(std[1]) == pytest.approx(expected)


def test_bounds_follow_from_the_signal_itself():
    """Fisher information of a small echo signal, with an unknown amplitude and phase."""
    frequency, element, time = np.arange(6.0), np.arange(4.0), np.arange(5.0)
    grid = np.stack(np.meshgrid(frequency, element, time, indexing="ij"), -1).reshape(-1, 3)
    slopes, sinr_db = np.array([0.3, -0.7, 0.2]), 17.0
    amplitude = np.sqrt(10 ** (sinr_db / 10) / len(grid))

    def signal(p):
        return p[0] * np.exp(1j * (p[1] + grid @ p[2:]))

    at = np.array([amplitude, 0.4, *slopes])
    step = 1e-6
    d = np.stack([(signal(at + e) - signal(at - e)) / (2 * step) for e in step * np.eye(5)])
    covariance = np.linalg.inv(2 * (d.conj() @ d.T).real)  # noise of power 1
    expected = np.sqrt(np.diag(covariance)[2:])
    found = [target_bound.slope_std(sinr_db, p) for p in (frequency, element, time)]
    assert found == pytest.approx(expected, rel=1e-6)


def test_measurements_become_better_with_the_sinr(h3):
    std = target_bound.measurement_std(h3.radio, h3.sensing, np.array([10.0, 30.0]))
    assert std.shape == (2, 3)
    assert std[0] / std[1] == pytest.approx([10, 10, 10])


def test_bounds_are_below_the_assumed_errors(h3):  # sensing.md, Error model for v1.0
    e = h3.sensing.errors
    std = target_bound.measurement_std(h3.radio, h3.sensing, 20.0)
    assert np.all(std < [e.range_m, np.radians(e.angle_deg), e.radial_speed_ms])


def test_measurement_matrix_is_the_derivative():
    def measure(s):
        r = np.hypot(s[0], s[1])
        return np.array([r, np.arctan2(s[0], s[1]), (s[0] * s[2] + s[1] * s[3]) / r])

    state, step = np.array([40.0, 100.0, -33.0, 2.0]), 1e-4
    expected = np.stack([(measure(state + e) - measure(state - e)) / (2 * step)
                         for e in step * np.eye(4)], axis=1)
    assert target_bound.measurement_matrix(state) == pytest.approx(expected, abs=1e-7)


def straight(steps, step_s):
    t = np.arange(steps) * step_s
    return np.stack([-30 + 33 * t, np.full(steps, 100.0), np.full(steps, 33.0),
                     np.zeros(steps)], axis=1)


def test_track_without_acceleration_equals_the_batch_solution():
    """All updates together, each moved back to the first state."""
    step, states, prior = 0.08, straight(12, 0.08), (100.0, 50.0)
    stds = np.tile([0.2, np.radians(0.5), 0.5], (12, 1))
    total = np.diag([1e-4, 1e-4, 4e-4, 4e-4])
    for i, state in enumerate(states):
        f, _ = target_bound.movement(i * step, 0)
        total = total + f.T @ target_bound.information(state, stds[i]) @ f
    f, _ = target_bound.movement(11 * step, 0)
    found = target_bound.track_bound(states, stds, step, 0, prior)[-1]
    assert found == pytest.approx(f @ np.linalg.inv(total) @ f.T, rel=1e-6)


def test_one_update_does_not_show_the_speed_across():
    states = straight(40, 0.08)
    stds = np.tile([0.2, np.radians(0.5), 0.5], (40, 1))
    states[:, 0] -= states[0, 0]  # starts straight ahead, so vx is the speed across
    bound = target_bound.track_bound(states, stds, 0.08, 1, (100.0, 50.0))
    assert np.sqrt(bound[0, 2, 2]) == pytest.approx(50, rel=0.01)
    assert np.sqrt(bound[-1, 2, 2]) < 2


def test_lost_updates_and_a_longer_horizon_raise_the_bound():
    states, stds = straight(20, 0.08), np.tile([0.2, np.radians(0.5), 0.5], (20, 1))
    full = target_bound.track_bound(states, stds, 0.08, 1, (100.0, 50.0))
    stds[10:] = np.inf
    lost = target_bound.track_bound(states, stds, 0.08, 1, (100.0, 50.0))
    assert np.array_equal(full[:10], lost[:10])
    assert np.all(target_bound.position_std(lost[10:]) > target_bound.position_std(full[10:]))
    ahead = target_bound.predicted_covariance(lost[9], 10 * 0.08, 0)
    still = target_bound.track_bound(states, stds, 0.08, 1e-9, (100.0, 50.0))
    assert ahead.shape == (4, 4) and np.all(np.diff(
        target_bound.position_std(still[9:])) > 0)


def test_errors_of_a_filter_reach_the_bound_but_do_not_beat_it():
    """Linear case: a target far away. The Kalman filter is then the best estimator."""
    rng = np.random.default_rng(5)
    step, runs, steps, accel = 0.08, 4000, 15, 1.0
    prior = np.array([3.0, 3.0, 2.0, 2.0])
    centre = np.array([2000.0, 9000.0, 20.0, 5.0])
    std = np.array([0.5, 1e-4, 0.5])
    f, q = target_bound.movement(step, accel)
    g = np.array([[step**2 / 2, 0], [0, step**2 / 2], [step, 0], [0, step]])
    h = target_bound.measurement_matrix(centre)
    error = rng.normal(size=(runs, 4)) * prior  # estimate minus truth
    p = np.diag(prior**2)
    for i in range(steps):
        if i:
            error = error @ f.T - rng.normal(0, accel, (runs, 2)) @ g.T
            p = f @ p @ f.T + q
        gain = p @ h.T @ np.linalg.inv(h @ p @ h.T + np.diag(std**2))
        error = error - (error @ h.T - rng.normal(size=(runs, 3)) * std) @ gain.T
        p = (np.eye(4) - gain @ h) @ p
    states = np.tile(centre, (steps, 1))
    bound = target_bound.track_bound(states, np.tile(std, (steps, 1)), step, accel, (3.0, 2.0))
    measured = np.sqrt((error**2).mean(axis=0))
    assert measured == pytest.approx(np.sqrt(np.diag(bound[-1])), rel=0.04)


def test_input_that_has_no_bound_is_refused():
    with pytest.raises(ValueError, match="two different"):
        target_bound.slope_std(10, [1.0])
    with pytest.raises(ValueError, match="base station"):
        target_bound.measurement_matrix([0, 0, 1, 1])
    states, stds = straight(3, 0.08), np.ones((3, 3))
    for args in ((states, stds[:2]), (states[:0], stds[:0])):
        with pytest.raises(ValueError, match="one set"):
            target_bound.track_bound(*args, 0.08, 1, (1, 1))
    for wrong, prior in ((stds * 0, (1, 1)), (stds, (0, 1)), (stds * np.nan, (1, 1))):
        with pytest.raises(ValueError, match="above 0"):
            target_bound.track_bound(states, wrong, 0.08, 1, prior)

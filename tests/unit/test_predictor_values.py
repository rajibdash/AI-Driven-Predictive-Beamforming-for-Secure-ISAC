# Author: Rajib Dash
"""Values of the trackers, recalculated one by one with simple loops.

The modules calculate many samples at once. These tests repeat the definitions in
src/secure_isac/predictors/README.md for single values, without using the same functions.
"""
from dataclasses import replace
from math import erf, exp, log, log10, pi, sin, sqrt

import numpy as np
import pytest

from secure_isac.config import load_predictor, load_radio
from secure_isac.predictors import create

GRID = [-0.985 + 0.01 * i for i in range(198)]
COLUMNS = [(2 * c - 15) / 16 for c in range(16)]
ROWS = [(2 * r - 3) / 4 for r in range(4)]


@pytest.fixture(scope="module")
def radio(configs):
    r = load_radio(configs / "radio" / "main.yaml")
    return replace(r, measurement=replace(r.measurement, period_ms=160))


@pytest.fixture(scope="module")
def make(configs, radio):
    def run(name, **simple):
        s = load_predictor(configs / "predictor" / f"{name}.yaml")
        return create(replace(s, simple=replace(s.simple, **simple)), radio)
    return run


def gain_db(elements, difference, floor_db=-20):
    """Gain of a beam: |sum of the elements|^2 / N^2, plus the floor."""
    x = pi * difference / 2
    power = 1.0 if abs(sin(x)) < 1e-9 else (sin(elements * x) / (elements * sin(x))) ** 2
    return 10 * log10(power + 10 ** (floor_db / 10))


def one_report(report, steps=8):
    """Arrays in which only the last step has a report."""
    rsrp, mask = np.zeros((1, steps, 64)), np.zeros((1, steps, 64), bool)
    for beam, value in report.items():
        rsrp[0, -1, beam], mask[0, -1, beam] = value, True
    return rsrp, mask


def expected_forecast(s, report, now, later, variance, horizon, residual_s=None):
    """Mean and deviation of 64 beams from the column gains, beam by beam."""
    top = max(report, key=report.get)
    column = top % 16
    same = {b // 16: v for b, v in report.items() if b % 16 == column}
    weight = {r: 10 ** ((v - report[top]) / 10) for r, v in same.items()}
    v = sum(w * ROWS[r] for r, w in weight.items()) / sum(weight.values())
    row = [gain_db(4, v - ROWS[r]) for r in range(4)]
    level = report[top] - now[column] - row[top // 16]
    mean, std = [], []
    for beam in range(64):
        r, c = divmod(beam, 16)
        value = level + row[r] + later[c]
        var = variance[c] + s.value_std_db**2 + (s.value_drift_db * horizon) ** 2
        if beam not in report:
            var += s.unseen_std_db**2
        elif residual_s:
            value += (report[beam] - level - row[r] - now[c]) * exp(-horizon / residual_s)
        mean.append(value)
        std.append(min(max(sqrt(var), 0.5), 15))
    return mean, std


REPORT = {24: -80.0, 25: -84.0, 40: -83.0, 8: -92.0}


def test_process_noise_of_the_kalman_filter(make):
    """A rate that changes by small random steps, added up over one period without report."""
    k = make("kalman")
    s = k.settings.simple
    valid = np.array([[True, False]])
    _, before = k.track(np.array([[0.2]]), valid[:, :1])
    _, after = k.track(np.array([[0.2, 0.0]]), valid)
    parts, dt = 4000, 0.16
    left = (np.arange(parts) + 0.5) * dt / parts       # time from each step to the end
    small = s.rate_noise**2 * dt / parts
    noise = small * np.array([[np.sum(left**2), np.sum(left)], [np.sum(left), parts]])
    move = np.array([[1, dt], [0, 1]])
    assert after[0] == pytest.approx(move @ before[0] @ move.T + noise, rel=1e-5)


@pytest.mark.parametrize("horizon", [0.054, 0.174])
def test_forecast_of_the_kalman_filter(make, horizon):
    k = make("kalman")
    s = k.settings.simple
    rsrp, mask = one_report(REPORT)
    rsrp[0, -3], mask[0, -3] = rsrp[0, -1], mask[0, -1]
    rsrp[0, -3, 25] = -79                              # the user has moved to the left
    state, cov = k.track(*k.angle(rsrp, mask))
    move = np.array([[1, horizon], [0, 1]])
    (u, rate), c = state[0], cov[0]
    variance = (move @ c @ move.T)[0, 0] + s.rate_noise**2 * horizon**3 / 3

    def columns(mean, var):
        spread = max(sqrt(var), 0.01)
        w = [exp(-(((g - mean) / spread) ** 2) / 2) for g in GRID]
        m = [sum(a * gain_db(16, g - x) for a, g in zip(w, GRID, strict=True)) / sum(w)
             for x in COLUMNS]
        q = [sum(a * gain_db(16, g - x) ** 2 for a, g in zip(w, GRID, strict=True)) / sum(w)
             for x in COLUMNS]
        return m, [b - a * a for a, b in zip(m, q, strict=True)]

    later, spread = columns(u + horizon * rate, variance)
    mean, std = expected_forecast(s, REPORT, columns(u, c[0, 0])[0], later, spread, horizon)
    got_mean, got_std = k.predict(rsrp, mask, np.array([horizon]))
    assert got_mean[0] == pytest.approx(mean, abs=1e-6)
    assert got_std[0] == pytest.approx(std, abs=1e-6)


def report_probability(radio, s, u, wide, side, entry):
    """Logarithm of the probability of one report, for a user in the direction u."""
    m = radio.measurement
    steps = round(m.other_range_db / m.other_step_db)

    def below(x):
        return (1 + erf(x / sqrt(2))) / 2

    wide_gain = [gain_db(8, u - (2 * w - 7) / 8) for w in range(8)]
    chosen = [below((g - max(wide_gain[:w] + wide_gain[w + 1:])) / (sqrt(2) * m.error_db))
              for w, g in enumerate(wide_gain)]
    spread = sqrt(m.error_db**2 + m.error_db**2 + m.other_step_db**2 / 12
                  + s.difference_std_db**2)
    pair = [gain_db(16, u - COLUMNS[2 * wide]), gain_db(16, u - COLUMNS[2 * wide + 1])]
    table = {}
    for a in (0, 1):
        d = pair[a] - pair[1 - a]
        missing = 1 / (1 + exp(-(d - s.missing_above_db) / s.missing_width_db))
        for n in range(steps + 1):
            low = below(((n - 0.5) * m.other_step_db if n else 0) / spread - d / spread)
            high = 1 if n == steps else below(((n + 0.5) * m.other_step_db - d) / spread)
            table[a, n] = (high - low) * (1 - missing)
        table[a, steps + 1] = (1 - below(-d / spread)) * missing
    p = table[side, entry] / sum(table.values()) * chosen[wide] / sum(chosen)
    possible = 8 * 2 * (steps + 2)
    return log((1 - s.outlier_share) * p + s.outlier_share / possible)


def test_report_probability(make, radio):
    p = make("bayes")
    last = p.table.shape[2] - 1
    for angle in (0, 60, 99, 104, 117, 140, 197):
        for wide in (3, 4, 5):
            for side in (0, 1):
                for entry in (0, 1, 2, 5, last - 1, last):
                    assert p.table[wide, side, entry, angle] == pytest.approx(
                        report_probability(radio, p.settings.simple, GRID[angle], wide, side,
                                           entry), abs=1e-4)


def test_forecast_of_the_bayes_tracker(make, radio):
    """Every hypothesis in turn, with two reports that are 160 ms apart."""
    p, horizon = make("bayes", memory_s=0.4), 0.174
    s = p.settings.simple
    rsrp, mask = (a[:, -2:] for a in one_report(REPORT))
    rsrp[0, 0], mask[0, 0] = rsrp[0, 1], mask[0, 1]
    rsrp[0, 0, 25] = -79
    # Beams 24 and 25 are the columns 8 and 9 under wide beam 4
    newest = [report_probability(radio, s, u, 4, 0, 2) for u in GRID]
    older = [report_probability(radio, s, u, 4, 1, 0) for u in GRID]
    speeds = [0.02 * (2.6 / 0.02) ** (i / 43) for i in range(44)]

    def nearest(position):
        u = position / sqrt(1 + position**2)
        return min(range(198), key=lambda i: abs(GRID[i] - u))

    weight, now, later = [], [], []
    for i, u in enumerate(GRID):
        for speed in [-x for x in speeds] + [0] + speeds:
            position = u / sqrt(1 - u * u)
            before = older[nearest(position - 0.16 * speed)]
            weight.append(exp(newest[i] + exp(-0.16 / 0.4) * before))
            now.append(i)
            later.append(nearest(position + horizon * speed))
    gain = np.array([[gain_db(16, u - x) for x in COLUMNS] for u in GRID])
    weight = np.array(weight) / sum(weight)
    after = weight @ gain[later]
    variance = weight @ (gain[later] - after) ** 2
    mean, std = expected_forecast(s, REPORT, weight @ gain[now], after, variance, horizon,
                                  s.residual_s)
    got_mean, got_std = p.predict(rsrp, mask, np.array([horizon]))
    assert got_mean[0] == pytest.approx(mean, abs=0.01)
    assert got_std[0] == pytest.approx(std, abs=0.01)

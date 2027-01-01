# Author: Rajib Dash
"""Predictors without machine learning (docs/specs/predictor.md, Simple predictors)."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_predictor, load_radio
from secure_isac.observations import BeamReport, Search, observe
from secure_isac.predictors import create
from secure_isac.radio import codebook

ROW_1 = 16  # first beam ID of row 1


@pytest.fixture(scope="module")
def radio(configs):
    return load_radio(configs / "radio" / "main.yaml")


@pytest.fixture(scope="module")
def make(configs, radio):
    def run(name, period=160, **simple):
        s = load_predictor(configs / "predictor" / f"{name}.yaml")
        r = replace(radio, measurement=replace(radio.measurement, period_ms=period))
        return create(replace(s, simple=replace(s.simple, **simple)), r)
    return run


def history(reports):
    """Arrays for one sample. reports lists a dictionary from beam ID to RSRP for each step."""
    rsrp = np.zeros((1, len(reports), 64))
    mask = np.zeros((1, len(reports), 64), bool)
    for step, values in enumerate(reports):
        for beam, value in values.items():
            rsrp[0, step, beam], mask[0, step, beam] = value, True
    return rsrp, mask


def reports_of_angle(array, u, level=-80.0, row_loss=(-12, 0, -9, -20)):
    """Ideal reports for a path in the direction u: pair of the wide beam, 4 strongest beams."""
    wide = min(int((u + 1) / 0.25), 7)
    beams = codebook.narrow_beams(array, wide)
    centre = codebook.beam_directions(array)[0]
    gain = 10 * np.log10(codebook.pattern(16, u - centre[beams]) + 1e-3)
    value = level + gain + np.array(row_loss)[beams // 16]
    best = np.argsort(-value)[:4]
    return {int(beams[i]): float(np.round(value[i])) for i in best}


def moving(array, start, rate, steps=8, spacing=0.16):
    """Reports of a user on a straight line: u / sqrt(1 - u^2) grows with time."""
    s = start + rate * spacing * np.arange(-steps + 1, 1)
    return [reports_of_angle(array, x / np.sqrt(1 + x * x)) for x in s]


# Last-best beam -------------------------------------------------------------------------

def test_last_best_keeps_the_last_report(make):
    rsrp, mask = history([{30: -70, 31: -75}] * 7 + [{24: -90, 25: -94}])
    mean, std = make("last_best").predict(rsrp, mask, np.array([0.014]))
    assert mean[0, 24] == -90 and mean[0, 25] == -94
    # An older value stays one step of 2 dB below the weakest beam of the newest report
    assert mean[0, 30] == -96 and mean[0].argmax() == 24
    assert mean[0, 0] == -125 and std[0, 0] == 15      # never reported
    assert std[0, 24] < std[0, 30] < 15


@pytest.mark.parametrize("weak", [{24: -125, 25: -125}, {24: -131, 25: -134}])
def test_last_best_with_a_very_weak_report(make, weak):
    """The floor of -125 dBm for unknown beams must not win over a weaker report."""
    mean, _ = make("last_best").predict(*history([weak] * 8), np.array([0.014]))
    assert mean[0].argmax() == 24 and mean[0, 24] == weak[24]


def test_last_best_adds_the_age_of_the_report(make):
    """A beam last seen two steps of 160 ms ago, 14 ms before the target."""
    p = make("last_best")
    mean, std = p.predict(*history([{30: -70}] + [{30: -90}] * 5 + [{24: -60}] * 2),
                          np.array([0.014]))
    s = p.settings.simple
    for beam, age in ((24, 0.014), (30, 0.014 + 2 * 0.16)):
        expected = np.hypot(s.value_std_db, s.value_drift_db * age)
        assert std[0, beam] == pytest.approx(expected)
    assert mean[0, 30] == -90  # its newest value, not its first one


def test_last_best_is_less_certain_later(make):
    rsrp, mask = history([{24: -90}] * 8)
    _, std = make("last_best").predict(np.repeat(rsrp, 2, 0), np.repeat(mask, 2, 0),
                                       np.array([0.014, 0.174]))
    assert 0.5 <= std[0, 24] < std[1, 24] <= 15


# Kalman filter --------------------------------------------------------------------------

def test_measurement_of_the_kalman_filter(make):
    """Power-weighted mean of u_h over the reported beams in row 1."""
    k = make("kalman")
    rsrp, mask = history([{24: -80, 25: -83, 8: -70}, {8: -70}])  # columns 8 and 9
    u, valid = k.angle(rsrp, mask)
    weight = 10 ** -0.3
    assert u[0, 0] == pytest.approx((1 / 16 + weight * 3 / 16) / (1 + weight))
    assert list(valid[0]) == [True, False]             # row 0 does not count


def test_kalman_equals_least_squares(make):
    """Without process noise and with a wide prior, the filter is a straight-line fit."""
    k = make("kalman", rate_noise=1e-9, prior_rate=1e4)
    rng = np.random.default_rng(0)
    z = 0.1 + 0.2 * 0.16 * np.arange(8)[None] + rng.normal(0, 0.02, (5, 8))
    state, cov = k.track(z, np.ones((5, 8), bool))
    t = 0.16 * (np.arange(8) - 7)
    for row in range(5):
        rate, now = np.polyfit(t, z[row], 1)
        assert state[row] == pytest.approx([now, rate], abs=1e-5)
    design = np.column_stack([np.ones(8), t])
    expected = np.linalg.inv(design.T @ design) * k.settings.simple.angle_std**2
    assert cov[0] == pytest.approx(expected, rel=1e-4)


def test_kalman_without_a_measurement(make):
    """A missing step only makes the state less certain."""
    k = make("kalman")
    z = np.full((1, 8), 0.3)
    valid = np.ones((1, 8), bool)
    _, full = k.track(z, valid)
    valid[0, -2:] = False
    state, less = k.track(z, valid)
    assert state[0, 0] == pytest.approx(0.3, abs=0.02) and less[0, 0, 0] > 2 * full[0, 0, 0]


@pytest.mark.parametrize("name", ["kalman", "bayes"])
@pytest.mark.parametrize("rate", [-0.33, 0.33])
def test_trackers_follow_a_moving_user(make, radio, name, rate):
    """The user reaches the next beam, which the last report does not show as the best."""
    array, p = radio.array, make(name)
    start = 0.1 * np.sign(rate)  # next to the beam centre at 0.0625, and then to 0.1875
    reports = moving(array, start, rate)
    rsrp, mask = history(reports)
    u = start + rate * 0.174
    u /= np.sqrt(1 + u * u)
    best = ROW_1 + int(np.argmin(np.abs(codebook.beam_directions(array)[0][:16] - u)))
    mean, std = p.predict(rsrp, mask, np.array([0.174]))
    assert mean[0].argmax() == best
    assert best != max(reports[-1], key=reports[-1].get)
    assert ((std >= 0.5) & (std <= 15)).all() and np.isfinite(mean).all()


# Bayesian tracker -----------------------------------------------------------------------

def test_bayes_finds_angle_and_rate(make, radio):
    p = make("bayes", memory_s=10.0)
    for start, rate in ((0.1, 0.33), (-0.3, -0.2), (0.05, 0.0), (0.5, 1.2)):
        rsrp, mask = history(moving(radio.array, start, rate))
        angle, speed = p.state(rsrp, mask)
        assert angle[0] == pytest.approx(start / np.sqrt(1 + start**2), abs=0.02)
        assert speed[0] == pytest.approx(rate, abs=0.1)


def test_probabilities_of_a_report_add_up(make):
    """For each angle, one of all possible reports takes place."""
    table = np.exp(make("bayes").table)
    assert table.reshape(-1, table.shape[-1]).sum(axis=0) == pytest.approx(1, abs=1e-5)


def test_bayes_ignores_one_wrong_report(make, radio):
    reports = moving(radio.array, 0.1, 0.2)
    rsrp, mask = history(reports)
    right, _ = make("bayes").state(rsrp, mask)
    reports[4] = reports_of_angle(radio.array, -0.7)  # a reflection far away
    rsrp, mask = history(reports)
    with_error, _ = make("bayes").state(rsrp, mask)
    assert with_error[0] == pytest.approx(right[0], abs=0.02)
    # The Kalman filter moves more than one step of the grid
    k = make("kalman")
    before, after = (k.track(*k.angle(*history(r)))[0][0, 0]
                     for r in (moving(radio.array, 0.1, 0.2), reports))
    assert abs(after - before) > 0.01 >= abs(with_error[0] - right[0])


def test_bayes_keeps_a_strong_reflection(make, radio):
    """A beam that was measured stronger than the codebook explains stays strong for a while."""
    reports = moving(radio.array, 0.05, 0.0)
    own = max(reports[-1], key=reports[-1].get)
    other = own + 1 if own % 2 == 0 else own - 1
    plain, _ = make("bayes").predict(*history(reports), np.array([0.014]))
    for r in reports[-1:]:
        r[other] = r[own] - 1
    kept, _ = make("bayes").predict(*history(reports), np.array([0.014]))
    assert kept[0, other] > plain[0, other] + 3


def test_bayes_needs_pairs_of_columns(make, radio, configs):
    settings = load_predictor(configs / "predictor" / "bayes.yaml")
    for change in ({"measurement": replace(radio.measurement, search="exhaustive")},
                   {"array": load_radio(configs / "radio" / "array_32x2.yaml").array}):
        with pytest.raises(ValueError, match="two columns"):
            create(settings, replace(radio, **change))


# Interface ------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["last_best", "kalman", "bayes"])
def test_forecast_records(make, radio, name):
    """Two forecasts: 14 ms and 34 ms after the decision, equal to the batch calculation."""
    reports, p = moving(radio.array, 0.1, 0.33), make(name)
    searches = []
    for step, values in enumerate(reports):
        beams = np.array(sorted(values, key=lambda b: -values[b]))
        report = BeamReport(1280 * step, beams, np.array([values[b] for b in beams]))
        searches.append(Search(1280 * step, 16, None, report))
    decided = 1280 * 7 + 480                            # 60 ms after the last measurement
    o = observe(p.radio, 7, decided, searches, 24)
    first, reserve = p.forecast(o)
    assert (first.created_slot, first.target_slot) == (decided, decided + 112)
    assert reserve.target_slot == decided + 272 and first.trajectory_id == 7
    assert first.model_id == name and first.inference_us == 1000
    rsrp, mask = history(reports)
    for f, horizon in ((first, 0.074), (reserve, 0.094)):
        mean, std = p.predict(rsrp, mask, np.array([horizon]))
        assert f.mean_dbm == pytest.approx(mean[0], abs=1e-4)
        assert f.std_db == pytest.approx(std[0], abs=1e-4)


@pytest.mark.parametrize("name", ["last_best", "kalman", "bayes"])
def test_samples_do_not_influence_each_other(make, radio, name):
    p = make(name)
    parts = [history(moving(radio.array, s, r)) for s, r in ((0.1, 0.3), (-0.4, 0.1), (0.3, -1))]
    horizon = np.array([0.014, 0.174, 0.094])
    rsrp, mask = (np.concatenate([part[i] for part in parts]) for i in (0, 1))
    together = p.predict(rsrp, mask, horizon)
    for i, part in enumerate(parts):
        alone = p.predict(*part, horizon[i:i + 1])
        for a, b in zip(together, alone, strict=True):
            assert a[i] == pytest.approx(b[0], abs=1e-3)


def test_gru_needs_weights(radio, configs):
    with pytest.raises(ValueError, match="weights"):
        create(load_predictor(configs / "predictor" / "gru.yaml"), radio)


# Lost reports (CC11) --------------------------------------------------------------------

@pytest.mark.parametrize("name", ["last_best", "kalman", "bayes"])
def test_lost_newest_report(make, radio, name):
    """The forecast equals one from the last report that arrived, and is less certain."""
    predictor, (rsrp, mask) = make(name), history(moving(radio.array, 0.1, 0.3))
    lost_rsrp, lost_mask = rsrp.copy(), mask.copy()
    lost_rsrp[:, -1], lost_mask[:, -1] = 0, False
    mean, std = predictor.predict(lost_rsrp, lost_mask, np.array([0.014]))
    assert np.isfinite(mean).all() and np.isfinite(std).all()
    earlier = [np.concatenate([np.zeros_like(a[:, :1]), a[:, :-1]], axis=1) for a in (rsrp, mask)]
    expected = predictor.predict(*earlier, np.array([0.014 + 0.16]))
    np.testing.assert_allclose(mean, expected[0], atol=1e-3)
    np.testing.assert_allclose(std, expected[1], atol=1e-3)
    assert std.mean() > predictor.predict(rsrp, mask, np.array([0.014]))[1].mean()


def test_bayes_ignores_a_lost_report_in_between(make, radio):
    tracker, (rsrp, mask) = make("bayes"), history(moving(radio.array, 0.1, 0.3))
    rsrp[:, 4], mask[:, 4] = 0, False
    angle, _ = tracker.state(rsrp, mask)
    assert angle[0] == pytest.approx(0.1, abs=0.03)


@pytest.mark.parametrize("name", ["last_best", "kalman", "bayes"])
def test_history_without_any_report(make, name):
    """Either the values are refused as a forecast, or no beam is better than another."""
    mean, _ = make(name).predict(np.zeros((1, 8, 64)), np.zeros((1, 8, 64), bool),
                                 np.array([0.014]))
    assert not np.isfinite(mean).all() or np.ptp(mean) == 0


def test_bayes_reuses_a_history_correctly(make, radio):
    """The same history again, another one, and the first one once more."""
    used = make("bayes")
    a, b = (history(moving(radio.array, start, 0.3)) for start in (0.1, -0.4))
    for rsrp, mask in (a, a, b, a):
        for horizon in (0.014, 0.034):
            inputs = (np.repeat(rsrp, 2, 0), np.repeat(mask, 2, 0), np.array([horizon, 0.1]))
            for own, fresh in zip(used.predict(*inputs), make("bayes").predict(*inputs),
                                  strict=True):
                np.testing.assert_array_equal(own, fresh)

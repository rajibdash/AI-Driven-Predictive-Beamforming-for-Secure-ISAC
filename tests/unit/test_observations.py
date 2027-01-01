# Author: Rajib Dash
"""Beam measurement and report (docs/specs/measurement.md, Measured value)."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.observations import BeamMeasurement, quantize
from secure_isac.radio import codebook

from ..examples import trajectory


@pytest.fixture(scope="module")
def radio(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml").radio


def with_settings(radio, **values):
    return replace(radio, measurement=replace(radio.measurement, **values))


@pytest.mark.parametrize("measured, reported", [
    ([-80.4, -81.3, -83.5, -110.3], [-80.5, -81.5, -83.5, -109.5]),  # 0, 1, and 14 steps
    ([-80.0, -81.9, -82.1, -109.9], [-79.5, -80.5, -82.5, -108.5]),
    ([-80.9, -80.9], [-80.5, -81.5]),                          # equal beams look 1 dB apart
    ([-80.0, -110.5, -139.0, -140.0], [-79.5, -109.5, -109.5, -109.5]),  # 30 dB or more
    ([-44.1, -45.0], [-44.5, -45.5]),
    ([-44.0, -45.9], [-44, -45]), ([-40.0, -43.0], [-44, -47]),  # upper end of the range
    ([-140.0, -140.0], [-139.5, -140]),                        # lower end of the range
    ([-138.0, -145.0, -150.0], [-137.5, -140, -140]), ([-143.0, -143.0], [-140, -140])])
def test_quantized_report(radio, measured, reported):
    assert quantize(radio.measurement, measured) == pytest.approx(reported)


def measurement(radio, sinr, wide=None, error_db=0.0, seed=1):
    """A measurement over a trajectory whose SINR does not change."""
    path = trajectory(np.tile(sinr, (400, 1)), wide_sinr_db=wide)
    return BeamMeasurement(with_settings(radio, error_db=error_db), path,
                           np.random.default_rng(seed))


def test_hierarchical_search_follows_the_best_wide_beam(radio):
    sinr = np.arange(64) / 10.0        # the best narrow beam of all is 63
    wide = np.zeros((400, 8))
    wide[:, 2] = 5                     # but the best wide beam is 2, with columns 4 and 5
    search = measurement(radio, sinr, wide).search(0)
    assert search.symbols == 8  # round 1 is an SSB
    assert search.wide.beams[0] == 2 and len(search.wide.beams) == 4
    assert set(search.narrow.beams) <= set(codebook.narrow_beams(radio.array, 2))
    assert list(search.narrow.beams) == [53, 52, 37, 36]       # strongest first


def test_exhaustive_search_measures_all_beams(radio):
    radio = with_settings(radio, search="exhaustive")
    search = measurement(radio, np.arange(64) / 10.0).search(160)
    assert search.symbols == 64 and search.wide is None
    assert list(search.narrow.beams) == [63, 62, 61, 60]
    assert search.narrow.slot == 160


@pytest.mark.parametrize("method, wide, narrow", [("hierarchical", 8, 8), ("exhaustive", 0, 64)])
def test_full_input_variant(radio, method, wide, narrow):
    search = measurement(with_settings(radio, report_all=True, search=method),
                         np.arange(64) / 10.0).search(0)
    assert len(search.narrow.beams) == narrow
    assert (0 if search.wide is None else len(search.wide.beams)) == wide


def test_report_is_sinr_minus_noise(radio):
    sinr = np.full(64, -20.0)
    sinr[7] = 13.0
    report = measurement(with_settings(radio, search="exhaustive"), sinr).search(0).narrow
    assert report.beams[0] == 7 and report.rsrp_dbm[0] == -99.5  # from 13 - 113


def test_measurement_error(radio):
    """Normal, 1 dB, and independent per beam and time."""
    radio = with_settings(radio, search="exhaustive", report_all=True,
                          strongest_step_db=1e-6, other_step_db=1e-6, other_range_db=1e3)
    sinr = np.full(64, 0.0)
    m = measurement(radio, sinr, error_db=1.0)
    values = np.zeros((100, 64))
    for i in range(100):
        report = m.search(i * 160).narrow
        values[i, report.beams] = report.rsrp_dbm + 113
    assert values.mean() == pytest.approx(0, abs=0.05)
    assert values.std() == pytest.approx(1, abs=0.04)
    assert abs(np.corrcoef(values[:-1].ravel(), values[1:].ravel())[0, 1]) < 0.05
    assert abs(np.corrcoef(values[:, :-1].ravel(), values[:, 1:].ravel())[0, 1]) < 0.05


def test_error_does_not_depend_on_what_was_measured_before(radio):
    """All policies and periods see the same error at the same time."""
    sinr, one = np.zeros(64), None
    for earlier in ([], [0, 160, 320]):
        m = measurement(radio, sinr, error_db=1.0, seed=5)
        for slot in earlier:
            m.search(slot)
            m.ssb(slot)
        report = m.search(1280)
        if one is not None:
            assert (one.narrow.beams == report.narrow.beams).all()
            assert (one.narrow.rsrp_dbm == report.narrow.rsrp_dbm).all()
        one = report


def test_ssb_reports_all_wide_beams(radio):
    wide = np.tile(np.arange(8) * 3.0, (400, 1))
    report = measurement(radio, np.zeros(64), wide).ssb(160)
    assert list(report.beams) == [7, 6, 5, 4, 3, 2, 1, 0]
    assert report.rsrp_dbm[0] == -91.5


def test_measurement_only_at_ssb_times(radio):
    m = measurement(radio, np.zeros(64))
    with pytest.raises(ValueError, match="slot 40"):
        m.search(40)
    with pytest.raises(ValueError, match="slot 16000"):  # the trajectory ends at slot 15960
        m.search(16_000)
    for value in (m.search(0).narrow.beams, m.search(0).narrow.rsrp_dbm):
        with pytest.raises(ValueError, match="read-only"):
            value[0] = 1


def test_error_of_wide_beams(radio):
    """The same 1 dB deviation as for narrow beams."""
    radio = with_settings(radio, strongest_step_db=1e-6, other_step_db=1e-6, other_range_db=1e3)
    m = measurement(radio, np.zeros(64), error_db=1.0)
    values = np.array([m.ssb(i * 160).rsrp_dbm + 113 for i in range(100)])
    assert values.mean() == pytest.approx(0, abs=0.12)
    assert values.std() == pytest.approx(1, abs=0.1)


# Extra measurements (docs/specs/policy.md, extended setting) ------------------------------

def test_probe_sees_the_channel_at_its_own_time(radio):
    """Slot 185 lies between the steps of slots 160 and 200. The later one is the future."""
    # 0.1 dB more with each step, always in the middle of an interval of the report
    sinr = np.full((400, 64), 0.05) + np.arange(400)[:, None] / 10
    settings = with_settings(radio, error_db=0.0, strongest_step_db=0.1)
    measured = BeamMeasurement(settings, trajectory(sinr), np.random.default_rng(1))
    assert measured.probe(160, 185, [3, 4]).rsrp_dbm[0] == pytest.approx(-113 + 0.45)
    assert measured.probe(160, 200, [3, 4]).rsrp_dbm[0] == pytest.approx(-113 + 0.55)
    result = measured.extra_search(160, 185)
    assert (result.slot, result.symbols, result.narrow.slot) == (185, 16, 185)


@pytest.mark.parametrize("decided, slot", [(160, 159), (160, 320), (165, 185)])
def test_extra_measurement_belongs_to_one_decision(radio, decided, slot):
    with pytest.raises(ValueError, match="no extra beam"):
        measurement(radio, np.zeros(64)).probe(decided, slot, [1])


def test_errors_of_extra_measurements(radio):
    """1 dB, independent of the regular ones, and different for each beam and decision."""
    settings = dict(strongest_step_db=1e-6, other_step_db=1e-6)
    path = trajectory(np.zeros((4000, 64)))
    m = BeamMeasurement(with_settings(radio, report_all=True, search="exhaustive", **settings),
                        path, np.random.default_rng(2))

    def values(report):
        result = np.empty(64)
        result[report.beams] = report.rsrp_dbm + 113
        return result
    slots = range(0, 160_000, 160)
    extra = np.array([values(m.probe(s, s + 25, np.arange(64))) for s in slots])
    regular = np.array([values(m.search(s).narrow) for s in slots])
    assert extra.std() == pytest.approx(1, abs=0.02)
    both = np.corrcoef(np.concatenate([extra, regular], axis=1), rowvar=False)
    assert np.abs(both - np.eye(128)).max() < 0.2
    # The wide and the narrow beams of an extra search do not share an error either
    wide = np.array([m._extra_values(s, s + 25)[0][:8] + 113 for s in slots])
    assert np.abs(np.corrcoef(np.concatenate([wide, extra], 1), rowvar=False)[:8, 8:]).max() < 0.2

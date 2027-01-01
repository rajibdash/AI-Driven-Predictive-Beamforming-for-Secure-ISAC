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
    ([-80.4, -81.3, -83.5, -110.9], [-80, -80, -84, -110]),    # steps of 1 dB and 2 dB
    ([-80.4, -81.5, -82.3, -111.0], [-80, -82, -82, -110]),
    ([-80.0, -115.0, -139.0, -140.0], [-80, -110, -110, -110]),  # at most 30 dB below
    ([-40.0, -41.9], [-44, -46]),                              # upper end of the range
    ([-138.0, -145.0, -150.0], [-138, -140, -140]),            # lower end of the range
    ([-143.0, -143.0], [-140, -140])])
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
    assert search.symbols == 16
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
    assert report.beams[0] == 7 and report.rsrp_dbm[0] == -100  # 13 - 113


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
    assert report.rsrp_dbm[0] == -92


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

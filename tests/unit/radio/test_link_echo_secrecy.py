#!/usr/bin/env python3
# Author: Rajib Dash
"""Properties of the link, echo, and secrecy functions that hold for all values."""
import math

import numpy as np
import pytest

from secure_isac.radio import codebook, echo, energy, link, secrecy


def test_nlos_loss_is_never_below_los(h3):
    distance = np.geomspace(1, 1000, 200)
    los, nlos = (link.path_loss_db(h3.scenario.channel, s, distance, 28) for s in ("LOS", "NLOS"))
    assert (nlos >= los).all()
    assert nlos[0] == los[0]    # close to the site, LOS is the higher formula
    assert nlos[-1] > los[-1]


def test_one_path_equals_the_link_equation(h3):
    """A single path must give K - path loss + gain of each beam."""
    found = link.path_sinr_db(h3.radio.array, 132.0, [123.8], [0.2], [0.26])
    expected = 132.0 - 123.8 + 10 * np.log10(codebook.beam_gain(h3.radio.array, 0.2, 0.26))
    np.testing.assert_allclose(found, expected)


def test_powers_of_paths_are_added(h3):
    array = h3.radio.array
    one = link.path_sinr_db(array, 132.0, [120.0], [0.2], [0.26])
    two = link.path_sinr_db(array, 132.0, [120.0, 120.0], [0.2, 0.2], [0.26, 0.26])
    np.testing.assert_allclose(two - one, 10 * math.log10(2))


def test_paths_of_many_times_at_once(h3):
    rng = np.random.default_rng(4)
    path_loss, u_h, u_v = rng.uniform(100, 130, (5, 7)), *rng.uniform(-1, 1, (2, 5, 7))
    together = link.path_sinr_db(h3.radio.array, 132.0, path_loss, u_h, u_v)
    assert together.shape == (5, 64)
    for i in range(5):
        single = link.path_sinr_db(h3.radio.array, 132.0, path_loss[i], u_h[i], u_v[i])
        np.testing.assert_allclose(together[i], single)


def test_interference_lowers_sinr():
    assert link.sinr_db(-70, -78) == pytest.approx(8)
    assert link.sinr_db(-70, -78, -math.inf) == pytest.approx(8)
    assert link.sinr_db(-70, -78, -78) == pytest.approx(8 - 10 * math.log10(2))


def test_data_rate(h3):
    carrier = h3.radio.carrier
    assert link.spectral_efficiency(0, carrier) == 1                     # 0 dB gives 1 bit/s/Hz
    assert link.spectral_efficiency(60, carrier) == 7.4
    assert (np.diff(link.spectral_efficiency(np.arange(-20, 22), carrier)) > 0).all()


def test_rsrp(h3):  # docs/specs/measurement.md, Measured value
    assert link.rsrp_dbm(8.2, h3.radio.measurement) == pytest.approx(-104.8)


def test_echo_loses_12_db_per_doubled_distance(h3):
    near, far = echo.echo_power_dbm(h3.radio, h3.sensing, np.array([100, 200]))
    assert near - far == pytest.approx(40 * math.log10(2))


def test_clutter_limits_a_strong_echo(h3):
    assert echo.sinr_db(h3.radio, h3.sensing, 0.0) == pytest.approx(30, abs=1e-3)


def test_angle_bound_grows_to_the_side():
    assert echo.angle_bound_deg(20, 16, 60) == pytest.approx(2 * echo.angle_bound_deg(20, 16))


def test_angle_bound_with_two_channels():
    """With N = 2 and 0 dB, the bound is sqrt(6 / (1 x (4 - 1))) / pi radians."""
    assert echo.angle_bound_deg(0, 2) == pytest.approx(math.degrees(math.sqrt(2) / math.pi))


def test_detection_without_echo_is_the_false_alarm():
    assert echo.detection_probability(-np.inf, 1e-6) == pytest.approx(1e-6)


def test_energy_is_proportional(h3):
    assert energy.transmission_mj(h3.radio, 20) == pytest.approx(
        20 * energy.transmission_mj(h3.radio, 1))


class TestSecrecy:
    """The closed formula is compared with simulated fading."""

    @pytest.fixture
    def limits(self, h3):
        return h3.policies[0].secrecy

    def test_outage_equals_simulated_fading(self, h3, limits):
        fading = np.random.default_rng(5).exponential(size=400_000)
        for user_db, eve_db in ((8.2, -0.3), (8.2, 5.0), (30.0, 14.0), (1.0, -10.0)):
            user = link.spectral_efficiency(user_db, h3.radio.carrier)
            rate = user - np.log2(1 + fading * 10 ** (eve_db / 10))
            simulated = (rate < limits.min_rate).mean()
            found = secrecy.outage(user_db, eve_db, limits, h3.radio.carrier)
            assert found == pytest.approx(simulated, abs=0.003)

    def test_outage_is_certain_below_the_minimum_rate(self, h3, limits):
        assert secrecy.outage(-3.0, -50.0, limits, h3.radio.carrier) == 1

    def test_one_eavesdropper_sinr_per_sample(self, h3, limits):
        normals, eve = np.array([-1.0, 0.0, 1.0]), np.array([-5.0, 0.0, 5.0])
        found = secrecy.mean_outage(10.0, 2.0, normals, eve, limits, h3.radio.carrier)
        single = [secrecy.outage(10 + 2 * z, x, limits, h3.radio.carrier)
                  for z, x in zip(normals, eve, strict=True)]
        assert found == pytest.approx(np.mean(single))

    def test_outage_falls_with_a_better_user(self, h3, limits):
        """The table of the secrecy test relies on this (docs/specs/policy.md)."""
        normals = np.random.default_rng(6).normal(size=256)
        means = np.linspace(-10, 40, 101)
        for std in (0.5, 3.0, 15.0):
            found = secrecy.mean_outage(means, np.full(101, std), normals, 0.0, limits,
                                        h3.radio.carrier)
            assert (np.diff(found) <= 1e-12).all()

    def test_limit_is_met_and_not_exceeded(self, h3, limits):
        normals = np.random.default_rng(7).normal(size=256)
        args = (normals, limits, h3.radio.carrier)
        highest = secrecy.highest_eavesdropper_sinr_db(12.0, 2.0, *args)
        at, above = (secrecy.mean_outage(12.0, 2.0, normals, highest + d, *args[1:])
                     for d in (0, 1e-3))
        assert at <= limits.max_outage < above

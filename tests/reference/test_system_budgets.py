# Author: Rajib Dash
"""The tables of docs/system-budgets.md, typed here and not taken from the code.

The release criterion of v0.1 is an agreement within 0.1 dB.
"""
import math

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.radio import codebook, echo, energy, link, secrecy

DB = 0.1  # accepted difference in dB


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h3_sensing.yaml")


def loss(e, state, distance):
    return link.path_loss_db(e.scenario.channel, state, distance, e.radio.carrier.frequency_ghz)


def received(e, state, distance, station_gain_dbi=None, device_gain_dbi=None):
    """Received power in dBm. Without given gains, both ends are aligned."""
    station = codebook.peak_gain_dbi(e.radio.array)
    device = link.device_gain_dbi(e.radio)
    return (e.radio.link.transmit_power_dbm + (station_gain_dbi or station)
            + (device_gain_dbi or device) - e.radio.link.losses_db - loss(e, state, distance))


def noise(e):
    return link.noise_power_dbm(e.radio.carrier, e.radio.link.device_noise_figure_db)


def neighbours(e, state, distance):
    """Two cells, active half of the time, with 5 dBi at each end, 400 m from the site."""
    return received(e, state, 400 - distance, 5, 5)  # 2 cells x 0.5


def test_assumed_values(e):
    array, power = e.radio.array, e.radio.link.transmit_power_dbm
    assert power + codebook.peak_gain_dbi(array) == pytest.approx(53.1, abs=DB)
    assert link.device_gain_dbi(e.radio) == pytest.approx(11.0, abs=DB)
    assert noise(e) == pytest.approx(-78.0, abs=DB)


LINKS = [("LOS", 100, 103.3, 28.7, 7.40, 7.40, 6.24), ("LOS", 200, 109.7, 22.4, 7.40, 6.46, 4.20),
         ("NLOS", 100, 123.8, 8.2, 2.94, 2.12, 0.74), ("NLOS", 200, 134.5, -2.4, 0.66, 0.37, 0.08)]


@pytest.mark.parametrize("state, distance, path_loss, sinr, aligned, minus_3, minus_10", LINKS)
def test_communication_link(e, state, distance, path_loss, sinr, aligned, minus_3, minus_10):
    assert loss(e, state, distance) == pytest.approx(path_loss, abs=DB)
    found = link.sinr_db(received(e, state, distance), noise(e), neighbours(e, "NLOS", distance))
    assert found == pytest.approx(sinr, abs=DB)
    for lost, rate in ((0, aligned), (3, minus_3), (10, minus_10)):
        efficiency = link.spectral_efficiency(found - lost, e.radio.carrier)
        assert efficiency == pytest.approx(rate, abs=0.015)


def test_constant_of_the_scenario(e):
    """K in docs/specs/scenario.md stands for power, gains, losses, and noise together."""
    assert link.aligned_constant_db(e.radio) == pytest.approx(
        e.scenario.channel.aligned_constant_db, abs=DB)


def test_noise_per_resource_element(e):  # docs/specs/measurement.md
    carrier = e.radio.carrier
    elements = carrier.bandwidth_mhz * 1000 / carrier.subcarrier_spacing_khz
    assert noise(e) - 10 * math.log10(elements) == pytest.approx(
        e.radio.measurement.noise_dbm_per_re, abs=0.3)


@pytest.mark.parametrize("state, distance, average, collision_nlos, collision_los", [
    ("LOS", 100, 28.7, 28.6, 15.8), ("LOS", 200, 22.4, 21.8, 5.9),
    ("NLOS", 100, 8.2, 8.1, -4.7), ("NLOS", 200, -2.4, -3.0, -18.9)])
def test_neighbouring_cells(e, state, distance, average, collision_nlos, collision_los):
    signal = received(e, state, distance)
    assert link.sinr_db(signal, noise(e), neighbours(e, "NLOS", distance)) == pytest.approx(
        average, abs=DB)
    for other, expected in (("NLOS", collision_nlos), ("LOS", collision_los)):
        # The neighbour points at the user, but the device points at its own base station.
        interference = received(e, other, 400 - distance, device_gain_dbi=5)
        assert link.sinr_db(signal, noise(e), interference) == pytest.approx(expected, abs=DB)


@pytest.mark.parametrize("angle, los, nlos", [
    (0, 6.0, 3.6), (10, 14.2, 6.5), (20, 18.5, 7.0), (None, 27.7, 7.2)])
def test_separate_sensing_stream(e, angle, los, nlos):
    alpha = 0.8  # share of the power for the user
    for state, expected in (("LOS", los), ("NLOS", nlos)):
        full = received(e, state, 100)
        stream = -math.inf  # known and cancelled
        if angle is not None:
            gain = codebook.pattern(8, math.sin(math.radians(angle)))
            stream = full + 10 * math.log10((1 - alpha) * gain)
        found = link.sinr_db(full + 10 * math.log10(alpha), noise(e), stream)
        assert found == pytest.approx(expected, abs=DB)


@pytest.mark.parametrize("distance, power, before, after, with_clutter", [
    (50, -64.2, 13.2, 66.2, 30.0), (100, -76.3, 1.2, 54.2, 30.0), (200, -88.3, -10.8, 42.2, 29.7)])
def test_echo(e, distance, power, before, after, with_clutter):
    found = echo.echo_power_dbm(e.radio, e.sensing, distance)
    assert found == pytest.approx(power, abs=DB)
    gain = echo.processing_gain_db(e.radio, e.sensing)
    assert gain == pytest.approx(53, abs=DB)
    unlimited = echo.sinr_without_clutter_db(e.radio, e.sensing, found)
    assert unlimited - gain == pytest.approx(before, abs=DB)
    assert unlimited == pytest.approx(after, abs=DB)
    final = echo.sinr_db(e.radio, e.sensing, found)
    assert final == pytest.approx(with_clutter, abs=DB)
    assert echo.angle_bound_deg(final, 8) == pytest.approx(0.18, abs=0.01)


def test_angle_bound():  # cross-layer-model.md, specs/sensing.md
    assert echo.angle_bound_deg(30, 32) == pytest.approx(0.04, abs=0.005)
    for sinr, bound in ((30, 0.09), (20, 0.28), (13, 0.63)):
        assert echo.angle_bound_deg(sinr, 16) == pytest.approx(bound, abs=0.005)


def test_detection(e):  # specs/sensing.md, Echo SINR classes
    false_alarm = e.sensing.echo.false_alarm_probability
    assert echo.detection_probability(20, false_alarm) == pytest.approx(0.87, abs=0.005)
    assert echo.detection_probability(13, false_alarm) == pytest.approx(0.52, abs=0.005)


def test_pointing():
    for elements, lost in ((8, 0.6), (16, 2.7), (32, 14.6)):
        gain = codebook.pattern(elements, math.sin(math.radians(3)))
        assert -10 * math.log10(gain) == pytest.approx(lost, abs=DB)
        between = codebook.pattern(elements, 1 / elements)  # halfway between two beams
        assert -10 * math.log10(between) == pytest.approx(3.9, abs=DB)


@pytest.mark.parametrize("beams, slow, fast", [
    (64, 2.9, 11.4), (16, 0.7, 2.9), (12, 0.5, 2.1), (8, 0.4, 1.4)])
def test_share_of_time(e, beams, slow, fast):
    for period, expected in ((20, slow), (5, fast)):
        share = beams * e.radio.carrier.symbol_ms / period
        assert 100 * share == pytest.approx(expected, abs=0.05)


@pytest.mark.parametrize("symbols, period, share", [
    (64, 20, 3.85), (64, 160, 0.48), (16, 20, 0.96), (56, 10, 6.7), (56, 80, 0.84)])
def test_share_of_downlink_symbols(e, symbols, period, share):
    assert 100 * link.downlink_share(e.radio.carrier, symbols, period) == pytest.approx(
        share, abs=0.05 if share == 6.7 else 0.005)


def test_energy(e):
    radio = e.radio
    assert energy.transmission_mj(radio, 1) == pytest.approx(0.045, abs=5e-4)
    assert energy.transmission_mj(radio, 64 - 12) == pytest.approx(2.3, abs=0.05)
    assert energy.transmission_mj(radio, 16 - 12) == pytest.approx(0.18, abs=0.005)
    assert energy.transmission_mj(radio, e.sensing.symbols) == pytest.approx(2.5, abs=0.05)
    assert energy.inference_mj(radio, 1000) == pytest.approx(10)
    assert energy.inference_mj(radio, 1000, users=64) == pytest.approx(0.16, abs=0.005)


@pytest.mark.parametrize("sinr, limits", [
    (28.7, (14.4, 14.4, 14.4, 14.4)), (22.4, (14.4, 14.1, 13.4, 12.6)),
    (8.2, (-0.3, -0.6, -1.6, -3.5)), (-2.4, (None, None, None, None))])
def test_highest_eavesdropper_sinr(e, sinr, limits):
    for std, expected in enumerate(limits):
        found = secrecy.highest_eavesdropper_sinr_db(
            sinr, std, normal_values(), e.policies[0].secrecy, e.radio.carrier)
        if expected is None:
            assert found == -math.inf
        else:
            assert found == pytest.approx(expected, abs=DB)


def test_outage_if_the_error_is_ignored(e):  # cross-layer-model.md, Security
    limits, carrier = e.policies[0].secrecy, e.radio.carrier
    eavesdropper = secrecy.highest_eavesdropper_sinr_db(8.2, 0, normal_values(), limits, carrier)
    real = secrecy.mean_outage(8.2, 3, normal_values(), eavesdropper, limits, carrier)
    assert real == pytest.approx(0.133, abs=0.002)


def normal_values(number=20_001):
    """Equally likely values of a normal distribution, so that the mean is an integral."""
    z = np.linspace(-8, 8, 200_001)
    density = np.exp(-z**2 / 2)
    cumulative = np.cumsum(density) / density.sum()
    return np.interp((np.arange(number) + 0.5) / number, cumulative, z)

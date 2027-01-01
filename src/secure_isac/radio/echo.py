#!/usr/bin/env python3
# Author: Rajib Dash
"""Echo of a target at the base station (docs/system-budgets.md, docs/specs/sensing.md).

v1.0 does not simulate echoes. These functions show which errors are realistic.
"""
import math

import numpy as np

from .. import config
from . import codebook, link

LIGHT_SPEED = 299_792_458  # m/s


def echo_power_dbm(radio: config.Radio, sensing: config.Sensing, distance_m):
    """Received power of the echo, with aligned beams for sending and receiving."""
    wavelength = LIGHT_SPEED / (radio.carrier.frequency_ghz * 1e9)
    return (radio.link.transmit_power_dbm + 2 * codebook.peak_gain_dbi(radio.array)
            + 20 * math.log10(wavelength) + sensing.echo.cross_section_dbsm
            - 30 * math.log10(4 * math.pi) - 40 * np.log10(distance_m) - radio.link.losses_db)


def processing_gain_db(radio: config.Radio, sensing: config.Sensing):
    """Gain from adding all symbols of one update: bandwidth x time."""
    time_s = sensing.symbols * radio.carrier.symbol_ms / 1000
    return 10 * math.log10(radio.carrier.bandwidth_mhz * 1e6 * time_s)


def sinr_without_clutter_db(radio: config.Radio, sensing: config.Sensing, power_dbm):
    """Echo SINR after processing, limited by noise and the own transmission."""
    noise = link.noise_power_dbm(radio.carrier, radio.link.station_noise_figure_db)
    own_transmission = radio.link.transmit_power_dbm - sensing.echo.isolation_db
    return (link.sinr_db(power_dbm, noise, own_transmission)
            + processing_gain_db(radio, sensing))


def sinr_db(radio: config.Radio, sensing: config.Sensing, power_dbm):
    """Echo SINR after processing, with the clutter that is left.

    Processing raises clutter as much as the echo, so clutter sets an upper limit.
    """
    e = sensing.echo
    limit = e.clutter_suppression_db - e.clutter_above_target_db
    unlimited = sinr_without_clutter_db(radio, sensing, power_dbm)
    return -10 * np.log10(10 ** (-unlimited / 10) + 10 ** (-limit / 10))


def angle_bound_deg(sinr, elements, angle_deg=0.0):
    """Lowest possible angle error (Cramer-Rao bound) for one target.

    elements is the number of receive channels, half a wavelength apart.
    """
    linear = 10 ** (np.asarray(sinr) / 10)
    bound = np.sqrt(6 / (linear * (elements**2 - 1))) / (math.pi * np.cos(np.radians(angle_deg)))
    return np.degrees(bound)


def detection_probability(sinr, false_alarm_probability):
    """Probability of detecting a target whose reflection changes at each update (Swerling 1)."""
    return false_alarm_probability ** (1 / (1 + 10 ** (np.asarray(sinr) / 10)))

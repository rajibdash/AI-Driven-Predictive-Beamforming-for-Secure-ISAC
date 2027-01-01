#!/usr/bin/env python3
# Author: Rajib Dash
"""Path loss, SINR, and data rate (docs/specs/scenario.md, docs/system-budgets.md).

Powers are in dBm over the whole bandwidth. Functions accept single values and arrays.
"""
import math

import numpy as np

from .. import config
from . import codebook

THERMAL_NOISE_DBM_PER_HZ = -174


def path_loss_db(channel: config.Channel, propagation, distance_m, frequency_ghz):
    """Mean path loss of TR 38.901 urban micro, without shadowing.

    distance_m is the length of the path in three dimensions. The loss without line of
    sight is never below the loss with it.
    """
    def one_state(state):
        return (state.intercept_db + state.distance_slope * np.log10(distance_m)
                + state.frequency_slope * math.log10(frequency_ghz))

    los = one_state(channel.los)
    return los if propagation == "LOS" else np.maximum(one_state(channel.nlos), los)


def noise_power_dbm(carrier: config.Carrier, noise_figure_db):
    """Noise power of a receiver over the whole bandwidth."""
    return (THERMAL_NOISE_DBM_PER_HZ + 10 * math.log10(carrier.bandwidth_mhz * 1e6)
            + noise_figure_db)


def device_gain_dbi(radio: config.Radio):
    """Gain of the aligned device antenna."""
    return 10 * math.log10(radio.link.device_elements) + radio.array.element_gain_dbi


def aligned_constant_db(radio: config.Radio):
    """SINR of an aligned beam plus its path loss, without interference.

    The specification rounds this value to K = 132.0 dB, and the simulation uses K.
    """
    return (radio.link.transmit_power_dbm + codebook.peak_gain_dbi(radio.array)
            + device_gain_dbi(radio) - radio.link.losses_db
            - noise_power_dbm(radio.carrier, radio.link.device_noise_figure_db))


def sinr_db(signal_dbm, noise_dbm, *interference_dbm):
    """Signal over the sum of noise and interference."""
    unwanted = sum(10 ** (np.asarray(p) / 10) for p in (noise_dbm, *interference_dbm))
    return signal_dbm - 10 * np.log10(unwanted)


def path_sinr_db(array: config.Array, aligned_constant_db, path_loss, u_h, u_v):
    """SINR of all narrow beams over several paths.

    The last dimension of path_loss, u_h, and u_v is the path. The result has the beam
    there. RSRP is a mean over 400 MHz, so the powers are added without phase.
    """
    return _sum_of_paths_db(aligned_constant_db, path_loss, codebook.beam_gain(array, u_h, u_v))


def wide_path_sinr_db(array: config.Array, aligned_constant_db, path_loss, u_h, u_v):
    """The same for the wide SSB beams, which share the power over fewer elements."""
    return _sum_of_paths_db(aligned_constant_db, path_loss,
                            codebook.wide_beam_gain(array, u_h, u_v))


def _sum_of_paths_db(aligned_constant_db, path_loss, gain):
    """SINR of each beam. gain has the path before the beam as its last dimensions."""
    power = 10 ** ((aligned_constant_db - np.asarray(path_loss)) / 10)
    return 10 * np.log10((power[..., None] * gain).sum(axis=-2))


def spectral_efficiency(sinr, carrier: config.Carrier):
    """Data rate in bit/s/Hz: Shannon formula, limited by the highest MCS."""
    return np.minimum(np.log2(1 + 10 ** (np.asarray(sinr) / 10)), carrier.max_spectral_efficiency)


def rsrp_dbm(sinr, measurement: config.Measurement):
    """RSRP per resource element that belongs to a SINR."""
    return sinr + measurement.noise_dbm_per_re


def downlink_share(carrier: config.Carrier, symbols, period_ms):
    """Share of the downlink symbols used by a number of symbols in each period."""
    return symbols / (carrier.downlink_symbols_per_ms * period_ms)

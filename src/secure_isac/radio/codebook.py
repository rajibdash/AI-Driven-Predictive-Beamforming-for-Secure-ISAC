#!/usr/bin/env python3
# Author: Rajib Dash
"""Directions and gains of the 64 narrow beams and the 8 wide beams (docs/specs/codebook.md).

A direction is given by two panel coordinates from -1 to 1: u_h along the road, and u_v
upwards on the tilted panel. The elements are half a wavelength apart. All gains are
relative to the peak of a narrow beam, as a factor and not in dB. Functions accept single
values and arrays, and add the beam as the last dimension.
"""
import math

import numpy as np

from .. import config


def panel_coordinates(array: config.Array, direction):
    """Panel coordinates of unit vectors (x, y, z) that start at the panel.

    x points along the road, y from the panel towards the road, and z up. The downtilt
    turns the panel around the x axis.
    """
    x, y, z = np.moveaxis(np.asarray(direction, dtype=float), -1, 0)
    tilt = math.radians(array.downtilt_deg)
    return x, y * math.sin(tilt) + z * math.cos(tilt)


def beam_directions(array: config.Array):
    """Centres (u_h, u_v) of all narrow beams, in the order of their beam IDs."""
    row, column = np.divmod(np.arange(array.columns * array.rows), array.columns)
    u_h = (2 * column - array.columns + 1) / array.columns  # from left to right
    u_v = (array.rows - 1 - 2 * row) / array.rows           # row 0 points upwards
    return u_h, u_v


def wide_beam_directions(array: config.Array):
    """Centres u_h of the wide beams."""
    return (2 * np.arange(array.wide_beams) - array.wide_beams + 1) / array.wide_beams


def steering(array: config.Array, u_h, u_v):
    """Phases of a wave at the elements, for one direction. Row 0 comes first, from the left."""
    row, column = np.divmod(np.arange(array.columns * array.rows), array.columns)
    return np.exp(1j * np.pi * (column * u_h - row * u_v))


def beam_weights(array: config.Array, beam_id: int):
    """Weights of a narrow beam for the elements, with a total power of 1.

    With them, the gain |w^H a|^2 / N of any direction is the one of beam_gain.
    """
    u_h, u_v = (u[beam_id] for u in beam_directions(array))
    return steering(array, u_h, u_v) / math.sqrt(array.columns * array.rows)


def pattern(elements, difference):
    """Relative gain of a line of elements, for a difference in u from the beam centre."""
    half_phase = np.pi * np.asarray(difference, dtype=float) / 2
    below = elements * np.sin(half_phase)
    # At a peak the formula is 0 / 0, and its limit is 1.
    peak = np.abs(below) < 1e-9 * elements
    ratio = np.sin(elements * half_phase) / np.where(peak, 1, below)
    return np.where(peak, 1, ratio**2)


def beam_gain(array: config.Array, u_h, u_v):
    """Relative gain of all narrow beams in the direction (u_h, u_v)."""
    beam_h, beam_v = beam_directions(array)
    # All beams of a column share u_h, and all beams of a row share u_v.
    columns = pattern(array.columns, np.asarray(u_h)[..., None] - beam_h[:array.columns])
    rows = pattern(array.rows, np.asarray(u_v)[..., None] - beam_v[::array.columns])
    gain = rows[..., :, None] * columns[..., None, :]  # row x column, in the order of beam IDs
    return gain.reshape(*gain.shape[:-2], -1)


def wide_beam_gain(array: config.Array, u_h, u_v):
    """Relative gain of all wide beams in the direction (u_h, u_v).

    A wide beam uses fewer elements at the same total power, so its peak is lower by the
    ratio of the elements: 9 dB for 8 of 64.
    """
    share = array.wide_columns * array.wide_rows / (array.columns * array.rows)
    return (share
            * pattern(array.wide_columns, np.asarray(u_h)[..., None] - wide_beam_directions(array))
            * pattern(array.wide_rows, np.asarray(u_v)[..., None]))


def peak_gain_dbi(array: config.Array):
    """Gain in the centre of a narrow beam, including the gain of one element."""
    return 10 * math.log10(array.columns * array.rows) + array.element_gain_dbi


def wide_beam_of(array: config.Array, beam_id):
    """The wide beam that covers a narrow beam."""
    return np.asarray(beam_id) % array.columns * array.wide_beams // array.columns


def narrow_beams(array: config.Array, wide_beam):
    """IDs of the narrow beams under one wide beam, measured in the second round."""
    beams = np.arange(array.columns * array.rows)
    return beams[wide_beam_of(array, beams) == wide_beam]

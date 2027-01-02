#!/usr/bin/env python3
# Author: Rajib Dash
"""Lowest possible error of the position and speed of a target (Cramer-Rao bounds).

One update measures range, azimuth, and radial speed. Each of them is the slope of a phase:
over the subcarriers, over the antenna columns, and over the time. An update does not show the
speed across the line of sight, so a track needs several updates. Its bound follows from the
recursion of Tichavsky et al. (1998), with the same movement model as the tracking filter of
docs/specs/sensing.md. No unbiased tracker can be better, so the bound also shows errors in a
simulation: a smaller error than the bound means that the tracker sees the truth.

The state is (x, y, vx, vy) in metres and metres per second, with x along the road.
"""
import math

import numpy as np

from .. import config
from .echo import LIGHT_SPEED


def slope_std(sinr_db, positions):
    """Lowest deviation of the slope of a phase, in radians per unit of the positions.

    The SINR is the one after adding all samples. Amplitude and start phase are unknown.
    """
    spread = np.var(np.asarray(positions, dtype=float))
    if not spread > 0:
        raise ValueError("a slope needs at least two different positions")
    return 1 / np.sqrt(2 * 10 ** (np.asarray(sinr_db) / 10) * spread)


def measurement_std(radio: config.Radio, sensing: config.Sensing, sinr_db, azimuth_rad=0.0):
    """Lowest deviations of range (m), azimuth (rad), and radial speed (m/s) in one update.

    The result has the three values as its last dimension.
    """
    c = radio.carrier
    spacing_hz = c.subcarrier_spacing_khz * 1000
    groups = sensing.symbols // sensing.symbols_per_tdd_period
    start_s = np.arange(groups) * len(c.tdd_pattern) * c.slot_ms / 1000
    wavelength = LIGHT_SPEED / (c.frequency_ghz * 1e9)
    # The way to the target and back doubles the phase of range and speed
    distance = slope_std(sinr_db, np.arange(12 * c.resource_blocks) * spacing_hz) * (
        LIGHT_SPEED / (4 * math.pi))
    angle = slope_std(sinr_db, np.arange(radio.array.columns)) / (math.pi * np.cos(azimuth_rad))
    speed = slope_std(sinr_db, start_s) * wavelength / (4 * math.pi)
    return np.stack(np.broadcast_arrays(distance, angle, speed), axis=-1)


def measurement_matrix(state):
    """Derivatives of range, azimuth, and radial speed by the state. Shape [..., 3, 4]."""
    x, y, vx, vy = np.moveaxis(np.asarray(state, dtype=float), -1, 0)
    r = np.hypot(x, y)
    if not np.all(r > 0):
        raise ValueError("the target must not be at the position of the base station")
    along = (x * vx + y * vy) / r
    zero = np.zeros_like(r)
    rows = [[x / r, y / r, zero, zero],
            [y / r**2, -x / r**2, zero, zero],
            [(vx - along * x / r) / r, (vy - along * y / r) / r, x / r, y / r]]
    return np.stack([np.stack(row, axis=-1) for row in rows], axis=-2)


def information(state, std):
    """Fisher information of one update about the state. An infinite deviation counts as lost."""
    h = measurement_matrix(state)
    weight = 1 / np.asarray(std, dtype=float)**2
    return np.einsum("...mi,...m,...mj->...ij", h, weight, h)


def movement(step_s, acceleration_std):
    """Matrix of a movement with constant speed, and covariance of its random acceleration."""
    f = np.eye(4)
    f[0, 2] = f[1, 3] = step_s
    g = np.array([[step_s**2 / 2, 0], [0, step_s**2 / 2], [step_s, 0], [0, step_s]])
    return f, acceleration_std**2 * g @ g.T


def predicted_covariance(covariance, horizon_s, acceleration_std):
    """Bound for a time after the last update, without a further one."""
    f, q = movement(horizon_s, acceleration_std)
    return f @ covariance @ f.T + q


def track_bound(states, stds, step_s, acceleration_std, prior_std):
    """Lowest covariance of the state after each update, with the shape [updates, 4, 4].

    states has the true state at each update, stds the deviations of its measurement.
    prior_std holds the deviations of position and speed before the first update.
    """
    states, stds = np.asarray(states, dtype=float), np.asarray(stds, dtype=float)
    if len(states) != len(stds) or not len(states):
        raise ValueError("a track needs one set of deviations for each state")
    if not (np.all(stds > 0) and min(prior_std) > 0):
        raise ValueError("deviations must be above 0")
    covariance = np.diag(np.repeat(prior_std, 2).astype(float)**2)
    result = []
    for i, gained in enumerate(information(states, stds)):
        if i:
            covariance = predicted_covariance(covariance, step_s, acceleration_std)
        covariance = np.linalg.inv(np.linalg.inv(covariance) + gained)
        covariance = (covariance + covariance.T) / 2  # against rounding errors
        result.append(covariance)
    return np.stack(result)


def position_std(covariance):
    """Deviation of the position in metres, over both directions."""
    return np.sqrt(covariance[..., 0, 0] + covariance[..., 1, 1])

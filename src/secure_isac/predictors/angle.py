#!/usr/bin/env python3
# Author: Rajib Dash
"""From the angle of the user to the RSRP of 64 beams, with the codebook.

Both trackers describe the user by the panel coordinate u_h. The gain of a beam is not linear
in u_h, so its mean and variance are taken over the whole distribution of the angle.
"""
import numpy as np

from .. import config
from ..radio import codebook
from .base import Predictor

GRID = np.linspace(-0.985, 0.985, 198)  # values of u_h, 0.01 apart, or 0.08 of a beam


def grid_index(u):
    """Nearest grid value of each angle."""
    step = GRID[1] - GRID[0]
    return np.clip(np.round((u - GRID[0]) / step), 0, len(GRID) - 1).astype(np.int64)


def pattern_db(elements, difference, floor_db):
    """Gain of a beam in dB. Reflections fill the gaps of the pattern up to the floor."""
    return 10 * np.log10(codebook.pattern(elements, difference) + 10 ** (floor_db / 10))


class AnglePredictor(Predictor):
    """Base of the trackers."""

    def __init__(self, settings: config.Predictor, radio: config.Radio):
        super().__init__(settings, radio)
        u_h, u_v = codebook.beam_directions(radio.array)
        self.column_u, self.row_v = u_h[:radio.array.columns], u_v[::radio.array.columns]
        floor = settings.simple.gain_floor_db
        # Gain of each column at each angle of the grid
        self.gain = pattern_db(radio.array.columns, GRID[:, None] - self.column_u, floor)

    def from_angle(self, rsrp_dbm, mask, now, later, later_variance, horizon_s, residual_s=None):
        """Mean and deviation of all beams.

        now and later are the mean column gains in dB at the last measurement and at the
        target, samples x columns. The newest report sets the level, and the vertical angle.
        With residual_s, a deviation of the report from the codebook is kept for this time.
        """
        # Without any report in 1.28 s, all values are NaN, and the policy refuses the forecast
        with np.errstate(invalid="ignore"):
            return self._from_angle(rsrp_dbm, mask, now, later, later_variance, horizon_s,
                                    residual_s)

    def _from_angle(self, rsrp_dbm, mask, now, later, later_variance, horizon_s, residual_s):
        array = self.radio.array
        samples = np.arange(len(rsrp_dbm))
        newest = np.where(mask[:, -1], rsrp_dbm[:, -1], -np.inf)
        top = newest.argmax(axis=1)
        row, column = np.divmod(top, array.columns)
        # Vertical angle: power-weighted mean over the rows, in the column of the best beam
        rows = newest.reshape(-1, array.rows, array.columns)[samples, :, column]
        weight = 10 ** ((rows - newest[samples, top][:, None]) / 10)
        v = (weight @ self.row_v) / weight.sum(axis=1)
        vertical = pattern_db(array.rows, v[:, None] - self.row_v,
                              self.settings.simple.gain_floor_db)
        level = newest[samples, top] - now[samples, column] - vertical[samples, row]

        def beams(columns):
            """Gain of each row plus that of each column, in the order of the beam IDs."""
            return (vertical[:, :, None] + columns[:, None, :]).reshape(len(columns), -1)

        mean = level[:, None] + beams(later)
        if residual_s is not None:
            residual = rsrp_dbm[:, -1] - level[:, None] - beams(now)
            mean += np.where(mask[:, -1], residual, 0) * np.exp(-horizon_s / residual_s)[:, None]
        variance = np.repeat(later_variance[:, None, :], array.rows, axis=1).reshape(mean.shape)
        # The codebook does not know the reflections that reach the other beams
        variance = variance + np.where(mask[:, -1], 0, self.settings.simple.unseen_std_db**2)
        return mean, self.limited(variance + self.drift_variance(horizon_s)[:, None])

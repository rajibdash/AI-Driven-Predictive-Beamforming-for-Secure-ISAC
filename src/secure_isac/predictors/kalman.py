#!/usr/bin/env python3
# Author: Rajib Dash
"""Kalman filter on the beam angle, as defined in docs/specs/predictor.md.

The state is u_h and its rate. The measurement is the power-weighted mean of u_h over the
reported beams in row 1. The RSRP follows from the codebook gain.
"""
import numpy as np

from .angle import GRID, AnglePredictor

ROW = 1  # the row that serves most users


class KalmanFilter(AnglePredictor):
    """Linear filter with a constant rate that is changed by random noise."""

    def angle(self, rsrp_dbm, mask):
        """Measured angle of each step, and if there is one: both samples x steps."""
        first = ROW * self.radio.array.columns
        own = slice(first, first + self.radio.array.columns)
        valid = mask[..., own]
        value = np.where(valid, rsrp_dbm[..., own], -np.inf)
        found = valid.any(axis=-1)
        strongest = np.where(found, value.max(axis=-1), 0)
        weight = 10 ** ((value - strongest[..., None]) / 10)
        total = np.where(found, weight.sum(axis=-1), 1)
        return (weight @ self.column_u) / total, found

    def track(self, angle, valid):
        """State (u_h, rate) and covariance at the last measurement."""
        s, dt = self.settings.simple, self.step_s
        move = np.array([[1, dt], [0, 1]])
        noise = s.rate_noise**2 * np.array([[dt**3 / 3, dt**2 / 2], [dt**2 / 2, dt]])
        state = np.zeros((len(angle), 2))
        # Every direction is possible before the first measurement
        cov = np.tile(np.diag([100.0, s.prior_rate**2]), (len(angle), 1, 1))
        for step in range(angle.shape[1]):
            if step > 0:
                state, cov = state @ move.T, move @ cov @ move.T + noise
            gain = cov[:, :, 0] / (cov[:, 0, 0] + s.angle_std**2)[:, None]
            gain = np.where(valid[:, step, None], gain, 0)
            state = state + gain * (angle[:, step] - state[:, 0])[:, None]
            cov = cov - gain[:, :, None] * cov[:, None, 0, :]
        return state, cov

    def predict(self, rsrp_dbm, mask, horizon_s):
        """See Predictor.predict."""
        rsrp_dbm, mask, horizon_s = self.from_newest_report(rsrp_dbm, mask, horizon_s)
        state, cov = self.track(*self.angle(rsrp_dbm, mask))
        h = horizon_s
        later = state[:, 0] + h * state[:, 1]
        variance = (cov[:, 0, 0] + 2 * h * cov[:, 0, 1] + h**2 * cov[:, 1, 1]
                    + self.settings.simple.rate_noise**2 * h**3 / 3)
        now, _ = self._column_gain(state[:, 0], cov[:, 0, 0])
        gain, gain_variance = self._column_gain(later, variance)
        return self.from_angle(rsrp_dbm, mask, now, gain, gain_variance, h)

    def _column_gain(self, mean, variance):
        """Mean and variance of the gain of each column, over a normal angle."""
        mean = np.clip(mean, GRID[0], GRID[-1])[:, None]
        # A distribution narrower than the grid would fall between two values
        spread = np.maximum(np.sqrt(variance), GRID[1] - GRID[0])[:, None]
        share = np.exp(-(((GRID - mean) / spread) ** 2) / 2)
        share /= share.sum(axis=1, keepdims=True)
        gain = share @ self.gain
        return gain, np.maximum(share @ self.gain**2 - gain**2, 0)

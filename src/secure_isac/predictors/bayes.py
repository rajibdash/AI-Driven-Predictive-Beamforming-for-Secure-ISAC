# Author: Rajib Dash
"""Bayesian tracker of the user's angle and speed (docs/review-status.md, F22).

The Kalman filter uses one number per report, the mean angle. It is ambiguous, because a report
covers only the two columns under one wide beam. This tracker uses the whole report: which wide
beam was the best, which of its two columns was stronger, by how much, and if the other one was
missing.

A user on a straight road at a constant speed moves evenly in s = u / sqrt(1 - u^2), which is its
position along the road divided by its distance from it. Each pair of a position now and a rate
of s is one hypothesis. It gives the angle at every past report, and the probability of all
reports together. The result is a probability of each hypothesis, without an assumption of its
shape. It can have several peaks, for example while a reflection is as strong as the user.
"""
from math import erf

import numpy as np

from .. import config
from ..radio import codebook
from .angle import GRID, AnglePredictor, grid_index, pattern_db

SLOW, FAST, RATES = 0.02, 2.6, 44  # rates of s per second, in both directions, and 0
CHUNK = 256                        # samples at once, which limits the memory


def _below(x):
    """Share of a normal distribution below x."""
    return 0.5 * (1 + np.vectorize(erf)(np.asarray(x) / np.sqrt(2)))


class BayesTracker(AnglePredictor):
    """Compares all hypotheses with the reports of the last 1.28 s."""

    def __init__(self, settings: config.Predictor, radio: config.Radio):
        super().__init__(settings, radio)
        if (radio.measurement.search != "hierarchical"
                or radio.array.columns != 2 * radio.array.wide_beams):
            raise ValueError("the tracker needs a hierarchical search with two columns "
                             "under each wide beam")
        rates = np.geomspace(SLOW, FAST, RATES)
        self.rates = np.concatenate([-rates[::-1], [0], rates])
        self.position = GRID / np.sqrt(1 - GRID**2)
        self.table = self._report_probability()
        self._angles: dict[float, np.ndarray] = {}  # results of _angle_after
        # Last history of one sample, and its result
        self._newest: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None

    def _report_probability(self):
        """Logarithm of the probability of each possible report, for each angle.

        Dimensions: wide beam, stronger column (0 left, 1 right), difference in steps of the
        report with a last entry for a missing column, and angle.
        """
        m, s, array = self.radio.measurement, self.settings.simple, self.radio.array
        wide = pattern_db(array.wide_columns,
                          GRID[:, None] - codebook.wide_beam_directions(array), s.gain_floor_db)
        two_errors = np.sqrt(2) * max(m.error_db, 1e-6)
        steps = round(m.other_range_db / m.other_step_db)
        # Error of both measurements, rounding of the report, and multipath
        spread = np.sqrt(2 * m.error_db**2 + m.other_step_db**2 / 12 + s.difference_std_db**2)
        half = m.other_step_db / 2
        lower = np.concatenate([[0], np.arange(1, steps + 1) * m.other_step_db - half])
        upper = np.append(lower[1:], np.inf)

        chosen = np.stack([_below((wide[:, w] - np.delete(wide, w, 1).max(axis=1)) / two_errors)
                           for w in range(array.wide_beams)])
        chosen /= chosen.sum(axis=0)
        table = np.zeros((array.wide_beams, 2, steps + 2, len(GRID)))
        for w in range(array.wide_beams):
            left_minus_right = self.gain[:, 2 * w] - self.gain[:, 2 * w + 1]
            for side, difference in enumerate((left_minus_right, -left_minus_right)):
                missing = 1 / (1 + np.exp(-(difference - s.missing_above_db)
                                          / s.missing_width_db))
                share = (_below((upper[:, None] - difference) / spread)
                         - _below((lower[:, None] - difference) / spread))
                table[w, side, :-1] = share * (1 - missing)
                table[w, side, -1] = share.sum(axis=0) * missing
        table /= table.sum(axis=(1, 2), keepdims=True)
        table *= chosen[:, None, None, :]
        possible = table[..., 0].size
        mixed = (1 - s.outlier_share) * table + s.outlier_share / possible
        return np.log(mixed).astype(np.float32)

    def _reports(self, rsrp_dbm, mask):
        """Index of each report in the table: wide beam, stronger column, and difference."""
        array, m = self.radio.array, self.radio.measurement
        value = np.where(mask, rsrp_dbm, -np.inf)
        top = value.argmax(axis=-1)
        row, column = np.divmod(top, array.columns)
        neighbour = row * array.columns + (column ^ 1)  # the other column of the pair
        best, other = (np.take_along_axis(value, b[..., None], axis=-1)[..., 0]
                       for b in (top, neighbour))
        steps = round(m.other_range_db / m.other_step_db)
        reported = np.isfinite(other)
        best = np.where(np.isfinite(best), best, 0)  # no report at all, see posterior
        difference = np.round((best - np.where(reported, other, best)) / m.other_step_db)
        return (column // 2, column % 2,
                np.where(reported, np.minimum(difference, steps), steps + 1).astype(np.int64))

    def _angle_after(self, time_s):
        """Grid index of the angle of every hypothesis, some time after the last report."""
        key = round(float(time_s), 9)
        if key not in self._angles:
            position = self.position[:, None] + self.rates * time_s
            self._angles[key] = grid_index(position / np.sqrt(1 + position**2)).ravel()
        return self._angles[key]

    def posterior(self, rsrp_dbm, mask):
        """Probability of each hypothesis: samples x (angles x rates)."""
        reports, steps = self._reports(rsrp_dbm, mask), mask.shape[1]
        seen = self.table[reports]                       # samples x steps x angles
        arrived = mask.any(axis=2)                       # a lost report tells nothing
        score = np.zeros((len(mask), len(GRID) * len(self.rates)), np.float32)
        for step in range(steps):
            age = (steps - 1 - step) * self.step_s
            # Old reports lose weight, because speed changes and reflections last
            weight = np.float32(np.exp(-age / self.settings.simple.memory_s))
            weights = np.where(arrived[:, step, None], weight, np.float32(0))
            score += weights * seen[:, step][:, self._angle_after(-age)]
        share = np.exp(score - score.max(axis=1, keepdims=True))
        return share / share.sum(axis=1, keepdims=True)

    def _posterior_once(self, rsrp_dbm, mask):
        """The same, but a history that occurs again is not calculated again.

        In operation, all forecasts between two measurements use the same history.
        """
        if (mask != mask[:1]).any() or (rsrp_dbm != rsrp_dbm[:1]).any():
            return self.posterior(rsrp_dbm, mask)
        known = self._newest
        if known is None or not (np.array_equal(known[0], rsrp_dbm[0])
                                 and np.array_equal(known[1], mask[0])):
            known = (rsrp_dbm[0].copy(), mask[0].copy(), self.posterior(rsrp_dbm[:1], mask[:1]))
            self._newest = known
        return np.broadcast_to(known[2], (len(mask), known[2].shape[1]))

    def state(self, rsrp_dbm, mask):
        """Most likely angle now, and the mean rate of s."""
        share = self.posterior(rsrp_dbm, mask).reshape(len(mask), len(GRID), -1)
        return GRID[share.sum(axis=2).argmax(axis=1)], share.sum(axis=1) @ self.rates

    def predict(self, rsrp_dbm, mask, horizon_s):
        """See Predictor.predict."""
        rsrp_dbm, mask, horizon_s = self.from_newest_report(rsrp_dbm, mask, horizon_s)
        parts = [self._predict(rsrp_dbm[i:i + CHUNK], mask[i:i + CHUNK], horizon_s[i:i + CHUNK])
                 for i in range(0, len(mask), CHUNK)]
        return tuple(np.concatenate(p) for p in zip(*parts, strict=True))

    def _predict(self, rsrp_dbm, mask, horizon_s):
        share = self._posterior_once(rsrp_dbm, mask)
        now = share.reshape(len(mask), len(GRID), -1).sum(axis=2) @ self.gain
        later, variance = np.empty_like(now), np.empty_like(now)
        for h in np.unique(horizon_s):
            own = horizon_s == h
            gain = self.gain[self._angle_after(h)]       # hypotheses x columns
            later[own] = share[own] @ gain
            variance[own] = np.maximum(share[own] @ gain**2 - later[own] ** 2, 0)
        return self.from_angle(rsrp_dbm, mask, now, later, variance, horizon_s,
                               self.settings.simple.residual_s)

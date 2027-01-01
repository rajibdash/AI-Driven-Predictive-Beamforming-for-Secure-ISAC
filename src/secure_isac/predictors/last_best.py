#!/usr/bin/env python3
# Author: Rajib Dash
"""Last-best beam: the RSRP stays at the last reported value (docs/specs/predictor.md)."""
import numpy as np

from .base import Predictor


class LastBest(Predictor):
    """Keeps the newest report, and older values of beams that are missing in it."""

    def predict(self, rsrp_dbm, mask, horizon_s):
        """See Predictor.predict.

        A beam that is missing in the newest report is assumed to be one step of the report
        below the weakest beam in it. Otherwise an old value would win after the user has moved
        on, and the floor of -125 dBm would win when the whole report is weaker than that.
        """
        rsrp_dbm, mask, horizon_s = self.from_newest_report(rsrp_dbm, mask, horizon_s)
        steps = mask.shape[1]
        back = np.argmax(mask[:, ::-1], axis=1)  # steps since the last report of each beam
        known = mask.any(axis=1)
        value = np.take_along_axis(rsrp_dbm, (steps - 1 - back)[:, None], axis=1)[:, 0]
        value = np.where(known, value, self.settings.rsrp_floor_dbm)
        newest = np.where(mask[:, -1], rsrp_dbm[:, -1], np.inf).min(axis=1)[:, None]
        below = newest - self.radio.measurement.other_step_db
        mean = np.where(mask[:, -1], value, np.minimum(value, below))
        std = self.limited(self.drift_variance(horizon_s[:, None] + back * self.step_s))
        return mean, np.where(known, std, self.settings.max_std_db)

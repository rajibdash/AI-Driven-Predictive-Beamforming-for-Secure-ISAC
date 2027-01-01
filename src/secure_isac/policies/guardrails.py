#!/usr/bin/env python3
# Author: Rajib Dash
"""Checks of a model in operation (docs/specs/policy.md, Model guardrails)."""
from dataclasses import dataclass

import numpy as np

from .. import config
from ..observations import BeamReport
from ..records import BeamForecast


def is_valid(forecast: BeamForecast, predictor: config.Predictor,
             measurement: config.Measurement, target_slot: int):
    """Rule 1: all values are numbers within their limits, for the interval that is decided."""
    mean, std = forecast.mean_dbm, forecast.std_db
    return bool(forecast.target_slot == target_slot
                and np.isfinite(mean).all() and np.isfinite(std).all()
                and (mean <= measurement.max_dbm).all()
                and (std >= predictor.min_std_db).all() and (std <= predictor.max_std_db).all())


def normalized_errors(report: BeamReport, forecast: BeamForecast, error_db: float):
    """Reported minus forecast RSRP, divided by the deviation that is expected for it."""
    own = report.beams
    expected = np.sqrt(forecast.std_db[own].astype(float) ** 2 + error_db**2)
    return (report.rsrp_dbm - forecast.mean_dbm[own]) / expected


@dataclass(frozen=True)
class ModelCheck:
    """Rule 2: compares the errors of a model with the deviation that it states.

    One state belongs to one model, over all of its trajectories. It is never changed, and only
    a new state, made by a person, switches a failed model on again.
    """

    periods: int = 0          # measurement periods in the current window
    values: int = 0
    total: float = 0.0        # sum of the errors in the window, and of their squares
    squares: float = 0.0
    outside: int = 0          # windows in a row outside the limits
    failed: bool = False
    window_std: tuple[float, ...] = ()  # result of each complete window

    def update(self, settings: config.ModelCheck, errors):
        """State after one more measurement period. A lost report has no errors."""
        errors = np.asarray(errors, dtype=float)
        if self.failed or len(errors) == 0:
            return self
        periods, values = self.periods + 1, self.values + len(errors)
        total = self.total + float(errors.sum())
        squares = self.squares + float((errors**2).sum())
        if periods < settings.window:
            return ModelCheck(periods, values, total, squares, self.outside, False,
                              self.window_std)
        std = float(np.sqrt(max(squares / values - (total / values) ** 2, 0)))
        # An error that is not a number fails this comparison, as it must
        good = settings.min_std <= std <= settings.max_std
        outside = 0 if good else self.outside + 1
        return ModelCheck(outside=outside, failed=outside >= settings.failures,
                          window_std=(*self.window_std, std))

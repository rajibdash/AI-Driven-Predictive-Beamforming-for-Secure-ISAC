# Author: Rajib Dash
"""Forecast of the RSRP of 64 beams. This part has no access to the truth."""
from .. import config
from .bayes import BayesTracker
from .features import history_features, observation_features
from .kalman import KalmanFilter
from .last_best import LastBest

METHODS = {"last_best": LastBest, "kalman": KalmanFilter, "bayes": BayesTracker}

__all__ = ["METHODS", "create", "history_features", "observation_features"]


def create(settings: config.Predictor, radio: config.Radio):
    """The predictor that is named in the settings."""
    if settings.method not in METHODS:
        raise ValueError(f"the predictor {settings.method} is not built yet")
    return METHODS[settings.method](settings, radio)

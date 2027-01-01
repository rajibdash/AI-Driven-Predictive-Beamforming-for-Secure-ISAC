# Author: Rajib Dash
"""Forecast of the RSRP of 64 beams. This part has no access to the truth."""
from .. import config
from .bayes import BayesTracker
from .features import history_features, observation_features
from .gru import GruPredictor, load_weights
from .kalman import KalmanFilter
from .last_best import LastBest

METHODS = {"last_best": LastBest, "kalman": KalmanFilter, "bayes": BayesTracker}

__all__ = ["METHODS", "create", "history_features", "observation_features"]


def create(settings: config.Predictor, radio: config.Radio, weights=None):
    """The predictor that is named in the settings. Only the GRU needs a file of weights."""
    if settings.method == "gru":
        if weights is None:
            raise ValueError("the predictor gru needs trained weights")
        return GruPredictor(settings, radio, *load_weights(weights, settings))
    return METHODS[settings.method](settings, radio)

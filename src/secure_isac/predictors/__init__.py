#!/usr/bin/env python3
# Author: Rajib Dash
"""Forecast of the RSRP of 64 beams. This part has no access to the truth."""
from .. import config
from .bayes import BayesTracker
from .features import history_features, observation_features
from .kalman import KalmanFilter
from .last_best import LastBest
from .trained import NETWORKS, TrainedPredictor

METHODS = {"last_best": LastBest, "kalman": KalmanFilter, "bayes": BayesTracker}

__all__ = ["METHODS", "NETWORKS", "create", "history_features", "observation_features"]


def create(settings: config.Predictor, radio: config.Radio, weights=None):
    """The predictor that is named in the settings. Only networks need a file of weights."""
    if settings.method in NETWORKS:
        if weights is None:
            raise ValueError(f"the predictor {settings.method} needs trained weights")
        return TrainedPredictor(settings, radio, weights)
    return METHODS[settings.method](settings, radio)

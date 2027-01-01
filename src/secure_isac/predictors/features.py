#!/usr/bin/env python3
# Author: Rajib Dash
"""Model input (docs/specs/predictor.md, Input).

Training and operation use the same function, so a model cannot meet another scaling in
operation than in training.
"""
import numpy as np

from .. import config
from ..records import Observation


def history_features(settings: config.Predictor, rsrp_dbm, mask, age_s):
    """Input of P1 for each measurement: 64 scaled values, 64 mask values, and the time.

    rsrp_dbm and mask have the shape [..., steps, 64]. age_s is the time from each measurement
    to the time of the forecast, with the shape [..., steps].
    """
    scaled = (np.asarray(rsrp_dbm) - settings.rsrp_offset_dbm) / settings.rsrp_scale_db
    return np.concatenate([np.where(mask, scaled, 0), mask, np.asarray(age_s)[..., None]],
                          axis=-1, dtype=np.float32, casting="same_kind")


def observation_features(settings: config.Predictor, carrier: config.Carrier,
                         observation: Observation, target_slot: int):
    """The same input for one observation, with the shape [steps, 129]."""
    age_s = (target_slot - observation.rsrp_slot) * carrier.slot_ms / 1000
    return history_features(settings, observation.rsrp_dbm, observation.rsrp_mask, age_s)

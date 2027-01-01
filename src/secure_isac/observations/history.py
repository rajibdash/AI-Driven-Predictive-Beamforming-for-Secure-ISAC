#!/usr/bin/env python3
# Author: Rajib Dash
"""Observation from the reports of the last 1.28 s (docs/specs/records.md)."""
import numpy as np

from .. import config
from ..records import Observation
from ..records.base import BEAMS
from .measurement import Search

NO_SENSING = "SENSING_OLD"  # also the reason for an object that sensing has never seen


def observe(radio: config.Radio, trajectory_id: int, slot: int, searches: list[Search],
            current_beam: int):
    """What the network knows in a slot, without sensing.

    searches holds the results of the last 1.28 s, oldest first. Wide-beam reports are not
    part of an observation: the policy keeps their times (decision D48).
    """
    rsrp = np.zeros((len(searches), BEAMS), np.float32)
    mask = np.zeros((len(searches), BEAMS), bool)
    for step, search in enumerate(searches):
        rsrp[step, search.narrow.beams] = search.narrow.rsrp_dbm
        mask[step, search.narrow.beams] = True
    return Observation(
        trajectory_id=trajectory_id, t_slot=slot,
        period_slots=round(radio.measurement.period_ms / radio.carrier.slot_ms),
        rsrp_dbm=rsrp, rsrp_mask=mask, rsrp_slot=np.array([s.slot for s in searches]),
        current_beam=current_beam, sensing_state=np.zeros((2, 4)), sensing_var=np.zeros((2, 4)),
        sensing_slot=np.zeros(2, int), sensing_valid=np.zeros(2, bool),
        sensing_reason=(NO_SENSING, NO_SENSING))

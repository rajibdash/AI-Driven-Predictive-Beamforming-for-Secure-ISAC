#!/usr/bin/env python3
# Author: Rajib Dash
"""One valid record of each kind. Tests change single values of it."""
import numpy as np

from secure_isac.records import BeamDecision, BeamForecast, Evaluation, Observation
from secure_isac.scenarios import Trajectory


def observation(**values):
    """Four reported beams per measurement, and accepted sensing of user and truck."""
    period = values.get("period_slots", 1280)
    steps = 10_240 // period if period in (160, 320, 640, 1280) else 8
    mask = np.zeros((steps, 64), bool)
    mask[:, 23:27] = True
    default = {
        "trajectory_id": 7, "t_slot": 10_240, "period_slots": period,
        "rsrp_dbm": np.where(mask, -90.0, 0.0), "rsrp_mask": mask,
        "rsrp_slot": 10_240 - period * np.arange(steps)[::-1], "current_beam": 24,
        "sensing_state": [[10, 100, 33, 0], [20, 96, 22, 0]], "sensing_var": np.ones((2, 4)),
        "sensing_slot": [10_000, 10_000], "sensing_valid": [True, True],
        "sensing_reason": ("OK", "OK")}
    return Observation(**{**default, **values})


def forecast(**values):
    """Equal values for all beams, for the next interval (112 slots, or 14 ms)."""
    default = {"trajectory_id": 7, "created_slot": 10_240, "target_slot": 10_352,
               "mean_dbm": np.full(64, -90.0), "std_db": np.full(64, 3.0),
               "model_id": "gru-p1-1-seed0", "inference_us": 1000}
    if values.get("target_slot") == 20_000:  # a created_slot that is not before it
        default["created_slot"] = 20_000
    return BeamForecast(**{**default, **values})


def decision(**values):
    """P1 uses beam 24 after 32 slots, or 4.0 ms."""
    default = {"trajectory_id": 7, "policy": "P1", "setting": "main", "decided_slot": 10_240,
               "apply_slot": 10_272, "beam_id": 24,
               "active_beams": [23, 24, 25, 26, 27, 28, 29, 30],
               "allowed": np.ones(64, bool), "shortlist": [24, 25, 23, 26], "symbols_used": 16,
               "top1_prob": 0.8, "top4_prob": 0.95, "secrecy_outage": 0.2, "data_sent": True,
               "blockage_warning_slot": -1, "reason": "DIRECT"}
    if values.get("apply_slot") == 20_000:
        default["decided_slot"] = 20_000
    return BeamDecision(**{**default, **values})


def evaluation(**values):
    """A correct switch from beam 23 to 24, without blockage."""
    default = {"trajectory_id": 7, "policy": "P1", "setting": "main", "decided_slot": 10_240,
               "best_beam": 24, "rate": 2.5, "rate_best": 3.0, "regret": 0.1, "blocked_share": 0.0,
               "regret_blocked": 0.0, "interrupted_ms": 0.0, "secure_claimed": False,
               "secrecy_outage_true": 0.3, "symbols_used": 72, "beam_before": 23,
               "best_allowed_beam": 24, "rate_best_allowed": 2.9, "sinr_db": [4, 8, 8, 8],
               "switch_class": "TRUE_SWITCH", "blockage_start_slot": -1, "sensing_correct": False,
               "beam_usable": True}
    return Evaluation(**{**default, **values})


def trajectory(sinr_db, blocked=None, step_slots=40, wide_sinr_db=None):
    """A trajectory with a given SINR (steps x 64 beams). Positions have no meaning here."""
    sinr_db = np.array(sinr_db, dtype=float)
    steps = len(sinr_db)
    blocked = np.zeros(steps, bool) if blocked is None else np.array(blocked, dtype=bool)
    line, paths = np.zeros(steps), np.zeros((steps, 1))
    wide = np.zeros((steps, 8)) if wide_sinr_db is None else np.array(wide_sinr_db, dtype=float)
    return Trajectory(
        trajectory_id=7, first_step=0, slot=np.arange(steps) * step_slots, user_x=line,
        user_speed=line, truck_x=None, street=None, path_loss_db=paths, u_h=paths, u_v=paths,
        blockage_db=20.0 * blocked, fully_blocked=blocked, shadowing_db=line, sinr_db=sinr_db,
        wide_sinr_db=wide)

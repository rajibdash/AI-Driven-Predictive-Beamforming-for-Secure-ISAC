#!/usr/bin/env python3
# Author: Rajib Dash
"""Compares one decision with the true channel (docs/specs/records.md, docs/kpis.md).

This part sees the truth. Its results must never reach a predictor or policy.
"""
import numpy as np

from .. import config
from ..radio import link, secrecy
from ..records import BeamDecision, Evaluation
from ..records.types import NO_SECRECY
from ..scenarios import Trajectory

NO_EAVESDROPPER_DB = -300.0  # mean SINR that stands for "no eavesdropper"


def evaluate(radio: config.Radio, policy: config.Policy, trajectory: Trajectory,
             decision: BeamDecision, *, start_slot: int, beam_before: int,
             beam_ordered: int | None = None, beam_usable: bool = True,
             sensing_symbols: int = 0, sensing_correct: bool = False,
             eavesdropper_sinr_db=None):
    """Evaluation of a decision over one decision interval that begins in start_slot.

    The previous beam is used until decision.apply_slot, which is later than start_slot if the
    new beam was not active. beam_ordered is a beam whose use was decided earlier and has not
    started yet, and keeping this order is not a second switch. eavesdropper_sinr_db is the
    true mean SINR of the eavesdropper, steps x 64 beams. Rates are those of the beams. A pause
    of user data is not included.
    """
    if decision.trajectory_id != trajectory.trajectory_id:
        raise ValueError("decision and trajectory have different trajectory_id")
    carrier, slot = radio.carrier, trajectory.slot
    length = round(radio.decision_interval_ms / carrier.slot_ms)
    steps = np.flatnonzero((slot >= start_slot) & (slot < start_slot + length))
    if len(steps) == 0:
        raise ValueError(f"the trajectory has no step from slot {start_slot}")
    middle = steps[np.argmin(np.abs(slot[steps] - (start_slot + length / 2)))]

    # Mean values over the steps of the interval
    sinr = trajectory.sinr_db[steps]
    used = np.where(slot[steps] >= decision.apply_slot, decision.beam_id, beam_before)
    used_sinr = sinr[np.arange(len(steps)), used]
    rate = link.spectral_efficiency(used_sinr, carrier)
    rate_best = link.spectral_efficiency(sinr.max(axis=1), carrier)
    regret = 1 - rate / rate_best
    blocked = trajectory.fully_blocked[steps]
    interrupted = (blocked & (sinr.max(axis=1) >= carrier.min_sinr_db)
                   & (used_sinr < carrier.min_sinr_db))
    step_ms = (slot[1] - slot[0]) * carrier.slot_ms

    eavesdropper = np.full(len(steps), NO_EAVESDROPPER_DB)
    if eavesdropper_sinr_db is not None:
        eavesdropper = np.asarray(eavesdropper_sinr_db)[steps, used]
    outage = secrecy.outage(used_sinr, eavesdropper, policy.secrecy, carrier)

    # Comparison of beams in the middle of the interval
    now = trajectory.sinr_db[middle]
    best = int(now.argmax())
    allowed = np.flatnonzero(decision.allowed)
    best_allowed, rate_allowed, sinr_allowed = -1, 0.0, 0.0
    if len(allowed) > 0:
        best_allowed = int(allowed[now[allowed].argmax()])
        rate_allowed = link.spectral_efficiency(sinr[:, best_allowed], carrier).mean()
        sinr_allowed = now[best_allowed]

    return Evaluation(
        trajectory_id=decision.trajectory_id, policy=decision.policy, setting=decision.setting,
        decided_slot=decision.decided_slot, best_beam=best, rate=rate.mean(),
        rate_best=rate_best.mean(), regret=regret.mean(), blocked_share=blocked.mean(),
        regret_blocked=regret[blocked].mean() if blocked.any() else 0.0,
        interrupted_ms=interrupted.sum() * step_ms,
        secure_claimed=decision.policy == "P3" and decision.reason not in NO_SECRECY,
        secrecy_outage_true=outage.mean(),
        symbols_used=decision.symbols_used + sensing_symbols, beam_before=beam_before,
        best_allowed_beam=best_allowed, rate_best_allowed=rate_allowed,
        sinr_db=np.array([now[beam_before], now[decision.beam_id], now[best], sinr_allowed]),
        switch_class=_switch_class(now, beam_before if beam_ordered is None else beam_ordered,
                                   decision.beam_id, best_allowed,
                                   policy.switching_margin_db),
        blockage_start_slot=_next_blockage(trajectory, decision.decided_slot),
        sensing_correct=sensing_correct, beam_usable=beam_usable)


def _switch_class(sinr_db, before, chosen, best_allowed, margin_db):
    """Class of a decision, as in the flowchart of docs/kpis.md."""
    if best_allowed == -1:
        return "NO_ALLOWED"
    best, switched = sinr_db[best_allowed], chosen != before
    if best - sinr_db[before] >= margin_db:  # a switch is needed
        if not switched:
            return "MISSED_SWITCH"
        return "TRUE_SWITCH" if best - sinr_db[chosen] <= margin_db else "WRONG_BEAM"
    return "FALSE_SWITCH" if switched else "TRUE_KEEP"


def _next_blockage(trajectory, slot):
    """First slot of the next full blockage that starts in this slot or later, or -1."""
    starts = np.flatnonzero(np.diff(trajectory.fully_blocked.astype(int), prepend=0) == 1)
    later = trajectory.slot[starts][trajectory.slot[starts] >= slot]
    return int(later[0]) if len(later) > 0 else -1

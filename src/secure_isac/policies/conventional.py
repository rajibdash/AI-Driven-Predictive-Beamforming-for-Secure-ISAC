#!/usr/bin/env python3
# Author: Rajib Dash
"""P0 and P0-SSB: beam management without a forecast (docs/specs/measurement.md).

P0 changes its beam only after a search. P0-SSB also follows the wide SSB beams between two
searches.
"""
import numpy as np

from .. import config
from ..observations import BeamReport, Search
from ..radio import codebook
from ..records import BeamDecision
from ..records.base import BEAMS
from ..timing.slots import apply_slot
from .beams import BeamState, neighbour_beams

SHORTLIST = 4  # size of the field in docs/specs/records.md


def decide(radio: config.Radio, policy: config.Policy, trajectory_id: int, slot: int,
           state: BeamState, search: Search | None = None, *, ssb: BeamReport | None = None):
    """Decision for one interval of 20 ms, and the new state.

    search is None between two measurements. ssb holds the wide beams, for P0-SSB only. All
    limits come from the settings, and nothing in this function knows the true channel.
    """
    if policy.name not in ("P0", "P0-SSB"):
        raise ValueError(f"{policy.name} needs a forecast and is not decided here")
    if ssb is not None and policy.name != "P0-SSB":
        raise ValueError("only P0-SSB may use the wide beams between two searches")
    state = state.at(slot)
    if search is not None:
        state = state.with_search(search)
    active = neighbour_beams(radio, state.beam)

    target = state.beam
    if state.pending != -1:
        target = state.pending  # a new measurement does not restart an activation
    elif search is not None:
        target = _strongest(search.narrow, state.beam, policy.switching_margin_db)
    elif ssb is not None:
        target = _follow_wide_beam(radio, ssb, state.beam, policy.wide_beam_margin_db)

    switched = state.pending == -1 and target != state.beam
    if switched:
        apply = apply_slot(radio, slot, policy.name, active=target in active)
        state = state.order(target, apply)
    elif state.pending != -1:
        apply = state.pending_slot
    else:
        apply = apply_slot(radio, slot, policy.name, active=True)

    return BeamDecision(
        trajectory_id=trajectory_id, policy=policy.name, setting=policy.setting,
        decided_slot=slot, apply_slot=apply, beam_id=target, active_beams=filled(active, 8),
        allowed=np.ones(BEAMS, bool), shortlist=filled(state.last_report, SHORTLIST),
        symbols_used=search.symbols if search is not None else 0,
        # There is no forecast and no secrecy test, so no probability and no protection is stated.
        top1_prob=0.0, top4_prob=0.0, secrecy_outage=1.0, data_sent=True,
        blockage_warning_slot=-1, reason="DIRECT" if switched else "KEEP"), state


def _strongest(report: BeamReport, current: int, margin_db):
    """Strongest reported beam, if it is better by the margin or if the current one is missing."""
    if len(report.beams) == 0:
        return current  # the report was lost
    own = np.flatnonzero(report.beams == current)
    if len(own) > 0 and report.rsrp_dbm[0] - report.rsrp_dbm[own[0]] < margin_db:
        return current
    return int(report.beams[0])


def _follow_wide_beam(radio, ssb: BeamReport, current: int, margin_db):
    """Beam in the same row under a wide beam that is stronger than that of the current beam."""
    array = radio.array
    covering = int(codebook.wide_beam_of(array, current))
    best = _strongest(ssb, covering, margin_db)
    if best == covering:
        return current
    beams = codebook.narrow_beams(array, best)
    same_row = beams[beams // array.columns == current // array.columns]
    return int(same_row[np.argmin(np.abs(same_row - current))])


def filled(beams, length):
    """List of a fixed length, filled with -1."""
    beams = [int(b) for b in beams][:length]
    return beams + [-1] * (length - len(beams))

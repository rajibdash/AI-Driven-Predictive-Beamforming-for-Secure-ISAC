#!/usr/bin/env python3
# Author: Rajib Dash
"""P1 and P2: choice of the beam from a forecast (docs/specs/policy.md).

Both policies use the same rules. They differ only in the input of their predictor.
"""
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from .. import config
from ..observations import BeamReport, Search
from ..records import BeamDecision, BeamForecast
from ..records.base import BEAMS
from ..timing.slots import apply_slot, is_late
from .beams import BeamState, known_beams, neighbour_beams
from .conventional import SHORTLIST, decide, filled
from .guardrails import is_valid
from .probability import Calibration, shares

ALL_ALLOWED = np.ones(BEAMS, bool)  # P1 and P2 have no secrecy test
ALL_ALLOWED.setflags(write=False)


@dataclass(frozen=True, eq=False)
class PredictedState(BeamState):
    """What P1 and P2 also remember between two decisions.

    The device needs 28.75 ms until an activated beam can be used. The set of active beams is
    therefore always one that was ordered some decisions earlier.
    """

    active: tuple[int, ...] = ()                       # without the beam in use
    ordered: tuple[tuple[int, tuple[int, ...]], ...] = ()  # slot of first use, and beams
    forecasts: tuple[BeamForecast, ...] = ()           # newest ones: next interval, and reserve
    forecasts_ready: int = 0                           # slot from which on they can be used

    def usable_at(self, slot: int):
        """State with the newest set of beams that can be in use in this slot."""
        ready = [beams for first, beams in self.ordered if first <= slot]
        if not ready:
            return self
        return replace(self, active=ready[-1],
                       ordered=tuple(o for o in self.ordered if o[0] > slot))


@dataclass(frozen=True)
class ExtraMeasurement:
    """Measurement between two searches, in the extended setting only."""

    probe: Callable[[np.ndarray], BeamReport]  # measures the given narrow beams
    search: Callable[[], Search]
    slots: int                                 # from the decision to the measurement


def decide_predicted(radio: config.Radio, policy: config.Policy, predictor: config.Predictor,
                     trajectory_id: int, slot: int, state: PredictedState,
                     search: Search | None, forecasts: tuple[BeamForecast, ...], *,
                     ready_slot: int, normals, calibration: Calibration,
                     model_failed: bool = False, extra: ExtraMeasurement | None = None):
    """Decision for one interval of 20 ms, and the new state.

    forecasts holds those for the next interval and for the one after it, and is empty if they
    were lost. ready_slot is the time at which they are ready. normals holds the random values
    for the probabilities, samples x 64. They are an input, so that the C++ code can use the
    same ones.
    """
    if policy.name not in ("P1", "P2"):
        raise ValueError(f"{policy.name} is not decided here")
    if policy.setting == "extended" and extra is None:
        raise ValueError("the extended setting needs a way to measure")
    if not policy.ai_enabled or model_failed:
        return _without_model(radio, policy, trajectory_id, slot, state, search)

    apply = apply_slot(radio, slot, policy.name, active=True)
    state = state.at(slot).usable_at(apply)
    if search is not None:
        state = state.with_search(search)
    active = active_beams(radio, state)
    target_slot = slot + round(predictor.next_ms / radio.carrier.slot_ms)

    def late(ready):
        return is_late(radio.carrier, policy, ready, apply)
    forecast, reason = _usable_forecast(radio, policy, predictor, state, forecasts, target_slot,
                                        late(ready_slot), late(state.forecasts_ready))
    # Also a late forecast is kept: its second part is the reserve of the next decision
    state = replace(state, forecasts=forecasts, forecasts_ready=ready_slot)
    symbols = search.symbols if search is not None else 0
    beam, top1, top4, shortlist = state.beam, 0.0, 0.0, np.array([], int)
    if forecast is not None:
        order = np.argsort(-forecast.mean_dbm, kind="stable")
        shortlist = order[:SHORTLIST]
        # The next set of active beams. The best beam is always part of it
        wanted = order[known_beams(radio, state, slot)[order] | (order == order[0])]
        state = _order_activation(radio, state, apply, wanted)
        usable = order[np.isin(order, active)]
        best = int(usable[0])
        gain = float(forecast.mean_dbm[best]) - float(forecast.mean_dbm[state.beam])
        switch = best != state.beam and gain >= policy.switching_margin_db
        beam = best if switch else state.beam
        top1, top4 = _probabilities(forecast, normals, calibration, np.arange(BEAMS), shortlist)
        if reason == "":
            reason = "DIRECT" if switch else "KEEP"
            if switch and policy.setting == "extended":
                assert extra is not None
                reason, beam, cost, state = _confirm(
                    radio, policy, state, forecast, normals, calibration, usable, extra,
                    (top1, top4) if best == order[0] else None, slot)
                symbols += cost
                if cost > 0:
                    apply = slot + extra.slots + radio.switching.conventional.use_slot
    if beam != state.beam:
        state = state.order(beam, apply)
    return BeamDecision(
        trajectory_id=trajectory_id, policy=policy.name, setting=policy.setting,
        decided_slot=slot, apply_slot=apply, beam_id=beam, active_beams=filled(active, 8),
        allowed=ALL_ALLOWED, shortlist=filled(shortlist, SHORTLIST), symbols_used=symbols,
        top1_prob=top1, top4_prob=top4,
        secrecy_outage=1.0,  # P1 and P2 do not calculate it, and claim no protection
        data_sent=True, blockage_warning_slot=-1, reason=reason), state


def active_beams(radio: config.Radio, state: PredictedState):
    """Beams that a DCI can select, the one in use first.

    Before the first activation, these are the neighbours of the beam, as for P0.
    """
    if not state.active:
        return neighbour_beams(radio, state.beam)
    others = [b for b in state.active if b != state.beam]
    return np.array([state.beam, *others][:radio.measurement.active_beams])


def _without_model(radio, policy, trajectory_id, slot, state, search):
    """Rule of P0. Between two searches it keeps the beam, so it starts with the next one."""
    decision, state = decide(radio, replace(policy, name="P0", setting="main"), trajectory_id,
                             slot, state, search)
    # The beams of P0 replace the active ones, and an old forecast must not be used later
    state = replace(state, active=(), ordered=(), forecasts=())
    reason = "MODEL_CHECK" if policy.ai_enabled else "AI_OFF"
    return replace(decision, policy=policy.name, setting=policy.setting, reason=reason), state


def _usable_forecast(radio, policy, predictor, state, forecasts, target_slot, late,
                     reserve_late):
    """Forecast for the interval, and the reason if it is not the newest one."""
    def valid(f):
        return is_valid(f, predictor, radio.measurement, target_slot)

    if not late and forecasts and valid(forecasts[0]):
        return forecasts[0], ""
    # A forecast that never arrived is a missed deadline too
    reason = "LATE" if late or not forecasts else "INVALID"
    # A very slow model has not finished the older forecast either
    reserve = () if reserve_late else state.forecasts
    return next((f for f in reserve if valid(f)), None), reason


def _order_activation(radio, state, apply, wanted):
    """Order the next set of active beams, which the device can use after the activation."""
    first = apply + round(radio.switching.inactive_extra_ms / radio.carrier.slot_ms)
    beams = tuple(int(b) for b in wanted[:radio.measurement.active_beams])
    return replace(state, ordered=(*state.ordered, (first, beams)))


def _probabilities(forecast, normals, calibration, beams, shortlist):
    """Calibrated probability that the first beam, or any beam, of the shortlist is the best."""
    position = np.array([int(np.flatnonzero(beams == b)[0]) for b in shortlist])
    one, four = shares(forecast.mean_dbm[beams].astype(float),
                       forecast.std_db[beams].astype(float), normals[:, beams], position)
    return (float(calibration.top1(one, len(normals))),
            float(calibration.top4(four, len(normals))))


def _confirm(radio, policy, state, forecast, normals, calibration, usable, extra, known, slot):
    """Extended setting: measure before a switch if the forecast is not sure enough.

    Returns reason, beam, symbols, and state. usable holds the active beams, highest mean first.
    """
    shortlist = usable[:SHORTLIST]
    # The probabilities of all 64 beams do not fit if the best of them is not active
    top1, top4 = known or _probabilities(forecast, normals, calibration, np.sort(usable),
                                         shortlist)
    if top1 >= policy.top1_limit:
        return "DIRECT", int(usable[0]), 0, state
    if top4 >= policy.top4_limit:
        report = extra.probe(shortlist)
        reported = state.reported_slot.copy()
        reported[report.beams] = report.slot
        reported.setflags(write=False)
        beam = int(report.beams[0]) if len(report.beams) else state.beam
        return "PROBE", beam, len(shortlist), replace(state, reported_slot=reported)
    result = extra.search()
    state = state.with_search(result)
    # A stronger beam that is not active is activated by the next decisions
    found = [int(b) for b in result.narrow.beams if b in usable]
    return "SEARCH", found[0] if found else state.beam, result.symbols, state

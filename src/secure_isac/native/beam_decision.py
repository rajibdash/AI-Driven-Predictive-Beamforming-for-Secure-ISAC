#!/usr/bin/env python3
# Author: Rajib Dash
"""Python access to the beam decision of the C++ beam core (M1.7).

CorePolicy.decide takes the same inputs as decide and decide_predicted in secure_isac.policies,
and returns the same records. A C++ decision can therefore replace a Python one in the closed
loop.
"""
import ctypes
from ctypes import POINTER, byref, c_double, c_float, c_int32, c_int64
from dataclasses import fields, replace

import numpy as np

from .. import config
from ..observations import BeamReport, Search
from ..policies.beams import NEVER, BeamState
from ..policies.predicted import ExtraMeasurement
from ..policies.probability import Calibration
from ..radio import codebook
from ..records import BeamDecision, BeamForecast
from ..records.base import BEAMS
from ..records.types import POLICIES, REASONS
from .core_structures import BeamCoreError, ProbabilityCalibration, TimingSettings, check

SHORTLIST = 4      # BC_SHORTLIST
ACTIVE_BEAMS = 8   # BC_ACTIVE_BEAMS
MAX_ORDERS = 8     # BC_MAX_ORDERS


class _Policy(ctypes.Structure):
    _fields_ = [*((name, c_int32) for name in (
        "policy", "extended", "ai_enabled", "columns", "active_beams")),
        ("wide_of", c_int32 * BEAMS),
        *((name, c_double) for name in (
            "switching_margin_db", "wide_beam_margin_db", "decision_margin_ms", "top1_limit",
            "top4_limit", "known_beam_ms")),
        ("target_slots", c_int64), ("extra_slots", c_int64),
        *((name, c_float) for name in ("max_mean_dbm", "min_std_db", "max_std_db"))]


class _Forecast(ctypes.Structure):
    _fields_ = [("target_slot", c_int64), ("mean_dbm", c_float * BEAMS),
                ("std_db", c_float * BEAMS)]


class _Report(ctypes.Structure):
    _fields_ = [("slot", c_int64), ("count", c_int32), ("beams", c_int32 * BEAMS),
                ("rsrp_dbm", c_double * BEAMS)]


class _Search(ctypes.Structure):
    _fields_ = [("symbols", c_int32), ("has_wide", c_int32), ("wide", _Report),
                ("narrow", _Report)]


class _ActiveSet(ctypes.Structure):
    _fields_ = [("first_slot", c_int64), ("count", c_int32), ("beams", c_int32 * ACTIVE_BEAMS)]


class _State(ctypes.Structure):
    _fields_ = [("beam", c_int32), ("has_pending", c_int32), ("pending", c_int32),
                ("last_report_count", c_int32), ("last_report", c_int32 * SHORTLIST),
                ("pending_slot", c_int64), ("reported_after", c_int64 * BEAMS),
                ("wide_reported_after", c_int64 * BEAMS), ("active", _ActiveSet),
                ("ordered_count", c_int32), ("forecast_count", c_int32),
                ("ordered", _ActiveSet * MAX_ORDERS), ("forecasts_ready", c_int64),
                ("forecasts", _Forecast * 2)]


class _Input(ctypes.Structure):
    _fields_ = [("slot", c_int64), ("ready_slot", c_int64), ("search", POINTER(_Search)),
                ("ssb", POINTER(_Report)), ("forecasts", POINTER(_Forecast)),
                ("forecast_count", c_int32), ("model_failed", c_int32),
                ("normals", POINTER(c_double)), ("samples", c_int32), ("extra_kind", c_int32),
                ("extra", POINTER(_Search)), ("calibration", ProbabilityCalibration)]


class _Decision(ctypes.Structure):
    _fields_ = [("apply_slot", c_int64), ("beam", c_int32), ("reason", c_int32),
                ("active_beams", c_int32 * ACTIVE_BEAMS), ("shortlist", c_int32 * SHORTLIST),
                ("symbols", c_int32), ("measure", c_int32),
                ("measure_beams", c_int32 * SHORTLIST), ("measure_slot", c_int64),
                ("top1", c_double), ("top4", c_double)]


class _ModelLimits(ctypes.Structure):
    _fields_ = [("window", c_int32), ("failures", c_int32), ("min_std", c_double),
                ("max_std", c_double)]


class ModelState(ctypes.Structure):
    """State of a model check. The fields are described in cpp/include/beam_core.h."""
    _fields_ = [*((name, c_int32) for name in ("periods", "outside", "failed", "windows")),
                ("values", c_int64),
                *((name, c_double) for name in ("total", "squares", "window_std"))]


SIGNATURES = {
    "bc_check_forecast": (c_int32, POINTER(_Policy), POINTER(_Forecast), c_int64,
                          POINTER(c_int32)),
    "bc_decide": (c_int32, POINTER(TimingSettings), POINTER(_Policy), POINTER(_Input),
                  POINTER(_State), POINTER(_Decision)),
    "bc_model_check_update": (c_int32, POINTER(_ModelLimits), POINTER(c_double), c_int32,
                              POINTER(ModelState))}


# Python to C++ ----------------------------------------------------------------------------

def _copy(target, values):
    """Copy values into the start of an array of a structure, and return their number."""
    values = np.asarray(values)
    if values.ndim != 1 or len(values) > len(target):
        raise BeamCoreError(f"an array must have at most {len(target)} values, "
                            f"and not the shape {values.shape}")
    np.ctypeslib.as_array(target)[:len(values)] = values
    return len(values)


def _report(report: BeamReport):
    r = _Report(slot=report.slot)
    r.count = _copy(r.beams, report.beams)
    if _copy(r.rsrp_dbm, report.rsrp_dbm) != r.count:
        raise BeamCoreError("a report needs one value for each beam")
    return r


def _search(search: Search):
    s = _Search(symbols=search.symbols, has_wide=search.wide is not None,
                narrow=_report(search.narrow))
    if search.wide is not None:
        s.wide = _report(search.wide)
    return s


def _forecast(forecast: BeamForecast):
    f = _Forecast(target_slot=forecast.target_slot)
    if {_copy(f.mean_dbm, forecast.mean_dbm), _copy(f.std_db, forecast.std_db)} != {BEAMS}:
        raise BeamCoreError(f"a forecast needs {BEAMS} beams")
    return f


def _forecasts(forecasts):
    if len(forecasts) > 2:
        raise BeamCoreError("there are at most two forecasts: next interval, and reserve")
    return (_Forecast * 2)(*map(_forecast, forecasts))


def _active_set(first_slot, beams):
    a = _ActiveSet(first_slot=first_slot)
    a.count = _copy(a.beams, beams)
    return a


def _after(slots):
    """C++ stores the slot after a report, so that a state of zeros has no reports."""
    return np.where(slots == NEVER, 0, slots + 1)


def _state(state: BeamState):
    s = _State(beam=state.beam)
    if state.pending != -1:
        s.has_pending, s.pending, s.pending_slot = 1, state.pending, state.pending_slot
    _copy(s.reported_after, _after(state.reported_slot))
    _copy(s.wide_reported_after, _after(state.wide_reported_slot))
    s.last_report_count = _copy(s.last_report, state.last_report[:SHORTLIST])
    ordered = getattr(state, "ordered", ())      # P0 needs the fields of BeamState only
    if len(ordered) > MAX_ORDERS:
        raise BeamCoreError(f"at most {MAX_ORDERS} sets of active beams can be ordered")
    s.active = _active_set(0, getattr(state, "active", ()))
    s.ordered = (_ActiveSet * MAX_ORDERS)(*(_active_set(*o) for o in ordered))
    s.ordered_count = len(ordered)
    forecasts = getattr(state, "forecasts", ())
    s.forecasts, s.forecast_count = _forecasts(forecasts), len(forecasts)
    s.forecasts_ready = getattr(state, "forecasts_ready", 0)
    return s


# C++ to Python ----------------------------------------------------------------------------

def _slots(after):
    after = np.array(after, np.int64)
    slots = np.where(after == 0, NEVER, after - 1)
    slots.setflags(write=False)
    return slots


def _beams(a: _ActiveSet):
    return tuple(a.beams[:a.count])


def _new_state(before: BeamState, s: _State, forecasts):
    """The state of C++ as the same type as before. forecasts has the names of the models."""
    values = {
        "beam": s.beam, "pending": s.pending if s.has_pending else -1,
        "pending_slot": s.pending_slot if s.has_pending else -1,
        "reported_slot": _slots(s.reported_after),
        "wide_reported_slot": _slots(s.wide_reported_after),
        "last_report": tuple(s.last_report[:s.last_report_count]),
        "active": _beams(s.active),
        "ordered": tuple((o.first_slot, _beams(o)) for o in s.ordered[:s.ordered_count]),
        "forecasts": tuple(
            replace(f, target_slot=c.target_slot, mean_dbm=np.array(c.mean_dbm, np.float32),
                    std_db=np.array(c.std_db, np.float32))
            for f, c in zip(forecasts, s.forecasts[:s.forecast_count], strict=False)),
        "forecasts_ready": s.forecasts_ready}
    names = {f.name for f in fields(before)}
    return replace(before, **{name: v for name, v in values.items() if name in names})


class CorePolicy:
    """One policy for one radio. It has no state, so it can decide for all users."""

    def __init__(self, library, radio: config.Radio, policy: config.Policy,
                 predictor: config.Predictor, extra_slots: int = 0):
        m = radio.measurement
        self._library, self.settings = library, policy
        self._timing = TimingSettings.of(radio)
        self._policy = _Policy(
            policy=POLICIES.index(policy.name), extended=policy.setting == "extended",
            ai_enabled=policy.ai_enabled, columns=radio.array.columns,
            active_beams=m.active_beams, switching_margin_db=policy.switching_margin_db,
            wide_beam_margin_db=policy.wide_beam_margin_db,
            decision_margin_ms=policy.decision_margin_ms, top1_limit=policy.top1_limit,
            top4_limit=policy.top4_limit, known_beam_ms=m.known_beam_ms,
            target_slots=round(predictor.next_ms / radio.carrier.slot_ms),
            extra_slots=extra_slots, max_mean_dbm=m.max_dbm, min_std_db=predictor.min_std_db,
            max_std_db=predictor.max_std_db)
        _copy(self._policy.wide_of, codebook.wide_beam_of(radio.array, np.arange(BEAMS)))

    def is_valid(self, forecast: BeamForecast, expected_slot: int):
        """Guardrail 1: all values are numbers within their limits, for the expected slot."""
        valid = c_int32()
        check(self._library.bc_check_forecast(
            byref(self._policy), byref(_forecast(forecast)), expected_slot, byref(valid)))
        return bool(valid.value)

    def decide(self, trajectory_id: int, slot: int, state: BeamState, search: Search | None,
               *, ssb: BeamReport | None = None, forecasts: tuple[BeamForecast, ...] = (),
               ready_slot: int = 0, normals=None, calibration: Calibration | None = None,
               model_failed: bool = False, extra: ExtraMeasurement | None = None):
        """Decision for one interval, and the new state.

        In the extended setting, the library can ask for a measurement. It is then made here,
        and the same input is passed again with its result.
        """
        given = _Input(slot=slot, ready_slot=ready_slot, forecast_count=len(forecasts),
                       model_failed=model_failed,
                       calibration=ProbabilityCalibration.of(calibration or Calibration()))
        # A ctypes structure keeps the objects alive that its pointers were set to
        if search is not None:
            given.search = ctypes.pointer(_search(search))
        if ssb is not None:
            given.ssb = ctypes.pointer(_report(ssb))
        if forecasts:
            given.forecasts = _forecasts(forecasts)
        if normals is not None:
            normals = np.ascontiguousarray(normals, np.float64)
            if normals.ndim != 2 or normals.shape[1] != BEAMS:
                raise BeamCoreError(f"normals must have the shape samples x {BEAMS}")
            given.normals, given.samples = normals.ctypes.data_as(POINTER(c_double)), len(normals)
        after = _state(state)
        d = self._call(given, after)
        if d.measure:
            if extra is None:
                raise BeamCoreError("the extended setting needs a way to measure")
            given.extra_kind = d.measure
            given.extra = ctypes.pointer(_search(self._measure(d, extra)))
            d = self._call(given, after)
        return BeamDecision(
            trajectory_id=trajectory_id, policy=self.settings.name,
            setting=self.settings.setting, decided_slot=slot, apply_slot=d.apply_slot,
            beam_id=d.beam, active_beams=np.array(d.active_beams), allowed=np.ones(BEAMS, bool),
            shortlist=np.array(d.shortlist), symbols_used=d.symbols, top1_prob=d.top1,
            top4_prob=d.top4, secrecy_outage=1.0,  # no protection is claimed before P3
            data_sent=True, blockage_warning_slot=-1, reason=REASONS[d.reason],
        ), _new_state(state, after, forecasts or getattr(state, "forecasts", ()))

    def _call(self, given, state):
        decision = _Decision()
        check(self._library.bc_decide(byref(self._timing), byref(self._policy), byref(given),
                                      byref(state), byref(decision)))
        return decision

    @staticmethod
    def _measure(decision, extra):
        if REASONS[decision.measure] == "SEARCH":
            return extra.search()
        report = extra.probe(np.array([b for b in decision.measure_beams if b >= 0]))
        return Search(report.slot, 0, None, report)  # the library counts the probed beams


class CoreModelCheck:
    """Guardrail 2 for one model, over all users. It is never used by two threads at once."""

    def __init__(self, library, limits: config.ModelCheck):
        self._library, self.state = library, ModelState()
        self._limits = _ModelLimits(limits.window, limits.failures, limits.min_std,
                                    limits.max_std)

    def update(self, errors):
        """Add the errors of one measurement period. True if the model has failed."""
        errors = np.ascontiguousarray(errors, np.float64)
        check(self._library.bc_model_check_update(
            byref(self._limits), errors.ctypes.data_as(POINTER(c_double)), errors.size,
            byref(self.state)))
        return bool(self.state.failed)

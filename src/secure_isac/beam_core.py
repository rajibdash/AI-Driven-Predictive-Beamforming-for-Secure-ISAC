# Author: Rajib Dash
"""Python access to the C++ beam core (docs/software-architecture.md, C++ beam core).

Uses ctypes, so no further package is needed. The path of the library is always given, and is
never searched, so no other file can be loaded by mistake.
"""
import ctypes
from ctypes import POINTER, c_char, c_double, c_float, c_int32, c_int64, c_uint8
from pathlib import Path

import numpy as np

from . import config
from .policies.probability import Calibration
from .predictors.network import BEAMS, INPUTS, Network

INTERFACE_VERSION = 2  # BC_INTERFACE_VERSION in cpp/include/beam_core.h
MAX_PATTERN = 16
POLICIES = ("P0", "P0-SSB", "P1", "P2", "P3")  # in the order of their numbers
KINDS = ("downlink", "special", "uplink")
ERRORS = {-1: "a pointer is missing", -2: "a setting is outside of its range",
          -3: "a slot is out of range, or of the wrong kind", -4: "unknown policy",
          -5: "an array is too small or too large", -6: "an input is not finite or out of range",
          -7: "the next slot has not started yet"}


class BeamCoreError(ValueError):
    """An error code of the library. A wrong program must stop."""


class _Timing(ctypes.Structure):
    _fields_ = [("tdd_pattern", c_char * MAX_PATTERN), ("pattern_slots", c_int32),
                ("report_symbols", c_int32), ("decoding_symbols", c_int32),
                ("grant_symbols", c_int32), ("application_symbols", c_int32),
                ("control_symbols", c_int32), ("advance_slots", c_int32),
                ("conventional_use_slot", c_int32), ("predicted_use_slot", c_int32),
                ("inactive_extra_ms", c_double), ("slot_ms", c_double)]


class _ProbabilityCalibration(ctypes.Structure):
    _fields_ = [(name, c_double) for name in ("top1_slope", "top1_offset", "top4_slope",
                                              "top4_offset")]


class _SlotTimer(ctypes.Structure):
    _fields_ = [(name, c_int64) for name in (
        "start_ns", "slot_ns", "decision_slots", "budget_ns", "next_slot", "current_start_ns",
        "ticks", "missed_slots", "overruns", "largest_lateness_ns", "largest_work_ns")]


class SlotEvent(ctypes.Structure):
    """Start of one slot. The fields are described in cpp/include/beam_core.h."""
    _fields_ = [*((name, c_int64) for name in (
        "slot", "start_ns", "lateness_ns", "missed", "decision_slot")),
        *((name, c_int32) for name in ("frame", "slot_in_frame", "kind"))]


class _SwitchSlots(ctypes.Structure):
    _fields_ = [("dci_slot", c_int64), ("ack_slot", c_int64), ("use_slot", c_int64)]


_FLOATS = POINTER(c_float)
_WEIGHTS = ("input", "input_bias", "state", "state_bias", "dense", "dense_bias", "out",
            "out_bias")


class _Gru(ctypes.Structure):
    _fields_ = [("units", c_int32), ("dense_units", c_int32),
                *((name, _FLOATS) for name in _WEIGHTS),
                ("mean_offset_dbm", c_float), ("mean_scale_db", c_float),
                ("calibration", c_float), ("min_std_db", c_float), ("max_std_db", c_float)]


def _check(status):
    if status < 0:
        raise BeamCoreError(f"beam core: {ERRORS.get(status, 'unknown error')} ({status})")
    return status


class BeamCore:
    """The loaded library."""

    def __init__(self, path):
        self._library = library = ctypes.CDLL(str(Path(path).resolve(strict=True)))
        timing, slot, timer = POINTER(_Timing), POINTER(c_int64), POINTER(_SlotTimer)
        signatures = {
            "bc_interface_version": (c_int32,),
            "bc_slot_kind": (c_int32, timing, c_int64, POINTER(c_int32)),
            "bc_report_slot": (c_int32, timing, c_int64, slot),
            "bc_ack_slot": (c_int32, timing, c_int64, slot),
            "bc_uplink_data_slot": (c_int32, timing, c_int64, slot),
            "bc_use_slot": (c_int32, timing, c_int64, slot),
            "bc_derive_switch": (c_int32, timing, c_double, POINTER(_SwitchSlots)),
            "bc_apply_slot": (c_int32, timing, c_int64, c_int32, c_int32, slot),
            "bc_is_late": (c_int32, timing, c_double, c_int64, c_int64, POINTER(c_int32)),
            "bc_slot_timer_start": (c_int32, timing, c_int64, c_int64, c_int64, timer),
            "bc_slot_timer_wait": (c_int32, timer, c_int64, slot),
            "bc_slot_timer_tick": (c_int32, timer, timing, c_int64, POINTER(SlotEvent)),
            "bc_slot_timer_finish": (c_int32, timer, c_int64, POINTER(c_int32)),
            "bc_unwrap_slot": (c_int32, timing, c_int64, c_int32, c_int32, slot),
            "bc_beam_probability": (c_int32, _FLOATS, _FLOATS, POINTER(c_uint8),
                                    POINTER(c_double), c_int32, POINTER(_ProbabilityCalibration),
                                    POINTER(c_int32), POINTER(c_double), POINTER(c_double)),
            "bc_gru_work_size": (c_int64, POINTER(_Gru)),
            "bc_gru_forecast": (c_int32, POINTER(_Gru), _FLOATS, c_int32, c_float, _FLOATS,
                                c_int64, _FLOATS, _FLOATS)}
        for name, (result, *inputs) in signatures.items():
            function = getattr(library, name)
            function.restype, function.argtypes = result, inputs
        version = library.bc_interface_version()
        if version != INTERFACE_VERSION:
            raise BeamCoreError(f"the library has interface version {version}, and not "
                                f"{INTERFACE_VERSION}. Build it again")

    def timing(self, radio: config.Radio):
        """Timing functions with the settings of a radio."""
        return Timing(self._library, radio)

    def beam_probability(self, mean, std, usable, normals, calibration: Calibration):
        """Shortlist of four beams, and the calibrated Top-1 and Top-4 probabilities."""
        mean, std = (np.ascontiguousarray(a, np.float32) for a in (mean, std))
        usable = np.ascontiguousarray(usable, np.uint8)
        normals = np.ascontiguousarray(normals, np.float64)
        if not (mean.shape == std.shape == usable.shape == (BEAMS,) and normals.ndim == 2
                and normals.shape[1] == BEAMS):
            raise BeamCoreError(f"each array must have {BEAMS} beams")
        factors = _ProbabilityCalibration(calibration.top1.slope, calibration.top1.offset,
                                          calibration.top4.slope, calibration.top4.offset)
        shortlist, top1, top4 = (c_int32 * 4)(), c_double(), c_double()
        _check(self._library.bc_beam_probability(
            mean.ctypes.data_as(_FLOATS), std.ctypes.data_as(_FLOATS),
            usable.ctypes.data_as(POINTER(c_uint8)), normals.ctypes.data_as(POINTER(c_double)),
            len(normals), ctypes.byref(factors), shortlist, ctypes.byref(top1),
            ctypes.byref(top4)))
        return [b for b in shortlist if b >= 0], top1.value, top4.value

    def gru(self, network: Network, calibration: float):
        """Forward pass with the weights of a trained network."""
        return Gru(self._library, network, calibration)


class Timing:
    """The functions of secure_isac.timing.slots, calculated in C++."""

    def __init__(self, library, radio: config.Radio):
        pattern = radio.carrier.tdd_pattern.encode("ascii")
        if len(pattern) > MAX_PATTERN:
            raise BeamCoreError(f"the TDD pattern has more than {MAX_PATTERN} slots")
        p, s = radio.processing, radio.switching
        self._library = library
        self._timing = _Timing(
            pattern, len(pattern), p.report_symbols, p.decoding_symbols, p.grant_symbols,
            p.application_symbols, p.control_symbols, p.advance_slots, s.conventional.use_slot,
            s.predicted.use_slot, s.inactive_extra_ms, radio.carrier.slot_ms)

    def _call(self, name, output, *inputs):
        _check(getattr(self._library, name)(ctypes.byref(self._timing), *inputs,
                                            ctypes.byref(output)))
        return output

    def slot_kind(self, slot: int):
        """Downlink, special, or uplink."""
        return KINDS[self._call("bc_slot_kind", c_int32(), slot).value]

    def report_slot(self, measured_slot: int):
        """Slot of the beam report."""
        return self._call("bc_report_slot", c_int64(), measured_slot).value

    def ack_slot(self, data_slot: int):
        """Slot of the HARQ-ACK."""
        return self._call("bc_ack_slot", c_int64(), data_slot).value

    def uplink_data_slot(self, grant_slot: int):
        """Slot of the uplink data for a grant."""
        return self._call("bc_uplink_data_slot", c_int64(), grant_slot).value

    def use_slot(self, ack: int):
        """First slot with the new beam after the HARQ-ACK."""
        return self._call("bc_use_slot", c_int64(), ack).value

    def switch_slots(self, decision_ms: float):
        """Slots of a beam change for a measurement in slot 0."""
        s = self._call("bc_derive_switch", _SwitchSlots(), decision_ms)
        return config.SwitchSlots(s.dci_slot, s.ack_slot, s.use_slot)

    def apply_slot(self, measured_slot: int, policy: str, active: bool):
        """First slot with the new beam."""
        number = POLICIES.index(policy) if policy in POLICIES else -1
        return self._call("bc_apply_slot", c_int64(), measured_slot, number, int(active)).value

    def is_late(self, margin_ms: float, decided_slot: int, apply: int):
        """True if the decision misses its deadline."""
        return bool(self._call("bc_is_late", c_int32(), margin_ms, decided_slot, apply).value)


    def unwrap_slot(self, expected: int, frame: int, slot_in_frame: int):
        """Slot count for the frame and slot number of a slot indication."""
        return self._call("bc_unwrap_slot", c_int64(), expected, frame, slot_in_frame).value

    def slot_timer(self, start_ns: int, decision_slots: int, budget_ns: int):
        """Timer whose slot 0 starts at start_ns."""
        return SlotTimer(self._library, self._timing, start_ns, decision_slots, budget_ns)


class SlotTimer:
    """Starts of slots. The caller reads the clock, so a test can use any time."""

    def __init__(self, library, timing, start_ns, decision_slots, budget_ns):
        self._library, self._timing, self.state = library, timing, _SlotTimer()
        _check(library.bc_slot_timer_start(ctypes.byref(timing), start_ns, decision_slots,
                                           budget_ns, ctypes.byref(self.state)))

    def wait_ns(self, now_ns: int):
        """Time until the next slot, or 0 if it has started."""
        wait = c_int64()
        _check(self._library.bc_slot_timer_wait(ctypes.byref(self.state), now_ns,
                                                ctypes.byref(wait)))
        return wait.value

    def tick(self, now_ns: int):
        """Start of the work of the current slot."""
        event = SlotEvent()
        _check(self._library.bc_slot_timer_tick(ctypes.byref(self.state),
                                                ctypes.byref(self._timing), now_ns,
                                                ctypes.byref(event)))
        return event

    def finish(self, now_ns: int):
        """End of the work of the current slot. True if it took longer than the budget."""
        overrun = c_int32()
        _check(self._library.bc_slot_timer_finish(ctypes.byref(self.state), now_ns,
                                                  ctypes.byref(overrun)))
        return bool(overrun.value)


class Gru:
    """Forecast of one sample. An object must not be used by two threads at once."""

    def __init__(self, library, network: Network, calibration: float):
        s = network.settings
        self._library = library
        # These copies must live as long as the structure that points to them
        self._arrays = {name: np.ascontiguousarray(network.parameters[name], np.float32)
                        for name in _WEIGHTS}
        self._gru = _Gru(s.gru_units, s.dense_units,
                         *(a.ctypes.data_as(_FLOATS) for a in self._arrays.values()),
                         s.rsrp_offset_dbm, s.rsrp_scale_db, calibration, s.min_std_db,
                         s.max_std_db)
        size = _check(library.bc_gru_work_size(ctypes.byref(self._gru)))
        self._work = np.empty(size, np.float32)

    def forecast(self, history, horizon_s: float):
        """Mean in dBm and deviation in dB of 64 beams. history has the shape steps x 129."""
        history = np.ascontiguousarray(history, np.float32)
        if history.ndim != 2 or history.shape[1] != INPUTS:
            raise BeamCoreError(f"the history must have the shape steps x {INPUTS}")
        mean, std = np.empty(BEAMS, np.float32), np.empty(BEAMS, np.float32)
        _check(self._library.bc_gru_forecast(
            ctypes.byref(self._gru), history.ctypes.data_as(_FLOATS), len(history), horizon_s,
            self._work.ctypes.data_as(_FLOATS), len(self._work), mean.ctypes.data_as(_FLOATS),
            std.ctypes.data_as(_FLOATS)))
        return mean, std

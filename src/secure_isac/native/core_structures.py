#!/usr/bin/env python3
# Author: Rajib Dash
"""Error codes and structures that several parts of the beam core use (beam_core.h)."""
import ctypes
from ctypes import c_char, c_double, c_int32

from .. import config
from ..policies.probability import Calibration

MAX_PATTERN = 16
ERRORS = {-1: "a pointer is missing", -2: "a setting is outside of its range",
          -3: "a slot is out of range, or of the wrong kind", -4: "unknown policy",
          -5: "an array is too small or too large", -6: "an input is not finite or out of range",
          -7: "the next slot has not started yet"}


class BeamCoreError(ValueError):
    """An error code of the library. A wrong program must stop."""


def check(status):
    """Turn an error code into an exception."""
    if status < 0:
        raise BeamCoreError(f"beam core: {ERRORS.get(status, 'unknown error')} ({status})")
    return status


class TimingSettings(ctypes.Structure):
    """bc_timing"""
    _fields_ = [("tdd_pattern", c_char * MAX_PATTERN), ("pattern_slots", c_int32),
                ("report_symbols", c_int32), ("decoding_symbols", c_int32),
                ("grant_symbols", c_int32), ("application_symbols", c_int32),
                ("control_symbols", c_int32), ("advance_slots", c_int32),
                ("conventional_use_slot", c_int32), ("predicted_use_slot", c_int32),
                ("inactive_extra_ms", c_double), ("slot_ms", c_double)]

    @classmethod
    def of(cls, radio: config.Radio):
        """Settings of a radio."""
        pattern = radio.carrier.tdd_pattern.encode("ascii")
        if len(pattern) > MAX_PATTERN:
            raise BeamCoreError(f"the TDD pattern has more than {MAX_PATTERN} slots")
        p, s = radio.processing, radio.switching
        return cls(pattern, len(pattern), p.report_symbols, p.decoding_symbols, p.grant_symbols,
                   p.application_symbols, p.control_symbols, p.advance_slots,
                   s.conventional.use_slot, s.predicted.use_slot, s.inactive_extra_ms,
                   radio.carrier.slot_ms)


class ProbabilityCalibration(ctypes.Structure):
    """bc_probability_calibration"""
    _fields_ = [(name, c_double) for name in ("top1_slope", "top1_offset", "top4_slope",
                                              "top4_offset")]

    @classmethod
    def of(cls, calibration: Calibration):
        """Factors of a fitted calibration."""
        one, four = calibration.top1, calibration.top4
        return cls(one.slope, one.offset, four.slope, four.offset)

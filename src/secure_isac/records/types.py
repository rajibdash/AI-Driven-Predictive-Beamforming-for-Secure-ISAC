#!/usr/bin/env python3
# Author: Rajib Dash
"""The four records passed between the parts of the study (docs/specs/records.md).

All times are slots of 0.125 ms from the start of the trajectory.
"""
from dataclasses import dataclass

import numpy as np

from .base import BEAMS, STEPS, Record, array, require, scalar, texts

LAST_SLOT = 2**62              # Upper limit for checks of values without a limit
HISTORY_SLOTS = 10_240         # 1.28 s, docs/specs/predictor.md
PERIODS = (160, 320, 640, 1280)  # 20, 40, 80, and 160 ms
INTERVAL_MS = 20               # Decision interval

# The order of these names gives their numbers in the messages and in C++
POLICIES = ("P0", "P0-SSB", "P1", "P2", "P3")
SETTINGS = ("main", "extended")

# Results of the trust gate, docs/specs/sensing.md
GATE_RESULTS = ("OK", "HIDDEN", "SENSING_OLD", "SENSING_INCONSISTENT", "TARGET_MISMATCH",
                "TARGET_AMBIGUOUS")
SENSING_ACCEPTED = set(GATE_RESULTS[:2])
SENSING_REJECTED = set(GATE_RESULTS[2:])

# Reasons of a decision, docs/specs/policy.md
REASONS = ("KEEP", "DIRECT", "PROBE", "SEARCH", "LATE", "AI_OFF", "MODEL_CHECK", "INVALID",
           "NOT_SECURE")
EXTRA_MEASUREMENT = {"PROBE", "SEARCH"}               # only in the extended setting
NO_SECRECY = {"NOT_SECURE", "MODEL_CHECK", "AI_OFF"}  # P3 cannot claim a secure beam
MAY_USE_REFUSED_BEAM = NO_SECRECY | {"LATE", "INVALID"}

SWITCH_CLASSES = {"TRUE_SWITCH", "WRONG_BEAM", "MISSED_SWITCH", "FALSE_SWITCH", "TRUE_KEEP",
                  "NO_ALLOWED"}


@dataclass(frozen=True, eq=False)
class Observation(Record):
    """What the network knows at the time of a decision. It never contains the truth."""

    trajectory_id: int = scalar(int)           # equal to the scenario seed
    t_slot: int = scalar(int)                  # time of the decision
    period_slots: int = scalar(int)            # measurement period T_m
    rsrp_dbm: np.ndarray = array(np.float32, STEPS, BEAMS)    # oldest step first, 0 if missing
    rsrp_mask: np.ndarray = array(np.bool_, STEPS, BEAMS)     # true if reported
    rsrp_slot: np.ndarray = array(np.int64, STEPS)            # time of each measurement
    current_beam: int = scalar(int)
    sensing_state: np.ndarray = array(np.float32, 2, 4)       # user, truck: x, y (m), vx, vy (m/s)
    sensing_var: np.ndarray = array(np.float32, 2, 4)         # variance of each state value
    sensing_slot: np.ndarray = array(np.int64, 2)             # time of the last update
    sensing_valid: np.ndarray = array(np.bool_, 2)            # result of the trust gate
    sensing_reason: tuple[str, str] = texts(2)

    def check(self):
        self.check_range(0, LAST_SLOT, "trajectory_id", "t_slot", "rsrp_slot", "sensing_slot")
        self.check_range(0, BEAMS - 1, "current_beam")
        require(self.period_slots in PERIODS, f"period_slots must be one of {PERIODS}")
        self._check_history()
        self._check_sensing()

    def _check_history(self):
        steps = len(self.rsrp_slot)
        require(len(self.rsrp_dbm) == steps, "rsrp_dbm must have one row per measurement")
        require(len(self.rsrp_mask) == steps, "rsrp_mask must have one row per measurement")
        require(steps * self.period_slots == HISTORY_SLOTS, "the history must cover 1.28 s")
        require((np.diff(self.rsrp_slot) > 0).all(), "rsrp_slot must be in time order")
        require(self.rsrp_slot[-1] <= self.t_slot, "rsrp_slot is newer than t_slot")
        reported = self.rsrp_dbm[self.rsrp_mask]
        require(((reported >= -140) & (reported <= -44)).all(),
                "rsrp_dbm must be from -140 to -44 if reported")
        require((self.rsrp_dbm[~self.rsrp_mask] == 0).all(), "rsrp_dbm must be 0 if missing")

    def _check_sensing(self):
        require((self.sensing_slot <= self.t_slot).all(), "sensing_slot is newer than t_slot")
        require(np.isfinite(self.sensing_state).all(), "sensing_state must be finite")
        self.check_range(0, np.finfo(np.float32).max, "sensing_var")
        user, truck = self.sensing_valid
        for valid, reason in zip(self.sensing_valid, self.sensing_reason, strict=True):
            require(reason in (SENSING_ACCEPTED if valid else SENSING_REJECTED),
                    f"sensing_reason {reason!r} does not fit to sensing_valid")
        require(self.sensing_reason[1] != "HIDDEN", "sensing_reason of the truck is never HIDDEN")
        require(user or not truck, "sensing of the truck is rejected together with the user")
        for name in ("sensing_state", "sensing_var"):
            require((getattr(self, name)[~self.sensing_valid] == 0).all(),
                    f"{name} must be 0 if sensing is rejected")


@dataclass(frozen=True, eq=False)
class BeamForecast(Record):
    """Forecast of the RSRP of all beams at one time.

    The values may be unusable, for example NaN, or made for a wrong time. The policy finds
    this and reacts with the reason INVALID, so the record does not refuse them.
    """

    trajectory_id: int = scalar(int)
    created_slot: int = scalar(int)      # t_slot of the observation used
    target_slot: int = scalar(int)       # time for which the forecast is made
    mean_dbm: np.ndarray = array(np.float32, BEAMS)
    std_db: np.ndarray = array(np.float32, BEAMS)
    model_id: str = scalar(str)          # name, version, and training seed
    inference_us: int = scalar(int)      # measured, or the planned 1000

    def check(self):
        self.check_range(0, LAST_SLOT, "trajectory_id", "created_slot", "inference_us")
        require(self.created_slot < self.target_slot, "target_slot must be after created_slot")
        require(self.model_id, "model_id must not be empty")


@dataclass(frozen=True, eq=False)
class BeamDecision(Record):
    """The beam chosen by a policy, and why."""

    trajectory_id: int = scalar(int)
    policy: str = scalar(str)
    setting: str = scalar(str)
    decided_slot: int = scalar(int)
    apply_slot: int = scalar(int)                       # first slot with the chosen beam
    beam_id: int = scalar(int)
    active_beams: np.ndarray = array(np.int64, 8)       # current beam first, -1 if unused
    allowed: np.ndarray = array(np.bool_, BEAMS)        # result of the secrecy test
    shortlist: np.ndarray = array(np.int64, 4)          # highest mean first, -1 if unused
    symbols_used: int = scalar(int)                     # measurement and probing
    top1_prob: float = scalar(float)                    # after calibration
    top4_prob: float = scalar(float)
    secrecy_outage: float = scalar(float)               # predicted for beam_id
    data_sent: bool = scalar(bool)                      # false if user data is paused
    blockage_warning_slot: int = scalar(int)            # -1 without a warning
    reason: str = scalar(str)

    def check(self):
        self.check_choice("policy", POLICIES)
        self.check_choice("setting", SETTINGS)
        self.check_choice("reason", REASONS)
        self.check_range(0, LAST_SLOT, "trajectory_id", "decided_slot", "symbols_used")
        self.check_range(-1, LAST_SLOT, "blockage_warning_slot")
        self.check_range(0, BEAMS - 1, "beam_id")
        self.check_range(0, 1, "top1_prob", "top4_prob", "secrecy_outage")
        require(self.decided_slot < self.apply_slot, "apply_slot must be after decided_slot")
        require(len(self.check_beam_list("active_beams")) > 0,
                "active_beams must hold the current beam")
        require(self.allowed[self.check_beam_list("shortlist")].all(),
                "shortlist must hold allowed beams only")
        require(self.setting == "extended" or self.reason not in EXTRA_MEASUREMENT,
                f"{self.reason} is not used in the main setting")
        self._check_secrecy()

    def _check_secrecy(self):
        require(self.policy == "P3" or self.allowed.all(),
                "allowed must be true for all beams of P0 to P2")
        require(self.reason in MAY_USE_REFUSED_BEAM or self.allowed[self.beam_id],
                "beam_id is not allowed")
        if self.reason == "NOT_SECURE":
            require(self.policy == "P3" and not self.allowed.any(),
                    "NOT_SECURE is used only by P3, and only if no beam is allowed")
        if self.policy == "P3" and self.reason in NO_SECRECY:
            require(self.secrecy_outage == 1,
                    f"secrecy_outage must be 1 for the reason {self.reason}")


@dataclass(frozen=True, eq=False)
class Evaluation(Record):
    """One decision compared with the true channel. Never an input to a predictor or policy."""

    trajectory_id: int = scalar(int)
    policy: str = scalar(str)
    setting: str = scalar(str)
    decided_slot: int = scalar(int)
    # Mean values over the 20 ms in which the beam is used
    best_beam: int = scalar(int)                # in the middle of the interval
    rate: float = scalar(float)                 # selected beam, bit/s/Hz
    rate_best: float = scalar(float)            # best beam at each step, bit/s/Hz
    regret: float = scalar(float)
    blocked_share: float = scalar(float)        # share of steps with full blockage
    regret_blocked: float = scalar(float)       # mean over these steps, 0 if there are none
    interrupted_ms: float = scalar(float)
    secure_claimed: bool = scalar(bool)         # P3 stated that the beam is secure
    secrecy_outage_true: float = scalar(float)
    symbols_used: int = scalar(int)             # of the decision, plus sensing
    # Values in the middle of the interval, for the KPIs of docs/kpis.md
    beam_before: int = scalar(int)
    best_allowed_beam: int = scalar(int)        # -1 if no beam is allowed
    rate_best_allowed: float = scalar(float)    # 0 if no beam is allowed
    sinr_db: np.ndarray = array(np.float32, 4)  # previous, chosen, best, and best allowed beam
    switch_class: str = scalar(str)
    blockage_start_slot: int = scalar(int)      # next full blockage, -1 if none follows
    sensing_correct: bool = scalar(bool)
    beam_usable: bool = scalar(bool)            # the device can use the beam at once

    def check(self):
        self.check_choice("policy", POLICIES)
        self.check_choice("setting", SETTINGS)
        self.check_choice("switch_class", SWITCH_CLASSES)
        self.check_range(0, LAST_SLOT, "trajectory_id", "decided_slot", "symbols_used")
        self.check_range(-1, LAST_SLOT, "blockage_start_slot")
        self.check_range(0, BEAMS - 1, "best_beam", "beam_before")
        self.check_range(-1, BEAMS - 1, "best_allowed_beam")
        self.check_range(0, LAST_SLOT, "rate", "rate_best", "rate_best_allowed")
        self.check_range(0, 1, "regret", "blocked_share", "regret_blocked", "secrecy_outage_true")
        self.check_range(0, INTERVAL_MS, "interrupted_ms")
        require(np.isfinite(self.sinr_db).all(), "sinr_db must be finite")
        # The small tolerance covers rounding in the two mean values.
        require(max(self.rate, self.rate_best_allowed) <= self.rate_best + 1e-6,
                "rate_best must not be below another rate")
        require(self.blocked_share > 0 or self.regret_blocked == 0,
                "regret_blocked must be 0 without blockage")
        require(self.policy == "P3" or not self.secure_claimed,
                "secure_claimed is used only by P3")
        none_allowed = self.best_allowed_beam == -1
        require(none_allowed == (self.switch_class == "NO_ALLOWED"),
                "NO_ALLOWED and best_allowed_beam = -1 belong together")
        if none_allowed:
            require(self.rate_best_allowed == 0, "rate_best_allowed must be 0 without a beam")
            require(self.sinr_db[3] == 0, "sinr_db of the best allowed beam must be 0 without one")


def check_evaluation(decision, evaluation):
    """Check that an evaluation belongs to a decision and does not hide a fallback."""
    for name in ("trajectory_id", "policy", "setting", "decided_slot"):
        require(getattr(decision, name) == getattr(evaluation, name),
                f"{name} of decision and evaluation differ")
    require(evaluation.symbols_used >= decision.symbols_used,
            "symbols_used must include those of the decision")
    require(not (evaluation.secure_claimed and decision.reason in NO_SECRECY),
            f"secure_claimed must be false for the reason {decision.reason}")

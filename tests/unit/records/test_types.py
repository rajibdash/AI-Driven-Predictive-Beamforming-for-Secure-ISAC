#!/usr/bin/env python3
# Author: Rajib Dash
"""Fields, types, and shapes of docs/specs/records.md."""
import numpy as np
import pytest

from secure_isac.records import (
    BeamDecision,
    BeamForecast,
    Evaluation,
    Observation,
    RecordError,
    check_evaluation,
)
from tests.helpers.examples import decision, evaluation, forecast, observation


@pytest.mark.parametrize("make, names", [
    (observation, "trajectory_id t_slot period_slots rsrp_dbm rsrp_mask rsrp_slot current_beam "
     "sensing_state sensing_var sensing_slot sensing_valid sensing_reason"),
    (forecast, "trajectory_id created_slot target_slot mean_dbm std_db model_id inference_us"),
    (decision, "trajectory_id policy setting decided_slot apply_slot beam_id active_beams allowed "
     "shortlist symbols_used top1_prob top4_prob secrecy_outage data_sent blockage_warning_slot "
     "reason"),
    (evaluation, "trajectory_id policy setting decided_slot best_beam rate rate_best regret "
     "blocked_share regret_blocked interrupted_ms secure_claimed secrecy_outage_true "
     "symbols_used beam_before best_allowed_beam rate_best_allowed sinr_db switch_class "
     "blockage_start_slot sensing_correct beam_usable"),
])
def test_fields(make, names):
    record = make()
    assert list(record.__dataclass_fields__) == names.split()
    assert record.schema_version == "1.0"


def test_array_types():
    o = observation()
    assert o.rsrp_dbm.dtype == o.sensing_state.dtype == o.sensing_var.dtype == np.float32
    assert o.rsrp_mask.dtype == o.sensing_valid.dtype == np.bool_
    assert o.rsrp_slot.dtype == o.sensing_slot.dtype == np.int64
    assert o.rsrp_dbm.shape == o.rsrp_mask.shape == (8, 64)


@pytest.mark.parametrize("period, steps", [(160, 64), (320, 32), (640, 16), (1280, 8)])
def test_history_covers_1_28_s(period, steps):  # specs/predictor.md, Input
    assert observation(period_slots=period).rsrp_dbm.shape == (steps, 64)


def test_records_cannot_be_changed():
    o = observation()
    with pytest.raises(AttributeError):
        o.t_slot = 1
    with pytest.raises(ValueError, match="read-only"):
        o.rsrp_dbm[0, 0] = 1


def test_record_keeps_its_own_copy():
    mean = np.full(64, -90.0)
    record = forecast(mean_dbm=mean)
    mean[:] = 0
    assert (record.mean_dbm == -90).all()


def test_equality():
    assert observation() == observation()
    assert observation() != observation(current_beam=5)
    assert forecast() != decision()


WRONG = [
    # Types and shapes
    (forecast, {"trajectory_id": 1.5}, "trajectory_id"),
    (forecast, {"trajectory_id": True}, "trajectory_id"),
    (forecast, {"trajectory_id": -1}, "trajectory_id"),
    (forecast, {"mean_dbm": np.zeros(63)}, "mean_dbm"),
    (forecast, {"mean_dbm": np.zeros((64, 1))}, "mean_dbm"),
    (forecast, {"std_db": ["a"] * 64}, "std_db"),
    (forecast, {"std_db": np.ones(64, bool)}, "std_db"),
    (forecast, {"model_id": ""}, "model_id"),
    (forecast, {"model_id": 3}, "model_id"),
    (forecast, {"inference_us": -1}, "inference_us"),
    (forecast, {"target_slot": 20_000}, "target_slot"),
    (observation, {"rsrp_slot": np.zeros(8)}, "rsrp_slot"),
    (observation, {"rsrp_mask": np.ones((8, 64), int)}, "rsrp_mask"),
    (decision, {"data_sent": 1}, "data_sent"),
    (decision, {"top1_prob": float("nan")}, "top1_prob"),
    (decision, {"top1_prob": "1"}, "top1_prob"),
    (decision, {"top1_prob": float("nan")}, "finite"),
    (forecast, {"created_slot": -1}, "created_slot"),
    # Observation
    (observation, {"trajectory_id": -1}, "trajectory_id"),
    (observation, {"t_slot": -1}, "t_slot must be from"),
    (observation, {"rsrp_slot": np.arange(8) - 1}, "rsrp_slot must be from"),
    (observation, {"sensing_slot": [-1, 0]}, "sensing_slot"),
    (observation, {"rsrp_dbm": np.zeros((7, 64))}, "rsrp_dbm must have one row"),
    (observation, {"period_slots": 100}, "period_slots"),
    (observation, {"current_beam": 64}, "current_beam"),
    (observation, {"current_beam": -1}, "current_beam"),
    (observation, {"sensing_reason": ("OK",)}, "sensing_reason"),
    (observation, {"sensing_reason": ("OK", "TARGET_MISMATCH")}, "sensing_reason"),
    (observation, {"sensing_reason": ("OK", "HIDDEN")}, "sensing_reason"),
    (observation, {"sensing_reason": ("FINE", "OK")}, "sensing_reason"),
    (observation, {"sensing_valid": [True, False]}, "sensing_reason"),
    (observation, {"sensing_var": -np.ones((2, 4))}, "sensing_var"),
    (observation, {"sensing_state": np.full((2, 4), np.nan)}, "sensing_state"),
    # BeamDecision
    (decision, {"trajectory_id": -1}, "trajectory_id"),
    (decision, {"decided_slot": -1}, "decided_slot"),
    (decision, {"top1_prob": 1.1}, "top1_prob"),
    (decision, {"policy": "P4"}, "policy"),
    (decision, {"setting": "other"}, "setting"),
    (decision, {"reason": "BECAUSE"}, "reason"),
    (decision, {"apply_slot": 20_000}, "apply_slot"),
    (decision, {"beam_id": 64}, "beam_id"),
    (decision, {"symbols_used": -1}, "symbols_used"),
    (decision, {"top4_prob": 1.1}, "top4_prob"),
    (decision, {"secrecy_outage": -0.1}, "secrecy_outage"),
    (decision, {"blockage_warning_slot": -2}, "blockage_warning_slot"),
    (decision, {"active_beams": [-1, 1, 2, 3, 4, 5, 6, 7]}, "active_beams"),
    (decision, {"active_beams": [-1] * 8}, "active_beams"),
    (decision, {"active_beams": [1, 1, 2, 3, 4, 5, 6, 7]}, "active_beams"),
    (decision, {"active_beams": [1, 2, 3, 4, 5, 6, 7, 64]}, "active_beams"),
    (decision, {"shortlist": [24, 24, 25, 26]}, "shortlist"),
    (decision, {"shortlist": [24, -1, 25, 26]}, "shortlist"),
    (decision, {"allowed": np.arange(64) < 60}, "allowed"),
    (decision, {"policy": "P2", "reason": "NOT_SECURE"}, "NOT_SECURE"),
    (decision, {"reason": "PROBE"}, "main setting"),
    (decision, {"reason": "SEARCH"}, "main setting"),
    # Evaluation
    (evaluation, {"trajectory_id": -1}, "trajectory_id"),
    (evaluation, {"policy": "P4"}, "policy"),
    (evaluation, {"setting": "other"}, "setting"),
    (evaluation, {"decided_slot": -1}, "decided_slot"),
    (evaluation, {"symbols_used": -1}, "symbols_used"),
    (evaluation, {"beam_before": 64}, "beam_before"),
    (evaluation, {"rate": 0.0, "rate_best_allowed": 0.0, "rate_best": -1e-7}, "rate_best"),
    (evaluation, {"rate_best_allowed": -1.0}, "rate_best_allowed"),
    (evaluation, {"blocked_share": 0.5, "regret_blocked": 1.1}, "regret_blocked"),
    (evaluation, {"sinr_db": [0, 0, 0, np.inf]}, "sinr_db"),
    (evaluation, {"best_beam": -1}, "best_beam"),
    (evaluation, {"best_allowed_beam": -2}, "best_allowed_beam"),
    (evaluation, {"rate": -1.0}, "rate"),
    (evaluation, {"rate": 3.1}, "rate_best"),
    (evaluation, {"rate_best_allowed": 3.1}, "rate_best"),
    (evaluation, {"regret": 1.5}, "regret"),
    (evaluation, {"blocked_share": 2.0}, "blocked_share"),
    (evaluation, {"regret_blocked": 0.1}, "regret_blocked"),
    (evaluation, {"interrupted_ms": 21.0}, "interrupted_ms"),
    (evaluation, {"secrecy_outage_true": 2.0}, "secrecy_outage_true"),
    (evaluation, {"secure_claimed": True}, "secure_claimed"),
    (evaluation, {"switch_class": "GOOD"}, "switch_class"),
    (evaluation, {"switch_class": "NO_ALLOWED"}, "NO_ALLOWED"),
    (evaluation, {"best_allowed_beam": -1}, "NO_ALLOWED"),
    (evaluation, {"best_allowed_beam": -1, "switch_class": "NO_ALLOWED"}, "rate_best_allowed"),
    (evaluation, {"blockage_start_slot": -2}, "blockage_start_slot"),
]


@pytest.mark.parametrize("make, values, text", WRONG)
def test_wrong_record(make, values, text):
    with pytest.raises(RecordError, match=text):
        make(**values)


def test_unused_places_are_minus_one():
    d = decision(active_beams=[24, 25] + [-1] * 6, shortlist=[24, -1, -1, -1])
    assert d.active_beams.tolist() == [24, 25] + [-1] * 6


@pytest.mark.parametrize("values", [
    {"mean_dbm": np.full(64, np.nan)}, {"mean_dbm": np.full(64, -20.0)},
    {"std_db": np.full(64, np.inf)}, {"std_db": np.zeros(64)}, {"target_slot": 10_500},
])
def test_invalid_forecast_reaches_the_policy(values):
    """The policy answers it with INVALID (specs/policy.md), so the record must accept it."""
    assert forecast(**values).model_id


def test_p3_without_secure_beam():
    values = {"policy": "P3", "reason": "NOT_SECURE", "allowed": np.zeros(64, bool),
              "shortlist": [-1] * 4}
    assert decision(**values, secrecy_outage=1.0).beam_id == 24
    with pytest.raises(RecordError, match="secrecy_outage"):
        decision(**values, secrecy_outage=0.5)
    with pytest.raises(RecordError, match="NOT_SECURE"):
        decision(**{**values, "allowed": np.arange(64) == 3}, secrecy_outage=1.0)


@pytest.mark.parametrize("reason", ["MODEL_CHECK", "AI_OFF"])
def test_honest_fallback(reason):
    with pytest.raises(RecordError, match="secrecy_outage"):
        decision(policy="P3", reason=reason, secrecy_outage=0.9)
    assert decision(policy="P3", reason=reason, secrecy_outage=1.0)
    assert decision(policy="P2", reason=reason, secrecy_outage=0.9)


@pytest.mark.parametrize("reason, accepted", [
    ("KEEP", False), ("DIRECT", False), ("LATE", True), ("INVALID", True),
    ("MODEL_CHECK", True), ("AI_OFF", True)])
def test_beam_that_is_not_allowed(reason, accepted):
    allowed = np.arange(64) != 24
    values = {"policy": "P3", "reason": reason, "allowed": allowed, "secrecy_outage": 1.0,
              "shortlist": [25, 26, 27, 28]}
    if accepted:
        assert decision(**values)
    else:
        with pytest.raises(RecordError, match="beam_id"):
            decision(**values)


def test_shortlist_holds_only_allowed_beams():
    with pytest.raises(RecordError, match="shortlist"):
        decision(policy="P3", allowed=np.arange(64) != 25)


def test_extended_setting():
    assert decision(setting="extended", reason="PROBE").reason == "PROBE"


def test_evaluation_without_allowed_beam():
    e = evaluation(best_allowed_beam=-1, rate_best_allowed=0.0, switch_class="NO_ALLOWED",
                   sinr_db=[1, 2, 3, 0])
    assert e.best_allowed_beam == -1
    with pytest.raises(RecordError, match="sinr_db"):
        evaluation(best_allowed_beam=-1, rate_best_allowed=0.0, switch_class="NO_ALLOWED")


def test_evaluation_belongs_to_decision():
    check_evaluation(decision(), evaluation())
    for values in ({"trajectory_id": 8}, {"policy": "P2"}, {"setting": "extended"},
                   {"decided_slot": 10_241}, {"symbols_used": 15}):
        with pytest.raises(RecordError, match=next(iter(values))):
            check_evaluation(decision(), evaluation(**values))


@pytest.mark.parametrize("reason", ["NOT_SECURE", "MODEL_CHECK", "AI_OFF"])
def test_fallback_is_not_claimed_as_secure(reason):
    none = reason == "NOT_SECURE"
    d = decision(policy="P3", reason=reason, secrecy_outage=1.0,
                 allowed=np.full(64, not none), shortlist=[-1] * 4)
    check_evaluation(d, evaluation(policy="P3"))
    with pytest.raises(RecordError, match="secure_claimed"):
        check_evaluation(d, evaluation(policy="P3", secure_claimed=True))


def test_all_records_are_covered():
    assert {type(m()) for m in (observation, forecast, decision, evaluation)} == {
        Observation, BeamForecast, BeamDecision, Evaluation}

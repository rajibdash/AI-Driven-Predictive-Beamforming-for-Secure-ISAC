#!/usr/bin/env python3
# Author: Rajib Dash
"""No future data, and missing values are marked (docs/specs/records.md, ML7)."""
import numpy as np
import pytest

from secure_isac.records import RecordError
from tests.helpers.examples import observation

SLOTS = 10_240 - 1280 * np.arange(8)[::-1]


def test_measurement_at_decision_time_is_accepted():
    assert observation(rsrp_slot=SLOTS).rsrp_slot[-1] == 10_240


def test_future_measurement():
    with pytest.raises(RecordError, match="rsrp_slot.*newer"):
        observation(rsrp_slot=SLOTS + 1)


@pytest.mark.parametrize("target", [0, 1])
def test_future_sensing(target):
    slots = [10_000, 10_000]
    slots[target] = 10_241
    with pytest.raises(RecordError, match="sensing_slot.*newer"):
        observation(sensing_slot=slots)


@pytest.mark.parametrize("slots", [SLOTS[::-1], np.full(8, 10_240)])
def test_history_is_in_time_order(slots):
    with pytest.raises(RecordError, match="rsrp_slot.*order"):
        observation(rsrp_slot=slots)


def test_history_has_the_right_length():
    o = observation()
    with pytest.raises(RecordError, match="1.28 s"):
        observation(rsrp_dbm=o.rsrp_dbm[:7], rsrp_mask=o.rsrp_mask[:7], rsrp_slot=SLOTS[:7])
    with pytest.raises(RecordError, match="rsrp_mask"):
        observation(rsrp_mask=o.rsrp_mask[:7])


def test_missing_report_must_be_zero():
    rsrp = observation().rsrp_dbm.copy()
    rsrp[0, 0] = -80
    with pytest.raises(RecordError, match="rsrp_dbm.*missing"):
        observation(rsrp_dbm=rsrp)


@pytest.mark.parametrize("value", [-43.0, -141.0, np.nan])
def test_reported_value_is_in_range(value):  # specs/measurement.md, Measured value
    rsrp = observation().rsrp_dbm.copy()
    rsrp[0, 23] = value
    with pytest.raises(RecordError, match="rsrp_dbm"):
        observation(rsrp_dbm=rsrp)


def test_rejected_sensing_must_be_zero():
    zero = np.zeros((2, 4))
    values = {"sensing_valid": [False, False], "sensing_reason": ("SENSING_OLD", "SENSING_OLD")}
    assert not observation(**values, sensing_state=zero, sensing_var=zero).sensing_valid.any()
    with pytest.raises(RecordError, match="sensing_state.*rejected"):
        observation(**values, sensing_var=zero)
    with pytest.raises(RecordError, match="sensing_var.*rejected"):
        observation(**values, sensing_state=zero)


def test_truck_is_rejected_with_the_user():  # specs/sensing.md, Result of the tests
    keep = np.array([[0], [1]])
    with pytest.raises(RecordError, match="user"):
        observation(sensing_valid=[False, True], sensing_reason=("SENSING_OLD", "OK"),
                    sensing_state=keep * np.ones((2, 4)), sensing_var=keep * np.ones((2, 4)))


def test_hidden_user_is_still_valid():
    assert observation(sensing_reason=("HIDDEN", "OK")).sensing_valid.all()

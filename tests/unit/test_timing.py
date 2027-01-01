# Author: Rajib Dash
"""Behaviour of the slot timing for other patterns and for wrong input."""
from dataclasses import replace

import pytest

from secure_isac.config import load_radio
from secure_isac.timing import slots


@pytest.fixture(scope="module")
def radio(configs):
    return load_radio(configs / "radio" / "main.yaml")


def test_events_are_in_order_and_in_the_right_slots(radio):
    for s in (s for s in range(100) if s % 5 != 4):
        ack, data = slots.ack_slot(radio, s), slots.uplink_data_slot(radio, s)
        assert slots.slot_kind(radio.carrier, ack) == "uplink"
        assert slots.slot_kind(radio.carrier, data) == "uplink"
        assert s < ack < slots.use_slot(radio, ack)
        assert s < data


def test_report_of_a_later_measurement(radio):
    """With 28 symbols, CSI-RS in slot 1 is just in time for slot 4, and in slot 2 it is not."""
    fast = replace(radio, processing=replace(radio.processing, report_symbols=28))
    assert [slots.report_slot(fast, s) for s in (0, 1, 2)] == [4, 4, 9]
    assert slots.report_slot(radio, 1280) == 1289


def test_grant_is_counted_from_the_end_of_the_control_symbols(radio):
    """A grant in slot 1 with 41 symbols of preparation reaches slot 4 with one symbol only."""
    def data_slot(control):
        processing = replace(radio.processing, grant_symbols=41, control_symbols=control)
        return slots.uplink_data_slot(replace(radio, processing=processing), 1)
    assert (data_slot(1), data_slot(2)) == (4, 9)


def test_dci_is_never_in_an_uplink_slot(radio):
    found = {slots.switch_slots(radio, ms / 100).dci_slot for ms in range(300)}
    assert found and all(slots.slot_kind(radio.carrier, s) != "uplink" for s in found)
    assert 23 in found and 25 in found


def test_longer_inference_moves_the_switch(radio):
    """Up to 0.4 ms more keeps the ACK in slot 29 (end-to-end.md). Then it is missed."""
    assert slots.switch_slots(radio, 1.35 + 0.4).use_slot == 32
    assert slots.switch_slots(radio, 1.35 + 0.41).use_slot == 37


def test_other_pattern(radio):
    """With one uplink slot in every two, feedback is faster."""
    other = replace(radio, carrier=replace(radio.carrier, tdd_pattern="DU"))
    assert slots.ack_slot(other, 0) == 3
    assert slots.ack_slot(radio, 0) == 4


def test_wrong_input(radio):
    with pytest.raises(ValueError, match="uplink slot"):
        slots.ack_slot(radio, 4)
    with pytest.raises(ValueError, match="uplink slot"):
        slots.uplink_data_slot(radio, 9)
    with pytest.raises(ValueError, match="start of a TDD period"):
        slots.apply_slot(radio, 3, "P1", True)
    with pytest.raises(ValueError, match="P9"):
        slots.apply_slot(radio, 0, "P9", True)
    with pytest.raises(ValueError, match="negative"):
        slots.slot_kind(radio.carrier, -1)

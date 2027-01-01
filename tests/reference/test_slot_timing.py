# Author: Rajib Dash
"""Slots stated in docs/signalling.md (uplink timing) and docs/specs/measurement.md (timing)."""
from dataclasses import replace

import pytest

from secure_isac.config import load_experiment, load_radio
from secure_isac.timing import slots


@pytest.fixture(scope="module", params=["main", "array_8x8", "array_32x2"])
def radio(configs, request):
    return load_radio(configs / "radio" / f"{request.param}.yaml")


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


def with_time(radio, **symbols):
    """The same settings with another processing time of the device."""
    return replace(radio, processing=replace(radio.processing, **symbols))


def test_pattern(radio):  # signalling.md, TDD pattern and slot timing
    kinds = [slots.slot_kind(radio.carrier, s) for s in range(10)]
    assert kinds == ["downlink", "downlink", "downlink", "special", "uplink"] * 2


def test_symbols(radio):  # signalling.md, TDD pattern, and uplink capacity
    period = [slots.slot_symbols(radio.carrier, s) for s in range(5)]
    downlink, guard, uplink = (sum(s) for s in zip(*period, strict=True))
    assert (downlink, guard, uplink) == (52, 2, 16)
    assert downlink / 70 == pytest.approx(0.74, abs=0.005)
    assert uplink / 70 == pytest.approx(0.23, abs=0.005)
    assert sum(slots.slot_symbols(radio.carrier, s)[2] for s in range(160)) == 512  # 20 ms


@pytest.mark.parametrize("symbols, slot", [(14, 4), (28, 4), (56, 9)])
def test_beam_report(radio, symbols, slot):
    """CSI-RS in slot 0."""
    assert slots.report_slot(with_time(radio, report_symbols=symbols), 0) == slot


@pytest.mark.parametrize("decoding", [20, 24])
@pytest.mark.parametrize("data, ack", [(0, 4), (1, 4), (2, 9), (3, 9)])
def test_harq_ack(radio, decoding, data, ack):
    changed = with_time(radio, decoding_symbols=decoding)
    assert slots.ack_slot(changed, data) == ack
    assert slots.ack_slot(changed, data + 50) == ack + 50


@pytest.mark.parametrize("grant, data", [(0, 4), (1, 4), (2, 9), (3, 9)])
def test_uplink_grant(radio, grant, data):
    """Only grants in slots 0 and 1 reach slot 4. This holds for 1 to 5 control symbols."""
    for control in range(1, 6):
        assert slots.uplink_data_slot(with_time(radio, control_symbols=control), grant) == data


def test_new_beam_starts_in_the_third_slot_after_the_ack(radio):  # scheduler.md, The deadlines
    assert slots.use_slot(radio, 4) == 7
    assert slots.use_slot(radio, 29) == 32


def test_slot_table_follows_from_the_processing_times(radio, e):  # measurement.md, Timing
    """Two separate ways to the same slots: the table in the settings, and the 3GPP limits."""
    table = radio.switching
    assert slots.report_slot(radio, 0) == table.report_slot == 9
    assert slots.switch_slots(radio, 0) == table.conventional
    forecast = slots.forecast_ms(radio, e.predictor)
    assert forecast == pytest.approx(1.35)
    assert slots.switch_slots(radio, forecast) == table.predicted


@pytest.mark.parametrize("policy, active, ms", [
    ("P0", True, 2.75), ("P0-SSB", True, 2.75), ("P0", False, 27.5),
    ("P1", True, 4.0), ("P2", True, 4.0), ("P3", True, 4.0), ("P3", False, 28.75)])
def test_first_slot_with_the_new_beam(radio, policy, active, ms):  # measurement.md, Timing
    for measured in (0, 1280):
        assert slots.apply_slot(radio, measured, policy, active) - measured == ms / 0.125


def test_deadlines(radio, e):  # scheduler.md, T2 and T3; policy.md, LATE
    policy = e.policies[-1]
    use = slots.apply_slot(radio, 0, "P1", True)
    last = use - 6                                                   # T3: 0.75 ms
    assert slots.use_slot(radio, slots.ack_slot(radio, last)) == use
    assert slots.use_slot(radio, slots.ack_slot(radio, last + 1)) > use
    assert not slots.is_late(radio.carrier, policy, use - 8, use)    # T2: 1.0 ms
    assert slots.is_late(radio.carrier, policy, use - 7, use)


def test_scheduler_profile(radio):  # scheduler.md, Timing profile of the MAC scheduler
    """DCI in slot 5, ACK and uplink data in slot 9, and the new beam in slot 12."""
    assert slots.ack_slot(radio, 5) == slots.uplink_data_slot(radio, 5) == 9
    assert slots.use_slot(radio, 9) == 12

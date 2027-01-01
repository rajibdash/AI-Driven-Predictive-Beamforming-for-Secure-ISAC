#!/usr/bin/env python3
# Author: Rajib Dash
"""Slot of each event of a beam change (docs/signalling.md, docs/specs/measurement.md).

Slots are counted from the start of the trajectory, and slot 0 starts a TDD period. An event
takes place in the first slot of the right kind that starts after the processing time. Only
full uplink slots carry reports, HARQ-ACK, and data, and not the special slot.
"""
import math

from .. import config

SYMBOLS = 14  # in one slot
SLOT_KINDS = {"D": "downlink", "S": "special", "U": "uplink"}
CONVENTIONAL = {"P0", "P0-SSB"}  # policies without a forecast
PREDICTED = {"P1", "P2", "P3"}


def slot_kind(carrier: config.Carrier, slot: int):
    """Downlink, special, or uplink."""
    if slot < 0:
        raise ValueError("a slot must not be negative")
    return SLOT_KINDS[carrier.tdd_pattern[slot % len(carrier.tdd_pattern)]]


def slot_symbols(carrier: config.Carrier, slot: int):
    """Number of downlink, guard, and uplink symbols."""
    return {"downlink": (SYMBOLS, 0, 0), "uplink": (0, 0, SYMBOLS),
            "special": (carrier.special_downlink, carrier.special_guard, carrier.special_uplink),
            }[slot_kind(carrier, slot)]


def _first_slot(carrier, symbol, kinds):
    """First slot of one of the kinds that starts at this symbol or later."""
    slot = math.ceil(symbol / SYMBOLS - 1e-9)  # the margin absorbs rounding of times in ms
    while slot_kind(carrier, slot) not in kinds:
        slot += 1
    return slot


def _need_downlink(carrier, slot):
    if slot_kind(carrier, slot) == "uplink":
        raise ValueError(f"slot {slot} is an uplink slot and carries no DCI or downlink data")


def report_slot(radio: config.Radio, measured_slot: int):
    """Slot of the beam report for CSI-RS in measured_slot."""
    ready = (measured_slot + 1) * SYMBOLS + radio.processing.report_symbols
    return _first_slot(radio.carrier, ready, {"uplink"})


def ack_slot(radio: config.Radio, data_slot: int):
    """Slot of the HARQ-ACK for downlink data, or for a DCI with a beam indication."""
    _need_downlink(radio.carrier, data_slot)
    ready = (data_slot + 1) * SYMBOLS + radio.processing.decoding_symbols
    return _first_slot(radio.carrier, ready, {"uplink"})


def uplink_data_slot(radio: config.Radio, grant_slot: int):
    """Slot of the uplink data for a grant in grant_slot."""
    _need_downlink(radio.carrier, grant_slot)
    p = radio.processing
    ready = grant_slot * SYMBOLS + p.control_symbols + p.grant_symbols
    return _first_slot(radio.carrier, ready, {"uplink"})


def use_slot(radio: config.Radio, ack: int):
    """First slot with the new beam after the HARQ-ACK in slot ack."""
    ready = (ack + 1) * SYMBOLS + radio.processing.application_symbols
    return _first_slot(radio.carrier, ready, SLOT_KINDS.values())


def forecast_ms(radio: config.Radio, inference_us):
    """Time from the beam report to the decision: alignment, inference, and policy."""
    p = radio.processing
    return p.alignment_ms + inference_us / 1000 + p.policy_ms


def switch_slots(radio: config.Radio, decision_ms):
    """Slots of a beam change for a measurement in slot 0, derived from the processing times.

    decision_ms is the time from the report to the decision, and 0 for P0.
    """
    decided = (report_slot(radio, 0) + 1) * SYMBOLS + decision_ms / radio.carrier.slot_ms * SYMBOLS
    dci = _first_slot(radio.carrier, decided + radio.processing.advance_slots * SYMBOLS,
                      {"downlink", "special"})
    ack = ack_slot(radio, dci)
    return config.SwitchSlots(dci_slot=dci, ack_slot=ack, use_slot=use_slot(radio, ack))


def apply_slot(radio: config.Radio, measured_slot: int, policy: str, active: bool):
    """First slot with the new beam, from the slot table of the settings.

    For P1 to P3, measured_slot is the time of the decision, also between two measurements.
    active tells if the device can already use the beam. If not, MAC CE activates it first.
    """
    if measured_slot % len(radio.carrier.tdd_pattern) != 0:
        raise ValueError(f"slot {measured_slot} is not the start of a TDD period")
    if policy not in CONVENTIONAL | PREDICTED:
        raise ValueError(f"unknown policy {policy}")
    table = radio.switching
    slots = table.conventional if policy in CONVENTIONAL else table.predicted
    extra = 0 if active else round(table.inactive_extra_ms / radio.carrier.slot_ms)
    return measured_slot + slots.use_slot + extra


def is_late(carrier: config.Carrier, policy: config.Policy, decided_slot: int, apply: int):
    """True if the decision was made too close to the first slot with the new beam."""
    return decided_slot > apply - policy.decision_margin_ms / carrier.slot_ms

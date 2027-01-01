#!/usr/bin/env python3
# Author: Rajib Dash
"""Rules for the content of internal messages that a field table cannot state (M1.10).

Slot commands (S20), beam control for the radio unit (S9), and echo samples (S11). The records
of the study (S16) are carried without a loss.
"""
import numpy as np

from ... import config
from ...records import BeamDecision, BeamForecast, Observation
from ...records.types import GATE_RESULTS, POLICIES, REASONS, SETTINGS
from ...timing.slots import SYMBOLS
from ..bits import MessageError
from .internal import CHANNELS, DOWNLINK, NONE, Received, require

DATA = ("PDCCH", "PDSCH")  # need a payload
MAX_EXPONENT = 112  # every sample that is received then fits in 32 bits
FULL_SCALE = 32767  # of a beam weight, for an amplitude of 1
# Results of check_slot, in the order of the numbers in cpp/include/beam_messages.h
OK, OUTSIDE, DIRECTION, TWO_BEAMS, OVERLAP, PAYLOAD = range(6)


def check_slot(carrier: config.Carrier, slot: int, command: dict):
    """First rule that a slot command breaks, or OK.

    OUTSIDE    an allocation ends after the slot or the carrier, or a wide beam does not exist
    DIRECTION  downlink in uplink symbols, or the other way round, or in the guard
    TWO_BEAMS  two beams in one symbol. The analog antenna forms one beam at a time
    OVERLAP    two allocations use the same resource block in the same symbol
    PAYLOAD    data without content, or content that belongs to no data
    """
    kind = carrier.tdd_pattern[slot % len(carrier.tdd_pattern)]
    down = {"D": SYMBOLS, "S": carrier.special_downlink, "U": 0}[kind]
    up = {"D": SYMBOLS, "S": SYMBOLS - carrier.special_uplink, "U": 0}[kind]
    beams = [-1] * SYMBOLS
    used = np.zeros((SYMBOLS, carrier.resource_blocks), bool)
    payloads, sent = command["payloads"], set()
    for a in command["allocations"]:
        first, last = a["first_symbol"], a["first_symbol"] + a["symbols"]
        low, high = a["first_block"], a["first_block"] + a["blocks"]
        if last > SYMBOLS or high > carrier.resource_blocks or a["wide"] and a["beam"] > 7:
            return OUTSIDE
        channel = CHANNELS[a["channel"]]
        if (last > down) if channel in DOWNLINK else (first < up):
            return DIRECTION
        beam = a["beam"] + 64 * a["wide"]
        if any(b not in (-1, beam) for b in beams[first:last]):
            return TWO_BEAMS
        beams[first:last] = [beam] * (last - first)
        if used[first:last, low:high].any():
            return OVERLAP
        used[first:last, low:high] = True
        number = a["payload"]
        if (channel in DATA) != (number != NONE) or number != NONE and number >= len(payloads):
            return PAYLOAD
        sent.add(number)
    return OK if len(sent - {NONE}) == len(payloads) else PAYLOAD


def beam_control(command: dict):
    """S9: beams of the symbols of a checked slot command, as few sections as possible.

    The radio unit needs to know only when the beam changes, and not what is sent.
    """
    beams: list[tuple | None] = [None] * SYMBOLS
    for a in command["allocations"]:
        value = int(CHANNELS[a["channel"]] not in DOWNLINK), a["wide"], a["beam"]
        for symbol in range(a["first_symbol"], a["first_symbol"] + a["symbols"]):
            beams[symbol] = value
    sections: list[dict] = []
    for symbol, beam in enumerate(beams):
        if beam is None:
            continue
        if symbol > 0 and beams[symbol - 1] == beam:
            sections[-1]["symbols"] += 1
        else:
            sections.append({"first_symbol": symbol, "symbols": 1, "first_block": 0,
                             "blocks": 275, "uplink": beam[0], "wide": beam[1], "beam": beam[2]})
    return {"sections": sections}


def pack_weights(weights):
    """S10: real and imaginary parts of 64 beam weights, with 16 bits each.

    The amplitude of an element is at most 1, as in a weight vector with a total power of 1.
    The level is part of the message, so a weaker beam stays weaker.
    """
    parts = np.asarray(weights, np.complex128)
    require(parts.shape == (64,) and np.isfinite(parts).all() and (np.abs(parts) <= 1).all(),
            "64 weights with an amplitude of at most 1 are needed")
    return {"real": [int(v) for v in np.rint(parts.real * FULL_SCALE)],
            "imaginary": [int(v) for v in np.rint(parts.imag * FULL_SCALE)]}


def unpack_weights(section: dict):
    """Weights of a received section."""
    return (np.array(section["real"]) + 1j * np.array(section["imaginary"])) / FULL_SCALE


# Echo samples ---------------------------------------------------------------------------

def pack_samples(samples):
    """S11: 16 bits for each part of a sample, and one exponent for all of them.

    The strongest part uses the whole range, so the rounding error stays 90 dB below it. Echoes
    are far weaker than the leftover of the own transmission, which sets the level.
    """
    parts = np.ascontiguousarray(samples, np.complex64).view(np.float32)
    require(len(parts) > 0 and np.isfinite(parts).all(), "the samples must be finite numbers")
    largest = float(np.abs(parts).max())
    exponent = int(np.frexp(largest)[1]) - 15 if largest > 0 else 0
    if largest > 0 and np.rint(np.ldexp(largest, -exponent)) > 32767:
        exponent += 1
    exponent = max(exponent, -126)
    require(exponent <= MAX_EXPONENT, "the samples are too large")
    scaled = np.rint(np.ldexp(parts.astype(np.float64), -exponent))
    return exponent, scaled.astype(">i2").tobytes()


def unpack_samples(exponent: int, content: bytes):
    """Complex samples of a message."""
    require(len(content) % 4 == 0 and -126 <= exponent <= MAX_EXPONENT, "no valid samples")
    parts = np.ldexp(np.frombuffer(content, ">i2").astype(np.float64), exponent)
    return parts.astype(np.float32).view(np.complex64)


# Records --------------------------------------------------------------------------------

def _flags(values):
    """64 truth values as two numbers. The first value is the lowest bit of the first number."""
    packed = np.packbits(np.asarray(values, bool), bitorder="little").tobytes()
    return [int.from_bytes(packed[i:i + 4], "little") for i in (0, 4)]


def _values(flags):
    data = b"".join(int(f).to_bytes(4, "little") for f in flags)
    return np.unpackbits(np.frombuffer(data, np.uint8), bitorder="little").astype(bool)


def _plain(array):
    return [v.item() for v in np.asarray(array).ravel()]


def record_content(record):
    """Name and content of the message for a record."""
    if isinstance(record, Observation):
        return "Observation", {
            "trajectory_id": record.trajectory_id, "t_slot": record.t_slot,
            "period_slots": record.period_slots, "current_beam": record.current_beam,
            "history": [{"slot": int(s), "reported": _flags(m), "rsrp_dbm": _plain(v)}
                        for s, m, v in zip(record.rsrp_slot, record.rsrp_mask, record.rsrp_dbm,
                                           strict=True)],
            "sensing_state": _plain(record.sensing_state),
            "sensing_var": _plain(record.sensing_var),
            "sensing_slot": _plain(record.sensing_slot),
            "sensing_valid": [int(v) for v in record.sensing_valid],
            "sensing_reason": [GATE_RESULTS.index(r) for r in record.sensing_reason]}
    if isinstance(record, BeamForecast):
        return "BeamForecast", {
            "trajectory_id": record.trajectory_id, "created_slot": record.created_slot,
            "target_slot": record.target_slot, "mean_dbm": _plain(record.mean_dbm),
            "std_db": _plain(record.std_db), "model_id": record.model_id.encode("utf-8"),
            "inference_us": record.inference_us}
    require(isinstance(record, BeamDecision), "this record is not sent")
    content = {name: getattr(record, name) for name in (
        "trajectory_id", "decided_slot", "apply_slot", "beam_id", "symbols_used", "top1_prob",
        "top4_prob", "secrecy_outage", "blockage_warning_slot")}
    return "BeamDecision", {
        **content, "policy": POLICIES.index(record.policy),
        "setting": SETTINGS.index(record.setting), "reason": REASONS.index(record.reason),
        "data_sent": int(record.data_sent), "allowed": _flags(record.allowed),
        "active_beams": _plain(record.active_beams), "shortlist": _plain(record.shortlist)}


def read_record(message: Received):
    """Record of a received message. The rules of the record are checked again."""
    c = dict(message.content)
    if message.name == "Observation":
        history = c.pop("history")
        return Observation(
            **{**c, "sensing_state": np.array(c["sensing_state"], np.float32).reshape(2, 4),
               "sensing_var": np.array(c["sensing_var"], np.float32).reshape(2, 4),
               "sensing_valid": np.array(c["sensing_valid"], bool),
               "sensing_reason": tuple(GATE_RESULTS[r] for r in c["sensing_reason"])},
            rsrp_slot=np.array([h["slot"] for h in history]),
            rsrp_mask=np.array([_values(h["reported"]) for h in history]),
            rsrp_dbm=np.array([h["rsrp_dbm"] for h in history], np.float32))
    if message.name == "BeamForecast":
        try:
            c["model_id"] = c["model_id"].decode("utf-8")
        except UnicodeDecodeError as error:
            raise MessageError("model_id is not a text") from error
        return BeamForecast(**c)
    require(message.name == "BeamDecision", "this message holds no record")
    return BeamDecision(**{
        **c, "policy": POLICIES[c["policy"]], "setting": SETTINGS[c["setting"]],
        "reason": REASONS[c["reason"]], "data_sent": bool(c["data_sent"]),
        "allowed": _values(c["allowed"])})

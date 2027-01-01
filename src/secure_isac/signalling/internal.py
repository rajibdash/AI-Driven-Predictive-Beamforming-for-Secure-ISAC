# Author: Rajib Dash
"""Messages without bits of a standard: inside the base station (M1.10), and between network
units (M1.11).

FORMAT OF THIS STUDY. The messages carry the content of FAPI, O-RAN, F1, E1, and Xn, but not
their bits, and do not work with a product. Messages to the device follow 3GPP (see uper.py).

    header   magic 0x5349, version, type, sequence number, slot, length of the content
    content  fields in the order of MESSAGES, most significant octet first
    trailer  CRC-32 of header and content

slot is the slot in which a command is executed, or in which a result was measured. A list
starts with its number of entries (16 bits), and octets with their length (32 bits). A payload
starts with its number of bits, and the bits behind the last one are 0.
"""
import math
import struct
import zlib
from pathlib import Path
from typing import Any, NamedTuple

from .bits import Message, MessageError, number

TABLE = Path("cpp/src/internal_schema.inc")
MAGIC, VERSION = 0x5349, 1
HEADER = struct.Struct(">HBBIII")
MAX_CONTENT = 1 << 20
NONE = 0xFFFF  # index of a payload: there is none

CHANNELS = ("SSB", "PDCCH", "PDSCH", "CSI-RS", "TRS", "SENSING", "PUCCH", "PUSCH", "SRS", "PRACH")
DOWNLINK = CHANNELS[:6]
REPORTS = ("HARQ-ACK", "BEAM-REPORT", "SCHEDULING-REQUEST")
TARGETS = ("USER", "TRUCK", "OTHER")
GATE = ("OK", "HIDDEN", "SENSING_OLD", "SENSING_INCONSISTENT", "TARGET_MISMATCH",
        "TARGET_AMBIGUOUS")
POLICIES = ("P0", "P0-SSB", "P1", "P2", "P3")
SETTINGS = ("main", "extended")
REASONS = ("KEEP", "DIRECT", "PROBE", "SEARCH", "LATE", "AI_OFF", "MODEL_CHECK", "INVALID",
           "NOT_SECURE")

# Between network units
CIPHERS = ("nea0", "nea1", "nea2", "nea3")  # nea0 leaves the data readable
WISHES = ("REQUIRED", "PREFERRED", "NOT_NEEDED")  # ciphering of a bearer
REFUSALS = ("NONE", "CAPABILITY")
LINK_CAUSES = ("BEAM_RECOVERY_FAILED", "RANDOM_ACCESS_FAILED", "RLC_RETRANSMISSIONS")
MODEL_COMMANDS = ("LOAD", "ACTIVATE", "ROLLBACK", "OFF")
COUNTERS = ("DECISIONS", "SWITCHES", "PAUSED", "MEASUREMENT_SYMBOLS",
            *(f"REASON_{r}" for r in REASONS))

# Types of a number, with their code for struct
NUMBERS = {"u8": "B", "u16": "H", "u32": "I", "i8": "b", "i16": "h", "i32": "i", "f32": "f",
           "f64": "d"}
KINDS = ("u8", "u16", "u32", "i8", "i16", "i32", "f32", "f64", "any32", "list", "bytes", "bits")
WHOLE = KINDS[:6]
U32 = (1 << 32) - 1


class Field(NamedTuple):
    """Field of a message."""

    name: str
    kind: str                   # of KINDS. any32 is a f32 that may also be NaN or infinite
    low: float                  # limits of the value, or of the number of entries, octets, or bits
    high: float
    length: int = 1             # more than one: an array of fixed length
    fields: tuple["Field", ...] = ()  # of each entry of a list


def _flag(name, count=1):
    return Field(name, "u8", 0, 1, count)


def _name(name, names, count=1):
    """Number of a name in a tuple of this module."""
    return Field(name, "u8", 0, len(names) - 1, count)


def _list(name, low, high, *fields):
    return Field(name, "list", low, high, 1, fields)


_SLOT = ("u32", 0, U32)
_PLACE = (Field("first_symbol", "u8", 0, 13), Field("symbols", "u8", 1, 14),
          Field("first_block", "u16", 0, 274), Field("blocks", "u16", 1, 275))
_DEVICE = Field("device", "u16", 1, 0xFFF2)  # C-RNTI (TS 38.321, Table 7.1-1)
_FLOAT = (-3.4e38, 3.4e38)
_BEARER = Field("bearer", "u8", 1, 32)
_CONTEXT = Field("context", "u32", 0, U32)  # number of the device between CU and DU
_MODEL = Field("model_id", "bytes", 1, 255)

MESSAGES: dict[str, tuple[str, tuple[Field, ...]]] = {
    # I5 and I6: RLC and MAC
    "BufferStatus": ("I5", (_list(
        "bearers", 0, 1024, _DEVICE, Field("bearer", "u8", 1, 32), Field("octets", "u32", 0, U32),
        Field("oldest_ms", "u16", 0, 0xFFFF)),)),
    "SendRequest": ("I6", (_list(
        "bearers", 0, 1024, _DEVICE, Field("bearer", "u8", 1, 32),
        Field("octets", "u32", 1, U32)),)),
    # S20: MAC and PHY
    "SlotCommand": ("S20", (
        _list("allocations", 0, 64, _name("channel", CHANNELS),
              Field("device", "u16", 0, 0xFFFF), _flag("wide"), Field("beam", "u8", 0, 63),
              *_PLACE, Field("mcs", "u8", 0, 31), Field("harq_process", "u8", 0, 15),
              Field("redundancy", "u8", 0, 3), Field("payload", "u16", 0, NONE)),
        _list("payloads", 0, 64, Field("content", "bits", 1, 8 * 200_000)))),
    "SlotTick": ("S20", (Field("frame", "u16", 0, 1023), Field("slot_in_frame", "u8", 0, 79))),
    "UplinkResult": ("S20", (
        _list("reports", 0, 256, _DEVICE, _name("kind", REPORTS),
              Field("content", "bits", 1, 1706)),
        _list("blocks", 0, 64, _DEVICE, Field("harq_process", "u8", 0, 15), _flag("received")),
        _list("sounding", 0, 1024, _DEVICE, Field("beam", "u8", 0, 63),
              Field("rsrp_dbm", "f32", -200, 0)))),
    # S9 and S10: PHY and radio unit
    "BeamControl": ("S9", (_list(
        "sections", 0, 64, *_PLACE, _flag("uplink"), _flag("wide"), Field("beam", "u8", 0, 63)),)),
    "BeamWeights": ("S10", (_list(
        "sections", 0, 14, *_PLACE, _flag("uplink"),
        Field("real", "i16", -32767, 32767, 64), Field("imaginary", "i16", -32767, 32767, 64)),)),
    # S11 and I13: radio unit and sensing receiver
    "EchoSamples": ("S11", (
        Field("update", "u32", 0, U32), Field("group", "u8", 0, 13), Field("symbol", "u8", 0, 13),
        Field("beam", "u8", 0, 63), Field("channel", "u8", 0, 15),
        Field("first_subcarrier", "u16", 0, 3299), Field("exponent", "i8", -126, 112),
        Field("samples", "bytes", 4, 4 * 3300))),
    # I11: sensing and trust gate. Detections, as the tracks belong to the trust gate. A second
    # target near the user must reach it too, so there can be more than two
    "SensingResult": ("I11", (Field("update", "u32", 0, U32), _list(
        "detections", 0, 16, _name("target", TARGETS), Field("slot", *_SLOT),
        Field("azimuth_deg", "f32", -90, 90), Field("range_m", "f32", 0, 10_000),
        Field("radial_speed_mps", "f32", -500, 500), Field("echo_sinr_db", "f32", -100, 100)))),
    # S16 with I7 and I8: the records of docs/specs/records.md
    "Observation": ("S16", (
        Field("trajectory_id", "u32", 0, U32), Field("t_slot", *_SLOT),
        Field("period_slots", "u16", 160, 1280), Field("current_beam", "u8", 0, 63),
        _list("history", 8, 64, Field("slot", *_SLOT), Field("reported", "u32", 0, U32, 2),
              Field("rsrp_dbm", "f32", -140, 0, 64)),
        Field("sensing_state", "f32", *_FLOAT, 8), Field("sensing_var", "f32", 0, 3.4e38, 8),
        Field("sensing_slot", "u32", 0, U32, 2), _flag("sensing_valid", 2),
        _name("sensing_reason", GATE, 2))),
    "BeamForecast": ("S16", (
        Field("trajectory_id", "u32", 0, U32), Field("created_slot", *_SLOT),
        Field("target_slot", *_SLOT), Field("mean_dbm", "any32", *_FLOAT, 64),
        Field("std_db", "any32", *_FLOAT, 64), Field("model_id", "bytes", 1, 255),
        Field("inference_us", "u32", 0, U32))),
    "BeamDecision": ("S16", (
        Field("trajectory_id", "u32", 0, U32), _name("policy", POLICIES),
        _name("setting", SETTINGS), Field("decided_slot", *_SLOT), Field("apply_slot", *_SLOT),
        Field("beam_id", "u8", 0, 63), Field("active_beams", "i8", -1, 63, 8),
        Field("allowed", "u32", 0, U32, 2), Field("shortlist", "i8", -1, 63, 4),
        Field("symbols_used", "u32", 0, U32), Field("top1_prob", "f64", 0, 1),
        Field("top4_prob", "f64", 0, 1), Field("secrecy_outage", "f64", 0, 1),
        _flag("data_sent"), Field("blockage_warning_slot", "i32", -1, (1 << 31) - 1),
        _name("reason", REASONS))),
    # I1 and I2: CU and DU, with the content of F1. RRC octets are those of TS 38.331
    "ContextRequest": ("S8", (
        _CONTEXT, Field("capability", "bytes", 1, 9000),  # UECapabilityInformation
        _list("bearers", 1, 32, _BEARER, Field("priority", "u8", 1, 127),
              Field("delay_budget_ms", "u16", 1, 1000), Field("loss_exponent", "u8", 1, 9),
              Field("guaranteed_kbps", "u32", 0, U32)),
        _list("flows", 1, 64, Field("flow", "u8", 0, 63), _BEARER))),  # S22
    "ContextAnswer": ("S8", (
        _CONTEXT, Field("device", "u16", 0, 0xFFF2), _name("refusal", REFUSALS),
        Field("cell_group", "bytes", 0, 9000))),  # CellGroupConfig
    "LinkFailure": ("S8", (_CONTEXT, _name("cause", LINK_CAUSES))),
    "CellLoad": ("S8", (
        Field("cell", "u16", 0, 1007), Field("downlink_share", "f32", 0, 1),
        Field("uplink_share", "f32", 0, 1), Field("devices", "u16", 0, 0xFFFF))),
    # I3: the two parts of the CU, with the content of E1. This study never sends a key
    "BearerSecurity": ("S23", (_CONTEXT, _list(
        "bearers", 1, 32, _BEARER, _name("cipher", CIPHERS), _name("wish", WISHES)))),
    "BearerSecurityResult": ("S23", (_CONTEXT, _list(
        "bearers", 1, 32, _BEARER, _flag("accepted"), _flag("ciphered")))),
    # I15: CU to the policy in the DU. Bearers that are not listed are not ciphered
    "CipheringState": ("I15", (_CONTEXT, _list(
        "bearers", 0, 32, _BEARER, _flag("ciphered")))),
    # I16: management and the policy. 64 bits, as 0.05 with 32 bits is above 0.05
    "PolicyLimits": ("S12", (
        Field("first_slot", *_SLOT), Field("end_slot", *_SLOT), Field("max_outage", "f64", 0, 1),
        Field("min_rate", "f64", 0, 100), Field("max_sensing_error_m", "f64", 0, 1000),
        Field("max_probe_symbols", "u16", 0, 0xFFFF), Field("max_power_w", "f64", 0, 1e6))),
    "ModelCommand": ("S13", (
        _name("command", MODEL_COMMANDS), _MODEL, Field("sha256", "bytes", 32, 32),
        _flag("released"))),  # by a person
    "ModelStatus": ("S13", (
        Field("model_id", "bytes", 0, 255), _flag("active"), Field("forecasts", "u32", 0, U32),
        Field("mean_error", "f32", -1000, 1000), Field("std_error", "f32", 0, 1000))),
    "CounterReport": ("S25", (
        Field("first_slot", *_SLOT), Field("end_slot", *_SLOT), _list(
            "counters", 0, 64, _name("counter", COUNTERS), Field("value", "u32", 0, U32)))),
    # S14: two base stations with equal slot numbers. Beams that the neighbour plans
    "NeighbourBeams": ("S14", (
        Field("cell", "u16", 0, 1007), Field("first_slot", *_SLOT), _list(
            "beams", 0, 1024, Field("offset", "u16", 0, 1279), Field("slots", "u16", 1, 1280),
            Field("first_block", "u16", 0, 274), Field("blocks", "u16", 1, 275),
            _flag("wide"), Field("beam", "u8", 0, 63)))),
}
NAMES = tuple(MESSAGES)


class Received(NamedTuple):
    """Checked content of a message, and its header."""

    name: str
    sequence: int
    slot: int
    content: dict


def require(condition, text):
    """Refuse a message if the condition does not hold."""
    if not condition:
        raise MessageError(text)


def encode(name: str, slot: int, content: dict, sequence: int = 0):
    """Octets of a message."""
    require(name in MESSAGES, f"{name} is unknown")
    for value, text in ((slot, "slot"), (sequence, "sequence")):
        require(type(value) is int and 0 <= value <= U32, f"{text} = {value}")
    out = bytearray(HEADER.size)
    _write(out, MESSAGES[name][1], content, name)
    size = len(out) - HEADER.size
    require(size <= MAX_CONTENT, "the message is too long")
    HEADER.pack_into(out, 0, MAGIC, VERSION, NAMES.index(name) + 1, sequence, slot, size)
    return bytes(out + zlib.crc32(out).to_bytes(4))


def decode(data: bytes):
    """Message of received octets."""
    require(len(data) >= HEADER.size + 4, "the message is too short")
    magic, version, kind, sequence, slot, size = HEADER.unpack_from(data)
    require((magic, version) == (MAGIC, VERSION), "another format or version")
    require(1 <= kind <= len(NAMES), f"message type {kind} is unknown")
    require(size <= MAX_CONTENT and len(data) == HEADER.size + size + 4, "wrong length")
    require(zlib.crc32(data[:-4]) == int.from_bytes(data[-4:]), "the checksum does not match")
    name = NAMES[kind - 1]
    content, end = _read(memoryview(data)[:-4], HEADER.size, MESSAGES[name][1])
    require(end == len(data) - 4, "octets after the end")
    return Received(name, sequence, slot, content)


def _number(field, value):
    """Value that is sent. Nothing is rounded or cut off without an error."""
    if field.kind not in WHOLE:
        require(isinstance(value, (int, float)) and not isinstance(value, bool),
                f"{field.name} = {value!r} is not a number")
        value = float(value)
        if field.kind == "any32" and not math.isfinite(value):
            return math.nan if math.isnan(value) else value
    else:
        require(type(value) is int, f"{field.name} = {value!r} is not a whole number")
    require(field.low <= value <= field.high, f"{field.name} = {value} is out of range")
    return value


def _write(out, fields, content, where):
    require(isinstance(content, dict) and content.keys() == {f.name for f in fields},
            f"{where}: missing or unknown fields")
    for field in fields:
        value = content[field.name]
        if field.kind == "list":
            require(isinstance(value, (list, tuple)) and field.low <= len(value) <= field.high,
                    f"{field.name}: wrong number of entries")
            out += len(value).to_bytes(2)
            for entry in value:
                _write(out, field.fields, entry, field.name)
        elif field.kind == "bytes":
            require(isinstance(value, bytes) and field.low <= len(value) <= field.high,
                    f"{field.name}: wrong number of octets")
            out += len(value).to_bytes(4) + value
        elif field.kind == "bits":
            data = _payload(field, value)
            out += value.bits.to_bytes(4) + data
        else:
            out += _struct(field).pack(*(_number(field, v) for v in _values(field, value)))


def _struct(field):
    return struct.Struct(f">{field.length}{NUMBERS[field.kind.replace('any', 'f')]}")


def _values(field, value):
    """All values of a field as a list."""
    values = [value] if field.length == 1 else value
    require(isinstance(values, (list, tuple)) and len(values) == field.length,
            f"{field.name}: wrong number of values")
    return values


def _payload(field, value):
    """Octets of a payload whose length is right, and whose spare bits are 0."""
    require(isinstance(value, Message) and type(value.bits) is int
            and isinstance(value.data, bytes) and field.low <= value.bits <= field.high,
            f"{field.name}: wrong number of bits")
    number(value)
    return value.data


def _take(data, at, size):
    require(at + size <= len(data), "the content is too short")
    return data[at:at + size], at + size


def _read(data, at, fields):
    content: dict[str, Any] = {}
    for field in fields:
        if field.kind == "list":
            part, at = _take(data, at, 2)
            count = int.from_bytes(part)
            require(field.low <= count <= field.high, f"{field.name}: wrong number of entries")
            entries = []
            for _ in range(count):
                entry, at = _read(data, at, field.fields)
                entries.append(entry)
            content[field.name] = entries
        elif field.kind == "bytes":
            part, at = _take(data, at, 4)
            size = int.from_bytes(part)
            require(field.low <= size <= field.high, f"{field.name}: wrong number of octets")
            part, at = _take(data, at, size)
            content[field.name] = bytes(part)
        elif field.kind == "bits":
            part, at = _take(data, at, 4)
            bits = int.from_bytes(part)
            require(field.low <= bits <= field.high, f"{field.name}: wrong number of bits")
            part, at = _take(data, at, (bits + 7) // 8)
            content[field.name] = Message(bytes(part), bits)
            _payload(field, content[field.name])
        else:
            code = _struct(field)
            part, at = _take(data, at, code.size)
            values = [_number(field, v) for v in code.unpack(part)]
            content[field.name] = values[0] if field.length == 1 else values
    return content, at


# Row of numbers for the C++ library ----------------------------------------------------------

def to_row(name: str, content: dict):
    """Numbers of a message in the order of its fields, and its octets one after the other.

    Limits are left to the library. Only what a float of 64 bits cannot hold is refused here.
    """
    row: list[float] = []
    octets = bytearray()

    def add(fields, part):
        require(isinstance(part, dict) and part.keys() == {f.name for f in fields},
                "missing or unknown fields")
        for field in fields:
            value = part[field.name]
            if field.kind == "list":
                require(isinstance(value, (list, tuple)), f"{field.name}: a list is needed")
                row.append(len(value))
                for entry in value:
                    add(field.fields, entry)
            elif field.kind == "bytes":
                require(isinstance(value, bytes), f"{field.name}: octets are needed")
                row.extend((len(octets), len(value)))
                octets.extend(value)
            elif field.kind == "bits":
                row.extend((len(octets), value.bits))
                octets.extend(_payload(field, value))
            else:
                for v in _values(field, value):
                    fits = type(v) is int and abs(v) < 1 << 53 or (
                        type(v) is float and field.kind not in WHOLE)
                    require(fits, f"{field.name} = {v!r} is not valid")
                    row.append(v)
    add(MESSAGES[name][1], content)
    return row, bytes(octets)


def from_row(name: str, row, data: bytes):
    """Content from the row of a message that the library has checked."""
    source = iter(row)

    def take(fields):
        part: dict[str, Any] = {}
        for field in fields:
            if field.kind == "list":
                part[field.name] = [take(field.fields) for _ in range(int(next(source)))]
            elif field.kind == "bytes":
                start, size = int(next(source)), int(next(source))
                part[field.name] = data[start:start + size]
            elif field.kind == "bits":
                start, size = int(next(source)), int(next(source))
                part[field.name] = Message(data[start:start + (size + 7) // 8], size)
            else:
                values = [int(next(source)) if field.kind in WHOLE else next(source)
                          for _ in range(field.length)]
                part[field.name] = values[0] if field.length == 1 else values
        return part
    return take(MESSAGES[name][1])


def write_table():
    """Text of the C++ table. An entry of a list stands right behind the list."""
    rows: list[str] = []
    starts: list[int] = []

    def add(fields):
        for field in fields:
            at = len(rows)
            rows.append("")
            if field.kind == "list":
                add(field.fields)
            rows[at] = (f"    {{{KINDS.index(field.kind)}, {field.length}, "
                        f"{len(rows) - at - 1}, {float(field.low)!r}, {float(field.high)!r}}},")
    for _, fields in MESSAGES.values():
        starts.append(len(rows))
        add(fields)
    starts.append(len(rows))
    return "\n".join([
        "// Author: Rajib Dash", "//",
        "// Messages inside the base station, a format of this study. Written by",
        "// src/secure_isac/signalling/internal.py. Do not change this file by hand.",
        f"constexpr Field kFields[{len(rows)}] = {{", *rows, "};",
        f"constexpr int32_t kStarts[{len(starts)}] = {{{', '.join(map(str, starts))}}};", ""])


if __name__ == "__main__":
    TABLE.write_text(write_table(), "utf-8")

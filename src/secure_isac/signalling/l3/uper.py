#!/usr/bin/env python3
# Author: Rajib Dash
"""Unaligned packed encoding rules (X.691) for the RRC messages of TS 38.331.

A message is described by rrc_schema.json (see asn1.py). Values in Python:

    SEQUENCE      dict, without the optional fields that are absent
    CHOICE        (name of the alternative, value)
    ENUMERATED    name
    BIT STRING    text of 0 and 1
    OCTET STRING  bytes, or the value of the message it contains
    NULL          None

Groups that were added in a later release have a length, so a receiver can skip the ones it does
not know. Anything else that is unknown or not supported is refused: its length is not known, so
the bits after it cannot be read.
"""
import json

from ..bits import Message, MessageError, Reader, Writer, number
from .asn1 import SCHEMA

MAX_OCTETS = 9000     # largest data unit of PDCP (TS 38.323, 4.3.1)
TWO_OCTETS = 1 << 14  # lengths from here on are sent in parts, which RRC does not need
MAX_GROUPS = 64

TYPES = json.loads(SCHEMA.read_text("utf-8"))


def resolve(kind):
    """Definition behind a name."""
    while isinstance(kind, str):
        kind = TYPES[kind]
    return kind


def _require(condition, text):
    if not condition:
        raise MessageError(text)


def _count_bits(entries):
    """Bits that choose one of a number of entries."""
    return (entries - 1).bit_length()


def encode_message(name: str, value):
    """Octets of an RRC message, such as DL-DCCH-Message."""
    data = encode(name, value)
    _require(len(data) <= MAX_OCTETS, "the message is too long")
    return data


def decode_message(name: str, data: bytes):
    """Value of a received RRC message."""
    _require(0 < len(data) <= MAX_OCTETS, "wrong length of the message")
    return decode(name, data)


def encode(kind, value):
    """Complete encoding: whole octets, and at least one."""
    out = Writer()
    _write(out, resolve(kind), value, "message")
    message = out.message()
    return message.data or b"\0"


def decode(kind, data: bytes):
    """Value of a complete encoding."""
    source = Reader(Message(data, 8 * len(data)))
    value = _read(source, resolve(kind))
    empty = source.left == 8 * len(data)
    _require(source.left < 8 or empty and source.left == 8, "octets after the end")
    _require(source.read(source.left) == 0, "bits after the end")
    return value


def _write_octets(out, data):
    """Length and octets."""
    if len(data) < 128:
        out.write(len(data), 8, "length")
    else:
        _require(len(data) < TWO_OCTETS, "a part of the message is too long")
        out.write(0b10 << 14 | len(data), 16, "length")
    out.write(number(Message(data, 8 * len(data))), 8 * len(data), "octets")


def _read_octets(source):
    size = source.read(7) if not source.read(1) else None
    if size is None:
        _require(source.read(1) == 0, "a part of the message is too long")
        size = source.read(14)
    return source.read(8 * size).to_bytes(size)


def _write(out, kind, value, name):
    """Add one value."""
    what = kind[0]
    if what == "seq":
        _write_fields(out, kind, value, name)
    elif what == "choice":
        _require(isinstance(value, tuple) and len(value) == 2, f"{name}: a pair is needed")
        names = [n for n, _ in kind[1]]
        _require(value[0] in names, f"{name}: {value[0]} is unknown")
        out.write(0, int(kind[2]), name)
        index = names.index(value[0])
        out.write(index, _count_bits(len(names)), name)
        _write(out, resolve(kind[1][index][1]), value[1], value[0])
    elif what == "list":
        _require(isinstance(value, (list, tuple)) and kind[2] <= len(value) <= kind[3],
                 f"{name}: wrong number of entries")
        out.write(len(value) - kind[2], _count_bits(kind[3] - kind[2] + 1), name)
        for item in value:
            _write(out, resolve(kind[1]), item, name)
    elif what == "int":
        _require(type(value) is int and kind[1] <= value <= kind[2], f"{name} = {value}")
        out.write(value - kind[1], _count_bits(kind[2] - kind[1] + 1), name)
    elif what == "enum":
        _require(value in kind[1], f"{name}: {value} is unknown")
        out.write(0, int(kind[2]), name)
        out.write(kind[1].index(value), _count_bits(len(kind[1])), name)
    elif what == "bool":
        _require(isinstance(value, bool), f"{name} is not true or false")
        out.write(int(value), 1, name)
    elif what == "bits":
        _require(isinstance(value, str) and kind[1] <= len(value) <= kind[2]
                 and set(value) <= {"0", "1"}, f"{name}: wrong bits")
        out.write(len(value) - kind[1], _count_bits(kind[2] - kind[1] + 1), name)
        out.write(int(value or "0", 2), len(value), name)
    elif what == "octets":
        _require(isinstance(value, bytes), f"{name}: octets are needed")
        _write_octets(out, value)
    elif what == "containing":
        _write_octets(out, encode(kind[1], value))
    else:
        _require(what == "null" and value is None, f"{name} is not supported")


def _write_fields(out, kind, value, name):
    """Extension bit, one bit for each optional field, the fields, and then the added groups."""
    _, root, extended, groups = kind
    _require(isinstance(value, dict), f"{name}: fields are needed")
    known = {f[0] for f in root}.union(f[0] for g in groups for f in g)
    _require(value.keys() <= known, f"{name}: unknown field")
    present = [any(f[0] in value for f in group) for group in groups]
    if extended:
        out.write(int(any(present)), 1, name)
    for field, _, optional in root:
        _require(optional or field in value, f"{field} is missing")
        if optional:
            out.write(int(field in value), 1, field)
    for field, content, _ in root:
        if field in value:
            _write(out, resolve(content), value[field], field)
    if any(present):
        out.write(len(groups) - 1, 7, name)
        for bit in present:
            out.write(int(bit), 1, name)
        for group, bit in zip(groups, present, strict=True):
            if bit:
                part = {f[0]: value[f[0]] for f in group if f[0] in value}
                _write_octets(out, encode(["seq", group, False, []], part))


def _read(source, kind):
    """Take one value."""
    what = kind[0]
    if what == "seq":
        return _read_fields(source, kind)
    if what == "choice":
        _require(not kind[2] or source.read(1) == 0, "a choice of a later release")
        index = source.read(_count_bits(len(kind[1])))
        _require(index < len(kind[1]), "unknown choice")
        name, content = kind[1][index]
        return name, _read(source, resolve(content))
    if what == "list":
        count = kind[2] + source.read(_count_bits(kind[3] - kind[2] + 1))
        _require(count <= kind[3], "too many entries")
        return [_read(source, resolve(kind[1])) for _ in range(count)]
    if what == "int":
        value = kind[1] + source.read(_count_bits(kind[2] - kind[1] + 1))
        _require(value <= kind[2], "a number is too large")
        return value
    if what == "enum":
        _require(not kind[2] or source.read(1) == 0, "a value of a later release")
        index = source.read(_count_bits(len(kind[1])))
        _require(index < len(kind[1]), "unknown value")
        return kind[1][index]
    if what == "bool":
        return bool(source.read(1))
    if what == "bits":
        size = kind[1] + source.read(_count_bits(kind[2] - kind[1] + 1))
        _require(size <= kind[2], "too many bits")
        return f"{source.read(size):0{size}b}" if size else ""
    if what == "octets":
        return _read_octets(source)
    if what == "containing":
        return decode(kind[1], _read_octets(source))
    _require(what == "null", "a field that is not supported")
    return None


def _read_fields(source, kind):
    _, root, extended, groups = kind
    added = bool(extended and source.read(1))
    present = [not optional or bool(source.read(1)) for _, _, optional in root]
    value = {name: _read(source, resolve(content))
             for (name, content, _), there in zip(root, present, strict=True) if there}
    if added:
        _require(source.read(1) == 0, "too many added groups")
        sent = [source.read(1) for _ in range(source.read(6) + 1)]
        for i, there in enumerate(sent):
            if there:
                data = _read_octets(source)
                _require(data, "a group without content")
                if i < len(groups):
                    part = decode(["seq", groups[i], False, []], data)
                    _require(part, "a group without content")
                    value.update(part)
    return value

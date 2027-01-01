#!/usr/bin/env python3
# Author: Rajib Dash
"""MAC control elements for beams (S5, S7), and the transport block that carries them.

TS 38.321: blocks in 6.1.2, unified TCI states in 6.1.3.47, beam failure in 6.1.3.23, and
numbers in Tables 6.2.1-1, -1b, and -2.
"""
from dataclasses import dataclass, field
from typing import NamedTuple

from ..bits import MessageError

EXTENDED = 34  # LCID that announces a second octet with the number
PADDING = 63
FIRST_EXTENDED = 64  # an extended number is the second octet plus this value
TCI_ACTIVATION = FIRST_EXTENDED + 233
TIMING_ADVANCE = 61
BEAM_FAILURE = 50
C_RNTI = 58
LOGICAL_CHANNELS = range(1, 33)  # data and RRC messages of a device
MAX_CODEPOINTS = 8

# Octets of control elements with a fixed size. Their subheader has no length
FIXED = {"downlink": {TIMING_ADVANCE: 1, 62: 6, 60: 0, 59: 0, 52: 2},
         "uplink": {C_RNTI: 2, 57: 2, 59: 1, 61: 1, 55: 0}}
VARIABLE = {"downlink": {TCI_ACTIVATION}, "uplink": {BEAM_FAILURE, 60, 62}}


class Activation(NamedTuple):
    """Unified TCI States Activation/Deactivation. It replaces all active states."""

    cell: int
    downlink_part: int  # bandwidth parts
    uplink_part: int
    # Joint or downlink state, and uplink state, for each codepoint of the DCI
    states: tuple[tuple[int | None, int | None], ...]


@dataclass(frozen=True)
class BeamFailure:
    """Beam failure report with one octet for the cells."""

    primary: bool  # only during random access
    # Second cells 1 to 7, each with a new beam (entry of candidateBeamRS-List) or None
    cells: dict[int, int | None] = field(default_factory=dict)


class Element(NamedTuple):
    """Part of a transport block: a control element, or data of a logical channel."""

    number: int  # LCID, or 64 and more for an extended one
    content: bytes


def _in_range(value, limit, name):
    if not 0 <= value < limit:
        raise MessageError(f"{name} = {value} is out of range")
    return value


def encode_activation(activation: Activation):
    """Octets of Figure 6.1.3.47-1."""
    cell, downlink, uplink, states = activation
    if not 1 <= len(states) <= MAX_CODEPOINTS:
        raise MessageError("1 to 8 codepoints can be active")
    pairs, octets = 0, []
    for i, (joint, up) in enumerate(states):
        if joint is None and up is None:
            raise MessageError("a codepoint has no state")
        if joint is not None:
            octets.append(0x80 | _in_range(joint, 128, "TCI state"))
        if up is not None:
            octets.append(_in_range(up, 64, "uplink TCI state"))
        if joint is not None and up is not None:
            pairs |= 0x80 >> i
    return bytes([_in_range(cell, 32, "cell") << 2 | _in_range(downlink, 4, "bandwidth part"),
                  _in_range(uplink, 4, "bandwidth part"), pairs, *octets])


def decode_activation(content: bytes):
    """Active states of a received control element."""
    if len(content) < 4 or content[0] & 0x80 or content[1] & 0xFC:
        raise MessageError("wrong activation of TCI states")
    left = list(content[3:])
    states: list[tuple[int | None, int | None]] = []
    while left and len(states) < MAX_CODEPOINTS:
        pair = content[2] & 0x80 >> len(states)
        octet = left.pop(0)
        if pair:
            if not octet & 0x80 or not left or left[0] & 0xC0:
                raise MessageError("a downlink and an uplink state are expected")
            states.append((octet & 0x7F, left.pop(0)))
        elif octet & 0x80:
            states.append((octet & 0x7F, None))
        elif octet & 0x40:
            raise MessageError("a reserved bit is set")
        else:
            states.append((None, octet))
    if left or content[2] & (0xFF >> len(states)):
        raise MessageError("wrong number of TCI states")
    return Activation(content[0] >> 2, content[0] & 3, content[1], tuple(states))


def encode_failure(failure: BeamFailure):
    """Octets of the BFR MAC CE. A failure of the primary cell alone needs one octet."""
    first, octets = int(failure.primary), []
    for cell, beam in sorted(failure.cells.items()):
        if not 1 <= cell <= 7:
            raise MessageError("only the cells 1 to 7 are supported")
        first |= 1 << cell
        octets.append(0 if beam is None else 0x80 | _in_range(beam, 64, "candidate"))
    if not first:
        raise MessageError("no cell has a beam failure")
    return bytes([first, *octets])


def decode_failure(content: bytes):
    """Failed cells of a received control element."""
    if not content or not content[0]:
        raise MessageError("no cell has a beam failure")
    cells = [c for c in range(1, 8) if content[0] >> c & 1]
    if len(content) != 1 + len(cells):
        raise MessageError("wrong length of the beam failure report")
    beams = {}
    for cell, octet in zip(cells, content[1:], strict=True):
        if octet & 0x40 or (not octet & 0x80 and octet):
            raise MessageError("a reserved bit is set")
        beams[cell] = octet & 0x3F if octet & 0x80 else None
    return BeamFailure(bool(content[0] & 1), beams)


def _in_order(direction, elements):
    """Control elements are first in the downlink, and last in the uplink."""
    data = [e.number in LOGICAL_CHANNELS for e in elements]
    return data == sorted(data, reverse=direction == "uplink")


def _fixed(direction):
    if direction not in FIXED:
        raise MessageError(f"unknown direction {direction}")
    return FIXED[direction]


def encode_pdu(direction: str, elements, size: int):
    """Transport block of a given size in octets. The rest is padding."""
    fixed = _fixed(direction)
    if not _in_order(direction, elements):
        raise MessageError("wrong order of control elements and data")
    block = bytearray()
    for n, content in elements:
        free = n in LOGICAL_CHANNELS or n in VARIABLE[direction]  # of any length
        if not free and fixed.get(n) != len(content):
            raise MessageError(f"unknown number or wrong size of element {n}")
        if len(content) >= 1 << 16:
            raise MessageError("an element is too long")
        long = len(content) > 255
        first = [EXTENDED, n - FIRST_EXTENDED] if n >= FIRST_EXTENDED else [n]
        if n not in fixed:
            first[0] |= long << 6
            first += len(content).to_bytes(2 if long else 1)
        block += bytes(first) + content
    if len(block) > size:
        raise MessageError("the elements do not fit in the transport block")
    if len(block) < size:
        block.append(PADDING)
    return bytes(block.ljust(size, b"\0"))


def decode_pdu(direction: str, block: bytes):
    """Elements of a received transport block, without the padding.

    An element with an unknown number ends the reading with an error, as its size is not known.
    """
    fixed, elements, at = _fixed(direction), [], 0

    def take(count):
        nonlocal at
        if at + count > len(block):
            raise MessageError("the transport block is too short")
        at += count
        return block[at - count:at]

    if not block:
        raise MessageError("the transport block is empty")
    while at < len(block):
        first = take(1)[0]
        n, long = first & 0x3F, first >> 6 & 1
        if first & 0x80:
            raise MessageError("a reserved bit is set")
        if n == PADDING and not long:
            break
        if n == EXTENDED:
            n = FIRST_EXTENDED + take(1)[0]
        if n in fixed:
            if long:
                raise MessageError("a reserved bit is set")
            size = fixed[n]
        elif n in LOGICAL_CHANNELS or n in VARIABLE[direction]:
            size = int.from_bytes(take(1 + long))
        else:
            raise MessageError(f"unknown number {n}")
        elements.append(Element(n, bytes(take(size))))
    if not _in_order(direction, elements):
        raise MessageError("wrong order of control elements and data")
    return elements

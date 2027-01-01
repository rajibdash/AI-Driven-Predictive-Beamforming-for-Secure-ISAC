#!/usr/bin/env python3
# Author: Rajib Dash
"""Python access to the C++ messages (cpp/include/beam_messages.h).

The functions have the names and results of the Python parts next to this file. As in
beam_core.py, the path of the library is given and never searched.
"""
import ctypes
from ctypes import POINTER, byref, c_char_p, c_double, c_float, c_int32, c_int64, c_uint32
from pathlib import Path

import numpy as np

from .. import config
from ..signalling.bits import Message, MessageError
from ..signalling.l1 import beam_report, dci
from ..signalling.l2 import mac
from ..signalling.l3 import asn1, device_setup, rrc_values
from ..signalling.units import internal
from . import library

INTERFACE_VERSION = 5  # BM_INTERFACE_VERSION
CRCS = ("24A", "24B", "24C", "16", "11", "6")  # in the order of their numbers
FORMATS = ("1_1", "0_1")
DIRECTIONS = ("downlink", "uplink")
MAX_RRC = 9000  # octets, BM_RRC_MAX_OCTETS
MAX_ELEMENTS = 64  # that a received block may have here
ERRORS = {-1: "a pointer is missing", -2: "a setting is outside of its range",
          -3: "a value cannot be sent", -4: "the output is too small",
          -5: "wrong content or length", -6: "the parity bits do not match"}


class _Report(ctypes.Structure):
    _fields_ = [("beams", c_int32), ("resources", c_int32 * 4), ("strongest", c_int32),
                ("differences", c_int32 * 3)]


class _Settings(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in (
        "resource_blocks", "bandwidth_part_bits", "downlink_time_entries",
        "uplink_time_entries", "harq_timing_entries", "dynamic_harq_codebook", "tci_in_dci",
        "downlink_antenna_port_bits", "uplink_antenna_port_bits", "srs_resource_bits",
        "precoding_bits", "csi_request_bits", "beta_offset_bits")]


class _Activation(ctypes.Structure):
    _fields_ = [("cell", c_int32), ("downlink_part", c_int32), ("uplink_part", c_int32),
                ("codepoints", c_int32), ("downlink", c_int32 * 8), ("uplink", c_int32 * 8)]


class _Failure(ctypes.Structure):
    _fields_ = [("primary", c_int32), ("failed", c_int32 * 8), ("beam", c_int32 * 8)]


class _Element(ctypes.Structure):
    _fields_ = [("number", c_int32), ("start", c_int32), ("size", c_int32)]


class _State(ctypes.Structure):
    _fields_ = [("ssb", c_int32), ("tracking_count", c_int32), ("tracking", c_int32 * 4),
                ("resource", c_int32), ("path_loss", c_int32)]


class _Round(ctypes.Structure):
    _fields_ = [("is_ssb", c_int32), ("count", c_int32), ("resources", c_int32 * 64),
                ("states", c_int32 * 64), ("reported", c_int32), ("measured_after", c_int32),
                ("reported_after", c_int32)]


class _Setup(ctypes.Structure):
    _fields_ = [("application_symbols", c_int32), ("states", _State * 128),
                ("round_count", c_int32), ("rounds", _Round * 63), ("wide_count", c_int32),
                ("wide_resources", c_int32 * 64), ("wide_reported", c_int32),
                ("wide_period", c_int32), ("wide_offset", c_int32), ("pucch_resource", c_int32),
                ("srs_count", c_int32), ("srs_period", c_int32), ("srs_slots", c_int32 * 16),
                ("srs_symbols", c_int32 * 16), ("sleeps", c_int32)]


class _Header(ctypes.Structure):
    _fields_ = [("type", c_int32), ("sequence", c_uint32), ("slot", c_uint32)]


class _Bearer(ctypes.Structure):
    _fields_ = [("bearer", c_int32), ("ciphered", c_int32)]


class _Ciphering(ctypes.Structure):
    _fields_ = [("received", c_int32), ("sequence", c_uint32), ("ciphered", c_uint32)]


class _Limits(ctypes.Structure):
    _fields_ = [("max_outage", c_double), ("min_rate", c_double)]


class _SlotRules(ctypes.Structure):
    _fields_ = [("resource_blocks", c_int32), ("pattern_slots", c_int32),
                ("pattern", c_int32 * 80), ("special_downlink", c_int32),
                ("special_uplink", c_int32)]


class _Entry(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in (
        "channel", "wide", "beam", "first_symbol", "symbols", "first_block", "blocks",
        "payload")]


class _Section(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in ("first_symbol", "symbols", "uplink", "wide",
                                             "beam")]


_INT = POINTER(c_int32)
_ARGUMENTS = {
    "bm_crc": (c_int32, c_char_p, c_int32, POINTER(c_uint32)),
    "bm_report_encode": (POINTER(_Report), c_int32, c_int32, c_char_p, c_int32, _INT),
    "bm_report_decode": (c_char_p, c_int32, c_int32, POINTER(_Report), c_int32),
    "bm_dci_size": (POINTER(_Settings), c_int32, _INT),
    "bm_dci_encode": (POINTER(_Settings), c_int32, c_int32, _INT, c_char_p, c_int32, _INT),
    "bm_dci_decode": (POINTER(_Settings), c_int32, c_int32, c_char_p, c_int32, _INT),
    "bm_allocation_value": (c_int32, c_int32, c_int32, _INT),
    "bm_allocation": (c_int32, c_int32, _INT, _INT),
    "bm_activation_encode": (POINTER(_Activation), c_char_p, c_int32, _INT),
    "bm_activation_decode": (c_char_p, c_int32, POINTER(_Activation)),
    "bm_failure_encode": (POINTER(_Failure), c_char_p, c_int32, _INT),
    "bm_failure_decode": (c_char_p, c_int32, POINTER(_Failure)),
    "bm_rrc_encode": (c_int32, POINTER(c_int64), c_int32, c_char_p, c_int32, _INT),
    "bm_rrc_decode": (c_int32, c_char_p, c_int32, POINTER(c_int64), c_int32, _INT),
    "bm_setup_read": (c_char_p, c_int32, POINTER(c_int64), c_int32, POINTER(_Setup)),
    "bm_internal_encode": (c_int32, c_uint32, c_uint32, POINTER(c_double), c_int32, c_char_p,
                           c_int32, c_char_p, c_int32, _INT),
    "bm_internal_decode": (c_char_p, c_int32, POINTER(_Header), POINTER(c_double), c_int32,
                           _INT),
    "bm_ciphering_update": (POINTER(_Ciphering), c_uint32, POINTER(_Bearer), c_int32, _INT),
    "bm_ciphering_clear": (POINTER(_Ciphering),),
    "bm_ciphering_active": (POINTER(_Ciphering), c_uint32),
    "bm_limits_apply": (POINTER(_Limits), POINTER(_Limits), c_uint32, c_uint32, c_uint32,
                        POINTER(_Limits)),
    "bm_slot_check": (POINTER(_SlotRules), c_uint32, POINTER(_Entry), c_int32, c_int32, _INT),
    "bm_beam_control": (POINTER(_Entry), c_int32, POINTER(_Section), c_int32, _INT),
    "bm_echo_pack": (POINTER(c_float), c_int32, c_char_p, c_int32, _INT),
    "bm_echo_unpack": (c_char_p, c_int32, c_int32, POINTER(c_float), c_int32),
    "bm_block_encode": (c_int32, POINTER(_Element), c_int32, c_char_p, c_int32, c_char_p,
                        c_int32),
    "bm_block_decode": (c_int32, c_char_p, c_int32, POINTER(_Element), c_int32, _INT)}


def _number(value, name):
    """A value that fits in 32 bits. ctypes would cut off a larger one without an error."""
    if isinstance(value, bool) or not isinstance(value, int) or not -(1 << 31) <= value < 1 << 31:
        raise MessageError(f"{name} = {value} is not valid")
    return value


def _state(value):
    """-1 stands for a missing state or beam, so it must not come from the caller."""
    if value is None:
        return -1
    if _number(value, "state") < 0:
        raise MessageError("a state is negative")
    return value


def _bytes_of(message: Message):
    """Data of a message that is as long as its number of bits says."""
    if not 0 <= message.bits <= 8 * len(message.data) < message.bits + 8:
        raise MessageError("the number of bytes does not match the number of bits")
    return message.data


class BeamMessages:
    """The functions of the library."""

    def __init__(self, path: Path):
        signatures = {name: (c_int32, *arguments) for name, arguments in _ARGUMENTS.items()}
        self._library = library.load(path, "bm_interface_version", INTERFACE_VERSION, signatures,
                                     MessageError)

    def _call(self, name, *arguments):
        status = getattr(self._library, name)(*arguments)
        if status < 0:
            raise MessageError(f"{ERRORS.get(status, 'unknown error')} ({status})")

    def _written(self, name, capacity, *arguments):
        """Output buffer of a function, and the length it reports."""
        data, length = ctypes.create_string_buffer(capacity), c_int32()
        self._call(name, *arguments, data, capacity, byref(length))
        return data.raw, length.value

    def _message(self, name, *arguments):
        data, bits = self._written(name, 256, *arguments)
        return Message(data[:(bits + 7) // 8], bits)

    def crc(self, name: str, message: Message):
        parity = c_uint32()
        self._call("bm_crc", CRCS.index(name), _bytes_of(message), message.bits, byref(parity))
        return parity.value

    def encode_reports(self, reports, resources: int):
        """Reports with their parity bits."""
        items = (_Report * len(reports))()
        for item, r in zip(items, reports, strict=True):
            if len(r.resources) > 4 or len(r.differences) != len(r.resources) - 1:
                raise MessageError("wrong number of beams or differences")
            item.beams, item.strongest = len(r.resources), _number(r.strongest, "strongest")
            item.resources[:len(r.resources)] = [_number(v, "resource") for v in r.resources]
            item.differences[:len(r.differences)] = [_number(v, "difference")
                                                     for v in r.differences]
        return self._message("bm_report_encode", items, len(reports), resources)

    def decode_reports(self, received: Message, resources: int, numbers):
        items = (_Report * len(numbers))(*(_Report(beams=n) for n in numbers))
        self._call("bm_report_decode", _bytes_of(received), received.bits, resources, items,
                   len(numbers))
        return [beam_report.Report(tuple(r.resources[:r.beams]), r.strongest,
                                   tuple(r.differences[:r.beams - 1])) for r in items]

    @staticmethod
    def _settings(settings, blocks):
        names = [name for name, _ in _Settings._fields_[1:]]
        return byref(_Settings(blocks, *(int(getattr(settings, n)) for n in names)))

    def dci_size(self, settings: config.Signalling, blocks: int, name: str):
        bits = c_int32()
        self._call("bm_dci_size", self._settings(settings, blocks), FORMATS.index(name),
                   byref(bits))
        return bits.value

    def encode_dci(self, settings: config.Signalling, blocks: int, name: str, rnti: int,
                   fields: dict):
        fields = {"identifier": int(name == "1_1"), **fields}
        if fields.keys() != set(dci.FIELDS[name]):
            raise MessageError("wrong or missing fields")
        values = (c_int32 * 18)(*(_number(fields[f], f) for f in dci.FIELDS[name]))
        return self._message("bm_dci_encode", self._settings(settings, blocks),
                             FORMATS.index(name), _number(rnti, "RNTI"), values)

    def decode_dci(self, settings: config.Signalling, blocks: int, name: str, rnti: int,
                   received: Message):
        values = (c_int32 * 18)()
        self._call("bm_dci_decode", self._settings(settings, blocks), FORMATS.index(name), rnti,
                   _bytes_of(received), received.bits, values)
        return dict(zip(dci.FIELDS[name], values, strict=False))

    def allocation_value(self, blocks: int, start: int, length: int):
        value = c_int32()
        self._call("bm_allocation_value", blocks, start, length, byref(value))
        return value.value

    def allocation(self, blocks: int, value: int):
        start, length = c_int32(), c_int32()
        self._call("bm_allocation", blocks, value, byref(start), byref(length))
        return start.value, length.value

    def encode_activation(self, activation: mac.Activation):
        cell, downlink, uplink, states = activation
        if len(states) > mac.MAX_CODEPOINTS:
            raise MessageError("1 to 8 codepoints can be active")
        item = _Activation(_number(cell, "cell"), downlink, uplink, len(states))
        for i, (joint, up) in enumerate(states):
            item.downlink[i], item.uplink[i] = _state(joint), _state(up)
        data, size = self._written("bm_activation_encode", 32, byref(item))
        return data[:size]

    def decode_activation(self, content: bytes):
        item = _Activation()
        self._call("bm_activation_decode", content, len(content), byref(item))
        pairs = zip(item.downlink, item.uplink, strict=True)
        states = tuple((None if d < 0 else d, None if u < 0 else u) for d, u in pairs)
        return mac.Activation(item.cell, item.downlink_part, item.uplink_part,
                              states[:item.codepoints])

    def encode_failure(self, failure: mac.BeamFailure):
        item = _Failure(primary=failure.primary)
        for cell, beam in failure.cells.items():
            if not 1 <= cell <= 7:
                raise MessageError("only the cells 1 to 7 are supported")
            item.failed[cell], item.beam[cell] = 1, _state(beam)
        data, size = self._written("bm_failure_encode", 8, byref(item))
        return data[:size]

    def decode_failure(self, content: bytes):
        item = _Failure()
        self._call("bm_failure_decode", content, len(content), byref(item))
        cells = {c: None if item.beam[c] < 0 else item.beam[c]
                 for c in range(1, 8) if item.failed[c]}
        return mac.BeamFailure(bool(item.primary), cells)

    def encode_pdu(self, direction: str, elements, size: int):
        items, contents = (_Element * len(elements))(), b""
        for item, (n, content) in zip(items, elements, strict=True):
            item.number, item.start, item.size = n, len(contents), len(content)
            contents += content
        block = ctypes.create_string_buffer(max(size, 1))
        self._call("bm_block_encode", DIRECTIONS.index(direction), items, len(elements),
                   contents, len(contents), block, size)
        return block.raw

    def decode_pdu(self, direction: str, block: bytes):
        items, count = (_Element * MAX_ELEMENTS)(), c_int32()
        self._call("bm_block_decode", DIRECTIONS.index(direction), block, len(block), items,
                   MAX_ELEMENTS, byref(count))
        return [mac.Element(e.number, block[e.start:e.start + e.size])
                for e in items[:count.value]]

    def encode_rrc(self, name: str, value):
        """Octets of an RRC message, such as DL-DCCH-Message."""
        numbers = rrc_values.to_numbers(name, value)
        data, size = self._written("bm_rrc_encode", MAX_RRC, asn1.ROOTS.index(name),
                                   (c_int64 * len(numbers))(*numbers), len(numbers))
        return data[:size]

    def decode_rrc(self, name: str, data: bytes):
        """Value of a received RRC message."""
        room, count = 16 * len(data) + 64, c_int32()
        numbers = (c_int64 * room)()
        self._call("bm_rrc_decode", asn1.ROOTS.index(name), data, len(data), numbers, room,
                   byref(count))
        return rrc_values.from_numbers(name, numbers[:count.value])

    def read_setup(self, data: bytes):
        """Setup of the device from the octets of an RRCReconfiguration."""
        room, found = 16 * len(data) + 64, _Setup()
        self._call("bm_setup_read", data, len(data), (c_int64 * room)(), room, byref(found))
        states = {n: device_setup.State(s.ssb, tuple(s.tracking[:s.tracking_count]),
                                        None if s.resource < 0 else s.resource, s.path_loss)
                  for n, s in enumerate(found.states) if s.ssb >= 0}
        rounds = {n: device_setup.Round(
            "ssb" if r.is_ssb else "csi-rs", tuple(r.resources[:r.count]),
            () if r.is_ssb else tuple(r.states[:r.count]), r.reported,
            None if r.measured_after < 0 else r.measured_after, r.reported_after)
            for n, r in enumerate(found.rounds[:found.round_count], 1)}
        places = zip(found.srs_slots[:found.srs_count], found.srs_symbols, strict=False)
        return device_setup.DeviceSetup(
            found.application_symbols, states, rounds,
            device_setup.WideReport(tuple(found.wide_resources[:found.wide_count]),
                                    found.wide_reported, found.wide_period, found.wide_offset,
                                    found.pucch_resource),
            device_setup.Sounding(found.srs_period, tuple(places)), bool(found.sleeps))

    def encode_internal(self, name: str, slot: int, content: dict, sequence: int = 0):
        """Octets of a message inside the base station."""
        if name not in internal.NAMES:
            raise MessageError(f"{name} is unknown")
        for value in (slot, sequence):
            if type(value) is not int or not 0 <= value <= internal.U32:
                raise MessageError(f"{value} is not a slot or sequence number")
        row, octets = internal.to_row(name, content)
        data, size = self._written(
            "bm_internal_encode", 32 + 8 * len(row) + len(octets), internal.NAMES.index(name) + 1,
            sequence, slot, (c_double * len(row))(*row), len(row), octets, len(octets))
        return data[:size]

    def decode_internal(self, data: bytes):
        """Checked content of a received message."""
        header, count, room = _Header(), c_int32(), len(data) + 64
        row = (c_double * room)()
        self._call("bm_internal_decode", data, len(data), byref(header), row, room, byref(count))
        name = internal.NAMES[header.type - 1]
        return internal.Received(name, header.sequence, header.slot,
                                 internal.from_row(name, row[:count.value], data))

    def ciphering(self):
        """Ciphering state of a new device, with the functions of network.Ciphering."""
        return NativeCiphering(self)

    def apply_limits(self, secrecy: config.Secrecy, limits: dict, slot: int):
        """Highest outage and lowest rate that hold in a slot."""
        used = _Limits()
        self._call("bm_limits_apply", byref(_Limits(secrecy.max_outage, secrecy.min_rate)),
                   byref(_Limits(limits["max_outage"], limits["min_rate"])),
                   limits["first_slot"], limits["end_slot"], slot, byref(used))
        return used.max_outage, used.min_rate

    @staticmethod
    def _entries(command):
        names = [name for name, _ in _Entry._fields_]
        allocations = command["allocations"]
        return (_Entry * len(allocations))(
            *(_Entry(*(_number(a[n], n) for n in names)) for a in allocations))

    def check_slot(self, carrier: config.Carrier, slot: int, command: dict):
        """First rule that a slot command breaks, as in slot_command.py."""
        kinds = ["DSU".index(kind) for kind in carrier.tdd_pattern]
        if len(kinds) > 80:
            raise MessageError("the TDD pattern is too long")
        rules = _SlotRules(carrier.resource_blocks, len(kinds), (c_int32 * 80)(*kinds),
                           carrier.special_downlink, carrier.special_uplink)
        entries, result = self._entries(command), c_int32()
        self._call("bm_slot_check", byref(rules), slot, entries, len(entries),
                   len(command["payloads"]), byref(result))
        return result.value

    def beam_control(self, command: dict):
        """Content of the beam control for the radio unit."""
        entries, sections, count = self._entries(command), (_Section * 14)(), c_int32()
        self._call("bm_beam_control", entries, len(entries), sections, 14, byref(count))
        return {"sections": [
            {"first_block": 0, "blocks": 275, **{n: getattr(s, n) for n, _ in _Section._fields_}}
            for s in sections[:count.value]]}

    def pack_samples(self, samples):
        """Exponent and octets of complex samples."""
        parts = np.ascontiguousarray(samples, np.complex64).view(np.float32)
        exponent, data = c_int32(), ctypes.create_string_buffer(max(2 * len(parts), 1))
        self._call("bm_echo_pack", parts.ctypes.data_as(POINTER(c_float)), len(parts), data,
                   2 * len(parts), byref(exponent))
        return exponent.value, data.raw[:2 * len(parts)]

    def unpack_samples(self, exponent: int, content: bytes):
        parts = np.zeros(len(content) // 2, np.float32)
        self._call("bm_echo_unpack", content, len(content), _number(exponent, "exponent"),
                   parts.ctypes.data_as(POINTER(c_float)), len(parts))
        return parts.view(np.complex64)


class NativeCiphering:
    """network.Ciphering in C++."""

    def __init__(self, library: BeamMessages):
        self._messages, self._state = library, _Ciphering()

    def update(self, sequence: int, bearers):
        items, used = (_Bearer * len(bearers))(), c_int32()
        for item, b in zip(items, bearers, strict=True):
            item.bearer, item.ciphered = b["bearer"], b["ciphered"]
        self._messages._call("bm_ciphering_update", byref(self._state), sequence, items,
                             len(items), byref(used))
        return bool(used.value)

    def clear(self):
        self._messages._call("bm_ciphering_clear", byref(self._state))

    def active(self, bearers):
        mask = sum(1 << (b - 1) for b in set(bearers))
        return bool(self._messages._library.bm_ciphering_active(byref(self._state), mask))

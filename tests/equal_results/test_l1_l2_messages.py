#!/usr/bin/env python3
# Author: Rajib Dash
"""Python and C++ write and read the same L1 and L2 messages."""
import re
from dataclasses import fields, replace

import numpy as np
import pytest

from secure_isac.config import Signalling
from secure_isac.native import beam_messages
from secure_isac.signalling import bits
from secure_isac.signalling.bits import Message, MessageError
from secure_isac.signalling.l1 import beam_report, dci
from secure_isac.signalling.l2 import mac

INPUTS = 10_000


def outcome(function, *inputs):
    """Result of a call, or "error"."""
    try:
        return function(*inputs)
    except MessageError:
        return "error"


def random_settings(rng):
    """Any allowed setting, and a size of the bandwidth part."""
    def pick(low, high):
        return int(rng.integers(low, high + 1))
    return Signalling(pick(0, 2), pick(1, 16), pick(1, 16), pick(1, 8), bool(pick(0, 1)),
                      bool(pick(0, 1)), pick(4, 6), pick(2, 5), pick(0, 4), pick(0, 6),
                      pick(0, 6), 2 * pick(0, 1)), pick(1, 275)


def damaged(rng, data: bytes):
    """The same bytes, or with one to three wrong bits."""
    data = bytearray(data)
    for _ in range(rng.integers(0, 4) if data else 0):
        data[rng.integers(len(data))] ^= 1 << int(rng.integers(8))
    return bytes(data)


def test_header_and_python_agree(root):
    header = (root / "cpp" / "include" / "beam_messages.h").read_text("utf-8")
    numbers = {k: int(v) for k, v in re.findall(r"\b(BM_\w+) (?:= )?(-?\d+)\b", header)}
    assert numbers["BM_INTERFACE_VERSION"] == beam_messages.INTERFACE_VERSION
    assert numbers["BM_MAX_BITS"] + 1 == beam_report.CODE_BLOCK_LIMIT
    assert numbers["BM_MAX_BEAMS"] == beam_report.MAX_BEAMS
    assert numbers["BM_MAX_RESOURCES"] == beam_report.MAX_RESOURCES
    assert numbers["BM_MAX_CODEPOINTS"] == mac.MAX_CODEPOINTS
    for name in ("TCI_ACTIVATION", "TIMING_ADVANCE", "BEAM_FAILURE", "C_RNTI"):
        assert numbers[f"BM_{name}"] == getattr(mac, name)
    for i, name in enumerate(beam_messages.CRCS):
        assert numbers[f"BM_CRC{name}"] == i
    for name, short in (("1_1", "DL"), ("0_1", "UL")):
        assert numbers[f"BM_DCI_{name}"] == beam_messages.FORMATS.index(name)
        assert numbers[f"BM_{short}_FIELDS"] == len(dci.FIELDS[name])
        for i, field in enumerate(dci.FIELDS[name]):
            prefix = "BM_" if i < 10 else f"BM_{short}_"
            full = "BM_UL_SCH" if field == "ul_sch" else prefix + field.upper()
            assert numbers[full] == i, field
    settings = re.search(r"typedef struct \{([^}]*)\} bm_dci_settings", header).group(1)
    assert re.findall(r"int32_t (\w+);", settings) == ["resource_blocks",
                                                       *(f.name for f in fields(Signalling))]


def test_crc(library):
    rng = np.random.default_rng(1)
    for _ in range(3000):
        length = int(rng.integers(0, 200))
        sent = bits.from_number(int.from_bytes(rng.bytes(25)) >> (200 - length), length)
        for name in beam_messages.CRCS:
            assert library.crc(name, sent) == bits.crc(name, sent)


def test_reports(library):
    rng = np.random.default_rng(2)
    valid = 0
    for _ in range(INPUTS):
        resources = int(rng.integers(1, 65))
        numbers = [int(n) for n in rng.integers(1, min(4, resources) + 1, rng.integers(1, 4))]
        high = resources + int(rng.random() < 0.1)  # sometimes a resource that does not exist
        reports = [beam_report.Report(
            tuple(int(v) for v in rng.permutation(high)[:n]), int(rng.integers(0, 128)),
            tuple(int(v) for v in rng.integers(0, 16, n - 1))) for n in numbers]
        sent = outcome(lambda r=reports, k=resources: beam_report.protect(
            beam_report.encode(r, k)))
        assert outcome(library.encode_reports, reports, resources) == sent
        if sent == "error":
            continue
        valid += 1
        received = Message(damaged(rng, sent.data), sent.bits)
        expected = outcome(lambda m=received, k=resources, n=numbers: beam_report.decode(
            beam_report.unprotect(m), k, n))
        assert outcome(library.decode_reports, received, resources, numbers) == expected
    assert valid > 0.9 * INPUTS


def test_dci(library, signalling):
    rng = np.random.default_rng(3)
    valid = 0
    for _ in range(INPUTS):
        settings, blocks = random_settings(rng)
        name = str(rng.choice(beam_messages.FORMATS))
        assert library.dci_size(settings, blocks, name) == dci.size(settings, blocks, name)
        widths = dci.widths(settings, blocks, name)
        values = {f: int(rng.integers(0, 1 << w)) for f, w in widths.items()}
        values["identifier"] = int(name == "1_1")
        if rng.random() < 0.05:
            values[str(rng.choice(list(widths)))] += 1
        rnti = int(rng.integers(0, 0x10000))
        sent = outcome(dci.encode, settings, blocks, name, rnti, values)
        assert outcome(library.encode_dci, settings, blocks, name, rnti, values) == sent
        if sent == "error":
            continue
        valid += 1
        received = Message(damaged(rng, sent.data), sent.bits)
        assert outcome(library.decode_dci, settings, blocks, name, rnti, received) == outcome(
            dci.decode, settings, blocks, name, rnti, received)
    assert valid > 0.5 * INPUTS


def test_dci_with_wrong_content_but_right_parity(library, signalling):
    """The padding, the identifier, and the allocation are checked after the parity bits."""
    rng = np.random.default_rng(4)
    short = replace(signalling, csi_request_bits=0)  # has one bit of padding
    outcomes = set()
    for _ in range(3000):
        size = dci.size(short, 264, "0_1")
        plain = bits.from_number(int.from_bytes(rng.bytes(8)) >> (64 - size), size)
        start = bits.from_number((1 << 24) - 1 << size | bits.number(plain), size + 24)
        parity = bits.crc("24C", start) ^ 77
        sent = bits.from_number(bits.number(plain) << 24 | parity, size + 24)
        result = outcome(dci.decode, short, 264, "0_1", 77, sent)
        assert outcome(library.decode_dci, short, 264, "0_1", 77, sent) == result
        outcomes.add(result == "error")
    assert outcomes == {True, False}


def test_allocations(library):
    for blocks in (1, 2, 24, 275):
        for value in range(-1, blocks * (blocks + 1) // 2 + 1):
            found = outcome(dci.allocation, blocks, value)
            assert outcome(library.allocation, blocks, value) == found
            if found != "error":
                assert library.allocation_value(blocks, *found) == value


def test_activation_and_failure(library):
    rng = np.random.default_rng(5)
    for _ in range(INPUTS):
        states = tuple((None if rng.random() < 0.3 else int(rng.integers(0, 129)),
                        None if rng.random() < 0.6 else int(rng.integers(0, 65)))
                       for _ in range(rng.integers(0, 10)))
        activation = mac.Activation(int(rng.integers(0, 33)), int(rng.integers(0, 4)),
                                    int(rng.integers(0, 4)), states)
        sent = outcome(mac.encode_activation, activation)
        assert outcome(library.encode_activation, activation) == sent
        content = rng.bytes(rng.integers(0, 12)) if sent == "error" else damaged(rng, sent)
        assert outcome(library.decode_activation, content) == outcome(
            mac.decode_activation, content)

        cells = {int(c): None if rng.random() < 0.3 else int(rng.integers(0, 65))
                 for c in rng.integers(0, 8, rng.integers(0, 4))}
        failure = mac.BeamFailure(bool(rng.integers(2)), cells)
        sent = outcome(mac.encode_failure, failure)
        assert outcome(library.encode_failure, failure) == sent
        content = rng.bytes(rng.integers(0, 4)) if sent == "error" else damaged(rng, sent)
        assert outcome(library.decode_failure, content) == outcome(mac.decode_failure, content)


def test_blocks(library):
    rng = np.random.default_rng(6)
    known = [4, 32, 33, 50, 52, 55, 57, 58, 59, 60, 61, 62, 63, 64, mac.TCI_ACTIVATION]
    sizes = [0, 1, 2, 4, 6, 255, 256, 700]
    valid = 0
    for _ in range(INPUTS):
        direction = str(rng.choice(beam_messages.DIRECTIONS))
        elements = [mac.Element(int(rng.choice(known)), rng.bytes(int(rng.choice(sizes))))
                    for _ in range(rng.integers(0, 3))]
        size = sum(len(e.content) for e in elements) + int(rng.integers(1, 12))
        sent = outcome(mac.encode_pdu, direction, elements, size)
        assert outcome(library.encode_pdu, direction, elements, size) == sent
        valid += sent != "error"
        block = rng.bytes(rng.integers(0, 9)) if sent == "error" else damaged(rng, sent)
        assert outcome(library.decode_pdu, direction, block) == outcome(
            mac.decode_pdu, direction, block)
    assert valid > 0.2 * INPUTS


def test_values_that_c_would_cut_off(library, radio, signalling):
    """ctypes takes the lowest 32 bits of any number, so these never reach the library."""
    report = beam_report.Report((1, 2), 60, (3,))
    with pytest.raises(MessageError, match="strongest"):
        library.encode_reports([report._replace(strongest=2**32 + 60)], 8)
    with pytest.raises(MessageError, match="number of beams"):
        library.encode_reports([report._replace(differences=())], 8)
    with pytest.raises(MessageError, match="negative"):
        library.encode_activation(mac.Activation(0, 0, 0, ((-1, None),)))
    with pytest.raises(MessageError, match="number of bytes"):
        library.crc("16", Message(b"\0", 9))
    with pytest.raises(MessageError, match="fields"):
        library.encode_dci(signalling, 264, "1_1", 1, {"tci": 0})
    with pytest.raises(MessageError, match="unknown"):
        library.encode_internal("Unknown", 0, {})
    with pytest.raises(MessageError, match="slot or sequence"):
        library.encode_internal("SlotCommand", -1, {"allocations": [], "payloads": []})
    carrier = replace(radio.carrier, tdd_pattern="D" * 81)
    with pytest.raises(MessageError, match="too long"):
        library.check_slot(carrier, 0, {"allocations": [], "payloads": []})

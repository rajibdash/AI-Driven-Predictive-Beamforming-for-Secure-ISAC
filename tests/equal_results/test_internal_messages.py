# Author: Rajib Dash
"""Python and C++ write, read, and refuse the same messages inside the base station."""
import math
import os
import zlib

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.signalling import internal, native, slot_command
from secure_isac.signalling.bits import Message, MessageError


@pytest.fixture(scope="module")
def library(root):
    found = [p for p in (root / "build" / "cpp").glob("libbeam_messages.*")
             if p.suffix in (".so", ".dylib")]
    if not found:
        if os.environ.get("BEAM_CORE_REQUIRED"):
            pytest.fail("the C++ library has not been built")
        pytest.skip("the C++ library has not been built, see cpp/README.md")
    return native.BeamMessages(found[0])


def one_value(rng, field):
    low, high = field.low, field.high
    if field.kind in internal.WHOLE:
        return int(rng.choice([low, high, rng.integers(low, high, endpoint=True)]))
    if field.kind == "any32" and rng.random() < 0.1:
        return float(rng.choice([np.nan, np.inf, -np.inf]))
    if abs(high) > 1e30:
        return float(rng.choice([0.0, -0.0, max(low, -1.0), 10 ** rng.uniform(-44, 38)]))
    return float(rng.choice([low, high, rng.uniform(low, high)]))


def random_content(rng, fields):
    content = {}
    for f in fields:
        if f.kind == "list":
            most = f.high if rng.random() < 0.05 else min(f.high, f.low + 4)
            content[f.name] = [random_content(rng, f.fields)
                               for _ in range(rng.integers(f.low, most, endpoint=True))]
        elif f.kind == "bytes":
            content[f.name] = rng.bytes(int(rng.integers(f.low, min(f.high, 300), endpoint=True)))
        elif f.kind == "bits":
            bits = int(rng.integers(f.low, min(f.high, 300), endpoint=True))
            value = int.from_bytes(rng.bytes(40)) >> (320 - bits)
            content[f.name] = Message((value << -bits % 8).to_bytes((bits + 7) // 8), bits)
        else:
            values = [one_value(rng, f) for _ in range(f.length)]
            content[f.name] = values[0] if f.length == 1 else values
    return content


def outcome(function, *arguments):
    """Result as a text, so that NaN equals NaN, or None for a refused message."""
    try:
        return repr(function(*arguments))
    except MessageError:
        return None


@pytest.mark.parametrize("name", internal.NAMES)
def test_same_octets_and_values(library, name):
    rng = np.random.default_rng(internal.NAMES.index(name))
    for number in range(150):
        content = random_content(rng, internal.MESSAGES[name][1])
        slot = int(rng.integers(1 << 32))
        data = internal.encode(name, slot, content, number)
        assert library.encode_internal(name, slot, content, number) == data
        received = internal.decode(data)
        assert repr(library.decode_internal(data)) == repr(received)
        assert internal.encode(name, slot, received.content, number) == data


@pytest.mark.parametrize("name", internal.NAMES)
def test_same_answer_to_damaged_messages(library, name):
    """The checksum is made right again, so that the checks behind it are reached."""
    rng = np.random.default_rng(100 + internal.NAMES.index(name))
    accepted = refused = 0
    for _ in range(300):
        content = random_content(rng, internal.MESSAGES[name][1])
        data = bytearray(internal.encode(name, 5, content)[:-4])
        kind = rng.integers(4)
        if kind == 0:
            del data[int(rng.integers(len(data))):]
        elif kind == 1:
            data += rng.bytes(int(rng.integers(1, 5)))
        else:
            for at in rng.integers(0 if kind == 2 else 16, len(data), rng.integers(1, 4)):
                data[at] = rng.integers(256)
        if kind < 2 and len(data) >= 16 and rng.random() < 0.7:
            data[12:16] = (len(data) - 16).to_bytes(4)
        message = bytes(data) + zlib.crc32(data).to_bytes(4)
        expected = outcome(internal.decode, message)
        assert outcome(library.decode_internal, message) == expected
        accepted, refused = accepted + (expected is not None), refused + (expected is None)
    assert refused > 50 and (accepted > 5 or name == "SlotTick")


def wrong_contents(rng, name):
    """One value is moved just outside of its limits, or is not a number."""
    content = random_content(rng, internal.MESSAGES[name][1])
    fields = [f for f in internal.MESSAGES[name][1] if f.kind not in ("list", "bytes", "bits")]
    for f in fields:
        step = 1 if f.kind in internal.WHOLE else max(1.0, abs(f.high) * 1e-3)
        wrong = [f.low - step, f.high + step]
        if f.kind not in internal.WHOLE:
            wrong = [float(v) for v in wrong] + ([math.nan] if f.kind != "any32" else [])
        for value in wrong:
            yield {**content, f.name: value if f.length == 1 else
                   [*content[f.name][:-1], value]}


def test_same_refused_values(library):
    rng, tested = np.random.default_rng(3), 0
    for name in internal.NAMES:
        for content in wrong_contents(rng, name):
            assert outcome(internal.encode, name, 0, content) is None
            assert outcome(library.encode_internal, name, 0, content) is None
            tested += 1
    assert tested > 50


def random_command(rng):
    """Allocations that are often next to each other, so that every rule is reached."""
    entries, symbol = [], 0
    for _ in range(rng.integers(1, 5)):
        symbols = int(rng.integers(1, 6))
        channel = int(rng.choice([1, 2, 2, 3, 5, 6, 7, 8]))
        entries.append({
            "channel": channel, "device": 1, "wide": int(rng.random() < 0.1),
            "beam": int(rng.integers(6, 9)), "first_symbol": min(symbol, 13), "symbols": symbols,
            "first_block": int(rng.choice([0, 63, 64, 128])), "blocks": int(rng.choice([64, 136])),
            "mcs": 0, "harq_process": 0, "redundancy": 0,
            "payload": int(rng.integers(2)) if channel in (1, 2) else internal.NONE})
        symbol += symbols if rng.random() < 0.8 else 0
    used = {e["payload"] for e in entries} - {internal.NONE}
    count = max(used, default=-1) + 1 if rng.random() < 0.9 else 1
    return {"allocations": entries, "payloads": [{"content": Message(b"\x80", 1)}] * count}


def test_same_slot_rules(library, configs):
    carrier = load_experiment(configs / "experiment" / "h1_prediction.yaml").radio.carrier
    rng, results = np.random.default_rng(4), []
    for _ in range(6000):
        slot, command = int(rng.integers(1 << 32)), random_command(rng)
        result = slot_command.check_slot(carrier, slot, command)
        assert library.check_slot(carrier, slot, command) == result
        results.append(result)
        if result == slot_command.OK:
            assert library.beam_control(command) == slot_command.beam_control(command)
    assert set(results) == set(range(6)) and results.count(0) > 100


def test_same_samples(library):
    rng = np.random.default_rng(5)
    for _ in range(300):
        level = 10 ** rng.uniform(-44, 33)
        samples = (rng.normal(size=(int(rng.integers(1, 3301)), 2)) @ [1, 1j] * level)
        samples = samples.astype(np.complex64)
        packed = slot_command.pack_samples(samples)
        assert library.pack_samples(samples) == packed
        np.testing.assert_array_equal(library.unpack_samples(*packed),
                                      slot_command.unpack_samples(*packed))
    for samples in ([], [np.nan], [3e38], [np.inf]):
        assert outcome(library.pack_samples, np.array(samples, np.complex64)) is None
    assert outcome(library.unpack_samples, 113, bytes(4)) is None

# Author: Rajib Dash
"""Python and C++ write and read the same RRC messages."""
import copy
import os
import re

import numpy as np
import pytest

from secure_isac.config import load_device_options, load_experiment, load_signalling
from secure_isac.signalling import asn1, device_setup, native, uper
from secure_isac.signalling.bits import MessageError

MESSAGES = 400  # of each type


@pytest.fixture(scope="module")
def library(root):
    found = [p for p in (root / "build" / "cpp").glob("libbeam_messages.*")
             if p.suffix in (".so", ".dylib")]
    if not found:
        if os.environ.get("BEAM_CORE_REQUIRED"):
            pytest.fail("the C++ library has not been built")
        pytest.skip("the C++ library has not been built, see cpp/README.md")
    return native.BeamMessages(found[0])


def supported(kind):
    """True if a value of this type can be sent."""
    kind = uper.resolve(kind)
    return kind[0] != "none" and (kind[0] != "list" or kind[2] == 0 or supported(kind[1]))


def random_value(rng, kind, depth=0):
    """Any value of a type. Deeper parts are present less often, so the message stays small."""
    kind = uper.resolve(kind)
    what = kind[0]
    if what == "seq":
        chance = 0.5 * 0.9 ** depth
        fields = [*kind[1], *(f for group in kind[3] for f in group)]
        return {name: random_value(rng, content, depth + 1) for name, content, optional in fields
                if not optional or supported(content) and rng.random() < chance}
    if what == "choice":
        options = [o for o in kind[1] if supported(o[1])]
        name, content = options[rng.integers(len(options))]
        return name, random_value(rng, content, depth + 1)
    if what == "list":
        most = min(kind[3], kind[2] + int(rng.integers(3))) if supported(kind[1]) else 0
        if rng.random() < 0.01 and uper.resolve(kind[1])[0] == "int":
            most = kind[3]
        return [random_value(rng, kind[1], depth + 1) for _ in range(most)]
    if what == "int":
        return int(rng.choice([kind[1], kind[2], rng.integers(kind[1], kind[2] + 1)]))
    if what == "enum":
        return kind[1][rng.integers(len(kind[1]))]
    if what == "bits":
        return "".join(rng.choice(["0", "1"], rng.integers(kind[1], kind[2] + 1)))
    if what == "octets":
        return rng.bytes(int(rng.choice([0, 1, 127, 128, rng.integers(300)])))
    if what == "containing":
        return random_value(rng, kind[1], depth + 1)
    return bool(rng.integers(2)) if what == "bool" else None


def outcome(function, *inputs):
    try:
        return function(*inputs)
    except MessageError:
        return "error"


def test_header_and_python_agree(root):
    header = (root / "cpp" / "include" / "beam_messages.h").read_text("utf-8")
    assert f"#define BM_RRC_ROOTS {len(asn1.ROOTS)}\n" in header
    names = re.findall(r"BM_RRC_\w+ = (\d),? +// ([\w-]+)", header)
    assert names == [(str(i), name) for i, name in enumerate(asn1.ROOTS)]
    assert f"#define BM_RRC_MAX_OCTETS {native.MAX_RRC} " in header
    assert native.MAX_RRC == uper.MAX_OCTETS


@pytest.mark.parametrize("name", asn1.ROOTS)
def test_random_messages(library, name):
    """Same octets, the value comes back, and damaged octets have the same result."""
    rng = np.random.default_rng(asn1.ROOTS.index(name))
    sizes, accepted = [], 0
    for _ in range(MESSAGES):
        value = random_value(rng, name)
        data = uper.encode(name, value)
        if len(data) > uper.MAX_OCTETS:
            assert outcome(library.encode_rrc, name, value) == "error"
            continue
        sizes.append(len(data))
        assert library.encode_rrc(name, value) == data
        assert library.decode_rrc(name, data) == uper.decode_message(name, data) == value
        wrong = bytearray(data)
        for _ in range(rng.integers(1, 4)):
            wrong[rng.integers(len(wrong))] ^= 1 << int(rng.integers(8))
        wrong = bytes(wrong[:rng.integers(1, len(wrong) + 1)] if rng.random() < 0.3 else wrong)
        result = outcome(uper.decode_message, name, wrong)
        assert outcome(library.decode_rrc, name, wrong) == result
        accepted += result != "error"
    assert len(sizes) > MESSAGES // 2 and accepted > 0
    if name != "UL-CCCH-Message":  # its messages have 6 octets
        assert max(sizes) > 128  # the long form of the length was used


@pytest.mark.parametrize(("name", "value"), [
    ("UL-CCCH-Message", {}), ("UL-CCCH-Message", None),
    ("UL-CCCH-Message", {"message": ("c1", ("rrcSetupRequest", None))}),
    ("UL-CCCH-Message", {"message": ("c1", ("rrcReestablishmentRequest", {
        "rrcReestablishmentRequest": {
            "ue-Identity": {"c-RNTI": 1 << 16, "physCellId": 0, "shortMAC-I": "0" * 16},
            "reestablishmentCause": "otherFailure", "spare": "0"}}))})])
def test_values_that_cannot_be_sent(library, name, value):
    assert outcome(uper.encode_message, name, value) == "error"
    assert outcome(library.encode_rrc, name, value) == "error"


# Setup of a device --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def setup_message(configs):
    radio = load_experiment(configs / "experiment" / "h1_prediction.yaml").radio
    return device_setup.reconfiguration(
        radio, load_device_options(configs / "device" / "main.yaml"),
        load_signalling(configs / "signalling" / "main.yaml"))


def read_in_python(data):
    return device_setup.read(uper.decode_message("DL-DCCH-Message", data))


def test_setup_of_a_device(library, setup_message):
    data = uper.encode_message("DL-DCCH-Message", setup_message)
    assert library.encode_rrc("DL-DCCH-Message", setup_message) == data
    assert library.read_setup(data) == read_in_python(data)


def test_message_in_the_cpp_test(root, setup_message):
    """cpp/tests/setup_message.inc holds the octets of this message."""
    data = uper.encode_message("DL-DCCH-Message", setup_message)
    text = (root / "cpp" / "tests" / "setup_message.inc").read_text("utf-8")
    assert bytes(int(v, 16) for v in re.findall(r"0x(\w\w)", text)) == data


def changed(rng, kind, value, depth):
    """The value with one random change, some levels further down."""
    kind = uper.resolve(kind)
    while kind[0] == "containing":
        kind = uper.resolve(kind[1])
    parts = []
    if kind[0] == "seq":
        fields = {name: (content, optional) for name, content, optional in
                  [*kind[1], *(f for group in kind[3] for f in group)]}
        parts = [(name, fields[name][0]) for name in value]
    elif kind[0] == "list":
        parts = [(i, kind[1]) for i in range(len(value))]
    elif kind[0] == "choice" and value[1] not in (None, {}):
        content = dict((name, c) for name, c in kind[1])[value[0]]
        if depth > 0:
            return value[0], changed(rng, content, value[1], depth - 1)
    if depth == 0 or not parts:
        if kind[0] == "list" and len(value) > kind[2] and rng.random() < 0.5:
            value.pop(rng.integers(len(value)))
            return value
        return random_value(rng, kind, 5)
    name, content = parts[rng.integers(len(parts))]
    if kind[0] == "seq" and fields[name][1] and rng.random() < 0.03:
        del value[name]
    else:
        value[name] = changed(rng, content, value[name], depth - 1)
    return value


@pytest.mark.parametrize("seed", range(4))
def test_changed_setup(library, setup_message, seed):
    """Both readers accept the same messages, and read the same setup from them."""
    rng = np.random.default_rng(seed)
    path = ("message", "c1", "rrcReconfiguration", "criticalExtensions", "rrcReconfiguration",
            "nonCriticalExtension", "masterCellGroup", "spCellConfig", "spCellConfigDedicated")
    results = []
    for _ in range(300):
        message = copy.deepcopy(setup_message)
        cell = device_setup.follow(message, *path)
        for _ in range(rng.integers(1, 3)):
            changed(rng, "ServingCellConfig", cell, int(rng.integers(3, 14)))
        data = uper.encode("DL-DCCH-Message", message)
        if len(data) > uper.MAX_OCTETS:
            continue
        result = outcome(read_in_python, data)
        assert outcome(library.read_setup, data) == result
        results.append(result)
    refused = results.count("error")
    original = device_setup.read(setup_message)
    others = sum(r not in ("error", original) for r in results)
    assert refused > 20 and others > 20 and len(results) > 250

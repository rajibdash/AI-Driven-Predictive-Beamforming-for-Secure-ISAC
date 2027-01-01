# Author: Rajib Dash
"""Python and C++ write and read the same RRC messages."""
import os
import re

import numpy as np
import pytest

from secure_isac.signalling import asn1, native, uper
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

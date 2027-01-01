# Author: Rajib Dash
"""Encoding rules of the RRC messages (X.691, unaligned), with bits worked out by hand."""
import json

import pytest

from secure_isac.signalling import asn1, uper
from secure_isac.signalling.bits import MessageError


def bits(text):
    """Bytes of a bit text, filled with zeros at the end."""
    text = text.replace(" ", "")
    text += "0" * (-len(text) % 8)
    return int(text, 2).to_bytes(len(text) // 8)


def both(kind, value, expected):
    """The value gives the expected bits, and the bits give the value back."""
    assert uper.encode(kind, value) == bits(expected)
    assert uper.decode(kind, bits(expected)) == value


LATER = ["seq", [["a", ["int", 0, 7], False]], True, []]
GROUPS = ["seq", [["a", ["int", 0, 7], False]], True,
          [[["b", ["int", 0, 15], True], ["c", ["bool"], True]], [["d", ["int", 1, 4], True]]]]


def test_simple_types():
    both(["int", -8, 15], -8, "00000")
    both(["int", -8, 15], 15, "10111")
    both(["int", 5, 5], 5, "0000 0000")  # no bits, but a message has at least one octet
    both(["bool"], True, "1")
    both(["enum", ["x", "y", "z"], False], "z", "10")
    both(["enum", ["x", "y", "z"], True], "z", "0 10")
    both(["bits", 4, 4], "0110", "0110")
    both(["bits", 1, 32], "101", "00010 101")
    both(["octets"], b"\x0f\xff", "0000 0010 0000 1111 1111 1111")
    both(["list", ["int", 0, 3], 1, 4], [3, 0, 1], "10 11 00 01")
    both(["choice", [["p", ["null"]], ["q", ["bool"]], ["r", ["int", 0, 7]]], False], ("r", 5),
         "10 101")


def test_optional_fields_come_first_as_bits():
    kind = ["seq", [["a", ["int", 0, 3], True], ["b", ["bool"], False], ["c", ["null"], True]],
            False, []]
    both(kind, {"a": 2, "b": True}, "10 10 1")
    both(kind, {"b": False, "c": None}, "01 0")


def test_added_groups_are_sent_with_their_length():
    both(GROUPS, {"a": 5}, "0 101")
    # Extension bit, a, number of groups minus 1 (0 and 6 bits), one bit per group, and then one
    # octet: b is present and c is not, and b = 9.
    both(GROUPS, {"a": 5, "b": 9}, "1 101 0000001 10 00000001 10 1001 00")
    both(GROUPS, {"a": 5, "d": 4}, "1 101 0000001 01 00000001 1 11 00000")


def test_additions_of_a_later_release_are_skipped():
    assert uper.decode(LATER, uper.encode(GROUPS, {"a": 6, "b": 1, "d": 2})) == {"a": 6}


def test_length_of_128_octets_and_more_takes_two_octets():
    content = bytes(range(200))
    data = uper.encode(["octets"], content)
    assert data[:2] == bits("10 00000011001000")
    assert data[2:] == content
    assert uper.decode(["octets"], data) == content
    assert uper.encode(["octets"], bytes(127))[0] == 127
    with pytest.raises(MessageError):
        uper.encode(["octets"], bytes(1 << 14))


def test_a_contained_message_is_filled_to_whole_octets():
    kind = ["seq", [["m", ["containing", ["int", 0, 7]], False], ["n", ["bool"], False]], False,
            []]
    both(kind, {"m": 6, "n": True}, "00000001 110 00000 1")


@pytest.mark.parametrize(("kind", "value"), [
    (["int", 0, 7], 8), (["int", 0, 7], True), (["int", 0, 7], None), (["bool"], 1),
    (["enum", ["x"], False], "y"), (["bits", 4, 4], "01"), (["bits", 4, 4], "01x1"),
    (["octets"], "text"), (["list", ["bool"], 1, 2], []), (["list", ["bool"], 1, 2], [True] * 3),
    (["choice", [["p", ["null"]]], False], ("q", None)), (["none"], 1),
    (LATER, {}), (LATER, {"a": 1, "z": 1}), (LATER, [1])])
def test_values_that_cannot_be_sent(kind, value):
    with pytest.raises(MessageError):
        uper.encode(kind, value)


@pytest.mark.parametrize(("kind", "text"), [
    (["int", 0, 4], "111"),                                  # above the range
    (["int", 0, 7], "101 00001"),                            # bits after the end
    (["int", 0, 7], "101 00000 00000000"),                   # an octet after the end
    (["octets"], "00000010 00000000"),                       # shorter than its length
    (["octets"], "11000001"),                                # parts of 16384 octets
    (["enum", ["x", "y"], True], "1 0000000"),               # value of a later release
    (["choice", [["p", ["null"]]], True], "1 0000000"),      # choice of a later release
    (["seq", [["a", ["none"], True]], False, []], "1"),      # field that is not supported
    (GROUPS, "1 101 0000001 10 00000001 00 000000"),         # a group without content
    (GROUPS, "1 101 1000001 10 00000001 10 1001 00"),        # more than 64 groups
    (GROUPS, "1 101 0000001 10 00000000 0"),                 # a group of no octets
])
def test_received_bits_that_are_refused(kind, text):
    with pytest.raises(MessageError):
        uper.decode(kind, bits(text))


def test_security_mode_command():
    """Ciphering NEA2 and integrity NIA2, transaction 1 (TS 38.331, 6.2.2)."""
    # c1 | securityModeCommand | transaction | extensions | no optional field | two extension bits |
    # integrity is present | NEA2 | NIA2
    value = ("c1", ("securityModeCommand", {
        "rrc-TransactionIdentifier": 1,
        "criticalExtensions": ("securityModeCommand", {"securityConfigSMC": {
            "securityAlgorithmConfig": {"cipheringAlgorithm": "nea2",
                                        "integrityProtAlgorithm": "nia2"}}})}))
    data = uper.encode_message("DL-DCCH-Message", {"message": value})
    assert data == bits("0 0100 01 0 00 0 0 1 0010 0010") == bytes.fromhex("220910")
    assert uper.decode_message("DL-DCCH-Message", data) == {"message": value}


def test_reestablishment_request_has_48_bits():
    """The message of TS 38.331 fits exactly into the 48 bits of CCCH (TS 38.321, 6.2.1)."""
    value = {"message": ("c1", ("rrcReestablishmentRequest", {"rrcReestablishmentRequest": {
        "ue-Identity": {"c-RNTI": 0x4601, "physCellId": 500, "shortMAC-I": "1010" * 4},
        "reestablishmentCause": "otherFailure", "spare": "0"}}))}
    data = uper.encode_message("UL-CCCH-Message", value)
    assert data == bits("0 10 0100011000000001 0111110100 1010101010101010 10 0")
    assert len(data) == 6
    assert uper.decode_message("UL-CCCH-Message", data) == value


def test_compiler_reads_the_forms_of_the_specification():
    text = """
maxA INTEGER ::= 4 -- a constant
Root ::= SEQUENCE {
    id      INTEGER (0..maxA-1),  -- Need M
    list    SEQUENCE (SIZE (1..maxA)) OF INTEGER (1..maxA) OPTIONAL,
    mode    ENUMERATED {one, two, ..., three} OPTIONAL,
    ...,
    [[
    extra   BIT STRING (SIZE (3)) OPTIONAL,
    other   SetupRelease { Other } OPTIONAL
    ]]
}
Other ::= SEQUENCE { a BOOLEAN }
"""
    assert asn1.Parser(text).compile(["Other"]) == {"Other": ["seq", [["a", ["bool"], False]],
                                                             False, []]}
    root = asn1.Parser(text).compile(["Root"])["Root"]
    assert root[1] == [["id", ["int", 0, 3], False],
                       ["list", ["list", ["int", 1, 4], 1, 4], True],
                       ["mode", ["enum", ["one", "two"], True], True]]
    assert root[3] == [[["extra", ["bits", 3, 3], True],
                        ["other", ["choice", [["release", ["null"]], ["setup", ["none"]]], False],
                         True]]]


def test_table_of_cpp_belongs_to_the_schema():
    types = json.loads(asn1.SCHEMA.read_text("utf-8"))
    assert asn1.TABLE.read_text("utf-8") == asn1.write_table(types)
    assert asn1.PLACES_FILE.read_text("utf-8") == asn1.write_places(types)

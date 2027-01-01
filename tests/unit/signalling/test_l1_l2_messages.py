#!/usr/bin/env python3
# Author: Rajib Dash
"""L1 and L2 messages. Expected bits are written out by hand from the 3GPP texts.

TS 38.212 V17.13.0, TS 38.321 V17.15.0, TS 38.214 V17.16.0, and TS 38.133 V17.23.0.
"""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import ConfigError, load_radio
from secure_isac.observations import quantize
from secure_isac.signalling import bits
from secure_isac.signalling.bits import Message, MessageError
from secure_isac.signalling.l1 import beam_report, dci
from secure_isac.signalling.l2 import mac

BLOCKS = 264


def message(text):
    """Bits written as text, with spaces between the fields."""
    text = text.replace(" ", "")
    return Message(int(text.ljust(-(-len(text) // 8) * 8, "0"), 2).to_bytes(-(-len(text) // 8)),
                   len(text))


def flip(sent, *positions):
    """The same message with wrong bits."""
    data = bytearray(sent.data)
    for p in positions:
        data[p // 8] ^= 0x80 >> p % 8
    return Message(bytes(data), sent.bits)


# Parity bits -------------------------------------------------------------------------------

@pytest.mark.parametrize("name, expected", [
    ("24A", 0xCDE703), ("24B", 0x23EF52), ("16", 0x31C3)])
def test_crc_of_the_usual_check_text(name, expected):
    """Published check values for the text 123456789 (CRC-24/LTE-A, CRC-24/LTE-B, XMODEM)."""
    assert bits.crc(name, Message(b"123456789", 72)) == expected


@pytest.mark.parametrize("name, powers", [
    ("24C", (24, 23, 21, 20, 17, 15, 13, 12, 8, 4, 2, 1, 0)), ("11", (11, 10, 9, 5, 0)),
    ("6", (6, 5, 0))])
def test_crc_of_a_single_one_is_the_polynomial(name, powers):
    """D^L divided by the generator leaves all terms below D^L (TS 38.212, 5.1)."""
    assert bits.crc(name, message("1")) == sum(1 << p for p in powers[1:])


@pytest.mark.parametrize("name", ["24A", "24B", "24C", "16", "11", "6"])
def test_crc_finds_every_short_burst(name):
    sent = bits.attach_crc(name, message("1011 0011 1000 1111 0000 1"))
    assert bits.check_crc(name, sent) == message("1011 0011 1000 1111 0000 1")
    length = bits.LENGTHS[name]
    for start in range(sent.bits - 1):
        for end in range(start, min(start + length, sent.bits)):
            with pytest.raises(MessageError):
                bits.check_crc(name, flip(sent, *{start, end}))


def test_bits_behind_the_end_are_refused():
    with pytest.raises(MessageError, match="after the end"):
        bits.number(Message(b"\xf1", 5))
    for wrong in (Message(b"\xf0", 9), Message(b"\xf0\x00", 8), Message(b"", -1)):
        with pytest.raises(MessageError, match="number of bytes"):
            bits.number(wrong)


# Beam report -------------------------------------------------------------------------------

def test_report_has_the_specified_order():
    """Table 6.3.1.1.2-8: four indexes, RSRP, and three differences. RSRP_17 is -140 dBm."""
    report = beam_report.Report((5, 0, 7, 2), 60, (1, 3, 15))
    assert beam_report.encode([report], resources=8) == message(
        "101 000 111 010  0111100  0001 0011 1111")


@pytest.mark.parametrize("resources, number, length", [
    (8, 4, 31), (64, 4, 43), (64, 1, 13), (1, 1, 7), (5, 2, 17)])
def test_report_length(resources, number, length):
    assert beam_report.length(resources, number) == length


def test_two_reports_follow_each_other():
    reports = [beam_report.Report((1, 2), 16, (0,)), beam_report.Report((7, 3), 113, (15,))]
    sent = beam_report.encode(reports, resources=8)
    assert sent == message("001 010 0010000 0000  111 011 1110001 1111")
    assert beam_report.decode(sent, resources=8, numbers=(2, 2)) == reports


@pytest.mark.parametrize("length, parity", [(7, 0), (11, 0), (12, 6), (19, 6), (20, 11),
                                            (31, 11)])
def test_parity_bits_of_the_uplink(length, parity):
    """TS 38.212, 6.3.1.2."""
    sent = bits.from_number(1, length)
    assert beam_report.protect(sent).bits == length + parity
    assert beam_report.unprotect(beam_report.protect(sent)) == sent


def test_long_reports_need_two_code_blocks():
    with pytest.raises(MessageError, match="two code blocks"):
        beam_report.protect(Message(bytes(130), 1013))


@pytest.mark.parametrize("dbm, code", [
    (-200, 16), (-140.01, 16), (-140, 17), (-139.01, 17), (-139, 18), (-45, 112), (-44.01, 112),
    (-44, 113), (-20, 113)])
def test_rsrp_mapping(dbm, code):
    """TS 38.133, Table 10.1.6.1-1, column for L1."""
    assert beam_report.RSRP.code(dbm) == code


@pytest.mark.parametrize("difference, code", [
    (0, 0), (1.99, 0), (2, 1), (3.9, 1), (29.9, 14), (30, 15), (80, 15)])
def test_rsrp_difference_mapping(difference, code):
    """TS 38.133, Table 10.1.6.1-2."""
    assert beam_report.RSRP.difference_code(difference) == code


@pytest.mark.parametrize("sinr_db, code", [
    (-30, 0), (-23, 1), (-22.51, 1), (-22.5, 2), (39.5, 126), (40, 127), (60, 127)])
def test_sinr_mapping(sinr_db, code):
    """TS 38.133, Table 10.1.16.1-1. The difference has steps of 1 dB."""
    assert beam_report.SINR.code(sinr_db) == code
    assert beam_report.SINR.difference_code(14.9) == 14


def test_value_below_the_range_can_be_reported():
    """RSRP_16 means less than -140 dBm, and is valid. RSRP_15 and RSRP_114 are not."""
    report = beam_report.Report((0, 1), 16, (2,))
    assert beam_report.values(report, beam_report.RSRP) == (-140, -140)
    assert beam_report.RSRP.value(113) == -44
    assert (beam_report.SINR.value(0), beam_report.SINR.value(1)) == (-23, -22.75)
    for code in (15, 114, 127):
        with pytest.raises(MessageError, match="range"):
            beam_report.RSRP.value(code)


def test_report_values_of_the_simulator_are_kept():
    """The value of each interval belongs to the same interval again.

    RSRP_16 has no lower end. Its known edge, -140 dBm, is the start of the next interval. A
    weaker beam that would be read below -140 dBm is raised to it, so its interval is lost.
    """
    for code in range(17, 114):
        for step in range(16):
            values = beam_report.values(beam_report.Report((1, 4), code, (step,)),
                                        beam_report.RSRP)
            if values[1] == -140:
                continue
            report = beam_report.from_values((1, 4), values, beam_report.RSRP)
            assert beam_report.values(report, beam_report.RSRP) == values


def test_report_is_read_in_the_middle_of_each_interval():
    """docs/specs/measurement.md, Measured value."""
    report = beam_report.Report((1, 4, 5, 6), 76, (0, 1, 15))  # RSRP_76: -81 up to -80 dBm
    assert beam_report.values(report, beam_report.RSRP) == (-80.5, -81.5, -83.5, -110.5)
    assert beam_report.values(report, beam_report.SINR) == (14.75, 14.25, 13.25, -0.25)


def test_simulator_and_message_give_equal_values(configs):
    signalling = load_radio(configs / "radio" / "main.yaml").measurement
    rng = np.random.default_rng(7)
    for _ in range(3000):
        measured = np.sort(rng.uniform(-150, -35) - rng.uniform(0, 40, 4))[::-1]
        if rng.random() < 0.3:
            measured = np.round(measured)  # exactly on the edge of an interval
        report = beam_report.from_values(range(4), measured, beam_report.RSRP)
        assert beam_report.values(report, beam_report.RSRP) == pytest.approx(
            quantize(signalling, measured))


@pytest.mark.parametrize("wrong", [
    beam_report.Report((1, 1), 60, (0,)),       # a beam twice
    beam_report.Report((1, 8), 60, (0,)),       # no such resource
    beam_report.Report((1, 2), 128, (0,)),      # more than 7 bits
    beam_report.Report((1, 2), 60, (16,)),      # more than 4 bits
    beam_report.Report((1, 2), 60, ()),         # a difference is missing
    beam_report.Report((), 60, ()),
    beam_report.Report((0, 1, 2, 3, 4), 60, (0,) * 4)])
def test_wrong_reports_are_refused(wrong):
    with pytest.raises(MessageError):
        beam_report.encode([wrong], resources=8)


def test_wrong_content_of_a_received_report_is_found():
    """Five resources need three bits, so 5 to 7 can arrive, but do not exist."""
    with pytest.raises(MessageError):
        beam_report.decode(message("101 0111100"), resources=5, numbers=(1,))
    with pytest.raises(MessageError, match="length"):
        beam_report.decode(message("101 01111000"), resources=8, numbers=(1,))
    with pytest.raises(MessageError):  # the same beam twice
        beam_report.decode(message("001 001 0111100 0001"), resources=8, numbers=(2,))
    with pytest.raises(MessageError, match="range"):  # RSRP_10 is not valid for L1
        beam_report.values(beam_report.Report((1,), 10, ()), beam_report.RSRP)


# DCI ---------------------------------------------------------------------------------------

DOWNLINK = dict(bandwidth_part=0, frequency=300, time=5, mcs=17, ndi=1, rv=2, harq_process=9,
                dai=1, tpc=1, pucch_resource=6, harq_timing=4, antenna_ports=3, tci=5,
                srs_request=0, dmrs_init=1)
UPLINK = dict(bandwidth_part=0, frequency=3, time=1, mcs=9, ndi=0, rv=0, harq_process=2, dai=3,
              tpc=1, srs_resource=0, precoding=0, antenna_ports=2, srs_request=0, csi_request=6,
              beta_offset=0, dmrs_init=0, ul_sch=0)


def test_format_1_1_has_the_specified_order(signalling):
    """TS 38.212, 7.3.1.2.2."""
    assert dci.payload(signalling, BLOCKS, "1_1", DOWNLINK) == message(
        "1 0000000100101100 0101 10001 1 10 1001 01 01 110 100 0011 101 00 1")


def test_format_0_1_has_the_specified_order(signalling):
    """TS 38.212, 7.3.1.1.2."""
    assert dci.payload(signalling, BLOCKS, "0_1", UPLINK) == message(
        "0 0000000000000011 0001 01001 0 00 0010 11 01 010 00 0110 0 0")


def test_all_options_change_the_width(signalling):
    full = replace(signalling, bandwidth_part_bits=2, downlink_time_entries=5,
                   harq_timing_entries=3, dynamic_harq_codebook=False, tci_in_dci=False,
                   downlink_antenna_port_bits=6, uplink_time_entries=1,
                   uplink_antenna_port_bits=5, srs_resource_bits=1, precoding_bits=4,
                   csi_request_bits=6, beta_offset_bits=2)
    assert dci.widths(full, 100, "1_1") == dict(
        identifier=1, bandwidth_part=2, frequency=13, time=3, mcs=5, ndi=1, rv=2,
        harq_process=4, dai=0, tpc=2, pucch_resource=3, harq_timing=2, antenna_ports=6, tci=0,
        srs_request=2, dmrs_init=1)
    assert dci.widths(full, 100, "0_1") == dict(
        identifier=1, bandwidth_part=2, frequency=13, time=0, mcs=5, ndi=1, rv=2,
        harq_process=4, dai=1, tpc=2, srs_resource=1, precoding=4, antenna_ports=5,
        srs_request=2, csi_request=6, beta_offset=2, dmrs_init=1, ul_sch=1)


def test_sizes_need_no_alignment(signalling):
    """At most three sizes with the C-RNTI are allowed (TS 38.212, 7.3.1.0, step 3)."""
    sizes = {name: dci.size(signalling, BLOCKS, name) for name in ("1_0", "1_1", "0_1")}
    assert sizes == {"1_0": 44, "1_1": 53, "0_1": 48}


def test_one_bit_is_added_if_a_size_equals_the_fallback_format(signalling):
    """Step 2 of the same clause."""
    short = replace(signalling, csi_request_bits=0)
    assert dci.size(short, BLOCKS, "0_1") == 45
    fields = {**UPLINK, "csi_request": 0, "ul_sch": 1}
    sent = dci.encode(short, BLOCKS, "0_1", 0x1234, fields)
    assert sent.bits == 45 + 24
    assert dci.decode(short, BLOCKS, "0_1", 0x1234, sent) == {"identifier": 0, **fields}


def test_padding_must_be_zero(signalling):
    """The parity bits are right, but the bit of padding is 1."""
    short = replace(signalling, csi_request_bits=0)
    plain = dci.payload(short, BLOCKS, "0_1", {**UPLINK, "csi_request": 0, "ul_sch": 1})
    for last, wrong in ((0, False), (1, True)):
        value = bits.number(plain) | last
        parity = bits.crc("24C", bits.from_number((1 << 24) - 1 << 45 | value, 69)) ^ 9
        sent = bits.from_number(value << 24 | parity, 69)
        if wrong:
            with pytest.raises(MessageError, match="padding"):
                dci.decode(short, BLOCKS, "0_1", 9, sent)
        else:
            assert dci.decode(short, BLOCKS, "0_1", 9, sent)["ul_sch"] == 1


def test_parity_bits_start_with_24_ones_and_carry_the_rnti(signalling):
    """TS 38.212, 7.3.2."""
    plain = dci.payload(signalling, BLOCKS, "1_1", DOWNLINK)
    text = "1" * 24 + f"{int.from_bytes(plain.data) >> (-plain.bits % 8):0{plain.bits}b}"
    expected = bits.crc("24C", message(text)) ^ 0xABCD
    sent = dci.encode(signalling, BLOCKS, "1_1", 0xABCD, DOWNLINK)
    number = int.from_bytes(sent.data) >> (-sent.bits % 8)
    assert (sent.bits, number & 0xFFFFFF) == (53 + 24, expected)


def test_only_the_addressed_device_reads_a_dci(signalling):
    sent = dci.encode(signalling, BLOCKS, "1_1", 0x4601, DOWNLINK)
    assert dci.decode(signalling, BLOCKS, "1_1", 0x4601, sent) == {"identifier": 1, **DOWNLINK}
    with pytest.raises(MessageError, match="parity"):
        dci.decode(signalling, BLOCKS, "1_1", 0x4602, sent)
    for position in range(sent.bits):
        with pytest.raises(MessageError, match="parity"):
            dci.decode(signalling, BLOCKS, "1_1", 0x4601, flip(sent, position))


def test_beam_change_without_data(signalling):
    """TS 38.214, 5.1.5: RV and MCS are all ones, NDI is 0, and the allocation is all ones."""
    fields = dci.beam_change(BLOCKS, tci=6, harq_process=3, pucch_resource=2, harq_timing=1)
    assert (fields["rv"], fields["mcs"], fields["ndi"], fields["frequency"]) == (3, 31, 0, 65535)
    assert dci.is_beam_change(BLOCKS, fields)
    assert not dci.is_beam_change(BLOCKS, DOWNLINK)
    sent = dci.encode(signalling, BLOCKS, "1_1", 0xFF01, fields)
    assert dci.decode(signalling, BLOCKS, "1_1", 0xFF01, sent)["tci"] == 6


@pytest.mark.parametrize("change", [
    {"tci": 8}, {"mcs": -1}, {"frequency": 34980}, {"bandwidth_part": 1}, {"unknown": 0},
    {"identifier": 0}, {"rv": 1.0}])
def test_wrong_fields_are_refused(signalling, change):
    with pytest.raises(MessageError):
        dci.encode(signalling, BLOCKS, "1_1", 1, {**DOWNLINK, **change})


def test_missing_field_and_wrong_rnti_are_refused(signalling):
    short = {k: v for k, v in DOWNLINK.items() if k != "tci"}
    with pytest.raises(MessageError, match="tci"):
        dci.encode(signalling, BLOCKS, "1_1", 1, short)
    for rnti in (0, 0xFFF3, 1 << 16):
        with pytest.raises(MessageError, match="RNTI"):
            dci.encode(signalling, BLOCKS, "1_1", rnti, DOWNLINK)


def test_grant_without_data_needs_a_request(signalling):
    """TS 38.212, 7.3.1.1.2, UL-SCH indicator."""
    with pytest.raises(MessageError, match="request"):
        dci.encode(signalling, BLOCKS, "0_1", 1, {**UPLINK, "csi_request": 0})


@pytest.mark.parametrize("start, length, value", [
    (0, 1, 0), (263, 1, 263), (10, 3, 2 * 264 + 10), (0, 133, 132 * 264),
    (0, 134, 264 * 131 + 263), (0, 264, 264 + 263)])
def test_resource_indication_value(start, length, value):
    """TS 38.214, 5.1.2.2.2."""
    assert dci.allocation_value(BLOCKS, start, length) == value


@pytest.mark.parametrize("size", [1, 2, 7, 24, 264, 275])
def test_every_allocation_has_one_value(size):
    seen = {}
    for length in range(1, size + 1):
        for start in range(size - length + 1):
            value = dci.allocation_value(size, start, length)
            assert dci.allocation(size, value) == (start, length)
            seen[value] = (start, length)
    assert sorted(seen) == list(range(size * (size + 1) // 2))


# MAC ---------------------------------------------------------------------------------------

def test_activation_of_joint_states():
    """TS 38.321, Figure 6.1.3.47-1. Joint states have D/U = 1 and one octet each."""
    content = mac.encode_activation(mac.Activation(3, 1, 0, ((33, None), (34, None), (127, None))))
    assert content == bytes([0b0_00011_01, 0b000000_00, 0, 0x80 | 33, 0x80 | 34, 0xFF])


def test_activation_with_separate_uplink_states():
    """P1 is the first bit. The downlink state comes first."""
    states = ((5, 6), (7, None), (None, 63))
    content = mac.encode_activation(mac.Activation(0, 0, 2, states))
    assert content == bytes([0, 2, 0b1000_0000, 0x85, 0x06, 0x87, 0x3F])
    assert mac.decode_activation(content) == mac.Activation(0, 0, 2, states)


@pytest.mark.parametrize("states", [
    (), ((1, None),) * 9, ((128, None),), ((None, 64),), ((None, None),), ((-1, None),)])
def test_wrong_activation_is_refused(states):
    with pytest.raises(MessageError):
        mac.encode_activation(mac.Activation(0, 0, 0, states))


@pytest.mark.parametrize("content", [
    b"", bytes([0, 0, 0]), bytes([0x80, 0, 0, 0x81]), bytes([0, 0x04, 0, 0x81]),
    bytes([0, 0, 0x80, 0x81]),               # the uplink state is missing
    bytes([0, 0, 0x80, 0x81, 0x82]),         # two downlink states
    bytes([0, 0, 0x40, 0x81]),               # P2 for a codepoint that does not exist
    bytes([0, 0, 0, 0x40]),                  # reserved bit of an uplink state
    bytes([0, 0, 0] + [0x81] * 9)])
def test_wrong_received_activation_is_refused(content):
    with pytest.raises(MessageError):
        mac.decode_activation(content)


def test_beam_failure_report():
    """TS 38.321, 6.1.3.23, with one octet for the cells: C7 to C1, and SP as the last bit."""
    failure = mac.BeamFailure(primary=True, cells={2: 9, 5: None})
    assert mac.encode_failure(failure) == bytes([0b0010_0101, 0b1_0_001001, 0])
    assert mac.decode_failure(bytes([0b0010_0101, 0b1_0_001001, 0])) == failure
    assert mac.encode_failure(mac.BeamFailure(True, {})) == bytes([1])


@pytest.mark.parametrize("content", [b"", bytes([0]), bytes([2]), bytes([1, 0x80]),
                                     bytes([2, 0xC1]), bytes([2, 0x01])])
def test_wrong_beam_failure_report_is_refused(content):
    with pytest.raises(MessageError):
        mac.decode_failure(content)


def test_subheaders_have_the_specified_form():
    """TS 38.321, 6.1.2, with the numbers of Tables 6.2.1-1 and 6.2.1-1b."""
    activation = bytes(4)
    assert mac.encode_pdu("downlink", [mac.Element(mac.TCI_ACTIVATION, activation)], 7) == bytes(
        [34, 233, 4]) + activation
    long = bytes(256)
    assert mac.encode_pdu("downlink", [mac.Element(4, long)], 259) == bytes(
        [0x40 | 4, 1, 0]) + long
    timing = mac.Element(mac.TIMING_ADVANCE, b"\x1f")  # fixed size, so no length
    assert mac.encode_pdu("downlink", [timing], 2) == bytes([61, 0x1F])


def test_rest_of_a_block_is_filled():
    sent = mac.encode_pdu("uplink", [mac.Element(mac.C_RNTI, b"\x46\x01"),
                                     mac.Element(mac.BEAM_FAILURE, b"\x01")], 10)
    assert sent == bytes([58, 0x46, 0x01, 50, 1, 1, 63, 0, 0, 0])
    assert mac.decode_pdu("uplink", sent) == [mac.Element(mac.C_RNTI, b"\x46\x01"),
                                              mac.Element(mac.BEAM_FAILURE, b"\x01")]


@pytest.mark.parametrize("direction, number, size", [
    ("downlink", 52, 2), ("downlink", 59, 0), ("downlink", 60, 0), ("downlink", 61, 1),
    ("downlink", 62, 6), ("uplink", 55, 0), ("uplink", 57, 2), ("uplink", 58, 2),
    ("uplink", 59, 1), ("uplink", 61, 1)])
def test_elements_of_fixed_size(direction, number, size):
    """Sizes of TS 38.321, 6.1.3. The subheader has one octet."""
    content = bytes(range(1, size + 1))
    assert mac.encode_pdu(direction, [mac.Element(number, content)], size + 1) == bytes(
        [number]) + content
    with pytest.raises(MessageError, match="size"):
        mac.encode_pdu(direction, [mac.Element(number, content + b"1")], 20)


def test_order_in_a_block():
    """Control elements are first in the downlink, and last in the uplink."""
    control, data = mac.Element(mac.TCI_ACTIVATION, bytes(4)), mac.Element(4, b"data")
    assert mac.decode_pdu("downlink", mac.encode_pdu("downlink", [control, data], 20)) == [
        control, data]
    with pytest.raises(MessageError, match="order"):
        mac.encode_pdu("downlink", [data, control], 20)
    failure = mac.Element(mac.BEAM_FAILURE, b"\x01")
    assert len(mac.decode_pdu("uplink", mac.encode_pdu("uplink", [data, failure], 20))) == 2
    with pytest.raises(MessageError, match="order"):
        mac.encode_pdu("uplink", [failure, data], 20)


@pytest.mark.parametrize("block", [
    b"", bytes([34]), bytes([34, 233]), bytes([34, 233, 5, 0]), bytes([0x80 | 4, 0]),
    bytes([61]), bytes([4, 3, 1]), bytes([0x44, 1]), bytes([40, 0]), bytes([34, 7, 0]),
    bytes([0x40 | 61, 0])])
def test_wrong_blocks_are_refused(block):
    with pytest.raises(MessageError):
        mac.decode_pdu("downlink", block)


def test_block_that_is_too_small(signalling):
    with pytest.raises(MessageError, match="fit"):
        mac.encode_pdu("downlink", [mac.Element(4, bytes(4))], 5)


# All parts ---------------------------------------------------------------------------------

def test_random_bytes_never_cause_another_error(signalling):
    """A received message can be anything. Only MessageError is allowed."""
    rng = np.random.default_rng(1)
    for _ in range(20_000):
        data = rng.bytes(rng.integers(0, 14))
        for read in (lambda d: mac.decode_pdu("downlink", d),
                     lambda d: mac.decode_pdu("uplink", d), mac.decode_activation,
                     mac.decode_failure,
                     lambda d: beam_report.decode(Message(d, 8 * len(d)), 8, (4,)),
                     lambda d: dci.decode(signalling, BLOCKS, "1_1", 5, Message(d, 8 * len(d)))):
            try:
                read(data)
            except MessageError:
                pass


def test_settings_are_checked(signalling, configs):
    with pytest.raises(ConfigError, match="csi_request_bits"):
        replace(signalling, csi_request_bits=7)
    with pytest.raises(ConfigError, match="harq_timing_entries"):
        replace(signalling, harq_timing_entries=0)
    # Each of the wide beams has a trigger state, and 0 means that nothing is requested
    radio = load_radio(configs / "radio" / "main.yaml")
    assert 2 ** signalling.csi_request_bits - 1 >= radio.array.wide_beams


# Refused values -------------------------------------------------------------------------

def test_values_that_no_report_can_hold():
    for wrong in (float("nan"), float("inf")):
        with pytest.raises(MessageError, match="not a finite"):
            beam_report.from_values([1], [wrong], beam_report.RSRP)
    with pytest.raises(MessageError, match="stronger than the strongest"):
        beam_report.from_values([1, 2], [-90, -80], beam_report.RSRP)
    for resources, measured in (([1, 2], [-90]), ([], [])):
        with pytest.raises(MessageError, match="needs one value"):
            beam_report.from_values(resources, measured, beam_report.RSRP)


def test_number_of_resources_in_a_set():
    one = beam_report.Report((0,), 60, ())
    for resources in (0, 65):
        with pytest.raises(MessageError, match="1 to 64 resources"):
            beam_report.encode([one], resources)


@pytest.mark.parametrize("length", [12, 17, 26, 30, 1100])
def test_lengths_that_no_protected_report_has(length):
    """12 to 19 bits get 6 parity bits, and 20 or more get 11 (TS 38.212, 6.3.1.2)."""
    with pytest.raises(MessageError, match="wrong length"):
        beam_report.unprotect(bits.from_number(0, length))


def test_message_without_content():
    with pytest.raises(MessageError, match="too short"):
        bits.check_crc("16", bits.from_number(0, 16))


def test_dci_settings_outside_of_the_specification(signalling):
    for blocks in (0, 276):
        with pytest.raises(MessageError, match="1 to 275"):
            dci.widths(signalling, blocks, "1_1")
    with pytest.raises(MessageError, match="unknown DCI format"):
        dci.widths(signalling, 264, "2_0")
    for start, length in ((0, 0), (-1, 2), (263, 2)):
        with pytest.raises(MessageError, match="outside of the bandwidth part"):
            dci.allocation_value(264, start, length)


def test_control_elements_that_cannot_be_sent():
    with pytest.raises(MessageError, match="unknown direction"):
        mac.encode_pdu("sidelink", [], 10)
    with pytest.raises(MessageError, match="too long"):
        mac.encode_pdu("downlink", [mac.Element(1, bytes(1 << 16))], 1 << 17)

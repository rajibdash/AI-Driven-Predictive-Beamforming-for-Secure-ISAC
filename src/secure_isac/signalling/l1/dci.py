#!/usr/bin/env python3
# Author: Rajib Dash
"""Downlink control information that changes the beam (S6, S19) or asks for a report (S18).

Formats 1_1 and 0_1 of TS 38.212, 7.3.1, for one cell, one transport block, and resource
allocation type 1. Fields of options that the study does not use have a width of 0 there, and
are left out here.
"""
from ... import config
from ..bits import Message, MessageError, Reader, Writer, crc, from_number, number

CRC = "24C"
CRC_BITS = 24
HIGHEST_RNTI = 0xFFF2  # for one device (TS 38.321, Table 7.1-1)
FIELDS = {
    "1_1": ("identifier", "bandwidth_part", "frequency", "time", "mcs", "ndi", "rv",
            "harq_process", "dai", "tpc", "pucch_resource", "harq_timing", "antenna_ports",
            "tci", "srs_request", "dmrs_init"),
    "0_1": ("identifier", "bandwidth_part", "frequency", "time", "mcs", "ndi", "rv",
            "harq_process", "dai", "tpc", "srs_resource", "precoding", "antenna_ports",
            "srs_request", "csi_request", "beta_offset", "dmrs_init", "ul_sch")}


def _choice_bits(number):
    """Bits needed to choose one of a number of entries."""
    return (number - 1).bit_length()


def _allocation_bits(blocks):
    return _choice_bits(blocks * (blocks + 1) // 2)


def widths(settings: config.Signalling, blocks: int, name: str):
    """Width of each field. blocks is the size of the bandwidth part in resource blocks."""
    s = settings
    if not 1 <= blocks <= 275:
        raise MessageError("a bandwidth part has 1 to 275 resource blocks")
    common = dict(identifier=1, bandwidth_part=s.bandwidth_part_bits,
                  frequency=_allocation_bits(blocks), mcs=5, ndi=1, rv=2, harq_process=4, tpc=2,
                  srs_request=2, dmrs_init=1)
    if name == "1_1":
        own = dict(time=_choice_bits(s.downlink_time_entries),
                   dai=2 if s.dynamic_harq_codebook else 0, pucch_resource=3,
                   harq_timing=_choice_bits(s.harq_timing_entries),
                   antenna_ports=s.downlink_antenna_port_bits, tci=3 if s.tci_in_dci else 0)
    elif name == "0_1":
        own = dict(time=_choice_bits(s.uplink_time_entries),
                   dai=2 if s.dynamic_harq_codebook else 1, srs_resource=s.srs_resource_bits,
                   precoding=s.precoding_bits, antenna_ports=s.uplink_antenna_port_bits,
                   csi_request=s.csi_request_bits, beta_offset=s.beta_offset_bits, ul_sch=1)
    else:
        raise MessageError(f"unknown DCI format {name}")
    return {field: {**common, **own}[field] for field in FIELDS[name]}


def size(settings: config.Signalling, blocks: int, name: str):
    """Payload bits after step 2 of the size rules (TS 38.212, 7.3.1.0).

    Formats 0_0, 1_0, 0_1, and 1_1 then have at most three sizes, so that later steps are not
    needed.
    """
    fallback = 28 + _allocation_bits(blocks)  # format 1_0. Format 0_0 is filled to this size
    if name == "1_0":
        return fallback
    total = sum(widths(settings, blocks, name).values())
    return total + 1 if total == fallback else total


def payload(settings: config.Signalling, blocks: int, name: str, fields: dict):
    """Bits of a format. fields has a value for every field, and the identifier may be left out."""
    fields = {"identifier": int(name == "1_1"), **fields}
    width = widths(settings, blocks, name)
    if fields.keys() != width.keys():
        raise MessageError(f"wrong or missing fields: {sorted(fields.keys() ^ width.keys())}")
    _check(blocks, name, width, fields)
    writer = Writer()
    for field, w in width.items():
        writer.write(fields[field], w, field)
    writer.write(0, size(settings, blocks, name) - sum(width.values()), "padding")
    return writer.message()


def _check(blocks, name, width, fields):
    """Rules that the width of a field does not show."""
    if fields["identifier"] != int(name == "1_1"):
        raise MessageError("the identifier belongs to the other direction")
    full = (1 << width["frequency"]) - 1
    if fields["frequency"] >= blocks * (blocks + 1) // 2 and not (
            name == "1_1" and fields["frequency"] == full):
        raise MessageError("no such allocation of resource blocks")
    if name == "0_1" and not fields["ul_sch"] and not fields["csi_request"]:
        raise MessageError("a grant without data needs a request for a report")


def _parity(rnti, plain):
    """Parity bits, calculated after 24 ones and combined with the RNTI (TS 38.212, 7.3.2)."""
    if not 1 <= rnti <= HIGHEST_RNTI:
        raise MessageError("the RNTI is not one of a device")
    ones = (1 << CRC_BITS) - 1
    return crc(CRC, from_number(ones << plain.bits | number(plain), plain.bits + CRC_BITS)) ^ rnti


def encode(settings: config.Signalling, blocks: int, name: str, rnti: int, fields: dict):
    """DCI for one device, with its parity bits."""
    plain = payload(settings, blocks, name, fields)
    parity = _parity(rnti, plain)
    return from_number(number(plain) << CRC_BITS | parity, plain.bits + CRC_BITS)


def decode(settings: config.Signalling, blocks: int, name: str, rnti: int, received: Message):
    """Fields of a received DCI. An error if it is not for this device, or damaged."""
    expected = size(settings, blocks, name)
    if received.bits != expected + CRC_BITS:
        raise MessageError("wrong length of the DCI")
    value = number(received)
    plain = from_number(value >> CRC_BITS, expected)
    if _parity(rnti, plain) != value & ((1 << CRC_BITS) - 1):
        raise MessageError("the parity bits do not match")
    reader, width = Reader(plain), widths(settings, blocks, name)
    fields = {field: reader.read(w) for field, w in width.items()}
    if reader.read(reader.left):
        raise MessageError("the padding is not 0")
    _check(blocks, name, width, fields)
    return fields


def beam_change(blocks: int, tci: int, harq_process: int, pucch_resource: int,
                harq_timing: int):
    """Fields of a format 1_1 that changes the beam and carries no data (TS 38.214, 5.1.5).

    It is sent with the CS-RNTI, and the device answers with a HARQ-ACK.
    """
    fields = dict.fromkeys(FIELDS["1_1"][1:], 0)
    full = (1 << _allocation_bits(blocks)) - 1
    return {**fields, "rv": 3, "mcs": 31, "ndi": 0, "frequency": full, "tci": tci,
            "harq_process": harq_process, "pucch_resource": pucch_resource,
            "harq_timing": harq_timing}


def is_beam_change(blocks: int, fields: dict):
    """True if a format 1_1 with the CS-RNTI carries no data."""
    return (fields["rv"], fields["mcs"], fields["ndi"]) == (3, 31, 0) and (
        fields["frequency"] == (1 << _allocation_bits(blocks)) - 1)


def allocation_value(blocks: int, start: int, length: int):
    """Resource indication value of neighbouring blocks (TS 38.214, 5.1.2.2.2)."""
    if not (length >= 1 and start >= 0 and start + length <= blocks):
        raise MessageError("the allocation is outside of the bandwidth part")
    if length - 1 <= blocks // 2:
        return blocks * (length - 1) + start
    return blocks * (blocks - length + 1) + blocks - 1 - start


def allocation(blocks: int, value: int):
    """First block and number of blocks for a resource indication value."""
    if not 0 <= value < blocks * (blocks + 1) // 2:
        raise MessageError("no such allocation of resource blocks")
    length, start = value // blocks + 1, value % blocks
    if start + length > blocks:  # the second form was used
        length, start = blocks - length + 2, blocks - 1 - start
    return start, length

#!/usr/bin/env python3
# Author: Rajib Dash
"""L1-RSRP and L1-SINR report of the device (S3 and S4).

Fields and their order: TS 38.212, Tables 6.3.1.1.2-6, -6A, -8, and -8A. Meaning of the values:
TS 38.133, 10.1.6 and 10.1.16. Group-based reports and CapabilityIndex are not used.
"""
import math
from dataclasses import dataclass
from typing import NamedTuple

from ..bits import Message, MessageError, Reader, Writer, attach_crc, check_crc

VALUE_BITS = 7
DIFFERENCE_BITS = 4
MAX_BEAMS = 4          # nrofReportedRS
MAX_RESOURCES = 64     # in one resource set
CODE_BLOCK_LIMIT = 1013  # from this size on, the bits are split into two code blocks


class Report(NamedTuple):
    """One report, with the numbers that are sent."""

    resources: tuple[int, ...]    # CRI or SSBRI, strongest first
    strongest: int                # 7 bits
    differences: tuple[int, ...]  # 4 bits for each further beam


@dataclass(frozen=True)
class Quantity:
    """Meaning of the numbers of a report."""

    lowest: float     # lower edge of first_code
    highest: float    # from here on, last_code is used
    step: float
    first_code: int   # the code below it means: less than lowest
    last_code: int
    difference_step: int

    def code(self, value: float):
        """Number for a measured value."""
        if not math.isfinite(value):
            raise MessageError("a measured value is not a finite number")
        code = self.first_code + math.floor((value - self.lowest) / self.step)
        return min(max(code, self.first_code - 1), self.last_code)

    def difference_code(self, difference: float):
        """Number for the distance to the strongest beam, which is 0 or more."""
        if not 0 <= difference < math.inf:
            raise MessageError("a beam is stronger than the strongest one")
        return min(int(difference // self.difference_step), (1 << DIFFERENCE_BITS) - 1)

    def value(self, code: int):
        """Middle of the interval of a number, or the known edge if the interval has no end."""
        if not self.first_code - 1 <= code <= self.last_code:
            raise MessageError(f"the value {code} is out of range")
        if code < self.first_code:
            return self.lowest
        if code == self.last_code:
            return self.highest
        return self.lowest + (code - self.first_code + 0.5) * self.step

    def distance(self, code: int):
        """The same for the distance to the strongest beam."""
        last = (1 << DIFFERENCE_BITS) - 1
        return (code if code == last else code + 0.5) * self.difference_step


RSRP = Quantity(-140, -44, 1, 17, 113, 2)
SINR = Quantity(-23, 40, 0.5, 1, 127, 1)


def from_values(resources, measured, quantity: Quantity):
    """Report for measured values, strongest first."""
    if len(resources) != len(measured) or not len(measured):
        raise MessageError("each reported beam needs one value")
    top = measured[0]
    return Report(tuple(int(r) for r in resources), quantity.code(top),
                  tuple(quantity.difference_code(top - v) for v in measured[1:]))


def values(report: Report, quantity: Quantity):
    """Values of a report, as the base station reads them (docs/specs/measurement.md)."""
    top = quantity.value(report.strongest)
    return (top, *(max(top - quantity.distance(d), quantity.lowest)
                   for d in report.differences))


def _index_bits(resources):
    """Width of CRI or SSBRI for the number of resources in the set."""
    if not 1 <= resources <= MAX_RESOURCES:
        raise MessageError(f"a set has 1 to {MAX_RESOURCES} resources")
    return (resources - 1).bit_length()


def length(resources: int, number: int):
    """Bits of one report with a number of beams, for a set of resources."""
    if not 1 <= number <= min(MAX_BEAMS, resources):
        raise MessageError("wrong number of reported beams")
    return number * _index_bits(resources) + VALUE_BITS + (number - 1) * DIFFERENCE_BITS


def _check(report, resources):
    number = len(report.resources)
    length(resources, number)
    if len(set(report.resources)) != number or max(report.resources) >= resources:
        raise MessageError("a beam is reported twice or does not exist")
    if len(report.differences) != number - 1:
        raise MessageError("each beam after the first one needs a difference")


def encode(reports, resources: int):
    """Bits of one or more reports that are sent together."""
    writer, width = Writer(), _index_bits(resources)
    for report in reports:
        _check(report, resources)
        for index in report.resources:
            writer.write(index, width, "resource")
        writer.write(report.strongest, VALUE_BITS, "strongest")
        for difference in report.differences:
            writer.write(difference, DIFFERENCE_BITS, "difference")
    return writer.message()


def decode(message: Message, resources: int, numbers):
    """Reports of a message. numbers has the configured number of beams of each report."""
    if message.bits != sum(length(resources, n) for n in numbers):
        raise MessageError("wrong length of the report")
    reader, width, reports = Reader(message), _index_bits(resources), []
    for n in numbers:
        report = Report(tuple(reader.read(width) for _ in range(n)), reader.read(VALUE_BITS),
                        tuple(reader.read(DIFFERENCE_BITS) for _ in range(n - 1)))
        _check(report, resources)
        reports.append(report)
    return reports


def _parity(bits):
    """Name of the parity bits for a number of bits, without them (TS 38.212, 6.3.1.2)."""
    if bits >= CODE_BLOCK_LIMIT:
        raise MessageError("reports with two code blocks are not supported")
    return "11" if bits >= 20 else "6" if bits >= 12 else None


def protect(message: Message):
    """Attach the parity bits of uplink control information. Up to 11 bits have none."""
    name = _parity(message.bits)
    return attach_crc(name, message) if name else message


def unprotect(received: Message):
    """Check and remove the parity bits."""
    if received.bits <= 11:
        return received
    # 12 to 19 bits have 6 parity bits, and 20 or more have 11. Between 26 and 30 there is no
    # valid length
    name = "6" if 18 <= received.bits <= 25 else "11" if received.bits >= 31 else None
    if name is None or received.bits - 11 >= CODE_BLOCK_LIMIT:
        raise MessageError("wrong length of the report")
    return check_crc(name, received)

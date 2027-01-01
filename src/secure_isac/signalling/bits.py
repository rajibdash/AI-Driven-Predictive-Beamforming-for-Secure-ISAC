#!/usr/bin/env python3
# Author: Rajib Dash
"""Bit fields and parity bits (TS 38.212, 5.1).

The first bit of a message is the most significant bit of its first byte.
"""
from typing import NamedTuple

# Terms below the highest power of each generator polynomial
POLYNOMIALS = {"24A": 0x864CFB, "24B": 0x800063, "24C": 0xB2B117, "16": 0x1021, "11": 0x621,
               "6": 0x21}
LENGTHS = {"24A": 24, "24B": 24, "24C": 24, "16": 16, "11": 11, "6": 6}


class MessageError(ValueError):
    """A message that cannot be sent, or a received one that must be dropped."""


class Message(NamedTuple):
    """Bits of a message. The bits after the last one are 0."""

    data: bytes
    bits: int


def number(message: Message):
    """All bits as one number."""
    if not 0 <= message.bits <= 8 * len(message.data) < message.bits + 8:
        raise MessageError("the number of bytes does not match the number of bits")
    value = int.from_bytes(message.data)
    spare = -message.bits % 8
    if value & ((1 << spare) - 1):
        raise MessageError("bits after the end of the message")
    return value >> spare


def from_number(value: int, bits: int):
    """Message with the bits of a number."""
    return Message((value << (-bits % 8)).to_bytes((bits + 7) // 8), bits)


class Writer:
    """Puts fields one after the other."""

    def __init__(self):
        self._value = 0
        self._bits = 0

    def write(self, value: int, width: int, name: str):
        """Add a field. Its most significant bit comes first."""
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 1 << width:
            raise MessageError(f"{name} = {value} does not fit in {width} bits")
        self._value = self._value << width | value
        self._bits += width

    def message(self):
        return from_number(self._value, self._bits)


class Reader:
    """Takes fields from the start of a message."""

    def __init__(self, message: Message):
        self._value = number(message)
        self.left = message.bits

    def read(self, width: int):
        """Value of the next field."""
        if width > self.left:
            raise MessageError("the message is too short")
        self.left -= width
        value = self._value >> self.left
        self._value &= (1 << self.left) - 1
        return value


def crc(name: str, message: Message):
    """Parity bits: the remainder of the bits times D^L, divided by the polynomial."""
    length = LENGTHS[name]
    divisor = 1 << length | POLYNOMIALS[name]
    rest = number(message) << length
    while rest.bit_length() > length:
        rest ^= divisor << (rest.bit_length() - length - 1)
    return rest


def attach_crc(name: str, message: Message):
    """Message followed by its parity bits."""
    length = LENGTHS[name]
    return from_number(number(message) << length | crc(name, message), message.bits + length)


def check_crc(name: str, received: Message):
    """Message without its parity bits. An error if they do not match."""
    length = LENGTHS[name]
    if received.bits <= length:
        raise MessageError("the message is too short")
    value = number(received)
    message = from_number(value >> length, received.bits - length)
    if crc(name, message) != value & ((1 << length) - 1):
        raise MessageError("the parity bits do not match")
    return message

#!/usr/bin/env python3
# Author: Rajib Dash
"""Value of an RRC message as the row of numbers that the C++ library uses.

The order is described in cpp/include/beam_messages.h. Limits of the numbers are not checked
here, as the library does that.
"""
from ..bits import MessageError
from .uper import resolve

LARGEST = 1 << 63  # numbers outside of +-2^63 would be cut off


def to_numbers(kind, value):
    """Row of numbers of a value."""
    row: list[int] = []
    try:
        _add(row, resolve(kind), value)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise MessageError(f"the value does not fit the message: {error}") from error
    return row


def from_numbers(kind, row):
    """Value of a decoded row, which the library has checked."""
    source = iter(row)
    value = _take(source, resolve(kind))
    if next(source, None) is not None:
        raise MessageError("numbers after the end")
    return value


def _flags(items):
    """Flags as one signed number of 64 bits. The first one is bit 0."""
    value = sum(1 << i for i, item in enumerate(items) if item)
    return value - (1 << 64) if value >= LARGEST else value


def _number(value):
    if type(value) is not int or not -LARGEST <= value < LARGEST:
        raise ValueError(f"{value} is not a number of 64 bits")
    return value


def _add(row, kind, value):
    what = kind[0]
    if what == "seq":
        _add_fields(row, kind, value)
    elif what == "choice":
        name, content = value
        names = [n for n, _ in kind[1]]
        row.append(names.index(name))
        _add(row, resolve(kind[1][row[-1]][1]), content)
    elif what == "list":
        row.append(len(value))
        for item in value:
            _add(row, resolve(kind[1]), item)
    elif what == "int":
        row.append(_number(value))
    elif what == "enum":
        row.append(kind[1].index(value))
    elif what == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{value} is not true or false")
        row.append(int(value))
    elif what == "bits":
        if set(value) - {"0", "1"}:
            raise ValueError(f"{value} has other characters than 0 and 1")
        row += [len(value), _number(int(value or "0", 2))]
    elif what == "octets":
        if not isinstance(value, bytes):
            raise ValueError("octets are needed")
        row += [len(value), *value]
    elif what == "containing":
        _add(row, resolve(kind[1]), value)
    elif what == "none" or value is not None:
        raise ValueError("a field that is not supported")


def _add_fields(row, kind, value):
    _, root, _, groups = kind
    if value.keys() - {f[0] for f in root} - {f[0] for g in groups for f in g}:
        raise ValueError("unknown field")
    options = [name in value for name, _, optional in root if optional]
    if options:
        row.append(_flags(options))
    present = [[f for f in group if f[0] in value] for group in groups]
    if groups:
        row.append(_flags(present))
    for name, content, optional in root:
        if name in value or not optional:
            _add(row, resolve(content), value[name])
    for group, there in zip(groups, present, strict=True):
        if there:
            _add_fields(row, ["seq", group, False, []], {f[0]: value[f[0]] for f in there})


def _take(source, kind):
    what = kind[0]
    if what == "seq":
        return _take_fields(source, kind)
    if what == "containing":
        return _take(source, resolve(kind[1]))
    if what == "null":
        return None
    first = next(source)
    if what == "choice":
        name, content = kind[1][first]
        return name, _take(source, resolve(content))
    if what == "list":
        return [_take(source, resolve(kind[1])) for _ in range(first)]
    if what == "enum":
        return kind[1][first]
    if what == "bool":
        return bool(first)
    if what == "bits":
        bits = next(source)
        return f"{bits:0{first}b}" if first else ""
    if what == "octets":
        return bytes(next(source) for _ in range(first))
    return first


def _take_fields(source, kind):
    _, root, _, groups = kind
    flags = next(source) if any(optional for _, _, optional in root) else 0
    added = next(source) if groups else 0
    value, k = {}, 0
    for name, content, optional in root:
        if not optional or flags >> k & 1:
            value[name] = _take(source, resolve(content))
        k += optional
    for i, group in enumerate(groups):
        if added >> i & 1:
            value.update(_take_fields(source, ["seq", group, False, []]))
    return value

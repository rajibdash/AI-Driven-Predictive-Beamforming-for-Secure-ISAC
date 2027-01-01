#!/usr/bin/env python3
# Author: Rajib Dash
"""Common behaviour of all records: types, shapes, read-only values, and equality.

A record class lists its fields with the helpers below. Each helper stores the type and
shape of docs/specs/records.md next to the field, so that the check and the Parquet
storage use the same definition.
"""
import math
import operator
from contextlib import contextmanager
from dataclasses import dataclass, field, fields
from pathlib import Path

import numpy as np

SCHEMA_VERSION = "1.0"  # docs/specs/records.md
BEAMS = 64              # Size of the codebook
STEPS = "N"             # Placeholder for the number of history steps


class RecordError(ValueError):
    """A record breaks a rule of docs/specs/records.md."""


def require(condition, message):
    """Raise RecordError with the message if the condition does not hold."""
    if not condition:
        raise RecordError(message)


# Field helpers. "kind" is the stored type: bool, int, float, str, or a NumPy type.

def scalar(kind):
    """A single value of the given Python type."""
    return field(metadata={"kind": kind, "shape": ()})


def array(kind, *shape):
    """An array of the given NumPy type. STEPS stands for a length that can differ."""
    return field(metadata={"kind": kind, "shape": shape})


def texts(length):
    """A fixed number of texts, kept as a tuple."""
    return field(metadata={"kind": str, "shape": (length,)})


def _to_scalar(name, kind, value):
    """Convert to a plain Python value. Only NumPy values and whole numbers are converted."""
    is_bool = isinstance(value, (bool, np.bool_))
    try:
        if kind is bool and is_bool:
            return bool(value)
        if kind is int and not is_bool:
            return operator.index(value)  # refuses 1.5 and "1"
        if kind is float and not is_bool and not isinstance(value, str):
            number = float(value)
            require(math.isfinite(number), f"{name} must be a finite number")
            return number
        if kind is str and isinstance(value, str):
            return value
    except TypeError:
        pass
    raise RecordError(f"{name} must be of type {kind.__name__}, and not {value!r}")


def _to_array(name, kind, shape, value):
    """Return a read-only copy with the right type and number of elements."""
    given = np.asarray(value)
    wanted = np.dtype(kind)
    # Whole numbers may become floats, but never the other way round. Truth values stay apart.
    same_kind = np.can_cast(given.dtype, wanted, "same_kind")
    require(same_kind and (given.dtype == np.bool_) == (wanted == np.bool_),
            f"{name} must be an array of {wanted}, and not {given.dtype}")
    fits = given.ndim == len(shape) and all(
        want in (STEPS, have) for want, have in zip(shape, given.shape, strict=True))
    require(fits, f"{name} must have the shape {shape}, and not {given.shape}")
    copy = np.array(given, dtype=wanted)
    copy.setflags(write=False)
    return copy


@dataclass(frozen=True, eq=False)
class Record:
    """Base of all records. A subclass adds its rules in the method check."""

    schema_version = SCHEMA_VERSION  # the same for every record, so not a field

    def __post_init__(self):
        for f in fields(self):
            kind, shape = f.metadata["kind"], f.metadata["shape"]
            value = getattr(self, f.name)
            if kind is str and shape:
                require(isinstance(value, (tuple, list)) and len(value) == shape[0],
                        f"{f.name} must hold {shape[0]} texts")
                value = tuple(_to_scalar(f.name, str, v) for v in value)
            elif shape:
                value = _to_array(f.name, kind, shape, value)
            else:
                value = _to_scalar(f.name, kind, value)
            object.__setattr__(self, f.name, value)  # the only write to a frozen record
        self.check()

    def check(self):
        """Check the rules of the record. Types and shapes are correct at this point."""

    def __eq__(self, other):
        if type(self) is not type(other):
            return NotImplemented
        pairs = ((getattr(self, f.name), getattr(other, f.name)) for f in fields(self))
        # NaN equals NaN here, because an invalid forecast can contain it.
        return all(np.array_equal(a, b, equal_nan=a.dtype.kind == "f")
                   if isinstance(a, np.ndarray) else a == b for a, b in pairs)

    __hash__ = None  # type: ignore[assignment]  # arrays have no hash

    # Rules that several records use

    def check_range(self, low, high, *names):
        """Every element must be from low to high. NaN is outside of every range."""
        for name in names:
            value = np.asarray(getattr(self, name))
            require(((value >= low) & (value <= high)).all(),
                    f"{name} must be from {low} to {high}")

    def check_choice(self, name, choices):
        """The text must be one of the choices."""
        require(getattr(self, name) in choices, f"{name} must be one of {sorted(choices)}")

    def check_beam_list(self, name):
        """Different beam IDs first, and -1 only in the unused places at the end."""
        beams = getattr(self, name)
        used = beams[beams != -1]
        require((beams[:len(used)] == used).all() and len(np.unique(used)) == len(used)
                and ((used >= 0) & (used < BEAMS)).all(),
                f"{name} must hold different beam IDs, followed by -1 in unused places")
        return used


@contextmanager
def new_file(path):
    """Path to write to. The file gets its final name only after everything has been written.

    An existing file is never replaced, and an error leaves no incomplete file behind.
    """
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} exists and is not replaced")
    part = path.with_name(path.name + ".part")
    try:
        yield part
        part.rename(path)
    finally:
        part.unlink(missing_ok=True)

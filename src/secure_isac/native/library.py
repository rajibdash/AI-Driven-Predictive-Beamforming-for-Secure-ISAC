#!/usr/bin/env python3
# Author: Rajib Dash
"""Loading of a C++ library, with a check that it belongs to this version of the code."""
import ctypes
from ctypes import c_int32
from pathlib import Path


def load(path, version_function: str, version: int, signatures, error: type[Exception]):
    """Open a library. signatures holds the result type and the input types of each function.

    The version is checked first: an older library may not have all of the functions.
    """
    path = Path(path).resolve(strict=True)
    try:
        library = ctypes.CDLL(str(path))
        found = getattr(library, version_function)
    except (OSError, AttributeError) as problem:  # not a library, or another one
        raise error(f"{path} is not the expected library: {problem}") from problem
    found.restype, found.argtypes = c_int32, []
    if found() != version:
        raise error(f"the library has interface version {found()}, and not {version}. "
                    "Build it again")
    for name, (result, *inputs) in signatures.items():
        function = getattr(library, name)
        function.restype, function.argtypes = result, inputs
    return library

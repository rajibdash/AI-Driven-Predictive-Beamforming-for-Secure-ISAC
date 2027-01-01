#!/usr/bin/env python3
# Author: Rajib Dash
"""Random generators for the parts of the study (docs/software-architecture.md).

Each part has its own generator, so a change in one part leaves the random values of the
others unchanged. All policies then see the same channel and the same measurement errors.
"""
import zlib

import numpy as np


def generator(seed: int, part: str):
    """Generator for one part of one trajectory. The same input gives the same values."""
    # crc32 and not hash(), because hash() of a text changes with every start of Python
    return np.random.default_rng([seed, zlib.crc32(part.encode())])

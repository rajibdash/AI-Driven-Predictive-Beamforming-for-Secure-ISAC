#!/usr/bin/env python3
# Author: Rajib Dash
"""The C++ libraries, built as described in cpp/README.md."""
import os

import pytest

from secure_isac.native.beam_core import BeamCore
from secure_isac.native.beam_messages import BeamMessages


def built(root, name):
    """Path of a library. In CI, a missing one is an error."""
    found = [p for p in (root / "build" / "cpp").glob(f"lib{name}.*")
             if p.suffix in (".so", ".dylib")]
    if not found:
        if os.environ.get("BEAM_CORE_REQUIRED"):
            pytest.fail("the C++ library has not been built")
        pytest.skip("the C++ library has not been built, see cpp/README.md")
    return found[0]


@pytest.fixture(scope="session")
def core(root):
    """Timing, probability, and GRU in C++."""
    return BeamCore(built(root, "beam_core"))


@pytest.fixture(scope="session")
def library(root):
    """Messages in C++."""
    return BeamMessages(built(root, "beam_messages"))

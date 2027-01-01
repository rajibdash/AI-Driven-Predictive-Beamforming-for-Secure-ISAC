# Author: Rajib Dash
"""Paths that all tests use."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def root():
    """Top folder of the repository."""
    return ROOT


@pytest.fixture(scope="session")
def configs(root):
    """Folder with the configuration files."""
    return root / "configs"

# Author: Rajib Dash
"""Paths that all tests use."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def pytest_addoption(parser):
    """Reference tests use all trajectories only before a release."""
    parser.addoption("--release", action="store_true",
                     help="use the full number of trajectories, which takes some minutes")


@pytest.fixture(scope="session")
def root():
    """Top folder of the repository."""
    return ROOT


@pytest.fixture(scope="session")
def configs(root):
    """Folder with the configuration files."""
    return root / "configs"

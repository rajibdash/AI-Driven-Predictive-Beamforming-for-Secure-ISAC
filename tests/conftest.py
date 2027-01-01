#!/usr/bin/env python3
# Author: Rajib Dash
"""Paths, settings, and roads that several tests use. All of them are read-only."""
from pathlib import Path

import pytest

from secure_isac.config import (
    load_device_options,
    load_experiment,
    load_predictor,
    load_radio,
    load_scenario,
    load_signalling,
)
from secure_isac.predictors import create
from secure_isac.scenarios import make_trajectory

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


@pytest.fixture(scope="session")
def h1(configs):
    """Experiment of H1: prediction from history."""
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


@pytest.fixture(scope="session")
def h3(configs):
    """Experiment of H3: sensing."""
    return load_experiment(configs / "experiment" / "h3_sensing.yaml")


@pytest.fixture(scope="session")
def h4(configs):
    """Experiment of H4: secrecy."""
    return load_experiment(configs / "experiment" / "h4_secrecy.yaml")


@pytest.fixture(scope="session")
def radio(configs):
    """Radio with the array of 16 x 4 elements."""
    return load_radio(configs / "radio" / "main.yaml")


@pytest.fixture(scope="session")
def primary(configs):
    """Primary condition: 120 km/h at 100 m, without line of sight."""
    return load_scenario(configs / "scenario" / "primary.yaml")


@pytest.fixture(scope="session")
def blockage(configs):
    """Line of sight that a truck blocks."""
    return load_scenario(configs / "scenario" / "blockage.yaml")


@pytest.fixture(scope="session")
def signalling(configs):
    """Widths of the DCI fields."""
    return load_signalling(configs / "signalling" / "main.yaml")


@pytest.fixture(scope="session")
def options(configs):
    """Values of the RRC messages that set up a device."""
    return load_device_options(configs / "device" / "main.yaml")


@pytest.fixture(scope="session")
def policies(h1):
    """Policies of H1 by name."""
    return {p.name: p for p in h1.policies}


@pytest.fixture(scope="session")
def p1(policies):
    """Prediction from history."""
    return policies["P1"]


@pytest.fixture(scope="session")
def tracker(configs):
    """Bayesian tracker for a radio. It needs no training."""
    settings = load_predictor(configs / "predictor" / "bayes.yaml")
    return lambda radio: create(settings, radio)


@pytest.fixture(scope="session")
def road(h1):
    """Trajectory of seed 3 in the primary condition."""
    return make_trajectory(h1.radio, h1.scenario, 3)

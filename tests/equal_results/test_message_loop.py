#!/usr/bin/env python3
# Author: Rajib Dash
"""The closed loop runs through the C++ messages with the same results as through Python."""

import pytest

from secure_isac.config import load_experiment
from secure_isac.scenarios import make_trajectory
from secure_isac.simulation.closed_loop import run_policy, with_period
from secure_isac.simulation.message_loop import MESSAGE_KINDS, Faults
from tests.helpers.message_tools import message_loop


@pytest.mark.parametrize("name", ["P0", "P0-SSB"])
@pytest.mark.parametrize("share", [0.0, 0.1])
def test_same_loop(library, configs, name, share):
    """Also with faults: both languages refuse the same damaged messages."""
    e = load_experiment(configs / "experiment" / "h1_prediction.yaml")
    policy = next(p for p in e.policies if p.name == name)
    road, radio = make_trajectory(e.radio, e.scenario, 3), with_period(e.radio, 40)
    rates = dict.fromkeys(MESSAGE_KINDS, share)
    python, cpp = (message_loop(configs, radio, 3, faults=Faults(rates, rates), **code)
                   for code in ({}, {"messages": library}))
    a, b = (run_policy(radio, policy, road, messages=m) for m in (python, cpp))
    assert a.decisions == b.decisions and a.evaluations == b.evaluations
    assert (python.sent, python.missed) == (cpp.sent, cpp.missed)
    assert bool(python.missed) == (share > 0)

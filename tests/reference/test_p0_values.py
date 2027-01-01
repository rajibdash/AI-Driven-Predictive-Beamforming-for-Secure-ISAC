#!/usr/bin/env python3
# Author: Rajib Dash
"""P0 and P0-SSB against the reference values of docs/specs/measurement.md.

The values there come from separate programs. They use no shadowing, and a random start of the
measurements. With --release, the full number of trajectories and the limit of 0.5 points are
used. Without it, there are fewer trajectories, and the limits are wider.
"""
from collections import defaultdict
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.simulation.closed_loop import compare_policies

PERIODS = (20, 40, 80, 160)


def simulate(configs, experiment, search, number):
    """Mean results by policy and period, in percent."""
    e = load_experiment(configs / "experiment" / f"{experiment}.yaml")
    policies = load_experiment(configs / "experiment" / "h1_prediction.yaml").policies[:2]
    channel = e.scenario.channel
    clear = replace(channel, los=replace(channel.los, shadowing_db=0.0),
                    nlos=replace(channel.nlos, shadowing_db=0.0))
    radio = replace(e.radio, measurement=replace(e.radio.measurement, search=search))
    results = compare_policies(radio, replace(e.scenario, channel=clear), policies, PERIODS,
                               range(number))
    groups = defaultdict(list)
    for r in results:
        groups[r.policy, r.period_ms].append(r)
    return {key: {name: 100 * np.mean([getattr(r, name) for r in group
                                       if getattr(r, name) is not None])
                  for name in ("regret", "net_rate", "regret_blocked")
                  if any(getattr(r, name) is not None for r in group)}
            for key, group in groups.items()}


@pytest.fixture(scope="module")
def size(request):
    """Trajectories, and the allowed difference for regret in percentage points."""
    return (250, 0.5) if request.config.getoption("--release") else (24, 1.5)


@pytest.fixture(scope="module")
def primary(configs, size):
    return simulate(configs, "h1_prediction", "hierarchical", size[0])


@pytest.mark.parametrize("policy, period, regret, net", [
    ("P0", 20, 1.8, 97.8), ("P0", 40, 2.2, 97.6), ("P0", 80, 3.6, 96.2), ("P0", 160, 8.5, 91.5),
    ("P0-SSB", 20, 1.8, 97.8), ("P0-SSB", 40, 2.0, 97.8), ("P0-SSB", 80, 2.9, 97.0),
    ("P0-SSB", 160, 5.7, 94.2)])
def test_hierarchical_search(primary, size, policy, period, regret, net):
    assert primary[policy, period]["regret"] == pytest.approx(regret, abs=size[1])
    assert primary[policy, period]["net_rate"] == pytest.approx(net, abs=size[1])


def test_best_period_of_p0(primary):
    """At 20 or 40 ms. The two periods differ by 0.2 points for P0, and not for P0-SSB."""
    def best(policy):
        return max(PERIODS, key=lambda p: primary[policy, p]["net_rate"])
    assert best("P0") in (20, 40) and best("P0-SSB") in (20, 40)


def test_exhaustive_search(configs, size):
    values = simulate(configs, "h1_prediction", "exhaustive", size[0])
    for period, regret, net in ((20, 0.6, 95.5), (40, 1.1, 97.0), (80, 2.6, 96.5),
                                (160, 7.6, 92.0)):
        assert values["P0", period]["regret"] == pytest.approx(regret, abs=size[1])
        assert values["P0", period]["net_rate"] == pytest.approx(net, abs=size[1])


def test_blockage(configs, size):
    """Regret during a blockage differs by 14 points between trajectories."""
    number, limit = (1000, 1.5) if size[0] == 250 else (size[0], 8)
    values = simulate(configs, "h3_sensing", "hierarchical", number)
    for policy, period, blocked, net in (
            ("P0", 20, 5.0, 98.4), ("P0", 40, 5.5, 98.6), ("P0", 80, 7.3, 98.3),
            ("P0", 160, 11.6, 97.1), ("P0-SSB", 20, 5.0, 98.4), ("P0-SSB", 40, 5.3, 98.6),
            ("P0-SSB", 80, 6.3, 98.5), ("P0-SSB", 160, 8.0, 97.8)):
        assert values[policy, period]["regret_blocked"] == pytest.approx(blocked, abs=limit)
        assert values[policy, period]["net_rate"] == pytest.approx(net, abs=size[1])
    for period, regret in ((20, 1.1), (40, 1.2), (80, 1.6), (160, 2.9)):
        assert values["P0", period]["regret"] == pytest.approx(regret, abs=size[1])

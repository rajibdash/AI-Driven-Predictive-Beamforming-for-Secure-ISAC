#!/usr/bin/env python3
# Author: Rajib Dash
"""Corner cases of the channel: blockage, a user between two beams, and a covered device."""
from dataclasses import replace
from itertools import groupby

import numpy as np
import pytest

from secure_isac.config import load_scenario
from secure_isac.scenarios import make_trajectory
from secure_isac.simulation.closed_loop import run_policy, with_period
from tests.helpers.examples import trajectory
from tests.helpers.roads import without_error


def lowered(road, loss_db):
    """The same road, with a loss on all beams from the 100th step of the evaluated path on."""
    loss = np.where(np.arange(len(road.slot)) >= road.first_step + 100, loss_db, 0.0)[:, None]
    return replace(road, sinr_db=road.sinr_db - loss, wide_sinr_db=road.wide_sinr_db - loss)


# A truck blocks beam 24 from step 33 (165 ms) on, and until 365 ms. Beam 26 is then the best one.
def blocked_path():
    hidden = (np.arange(200) >= 33) & (np.arange(200) < 73)
    sinr, wide = np.full((200, 64), -20.0), np.full((200, 8), -25.0)
    sinr[:, 24], sinr[:, 26] = np.where(hidden, -10, 10), 0
    wide[:, 4], wide[:, 5] = np.where(hidden, -19, 1), -9
    return trajectory(sinr, hidden, wide_sinr_db=wide)


@pytest.mark.parametrize("period, found, back", [
    (20, 1440, 3040),    # searches at 180 ms and, after the truck, at 380 ms (slot 3040)
    (80, 1920, 3200)])   # at 240 ms and 400 ms
def test_sudden_blockage(h1, period, found, back):
    """CC2: the next regular measurement finds the other path. None is added in between."""
    run = run_policy(without_error(h1.radio, period), h1.policies[0], blocked_path())
    changes = [(d.decided_slot, d.beam_id) for d in run.decisions if d.reason == "DIRECT"]
    assert changes == [(found, 26), (back, 24)]
    assert all(d.symbols_used == (8 if d.decided_slot % (8 * period) == 0 else 0)
               for d in run.decisions)
    # 20 ms intervals start 22 slots after a decision, so the loss ends with the one of the change
    first = next(i for i, d in enumerate(run.decisions) if d.decided_slot == found)
    blocked = [x.regret_blocked for x in run.evaluations if x.blocked_share > 0]
    assert blocked[0] > 0 and run.evaluations[first].regret == 0


def test_blockage_with_prediction(h1, p1, configs, tracker):
    """CC2 for P1 on a road with a truck: no extra symbols and no other kind of decision."""
    scenario = load_scenario(configs / "scenario" / "blockage.yaml")
    radio = with_period(h1.radio, 80)
    road = make_trajectory(radio, scenario, 5)
    assert road.fully_blocked.any()
    run = run_policy(radio, p1, road, predictor=tracker(radio))
    assert {d.reason for d in run.decisions} <= {"KEEP", "DIRECT"}
    assert all(d.symbols_used == (8 if d.decided_slot % 640 == 0 else 0) for d in run.decisions)


@pytest.mark.parametrize("name, period", [("P0", 20), ("P0", 160), ("P1", 20), ("P1", 160)])
def test_covered_device_keeps_its_beams(h1, policies, road, tracker, name, period):
    """CC16: a hand takes 10 dB from all beams. The difference between the beams is the same.

    10 dB is a whole number of report steps, so each report changes by exactly this value.
    """
    radio = with_period(h1.radio, period)
    runs = [run_policy(radio, policies[name], r, predictor=tracker(radio))
            for r in (road, lowered(road, 10.0))]
    a, b = ([d.beam_id for d in r.decisions] for r in runs)
    assert [x for x, _ in groupby(a)] == [x for x, _ in groupby(b)]  # the same order of beams
    # Weak beams are then below -140 dBm, the lowest value of a report. P1 uses them as well, and
    # can change one decision earlier or later
    assert sum(x != y for x, y in zip(a, b, strict=True)) <= (1 if name == "P1" else 0)


def test_user_between_two_beams(h1, p1, tracker):
    """CC7: beams 24 and 25 change places by 0.8 dB in each interval, and P1 stays on one.

    An error of 1 dB in each report can still move the forecast by more than the margin (F39).
    P1 then changes the beam far less often than P0, which has no margin.
    """
    steps = 600
    sinr, wide = np.full((steps, 64), -20.0), np.full((steps, 8), -25.0)
    swing = 0.4 * np.where(np.arange(steps) // 4 % 2, 1, -1)
    sinr[:, 24], sinr[:, 25], wide[:, 4] = 10 + swing, 10 - swing, 1
    road = trajectory(sinr, wide_sinr_db=wide)

    def changes(policy, radio):
        run = run_policy(radio, policy, road, predictor=tracker(radio))
        beams = [d.beam_id for d in run.decisions if d.decided_slot >= 10_240 + 320]
        assert len(beams) > 50
        return np.count_nonzero(np.diff(beams))
    assert changes(p1, without_error(h1.radio, 20)) == 0
    measured = with_period(h1.radio, 20)
    assert 3 * changes(p1, measured) < changes(h1.policies[0], measured)

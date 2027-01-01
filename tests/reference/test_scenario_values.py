# Author: Rajib Dash
"""Values stated in docs/specs/scenario.md, compared with the simulated road and channel."""
import dataclasses
import math

import numpy as np
import pytest

from secure_isac import seeds
from secure_isac.config import load_radio, load_scenario
from secure_isac.radio import link
from secure_isac.scenarios import channel, make_trajectory, road


@pytest.fixture(scope="module")
def radio(configs):
    return load_radio(configs / "radio" / "main.yaml")


@pytest.fixture(scope="module", params=["primary", "blockage"])
def scenario(configs, request):
    return load_scenario(configs / "scenario" / f"{request.param}.yaml")


@pytest.fixture(scope="module")
def blockage(configs):
    return load_scenario(configs / "scenario" / "blockage.yaml")


@pytest.fixture(scope="module")
def runs(radio, scenario):
    """Trajectories for the tests of random values."""
    return [make_trajectory(radio, scenario, 100_000 + i) for i in range(400)]


def test_path_loss_follows_tr_38_901(radio, scenario):
    """The loss of the direct path, with the formulas written out again."""
    t = make_trajectory(radio, scenario, 150_000)
    r = np.sqrt(t.user_x**2 + 100**2 + 8.5**2)
    los = 32.4 + 21 * np.log10(r) + 20 * math.log10(28)
    nlos = 22.4 + 35.3 * np.log10(r) + 21.3 * math.log10(28)
    expected = np.maximum(nlos, los) if scenario.propagation == "NLOS" else los
    np.testing.assert_allclose(t.path_loss_db[:, 0] - t.blockage_db, expected, atol=1e-9)


@pytest.mark.parametrize("distance, length", [(25, 14.3), (50, 13.0), (100, 12.5), (200, 12.2)])
def test_shadow_length(blockage, distance, length):
    assert 2 * road.shadow(blockage.blocker, distance)[1] == pytest.approx(length, abs=0.05)


@pytest.mark.parametrize("direction, seconds", [(1, 1.23), (-1, 0.22)])
def test_blockage_duration(blockage, direction, seconds):
    """A user at a constant 120 km/h, 100 m from the base station."""
    time = np.arange(0, 4, 0.0005)
    user = 120 / 3.6 * time
    truck = road.truck_position(blockage.blocker, 100, time, user, 1.0, direction)
    loss = road.blockage_db(blockage.blocker, 100, time, user, truck)
    hidden = time[loss > 0]
    assert hidden[0] == pytest.approx(1.0, abs=0.001)
    assert hidden[-1] - hidden[0] == pytest.approx(seconds, abs=0.005)
    assert loss.max() == 20


def test_evaluated_path_at_100_m(radio, blockage):
    """Azimuth from -30 to +30 degrees is 115 m, or 3.5 s at 120 km/h."""
    steady = dataclasses.replace(blockage, acceleration_std=0)
    t = make_trajectory(radio, steady, 1)
    x = t.user_x[t.first_step:]
    assert np.degrees(np.arctan2(x[0], 100)) == pytest.approx(-30)
    assert x[-1] - x[0] == pytest.approx(115, abs=0.5)
    assert (t.slot[-1] - t.slot[t.first_step]) * 0.125e-3 == pytest.approx(3.5, abs=0.05)
    assert t.slot[t.first_step] * 0.125e-3 == pytest.approx(1.28)


def test_best_beam_changes_under_blockage(radio, configs):
    """Text below the blockage table: from ID 25 (-12.2 dB) to ID 30 (-3.3 dB)."""
    primary = load_scenario(configs / "scenario" / "primary.yaml")
    empty = channel.Street(np.array([-80.0, 80.0]), *np.zeros((3, 0)))

    def sinr(extra):
        loss, u_h, u_v = channel.paths(radio, primary, empty, np.array([20.0]), 100.0)
        loss[:, 0] += extra
        return link.path_sinr_db(radio.array, 132.0, loss, u_h, u_v)[0]

    clear, blocked = sinr(0), sinr(20)
    assert clear.argmax() == 25
    assert blocked.argmax() == 30
    assert blocked[25] == pytest.approx(-12.2, abs=0.05)
    assert blocked[30] == pytest.approx(-3.3, abs=0.05)


def test_random_values_follow_the_table(scenario, runs):
    """Deviations and ranges over 400 trajectories, and correlation of the shadowing."""
    state = (4, 10) if scenario.propagation == "LOS" else (7.8, 13)
    first = np.array([t.shadowing_db[0] for t in runs])
    assert first.std() == pytest.approx(state[0], rel=0.12)
    # Steps that are about one correlation distance apart must correlate with 1/e.
    step = round(state[1] / (120 / 3.6) / 0.005)
    pairs = np.array([(t.shadowing_db[0], t.shadowing_db[step]) for t in runs])
    assert pairs[:, 1].std() == pytest.approx(state[0], rel=0.12)
    assert np.corrcoef(pairs.T)[0, 1] == pytest.approx(math.exp(-1), abs=0.15)

    x = np.concatenate([t.street.scatterer_x for t in runs])
    y = np.concatenate([t.street.scatterer_y for t in runs])
    extra = np.concatenate([t.street.scatterer_loss_db for t in runs])
    assert len(x) == 1600
    assert -80 <= x.min() < -76 and 76 < x.max() <= 80
    assert 95 <= y.min() < 95.5 and 114.5 < y.max() <= 115
    assert extra.mean() == pytest.approx(10, abs=0.4)
    assert extra.std() == pytest.approx(4, abs=0.3)


def test_speed_variation(runs):
    """Acceleration with a deviation of 1 m/s^2, correlated over 2 s."""
    a = np.array([np.diff(t.user_speed[:420]) / 0.005 for t in runs])
    assert a[:, 0].std() == pytest.approx(1, rel=0.12)
    assert a[:, -1].std() == pytest.approx(1, rel=0.12)
    assert np.corrcoef(a[:, 0], a[:, 400])[0, 1] == pytest.approx(math.exp(-1), abs=0.15)
    assert {t.user_speed[0] for t in runs} == {120 / 3.6}


@pytest.mark.parametrize("speed", [30, 120])
def test_speed_limits(radio, blockage, speed):
    """Between 50% and 150% of the nominal speed. At 120 km/h the limits are not reached."""
    slow = dataclasses.replace(blockage, blockage=False, speed_kmh=speed)
    shares = [road.user_movement(slow, seeds.generator(i, "scenarios/user"))[1] / (speed / 3.6)
              for i in range(100)]
    lowest, highest = min(s.min() for s in shares), max(s.max() for s in shares)
    if speed == 30:
        assert (lowest, highest) == pytest.approx((0.5, 1.5))
    else:
        assert 0.5 < lowest < highest < 1.5


def test_walls(runs):
    """Side walls at 0.8 of the user distance."""
    assert runs[0].street.wall_x.tolist() == [-80, 80]


def test_start_and_direction_of_the_truck(scenario, runs):
    if not scenario.blockage:
        assert all(t.truck_x is None for t in runs)
        return
    share, same = [], 0
    for t in runs:
        evaluated = t.slot[-1] - t.slot[t.first_step]
        share.append((t.slot[np.argmax(t.blockage_db > 0)] - t.slot[t.first_step]) / evaluated)
        speed = (t.truck_x[1] - t.truck_x[0]) / 0.005
        assert abs(speed) == pytest.approx(80 / 3.6)
        same += speed > 0
    assert 0.3 <= min(share) < 0.32 and 0.68 < max(share) <= 0.705
    assert np.mean(share) == pytest.approx(0.5, abs=0.02)
    assert same / 400 == pytest.approx(0.5, abs=0.08)

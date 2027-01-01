# Author: Rajib Dash
"""Behaviour of the simulated road and channel (docs/specs/scenario.md)."""
import dataclasses

import numpy as np
import pytest

from secure_isac import seeds
from secure_isac.config import load_radio, load_scenario
from secure_isac.radio import codebook, link
from secure_isac.scenarios import channel, make_trajectory, road


@pytest.fixture(scope="module")
def radio(configs):
    return load_radio(configs / "radio" / "main.yaml")


@pytest.fixture(scope="module")
def primary(configs):
    return load_scenario(configs / "scenario" / "primary.yaml")


@pytest.fixture(scope="module")
def blockage(configs):
    return load_scenario(configs / "scenario" / "blockage.yaml")


def arrays(t):
    return {f.name: getattr(t, f.name) for f in dataclasses.fields(t)
            if isinstance(getattr(t, f.name), np.ndarray)}


def test_same_seed_gives_the_same_trajectory(radio, blockage):
    one, two, other = (make_trajectory(radio, blockage, s) for s in (5, 5, 6))
    for name, value in arrays(one).items():
        np.testing.assert_array_equal(value, arrays(two)[name], name)
    assert not np.array_equal(one.sinr_db[:100], other.sinr_db[:100])


def test_blockage_changes_only_the_direct_path(radio, blockage):
    """The truck must not change any other random value of the trajectory."""
    with_truck = make_trajectory(radio, blockage, 5)
    clear = make_trajectory(radio, dataclasses.replace(blockage, blockage=False), 5)
    assert clear.truck_x is None
    assert not clear.blockage_db.any() and not clear.fully_blocked.any()
    for name in ("user_x", "user_speed", "shadowing_db", "u_h", "u_v"):
        np.testing.assert_array_equal(getattr(with_truck, name), getattr(clear, name))
    np.testing.assert_array_equal(with_truck.path_loss_db[:, 1:], clear.path_loss_db[:, 1:])
    np.testing.assert_allclose(with_truck.path_loss_db[:, 0] - clear.path_loss_db[:, 0],
                               with_truck.blockage_db, atol=1e-9)


def test_parts_have_independent_random_values():
    a, b = (seeds.generator(7, part).normal(size=5) for part in ("scenarios", "observations"))
    assert not np.array_equal(a, b)
    np.testing.assert_array_equal(a, seeds.generator(7, "scenarios").normal(size=5))


def test_shapes_and_times(radio, primary):
    t = make_trajectory(radio, primary, 9)
    steps = len(t.slot)
    assert t.trajectory_id == 9
    assert t.first_step == 256                       # 1.28 s in steps of 5 ms
    assert (np.diff(t.slot) == 40).all() and t.slot[0] == 0
    assert t.sinr_db.shape == (steps, 64)
    assert t.path_loss_db.shape == t.u_h.shape == t.u_v.shape == (steps, 7)
    # The last step is the last one inside the evaluated path.
    end = 100 * np.tan(np.radians(30))
    assert t.user_x[-1] <= end < t.user_x[-1] + t.user_speed[-1] * 0.005 + 1e-3


def test_values_cannot_be_changed(radio, primary):
    t = make_trajectory(radio, primary, 9)
    with pytest.raises(ValueError):
        t.sinr_db[0, 0] = 1
    with pytest.raises(dataclasses.FrozenInstanceError):
        t.trajectory_id = 1


def test_position_is_the_sum_of_speed(radio, primary):
    t = make_trajectory(radio, primary, 9)
    mean_speed = (t.user_speed[1:] + t.user_speed[:-1]) / 2
    np.testing.assert_allclose(np.diff(t.user_x), mean_speed * 0.005)


def test_sinr_contains_paths_and_shadowing(radio, primary):
    t = make_trajectory(radio, primary, 9)
    without = link.path_sinr_db(radio.array, 132.0, t.path_loss_db, t.u_h, t.u_v)
    np.testing.assert_allclose(t.sinr_db, without + t.shadowing_db[:, None])
    np.testing.assert_allclose(t.rsrp_dbm(radio.measurement), t.sinr_db - 113.0)


def test_wall_reflection_is_a_mirrored_user(radio, blockage):
    """User at x = 30 m, wall at 80 m: the image is at 130 m."""
    street = channel.Street(np.array([-80.0, 80.0]), *np.zeros((3, 0)))
    loss, u_h, u_v = channel.paths(radio, blockage, street, np.array([30.0]), 100.0)
    r = np.sqrt(130**2 + 100**2 + 8.5**2)
    assert loss[0, 2] == pytest.approx(
        link.path_loss_db(blockage.channel, "LOS", r, 28) + 6)
    direction = codebook.panel_coordinates(radio.array, np.array([130, 100, -8.5]) / r)
    assert (u_h[0, 2], u_v[0, 2]) == pytest.approx(direction)
    assert loss[0, 1] > loss[0, 2]                   # the other wall is further away


def test_wall_reflects_only_between_the_walls(radio, blockage):
    street = channel.Street(np.array([-80.0, 80.0]), *np.zeros((3, 0)))
    loss, *_ = channel.paths(radio, blockage, street, np.array([-80.1, -79.9, 79.9, 80.1]), 100.0)
    assert np.isinf(loss[:, 1:3]).tolist() == [[True] * 2, [False] * 2, [False] * 2, [True] * 2]


def test_scatterer_path(radio, blockage):
    """Base station to (40, 110), then to the user at (10, 100). Both are 1.5 m high."""
    street = channel.Street(np.array([-80.0, 80.0]), *np.array([[40.0], [110.0], [7.0]]))
    loss, u_h, u_v = channel.paths(radio, blockage, street, np.array([10.0]), 100.0)
    first = np.sqrt(40**2 + 110**2 + 8.5**2)
    total = first + np.hypot(30, 10)
    assert loss[0, 3] == pytest.approx(link.path_loss_db(blockage.channel, "LOS", total, 28) + 7)
    direction = codebook.panel_coordinates(radio.array, np.array([40, 110, -8.5]) / first)
    assert (u_h[0, 3], u_v[0, 3]) == pytest.approx(direction)


def test_scatterer_height_counts(radio, blockage):
    """A user 4 m above the scatterer has a longer second part of the path."""
    high = dataclasses.replace(blockage, user_height_m=5.5)
    street = channel.Street(np.array([-80.0, 80.0]), *np.array([[40.0], [110.0], [7.0]]))
    loss, *_ = channel.paths(radio, high, street, np.array([38.0]), 110.0)
    total = np.sqrt(40**2 + 110**2 + 8.5**2) + np.hypot(2, 4)
    assert loss[0, 3] == pytest.approx(link.path_loss_db(blockage.channel, "LOS", total, 28) + 7)


def test_reflections_receive_the_extra_nlos_loss(radio, blockage):
    """The difference between NLOS and LOS loss at the user distance of 100 m."""
    street = channel.Street(np.array([-80.0, 80.0]), *np.array([[40.0], [110.0], [7.0]]))
    x = np.array([10.0])
    los, *_ = channel.paths(radio, blockage, street, x, 100.0)
    nlos, *_ = channel.paths(radio, dataclasses.replace(blockage, propagation="NLOS"),
                             street, x, 100.0)
    extra = np.subtract(*(link.path_loss_db(blockage.channel, s, 100, 28)
                          for s in ("NLOS", "LOS")))
    np.testing.assert_allclose((nlos - los)[0, 1:], extra)


def test_loss_rises_and_falls_in_30_ms(blockage):
    time = np.arange(0, 3, 0.005)
    user = 120 / 3.6 * time
    truck = road.truck_position(blockage.blocker, 100, time, user, 1.0, -1)
    loss = road.blockage_db(blockage.blocker, 100, time, user, truck)
    np.testing.assert_allclose(loss[199:208], [0, 0, 20 / 6, 40 / 6, 10, 80 / 6, 100 / 6, 20, 20],
                               atol=1e-6)
    down = loss[np.flatnonzero(loss == 20)[-1]:]
    assert (np.diff(down) <= 0).all() and down[-1] == 0


@pytest.mark.parametrize("direction", [1, -1])
def test_loss_over_the_whole_blockage(blockage, direction):
    """Compared at every step with the loss written out from the geometry."""
    time = np.arange(0, 3, 0.005)
    user = 120 / 3.6 * time
    truck = road.truck_position(blockage.blocker, 100, time, user, 1.0, direction)
    length, shadow_speed = 12 * 100 / 96, direction * 80 / 3.6 * 100 / 96
    end = 1.0 + length / (120 / 3.6 - shadow_speed)
    expected = 20 * np.clip(np.minimum(time - 1.0, end - time) / 0.03, 0, 1)
    found = road.blockage_db(blockage.blocker, 100, time, user, truck)
    np.testing.assert_allclose(found, expected, atol=1e-6)


def test_full_blockage_is_marked(radio, blockage):
    t = make_trajectory(radio, blockage, 5)
    assert t.fully_blocked.any()
    np.testing.assert_array_equal(t.fully_blocked, t.blockage_db == 20)
    assert not t.blockage_db[:t.first_step].any()


@pytest.mark.parametrize("speed, direction", [(30, 1), (30, -1), (60, 1), (60, -1)])
def test_truck_reaches_the_user_at_the_start(blockage, speed, direction):
    """A faster truck reaches the user from behind, and a slower one is overtaken."""
    time = np.arange(0, 8, 0.005)
    user = speed / 3.6 * time
    truck = road.truck_position(blockage.blocker, 100, time, user, 2.0, direction)
    loss = road.blockage_db(blockage.blocker, 100, time, user, truck)
    assert time[loss > 0][0] == pytest.approx(2.0, abs=0.0051)


def test_blockage_that_lasts_to_the_end(blockage):
    """The loss must not fall because the simulated path ends."""
    time = np.arange(0, 1.5, 0.005)
    user = 120 / 3.6 * time
    truck = road.truck_position(blockage.blocker, 100, time, user, 1.0, 1)
    assert road.blockage_db(blockage.blocker, 100, time, user, truck)[-1] == 20


@pytest.mark.parametrize("propagation", ["LOS", "NLOS"])
def test_all_conditions_can_be_simulated(radio, primary, propagation):
    """The 46 conditions of the data sets, one trajectory each."""
    count = 0
    for distance in (25, 50, 100, 200):
        for speed in (30, 60, 120):
            for hidden in (False, True):
                if hidden and (distance, speed) == (25, 120):
                    continue
                condition = dataclasses.replace(primary, distance_m=distance, speed_kmh=speed,
                                                propagation=propagation, blockage=hidden)
                t = make_trajectory(radio, condition, 11)
                assert np.isfinite(t.sinr_db).all()
                assert t.fully_blocked.any() == hidden
                count += 1
    assert count == 23

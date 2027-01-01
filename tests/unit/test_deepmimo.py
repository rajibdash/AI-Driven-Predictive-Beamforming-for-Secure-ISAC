# Author: Rajib Dash
"""Adapter for DeepMIMO, tested with paths in its format (docs/datasets.md, level 2).

No DeepMIMO file is used. The paths of our own channel are written in the conventions of
DeepMIMO v4 and read back: angles in degrees, azimuth from the x axis, elevation from the
zenith, power in dB for 0 dB sent, and NaN for a missing path.
"""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.radio import link
from secure_isac.scenarios import channel, deepmimo

TURN = 130.0   # direction in which the panel looks, in degrees from the x axis
SITE = np.array([40.0, -7.0, 10.0])


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h3_sensing.yaml")


@pytest.fixture(scope="module")
def street(e):
    """Users every 20 cm along a lane, seen by a panel that is turned and moved."""
    x = np.arange(-60, 60.01, 0.2)
    scene = channel.make_street(e.scenario, np.random.default_rng(3))
    loss, u_h, u_v = channel.paths(e.radio, e.scenario, scene, x, 100.0)
    # Panel coordinates back to a direction: along the panel, across it, and up
    tilt, side = np.radians(e.radio.array.downtilt_deg), u_h
    forward, up = [], []
    for s, v in zip(side.ravel(), u_v.ravel(), strict=True):
        # forward * sin(tilt) + up * cos(tilt) = v, and the vector has the length 1
        c = np.sqrt(1 - s**2)
        angle = np.arcsin(np.clip(v / c, -1, 1)) - tilt
        forward.append(c * np.cos(angle))
        up.append(c * np.sin(angle))
    forward, up = np.reshape(forward, side.shape), np.reshape(up, side.shape)
    turn = np.radians(TURN)
    east = forward * np.cos(turn) + side * np.sin(turn)
    north = forward * np.sin(turn) - side * np.cos(turn)
    missing = np.isinf(loss)
    lane = (100 * np.array([np.cos(turn), np.sin(turn)])
            + x[:, None] * np.array([np.sin(turn), -np.cos(turn)]) + SITE[:2])
    power = np.where(missing, np.nan, -loss)
    data = SimpleNamespace(
        power=power,
        aod_az=np.where(missing, np.nan, np.degrees(np.arctan2(north, east)) % 360),
        aod_el=np.where(missing, np.nan, np.degrees(np.arccos(up))),
        inter=np.where(missing, np.nan, [0] + [1] * 2 + [3] * 4),
        rx_pos=np.column_stack([lane, np.full(len(x), 1.5)]), tx_pos=SITE[None, :])
    return x, scene, data


def convert(e, data, **values):
    settings = {"speed_kmh": 120.0, "boresight_deg": TURN, "trajectory_id": 1_000_000,
                "rows": np.arange(len(data.power)), **values}
    return deepmimo.vehicle(e.radio, e.scenario, deepmimo.read_paths(data, 28.0), **settings)


def test_same_sinr_as_the_own_channel(e, street):
    x, scene, data = street
    t = convert(e, data, speed_kmh=111.11)  # at 120 km/h, some steps lie between two users
    nearest = np.round((t.user_x - t.user_x[0]) / 0.2).astype(int)
    loss, u_h, u_v = channel.paths(e.radio, e.scenario, scene, x[nearest], 100.0)
    k = e.scenario.channel.aligned_constant_db
    strong = link.path_sinr_db(e.radio.array, k, loss, u_h, u_v)
    assert t.sinr_db == pytest.approx(strong, abs=1e-6)
    assert t.wide_sinr_db == pytest.approx(
        link.wide_path_sinr_db(e.radio.array, k, loss, u_h, u_v), abs=1e-6)


def test_movement(e, street):
    _, _, data = street
    t = convert(e, data)
    assert np.diff(t.user_x) == pytest.approx(120 / 3.6 * 0.005)
    assert np.all(np.diff(t.slot) == 40) and t.slot[0] == 0
    assert t.first_step == 256                       # 1.28 s of history
    assert t.user_x[-1] == pytest.approx(120)  # 720 steps of 1/6 m
    assert t.trajectory_id == 1_000_000 and not t.fully_blocked.any()
    back = convert(e, data, rows=np.arange(len(data.power))[::-1])
    assert back.sinr_db[0] == pytest.approx(t.sinr_db[-1], abs=1.0)


def test_wrong_unit_of_power_is_found(e, street):
    """Power in dBm instead of dB would shift every SINR by 30 dB."""
    data = street[2]
    for shift in (30, -30):
        with pytest.raises(ValueError, match="free-space"):
            deepmimo.read_paths(SimpleNamespace(**{**vars(data), "power": data.power + shift}),
                                28.0)


def test_without_a_direct_path_the_unit_cannot_be_checked(street):
    data = SimpleNamespace(**{**vars(street[2]), "inter": np.ones_like(street[2].power)})
    with pytest.raises(ValueError, match="direct path"):
        deepmimo.read_paths(data, 28.0)


def test_uncovered_positions(e, street):
    """A user without any path splits the row. Values are never filled in."""
    data = street[2]
    power = data.power.copy()
    power[200:205] = np.nan
    paths = deepmimo.read_paths(SimpleNamespace(**{**vars(data), "power": power}), 28.0)
    parts = deepmimo.covered_parts(paths, np.arange(len(power)))
    assert [(p[0], p[-1]) for p in parts] == [(0, 199), (205, len(power) - 1)]
    with pytest.raises(ValueError, match="without a path"):
        deepmimo.vehicle(e.radio, e.scenario, paths, rows=np.arange(len(power)),
                         speed_kmh=120.0, boresight_deg=TURN, trajectory_id=1_000_000)


@pytest.mark.parametrize("change, text", [
    ({"aod_el": np.zeros((3, 2))}, "shape"), ({"rx_pos": np.zeros((5, 3))}, "shape")])
def test_wrong_shapes(street, change, text):
    with pytest.raises(ValueError, match=text):
        deepmimo.read_paths(SimpleNamespace(**{**vars(street[2]), **change}), 28.0)


def test_a_short_row_is_refused(e, street):
    with pytest.raises(ValueError, match="1.28 s"):  # 42.7 m at 120 km/h
        convert(e, street[2], rows=np.arange(213))


def test_rows_of_a_grid():
    """Users of one line, in the order of their position along it."""
    x, y = np.meshgrid(np.arange(4) * 0.2, [5.0, 5.2, 5.4])
    position = np.column_stack([x.ravel()[::-1], y.ravel()[::-1], np.full(12, 1.5)])
    row = deepmimo.users_on_line(position, axis="x", at=5.2)
    assert list(position[row, 0]) == pytest.approx([0, 0.2, 0.4, 0.6])
    assert set(position[row, 1]) == {5.2}
    column = deepmimo.users_on_line(position, axis="y", at=0.4)
    assert list(position[column, 1]) == pytest.approx([5.0, 5.2, 5.4])
    with pytest.raises(ValueError, match="no user"):
        deepmimo.users_on_line(position, axis="x", at=9.0)


def test_station_height_does_not_come_from_the_settings(e, street):
    """Angles of the data contain the height of the real station."""
    higher = replace(e.radio, array=replace(e.radio.array, height_m=25.0))
    paths = deepmimo.read_paths(street[2], 28.0)
    a, b = (deepmimo.vehicle(r, e.scenario, paths, rows=np.arange(601), speed_kmh=120.0,
                             boresight_deg=TURN, trajectory_id=1) for r in (e.radio, higher))
    assert np.array_equal(a.sinr_db, b.sinr_db)


def one_path(loss_db):
    """One user at a distance of 100 m, with a direct path only."""
    return SimpleNamespace(power=[[-loss_db]], aod_az=[[90.0]], aod_el=[[90.0]], inter=[[0]],
                           rx_pos=[[10.0, 130.0, 10.0]], tx_pos=[10.0, 30.0, 10.0])


def test_free_space_loss():
    """32.45 + 20 log10(100) + 20 log10(28) = 101.39 dB, and 6 dB of difference are allowed."""
    for allowed in (95.5, 101.4, 107.3):
        paths = deepmimo.read_paths(one_path(allowed), 28.0)
        assert paths.loss_db[0, 0] == allowed
        assert paths.direction[0, 0] == pytest.approx([0, 1, 0], abs=1e-12)
    for refused, difference in ((95.3, "-6.1"), (107.5, "6.1")):
        with pytest.raises(ValueError, match=f"by {difference} dB"):
            deepmimo.read_paths(one_path(refused), 28.0)


def test_shortest_line(e, street):
    """256 steps of history, and two of the evaluated path: 257 x 1/6 m = 42.83 m."""
    t = convert(e, street[2], rows=np.arange(216))  # 43.0 m
    assert len(t.slot) == 259 and t.first_step == 256
    assert t.user_speed == pytest.approx(120 / 3.6)
    with pytest.raises(ValueError, match="1.28 s"):
        convert(e, street[2], rows=np.arange(214))  # 42.6 m


def test_free_space_loss_uses_the_distance_of_each_user():
    """Users at 1,000 m, 10 m, and 10 m, each with the loss of its own distance."""
    distance = np.array([1000.0, 10.0, 10.0])
    loss = 32.45 + 20 * np.log10(distance) + 20 * np.log10(28)
    data = SimpleNamespace(
        power=-loss[:, None], aod_az=np.zeros((3, 1)), aod_el=np.full((3, 1), 90.0),
        inter=np.zeros((3, 1)), rx_pos=np.column_stack([distance, np.zeros(3), np.zeros(3)]),
        tx_pos=np.zeros(3))
    assert deepmimo.read_paths(data, 28.0).covered.all()
    with pytest.raises(ValueError, match="free-space"):  # the losses belong to other users
        deepmimo.read_paths(SimpleNamespace(**{**vars(data), "power": -loss[[1, 0, 0], None]}),
                            28.0)

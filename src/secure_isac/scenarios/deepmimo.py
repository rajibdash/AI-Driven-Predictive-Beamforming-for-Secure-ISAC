#!/usr/bin/env python3
# Author: Rajib Dash
"""Trajectories from ray-traced paths in the DeepMIMO v4 format (docs/datasets.md, level 2).

The adapter needs only the arrays of a loaded DeepMIMO scenario, and not its software. Their
meaning follows the DeepMIMO conventions, read on 2027-01-01:

- aod_az: direction at the base station in degrees, from the x axis, counter-clockwise
- aod_el: angle from the zenith in degrees, so 90 is horizontal
- power: received power in dB for 0 dB sent, without antenna gain
- inter: 0 for the direct path. Missing paths are NaN

The documentation names both dBm and dBW for the power. The direct paths are therefore
compared with the loss in free space, which finds an error of 30 dB.
"""
import math
from dataclasses import dataclass

import numpy as np

from .. import config
from ..radio import codebook, link
from .trajectory import Trajectory

UNIT_TOLERANCE_DB = 6  # ray tracers and free space differ by less, and the units by 30 dB


@dataclass(frozen=True, eq=False)
class RayPaths:
    """Paths from one base station to all users: users x paths, with an infinite loss if missing."""

    loss_db: np.ndarray
    direction: np.ndarray  # users x paths x 3, unit vectors that start at the base station
    user_position: np.ndarray  # users x 3, in metres

    @property
    def covered(self):
        """True for each user that has at least one path."""
        return np.isfinite(self.loss_db).any(axis=1)


def read_paths(dataset, frequency_ghz):
    """Read and check the arrays of a DeepMIMO data set for one base station."""
    power, azimuth, zenith, kind = (np.asarray(getattr(dataset, name), dtype=float)
                                    for name in ("power", "aod_az", "aod_el", "inter"))
    users = np.asarray(dataset.rx_pos, dtype=float)
    station = np.asarray(dataset.tx_pos, dtype=float).reshape(-1)
    if not (power.ndim == 2 and power.shape == azimuth.shape == zenith.shape == kind.shape
            and users.shape == (len(power), 3) and station.shape == (3,)):
        raise ValueError("the arrays of the data set do not have the expected shape")

    missing = np.isnan(power) | np.isnan(azimuth) | np.isnan(zenith)
    azimuth, zenith = (np.radians(np.where(missing, 0, a)) for a in (azimuth, zenith))
    direction = np.stack([np.sin(zenith) * np.cos(azimuth), np.sin(zenith) * np.sin(azimuth),
                          np.cos(zenith)], axis=-1)
    loss = np.where(missing, np.inf, -power)

    direct = (kind == 0) & ~missing
    if not direct.any():
        raise ValueError("the unit of the power cannot be checked without a direct path")
    distance = np.linalg.norm(users - station, axis=1)[np.nonzero(direct)[0]]
    free_space = 32.45 + 20 * np.log10(distance) + 20 * math.log10(frequency_ghz)
    difference = float(np.median(loss[direct] - free_space))
    if abs(difference) > UNIT_TOLERANCE_DB:
        raise ValueError(f"direct paths differ from the free-space loss by {difference:.1f} dB")
    return RayPaths(loss, direction, users)


def users_on_line(position, axis, at, tolerance_m=0.01):
    """Users on a line along the x or y axis, in the order of their position on it."""
    along, across = (0, 1) if axis == "x" else (1, 0)
    found = np.flatnonzero(np.abs(position[:, across] - at) <= tolerance_m)
    if len(found) == 0:
        raise ValueError(f"no user has the position {at} across the axis {axis}")
    return found[np.argsort(position[found, along])]


def covered_parts(paths: RayPaths, rows):
    """Split a line of users where one of them has no path. Each part can hold a vehicle."""
    covered = np.concatenate([[False], paths.covered[rows], [False]])
    edges = np.flatnonzero(np.diff(covered)).reshape(-1, 2)
    return [np.asarray(rows)[first:end] for first, end in edges]


def vehicle(radio: config.Radio, scenario: config.Scenario, paths: RayPaths, rows, *,
            speed_kmh, boresight_deg, trajectory_id):
    """Trajectory of a vehicle that drives over a line of users at a constant speed.

    The channel at each step is that of the nearest user, and nothing is interpolated.
    boresight_deg is the direction of the panel, seen from above and counted like aod_az. The
    first 1.28 s are history. There is no truck, and no shadowing is added, because the ray
    tracer contains both the buildings and the distance.
    """
    rows = np.asarray(rows)
    if not paths.covered[rows].all():
        raise ValueError("the line contains users without a path, see covered_parts")
    step = speed_kmh / 3.6 * scenario.step_ms / 1000
    places = np.diff(paths.user_position[rows], axis=0)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(places, axis=1))])
    x = np.arange(0, along[-1] + 1e-9, step)
    first_step = round(scenario.lead_in_s * 1000 / scenario.step_ms)
    if len(x) <= first_step + 1:
        raise ValueError(f"the line is shorter than the history of {scenario.lead_in_s} s")
    after = np.clip(np.searchsorted(along, x), 1, len(along) - 1)
    nearest = after - (x - along[after - 1] < along[after] - x)

    # Turn the directions, so that the panel looks along y. x then points along the panel.
    turn = math.radians(boresight_deg)
    east, north, up = np.moveaxis(paths.direction[rows], -1, 0)
    turned = np.stack([east * math.sin(turn) - north * math.cos(turn),
                       east * math.cos(turn) + north * math.sin(turn), up], axis=-1)
    u_h, u_v = codebook.panel_coordinates(radio.array, turned)
    loss = paths.loss_db[rows]
    settings = (radio.array, scenario.channel.aligned_constant_db, loss, u_h, u_v)
    zero = np.zeros(len(x))
    return Trajectory(
        trajectory_id=trajectory_id, first_step=first_step,
        slot=np.arange(len(x)) * round(scenario.step_ms / radio.carrier.slot_ms),
        user_x=x, user_speed=np.full(len(x), speed_kmh / 3.6), truck_x=None, street=None,
        path_loss_db=loss[nearest], u_h=u_h[nearest], u_v=u_v[nearest], blockage_db=zero,
        fully_blocked=np.zeros(len(x), bool), shadowing_db=zero,
        sinr_db=link.path_sinr_db(*settings)[nearest],
        wide_sinr_db=link.wide_path_sinr_db(*settings)[nearest])

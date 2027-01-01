#!/usr/bin/env python3
# Author: Rajib Dash
"""One trajectory with the true channel (docs/specs/scenario.md).

This is the truth. Predictors and policies must never see it.
"""
from dataclasses import dataclass, fields

import numpy as np

from .. import config, seeds
from ..radio import link
from . import channel, road


@dataclass(frozen=True, eq=False)
class Trajectory:
    """True positions, paths, blockage, and SINR at each step. Arrays are read-only."""

    trajectory_id: int         # equal to the seed
    first_step: int            # start of the evaluated path. Steps before it are the lead-in
    slot: np.ndarray           # time of each step, in slots of 0.125 ms
    user_x: np.ndarray         # m
    user_speed: np.ndarray     # m/s
    truck_x: np.ndarray | None  # centre of the truck in m, None without a truck
    street: channel.Street | None  # None for a trajectory from external data
    path_loss_db: np.ndarray   # steps x paths, with blockage and without shadowing
    u_h: np.ndarray            # steps x paths, panel coordinates
    u_v: np.ndarray
    blockage_db: np.ndarray    # extra loss of the direct path
    fully_blocked: np.ndarray  # true while this loss has its highest value
    shadowing_db: np.ndarray   # added to the SINR of all beams
    sinr_db: np.ndarray        # steps x 64 beams
    wide_sinr_db: np.ndarray   # steps x 8 wide SSB beams

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, np.ndarray):
                value.setflags(write=False)

    def rsrp_dbm(self, measurement: config.Measurement):
        """True RSRP of all beams, without measurement error."""
        return link.rsrp_dbm(self.sinr_db, measurement)


def make_trajectory(radio: config.Radio, scenario: config.Scenario, seed: int):
    """Create the trajectory that belongs to a seed.

    Each random part has its own generator. A trajectory with a truck is therefore equal to
    the one without it, apart from the blockage.
    """
    distance = scenario.distance_m
    x, speed, first_step = road.user_movement(scenario, seeds.generator(seed, "scenarios/user"))
    time = np.arange(len(x)) * scenario.step_ms / 1000

    truck_x, blockage = None, np.zeros(len(x))
    if scenario.blockage:
        blocker, rng = scenario.blocker, seeds.generator(seed, "scenarios/truck")
        share = rng.uniform(blocker.earliest_start, blocker.latest_start)
        start = time[first_step] + share * (time[-1] - time[first_step])
        truck_x = road.truck_position(blocker, distance, time, x, start, rng.choice([-1, 1]))
        blockage = road.blockage_db(blocker, distance, time, x, truck_x)

    street = channel.make_street(scenario, seeds.generator(seed, "scenarios/street"))
    path_loss, u_h, u_v = channel.paths(radio, scenario, street, x, distance)
    path_loss[:, 0] += blockage
    shadowing = channel.shadowing_db(scenario.channel, scenario.propagation, x,
                                     seeds.generator(seed, "scenarios/shadowing"))
    all_paths = (radio.array, scenario.channel.aligned_constant_db, path_loss, u_h, u_v)
    return Trajectory(
        trajectory_id=seed, first_step=first_step,
        slot=np.arange(len(x)) * round(scenario.step_ms / radio.carrier.slot_ms),
        user_x=x, user_speed=speed, truck_x=truck_x, street=street,
        path_loss_db=path_loss, u_h=u_h, u_v=u_v, blockage_db=blockage,
        fully_blocked=scenario.blockage & (blockage >= scenario.blocker.loss_db),
        shadowing_db=shadowing,
        sinr_db=link.path_sinr_db(*all_paths) + shadowing[:, None],
        wide_sinr_db=link.wide_path_sinr_db(*all_paths) + shadowing[:, None])

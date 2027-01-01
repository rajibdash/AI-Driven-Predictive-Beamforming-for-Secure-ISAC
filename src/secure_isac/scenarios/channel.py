#!/usr/bin/env python3
# Author: Rajib Dash
"""Paths from the base station to a receiver, and shadowing (docs/specs/scenario.md).

Paths are in this order: direct, left wall, right wall, and then the scatterers.
"""
from dataclasses import dataclass

import numpy as np

from .. import config
from ..radio import codebook, link


@dataclass(frozen=True, eq=False)
class Street:
    """Walls and scatterers of one trajectory. All receivers see the same ones."""

    wall_x: np.ndarray
    scatterer_x: np.ndarray
    scatterer_y: np.ndarray
    scatterer_loss_db: np.ndarray


def make_street(scenario: config.Scenario, rng):
    """Draw the scatterers, and place the two walls."""
    c, d = scenario.channel, scenario.distance_m
    reach = c.scatterer_share * d
    return Street(
        wall_x=np.array([-c.wall_share * d, c.wall_share * d]),
        scatterer_x=rng.uniform(-reach, reach, c.scatterers),
        scatterer_y=d + rng.uniform(c.scatterer_near_m, c.scatterer_far_m, c.scatterers),
        scatterer_loss_db=rng.normal(c.scatterer_loss_db, c.scatterer_loss_std_db, c.scatterers))


def paths(radio: config.Radio, scenario: config.Scenario, street: Street, x, y):
    """Loss in dB, u_h, and u_v of all paths, for receivers at the positions x on a lane y.

    The first dimension is the position, and the last one the path. Shadowing and blockage
    are not included. A path that does not exist has an infinite loss.
    """
    c, frequency = scenario.channel, radio.carrier.frequency_ghz
    x = np.asarray(x, dtype=float)[:, None]

    def direction(px, py, height):
        """Distance and panel coordinates of points, seen from the base station."""
        vector = np.stack(np.broadcast_arrays(px, py, height - radio.array.height_m), axis=-1)
        distance = np.linalg.norm(vector, axis=-1)
        return distance, *codebook.panel_coordinates(radio.array, vector / distance[..., None])

    def loss(state, distance):
        return link.path_loss_db(c, state, distance, frequency)

    # Without line of sight, reflections also lose the difference between the two states.
    extra = (loss(scenario.propagation, scenario.distance_m)
             - loss("LOS", scenario.distance_m))

    direct, *direct_u = direction(x, y, scenario.user_height_m)

    # A reflection at a wall is a straight line to the mirrored receiver.
    wall, *wall_u = direction(2 * street.wall_x - x, y, scenario.user_height_m)
    between = np.abs(x) < c.wall_share * scenario.distance_m
    wall_loss = np.where(between, loss("LOS", wall) + c.wall_loss_db + extra, np.inf)

    first, *scatterer_u = direction(street.scatterer_x, street.scatterer_y, c.scatterer_height_m)
    second = np.sqrt((street.scatterer_x - x)**2 + (street.scatterer_y - y)**2
                     + (c.scatterer_height_m - scenario.user_height_m)**2)
    scatterer_loss = loss("LOS", first + second) + street.scatterer_loss_db + extra
    scatterer_u = [np.broadcast_to(u, second.shape) for u in scatterer_u]

    return (np.concatenate([loss(scenario.propagation, direct), wall_loss, scatterer_loss], -1),
            *(np.concatenate(u, -1) for u in zip(direct_u, wall_u, scatterer_u, strict=True)))


def shadowing_db(channel: config.Channel, propagation, x, rng):
    """Shadowing at each position along the road, common to all paths and beams."""
    state = channel.los if propagation == "LOS" else channel.nlos
    keep = np.exp(-np.abs(np.diff(x)) / state.correlation_m)
    normal = rng.normal(size=len(x))
    value = [normal[0]]
    for k, z in zip(keep, normal[1:], strict=True):
        value.append(k * value[-1] + np.sqrt(1 - k**2) * z)
    return state.shadowing_db * np.array(value)

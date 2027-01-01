#!/usr/bin/env python3
# Author: Rajib Dash
"""Movement of the user and the truck, and the blockage it causes (docs/specs/scenario.md).

x is the position along the road in metres, and 0 is the point next to the base station.
Time is in seconds, and speed in metres per second.
"""
import math

import numpy as np

from .. import config


def user_movement(scenario: config.Scenario, rng):
    """Position and speed of the user at each step, and the step where the evaluation starts.

    The user starts with its nominal speed. The first steps are the lead-in, and the last one
    is the last step inside the evaluated path.
    """
    dt = scenario.step_ms / 1000
    first_step = round(scenario.lead_in_s / dt)
    length = 2 * scenario.distance_m * math.tan(math.radians(scenario.max_azimuth_deg))
    # The acceleration is a normal value that loses its memory over the correlation time.
    keep = math.exp(-dt / scenario.acceleration_correlation_s)
    renew = scenario.acceleration_std * math.sqrt(1 - keep**2)

    nominal = scenario.speed_kmh / 3.6
    slowest, fastest = scenario.min_speed_share * nominal, scenario.max_speed_share * nominal

    acceleration = scenario.acceleration_std * rng.normal()
    x, speed = [0.0], [nominal]
    while len(x) <= first_step or x[-1] - x[first_step] <= length:
        speed.append(min(max(speed[-1] + acceleration * dt, slowest), fastest))
        x.append(x[-1] + (speed[-2] + speed[-1]) / 2 * dt)
        acceleration = keep * acceleration + renew * rng.normal()
    # The loop ends one step behind the evaluated path.
    position = np.array(x[:-1])
    return position - position[first_step] - length / 2, np.array(speed[:-1]), first_step


def shadow(blocker: config.Blocker, distance_m):
    """Scale from the lane of the truck to that of the user, and half the shadow length."""
    scale = distance_m / (distance_m - blocker.lane_offset_m)
    return scale, scale * blocker.length_m / 2


def truck_position(blocker: config.Blocker, distance_m, time, user_x, start, direction):
    """Centre of the truck at each time, so that its shadow reaches the user at start.

    direction is 1 if the truck drives like the user, and -1 if it drives against it.
    """
    scale, half = shadow(blocker, distance_m)
    speed = direction * blocker.speed_kmh / 3.6
    user_speed = np.interp(start, time[1:], np.diff(user_x) / np.diff(time))
    # A user that is faster than the shadow enters it from behind, and a slower one in front.
    side = 1 if user_speed > speed * scale else -1
    centre = np.interp(start, time, user_x) + side * half
    return centre / scale + speed * (time - start)


def blockage_db(blocker: config.Blocker, distance_m, time, user_x, truck_x):
    """Extra loss of the direct path while the user is in the shadow of the truck.

    The loss rises from the time the user enters the shadow, and is zero again when it
    leaves it. Times between two steps are interpolated.
    """
    scale, half = shadow(blocker, distance_m)
    depth = half - np.abs(user_x - scale * truck_x)  # positive inside the shadow
    loss = np.zeros(len(time))
    edges = np.flatnonzero(np.diff(np.concatenate([[False], depth > 0, [False]])))
    for first, end in edges.reshape(-1, 2):  # steps first to end - 1 are inside
        enters, leaves = -np.inf, np.inf     # if the trajectory starts or ends inside
        if first > 0:
            enters = np.interp(0, depth[first - 1:first + 1], time[first - 1:first + 1])
        if end < len(time):
            leaves = np.interp(0, depth[[end, end - 1]], time[[end, end - 1]])
        inside = time[first:end]
        to_edge = np.minimum(inside - enters, leaves - inside)
        loss[first:end] = blocker.loss_db * np.clip(to_edge / (blocker.ramp_ms / 1000), 0, 1)
    return loss

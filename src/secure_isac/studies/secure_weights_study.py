#!/usr/bin/env python3
# Author: Rajib Dash
"""What free antenna weights could gain over the 64 fixed beams, for secrecy and sensing.

One user drives past the base station in line of sight. An eavesdropper stands behind the lane
and is also the target of sensing. All positions are known, and there is one path and no fading.
The values are therefore upper references, and not a result of any policy or for H4.
"""
import argparse
import math
from dataclasses import replace
from pathlib import Path

import numpy as np

from .. import config
from ..radio import codebook, echo, link, secure_weights, target_bound

SEPARATIONS_M = (0, 2, 5, 10, 20)  # along the road, between user and eavesdropper
RHO = (0.1, 0.5, 0.9)


def _path(radio, scenario, x, y):
    """Distance, and steering vector of a receiver at the height of the user."""
    vector = np.array([x, y, scenario.user_height_m - radio.array.height_m])
    distance = float(np.linalg.norm(vector))
    u_h, u_v = codebook.panel_coordinates(radio.array, vector / distance)
    return distance, codebook.steering(radio.array, u_h, u_v)


def make_links(e: config.Experiment, user_x, separation_m):
    """Channels and echo of one position, and the lowest position error with full illumination."""
    radio, scenario, sensing = e.radio, e.scenario, e.sensing
    lane = scenario.distance_m
    other = lane + scenario.eavesdropper.behind_lane_m

    def channel(x, y):
        distance, steering = _path(radio, scenario, x, y)
        loss = link.path_loss_db(scenario.channel, "LOS", distance, radio.carrier.frequency_ghz)
        snr = 10 ** ((scenario.channel.aligned_constant_db - loss) / 10)
        return distance, steering, np.sqrt(snr / len(steering)) * steering

    _, _, user = channel(user_x, lane)
    distance, steering, eavesdropper = channel(user_x + separation_m, other)
    power = echo.echo_power_dbm(radio, sensing, distance)
    limit_db = sensing.echo.clutter_suppression_db - sensing.echo.clutter_above_target_db
    links = secure_weights.Links(
        user[None, None], eavesdropper[None, None], steering[None] / math.sqrt(len(steering)),
        np.array([10 ** (echo.sinr_without_clutter_db(radio, sensing, power) / 10)]),
        10 ** (limit_db / 10), radio.carrier.max_spectral_efficiency)
    azimuth = math.atan2(user_x + separation_m, other)
    std = target_bound.measurement_std(radio, sensing, echo.sinr_db(radio, sensing, power),
                                       azimuth)
    return links, math.hypot(std[0], distance * std[1])


def compare(e: config.Experiment, settings: config.Weights, user_x, separation_m, rho):
    """Secrecy rate and position error of a fixed beam, free weights, and a sensing stream."""
    links, lowest_m = make_links(e, user_x, separation_m)
    array = e.radio.array
    beams = np.stack([codebook.beam_weights(array, b)
                      for b in range(array.columns * array.rows)], axis=1)
    chosen = {
        "fixed beam": secure_weights.best_beam(links, rho, settings, beams),
        "free weights": secure_weights.optimize(links, rho, settings, beams=beams),
        "with sensing stream": secure_weights.optimize(links, rho, settings, 1, beams)}
    return {name: (secure_weights.worst_secrecy_rate(links, w),
                   lowest_m * secure_weights.sensing_error(links, w))
            for name, w in chosen.items()}


def table(e: config.Experiment, settings: config.Weights, user_x):
    """Markdown table over all separations and weights."""
    lines = ["| Separation | rho | Fixed beam | Free weights | With sensing stream |",
             "| ---: | ---: | ---: | ---: | ---: |"]
    for separation in SEPARATIONS_M:
        for rho in RHO:
            found = compare(e, settings, user_x, separation, rho).values()
            cells = " | ".join(f"{rate:.2f} / {error:.2f} m" for rate, error in found)
            lines.append(f"| {separation} m | {rho} | {cells} |")
    return "\n".join(lines)


def main(arguments=None):
    """Print the table."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experiment", type=Path, default="configs/experiment/h4_secrecy.yaml")
    parser.add_argument("--weights", type=Path, default="configs/weights/main.yaml")
    parser.add_argument("--user-x", type=float, default=20.0, help="position on the road in m")
    args = parser.parse_args(arguments)
    e = config.load_experiment(args.experiment)
    # Echoes are not detected without line of sight (docs/specs/sensing.md)
    e = replace(e, scenario=replace(e.scenario, propagation="LOS"))
    print("Worst secrecy rate in bit/s/Hz / lowest position error of the eavesdropper\n")
    print(table(e, config.load_weights(args.weights), args.user_x))


if __name__ == "__main__":
    main()

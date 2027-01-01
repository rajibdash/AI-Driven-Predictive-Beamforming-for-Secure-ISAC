#!/usr/bin/env python3
# Author: Rajib Dash
"""Simple channels whose best beam is known at each time."""
import numpy as np

from secure_isac.simulation.closed_loop import with_period
from tests.helpers.examples import trajectory


def jump(new_beam, at_step, steps=200):
    """Beam 24 is best, and from one step on another beam. The wide beams fit to them."""
    sinr, wide = np.full((steps, 64), -20.0), np.full((steps, 8), -25.0)
    sinr[:at_step, 24], wide[:at_step, 4] = 10, 1
    sinr[at_step:, new_beam], wide[at_step:, new_beam % 16 // 2] = 10, 1
    return trajectory(sinr, wide_sinr_db=wide)


def without_error(radio, period, **values):
    return with_period(radio, period, error_db=0.0, **values)

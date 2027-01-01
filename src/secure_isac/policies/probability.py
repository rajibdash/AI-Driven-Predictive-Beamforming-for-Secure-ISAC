#!/usr/bin/env python3
# Author: Rajib Dash
"""Probability that the chosen beam is the best one (docs/specs/policy.md, steps 3 to 5)."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Logistic:
    """Calibration of a share of samples. The factors are fitted once per model."""

    slope: float = 1.0
    offset: float = 0.0

    def __post_init__(self):
        # A negative slope would turn the order of the probabilities around
        if not (np.isfinite(self.slope) and np.isfinite(self.offset) and self.slope >= 0):
            raise ValueError("slope and offset must be finite, and slope must not be negative")

    def __call__(self, share, samples: int):
        """Calibrated probability. The share is kept half a sample away from 0 and 1."""
        x = self.slope * log_odds(share, samples) + self.offset
        return 1 / (1 + np.exp(-x))


@dataclass(frozen=True)
class Calibration:
    """Calibration of both probabilities of one model."""

    top1: Logistic = Logistic()
    top4: Logistic = Logistic()


def log_odds(share, samples: int):
    """ln(p / (1 - p)) of a share of samples, limited to 1/512 and 511/512 for 256 samples."""
    p = np.clip(share, 1 / (2 * samples), 1 - 1 / (2 * samples))
    return np.log(p / (1 - p))


def shares(mean, std, normals, shortlist):
    """Share of samples in which the first beam, or any beam, of the shortlist is the best.

    normals has the shape samples x beams, and mean and std hold the same beams. shortlist
    holds positions in them, highest mean first.
    """
    best = np.argmax(mean + std * normals, axis=1)
    return float((best == shortlist[0]).mean()), float(np.isin(best, shortlist).mean())

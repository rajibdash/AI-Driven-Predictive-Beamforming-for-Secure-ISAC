#!/usr/bin/env python3
# Author: Rajib Dash
"""Intervals from resampled trajectories, and the verdict on a requirement.

docs/ml-requirements.md, How a requirement is tested. The input is one value per trajectory,
because samples within one trajectory are not independent.
"""
import numpy as np

from .. import config

BATCH = 500  # resamples calculated at once, which limits the memory


def mean_interval(values, settings: config.Statistics, rng):
    """Bootstrap interval of the mean. values has one entry per trajectory."""
    values = np.asarray(values, dtype=float)
    if len(values) < 2:
        raise ValueError("an interval needs at least two trajectories")
    means = []
    for first in range(0, settings.resamples, BATCH):
        number = min(BATCH, settings.resamples - first)
        means.append(values[rng.integers(len(values), size=(number, len(values)))].mean(axis=1))
    tail = (1 - settings.confidence) / 2
    low, high = np.quantile(np.concatenate(means), [tail, 1 - tail])
    return float(low), float(high)


def paired_interval(new, reference, settings: config.Statistics, rng, share=1.0):
    """Interval of the mean of new - share x reference, over the same trajectories.

    Both inputs are dictionaries from trajectory ID to value. "At least 50% lower" means that
    this interval is below zero for a share of 0.5.
    """
    if new.keys() != reference.keys():
        raise ValueError("both policies must be evaluated on the same trajectories")
    return mean_interval([new[i] - share * reference[i] for i in new], settings, rng)


def verdict(interval, *, at_most=None, at_least=None):
    """Met, not met, or undecided, for a limit in one direction."""
    low, high = interval
    if at_least is not None:  # the same question for the negative values
        low, high, at_most = -high, -low, -at_least
    if high <= at_most:
        return "met"
    return "not met" if low > at_most else "undecided"

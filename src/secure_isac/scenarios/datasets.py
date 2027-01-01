#!/usr/bin/env python3
# Author: Rajib Dash
"""Trajectories of each data set (docs/specs/scenario.md, Trajectories).

A trajectory belongs to exactly one set, because the sets use different seeds. The settings
refuse sets that overlap.
"""
from dataclasses import replace

from .. import config


def conditions(settings: config.DataSets, base: config.Scenario, kind):
    """Scenarios of a kind of condition. base is the primary condition."""
    if kind == "primary":
        return [base]
    if kind == "blockage":
        return [replace(base, propagation="LOS", blockage=True)]
    return [replace(base, distance_m=d, speed_kmh=v, propagation=p, blockage=b)
            for d, v, p, b in settings.combinations()]


def members(settings: config.DataSets, base: config.Scenario, name, *, approved_by_owner=False):
    """Seed and scenario of every trajectory in a set, one condition after the other.

    The test sets may be used once for each frozen model, and only with the approval of the
    owner (AGENTS.md, rule 1).
    """
    if name not in settings.sets:
        raise ValueError(f"unknown data set {name}")
    if name.startswith("test") and not approved_by_owner:
        raise PermissionError(f"{name} needs the approval of the owner")
    chosen = settings.sets[name]
    scenarios = conditions(settings, base, chosen.conditions)
    return [(chosen.first_seed + i * chosen.per_condition + k, scenario)
            for i, scenario in enumerate(scenarios) for k in range(chosen.per_condition)]

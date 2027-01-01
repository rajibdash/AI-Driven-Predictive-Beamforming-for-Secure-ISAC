# Author: Rajib Dash
"""Runner: connects the parts to a closed loop over one trajectory (docs/software-architecture.md).

Only this module sees both the policies and the truth. It passes reports to the policy, and the
decisions of the policy to the evaluator, but never anything of the truth to the policy.
"""
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from . import config, seeds
from .evaluation import evaluate, metrics
from .observations import BeamMeasurement
from .policies import BeamState, decide
from .radio import link
from .records import check_evaluation
from .scenarios import Trajectory, make_trajectory


@dataclass(frozen=True)
class Run:
    """All decisions of one policy on one trajectory, and their evaluations."""

    decisions: tuple
    evaluations: tuple


@dataclass(frozen=True)
class Result:
    """Mean values of one policy on one trajectory, over the evaluated path."""

    trajectory_id: int
    policy: str
    period_ms: int
    regret: float
    regret_blocked: float | None   # None without a blockage
    interrupted_ms: float
    measurement_share: float       # of the downlink symbols
    switch_share: float            # of the downlink slots, lost by the pause at a switch
    switches_per_second: float
    unusable_share: float          # K9
    switch_classes: tuple[str, ...]

    @property
    def net_rate(self):
        """Net rate that decides H1b (decision D36)."""
        return metrics.net_rate(self.regret, self.measurement_share)


def with_period(radio: config.Radio, period_ms: int, **values):
    """The same radio with another measurement period, and other measurement settings."""
    # A changed copy is not checked again by the reader of the configuration
    if period_ms not in config.MEASUREMENT_PERIODS_MS:
        raise ValueError(f"the measurement period must be one of {config.MEASUREMENT_PERIODS_MS}")
    changed: dict[str, Any] = {"period_ms": period_ms, **values}
    return replace(radio, measurement=replace(radio.measurement, **changed))


def random_start(radio: config.Radio, trajectory_id: int):
    """Slot of the first search: a random multiple of 20 ms within one period.

    With a fixed start, all users meet the beams at nearly the same phase of the measurement
    grid, and the regret depends on that phase (decision D37). The start is the
    same share of every period, and equal for all policies.
    """
    interval, period = _slots(radio)
    share = seeds.generator(trajectory_id, "simulation/start").random()
    return int(share * (period // interval)) * interval


def _slots(radio):
    """Length of a decision interval and of a measurement period in slots."""
    return (round(t / radio.carrier.slot_ms) for t in
            (radio.decision_interval_ms, radio.measurement.period_ms))


def run_policy(radio: config.Radio, policy: config.Policy, trajectory: Trajectory,
               first_search: int = 0):
    """Closed loop of P0 or P0-SSB over one trajectory, from its lead-in to its end.

    A search takes place every T_m from the slot first_search on, and a decision every 20 ms.
    The interval of a decision starts when a new beam can be in use. Only intervals that lie
    completely in the evaluated path are evaluated.
    """
    interval, period = _slots(radio)
    measurement = BeamMeasurement(
        radio, trajectory, seeds.generator(trajectory.trajectory_id, "observations/beams"))
    step = int(trajectory.slot[1] - trajectory.slot[0])
    begin, end = int(trajectory.slot[trajectory.first_step]), int(trajectory.slot[-1]) + step
    delay = radio.switching.conventional.use_slot

    # The connection starts on the strongest beam of a first search.
    state = BeamState(beam=int(measurement.search(first_search).narrow.beams[0]))
    decisions, evaluations = [], []
    for slot in range(first_search, end - delay - interval + 1, interval):
        # Results of the measurements in this slot. Between two searches there is none.
        search = measurement.search(slot) if (slot - first_search) % period == 0 else None
        ssb = measurement.ssb(slot) if policy.name == "P0-SSB" and search is None else None

        before = state.at(slot)
        decision, state = decide(radio, policy, trajectory.trajectory_id, slot, before, search,
                                 ssb=ssb)
        start = slot + delay
        if start < begin:
            continue  # lead-in
        ordered = before.pending if before.pending != -1 else None
        evaluation = evaluate(
            radio, policy, trajectory, decision, start_slot=start, beam_before=before.beam,
            beam_ordered=ordered,
            beam_usable=ordered is None and decision.apply_slot == start)
        check_evaluation(decision, evaluation)
        decisions.append(decision)
        evaluations.append(evaluation)
    if not decisions:
        raise ValueError("the trajectory is shorter than one decision interval")
    return Run(tuple(decisions), tuple(evaluations))


def summarize(radio: config.Radio, run: Run):
    """Mean values of a run."""
    e = run.evaluations
    time_ms = len(e) * radio.decision_interval_ms
    blocked = np.array([x.blocked_share for x in e])
    # A switch is counted when it is ordered. An order that is only kept is not counted again.
    switches = sum(d.reason == "DIRECT" for d in run.decisions)
    share = link.downlink_share(radio.carrier, search_symbols(radio), radio.measurement.period_ms)
    return Result(
        trajectory_id=e[0].trajectory_id, policy=e[0].policy,
        period_ms=radio.measurement.period_ms, regret=float(np.mean([x.regret for x in e])),
        regret_blocked=(float(np.average([x.regret_blocked for x in e], weights=blocked))
                        if blocked.any() else None),
        interrupted_ms=sum(x.interrupted_ms for x in e), measurement_share=share,
        switch_share=metrics.switch_share(radio, switches, time_ms),
        switches_per_second=1000 * switches / time_ms, unusable_share=metrics.unusable_share(e),
        switch_classes=tuple(x.switch_class for x in e))


def search_symbols(radio: config.Radio):
    """Symbols of one search: 64, or one per wide beam and per narrow beam under it."""
    beams = radio.array.columns * radio.array.rows
    if radio.measurement.search == "exhaustive":
        return beams
    return radio.array.wide_beams + beams // radio.array.wide_beams


def _one_trajectory(job):
    """All policies and periods on one trajectory. They share the channel and the errors."""
    radio, scenario, policies, periods, seed = job
    trajectory = make_trajectory(radio, scenario, seed)
    results = []
    for period in periods:
        setting = with_period(radio, period)
        first = random_start(setting, seed)
        results += [summarize(setting, run_policy(setting, p, trajectory, first))
                    for p in policies]
    return results


def compare_policies(radio: config.Radio, scenario: config.Scenario, policies, periods_ms,
                     trajectory_seeds, workers=None):
    """Results of all policies and periods on the same trajectories.

    workers is the number of processes, by default one less than the computer has. It does not
    change the results, because each trajectory has its own random generators.
    """
    jobs = [(radio, scenario, tuple(policies), tuple(periods_ms), s)
            for s in trajectory_seeds]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        return [r for job in jobs for r in _one_trajectory(job)]
    with ProcessPoolExecutor(workers) as pool:
        groups = pool.map(_one_trajectory, jobs, chunksize=4)
        return [r for group in groups for r in group]

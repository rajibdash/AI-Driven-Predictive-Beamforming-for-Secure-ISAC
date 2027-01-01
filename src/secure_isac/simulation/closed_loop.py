#!/usr/bin/env python3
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

from .. import config, seeds
from ..evaluation import evaluate, metrics
from ..observations import BeamMeasurement, BeamReport, Search, observe
from ..policies import (
    Calibration,
    ExtraMeasurement,
    ModelCheck,
    PredictedState,
    decide,
    decide_predicted,
    normalized_errors,
)
from ..predictors import create
from ..predictors.base import Predictor
from ..radio import link
from ..records import check_evaluation
from ..scenarios import Trajectory, make_trajectory
from ..timing import slots
from .message_loop import MessageLoop


@dataclass(frozen=True)
class Run:
    """All decisions of one policy on one trajectory, and their evaluations."""

    decisions: tuple
    evaluations: tuple
    switches: int            # ordered beam changes
    model_check: ModelCheck  # state at the end. Used by P1 and P2 only


@dataclass(frozen=True)
class Forecaster:
    """Settings of the predictor of P1. Each process builds the predictor from them."""

    settings: config.Predictor
    weights: Any = None  # path, for the GRU only
    calibration: Calibration = Calibration()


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


class _Conventional:
    """P0 and P0-SSB, as the closed loop sees them."""

    def __init__(self, radio, policy, measurement):
        self.radio, self.policy, self.measurement = radio, policy, measurement
        self.delay = radio.switching.conventional.use_slot
        self.model_check = ModelCheck()

    def decide(self, trajectory_id, slot, state, search):
        """Decision for the next interval, and the new state."""
        ssb = (self.measurement.ssb(slot) if self.policy.name == "P0-SSB" and search is None
               else None)
        return decide(self.radio, self.policy, trajectory_id, slot, state, search, ssb=ssb)


class _Predicted:
    """P1, with its history of reports and its predictor."""

    def __init__(self, radio, policy, measurement, predictor: Predictor, calibration, model_check,
                 rng, messages=None):
        self.radio, self.policy, self.measurement = radio, policy, measurement
        self.predictor, self.calibration, self.model_check = predictor, calibration, model_check
        self.rng, self.messages = rng, messages
        # Without the model, the decision needs no inference, and the interval starts as for P0
        uses_model = policy.ai_enabled and not (policy.model_check.active and model_check.failed)
        self.delay = (radio.switching.predicted if uses_model
                      else radio.switching.conventional).use_slot
        self.steps = predictor.settings.history_ms // radio.measurement.period_ms
        self.searches: list[Search] = []

    def decide(self, trajectory_id, slot, state, search):
        """Decision for the next interval, and the new state."""
        if search is not None:
            self.searches = [*self.searches, search][-self.steps:]
            if state.forecasts:
                # The forecast for the interval before this measurement is the nearest one
                errors = normalized_errors(search.narrow, state.forecasts[0],
                                           self.radio.measurement.error_db)
                self.model_check = self.model_check.update(self.policy.model_check, errors)
        normals = self.rng.normal(size=(self.policy.probability_samples, 64))
        failed = self.policy.model_check.active and self.model_check.failed
        if len(self.searches) < self.steps:
            # Lead-in: the history is not complete, so P0 chooses the beam. Never evaluated
            return decide(self.radio, replace(self.policy, name="P0", setting="main"),
                          trajectory_id, slot, state, search)
        forecasts = ()
        if self.policy.ai_enabled and not failed:
            forecasts = self._forecast(
                observe(self.radio, trajectory_id, slot, self.searches, state.beam))
        return decide_predicted(
            self.radio, self.policy, self.predictor.settings, trajectory_id, slot, state, search,
            forecasts, ready_slot=slot + self._ready(forecasts), normals=normals,
            calibration=self.calibration, model_failed=failed, extra=self._extra(slot))

    def _ready(self, forecasts):
        """Slots until the forecasts can be used: report, alignment, inference, and policy.

        The inference time is the one that the forecast states, and not the planned one.
        """
        inference_us = (forecasts[0] if forecasts else self.predictor.settings).inference_us
        ready = slots.forecast_ms(self.radio, inference_us) / self.radio.carrier.slot_ms
        return slots.report_slot(self.radio, 0) + 1 + int(np.ceil(ready - 1e-9))

    def _forecast(self, observation):
        """Forecasts of the predictor. Without a message, there is none, and the policy is late."""
        if self.messages is None:
            return self.predictor.forecast(observation)
        received = self.messages.observation(observation)
        if received is None:
            return ()
        return self.messages.forecasts(self.predictor.forecast(received))

    def _extra(self, slot):
        if self.policy.setting == "main":
            return None
        # The DCI of this decision orders the measurement for the next start of a TDD period
        length = len(self.radio.carrier.tdd_pattern)
        after = -(-self.radio.switching.predicted.dci_slot // length) * length
        return ExtraMeasurement(
            probe=lambda beams: self.measurement.probe(slot, slot + after, beams),
            search=lambda: self.measurement.extra_search(slot, slot + after), slots=after)


def run_policy(radio: config.Radio, policy: config.Policy, trajectory: Trajectory,
               first_search: int = 0, *, predictor: Predictor | None = None,
               calibration: Calibration | None = None, model_check: ModelCheck | None = None,
               lost: frozenset[int] = frozenset(), messages: MessageLoop | None = None):
    """Closed loop of a policy over one trajectory, from its lead-in to its end.

    P1 needs a predictor. model_check is the state after earlier trajectories of the model.
    lost holds the slots of searches whose report does not arrive. With messages, every value
    between two parts travels as a message, which can be lost as well (message_loop.py).

    A search takes place every T_m from the slot first_search on, and a decision every 20 ms.
    The interval of a decision starts when a new beam can be in use. Only intervals that lie
    completely in the evaluated path are evaluated.
    """
    interval, period = _slots(radio)
    measurement = BeamMeasurement(
        radio, trajectory, seeds.generator(trajectory.trajectory_id, "observations/beams"),
        messages and messages.report)
    if messages is not None:
        policy = messages.policy(policy)
    step = int(trajectory.slot[1] - trajectory.slot[0])
    begin, end = int(trajectory.slot[trajectory.first_step]), int(trajectory.slot[-1]) + step
    part: _Conventional | _Predicted
    if policy.name in slots.CONVENTIONAL:
        part = _Conventional(radio, policy, measurement)
    elif predictor is None:
        raise ValueError(f"{policy.name} needs a predictor")
    else:
        part = _Predicted(radio, policy, measurement, predictor, calibration or Calibration(),
                          model_check or ModelCheck(),
                          seeds.generator(trajectory.trajectory_id, "policies/probability"),
                          messages)
    delay = part.delay

    # The connection starts on the strongest beam of a first search.
    state = PredictedState(beam=int(measurement.search(first_search).narrow.beams[0]))
    if messages is not None:
        messages.start(state.beam, first_search)
    decisions, evaluations, switches = [], [], 0
    for slot in range(first_search, end - delay - interval + 1, interval):
        # Results of the measurements in this slot. Between two searches there is none.
        searching = (slot - first_search) % period == 0
        if messages is not None:
            messages.begin(slot, state.at(slot).beam, searching)
        search = measurement.search(slot) if searching else None
        if search is not None and slot in lost:
            search = replace(search, narrow=BeamReport.lost(slot),
                             wide=search.wide and BeamReport.lost(slot))

        before = state.at(slot)
        decision, state = part.decide(trajectory.trajectory_id, slot, before, search)
        if messages is not None:
            decision, state = messages.execute(slot, before, decision, state)
        start = slot + delay
        if start < begin:
            continue  # lead-in
        ordered = before.pending if before.pending != -1 else None
        evaluation = evaluate(
            radio, policy, trajectory, decision, start_slot=start, beam_before=before.beam,
            beam_ordered=ordered,
            beam_usable=ordered is None and decision.apply_slot <= start)
        check_evaluation(decision, evaluation)
        switches += ordered is None and decision.beam_id != before.beam
        decisions.append(decision)
        evaluations.append(evaluation)
    if not decisions:
        raise ValueError("the trajectory is shorter than one decision interval")
    return Run(tuple(decisions), tuple(evaluations), switches, part.model_check)


def summarize(radio: config.Radio, run: Run):
    """Mean values of a run."""
    e = run.evaluations
    time_ms = len(e) * radio.decision_interval_ms
    blocked = np.array([x.blocked_share for x in e])
    share = link.downlink_share(radio.carrier, search_symbols(radio), radio.measurement.period_ms)
    if e[0].setting == "extended":
        # Probing and extra searches are not regular, so the symbols are counted
        share = link.downlink_share(radio.carrier, sum(d.symbols_used for d in run.decisions),
                                    time_ms)
    return Result(
        trajectory_id=e[0].trajectory_id, policy=e[0].policy,
        period_ms=radio.measurement.period_ms, regret=float(np.mean([x.regret for x in e])),
        regret_blocked=(float(np.average([x.regret_blocked for x in e], weights=blocked))
                        if blocked.any() else None),
        interrupted_ms=sum(x.interrupted_ms for x in e), measurement_share=share,
        switch_share=metrics.switch_share(radio, run.switches, time_ms),
        switches_per_second=1000 * run.switches / time_ms, unusable_share=metrics.unusable_share(e),
        switch_classes=tuple(x.switch_class for x in e))


def search_symbols(radio: config.Radio):
    """Symbols of one regular search: 64, or the narrow beams under one SSB (D53)."""
    beams = radio.array.columns * radio.array.rows
    if radio.measurement.search == "exhaustive":
        return beams
    return beams // radio.array.wide_beams


def _one_trajectory(job):
    """All policies and periods on one trajectory. They share the channel and the errors."""
    radio, scenario, policies, periods, seed, forecaster = job
    trajectory = make_trajectory(radio, scenario, seed)
    results = []
    for period in periods:
        setting = with_period(radio, period)
        first = random_start(setting, seed)
        more: dict[str, Any] = {}
        if forecaster is not None:
            more = {"predictor": create(forecaster.settings, setting, forecaster.weights),
                    "calibration": forecaster.calibration}
        results += [summarize(setting, run_policy(
            setting, p, trajectory, first, **({} if p.name in slots.CONVENTIONAL else more)))
            for p in policies]
    return results


def compare_policies(radio: config.Radio, scenario: config.Scenario, policies, periods_ms,
                     trajectory_seeds, workers=None, forecaster: Forecaster | None = None):
    """Results of all policies and periods on the same trajectories.

    workers is the number of processes, by default one less than the computer has. It does not
    change the results, because each trajectory has its own random generators. forecaster is
    needed by P1.
    """
    jobs = [(radio, scenario, tuple(policies), tuple(periods_ms), s, forecaster)
            for s in trajectory_seeds]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        return [r for job in jobs for r in _one_trajectory(job)]
    with ProcessPoolExecutor(workers) as pool:
        groups = pool.map(_one_trajectory, jobs, chunksize=4)
        return [r for group in groups for r in group]

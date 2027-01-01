#!/usr/bin/env python3
# Author: Rajib Dash
"""Corner cases of the model: late, invalid, uncertain, wrong, switched off, or without reports."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.simulation.closed_loop import run_policy, summarize, with_period


class Faulty:
    """A predictor whose forecasts are changed from one time on."""

    def __init__(self, predictor, first_slot, change):
        self.predictor, self.first_slot, self.change = predictor, first_slot, change
        self.settings = predictor.settings

    def forecast(self, observation):
        """Forecasts for two intervals, changed if they are late enough."""
        found = self.predictor.forecast(observation)
        return self.change(found) if observation.t_slot >= self.first_slot else found


def late(found):
    """Inference takes 30 ms. T2 is less than 3 ms after the report."""
    return tuple(replace(f, inference_us=30_000) for f in found)


def half_late(found):
    """3 ms: too late for the next interval, and in time as the reserve of the one after it."""
    return tuple(replace(f, inference_us=3_000) for f in found)


def without_a_number(found):
    return tuple(replace(f, mean_dbm=np.where(np.arange(64) == 9, np.nan, f.mean_dbm))
                 for f in found)


def too_sure(found):
    """The specification allows a deviation from 0.5 to 15 dB."""
    return tuple(replace(f, std_db=np.full(64, 0.4)) for f in found)


@pytest.mark.parametrize("change, reason", [
    (late, "LATE"), (without_a_number, "INVALID"), (too_sure, "INVALID")])
def test_every_forecast_is_useless(h1, p1, road, tracker, change, reason):
    """CC9 and CC17: each interval still has a decision, and the beam is a reported one."""
    radio = with_period(h1.radio, 40)
    good = run_policy(radio, p1, road, predictor=tracker(radio))
    first = good.decisions[40].decided_slot
    run = run_policy(radio, p1, road, predictor=Faulty(tracker(radio), first, change))
    assert [d.decided_slot for d in run.decisions] == [d.decided_slot for d in good.decisions]
    assert [d.beam_id for d in run.decisions[:40]] == [d.beam_id for d in good.decisions[:40]]
    assert {d.reason for d in run.decisions[40:]} == {reason}
    # The forecast of the decision before also covers the first of these intervals
    assert [d.top1_prob > 0 for d in run.decisions[40:]] == [True] + [False] * (len(
        run.decisions) - 41)
    assert all(d.beam_id in d.active_beams for d in run.decisions)


def test_late_forecast_is_the_reserve_of_the_next_interval(h1, p1, road, tracker):
    """CC9: every decision is late, and still has the forecast made 20 ms earlier."""
    radio = with_period(h1.radio, 40)
    run = run_policy(radio, p1, road, predictor=Faulty(tracker(radio), 0, half_late))
    assert {d.reason for d in run.decisions} == {"LATE"}
    assert all(d.top1_prob > 0 for d in run.decisions)


@pytest.mark.parametrize("period", [20, 160])
def test_switched_off_model_equals_p0(h1, p1, road, tracker, period):
    """CC19: the same beams at the same time, and therefore the same results as P0."""
    radio = with_period(h1.radio, period)
    off = run_policy(radio, replace(p1, ai_enabled=False), road, predictor=tracker(radio))
    p0 = run_policy(radio, h1.policies[0], road)
    assert {d.reason for d in off.decisions} == {"AI_OFF"}
    assert ([(d.beam_id, d.apply_slot) for d in off.decisions]
            == [(d.beam_id, d.apply_slot) for d in p0.decisions])
    assert [x.regret for x in off.evaluations] == [x.regret for x in p0.evaluations]
    assert off.switches == p0.switches > 0


def test_lost_reports(h1, p1, road, tracker):
    """CC11: the forecast goes on with a mask, and with a larger deviation."""
    radio = with_period(h1.radio, 160)

    def observed():
        """Tracker that also stores the mean deviation of each forecast, by its time."""
        predictor, stored = tracker(radio), {}
        original = predictor.forecast

        def forecast(observation):
            result = original(observation)
            stored[observation.t_slot] = float(result[0].std_db.mean())
            return result
        predictor.forecast = forecast
        return predictor, stored
    (first, std_full), (second, std_lost) = observed(), observed()
    full = run_policy(radio, p1, road, predictor=first)
    begin = full.decisions[20].decided_slot
    lost = next(s for s in range(0, 10**6, 1280) if s >= begin)
    run = run_policy(radio, p1, road, predictor=second, lost=frozenset([lost]))
    assert len(run.decisions) == len(full.decisions)
    assert {d.reason for d in run.decisions} <= {"KEEP", "DIRECT"}
    pairs = [(a, b) for a, b in zip(full.decisions, run.decisions, strict=True)]
    assert all(a.beam_id == b.beam_id for a, b in pairs if a.decided_slot < lost)
    own = [(a.symbols_used, b.symbols_used) for a, b in pairs if a.decided_slot == lost]
    assert own == [(8, 8)]                                 # the measurement took place
    for slot, value in std_full.items():
        if lost <= slot < lost + 1280:
            assert std_lost[slot] > value
        elif slot < lost:
            assert std_lost[slot] == value


def test_no_report_at_all(h1, p1, road, tracker):
    """Without a report in 1.28 s, the forecast is refused and the beam is kept."""
    radio = with_period(h1.radio, 160)
    begin = int(road.slot[road.first_step])
    lost = frozenset(range(1280 * (begin // 1280 + 2), 10**6, 1280))
    run = run_policy(radio, p1, road, predictor=tracker(radio), lost=lost)
    late = [d for d in run.decisions if d.decided_slot >= min(lost) + 10_240]
    assert late and {d.reason for d in late} == {"INVALID"}
    assert len({d.beam_id for d in late}) == 1


def test_model_check_returns_to_p0(h1, p1, road, tracker):
    """CC18: a model that states a wrong deviation is switched off, also for the next user."""
    radio = with_period(h1.radio, 20)
    check = replace(p1.model_check, active=True, window=10)
    sure = tracker(radio)
    sure.limited = lambda variance: np.full_like(variance, 0.5)
    run = run_policy(radio, replace(p1, model_check=check), road, predictor=sure)
    reasons = [d.reason for d in run.decisions]
    assert run.model_check.failed and reasons[-1] == "MODEL_CHECK"
    first = reasons.index("MODEL_CHECK")
    assert set(reasons[first:]) == {"MODEL_CHECK"}
    following = run_policy(radio, replace(p1, model_check=check), road, predictor=tracker(radio),
                           model_check=run.model_check)
    assert {d.reason for d in following.decisions} == {"MODEL_CHECK"}
    # In the tests of H1 to H4 it is only logged
    logged = run_policy(radio, replace(p1, model_check=replace(check, active=False)), road,
                        predictor=sure)
    assert logged.model_check.failed
    assert "MODEL_CHECK" not in {d.reason for d in logged.decisions}


def test_extended_setting(h1, p1, road, tracker):
    """CC12: extra measurements take place, and all of their symbols are charged."""
    radio = with_period(h1.radio, 160)
    run = run_policy(radio, replace(p1, setting="extended"), road, predictor=tracker(radio))
    extra = {"PROBE": 4, "SEARCH": 16}
    found = {d.reason for d in run.decisions}
    assert found <= {"KEEP", "DIRECT", *extra} and found & set(extra)
    for d in run.decisions:
        regular = 8 if d.decided_slot % 1280 == 0 else 0
        assert d.symbols_used == regular + extra.get(d.reason, 0)
        assert d.apply_slot - d.decided_slot == (47 if d.reason in extra else 32)
    result = summarize(radio, run)
    time_ms = 20 * len(run.decisions)
    assert result.measurement_share == pytest.approx(
        sum(d.symbols_used for d in run.decisions) / (radio.carrier.downlink_symbols_per_ms
                                                      * time_ms))

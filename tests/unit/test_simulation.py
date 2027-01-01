# Author: Rajib Dash
"""Closed loop of channel, measurement, policy, and evaluation."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac import simulation
from secure_isac.config import load_experiment, load_predictor
from secure_isac.predictors import create
from secure_isac.scenarios import make_trajectory
from secure_isac.simulation import random_start, run_policy, summarize, with_period

from ..examples import trajectory


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


@pytest.fixture(scope="module")
def road(e):
    return make_trajectory(e.radio, e.scenario, 3)


def jump(new_beam, at_step, steps=200):
    """Beam 24 is best, and from one step on another beam. The wide beams fit to them."""
    sinr, wide = np.full((steps, 64), -20.0), np.full((steps, 8), -25.0)
    sinr[:at_step, 24], wide[:at_step, 4] = 10, 1
    sinr[at_step:, new_beam], wide[at_step:, new_beam % 16 // 2] = 10, 1
    return trajectory(sinr, wide_sinr_db=wide)


def without_error(radio, period, **values):
    return with_period(radio, period, error_db=0.0, **values)


# A change at step 33 (165 ms). Searches every 80 ms find it at 240 ms, slot 1920.
@pytest.mark.parametrize("new_beam, lost_steps", [
    (26, 15 + 1),  # found at step 48, used from slot 1942, so first at step 49
    (8, 15 + 6)])  # not active: used from slot 2140, step 54
def test_time_until_a_new_beam_is_used(e, new_beam, lost_steps):
    radio = without_error(e.radio, 80)
    run = run_policy(radio, e.policies[0], jump(new_beam, 33))
    loss = sum(x.regret for x in run.evaluations) * 4  # 4 steps in each interval
    one = 1 - np.log2(1 + 10**-2) / np.log2(11)         # regret of a step on the wrong beam
    assert loss == pytest.approx(lost_steps * one, rel=1e-6)
    switches = [d for d in run.decisions if d.reason == "DIRECT"]
    assert [(d.decided_slot, d.beam_id) for d in switches] == [(1920, new_beam)]
    classes = [x.switch_class for x in run.evaluations]
    assert classes.count("TRUE_SWITCH") == 1 and "WRONG_BEAM" not in classes
    # The decisions at 160, 180, 200, and 220 ms have no new measurement
    assert classes.count("MISSED_SWITCH") == 4


@pytest.mark.parametrize("period", [0, 30, 320])
def test_only_periods_of_the_specification(e, period):
    """A changed copy of the settings must not bypass the check of the configuration."""
    with pytest.raises(ValueError, match="measurement period"):
        with_period(e.radio, period)
    assert with_period(e.radio, 40).measurement.period_ms == 40


def test_p0_ssb_finds_the_wide_beam_earlier(e):
    """The next SSB after 165 ms is at 180 ms, slot 1440."""
    run = run_policy(without_error(e.radio, 160), e.policies[1], jump(26, 33))
    assert [(d.decided_slot, d.beam_id, d.symbols_used) for d in run.decisions
            if d.reason == "DIRECT"] == [(1440, 26, 0)]


def test_measurements_are_charged_when_they_take_place(e):
    run = run_policy(without_error(e.radio, 80), e.policies[0], jump(24, 1), first_search=160)
    searched = [d.decided_slot for d in run.decisions if d.symbols_used]
    assert searched[:3] == [160, 800, 1440] and np.ptp(np.diff(searched)) == 0
    assert {d.symbols_used for d in run.decisions} == {0, 16}


@pytest.mark.parametrize("search, symbols", [("hierarchical", 16), ("exhaustive", 64)])
def test_symbols_of_a_search(e, road, search, symbols):
    radio = with_period(e.radio, 40, search=search)
    assert simulation.search_symbols(radio) == symbols
    run = run_policy(radio, e.policies[0], road)
    assert max(d.symbols_used for d in run.decisions) == symbols
    result = summarize(radio, run)
    assert result.measurement_share == pytest.approx(symbols / (83.2 * 40))  # symbols per ms


def test_no_future_data(e, road):
    """A change of the channel from one time on leaves all earlier decisions as they were."""
    cut = 500
    sinr, wide = road.sinr_db.copy(), road.wide_sinr_db.copy()
    sinr[cut:], wide[cut:] = sinr[cut:, ::-1], wide[cut:, ::-1]
    changed = replace(road, sinr_db=sinr, wide_sinr_db=wide)
    for policy in e.policies[:2]:
        radio = with_period(e.radio, 40)
        a, b = (run_policy(radio, policy, t).decisions for t in (road, changed))
        earlier = [(x.beam_id, y.beam_id) for x, y in zip(a, b, strict=True)
                   if x.decided_slot < road.slot[cut]]
        assert len(earlier) > 50 and all(x == y for x, y in earlier)
        assert any(x.beam_id != y.beam_id for x, y in zip(a, b, strict=True))


def test_only_the_evaluated_path_counts(e, road):
    run = run_policy(e.radio, e.policies[0], road)
    begin, end = road.slot[road.first_step], road.slot[-1] + 40
    first, last = run.decisions[0].decided_slot, run.decisions[-1].decided_slot
    assert begin <= first + 22 < begin + 160
    assert last + 22 + 160 <= end < last + 22 + 320
    assert np.all(np.diff([d.decided_slot for d in run.decisions]) == 160)


def test_a_too_short_trajectory_is_refused(e):
    with pytest.raises(ValueError, match="shorter"):
        run_policy(e.radio, e.policies[0], trajectory(np.zeros((4, 64))))
    # The first interval ends in slot 22 + 160 = 182, and the fifth step in slot 200
    run = run_policy(e.radio, e.policies[0], trajectory(np.zeros((5, 64))))
    assert len(run.evaluations) == 1


def test_policies_are_equal_if_every_ssb_is_a_search(e, road):
    """At 20 ms, P0-SSB has no wide beams between two searches."""
    radio = with_period(e.radio, 20)
    p0, ssb = (run_policy(radio, p, road) for p in e.policies[:2])
    assert [d.beam_id for d in p0.decisions] == [d.beam_id for d in ssb.decisions]


def test_random_start(e):
    radio = with_period(e.radio, 160)
    starts = [simulation.random_start(radio, i) for i in range(800)]
    values, counts = np.unique(starts, return_counts=True)
    assert list(values) == list(range(0, 1280, 160)) and counts.min() > 60
    assert {simulation.random_start(with_period(e.radio, 20), i) for i in range(20)} == {0}


def test_summary(e):
    """One switch in 29 intervals of 20 ms, and the pause it causes."""
    radio = without_error(e.radio, 80)
    run = run_policy(radio, e.policies[0], jump(26, 33))
    r, number = summarize(radio, run), len(run.evaluations)
    assert r.switches_per_second == pytest.approx(50 / number)
    assert r.switch_share == pytest.approx(2 / (number * 160 * 0.8))
    assert r.net_rate == pytest.approx((1 - 16 / (83.2 * 80)) * (1 - r.regret))
    assert r.regret_blocked is None and r.unusable_share == 0
    assert (r.policy, r.period_ms, r.trajectory_id) == ("P0", 80, 7)
    late = summarize(radio, run_policy(radio, e.policies[0], jump(8, 33)))
    # The decision, and the next one, which waits for the same beam
    assert late.unusable_share == pytest.approx(2 / number)


def test_switches_per_second(e, road):
    radio = with_period(e.radio, 40)
    run = run_policy(radio, e.policies[0], road)
    switches = sum(d.reason == "DIRECT" for d in run.decisions)
    assert switches > 2
    seconds = len(run.decisions) * 0.02
    assert summarize(radio, run).switches_per_second == pytest.approx(switches / seconds)


def test_runs_use_the_random_start(e, road):
    result, = simulation.compare_policies(e.radio, e.scenario, e.policies[:1], (160,), [3],
                                          workers=1)
    radio = with_period(e.radio, 160)
    start = simulation.random_start(radio, 3)
    assert start > 0 and result == summarize(radio, run_policy(radio, e.policies[0], road, start))


def test_regret_during_blockage_is_weighted_by_time(e, configs):
    h3 = load_experiment(configs / "experiment" / "h3_sensing.yaml")
    path = make_trajectory(h3.radio, h3.scenario, 1)
    run = run_policy(h3.radio, e.policies[0], path)
    share = np.array([x.blocked_share for x in run.evaluations])
    regret = np.array([x.regret_blocked for x in run.evaluations])
    r = summarize(h3.radio, run)
    assert share.sum() > 0
    assert r.regret_blocked == pytest.approx((share * regret).sum() / share.sum())
    assert r.interrupted_ms == sum(x.interrupted_ms for x in run.evaluations)


def test_number_of_processes_does_not_change_the_results(e):
    def run(workers):
        return simulation.compare_policies(e.radio, e.scenario, e.policies[:2], (80, 160),
                                           range(3), workers=workers)
    one = run(1)
    assert one == run(2)
    assert [(r.trajectory_id, r.period_ms, r.policy) for r in one[:4]] == [
        (0, 80, "P0"), (0, 80, "P0-SSB"), (0, 160, "P0"), (0, 160, "P0-SSB")]


# Closed loop of P1 ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def p1(e):
    return next(p for p in e.policies if p.name == "P1")


@pytest.fixture(scope="module")
def tracker(configs):
    """Bayesian tracker for a radio. It needs no trained weights."""
    settings = load_predictor(configs / "predictor" / "bayes.yaml")
    return lambda radio: create(settings, radio)


def test_p1_on_a_road(e, p1, road, tracker):
    """All decisions are complete, and the forecast costs no extra measurement."""
    radio = with_period(e.radio, 160)
    run = run_policy(radio, p1, road, random_start(radio, 3), predictor=tracker(radio))
    p0 = run_policy(radio, e.policies[0], road, random_start(radio, 3))
    assert {d.reason for d in run.decisions} <= {"KEEP", "DIRECT"}
    assert all(d.apply_slot == d.decided_slot + 32 for d in run.decisions)
    assert all(x.beam_usable for x in run.evaluations)
    assert abs(sum(d.symbols_used for d in run.decisions)
               - sum(d.symbols_used for d in p0.decisions)) <= 16
    assert run.switches == sum(d.reason == "DIRECT" for d in run.decisions)
    for decision in run.decisions:
        beams = decision.active_beams[decision.active_beams >= 0]
        assert decision.beam_id in beams and len(beams) <= 8


def test_p1_does_not_see_the_future(e, p1, road, tracker):
    """Another channel after some time changes no earlier decision."""
    radio = with_period(e.radio, 40)
    change = int(road.slot[road.first_step]) + 8_000
    other = replace(road, sinr_db=np.where((road.slot >= change)[:, None], road.sinr_db[:, ::-1],
                                           road.sinr_db))
    a, b = (run_policy(radio, p1, t, predictor=tracker(radio)) for t in (road, other))
    same = [(x.beam_id, x.top1_prob) == (y.beam_id, y.top1_prob)
            for x, y in zip(a.decisions, b.decisions, strict=True)]
    before = [d.decided_slot < change for d in a.decisions]
    assert all(s for s, early in zip(same, before, strict=True) if early) and not all(same)


@pytest.mark.parametrize("period", [20, 160])
def test_switched_off_model_equals_p0(e, p1, road, tracker, period):
    """CC19: the same beams at the same time, and therefore the same results as P0."""
    radio = with_period(e.radio, period)
    off = run_policy(radio, replace(p1, ai_enabled=False), road, predictor=tracker(radio))
    p0 = run_policy(radio, e.policies[0], road)
    assert {d.reason for d in off.decisions} == {"AI_OFF"}
    assert ([(d.beam_id, d.apply_slot) for d in off.decisions]
            == [(d.beam_id, d.apply_slot) for d in p0.decisions])
    assert [x.regret for x in off.evaluations] == [x.regret for x in p0.evaluations]
    assert off.switches == p0.switches > 0


def test_lost_reports(e, p1, road, tracker):
    """CC11: the forecast goes on with a mask, and with a larger deviation."""
    radio = with_period(e.radio, 160)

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
    assert own == [(16, 16)]                                 # the measurement took place
    for slot, value in std_full.items():
        if lost <= slot < lost + 1280:
            assert std_lost[slot] > value
        elif slot < lost:
            assert std_lost[slot] == value


def test_no_report_at_all(e, p1, road, tracker):
    """Without a report in 1.28 s, the forecast is refused and the beam is kept."""
    radio = with_period(e.radio, 160)
    begin = int(road.slot[road.first_step])
    lost = frozenset(range(1280 * (begin // 1280 + 2), 10**6, 1280))
    run = run_policy(radio, p1, road, predictor=tracker(radio), lost=lost)
    late = [d for d in run.decisions if d.decided_slot >= min(lost) + 10_240]
    assert late and {d.reason for d in late} == {"INVALID"}
    assert len({d.beam_id for d in late}) == 1


def test_model_check_returns_to_p0(e, p1, road, tracker):
    """CC18: a model that states a wrong deviation is switched off, also for the next user."""
    radio = with_period(e.radio, 20)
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


def test_extended_setting(e, p1, road, tracker):
    """CC12: extra measurements take place, and all of their symbols are charged."""
    radio = with_period(e.radio, 160)
    run = run_policy(radio, replace(p1, setting="extended"), road, predictor=tracker(radio))
    extra = {"PROBE": 4, "SEARCH": 16}
    found = {d.reason for d in run.decisions}
    assert found <= {"KEEP", "DIRECT", *extra} and found & set(extra)
    for d in run.decisions:
        regular = 16 if d.decided_slot % 1280 == 0 else 0
        assert d.symbols_used == regular + extra.get(d.reason, 0)
        assert d.apply_slot - d.decided_slot == (47 if d.reason in extra else 32)
    result = summarize(radio, run)
    time_ms = 20 * len(run.decisions)
    assert result.measurement_share == pytest.approx(
        sum(d.symbols_used for d in run.decisions) / (radio.carrier.downlink_symbols_per_ms
                                                      * time_ms))


def test_p1_needs_a_predictor(e, p1, road):
    with pytest.raises(ValueError, match="needs a predictor"):
        run_policy(e.radio, p1, road)


def test_a_waiting_switch_is_counted_once(e):
    """Beam 40 is not active for P0. It is ordered once, and waits for more than one decision."""
    radio = without_error(e.radio, 20)
    run = run_policy(radio, e.policies[0], jump(40, 50))
    assert run.decisions[-1].beam_id == 40 and run.switches == 1


def test_model_check_uses_the_nearest_forecast(e, p1, road, tracker):
    """Only the forecast for the next interval is compared with the following report."""
    radio, predictor = with_period(e.radio, 20), tracker(with_period(e.radio, 20))
    check = replace(p1, model_check=replace(p1.model_check, window=50))
    expected = run_policy(radio, check, road, predictor=predictor).model_check
    original = predictor.forecast

    def wrong_reserve(observation):
        first, reserve = original(observation)
        return first, replace(reserve, mean_dbm=reserve.mean_dbm - np.arange(64) % 7)
    predictor.forecast = wrong_reserve
    assert run_policy(radio, check, road, predictor=predictor).model_check == expected
    assert expected.window_std


def test_model_check_does_not_change_a_good_model(e, p1, road, tracker):
    radio = with_period(e.radio, 160)
    runs = [run_policy(radio, replace(p1, model_check=replace(p1.model_check, active=active)),
                       road, predictor=tracker(radio)) for active in (False, True)]
    assert [d.beam_id for d in runs[0].decisions] == [d.beam_id for d in runs[1].decisions]
    assert [x.regret for x in runs[0].evaluations] == [x.regret for x in runs[1].evaluations]

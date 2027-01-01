# Author: Rajib Dash
"""Comparison of decisions with the true channel (docs/specs/records.md, docs/kpis.md)."""
import math
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.evaluation import evaluate, intervals, metrics, quality
from secure_isac.records import check_evaluation

from ..examples import decision, evaluation, trajectory


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h4_secrecy.yaml")


def sinr(steps=12, **beams):
    """-20 dB on all beams, except for those given as b<ID>=value."""
    table = np.full((steps, 64), -20.0)
    for name, value in beams.items():
        table[:, int(name[1:])] = value
    return table


def run(e, table, *, blocked=None, before=24, start=None, context=None, **values):
    """Evaluate a decision of P1 made in slot 0 and used from slot 32."""
    d = decision(**{"decided_slot": 0, "apply_slot": 32, **values})
    result = evaluate(e.radio, e.policies[-1], trajectory(table, blocked), d,
                      start_slot=32 if start is None else start, beam_before=before,
                      **(context or {}))
    check_evaluation(d, result)
    return result


def rate(db):
    return math.log2(1 + 10 ** (db / 10))


def test_rates_and_regret(e):
    r = run(e, sinr(b24=3, b25=6))
    assert (r.rate, r.rate_best) == pytest.approx((rate(3), rate(6)))
    assert r.regret == pytest.approx(1 - rate(3) / rate(6))
    assert r.best_beam == 25
    np.testing.assert_allclose(r.sinr_db, [3, 3, 6, 6])


def test_values_are_means_over_the_interval(e):
    """Used from slot 32: the steps in slots 40, 80, 120, and 160, and no others."""
    table = sinr(b24=0)
    table[:, 25] = [30, 1, 2, 3, 4, 30, 30, 30, 30, 30, 30, 30]
    r = run(e, table)
    assert r.rate_best == pytest.approx(np.mean([rate(x) for x in (1, 2, 3, 4)]))
    assert r.regret == pytest.approx(np.mean([1 - rate(0) / rate(x) for x in (1, 2, 3, 4)]))
    assert r.sinr_db[2] == pytest.approx(3)  # the middle is 10 ms after slot 32


def test_old_beam_is_used_until_the_new_one(e):
    """A beam that was not active starts later. Until then, the previous beam carries data."""
    r = run(e, sinr(b24=0, b25=10), beam_id=25, apply_slot=160,
            active_beams=[24, 25, 26, 27, 28, 29, 30, 31])
    assert r.rate == pytest.approx((3 * rate(0) + rate(10)) / 4)  # slots 40 to 120, and 160


@pytest.mark.parametrize("before, chosen, best, result", [
    (3.0, None, 3.5, "TRUE_KEEP"), (3.0, None, 4.0, "MISSED_SWITCH"),
    (3.0, 4.0, 4.5, "TRUE_SWITCH"), (3.0, 4.0, 5.0, "TRUE_SWITCH"),
    (3.0, 4.0, 5.1, "WRONG_BEAM"), (3.0, 3.5, 3.9, "FALSE_SWITCH")])
def test_switch_classes(e, before, chosen, best, result):
    """The flowchart of docs/kpis.md, with cases on both sides of each 1 dB limit."""
    table = sinr(b24=before, b26=best)
    if chosen is not None:
        table[:, 25] = chosen
    found = run(e, table, beam_id=24 if chosen is None else 25,
                active_beams=[24 if chosen is None else 25] + [-1] * 7)
    assert found.switch_class == result


def test_best_allowed_beam(e):
    """P3 refuses beam 26. Its loss belongs to secrecy, and not to the decision."""
    allowed = np.ones(64, bool)
    allowed[26] = False
    r = run(e, sinr(b24=3, b25=5, b26=9), beam_id=25, allowed=allowed, policy="P3",
            active_beams=[25, 24] + [-1] * 6, shortlist=[25, 24, 23, 27], secrecy_outage=0.02)
    assert (r.best_beam, r.best_allowed_beam) == (26, 25)
    assert r.rate_best_allowed == pytest.approx(rate(5))
    np.testing.assert_allclose(r.sinr_db, [3, 5, 9, 5])
    assert r.switch_class == "TRUE_SWITCH"
    assert r.secure_claimed


def test_only_one_allowed_beam(e):
    allowed = np.arange(64) == 25
    r = run(e, sinr(b24=3, b25=5), beam_id=25, allowed=allowed, policy="P3",
            active_beams=[25, 24] + [-1] * 6, shortlist=[25, -1, -1, -1], secrecy_outage=0.02)
    assert r.best_allowed_beam == 25


def test_no_allowed_beam(e):
    r = run(e, sinr(b24=3), policy="P3", allowed=np.zeros(64, bool), shortlist=[-1] * 4,
            reason="NOT_SECURE", secrecy_outage=1)
    assert (r.best_allowed_beam, r.rate_best_allowed, r.sinr_db[3]) == (-1, 0, 0)
    assert r.switch_class == "NO_ALLOWED"
    assert not r.secure_claimed


def test_blockage(e):
    table = sinr(b24=0, b25=3)
    table[2:4, 24] = -10                       # below -6.7 dB in two blocked steps
    blocked = [False, False, True, True, False, False, False, True, True, True, False, False]
    r = run(e, table, blocked=blocked)
    assert r.blocked_share == 0.5
    assert r.regret_blocked == pytest.approx(1 - rate(-10) / rate(3))
    assert r.interrupted_ms == 10
    assert r.blockage_start_slot == 80         # the first full blockage after the decision
    later = run(e, table, blocked=blocked, start=192, decided_slot=160, apply_slot=192)
    assert later.blockage_start_slot == 280
    assert (later.blocked_share, later.interrupted_ms) == (0.5, 0)
    after = run(e, table, blocked=blocked, start=312, decided_slot=280, apply_slot=312)
    assert after.blockage_start_slot == 280
    assert run(e, table, blocked=blocked, start=323, decided_slot=291,
               apply_slot=323).blockage_start_slot == -1


def test_no_interruption_without_an_alternative(e):
    """If no beam works, the loss is not caused by the choice of the beam."""
    table = sinr(b24=-10, b25=-7)
    assert run(e, table, blocked=np.ones(12)).interrupted_ms == 0
    table[:, 25] = -6.7                        # just enough for the lowest MCS
    always = run(e, table, blocked=np.ones(12))
    assert always.interrupted_ms == 20
    assert always.blockage_start_slot == 0     # blocked from the first step
    assert run(e, table).interrupted_ms == 0   # only counted under full blockage


def test_secrecy_outage(e):
    """Beam 24: user at 10 dB, eavesdropper at 0 dB on average."""
    table, eve = sinr(b24=10), np.zeros((12, 64))
    r = run(e, table, context={"eavesdropper_sinr_db": eve})
    assert r.secrecy_outage_true == pytest.approx(math.exp(-(2 ** (rate(10) - 1) - 1)))
    assert run(e, table).secrecy_outage_true == 0                # no eavesdropper
    assert run(e, sinr(b24=-3)).secrecy_outage_true == 1         # rate below the minimum


def test_context_is_recorded(e):
    context = {"sensing_symbols": 56, "sensing_correct": True, "beam_usable": False}
    r = run(e, sinr(b24=3), context=context, symbols_used=16)
    assert (r.symbols_used, r.sensing_correct, r.beam_usable) == (72, True, False)
    assert (r.trajectory_id, r.policy, r.setting, r.beam_before) == (7, "P1", "main", 24)


def test_interval_outside_of_the_trajectory(e):
    with pytest.raises(ValueError, match="no step"):
        run(e, sinr(), start=480, decided_slot=448, apply_slot=480)
    with pytest.raises(ValueError, match="trajectory"):
        run(e, sinr(), trajectory_id=8)


# Metrics -------------------------------------------------------------------------------

def test_mean_per_trajectory():
    values = metrics.per_trajectory([5, 3, 5, 3], [1.0, 2.0, 3.0, 6.0])
    assert values == {3: 4.0, 5: 2.0}
    weighted = metrics.per_trajectory([5, 3, 5, 3], [1.0, 2.0, 3.0, 6.0], weights=[0, 0, 1, 0])
    assert weighted == {5: 3.0}                # trajectory 3 has no blocked step


def test_switch_kpis():
    """K1 to K3 from counts: 6 true, 2 wrong, 4 missed, 2 false switches, and 16 true keeps."""
    counts = {"TRUE_SWITCH": 6, "WRONG_BEAM": 2, "MISSED_SWITCH": 4, "FALSE_SWITCH": 2,
              "TRUE_KEEP": 16}
    classes = [name for name, count in counts.items() for _ in range(count)]
    found = metrics.switch_kpis(classes, interval_ms=20)
    assert found["precision"] == 6 / 10
    assert found["recall"] == 6 / 12
    assert found["false_per_minute"] == pytest.approx(2 / (30 * 0.02 / 60))
    empty = metrics.switch_kpis(["TRUE_KEEP"], interval_ms=20)
    assert math.isnan(empty["precision"]) and math.isnan(empty["recall"])


def test_rate_lost_by_cause():
    """K4. The parts add up to the whole loss."""
    records = [
        evaluation(rate=2.0, rate_best=4.0, rate_best_allowed=3.0, switch_class="WRONG_BEAM"),
        evaluation(rate=4.0, rate_best=4.0, rate_best_allowed=4.0, switch_class="TRUE_KEEP"),
        evaluation(rate=1.0, rate_best=4.0, rate_best_allowed=0.0, switch_class="NO_ALLOWED",
                   best_allowed_beam=-1, sinr_db=[1, 1, 2, 0])]
    found = metrics.loss_by_cause(records)
    assert found == pytest.approx({"secrecy": 0.25 / 3, "WRONG_BEAM": 0.25 / 3, "TRUE_KEEP": 0,
                                   "NO_ALLOWED": 0.75 / 3})
    assert sum(found.values()) == pytest.approx(np.mean([1 - r.rate / r.rate_best
                                                         for r in records]))


def test_three_values_of_secrecy():
    """docs/specs/policy.md, How secrecy is reported."""
    none = {"best_allowed_beam": -1, "rate_best_allowed": 0.0, "switch_class": "NO_ALLOWED",
            "sinr_db": [1, 1, 2, 0]}
    records = [
        evaluation(policy="P3", secure_claimed=True, secrecy_outage_true=0.02),
        evaluation(policy="P3", secure_claimed=True, secrecy_outage_true=0.06),
        evaluation(policy="P3", secure_claimed=False, secrecy_outage_true=0.3),   # AI_OFF
        evaluation(policy="P3", secure_claimed=False, secrecy_outage_true=0.1, **none)]
    found = metrics.secrecy_summary(records)
    assert found == pytest.approx({"policy_outage": 0.04, "infeasible_share": 0.25,
                                   "total_outage": (0.02 + 0.06 + 1 + 1) / 4})
    assert math.isnan(metrics.secrecy_summary(records[2:])["policy_outage"])


def test_mcs(e):
    """10% errors: 3.8 dB below a forecast with 3 dB deviation, and 1.3 dB with 1 dB."""
    target = e.statistics.block_error_target
    assert metrics.mcs_sinr_db(10.0, 3.0, target) == pytest.approx(10 - 3.8, abs=0.05)
    assert metrics.mcs_sinr_db(10.0, 1.0, target) == pytest.approx(10 - 1.3, abs=0.05)
    # Simulated: a true SINR with the stated deviation fails in 10% of the blocks.
    true = np.random.default_rng(1).normal(10, 3, 200_000)
    delivered, lost = metrics.delivered_rate(true, metrics.mcs_sinr_db(10.0, 3.0, target),
                                             e.radio.carrier)
    assert lost.mean() == pytest.approx(0.1, abs=0.003)
    assert delivered.mean() == pytest.approx(0.9 * rate(10 - 1.2816 * 3), rel=0.005)
    exact, lost = metrics.delivered_rate(5.0, 5.0, e.radio.carrier)
    assert (exact, lost) == (pytest.approx(rate(5)), False)


def test_switching_pause(e):
    """Two of the 128 downlink and special slots in 20 ms: 1.56%."""
    assert metrics.switch_share(e.radio, switches=1, time_ms=20) == pytest.approx(2 / 128)
    assert metrics.net_rate(0.1, 0.02, 0.01, 0.03) == pytest.approx(0.94 * 0.9)


def test_beam_in_use():
    """The newest beam that is already in use counts, and not the newest decision."""
    made = [decision(decided_slot=0, apply_slot=32, beam_id=24),
            decision(decided_slot=160, apply_slot=390, beam_id=30,
                     active_beams=[24, 30] + [-1] * 6),
            decision(decided_slot=320, apply_slot=352, beam_id=24)]
    slot = np.array([0, 31, 32, 200, 352, 389, 390, 500])
    for order in (made, made[::-1]):
        assert metrics.beam_in_use(slot, order, first_beam=20).tolist() == [
            20, 20, 24, 24, 24, 24, 30, 30]


def test_path_and_single_decisions_agree(e):
    """The whole path, and one evaluation per interval, must give the same mean rate."""
    table = np.random.default_rng(7).uniform(-5, 15, (36, 64))
    path, made, results, before = trajectory(table), [], [], 20
    for decided, beam in ((0, 24), (160, 25), (320, 30), (480, 30)):
        d = decision(decided_slot=decided, apply_slot=decided + 32, beam_id=beam,
                     active_beams=[beam] + [-1] * 7)
        results.append(evaluate(e.radio, e.policies[-1], path, d, start_slot=decided + 32,
                                beam_before=before))
        made.append(d)
        before = beam
    used = metrics.beam_in_use(path.slot, made, first_beam=20)
    steps = np.flatnonzero((path.slot >= 32) & (path.slot < 672))
    expected = np.log2(1 + 10 ** (table[steps, used[steps]] / 10)).mean()
    assert np.mean([r.rate for r in results]) == pytest.approx(expected)


def test_beam_failure(e):
    """Two failures of 2 and 1 steps in 10 steps of 5 ms."""
    sinr_db = [3, -7, -8, -6.7, 3, 3, 3, 3, 3, -20]
    found = metrics.beam_failure(sinr_db, e.radio.carrier, step_ms=5)
    assert found == pytest.approx({"share": 0.3, "mean_ms": 7.5})
    assert metrics.beam_failure([-9, 3], e.radio.carrier, 5) == {"share": 0.5, "mean_ms": 5}
    assert metrics.beam_failure([3, 3], e.radio.carrier, 5) == {"share": 0, "mean_ms": 0}


def test_summary():
    found = metrics.summary(np.arange(101))
    assert found == {"mean": 50, "p5": 5, "p95": 95}


def test_throughput(e):
    """100 m NLOS, 8.2 dB: 2.93 bit/s/Hz x 400 MHz, and 74% of the symbols for the downlink."""
    full = metrics.throughput_mbps(rate(8.2), e.radio.carrier)
    assert full == pytest.approx(400 * 2.93 * 52 / 70, rel=0.002)
    part = metrics.throughput_mbps(rate(8.2), e.radio.carrier, overhead=0.02, block_errors=0.1)
    assert part == pytest.approx(full * 0.98 * 0.9)


def test_energy_efficiency(e):
    """Measurement (16 symbols), sensing (56), and inference (1 ms at 10 W)."""
    found = metrics.control_energy_mj(e.radio, symbols=16 + 56, inference_us=1000)
    assert found == pytest.approx(0.0446 * 72 + 10, rel=0.001)
    assert metrics.efficiency_mbit_per_joule(900, time_ms=20, energy_mj=100) == pytest.approx(180)


def test_false_secure_and_unusable(e):
    """K8 counts only claimed beams, and the limit itself is still secure."""
    outages = [(True, 0.05), (True, 0.051), (True, 0.01), (False, 0.9)]
    records = [evaluation(policy="P3", secure_claimed=c, secrecy_outage_true=o, beam_usable=c)
               for c, o in outages]
    assert metrics.false_secure_share(records, e.policies[-1].secrecy) == pytest.approx(1 / 3)
    assert math.isnan(metrics.false_secure_share(records[3:], e.policies[-1].secrecy))
    assert metrics.unusable_share(records) == 0.25


def test_sinr_loss():
    records = [evaluation(sinr_db=[1, 5, 8, 6]), evaluation(sinr_db=[1, 8, 8, 8])]
    np.testing.assert_allclose(metrics.sinr_loss_db(records), [3, 0])


# Forecast quality ----------------------------------------------------------------------

def forecasts(rows):
    """Two beams with a mean, and the other beams far below."""
    table = np.full((len(rows), 64), -130.0)
    for row, values in zip(table, rows, strict=True):
        for beam, value in values.items():
            row[beam] = value
    return table


def test_top_k():
    mean = forecasts([{1: -80, 2: -81, 3: -82}, {1: -80, 2: -81, 3: -82}])
    true = forecasts([{1: -80, 2: -90}, {1: -84, 2: -83, 3: -81}])
    assert [quality.top_k_accuracy(mean, true, k) for k in (1, 2, 3)] == [0.5, 0.5, 1]


def test_accuracy_with_a_margin():
    """TR 38.843: correct if the chosen beam is at most 1 dB below the best one."""
    mean = forecasts([{1: -80}, {1: -80}, {1: -80}])
    true = forecasts([{1: -85, 2: -84}, {1: -85, 2: -83.9}, {1: -80}])
    assert quality.margin_accuracy(mean, true, margin_db=1) == pytest.approx(2 / 3)


def test_forecast_error_by_horizon():
    mean, true = np.zeros((3, 64)), np.zeros((3, 64))
    true[0], true[1, :32], true[2] = 3, 4, -1
    mean, true = mean - 90, true - 90
    found = quality.error_by_horizon(mean, true, [14, 34, 14])
    assert found == pytest.approx({14: math.sqrt((9 + 1) / 2), 34: math.sqrt(8)})


def test_normalized_error(e):
    """ML12: a correct deviation gives 1. Beams below -125 dBm do not count."""
    rng = np.random.default_rng(8)
    true = rng.uniform(-124, -80, (2000, 64))
    std = rng.uniform(0.5, 6, true.shape)
    mean = true + std * rng.normal(size=true.shape)
    true[:, 40:], mean[:, 40:] = -126, 0
    assert quality.normalized_error_std(mean, std, true, e.statistics) == pytest.approx(1, abs=.01)
    assert quality.normalized_error_std(mean, std / 2, true, e.statistics) == pytest.approx(
        2, abs=0.02)
    shifted = quality.normalized_error_std(mean + 3 * std, std, true, e.statistics)
    assert shifted == pytest.approx(1, abs=0.01)    # a deviation, so a constant offset is not seen


def test_probability_check(e):
    """ML13: mean difference of stated probability and observed share over ten bins."""
    rng = np.random.default_rng(9)
    stated = rng.uniform(size=200_000)
    correct = rng.uniform(size=200_000) < stated
    assert quality.probability_error(stated, correct, e.statistics) < 0.005
    # 70% stated and 84% true, as in finding F7
    assert quality.probability_error(np.full(100, 0.7), np.arange(100) < 84,
                                     e.statistics) == pytest.approx(0.14)
    # Each bin counts with its number of decisions (D46), and 1.0 belongs to the last bin.
    assert quality.probability_error(
        [0.05, 0.05, 0.05, 0.85, 1.0, 0.95], [0, 0, 0, 1, 1, 0],
        e.statistics) == pytest.approx((3 * 0.05 + 1 * 0.15 + 2 * 0.475) / 6)


# Intervals -----------------------------------------------------------------------------

def test_interval_of_a_mean(e):
    """Compared with the normal interval, mean +- 1.96 deviations of the mean."""
    values = np.random.default_rng(2).normal(5, 2, 400)
    low, high = intervals.mean_interval(values, e.statistics, np.random.default_rng(3))
    half = 1.96 * values.std() / 20
    assert (low, high) == pytest.approx((values.mean() - half, values.mean() + half), abs=0.01)
    narrow = intervals.mean_interval(values, replace(e.statistics, confidence=0.5),
                                     np.random.default_rng(3))
    assert low < narrow[0] < narrow[1] < high


def test_interval_covers_the_truth(e):
    """About 95% of all intervals must contain the true mean."""
    settings, rng = replace(e.statistics, resamples=400), np.random.default_rng(4)
    hits = [low <= 1 <= high for low, high in (
        intervals.mean_interval(rng.exponential(size=200), settings, rng) for _ in range(500))]
    assert np.mean(hits) == pytest.approx(0.94, abs=0.03)


def test_paired_comparison_is_more_precise(e):
    """Both policies see the same trajectories, so their common variation cancels."""
    rng = np.random.default_rng(5)
    common = rng.normal(10, 3, 250)
    reference = dict(enumerate(common))
    new = dict(enumerate(common - 1 + rng.normal(0, 0.1, 250)))
    low, high = intervals.paired_interval(new, reference, e.statistics, np.random.default_rng(6))
    assert low < -1 < high and high - low < 0.05
    # At least 50% lower: new - 0.5 x reference
    low, high = intervals.paired_interval(new, reference, e.statistics,
                                          np.random.default_rng(6), share=0.5)
    assert low < np.mean(common) / 2 - 1 < high


def test_paired_comparison_needs_the_same_trajectories(e):
    with pytest.raises(ValueError, match="same trajectories"):
        intervals.paired_interval({1: 1.0, 2: 2.0}, {1: 1.0, 3: 2.0}, e.statistics,
                                  np.random.default_rng(0))
    assert intervals.mean_interval([1.0, 3.0], e.statistics, np.random.default_rng(0)) == (1, 3)
    with pytest.raises(ValueError, match="two trajectories"):
        intervals.mean_interval([1.0], e.statistics, np.random.default_rng(0))


@pytest.mark.parametrize("interval, at_most, at_least", [
    ((1, 2), "met", "not met"), ((4, 5), "not met", "met"), ((2, 4), "undecided", "undecided"),
    ((2, 3), "met", "undecided"), ((3, 4), "undecided", "met")])
def test_verdict(interval, at_most, at_least):  # ml-requirements.md, step 6
    assert intervals.verdict(interval, at_most=3) == at_most
    assert intervals.verdict(interval, at_least=3) == at_least


def test_net_gain():  # K10: 90% x 95% = 85.5%, against 80% x 99% = 79.2%
    assert metrics.net_gain((0.1, 0.02, 0.02, 0.01), (0.2, 0.01, 0, 0)) == pytest.approx(0.063)


@pytest.mark.parametrize("ordered, chosen, expected", [
    (None, 25, "TRUE_SWITCH"), (25, 25, "TRUE_KEEP"), (26, 26, "MISSED_SWITCH")])
def test_an_order_is_counted_once(e, ordered, chosen, expected):
    """Beam 24 is in use, and the device still activates a beam that was ordered earlier."""
    sinr = np.zeros((8, 64))
    sinr[:, 25] = 5
    d = decision(policy="P0", decided_slot=0, apply_slot=60, beam_id=chosen)
    r = evaluate(e.radio, e.policies[0], trajectory(sinr), d, start_slot=32, beam_before=24,
                 beam_ordered=ordered, beam_usable=False)
    assert r.switch_class == expected and r.beam_before == 24

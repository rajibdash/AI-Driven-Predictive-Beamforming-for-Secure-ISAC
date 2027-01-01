# Author: Rajib Dash
"""Rules of P1 (docs/specs/policy.md), and corner cases of single decisions."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.observations import BeamReport, Search
from secure_isac.policies import (
    Calibration,
    ExtraMeasurement,
    Logistic,
    ModelCheck,
    PredictedState,
    active_beams,
    decide,
    decide_predicted,
    is_valid,
    normalized_errors,
)
from tests.examples import forecast

SLOT = 12_800
READY = SLOT + 21  # report after slot 9, and 1.35 ms for alignment, inference, and policy


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


@pytest.fixture(scope="module")
def p1(e):
    return next(p for p in e.policies if p.name == "P1")


def report(slot, values):
    beams = sorted(values, key=lambda b: -values[b])
    return BeamReport(slot, np.array(beams, int), np.array([float(values[b]) for b in beams]))


def search(slot, values, wide=(0, 1, 2, 3)):
    symbols = 8 if slot % 160 == 0 else 16  # the wide beams are free on an SSB
    return Search(slot, symbols, report(slot, {w: -80 - i for i, w in enumerate(wide)}),
                  report(slot, values))


def pair(slot=SLOT, std=3.0, reserve=None, **means):
    """Forecasts for the next interval and the reserve. means: b24=-80 for beam 24."""
    def one(target, values):
        mean = np.full(64, -120.0)
        for name, value in values.items():
            mean[int(name[1:])] = value
        return forecast(created_slot=slot, target_slot=target, mean_dbm=mean,
                        std_db=np.full(64, std))
    return one(slot + 112, means), one(slot + 272, reserve or means)


def run(e, policy, state, forecasts, result=None, *, slot=SLOT, ready=None, **kwargs):
    values = {"normals": np.random.default_rng(0).normal(size=(256, 64)),
              "calibration": Calibration(), **kwargs}
    return decide_predicted(e.radio, policy, e.predictor, 7, slot, state, result, forecasts,
                            ready_slot=slot + 21 if ready is None else ready, **values)


# Choice in the main setting -------------------------------------------------------------

@pytest.mark.parametrize("gain, beam, reason", [
    (0.0, 24, "KEEP"), (0.99, 24, "KEEP"), (1.0, 25, "DIRECT"), (6.0, 25, "DIRECT")])
def test_switching_margin(e, p1, gain, beam, reason):
    d, state = run(e, p1, PredictedState(beam=24), pair(b24=-90, b25=-90 + gain))
    assert (d.beam_id, d.reason) == (beam, reason)
    assert d.apply_slot == SLOT + 32 and d.symbols_used == 0      # 4.0 ms, no measurement
    assert state.at(SLOT + 31).beam == 24 and state.at(SLOT + 32).beam == beam


def test_low_probability_changes_nothing_in_the_main_setting(e, p1):
    d, _ = run(e, p1, PredictedState(beam=24), pair(std=15, b24=-90, b25=-88, b26=-88.5))
    assert d.top1_prob < 0.9 and (d.beam_id, d.reason) == (25, "DIRECT")
    assert list(d.shortlist[:3]) == [25, 26, 24]


def test_user_between_two_beams(e, p1):
    """CC7: the forecast changes by less than 1 dB in both directions, and no switch follows."""
    state, slot = PredictedState(beam=24), SLOT
    for i in range(50):
        better = {"b24": -90, "b25": -90 + 0.9 * (-1) ** i}
        d, state = run(e, p1, state, pair(slot, **better), slot=slot)
        assert d.beam_id == 24
        slot += 160


# Active beams ---------------------------------------------------------------------------

def test_an_inactive_beam_is_activated_first(e, p1):
    """MAC CE takes 24.75 ms more than the 4.0 ms of a switch: use after 40 ms, not 20."""
    state, used = PredictedState(beam=24), []
    for i in range(4):
        slot = SLOT + 160 * i
        d, state = run(e, p1, state, pair(slot, b24=-100, b40=-80), slot=slot)
        used.append((d.beam_id, d.reason, 40 in d.active_beams))
    assert used == [(24, "KEEP", False), (24, "KEEP", False), (40, "DIRECT", True),
                    (40, "KEEP", True)]
    assert d.active_beams[0] == 40


def test_best_active_beam_is_used_during_the_activation(e, p1):
    d, _ = run(e, p1, PredictedState(beam=24), pair(b24=-100, b40=-80, b27=-90))
    assert (d.beam_id, d.reason) == (27, "DIRECT")                # 27 is a neighbour of 24
    assert d.shortlist[0] == 40


def test_active_set_holds_known_beams_with_the_highest_mean(e, p1):
    """Wide beams 0 to 3 cover the columns 0 to 7. The best beam is added although unknown."""
    result = search(SLOT, {16: -90, 17: -91})
    means = {"b60": -70, "b61": -71, **{f"b{b}": -80 - b for b in range(10)}}
    _, state = run(e, p1, PredictedState(beam=16), pair(**means), result)
    first, beams = state.ordered[0]
    assert first == SLOT + 32 + 198                               # 28.75 ms
    assert beams == (60, 0, 1, 2, 3, 4, 5, 6)                     # 61, 8, and 9 are unknown
    later = state.usable_at(first)
    assert list(active_beams(e.radio, later)) == [16, 60, 0, 1, 2, 3, 4, 5]
    assert state.usable_at(first - 1).active == ()


def test_measurement_is_charged(e, p1):
    d, state = run(e, p1, PredictedState(beam=24), pair(b24=-80), search(SLOT, {24: -80}))
    assert d.symbols_used == 8 and state.reported_slot[24] == SLOT


# Late and invalid forecasts ---------------------------------------------------------------

@pytest.mark.parametrize("ready, late", [(SLOT + 24, False), (SLOT + 25, True)])
def test_deadline(e, p1, ready, late):
    """CC9: T2 is 1.0 ms, or 8 slots, before the use in slot 32."""
    older = pair(SLOT - 160, b24=-90, reserve={"b24": -90, "b26": -80})
    state = PredictedState(beam=24, forecasts=older)
    d, state = run(e, p1, state, pair(b24=-90, b25=-80), ready=ready)
    assert (d.beam_id, d.reason) == ((26, "LATE") if late else (25, "DIRECT"))
    assert state.forecasts[0].created_slot == SLOT                # its reserve is used next


def test_two_lost_forecasts_keep_the_beam(e, p1):
    state = PredictedState(beam=24, forecasts=pair(SLOT - 160, b24=-90, b26=-80))
    d, state = run(e, p1, state, ())
    assert (d.beam_id, d.reason) == (26, "LATE")
    d, _ = run(e, p1, state, (), slot=SLOT + 160)
    assert (d.beam_id, d.reason) == (26, "LATE") and d.top1_prob == 0


def broken(change):
    mean, std = np.full(64, -90.0), np.full(64, 3.0)
    mean[25] = -80
    target = SLOT + 112
    if change == "nan":
        mean[5] = np.nan
    elif change == "infinite":
        std[5] = np.inf
    elif change == "strong":
        mean[5] = -43.9
    elif change == "sure":
        std[5] = 0.49
    elif change == "unsure":
        std[5] = 15.1
    elif change == "time":
        target += 1
    return forecast(created_slot=SLOT, target_slot=target, mean_dbm=mean, std_db=std)


@pytest.mark.parametrize("change", ["nan", "infinite", "strong", "sure", "unsure", "time"])
def test_invalid_forecast(e, p1, change):
    """CC17: the older forecast is used, and otherwise the beam is kept."""
    assert not is_valid(broken(change), e.predictor, e.radio.measurement, SLOT + 112)
    d, _ = run(e, p1, PredictedState(beam=24), (broken(change),))
    assert (d.beam_id, d.reason) == (24, "INVALID")
    older = PredictedState(beam=24, forecasts=pair(SLOT - 160, b24=-90, b26=-80))
    d, _ = run(e, p1, older, (broken(change),))
    assert (d.beam_id, d.reason) == (26, "INVALID")


def test_limits_of_a_valid_forecast(e):
    mean = np.full(64, -44.0)
    for std in (0.5, 15.0):
        f = forecast(created_slot=SLOT, target_slot=SLOT + 112, mean_dbm=mean,
                     std_db=np.full(64, std))
        assert is_valid(f, e.predictor, e.radio.measurement, SLOT + 112)
    assert is_valid(broken(None), e.predictor, e.radio.measurement, SLOT + 112)


# Without the model ------------------------------------------------------------------------

@pytest.mark.parametrize("failed, reason", [(False, "AI_OFF"), (True, "MODEL_CHECK")])
def test_rule_of_p0(e, p1, failed, reason):
    """CC18 and CC19: the decision equals that of P0, and no forecast is used."""
    policy = replace(p1, ai_enabled=failed)
    old = PredictedState(beam=24, active=(40, 41), forecasts=pair(SLOT - 160, b40=-60))
    result = search(SLOT, {24: -90, 25: -85})
    d, state = run(e, policy, old, pair(b40=-60), result, model_failed=failed)
    expected, _ = decide(e.radio, e.policies[0], 7, SLOT, PredictedState(beam=24), result)
    assert d.reason == reason and d.policy == "P1"
    for name in ("beam_id", "apply_slot", "symbols_used"):
        assert getattr(d, name) == getattr(expected, name)
    assert list(d.active_beams) == list(expected.active_beams)
    assert state.forecasts == () and state.active == ()
    # Between two measurements the beam is kept
    d, _ = run(e, policy, state, pair(b40=-60), slot=SLOT + 160, model_failed=failed)
    assert d.beam_id == 25


# Probabilities ------------------------------------------------------------------------------

def test_probability_of_two_beams(e, p1):
    """Two beams 3 dB apart with 3 dB deviation: Q(-3 / (3 sqrt 2)) = 76%."""
    normals = np.random.default_rng(1).normal(size=(200_000, 64))
    d, _ = run(e, p1, PredictedState(beam=24), pair(b24=-80, b25=-77), normals=normals)
    assert d.top1_prob == pytest.approx(0.7602, abs=0.004)
    assert d.top4_prob > 0.999


def test_calibration(e, p1):
    """The share is limited to 1/512 and 511/512, and then corrected."""
    f = Logistic(2.0, 0.5)
    assert f(0.5, 256) == pytest.approx(1 / (1 + np.exp(-0.5)))
    assert f(1.0, 256) == pytest.approx(1 / (1 + np.exp(-(2 * np.log(511) + 0.5))))
    assert f(0.0, 256) == pytest.approx(1 / (1 + np.exp(2 * np.log(511) - 0.5)))
    d, _ = run(e, p1, PredictedState(beam=24), pair(b24=-60),
               calibration=Calibration(top1=Logistic(0, 0.0), top4=Logistic(0, 1.0)))
    assert d.top1_prob == 0.5 and d.top4_prob == pytest.approx(0.7311, abs=1e-4)
    for values in ((-1, 0), (np.nan, 0), (1, np.inf)):
        with pytest.raises(ValueError, match="finite"):
            Logistic(*values)


# Extended setting ---------------------------------------------------------------------------

def measuring(probe=None, result=None):
    asked = []

    def measure(beams):
        asked.append(list(beams))
        return report(SLOT + 25, {b: probe[b] for b in beams})

    def again():
        asked.append("search")
        return result
    return ExtraMeasurement(probe=measure, search=again, slots=25), asked


def sure(top1, top4):
    """Calibration that gives the same probabilities for every forecast."""
    return Calibration(*(Logistic(0, float(np.log(p / (1 - p)))) for p in (top1, top4)))


def test_low_confidence(e, p1):
    """CC12: first four beams, and a search only if these are not enough. Both are charged."""
    policy, means = replace(p1, setting="extended"), pair(b24=-90, b25=-80, b26=-81, b27=-82)
    state = PredictedState(beam=24)

    extra, asked = measuring()
    d, _ = run(e, policy, state, means, extra=extra, calibration=sure(0.91, 0.95))
    assert (d.beam_id, d.reason, d.symbols_used, asked) == (25, "DIRECT", 0, [])

    extra, asked = measuring(probe={25: -85, 26: -84, 27: -79, 24: -90})
    d, later = run(e, policy, state, means, extra=extra, calibration=sure(0.89, 0.91))
    assert asked == [[25, 26, 27, 24]]
    assert (d.beam_id, d.reason, d.symbols_used) == (27, "PROBE", 4)
    assert d.apply_slot == SLOT + 25 + 22                        # like a switch of P0
    assert later.reported_slot[27] == SLOT + 25

    extra, asked = measuring(result=search(SLOT + 25, {50: -70, 28: -75, 24: -90}))
    d, later = run(e, policy, state, means, search(SLOT, {24: -90}), extra=extra,
                   calibration=sure(0.89, 0.89))
    assert asked == ["search"]
    assert (d.beam_id, d.reason, d.symbols_used) == (28, "SEARCH", 8 + 16)  # 50 is not active
    assert later.reported_slot[50] == SLOT + 25


def test_extended_setting_keeps_a_good_beam_without_measuring(e, p1):
    extra, asked = measuring()
    d, _ = run(e, replace(p1, setting="extended"), PredictedState(beam=24), pair(b24=-80),
               extra=extra, calibration=sure(0.1, 0.1))
    assert (d.beam_id, d.reason, asked) == (24, "KEEP", [])
    with pytest.raises(ValueError, match="way to measure"):
        run(e, replace(p1, setting="extended"), PredictedState(beam=24), pair(b24=-80))


def test_probabilities_of_the_active_beams(e, p1):
    """The best beam is not active. Among the active ones, beam 25 is sure, so no probing."""
    extra, asked = measuring()
    d, _ = run(e, replace(p1, setting="extended"), PredictedState(beam=24),
               pair(std=1, b24=-100, b25=-80, b40=-79.9), extra=extra)
    assert d.top1_prob < 0.9 and (d.beam_id, d.reason, asked) == (25, "DIRECT", [])


def test_other_policies_are_refused(e):
    with pytest.raises(ValueError, match="P0 is not decided here"):
        run(e, e.policies[0], PredictedState(beam=24), pair(b24=-80))


# Model check --------------------------------------------------------------------------------

def test_normalized_errors():
    f = forecast(mean_dbm=np.full(64, -90.0), std_db=np.full(64, 2.0))
    errors = normalized_errors(report(0, {3: -88, 4: -92}), f, 1.0)
    assert errors == pytest.approx([2 / np.sqrt(5), -2 / np.sqrt(5)])


def test_model_check(e, p1):
    """CC18: two windows in a row outside 0.9 to 1.1 switch the model off for good."""
    settings = replace(p1.model_check, window=4)

    def after(check, std, periods=4):
        for _ in range(periods):
            check = check.update(settings, np.array([-std, std]))
        return check
    once = after(ModelCheck(), 1.2)
    assert not once.failed and once.window_std == pytest.approx([1.2])
    assert not after(after(once, 1.0), 1.2).failed               # not in a row
    assert not after(once, 1.2, periods=3).failed                # window not complete
    failed = after(once, 0.8)                                    # too low is wrong as well
    assert failed.failed and after(failed, 1.0, 40).failed
    assert not after(after(ModelCheck(), 0.9), 1.1).outside      # the limits belong to it
    assert once.update(settings, []) is once                     # a lost report
    assert after(after(ModelCheck(), np.nan), np.nan).failed


def test_model_check_ignores_a_common_shift(p1):
    """The limits are for the standard deviation, as in ML12, and not for the mean error."""
    settings = replace(p1.model_check, window=1)
    assert ModelCheck().update(settings, [4.0, 6.0]).window_std == pytest.approx([1.0])


def test_newest_of_two_active_sets_is_used():
    """After a pause, two ordered sets can be ready."""
    state = PredictedState(beam=1, ordered=((100, (2, 3)), (260, (4, 5)), (420, (6, 7))))
    later = state.usable_at(300)
    assert later.active == (4, 5) and later.ordered == ((420, (6, 7)),)

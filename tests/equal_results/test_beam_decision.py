#!/usr/bin/env python3
# Author: Rajib Dash
"""The beam decision of C++ equals that of Python (M1.7, docs/software-architecture.md).

Beams, active beams, reasons, slots, and the complete new state must be equal. Probabilities may
differ by 1e-6. An input whose probability is that close to a limit is left out and counted.
"""
import re
from collections import Counter
from dataclasses import fields, replace

import numpy as np
import pytest

from secure_isac.config import load_radio
from secure_isac.native.beam_core import BeamCoreError
from secure_isac.observations import BeamReport, Search
from secure_isac.policies import (
    Calibration,
    ExtraMeasurement,
    Logistic,
    ModelCheck,
    PredictedState,
    decide,
    decide_predicted,
)
from secure_isac.policies.guardrails import is_valid
from secure_isac.radio import codebook
from secure_isac.records import BeamForecast
from secure_isac.simulation import closed_loop
from secure_isac.simulation.closed_loop import run_policy, with_period

INPUTS = 10_000  # random inputs, as required by the architecture
SLOT = 12_800
NEVER = PredictedState(beam=0).reported_slot[0]


def same_forecasts(a, b):
    return len(a) == len(b) and all(
        x.target_slot == y.target_slot and np.array_equal(x.mean_dbm, y.mean_dbm, equal_nan=True)
        and np.array_equal(x.std_db, y.std_db, equal_nan=True) for x, y in zip(a, b, strict=True))


def compare(python, cpp):
    """Every field of the decision and of the state."""
    (a, s), (b, t) = python, cpp
    for f in fields(a):
        x, y = getattr(a, f.name), getattr(b, f.name)
        if f.name in ("top1_prob", "top4_prob"):
            assert x == pytest.approx(y, abs=1e-6), f.name
        else:
            assert np.array_equal(x, y), f"{f.name}: Python {x}, C++ {y}"
    for f in fields(s):
        x, y = getattr(s, f.name), getattr(t, f.name)
        if f.name == "forecasts":
            assert same_forecasts(x, y)
        elif f.name == "last_report":
            assert x[:4] == y[:4]          # a decision contains four beams of it
        elif isinstance(x, np.ndarray):
            assert np.array_equal(x, y), f.name
        else:
            assert x == y, f.name


class Inputs:
    """Random inputs that reach every rule, also those that a good radio never meets."""

    def __init__(self, radios, policies, predictor, seed):
        self.radios, self.policies, self.predictor = radios, policies, predictor
        self.rng = np.random.default_rng(seed)

    def chance(self, share):
        return self.rng.random() < share

    def report(self, slot, beams, longest=4):
        rng = self.rng
        chosen = rng.permutation(beams)[:rng.integers(0 if self.chance(0.2) else 1, longest + 1)]
        values = np.sort(np.round(rng.uniform(-90, -80, len(chosen)) * 2) / 2)[::-1]
        return BeamReport(slot, chosen.astype(int), values.astype(float))

    def search(self, slot, array):
        """A lost wide report has no second round."""
        if self.chance(0.2):
            return Search(slot, 64, None, self.report(slot, np.arange(64), 64))
        wide = self.report(slot, np.arange(array.wide_beams))
        if len(wide.beams) == 0:
            return Search(slot, 0, wide, BeamReport.lost(slot))
        beams = codebook.narrow_beams(array, wide.beams[0])
        return Search(slot, int(self.rng.choice([8, 16])), wide, self.report(slot, beams))

    def forecast(self, slot, target):
        rng = self.rng
        mean = np.round(-90 + rng.choice([0.5, 3]) * rng.normal(size=64), rng.integers(0, 3))
        std = rng.uniform(0.5, 15, 64) * rng.choice([0.1, 1]) + 0.45
        std = np.minimum(std, 15)
        std[std < 0.5] = 0.5
        if self.chance(0.15):
            broken = rng.integers(64)
            wrong = rng.integers(6)
            if wrong < 3:
                mean[broken] = (np.nan, np.inf, -43.99)[wrong]
            else:
                std[broken] = (np.nan, 0.49, 15.01)[wrong - 3]
        return BeamForecast(
            trajectory_id=7, created_slot=slot, model_id="random", inference_us=1000,
            target_slot=target + int(self.chance(0.1)), mean_dbm=mean.astype(np.float32),
            std_db=std.astype(np.float32))

    def state(self, radio, slot):
        rng, age = self.rng, round(radio.measurement.known_beam_ms / radio.carrier.slot_ms)

        def reported():
            slots = np.where(rng.random(64) < 0.3, NEVER,
                             slot - age + rng.integers(-3, 4, 64) * rng.choice([1, 400]))
            return slots
        pending = int(rng.integers(64)) if self.chance(0.3) else -1
        near = slot + 32 + rng.integers(-2, 3, 3)
        ordered = tuple((int(s), tuple(int(b) for b in rng.permutation(64)[:rng.integers(1, 9)]))
                        for s in near[:rng.integers(0, 4)])
        return PredictedState(
            beam=int(rng.integers(64)), pending=pending,
            pending_slot=slot + int(rng.integers(-2, 3)) if pending != -1 else -1,
            reported_slot=reported(), wide_reported_slot=reported(),
            last_report=tuple(int(b) for b in rng.permutation(64)[:rng.integers(0, 5)]),
            active=tuple(int(b) for b in rng.permutation(64)[:rng.choice([0, 3, 8])]),
            ordered=ordered,
            forecasts=tuple(self.forecast(slot - 160, slot + 112)
                            for _ in range(rng.integers(0, 3))),
            forecasts_ready=slot + 24 + int(rng.integers(-3, 4)))

    def draw(self):
        """One input for both languages."""
        rng = self.rng
        radio = self.radios[rng.integers(len(self.radios))]
        slot = SLOT + 160 * int(rng.integers(0, 100))
        policy = replace(
            self.policies[rng.choice(["P0", "P0-SSB", "P1", "P1", "P1"])],
            switching_margin_db=float(rng.choice([0, 0.5, 1, 2])),
            wide_beam_margin_db=float(rng.choice([1, 2])), top1_limit=float(rng.uniform(0, 1)),
            top4_limit=float(rng.uniform(0, 1)))
        if policy.name == "P1":
            policy = replace(policy, name=str(rng.choice(["P1", "P2"])),
                             setting=str(rng.choice(["main", "extended"], p=[0.3, 0.7])),
                             ai_enabled=bool(rng.random() < 0.9))
        search = self.search(slot, radio.array) if self.chance(0.4) else None
        ssb = None
        if policy.name == "P0-SSB" and search is None:
            ssb = self.report(slot, np.arange(radio.array.wide_beams), 8)
        return radio, policy, slot, self.state(radio, slot), search, ssb

    def extra(self, radio, slot):
        """Measurements that give the same result whenever they are asked for."""
        found = self.search(slot + 25, radio.array)
        order = self.rng.permutation(64)

        def probe(beams):
            kept = [b for b in order if b in beams][:len(beams) if order[0] % 4 else 0]
            return BeamReport(slot + 25, np.array(kept, int), -80.0 - np.arange(len(kept)))
        return ExtraMeasurement(probe=probe, search=lambda: found, slots=25)


def python_decision(h1, radio, policy, slot, state, search, ssb, more):
    if policy.name in ("P0", "P0-SSB"):
        return decide(radio, policy, 7, slot, state, search, ssb=ssb)
    return decide_predicted(radio, policy, h1.predictor, 7, slot, state, search, **more)


@pytest.mark.parametrize("seed", range(4))
def test_random_decisions(core, h1, configs, policies, seed):
    radios = [load_radio(configs / "radio" / f"{n}.yaml")
              for n in ("main", "array_8x8", "array_32x2")]
    inputs, reasons, skipped = Inputs(radios, policies, h1.predictor, seed), Counter(), 0
    rng = inputs.rng
    for _ in range(INPUTS // 4):
        radio, policy, slot, state, search, ssb = inputs.draw()
        more = {}
        if policy.name in ("P1", "P2"):
            samples = int(rng.integers(1, 40))
            more = {"forecasts": tuple(inputs.forecast(slot, slot + 112 + 160 * i)
                                       for i in range(rng.choice([0, 1, 2], p=[0.1, 0.1, 0.8]))),
                    "ready_slot": slot + 24 + int(rng.choice([-3, -1, 0, 1, 9],
                                                             p=[0.5, 0.2, 0.2, 0.05, 0.05])),
                    "normals": rng.normal(size=(samples, 64)),
                    "calibration": Calibration(*(Logistic(*rng.uniform([0.3, -1], [2, 1]))
                                                 for _ in range(2))),
                    "model_failed": bool(rng.random() < 0.1),
                    "extra": inputs.extra(radio, slot) if policy.setting == "extended" else None}
        expected = python_decision(h1, radio, policy, slot, state, search, ssb, more)
        d = expected[0]
        if policy.setting == "extended" and min(
                abs(d.top1_prob - policy.top1_limit), abs(d.top4_prob - policy.top4_limit)) < 1e-6:
            skipped += 1
            continue
        cpp = core.policy(radio, policy, h1.predictor, extra_slots=25)
        compare(expected, cpp.decide(7, slot, state, search, ssb=ssb, **more))
        # P1 and P2 use the same rules, as P0 and P0-SSB do for these two reasons
        reasons["P1" if more else "P0", d.reason] += 1
    assert skipped < 10
    for name, found in (("P0", ("KEEP", "DIRECT")), ("P1", (
            "KEEP", "DIRECT", "PROBE", "SEARCH", "LATE", "INVALID", "AI_OFF", "MODEL_CHECK"))):
        for reason in found:
            assert reasons[name, reason] > 20, reasons


# One input on each side of every limit ----------------------------------------------------

def flat(slot, target, std=3.0, **means):
    mean = np.full(64, -120.0, np.float32)
    for name, value in means.items():
        mean[int(name[1:])] = value
    return BeamForecast(trajectory_id=7, created_slot=slot, target_slot=target, mean_dbm=mean,
                        std_db=np.full(64, std, np.float32), model_id="flat", inference_us=1000)


def both(core, h1, policy, state, forecasts, ready=21, **values):
    more = {"forecasts": forecasts, "ready_slot": SLOT + ready, "normals": np.zeros((4, 64)),
            "calibration": Calibration(), **values}
    expected = decide_predicted(h1.radio, policy, h1.predictor, 7, SLOT, state, None, **more)
    found = core.policy(h1.radio, policy, h1.predictor).decide(7, SLOT, state, None, **more)
    compare(expected, found)
    return found[0]


@pytest.mark.parametrize("gain, reason", [
    (np.nextafter(np.float32(-89), np.float32(-90)), "KEEP"), (-89, "DIRECT")])
def test_switching_margin(core, h1, p1, gain, reason):
    f = flat(SLOT, SLOT + 112, b24=-90, b25=gain)
    assert both(core, h1, p1, PredictedState(beam=24), (f, f)).reason == reason


def test_deadline(core, h1, p1):
    """T2 is 8 slots before the use in slot 32. The older forecast has the same limit."""
    f, old = flat(SLOT, SLOT + 112, b25=-90), flat(SLOT - 160, SLOT + 112, b26=-90)
    for ready, old_ready, beam, reason in ((24, 24, 25, "DIRECT"), (25, 24, 26, "LATE"),
                                           (25, 25, 24, "LATE")):
        state = PredictedState(beam=24, forecasts=(old,), forecasts_ready=SLOT + old_ready)
        d = both(core, h1, p1, state, (f,), ready)
        assert (d.beam_id, d.reason) == (beam, reason)


def test_valid_forecast(core, h1, p1):
    """Both sides of -44 dBm, 0.5 dB, and 15 dB, and of the interval."""
    cpp, above, below = core.policy(h1.radio, p1, h1.predictor), np.float32(np.inf), -np.inf
    for mean, std, target, valid in (
            (-44, 3, 0, True), (np.nextafter(np.float32(-44), above), 3, 0, False),
            (-90, 0.5, 0, True), (-90, np.nextafter(np.float32(0.5), np.float32(below)), 0, False),
            (-90, 15, 0, True), (-90, np.nextafter(np.float32(15), above), 0, False),
            (-90, 3, 1, False), (-90, 3, -1, False), (np.nan, 3, 0, False),
            (-np.inf, 3, 0, False), (-90, np.nan, 0, False)):
        f = flat(SLOT, SLOT + 112 + target, std, b63=mean)
        assert cpp.is_valid(f, SLOT + 112) is valid
        assert is_valid(f, h1.predictor, h1.radio.measurement, SLOT + 112) is valid


def test_random_forecast_checks(core, h1, p1, policies):
    inputs = Inputs([h1.radio], policies, h1.predictor, 9)
    cpp, found = core.policy(h1.radio, p1, h1.predictor), Counter()
    for _ in range(INPUTS):
        f = inputs.forecast(SLOT, SLOT + 112)
        valid = is_valid(f, h1.predictor, h1.radio.measurement, SLOT + 112)
        assert cpp.is_valid(f, SLOT + 112) == valid
        found[valid] += 1
    assert min(found.values()) > 1000


def test_age_of_a_known_beam(core, h1, p1):
    """A beam is known for 1.28 s, or 10,240 slots, and is then not activated any more."""
    f = flat(SLOT, SLOT + 112, b24=-90, b40=-91, b41=-92)
    slots = np.full(64, NEVER)
    slots[40], slots[41] = SLOT - 10_240, SLOT - 10_241
    state = PredictedState(beam=24, reported_slot=slots)
    both(core, h1, p1, state, (f,))
    _, after = core.policy(h1.radio, p1, h1.predictor).decide(
        7, SLOT, state, None, forecasts=(f,), ready_slot=SLOT, normals=np.zeros((4, 64)),
        calibration=Calibration())
    assert after.ordered[0][1] == (24, 40)


# Model check ------------------------------------------------------------------------------

def test_model_check(core, p1):
    """Random errors, lost reports, and values that are not a number, until a model fails."""
    rng, ends = np.random.default_rng(11), Counter()
    updates = 0
    while updates < 3 * INPUTS:  # few models pass all of their windows
        limits = replace(p1.model_check, window=int(rng.integers(1, 30)),
                         failures=int(rng.integers(1, 4)))
        python, cpp = ModelCheck(), core.model_check(limits)
        scale = rng.choice([0.5, 1.0, 1.2])
        for _ in range(200):
            errors = scale * rng.normal(size=rng.integers(0, 5))
            if rng.random() < 0.002 and len(errors):
                errors[0] = np.nan
            python = python.update(limits, errors)
            failed = cpp.update(errors)
            updates += 1
            s = cpp.state
            assert failed == python.failed == bool(s.failed)
            assert (s.periods, s.values, s.outside) == (python.periods, python.values,
                                                        python.outside)
            np.testing.assert_allclose([s.total, s.squares], [python.total, python.squares],
                                       rtol=1e-12, atol=1e-12)
            if python.window_std:
                np.testing.assert_allclose(s.window_std, python.window_std[-1], rtol=1e-12)
        ends[python.failed] += 1
    assert min(ends.values()) >= 5


# Settings of the C++ programs --------------------------------------------------------------

def test_main_settings_of_cpp(root, core, h1, p1):
    """cpp/runtime/main_settings.hpp holds the values of the configuration files."""
    text = (root / "cpp" / "runtime" / "main_settings.hpp").read_text("utf-8")
    found = {name: float(value) for name, value in
             re.findall(r"p\.(\w+) = (-?[\d.]+)F?;", text)}
    # The DCI orders the measurement for the next start of a TDD period, as in the closed loop
    after = -(-h1.radio.switching.predicted.dci_slot // 5) * 5
    python = core.policy(h1.radio, p1, h1.predictor, extra_slots=after)
    assert len(found) == 14
    for name, value in found.items():
        assert getattr(python._policy, name) == value, name
    assert list(python._policy.wide_of) == [b % 16 // 2 for b in range(64)]
    numbers = re.search(r"return \{\{(.*?)\}, (.*?)\};", text)
    assert numbers is not None
    assert re.findall(r"[DSU]", numbers[1]) == list(h1.radio.carrier.tdd_pattern)
    timing = python._timing
    assert [float(v) for v in numbers[2].split(",")] == [
        getattr(timing, name) for name, _ in timing._fields_[1:]]


# Complete roads ---------------------------------------------------------------------------

@pytest.mark.parametrize("name, period, setting", [
    ("P0", 20, "main"), ("P0-SSB", 160, "main"), ("P1", 20, "main"), ("P1", 160, "main"),
    ("P1", 160, "extended")])
def test_road_with_decisions_of_cpp(core, h1, policies, road, tracker, monkeypatch, name, period,
                                    setting):
    """The state of C++ goes from one decision to the next, over a whole trajectory."""
    radio = with_period(h1.radio, period)
    policy = replace(policies[name], setting=setting)
    lost = frozenset(range(0, 10**6, 8 * period * 7))
    python = run_policy(radio, policy, road, predictor=tracker(radio), lost=lost)
    calls = Counter()

    def conventional(own_radio, own_policy, trajectory_id, slot, state, search=None, *, ssb=None):
        calls["P0"] += 1
        return core.policy(own_radio, own_policy, h1.predictor).decide(
            trajectory_id, slot, state, search, ssb=ssb)

    def predicted(own_radio, own_policy, predictor, trajectory_id, slot, state, search,
                  forecasts, **more):
        calls["P1"] += 1
        extra = more.get("extra")
        cpp = core.policy(own_radio, own_policy, predictor,
                          extra_slots=extra.slots if extra else 0)
        return cpp.decide(trajectory_id, slot, state, search, forecasts=forecasts, **more)
    monkeypatch.setattr(closed_loop, "decide", conventional)
    monkeypatch.setattr(closed_loop, "decide_predicted", predicted)
    cpp = run_policy(radio, policy, road, predictor=tracker(radio), lost=lost)
    assert calls[name[:2]] > 100
    assert cpp.switches == python.switches > 3
    for a, b in zip(python.decisions, cpp.decisions, strict=True):
        assert (a.beam_id, a.apply_slot, a.reason, a.symbols_used) == (
            b.beam_id, b.apply_slot, b.reason, b.symbols_used)
        assert np.array_equal(a.active_beams, b.active_beams)
    assert cpp.evaluations == python.evaluations


# Refused input ----------------------------------------------------------------------------

def test_wrong_input_is_refused(core, h1, p1, policies):
    f = flat(SLOT, SLOT + 112, b24=-90)
    good = {"forecasts": (f,), "ready_slot": SLOT, "normals": np.zeros((4, 64)),
            "calibration": Calibration()}
    cpp, state = core.policy(h1.radio, p1, h1.predictor), PredictedState(beam=24)
    with pytest.raises(BeamCoreError, match="wrong kind"):
        cpp.decide(7, SLOT + 1, state, None, **good)            # not the start of a period
    for wrong in (replace(state, beam=64), replace(state, beam=-1),
                  replace(state, pending=64, pending_slot=SLOT), replace(state, active=(99,))):
        with pytest.raises(BeamCoreError, match="out of range"):
            cpp.decide(7, SLOT, wrong, None, **good)
    twice = BeamReport(SLOT, np.array([3, 3]), np.array([-80.0, -81.0]))
    rising = BeamReport(SLOT, np.array([3, 4]), np.array([-81.0, -80.0]))
    empty = BeamReport(SLOT, np.array([3]), np.array([np.nan]))
    for wrong_report in (twice, rising, empty):
        with pytest.raises(BeamCoreError, match="out of range"):
            cpp.decide(7, SLOT, state, Search(SLOT, 64, None, wrong_report), **good)
    with pytest.raises(BeamCoreError, match="policy"):
        core.policy(h1.radio, replace(p1, name="P3"), h1.predictor).decide(
            7, SLOT, state, None, **good)
    with pytest.raises(BeamCoreError, match="out of range"):     # only P0-SSB follows an SSB
        core.policy(h1.radio, policies["P0"], h1.predictor).decide(
            7, SLOT, state, None, ssb=BeamReport(SLOT, np.array([1]), np.array([-80.0])))
    with pytest.raises(BeamCoreError, match="a way to measure"):
        core.policy(h1.radio, replace(p1, setting="extended", top1_limit=1.0), h1.predictor,
                    extra_slots=25).decide(7, SLOT, state, None, **{
                        **good, "forecasts": (flat(SLOT, SLOT + 112, b24=-90, b25=-88),)})


def test_wrong_shapes_are_refused_before_the_call(core, h1, p1):
    """Arrays that do not fit into the structures of C++ never reach the library."""
    f = flat(SLOT, SLOT + 112, b24=-90)
    good = {"forecasts": (f,), "ready_slot": SLOT, "normals": np.zeros((4, 64)),
            "calibration": Calibration()}
    cpp, state = core.policy(h1.radio, p1, h1.predictor), PredictedState(beam=24)

    def refused(match, state=state, search=None, **changed):
        with pytest.raises(BeamCoreError, match=match):
            cpp.decide(7, SLOT, state, search, **{**good, **changed})
    refused("at most 8 values", replace(state, active=tuple(range(9))))
    refused("at most 8 sets", replace(state, ordered=((SLOT + 999, (1,)),) * 9))
    refused("at most two forecasts", forecasts=(f, f, f))
    refused("samples x 64", normals=np.zeros((4, 63)))
    refused("one value for each beam", search=Search(SLOT, 64, None, BeamReport(
        SLOT, np.array([3, 4]), np.array([-80.0]))))
    short = replace(f)
    object.__setattr__(short, "mean_dbm", f.mean_dbm[:63])  # a record refuses this itself
    refused("needs 64 beams", forecasts=(short,))

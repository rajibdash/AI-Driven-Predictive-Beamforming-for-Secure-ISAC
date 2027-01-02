#!/usr/bin/env python3
# Author: Rajib Dash
"""Python and C++ give equal results (docs/software-architecture.md, C++ beam core).

Without the library, these tests are skipped. In CI, BEAM_CORE_REQUIRED is set, and a missing
library is an error.
"""
import re
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_policy, load_predictor
from secure_isac.native import beam_core, beam_decision, core_structures
from secure_isac.native.beam_core import BeamCore, BeamCoreError
from secure_isac.policies import Calibration, Logistic
from secure_isac.policies.probability import shares
from secure_isac.predictors import history_features
from secure_isac.predictors.network import GruNetwork
from secure_isac.timing import slots
from tests.equal_results.conftest import built

INPUTS = 10_000  # random inputs, as required by the architecture


def outcome(function, *inputs):
    """Result of a call, or "error"."""
    try:
        return function(*inputs)
    except ValueError:
        return "error"


def test_header_and_python_agree(root):
    """Numbers that are written in both languages."""
    header = (root / "cpp" / "include" / "beam_core.h").read_text("utf-8")
    numbers = dict(re.findall(r"\b(BC_\w+) (?:= )?(-?\d+)\b", header))
    assert int(numbers["BC_INTERFACE_VERSION"]) == beam_core.INTERFACE_VERSION
    assert int(numbers["BC_MAX_PATTERN"]) == core_structures.MAX_PATTERN
    assert (int(numbers["BC_BEAMS"]), int(numbers["BC_GRU_INPUTS"])) == (64, 129)
    for name in ("SHORTLIST", "ACTIVE_BEAMS", "MAX_ORDERS"):
        assert int(numbers["BC_" + name]) == getattr(beam_decision, name)
    for i, name in enumerate(beam_decision.REASONS):
        assert int(numbers["BC_" + name]) == i
    assert int(numbers["BC_SYMBOLS_PER_SLOT"]) == slots.SYMBOLS
    for i, name in enumerate(beam_core.POLICIES):
        assert int(numbers["BC_" + name.replace("-", "_")]) == i
    for i, name in enumerate(slots.SLOT_KINDS.values()):
        assert int(numbers["BC_" + name.upper()]) == i
    errors = {int(v) for k, v in numbers.items() if k.startswith("BC_ERR")}
    assert errors == set(core_structures.ERRORS)


def test_slots(core, radio):
    """Random slots, processing times, and TDD patterns. Errors occur for the same inputs."""
    rng = np.random.default_rng(0)
    errors = 0
    for i in range(INPUTS):
        if i % 20 == 0:
            p = {n: int(rng.integers(1, 100)) for n in
                 ("report_symbols", "decoding_symbols", "grant_symbols", "application_symbols",
                  "control_symbols")}
            pattern = "".join(rng.permutation(list("DU" + "".join(
                rng.choice(list("DSU"), rng.integers(0, 15))))))
            r = replace(radio, processing=replace(radio.processing, **p,
                                                  advance_slots=int(rng.integers(0, 5))))
            object.__setattr__(r, "carrier", replace(radio.carrier))
            object.__setattr__(r.carrier, "tdd_pattern", pattern)
            cpp = core.timing(r)
            for decision_ms in (0.0, 1.35, float(rng.uniform(0, 5))):
                assert (outcome(cpp.switch_slots, decision_ms)
                        == outcome(slots.switch_slots, r, decision_ms))
        slot = int(rng.integers(0, 10 ** rng.integers(1, 12)))
        assert cpp.slot_kind(slot) == slots.slot_kind(r.carrier, slot)
        assert cpp.report_slot(slot) == slots.report_slot(r, slot)
        assert cpp.use_slot(slot) == slots.use_slot(r, slot)
        for name in ("ack_slot", "uplink_data_slot"):
            expected = outcome(getattr(slots, name), r, slot)
            assert outcome(getattr(cpp, name), slot) == expected
            errors += expected == "error"
    assert errors > 1000  # the error cases were really reached


def test_deadline_rule(core, radio, configs):
    """Random inputs, and one input on each side of the limit."""
    policy = load_policy(configs / "policy" / "p1.yaml")
    cpp, rng = core.timing(radio), np.random.default_rng(1)
    found = {True: 0, False: 0}
    for _ in range(INPUTS):
        apply = int(rng.integers(100, 10**9))
        p = replace(policy, decision_margin_ms=float(rng.uniform(0, 5)))
        decided = apply - round(p.decision_margin_ms * 8) + int(rng.integers(-3, 4))
        late = slots.is_late(radio.carrier, p, decided, apply)
        assert cpp.is_late(p.decision_margin_ms, decided, apply) == late
        found[late] += 1
    assert min(found.values()) > INPUTS / 4
    limit = 800 - 8                                     # 1.0 ms before the use
    assert not cpp.is_late(1.0, limit, 800) and cpp.is_late(1.0, limit + 1, 800)


def test_apply_slot(core, radio):
    rng = np.random.default_rng(2)
    for _ in range(INPUTS):
        slot = int(rng.integers(0, 10**9)) * 5 + int(rng.random() < 0.1)
        policy = str(rng.choice([*beam_core.POLICIES, "P4"]))
        active, extra = bool(rng.integers(2)), float(rng.integers(0, 400)) / 16  # also halves
        r = replace(radio, switching=replace(radio.switching, inactive_extra_ms=extra))
        assert (outcome(core.timing(r).apply_slot, slot, policy, active)
                == outcome(slots.apply_slot, r, slot, policy, active))


def test_slot_timer(core, radio):
    """Random delays, from less than one slot to several decisions, against whole numbers."""
    rng = np.random.default_rng(4)
    timing, slot_ns, start = core.timing(radio), 125_000, 10**15 + 1
    timer, now, following = timing.slot_timer(start, 160, 105_000), start, 0
    seen = {"missed": 0, "overrun": 0, "late decision": 0, "waited": 0}
    ticks = missed = 0
    for _ in range(INPUTS):
        due = start + following * slot_ns
        assert timer.wait_ns(now) == max(due - now, 0)
        if now < due:
            with pytest.raises(BeamCoreError, match="not started"):
                timer.tick(due - 1)
            seen["waited"] += 1
            now = due + int(rng.integers(0, 20_000)) * int(rng.integers(0, 2))
        slot, event = (now - start) // slot_ns, timer.tick(now)
        assert event.slot == slot and event.start_ns == start + slot * slot_ns
        assert event.lateness_ns == now - event.start_ns and event.missed == slot - following
        decisions = [s for s in range(following, slot + 1) if s % 160 == 0]
        assert event.decision_slot == (decisions[-1] if decisions else -1)
        assert (event.frame, event.slot_in_frame) == (slot // 80 % 1024, slot % 80)
        assert tuple(slots.SLOT_KINDS.values())[event.kind] == slots.slot_kind(radio.carrier, slot)
        assert timing.unwrap_slot(max(slot + int(rng.integers(-40_000, 40_000)), 0),
                                  event.frame, event.slot_in_frame) == slot
        ticks, missed = ticks + 1, missed + event.missed
        seen["missed"] += event.missed > 0
        seen["late decision"] += bool(decisions) and decisions[-1] < slot
        now += int(rng.choice([rng.integers(0, 200_000), rng.integers(0, 50_000_000)],
                              p=[0.95, 0.05]))
        overrun = timer.finish(now)
        assert overrun == (now - event.start_ns > 105_000)
        seen["overrun"] += overrun
        following = slot + 1
    state = timer.state
    assert (state.ticks, state.missed_slots, state.overruns) == (ticks, missed, seen["overrun"])
    assert state.ticks + state.missed_slots == following     # each slot is counted once
    assert min(seen.values()) > 100, seen


def test_slot_timer_limits(core, radio):
    timing = core.timing(radio)
    for inputs in ((-1, 160, 1), (0, 0, 1), (0, 160, 0), (0, 160, 125_001)):
        with pytest.raises(BeamCoreError, match="out of range"):
            timing.slot_timer(*inputs)
    timer = timing.slot_timer(0, 160, 125_000)
    with pytest.raises(BeamCoreError, match="not started"):
        timer.finish(0)                                      # no slot has been started
    timer.tick(0)
    assert not timer.finish(125_000) and timer.finish(125_001)
    for frame, slot in ((1024, 0), (-1, 0), (0, 80), (0, -1)):
        with pytest.raises(BeamCoreError, match="out of range"):
            timing.unwrap_slot(0, frame, slot)


def test_gru_forecast(core, configs):
    """10,000 random reports with the network of the specification."""
    settings = load_predictor(configs / "predictor" / "gru.yaml")
    rng = np.random.default_rng(3)
    largest = np.zeros(2)
    for steps in (8, 16, 32, 64):
        network = GruNetwork.create(settings, rng)
        for name in ("input", "state", "out"):   # larger, as after a training
            network.parameters[name] *= 2
        cpp, number = core.gru(network, 1.13), INPUTS // 4
        rsrp = rng.uniform(-140, -60, (number, steps, 64))
        mask = rng.random((number, steps, 64)) < 4 / 64
        horizon = rng.uniform(0.014, 0.174, number)
        age = horizon[:, None] + np.arange(steps)[::-1] * 1.28 / steps
        history = history_features(settings, rsrp, mask, age)
        mean, log_variance = network.forward(history, horizon)
        std = network.std(log_variance, 1.13)
        for i in range(number):
            own_mean, own_std = cpp.forecast(history[i], horizon[i])
            largest = np.maximum(largest, [np.abs(own_mean - mean[i]).max(),
                                           np.abs(own_std - std[i]).max()])
    assert largest[0] < 0.01 and largest[1] < 0.01, largest  # dB


def test_beam_probability(core):
    """Random forecasts and sets of usable beams. Equal means keep the order of the beam IDs."""
    rng = np.random.default_rng(5)
    for _ in range(INPUTS):
        samples = int(rng.integers(1, 64))
        mean = np.round(rng.uniform(-120, -60) + 5 * rng.normal(size=64), int(rng.integers(0, 3)))
        mean, std = mean.astype(np.float32), rng.uniform(0.5, 15, 64).astype(np.float32)
        usable = rng.random(64) < rng.choice([0.05, 0.3, 1])
        usable[rng.integers(64)] = True
        normals = rng.normal(size=(samples, 64))
        c = Calibration(*(Logistic(*rng.uniform([0, -2], [3, 2])) for _ in range(2)))
        beams = np.flatnonzero(usable)
        order = np.argsort(-mean[beams], kind="stable")[:4]
        one, four = shares(mean[beams].astype(float), std[beams].astype(float),
                           normals[:, beams], order)
        shortlist, top1, top4 = core.beam_probability(mean, std, usable, normals, c)
        assert shortlist == list(beams[order])
        assert top1 == pytest.approx(c.top1(one, samples), abs=1e-6)
        assert top4 == pytest.approx(c.top4(four, samples), abs=1e-6)


def test_errors_of_the_beam_probability(core):
    mean, std, all_beams, normals = np.zeros(64), np.ones(64), np.ones(64), np.zeros((8, 64))
    with pytest.raises(BeamCoreError, match="out of range"):
        core.beam_probability(mean, std, np.zeros(64), normals, Calibration())
    for broken in (np.nan, -1.0):
        with pytest.raises(BeamCoreError, match="out of range"):
            core.beam_probability(mean, np.full(64, broken), all_beams, normals, Calibration())
    with pytest.raises(BeamCoreError, match="size|small"):
        core.beam_probability(mean, std, all_beams, normals[:0], Calibration())
    with pytest.raises(BeamCoreError, match="64 beams"):
        core.beam_probability(mean[:9], std, all_beams, normals, Calibration())


def test_errors_reach_python(core, radio, configs, tmp_path):
    with pytest.raises(BeamCoreError, match="wrong kind"):
        core.timing(radio).ack_slot(4)
    with pytest.raises(BeamCoreError, match="policy"):
        core.timing(radio).apply_slot(0, "P9", True)
    network = GruNetwork.create(load_predictor(configs / "predictor" / "gru.yaml"),
                             np.random.default_rng(0))
    with pytest.raises(BeamCoreError, match="range"):
        core.gru(network, 0.0)
    gru = core.gru(network, 1.0)
    with pytest.raises(BeamCoreError, match="shape"):
        gru.forecast(np.zeros((8, 128)), 0.1)
    history = np.zeros((8, 129))
    history[3, 5] = np.nan
    with pytest.raises(BeamCoreError, match="finite"):
        gru.forecast(history, 0.1)
    with pytest.raises(FileNotFoundError):
        BeamCore(tmp_path / "missing.so")


def test_another_library_is_refused(root, library, tmp_path, monkeypatch):
    """The messages are not the beam core, a text file is no library, and versions must agree."""
    with pytest.raises(BeamCoreError, match="not the expected library"):
        BeamCore(built(root, "beam_messages"))
    wrong = tmp_path / "text.so"
    wrong.write_text("no library", "utf-8")
    with pytest.raises(BeamCoreError, match="not the expected library"):
        BeamCore(wrong)
    monkeypatch.setattr(beam_core, "INTERFACE_VERSION", 99)
    with pytest.raises(BeamCoreError, match="interface version 3, and not 99"):
        BeamCore(built(root, "beam_core"))


def test_pattern_that_is_too_long(core, radio):
    pattern = "DDDSU" * 4
    long = replace(radio, carrier=replace(radio.carrier, tdd_pattern=pattern))
    with pytest.raises(BeamCoreError, match="more than 16 slots"):
        core.timing(long)

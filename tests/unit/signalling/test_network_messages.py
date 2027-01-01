#!/usr/bin/env python3
# Author: Rajib Dash
"""Messages between network units (M1.11): a device is set up, ciphered, and supervised."""
import hashlib
from dataclasses import replace

import pytest

from secure_isac.config import load_device_options, load_experiment, load_policy, load_signalling
from secure_isac.signalling.bits import MessageError
from secure_isac.signalling.l3 import connection, device_setup, uper
from secure_isac.signalling.units import internal, network
from secure_isac.signalling.units.internal import decode, encode
from tests.helpers import examples

DEVICE = connection.DeviceCapability(
    reported_beams=4, sinr_beams=4, periodic_report=True, aperiodic_report=True,
    joint_states=128, active_states=8, beam_switch_symbols=48, application_symbols=28,
    beam_correspondence=True)


def carried(name, content, sequence=0):
    """Content after a trip as a message."""
    return decode(encode(name, 0, content, sequence)).content


@pytest.fixture(scope="module")
def settings(configs):
    return (load_experiment(configs / "experiment" / "h1_prediction.yaml").radio,
            load_device_options(configs / "device" / "main.yaml"),
            load_signalling(configs / "signalling" / "main.yaml"))


def context(device=DEVICE, **values):
    """Two bearers and three flows."""
    bearer = {"bearer": 1, "priority": 20, "delay_budget_ms": 10, "loss_exponent": 5,
              "guaranteed_kbps": 0}
    return {"context": 9,
            "capability": uper.encode_message("UL-DCCH-Message", device.message()),
            "bearers": [bearer, {**bearer, "bearer": 2, "guaranteed_kbps": 50_000}],
            "flows": [{"flow": 1, "bearer": 1}, {"flow": 2, "bearer": 1},
                      {"flow": 9, "bearer": 2}], **values}


# Context (I1, I2) -----------------------------------------------------------------------

def test_device_is_set_up_through_all_units(settings):
    """Device -> CU -> DU -> CU -> device. The device gets the same setup as from one unit."""
    request = carried("ContextRequest", context())
    answer = carried("ContextAnswer", network.answer_context(*settings, request, 0x4601))
    assert (answer["context"], answer["device"], answer["refusal"]) == (9, 0x4601, 0)
    octets = uper.encode_message("DL-DCCH-Message", network.device_message(answer, 2))
    expected = device_setup.reconfiguration(*settings, 2)
    assert octets == uper.encode_message("DL-DCCH-Message", expected)
    found = device_setup.read(uper.decode_message("DL-DCCH-Message", octets))
    assert len(found.states) == 72 and not found.sleeps


def test_device_that_cannot_follow_is_refused(settings):
    """Too few beams in a report, or 224 symbols to change a beam where the setup leaves 56."""
    for change in ({"reported_beams": 2}, {"beam_switch_symbols": 224}):
        request = context(replace(DEVICE, **change))
        answer = carried("ContextAnswer", network.answer_context(*settings, request, 0x4601))
        assert internal.REFUSALS[answer["refusal"]] == "CAPABILITY"
        assert (answer["device"], answer["cell_group"]) == (0, b"")
    with pytest.raises(MessageError):
        network.device_message(answer, 0)


def test_contradicting_context_is_refused(settings):
    good = context()
    for change in ({"bearers": good["bearers"][:1]}, {"flows": good["flows"][:2]},
                   {"bearers": good["bearers"][:1] * 2}, {"flows": good["flows"][:1] * 2},
                   {"capability": b"\xff"}):
        with pytest.raises(MessageError):
            network.answer_context(*settings, {**good, **change}, 0x4601)


# Ciphering (I3, I15) --------------------------------------------------------------------

def state_after(algorithm="nea2", bearer_algorithm="nea2", wish="REQUIRED", accepted=True):
    """CipheringState after RRC and E1, for one bearer."""
    command = connection.security_command(algorithm, "nia2", 1)
    request = carried("BearerSecurity", {"context": 9, "bearers": [
        {"bearer": 1, "cipher": internal.CIPHERS.index(bearer_algorithm),
         "wish": internal.WISHES.index(wish)}]})
    result = carried("BearerSecurityResult", network.answer_security(request))
    return carried("CipheringState", network.ciphering_state(
        request, result, command, connection.security_answer(1, accepted)))["bearers"]


def test_bearer_is_ciphered_only_if_every_unit_agrees():
    assert state_after() == [{"bearer": 1, "ciphered": 1}]
    assert state_after(wish="PREFERRED") == [{"bearer": 1, "ciphered": 1}]
    for change in ({"wish": "NOT_NEEDED"}, {"accepted": False}, {"bearer_algorithm": "nea1"},
                   {"algorithm": "nea0", "bearer_algorithm": "nea0"},
                   {"bearer_algorithm": "nea0"}):
        assert state_after(**change) == [{"bearer": 1, "ciphered": 0}], change


def test_required_bearer_fails_without_ciphering():
    bearers = [{"bearer": b, "cipher": 0, "wish": w} for b, w in ((1, 0), (2, 1), (3, 2))]
    result = network.answer_security({"context": 9, "bearers": bearers})["bearers"]
    assert [(r["accepted"], r["ciphered"]) for r in result] == [(0, 0), (1, 0), (1, 0)]


def test_answer_for_another_device_is_refused():
    request = {"context": 9, "bearers": [{"bearer": 1, "cipher": 2, "wish": 0}]}
    with pytest.raises(MessageError):
        network.ciphering_state(request, {**network.answer_security(request), "context": 8},
                                None, None)


def on(*bearers):
    return [{"bearer": b, "ciphered": 1} for b in bearers]


def test_missing_ciphering_state_counts_as_off():
    """Done when of M1.11, and docs/signalling.md, I15."""
    state = network.Ciphering()
    assert not state.active([1])
    state.update(0, on(1, 2))
    assert state.active([1]) and state.active([1, 2])
    assert not state.active([1, 3])  # bearer 3 is not listed
    assert not state.active([])
    state.update(1, [*on(1), {"bearer": 2, "ciphered": 0}])
    assert state.active([1]) and not state.active([1, 2])


def test_late_message_cannot_switch_ciphering_on():
    state = network.Ciphering()
    assert state.update(7, on(1)) and state.update(8, [])
    assert not state.update(7, on(1)) and not state.update(8, on(1))
    assert not state.active([1])
    state.clear()
    assert not state.update(8, on(1))  # the link failure does not make it new


def test_sequence_numbers_start_again():
    state = network.Ciphering()
    state.update(internal.U32, on(1))
    assert state.update(0, []) and not state.update(internal.U32, on(1))


def test_contradicting_state_is_off():
    state = network.Ciphering()
    state.update(0, on(1))
    with pytest.raises(MessageError):
        state.update(1, [*on(1), {"bearer": 1, "ciphered": 0}])
    assert not state.active([1])


def test_link_failure_ends_ciphering():
    state = network.Ciphering()
    state.update(0, on(1))
    state.clear()
    assert not state.active([1])
    assert state.update(1, on(1)) and state.active([1])


# Limits and model (I16) -----------------------------------------------------------------

def limits(**values):
    return carried("PolicyLimits", {
        "first_slot": 160, "end_slot": 320, "max_outage": 0.05, "min_rate": 1.0,
        "max_sensing_error_m": 10.0, "max_probe_symbols": 64, "max_power_w": 100.0, **values})


@pytest.fixture(scope="module")
def p3(configs):
    return load_policy(configs / "policy" / "p3.yaml")


def test_limits_hold_for_their_time(p3):
    strict = limits(max_outage=0.01, min_rate=2.0)
    for slot, expected in ((159, (0.05, 1)), (160, (0.01, 2)), (319, (0.01, 2)),
                           (320, (0.05, 1))):
        found = network.apply_limits(p3, strict, slot).secrecy
        assert (found.max_outage, found.min_rate) == expected
    assert network.apply_limits(p3, limits(), 200) == p3  # equal is allowed, and exact


@pytest.mark.parametrize("values", [
    {"max_outage": 0.0501}, {"min_rate": 0.99}, {"max_outage": 0.01, "min_rate": 0.5},
    {"end_slot": 160}])
def test_guardrail_cannot_be_loosened(p3, values):
    with pytest.raises(MessageError):
        network.apply_limits(p3, limits(**values), 200)


def order(name, model=b"gru-1", weights=b"weights", released=1):
    return carried("ModelCommand", {
        "command": internal.MODEL_COMMANDS.index(name), "model_id": model,
        "sha256": hashlib.sha256(weights).digest(), "released": released})


def test_model_is_loaded_released_and_rolled_back():
    register = network.ModelRegister()
    register.apply(order("LOAD"), b"weights")
    assert register.active is None  # loading does not switch on
    register.apply(order("ACTIVATE"))
    register.apply(order("LOAD", b"gru-2", b"new"), b"new")
    register.apply(order("ACTIVATE", b"gru-2", b"new"))
    assert register.active == b"gru-2"
    register.apply(order("ROLLBACK"))
    assert register.active == b"gru-1"
    register.apply(order("OFF", b"any", b"", released=0))
    assert register.active is None


def test_wrong_model_commands():
    register = network.ModelRegister()
    register.apply(order("LOAD"), b"weights")
    for command, weights in (
            (order("LOAD", b"gru-2"), b"changed"),         # SG8
            (order("LOAD", weights=b"other"), b"other"),   # the same name for other weights
            (order("ACTIVATE", released=0), b""),          # only a person can switch it on
            (order("ACTIVATE", b"gru-2"), b""), (order("ACTIVATE", weights=b"x"), b""),
            (order("ROLLBACK"), b"")):
        with pytest.raises(MessageError):
            register.apply(command, weights)
        assert register.active is None


# Counters and neighbour (S25, S14) ------------------------------------------------------

def test_counters():
    """Beams 24, 24, 25 for one user, and 7 for another. The first decision is too early."""
    def decision(slot, **values):
        return examples.decision(decided_slot=slot, apply_slot=slot + 32, **values)
    decisions = [
        decision(0), decision(160, reason="KEEP", symbols_used=0),
        decision(320, beam_id=25, symbols_used=8, data_sent=False),
        decision(160, trajectory_id=8, beam_id=7, symbols_used=8), decision(480, beam_id=3)]
    report = carried("CounterReport", network.count_decisions(decisions, 160, 480))
    found = {internal.COUNTERS[c["counter"]]: c["value"] for c in report["counters"]}
    expected = {"DECISIONS": 3, "SWITCHES": 1, "PAUSED": 1, "MEASUREMENT_SYMBOLS": 16,
                "REASON_KEEP": 1, "REASON_DIRECT": 2}
    assert found == {**dict.fromkeys(internal.COUNTERS, 0), **expected}


def test_neighbour_plan():
    def entry(offset, slots, beam):
        return {"offset": offset, "slots": slots, "first_block": 0, "blocks": 264, "wide": 0,
                "beam": beam}
    plan = carried("NeighbourBeams", {"cell": 3, "first_slot": internal.U32 - 1,
                                      "beams": [entry(0, 4, 23), entry(3, 2, 24)]})
    first = internal.U32 - 1
    found = [[b["beam"] for b in network.neighbour_beams(plan, (first + i) % (1 << 32))]
             for i in range(-1, 6)]
    assert found == [[], [23], [23], [23], [23, 24], [24], []]

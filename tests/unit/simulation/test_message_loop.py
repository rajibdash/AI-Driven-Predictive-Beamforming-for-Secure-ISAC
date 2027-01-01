#!/usr/bin/env python3
# Author: Rajib Dash
"""Closed loop through messages (M1.12). Slots are worked out from docs/specs/measurement.md."""
from collections import Counter
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_device_options
from secure_isac.observations import BeamMeasurement
from secure_isac.scenarios import make_trajectory
from secure_isac.signalling.bits import Message, MessageError
from secure_isac.signalling.l1 import dci
from secure_isac.signalling.l2 import mac
from secure_isac.signalling.units import slot_command
from secure_isac.simulation.closed_loop import random_start, run_policy, summarize, with_period
from secure_isac.simulation.message_loop import (
    CONFIGURED,
    MESSAGE_KINDS,
    Faults,
    MessageLoop,
    PythonMessages,
)
from tests.helpers import examples
from tests.helpers.message_tools import DEVICE, change_of_beam, message_loop
from tests.unit.simulation.test_closed_loop import jump, without_error

# Without faults -------------------------------------------------------------------------

@pytest.mark.parametrize("name, period", [
    ("P0", 20), ("P0", 160), ("P0-SSB", 160), ("P1", 40), ("P1", 160)])
def test_same_results_as_without_messages(h1, configs, road, policies, tracker, name, period,
                                          monkeypatch):
    """Done when of M1.12: every decision and evaluation is equal, and not only the mean."""
    radio = with_period(h1.radio, period)
    first = random_start(radio, 3)
    loop = message_loop(configs, radio, 3)
    with_messages = run_policy(radio, policies[name], road, first, messages=loop,
                               predictor=tracker(radio))
    # A report carries 4 wide beams. The simulation gives P0-SSB all 8 (finding F37)
    monkeypatch.setattr(BeamMeasurement, "ssb", lambda self, slot: self._report(
        slot, self._values(slot)[0], np.arange(8)))
    without = run_policy(radio, policies[name], road, first, predictor=tracker(radio))
    assert with_messages.decisions == without.decisions
    assert with_messages.evaluations == without.evaluations
    assert with_messages.switches == without.switches > 3
    assert not loop.missed and loop.failed_switches == loop.apart_slots == 0
    assert loop.sent["beam DCI"] >= with_messages.switches
    counters = loop.finish(with_messages.decisions)
    assert counters["DECISIONS"] == len(without.decisions)
    assert counters["MEASUREMENT_SYMBOLS"] == sum(d.symbols_used for d in without.decisions)


# Lost DCI and HARQ-ACK ------------------------------------------------------------------

# Other lost messages --------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["wide report", "narrow report"])
def test_lost_report_acts_like_a_missing_measurement(h1, configs, road, policies, kind):
    """The same slots are lost in the simulation without messages, which has its own code."""
    radio = with_period(h1.radio, 80)
    lost = set()

    class Noted(MessageLoop):
        def report(self, slot, kind, beams, measured, on_request=True):
            result = super().report(slot, kind, beams, measured, on_request)
            if len(result.beams) == 0:
                lost.add(slot)
            return result
    loop = message_loop(configs, radio, 3, loop_class=Noted, faults=Faults({kind: 0.3}))
    run = run_policy(radio, policies["P0"], road, messages=loop)
    other = run_policy(radio, policies["P0"], road, lost=frozenset(lost))
    assert len(lost) == loop.missed[kind] > 10
    assert [(d.beam_id, d.apply_slot) for d in run.decisions] == [
        (d.beam_id, d.apply_slot) for d in other.decisions]
    assert summarize(radio, run).regret == summarize(radio, other).regret


@pytest.mark.parametrize("kind", ["observation", "forecast"])
def test_lost_forecast_is_a_missed_deadline(h1, configs, road, policies, tracker, kind):
    radio = with_period(h1.radio, 160)
    loop = message_loop(configs, radio, 3, faults=Faults({kind: 0.2}))
    run = run_policy(radio, policies["P1"], road, messages=loop, predictor=tracker(radio))
    reasons = [d.reason for d in run.decisions]
    assert set(reasons) == {"KEEP", "DIRECT", "LATE"}
    assert 0.1 < reasons.count("LATE") / len(reasons) < 0.3


def test_lost_decision_keeps_the_beam(h1, configs, policies):
    """Decision 13 is that of slot 1920."""
    loop, changes = change_of_beam(h1, configs, policies, kind="decision", numbers=(13,))
    assert changes[1] == (2560, 2582) and loop.failed_switches == 1
    assert loop.sent["beam DCI"] == 1


@pytest.mark.parametrize("name", ["P0", "P0-SSB", "P1"])
def test_all_faults_at_once(h1, configs, policies, tracker, name):
    """No decision is missing, and both sides never differ without knowing it.

    The loop stops with an error if device and base station use different beams although no
    message was lost.
    """
    radio = with_period(h1.radio, 160 if name == "P1" else 20)
    rates = dict.fromkeys(MESSAGE_KINDS, 0.15)
    failed, missed = 0, Counter()
    for seed in range(3, 7):
        road = make_trajectory(h1.radio, h1.scenario, seed)
        loop = message_loop(configs, radio, seed, faults=Faults(rates, rates))
        run = run_policy(radio, policies[name], road, messages=loop, predictor=tracker(radio))
        assert np.all(np.diff([d.decided_slot for d in run.decisions]) == 160)
        failed, missed = failed + loop.failed_switches, missed + loop.missed
    assert failed > 0
    for kind in ("wide report", "decision", "beam DCI", "HARQ-ACK", "activation"):
        assert missed[kind] > 0


def test_every_damaged_message_is_noticed(h1, configs, policies):
    """One wrong bit in each message of a kind: none of them is used.

    Only the first search arrives, as it belongs to the setup of the connection.
    """
    for kind, arrived in (("wide report", 1), ("report request", 2), ("beam DCI", 0),
                          ("decision", 0)):
        radio = without_error(h1.radio, 80)
        loop = message_loop(configs, radio, faults=Faults(damaged={kind: 1.0}))
        run = run_policy(radio, policies["P0"], jump(26, 33), messages=loop)
        changes = {d.apply_slot - d.decided_slot for d in run.decisions if d.reason == "DIRECT"}
        assert loop.sent[kind] - loop.missed[kind] == arrived and loop.missed[kind] > 0
        assert changes <= {22 + 160}  # ordered, but never in use within its interval


# Setup ----------------------------------------------------------------------------------

def test_ciphering_state_comes_from_the_messages(h1, configs, policies):
    options = load_device_options(configs / "device" / "main.yaml")
    assert message_loop(configs, h1.radio).policy(policies["P0"]).ciphering
    loop = message_loop(configs, h1.radio, options=replace(options, ciphering="nea0"))
    assert not loop.policy(policies["P0"]).ciphering


def test_unsupported_settings_are_refused(h1, configs, policies):
    with pytest.raises(ValueError, match="4 of 8"):
        message_loop(configs, with_period(h1.radio, 80, search="exhaustive"))
    with pytest.raises(ValueError, match="extended"):
        message_loop(configs, h1.radio).policy(replace(policies["P1"], setting="extended"))
    with pytest.raises(MessageError, match="refused"):
        message_loop(configs, h1.radio, capability=replace(DEVICE, reported_beams=2))
    for wrong in ({"other": 0.1}, {"decision": 1.1}):
        with pytest.raises(ValueError, match="fault"):
            Faults(wrong)


# Messages that are complete, and still cannot be used -----------------------------------

def started(h1, configs, **values):
    loop = message_loop(configs, h1.radio, **values)
    loop.start(24, 0)
    return loop


def test_device_refuses_a_dci_that_it_cannot_obey(h1, configs, signalling):
    """The parity bits are right, so only the content shows the mistake."""
    loop, blocks = started(h1, configs), h1.radio.carrier.resource_blocks
    wide = next(i for i, s in loop._device.setup.states.items() if s.resource is None)
    loop._device.activate(0, (24, wide))
    change = dci.beam_change(blocks, 0, harq_process=0, pucch_resource=0, harq_timing=0)

    def read(fields):
        sent = loop.code.encode_dci(signalling, blocks, "1_1", CONFIGURED, fields)
        return loop._air("beam DCI", sent, lambda m: loop._read_beam(0, m))
    assert read(change) == 24
    assert read({**change, "tci": 1}) is None          # a wide beam
    assert read({**change, "tci": 2}) is None          # only two states are active
    assert read({**change, "rv": 0}) is None           # data, which this loop does not send
    assert loop.missed["beam DCI"] == 3


def test_block_without_the_expected_element(h1, configs):
    class Empty(PythonMessages):
        decode_pdu = staticmethod(lambda direction, block: [])
    loop = started(h1, configs)
    loop.code = Empty
    content = mac.encode_failure(mac.BeamFailure(primary=True))
    assert loop._block("beam failure", "uplink", mac.BEAM_FAILURE, content,
                       mac.decode_failure) is None
    assert loop.missed["beam failure"] == 1


def test_record_whose_values_contradict_each_other(h1, configs):
    """Each field is within its limits, and the record is not. It counts as not received."""
    loop, found = started(h1, configs), examples.decision()
    name, content = slot_command.record_content(found)
    content["apply_slot"] = content["decided_slot"] - 1
    assert loop._unit("decision", name, 0, content, slot_command.read_record) is None
    assert loop.missed["decision"] == 1


def test_dci_is_never_sent_in_the_uplink(h1, configs):
    with pytest.raises(MessageError, match="cannot execute"):
        started(h1, configs)._transmit(4, 24, Message(b"\x80", 1))

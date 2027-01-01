#!/usr/bin/env python3
# Author: Rajib Dash
"""Closed loop through messages (M1.12).

Without this module, the simulation passes values from one part to the next. With it, each value
travels as the message that a network would send: RRC, DCI, MAC CE, and beam reports over the air,
and the messages of signalling/units/internal.py between the units. The base station and the device
then know only what they have received.

Without faults, every decision is the same as without messages. With faults, a message is lost,
or arrives with one wrong bit, which the receiver must notice. Reactions:

    beam report, or its request   the sample is missing (CC11)
    observation or forecast       no new forecast, so the older one is used, or the beam is kept
    decision                      the beam is kept
    DCI or HARQ-ACK               sent again on the old beam, then on the new one (CC10)
    activation of beams           sent again. Until it is confirmed, no beam is changed
    still on different beams      the device reports a beam failure at the next search

An assert in this module marks a mistake in our own code, and never an error that can arrive in
a message. Those are refused in every build.

Faults are off in all results of v1.0: the specification has no rate for them yet.
"""
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import numpy as np

from .. import config, seeds
from ..observations import BeamReport
from ..observations.measurement import NARROW, WIDE
from ..policies.beams import neighbour_beams
from ..policies.predicted import PredictedState
from ..radio import codebook
from ..records import RecordError
from ..signalling.bits import Message, MessageError, attach_crc, check_crc, from_number, number
from ..signalling.l1 import beam_report, dci
from ..signalling.l2 import mac
from ..signalling.l3 import connection, device_setup, uper
from ..signalling.units import internal, network, slot_command
from ..timing import slots

DEVICE, CONTEXT, CONFIGURED = 0x4601, 1, 0x4602  # C-RNTI, context, and CS-RNTI of the one user
ATTEMPTS = 3            # of a DCI or MAC CE, as in CC10
CE_APPLICATION_MS = 3   # from the HARQ-ACK of a MAC CE to its use (TS 38.321 and TS 38.214)
END = 1 << 62
MESSAGE_KINDS = (WIDE, NARROW, "report request", "observation", "forecast", "decision", "beam DCI",
         "HARQ-ACK", "activation", "beam failure")


@dataclass(frozen=True)
class Faults:
    """Share of each of MESSAGE_KINDS that does not arrive. Errors are independent."""

    lost: dict[str, float] = field(default_factory=dict)
    damaged: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        for rates in (self.lost, self.damaged):
            known = rates.keys() <= set(MESSAGE_KINDS)
            if not known or not all(0 <= r <= 1 for r in rates.values()):
                raise ValueError("a fault has an unknown kind, or its share is not from 0 to 1")


class PythonMessages:
    """The Python messages under the names of native.BeamMessages."""

    encode_reports = staticmethod(lambda r, n: beam_report.protect(beam_report.encode(r, n)))
    decode_reports = staticmethod(
        lambda m, n, sizes: beam_report.decode(beam_report.unprotect(m), n, sizes))
    encode_dci = staticmethod(dci.encode)
    decode_dci = staticmethod(dci.decode)
    encode_activation = staticmethod(mac.encode_activation)
    decode_activation = staticmethod(mac.decode_activation)
    encode_failure = staticmethod(mac.encode_failure)
    decode_failure = staticmethod(mac.decode_failure)
    encode_pdu = staticmethod(mac.encode_pdu)
    decode_pdu = staticmethod(mac.decode_pdu)
    encode_rrc = staticmethod(uper.encode_message)
    decode_rrc = staticmethod(uper.decode_message)
    encode_internal = staticmethod(internal.encode)
    decode_internal = staticmethod(internal.decode)
    check_slot = staticmethod(slot_command.check_slot)
    beam_control = staticmethod(slot_command.beam_control)
    ciphering = staticmethod(network.Ciphering)

    @staticmethod
    def read_setup(data):
        return device_setup.read(uper.decode_message("DL-DCCH-Message", data))


@dataclass
class _Device:
    """What the device knows. It changes only through messages that it has received."""

    setup: device_setup.DeviceSetup
    beam: int
    # First slot and TCI states of the codepoints, in the order of time
    active: list[tuple[int, tuple[int, ...]]]
    ordered: int = -1       # beam of a DCI that is not in use yet
    ordered_slot: int = -1

    def at(self, slot):
        """Move on to a slot, and return the beam in use."""
        if self.ordered != -1 and slot >= self.ordered_slot:
            self.beam, self.ordered = self.ordered, -1
        return self.beam

    def states(self, slot):
        """TCI states that a DCI in this slot selects from."""
        return next(s for first, s in reversed(self.active) if first <= slot)

    def activate(self, first, states):
        """Use a list from this slot on. It replaces one for the same slot."""
        others = [a for a in self.active if a[0] != first]
        self.active = sorted([*others, (first, states)])[-12:]


class MessageLoop:
    """Carries everything between the measurement, the policy, and the radio unit of one user."""

    def __init__(self, radio: config.Radio, options: config.DeviceOptions,
                 signalling: config.Signalling, capability: connection.DeviceCapability,
                 seed: int, *, faults: Faults | None = None, messages: Any = PythonMessages):
        if radio.measurement.search != "hierarchical" or radio.measurement.report_all:
            raise ValueError("a report holds 4 of 8 beams, so only this search has messages")
        self.radio, self.signalling, self.faults = radio, signalling, faults or Faults()
        self.code = messages
        self.sent: Counter[str] = Counter()     # messages by kind, also repeated ones
        self.missed: Counter[str] = Counter()   # of them, those that did not arrive
        self.early_switches = 0                 # see _prepare
        self.failed_switches = 0
        self.apart_slots = 0                    # device and base station on different beams
        self._rng = seeds.generator(seed, "signalling/faults")
        self._running = False                   # the setup is repeated by RLC until it arrives
        self._sequence = 0
        self._apart_since: int | None = None
        # Slots in which the base station does not know the active beams of the device
        self._unsure = (END, END)
        self._ciphering = messages.ciphering()
        self._device = _Device(self._set_up(options, capability), -1, [])

    # Transport --------------------------------------------------------------------------

    def _through(self, kind, size):
        """Result of one transmission: the wrong bit, None if there is none, or "lost"."""
        self.sent[kind] += 1
        if not self._running:
            return None
        lost, damaged = (f.get(kind, 0.0) for f in (self.faults.lost, self.faults.damaged))
        if lost == damaged == 0:
            return None
        chance = self._rng.random()
        if chance < lost:
            return "lost"
        return int(self._rng.integers(size)) if chance < lost + damaged else None

    def _air(self, kind, message: Message, decode: Callable[[Message], Any]):
        """Content of a message with parity bits that the other side has received, or None."""
        fault = self._through(kind, message.bits)
        if fault != "lost":
            if fault is not None:
                message = from_number(number(message) ^ 1 << fault, message.bits)
            try:
                return decode(message)
            except MessageError:
                pass
        self.missed[kind] += 1
        return None

    def _unit(self, kind, name, slot, content, read: Callable = lambda message: message):
        """The same for a message between two units of the base station."""
        data = self.code.encode_internal(name, slot, content, self._sequence)
        self._sequence = (self._sequence + 1) % (1 << 32)
        fault = self._through(kind, 8 * len(data))
        if fault != "lost":
            if fault is not None:
                changed = bytearray(data)
                changed[fault // 8] ^= 1 << fault % 8
                data = bytes(changed)
            try:
                return read(self.code.decode_internal(data))
            except (MessageError, RecordError):  # also values that contradict each other
                pass
        self.missed[kind] += 1
        return None

    def _rrc(self, name, value):
        return self.code.decode_rrc(name, self.code.encode_rrc(name, value))

    # Setup ------------------------------------------------------------------------------

    def _set_up(self, options, capability):
        """Capability, context, setup, and security, over all units (S1, S2, S8, S17, S23)."""
        request = self._unit("setup", "ContextRequest", 0, {
            "context": CONTEXT,
            "capability": self.code.encode_rrc("UL-DCCH-Message", capability.message()),
            "bearers": [{"bearer": 1, "priority": 20, "delay_budget_ms": 10, "loss_exponent": 5,
                         "guaranteed_kbps": 0}], "flows": [{"flow": 1, "bearer": 1}]})
        answer = self._unit("setup", "ContextAnswer", 0, network.answer_context(
            self.radio, options, self.signalling, request.content, DEVICE))
        setup = self.code.read_setup(self.code.encode_rrc(
            "DL-DCCH-Message", network.device_message(answer.content, 1)))
        command = self._rrc("DL-DCCH-Message", connection.security_command(
            options.ciphering, options.integrity, 2))
        done = self._rrc("UL-DCCH-Message", connection.security_answer(2))
        wanted = self._unit("setup", "BearerSecurity", 0, {"context": CONTEXT, "bearers": [
            {"bearer": 1, "cipher": internal.CIPHERS.index(options.ciphering),
             "wish": internal.WISHES.index("PREFERRED")}]}).content
        used = self._unit("setup", "BearerSecurityResult", 0,
                          network.answer_security(wanted)).content
        state = self._unit("setup", "CipheringState", 0,
                           network.ciphering_state(wanted, used, command, done))
        self._ciphering.update(state.sequence, state.content["bearers"])
        return setup

    def policy(self, policy: config.Policy):
        """Policy with the ciphering state that the DU has received (I15)."""
        if policy.setting != "main":
            raise ValueError("the setup of the device has no measurement for the extended setting")
        return replace(policy, ciphering=self._ciphering.active([1]))

    def start(self, beam: int, slot: int):
        """The user is connected on a beam. From now on, messages can be lost."""
        self._device.beam = beam
        beams = tuple(int(b) for b in neighbour_beams(self.radio, beam))
        self._device.active = [(slot, beams)]
        self._running = True

    # Measurement ------------------------------------------------------------------------

    def report(self, slot, kind, beams, measured, on_request=True):
        """BeamReport of the base station for what the device has measured, strongest first.

        beams are numbers of wide beams, or narrow beam IDs under one wide beam. The values come
        straight from the measurement, so that the device and not the simulator rounds them.
        """
        if self._apart_since is not None:
            return BeamReport.lost(slot)  # the base station listens on another beam
        plan: Any = self._device.setup.wide_report  # of P0-SSB, every 20 ms
        if on_request:
            plan = self._request(None if kind == WIDE else
                                 int(codebook.wide_beam_of(self.radio.array, beams[0])))
            if plan is None:
                return BeamReport.lost(slot)
        resources, number = plan.resources, plan.reported
        place = [resources.index(int(b)) for b in beams[:number]]
        sent = beam_report.from_values(place, measured[:number], beam_report.RSRP)
        bits = self.code.encode_reports([sent], len(resources))
        received = self._air(kind, bits, lambda m: self.code.decode_reports(
            m, len(resources), [number]))
        if received is None:
            return BeamReport.lost(slot)
        return BeamReport(slot, np.array([resources[i] for i in received[0].resources]),
                          np.array(beam_report.values(received[0], beam_report.RSRP)))

    def _request(self, wide):
        """Round that the device reads from an uplink grant without data (S18).

        wide is the beam whose narrow beams are measured, or None for the wide beams.
        """
        blocks, rounds = self.radio.carrier.resource_blocks, self._device.setup.rounds
        # The base station has written these rounds itself, so it knows their numbers
        wanted = (tuple(range(self.radio.array.wide_beams)) if wide is None else
                  tuple(int(b) for b in codebook.narrow_beams(self.radio.array, wide)))
        signal = "ssb" if wide is None else "csi-rs"
        request = next(n for n, r in rounds.items() if (r.signal, r.resources) == (signal, wanted))
        fields = {**dict.fromkeys(dci.FIELDS["0_1"][1:], 0), "csi_request": request}
        bits = self.code.encode_dci(self.signalling, blocks, "0_1", DEVICE, fields)
        received = self._air("report request", bits, lambda m: self.code.decode_dci(
            self.signalling, blocks, "0_1", DEVICE, m))
        return received and rounds[received["csi_request"]]

    # Policy -----------------------------------------------------------------------------

    def observation(self, record):
        """The observation, as the predictor receives it, or None."""
        name, content = slot_command.record_content(record)
        return self._unit("observation", name, record.t_slot, content, slot_command.read_record)

    def forecasts(self, records):
        """Forecasts that the policy receives. Without the first one, the second has no use."""
        found = []
        for record in records:
            name, content = slot_command.record_content(record)
            received = self._unit("forecast", name, record.created_slot, content,
                                  slot_command.read_record)
            if received is None:
                break
            found.append(received)
        return tuple(found)

    # Beam change ------------------------------------------------------------------------

    def begin(self, slot, beam, searching):
        """Before the measurements of a slot. beam is the one that the base station uses."""
        device = self._device.at(slot)
        assert device == beam or self._apart_since is not None, "they differ without a lost message"
        if device == beam and self._device.ordered == -1:
            self._together(slot)
        elif self._apart_since is not None and searching:
            # The device has lost its beam, and answers on the one that it finds (S7)
            content = self.code.encode_failure(mac.BeamFailure(primary=True))
            if self._block("beam failure", "uplink", mac.BEAM_FAILURE, content,
                           self.code.decode_failure) is not None:
                self._device.beam, self._device.ordered = beam, -1
                self._together(slot)

    def _together(self, slot):
        if self._apart_since is not None:
            self.apart_slots += max(slot - self._apart_since, 0)
            self._apart_since = None

    def execute(self, slot, before, decision, state):
        """Carry out a decision. Returns it with the slot in which it takes effect, and the state.

        before is the state at the start of the decision. A beam change that fails is taken back:
        the base station goes on with the old beam, and the next measurement decides again.
        """
        name, content = slot_command.record_content(decision)
        received = self._unit("decision", name, slot, content, slot_command.read_record)
        switch = before.pending == -1 and state.pending != -1
        if received is not None:
            decision = received
            table = (self.radio.switching.conventional if decision.policy in slots.CONVENTIONAL
                     else self.radio.switching.predicted)
            order = decision.apply_slot - (table.use_slot - table.dci_slot)
            state = self._activate_ordered(order - 1, before, state)
            if not switch:
                return decision, state
            own_list = isinstance(state, PredictedState) and bool(state.ordered or state.active)
            used = self._switch(order, before.beam, decision, not own_list)
            if used is not None:
                return (replace(decision, apply_slot=used),
                        replace(state, pending_slot=used))
        elif isinstance(state, PredictedState) and isinstance(before, PredictedState):
            state = replace(state, ordered=tuple(o for o in state.ordered if o in before.ordered))
        if switch:
            self.failed_switches += 1
            interval = round(self.radio.decision_interval_ms / self.radio.carrier.slot_ms)
            decision = replace(decision, apply_slot=decision.apply_slot + interval)
            state = replace(state, pending=-1, pending_slot=-1)
        return decision, state

    def _activate_ordered(self, slot, before, state):
        """Send the next set of active beams of P1 (S5). A set that fails is not ordered."""
        if not isinstance(state, PredictedState):
            return state
        for entry in state.ordered:
            if entry not in before.ordered and not self._activate(slot, *entry):
                state = replace(state, ordered=tuple(o for o in state.ordered if o != entry))
        return state

    def _switch(self, order, old, decision, neighbours):
        """First slot with the new beam, or None. The order of the attempts is that of CC10.

        It is never earlier than planned. For a beam that was not active, the plan of the
        specification can be up to 4 slots later than the slots of the messages.
        """
        new, blocks = decision.beam_id, self.radio.carrier.resource_blocks
        order = self._prepare(order, decision)
        if order is None:
            return None
        codepoint = self._device.states(order).index(new)
        fields = dci.beam_change(blocks, codepoint, harq_process=0, pucch_resource=0,
                                 harq_timing=0)
        for beam in (old, old, new):
            bits = self.code.encode_dci(self.signalling, blocks, "1_1", CONFIGURED, fields)
            bits = self._transmit(order, beam, bits)
            ack = slots.ack_slot(self.radio, order)
            use = max(slots.use_slot(self.radio, ack), decision.apply_slot)
            heard = None
            if self._device.at(order) == beam:
                heard = self._air("beam DCI", bits, partial(self._read_beam, order))
            else:
                self.sent["beam DCI"] += 1
                self.missed["beam DCI"] += 1
            if heard is not None:
                self._obey(use, heard)
                if self._acknowledged(ack):
                    self._together(use)  # the base station uses the new beam as well
                    if neighbours:
                        self._later_neighbours(use, new)
                    return use
            order = self._next_order(ack)
        return None

    def _read_beam(self, slot, message):
        """Beam that the device reads from a DCI. It refuses one that it cannot carry out."""
        blocks, device = self.radio.carrier.resource_blocks, self._device
        fields = self.code.decode_dci(self.signalling, blocks, "1_1", CONFIGURED, message)
        codepoints = device.states(slot)
        if not dci.is_beam_change(blocks, fields) or fields["tci"] >= len(codepoints):
            raise MessageError("the DCI does not select an active beam")
        beam = device.setup.states[codepoints[fields["tci"]]].resource
        if beam is None:
            raise MessageError("this state is a wide beam")
        return beam

    def _obey(self, use, beam):
        """The device changes its beam after its HARQ-ACK, also if that one is lost."""
        device = self._device
        if beam == device.beam:
            device.ordered = -1  # also takes back an order that is not in use yet
        elif beam != device.ordered:
            device.ordered, device.ordered_slot = beam, use
            self._apart_since = use  # until the base station uses the beam as well

    def _next_order(self, ack):
        """First slot for a DCI after a HARQ-ACK that did not arrive."""
        return self._control_slot(ack + 1 + self.radio.processing.advance_slots)

    def _control_slot(self, slot):
        """First slot from this one on that has downlink symbols for a DCI."""
        while slots.slot_kind(self.radio.carrier, slot) == "uplink":
            slot += 1
        return slot

    def _acknowledged(self, slot):
        """HARQ-ACK: one bit without parity bits. A wrong bit reads as: not received."""
        if self._through("HARQ-ACK", 1) is not None:
            self.missed["HARQ-ACK"] += 1
            return False
        report = {"device": DEVICE, "kind": internal.REPORTS.index("HARQ-ACK"),
                  "content": Message(b"\x80", 1)}
        received = self.code.decode_internal(self.code.encode_internal(
            "UplinkResult", slot, {"reports": [report], "blocks": [], "sounding": []}))
        return number(received.content["reports"][0]["content"]) == 1

    def _transmit(self, slot, beam, bits):
        """DCI on its way from the MAC to the radio unit (S20, S9), and the bits it sends."""
        command = {"allocations": [{
            "channel": internal.CHANNELS.index("PDCCH"), "device": DEVICE, "wide": 0,
            "beam": beam, "first_symbol": 0, "symbols": 1, "first_block": 0, "blocks": 48,
            "mcs": 0, "harq_process": 0, "redundancy": 0, "payload": 0}],
            "payloads": [{"content": bits}]}
        command = self.code.decode_internal(
            self.code.encode_internal("SlotCommand", slot, command)).content
        if self.code.check_slot(self.radio.carrier, slot, command) != slot_command.OK:
            raise MessageError("the radio cannot execute this slot command")
        control = self.code.decode_internal(self.code.encode_internal(
            "BeamControl", slot, self.code.beam_control(command))).content
        assert [s["beam"] for s in control["sections"]] == [beam]
        return command["payloads"][0]["content"]

    # Active beams -----------------------------------------------------------------------

    def _prepare(self, order, decision):
        """Slot for the DCI, once the new beam has a codepoint that both sides know, or None.

        The policies take the neighbours of a beam as active as soon as it is in use. In truth,
        they need an activation of their own. If it is not finished, it is sent here, and
        early_switches counts how often the policy relies on this.
        """
        extra = round(self.radio.switching.inactive_extra_ms / self.radio.carrier.slot_ms)
        unsure = self._unsure[0] <= order < self._unsure[1]
        if not unsure and decision.beam_id in self._device.states(order):
            return order
        active = [int(b) for b in decision.active_beams if b != -1]
        beams = [decision.beam_id, *(b for b in active if b != decision.beam_id)][:8]
        planned = decision.beam_id not in active  # apply_slot includes the activation
        if not self._activate(order - 1 - (extra if planned else 0), order, tuple(beams)):
            return None
        if unsure:  # a repeated list needs no new synchronization, but is applied later
            order = self._control_slot(
                order + round(CE_APPLICATION_MS / self.radio.carrier.slot_ms))
        elif not planned:
            self.early_switches += 1
        return order

    def _later_neighbours(self, use, beam):
        """After a change, P0 activates the neighbours of the new beam."""
        extra = round(self.radio.switching.inactive_extra_ms / self.radio.carrier.slot_ms)
        beams = tuple(int(b) for b in neighbour_beams(self.radio, beam))
        self._activate(use, use + extra, beams)

    def _activate(self, slot, first, beams):
        """Send a list of active beams, used from slot first on. True if it is confirmed."""
        unsure = self._unsure[0] < END and self._unsure[1] == END
        if not unsure and self._device.states(first) == self._device.active[-1][1] == beams:
            return True  # the device has this list already
        content = self.code.encode_activation(
            mac.Activation(0, 0, 0, tuple((b, None) for b in beams)))
        for _ in range(ATTEMPTS):
            if self._apart_since is not None:
                break  # the device listens on another beam
            received = self._block("activation", "downlink", mac.TCI_ACTIVATION, content,
                                   self.code.decode_activation)
            if received is not None:
                states = tuple(joint for joint, _ in received.states)
                self._device.activate(first, states)
                if self._acknowledged(slot):
                    if unsure:  # from first on, both sides know the same list
                        self._unsure = (self._unsure[0], max(self._unsure[0], first))
                    return True
                self._unsure, unsure = (min(self._unsure[0], first) if unsure else first, END), True
        return False

    def _block(self, kind, direction, channel, content, decode):
        """Control element in a transport block with its parity bits."""
        block = self.code.encode_pdu(direction, [mac.Element(channel, content)], 32)

        def read(message):
            for element in self.code.decode_pdu(direction, check_crc("24A", message).data):
                if element.number == channel:
                    return decode(element.content)
            raise MessageError("the element is missing")
        return self._air(kind, attach_crc("24A", Message(block, 8 * len(block))), read)

    # Management -------------------------------------------------------------------------

    def finish(self, decisions):
        """Counters that management receives for a run (S25)."""
        last = decisions[-1].decided_slot + 1
        report = self._unit("counters", "CounterReport", last, network.count_decisions(
            decisions, decisions[0].decided_slot, last)).content
        return {internal.COUNTERS[c["counter"]]: c["value"] for c in report["counters"]}

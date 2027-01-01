#!/usr/bin/env python3
# Author: Rajib Dash
"""Use of the messages between network units: F1, E1, O1, and the ciphering state (M1.11).

Messages from outside can make the policy more careful, but never less. A limit can be tightened,
the AI can be switched off, and a ciphering state that is missing, old, or contradicting counts
as off. cpp/src/messages/units/network.cpp holds the parts that the DU needs in the decision path.
"""
import hashlib
from collections.abc import Iterable
from dataclasses import replace

from ... import config
from ...records import BeamDecision
from ..l2 import mac
from ..l3 import uper
from ..l3.connection import DeviceCapability, is_ciphered
from ..l3.device_setup import follow, read, reconfiguration
from .internal import CIPHERS, COUNTERS, MODEL_COMMANDS, REFUSALS, U32, WISHES, require


def _unique(entries, name):
    require(len({e[name] for e in entries}) == len(entries), f"a {name} is listed twice")


# Context of a device (I1, I2) -----------------------------------------------------------

def answer_context(radio: config.Radio, options: config.DeviceOptions,
                   signalling: config.Signalling, request: dict, device: int):
    """ContextAnswer of the DU. It builds the radio part of the setup, as in F1.

    The setup is refused if the device cannot do what it asks for. Otherwise the device would
    reject it, and lose its connection.
    """
    bearers, flows = request["bearers"], request["flows"]
    _unique(bearers, "bearer")
    _unique(flows, "flow")
    require({f["bearer"] for f in flows} == {b["bearer"] for b in bearers},
            "each bearer needs a flow, and each flow a bearer")
    capability = DeviceCapability.read(
        uper.decode_message("UL-DCCH-Message", request["capability"]))
    message = reconfiguration(radio, options, signalling)
    answer = {"context": request["context"], "device": 0,
              "refusal": REFUSALS.index("CAPABILITY"), "cell_group": b""}
    if capability.gaps(read(message), mac.MAX_CODEPOINTS):
        return answer
    group = follow(message, "message", "c1", "rrcReconfiguration", "criticalExtensions",
                   "rrcReconfiguration", "nonCriticalExtension", "masterCellGroup")
    return {**answer, "device": device, "refusal": REFUSALS.index("NONE"),
            "cell_group": uper.encode("CellGroupConfig", group)}


def device_message(answer: dict, transaction: int):
    """RRCReconfiguration that the CU sends, with the cell group of the DU unchanged."""
    require(REFUSALS[answer["refusal"]] == "NONE" and answer["device"] > 0,
            "the DU has refused the device")
    group = uper.decode("CellGroupConfig", answer["cell_group"])
    return {"message": ("c1", ("rrcReconfiguration", {
        "rrc-TransactionIdentifier": transaction,
        "criticalExtensions": ("rrcReconfiguration", {
            "nonCriticalExtension": {"masterCellGroup": group}})}))}


# Ciphering (I3, I15) --------------------------------------------------------------------

def answer_security(request: dict):
    """BearerSecurityResult of the user plane. A bearer that must be ciphered fails without it."""
    _unique(request["bearers"], "bearer")
    bearers = []
    for b in request["bearers"]:
        wish = WISHES[b["wish"]]
        ciphered = wish != "NOT_NEEDED" and CIPHERS[b["cipher"]] != "nea0"
        bearers.append({"bearer": b["bearer"], "ciphered": int(ciphered),
                        "accepted": int(ciphered or wish != "REQUIRED")})
    return {"context": request["context"], "bearers": bearers}


def ciphering_state(request: dict, result: dict, command, answer):
    """CipheringState (I15) for the DU, from everything that the CU knows.

    A bearer counts as ciphered only if the device has confirmed the algorithm (RRC), and the
    user plane uses the same one (E1).
    """
    require(request["context"] == result["context"], "the answer belongs to another device")
    _unique(request["bearers"], "bearer")
    _unique(result["bearers"], "bearer")
    confirmed = is_ciphered(command, answer)
    algorithm = follow(command, "message", "c1", "securityModeCommand", "criticalExtensions",
                       "securityModeCommand", "securityConfigSMC", "securityAlgorithmConfig",
                       "cipheringAlgorithm") if confirmed else None
    used = {b["bearer"] for b in request["bearers"] if CIPHERS[b["cipher"]] == algorithm}
    return {"context": request["context"], "bearers": [
        {"bearer": b["bearer"], "ciphered": int(confirmed and b["bearer"] in used
                                                and b["accepted"] == b["ciphered"] == 1)}
        for b in result["bearers"]]}


class Ciphering:
    """Ciphering state of one device in the DU. At the start, all bearers count as off."""

    def __init__(self):
        self._last: int | None = None  # sequence number of the newest message
        self._ciphered: frozenset[int] = frozenset()

    def update(self, sequence: int, bearers):
        """Use a CipheringState. False: it is not newer than the last one, and is ignored.

        A late message could otherwise switch ciphering on again in the view of the policy. The
        numbers start again after the largest one, so their distance decides.
        """
        require(type(sequence) is int and 0 <= sequence <= U32, "wrong sequence number")
        if self._last is not None and not 0 < (sequence - self._last) % (1 << 32) < 1 << 31:
            return False
        self._last, self._ciphered = sequence, frozenset()
        _unique(bearers, "bearer")  # after the state is off, as neither entry can be trusted
        self._ciphered = frozenset(b["bearer"] for b in bearers if b["ciphered"])
        return True

    def clear(self):
        """After a link failure: off until a newer message arrives."""
        self._ciphered = frozenset()

    def active(self, bearers: Iterable[int]):
        """True if all bearers that carry user data are ciphered. Without a bearer, it is off."""
        used = set(bearers)
        return bool(used) and used <= self._ciphered


# Limits, model, and counters (I16) ------------------------------------------------------

def apply_limits(policy: config.Policy, limits: dict, slot: int):
    """Policy with the secrecy limits of a PolicyLimits message, from first_slot to end_slot.

    Outside of this time, the configured policy holds. Looser limits than configured are refused,
    as they would weaken a guardrail (docs/ai-safety.md). The limits for sensing, probing, and
    power are carried, but no policy of v1.0 uses them (docs/architecture.md, decision rule).
    """
    require(limits["first_slot"] < limits["end_slot"], "the limits end before they start")
    now = policy.secrecy
    require(limits["max_outage"] <= now.max_outage and limits["min_rate"] >= now.min_rate,
            "the limits are looser than the configured ones")
    if not limits["first_slot"] <= slot < limits["end_slot"]:
        return policy
    return replace(policy, secrecy=replace(now, max_outage=limits["max_outage"],
                                           min_rate=limits["min_rate"]))


class ModelRegister:
    """Models that the DU may use. Only a person can switch a model on (docs/specs/policy.md)."""

    def __init__(self):
        self.active: bytes | None = None
        self._loaded: dict[bytes, bytes] = {}  # model and checksum, after the check
        self._used: list[bytes] = []           # released models, the newest one last

    def apply(self, command: dict, weights: bytes = b""):
        """Carry out a ModelCommand. After an error, nothing has changed."""
        name, model, checksum = (MODEL_COMMANDS[command["command"]], command["model_id"],
                                 command["sha256"])
        if name == "OFF":  # always possible, and for any model
            self.active = None
            return
        if name == "LOAD":
            require(hashlib.sha256(weights).digest() == checksum, "the weights were changed")
            require(self._loaded.get(model, checksum) == checksum,
                    "another model has the same name")
            self._loaded[model] = checksum
            return
        require(command["released"] == 1, "a person must release the model")
        require(self._loaded.get(model) == checksum, "this model was not loaded")
        if name == "ROLLBACK":
            require(model in self._used[:-1], "this model was not in use before")
            del self._used[self._used.index(model) + 1:]
        elif model not in self._used[-1:]:
            self._used = [m for m in self._used if m != model] + [model]
        self.active = model


def count_decisions(decisions: Iterable[BeamDecision], first_slot: int, end_slot: int):
    """CounterReport of the decisions from first_slot to before end_slot (S25).

    Only values that a live network knows. The true and false decisions of docs/kpis.md need the
    true channel, and are part of the evaluation. A switch is counted against the decision before
    it, also if that one was made before first_slot.
    """
    require(first_slot < end_slot, "the interval is empty")
    values = dict.fromkeys(COUNTERS, 0)
    beams: dict[int, int] = {}
    for d in sorted(decisions, key=lambda d: (d.trajectory_id, d.decided_slot)):
        before = beams.get(d.trajectory_id, d.beam_id)
        beams[d.trajectory_id] = d.beam_id
        if not first_slot <= d.decided_slot < end_slot:
            continue
        values["DECISIONS"] += 1
        values["SWITCHES"] += d.beam_id != before
        values["PAUSED"] += not d.data_sent
        values["MEASUREMENT_SYMBOLS"] += d.symbols_used
        values[f"REASON_{d.reason}"] += 1
    return {"first_slot": first_slot, "end_slot": end_slot, "counters": [
        {"counter": i, "value": values[name]} for i, name in enumerate(COUNTERS)]}


# Neighbour (S14) ------------------------------------------------------------------------

def neighbour_beams(plan: dict, slot: int):
    """Entries of a NeighbourBeams message that are in use in a slot. Both cells count alike."""
    offset = (slot - plan["first_slot"]) % (1 << 32)
    return [b for b in plan["beams"] if b["offset"] <= offset < b["offset"] + b["slots"]]

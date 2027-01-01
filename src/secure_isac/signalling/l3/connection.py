#!/usr/bin/env python3
# Author: Rajib Dash
"""RRC messages around the setup of a device (TS 38.331): S1, S23, and S24.

S1   UE capability: may the device do what the setup asks for?
S23  Security activation: the policy may send on a beam without a secrecy test only if the user
     data is ciphered.
S24  Re-establishment after a radio link failure. The beam history is of no use after it.
"""
from dataclasses import dataclass

from ...timing.slots import SYMBOLS
from ..bits import MessageError
from . import uper
from .device_setup import DeviceSetup, follow, require, size

BAND = 257  # 26.5 to 29.5 GHz
CAUSES = ("reconfigurationFailure", "handoverFailure", "otherFailure")


@dataclass(frozen=True)
class DeviceCapability:
    """What a device can do on the band of this study. 0 means: not supported."""

    reported_beams: int         # in one report without groups
    sinr_beams: int             # the same for L1-SINR
    periodic_report: bool
    aperiodic_report: bool
    joint_states: int           # TCI states that can be configured
    active_states: int          # TCI states that can be active at once
    beam_switch_symbols: int    # from a DCI to a CSI-RS on another beam
    application_symbols: int    # from the HARQ-ACK to the new beam
    beam_correspondence: bool   # uplink beam without a sweep

    def message(self, transaction: int = 0):
        """UECapabilityInformation as a value of UL-DCCH-Message."""
        mimo = {
            "tci-StatePDSCH": {},
            "maxNumberNonGroupBeamReporting": f"n{self.reported_beams}",
            "beamSwitchTiming": {"scs-120kHz": f"sym{self.beam_switch_symbols}"},
            "nonGroupSINR-reporting-r16": f"n{self.sinr_beams}",
            "unifiedJointTCI-r17": {"maxConfiguredJointTCI-r17": f"n{self.joint_states}",
                                    "maxActivatedTCIAcrossCC-r17": f"n{self.active_states}"},
            "unifiedJointTCI-multiMAC-CE-r17": {
                "minBeamApplicationTime-r17": f"n{self.application_symbols}",
                "maxNumMAC-CE-PerCC-r17": f"n{self.active_states}"}}
        for name, there in (("periodicBeamReport", self.periodic_report),
                            ("aperiodicBeamReport", self.aperiodic_report),
                            ("beamCorrespondenceWithoutUL-BeamSweeping",
                             self.beam_correspondence)):
            if there:
                mimo[name] = "supported"
        if not self.reported_beams:
            del mimo["maxNumberNonGroupBeamReporting"]
        if not self.sinr_beams:
            del mimo["nonGroupSINR-reporting-r16"]
        profiles = ("0x0000", "0x0001", "0x0002", "0x0003", "0x0004", "0x0006", "0x0101",
                    "0x0102", "0x0103", "0x0104")
        capability = {
            "accessStratumRelease": "rel17",
            "pdcp-Parameters": {
                "supportedROHC-Profiles": {f"profile{p}": False for p in profiles},
                "maxNumberROHC-ContextSessions": "cs2"},
            "phy-Parameters": {},
            "rf-Parameters": {"supportedBandListNR": [
                {"bandNR": BAND, "mimo-ParametersPerBand": mimo}]}}
        return _uplink("ueCapabilityInformation", transaction, {
            "ue-CapabilityRAT-ContainerList": [
                {"rat-Type": "nr",
                 "ue-CapabilityRAT-Container": uper.encode("UE-NR-Capability", capability)}]})

    @classmethod
    def read(cls, message):
        """Capability of a received UECapabilityInformation."""
        containers = follow(message, "message", "c1", "ueCapabilityInformation",
                            "criticalExtensions", "ueCapabilityInformation",
                            "ue-CapabilityRAT-ContainerList")
        content = [c["ue-CapabilityRAT-Container"] for c in containers if c["rat-Type"] == "nr"]
        require(len(content) == 1, "one capability for NR is needed")
        found = uper.decode_message("UE-NR-Capability", content[0])
        bands = [b for b in follow(found, "rf-Parameters", "supportedBandListNR")
                 if b["bandNR"] == BAND]
        require(len(bands) == 1, f"band {BAND} is not supported")
        mimo = bands[0].get("mimo-ParametersPerBand", {})
        joint = mimo.get("unifiedJointTCI-r17", {})
        several = mimo.get("unifiedJointTCI-multiMAC-CE-r17", {})

        def number(values, name):
            return size(values[name]) if name in values else 0
        return cls(
            reported_beams=number(mimo, "maxNumberNonGroupBeamReporting"),
            sinr_beams=number(mimo, "nonGroupSINR-reporting-r16"),
            periodic_report="periodicBeamReport" in mimo,
            aperiodic_report="aperiodicBeamReport" in mimo,
            joint_states=number(joint, "maxConfiguredJointTCI-r17"),
            # Without the second field, a MAC CE can activate one state only.
            active_states=min(number(joint, "maxActivatedTCIAcrossCC-r17"),
                              max(1, number(several, "maxNumMAC-CE-PerCC-r17"))),
            beam_switch_symbols=number(mimo.get("beamSwitchTiming", {}), "scs-120kHz"),
            application_symbols=number(several, "minBeamApplicationTime-r17"),
            beam_correspondence="beamCorrespondenceWithoutUL-BeamSweeping" in mimo)

    def gaps(self, setup: DeviceSetup, active_states: int):
        """What the device cannot do. Empty: the setup may be sent."""
        beam_rounds = [r for r in setup.rounds.values() if r.measured_after is not None]
        reported = max([setup.wide_report.reported, *(r.reported for r in setup.rounds.values())])
        wait = min((SYMBOLS * (r.measured_after or 0) for r in beam_rounds), default=0)
        return [text for missing, text in (
            (self.reported_beams < reported, f"{reported} beams in one report"),
            (not self.periodic_report, "periodic beam reports"),
            (bool(setup.rounds) and not self.aperiodic_report, "beam reports on request"),
            (self.joint_states < len(setup.states), f"{len(setup.states)} joint TCI states"),
            (self.active_states < active_states, f"{active_states} active TCI states"),
            (bool(beam_rounds) and not 0 < self.beam_switch_symbols <= wait,
             f"a CSI-RS on another beam {wait} symbols after the DCI"),
            (not 0 < self.application_symbols <= setup.application_symbols,
             f"a new beam {setup.application_symbols} symbols after the HARQ-ACK"),
        ) if missing]


def _uplink(name, transaction, content):
    return {"message": ("c1", (name, {"rrc-TransactionIdentifier": transaction,
                                      "criticalExtensions": (name, content)}))}


def reconfiguration_complete(transaction: int):
    """Answer of the device to its setup, with the number of the request."""
    return _uplink("rrcReconfigurationComplete", transaction, {})


def security_command(ciphering: str, integrity: str, transaction: int = 0):
    """SecurityModeCommand as a value of DL-DCCH-Message."""
    return {"message": ("c1", ("securityModeCommand", {
        "rrc-TransactionIdentifier": transaction,
        "criticalExtensions": ("securityModeCommand", {"securityConfigSMC": {
            "securityAlgorithmConfig": {"cipheringAlgorithm": ciphering,
                                        "integrityProtAlgorithm": integrity}}})}))}


def security_answer(transaction: int, accepted: bool = True):
    """Answer of the device. After a failure, the old state stays (TS 38.331, 5.3.4.3)."""
    return _uplink("securityModeComplete" if accepted else "securityModeFailure", transaction, {})


def is_ciphered(command, answer):
    """State after the exchange, for Policy.ciphering. Without a proof, it is off.

    NEA0 is the null algorithm: the exchange succeeds, but the data stays readable. The command
    selects the algorithm only. A data bearer may still switch ciphering off, which the CU knows
    (I15, built in M1.11).
    """
    try:
        sent = follow(command, "message", "c1", "securityModeCommand")
        algorithm = follow(sent, "criticalExtensions", "securityModeCommand", "securityConfigSMC",
                           "securityAlgorithmConfig", "cipheringAlgorithm")
        done = follow(answer, "message", "c1", "securityModeComplete")
    except (MessageError, TypeError):
        return False
    same = sent["rrc-TransactionIdentifier"] == done["rrc-TransactionIdentifier"]
    return same and algorithm in ("nea1", "nea2", "nea3")


def reestablishment_request(c_rnti: int, cell: int, proof: str, cause: str):
    """RRCReestablishmentRequest as a value of UL-CCCH-Message. proof is the ShortMAC-I."""
    return {"message": ("c1", ("rrcReestablishmentRequest", {"rrcReestablishmentRequest": {
        "ue-Identity": {"c-RNTI": c_rnti, "physCellId": cell, "shortMAC-I": proof},
        "reestablishmentCause": cause, "spare": "0"}}))}


def lost_connection(message):
    """Device that has lost its connection: C-RNTI, cell, proof, and cause.

    The receiver must check the proof before it drops the beam history of the device. Otherwise
    anyone could reset the forecast of another user.
    """
    request = follow(message, "message", "c1", "rrcReestablishmentRequest",
                     "rrcReestablishmentRequest")
    require(request["reestablishmentCause"] in CAUSES, "unknown cause")
    who = request["ue-Identity"]
    return who["c-RNTI"], who["physCellId"], who["shortMAC-I"], request["reestablishmentCause"]

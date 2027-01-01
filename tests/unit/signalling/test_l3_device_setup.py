#!/usr/bin/env python3
# Author: Rajib Dash
"""Setup of a device from RRC messages alone (M1.9)."""
import copy
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.radio import codebook
from secure_isac.signalling.bits import MessageError
from secure_isac.signalling.l1 import beam_report, dci
from secure_isac.signalling.l2 import mac
from secure_isac.signalling.l3 import connection, device_setup, uper
from tests.helpers.message_tools import DEVICE


@pytest.fixture(scope="module")
def message(h1, options, signalling):
    """The setup after a trip over the air as octets."""
    sent = device_setup.reconfiguration(h1.radio, options, signalling, 1)
    return uper.decode_message("DL-DCCH-Message", uper.encode_message("DL-DCCH-Message", sent))


@pytest.fixture(scope="module")
def setup(message):
    return device_setup.read(message)


def cell_of(message):
    """Part of the message with all settings of the cell."""
    return device_setup.follow(message, "message", "c1", "rrcReconfiguration",
                               "criticalExtensions", "rrcReconfiguration", "nonCriticalExtension",
                               "masterCellGroup", "spCellConfig", "spCellConfigDedicated")


def test_every_narrow_beam_is_linked_to_its_wide_beam(h1, setup):
    """S17: this link makes a beam known to the device (docs/specs/measurement.md)."""
    for beam in range(64):
        state = setup.states[beam]
        assert state.resource == beam
        assert state.ssb == state.path_loss == codebook.wide_beam_of(h1.radio.array, beam)
        assert state.tracking == setup.states[int(codebook.narrow_beams(
            h1.radio.array, state.ssb)[0])].tracking and len(state.tracking) == 4
    assert len({setup.states[b].tracking for b in range(64)}) == 8


def test_measurement_rounds(h1, setup):
    """S2: 8 wide beams, then the 8 narrow beams under the best one, and 4 beams per report."""
    first = setup.rounds[9]
    assert (first.signal, first.resources, first.reported) == ("ssb", tuple(range(8)), 4)
    for wide in range(8):
        r = setup.rounds[wide + 1]
        assert r.resources == tuple(codebook.narrow_beams(h1.radio.array, wide))
        assert (r.signal, r.reported) == ("csi-rs", 4)
        assert all(setup.states[s].ssb == wide for s in r.states)
        # The report arrives in slot 9 after the measurement in slot 0
        assert r.reported_after - r.measured_after == h1.radio.switching.report_slot == 9
        assert 14 * r.measured_after >= 48
    assert setup.wide_report == (tuple(range(8)), 4, 160, 4, 0)  # every 20 ms, in slot U
    assert setup.application_symbols == 28 and not setup.sleeps


def test_signals_are_in_slots_of_their_direction(h1, message, setup):
    """Tracking signals in downlink slots, SRS in uplink symbols, and never two at once."""
    pattern = h1.radio.carrier.tdd_pattern
    csi = cell_of(message)["csi-MeasConfig"][1]
    places = []
    for r in csi["nzp-CSI-RS-ResourceToAddModList"]:
        if "periodicityAndOffset" in r:
            name, slot = r["periodicityAndOffset"]
            assert name == "slots160" and pattern[slot % 5] == "D"
            places.append((slot, r["resourceMapping"]["firstOFDMSymbolInTimeDomain"]))
    assert len(set(places)) == len(places) == 32
    assert setup.sounding.period == 160 and len(set(setup.sounding.places)) == 16
    for slot, symbol in setup.sounding.places:
        assert pattern[slot % 5] == "U" and symbol >= 8 or pattern[slot % 5] == "S" \
            and symbol >= 12
    assert pattern[setup.wide_report.offset % 5] == "U"


def test_one_decision_with_nothing_but_messages(h1, signalling, setup):
    """RRC, DCI, report, MAC CE, and DCI again lead the device to the beam of the station."""
    wide, best = 2, 36
    request = dci.encode(signalling, 264, "0_1", 0x4601, {
        **{f: 0 for f in dci.FIELDS["0_1"] if f != "identifier"}, "csi_request": wide + 1})
    asked = dci.decode(signalling, 264, "0_1", 0x4601, request)["csi_request"]
    measured = setup.rounds[asked]

    # Device: measures the signals of the round, and reports the strongest ones by their index
    rsrp = {b: -90.0 - 3 * abs(b - best) for b in measured.resources}
    strongest = sorted(range(8), key=lambda i: -rsrp[measured.resources[i]])[:measured.reported]
    report = beam_report.from_values(strongest, [rsrp[measured.resources[i]] for i in strongest],
                                     beam_report.RSRP)
    sent = beam_report.encode([report], 8)
    # Station: index back to a beam ID, and that beam as the second active TCI state
    received = beam_report.decode(sent, 8, [measured.reported])[0]
    beam = measured.resources[received.resources[0]]
    assert beam == best
    element = mac.encode_activation(mac.Activation(0, 0, 0, ((34, None), (beam, None))))
    _, _, _, active = mac.decode_activation(element)
    assert setup.states[active[1][0]].resource == best


@pytest.mark.parametrize("change, text", [
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceToAddModList"].pop(), "CSI-RS 95 is not defined"),
    (lambda c: csi_of(c)["csi-ReportConfigToAddModList"].pop(0), "report 0 is not defined"),
    (lambda c: csi_of(c)["csi-ReportConfigToAddModList"].pop(), "periodic report"),
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceSetToAddModList"].pop(3), "is not for beams"),
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceSetToAddModList"].pop(8), "not a tracking signal"),
    (lambda c: csi_of(c)["csi-SSB-ResourceSetToAddModList"][0].update(
        {"csi-SSB-ResourceList": [0]}), "more beams than the set"),
    (lambda c: csi_of(c).update({"reportTriggerSize": 3}), "too short"),
    (lambda c: states_of(c).pop(), "TCI state 71 is not defined"),
    (lambda c: states_of(c).append(states_of(c)[0]), "used twice"),
    (lambda c: states_of(c)[0].pop("qcl-Type2"), "qcl-Type2 is missing"),
    (lambda c: states_of(c)[0]["qcl-Type1"].update({"qcl-Type": "typeB"}), "not valid"),
    (lambda c: states_of(c)[64]["qcl-Type2"].update({"referenceSignal": ("ssb", 5)}), "SSBs"),
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceToAddModList"][64].update(
        {"qcl-InfoPeriodicCSI-RS": 1}), "different sources"),
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceSetToAddModList"][0].update(
        {"aperiodicTriggeringOffset-r16": 5}), "Release 16"),
    (lambda c: csi_of(c)["nzp-CSI-RS-ResourceSetToAddModList"][8]["nzp-CSI-RS-Resources"].pop(),
     "two or four"),
    (lambda c: c["initialDownlinkBWP"]["pdsch-Config"][1].update({"beamAppTime-r17": "spare2"}),
     "spare"),
    (lambda c: srs_of(c)["srs-ResourceToAddModList"][0]["resourceType"][1].update(
        {"periodicityAndOffset-p": ("sl1", None)}), "every slot"),
    (lambda c: c.pop("mimoParam-r17"), "mimoParam-r17 is missing"),
    (lambda c: c.update({"csi-MeasConfig": ("release", None)}), "setup is needed"),
])
def test_message_with_a_gap_is_refused(message, change, text):
    wrong = copy.deepcopy(message)
    change(cell_of(wrong))
    with pytest.raises(MessageError, match=text):
        device_setup.read(wrong)


def csi_of(cell):
    return cell["csi-MeasConfig"][1]


def srs_of(cell):
    return cell["uplinkConfig"]["initialUplinkBWP"]["srs-Config"][1]


def states_of(cell):
    return cell["initialDownlinkBWP"]["pdsch-Config"][1]["dl-OrJointTCI-StateList-r17"][1][
        "dl-OrJointTCI-StateToAddModList-r17"]


def test_tracking_signals_that_refer_to_each_other_are_refused(message):
    """A chain without an SSB at its end must not loop."""
    wrong = copy.deepcopy(message)
    for r in csi_of(cell_of(wrong))["nzp-CSI-RS-ResourceToAddModList"][64:68]:
        r["qcl-InfoPeriodicCSI-RS"] = 2
    with pytest.raises(MessageError, match="needs an SSB"):
        device_setup.read(wrong)


@pytest.mark.parametrize("array", ["8x8", "32x2"])
def test_other_arrays(h1, options, signalling, array):
    columns, rows = map(int, array.split("x"))
    radio = replace(h1.radio, array=replace(h1.radio.array, columns=columns, rows=rows))
    sent = device_setup.reconfiguration(radio, options, signalling)
    data = uper.encode_message("DL-DCCH-Message", sent)
    setup = device_setup.read(uper.decode_message("DL-DCCH-Message", data))
    beams = np.concatenate([setup.rounds[w + 1].resources for w in range(8)])
    assert sorted(beams) == list(range(64))


# Capability, security, and re-establishment -------------------------------------------------



def over_the_air(name, value):
    return uper.decode_message(name, uper.encode_message(name, value))


@pytest.mark.parametrize("device", [DEVICE, replace(DEVICE, sinr_beams=0, reported_beams=2,
                                                    periodic_report=False, active_states=4,
                                                    beam_correspondence=False)])
def test_capability(device):
    """S1: the values come back from the octets."""
    received = over_the_air("UL-DCCH-Message", device.message(2))
    assert connection.DeviceCapability.read(received) == device


@pytest.mark.parametrize("change, gap", [
    ({}, None), ({"reported_beams": 2}, "4 beams"), ({"joint_states": 64}, "72 joint"),
    ({"active_states": 4}, "8 active"), ({"beam_switch_symbols": 224}, "56 symbols"),
    ({"application_symbols": 56}, "28 symbols"), ({"aperiodic_report": False}, "on request"),
    ({"periodic_report": False}, "periodic")])
def test_setup_must_fit_the_device(setup, change, gap):
    found = replace(DEVICE, **change).gaps(setup, active_states=8)
    assert len(found) == (gap is not None)
    assert gap is None or gap in found[0]


def test_ciphering_state():
    """S23: off without a proof, and NEA0 is no ciphering."""
    def state(algorithm, accepted=True, answer_to=1):
        return connection.is_ciphered(
            over_the_air("DL-DCCH-Message", connection.security_command(algorithm, "nia2", 1)),
            over_the_air("UL-DCCH-Message", connection.security_answer(answer_to, accepted)))
    assert state("nea1") and state("nea2") and state("nea3")
    assert not state("nea0") and not state("spare1")
    assert not state("nea2", accepted=False) and not state("nea2", answer_to=2)
    command = connection.security_command("nea2", "nia2")
    assert not connection.is_ciphered(command, None) and not connection.is_ciphered(None, command)


def test_reestablishment():
    """S24"""
    sent = connection.reestablishment_request(0x4601, 500, "01" * 8, "otherFailure")
    received = over_the_air("UL-CCCH-Message", sent)
    assert connection.lost_connection(received) == (0x4601, 500, "01" * 8, "otherFailure")
    sent = connection.reestablishment_request(1, 2, "01" * 8, "spare1")
    with pytest.raises(MessageError, match="cause"):
        connection.lost_connection(sent)


def test_answer_to_the_setup():
    data = uper.encode_message("UL-DCCH-Message", connection.reconfiguration_complete(1))
    assert data == bytes([0b0_0001_01_0, 0])  # c1, second message, transaction, first version


def test_settings_that_have_no_setup(h1, options, signalling):
    with pytest.raises(MessageError, match="CSI request"):
        device_setup.reconfiguration(h1.radio, options, replace(signalling, csi_request_bits=3))


def test_capability_without_sinr_reports():
    """A field that is missing reads as not supported, and not as an error."""
    sent = replace(DEVICE, sinr_beams=0, reported_beams=0, beam_correspondence=False)
    assert connection.DeviceCapability.read(sent.message()) == sent

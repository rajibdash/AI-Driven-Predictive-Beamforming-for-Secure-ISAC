# Author: Rajib Dash
"""Setup of a device by RRC (TS 38.331): S2, S15, S17, S21 of docs/signalling.md.

reconfiguration() writes what this study needs for its beams into one RRCReconfiguration. read()
is the side of the device: it knows nothing but the message, follows every number to the signal
behind it, and refuses a message with a gap.

Numbers in the message:

    NZP-CSI-RS-Resource  0 to 63    narrow beams, with the beam ID as the number
                         64 to 95   tracking signals, four for each wide beam
    NZP-CSI-RS-ResourceSet  0 to 7  narrow beams under each wide beam, for the second round
                         8 to 15    tracking signals of each wide beam
    TCI-State            0 to 63    narrow beams, with the beam ID as the number
                         64 to 71   wide beams, as the source of the signals above
    CSI request in a DCI 1 to 8     second round under wide beam 0 to 7
                         9          first round: report of the wide beams
"""
from dataclasses import dataclass
from typing import NamedTuple

from .. import config
from ..radio import codebook
from .bits import MessageError

NARROW = 64              # beam IDs
TRACKING_PER_BEAM = 4    # two symbols in each of two slots (TS 38.214, 5.1.6.1.1)
OFFSETS = (0, 1, 2, 3, 4, 16, 24)  # slots of aperiodicTriggeringOffset (TS 38.331)
SYMBOLS = 14
FIRST_SYMBOL = 4         # of the eight CSI-RS of a round. The symbols before are for control
TRACKING_SYMBOLS = (4, 8)
FIRST_TRACKING_SLOT = 40
FIRST_SRS_SLOT = 20


class State(NamedTuple):
    """TCI state: what a signal on this beam has in common with other signals."""

    ssb: int                   # wide beam at the end of the chain
    tracking: tuple[int, ...]  # CSI-RS for time and frequency tracking
    resource: int | None       # CSI-RS on the same beam. None: only the SSB
    path_loss: int             # SSB for the uplink power


class Round(NamedTuple):
    """Measurement that a DCI can request."""

    signal: str                # "csi-rs" or "ssb"
    resources: tuple[int, ...]  # in the order of the index in the report
    states: tuple[int, ...]    # TCI state of each CSI-RS
    reported: int              # beams in the report
    measured_after: int | None  # slots after the DCI. None: the last SSB
    reported_after: int        # slots after the DCI


class WideReport(NamedTuple):
    """Periodic report of the wide beams."""

    resources: tuple[int, ...]
    reported: int
    period: int                # slots
    offset: int
    pucch_resource: int


class Sounding(NamedTuple):
    """SRS for beams of the base station."""

    period: int                # slots
    places: tuple[tuple[int, int], ...]  # slot in the period, and symbol


@dataclass(frozen=True)
class DeviceSetup:
    """All that a device needs for the beam procedures of this study."""

    application_symbols: int   # from the HARQ-ACK to the new beam
    states: dict[int, State]
    rounds: dict[int, Round]   # by the value of the CSI request in the DCI
    wide_report: WideReport
    sounding: Sounding
    sleeps: bool               # discontinuous reception


# Base station ---------------------------------------------------------------------------

def _mapping(symbol, blocks):
    """One port, and three resource elements in each resource block."""
    return {"frequencyDomainAllocation": ("row1", "1000"), "nrofPorts": "p1",
            "firstOFDMSymbolInTimeDomain": symbol, "cdm-Type": "noCDM",
            "density": ("three", None), "freqBand": {"startingRB": 0, "nrofRBs": blocks}}


def _source(kind, signal, number):
    """QCL-Info. A CSI-RS also needs its bandwidth part."""
    part = {"bwp-Id": 0} if signal == "csi-rs" else {}
    return {**part, "referenceSignal": (signal, number), "qcl-Type": kind}


def _tracking(wide):
    """Numbers of the tracking signals of a wide beam."""
    return range(NARROW + TRACKING_PER_BEAM * wide, NARROW + TRACKING_PER_BEAM * (wide + 1))


def _states(array):
    """TS 38.214, 5.1.5. A narrow beam takes time and frequency from the tracking signal of its
    wide beam, and the direction from its own CSI-RS. A wide beam takes all from its SSB."""
    def state(number, first, second, wide):
        return {"tci-StateId": number, "qcl-Type1": first, "qcl-Type2": second,
                "pathlossReferenceRS-Id-r17": wide}
    narrow = [state(b, _source("typeA", "csi-rs", _tracking(w)[0]),
                    _source("typeD", "csi-rs", b), w)
              for b, w in ((b, int(codebook.wide_beam_of(array, b))) for b in range(NARROW))]
    return narrow + [state(NARROW + w, _source("typeC", "ssb", w), _source("typeD", "ssb", w), w)
                     for w in range(array.wide_beams)]


def _resources(radio, options):
    """CSI-RS of the second round, and tracking signals in downlink slots."""
    array, blocks = radio.array, radio.carrier.resource_blocks
    found = []
    for wide in range(array.wide_beams):
        for i, beam in enumerate(codebook.narrow_beams(array, wide)):
            found.append({"nzp-CSI-RS-ResourceId": int(beam),
                          "resourceMapping": _mapping(FIRST_SYMBOL + i, blocks),
                          "powerControlOffset": 0, "scramblingID": options.cell_id})
    found.sort(key=lambda r: r["nzp-CSI-RS-ResourceId"])
    pattern = len(radio.carrier.tdd_pattern)
    for wide in range(array.wide_beams):
        for i, number in enumerate(_tracking(wide)):
            slot = FIRST_TRACKING_SLOT + pattern * wide + i // 2
            found.append({
                "nzp-CSI-RS-ResourceId": number,
                "resourceMapping": _mapping(TRACKING_SYMBOLS[i % 2], blocks),
                "powerControlOffset": 0, "scramblingID": options.cell_id,
                "periodicityAndOffset": (f"slots{options.tracking_period_slots}", slot),
                "qcl-InfoPeriodicCSI-RS": NARROW + wide})
    return found


def _report(number, resources, when, quantity, beams):
    return {"reportConfigId": number, "resourcesForChannelMeasurement": resources,
            "reportConfigType": when, "reportQuantity": (quantity, None),
            # Only the last measurement counts, as in docs/specs/measurement.md
            "timeRestrictionForChannelMeasurements": "configured",
            "timeRestrictionForInterferenceMeasurements": "notConfigured",
            "groupBasedBeamReporting": ("disabled", {"nrofReportedRS": f"n{beams}"}),
            "subbandSize": "value1"}


def _measurements(radio, options, signalling):
    array, wide = radio.array, range(radio.array.wide_beams)
    offset = next(v for v in OFFSETS if v * SYMBOLS >= options.beam_switch_symbols)
    rows = signalling.uplink_time_entries  # one value for each row of the time allocation
    after = radio.switching.report_slot
    period = round(radio.measurement.ssb_period_ms / radio.carrier.slot_ms)
    beams = radio.measurement.reported_beams
    uplink = radio.carrier.tdd_pattern.index("U")

    def on_request(slots):
        return "aperiodic", {"reportSlotOffsetList": [slots] * rows}

    sets: list[dict] = [{"nzp-CSI-ResourceSetId": w, "repetition": "off",
             "nzp-CSI-RS-Resources": [int(b) for b in codebook.narrow_beams(array, w)],
             "aperiodicTriggeringOffset": OFFSETS.index(offset)} for w in wide]
    sets += [{"nzp-CSI-ResourceSetId": len(wide) + w, "trs-Info": "true",
              "nzp-CSI-RS-Resources": list(_tracking(w))} for w in wide]
    triggers = [{"associatedReportConfigInfoList": [{
        "reportConfigId": 0, "resourcesForChannel": ("nzp-CSI-RS", {
            "resourceSet": w + 1, "qcl-info": [NARROW + w] * len(sets[w]["nzp-CSI-RS-Resources"])
        })}]} for w in wide]
    triggers.append({"associatedReportConfigInfoList": [
        {"reportConfigId": 1, "resourcesForChannel": ("csi-SSB-ResourceSet", 1)}]})
    return {
        "nzp-CSI-RS-ResourceToAddModList": _resources(radio, options),
        "nzp-CSI-RS-ResourceSetToAddModList": sets,
        "csi-SSB-ResourceSetToAddModList": [
            {"csi-SSB-ResourceSetId": 0, "csi-SSB-ResourceList": list(wide)}],
        "csi-ResourceConfigToAddModList": [
            {"csi-ResourceConfigId": 0, "bwp-Id": 0, "resourceType": "aperiodic",
             "csi-RS-ResourceSetList": ("nzp-CSI-RS-SSB",
                                        {"nzp-CSI-RS-ResourceSetList": list(wide)})},
            {"csi-ResourceConfigId": 1, "bwp-Id": 0, "resourceType": "periodic",
             "csi-RS-ResourceSetList": ("nzp-CSI-RS-SSB", {"csi-SSB-ResourceSetList": [0]})}],
        "csi-ReportConfigToAddModList": [
            _report(0, 0, on_request(offset + after), "cri-RSRP", beams),
            _report(1, 1, on_request(after), "ssb-Index-RSRP", beams),
            _report(2, 1, ("periodic", {
                "reportSlotConfig": (f"slots{period}", uplink),
                "pucch-CSI-ResourceList": [{"uplinkBandwidthPartId": 0,
                                            "pucch-Resource": options.pucch_resource}]}),
                    "ssb-Index-RSRP", beams)],
        "reportTriggerSize": signalling.csi_request_bits,
        "aperiodicTriggerStateList": ("setup", triggers)}


def _sounding(radio, options):
    """One sweep over 16 beams of the base station, in the last symbols of two TDD periods."""
    pattern = radio.carrier.tdd_pattern
    places = [(slot, back) for start in (FIRST_SRS_SLOT, FIRST_SRS_SLOT + len(pattern))
              for slot, last in ((start + pattern.index("S"), radio.carrier.special_uplink),
                                 (start + pattern.index("U"), 6)) for back in reversed(range(last))]
    resources = [{
        "srs-ResourceId": i, "nrofSRS-Ports": "port1",
        "transmissionComb": ("n2", {"combOffset-n2": 0, "cyclicShift-n2": 0}),
        "resourceMapping": {"startPosition": back, "nrofSymbols": "n1", "repetitionFactor": "n1"},
        "freqDomainPosition": 0, "freqDomainShift": 0,
        "freqHopping": {"c-SRS": options.srs_bandwidth_index, "b-SRS": 0, "b-hop": 0},
        "groupOrSequenceHopping": "neither",
        "resourceType": ("periodic", {
            "periodicityAndOffset-p": (f"sl{options.srs_period_slots}", slot)}),
        "sequenceId": options.cell_id} for i, (slot, back) in enumerate(places)]
    return {"srs-ResourceToAddModList": resources, "srs-ResourceSetToAddModList": [{
        "srs-ResourceSetId": 0, "srs-ResourceIdList": list(range(len(places))),
        "resourceType": ("periodic", {}), "usage": "beamManagement"}]}


def reconfiguration(radio: config.Radio, options: config.DeviceOptions,
                    signalling: config.Signalling, transaction: int = 0):
    """RRCReconfiguration as a value of DL-DCCH-Message."""
    if radio.array.columns * radio.array.rows != NARROW:
        raise MessageError("the setup needs 64 beams")
    if signalling.csi_request_bits < (radio.array.wide_beams + 1).bit_length():
        raise MessageError("the CSI request is too short for all measurement rounds")
    downlink = {"pdsch-Config": ("setup", {
        "resourceAllocation": "resourceAllocationType1", "rbg-Size": "config1",
        "prb-BundlingType": ("staticBundling", {"bundleSize": "wideband"}),
        "dl-OrJointTCI-StateList-r17": ("explicitlist", {
            "dl-OrJointTCI-StateToAddModList-r17": _states(radio.array)}),
        "beamAppTime-r17": f"n{radio.processing.application_symbols}"})}
    uplink = {"srs-Config": ("setup", _sounding(radio, options)),
              "pathlossReferenceRSToAddModList-r17": [
                  {"pathlossReferenceRS-Id-r17": w, "referenceSignal-r17": ("ssb-Index", w)}
                  for w in range(radio.array.wide_beams)]}
    cell = {"initialDownlinkBWP": downlink, "uplinkConfig": {"initialUplinkBWP": uplink},
            "csi-MeasConfig": ("setup", _measurements(radio, options, signalling)),
            "tag-Id": 0, "mimoParam-r17": ("setup", {"unifiedTCI-StateType-r17": "joint"})}
    group = {"cellGroupId": 0, "spCellConfig": {"spCellConfigDedicated": cell},
             "mac-CellGroupConfig": {"drx-Config": ("release", None),
                                     "skipUplinkTxDynamic": False}}
    return {"message": ("c1", ("rrcReconfiguration", {
        "rrc-TransactionIdentifier": transaction,
        "criticalExtensions": ("rrcReconfiguration", {
            "nonCriticalExtension": {"masterCellGroup": group}})}))}


# Device ---------------------------------------------------------------------------------

def require(condition, text):
    if not condition:
        raise MessageError(text)


def follow(value, *path):
    """Part of a message. A name of a choice must be the one that is present."""
    for name in path:
        if isinstance(value, tuple):
            require(value[0] == name, f"{name} is needed, but {value[0]} was received")
            value = value[1]
        else:
            require(name in value, f"{name} is missing")
            value = value[name]
    return value


def _by_number(items, name):
    """Entries of a list by their number, which must be unique."""
    found = {item[name]: item for item in items}
    require(len(found) == len(items), f"{name} is used twice")
    return found


def _known(items, number, what):
    require(number in items, f"{what} {number} is not defined")
    return items[number]


def size(name):
    """Number in a name such as n28, slots160, or sl160."""
    require(not name.startswith("spare"), f"{name} has no meaning")
    return int(name.lstrip("abcdefghijklmnopqrstuvwxyz"))


class _Reader:
    """Follows the numbers in the message of the base station."""

    def __init__(self, message):
        parts = follow(message, "message", "c1", "rrcReconfiguration", "criticalExtensions",
                        "rrcReconfiguration", "nonCriticalExtension", "masterCellGroup")
        self.cell = follow(parts, "spCellConfig", "spCellConfigDedicated")
        self.group = follow(parts, "mac-CellGroupConfig")
        require(follow(self.cell, "mimoParam-r17", "setup", "unifiedTCI-StateType-r17")
                 == "joint", "only joint TCI states are supported")
        self.pdsch = follow(self.cell, "initialDownlinkBWP", "pdsch-Config", "setup")
        self.uplink = follow(self.cell, "uplinkConfig", "initialUplinkBWP")
        csi = self.csi = follow(self.cell, "csi-MeasConfig", "setup")

        def table(name, number):
            return _by_number(follow(csi, name), number)
        self.signals = table("nzp-CSI-RS-ResourceToAddModList", "nzp-CSI-RS-ResourceId")
        self.sets = table("nzp-CSI-RS-ResourceSetToAddModList", "nzp-CSI-ResourceSetId")
        self.ssb_sets = table("csi-SSB-ResourceSetToAddModList", "csi-SSB-ResourceSetId")
        self.configs = table("csi-ResourceConfigToAddModList", "csi-ResourceConfigId")
        self.reports = table("csi-ReportConfigToAddModList", "reportConfigId")
        self.tci = _by_number(follow(
            self.pdsch, "dl-OrJointTCI-StateList-r17", "explicitlist",
            "dl-OrJointTCI-StateToAddModList-r17"), "tci-StateId")
        self.losses = _by_number(follow(self.uplink, "pathlossReferenceRSToAddModList-r17"),
                                 "pathlossReferenceRS-Id-r17")
        for found in self.sets.values():
            for number in found["nzp-CSI-RS-Resources"]:
                _known(self.signals, number, "CSI-RS")

    def state(self, number):
        """TS 38.214, 5.1.5: the two forms that this study uses."""
        found = _known(self.tci, number, "TCI state")
        first, second = found["qcl-Type1"], follow(found, "qcl-Type2")
        kinds = first["qcl-Type"], second["qcl-Type"]
        loss = _known(self.losses, follow(found, "pathlossReferenceRS-Id-r17"), "path loss RS")
        loss_ssb = follow(loss, "referenceSignal-r17", "ssb-Index")
        if kinds == ("typeC", "typeD"):
            ssb = follow(first, "referenceSignal", "ssb")
            require(ssb == follow(second, "referenceSignal", "ssb"), "two different SSBs")
            return State(ssb, (), None, loss_ssb)
        require(kinds == ("typeA", "typeD"), f"QCL types {kinds} are not valid")
        tracking = follow(first, "referenceSignal", "csi-rs")
        resource = follow(second, "referenceSignal", "csi-rs")
        signals = [s["nzp-CSI-RS-Resources"] for s in self.sets.values()
                   if "trs-Info" in s and tracking in s["nzp-CSI-RS-Resources"]]
        require(len(signals) == 1, f"CSI-RS {tracking} is not a tracking signal")
        require(any("repetition" in s and resource in s["nzp-CSI-RS-Resources"]
                     for s in self.sets.values()), f"CSI-RS {resource} is not for beams")
        require(len(signals[0]) in (2, 4), "a tracking signal has two or four CSI-RS")
        sources = {follow(self.signals[n], "qcl-InfoPeriodicCSI-RS") for n in signals[0]}
        require(len(sources) == 1, "the tracking signals have different sources")
        source = sources.pop()
        require(source != number, "a TCI state refers to itself")
        root = _known(self.tci, source, "TCI state")
        require(root["qcl-Type1"]["qcl-Type"] == "typeC", "a tracking signal needs an SSB")
        return State(self.state(source).ssb, tuple(signals[0]), resource, loss_ssb)

    def report(self, number, kind, quantity):
        """Settings of a report, its source, and the number of beams."""
        found = _known(self.reports, number, "report")
        require(found["reportQuantity"][0] == quantity, f"report {number} needs {quantity}")
        beams = follow(found, "groupBasedBeamReporting", "disabled")
        source = _known(self.configs, found["resourcesForChannelMeasurement"], "source")
        return (follow(found, "reportConfigType", kind),
                follow(source, "csi-RS-ResourceSetList", "nzp-CSI-RS-SSB"),
                size(beams.get("nrofReportedRS", "n1")))  # absent: one (TS 38.214, 5.2.1.4)

    def ssb_set(self, source, entry):
        """Wide beams of an entry in the list of a source, counted from 1."""
        sets = follow(source, "csi-SSB-ResourceSetList")
        require(entry <= len(sets), "the source has fewer sets")
        return tuple(_known(self.ssb_sets, sets[entry - 1], "SSB set")["csi-SSB-ResourceList"])

    def round(self, trigger):
        """Measurement behind one value of the CSI request."""
        infos = trigger["associatedReportConfigInfoList"]
        require(len(infos) == 1, "only one report for each request is supported")
        signal, content = infos[0]["resourcesForChannel"]
        quantity = "cri-RSRP" if signal == "nzp-CSI-RS" else "ssb-Index-RSRP"
        timing, source, beams = self.report(infos[0]["reportConfigId"], "aperiodic", quantity)
        slots = set(timing["reportSlotOffsetList"])
        require(len(slots) == 1, "the time of the report depends on the grant")
        after = slots.pop()
        states: tuple[int, ...]
        measured: int | None
        if signal == "csi-SSB-ResourceSet":
            found, states, measured = self.ssb_set(source, content), (), None
        else:
            sets = follow(source, "nzp-CSI-RS-ResourceSetList")
            require(content["resourceSet"] <= len(sets), "the source has fewer sets")
            chosen = _known(self.sets, sets[content["resourceSet"] - 1], "CSI-RS set")
            require("repetition" in chosen, "the CSI-RS set is not for beams")
            found = tuple(chosen["nzp-CSI-RS-Resources"])
            states = tuple(follow(content, "qcl-info"))
            require(len(states) == len(found), "one TCI state is needed for each CSI-RS")
            for number in states:
                _known(self.tci, number, "TCI state")
            require(not {"aperiodicTriggeringOffset-r16", "aperiodicTriggeringOffset-r17"}
                    & chosen.keys(), "the offset of Release 16 and later is not supported")
            measured = OFFSETS[chosen.get("aperiodicTriggeringOffset", 0)]
            require(measured < after, "the report is before the measurement")
        require(beams <= len(found), "the report has more beams than the set")
        return Round("ssb" if measured is None else "csi-rs", found, states, beams, measured,
                     after)

    def wide_report(self):
        numbers = [n for n, r in self.reports.items() if r["reportConfigType"][0] == "periodic"]
        require(len(numbers) == 1, "one periodic report is needed")
        timing, source, beams = self.report(numbers[0], "periodic", "ssb-Index-RSRP")
        period, offset = timing["reportSlotConfig"]
        found = self.ssb_set(source, 1)
        require(beams <= len(found), "the report has more beams than the set")
        return WideReport(found, beams, size(period), offset,
                          timing["pucch-CSI-ResourceList"][0]["pucch-Resource"])

    def sounding(self):
        srs = follow(self.uplink, "srs-Config", "setup")
        resources = _by_number(follow(srs, "srs-ResourceToAddModList"), "srs-ResourceId")
        sets = [s for s in follow(srs, "srs-ResourceSetToAddModList")
                if s["usage"] == "beamManagement"]
        require(len(sets) == 1, "one SRS set for beams is needed")
        places, periods = [], set()
        for number in follow(sets[0], "srs-ResourceIdList"):
            found = _known(resources, number, "SRS")
            period, slot = follow(found, "resourceType", "periodic", "periodicityAndOffset-p")
            periods.add(period)
            require(period != "sl1", "the SRS is sent in every slot")
            places.append((slot, SYMBOLS - 1 - found["resourceMapping"]["startPosition"]))
        require(len(periods) == 1, "the SRS have different periods")
        return Sounding(size(periods.pop()), tuple(places))


def read(message):
    """Setup of the device, from nothing but a received RRCReconfiguration."""
    source = _Reader(message)
    triggers = follow(source.csi, "aperiodicTriggerStateList", "setup")
    require(len(triggers) < 1 << follow(source.csi, "reportTriggerSize"),
             "the CSI request is too short")
    return DeviceSetup(
        application_symbols=size(follow(source.pdsch, "beamAppTime-r17")),
        states={n: source.state(n) for n in source.tci},
        rounds={i: source.round(t) for i, t in enumerate(triggers, 1)},
        wide_report=source.wide_report(), sounding=source.sounding(),
        sleeps=source.group.get("drx-Config", ("release",))[0] == "setup")

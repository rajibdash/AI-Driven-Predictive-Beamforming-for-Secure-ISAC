#!/usr/bin/env python3
# Author: Rajib Dash
"""Compiler for the RRC definitions of TS 38.331 (ASN.1, clause 6).

Reads the ASN.1 text of the specification, and writes one schema for Python (JSON) and C++ (a
table). No field is copied by hand, as one wrong optional field would move all later bits.

Only the types in KEPT are written in full. Any other type is marked as not supported: its
presence bit is still sent as 0, and a received message that contains it is refused.

    python -m secure_isac.signalling.l3.asn1 FILE     (the text between ASN1START and ASN1STOP)
    python -m secure_isac.signalling.l3.asn1 --table  (only the C++ files, from the JSON file)
"""
import itertools
import json
import re
import sys
from pathlib import Path

SCHEMA = Path(__file__).with_name("rrc_schema.json")
SCHEMA_TABLE = Path("cpp/src/messages/l3/rrc_schema.inc")
PLACES_FILE = Path("cpp/src/messages/l3/rrc_places.inc")
SOURCE = "TS 38.331 V17.18.0"

ROOTS = ("DL-DCCH-Message", "UL-DCCH-Message", "UL-CCCH-Message", "UE-NR-Capability")
# Structured types that are written in full. Simple types are always kept.
KEPT = set("""
DL-DCCH-Message DL-DCCH-MessageType UL-DCCH-Message UL-DCCH-MessageType
UL-CCCH-Message UL-CCCH-MessageType SetupRelease
RRCReconfiguration RRCReconfiguration-IEs RRCReconfiguration-v1530-IEs
RRCReconfigurationComplete RRCReconfigurationComplete-IEs
SecurityModeCommand SecurityModeCommand-IEs SecurityConfigSMC SecurityAlgorithmConfig
SecurityModeComplete SecurityModeComplete-IEs SecurityModeFailure SecurityModeFailure-IEs
RRCReestablishmentRequest RRCReestablishmentRequest-IEs ReestabUE-Identity
RRCReestablishment RRCReestablishment-IEs
RRCReestablishmentComplete RRCReestablishmentComplete-IEs
UECapabilityInformation UECapabilityInformation-IEs UE-CapabilityRAT-ContainerList
UE-CapabilityRAT-Container UECapabilityEnquiry UECapabilityEnquiry-IEs
UE-CapabilityRAT-RequestList UE-CapabilityRAT-Request
UE-NR-Capability PDCP-Parameters Phy-Parameters RF-Parameters BandNR MIMO-ParametersPerBand
BeamManagementSSB-CSI-RS CodebookParameters SupportedCSI-RS-Resource SRS-Resources
CellGroupConfig MAC-CellGroupConfig DRX-Config SpCellConfig ServingCellConfig MIMOParam-r17
BWP-DownlinkDedicated PDSCH-Config TCI-State QCL-Info
UplinkConfig BWP-UplinkDedicated SRS-Config SRS-ResourceSet SRS-Resource
SRS-PeriodicityAndOffset SRS-SpatialRelationInfo
CSI-MeasConfig CSI-ReportConfig CSI-ResourceConfig CSI-AperiodicTriggerStateList
CSI-AperiodicTriggerState CSI-AssociatedReportConfigInfo NZP-CSI-RS-ResourceSet
NZP-CSI-RS-Resource CSI-RS-ResourceMapping CSI-FrequencyOccupation
CSI-ResourcePeriodicityAndOffset CSI-SSB-ResourceSet CSI-ReportPeriodicityAndOffset
PUCCH-CSI-Resource PathlossReferenceRS-r17
""".split())
LARGEST_BITS = 62   # of a bit string, which is one number in C++
LARGEST_FLAGS = 64  # optional fields of a sequence, which are one number in C++

TOKEN = re.compile(r"\[\[|\]\]|\.\.\.|\.\.|::=|[{}(),]|-?\d+|[A-Za-z][\w-]*")


class Parser:
    """Parser for the part of ASN.1 that TS 38.331 uses."""

    def __init__(self, text: str):
        text = re.sub(r"--[^\n]*", "", text)
        self.numbers: dict[str, int] = {}
        for name, value in re.findall(r"^\s*([a-z][\w-]*)\s+INTEGER\s*::=\s*(\d+)", text, re.M):
            self.numbers[name] = int(value)
        starts = list(re.finditer(r"^([A-Z][\w-]*)\s*(\{\s*\w+\s*\})?\s*::=", text, re.M))
        self.bodies: dict[str, str] = {}
        ends = [s.start() for s in starts[1:]]
        for start, end in itertools.zip_longest(starts, ends):  # the last one has no end
            self.bodies.setdefault(start[1], text[start.end():end])
        self.tokens: list[str] = []
        self.types: dict[str, object] = {}

    def compile(self, roots):
        """All kept types that the roots need."""
        waiting = list(roots)
        while waiting:
            name = waiting.pop()
            if name in self.types:
                continue
            if name not in self.bodies:
                raise ValueError(f"{name} is not defined")
            self.tokens = TOKEN.findall(self.bodies[name])
            self.found: list[str] = []
            self.types[name] = self.type(name in KEPT)
            waiting += self.found
        return self.types

    def next(self, expected=None):
        if not self.tokens:
            raise ValueError("a definition ends too early")
        token = self.tokens.pop(0)
        if expected not in (None, token):
            raise ValueError(f"{expected} expected, but {token} found")
        return token

    def peek(self, offset=0):
        return self.tokens[offset] if len(self.tokens) > offset else ""

    def number(self):
        """A number, a constant, or a constant minus or plus a number."""
        token = self.next()
        if re.fullmatch(r"-?\d+", token):
            return int(token)
        if token in self.numbers:
            return self.numbers[token]
        match = re.fullmatch(r"(.+)-(\d+)", token)
        if match and match[1] in self.numbers:
            return self.numbers[match[1]] - int(match[2])
        raise ValueError(f"unknown constant {token}")

    def limits(self):
        """Range in brackets. A single value is a range of one."""
        self.next("(")
        sized = self.peek() == "SIZE"
        if sized:
            self.next()
            self.next("(")
        low = high = self.number()
        if self.peek() == "..":
            self.next()
            high = self.number()
        self.next(")")
        if sized:
            self.next(")")
        return low, high

    def type(self, kept=True):
        """Definition of the type that starts at the next token."""
        token = self.next()
        if token == "NULL":
            return ["null"]
        if token == "BOOLEAN":
            return ["bool"]
        if token == "INTEGER":
            return ["int", *self.limits()]
        if token == "ENUMERATED":
            return self.enumeration()
        if token == "BIT":
            self.next("STRING")
            if self.peek() != "(":
                return ["none"]
            low, high = self.limits()
            return ["bits", low, high] if high <= LARGEST_BITS else ["none"]
        if token == "OCTET":
            self.next("STRING")
            return self.octets()
        if token == "SEQUENCE" and self.peek() == "(":
            low, high = self.limits()
            self.next("OF")
            content = self.type(kept)
            return ["none"] if content == ["none"] else ["list", content, low, high]
        if token in ("SEQUENCE", "CHOICE"):
            return self.fields(token, kept)
        if token == "SetupRelease":
            self.next("{")
            content = self.type(kept)
            self.next("}")
            return ["choice", [["release", ["null"]], ["setup", content]], False]
        return self.reference(token)

    def reference(self, name):
        """Another type. Only kept and simple types are followed."""
        body = self.bodies.get(name)
        if body is None:
            raise ValueError(f"{name} is not defined")
        words = TOKEN.findall(body)[:2]
        structured = words[0] in ("SEQUENCE", "CHOICE", "SetupRelease")
        if structured and name not in KEPT:
            return ["none"]
        self.found.append(name)
        return name

    def enumeration(self):
        self.next("{")
        names, extended = [], False
        while self.peek() != "}":
            token = self.next()
            if token == "...":
                extended = True
            elif token != "," and not extended:
                names.append(token)
        self.next("}")
        return ["enum", names, extended]

    def octets(self):
        if self.peek() != "(":
            return ["octets"]
        if self.peek(1) == "SIZE":
            self.limits()
            return ["none"]
        self.next("(")
        self.next("CONTAINING")
        content = self.type()
        self.next(")")
        return ["none"] if content == ["none"] else ["containing", content]

    def fields(self, token, kept):
        """Fields of a sequence, or alternatives of a choice."""
        self.next("{")
        root: list[list] = []
        extra: list[list[list]] = []
        extended = False
        group: list[list] | None = None
        while True:
            token_now = self.next()
            if token_now == "}":
                break
            if token_now == ",":
                continue
            if token_now == "...":
                extended = True
            elif token_now == "[[":
                group = []
            elif token_now == "]]":
                extra.append(group or [])
                group = None
            else:
                item = [token_now, self.type(kept)]
                optional = self.peek() == "OPTIONAL"
                if optional:
                    self.next()
                elif self.peek() == "DEFAULT":
                    raise ValueError("DEFAULT is not supported")
                if token == "SEQUENCE":
                    item.append(optional)
                if not extended:
                    root.append(item)
                elif token == "CHOICE":
                    continue  # An added alternative is never sent, and is refused when received.
                elif group is None:
                    raise ValueError("an addition without brackets is not supported")
                else:
                    group.append(item)
        if token == "CHOICE":
            return ["choice", root, extended]
        if any(content == ["none"] and not optional for _, content, optional in root):
            return ["none"]  # It cannot be sent without the type that is not supported.
        return ["seq", root, extended, extra]


def check(types):
    """A kept type must not need a type that is not supported."""
    for name in KEPT & types.keys():
        if types[name] == ["none"]:
            raise ValueError(f"{name} needs a type that is not kept")

    def visit(where, kind):
        if isinstance(kind, str):
            return
        if kind[0] == "seq":
            for name, content, optional in [*kind[1], *(f for g in kind[3] for f in g)]:
                found = types[content] if isinstance(content, str) else content
                if found == ["none"] and not optional:
                    raise ValueError(f"{where}.{name} is mandatory, but not kept")
                visit(f"{where}.{name}", content)
        elif kind[0] == "choice":
            for name, content in kind[1]:
                visit(f"{where}.{name}", content)
        elif kind[0] in ("list", "containing"):
            visit(where, kind[1])
    for name, kind in types.items():
        visit(name, kind)


# Places in the definitions that cpp/src/messages/l3/rrc_setup.cpp uses by name
PLACES = """
DL-DCCH-Message/message DL-DCCH-MessageType/c1 DL-DCCH-MessageType/c1/rrcReconfiguration
RRCReconfiguration/criticalExtensions RRCReconfiguration/criticalExtensions/rrcReconfiguration
RRCReconfiguration-IEs/nonCriticalExtension RRCReconfiguration-v1530-IEs/masterCellGroup
CellGroupConfig/mac-CellGroupConfig CellGroupConfig/spCellConfig MAC-CellGroupConfig/drx-Config
SpCellConfig/spCellConfigDedicated ServingCellConfig/initialDownlinkBWP
ServingCellConfig/uplinkConfig ServingCellConfig/csi-MeasConfig ServingCellConfig/mimoParam-r17
MIMOParam-r17/unifiedTCI-StateType-r17 MIMOParam-r17/unifiedTCI-StateType-r17/joint
BWP-DownlinkDedicated/pdsch-Config PDSCH-Config/dl-OrJointTCI-StateList-r17
PDSCH-Config/dl-OrJointTCI-StateList-r17/explicitlist
PDSCH-Config/dl-OrJointTCI-StateList-r17/explicitlist/dl-OrJointTCI-StateToAddModList-r17
PDSCH-Config/beamAppTime-r17 TCI-State/tci-StateId TCI-State/qcl-Type1 TCI-State/qcl-Type2
TCI-State/pathlossReferenceRS-Id-r17 QCL-Info/referenceSignal QCL-Info/referenceSignal/csi-rs
QCL-Info/referenceSignal/ssb QCL-Info/qcl-Type QCL-Info/qcl-Type/typeA QCL-Info/qcl-Type/typeC
QCL-Info/qcl-Type/typeD UplinkConfig/initialUplinkBWP BWP-UplinkDedicated/srs-Config
BWP-UplinkDedicated/pathlossReferenceRSToAddModList-r17
PathlossReferenceRS-r17/pathlossReferenceRS-Id-r17 PathlossReferenceRS-r17/referenceSignal-r17
PathlossReferenceRS-r17/referenceSignal-r17/ssb-Index
SRS-Config/srs-ResourceSetToAddModList SRS-Config/srs-ResourceToAddModList
SRS-ResourceSet/srs-ResourceIdList SRS-ResourceSet/usage SRS-ResourceSet/usage/beamManagement
SRS-Resource/srs-ResourceId SRS-Resource/resourceMapping
SRS-Resource/resourceMapping/startPosition SRS-Resource/resourceType
SRS-Resource/resourceType/periodic SRS-Resource/resourceType/periodic/periodicityAndOffset-p
CSI-MeasConfig/nzp-CSI-RS-ResourceToAddModList CSI-MeasConfig/nzp-CSI-RS-ResourceSetToAddModList
CSI-MeasConfig/csi-SSB-ResourceSetToAddModList CSI-MeasConfig/csi-ResourceConfigToAddModList
CSI-MeasConfig/csi-ReportConfigToAddModList CSI-MeasConfig/reportTriggerSize
CSI-MeasConfig/aperiodicTriggerStateList NZP-CSI-RS-Resource/nzp-CSI-RS-ResourceId
NZP-CSI-RS-Resource/qcl-InfoPeriodicCSI-RS NZP-CSI-RS-ResourceSet/nzp-CSI-ResourceSetId
NZP-CSI-RS-ResourceSet/nzp-CSI-RS-Resources NZP-CSI-RS-ResourceSet/repetition
NZP-CSI-RS-ResourceSet/trs-Info NZP-CSI-RS-ResourceSet/aperiodicTriggeringOffset
NZP-CSI-RS-ResourceSet/aperiodicTriggeringOffset-r16
NZP-CSI-RS-ResourceSet/aperiodicTriggeringOffset-r17 CSI-SSB-ResourceSet/csi-SSB-ResourceSetId
CSI-SSB-ResourceSet/csi-SSB-ResourceList CSI-ResourceConfig/csi-ResourceConfigId
CSI-ResourceConfig/csi-RS-ResourceSetList CSI-ResourceConfig/csi-RS-ResourceSetList/nzp-CSI-RS-SSB
CSI-ResourceConfig/csi-RS-ResourceSetList/nzp-CSI-RS-SSB/nzp-CSI-RS-ResourceSetList
CSI-ResourceConfig/csi-RS-ResourceSetList/nzp-CSI-RS-SSB/csi-SSB-ResourceSetList
CSI-ReportConfig/reportConfigId CSI-ReportConfig/resourcesForChannelMeasurement
CSI-ReportConfig/reportConfigType CSI-ReportConfig/reportConfigType/periodic
CSI-ReportConfig/reportConfigType/periodic/reportSlotConfig
CSI-ReportConfig/reportConfigType/periodic/pucch-CSI-ResourceList
CSI-ReportConfig/reportConfigType/aperiodic
CSI-ReportConfig/reportConfigType/aperiodic/reportSlotOffsetList
CSI-ReportConfig/reportQuantity CSI-ReportConfig/reportQuantity/cri-RSRP
CSI-ReportConfig/reportQuantity/ssb-Index-RSRP CSI-ReportConfig/groupBasedBeamReporting
CSI-ReportConfig/groupBasedBeamReporting/disabled
CSI-ReportConfig/groupBasedBeamReporting/disabled/nrofReportedRS
PUCCH-CSI-Resource/pucch-Resource CSI-AperiodicTriggerState/associatedReportConfigInfoList
CSI-AssociatedReportConfigInfo/reportConfigId CSI-AssociatedReportConfigInfo/resourcesForChannel
CSI-AssociatedReportConfigInfo/resourcesForChannel/nzp-CSI-RS
CSI-AssociatedReportConfigInfo/resourcesForChannel/nzp-CSI-RS/resourceSet
CSI-AssociatedReportConfigInfo/resourcesForChannel/nzp-CSI-RS/qcl-info
CSI-AssociatedReportConfigInfo/resourcesForChannel/csi-SSB-ResourceSet
SetupRelease/setup
""".split()
# Lists of names such as n28 that stand for a number. A spare name becomes 0
NUMBER_PATHS = """
PDSCH-Config/beamAppTime-r17 SRS-PeriodicityAndOffset CSI-ReportPeriodicityAndOffset
""".split()

NODE_KINDS = ("none", "null", "bool", "int", "enum", "bits", "octets", "containing", "seq",
              "choice", "list")


def table(types):
    """C++ table: nodes with their limits, and a list of links from a node to its parts.

    A node is {kind, extended, first link, parts of the root, groups of additions, low, high}. A
    link is the number of a node times two, plus one if the part is optional.
    """
    nodes: list[list[int] | None] = []
    links: list[int] = []
    known: dict[str, int] = {}

    def add(kind):
        key = kind if isinstance(kind, str) else json.dumps(kind)
        if key in known:
            return known[key]
        content = types[kind] if isinstance(kind, str) else kind
        index = known[key] = len(nodes)
        nodes.append(None)
        name = content[0]
        extended, low, high = False, 0, 0
        parts: list[int] = []
        groups: list[int] = []
        if name in ("int", "bits"):
            low, high = content[1:]
        elif name == "enum":
            high, extended = len(content[1]), content[2]
        elif name == "list":
            parts = [2 * add(content[1])]
            low, high = content[2:]
        elif name == "containing":
            parts = [2 * add(content[1])]
        elif name == "choice":
            parts, extended = [2 * add(c) for _, c in content[1]], content[2]
        elif name == "seq":
            parts = [2 * add(c) + o for _, c, o in content[1]]
            extended = content[2]
            groups = [2 * add(["seq", g, False, []]) + 1 for g in content[3]]
        if sum(link & 1 for link in parts) > LARGEST_FLAGS or len(groups) > LARGEST_FLAGS:
            raise ValueError("too many optional fields for one number in C++")
        nodes[index] = [NODE_KINDS.index(name), int(extended), len(links), len(parts), len(groups),
                        low, high]
        links.extend(parts + groups)
        return index

    roots = [add(name) for name in ROOTS]
    return nodes, links, roots


def _inside(types, kind):
    """Definition behind names and behind a contained message."""
    while isinstance(kind, str) or kind[0] == "containing":
        kind = types[kind] if isinstance(kind, str) else kind[1]
    return kind


def _place(types, path):
    """Group (-1 for the root) and number of a field, an alternative, or a name in a list."""
    first, *names = path.split("/")
    if first == "SetupRelease":  # the same alternatives wherever it is used
        return -1, 1
    kind, place = types[first], (-1, -1)
    for name in names:
        kind = _inside(types, kind)
        if kind[0] == "enum":
            place = -1, kind[1].index(name)
            continue
        groups = [kind[1]] if kind[0] == "choice" else [kind[1], *kind[3]]
        group, index = next((g, i) for g, fields in enumerate(groups)
                            for i, field in enumerate(fields) if field[0] == name)
        place, kind = (group - 1, index), groups[group][index][1]
    return place


def _numbers(types, path):
    """Numbers in the names of a list or choice."""
    first, *names = path.split("/")
    kind = _inside(types, types[first])
    for name in names:
        kind = next(f[1] for fields in [kind[1], *kind[3]] for f in fields if f[0] == name)
    names = kind[1] if kind[0] == "enum" else [n for n, _ in kind[1]]
    return [0 if n.startswith("spare") else int(re.sub(r"^[a-z]+", "", n)) for n in names]


def write_places(types):
    """Text of the C++ constants."""
    def name(path):
        return "_".join(re.split(r"\W", path))
    lines = ["// Author: Rajib Dash", "//",
             f"// Places in the RRC definitions of {SOURCE}. Written by",
             "// src/secure_isac/signalling/l3/asn1.py. Do not change this file by hand."]
    for path in PLACES:
        group, index = _place(types, path)
        lines.append(f"constexpr Place {name(path)}{{{group}, {index}}};")
    for path in NUMBER_PATHS:
        values = ", ".join(map(str, _numbers(types, path)))
        lines += [f"constexpr int32_t numbers_{name(path)}[] = {{", f"    {values}}};"]
    return "\n".join([*lines, ""])


def write_table(types):
    """Text of the C++ table."""
    nodes, links, roots = table(types)
    rows = [", ".join(map(str, links[i:i + 16])) for i in range(0, len(links), 16)]
    return "\n".join([
        "// Author: Rajib Dash", "//",
        f"// RRC definitions of {SOURCE}. Written by src/secure_isac/signalling/l3/asn1.py.",
        "// Do not change this file by hand.",
        f"constexpr Node kNodes[{len(nodes)}] = {{",
        *("    {" + ", ".join(map(str, n or [])) + "}," for n in nodes), "};",
        f"constexpr uint16_t kLinks[{len(links)}] = {{", *(f"    {r}," for r in rows), "};",
        f"constexpr int32_t kRoots[{len(roots)}] = {{{', '.join(map(str, roots))}}};", ""])


def main(arguments):
    """Write the schema and the table."""
    if len(arguments) != 1:
        raise SystemExit("one argument is needed: --table, or the file with the definitions")
    if arguments != ["--table"]:
        types = Parser(Path(arguments[0]).read_text("utf-8")).compile(ROOTS)
        check(types)
        lines = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}"
                           for k, v in sorted(types.items()))
        SCHEMA.write_text("{\n" + lines + "\n}\n", "utf-8")
    types = json.loads(SCHEMA.read_text("utf-8"))
    SCHEMA_TABLE.write_text(write_table(types), "utf-8")
    PLACES_FILE.write_text(write_places(types), "utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])

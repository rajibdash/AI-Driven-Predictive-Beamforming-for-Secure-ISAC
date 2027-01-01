# Signalling messages

**Status:** the L1 and L2 messages for beams (M1.8), the L3 messages (M1.9), and the messages inside the base station (M1.10) and between network units (M1.11) are built, in Python and in [C++](../../../cpp/README.md). The simulation does not use them yet (M1.12).

Writes and reads the messages of the [signalling record](../../../docs/signalling.md#signalling-record) as bits. Until now, the simulation passed the values from one part to the next without a message.

| | |
| --- | --- |
| **Input** | Values of a message, or received bits |
| **Output** | Bits, or the checked values. A wrong message gives `MessageError` and must be dropped |
| **Specification** | Release 17: TS 38.212 V17.13.0, TS 38.214 V17.16.0, TS 38.321 V17.15.0, TS 38.331 V17.18.0, TS 38.133 V17.23.0. Encoding rules of ITU-T X.691 |
| **Work items** | M1.8 to M1.12 |
| **Done when** | Python and C++ give equal bits, and each received message is checked |
| **Not included** | Polar coding, modulation, and search for the DCI in the control region |

## Messages that exist

| Signal | Message | Code | Size in the main setting |
| --- | --- | --- | ---: |
| **S3** | L1-RSRP report: resource index, RSRP with 7 bits, differences with 4 bits | [beam_report.py](beam_report.py) | 31 bits for 4 of 8 beams, and 11 parity bits |
| **S4** | L1-SINR report, with the same fields | [beam_report.py](beam_report.py) | The same |
| **S5** | Activation of up to 8 TCI states by MAC CE | [mac.py](mac.py) | 11 octets, and 3 for the subheader |
| **S6**, **S19** | DCI format 1_1 with the TCI field, with or without data | [dci.py](dci.py) | 53 bits, and 24 parity bits |
| **S7** | Beam failure report by MAC CE | [mac.py](mac.py) | 1 to 8 octets, and 2 for the subheader |
| **S18** | DCI format 0_1 with the CSI request field | [dci.py](dci.py) | 48 bits, and 24 parity bits |

The MAC elements are carried in a transport block with subheaders, in the specified order, and with padding.

## RRC messages (M1.9)

RRC messages have no fixed fields: each optional field that is present moves all bits after it. They are therefore not written by hand, but follow a schema that [asn1.py](asn1.py) generates from the text of TS 38.331.

| Part | Content |
| --- | --- |
| [asn1.py](asn1.py) | Compiler from ASN.1 to [rrc_schema.json](rrc_schema.json) for Python, and to a table for C++ |
| [uper.py](uper.py), [rrc.cpp](../../../cpp/src/rrc.cpp) | Write and read any message of the schema, in the unaligned packed encoding rules |
| [rrc_values.py](rrc_values.py) | Order of the values for the C++ interface |
| **Messages** | UE capability, RRC reconfiguration with cell group, TCI states, CSI measurement, SRS, and DRX; security mode command; re-establishment; and the answers of the device |
| **Not supported** | Types that this study does not need, such as sidelink. They are never sent, and a received message that contains one is refused. Groups that a later release added are skipped, as their length is known |
| **Checked with** | Bits worked out by hand, and 400 random and 400 damaged messages for each of the 4 message types, with equal results in Python and C++ |

## Setup of a device

[device_setup.py](device_setup.py) writes the settings of this study into one RRCReconfiguration of 2,008 octets, and reads it again without any other knowledge. [rrc_setup.cpp](../../../cpp/src/rrc_setup.cpp) is the same reader in C++. Values that do not follow from other files are in [configs/device/main.yaml](../../../configs/device/main.yaml), and are assumed.

| Signal | Content | Rule behind it |
| --- | --- | --- |
| **S1** | Number of reported beams and TCI states, and the times to switch a beam. [connection.py](connection.py) lists what the device lacks before the setup is sent | TS 38.331, `UE-NR-Capability` |
| **S2** | Round 1: report of the 8 SSBs. Round 2: 8 narrow beams under the best one. Both on request by DCI, as periodic reports reach at most 40 ms. One more report of the SSBs every 20 ms, for P0-SSB | TS 38.214, 5.2.1 |
| **S17** | 64 TCI states for the narrow beams, and 8 for the wide ones. A narrow beam takes its direction from its own CSI-RS, and time and frequency from the tracking signal of its wide beam | TS 38.214, 5.1.5. With at most 64 resource sets in a cell, 64 tracking signals and 8 beam sets do not fit |
| **S15** | 16 SRS in two TDD periods, for one sweep over 16 beams of the base station | TS 38.214, 6.2.1 |
| **S21** | Discontinuous reception is released | Off in this study |
| **S23** | Security mode command and answer. The data counts as ciphered only after a positive answer to this command, and never with NEA0 | TS 38.331, 5.3.4 |
| **S24** | Re-establishment request. Its proof (ShortMAC-I) must be checked before the beam history is dropped | TS 38.331, 5.3.7 |

**A message with a gap is refused as a whole:** a number without a definition, a number used twice, a TCI state without an SSB at its end, or a report with more beams than its set. Python and C++ accept the same messages, which 1,200 changed setups check.

**Limits:** the message holds what the beam procedures need. Control channels, data bearers, and the values of the system information are not included, and the calculation of the ShortMAC-I is not either. Changing single parts of an existing setup is not supported.

## Messages inside the base station (M1.10)

> **Format of this study.** The messages in this section and the next are defined here, in [internal.py](internal.py). They carry the content of the FAPI, O-RAN, F1, E1, and Xn interfaces, but not their bits, and do not work with a product. The documents of the Small Cell Forum and of O-RAN have not been checked.

| Signal | Message | From, to | Content |
| --- | --- | --- | --- |
| **I5** | `BufferStatus` | RLC, MAC | Octets waiting and age of the oldest data, for each bearer |
| **I6** | `SendRequest` | MAC, RLC | Octets that each bearer may send |
| **S20** (I9) | `SlotCommand` | MAC, PHY | Up to 64 allocations with channel, beam ID, symbols, resource blocks, MCS, and HARQ process; the DCI and data |
| **S20** (I10) | `SlotTick`, `UplinkResult` | PHY, MAC | Start of a slot; HARQ-ACK, beam reports, decoding results, and SRS power for each beam |
| **S9** | `BeamControl` | PHY, radio unit | Beam ID for each group of symbols |
| **S10** | `BeamWeights` | PHY, radio unit | 64 complex weights with 16 bits for each part |
| **S11** (I13) | `EchoSamples` | Radio unit, sensing | One symbol of one of the 16 channels |
| **I11** | `SensingResult` | Sensing, trust gate | Angle, range, radial speed, and echo SINR of each detection |
| **S16** (I7, I8) | `Observation`, `BeamForecast`, `BeamDecision` | MAC, predictor, policy | The [records](../../../docs/specs/records.md), without a loss |

**Layout.** A header of 16 octets holds a mark, the version, the type, a sequence number, the slot, and the length. The content follows, and then a CRC-32. A gap in the sequence numbers shows a lost message. The slot is the one in which a command is executed, or a result was measured.

**One table for both languages.** Each message is a list of fields with type and limits. [internal.cpp](../../../cpp/src/internal.cpp) uses a table that is generated from it, so a new message needs no new C++ code.

**Slot commands are checked before they are sent.** [slot_command.py](slot_command.py) refuses a command that the radio cannot execute:

| Result | Broken rule |
| --- | --- |
| `OUTSIDE` | An allocation ends after the slot or the carrier, or the wide beam does not exist |
| `DIRECTION` | Downlink in uplink symbols, uplink in downlink symbols, or any use of the guard |
| `BEAMS` | Two beams in one symbol. The analog antenna forms one beam at a time |
| `OVERLAP` | A resource block is used twice in one symbol |
| `PAYLOAD` | Data without content, or content without data |

**Design choices**

- **Detections, and not tracks, go to the trust gate.** It compares them with its own track. A second target near the user must reach it as well, so a message holds up to 16.
- **An unusable forecast is sent as it is.** NaN and infinite values pass, so that the policy can answer with `INVALID`. Every other message refuses them.
- **Echo samples share one exponent per message.** The rounding error is at least 90 dB below the largest sample. One update of 56 symbols has 91 Mbit, as in the [interface load](../../../docs/signalling.md#interface-load).
- **Weights give the same beam as the beam ID.** A test sends the weights of a beam as a message, and compares the resulting pattern with the one of the simulator.

**Checked with:** octets worked out by hand, and for each message type 150 random and 300 damaged messages, with equal results in Python and C++. 6,000 slot commands give the same result in both. The messages of M1.11 are checked in the same way.

## Messages between network units (M1.11)

They use the same layout, in a format of this study. The RRC parts inside them are real messages of TS 38.331.

| Signal | Message | From, to | Content |
| --- | --- | --- | --- |
| **S8**, **S22** (I1) | `ContextRequest` | CU, DU | Capability of the device, and bearers with priority, delay limit, and QoS flows |
| **S8** (I2) | `ContextAnswer` | DU, CU | C-RNTI, and the cell group with TCI states, measurements, and SRS; or a refusal |
| **S8** (I2) | `LinkFailure`, `CellLoad` | DU, CU | Cause; share of the cell in use |
| **S23** (I3) | `BearerSecurity`, `BearerSecurityResult` | Two parts of the CU | Algorithm for each bearer, and whether it is in use. This study never sends a key |
| **I15** | `CipheringState` | CU, policy | Ciphered or not, for each bearer |
| **S12** (I16) | `PolicyLimits` | Management, policy | Highest secrecy outage, lowest secrecy rate, and the time for which they hold |
| **S13** (I16) | `ModelCommand`, `ModelStatus` | Management, DU, and back | Load, activate, roll back, or off; forecast error |
| **S25** (I16) | `CounterReport` | DU, management | Decisions, switches, pauses, symbols, and the number of each reason |
| **S14** | `NeighbourBeams` | Two base stations | Beams that the neighbour plans, with slots and resource blocks |

**Setup through all units.** A test sends the capability of a device to the CU and DU, and the cell group back. The device gets exactly the same RRC message as from M1.9. A device that cannot follow the setup is refused before anything is sent to it.

**Messages from outside can make the policy more careful, but never less.** These rules are in [network.py](network.py), and those of the decision path also in [network.cpp](../../../cpp/src/network.cpp):

| Case | Reaction |
| --- | --- |
| No ciphering state has arrived, or a bearer is not listed | Counts as not ciphered |
| The state is older than the last one | Ignored. It could otherwise switch ciphering on again |
| A bearer is listed twice | All bearers count as not ciphered |
| RRC and the user plane use different algorithms, the device has not confirmed, or NEA0 is used | Not ciphered |
| The link has failed | Not ciphered, until a newer state arrives |
| Limits are looser than the configured ones | Refused. The configured limits hold, as they also do after the time of stricter limits |
| The checksum of a model does not match | Not loaded |
| A model is to be switched on without release by a person | Refused. Switching off is always possible, and has no end time |

**Limits:** no policy uses the limits for sensing, probing, and power yet, and no scheduler uses the plan of the neighbour. The release by a person is a flag in the message, without proof of who set it. The messages are not protected against forgery, as a real network protects these interfaces below this layer.

## Signals and work items

| Work item | Signals |
| --- | --- |
| **M1.8** L1 and L2 | S3 to S7, S18, S19 |
| **M1.9** L3, RRC | S1, S2, S15, S17, S21, S24, and the radio part of S23 |
| **M1.10** Inside the base station, and sensing | S9, S10, S11, S16, S20; I5 to I8, I11, I13 |
| **M1.11** Between network units | S8, S12, S13, S14, S22, S25, and the E1 part of S23; I15 |
| **M1.12** Closed loop | All signals of the beam decision, with lost and damaged messages |

S11, S14, S16, and I15 have no standard message in Release 17. They get a format of this study, which is marked as such. The same holds for S9, S10, and S20, until the O-RAN and FAPI documents are checked, and for F1, E1, and O1, whose standard encoding is not built.

## Rules that are easy to miss

- **Who may read a DCI.** The parity bits are calculated after 24 ones, and the last 16 are combined with the RNTI. A DCI for another device, or a damaged one, fails the same check.
- **Beam change without data.** RV and MCS are all ones, NDI is 0, and the resource allocation is all ones. It is sent with the CS-RNTI. This value never stands for a real allocation of 264 resource blocks.
- **Grant without data.** It must ask for a report. The second measurement round uses this, if the device has nothing to send.
- **Trigger of the second round.** Each of the 8 wide beams has a trigger state, and 0 means no request. The field therefore needs 4 bits, and not 3.
- **First bit of P1 to P8.** In the activation, P1 is the most significant bit, as shown in Figure 6.1.3.47-1 of TS 38.321.

## Assumed options

The [settings](../../../configs/signalling/main.yaml) choose the width of each field. They are assumed: one carrier and one bandwidth part, 16 time allocations, 8 HARQ timings, one antenna port in the uplink, and a dynamic HARQ-ACK codebook. A test makes sure that no more than three DCI sizes result, so that the size alignment of TS 38.212 needs no further step.

## How a report value is read

TS 38.133 gives each number an interval. RSRP_17 means −140 dBm up to −139 dBm, and a difference of 0 means less than 2 dB. The base station reads the middle of each interval, as specified in [measured value](../../../docs/specs/measurement.md#measured-value). This was chosen from three readings ([F32](../../../docs/review-status.md#findings-of-the-cross-check)). Regret of P0, primary condition, 40 validation trajectories:

| $`T_m`$ | Rounded, as simulated before D51 | Intervals, read at the lower edge | Intervals, read in the middle |
| ---: | ---: | ---: | ---: |
| 20 ms | 1.9% | 2.3% | 1.7% |
| 40 ms | 2.5% | 3.1% | 2.1% |
| 80 ms | 4.1% | 4.9% | 3.5% |
| 160 ms | 9.3% | 10.4% | 8.2% |

The simulator and the message code give the same values, which a test checks.

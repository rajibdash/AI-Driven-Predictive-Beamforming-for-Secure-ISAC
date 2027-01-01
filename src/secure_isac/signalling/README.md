# Signalling messages

**Status:** the L1 and L2 messages for beams are built (M1.8), and the encoding of the L3 messages (M1.9, in progress), in Python and in [C++](../../../cpp/README.md). The simulation does not use them yet (M1.12).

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

## RRC messages (M1.9, in progress)

RRC messages have no fixed fields: each optional field that is present moves all bits after it. They are therefore not written by hand, but follow a schema that [asn1.py](asn1.py) generates from the text of TS 38.331.

| Part | Content |
| --- | --- |
| [asn1.py](asn1.py) | Compiler from ASN.1 to [rrc_schema.json](rrc_schema.json) for Python, and to a table for C++ |
| [uper.py](uper.py), [rrc.cpp](../../../cpp/src/rrc.cpp) | Write and read any message of the schema, in the unaligned packed encoding rules |
| [rrc_values.py](rrc_values.py) | Order of the values for the C++ interface |
| **Messages** | UE capability, RRC reconfiguration with cell group, TCI states, CSI measurement, SRS, and DRX; security mode command; re-establishment; and the answers of the device |
| **Not supported** | Types that this study does not need, such as sidelink. They are never sent, and a received message that contains one is refused. Groups that a later release added are skipped, as their length is known |
| **Checked with** | Bits worked out by hand, and 400 random and 400 damaged messages for each of the 4 message types, with equal results in Python and C++ |
| **Still missing in M1.9** | The settings of this study as messages, and the setup of a device from them |

## Signals and work items

| Work item | Signals |
| --- | --- |
| **M1.8** L1 and L2 | S3 to S7, S18, S19 |
| **M1.9** L3, RRC | S1, S2, S15, S17, S21, S24, and the radio part of S23 |
| **M1.10** Inside the base station, and sensing | S9, S10, S11, S16, S20; I5 to I8, I11, I13 |
| **M1.11** Between network units | S8, S12, S13, S14, S22, S25, and the E1 part of S23; I15 |
| **M1.12** Closed loop | All signals of the beam decision, with lost and damaged messages |

S11, S14, S16, and I15 have no standard message in Release 17. They get a format of this study, which is marked as such. The O-RAN and FAPI documents for S9, S10, and S20 have not been checked, so these formats are marked in the same way until they are.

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

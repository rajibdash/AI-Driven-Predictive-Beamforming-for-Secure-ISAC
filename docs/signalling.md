# Signalling and interface impact

[Back to the main README](../README.md)

**Contents**

- [Where each function runs](#where-each-function-runs)
- [Signalling between the layers](#signalling-between-the-layers)
- [Failure handling](#failure-handling)
- [Signalling record](#signalling-record)
- [Interface load](#interface-load)
- [Signalling delay and prediction horizon](#signalling-delay-and-prediction-horizon)
- [TDD pattern and slot timing](#tdd-pattern-and-slot-timing)
- [Single and multi-numerology](#single-and-multi-numerology)
- [Uplink timing and 3GPP limits](#uplink-timing-and-3gpp-limits)
- [Exposure of beam signalling](#exposure-of-beam-signalling)

This page owns the messages and interfaces of the study. The [end-to-end page](end-to-end.md) shows the order of messages between device, base station, and core. Exact times are in the [measurement specification](specs/measurement.md#timing).

The starting point is Release 17 with unified TCI. This section records which messages and interfaces the design touches, before any code is written. Each entry is marked **existing** (used as specified), **configured** (an existing message with settings chosen for this study), or **new** (no standard message identified). Entries are based on general knowledge of the specifications named unless stated otherwise, and each must be checked against Release 17 before the page is approved.

![Network functions and interface impact: user device, radio unit, distributed unit, central unit, RAN controllers, core, and neighbouring base station](images/network-interfaces.svg)

## Where each function runs

| Function | Location | Reason |
| --- | --- | --- |
| Sensing processing | DU, next to the fronthaul | Echo samples from the 16 receive channels need 9.1 Gbit/s at one update every 10 ms, while the resulting target track needs 64 kbit/s |
| Trust gate, predictor, beam policy | DU | The DCI-based decision path takes about 4 ms, below the 10 ms lower limit of a near-RT RIC loop |
| Secrecy limit, energy limit, K | Near-RT RIC or configuration | These change slowly, over 10 ms to 1 s or longer |
| Training and model versions | Non-RT RIC and SMO | No real-time limit |
| Beam weights | RU, stored per beam ID | Sending a 15-bit beam ID needs about 137 times less data than sending 64 weights |

## Signalling between the layers

The scheduler is the meeting point of all layers. RRC (L3) sets what is possible, RLC (L2) says what is waiting, the predictor says which beam will be good, and PHY (L1) carries out the slot.

![Signalling between RRC, PDCP, RLC, the MAC scheduler, the predictor, PHY, radio unit, and sensing, numbered I1 to I16](images/layer-signalling.svg)

| ID | From → to | Content | When | Carried by | Change made by this study |
| --- | --- | --- | --- | --- | --- |
| | **L3 and scheduler** | | | | |
| **I1** | RRC → MAC | Bearers, QoS, device capability | Connection setup | F1AP UE context setup (S8) | None |
| **I2** | MAC → RRC | Lists of 64 TCI states, CSI-RS sets, and reports; cell load; link failure | Setup, and when a list changes | F1AP (S8) | Each narrow beam is linked to its wide beam (S17) |
| **I15** | RRC → policy | Ciphering on or off | Setup | **None identified** | New. Without it, the policy must treat ciphering as off |
| | **L3 and L2** | | | | |
| **I3** | RRC → PDCP | Keys, algorithm, bearer | Setup | E1AP (S23) | None |
| **I4** | PDCP ↔ RLC | Ciphered packets down, delivery status up | Per packet | F1-U, TS 38.425 | None |
| | **L2 and scheduler** | | | | |
| **I5** | RLC → MAC | Bytes waiting per bearer | Every slot | Inside the DU | None |
| **I6** | MAC → RLC | Bytes that may be sent | Every slot with data | Inside the DU | The size follows the MCS margin of the forecast |
| | **Predictor and scheduler** | | | | |
| **I7** | MAC → trust gate, predictor | L1-RSRP reports with their age, active beams | Every report | `Observation` (S16) | New, internal |
| **I8** | Policy → MAC | Beam ID, MCS margin, active set, reason | Every 20 ms, before T2 | `BeamDecision` in the beam table (S16) | New, internal |
| | **L1 and scheduler** | | | | |
| **I9** | MAC → PHY | Beam ID, resource blocks, MCS, DCI, data | Every slot, two slots ahead | FAPI `DL_TTI.request`, `UL_TTI.request`, `UL_DCI.request`, `TX_Data.request` (S20) | Beam ID comes from the forecast |
| **I10** | PHY → MAC | Slot tick, HARQ-ACK, L1-RSRP, SRS, decoding result | Every slot, or on arrival | FAPI `SLOT`, `UCI`, `SRS`, `CRC`, and `RX_Data` indications (S20) | None |
| | **L1, radio, and sensing** | | | | |
| **I11** | Sensing → trust gate | Angle, range, and speed of user and truck | Every 80 ms | `Observation` (S16) | New, internal |
| **I12** | PHY → RU | Samples and beam ID | Every symbol | Open fronthaul (S9) | None |
| **I13** | RU → sensing | Echo samples of 16 channels | Every 80 ms | **None identified** (S11) | New |
| **I14** | RU ↔ device | Downlink and uplink signals | Every slot | Uu (S1 to S7, S15, S17 to S19) | See the [record](#signalling-record) |
| | **Management** | | | | |
| **I16** | RIC, O&M → policy | Secrecy and energy limits, model version; counters in return | Over 10 ms to hours | E2, O1 (S12, S13, S25) | New content |

Only **I13 and I15** cross an interface between separate units without a known message. I7, I8, and I11 stay inside the DU. The FAPI and fronthaul entries are from general knowledge and not yet checked against the documents.

**One beam switch, seen from the scheduler.** Slots are counted from the narrow-beam measurement:

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 110, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant RRC as L3: RRC
    participant RLC as L2: RLC
    participant MAC as L2: MAC scheduler
    participant AI as Predictor, policy
    participant PHY as L1: PHY
    RRC->>MAC: I1: bearer, QoS, device capability
    MAC->>RRC: I2: TCI and CSI lists for the device
    Note over RRC,PHY: Connection is set up. Measurement starts in slot 0
    PHY->>MAC: I10, slot 9: L1-RSRP report
    MAC->>AI: I7, slot 10: report and age
    AI->>MAC: I8, slot 20: new beam in the beam table
    MAC->>PHY: I9, slot 21: DCI for slot 23, on the old beam
    PHY->>MAC: I10, slot 29: HARQ-ACK
    RLC->>MAC: I5, slot 30: bytes waiting
    MAC->>RLC: I6, slot 30: bytes to send
    MAC->>PHY: I9, slot 30: data for slot 32, on the new beam
    opt Beam is not in the active set
        MAC->>PHY: I9: MAC CE first, in use after 28.75 ms
    end
```

Data on the old beam continues in all slots before slot 32. RRC takes no part in a beam switch. It is needed again only if the list of TCI states changes or the connection fails.

## Failure handling

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as User device
    participant DU as DU scheduler
    participant AI as DU predictor and policy
    participant CU as CU
    alt Deadline missed
        AI->>DU: No decision in time
        DU->>UE: Best active beam until the next measurement
    else No allowed beam ID
        AI->>DU: Secrecy infeasible
        DU->>CU: Is PDCP ciphering active?
        CU->>DU: Yes: P0 beam. No: pause user data
    else Beam failure
        UE->>DU: Beam failure recovery request
        DU->>UE: Response on the recovered beam
        DU->>AI: Reset RSRP history
    end
```

The ciphering state (I15) is read once, when the bearer is set up, and stored in the DU. The query is drawn here to show the dependency and adds no delay to the decision.

## Signalling record

| ID | Message or procedure | Interface | Use in this study | Status | Specification |
| --- | --- | --- | --- | --- | --- |
| **S1** | UE capability | Uu, RRC | Number of reported beams, beam switching time, L1-SINR support | Existing | TS 38.306, 4.2.7.2 |
| **S2** | CSI measurement configuration | Uu, RRC | 8 SSBs, then 8 CSI-RS resources, report period, four beams per report | Configured | TS 38.331, `CSI-ReportConfig`; TS 38.214, 5.2.1 |
| **S3** | L1-RSRP report | Uu, PUCCH or PUSCH | Predictor input; two reports carry 8 beams in 62 bits, and 11 parity bits each | Configured | TS 38.214, 5.2.1; at most 4 beams per report in TS 38.331 |
| **S4** | L1-SINR report | Uu, PUCCH or PUSCH | Shows beam collisions that RSRP misses | Configured, Release 16 or later | TS 38.331, `reportQuantity-r16`; TS 38.214, 5.1.6.1.2 |
| **S5** | TCI state activation | Uu, MAC CE | Activates the TCI states of likely beam IDs in advance | Configured | TS 38.321, 5.18.23 for unified TCI |
| **S6** | TCI state indication | Uu, DCI | Selects the predicted beam ID | Configured, unified TCI in Release 17 or later | TS 38.212, 7.3.1.2.2: 3 bits, so 8 states |
| **S7** | Beam failure detection and recovery | Uu, PRACH or MAC CE | Fallback, and reset of the RSRP history | Existing | TS 38.321, 5.17; TS 38.213 |
| **S8** | UE context setup and modification | F1-C | Carries the measurement configuration between DU and CU | Existing | TS 38.473, 8.3.1 |
| **S9** | Beam ID per section | Open fronthaul, C-plane | Applies the selected or probed beam ID | Existing | O-RAN WG4 CUS |
| **S10** | Real-time weights | Open fronthaul, C-plane | Joint and secure beams in M4 | Configured | O-RAN WG4 CUS |
| **S11** | Echo samples | Open fronthaul, U-plane | Input to sensing, from a separate 16-channel receiver that works while the RU transmits | New | None identified |
| **S12** | Limits and statistics | E2, A1 | Secrecy, sensing, and energy limits; regret and fallback counts | New content | O-RAN WG2, WG3 |
| **S13** | Model delivery and monitoring | O1 | Model version, drift statistics, rollback | New content | O-RAN WG2, WG10 |
| **S14** | Beam collision information | Xn | Planned beam IDs of the neighbouring cell | New | None identified; TS 38.423 covers load per SSB area |
| **S15** | SRS configuration and transmission | Uu, RRC and uplink | Beam quality measured at the base station, and sensing mode D | Configured | TS 38.331, usage `beamManagement`; TS 38.214, 6.2.1 |
| **S16** | Observation, forecast, decision | Inside the DU | The three records of this design | New | This repository |
| **S17** | Links between beams (QCL) and TRS | Uu, RRC and downlink | Each narrow beam is linked to its wide SSB beam, so that the device knows it. Every active beam needs a tracking signal | Configured | TS 38.214, 5.1.5 and 5.1.6.1.1; TS 38.133, 8.15 |
| **S18** | Trigger of the second measurement round | Uu, DCI | Selects the 8 narrow beams under the best wide beam | Configured | TS 38.212, 7.3.1.1.2: field "CSI request" of an uplink grant |
| **S19** | PDSCH and PDCCH on the new beam | Uu, RRC and DCI | With unified TCI, control and data change together | Configured | TS 38.214, 5.1.5 |
| **S20** | Slot commands between MAC and PHY | Inside the DU, FAPI | Beam ID per allocation, and reports to the MAC | Existing | Small Cell Forum FAPI |
| **S21** | Discontinuous reception (DRX) | Uu, RRC and MAC CE | No reports while the device sleeps. Off in this study | Not used | TS 38.321, 5.7 |
| **S22** | QoS flows and session | NG and F1 | Delay limit and priority of the traffic | Existing | TS 38.413, 8.2.1; TS 38.473, 8.3.1 |
| **S23** | Security activation | RRC, and E1 to the CU user plane | Ciphering state that the policy reads | Existing | TS 38.331, 5.3.4; TS 37.483, 8.3.1 and 9.3.1.31 |
| **S24** | Radio link failure and re-establishment | Uu, RRC | Last step if beam recovery fails. Not modelled | Existing | TS 38.331 |
| **S25** | Counters and event records | O1 | [KPIs and events](kpis.md) | New content | TS 28.552 |

**Checked in the Release 17 texts on 2027-01-01:** S1 to S8, S15, S17 to S19, and S21 to S25, and I1 to I6 and I15. **Not checked:** S9, S10, and S20 (O-RAN and FAPI documents), and S12 to S14. These do not affect the simulation of v1.0. S11 and S16 are new.

Two results matter for the design:

- **Ciphering state (I15).** TS 38.473 has no field for ciphering or security. The DU therefore cannot learn the state from F1, while the CU knows it from E1. I15 is a real gap, and not an oversight of this study.
- **Trigger of the second round (S18).** It is part of an uplink grant. The scheduler must send such a grant for every second round, even if the user has no uplink data.

The [full sequence](end-to-end.md#full-sequence) shows the messages in order.

**Beams that a device can use at once (S5, S17).** A DCI can select one of at most 8 active TCI states. A target beam also counts as known only if all of these hold (TS 38.133, 8.15.2):

- The device sent at least one L1-RSRP report for the target beam.
- The switch command arrives within 1,280 ms of the last measurement.
- The beam and its SSB stay detectable, with an SNR of at least −3 dB.

A beam that is known but not active needs a MAC CE first. After the HARQ-ACK, that takes 3 ms, the wait for the next SSB of up to 20 ms, and 2 ms of processing.

## Interface load

| Data | Size | Rate for one user | Consequence |
| --- | ---: | ---: | --- |
| Echo samples, 64 elements, 56 symbols in every 10 ms | 363 Mbit | 36.3 Gbit/s | Process close to the RU |
| **Echo samples, 16 channels (v1.0), 56 symbols in every 10 ms** | 91 Mbit | 9.1 Gbit/s | 1.1 Gbit/s on average at the nominal 80 ms period |
| Echo samples after receive beamforming, 1 beam | 5.7 Mbit | 0.57 Gbit/s | Practical on the fronthaul, but covers one direction |
| Target track: 5 states and 15 covariance values | 640 bits | 64 kbit/s | Can be sent over any interface |
| `BeamForecast`: 64 means and deviations | 2.2 kbit | 110 kbit/s | Suitable for logging and for E2 statistics |
| Two L1-RSRP reports with parity bits, every 20 ms | 84 bits | 4.2 kbit/s | Small, but limited to four beams in each report |
| Beam ID per slot | 15 bits | 0.12 Mbit/s | Default for M1 to M3 |
| 64 weights per slot | 2048 bits | 16.4 Mbit/s | Needed only for joint and secure beams |

Echo sizes assume 264 resource blocks, 56 symbols, and 32 bits per complex sample. Protocol headers are not included.

## Signalling delay and prediction horizon

| Step | Beam is active: DCI | Beam is not active: MAC CE |
| --- | ---: | ---: |
| CSI-RS measurement | 0.125 ms | 0.125 ms |
| Device processing and report | 1.125 ms | 1.125 ms |
| Alignment with sensing | 0.25 ms | 0.25 ms |
| Inference | 1.0 ms | 1.0 ms |
| Beam policy | 0.1 ms | 0.1 ms |
| Advance scheduling and next downlink slot | 0.275 ms | 0.275 ms |
| Beam indication | 0.125 ms | 0.125 ms |
| HARQ-ACK | 0.75 ms | 0.75 ms |
| Beam application | 0.25 ms | 3.0 ms |
| Next SSB and its processing | None | Up to 22 ms |
| **Total** | **4.0 ms** | **28.75 ms** |

**Consequence:** a switch to an active beam fits a 20 ms horizon, but a switch to another beam does not. The [active set](specs/measurement.md#beams-that-can-be-used) is therefore chosen from the forecast, before a beam is needed (S5). For active beams, the dominant delay is the age of the last measurement, and not inference.

## TDD pattern and slot timing

The study uses the pattern **DDDSU** at 120 kHz subcarrier spacing: three downlink slots, one special slot, and one uplink slot, repeating every 0.625 ms. The special slot has 10 downlink, 2 guard, and 2 uplink symbols. It is fixed for v1.0.

![DDDSU pattern with a legend, showing control, CSI-RS, sensing, SRS, and report positions](images/tdd-pattern.svg)

| Property | Value | Effect on the design |
| --- | --- | --- |
| Downlink share | 74% of symbols | Downlink rates in this design assume 100% and scale by 0.74 |
| Uplink share | 23% of symbols | Reports, HARQ-ACK, and SRS wait up to 0.625 ms for an uplink slot |
| Sensing in mode A | 56 symbols per update | 6.7% of downlink symbols every 10 ms, or 0.84% every 80 ms |
| SRS for 16 analog beams | 16 symbols | Takes two periods with Release 15 SRS positions, or 3.1% of the uplink at a 20 ms interval |

Sensing mode A and CSI-RS take downlink symbols only. The cost of sensing depends on how often its 56 symbols are sent:

| Sensing period | Share of downlink symbols | Gain in spectral efficiency needed to repay it |
| ---: | ---: | ---: |
| 10 ms | 6.7% | 7.2% |
| 20 ms | 3.4% | 3.5% |
| 40 ms | 1.7% | 1.7% |
| 80 ms | 0.84% | 0.85% |

**Consequence:** dedicated sensing every 10 ms costs more than prediction can return. The starting value is 80 ms, with a tracker in between, and shorter periods are used only where blockage is expected. A 1 m/s velocity error moves the predicted position by only 8 cm in 80 ms. Mode D moves the sensing load to the uplink.

## Single and multi-numerology

**Decision:** the study uses a **single numerology**, 120 kHz, for SSB, control, CSI-RS, SRS, and data. All slot and symbol borders line up, and one slot counter times every record.

![Single numerology grid with a legend: control, data, eight SSB beams, guard, SRS, PUCCH, and uplink data, all at 120 kHz](images/numerology-single.svg)

Multi-numerology means that signals with different subcarrier spacings share a carrier. The figure shows the three ways to do this at 28 GHz:

![Multi-numerology options with a legend: SSB at 240 kHz is allowed, 60 kHz data with a 0.625 ms pattern is not allowed, and 60 kHz data with a 1.25 ms pattern is allowed but slower](images/numerology-multi.svg)

| Property | 60 kHz | 120 kHz (chosen) | 240 kHz |
| --- | ---: | ---: | ---: |
| Slot length | 0.25 ms | 0.125 ms | 0.0625 ms |
| Symbol with cyclic prefix | 17.84 µs | 8.92 µs | 4.46 µs |
| Cyclic prefix, and the extra path length it covers | 1.17 µs, 352 m | 0.59 µs, 176 m | 0.29 µs, 88 m |
| Doppler shift at 120 km/h, share of the subcarrier spacing | 5.2% | 2.6% | 1.3% |
| Largest channel bandwidth in FR2-1 | 200 MHz | 400 MHz, optional for the device | No data channel |
| Use in FR2-1 | Data | Data and SSB | SSB only |

| Option | Effect on beam prediction | Decision |
| --- | --- | --- |
| **120 kHz only** | One time base. The worst delay from DCI to new beam is 1.25 ms | Chosen |
| **240 kHz SSB, 120 kHz data** | Faster SSB sweep, but 3 dB less energy per beam at equal power, plus guard bands. A device that cannot receive both at once loses data symbols | Not used |
| **60 and 120 kHz data** | Needs a 60 kHz reference and a 1.25 ms pattern. The worst delay from DCI to new beam rises to 1.75 ms | Out of scope |

A device has only one active downlink bandwidth part at a time in a cell, so mixing data numerologies serves different devices and not one device twice.

## Uplink timing and 3GPP limits

Predictions depend on the uplink, which carries reports, HARQ-ACK, and SRS, and has only 16 of every 70 symbols.

![Uplink timing: guard period at the base station and at a device 400 m away, and the uplink slot that serves each downlink slot](images/uplink-timing.svg)

With $`N_{\text{g}}`$ guard symbols of length $`T_{\text{sym}}`$, the device must have time to switch from receiving to sending. This limits the cell radius:

```math
N_{\text{g}}\,T_{\text{sym}} \ge \frac{2d}{c} + T_{\text{TA,offset}} + T_{\text{Rx-Tx}}
\quad\Rightarrow\quad
d_{\max} = \frac{c}{2}\left(17.84 - 7.01 - 7.01\right)\,\mu\text{s} \approx 570\ \text{m}
```

Two guard symbols therefore cover the 400 m inter-site distance. One would not work at any distance.

| Topic | 3GPP limit | Effect on this design | Source |
| --- | --- | --- | --- |
| **TDD period** | 0.625 ms needs a reference spacing of at least 120 kHz, and the reference cannot exceed the spacing of any configured bandwidth part | DDDSU at 0.625 ms rules out 60 kHz bandwidth parts | TS 38.213, 11.1 |
| **SSB beams** | SSB symbols must not be configured as uplink | DDDSU removes 8 of the 64 SSB positions. The SIB1 bitmap then allows at most 48 | TS 38.213, 4.1 and 11.1; TS 38.331 |
| **SRS position** | Last 6 symbols of a slot, with 1, 2, or 4 symbols per resource. Any symbol is optional from Release 16 | 8 SRS symbols per period. A 16-beam SRS sweep takes 2 periods, or 1.25 ms | TS 38.214, 6.2.1 |
| **SRS and PUSCH** | In one slot, a device sends SRS only after its PUSCH | Slot order is PUCCH, PUSCH, SRS | TS 38.214, 6.2.1 |
| **SRS beam set** | At most 16 resources per set, one sent at a time | One set covers one 16-beam sweep | TS 38.214, 6.2.1 |
| **Beam report** | 14, 28, or 56 symbols after the CSI-RS, by device capability | CSI-RS in slot 0 is reported in slot 4 at 14 or 28 symbols, and in slot 9 at 56. The budget uses slot 9 | TS 38.306; TS 38.331 |
| **HARQ-ACK** | 20 or 24 symbols of decoding at 120 kHz | Data in slots 0 and 1 is acknowledged in slot 4, and data in slots 2 and 3 in slot 9 | TS 38.214, 5.3 |
| **Uplink grant** | 36 symbols of preparation at 120 kHz | Only grants in slots 0 and 1 reach slot 4 | TS 38.214, 6.4 |
| **New beam** | First slot at least the configured number of symbols after the ACK; 28 assumed | 0.75 ms after the last possible DCI (T3), and at most 1.25 ms after an earlier one | TS 38.214, 5.1.5 |
| **Random access** | Occasions must lie within uplink symbols, or follow downlink with a gap | Every second uplink slot matches the standard PRACH slots for 120 kHz | TS 38.213, 8.1; TS 38.211, 6.3.3.2 |
| **Uplink duty cycle** | A device may limit full-power uplink to 15% or more of the time | One user given the full 23% uplink share may have to reduce power | TS 38.306; TS 38.101-2 |

The sources are the Release 17 versions [TS 38.211](https://www.etsi.org/deliver/etsi_ts/138200_138299/138211/), [38.213](https://www.etsi.org/deliver/etsi_ts/138200_138299/138213/), [38.214](https://www.etsi.org/deliver/etsi_ts/138200_138299/138214/), [38.306](https://www.etsi.org/deliver/etsi_ts/138300_138399/138306/), [38.331](https://www.etsi.org/deliver/etsi_ts/138300_138399/138331/), [38.101-2](https://www.etsi.org/deliver/etsi_ts/138100_138199/13810102/), and [38.133](https://www.etsi.org/deliver/etsi_ts/138100_138199/138133/). The 7.01 µs values come from TS 38.133 and TS 38.211. The slot assignments are calculated from these limits for a 400 m cell.

**Resulting beam plan:** 8 wide beams use SSB indices 0 to 7, which all fall in downlink symbols of slots 0 to 3. The 64 narrow beams use CSI-RS. This matches the first stage of the hierarchical search, and avoids the lost SSB positions.

**Uplink capacity limits the number of users.** An analog panel receives on one beam at a time:

| Use in 20 ms | Symbols | Share of uplink |
| --- | ---: | ---: |
| All uplink symbols | 512 | 100% |
| Two-symbol reports from 64 users on different beams | 128 | 25% |
| One 16-beam SRS sweep, shared by 8 users | 16 | 3.1% |
| Random access with configuration index 9 | 96 | 19% |

SRS can use 256 of the 512 symbols, or 208 when random access takes its slots. That is 13 sweeps, or about 104 users, every 20 ms. Eight users per sweep is a planning assumption. Beyond that number, SRS periods must grow or the network must rely on CSI-RS reports.

**Uplink power control affects the predictor.** A device raises its power as path loss grows, which hides the change in SRS level. The SRS input is therefore corrected by the device's transmit power, or only level differences between beams are used. When the beam changes, the path loss reference must change with the TCI state.

## Exposure of beam signalling

DCI and MAC CE are not protected by PDCP ciphering. An attacker who can decode them may learn the selected TCI state, and with it the user's approximate direction. This is the signalling path behind the beam ID leakage question, and M4 measures it. Possible controls are fewer switches, a changing mapping between TCI states and beam IDs, and limits on stored logs. It is proposed to delete beam IDs and tracks after the evaluation.

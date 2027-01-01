# Signalling and interface impact

[Back to the main README](../README.md)

**Contents**

- [Where each function runs](#where-each-function-runs)
- [Sequence 1: configuration](#sequence-1-configuration)
- [Sequence 2: prediction and beam switch](#sequence-2-prediction-and-beam-switch)
- [Sequence 3: failure handling](#sequence-3-failure-handling)
- [Signalling record](#signalling-record)
- [Interface load](#interface-load)
- [Signalling delay and prediction horizon](#signalling-delay-and-prediction-horizon)
- [TDD pattern and slot timing](#tdd-pattern-and-slot-timing)
- [Single and multi-numerology](#single-and-multi-numerology)
- [Uplink timing and 3GPP limits](#uplink-timing-and-3gpp-limits)
- [Exposure of beam signalling](#exposure-of-beam-signalling)
- [Decisions to fix before implementation](#decisions-to-fix-before-implementation)

This section records which messages and interfaces the design touches, before any code is written. Each entry is marked **existing** (used as specified), **configured** (an existing message with settings chosen for this study), or **new** (no standard message identified). Entries are based on general knowledge of the specifications named, and each must be checked against the chosen release in M0.

![Network functions and interface impact: user device, radio unit, distributed unit, central unit, RAN controllers, core, and neighbouring base station](images/network-interfaces.svg)

## Where each function runs

| Function | Location | Reason |
| --- | --- | --- |
| Sensing processing | DU, next to the fronthaul | Echo samples from the 16 receive channels need 9.1 Gbit/s at one update every 10 ms, while the resulting target track needs 64 kbit/s |
| Trust gate, predictor, beam policy | DU | The DCI-based decision path takes about 3.4 ms, below the 10 ms lower limit of a near-RT RIC loop |
| Secrecy limit, energy limit, K | Near-RT RIC or configuration | These change slowly, over 10 ms to 1 s or longer |
| Training and model versions | Non-RT RIC and SMO | No real-time limit |
| Beam weights | RU, stored per beam ID | Sending a 15-bit beam ID needs about 137 times less data than sending 64 weights |

## Sequence 1: configuration

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as User device
    participant DU as DU
    participant CU as CU-CP
    participant RIC as RIC and SMO
    UE->>CU: UE capability: reported beams, TCI timing, L1-SINR
    RIC->>DU: O1: predictor model and version
    RIC->>DU: E2: secrecy, sensing, and energy limits
    CU->>DU: F1-C: UE context setup
    DU->>CU: F1-C: cell group and CSI measurement configuration
    CU->>UE: RRC reconfiguration: CSI-RS sets, reports, TCI states
    UE->>CU: RRC reconfiguration complete
```

## Sequence 2: prediction and beam switch

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as User device
    participant RU as RU
    participant DU as DU scheduler
    participant AI as DU predictor and policy
    DU->>RU: Fronthaul: CSI-RS symbols with beam IDs
    RU->>UE: CSI-RS on 8 measured beams
    RU->>DU: Echo samples
    UE->>DU: Two reports with 4 beams each: L1-RSRP
    UE->>DU: Interference: L1-SINR, if supported
    DU->>AI: Observation: RSRP history, track, ages
    AI->>AI: Predict 64 beam IDs, apply limits
    AI->>DU: BeamDecision: beam ID, MCS margin, reason
    DU->>UE: DCI with TCI state
    UE->>DU: HARQ-ACK
    Note over UE,DU: Beam application time
    DU->>RU: Data with the new beam ID
    RU->>UE: Data on the new beam at t + Δ
```

## Sequence 3: failure handling

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as User device
    participant DU as DU scheduler
    participant AI as DU predictor and policy
    participant CU as CU
    alt Deadline missed
        AI->>DU: No decision in time
        DU->>UE: Keep current beam, start P0 search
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

The ciphering state is read once, when the bearer is set up, and stored in the DU. The query is drawn here to show the dependency and adds no delay to the decision.

## Signalling record

| ID | Message or procedure | Interface | Use in this study | Status | Specification |
| --- | --- | --- | --- | --- | --- |
| **S1** | UE capability | Uu, RRC | Number of reported beams, beam switching time, L1-SINR support | Existing | TS 38.331, TS 38.306 |
| **S2** | CSI measurement configuration | Uu, RRC | 8 or 16 CSI-RS resources, report period, four beams per report | Configured | TS 38.331, TS 38.214 |
| **S3** | L1-RSRP report | Uu, PUCCH or PUSCH | Predictor input; two reports carry 8 beams in 86 bits | Configured | TS 38.214 |
| **S4** | L1-SINR report | Uu, PUCCH or PUSCH | Shows beam collisions that RSRP misses | Configured, Release 16 or later | TS 38.214 |
| **S5** | TCI state activation | Uu, MAC CE | Activates the TCI states of likely beam IDs in advance | Configured | TS 38.321 |
| **S6** | TCI state indication | Uu, DCI | Selects the predicted beam ID | Configured, unified TCI in Release 17 or later | TS 38.212, TS 38.214 |
| **S7** | Beam failure detection and recovery | Uu, PRACH or MAC CE | Fallback, and reset of the RSRP history | Existing | TS 38.213, TS 38.321 |
| **S8** | UE context setup and modification | F1-C | Carries the measurement configuration between DU and CU | Existing | TS 38.473 |
| **S9** | Beam ID per section | Open fronthaul, C-plane | Applies the selected or probed beam ID | Existing | O-RAN WG4 CUS |
| **S10** | Real-time weights | Open fronthaul, C-plane | Joint and secure beams in M4 | Configured | O-RAN WG4 CUS |
| **S11** | Echo samples | Open fronthaul, U-plane | Input to sensing, from a separate 16-channel receiver that works while the RU transmits | New | None identified |
| **S12** | Limits and statistics | E2, A1 | Secrecy, sensing, and energy limits; regret and fallback counts | New content | O-RAN WG2, WG3 |
| **S13** | Model delivery and monitoring | O1 | Model version, drift statistics, rollback | New content | O-RAN WG2, WG10 |
| **S14** | Beam collision information | Xn | Planned beam IDs of the neighbouring cell | New | None identified; TS 38.423 covers load per SSB area |
| **S15** | SRS configuration and transmission | Uu, RRC and uplink | Beam quality measured at the base station, and sensing mode D | Configured | TS 38.331, TS 38.211, TS 38.214 |
| **S16** | Observation, forecast, decision | Inside the DU | The three records of this design | New | This repository |
| **S17** | Links between beams (QCL) and TRS | Uu, RRC and downlink | Each narrow beam is linked to its wide SSB beam, so that the device knows it. Every active beam needs a tracking signal | Configured | TS 38.214, 5.1.5 and 5.1.6.1.1; TS 38.133, 8.15 |
| **S18** | Trigger of the second measurement round | Uu, DCI | Selects the 8 narrow beams under the best wide beam | Configured | TS 38.214 |
| **S19** | PDSCH and PDCCH on the new beam | Uu, RRC and DCI | With unified TCI, control and data change together | Configured | TS 38.214, 5.1.5 |
| **S20** | Slot commands between MAC and PHY | Inside the DU, FAPI | Beam ID per allocation, and reports to the MAC | Existing | Small Cell Forum FAPI |
| **S21** | Discontinuous reception (DRX) | Uu, RRC and MAC CE | No reports while the device sleeps. Off in this study | Not used | TS 38.321 |
| **S22** | QoS flows and session | NG and F1 | Delay limit and priority of the traffic | Existing | TS 38.413, TS 38.473 |
| **S23** | Security activation | RRC, and E1 to the CU user plane | Ciphering state that the policy reads | Existing | TS 38.331, TS 37.483 |
| **S24** | Radio link failure and re-establishment | Uu, RRC | Last step if beam recovery fails. Not modelled | Existing | TS 38.331 |
| **S25** | Counters and event records | O1 | [KPIs and events](kpis.md) | New content | TS 28.552 |

S17 was checked against the Release 17 text. S18 to S25 are from general knowledge, like most of S1 to S16. The [full sequence](end-to-end.md#full-sequence) shows them in order.

**Beams that a device can use at once (S5, S17).** A DCI can select one of at most 8 active TCI states. A target beam also counts as known only if all of these hold (TS 38.133, 8.15.2):

- The device sent at least one L1-RSRP report for the target beam.
- The switch command arrives within 1,280 ms of the last measurement.
- The beam and its SSB stay detectable, with an SNR of at least −3 dB.

A beam that is known but not active needs a MAC CE first. That takes the HARQ-ACK, 3 ms, the wait for the next SSB of up to 20 ms, and 2 ms of processing, or about 26 ms.

## Interface load

| Data | Size | Rate for one user | Consequence |
| --- | ---: | ---: | --- |
| Echo samples, 64 elements, 56 symbols in every 10 ms | 363 Mbit | 36.3 Gbit/s | Process close to the RU |
| **Echo samples, 16 channels (v1.0), 56 symbols in every 10 ms** | 91 Mbit | 9.1 Gbit/s | 1.1 Gbit/s on average at the nominal 80 ms period |
| Echo samples after receive beamforming, 1 beam | 5.7 Mbit | 0.57 Gbit/s | Practical on the fronthaul, but covers one direction |
| Target track: 5 states and 15 covariance values | 640 bits | 64 kbit/s | Can be sent over any interface |
| `BeamForecast`: 64 means and deviations | 2.2 kbit | 110 kbit/s | Suitable for logging and for E2 statistics |
| Two L1-RSRP reports, every 20 ms | 86 bits | 4.3 kbit/s | Small, but limited to four beams in each report |
| Beam ID per slot | 15 bits | 0.12 Mbit/s | Default for M1 to M3 |
| 64 weights per slot | 2048 bits | 16.4 Mbit/s | Needed only for joint and secure beams |

Echo sizes assume 264 resource blocks, 56 symbols, and 32 bits per complex sample. Protocol headers are not included.

## Signalling delay and prediction horizon

| Step | DCI-based switch | MAC CE-based switch |
| --- | ---: | ---: |
| CSI-RS measurement | 0.125 ms | 0.125 ms |
| Device processing and report | 1.0 ms | 1.0 ms |
| Alignment with sensing | 0.25 ms | 0.25 ms |
| Inference | 1.0 ms | 1.0 ms |
| Beam policy | 0.1 ms | 0.1 ms |
| Beam indication | 0.125 ms | 0.125 ms |
| HARQ-ACK | 0.5 ms | 0.5 ms |
| Beam application | 0.25 ms | 3.0 ms |
| **Total** | **3.35 ms** | **6.1 ms** |

**Consequence:** both paths fit a 20 ms horizon. The dominant delay is the age of the last measurement, up to 20 ms, and not inference. A DCI can only select a TCI state that is already active, so the predictor's Top-K list is also used to activate states in advance (S5).

## TDD pattern and slot timing

The study uses the pattern **DDDSU** at 120 kHz subcarrier spacing: three downlink slots, one special slot, and one uplink slot, repeating every 0.625 ms. The special slot has 10 downlink, 2 guard, and 2 uplink symbols. This is a proposed starting pattern.

![DDDSU pattern with a legend, showing control, CSI-RS, sensing, SRS, and report positions, and one beam decision placed on the slots](images/tdd-pattern.svg)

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
| **New beam** | First slot at least the configured number of symbols after the ACK; 28 assumed | Worst case 1.25 ms after the DCI, within the 1.375 ms of T3 | TS 38.214, 5.1.5 |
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

DCI and MAC CE are not protected by PDCP ciphering. An attacker who can decode them may learn the selected TCI state, and with it the user's approximate direction. This is the signalling path behind the beam ID leakage question, and M4 measures it. Possible controls are fewer switches, a changing mapping between TCI states and beam IDs, and limits on stored logs.

## Decisions to fix before implementation

| Topic | Proposed starting value | Needed by |
| --- | --- | --- |
| Release and TCI framework | Release 17 unified TCI, DCI-based | M0 |
| Numerology and beams | 120 kHz for all signals; 8 wide SSB beams and 64 narrow CSI-RS beams | M0 |
| Duplex pattern | DDDSU at 120 kHz, special slot with 10 downlink, 2 guard, and 2 uplink symbols | M0 |
| Measurement period | SSB 20 ms; CSI-RS at 20, 40, 80, and 160 ms compared | M0 |
| Sensing period | 80 ms with tracking; 10 to 40 ms compared | M3 |
| Predictor location | DU | M0 |
| Device beam | Fixed wide beam first, then device beam tracking | M1 |
| Time reference | Common slot counter; every record stores measurement and target time | M0 |
| Record format | Versioned schema for the three records | M0 |
| Sensing mode | A with 110 dB isolation assumed, and D with SRS | M3 |
| SRS use | Averaged quality per beam ID; weights only at low speed | M1, M4 |
| Antenna layout | 16 × 4 as the main case | M0 |
| Neighbour information | None in M1 to M3; planned beam IDs in M4 | M4 |
| Log retention | Beam IDs and tracks deleted after evaluation | M4 |

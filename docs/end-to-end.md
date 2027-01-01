# One beam decision through all layers

[Back to the main README](../README.md)

**Status:** draft for review. This page shows the order of messages between the network nodes, from configuration to evaluation. The [layers inside the base station](signalling.md#signalling-between-the-layers) are shown on the signalling page. Times follow [decision D16](decisions/README.md).

**Contents**

- [Full sequence](#full-sequence)
- [Time line of one decision](#time-line-of-one-decision)
- [What each layer provides](#what-each-layer-provides)
- [Impact on the physical channels](#impact-on-the-physical-channels)
- [Steps of the implementation](#steps-of-the-implementation)

## Full sequence

**Part 1: preparation, once per connection**

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as Device
    participant DU as DU: PHY, MAC, RLC
    participant CU as CU: PDCP, SDAP, RRC
    participant CN as 5G core
    participant RIC as RIC and SMO
    RIC->>DU: O1: model and version, E2: limits
    UE->>CU: RRC: UE capability (beams, TCI states, timing)
    CN->>CU: NGAP: PDU session, QoS flows, security policy
    CU->>UE: RRC: security mode command, ciphering on
    CU->>DU: F1: bearer, QoS, ciphering state
    CU->>UE: RRC: 64 TCI states, CSI-RS, TRS, reports
    Note over UE,CU: Each narrow beam is linked to its wide SSB beam
    DU->>UE: MAC CE: activate up to 8 TCI states
```

**Part 2: measure, sense, and predict, every 20 ms or slower**

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as Device
    participant RU as RU and sensing receiver
    participant DU as DU: PHY and MAC
    participant AI as DU: trust gate, predictor, policy
    RU->>UE: 8 wide SSB beams
    UE->>DU: L1-RSRP of 4 wide beams
    DU->>UE: DCI: trigger 8 narrow CSI-RS beams
    RU->>UE: 8 narrow beams
    UE->>DU: L1-RSRP of 4 narrow beams
    RU->>DU: Echo samples, 16 channels, every 80 ms
    DU->>AI: Tracks of user and truck
    AI->>AI: Trust gate: accept or reject sensing
    AI->>AI: Forecast RSRP of 64 beams
    AI->>AI: Secrecy test, then choice of beam
    AI->>DU: BeamDecision in the beam table
```

**Part 3: switch and send data**

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 120, "actorMargin": 25, "messageMargin": 26, "wrap": true}}}%%
sequenceDiagram
    participant UE as Device
    participant RU as RU
    participant DU as DU: MAC scheduler
    participant CU as CU: PDCP
    participant EV as Evaluator
    alt New beam is active and known to the device
        DU->>UE: DCI on the old beam: new TCI state
        UE->>DU: HARQ-ACK
        Note over UE,DU: 28 symbols of beam application time
    else New beam is not active
        DU->>UE: MAC CE: activate TCI state, then DCI
        Note over UE,DU: In use 28.75 ms after the measurement
    end
    CU->>DU: Ciphered packets
    DU->>DU: RLC segments, MCS with margin
    DU->>RU: Data with new beam ID
    RU->>UE: Data on the new beam
    UE->>DU: ACK or NACK
    DU->>DU: Update MCS offset of this beam
    DU->>EV: Decision record
    EV->>EV: Compare with true channel, classify
```

The comparison with the true channel exists only in simulation.

## Time line of one decision

![Time line of one beam decision over 4 ms with one row per layer, from the CSI-RS measurement to data on the new beam](images/end-to-end-layers.svg)

The slots are listed in the [measurement specification](specs/measurement.md#timing), and the 3GPP limits behind them under [uplink timing](signalling.md#uplink-timing-and-3gpp-limits).

The DCI can also be sent in slot 25 or 26 without changing the result, as the ACK is sent in slot 29 in every case. This leaves a reserve of 0.4 ms for inference.

## What each layer provides

| Layer | Service to the layer above | Used by this study for | Change | In v1.0 |
| --- | --- | --- | --- | --- |
| **SDAP** | Maps QoS flows to bearers | Priority and delay limit of the user's traffic | None | Not modelled: full buffer |
| **PDCP** | Ciphering, integrity, order of packets | Protection when no beam is secure | Its state is read by the policy | One flag: on or off |
| **RLC** | Segments, and repeats lost data | Repair after a wrong beam | None | Not modelled |
| **RRC** | Configuration of the connection | CSI-RS, TRS, TCI states, reports, DRX | Beam lists and links between beams | Fixed configuration |
| **MAC beam control** | Activates up to 8 TCI states, and starts recovery | Makes predicted beams usable in time | Driven by the forecast | Modelled |
| **MAC scheduler** | Resource blocks, MCS, HARQ | Uses the beam table and the forecast deviation | New input, same slot timing | One user |
| **PHY** | Reference signals, L1-RSRP, control and data | Predictor input, and data on the new beam | MCS for a future time | Rate formula, and no single bits |
| **RF and RU** | Forms the beam, and receives echoes | Beam ID, and sensing | Added sensing receiver | Gain formula, and sensing errors |

The effect of the parts that are not modelled is listed in the [limitations](limitations.md).

## Impact on the physical channels

With a joint TCI state, one beam indication moves PDCCH, PDSCH, PUCCH, and PUSCH together. A wrong beam therefore weakens data, control, and feedback at the same time.

| Channel | Used by this study for | Effect of predictive beamforming | If it fails | In v1.0 |
| --- | --- | --- | --- | --- |
| **PRACH** | First access, and beam recovery. The occasion tells the base station which wide SSB beam the device found | Not predicted, as there is no history yet. Fewer wrong beams can mean fewer recoveries. The timing advance that starts here is later compared with the sensed range | No connection. After a recovery the RSRP history is empty, so P0 rules apply first | Not modelled. The first beam comes from a search |
| **PDCCH** | DCI with the new beam ID (3 bits), and the grant that triggers the second measurement round | The DCI is sent on the **old** beam, which must hold until the new one is in use. An earlier decision sends it before the old beam fades | The device stays on the old beam. Beam failure is detected on the beam of the PDCCH | Slot timing. Every DCI is received |
| **PDSCH** | User data, and the secrecy rate | MCS is chosen for the forecast SINR. Each switch costs two downlink slots, and fewer measurement symbols leave more room for data | NACK and retransmission, or a lower MCS | Rate formula, regret, and switching pause |
| **PUCCH** | HARQ-ACK that confirms the switch, and periodic L1-RSRP reports | The new beam starts 28 symbols after the ACK. Measuring every 160 ms in place of 20 ms needs one eighth of the reports | A missing ACK leaves both sides unsure of the beam (CC10). A missing report is masked (CC11) | Slot timing and missing reports. Every ACK is received |
| **PUSCH** | L1-RSRP report of the second round, and uplink data | The second round is triggered by DCI, so its report needs an uplink grant, even without uplink data. Transmit power follows the path loss of the new beam | The forecast uses older measurements | Report time. Uplink data is not modelled |

**What follows for the design**

1. **The control channel limits how late a switch can be.** If the old beam is blocked before the DCI is sent, a correct forecast no longer helps. This is why P2 tries to warn before a blockage.
2. **Longer measurement periods relieve the uplink.** The reports of 64 users take [25% of the uplink](signalling.md#uplink-timing-and-3gpp-limits) every 20 ms. Every 160 ms they would take about 3%. H1 does not count this gain, as its net rate covers the downlink only.
3. **PUCCH and PUSCH need [beam correspondence](limitations.md#list-of-limitations) (L25).** A device either meets this requirement alone, or needs an uplink beam sweep with SRS, and reports which one applies.
4. **Secrecy covers the PDSCH only.** The DCI on the PDCCH is not ciphered by PDCP, see [exposure of beam signalling](signalling.md#exposure-of-beam-signalling).

**Sources**, Release 17: PRACH and SSB in TS 38.213, 8.1; recovery in TS 38.213, 6; timing advance in TS 38.213, 4.2; beam indication and its start in TS 38.214, 5.1.5; reports in TS 38.214, 5.2.3 (PUSCH) and 5.2.4 (PUCCH); uplink power in TS 38.213, 7.1; beam correspondence in TS 38.101-2, 6.6, and TS 38.306. The reference signals SSB, CSI-RS, TRS, and SRS are in the [signalling record](signalling.md#signalling-record).

## Steps of the implementation

Each step starts only when the gate of the step before it has passed. Story points and dependencies are in the [roadmap](roadmap.md#work-breakdown).

| Step | Build | Work items | Gate |
| ---: | --- | --- | --- |
| **0** | Nothing: decide the open [findings](review-status.md#findings-of-the-cross-check) and approve the v0.1 pages | None | Owner approval is recorded |
| **1** | Project setup, tests, and records | M0.1, M0.2 | Schema tests pass, including the fields for true and false decisions |
| **2** | Array, 64 beams, link, and secrecy functions | M0.3, M0.4 | Five test values of the codebook within 0.05 dB |
| **3** | Road, channel, and blockage | M0.5 | Path loss and blockage durations match the specification |
| **4** | Slots, deadlines, and usable beams | M0.6 | [Slot table](specs/measurement.md#timing) is reproduced |
| **5** | Metrics and decision classes | M0.7 | Hand-made cases give each of the five switch classes |
| **6** | P0 | M1.1 | Regret within 0.5 points of the reference. **Release v0.1 and v0.2 depend on it** |
| **7** | Data sets, Kalman filter, and GRU | M1.2 to M1.4 | No shared trajectories, and ML7 to ML13 |
| **8** | P1 and test of H1 | M1.5, M1.6 | H1 result, positive or negative |
| **9** | Sensing errors, trust gate, and P2 | M3.1 to M3.4 | P2 equals P1 without sensing. H3 result |
| **10** | Eavesdropper, secrecy test, and P3 | M4.1 to M4.4 | H4 result |
| **11** | Corner cases, report, and clean rebuild | R1.1 to R1.3 | A second person reproduces the results |

**Why this order:** each step is tested against a calculated value before a model is trained. An error in steps 1 to 6 would otherwise look like a gain or loss of the prediction.

# One beam decision through all layers

[Back to the main README](../README.md)

**Status:** draft for review. This page joins the separate pages into one chain, from configuration to evaluation. Times follow the correction proposed in [finding F1](review-status.md#findings-of-the-cross-check), which is not decided yet.

**Contents**

- [Full sequence](#full-sequence)
- [Time line of one decision](#time-line-of-one-decision)
- [What each layer provides](#what-each-layer-provides)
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
        Note over UE,DU: Takes up to about 26 ms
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

| Slot | Time | Event | Limit it follows |
| ---: | ---: | --- | --- |
| 0 | 0 | Narrow CSI-RS beams | Downlink slot |
| 9 | 1.125 ms | L1-RSRP report | Device needs up to 56 symbols |
| 10 to 20 | 1.25 to 2.6 ms | Alignment, inference, and policy | Planned 1.35 ms |
| 23 | 2.875 ms | DCI with the new TCI state | Scheduler works two slots ahead |
| 29 | 3.625 ms | HARQ-ACK | Uplink slot, after decoding |
| 32 | **4.0 ms** | New beam in use | 28 symbols after the ACK |

The DCI can also be sent in slot 25 or 26 without changing the result, as the ACK is sent in slot 29 in every case. This leaves a reserve of 0.4 ms for inference.

## What each layer provides

| Layer | Service to the layer above | Used by this study for | Change | In v1.0 |
| --- | --- | --- | --- | --- |
| **SDAP** | Maps QoS flows to bearers | Priority and delay limit of the user's traffic | None | Not modelled: full buffer |
| **PDCP** | Ciphering, integrity, order of packets | Protection when no beam is secure | Its state is read by the policy | One flag: on or off |
| **RLC** | Segments, and repeats lost data | Repair after a wrong beam | None | Not modelled |
| **RRC** | Configuration of the connection | CSI-RS, TRS, TCI states, reports, DRX | Beam lists and links between beams | Fixed configuration |
| **MAC beam control** | Activates up to 8 TCI states, and starts recovery | Makes predicted beams usable in time | Driven by the forecast | Modelled, if F3 is accepted |
| **MAC scheduler** | Resource blocks, MCS, HARQ | Uses the beam table and the forecast deviation | New input, same slot timing | One user |
| **PHY** | Reference signals, L1-RSRP, control and data | Predictor input, and data on the new beam | MCS for a future time | Rate formula, and no single bits |
| **RF and RU** | Forms the beam, and receives echoes | Beam ID, and sensing | Added sensing receiver | Gain formula, and sensing errors |

**Assumptions that follow for v1.0:** the device is always active (no DRX), always has data, stays in one cell, and keeps its connection. Packet delay, RLC repetition, and handover therefore give no results in v1.0.

## Steps of the implementation

Each step starts only when the gate of the step before it has passed. Story points and dependencies are in the [roadmap](roadmap.md#work-breakdown).

| Step | Build | Work items | Gate |
| ---: | --- | --- | --- |
| **0** | Nothing: decide the open [findings](review-status.md#findings-of-the-cross-check) and approve the v0.1 pages | None | Owner approval is recorded |
| **1** | Project setup, tests, and records | M0.1, M0.2 | Schema tests pass, including the fields for true and false decisions |
| **2** | Array, 64 beams, link, and secrecy functions | M0.3, M0.4 | Five test values of the codebook within 0.05 dB |
| **3** | Road, channel, and blockage | M0.5 | Path loss and blockage durations match the specification |
| **4** | Slots, deadlines, and usable beams | M0.6 | Slot table of this page is reproduced |
| **5** | Metrics and decision classes | M0.7 | Hand-made cases give each of the five switch classes |
| **6** | P0 | M1.1 | Regret within 0.5 points of the reference. **Release v0.1 and v0.2 depend on it** |
| **7** | Data sets, Kalman filter, and GRU | M1.2 to M1.4 | No shared trajectories, and ML7 to ML13 |
| **8** | P1 and test of H1 | M1.5, M1.6 | H1 result, positive or negative |
| **9** | Sensing errors, trust gate, and P2 | M3.1 to M3.4 | P2 equals P1 without sensing. H3 result |
| **10** | Eavesdropper, secrecy test, and P3 | M4.1 to M4.4 | H4 result |
| **11** | Corner cases, report, and clean rebuild | R1.1 to R1.3 | A second person reproduces the results |

**Why this order:** each step is tested against a calculated value before a model is trained. An error in steps 1 to 6 would otherwise look like a gain or loss of the prediction.

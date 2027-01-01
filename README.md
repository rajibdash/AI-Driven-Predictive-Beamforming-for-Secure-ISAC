# AI-Driven Predictive Beamforming for Secure ISAC

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. Vendor work below informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish its security.

**Status:** Architecture, study design, and [implementation specifications](docs/specs/README.md) for the first release. No implementation or results yet.

## Table of Contents

- [Research problem and objectives](#research-problem-and-objectives)
  - [Operating region](#operating-region)
- [Use cases and corner cases](#use-cases-and-corner-cases)
- [Implementation specifications (separate files)](docs/specs/README.md)
- [Architecture](#architecture)
  - [ISAC sensing modes](#isac-sensing-modes)
  - [ISAC beamforming modes](#isac-beamforming-modes)
  - [Antenna element configuration](#antenna-element-configuration)
  - [Role of SRS in beamforming](#role-of-srs-in-beamforming)
  - [Beam prediction and beam ID selection](#beam-prediction-and-beam-id-selection)
  - [Cross-layer design](#cross-layer-design)
  - [System budgets: link, pointing, radio resource, and energy](#system-budgets)
  - [SINR evaluation for beam ID selection](#sinr-evaluation-for-beam-id-selection)
  - [Mathematical model by layer](#mathematical-model-by-layer)
  - [Signalling and interface impact](#signalling-and-interface-impact)
  - [Scheduler deadlines and multi-user operation](#scheduler-deadlines-and-multi-user-operation)
    - [RRM algorithms in the scheduler](#rrm-algorithms-in-the-scheduler)
  - [Security architecture](#security-architecture)
  - [Comparison policies](#comparison-policies)
- [Getting started with open-source models](#getting-started-with-open-source-models)
- [Operator benefits](#operator-benefits)
- [Implementation roadmap](#implementation-roadmap)
  - [Release strategy](#release-strategy)
  - [Milestones and objectives](#milestones-and-objectives)
  - [Work breakdown](#work-breakdown)
  - [Research questions and hypotheses](#research-questions-and-hypotheses)
  - [Work packages](#work-packages)
- [Evaluation plan](#evaluation-plan)
  - [How performance is measured](#how-performance-is-measured)
  - [Planned graphs](#planned-graphs)
  - [Reference curves from the calculated model](#reference-curves-from-the-calculated-model)
- [Initial research notes](#initial-research-notes)
  - [Open questions for the next research pass](#open-questions-for-the-next-research-pass)
- [Disclaimer](#disclaimer)
- [Citation](#citation)
- [License](#license)

## Research problem and objectives

**Problem.** In mobile 28 GHz links, the best beam changes between measurement and use. Sensing can show where the user is moving, but it consumes radio time and energy, and illuminating a target can expose the user's data or the target's position. Measuring beams often solves the movement problem, but costs radio time and device energy for every user. It is not yet established how much less often beams can be measured when they are predicted, and when sensing adds enough to repay its own cost while meeting a secrecy limit.

![Scenario with four steps, sense, predict, secure, and send: a base station with beams 17, 18, and 19, a moving user, an eavesdropper inside beam 19, a building, and a colliding beam from a neighbouring base station](docs/images/system-scenario.svg)

*The ISAC beamforming case studied. The same beam carries data to the user and produces the echo used to sense the user. It matches the [worked example](#how-the-beam-id-is-chosen) for beams 17 to 19.*

**Objective.** Define and test a reproducible method that predicts the quality of all 64 beam IDs at application time `t + Δ`, and selects the highest-rate ID that meets limits on secrecy, sensing error, latency, and energy.

**Measurable goals.** The targets are proposed values, to be fixed in M0.

| Goal | Comparison | Measure and target | Package |
| --- | --- | --- | --- |
| Measure beams less often without losing rate | P1 against P0 | At a 160 ms measurement period: at least 50% lower mean regret than P0 at the same period, and net throughput above P0 at its best period | M1 |
| Identify a suitable open model | Granite TTM and Chronos-2 against a GRU | At least 10% and 0.5 percentage points lower mean regret at equal latency | M2 |
| Determine when sensing repays its cost | P2 against P1 | At least 25% shorter interruptions under blockage, with no loss of net throughput after sensing is charged | M3 |
| Keep communication confidential | P3 against P2 | Secrecy outage at or below 5% where a secure beam exists, with forecast error included, and at most 10% throughput loss. The share of time without a secure beam is reported separately | M4 |
| Limit what others learn from sensing | P3 against P2 | Adversary's target-position error, reported with the legitimate sensing error | M4 |
| Act before the beam is needed | Full decision path | 99th percentile time below `Δ`, with energy per decision reported | M5 |

**Conditions.** Results are reported by speed (30 to 120 km/h), measurement period (20 to 160 ms), distance (25 to 200 m), and LOS, NLOS, or blockage, using trajectories not seen in training. This matters because a 3 dB beam error costs no rate at 100 m LOS but 28% at 100 m NLOS.

**Intended use.** The work is meant to help researchers and network engineers decide where sensing-aided beam prediction is worth deploying, and to give an auditable path from hypothesis to edge evaluation. It does not claim that the combined system or its security benefit has already been demonstrated.

### Operating region

The value of prediction depends on how often beams are measured. If P0 measures every 20 ms, movement alone costs it almost nothing. The loss appears when the measurement period $`T_m`$ grows:

![Mean regret of P0 against measurement period at 100 m NLOS, for 8, 16, and 32 elements per row](docs/images/measurement-period.svg)

Just before the next measurement, the last one is $`T_m`$ old, plus the 3.4 ms of the decision path. The horizon needed from the predictor is therefore:

```math
\Delta_{\max} = T_m + T_{\text{path}}, \qquad T_{\text{path}} = 3.4\ \text{ms}
```

Mean regret of P0 at 120 km/h in NLOS:

| Distance | Elements per row | 20 ms | 40 ms | 80 ms | 160 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 50 m | 16 | 0.6% | 2.0% | 7.0% | 23.2% |
| 50 m | 32 | 2.4% | 7.8% | 24.4% | 48.2% |
| 100 m | 16 | 0.3% | 0.9% | 3.1% | 10.2% |
| 100 m | 32 | 1.1% | 3.4% | 10.7% | 29.6% |
| 200 m | 16 | 0.0% | 0.3% | 1.2% | 4.1% |
| 200 m | 32 | 0.1% | 1.3% | 4.3% | 12.6% |

These values are calculated for a user moving across the beams, with one path and no noise or blockage. They show the trend. The [specified road scenario](docs/specs/measurement.md#reference-values-for-p0) adds reflections, measurement errors, and search errors, and gives 9.6% for the primary condition.

| Role in the study | Conditions |
| --- | --- |
| **Primary condition** | 16 × 4 array, 120 km/h, 100 m NLOS, $`T_m`$ = 160 ms |
| **Main region** | 16 or 32 elements per row, 25 to 100 m, $`T_m`$ of 80 and 160 ms, with and without blockage |
| **Control region** | 8 elements per row, 200 m, or $`T_m`$ = 20 ms, where little gain is expected |

**Fair baseline:** P0 runs at every measurement period, and P1 to P3 must also beat P0 **at its best period**. Comparing only at a long period would favour prediction, and comparing only at 20 ms would hide its benefit.

## Use cases and corner cases

The figure shows one decision from measurement to transmission. It uses the values of the [worked example](#how-the-beam-id-is-chosen):

![Six steps of an AI-driven secure beam decision: measure, sense and check trust, predict, forecast beams 17 to 20, apply the secrecy limit, and transmit on beam 18](docs/images/ai-beam-pipeline.svg)

### Use cases

![Eight use cases with a legend: moving vehicle, slow user, blockage, eavesdropper, separate target, many users, neighbouring cell, and sensing privacy](docs/images/use-cases.svg)

| ID | Use case | Question answered | Policies | Main measure | Release |
| --- | --- | --- | --- | --- | --- |
| **UC1** | Vehicle at 30 to 120 km/h, both user and target | How much less often can beams be measured? | P0, P1, P2 | Mean regret | v1.0 |
| **UC2** | Slow or stationary user | Is prediction unnecessary here? | P0, P1 | Regret and probing overhead | v1.0 |
| **UC3** | Blockage by a building or vehicle | Is the alternative path chosen in time? | P0, P1, P2 | Outage duration | v1.0 |
| **UC4** | Passive eavesdropper near the user | What does secrecy cost in throughput? | P2, P3 | Secrecy outage and throughput | v1.0 |
| **UC5** | Target separate from the user | How are power and beams shared? | P2, P3 | Rate and sensing error | v2.0 |
| **UC6** | Many users in one cell | Do deadlines and fairness hold? | P0 to P3 | T2 misses, 5th percentile rate | v2.0, v3.0 |
| **UC7** | Beam collision with a neighbouring cell | Does predicted interference change the beam ID? | P1, P3 | SINR | v2.0 |
| **UC8** | Sensing privacy | What can an outsider learn about the target? | P2, P3 | Adversary's position error | v2.0 |

### Corner cases

Corner cases test the policy where its assumptions fail. Each one becomes an automated test with a fixed input and an expected reason code.

![Eight corner cases with a legend and the expected reaction of the beam policy](docs/images/corner-cases.svg)

| ID | Condition | Expected reaction | Passes when | Release |
| --- | --- | --- | --- | --- |
| **CC1** | No beam ID meets the secrecy limit | P0 beam with PDCP ciphering | Interval is counted as a secrecy outage | v1.0 |
| **CC2** | Sudden blockage | P0 search | Search starts at the next decision, and recovery time is reported | v1.0 |
| **CC3** | Sensed target is not the user | Trust gate rejects sensing | Output equals P1 | v1.0 |
| **CC4** | Two targets fit the user equally well | Sensing is masked | Output equals P1 | v1.0 |
| **CC5** | Sensing data is too old | Sensing is masked | Output equals P1, with the age in the reason code | v1.0 |
| **CC6** | False SRS or spoofed sensing | Input is rejected when angle and track disagree | False beam ID is not selected; detection rate is reported | v2.0 |
| **CC7** | User lies between two beams | Current beam is kept below a 1 dB gain | No repeated switching | v1.0 |
| **CC8** | Very close user: at 20 m and 120 km/h, a beam of the 16 × 4 array lasts 66 ms | Horizon is shortened | No forecast is used beyond the beam's life | v1.0 |
| **CC9** | Prediction misses T2 | Older valid forecast, otherwise current beam | No slot decision is lost | v1.0 |
| **CC10** | HARQ-ACK for the beam switch is missing | DCI is sent again on the old beam, then on the new one, then P0 | Contact is restored whether the DCI or the ACK was lost | v1.0 |
| **CC11** | Beam report is missing | Sample is marked invalid | Forecast runs with a mask and larger uncertainty | v1.0 |
| **CC12** | Low confidence in all beams | Top-K probing, then search | Probing cost is charged to the policy | v1.0 |
| **CC13** | New site, unlike the training data | Calibration check fails, return to P0 | P0 performance is kept | v1.1 |
| **CC14** | Cell radius above 570 m, or SSB in uplink symbols | Configuration is rejected | Error names the 3GPP limit | v1.0 |
| **CC15** | PDCP ciphering is inactive and no beam is secure | User data is paused | No user data is sent | v1.0 |
| **CC16** | Device is turned or covered by a hand | Level drops on all beams, so the beam ID is kept | No false beam change | v2.0 |

## Architecture

The design below is a proposal to build and test against. No component has been implemented in this repository yet.

### Design principles

Each principle follows from a property of predictive beamforming for secure ISAC at 28 GHz. The values come from the [system budgets](#system-budgets) and the [mathematical model](#mathematical-model-by-layer).

| Principle | Technical basis | Design rule | Tested in |
| --- | --- | --- | --- |
| **1. Predict averaged RSRP per beam ID, not instantaneous CSI** | At 120 km/h the channel phase changes within 0.14 ms, but at 100 m a beam stays valid for 664 ms with 8 elements and 166 ms with 32 | The predictor outputs the mean and deviation of L1-RSRP at `t + Δ`, for `Δ` up to the measurement period plus the decision path | M1 |
| **2. Forecast all 64 beam IDs, then select** | The strongest beam may fail the secrecy limit, as beam 19 does in the [worked example](#how-the-beam-id-is-chosen) | The predictor never selects a beam. The policy ranks the 64 forecasts, applies the limits, and picks the best allowed ID | M1, M4 |
| **3. Use sensing only when it improves the beam decision** | Sensing with 56 symbols takes 6.7% of downlink symbols if repeated every 10 ms, and 0.84% every 80 ms. A 3° angle error costs 0.6 dB with 8 elements and 14.6 dB with 32 | Sensing enters the predictor only if it is fresh, consistent with the track, and matched to the user. A geometric beam ID also needs line of sight and an angle error below a quarter of the beamwidth | M3 |
| **4. Apply secrecy as a limit on each beam ID** | At 100 m NLOS, 5% secrecy outage at 1 bit/s/Hz requires the eavesdropper's mean SINR to be 8.5 dB below the user's with a perfect forecast, and 11.7 dB with a 3 dB forecast error | Beam IDs with $`P_{\text{out},b} > \epsilon`$ are removed before the rate is maximized, so a higher rate cannot compensate for lost secrecy | M4 |
| **5. Share power and beam direction between functions explicitly** | With $`\alpha = 0.8`$, a separate sensing stream towards the user limits user SINR to 6 dB. Sensing with the user's own signal avoids this. Illuminating a target that is also the eavesdropper raises its SINR | The data signal is reused for sensing when the user is the target. Otherwise $`\alpha`$ is chosen subject to the user SINR, sensing error, and secrecy limits together | M3, M4 |
| **6. Finish the decision before the beam is needed** | Measurement, transport, inference, policy, and switching must all fit within `Δ` | The policy checks the remaining time before TCI indication. If it is too short, the current beam is kept and the P0 search starts | M5 |
| **7. Compare methods at equal radio time and energy** | Hierarchical search needs only 16 measurements. Single-user inference at 10 mJ exceeds the 2.3 mJ saved by measuring 12 beams in place of 64 | Gains are reported as net throughput and delivered bits per joule, against P0 at its best measurement period | M1 to M5 |

All predictors, from the Kalman filter and GRU to Granite TTM and Chronos-2, receive the same `Observation` record, with no data newer than time `t`, and return the same `BeamForecast` record. Differences in regret can then be attributed to the predictor.

### System view

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    CH["Scenario: Sionna RT, DeepMIMO, or DeepSense 6G"]
    CH --> CM["L1-RSRP of 8 to 16 measured beams"]
    CH --> SE["Target range, angle, Doppler"]
    CM --> P1["Communication-only predictor"]
    CM --> P2["Sensing-aided predictor"]
    SE --> TG{{"Trust gate passed?"}}
    TG -->|no| P1
    TG -->|yes| P2
    P1 --> BF["Forecast: RSRP and deviation of 64 beam IDs at t + Δ"]
    P2 --> BF
    BF --> PO{{"Allowed beam ID before deadline?"}}
    PO -->|yes| BD["Selected beam ID"]
    PO -->|no| P0["Conventional NR beam management"]
    BD --> EV["Evaluate against the true channel at t + Δ"]
    P0 --> EV
```

### ISAC sensing modes

ISAC can sense in several ways, which differ in who sends, who receives, and where the target angle becomes known. This matters here because the beam ID needs the angle **at the serving base station**.

![Seven ISAC sensing modes with a legend: base station monostatic, base station to base station, downlink, uplink, device monostatic, device to device, and multistatic](docs/images/isac-sensing-modes.svg)

For a transmitter at distance $`R_1`$ and a receiver at distance $`R_2`$ from the target, the echo power is:

```math
P_{\text{echo}} = \frac{P_{\text{tx}}\, G_{\text{tx}}\, G_{\text{rx}}\, \lambda^2\, \sigma}{(4\pi)^3\, R_1^2\, R_2^2\, L}
```

| Mode | Example distances | Echo power | Echo SINR after processing | Use for beam ID selection | Secrecy and privacy |
| --- | --- | ---: | ---: | --- | --- |
| **A. Base station monostatic** | 100 m, 100 m | −76.3 dBm | 54.2 dB | Direct: angle at the serving site | Target data stays in the base station |
| **B. Base station to base station** | 100 m, 300 m | −85.8 dBm | 48.2 dB | Angle must be converted from the second site | Target data crosses Xn |
| **C. Downlink, device receives** | 100 m, 50 m | −82.3 dBm | 48.7 dB | Indirect: the device must report | The device learns about the target |
| **D. Uplink, device sends SRS** | 50 m, 100 m | −89.3 dBm | 44.7 dB | Direct: angle at the serving site | Target data stays in the base station, but others can also receive SRS |
| **E. Device monostatic** | 50 m, 50 m | −95.3 dBm | 35.7 dB | Needs the device's position and orientation | The device holds the target data |
| **F. Device to device** | 50 m, 50 m | −95.3 dBm | 35.7 dB | Needs both device positions | Two devices hold the target data |
| **G. Multistatic** | Combination | Sum of views | Best of the views or higher | Useful when one path is blocked | More nodes to protect |

The devices transmit 23 dBm and the base stations 30 dBm. Values include 53 dB of processing gain and no clutter. Mode A includes self-interference at 110 dB isolation; mode E does not, so its value is an upper limit.

**Consequences for this study**

- Every mode exceeds the 30 dB clutter ceiling of the [SINR evaluation](#sinr-evaluation-for-beam-id-selection). The choice therefore depends on isolation, timing, and privacy more than on power.
- **Mode A** is the main simulated mode in M3, because it gives the angle where it is needed.
- **Mode D** is the second mode in M3. It needs no full-duplex radio, and the NVIDIA Aerial ISAC SDK provides measured SRS captures.
- **Modes B and G** are options for blockage and eavesdropper tracking in M4. A timing error of 10 ns between sites shifts the measured path by 3 m.
- **Mode C** is examined only for privacy, as a device that receives echoes can act as a sensing eavesdropper. **Modes E and F** are out of scope.

### ISAC beamforming modes

The sensing mode decides who sends and receives. The beamforming mode decides how the base station's antenna serves the user and the target.

![Calculated beam patterns with a legend: shared beam, time-shared beams, joint beam, and secure beam with a null towards the eavesdropper](docs/images/isac-beam-modes.svg)

| Mode | When it applies | Effect on the user | Effect on sensing | Effect on secrecy |
| --- | --- | --- | --- | --- |
| **1. Shared beam** | User is the target | None | Full gain | Same as the data beam |
| **2. Time-shared beams** | Target is elsewhere, analog hardware | Loses the sensing symbols, 0.84% to 6.7% | Full gain during sensing | Sensing beam carries no user data |
| **3. Joint beam** | Target is elsewhere, amplitude control available | −1.0 dB, plus interference if the sensing stream is not cancelled | −6.8 dB | Part of the signal goes towards the target |
| **4. Secure beam with null** | Eavesdropper angle is known | −0.2 dB at 6° separation | Depends on target angle | Eavesdropper gain is strongly reduced |

If the target is also the eavesdropper, mode 3 points a data lobe at it. In that case the policy uses mode 2, or a sensing stream without user data.

### Antenna element configuration

The number of elements in a row sets the beamwidth, and so decides how quickly a beam becomes outdated and how near an eavesdropper can be. The study keeps 64 elements and 64 beam IDs and changes only the layout, so that differences come from the beam shape and not from gain or power.

![Three antenna layouts with 64 elements, their horizontal beam patterns, and a legend](docs/images/antenna-elements.svg)

| Layout | Horizontal beamwidth | Vertical beamwidth | Role in the study |
| --- | ---: | ---: | --- |
| **8 × 8** | 12.7° | 13° | Control case: beams age slowly |
| **16 × 4** | 6.3° | 26° | Main case: balance of ageing and coverage |
| **32 × 2** | 3.2° | 53° | Hardest case: prediction is essential, and secrecy is best |

A wide row improves secrecy and angle accuracy, but it makes prediction more important. The wider vertical beam suits users on a road, and is less suitable for users on different floors or for drones.

### Role of SRS in beamforming

SRS is an uplink reference signal sent by the device. It supports this design in three ways:

| Use | How it works | Value for this study | Limit |
| --- | --- | --- | --- |
| **Beam quality for prediction** | The base station measures SRS on its receive beams and applies the result to the downlink | The network sees every measured beam, not only the four in a report | Needs calibrated transmit and receive chains, so that the best receive beam is also the best transmit beam |
| **Channel-based weights** | In TDD, the uplink channel gives the downlink weights, $`\mathbf{w} \propto \hat{\mathbf{h}}`$ | Can avoid codebook loss, up to 3.9 dB | Needs digital or hybrid hardware. At 120 km/h the channel phase is valid for only about 0.14 ms |
| **Sensing, mode D** | Echoes of SRS give target range and angle | No full-duplex radio needed | Device power is 7 dB lower |

- **Link budget:** at 100 m NLOS, SRS over the full 400 MHz arrives at 4.2 dB SINR, against 8.2 dB in the downlink. The device sends 7 dB less power, and the base station has a 3 dB lower noise figure. A narrower SRS bandwidth or averaging recovers the difference.
- **Overhead:** with analog beamforming, each receive beam needs its own SRS symbol, so 16 beams cost 16 symbols. Release 15 allows SRS only in the last 6 symbols of a slot, so this takes two DDDSU periods ([uplink limits](#uplink-timing-and-3gpp-limits)). With digital reception, one symbol measures all 64 beams.
- **Secrecy:** SRS removes the need to report beam quality over the air. However, an attacker can send a false SRS to draw a beam towards itself, so the trust gate also compares the SRS angle with the sensed track.
- **Decision for this study:** at high speed, SRS is used to measure **averaged beam quality per beam ID**, not to calculate weights directly. M1 compares two inputs at equal overhead: CSI-RS with four-beam reports, and SRS measured at the base station. SRS-based weights are tested only at low speed in M4.

### Components and interfaces

| Component | Responsibility | Input | Output |
| --- | --- | --- | --- |
| Scenario source | Produce channels, trajectories, and target states | Scene, speed, array, and codebook settings; seed | Time-stamped channels and ground truth |
| Observation layer | Build features as the network would see them, including noise, delay, and missing samples | Channels, sensing measurements | `Observation` |
| Trust gate | Accept or reject sensing input, and record why | `Observation` | `Observation` with sensing kept or masked |
| Predictor | Forecast the quality of each beam at `t + Δ` | `Observation`, horizon `Δ` | `BeamForecast` |
| Beam policy | Choose the beam or a small probing set under the configured limits | `BeamForecast`, security and resource limits | `BeamDecision` |
| Evaluator | Replay each decision against the true channel at `t + Δ` | `BeamDecision`, ground truth | Metrics by scenario, speed, and horizon |

The three records passed between components are:

| Record | Minimum fields |
| --- | --- |
| `Observation` | Timestamp, beam-measurement history, optional CSI, optional sensing state, age of each input, validity mask |
| `BeamForecast` | Target time, predicted RSRP for every beam ID, predicted interference level, uncertainty of each, model version, inference time |
| `BeamDecision` | Selected communication beam ID, optional sensing beam ID, Top-K shortlist, probing set, fallback level used, reason code, predicted secrecy margin |

### Timing budget

A forecast is only useful if it arrives before the beam has to be applied:

```math
\Delta \ge T_{\text{measure}} + T_{\text{transport}} + T_{\text{align}} + T_{\text{inference}} + T_{\text{policy}} + T_{\text{switch}}
```

![Beam decision timing: each delay from measurement to beam use, and the gain loss if the old beam is kept](docs/images/beam-timing.svg)

The delays are listed under [signalling delay](#signalling-delay-and-prediction-horizon). Measure every term and report the 95th or 99th percentile as well as the mean. Count a forecast that misses its deadline as a fallback, and keep it in the results.

### Decision rule

The policy selects from the candidate beams $`\mathcal{B}`$, using expected rate at application time and the limits set for the experiment:

```math
b^\star = \arg\max_{b \in \mathcal{B}} \; \mathbb{E}\left[R_b(t+\Delta)\right]
\quad \text{subject to} \quad
\Pr\left[R^{\text{sec}}_b < R_{\min}\right] \le \epsilon,\quad
E_{\text{sense}} \le E_{\max},\quad
C_{\text{probe}} \le C_{\max}
```

Here $`R^{\text{sec}}_b = \left[R_b - \max_e R_{e,b}\right]^+`$ is the secrecy rate against non-colluding eavesdroppers $`e`$, $`E_{\text{sense}}`$ is the sensing error, and $`C_{\text{probe}}`$ is the probing cost. Colluding eavesdroppers need a joint rate in place of the maximum. The eavesdropper channel is normally unknown, so state whether it is assumed known, bounded, or statistical. If no beam meets the limits, the policy uses the P0 beam with PDCP ciphering and counts the interval as a secrecy outage ([reasons](#why-transmission-continues-when-no-beam-id-is-secure)).

### Beam prediction and beam ID selection

This section shows how a beam ID gets from measurement to transmission. The codebook has $`N`$ beams, and each **beam ID** is the index of one fixed beam direction. The examples use $`N = 64`$.

**Stage A: predict and apply limits**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    S1["Step 1: Measure L1-RSRP of 8 to 16 beam IDs"] --> S2["Step 2: Add to RSRP history and tag age"]
    S2 --> S3["Step 3: Predict RSRP mean and deviation of 64 IDs at t + Δ"]
    SN["Trusted target angle from sensing, if available"] --> S3
    S3 --> S4["Step 4: Add interference forecast, get SINR and rate"]
    S4 --> S5["Step 5: Keep Top-4 IDs by expected rate"]
    S5 --> S6["Step 6: Remove IDs over the secrecy, sensing, or probing limit"]
    S6 --> D1{{"Allowed ID in Top-4?"}}
    D1 -->|yes| OK(["Allowed IDs: go to Stage B"])
    D1 -->|no| D2{{"Allowed ID among all 64?"}}
    D2 -->|yes| OK
    D2 -->|no| NO(["No allowed ID: go to Stage D"])
```

**Stage B: confirm the choice**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    IN(["Allowed IDs from Stage A"]) --> D3{{"Step 7: Top-1 probability at least 0.9?"}}
    D3 -->|yes| S9["Step 9: Select allowed ID with highest expected rate"]
    D3 -->|no| D4{{"Step 8: Top-K probability at least 0.9?"}}
    D4 -->|yes| PR["Probe the shortlisted IDs"]
    D4 -->|no| SW["Hierarchical search, 16 beams"]
    PR --> UP["Update RSRP and reapply limits"]
    SW --> UP
    UP --> D5{{"Any allowed ID?"}}
    D5 -->|yes| S9
    D5 -->|no| NO(["No allowed ID: go to Stage D"])
    S9 --> OK(["Selected ID: go to Stage C"])
```

**Stage C: switch in time**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    IN(["Selected ID"]) --> D6{{"Step 10: Current beam within limits?"}}
    D6 -->|yes| D7{{"RSRP gain at least 3 dB?"}}
    D7 -->|no| K1["Keep current beam ID"]
    D7 -->|yes| D8{{"Step 11: Time left for TCI and switching?"}}
    D6 -->|no| D8
    D8 -->|yes| S12["Step 12: Indicate TCI state, switch beam"]
    D8 -->|no| F2["Keep current beam, start P0 search"]
    K1 --> S13["Step 13: Record regret, secrecy margin, reason code"]
    S12 --> S13
    F2 --> S13
```

**Stage D: no allowed beam ID**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    NO(["No allowed ID from Stage A or B"]) --> F0{{"PDCP ciphering active?"}}
    F0 -->|yes| F1["Use P0 beam, count secrecy outage"]
    F0 -->|no| F3["Pause user data"]
    F1 --> S13["Step 13: Record regret, secrecy margin, reason code"]
    F3 --> S13
```

#### How beams are predicted

Two kinds of prediction are combined. They follow the beam-management cases studied in [3GPP TR 38.843](https://www.3gpp.org/dynareport/38843.htm), where a measured set of beams (Set B) is used to predict a larger or different set (Set A).

| Prediction | Question answered | Input | Output |
| --- | --- | --- | --- |
| **Spatial** (BM-Case1) | How good are the beams that were not measured? | RSRP of a subset, such as 16 of 64 beams | Quality of all 64 beams now |
| **Temporal** (BM-Case2) | How good will each beam be when it is applied? | Recent history of those measurements | Quality of all 64 beams at `t + Δ` |
| **Sensing-aided** (this study) | Where will the target be, and is a path about to be blocked? | Target range, angle, velocity, and their age | Adjusted quality of all 64 beams at `t + Δ` |

The model predicts a **quality value for every beam ID**, not a single ID. This keeps good alternatives available when the strongest beam fails a security limit. Training labels are the true RSRP of every beam at `t + Δ`, and the loss rewards both accurate values and correct ranking of the best beams.

#### From sensed target to beam ID

**Stage A: detect, track, and match the target**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    A["Step 1: Receive echoes of SSB, CSI-RS, or sensing symbols"] --> B["Step 2: Form range-Doppler-angle map, suppress clutter"]
    B --> C{{"Step 3: Target above CFAR threshold?"}}
    C -->|yes| D["Step 4: Estimate range, angle, radial speed, variances"]
    D --> E{{"Step 5: Fresh and consistent with track?"}}
    E -->|yes| F["Step 6: Update Kalman track"]
    F --> G{{"Step 7: Range matches timing advance, angle matches serving beam?"}}
    G -->|yes| OK(["Trusted track: go to Stage B"])
    C -->|no| X(["Use P1 with RSRP history only"])
    E -->|no| X
    G -->|no| X
```

**Stage B: convert the track to a beam ID**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    IN(["Trusted track from Stage A"]) --> H["Step 8: Project angle and variance to t + Δ"]
    H --> I{{"Step 9: Line of sight expected?"}}
    I -->|no| J["Pass track and blockage flag"]
    I -->|yes| K{{"Step 10: Angle error below a quarter beamwidth?"}}
    K -->|no| L["Pass track and variance"]
    K -->|yes| M["Step 11: Map angle to geometric beam ID"]
    J --> N["Step 12: P2 predicts RSRP of 64 beam IDs"]
    L --> N
    M --> N
```

- **Track (Steps 1 to 6):** estimate the target's angle and motion from several sensing updates. One Doppler measurement gives only radial speed, so the angular rate must come from tracking over time.
- **Associate (Step 7):** match the sensed target to the served user, using position and communication measurements. Without a confident match, sensing is not used for that user.
- **Project (Steps 8 to 10):** predict the angle at application time, $`\hat\theta(t+\Delta)`$, with its uncertainty.
- **Map (Step 11):** find the beam ID that points best in that direction:

```math
b_{\text{geo}} = \arg\max_{b \in \{1,\dots,N\}} \left| \mathbf{a}^{H}\!\left(\hat\theta(t+\Delta)\right) \mathbf{w}_b \right|^2
```

Here $`\mathbf{a}`$ is the array response and $`\mathbf{w}_b`$ is the beam with ID $`b`$. This works for a clear line of sight. With blockage or strong reflections the best beam may point elsewhere, so the angle and $`b_{\text{geo}}`$ are inputs to the predictor and never the final choice.

| Target case | Beam IDs selected | Used in |
| --- | --- | --- |
| The served user is also the sensed target, such as a connected vehicle | One ID serves both functions | M3, first scope |
| The sensed target is a separate object | A pair: communication ID and sensing ID, which share power and time | M4 extension |

#### How the beam ID is chosen

The flowcharts above use these definitions. The numeric values are proposed and are tuned on validation data.

| Term | Definition | Proposed value |
| --- | --- | --- |
| **Top-1 probability** | Probability that the top allowed beam ID is the best allowed ID at `t + Δ`, from the forecast mean and deviation | Select directly at 0.9 or above |
| **Top-K probability** | Probability that the shortlist contains the best ID | Probe the shortlist at 0.9 or above, otherwise search |
| **Secrecy limit** | Secrecy outage $`P_{\text{out},b}`$ for each beam ID | At most 5% |
| **Switching margin** | Predicted RSRP gain required to leave a beam that is still allowed | 1 dB |
| **Secrecy infeasible** | No beam ID meets the limits, so physical-layer secrecy is not claimed for that interval | P0 beam with PDCP ciphering; counted as a secrecy outage |
| **Deadline missed** | Remaining time is shorter than TCI indication plus beam switching | Keep current beam and start P0; counted as a fallback, and as a secrecy outage if the current beam breaks the limit |

A current beam that breaks a limit is replaced even when the RSRP gain is below the margin.

#### Why transmission continues when no beam ID is secure

When secrecy is infeasible, the policy transmits on the P0 beam with PDCP ciphering and does not stop. The reasons are:

1. **The two protections are independent.** Beam selection limits the eavesdropper's SINR. PDCP ciphering protects the data even when the eavesdropper receives the signal perfectly. Losing the first does not remove the second.
2. **Stopping creates a certain outage to avoid a possible one.** $`P_{\text{out},b}`$ above 5% means the secrecy target may be missed. Stopping reduces throughput to zero. At 758 Mbit/s, a 160 ms pause queues 15.2 MB.
3. **Stopping can prolong the problem.** Without transmission on the serving beam, the RSRP history ages and the next forecast becomes less certain. Echoes of the data signal are also lost for tracking.
4. **An attacker could exploit a stop rule.** Spoofed sensing that makes every beam appear insecure would become a denial-of-service attack.

**What ciphering does not protect:** beam IDs, transmission timing, signal strength, and target information carried by the echoes remain observable. The fallback therefore protects data content only, and sensing leakage is still measured during these intervals.

| Condition | Rule |
| --- | --- |
| Ciphering | PDCP user-plane ciphering must be active with a non-null algorithm. If it is not, the policy pauses user data. |
| Accounting | The interval counts as a secrecy outage, so P3 gains no secrecy credit from the fallback. |
| Return | The limits are checked again at every decision, and P3 resumes as soon as one beam ID is allowed. |
| Comparison | M4 also tests a rule that pauses user data, and reports throughput, delay, and secrecy outage for both. |

**Worked example** (illustrative numbers, `Δ` = 80 ms, secrecy outage limit 5%). A vehicle is moving from beam 17 towards beam 19:

| Beam ID | RSRP now | Predicted RSRP at `t + Δ` | Expected rate | Secrecy outage | Outcome |
| ---: | ---: | ---: | ---: | ---: | --- |
| 17 | −78 dBm | −88 dBm | 410 Mbps | 2% | Best now, but fading |
| 18 | −82 dBm | −81 dBm | 620 Mbps | 3% | **Selected by P3** |
| 19 | −86 dBm | −79 dBm | 680 Mbps | 9% | Highest rate, but breaks the secrecy limit |
| 20 | −91 dBm | −84 dBm | 540 Mbps | 4% | Allowed backup |

P0 stays on beam 17, because it is the strongest when measured. Its predicted RSRP is 7 dB below beam 18, so the 1 dB switching margin is met. P1 or P2 would choose beam 19 if their forecast matched this table. P3 chooses beam 18 and gives up 60 Mbps to meet the secrecy limit. The example shows three separate effects to measure: prediction gain, sensing gain, and security cost.

### Cross-layer design

A predicted beam ID affects more than the antenna. It changes which reference signals are sent, what the device reports, when the beam can be switched, and which users can be scheduled together.

#### Impact by layer

| Layer | Function in NR | Change introduced by prediction | Parameters to study |
| --- | --- | --- | --- |
| **RF and antenna** | Analog beam formed by phase shifters | Beams are prepared before the user arrives | Array size, phase-shifter resolution, switching time |
| **Beamforming** | Codebook of weight vectors, one per beam ID | Codebook is searched by predicted rank | Codebook size, oversampling, wide and narrow beams |
| **PHY** | SSB and CSI-RS measurement, L1-RSRP reporting, link adaptation | Fewer beams measured; MCS selected for the channel at `t + Δ` | CSI-RS resources and period, reported beams, RSRP quantization |
| **MAC beam control** | TCI state activation and indication, beam failure recovery | TCI state is indicated ahead of the channel change | Indication delay, failure thresholds, switching margin |
| **MAC scheduler** | Allocates users, slots, and resource blocks | Uses predicted rate per user and beam; reserves sensing and probing slots | Fairness, users per beam, sensing share |
| **RRC** | Configures measurement resources, reports, and TCI states | Provides the measured set and the candidate set | Resource sets, report period, TCI state list |
| **PDCP** | Ciphering and integrity protection | Unchanged; physical-layer secrecy is an added measure | None |

#### Beamforming weights and configuration

For a half-wavelength uniform linear array with $`M`$ elements, beam ID $`b`$ maps to one steering angle $`\theta_b`$ and one weight vector:

```math
[\mathbf{w}_b]_m = \frac{1}{\sqrt{M}}\, e^{\,j\pi m \sin\theta_b}, \qquad m = 0,\dots,M-1
```

A planar array uses the Kronecker product of a horizontal and a vertical vector. Three weight designs are studied in increasing order of hardware demand:

| Design | Weights | Hardware | Used in |
| --- | --- | --- | --- |
| **Codebook selection** | $`\mathbf{w}_b`$ chosen by beam ID | Analog beamforming | M1 to M3 |
| **Joint beam** | $`\mathbf{w} \propto \sqrt{\alpha}\,\mathbf{w}_{\text{comm}} + \sqrt{1-\alpha}\,\mathbf{w}_{\text{sense}}`$, where $`\alpha`$ sets the split between functions | Amplitude and phase control, or hybrid beamforming | M4 |
| **Secure beam** | $`\mathbf{w}_b`$ projected away from the estimated eavesdropper direction $`\mathbf{a}_e`$ | Hybrid or digital beamforming | M4 |

The secure weights, before power normalization, are:

```math
\tilde{\mathbf{w}}_b = \left(\mathbf{I} - \frac{\mathbf{a}_e \mathbf{a}_e^{H}}{\lVert \mathbf{a}_e \rVert^2}\right)\mathbf{w}_b
```

This null is only as accurate as the estimate of the eavesdropper's direction. It also reduces user gain when the two directions are close, so M4 varies the angular separation and the angle error.

#### Beam search

| Search method | Beam measurements for 64 beams | Main limitation |
| --- | ---: | --- |
| Exhaustive sweep | 64 | Measurements age during and after the sweep |
| Hierarchical: 8 wide, then 8 narrow | 16 | A wrong wide beam misdirects the second stage; wide beams have lower gain |
| Prediction: 16 measured, then Top-4 | 20 | Depends on prediction accuracy |
| Prediction: 8 measured, then Top-4 | 12 | Less input information for the model |
| Prediction: 8 measured, direct selection | 8 | No check before use |

Hierarchical search already needs only 16 measurements. Prediction must therefore use fewer measurements, or give lower regret at application time, to be worthwhile. P0 includes both the exhaustive and the hierarchical search.

#### Scheduler interaction

With analog beamforming, one antenna panel serves one beam direction at a time, so only users covered by that beam can share the same symbols. The scheduler therefore chooses the beam and the users together. A proportional-fair form using predicted rates is:

```math
b^\star(t+\Delta) = \arg\max_{b} \sum_{u \in \mathcal{U}_b} \frac{\hat R_{u,b}(t+\Delta)}{\bar R_u(t)}
```

$`\mathcal{U}_b`$ is the set of users that can be co-scheduled on beam $`b`$, $`\hat R_{u,b}`$ is the predicted rate for the scheduled resources, and $`\bar R_u`$ is the user's average past rate. The security and sensing limits of the [decision rule](#decision-rule) still apply.

- **Resource split:** data, CSI-RS, and sensing compete for the same slots.
- **Link adaptation:** an overestimated rate raises the block error rate and HARQ retransmissions, so the MCS is selected with a margin based on forecast uncertainty.
- **Scope:** M1 to M3 use one user, where this reduces to highest predicted rate. A multi-user extension follows in M4. The full list of algorithms is in [RRM algorithms](#rrm-algorithms-in-the-scheduler).

#### NR constraints on the predictor

- **Measurement timing:** SSBs are commonly sent every 20 ms, so a 20 ms horizon may span one SSB period. CSI-RS can supply more frequent samples at extra overhead.
- **Limited reports:** conventional L1-RSRP reporting returns only a few beams per report, up to four in the basic configuration. A network-side model therefore may not see all 16 measured beams. The study compares a full-input case with a four-beam report.
- **Quantized input:** reported RSRP has steps of 1 dB for the strongest beam and 2 dB for the others. The same quantization is applied in training and testing.
- **Beam application delay:** the new TCI state takes effect only after the indication and device processing time, which is part of $`T_{\text{switch}}`$.

Check these values against [TS 38.214](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216) and related specifications for the release being simulated.

### System budgets

Four budgets determine whether a better beam ID produces a better system: link, pointing, radio resource, and energy. The values below are calculated from the stated assumptions and are starting points for M0.

| Parameter | Assumed value |
| --- | --- |
| Carrier, bandwidth, subcarrier spacing | 28 GHz, 400 MHz, 120 kHz |
| Base station | 64 elements in any [layout](#antenna-element-configuration), 5 dBi each, 30 dBm transmit power, 53.1 dBm EIRP, 7 dB noise figure |
| Device | 4 elements, 11.0 dBi array gain, 10 dB noise figure |
| Additional losses | 10 dB (implementation, polarization, body or vehicle loss) |
| Path loss | 3GPP TR 38.901 urban micro, LOS and NLOS, without shadowing |
| Peak spectral efficiency | 7.4 bit/s/Hz (256-QAM), reached at 22.3 dB SINR by the Shannon formula |

#### Communication link budget

```math
\mathrm{SINR}_u = P_{\text{tx}} + G_{\text{tx}}(\theta_u - \theta_b) + G_{\text{rx}} - PL(d) - L - 10\log_{10}\left(10^{N_u/10} + \sum_j 10^{I_j/10}\right)
```

All terms are in dB or dBm. $`N_u`$ = −174 + 10 log₁₀(B) + NF = −78.0 dBm is the noise power, and $`I_j`$ is the interference from cell $`j`$. The table uses the average interference case of the [SINR evaluation](#sinr-evaluation-for-beam-id-selection).

Beam misalignment enters through $`G_{\text{tx}}(\theta_u - \theta_b)`$. Its effect on rate depends on the SINR margin:

| Link | Path loss | SINR | Rate, aligned | Rate, 3 dB misalignment | Rate, 10 dB misalignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 m LOS | 103.3 dB | 28.7 dB | 7.40 bit/s/Hz | 7.40 (0%) | 6.24 (−16%) |
| 200 m LOS | 109.7 dB | 22.4 dB | 7.40 bit/s/Hz | 6.46 (−13%) | 4.20 (−43%) |
| 100 m NLOS | 123.8 dB | 8.2 dB | 2.94 bit/s/Hz | 2.12 (−28%) | 0.74 (−75%) |
| 200 m NLOS | 134.5 dB | −2.4 dB | 0.66 bit/s/Hz | 0.37 (−44%) | 0.08 (−88%) |

**Design consequence:** at 100 m LOS, a 3 dB beam error costs no rate because the link is already at peak MCS. Rate-based regret is informative at the cell edge, in NLOS, and under blockage, so these conditions must be in the test set.

#### Sensing link budget

For monostatic sensing with target cross-section $`\sigma`$, the received echo power is:

```math
P_{\text{echo}} = \frac{P_{\text{tx}}\, G_{\text{tx}}\, G_{\text{rx}}\, \lambda^2\, \sigma}{(4\pi)^3\, R^4\, L}
```

With $`\sigma`$ = 10 dBsm (vehicle) and base-station array gain on transmit and receive, the echo is −64.2 dBm at 50 m, −76.3 dBm at 100 m, and −88.3 dBm at 200 m. Coherent processing of 56 symbols, or $`T_s`$ = 0.5 ms in total, adds 53 dB against noise. A beam error is counted twice, because it reduces both transmit and receive gain. The resulting echo SINR, with self-interference and clutter, is given in the [SINR evaluation](#sinr-evaluation-for-beam-id-selection).

#### Secrecy link budget

The eavesdropper's SINR follows the same equation with its own distance and the gain $`G_{\text{tx}}(\theta_e - \theta_b)`$. The secrecy rate is then:

```math
R^{\text{sec}}_b = B\left[\min\left(\log_2(1+\mathrm{SINR}_u),\, 7.4\right) - \log_2(1+\mathrm{SINR}_e)\right]^+
```

At high SINR, equal distance, and equal receivers, the uncapped secrecy rate depends only on the gain ratio. A −13 dB sidelobe gives about 4.3 bit/s/Hz. The peak-MCS limit applies to the user but not to the eavesdropper, so extra transmit power beyond that limit **reduces** secrecy.

#### Pointing budget

The angle error at application time combines independent terms:

```math
\sigma_\theta^2 = \sigma_{\text{sense}}^2 + \left(\frac{\sigma_v \Delta}{R}\right)^2 + \sigma_{\text{cal}}^2
```

$`\sigma_v`$ is the cross-range velocity error and $`\sigma_{\text{cal}}`$ is the array calibration error. The codebook grid adds a further deterministic error. For a side-on target and $`\Delta`$ = 160 ms:

| Quantity | Value |
| --- | --- |
| User movement at 120 km/h | 6.1° at 50 m, 3.1° at 100 m, 1.5° at 200 m |
| Error from a 1 m/s velocity error | 0.18° at 50 m, 0.09° at 100 m |
| Half-power beamwidth | 12.7° (8 elements), 6.3° (16), 3.2° (32) |
| Gain loss at 3° error | 0.6 dB (8 elements), 2.7 dB (16), 14.6 dB (32) |
| Worst-case loss between adjacent DFT beams | 3.9 dB for any size, without oversampling |

**Design consequence:** in LOS, a kinematic tracker already predicts the angle to a fraction of a beamwidth, which makes the Kalman filter a strong baseline. A learned predictor is expected to add most in NLOS, under blockage, and with larger arrays. Arrays of 16 and 32 elements per row and an oversampled codebook are therefore included.

#### Radio resource budget

One beam measurement occupies one OFDM symbol (8.93 µs including the average cyclic prefix). The overhead is the share of time used:

| Beams measured | 20 ms period | 5 ms period |
| ---: | ---: | ---: |
| 64 (exhaustive) | 2.9% | 11.4% |
| 16 (hierarchical) | 0.7% | 2.9% |
| 12 (8 measured + Top-4) | 0.5% | 2.1% |
| 8 (direct selection) | 0.4% | 1.4% |

**Design consequence:** moving from 16 to 12 beams saves less than 1% of radio time in both cases. The saving comes from measuring less often: a 64-beam sweep takes 3.85% of downlink symbols every 20 ms, and 0.48% every 160 ms. Sensing with 56 symbols every 10 ms takes 6.7%, which exceeds that saving, while sensing every 80 ms takes 0.84%. The sensing period is therefore studied together with the measurement period.

#### Energy budget

The energy used per beam decision, and the resulting efficiency, are:

```math
E_{\text{dec}} = N_{\text{meas}}\, \frac{P_{\text{tx}}}{\eta_{\text{PA}}}\, T_{\text{sym}} + \frac{P_{\text{tx}}}{\eta_{\text{PA}}}\, T_s + E_{\text{proc}} + \frac{P_{\text{inf}}\, T_{\text{inf}}}{N_{\text{batch}}} + E_{\text{UE}},
\qquad
EE = \frac{\text{delivered bits}}{E_{\text{total}}}
```

With 1 W transmit power and 20% amplifier efficiency, the amplifier draws 5 W:

| Item | Energy per decision |
| --- | ---: |
| One beam measurement | 0.045 mJ |
| Saving, 64 to 12 beams | 2.3 mJ |
| Saving, 16 to 12 beams | 0.18 mJ |
| Dedicated sensing, 56 symbols | 2.5 mJ |
| Inference on a 10 W processor for 1 ms, one user | 10 mJ |
| The same inference, if a batch of 64 users takes the same time | 0.16 mJ per user |

**Design consequence:** inference for one user can use more energy than reduced beam measurement saves. An energy benefit requires a small model, batching, or more delivered bits per joule. Device energy $`E_{\text{UE}}`$ and sensing processing energy $`E_{\text{proc}}`$ are measured separately, because they fall on different parties and hardware.

### SINR evaluation for beam ID selection

SINR links the predicted beam ID to all three objectives: user rate, sensing accuracy, and secrecy. Each is evaluated per beam ID $`b`$ at application time `t + Δ`, in linear units.

#### Three SINR definitions

**User:** interference comes from the separate sensing stream, if one is used, and from neighbouring cells.

```math
\mathrm{SINR}_{u,b} = \frac{\alpha\, P_r\, g_b(\theta_u)}{(1-\alpha)\,\kappa\, P_r\, g_s(\theta_u) + \sum_j I_j + N_u}
```

$`P_r`$ is the power received with a perfectly aligned beam, $`g_b(\theta)`$ is the normalized gain of beam $`b`$ (1 at its peak), $`g_s`$ is that of the sensing beam, and $`I_j`$ is the interference from cell $`j`$. $`\kappa`$ is the share of the sensing stream the user cannot cancel: 1 for an unknown waveform, and 0 if it is known and fully cancelled.

**Echo:** interference comes from residual self-interference, with transmit-to-receive isolation $`A_{\text{SI}}`$, and from clutter left after Doppler suppression.

```math
\mathrm{SINR}_s = \left[\left(\frac{P_{\text{echo}}\, B T_s}{N_s + P_{\text{tx}}/A_{\text{SI}}}\right)^{-1} + \frac{C_{\text{res}}}{P_{\text{echo}}}\right]^{-1}
```

Self-interference is treated as noise-like, so coherent processing reduces it. Clutter residue $`C_{\text{res}}`$ gains from processing as the echo does, so it sets a ceiling.

**Eavesdropper:** the sensing stream acts as artificial noise if the eavesdropper cannot cancel it.

```math
\mathrm{SINR}_{e,b} = \frac{\alpha\, P_{r,e}\, g_b(\theta_e)}{(1-\alpha)\,\kappa_e\, P_{r,e}\, g_s(\theta_e) + N_e}
```

#### User SINR with neighbouring-cell interference

Assumptions: the neighbouring site is 400 m from the serving site, on the far side of the user, with the same transmit power. In the average case, two such cells are active half of the time, with an average gain of 5 dBi at each end because their beams point elsewhere. In a beam collision, one neighbouring beam points directly at the user.

| Serving link | Average interference, NLOS | Collision, NLOS | Collision, LOS |
| --- | ---: | ---: | ---: |
| 100 m LOS | 28.7 dB | 28.6 dB | 15.8 dB |
| 200 m LOS | 22.4 dB | 21.8 dB | 5.9 dB |
| 100 m NLOS | 8.2 dB | 8.1 dB | −4.7 dB |
| 200 m NLOS | −2.4 dB | −3.0 dB | −18.9 dB |

**Consequence:** the serving link is noise-limited on average, so the average interference changes SINR by less than 0.1 dB here. A line-of-sight beam collision lowers it by 13 to 17 dB. At 100 m NLOS the rate falls from 2.94 to 0.42 bit/s/Hz. RSRP does not show this loss, so a predictor trained only on RSRP would keep selecting a beam ID that is in collision. Interference is therefore measured and added to the forecast.

#### User SINR with a separate sensing stream

With $`\alpha`$ = 0.8, 8 elements per row, and no cancellation ($`\kappa`$ = 1):

| Sensing direction relative to user | 100 m LOS | 100 m NLOS |
| --- | ---: | ---: |
| Same direction (user is the target) | 6.0 dB | 3.6 dB |
| 10° away | 14.2 dB | 6.5 dB |
| 20° away | 18.5 dB | 7.0 dB |
| Known and cancelled stream ($`\kappa`$ = 0) | 27.7 dB | 7.2 dB |

**Consequence:** when the user is also the target, a separate sensing stream limits SINR to $`\alpha/(1-\alpha)`$, or 6 dB, at any transmit power. M3 therefore senses with the user's own data and reference signals. A separate stream is studied only in M4, for a target in another direction or as artificial noise. The NLOS column applies the same leakage ratio as a simplification.

#### Echo SINR and angle accuracy

Assumptions: 110 dB isolation, and clutter residue 30 dB below the echo (clutter 10 dB stronger than the vehicle, with 40 dB Doppler suppression).

| Range | Before processing | After processing | With clutter residue | Angle bound, 8 elements |
| ---: | ---: | ---: | ---: | ---: |
| 50 m | 13.2 dB | 66.2 dB | 30.0 dB | 0.18° |
| 100 m | 1.2 dB | 54.2 dB | 30.0 dB | 0.18° |
| 200 m | −10.8 dB | 42.2 dB | 29.7 dB | 0.18° |

**Consequence:** up to 200 m, clutter suppression limits sensing, not transmit power. The 0.18° bound is far below the quarter-beamwidth limit of 3.2°, so a longer sensing period can be tested to reduce the overhead. Targets with little movement towards or away from the base station are harder, because they cannot be separated from static clutter.

**Sensing signal:** the 56 symbols are spread over 14 TDD periods, or 8.75 ms. If they were sent together in 0.5 ms, a car passing at 120 km/h would be hidden in clutter for 59% of its path. Spreading reduces this to 3%, with the same number of symbols.

**Detection classes:** after processing, an echo SINR of 20 dB or more is good, 13 to 20 dB is poor, and below 13 dB is bad. The [sensing specification](docs/specs/sensing.md#echo-sinr-classes-at-the-base-station) gives the detection probability for each class, and the effect of rain, foliage, clutter, and blocked view.

#### Eavesdropper SINR and the allowed beam IDs

The limit on $`\overline{\mathrm{SINR}}_{e,b}`$ follows from the [secrecy test](#security-which-beam-ids-are-allowed) with $`r_{\min}`$ = 1 bit/s/Hz and 5% outage, including the 7.4 bit/s/Hz peak rate and the forecast error:

| User link | User SINR | Perfect forecast | 1 dB error | 2 dB error | 3 dB error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 m LOS | 28.7 dB | 14.4 dB | 14.4 dB | 14.4 dB | 14.4 dB |
| 200 m LOS | 22.4 dB | 14.4 dB | 14.1 dB | 13.4 dB | 12.6 dB |
| 100 m NLOS | 8.2 dB | −0.3 dB | −0.6 dB | −1.6 dB | −3.5 dB |
| 200 m NLOS | −2.4 dB | None | None | None | None |

The columns give the highest allowed mean eavesdropper SINR. At 200 m NLOS the user rate is below 1 bit/s/Hz, so no limit can be met. At 100 m LOS the user is so far above peak MCS that the error has no effect.

**Consequence:** at 100 m LOS the required 14.3 dB gap exceeds the 13 dB first-sidelobe suppression, so an eavesdropper at equal distance in a sidelobe breaks the limit. Reducing transmit power by 6.4 dB keeps the user at peak rate and lowers the gap to 7.8 dB, which the sidelobe meets. Power control is therefore applied together with beam ID selection at high SINR.

#### How SINR is used in prediction and selection

1. **Measure:** L1-RSRP gives the signal per beam ID. Interference is measured on dedicated resources, or reported as L1-SINR where the device supports it.
2. **Predict:** the model forecasts RSRP for all 64 beam IDs and the interference level at `t + Δ`, each with its deviation.
3. **Combine:** the forecast user SINR gives the expected rate and the MCS. The eavesdropper SINR gives $`P_{\text{out},b}`$.
4. **Select:** the policy picks the highest-rate beam ID that meets the secrecy limit while the echo SINR meets the angle-error limit.

#### SINR evaluation by work package

| Package | SINR quantity evaluated | Proposed criterion |
| --- | --- | --- |
| **M0** | Simulated against calculated user, echo, and eavesdropper SINR | Within 0.5 dB on a single-path channel |
| **M1** | SINR loss: best beam ID minus selected beam ID at `t + Δ` | Mean at most 0.3 dB in the primary condition, equal to about 2.8% rate loss |
| **M2** | Error deviation $`\sigma_\gamma`$ of forecast SINR, with and without interference input | At most 3 dB, which needs a 3.8 dB MCS back-off |
| **M3** | User SINR during blockage; echo SINR against clutter level | Interruption time at least 25% shorter with P2 than with P1 |
| **M4** | User-to-eavesdropper SINR gap for every selected beam ID; effect of $`\alpha`$, $`\kappa_e`$, and power control | Gap meets the table above in at least 95% of decisions |
| **M5** | SINR loss caused by late or quantized decisions | At most 0.1 dB added mean loss |

Results are reported as distributions, grouped by LOS, NLOS, blockage, and beam collision, because the average hides the collision cases.

### Mathematical model by layer

Each layer receives a quantity from the layer before it and passes one on. Together they connect a sensed target to secure user throughput. The examples use the assumptions in [System budgets](#system-budgets), a user at 120 km/h, and a 10% block error rate.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    CH["Channel: paths and Doppler"] -->|echoes| SEN["Sensing: target angle, variance"]
    CH -->|channel vector| PHY["RF, beamforming, PHY: L1-RSRP"]
    RRC["RRC: CSI-RS sets, TCI list"] --> PHY
    SEN --> AI["AI predictor: RSRP of 64 beam IDs at t + Δ"]
    PHY -->|RSRP history| AI
    AI -->|mean and deviation| SEC["Security: remove IDs over secrecy limit"]
    SEC -->|allowed IDs| MAC["MAC beam control: beam ID and TCI state"]
    MAC -->|beam ID, overhead| SCH["MAC scheduler: users, MCS, sensing share"]
    SCH -->|net throughput| UP["RLC and PDCP: buffering, ciphering"]
```

The selected TCI state sets the RF and beamforming weights used at `t + Δ`, which closes the loop.

| Layer | Input | Output passed on |
| --- | --- | --- |
| Channel | Position, velocity, paths | Channel vector, beam dwell time |
| RF and antenna | Ideal weights | Realized weights with hardware loss |
| Beamforming | Realized weights, predicted angle | RSRP of each beam ID |
| PHY | RSRP of each beam ID | SINR, MCS, angle accuracy |
| MAC beam control | Predicted RSRP and its error | Beam ID, number of measurements |
| RRC | Measured and candidate beam sets | Report size and delay |
| MAC scheduler | Rate, overhead, error rate | Net throughput |
| RLC and PDCP | Net throughput, outage time | Buffer demand |
| Security | User and eavesdropper SINR | Secrecy outage, allowed beam IDs |

#### Channel: how long a beam remains valid

```math
\mathbf{h}(t) = \sum_{l=1}^{L_p} \alpha_l\, e^{\,j 2\pi \nu_l t}\, \mathbf{a}(\theta_l(t)),
\qquad T_c \approx \frac{0.423\, c}{v f_c},
\qquad T_{\text{dwell}} \approx \frac{R\, \theta_{\text{3dB}}}{v_\perp}
```

$`L_p`$ is the number of paths, with gain $`\alpha_l`$ and Doppler shift $`\nu_l`$. $`T_c`$ is the channel coherence time, $`\theta_{\text{3dB}}`$ is the half-power beamwidth in radians, and $`v_\perp`$ is the speed across the beam.

- **Example:** the maximum Doppler shift is 3.1 kHz and $`T_c`$ is 0.14 ms. At 100 m, $`T_{\text{dwell}}`$ is 664 ms with 8 elements and 166 ms with 32.
- **Consequence:** the channel phase changes within about one slot, but the best beam lasts for hundreds of milliseconds. At horizons of 20 to 160 ms the model must predict averaged RSRP per beam ID, not instantaneous CSI.

#### RF and antenna: hardware loss

```math
L_{\text{PS}} = -20\log_{10}\frac{\sin(\pi/2^q)}{\pi/2^q},
\qquad \Delta\theta_{\text{squint}} \approx \frac{\Delta f}{f_c}\tan\theta_b
```

$`q`$ is the phase-shifter resolution in bits and $`\Delta f`$ is the offset from the carrier frequency.

- **Example:** the loss is 0.9 dB with 2 bits and 0.2 dB with 3 bits. At the edge of a 400 MHz band and a 60° steering angle, squint is 0.7°.
- **Consequence:** 3 bits are sufficient for codebook beams. Squint is small for 8 elements but is 22% of the beamwidth for 32, so it is included in $`\sigma_{\text{cal}}`$ for large arrays.

#### Beamforming: gain given up for sensing and secrecy

```math
\mathrm{RSRP}_b = P_{\text{tx}} \left| \mathbf{h}^H \mathbf{w}_b \right|^2,
\qquad L_{\text{comm}} = -10\log_{10}\alpha,
\qquad L_{\text{null}} = -10\log_{10}\left(1 - |\rho_{ue}|^2\right),
\qquad \rho_{ue} = \frac{\mathbf{a}_u^H \mathbf{a}_e}{M}
```

$`L_{\text{comm}}`$ is the user's loss in a joint beam when the two component beams are orthogonal. $`L_{\text{null}}`$ is the user's loss when a null is placed on the eavesdropper.

- **Example:** $`\alpha = 0.8`$ costs the user 1.0 dB and leaves sensing 7.0 dB below a dedicated beam. With 8 elements, the null costs 8.7 dB at 3° separation, 3.4 dB at 6°, and 0.7 dB at 10°. With 32 elements it costs 0.15 dB at 3°.
- **Consequence:** nulling is practical only when the eavesdropper is separated by roughly half a beamwidth or more. Larger arrays improve secrecy but need more accurate prediction.

#### PHY: from RSRP to MCS

```math
\gamma_{\text{MCS}} = \hat\gamma_b(t+\Delta) - z_\epsilon\, \sigma_\gamma,
\qquad \sigma_{\text{sense}} \ge \frac{1}{\pi\cos\theta}\sqrt{\frac{6}{\mathrm{SINR}_s\,(M^2-1)}}
```

The first term selects the MCS from the forecast SINR $`\hat\gamma_b`$ in dB, its standard deviation $`\sigma_\gamma`$, and the normal quantile $`z_\epsilon`$. The second is the Cramér–Rao bound in radians for the angle of one target on a half-wavelength array, where $`\mathrm{SINR}_s`$ is the echo SINR after processing and clutter suppression.

- **Example:** an echo SINR of 30 dB gives an angle bound of 0.18° with 8 elements and 0.04° with 32. For a 10% error target, $`z_\epsilon`$ = 1.28. A 3 dB forecast error requires a 3.8 dB back-off, and a 1 dB error requires 1.3 dB. A 2 dB RSRP quantization step alone contributes 0.58 dB of error.
- **Consequence:** better forecasts raise throughput twice, through a better beam and through a smaller MCS back-off.

#### MAC beam control: switching and search cost

```math
P_{\text{wrong}} = Q\left(\frac{\delta}{\sqrt{2}\,\sigma_\gamma}\right),
\qquad \mathbb{E}[N_{\text{meas}}] = N_B + p_{\text{probe}} K + p_{\text{sweep}} N
```

$`P_{\text{wrong}}`$ is the probability of ranking two beams in the wrong order when their true difference is $`\delta`$ dB and their errors are independent. $`N_B`$ is the number of beams always measured.

- **Example:** with $`\sigma_\gamma`$ = 3 dB, two beams 3 dB apart are ranked wrongly 24% of the time. With $`N_B`$ = 8, K = 4, 30% probing, and 5% full sweeps, the average is 12.4 measurements.
- **Consequence:** full sweeps dominate the cost when confidence is poor. Beyond $`p_{\text{sweep}}`$ = 10.6%, this method needs more measurements than a 16-beam hierarchical search.

#### RRC: reporting cost

```math
N_{\text{bits}} = K_r \lceil \log_2 N \rceil + 7 + 4(K_r - 1)
```

$`K_r`$ is the number of reported beams. The first beam uses 7 bits for RSRP and each further beam uses 4.

- **Example:** a four-beam report needs 43 bits, or 2.2 kbit/s at a 20 ms period. Reporting all 16 measured beams in the same format would need 163 bits.
- **Consequence:** the reporting rate is small. The limit on a network-side model is the missing beam values, not uplink capacity.

#### MAC scheduler: net throughput

```math
T_{\text{net}} = B\,\eta_b\,(1 - O_{\text{BM}} - O_{\text{sense}})(1 - \mathrm{BLER}),
\qquad \frac{\eta_{\text{P2}}}{\eta_{\text{P0}}} > \frac{1 - O_{\text{BM,P0}}}{1 - O_{\text{BM,P2}} - O_{\text{sense}}}
```

$`\eta_b`$ is the spectral efficiency on beam $`b`$. The second expression is the break-even condition for sensing. With a mean regret $`\bar\rho(T_m)`$, the net rate relative to an ideal beam is:

```math
\eta_{\text{net}}(T_m) = \left(1 - O_{\text{BM}}(T_m) - O_{\text{sense}}\right)\left(1 - \bar\rho(T_m)\right)
```

A longer period lowers $`O_{\text{BM}}`$ and raises $`\bar\rho`$. For 16 elements per row at 100 m NLOS, with a shared 64-beam sweep:

| Measurement period | Overhead | P0 regret | P0 net rate | Perfect prediction |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 3.85% | 0.3% | 95.9% | 96.2% |
| 40 ms | 1.92% | 0.9% | **97.2%** | 98.1% |
| 80 ms | 0.96% | 3.1% | 96.0% | 99.0% |
| 160 ms | 0.48% | 10.2% | 89.4% | **99.5%** |

- **Consequence:** P0 is best at 40 ms. Prediction at 160 ms can add at most 2.4%, and only if its regret stays below 2.4%. The road scenario gives a similar limit of 2.8%, which is the target of H1b.

#### RLC and PDCP: effect of an outage

```math
Q_{\text{buf}} = \lambda_{\text{in}}\, T_{\text{out}}, \qquad T_{\text{out}} = T_{\text{detect}} + T_{\text{search}} + T_{\text{switch}}
```

$`\lambda_{\text{in}}`$ is the arriving data rate and $`T_{\text{out}}`$ is the outage time.

- **Example:** a 100 ms blockage at 758 Mbit/s queues 9.5 MB.
- **Consequence:** if prediction moves detection and search ahead of the blockage, only $`T_{\text{switch}}`$ remains. Packet delay is therefore reported along with throughput. PDCP ciphering is unaffected.

#### Security: which beam IDs are allowed

For an eavesdropper with Rayleigh fading and mean SINR $`\bar\gamma_{e,b}`$ on beam $`b`$, the probability that the secrecy rate falls below $`r_{\min}`$ (bit/s/Hz), for a **known** user SINR $`\gamma`$, is:

```math
p(\gamma) = \exp\left(-\frac{\left[(1+\gamma)\,2^{-r_{\min}} - 1\right]^+}{\bar\gamma_{e,b}}\right)
```

Above peak MCS, $`1+\gamma`$ is replaced by $`2^{7.4}`$. The policy knows only a forecast, with mean $`\hat\gamma`$ and deviation $`\sigma_\gamma`$ in dB. The outage used for the decision therefore averages over the forecast error:

```math
P_{\text{out},b} = \int p\left(10^{(\hat\gamma_{u,b} + \sigma_\gamma z)/10}\right) \frac{e^{-z^2/2}}{\sqrt{2\pi}}\, dz \;\le\; \epsilon
```

The integral is solved once, and stored as a table of the highest allowed $`\bar\gamma_{e,b}`$ for each pair of $`\hat\gamma`$ and $`\sigma_\gamma`$. At run time the test is a table lookup per beam ID. When the eavesdropper's position is also uncertain, as in v1.0, the average is taken over both errors with [random samples](docs/specs/policy.md#secrecy-test).

- **Example:** at 100 m NLOS the user SINR is 8.2 dB. For $`r_{\min}`$ = 1 bit/s/Hz and $`\epsilon`$ = 5%, the eavesdropper's mean SINR must be at most −0.3 dB with a perfect forecast, and −3.5 dB with a 3 dB error.
- **If the error is ignored,** the real outage at a 3 dB error is 13.3% and not 5%.
- **Consequence:** a longer measurement period raises $`\sigma_\gamma`$, which removes more beam IDs. Better prediction therefore improves secrecy as well as rate. An uncertain eavesdropper position is a second error, and is added in the same way.

### Signalling and interface impact

This section records which messages and interfaces the design touches, before any code is written. Each entry is marked **existing** (used as specified), **configured** (an existing message with settings chosen for this study), or **new** (no standard message identified). Entries are based on general knowledge of the specifications named, and each must be checked against the chosen release in M0.

![Network functions and interface impact: user device, radio unit, distributed unit, central unit, RAN controllers, core, and neighbouring base station](docs/images/network-interfaces.svg)

#### Where each function runs

| Function | Location | Reason |
| --- | --- | --- |
| Sensing processing | DU, next to the fronthaul | Echo samples from 64 elements need about 36 Gbit/s, while the resulting target track needs 64 kbit/s |
| Trust gate, predictor, beam policy | DU | The DCI-based decision path takes about 3.4 ms, below the 10 ms lower limit of a near-RT RIC loop |
| Secrecy limit, energy limit, K | Near-RT RIC or configuration | These change slowly, over 10 ms to 1 s or longer |
| Training and model versions | Non-RT RIC and SMO | No real-time limit |
| Beam weights | RU, stored per beam ID | Sending a 15-bit beam ID needs about 137 times less data than sending 64 weights |

#### Sequence 1: configuration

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

#### Sequence 2: prediction and beam switch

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

#### Sequence 3: failure handling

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

#### Signalling record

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
| **S11** | Echo samples | Open fronthaul, U-plane | Input to sensing, which needs the RU to receive while transmitting | New | None identified |
| **S12** | Limits and statistics | E2, A1 | Secrecy, sensing, and energy limits; regret and fallback counts | New content | O-RAN WG2, WG3 |
| **S13** | Model delivery and monitoring | O1 | Model version, drift statistics, rollback | New content | O-RAN WG2, WG10 |
| **S14** | Beam collision information | Xn | Planned beam IDs of the neighbouring cell | New | None identified; TS 38.423 covers load per SSB area |
| **S15** | SRS configuration and transmission | Uu, RRC and uplink | Beam quality measured at the base station, and sensing mode D | Configured | TS 38.331, TS 38.211, TS 38.214 |
| **S16** | Observation, forecast, decision | Inside the DU | The three records of this design | New | This repository |

#### Interface load

| Data | Size | Rate for one user | Consequence |
| --- | ---: | ---: | --- |
| Echo samples, 64 elements, 0.5 ms in every 10 ms | 363 Mbit | 36.3 Gbit/s | Process close to the RU |
| Echo samples after receive beamforming, 1 beam | 5.7 Mbit | 0.57 Gbit/s | Practical on the fronthaul, but covers one direction |
| Target track: 5 states and 15 covariance values | 640 bits | 64 kbit/s | Can be sent over any interface |
| `BeamForecast`: 64 means and deviations | 2.2 kbit | 110 kbit/s | Suitable for logging and for E2 statistics |
| Two L1-RSRP reports, every 20 ms | 86 bits | 4.3 kbit/s | Small, but limited to four beams in each report |
| Beam ID per slot | 15 bits | 0.12 Mbit/s | Default for M1 to M3 |
| 64 weights per slot | 2048 bits | 16.4 Mbit/s | Needed only for joint and secure beams |

Echo sizes assume 264 resource blocks, 56 symbols, and 32 bits per complex sample. Protocol headers are not included.

#### Signalling delay and prediction horizon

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

#### TDD pattern and slot timing

The study uses the pattern **DDDSU** at 120 kHz subcarrier spacing: three downlink slots, one special slot, and one uplink slot, repeating every 0.625 ms. The special slot has 10 downlink, 2 guard, and 2 uplink symbols. This is a proposed starting pattern.

![DDDSU pattern with a legend, showing control, CSI-RS, sensing, SRS, and report positions, and one beam decision placed on the slots](docs/images/tdd-pattern.svg)

| Property | Value | Effect on the design |
| --- | --- | --- |
| Downlink share | 74% of symbols | Downlink rates in this README assume 100% and scale by 0.74 |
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

#### Single and multi-numerology

**Decision:** the study uses a **single numerology**, 120 kHz, for SSB, control, CSI-RS, SRS, and data. All slot and symbol borders line up, and one slot counter times every record.

![Single numerology grid with a legend: control, data, eight SSB beams, guard, SRS, PUCCH, and uplink data, all at 120 kHz](docs/images/numerology-single.svg)

Multi-numerology means that signals with different subcarrier spacings share a carrier. The figure shows the three ways to do this at 28 GHz:

![Multi-numerology options with a legend: SSB at 240 kHz is allowed, 60 kHz data with a 0.625 ms pattern is not allowed, and 60 kHz data with a 1.25 ms pattern is allowed but slower](docs/images/numerology-multi.svg)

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

#### Uplink timing and 3GPP limits

Predictions depend on the uplink, which carries reports, HARQ-ACK, and SRS, and has only 16 of every 70 symbols.

![Uplink timing: guard period at the base station and at a device 400 m away, and the uplink slot that serves each downlink slot](docs/images/uplink-timing.svg)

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

#### Exposure of beam signalling

DCI and MAC CE are not protected by PDCP ciphering. An attacker who can decode them may learn the selected TCI state, and with it the user's approximate direction. This is the signalling path behind the beam ID leakage question, and M4 measures it. Possible controls are fewer switches, a changing mapping between TCI states and beam IDs, and limits on stored logs.

#### Decisions to fix before implementation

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

### Scheduler deadlines and multi-user operation

The scheduler decides every slot, or every 0.125 ms. Inference takes about 1 ms, so the scheduler must **never wait for the predictor**. The predictor writes beam decisions into a table in advance, and the scheduler reads the newest valid entry.

#### The deadlines

| ID | Deadline | Limit | If it is missed |
| --- | --- | --- | --- |
| **T1** | Slot decision | Every 0.125 ms, completed 2 slots (0.25 ms) before transmission | Not affected by inference, as it only reads the table |
| **T2** | Beam table entry for `t + Δ` | At least 1.625 ms before `t + Δ` | The previous forecast for the same time is used |
| **T3** | Beam indication (DCI) | At least 1.375 ms before `t + Δ` | Current beam is kept |
| **T4** | Current beam expires | When its predicted SINR falls below the limit, or it breaks the secrecy limit | P0 search, and the interval is counted as a fallback |

T3 includes the DCI slot, 0.25 ms of device processing, up to 0.625 ms waiting for an uplink slot, the HARQ-ACK slot, and 0.25 ms of beam application. T2 adds the 0.25 ms of advance scheduling. The exact slot positions give at most 1.25 ms from DCI to new beam, so T3 keeps one slot in reserve.

Measurement, reporting, and alignment take up to 2.0 ms. The time left for inference and policy is therefore:

```math
T_{\text{window}} = \Delta - T_{\text{front}} - T_{\text{back}} = 20 - 2.0 - 1.625 = 16.375\ \text{ms}
```

#### Condition for several users

With $`U`$ users, batches of $`U_b`$ = 64 users, and $`T_{\text{batch}}`$ = 1.1 ms for inference and policy, two conditions must hold for an update cycle $`T_{\text{cycle}}`$ = 20 ms:

```math
\left\lceil \frac{U}{U_b} \right\rceil T_{\text{batch}} \le T_{\text{window}},
\qquad
\frac{\lceil U/U_b \rceil\, T_{\text{batch}}}{T_{\text{cycle}}} \le 0.5
```

The second condition keeps half of the processor free for delays and other tasks. It allows 9 batches, or 576 users. The batch time is a planning value to be measured in M5.

| Users | Batches | Compute time | Processor use | Downlink symbols for per-user probing | Same, with one shared sweep |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1.1 ms | 5.5% | 0.6% | 3.8% |
| 16 | 1 | 1.1 ms | 5.5% | 2.4% | 3.8% |
| 64 | 1 | 1.1 ms | 5.5% | 8.2% | 3.8% |
| 256 | 4 | 4.4 ms | 22% | 31% | 3.8% |

Per-user probing assumes 8 shared beams plus, on average, 2 more symbols per user: 30% of users probe 4 beams, and 5% need a 16-beam search.

**Consequence:** with many users, radio resources run out before computing time does. Above 28 users, one shared sweep of all 64 beams costs less than probing for each user. In a busy cell, the benefit of prediction is therefore measuring **less often**, and not measuring fewer beams each time. The table uses a 20 ms period; at 160 ms, its two right-hand columns fall by a factor of eight.

#### How missed deadlines are avoided

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 330, "padding": 10}}}%%
flowchart TB
    A["Step 1: Calculate slack of every user"] --> B["Step 2: Sort by least slack and form batches of 64"]
    B --> C["Step 3: Predict 20, 40, 80, and 160 ms ahead"]
    C --> D["Step 4: Apply secrecy, sensing, and switching limits"]
    D --> E["Step 5: Write beam table with validity time"]
    E --> F{{"Step 6: Entry for t + Δ ready at T2?"}}
    F -->|yes| G["Use new entry"]
    F -->|no| H{{"Older forecast still valid for t + Δ?"}}
    H -->|yes| I["Use older entry with larger MCS margin"]
    H -->|no| J["Keep current beam, start P0 search"]
    G --> K["Step 7: Scheduler groups users by beam ID"]
    I --> K
    J --> K
    K --> L["Step 8: Send DCI, then data"]
```

The slack of user $`u`$ is the time left before its beam must already have been replaced:

```math
s_u(t) = t_{\text{exp},u} - t - T_{\text{batch}} - T_{\text{back}}
```

$`t_{\text{exp},u}`$ is the time at which the current beam expires (T4). Users with the least slack are processed first.

1. **Separate timing.** The scheduler reads a table and never waits for inference.
2. **Forecasts in reserve.** Each run covers up to 160 ms and runs repeat every 20 ms, so a usable, less accurate entry normally exists even if several runs are late.
3. **Least slack first.** Fast users near the base station are served before slow or distant users.
4. **Adaptive update rate.** A user whose beam stays valid for 664 ms needs fewer updates than one at 166 ms.
5. **Load control.** When processor use passes 50%, the cell first reduces updates for slow users, then uses the GRU in place of a larger model, and then returns the remaining users to P0.
6. **Priority within a slot.** The order is synchronization and control, beam indications by least slack, retransmissions, probing and sensing, and then new data.

A deadline miss cannot be ruled out completely. The design limits how often it happens and what it costs, since a single late run only leads to an older forecast.

#### RRM algorithms in the scheduler

The **scheduler** runs the radio resource management (RRM) algorithms in the MAC layer. It first **estimates** what each user can achieve in a future slot, and then **allocates** beam, resource blocks, MCS, and power. AI supplies only the forecast. The allocation follows fixed rules, so each decision can be traced.

![Scheduler: inputs, five estimation algorithms, six allocation algorithms, outputs, and an example resource grid for one DDDSU period](docs/images/rrm-scheduler.svg)

**Estimation**

| ID | Algorithm | Input | Output | Effect of beam prediction |
| --- | --- | --- | --- | --- |
| **E1** | Beam SINR at the target slot | `BeamForecast`: RSRP, interference, deviation | SINR per user and beam ID | Replaces the last report, which may be 20 ms old |
| **E2** | Link adaptation offset | ACK and NACK | Offset $`\delta_{u,b}`$ | Kept per beam ID, as the error on beam 17 says little about beam 18 |
| **E3** | Achievable rate | E1, E2 | $`\hat R_{u,b}`$ per resource block | Includes forecast uncertainty |
| **E4** | Traffic demand | Downlink buffer, uplink buffer status report | Bytes waiting per user | None |
| **E5** | Uplink budget | SRS, power headroom report, path loss of the predicted beam | Largest number of resource blocks | Path loss is taken from the future beam |

**Allocation**

| ID | Algorithm | Rule | Output |
| --- | --- | --- | --- |
| **A1** | Reserve resources | SSB, control, beam indications, sensing, and probing come first | Symbols left for data |
| **A2** | Secrecy filter | Remove beam IDs with a secrecy outage above 5%, per user | Allowed user and beam pairs |
| **A3** | Beam and user group | Highest proportional-fair sum per slot | One beam ID and its users |
| **A4** | Resource blocks | Retransmissions first, then by proportional-fair metric, up to the demand from E4 | Resource blocks per user |
| **A5** | MCS | Highest MCS supported by the SINR from E1 and E2 | MCS and transport block size |
| **A6** | Uplink power | Resource blocks limited by E5, then a power command | Uplink grant and power command |

**Estimated SINR.** The [MCS rule](#phy-from-rsrp-to-mcs) is extended with the offset learned from ACK and NACK:

```math
\gamma_{\text{MCS}} = \hat\gamma_{u,b}(t+\Delta) - z_\epsilon\,\sigma_\gamma + \delta_{u,b},
\qquad
\delta_{u,b} \leftarrow \delta_{u,b} + \begin{cases} s\,\dfrac{\epsilon}{1-\epsilon} & \text{ACK} \\ -s & \text{NACK} \end{cases}
```

With a 10% error target and a step $`s`$ of 1 dB, an ACK adds 0.11 dB and a NACK removes 1 dB. At 100 m NLOS, a forecast of 8.2 dB with 1 dB deviation and an offset of −0.5 dB gives 6.4 dB for MCS selection. After a beam switch, the offset stored for the new beam ID is used, or zero if there is none.

**Uplink resource blocks.** A device has fixed maximum power, so more resource blocks mean less power in each. From the SINR $`\gamma_{264}`$ over all 264 blocks, the limit for a target SINR is:

```math
M_{\max} = \left\lfloor 264 \cdot 10^{\left(\gamma_{264} - \gamma_{\text{target}}\right)/10} \right\rfloor
```

For a 10 dB target, a device at 100 m NLOS (4.2 dB) can use 69 blocks. At 200 m NLOS (−6.4 dB) it can use only 6. A misaligned beam that loses 3 dB halves both values.

**Example of beam and user choice.** User A is the vehicle of the [worked example](#how-the-beam-id-is-chosen). The other values are illustrative:

| Beam ID | User: predicted rate / average rate | Proportional-fair sum | Outcome |
| ---: | --- | ---: | --- |
| 18 | A: 620 / 400, D: 540 / 600 | 2.45 | **Selected** |
| 19 | A: 680 / 400, D: 600 / 600 | 2.70 | Removed by A2: outage is 9% |
| 20 | C: 500 / 220 | 2.27 | Next slot, as its sum grows while it waits |

The secrecy limit lowers the sum from 2.70 to 2.45, or by 9%. This is the scheduler's view of the security cost measured in M4.

**Time scales.** Estimation and allocation must fit the slot budget below:

| Part of the slot budget | Plan | Algorithms |
| --- | ---: | --- |
| Downlink, 45 µs | 10 + 15 + 15 + 5 µs | Estimate (E1 to E3); filter and group (A2, A3); resource blocks (A4); MCS (A5) |
| Uplink, 30 µs | 6 + 8 + 12 + 4 µs | Estimate (E5); filter and group (A2, A3); resource blocks and power (A4, A6); MCS (A5) |

Reading E4 and the ACK results for E2 is part of the 10 µs input step. Slow parameters, such as fairness weights, the sensing share, the secrecy limit, and the number of admitted users, are set by the near-RT RIC or by configuration, and not in the slot.

| Release | RRM content |
| --- | --- |
| **v1.0**, one user | E1 to E3, A1, A2, and A5 |
| **v2.0**, several users | E4, E5, A3, A4, and A6 |
| **v3.0** | Measured time per algorithm, and load test |

#### Timing profile of the MAC scheduler

The first profile shows one slot, and then 16 slots with a beam switch and an uplink grant:

![MAC scheduler profile: planned use of a 125 µs slot, and 16 slots showing prediction, scheduling, DCI, device processing, uplink, decoding, and the beam change](docs/images/mac-scheduler-slots.svg)

| Scheduler task | Plan | Result |
| --- | ---: | --- |
| Read ACK, CSI, and buffer status | 10 µs | Current state of each user |
| Read beam table | 5 µs | Newest valid beam ID for the target slot |
| Downlink: group users by beam, allocate | 45 µs | Beam ID, resource blocks, and MCS per user |
| Uplink: grants and power control | 30 µs | Resource blocks, MCS, power command, and SRS request per user |
| Build DCI, send to PHY | 15 µs | Slot configuration |
| Reserve | 20 µs | Margin for delays |

The task times are planning values, to be measured in M5.

- **Uplink scheduling runs ahead.** The decision in slot 3 is for slot 5, and its uplink grant is for slot 9. The uplink scheduler must therefore use the beam forecast for slot 9, not the current beam.
- **Uplink power control** uses the command in the DCI. The steps are −1, 0, +1, and +3 dB when accumulated, so a large change after a beam switch needs several commands. The path loss of the predicted beam sets the starting power.
- **Pause at the switch.** The device applies the new beam in slot 12. The base station needs about two slots to decode the ACK, and schedules two slots ahead, so it can use the new beam with certainty from slot 15. The user is not scheduled in slots 12 and 13, which costs two downlink slots per switch. A missing ACK is ambiguous. If the DCI was lost, the device is still on the old beam. If only the ACK was lost, the device has already changed. The scheduler therefore sends the next DCI on the old beam and, without a reply, on the new one, before it starts P0.

The second profile covers a 20 ms cycle with 256 users in four batches:

![Scheduler and predictor cycle of 20 ms: four batches on time, and a late batch replaced by an older forecast](docs/images/mac-scheduler-cycle.svg)

In the normal cycle, all entries are ready after 6.4 ms, 12 ms before T2. In the late case, batch B4 misses T2, and its 64 users use the forecast made one cycle earlier for the same time. The scheduler still makes all 160 slot decisions.

#### Beam grouping across users

An analog panel serves one beam ID at a time. The scheduler collects users with the same predicted beam ID, chooses the beam with the highest proportional-fair sum, and leaves each secrecy limit in force **per user**. A beam ID allowed for one user can be blocked for another, because their SINR and distance to the eavesdropper differ. Other users served on the same beam also receive the signal, so they are treated as possible eavesdroppers in M4.

#### What is measured

| Measure | Proposed criterion | Package |
| --- | --- | --- |
| Share of T2 deadlines missed | At most 1% at the 50% processor limit | M5 |
| Share of decisions served by an older forecast | Reported against number of users | M5 |
| Additional regret caused by older forecasts | At most 0.5 dB SINR loss | M5 |
| Users supported per processor | Highest number that meets both conditions | M5 |
| Fairness and 5th percentile throughput | Compared with P0 for 1, 16, 64, and 256 users | M4, M5 |

### Security architecture

| Threat | Where it enters | Proposed control | What to measure |
| --- | --- | --- | --- |
| Passive or colluding eavesdropper | Radio channel | Secrecy limit in the beam policy; artificial noise as an optional extension | Secrecy rate and secrecy outage |
| Unauthorized inference about sensed targets | Sensing waveform, stored features, beam-choice logs | Share only the features needed, limit retention, restrict access | An adversary's estimation error for target position or presence |
| Spoofed or replayed sensing input | Observation layer | Age checks and consistency checks against communication measurements | Attack detection rate, false rejection rate, beam regret under attack |
| Jamming or sensing loss | Radio channel, sensing source | Fall back to communication-only prediction, then to conventional beam management | Outage and recovery time |
| Tampered data or model weights | Training pipeline | Pinned versions, checksums, and preference for `safetensors` over pickle files | Share of artifacts verified before loading |

### Comparison policies

The architecture supports four policies. Splitting sensing from security shows which of the two causes a gain or a cost.

| ID | Policy | Communication history | Sensing | Security limits |
| --- | --- | :---: | :---: | :---: |
| **P0** | Conventional NR beam management | Current measurements | No | No |
| **P1** | Communication-only prediction | Yes | No | No |
| **P2** | Sensing-aided prediction | Yes | Yes | No |
| **P3** | Sensing-aided prediction with security policy | Yes | Yes | Yes |

These policy names are specific to this study and are unrelated to the P-1, P-2, and P-3 beam procedures used in 3GPP discussions.

P1 with security limits is a useful extra ablation, because it shows whether security gains depend on sensing. Report secrecy and leakage for all policies, including those that do not optimize for them.

### Initial design decisions

These are starting assumptions, open to change as evidence arrives.

| Decision | Proposed starting point | Reason |
| --- | --- | --- |
| Deployment | Vehicular, one base station, one served user who is also the sensed target | Strong mobility effect, and the closest match to prior work and public data |
| Prediction target | Per-beam RSRP or rate, then rank the beams | Supports regret and Top-K metrics, and suits forecasting models better than raw beam indices |
| Sensing input | Target range, angle, and velocity, before raw echoes | Easier to audit, and noise can be controlled |
| First eavesdropper | One passive, fixed eavesdropper 5 m behind the road, known to within 3 m | Simplest case that still tests the policy |
| Inference location | RAN edge | Keeps transport delay out of the critical path |
| Model order | Simple baselines first, foundation models later | A large model has to justify its latency and energy cost |

## Getting started with open-source models

The project can start with no proprietary model. Every predictor sits behind the same interface, so begin with the smallest one and move up only when it is beaten on regret **within the same latency budget**.

*Licences and versions below were checked on 2027-01-01. Recheck them before use.*

### Simulation, data, and sensing tools

| Layer | Open resource | Role in this design | Licence and limits |
| --- | --- | --- | --- |
| Channel simulation | [Sionna and Sionna RT](https://github.com/NVlabs/sionna) | Ray-traced channels with [moving objects and Doppler](https://nvlabs.github.io/sionna/rt/tutorials/Mobility.html), plus link- and system-level simulation | Apache-2.0. Sionna RT can run on a CPU with LLVM. |
| Channel datasets | [DeepMIMO](https://github.com/DeepMIMO/DeepMIMO) | Ready-made ray-traced scenarios for P0 and P1 | Apache-2.0 for the toolkit. Check the terms of each scenario. |
| Measured multimodal data | [DeepSense 6G](https://www.deepsense6g.net/scenarios/) | Real beam data with radar, LiDAR, camera, and position. Scenarios 31–34 were used in the [2022 beam prediction challenge](https://arxiv.org/abs/2209.07519). | See the [licence page](https://www.deepsense6g.net/license/); terms not yet confirmed here. Its sensors are separate from the communication waveform, so it stands in for ISAC sensing and does not demonstrate it. |
| ISAC sensing chain | [NVIDIA Aerial ISAC SDK](https://github.com/NVIDIA/aerial-isac-sdk) | Range-Doppler processing, detection, and tracking from uplink SRS | Apache-2.0 code. Validated by NVIDIA on GH200 and DGX Spark hardware. |

### Predictor models

| Step | Model | Why use it | What to watch |
| --- | --- | --- | --- |
| 1 | Last-best beam, Kalman filter, small GRU or LSTM trained from scratch | Sets the bar every other model has to clear | Tune these properly, or later gains will be overstated |
| 2 | [Granite TTM r2](https://huggingface.co/ibm-granite/granite-timeseries-ttm-r2) (main checkpoint about 0.8M parameters, Apache-2.0) | Small enough for laptop fine-tuning; accepts extra input variables, so sensing can be added | Pretrained for minute-to-hour data with a context of at least 512 samples. At a 20 ms beam-measurement period that is about 10 seconds of history. |
| 3 | [Chronos-2](https://huggingface.co/amazon/chronos-2) (about 120M parameters, Apache-2.0) | Zero-shot multivariate forecasting with covariates, which allows a quick P1 versus P2 test before any training | Radio time scales differ from its usual forecasting tasks, and its edge latency must be measured |
| 4 | [WiFo](https://github.com/PKU-PCNI/WiFo) ([weights](https://huggingface.co/liuboxun/WiFo), Apache-2.0) | Pretrained on wireless channels and predicts future CSI, from which beam quality can be computed | CSI phase at 28 GHz and 120 km/h changes within about 0.14 ms, so use it at low speed or short horizons. The code repository declares no licence. The weights are pickle files, so load them only in an isolated environment. |
| 4 | [LWM 1.1](https://huggingface.co/wi-lab/lwm-v1.1) | Produces wireless-channel embeddings that can feed a small beam-prediction head | No licence is declared, so ask the authors before reuse. It models antennas and subcarriers, so a temporal layer must be added. |
| Sensing | [NeuralMTI](https://huggingface.co/nvidia/aerial-isac-neural-mti) (1.35M parameters, OpenMDW-1.1) | Cleans range-Doppler maps before detection; it does not predict beams | Early release, trained on one simulated scene and one target type, and not tested on measured captures |

General-purpose language models are an optional later comparison. [Published work](https://arxiv.org/abs/2408.08707) adapts one to mmWave beam prediction and reports better robustness than LSTM baselines. Their inference cost makes them a poor first choice for a RAN-edge deadline.

### Three ways to start

| Path | Best for | Stack | First result |
| --- | --- | --- | --- |
| **A. Laptop** | Proving the pipeline and metrics | DeepMIMO, GRU, Granite TTM | P0 versus P1 on one scenario |
| **B. Measured data** | Testing whether sensing helps on real recordings | DeepSense 6G, GRU with sensing fusion, Chronos-2 | P1 versus P2 on unseen recordings |
| **C. Full ISAC simulation** | Security and controlled sensing experiments | Sionna RT, Aerial ISAC SDK, WiFo or the best earlier model | P0 to P3 with an eavesdropper |

**Recommended route:** start with A, because it settles the interfaces and metrics at low cost. Use B to check that sensing adds value, then C for the security study. DeepSense 6G has no eavesdropper measurements that this project has identified, so security claims depend on path C.

### Adding sensing to a pretrained model

1. Feed the per-beam RSRP history as the multivariate target series.
2. Add range, angle, and velocity as **past** covariates. Supplying their future values would leak ground truth into the prediction.
3. Run zero-shot first, then train a small output head, and fine-tune the full model only if the head is not enough.
4. Repeat with sensing masked, shuffled in time, and delayed. If shuffled sensing performs as well as real sensing, the gain does not come from sensing.
5. Export the chosen model, for example to ONNX, and measure latency on the target hardware.

## Operator benefits

**In short:** prediction lets the network measure beams less often while users keep a good beam. The benefit is largest with narrow beams, short distances, and many users. The gain in downlink rate is small, at most a few percent. The larger savings are in uplink reports and device measurements.

### Calculated gain

The values follow from the [operating region](#operating-region) and the [net rate equation](#mac-scheduler-net-throughput). They assume **perfect prediction**, so they are upper limits. P0 always uses its best measurement period, and prediction uses 160 ms.

![Share of downlink rate that remains, against measurement period: P0 is best at 40 ms with 97.2 percent, and perfect prediction reaches 99.5 percent at 160 ms](docs/images/operator-gain.svg)

| Distance, NLOS | Elements per row | Best P0 period | Highest downlink gain | With sensing every 80 ms | With sensing every 10 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 50 m | 16 | 40 ms | +3.5% | +2.6% | −3.5% |
| 50 m | 32 | 20 ms | +6.0% | +5.1% | −1.1% |
| 100 m | 16 | 40 ms | +2.4% | +1.6% | −4.5% |
| 100 m | 32 | 20 ms | +4.6% | +3.7% | −2.5% |
| 200 m | 16 | 80 ms | +1.7% | +0.9% | −5.1% |
| 200 m | 32 | 40 ms | +2.8% | +1.9% | −4.2% |

**Savings from a longer measurement period**, for 64 users on different beams:

| Measurement period | Downlink symbols for the sweep | Uplink symbols for reports | Reports per device and second |
| ---: | ---: | ---: | ---: |
| 20 ms | 3.85% | 25% | 50 |
| 40 ms | 1.92% | 12.5% | 25 |
| 80 ms | 0.96% | 6.3% | 12.5 |
| 160 ms | 0.48% | 3.1% | 6.25 |

Moving from 40 to 160 ms frees 9.4% of the uplink symbols and cuts device measurements by 75%. Users that share a beam can report together, so the uplink saving is smaller when beams are shared.

**Interruption after a blockage.** P0 notices a blocked beam at the next measurement, on average half a period later, and needs about 5 ms more to switch:

| Measurement period | Mean interruption with P0 | Share of time at 10 blockages per minute |
| ---: | ---: | ---: |
| 20 ms | 15 ms | 0.25% |
| 40 ms | 25 ms | 0.42% |
| 80 ms | 45 ms | 0.75% |
| 160 ms | 85 ms | 1.42% |

Prediction can avoid an interruption only if it sees the blockage coming, which RSRP history often cannot. This is where sensing is expected to help, and it is the main test of M3.

**Correction:** earlier versions of this README gave gains of up to 15%. They assumed a conventional beam that is 3 dB off 30% of the time. The model above does not support that for a 20 or 40 ms period, so those values have been withdrawn.

### What the operator gains

| Gain | In practical terms | Size or KPI | Evidence |
| --- | --- | --- | --- |
| **Less measurement** | More uplink capacity, and lower device effort | Up to 9.4% of uplink symbols for 64 users on different beams, against P0 at 40 ms | M1, M2 |
| **Narrow beams become practical** | 32 elements per row can be used for moving users | Up to 4.6% downlink rate at 100 m, 6.0% at 50 m | M1 |
| **Shorter interruptions** | The beam changes before a blocked path fails | Up to 85 ms per blockage at a 160 ms period | M3 |
| **Added confidentiality** | Beams that expose a user are avoided, in addition to encryption | Secrecy outage at or below 5% where a secure beam exists | M4 |
| **Sensing as a service** | The same sites can supply target position and motion | Angle error against throughput given up | M3, M4 |
| **Lower rollout risk** | Conventional beam management takes over when prediction is unsure | Fallback rate, KPI change during fallback | M5 |

### What it costs the operator

| Cost | Calculated size | How to limit it |
| --- | --- | --- |
| Downlink symbols for dedicated sensing | 6.7% every 10 ms, 0.84% every 80 ms | Use a long sensing period, reuse SSB, CSI-RS, and data signals, or activate per user |
| Inference power | 0.5 W per user without batching, 0.008 W with 64 users per batch, at one decision every 20 ms | Batch users, and use the smallest sufficient model |
| Radio unit that receives while transmitting | 110 dB isolation assumed | Limit sensing to selected sites |
| Model operation | Training data, monitoring, and rollback | Start with one site type |

### Where to use which policy

| Site or user condition | Suggested policy | Reason |
| --- | --- | --- |
| 8 elements per row, or distances of 200 m and more | P0 at 40 to 80 ms | Beams stay good, so there is little to gain |
| Moving users, 16 or more elements per row, up to 100 m | P1 at 160 ms | Beams age quickly, and motion can be predicted from history |
| The same, with frequent blockage | P2, activated per user | Sensing may see the blockage before RSRP does |
| Users needing added confidentiality | P3 | Secrecy limit applied to every beam ID |

These suggestions follow from the calculations and are to be confirmed in M1 to M4. The study reports the net gain with all overhead included:

```math
G_{\text{net}} = \frac{(1 - O_{\text{AI}})\, S_{\text{AI}}}{(1 - O_{\text{P0}})\, S_{\text{P0}}} - 1
```

$`O`$ is the share of resources used for beam measurement, feedback, and sensing, and $`S`$ is the achieved spectral efficiency.

## Implementation roadmap

The investigation is organized as six work packages. Each one addresses a research question, tests a stated hypothesis, and contributes a result that the next package builds on. All are planned work. The releases group them into deliverable steps, and the [work packages](#work-packages) describe the methods.

| Package | Needs | Result passed on | Used by |
| --- | --- | --- | --- |
| **M0. Evaluation method** | None | Reference beam IDs, metrics, and system budgets | All packages |
| **M1. Beam prediction** | M0 | P0 and P1 results, and the best simple predictor | M2, M3 |
| **M2. Open models** | M1 | Best predictor at equal latency | M3 |
| **M3. Sensing-aided prediction** | M1; M2 if complete | P2 results, and the conditions where sensing helps | M4 |
| **M4. Secure beam selection** | M3 | P3 policy and its throughput cost | M5 |
| **M5. Edge feasibility** | M4 | Measured latency, memory, and energy | Final assessment |

M3 can start after M1 with the best simple predictor, and take in the M2 model later.

### Release strategy

The first release is a **thin but complete version** of the whole idea: from measured beams to a secure beam decision, for one user in simulation. Later releases add depth to sensing, models, and security. This shows early whether the approach works before effort goes into ray tracing and hardware.

![Scope of the first release: items included, items planned for later releases, and items not planned](docs/images/release-scope.svg)

| Area | In scope for v1.0 | Out of scope for v1.0 | Planned |
| --- | --- | --- | --- |
| **Network** | One base station, one user | Several users and cells | v2.0 |
| **Radio** | 28 GHz, 120 kHz, DDDSU, 16 × 4 array, 64 beam IDs | Other numerologies and bands | Not planned |
| **Prediction** | Last-best beam, Kalman filter, GRU | Granite TTM, Chronos-2 | v1.1 |
| **Sensing** | Angle and range of the user and of one blocker, with controlled error, age, and loss | Ray-traced echoes, SRS sensing, measured data | v2.0 |
| **Security** | One passive eavesdropper, secrecy limit, PDCP fallback | Spoofing, jamming, sensing privacy, joint and null weights | v2.0 |
| **Timing** | Modelled slot timing and deadlines | Measured latency and energy on hardware | v3.0 |
| **Deliverable** | Code, tests, configurations, graphs, and report | Live radio, product code, or new 3GPP messages | Not planned |

**How a release is made**

1. Work is merged to `main` in small changes, each with tests.
2. A release starts when its milestone criteria are met. New features then wait for the next release.
3. All results are regenerated from a clean checkout with fixed seeds and configurations.
4. Licences of code, models, and data are checked. Data that cannot be redistributed is replaced by a download script.
5. The version is tagged with release notes that list results, known limits, and failed hypotheses.

**A rejected hypothesis does not block a release.** The criteria test whether the evidence is sound, not whether the result is favourable.

### Milestones and objectives

![Release plan on a cumulative story point axis: first release 112 points, later releases 123 points](docs/images/release-roadmap.svg)

| Milestone | Objective | What is delivered | Complete when | Decision that follows |
| --- | --- | --- | --- | --- |
| **v0.1 Trusted evaluation** (M0) | Calculate the true best beam at `t + Δ` and score any policy | Codebook, channel, slot timing, metrics, tests | Budget functions match the README within 0.1 dB, the simulated channel matches them within 0.5 dB, the [P0 reference values](docs/specs/measurement.md#reference-values-for-p0) are reproduced within 0.5 points, and CC14 passes | Is the simulator correct enough to compare policies? |
| **v0.2 Prediction from history** (M1) | Find out how much RSRP history alone improves the beam choice | P0, P1, baselines, GRU, selection logic | H1 is tested with five seeds and 95% intervals on unseen trajectories | Which predictor and measurement period go into v1.0? |
| **v1.0 Secure sensing-aided beam** (M3 and M4, first part) | Show the gain from sensing and the cost of secrecy in one scenario | P2, P3, trust gate, eavesdropper model, report | P0 to P3 are compared on UC1 to UC4, and all v1.0 corner cases pass | At which angle error and sensing period does sensing stop helping? |
| **v1.1 Open models** (M2) | Find out whether pretraining beats the GRU | Granite TTM and Chronos-2 adapters | H2 is tested at equal latency | Keep the GRU or change the model? |
| **v2.0 Full sensing and security** (M3 and M4, second part) | Replace the sensing model with echoes and add active attacks | Modes A and D, joint beams, UC5 to UC8 | H3 and H4 are tested over all planned conditions | Which sites justify sensing? |
| **v3.0 Edge feasibility** (M5) | Show whether decisions arrive in time | Exported model, latency and energy report | H5 is tested at the 99th percentile and under load | Is a field trial justified? |

v1.0 gives first results for H3 and H4 with modelled sensing. Final conclusions on both wait for v2.0.

### Work breakdown

Story points (SP) express relative effort on the scale 1, 2, 3, 5, 8, 13. An item of 3 SP is one well-understood component with tests. They are first estimates, to be revised after v0.1.

**First release: 112 SP**

| ID | Work item | SP | Needs | Done when |
| --- | --- | ---: | --- | --- |
| **M0.1** | Repository setup, configuration, automated tests | 3 | None | Tests run on every change |
| **M0.2** | `Observation`, `BeamForecast`, and `BeamDecision` records | 3 | M0.1 | Schema tests pass |
| **M0.3** | Array and 64-beam codebook for 8 × 8 and 16 × 4 | 5 | M0.1 | Gain and beamwidth match theory |
| **M0.4** | Link, SINR, secrecy, and energy functions | 5 | M0.3 | README values are reproduced |
| **M0.5** | Trajectories and channel with LOS, NLOS, and blockage | 8 | M0.3 | Path loss follows TR 38.901 |
| **M0.6** | Slot timing with DDDSU and uplink limits | 5 | M0.2 | Slot assignments match the [uplink table](#uplink-timing-and-3gpp-limits) |
| **M0.7** | Regret, outage, and throughput metrics with MCS selection and intervals | 5 | M0.4, M0.5 | Single-path test matches the analytical result |
| | **v0.1 subtotal** | **34** | | |
| **M1.1** | P0 with exhaustive and hierarchical search | 5 | M0.6, M0.7 | Measurement counts are 64 and 16, and regret matches the [P0 reference values](docs/specs/measurement.md#reference-values-for-p0) |
| **M1.2** | Dataset and split by trajectory, DeepMIMO adapter | 5 | M0.5 | No trajectory is shared between splits |
| **M1.3** | Last-best beam and Kalman filter | 3 | M1.2 | Reference regret is reported |
| **M1.4** | GRU forecast of mean and deviation for 64 beam IDs | 8 | M1.2 | Trains from a fixed seed, calibration is reported |
| **M1.5** | Selection: Top-1, Top-K probing, search, switching margin | 5 | M1.1, M1.4 | CC7, CC11, and CC12 pass |
| **M1.6** | H1 experiment and graphs | 5 | M1.3, M1.5 | Regret and net throughput by measurement period, and P0 at its best period |
| | **v0.2 subtotal** | **31** | | |
| **M3.1** | Sensed position of user and blocker, with error, age, and loss | 5 | M0.5 | Error statistics match the configuration |
| **M3.2** | Target matching and trust gate | 5 | M3.1 | CC3, CC4, and CC5 pass |
| **M3.3** | P2 and the geometric baseline | 5 | M1.5, M3.2 | P2 without sensing equals P1 |
| **M3.4** | Masked, delayed, and shuffled sensing tests | 3 | M3.3 | First H3 result |
| **M4.1** | Passive eavesdropper with uncertain position | 3 | M0.4 | SINR gap matches the README |
| **M4.2** | Secrecy outage and allowed beam IDs | 5 | M4.1, M1.4 | Limits match the table with forecast error |
| **M4.3** | P3 with PDCP fallback | 5 | M4.2, M3.3 | CC1 and CC15 pass |
| **M4.4** | Secrecy and throughput experiment | 3 | M4.3 | First H4 result |
| **R1.1** | Corner case and deadline tests | 5 | M4.3 | All v1.0 corner cases pass |
| **R1.2** | Graphs, report, model and data descriptions | 5 | M3.4, M4.4 | Each claim links to a result file |
| **R1.3** | Clean rebuild, licence check, tag | 3 | R1.1, R1.2 | A second person reproduces the results |
| | **v1.0 subtotal** | **47** | | |

**Later releases: 123 SP**

| ID | Work item | SP | Release |
| --- | --- | ---: | --- |
| **M2.1** | Granite TTM adapter | 5 | v1.1 |
| **M2.2** | Chronos-2 adapter | 5 | v1.1 |
| **M2.3** | Fine-tuning with 1%, 10%, and 100% of the data; CC13 | 8 | v1.1 |
| **M2.4** | H2 experiment at equal latency | 3 | v1.1 |
| **M3.5** | Mode A echoes in Sionna RT | 13 | v2.0 |
| **M3.6** | Mode D sensing with SRS | 8 | v2.0 |
| **M3.7** | Check against measured data | 8 | v2.0 |
| **M3.8** | H3 over speed, horizon, and angle error | 5 | v2.0 |
| **M4.5** | Joint and secure-null weights | 8 | v2.0 |
| **M4.6** | Separate target and beam pair (UC5) | 8 | v2.0 |
| **M4.7** | Spoofing, jamming, and false SRS (CC6) | 8 | v2.0 |
| **M4.8** | Multi-user scheduler with [RRM algorithms](#rrm-algorithms-in-the-scheduler) and secrecy limits (UC6) | 13 | v2.0 |
| **M4.9** | Neighbouring-cell beams and device rotation (UC7, CC16) | 5 | v2.0 |
| **M4.10** | Sensing privacy (UC8) and full H4 experiment | 5 | v2.0 |
| **M5.1** | Model export and beam ID comparison | 5 | v3.0 |
| **M5.2** | Latency and energy measurement | 5 | v3.0 |
| **M5.3** | Scheduler timing and load test with many users | 8 | v3.0 |
| **M5.4** | H5 result and field-trial recommendation | 3 | v3.0 |

**Planning rule:** the number of sprints is the remaining story points divided by the points completed per sprint. For example, a team that completes 20 SP per sprint needs 6 sprints for v1.0 and 12 for the full plan. The real rate is measured during v0.1.

**Critical path to v1.0:** M0.1 → M0.3 → M0.5 → M1.2 → M1.4 → M1.5 → M3.3 → M4.3 → M4.4 → R1.2 → R1.3. M3.1, M3.2, M4.1, and M4.2 can run in parallel with it.

| Risk | Effect | Response |
| --- | --- | --- |
| The net gain is small even with good prediction | H1b is not supported | Report the region where P0 is sufficient, and the uplink and device savings separately |
| Sensing gives no gain over history | H3 is not supported | Report the limit of angle error and age; v1.0 remains valid as a benchmark |
| The simulator favours one policy | Wrong conclusions | M0 is checked against analytical cases before any model is trained |
| Dataset licence does not allow use | M1.2 or M3.7 is delayed | v1.0 can run on trajectories generated by M0.5 |
| GRU is overconfident on new trajectories | Unsafe direct selection | Calibrate on validation data, then use Top-K probing |
| Effort is underestimated | v1.0 is late | Reduce the number of conditions first, and keep tests and corner cases |

### Research questions and hypotheses

The weight shows how much each package contributes to the [working question](#working-question).

| Package | Research question | Hypothesis | Weight |
| --- | --- | --- | ---: |
| **M0** | Can beam decisions be evaluated consistently at their application time? | Method validation, no hypothesis | 15% |
| **M1** | How well can future beam quality be predicted from communication history? | H1: at a 160 ms period, P1 has at least 50% lower mean regret than P0 (H1a), and higher net throughput than P0 at its best period (H1b) | 20% |
| **M2** | Does pretraining improve prediction at equal latency? | H2: a pretrained open model has at least 10%, and at least 0.5 percentage points, lower mean regret than a GRU at a 160 ms period | 10% |
| **M3** | When does sensing improve beam ID selection? | H3: under blockage at a 160 ms period, P2 has at least 25% shorter mean interruptions than P1, with no lower net throughput after sensing is charged | 25% |
| **M4** | What is the trade-off between secrecy, throughput, and sensing quality? | H4: where a secure beam exists, P3 keeps secrecy outage at or below 5%, with forecast error included, at no more than 10% throughput loss against P2 | 20% |
| **M5** | Can the selected method run within the beam-application deadline? | H5: the 99th percentile end-to-end time is shorter than the prediction horizon | 10% |

H1 to H4 are decided in the [primary condition](#operating-region), with blockage added for H3. H5 is decided on the named hardware. Other conditions are reported, but do not change the verdict. For H1, a 50% reduction means going from 9.6% to 4.8% regret, and H1b needs at most 2.8%. H1a shows that prediction works, and H1b that it is worth using.

For H4, some positions have no secure beam, for example when the eavesdropper is directly behind the user. This is the case in 17% of positions with the 16 × 4 array and 8% with 32 × 2, so no policy could keep the outage below 5% over all decisions. Three values are reported: the outage where P3 claims a secure beam (limit 5%), the share of time without a secure beam, and the total. A fallback to P0 with PDCP ciphering always counts as an outage in the total.

The thresholds are proposed effect sizes, and are fixed after M0, before any model is trained.

### Common experimental method

The primary measure is normalized beam regret, the share of rate lost by choosing beam $`\hat b`$ over the best beam at application time:

```math
\rho(t+\Delta) = \frac{\max_{b} R_b(t+\Delta) - R_{\hat b}(t+\Delta)}{\max_{b} R_b(t+\Delta)}
```

| Factor | Proposed values |
| --- | --- |
| User speed | 30, 60, and 120 km/h |
| Measurement period $`T_m`$ | 20, 40, 80, and 160 ms; decisions every 20 ms in between |
| Prediction horizon `Δ` | Up to $`T_m`$ + 3.4 ms in simulation; set by the sampling rate for measured data |
| Sensing period | 10, 20, 40, and 80 ms |
| Distance and propagation | 25, 50, 100, and 200 m; LOS, NLOS, and blockage |
| Array | 64 elements as 8 × 8, 16 × 4, and 32 × 2 |
| Sensing mode | A (base station monostatic) and D (uplink SRS) |
| Codebook and measured beams | 64 beams, with 8, 16, or 32 measured |
| P0 search method | Exhaustive sweep and hierarchical search, each at every measurement period |
| Predictor input | SRS measured at the base station, CSI-RS with a full measured set, and CSI-RS with a quantized four-beam report |
| Shortlist size K | 1, 2, 4, and 8 |
| Sensing quality | Angle error and measurement age, varied independently |
| Data split | Separate trajectories for training, validation, and test |
| Statistics | At least five training seeds; 95% confidence intervals from a paired bootstrap over test trajectories |

### Work packages

#### M0. Evaluation method

- **Method:** fix the [signalling decisions](#decisions-to-fix-before-implementation), codebook, beam IDs, and time reference. Compute the best beam ID at `t + Δ` for every sample, and verify regret and secrecy rate against an analytical single-path channel.
- **Beam selection:** establishes the reference beam ID used to assess all policies.
- **Layer impact (RF, beamforming, and PHY):** array size, weights $`\mathbf{w}_b`$ for each beam ID, SSB and CSI-RS periods, numerology, and beam application delay are fixed and recorded.
- **Budget impact:** reproduce the link, pointing, resource, and energy values of the [system budgets](#system-budgets) in the simulator.
- **Research contribution:** a reproducible evaluation method that accounts for the delay between measurement and beam application.
- **Operator benefit:** common KPIs for comparing beam-management methods.

#### M1. Beam prediction from communication history

- **Method:** predict the RSRP of all 64 beams at `t + Δ` from a measured subset and its history. Compare P0, last-best beam, a Kalman filter, and a GRU on DeepMIMO trajectories.
- **Beam selection:** rank the predicted values and select from the Top-K beam IDs.
- **Measures:** regret, Top-K accuracy, beam-failure rate, and probing overhead.
- **Layer impact (PHY, MAC beam control, and RRC):** the measured CSI-RS set, report period, and number of reported beams are varied. Exhaustive, hierarchical, and predicted searches are compared at equal measurement cost.
- **Budget impact:** compare net throughput at every measurement period, since regret alone hides the overhead.
- **Research contribution:** the longest measurement period that prediction supports, by speed, distance, and beamwidth.
- **Operator benefit:** the uplink symbols and device measurements that can be saved at the same service.

#### M2. Open pretrained models

- **Method:** compare Granite TTM and Chronos-2 with the GRU, zero-shot and after fine-tuning on 1%, 10%, and 100% of the training data. A randomly initialized copy isolates the effect of pretraining.
- **Beam selection:** use forecast uncertainty to choose between direct selection, Top-K probing, and a full sweep.
- **Measures:** regret, uncertainty calibration, inference time, and memory.
- **Layer impact (PHY and MAC beam control):** forecast uncertainty sets the probing size K, the MCS margin, and the switching margin.
- **Budget impact:** report inference energy per decision, with and without batching, next to the regret gain.
- **Research contribution:** evidence on whether general time-series pretraining transfers to radio beam dynamics.
- **Operator benefit:** an estimate of the data needed to adapt a model to a new site.

#### M3. Sensing-aided prediction

- **Method:** track the target, associate it with the served user, and predict its angle at `t + Δ`. Combine this with communication history. Compare [sensing modes](#isac-sensing-modes) A and D in Sionna RT. Use DeepSense 6G and measured SRS captures to check realism.
- **Beam selection:** sensing updates the ranking of beam IDs. The geometric choice $`b_{\text{geo}}`$ is a separate baseline.
- **Measures:** regret, association error, outage duration, and sensing resource use. Masked, delayed, and time-shuffled sensing isolate its contribution.
- **Layer impact (PHY, MAC scheduler, and RF):** the share of slots and power given to sensing is varied, and its cost is charged to the data rate.
- **Budget impact:** charge sensing its downlink symbols, 0.84% to 6.7%, and 2.5 mJ per update, and compare them with the shorter interruptions.
- **Research contribution:** the operating region, in speed, horizon, and sensing error, where sensing adds information beyond communication history.
- **Operator benefit:** guidance on which sites and mobility conditions justify sensing resources.

#### M4. Secure beam selection

- **Method:** apply secrecy and sensing limits to the predicted beams in Sionna RT. Study a passive eavesdropper first, then sensing inference, spoofed sensing, and jamming.
- **Beam selection:** choose the highest-rate beam ID that meets the limits. Extend this to a communication and sensing beam pair for a separate target.
- **Measures:** secrecy rate and outage, adversary's target-position error, throughput, and sensing error. The ciphered fallback is compared with pausing user data.
- **Layer impact (Beamforming, PHY, and MAC scheduler):** codebook, joint, and secure weights are compared over $`\alpha`$, angular separation, and angle error. The proportional-fair scheduler is extended to several users with secrecy limits.
- **Budget impact:** evaluate the user, target, and eavesdropper link budgets together as transmit power and $`\alpha`$ change.
- **Research contribution:** the trade-off between communication rate, secrecy, and sensing accuracy under prediction error.
- **Operator benefit:** the throughput cost of each protection level, to support service planning.

#### M5. Edge feasibility

- **Method:** export the selected model and measure each term of the [timing budget](#timing-budget) on named hardware.
- **Beam selection:** compare the beam IDs chosen before and after export, and when decisions arrive late.
- **Measures:** median and 99th percentile latency, memory, energy per decision, and change in regret.
- **Layer impact (MAC scheduler, PHY, and RF):** inference is aligned with the scheduler deadline, and TCI indication and beam switching delay are included.
- **Budget impact:** measure every term of $`E_{\text{dec}}`$ and report delivered bits per joule.
- **Research contribution:** the relation between model size, latency, and usable prediction horizon.
- **Operator benefit:** computing requirements for a field trial.

### Expected outcomes

- **M0 to M2:** a reproducible benchmark of conventional, learned, and pretrained beam prediction.
- **M3:** a quantified account of when sensing improves beam ID selection.
- **M4 and M5:** a characterization of the security trade-off and the practical operating limits.

Each hypothesis may be supported or rejected. Both outcomes are reported, since both inform the working question.

### Planned repository structure

```text
configs/            Scenario, model, and policy settings
src/
  scenarios/        Sionna, DeepMIMO, and DeepSense adapters
  observations/     Features, time alignment, and sensing noise
  trust/            Sensing checks and fallback rules
  predictors/       Baselines and open-model adapters
  policies/         P0 to P3 beam selection
  evaluation/       Metrics, ablations, and reports
tests/              Interface, metric, and data-leakage tests
docs/images/        Illustrations used in this README
docs/specs/         Implementation specifications for v1.0
docs/decisions/     Architecture decision records
```

## Evaluation plan

Compare P0 to P3 under the same channel, mobility, antenna, and resource assumptions.

**Stage A: prepare the data**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    A["Step 1: Fix array, link budget, speeds, and eavesdropper model"] --> B["Step 2: Generate user, target, and eavesdropper trajectories"]
    B --> C["Step 3: Compute true RSRP of 64 IDs and best ID at t + Δ"]
    C --> D["Step 4: Create inputs up to time t with quantization, noise, age"]
    D --> E["Step 5: Split by trajectory: train, validation, test"]
    E --> F{{"Step 6: Inputs newer than t, or shared trajectories?"}}
    F -->|yes| X(["Correct them: return to Step 4"])
    F -->|no| OK(["Valid data: go to Stage B"])
```

**Stage B: test the hypothesis**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    G["Step 7: Train P1 and P2 with five seeds"] --> H["Step 8: Run P0 to P3 on the same test trajectories"]
    H --> I["Step 9: Compute regret, secrecy, throughput, latency, energy"]
    I --> J["Step 10: Group by speed, horizon, distance, LOS; 95% intervals"]
    J --> K{{"Step 11: Threshold met with interval support?"}}
    K -->|no| N["Not supported: report conditions"]
    K -->|yes| L["Step 12: Mask, delay, or shuffle the tested input"]
    L --> M{{"Gain disappears?"}}
    M -->|yes| O["Supported for these conditions"]
    M -->|no| P["Gain has another cause"]
```

- **Vary:** mobility, prediction horizon, sensing and CSI quality and age, feedback or probing budget, and eavesdropper or attacker assumptions.
- **Split by trajectory or scenario:** random splits place neighbouring samples in both training and test data and inflate the results.
- **Ablate:** sensing inputs and security mechanisms separately.
- **Report uncertainty:** use several seeds and show results by speed and scenario as well as the average.
- **Fix the setup first:** select the channel model, dataset or testbed, and threat model before claiming a quantitative advantage.

### How performance is measured

Every metric is computed for each decision on unseen test trajectories, comparing the selected beam ID $`\hat b`$ with the best ID $`b^\star`$ at `t + Δ`. Here $`N_d`$ is the number of decisions.

| Metric | Calculation | Reported as |
| --- | --- | --- |
| **Beam regret** | $`\rho`$, as defined in the [experimental method](#common-experimental-method) | Mean and 95th percentile |
| **SINR loss** | $`\mathrm{SINR}_{b^\star} - \mathrm{SINR}_{\hat b}`$ in dB | Mean and distribution |
| **Top-K accuracy** | Share of decisions whose shortlist contains $`b^\star`$ | K = 1, 2, 4, 8 |
| **Forecast error** | $`\sqrt{\frac{1}{N_d}\sum(\hat\gamma - \gamma)^2}`$ for SINR in dB | By horizon |
| **Calibration** | Difference between stated Top-K probability and observed share | Mean over probability bins |
| **Interruption time** | Time from the start of a blockage to the use of a working beam ID | Mean and 95th percentile in ms |
| **Beam failure** | Share of time with SINR below the lowest MCS threshold | Percent, and mean duration in ms |
| **Net throughput** | $`T_{\text{net}}`$, after beam measurement, sensing, and block errors | Mean and 5th percentile |
| **Secrecy outage** | Share of decisions with secrecy rate below $`r_{\min}`$, including fallback intervals | Percent |
| **Sensing accuracy** | Root mean square error of range and angle for the base station | By distance and clutter level |
| **Sensing leakage** | The same error for the adversary, divided by the base station's error | Ratio; higher is better |
| **Latency** | Time from last measurement to beam use | Median and 99th percentile |
| **Energy efficiency** | Delivered bits divided by radio, sensing, and inference energy | Mbit per joule |

**Comparison method:** P0 to P3 run on the same trajectories with the same random seeds. Differences are calculated per trajectory, and the 95% interval comes from resampling trajectories, because samples within one trajectory are not independent.

### Planned graphs

Each graph answers one question. All show P0 to P3 in the same colours with 95% intervals, and state speed, distance, and propagation condition.

| ID | Graph | Horizontal axis | Vertical axis | What it decides | Package |
| --- | --- | --- | --- | --- | --- |
| **G1** | Regret against measurement period | $`T_m`$, 20 to 160 ms | Mean regret | How rarely beams can be measured | M1 |
| **G2** | Regret against speed | 30 to 120 km/h | Mean regret | The speed above which P1 beats P0 | M1 |
| **G3** | Top-K accuracy | K = 1 to 8 | Share containing best ID | Shortlist size K | M1 |
| **G4** | Net throughput against overhead | Share of symbols used for measurement | Net throughput | Whether prediction beats P0 at its best period | M1 |
| **G5** | Model comparison | Inference time | Mean regret | Which model is best within the time limit | M2 |
| **G6** | Calibration | Stated probability | Observed share | Whether the 0.9 rule can be trusted | M2 |
| **G7** | SINR distribution | SINR | Share of decisions below it | Behaviour at the cell edge and in beam collision | M3 |
| **G8** | Sensing benefit map | Sensing period | Angle error, with interruption time as colour | Where sensing repays its cost | M3 |
| **G9** | Blockage timeline | Time around blockage | SINR and selected beam ID, in two panels | Whether the switch happens before the drop | M3 |
| **G10** | Secrecy trade-off | Secrecy outage | Net throughput | Cost of each protection level | M4 |
| **G11** | Sensing and rate trade-off | Angle error | Net throughput, for several $`\alpha`$ | Best power split | M4 |
| **G12** | Delay breakdown | Stage of the decision path | Time | Which stage to shorten | M5 |
| **G13** | Energy efficiency | Users served per inference batch | Mbit per joule | Number of users needed to break even | M5 |

### Reference curves from the calculated model

These curves come from the equations in this README. They are **not** simulation or measurement results. They show what the simulated graphs should approach in simple cases, which makes errors in M0 and M1 easier to find.

**Reference for G1: when does an old beam start to cost rate?**

![Rate loss against time since the beam was chosen, for 8, 16, and 32 elements per row: 6, 26, and 92 percent at 160 ms](docs/images/rate-loss-horizon.svg)

**Reading:** at 100 m NLOS, keeping the beam for 160 ms costs 6% with 8 elements per row, 26% with 16, and 92% with 32. An array with 8 elements leaves little for prediction to gain at this distance. Layouts with 16 and 32 elements per row are therefore the main test cases for H1, and the 8-element array is a control. The dashed line marks a 10% rate loss, or about 1 dB. The curve starts at the beam centre. The [operating region](#operating-region) averages over all positions and ages.

**Reference for G10: how close can an eavesdropper be?**

![Secrecy outage against eavesdropper angle, for 8, 16, and 32 elements per row, with the 5 percent limit](docs/images/secrecy-outage-angle.svg)

**Reading:** the 5% limit is met when the eavesdropper is about 10° from the beam centre with 8 elements, 5° with 16, and 2.6° with 32. Inside that angle, the policy must choose another beam ID. The curves assume a perfect forecast. With a 3 dB forecast error at 100 m NLOS, the angles grow by about 1.3°, 0.6°, and 0.3°.

### How results lead to a conclusion

| Result | Conclusion |
| --- | --- |
| P1 is better than P0 in G1, but not in G4 | H1a is supported and H1b is not: prediction works, but measuring often is as good |
| P2 is better than P1 in G8 only with frequent blockage | Activate sensing only in those conditions |
| P2 gain remains when sensing is shuffled | The gain does not come from sensing |
| P3 in G10 loses more than 10% throughput at 5% secrecy outage | H4 is not supported for that condition |
| Late decisions in G12 exceed 1% | The model or the signalling path must be shortened |

## Initial research notes

**Status:** Scoping notes for a literature review and case study, not a systematic review. Sources and claims should be checked against the full papers and current 3GPP releases before drawing conclusions.

### Working question

Can sensing observations available in an integrated sensing and communication (ISAC) radio access network (RAN) improve future-beam selection over conventional NR beam management, while preserving communication confidentiality and limiting sensing-information leakage?

### Baseline comparison

- **Without ISAC:** Establish a conventional NR beam-management baseline using reference-signal measurements, beam selection/refinement, and the associated reporting and recovery procedures. 3GPP TS 38.214 is a starting point for the physical-layer procedures. Record measurement and signaling costs rather than treating beam selection as cost-free.
- **With ISAC:** Add sensing-derived observations (for example, target or environment state estimates) as inputs to beam prediction. Treat sensing availability, accuracy, latency, and resource use as explicit costs and constraints.
- **Important distinction:** 3GPP TR 22.837 is a study on ISAC use cases and requirements; it should not be read as proof that a particular AI predictor or security mechanism is standardized. Verify the current version and status of each specification used.

### Initial findings and hypotheses to test

1. Predictive beamforming is motivated by mobility and beam-measurement/feedback delay: a useful predictor must select a beam that will be good when it is applied, not merely classify the current best beam.
2. ISAC may provide extra context for prediction, but any gain must be compared against the non-ISAC baseline at matched overhead, latency, power, and sensing-resource budgets.
3. Accuracy alone is insufficient. Report user throughput or spectral efficiency, beam-selection regret, outage/beam-failure rate, probing and feedback overhead, prediction latency, and energy cost.
4. Security has at least two distinct objectives: protect communication data from eavesdropping, and limit unauthorized inference of sensed targets or environments. A threat model should separately consider passive eavesdropping, malicious or colluding sensing/communication receivers, and integrity/availability risks such as spoofed observations or jamming.
5. A security claim should be measured alongside sensing and communication utility (for example, secrecy rate or leakage, sensing error/SCNR, and availability); a beam that merely points away from one eavesdropper may compromise the other service.

These are research hypotheses and framing questions, not established results for this repository's proposed system.

### Industry perspectives: what vendors are building and testing

Public vendor work points to distinct, concrete parts of this problem; it does not establish that this repository's proposed combination is already proven:

- **Qualcomm — beam prediction in an OTA network:** Qualcomm reported a 28 GHz over-the-air test network with ML beam prediction at both base station and device, targeting lower signaling overhead, higher usable capacity, and longer device battery life. It also described sequential training for multi-vendor channel-state feedback to avoid sharing proprietary neural-network knowledge. This supports including a communication-measurement-only predictor and measuring signaling cost; it is not evidence that ISAC inputs improve prediction or security. [Qualcomm, MWC 2023 demos](https://www.qualcomm.com/news/onq/2023/02/mobile-world-congress-2023-qualcomm-demos-5g-advanced-to-6g)
- **NVIDIA — sensing algorithm and reported detection metrics:** NVIDIA's Aerial Sense material describes NeuralMTI for clutter suppression and denoising in cellular ISAC. NVIDIA reports simulation results of 41.2% higher detection accuracy, 60.7% fewer false detections, and 85x lower clutter power versus traditional ISAC approaches. These are vendor-reported simulation results, not independently reproduced results or beam-prediction/security gains; use them to motivate sensing-quality metrics and reproduce comparable baselines before making claims. [NVIDIA Technical Blog](https://developer.nvidia.com/blog/nvidia-aerial-sense-unlocking-high-fidelity-sensing-in-cellular-networks)
- **Ericsson — RAN-side AI functions:** Ericsson lists AI-managed beamforming, outdoor positioning, and instant coverage prediction. In a separate AI-in-RAN overview, it reports results from 15+ deployments and trials, including up to 20% higher downlink throughput and up to 10% better spectral efficiency. These are portfolio-level vendor claims, not isolated beamforming measurements or evidence for ISAC/security gains. [AI-ready radios and software](https://www.ericsson.com/en/press-releases/2026/2/ericsson-launches-ai-ready-radios-antennas-and-ai-ran-software-to-power-future-networks); [AI in RAN results](https://www.ericsson.com/en/news/2026/6/the-ran-gets-smarter-ericsson-puts-ai-where-it-matters)
- **Keysight — controlled ISAC validation:** Keysight describes a 3GPP-aligned lab workflow combining sensing/channel models and real-time RF channel/target emulation. Its scenarios account for target echoes and environmental backscatter, including delay, Doppler, multipath, path loss, blockage, and interference; it covers monostatic, bistatic, and multistatic setups. This suggests testing predictors under controlled propagation and target changes, not only clean static channels. [Keysight ISAC validation use case](https://www.keysight.com/in/en/use-cases/validate-isac-target-detection-classification-and-tracking.html)

Together, these perspectives motivate separate communication-only and sensing-aided predictors, explicit sensing and signaling budgets, and reproducible dynamic-channel validation. None by itself demonstrates secrecy, privacy, resistance to spoofed sensing inputs, or an end-to-end benefit from combining predictive beamforming with secure ISAC; those remain questions for this study.

### AI-specific design implications

The vendor examples suggest concrete design choices for an AI study, not a single prescribed model:

- **Specify prediction inputs and target time.** Qualcomm describes time- and spatial-domain beam prediction using channel measurements and potentially location, velocity, domain knowledge, and environmental or application context. Define the feature window, beam/RSRP/SINR target, and prediction horizon at which the beam will actually be applied. Ablate each feature group so gains from sensing can be separated from gains due to mobility/context information. [Qualcomm, *Towards an AI-native communications system design*](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/Towards-an-AI-native-communications-system-design.pdf)
- **Treat temporal alignment and preprocessing as part of the model.** NVIDIA's NeuralMTI is a sensing-side example, not a beam predictor: it applies rank-1 SVD clutter suppression, then a 1.35-million-parameter U-Net with shifted-window attention to range-Doppler maps, aligning history by Doppler shear before denoising. This illustrates a hybrid signal-processing/learned pipeline; its architecture or detection results cannot be assumed to transfer to CSI or beam selection. [NVIDIA NeuralMTI technical documentation](https://nvidia.github.io/aerial-isac-sdk/v1.1.0/src/aerial_isac/pipeline/neural_mti/README.html)
- **Measure simulation-to-deployment generalization.** NVIDIA documents an early NeuralMTI model trained on synthetic scenes and target trajectories, with other scenes, trajectories, and measured captures not yet tested in that version. For this case study, separate train/test data by trajectory, speed, scene, and channel realization; then test on measured or independently generated channels where available. Report performance by domain, not only a pooled average. [NVIDIA Aerial ISAC SDK source](https://github.com/NVIDIA/aerial-isac-sdk/blob/main/src/aerial_isac/pipeline/neural_mti/README.md)
- **Budget inference where the beam decision happens.** Nokia describes centralized model training with inference increasingly distributed to RAN-edge nodes, and AI models operating at radio timescales. Compare edge-feasible inference against any centralized option using end-to-end observation-to-action latency, model size, memory, and energy—not offline accuracy alone. [Nokia AI-RAN](https://www.nokia.com/radio-access/ai-ran/)
- **Test distribution shift and stale inputs explicitly.** A published AI/ML beam-management evaluation reports lower prediction accuracy when test mobility differs from training conditions, as beam measurements become outdated faster at higher speed. Split test results by speed and measurement age, and report Top-1/Top-K prediction together with future-beam regret, outage, and throughput; classification accuracy alone does not establish useful beam selection. [AI/ML beam-management evaluation](https://arxiv.org/abs/2404.15326)

### <mark>Refer Priority literature and standards to verify</mark>

- **Potential direct prior work:** *AI-Driven Predictive Beamforming for Secure ISAC in 6G Vehicular Networks* appears in IEEE Xplore and UCL Discovery. Its title closely matches this repository's topic but the deployment is for vehicular network.
  - [IEEE Xplore record](https://ieeexplore.ieee.org/abstract/document/11717704)
  - [UCL Discovery record](https://discovery.ucl.ac.uk/id/eprint/10232064/)
- **RAN / ISAC scope:** 3GPP [TR 22.837, Study on Integrated Sensing and Communication](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=4044).
- **Conventional NR beam-management baseline:** 3GPP [TS 38.214, NR; Physical layer procedures for data](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216).
- **Learned beam prediction example:** *Machine Learning Based Time Domain Millimeter-Wave Beam Prediction for 5G-Advanced and Beyond: Design, Analysis, and Over-The-Air Experiments* ([IEEE Xplore](https://ieeexplore.ieee.org/document/10123939)).
- **Physical-layer security framing:** *Physical Layer Security for Integrated Sensing and Communication: A Survey* ([IEEE Xplore](https://ieeexplore.ieee.org/document/11124234/metrics)).
- **Security and privacy threat survey:** *Secure and privacy-preserving issues in integrated sensing and communication-enabled wireless networks: a survey* ([Springer](https://link.springer.com/article/10.1186/s13634-025-01277-w)).
- **Specific eavesdropper model to examine:** *Joint Beamforming Design for Integrated Sensing and Communication Systems with Hybrid-Colluding Eavesdroppers* ([arXiv:2502.04912](https://arxiv.org/abs/2502.04912)).

### Open questions for the next research pass

Each question names the quantity to be determined and how it affects the beam ID, secrecy, or a [system budget](#system-budgets). A linked source addresses a related problem. **Own** marks a question arising from this study's design, for which no source has been identified yet.

#### Scope and novelty

- What is the exact novelty relative to the direct prior-work match above, and to [secure predictive beamforming with radar tracking of eavesdroppers](https://doi.org/10.1109/TWC.2025.3567799)? A candidate is codebook-constrained beam ID selection with measured NR overhead, latency, and energy.
- Which adversary capabilities and security objective will be evaluated, and what baseline protection is assumed?
- Which public data, simulator, channel model, or testbed can reproduce both the conventional and ISAC-assisted cases?

#### AI model and learning (M1 to M3)

- **Output space:** should the model output per-beam RSRP over the codebook, or the beamforming matrix directly as in [predictive ISAC beamforming](https://arxiv.org/abs/2202.03811)? Direct output removes codebook loss but needs hybrid or digital hardware and has no NR beam ID.
- **Loss function:** does training on RSRP error, beam ranking, or regret $`\rho`$ give the lowest secrecy outage when the [decision rule](#decision-rule) is applied afterwards? *(Own)*
- **Information gain:** how large is $`I(b^\star_{t+\Delta};\, \mathbf{s}_t \mid \mathbf{h}_{\le t})`$, the information that sensing state $`\mathbf{s}_t`$ adds to communication history $`\mathbf{h}_{\le t}`$, as a function of speed, `Δ`, and LOS state? *(Own)*
- **Fusion point:** does fusion of range-angle and range-Doppler maps, as in [radar-aided beam prediction](https://arxiv.org/abs/2111.09676), outperform fusion of tracked states $`(R, \theta, v_r)`$ enough to justify its compute energy?
- **Calibration:** is the predicted probability of the Top-K set containing $`b^\star`$ accurate enough to choose K for a target miss rate, including at unseen speeds? *(Own)*
- **Input limits:** how much regret is added when the input changes from 16 unquantized beams to a four-beam report with 2 dB differential steps? *(Own)*
- **Generalization:** how does accuracy change with speed, array size, and codebook? Generalization of spatial and temporal prediction is examined in [5G-Advanced beam management](https://arxiv.org/abs/2404.15326).

#### Sensing accuracy to beam error (M3)

- **Error propagation:** how do delay, Doppler, and angle errors propagate through the tracker to beam gain loss? [Closed-form results](https://arxiv.org/abs/2611.40561) exist for a Kalman-based chain. Does a learned predictor attenuate or amplify the same errors?
- **Array size:** a 3° error costs 0.6 dB with 8 elements and 14.6 dB with 32. At which array size does sensing accuracy, and not codebook spacing, limit performance? *(Own)*
- **Sensing duty cycle:** what is the smallest $`T_s`$ and longest update period that keep $`\sigma_\theta`$ below a quarter of the beamwidth, and can SSB or CSI-RS echoes meet it without dedicated symbols? *(Own)*
- **Self-interference:** what transmit-to-receive isolation is needed so that the residual stays below the echo level, about −76 dBm at 100 m in the link budget? *(Own)*
- **Target association:** how does wrong target-to-user matching affect regret when vehicles are closer than the angular resolution? [Target-conditioned fusion](https://arxiv.org/abs/2611.37802) addresses crowded road scenes.
- **Blockage:** how early must a blocker be detected to measure and select a reflected-path beam, given the sum of inference, signalling, and switching delays? *(Own)*

#### Secure beam selection (M4)

- **Eavesdropper as target:** when the sensed target is the [communication eavesdropper](https://arxiv.org/abs/2507.23234), which split $`\alpha`$ meets both the angle-accuracy limit and $`\mathrm{SINR}_e`$ limit?
- **Unknown eavesdropper:** can secrecy outage be controlled without eavesdropper channel labels? One approach uses [radar echo feedback to guide jamming](https://arxiv.org/abs/2603.05062). Can similar feedback filter beam IDs?
- **Null accuracy:** at which angular separation and $`\sigma_{\theta_e}`$ does a projected null lose its advantage over sensing waveforms used as [artificial noise](https://arxiv.org/abs/2502.04912)?
- **Sensing eavesdropper:** how much target information does an unauthorized receiver obtain? Use [mutual information](https://arxiv.org/abs/2312.00981) or [detection divergence](https://arxiv.org/abs/2512.19974) as the leakage measure, and test how it varies with the chosen beam ID.
- **Beam ID leakage:** how accurately can an observer reconstruct a user's path from the sequence of indicated beam IDs, and does the switching margin reduce this? *(Own)*
- **Model attacks:** what perturbation of RSRP or sensing input, in dB or degrees, moves the decision to a beam with higher $`\mathrm{SINR}_e`$? [Adversarial training](https://arxiv.org/abs/2305.09679) has been studied for beam prediction, but not identified here for secrecy-constrained selection.
- **Power control:** once the user reaches peak MCS, how much should transmit power be reduced to improve secrecy, and what does this do to echo SINR? *(Own)*

#### Scheduler, latency, and energy (M3 to M5)

- **Sensing allocation:** should sensing symbols be triggered when forecast entropy exceeds a threshold, in place of a fixed period? *(Own)*
- **Link adaptation:** which MCS back-off, as a function of forecast variance, holds the first-transmission block error rate at 10%? *(Own)*
- **Scheduler coupling:** how much proportional-fair throughput is lost when secrecy limits remove beams that serve several users? *(Own)*
- **Energy break-even:** at which model size and batch size does the added delivered bits per joule exceed inference and sensing energy? *(Own)*
- **Model updates:** which statistic of the regret or calibration error should trigger retraining, and how can updates avoid storing target trajectories? *(Own)*

#### Evaluation validity (M0, M3)

- **Channel consistency:** do the communication and sensing channels in simulation share the same scatterers and motion? Independent generation would misstate the information gain. *(Own)*
- **Proxy sensing:** how well do gains from separate LiDAR, as in [measured future-beam prediction](https://arxiv.org/abs/2203.05548), transfer to sensing with the communication waveform?

## Disclaimer

This repository is a research and study design, shared for academic and technical discussion.

- **Research stage:** the architecture, hypotheses, and roadmap are proposals. Target values, package weights, and the worked beam-selection example are illustrative or proposed, and are not measured results.
- **Sources:** the references are a starting bibliography, first collected on 2027-01-01. Performance figures from vendors and papers are as reported by their authors and have not been reproduced here.
- **Standards:** 3GPP procedures are summarized for study purposes. The published specification for the relevant release is the authoritative source.
- **Third-party names:** companies, products, and models are mentioned for technical context only, which does not imply endorsement in either direction. Trademarks belong to their owners.
- **Security:** the secrecy and privacy methods are research topics under stated assumptions. They complement standard network security and do not replace it.

Corrections and suggestions are welcome through [GitHub issues](https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC/issues).

## Citation

If you use the architecture, roadmap, or evaluation method described here, please cite this repository:

> R. K. Dash, "AI-Driven Predictive Beamforming for Secure ISAC: Architecture and Study Design," GitHub repository, 2027. [Online]. Available: https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC

```bibtex
@misc{dash2027secureisac,
  author       = {Dash, Rajib Kumar},
  title        = {{AI-Driven Predictive Beamforming for Secure ISAC}: Architecture and Study Design},
  year         = {2027},
  howpublished = {GitHub repository},
  url          = {https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC},
  note         = {Accessed: YYYY-MM-DD}
}
```

This document changes over time, so include the access date or the commit hash of the version you used.

## License

This repository is released under the [MIT License](LICENSE). Copyright (c) 2026 Rajib Kumar Dash.

You may use, modify, and distribute its content, including commercially, provided that the copyright and license notice are kept. It is provided without warranty.

The license covers this repository only. The external models, datasets, tools, papers, and standards mentioned here remain under their own terms. See [Getting started with open-source models](#getting-started-with-open-source-models) for the license notes collected so far.

# AI-Driven Predictive Beamforming for Secure ISAC

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. Vendor work below informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish its security.

**Status:** Architecture and study design. No implementation or results yet.

## Table of Contents

- [Research problem and objectives](#research-problem-and-objectives)
- [Architecture](#architecture)
  - [Beam prediction and beam ID selection](#beam-prediction-and-beam-id-selection)
  - [Cross-layer design](#cross-layer-design)
  - [System budgets: link, pointing, radio resource, and energy](#system-budgets)
  - [SINR evaluation for beam ID selection](#sinr-evaluation-for-beam-id-selection)
  - [Mathematical model by layer](#mathematical-model-by-layer)
  - [Security architecture](#security-architecture)
  - [Comparison policies](#comparison-policies)
- [Getting started with open-source models](#getting-started-with-open-source-models)
- [Operator benefits](#operator-benefits)
- [Implementation roadmap](#implementation-roadmap)
  - [Research questions and hypotheses](#research-questions-and-hypotheses)
  - [Work packages](#work-packages)
- [Evaluation plan](#evaluation-plan)
- [Initial research notes](#initial-research-notes)
  - [Open questions for the next research pass](#open-questions-for-the-next-research-pass)
- [Disclaimer](#disclaimer)
- [Citation](#citation)
- [License](#license)

## Research problem and objectives

**Problem.** In mobile 28 GHz links, the best beam changes between measurement and use. Sensing can show where the user is moving, but it consumes radio time and energy, and illuminating a target can expose the user's data or the target's position. It is not yet established when sensing improves the future beam choice enough to repay these costs while meeting a secrecy limit.

**Objective.** Define and test a reproducible method that predicts the quality of all 64 beam IDs at application time `t + Δ`, and selects the highest-rate ID that meets limits on secrecy, sensing error, latency, and energy.

**Measurable goals.** The targets are proposed values, to be fixed in M0.

| Goal | Comparison | Measure and target | Package |
| --- | --- | --- | --- |
| Predict the future beam from RSRP history | P1 against P0 | At least 10% lower mean regret at equal probing overhead | M1 |
| Identify a suitable open model | Granite TTM and Chronos-2 against a GRU | At least 5% lower mean regret at equal latency | M2 |
| Determine when sensing repays its cost | P2 against P1 | At least 10% lower mean regret, and more than 5.1% higher spectral efficiency to cover 5% sensing time | M3 |
| Keep communication confidential | P3 against P2 | Secrecy outage at or below 5%, with at most 10% throughput loss | M4 |
| Limit what others learn from sensing | P3 against P2 | Adversary's target-position error, reported with the legitimate sensing error | M4 |
| Act before the beam is needed | Full decision path | 99th percentile time below `Δ`, with energy per decision reported | M5 |

**Conditions.** Results are reported by speed (30 to 120 km/h), horizon (20 to 160 ms), distance (50 to 200 m), and LOS, NLOS, or blockage, using trajectories not seen in training. This matters because a 3 dB beam error costs no rate at 100 m LOS but 28% at 100 m NLOS.

**Intended use.** The work is meant to help researchers and network engineers decide where sensing-aided beam prediction is worth deploying, and to give an auditable path from hypothesis to edge evaluation. It does not claim that the combined system or its security benefit has already been demonstrated.

## Architecture

The design below is a proposal to build and test against. No component has been implemented in this repository yet.

### Design principles

Each principle follows from a property of predictive beamforming for secure ISAC at 28 GHz. The values come from the [system budgets](#system-budgets) and the [mathematical model](#mathematical-model-by-layer).

| Principle | Technical basis | Design rule | Tested in |
| --- | --- | --- | --- |
| **1. Predict averaged RSRP per beam ID, not instantaneous CSI** | At 120 km/h the channel phase changes within 0.14 ms, but at 100 m a beam stays valid for 664 ms with 8 elements and 166 ms with 32 | The predictor outputs the mean and deviation of L1-RSRP at `t + Δ`, for `Δ` from 20 to 160 ms | M1 |
| **2. Forecast all 64 beam IDs, then select** | The strongest beam may fail the secrecy limit, as beam 19 does in the [worked example](#how-the-beam-id-is-chosen) | The predictor never selects a beam. The policy ranks the 64 forecasts, applies the limits, and picks the best allowed ID | M1, M4 |
| **3. Use sensing only when it improves the beam decision** | Sensing uses 5% of radio time, so it must raise spectral efficiency by more than 5.1%. A 3° angle error costs 0.6 dB with 8 elements and 14.6 dB with 32 | Sensing enters the predictor only if it is fresh, consistent with the track, and matched to the user. A geometric beam ID also needs line of sight and an angle error below a quarter of the beamwidth | M3 |
| **4. Apply secrecy as a limit on each beam ID** | At 100 m NLOS, 5% secrecy outage at 1 bit/s/Hz requires the eavesdropper's mean SINR to be 8.5 dB below the user's | Beam IDs with $`P_{\text{out},b} > \epsilon`$ are removed before the rate is maximized, so a higher rate cannot compensate for lost secrecy | M4 |
| **5. Share power and beam direction between functions explicitly** | With $`\alpha = 0.8`$, a separate sensing stream towards the user limits user SINR to 6 dB. Sensing with the user's own signal avoids this. Illuminating a target that is also the eavesdropper raises its SINR | The data signal is reused for sensing when the user is the target. Otherwise $`\alpha`$ is chosen subject to the user SINR, sensing error, and secrecy limits together | M3, M4 |
| **6. Finish the decision before the beam is needed** | Measurement, transport, inference, policy, and switching must all fit within `Δ` | The policy checks the remaining time before TCI indication. If it is too short, the current beam is kept and the P0 search starts | M5 |
| **7. Compare methods at equal radio time and energy** | Hierarchical search needs only 16 measurements. Single-user inference at 10 mJ exceeds the 2.3 mJ saved by measuring 12 beams in place of 64 | Gains are reported as net throughput and delivered bits per joule, against the hierarchical P0 baseline | M1 to M5 |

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

Measure every term and report the 95th or 99th percentile as well as the mean. Count a forecast that misses its deadline as a fallback, and keep it in the results.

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
| **Switching margin** | Predicted RSRP gain required to leave a beam that is still allowed | 3 dB |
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

P0 stays on beam 17, because it is the strongest when measured. Its predicted RSRP is 7 dB below beam 18, so the 3 dB switching margin is met. P1 or P2 would choose beam 19 if their forecast matched this table. P3 chooses beam 18 and gives up 60 Mbps to meet the secrecy limit. The example shows three separate effects to measure: prediction gain, sensing gain, and security cost.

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
- **Scope:** M1 to M3 use one user, where this reduces to highest predicted rate. A multi-user extension follows in M4.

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
| Base station | 8 × 8 array, 5 dBi elements, 30 dBm transmit power, 53.1 dBm EIRP, 7 dB noise figure |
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

With $`\sigma`$ = 10 dBsm (vehicle) and base-station array gain on transmit and receive, the echo is −64.2 dBm at 50 m, −76.3 dBm at 100 m, and −88.3 dBm at 200 m. Coherent processing over $`T_s`$ = 0.5 ms adds 53 dB against noise. A beam error is counted twice, because it reduces both transmit and receive gain. The resulting echo SINR, with self-interference and clutter, is given in the [SINR evaluation](#sinr-evaluation-for-beam-id-selection).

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

**Design consequence:** moving from 16 to 12 beams saves less than 1% of radio time in both cases. Sensing at 0.5 ms in every 10 ms uses 5%, which exceeds that saving. Sensing must therefore repay its cost through lower outage and regret, or reuse signals that are already transmitted.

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
| Dedicated sensing, 0.5 ms | 2.5 mJ |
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

**Consequence:** up to 200 m, clutter suppression limits sensing, not transmit power. The 0.18° bound is far below the quarter-beamwidth limit of 3.2°, so a shorter sensing time can be tested to reduce the 5% overhead. Low-speed targets are harder, because Doppler suppression is weaker for them.

#### Eavesdropper SINR and the allowed beam IDs

The limit on $`\overline{\mathrm{SINR}}_{e,b}`$ follows from the [secrecy test](#security-which-beam-ids-are-allowed) with $`r_{\min}`$ = 1 bit/s/Hz and 5% outage, including the 7.4 bit/s/Hz peak rate:

| User link | User SINR | Highest allowed mean eavesdropper SINR | Required gap |
| --- | ---: | ---: | ---: |
| 100 m LOS | 28.7 dB | 14.4 dB | 14.3 dB |
| 200 m LOS | 22.4 dB | 14.4 dB | 8.0 dB |
| 100 m NLOS | 8.2 dB | −0.3 dB | 8.5 dB |
| 200 m NLOS | −2.4 dB | None | Infeasible, as the user rate is below 1 bit/s/Hz |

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
| **M1** | SINR loss: best beam ID minus selected beam ID at `t + Δ` | Mean at most 1.0 dB at 100 m NLOS, equal to 10% rate loss |
| **M2** | Error deviation $`\sigma_\gamma`$ of forecast SINR, with and without interference input | At most 3 dB, which needs a 3.8 dB MCS back-off |
| **M3** | 5th percentile user SINR under mobility and blockage; echo SINR against clutter level | P2 above P1 at equal radio time |
| **M4** | User-to-eavesdropper SINR gap for every selected beam ID; effect of $`\alpha`$, $`\kappa_e`$, and power control | Gap meets the table above in at least 95% of decisions |
| **M5** | SINR loss caused by late or quantized decisions | At most 0.5 dB added loss |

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

$`\eta_b`$ is the spectral efficiency on beam $`b`$. The second expression is the break-even condition for sensing. This example compares a hierarchical search whose beam has become 3 dB misaligned with a sensing-aided prediction that stays aligned, using 12 beam measurements and 5% sensing:

| Link | P0, 3 dB misaligned | P2, aligned | Change |
| --- | ---: | ---: | ---: |
| 100 m LOS | 2645 Mbit/s | 2517 Mbit/s | −5% |
| 200 m LOS | 2309 Mbit/s | 2517 Mbit/s | +9% |
| 100 m NLOS | 758 Mbit/s | 1000 Mbit/s | +32% |
| 200 m NLOS | 132 Mbit/s | 224 Mbit/s | +70% |

- **Consequence:** dedicated sensing must raise spectral efficiency by more than 5.1% to pay for itself. It loses throughput at 100 m LOS and can gain in NLOS. The table assumes ideal prediction, so it shows the upper limit of the gain for this case.

#### RLC and PDCP: effect of an outage

```math
Q_{\text{buf}} = \lambda_{\text{in}}\, T_{\text{out}}, \qquad T_{\text{out}} = T_{\text{detect}} + T_{\text{search}} + T_{\text{switch}}
```

$`\lambda_{\text{in}}`$ is the arriving data rate and $`T_{\text{out}}`$ is the outage time.

- **Example:** a 100 ms blockage at 758 Mbit/s queues 9.5 MB.
- **Consequence:** if prediction moves detection and search ahead of the blockage, only $`T_{\text{switch}}`$ remains. Packet delay is therefore reported along with throughput. PDCP ciphering is unaffected.

#### Security: which beam IDs are allowed

For an eavesdropper with Rayleigh fading and mean SINR $`\bar\gamma_{e,b}`$ on beam $`b`$, the probability that the secrecy rate falls below $`r_{\min}`$ (bit/s/Hz) is:

```math
P_{\text{out},b} = \exp\left(-\frac{(1+\gamma_{u,b})\,2^{-r_{\min}} - 1}{\bar\gamma_{e,b}}\right)
```

Setting $`P_{\text{out},b} \le \epsilon`$ gives the test applied to every shortlisted beam ID:

```math
\bar\gamma_{e,b} \le \frac{(1+\gamma_{u,b})\,2^{-r_{\min}} - 1}{\ln(1/\epsilon)}
```

- **Example:** at 100 m NLOS the user SINR is 8.2 dB. For $`r_{\min}`$ = 1 bit/s/Hz and $`\epsilon`$ = 5%, the eavesdropper's mean SINR must be at most −0.3 dB, which is 8.5 dB below the user.
- **Consequence:** the policy removes each beam ID whose gain towards the eavesdropper breaks this limit, then selects the highest-rate ID that remains. The expression holds while $`(1+\gamma_{u,b})\,2^{-r_{\min}} > 1`$. Above peak MCS, $`1+\gamma_{u,b}`$ is replaced by $`2^{7.4}`$.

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
| First eavesdropper | One passive eavesdropper with a statistical location | Simplest case that still tests the policy |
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

Predictive beam selection is relevant to operators because beam measurement uses radio resources and measured beams become outdated as users move. The study evaluates these potential benefits:

| Potential benefit | Mechanism | KPI | Studied in |
| --- | --- | --- | --- |
| **Higher usable capacity** | Fewer beams are measured, leaving more resources for data | Overhead share, net throughput | M1, M2 |
| **Improved mobility performance** | The beam is selected for the user's future position | Beam-failure rate, 5th percentile throughput | M1, M3 |
| **Shorter blockage interruptions** | Sensing indicates a blocked path earlier | Outage duration, recovery time | M3 |
| **Lower device measurement load** | The device measures and reports fewer beams | Measurements and reports per second | M1, M2 |
| **Support for sensing services** | The network also estimates target position and motion | Sensing error at a given throughput | M3, M4 |
| **Improved confidentiality** | Beam selection accounts for signal leakage | Secrecy outage, sensing leakage | M4 |

**Overhead example:** measuring 16 beams and probing a Top-4 shortlist needs 20 beam measurements, compared with 64 for a full sweep. This is a 69% reduction in beam measurements. A hierarchical search already reduces this to 16, so it is the stronger reference (see [beam search](#beam-search)). The resulting throughput gain depends on the share of radio resources used for measurement, so the study reports the net gain:

```math
G_{\text{net}} = \frac{(1 - O_{\text{AI}})\, S_{\text{AI}}}{(1 - O_{\text{P0}})\, S_{\text{P0}}} - 1
```

$`O`$ is the share of resources used for beam measurement, feedback, and sensing, and $`S`$ is the achieved spectral efficiency.

## Implementation roadmap

The investigation is organized as six work packages. Each one addresses a research question, tests a stated hypothesis, and contributes a result that the next package builds on. All are planned work.

| Package | Needs | Result passed on | Used by |
| --- | --- | --- | --- |
| **M0. Evaluation method** | None | Reference beam IDs, metrics, and system budgets | All packages |
| **M1. Beam prediction** | M0 | P0 and P1 results, and the best simple predictor | M2, M3 |
| **M2. Open models** | M1 | Best predictor at equal latency | M3 |
| **M3. Sensing-aided prediction** | M1; M2 if complete | P2 results, and the conditions where sensing helps | M4 |
| **M4. Secure beam selection** | M3 | P3 policy and its throughput cost | M5 |
| **M5. Edge feasibility** | M4 | Measured latency, memory, and energy | Final assessment |

M3 can start after M1 with the best simple predictor, and take in the M2 model later.

### Research questions and hypotheses

The weight shows how much each package contributes to the [working question](#working-question).

| Package | Research question | Hypothesis | Weight |
| --- | --- | --- | ---: |
| **M0** | Can beam decisions be evaluated consistently at their application time? | Method validation, no hypothesis | 15% |
| **M1** | How well can future beam quality be predicted from communication history? | H1: P1 has at least 10% lower mean regret than P0 at equal probing overhead | 20% |
| **M2** | Does pretraining improve prediction at equal latency? | H2: a pretrained open model has at least 5% lower mean regret than a GRU | 10% |
| **M3** | When does sensing improve beam ID selection? | H3: P2 has at least 10% lower mean regret than P1, with a larger gain at higher speed and longer horizon | 25% |
| **M4** | What is the trade-off between secrecy, throughput, and sensing quality? | H4: P3 keeps secrecy outage at or below 5% with at most 10% throughput loss against P2 | 20% |
| **M5** | Can the selected method run within the beam-application deadline? | H5: the 99th percentile end-to-end time is shorter than the prediction horizon | 10% |

The thresholds are proposed effect sizes, chosen for this study and fixed after M0.

### Common experimental method

The primary measure is normalized beam regret, the share of rate lost by choosing beam $`\hat b`$ over the best beam at application time:

```math
\rho(t+\Delta) = \frac{\max_{b} R_b(t+\Delta) - R_{\hat b}(t+\Delta)}{\max_{b} R_b(t+\Delta)}
```

| Factor | Proposed values |
| --- | --- |
| User speed | 30, 60, and 120 km/h |
| Prediction horizon `Δ` | 20, 40, 80, and 160 ms in simulation; set by the sampling rate for measured data |
| Distance and propagation | 50, 100, and 200 m; LOS, NLOS, and blockage |
| Array | 8, 16, and 32 elements per row |
| Codebook and measured beams | 64 beams, with 8, 16, or 32 measured |
| P0 search method | Exhaustive sweep and hierarchical search |
| Predictor input | Full measured set, and a quantized four-beam report |
| Shortlist size K | 1, 2, 4, and 8 |
| Sensing quality | Angle error and measurement age, varied independently |
| Data split | Separate trajectories for training, validation, and test |
| Statistics | At least five training seeds; 95% confidence intervals from a paired bootstrap over test trajectories |

### Work packages

#### M0. Evaluation method

- **Method:** define the codebook, beam IDs, and time reference. Compute the best beam ID at `t + Δ` for every sample, and verify regret and secrecy rate against an analytical single-path channel.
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
- **Budget impact:** compare searches by radio time and report regret against SINR margin, since regret is small where the link is at peak MCS.
- **Research contribution:** prediction gain as a function of speed, horizon, and number of measured beams.
- **Operator benefit:** an estimate of how much beam-measurement overhead can be saved at the same reliability.

#### M2. Open pretrained models

- **Method:** compare Granite TTM and Chronos-2 with the GRU, zero-shot and after fine-tuning on 1%, 10%, and 100% of the training data. A randomly initialized copy isolates the effect of pretraining.
- **Beam selection:** use forecast uncertainty to choose between direct selection, Top-K probing, and a full sweep.
- **Measures:** regret, uncertainty calibration, inference time, and memory.
- **Layer impact (PHY and MAC beam control):** forecast uncertainty sets the probing size K, the MCS margin, and the switching margin.
- **Budget impact:** report inference energy per decision, with and without batching, next to the regret gain.
- **Research contribution:** evidence on whether general time-series pretraining transfers to radio beam dynamics.
- **Operator benefit:** an estimate of the data needed to adapt a model to a new site.

#### M3. Sensing-aided prediction

- **Method:** track the target, associate it with the served user, and predict its angle at `t + Δ`. Combine this with communication history. Use Sionna RT for controlled sensing error and DeepSense 6G for measured data.
- **Beam selection:** sensing updates the ranking of beam IDs. The geometric choice $`b_{\text{geo}}`$ is a separate baseline.
- **Measures:** regret, association error, outage duration, and sensing resource use. Masked, delayed, and time-shuffled sensing isolate its contribution.
- **Layer impact (PHY, MAC scheduler, and RF):** the share of slots and power given to sensing is varied, and its cost is charged to the data rate.
- **Budget impact:** charge sensing its 5% radio time and 2.5 mJ per decision, and compare them with the regret and outage reduction.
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

| Group | Metrics |
| --- | --- |
| Communication | SINR distribution, SINR loss against the best beam ID, throughput, spectral efficiency, beam regret, Top-1 and Top-K accuracy, outage or beam failure |
| Cost | Probing and feedback overhead, tail latency, memory, energy per decision, delivered bits per joule |
| Link | SINR margin, beam gain loss, pointing error, echo SINR, eavesdropper SINR |
| Sensing | Estimation error, SCNR, detection and false-alarm rates |
| Security | Secrecy rate, secrecy outage, sensing leakage, regret under spoofing or jamming |
| Robustness | Performance change on unseen speeds, scenes, and stale inputs; fallback rate |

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
- Which deployment is in scope (for example, vehicular, pedestrian mobility, or fixed wireless), and what prediction horizon and latency budget are realistic?
- Which sensing observations are available to the predictor, where are they processed, and what privacy/security assumptions govern them?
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

- **Sensing allocation:** should sensing symbols be triggered when forecast entropy exceeds a threshold, in place of a fixed 5% share? *(Own)*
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

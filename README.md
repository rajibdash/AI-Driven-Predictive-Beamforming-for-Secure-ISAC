# AI-Driven Predictive Beamforming for Secure ISAC

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. Vendor work below informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish its security.

**Status:** Architecture and study design. No implementation or results yet.

**Contents:** [Objective](#objective) · [Architecture](#architecture) · [Beam ID selection](#beam-prediction-and-beam-id-selection) · [Cross-layer design](#cross-layer-design) · [Open-source models](#getting-started-with-open-source-models) · [Operator benefits](#operator-benefits) · [Roadmap](#implementation-roadmap) · [Evaluation](#evaluation-plan) · [Research notes](#initial-research-notes) · [Disclaimer](#disclaimer) · [Citation](#citation) · [License](#license)

## Objective

To define a reproducible evaluation framework for **AI-driven predictive beamforming in secure Integrated Sensing and Communication (ISAC) networks**. This study compares conventional NR beam management, future beam prediction from communication side measurements and also prediction augmented with sensing derived context under matched latency, deadline, signaling, sensing resource and energy budgets.

It evaluates whether _sensing context_ can improve **future-beam selection under mobility** while explicitly accounting for communication confidentiality and the risk of exposing sensitive information about sensed targets or environments. Performance is assessed across service quality, reliability, radio resource cost, sensing quality and security — not prediction accuracy alone.

## Purpose

This repository provides a disciplined foundation for investigating a promising but unproven combination of AI, beam management, ISAC, and physical-layer security. It frames the research questions, identifies relevant 3GPP standards and prior work, and outlines the controls needed for a meaningful comparison.

The purpose is to help researchers and network engineers distinguish genuine system level gains from improvements that come at the cost of extra overhead, latency, energy, or information leakage. This framework encourages transparent assumptions, scope, defined threat models, scenario-separated evaluation, feature ablations, and metrics such as throughput, beam selection regret, outage, sensing error, secrecy, and leakage.

## Vision

Enable future wireless networks to make **timely, context-aware beam decisions** that sustain high-quality communication and useful sensing—even as users, objects, and radio conditions change—without treating security or operator constraints as afterthoughts.

The long-term vision is a practical, auditable design path from research hypothesis to deployment evaluation: models that generalize across mobility and environments, can meet inference and resource budgets at the RAN edge, and balance communication, sensing, privacy, and resilience objectives. This repository establishes a basis for testing that vision; it does not claim that the combined system or its security benefits have already been demonstrated.

## Goal

Develop a reproducible case study that:

- Establishes a conventional NR beam-management baseline and compares it with communication-history and sensing-aided AI predictors.
- Tests predictions at the beam’s **actual application time**, across mobility, prediction horizons, sensing and CSI quality, and changing channel conditions.
- Measures operator-relevant outcomes: throughput, spectral efficiency, beam regret, outage or beam failure, signaling and probing overhead, inference latency, energy, and sensing performance.
- Defines and evaluates security objectives separately, including protection from eavesdropping and limits on inference from sensing data; considers relevant integrity and availability risks such as spoofed observations and jamming.
- Uses fair resource constraints, documented assumptions, scenario-separated train/test splits, and ablations to identify where sensing inputs or security mechanisms contribute—and where their costs outweigh their benefits.

## Architecture

The design below is a proposal to build and test against. No component has been implemented in this repository yet.

### Design principles

1. **Predict for the time the beam is applied.** The target is the best beam at `t + Δ`, where `Δ` covers the whole path from observation to beam switch.
2. **Keep prediction and decision separate.** The model forecasts beam quality. A separate policy picks the beam and enforces the security and resource limits, so either one can be replaced or audited alone.
3. **Treat sensing as optional and untrusted.** Sensing input is checked for age and plausibility before use. If it fails, the system drops to the communication-only predictor.
4. **Always keep a conventional path.** NR beam management stays available as the baseline and as the last fallback.
5. **Use one interface for every model.** A small recurrent network and a pretrained foundation model receive the same inputs and return the same outputs, which keeps comparisons fair.

### System view

```mermaid
flowchart LR
    subgraph SRC["Data sources"]
        CH["Channel simulator or dataset"]
        SE["Sensing source: echoes, radar, position"]
    end
    subgraph OBS["Observation layer"]
        CF["Communication features: RSRP, CSI, beam history"]
        SF["Sensing features: range, angle, Doppler"]
        AL["Time alignment and age tagging"]
    end
    subgraph TRUST["Trust gate"]
        TG{"Sensing fresh and plausible?"}
    end
    subgraph PRED["Prediction layer"]
        PC["Communication-only predictor"]
        PS["Sensing-aided predictor"]
    end
    subgraph DEC["Decision layer"]
        SP["Security-aware beam policy"]
        FB["Conventional NR beam management"]
    end
    subgraph EVAL["Evaluation"]
        EV["Utility, cost, sensing and security metrics"]
    end
    CH --> CF --> AL
    SE --> SF --> AL
    AL --> TG
    TG -->|yes| PS
    TG -->|no| PC
    PC --> SP
    PS --> SP
    SP -->|"confident and within limits"| EV
    SP -->|"low confidence or deadline missed"| FB
    FB --> EV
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
| `BeamForecast` | Target time, predicted quality for every beam ID, uncertainty, model version, inference time |
| `BeamDecision` | Selected communication beam ID, optional sensing beam ID, Top-K shortlist, probing set, fallback level used, reason code, predicted secrecy margin |

### Timing budget

A forecast is only useful if it arrives before the beam has to be applied:

```math
\Delta \ge T_{\text{measure}} + T_{\text{transport}} + T_{\text{align}} + T_{\text{inference}} + T_{\text{policy}} + T_{\text{switch}}
```

Measure every term and report the 95th or 99th percentile as well as the mean. Count a forecast that misses its deadline as a fallback, and keep it in the results.

### Decision rule

The policy selects from the candidate beams $\mathcal{B}$, using expected rate at application time and the limits set for the experiment:

```math
b^\star = \arg\max_{b \in \mathcal{B}} \; \mathbb{E}\left[R_b(t+\Delta)\right]
\quad \text{subject to} \quad
\Pr\left[R^{\text{sec}}_b < R_{\min}\right] \le \epsilon,\quad
E_{\text{sense}} \le E_{\max},\quad
C_{\text{probe}} \le C_{\max}
```

Here $R^{\text{sec}}_b = \left[R_b - \max_e R_{e,b}\right]^+$ is the secrecy rate against non-colluding eavesdroppers $e$, $E_{\text{sense}}$ is the sensing error, and $C_{\text{probe}}$ is the probing cost. Colluding eavesdroppers need a joint rate in place of the maximum. The eavesdropper channel is normally unknown, so state whether it is assumed known, bounded, or statistical. If no beam meets the limits, the policy reports that the problem is infeasible and uses the documented fallback.

### Beam prediction and beam ID selection

This section shows how a beam ID gets from measurement to transmission. The codebook has $N$ beams, and each **beam ID** is the index of one fixed beam direction. The examples use $N = 64$.

```mermaid
flowchart LR
    A["Measure a subset of beams"] --> B["Predict quality of all beams at t + Δ"]
    T["Predict target angle at t + Δ"] --> B
    B --> C["Shortlist Top-K beam IDs"]
    C --> D["Apply security and cost limits"]
    D --> E["Probe shortlist if confidence is low"]
    E --> F["Select beam ID and apply"]
    F --> G["Compare with the true best beam"]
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

1. **Track:** estimate the target's angle and motion from several sensing updates. One Doppler measurement gives only radial speed, so the angular rate must come from tracking over time.
2. **Associate:** match the sensed target to the served user, using position and communication measurements. Without a confident match, sensing is not used for that user.
3. **Project:** predict the angle at application time, $\hat\theta(t+\Delta)$, with its uncertainty.
4. **Map:** find the beam ID that points best in that direction:

```math
b_{\text{geo}} = \arg\max_{b \in \{1,\dots,N\}} \left| \mathbf{a}^{H}\!\left(\hat\theta(t+\Delta)\right) \mathbf{w}_b \right|^2
```

Here $\mathbf{a}$ is the array response and $\mathbf{w}_b$ is the beam with ID $b$. This works for a clear line of sight. With blockage or strong reflections the best beam may point elsewhere, so the angle and $b_{\text{geo}}$ are inputs to the predictor and never the final choice.

| Target case | Beam IDs selected | Used in |
| --- | --- | --- |
| The served user is also the sensed target, such as a connected vehicle | One ID serves both functions | M3, first scope |
| The sensed target is a separate object | A pair: communication ID and sensing ID, which share power and time | M4 extension |

#### How the beam ID is chosen

1. **Shortlist** the Top-K beam IDs by predicted quality.
2. **Filter** out IDs that break the limits in the [decision rule](#decision-rule).
3. **Check confidence.** If it is high, go directly to step 4. If it is low, measure only the shortlisted beams. If it is very low, run a conventional sweep.
4. **Select** the allowed ID with the highest expected rate. Switch only if it beats the current beam by a set margin, which prevents rapid switching between similar beams.
5. **Apply** the ID through the normal NR beam-indication procedure, and record the reason.

**Worked example** (illustrative numbers, `Δ` = 80 ms, secrecy outage limit 5%). A vehicle is moving from beam 17 towards beam 19:

| Beam ID | RSRP now | Predicted RSRP at `t + Δ` | Expected rate | Secrecy outage | Outcome |
| ---: | ---: | ---: | ---: | ---: | --- |
| 17 | −78 dBm | −88 dBm | 410 Mbps | 2% | Best now, but fading |
| 18 | −82 dBm | −81 dBm | 620 Mbps | 3% | **Selected by P3** |
| 19 | −86 dBm | −79 dBm | 680 Mbps | 9% | Highest rate, but breaks the secrecy limit |
| 20 | −91 dBm | −84 dBm | 540 Mbps | 4% | Allowed backup |

P0 stays on beam 17, because it is the strongest when measured. P1 or P2 would choose beam 19 if their forecast matched this table. P3 chooses beam 18 and gives up 60 Mbps to meet the secrecy limit. The example shows three separate effects to measure: prediction gain, sensing gain, and security cost.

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

For a half-wavelength uniform linear array with $M$ elements, beam ID $b$ maps to one steering angle $\theta_b$ and one weight vector:

```math
[\mathbf{w}_b]_m = \frac{1}{\sqrt{M}}\, e^{\,j\pi m \sin\theta_b}, \qquad m = 0,\dots,M-1
```

A planar array uses the Kronecker product of a horizontal and a vertical vector. Three weight designs are studied in increasing order of hardware demand:

| Design | Weights | Hardware | Used in |
| --- | --- | --- | --- |
| **Codebook selection** | $\mathbf{w}_b$ chosen by beam ID | Analog beamforming | M1 to M3 |
| **Joint beam** | $\mathbf{w} \propto \sqrt{\alpha}\,\mathbf{w}_{\text{comm}} + \sqrt{1-\alpha}\,\mathbf{w}_{\text{sense}}$, where $\alpha$ sets the split between functions | Amplitude and phase control, or hybrid beamforming | M4 |
| **Secure beam** | $\mathbf{w}_b$ projected away from the estimated eavesdropper direction $\mathbf{a}_e$ | Hybrid or digital beamforming | M4 |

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

$\mathcal{U}_b$ is the set of users that can be co-scheduled on beam $b$, $\hat R_{u,b}$ is the predicted rate for the scheduled resources, and $\bar R_u$ is the user's average past rate. The security and sensing limits of the [decision rule](#decision-rule) still apply.

- **Resource split:** data, CSI-RS, and sensing compete for the same slots.
- **Link adaptation:** an overestimated rate raises the block error rate and HARQ retransmissions, so the MCS is selected with a margin based on forecast uncertainty.
- **Scope:** M1 to M3 use one user, where this reduces to highest predicted rate. A multi-user extension follows in M4.

#### NR constraints on the predictor

- **Measurement timing:** SSBs are commonly sent every 20 ms, so a 20 ms horizon may span one SSB period. CSI-RS can supply more frequent samples at extra overhead.
- **Limited reports:** conventional L1-RSRP reporting returns only a few beams per report, up to four in the basic configuration. A network-side model therefore may not see all 16 measured beams. The study compares a full-input case with a four-beam report.
- **Quantized input:** reported RSRP has steps of 1 dB for the strongest beam and 2 dB for the others. The same quantization is applied in training and testing.
- **Beam application delay:** the new TCI state takes effect only after the indication and device processing time, which is part of $T_{\text{switch}}$.

Check these values against [TS 38.214](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216) and related specifications for the release being simulated.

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
| 4 | [WiFo](https://github.com/PKU-PCNI/WiFo) ([weights](https://huggingface.co/liuboxun/WiFo), Apache-2.0) | Pretrained on wireless channels and predicts future CSI, from which beam quality can be computed | The code repository declares no licence. The weights are pickle files, so load them only in an isolated environment. |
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

$O$ is the share of resources used for beam measurement, feedback, and sensing, and $S$ is the achieved spectral efficiency.

## Implementation roadmap

The investigation is organized as six work packages. Each one addresses a research question, tests a stated hypothesis, and contributes a result that the next package builds on. All are planned work.

```mermaid
flowchart LR
    M0["M0 Evaluation method"] --> M1["M1 Beam prediction"]
    M1 --> M2["M2 Open models"]
    M1 --> M3["M3 Sensing-aided prediction"]
    M2 --> M3
    M3 --> M4["M4 Secure beam selection"]
    M4 --> M5["M5 Edge feasibility"]
```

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

The primary measure is normalized beam regret, the share of rate lost by choosing beam $\hat b$ over the best beam at application time:

```math
\rho(t+\Delta) = \frac{\max_{b} R_b(t+\Delta) - R_{\hat b}(t+\Delta)}{\max_{b} R_b(t+\Delta)}
```

| Factor | Proposed values |
| --- | --- |
| User speed | 30, 60, and 120 km/h |
| Prediction horizon `Δ` | 20, 40, 80, and 160 ms in simulation; set by the sampling rate for measured data |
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
- **Layer impact (RF, beamforming, and PHY):** array size, weights $\mathbf{w}_b$ for each beam ID, SSB and CSI-RS periods, numerology, and beam application delay are fixed and recorded.
- **Research contribution:** a reproducible evaluation method that accounts for the delay between measurement and beam application.
- **Operator benefit:** common KPIs for comparing beam-management methods.

#### M1. Beam prediction from communication history

- **Method:** predict the RSRP of all 64 beams at `t + Δ` from a measured subset and its history. Compare P0, last-best beam, a Kalman filter, and a GRU on DeepMIMO trajectories.
- **Beam selection:** rank the predicted values and select from the Top-K beam IDs.
- **Measures:** regret, Top-K accuracy, beam-failure rate, and probing overhead.
- **Layer impact (PHY, MAC beam control, and RRC):** the measured CSI-RS set, report period, and number of reported beams are varied. Exhaustive, hierarchical, and predicted searches are compared at equal measurement cost.
- **Research contribution:** prediction gain as a function of speed, horizon, and number of measured beams.
- **Operator benefit:** an estimate of how much beam-measurement overhead can be saved at the same reliability.

#### M2. Open pretrained models

- **Method:** compare Granite TTM and Chronos-2 with the GRU, zero-shot and after fine-tuning on 1%, 10%, and 100% of the training data. A randomly initialized copy isolates the effect of pretraining.
- **Beam selection:** use forecast uncertainty to choose between direct selection, Top-K probing, and a full sweep.
- **Measures:** regret, uncertainty calibration, inference time, and memory.
- **Layer impact (PHY and MAC beam control):** forecast uncertainty sets the probing size K, the MCS margin, and the switching margin.
- **Research contribution:** evidence on whether general time-series pretraining transfers to radio beam dynamics.
- **Operator benefit:** an estimate of the data needed to adapt a model to a new site.

#### M3. Sensing-aided prediction

- **Method:** track the target, associate it with the served user, and predict its angle at `t + Δ`. Combine this with communication history. Use Sionna RT for controlled sensing error and DeepSense 6G for measured data.
- **Beam selection:** sensing updates the ranking of beam IDs. The geometric choice $b_{\text{geo}}$ is a separate baseline.
- **Measures:** regret, association error, outage duration, and sensing resource use. Masked, delayed, and time-shuffled sensing isolate its contribution.
- **Layer impact (PHY, MAC scheduler, and RF):** the share of slots and power given to sensing is varied, and its cost is charged to the data rate.
- **Research contribution:** the operating region, in speed, horizon, and sensing error, where sensing adds information beyond communication history.
- **Operator benefit:** guidance on which sites and mobility conditions justify sensing resources.

#### M4. Secure beam selection

- **Method:** apply secrecy and sensing limits to the predicted beams in Sionna RT. Study a passive eavesdropper first, then sensing inference, spoofed sensing, and jamming.
- **Beam selection:** choose the highest-rate beam ID that meets the limits. Extend this to a communication and sensing beam pair for a separate target.
- **Measures:** secrecy rate and outage, adversary's target-position error, throughput, and sensing error.
- **Layer impact (Beamforming, PHY, and MAC scheduler):** codebook, joint, and secure weights are compared over $\alpha$, angular separation, and angle error. The proportional-fair scheduler is extended to several users with secrecy limits.
- **Research contribution:** the trade-off between communication rate, secrecy, and sensing accuracy under prediction error.
- **Operator benefit:** the throughput cost of each protection level, to support service planning.

#### M5. Edge feasibility

- **Method:** export the selected model and measure each term of the [timing budget](#timing-budget) on named hardware.
- **Beam selection:** compare the beam IDs chosen before and after export, and when decisions arrive late.
- **Measures:** median and 99th percentile latency, memory, energy per decision, and change in regret.
- **Layer impact (MAC scheduler, PHY, and RF):** inference is aligned with the scheduler deadline, and TCI indication and beam switching delay are included.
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

- **Vary:** mobility, prediction horizon, sensing and CSI quality and age, feedback or probing budget, and eavesdropper or attacker assumptions.
- **Split by trajectory or scenario:** random splits place neighbouring samples in both training and test data and inflate the results.
- **Ablate:** sensing inputs and security mechanisms separately.
- **Report uncertainty:** use several seeds and show results by speed and scenario as well as the average.
- **Fix the setup first:** select the channel model, dataset or testbed, and threat model before claiming a quantitative advantage.

| Group | Metrics |
| --- | --- |
| Communication | Throughput, spectral efficiency, beam regret, Top-1 and Top-K accuracy, outage or beam failure |
| Cost | Probing and feedback overhead, tail latency, memory, energy per decision |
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

The [initial design decisions](#initial-design-decisions) propose working answers to some of the scope questions. The technical questions are grouped by topic, with the work package where each is most relevant.

#### Scope and novelty

- What is the exact novelty relative to the direct prior-work match above?
- Which deployment is in scope (for example, vehicular, pedestrian mobility, or fixed wireless), and what prediction horizon and latency budget are realistic?
- Which sensing observations are available to the predictor, where are they processed, and what privacy/security assumptions govern them?
- Which adversary capabilities and security objective will be evaluated, and what baseline protection is assumed?
- Which public data, simulator, channel model, or testbed can reproduce both the conventional and ISAC-assisted cases?

#### Sensing waveform and resources (M3)

- **Reference signals:** can existing NR signals (SSB, CSI-RS, PRS, SRS) give enough range, angle, and velocity accuracy, or are dedicated sensing symbols needed?
- **Resolution:** 400 MHz of bandwidth gives about 0.4 m range resolution, and a 10 ms observation at 28 GHz gives about 0.5 m/s velocity resolution. Which of these actually limits beam prediction, or is angle accuracy the limit?
- **Sensing range:** at 120 kHz subcarrier spacing, the normal cyclic prefix covers a monostatic echo from only about 88 m. How should longer echoes be handled?
- **Update rate:** how old can a sensing update be, for a given angular speed, before it no longer improves the beam ranking?
- **Pilot and data use:** does sensing with data symbols improve accuracy enough to justify the extra processing and the effect of random modulation?

#### Sensing topology and hardware (M3, M5)

- **Monostatic sensing:** how much self-interference isolation is needed for the base station to receive weak echoes while transmitting?
- **Bistatic sensing:** how do clock, frequency, and phase offsets between nodes bias the target's range and velocity, and therefore the predicted beam ID?
- **Array calibration:** how do phase errors, mutual coupling, and beam squint affect both the sensed angle and the actual beam direction?
- **Hybrid arrays:** can one RF chain support communication and sensing together, or is time sharing required?

#### Target tracking and association (M3)

- **Multiple targets:** how reliably can a sensed object be matched to a user when several vehicles are close together?
- **Extended targets:** a nearby vehicle produces several reflection points. Which one represents the antenna position that the beam should follow?
- **Clutter and ghosts:** how do static clutter and multipath ghost targets change the beam ranking?
- **Blockage:** can sensing detect an approaching blocker early enough to select a reflected path, and how is that path's beam ID found?

#### Beam prediction (M1 to M3)

- **When prediction matters:** at 120 km/h a user moves about 5.3 m in 160 ms. Seen side-on, this is about 15° at 20 m but only 3° at 100 m, compared with a beamwidth of about 13° for an 8-element row. At which distances and array sizes does the best beam change within the horizon?
- **Information gain:** given the communication history, how much additional information about the best future beam does sensing provide?
- **Fusion point:** should sensing be combined as raw range-Doppler maps, as tracked target states, or as a prior over beam IDs?
- **Device side:** how do device rotation and receive-beam changes, which base-station sensing may not observe, limit the gain?
- **Generalization:** can a model move to a new site, array, codebook, or carrier frequency without full retraining?

#### Joint beamforming and waveform design (M4)

- **Performance bounds:** what is the achievable region between communication rate and the Cramér–Rao bound on target angle, and how close do codebook beams come to it?
- **Power split:** how should $\alpha$ adapt to target distance, given that echo power falls with the fourth power of range while the communication link falls more slowly?
- **Robust weights:** how should the weights account for the predicted angle's uncertainty? Would a wider beam outperform a narrow beam that may miss?
- **Interference:** how does a sensing beam affect users in the same cell and in neighbouring cells?

#### Scheduler and protocol (M3 to M5)

- **Sensing allocation:** should sensing slots be periodic, or triggered when forecast uncertainty increases?
- **Joint scheduling:** how should the scheduler balance user fairness, sensing update rate, and secrecy limits within one slot structure?
- **Link adaptation:** how should the MCS margin and HARQ strategy respond to forecast error?
- **Handover:** can the predicted target path support beam selection in the next cell, and what information must be exchanged between cells?
- **Signalling:** which measurements, reports, and indications can use existing NR procedures, and which would need specification changes?

#### Security and privacy (M4)

- **Target as eavesdropper:** if the sensed target is itself the eavesdropper, sensing it directs more signal power towards it. How should the beam limit its decoding ability while still tracking it?
- **Sensing-assisted secrecy:** how accurate must the sensed eavesdropper angle be before a null improves secrecy more than artificial noise?
- **Passive sensing by others:** what can an unauthorized receiver learn about targets from the transmitted signal and its echoes?
- **Beam leakage:** can an observer infer a user's position or path from the sequence of selected beam IDs?
- **Spoofed echoes:** which consistency checks between sensing and communication measurements can detect a false target, and at what false-alarm rate?

#### Evaluation (M0, M3)

- **Channel realism:** do the simulated communication and sensing channels share the same scatterers, so that their correlation is realistic?
- **Proxy data:** how well do results with separate radar or LiDAR sensors, as in DeepSense 6G, predict results with sensing from the communication waveform?
- **Fair comparison:** how should sensing power, time, and bandwidth be converted into an equivalent communication cost?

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

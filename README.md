# AI-Driven Predictive Beamforming for Secure ISAC

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. Vendor work below informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish its security.

**Status:** Architecture and study design. No implementation or results yet.

**Contents:** [Objective](#objective) · [Architecture](#architecture) · [Open-source models](#getting-started-with-open-source-models) · [Roadmap](#implementation-roadmap) · [Evaluation](#evaluation-plan) · [Research notes](#initial-research-notes)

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
| `BeamForecast` | Target time, predicted quality per beam, uncertainty, model version, inference time |
| `BeamDecision` | Selected beam, probing set, fallback level used, reason code, predicted secrecy margin |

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

P1 with security limits is a useful extra ablation, because it shows whether security gains depend on sensing. Report secrecy and leakage for all policies, including those that do not optimize for them.

### Initial design decisions

These are starting assumptions, open to change as evidence arrives.

| Decision | Proposed starting point | Reason |
| --- | --- | --- |
| Deployment | Vehicular, one base station, one served user | Strong mobility effect, and the closest match to prior work and public data |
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

## Implementation roadmap

The roadmap answers the [working question](#working-question) through six milestones. Each has one objective, a weight, measurable targets, and a method for explaining its result. All milestones are **not started**.

```mermaid
flowchart LR
    M0["M0 Foundations: 15%"] --> M1["M1 Baselines: 20%"]
    M1 --> M2["M2 Open models: 10%"]
    M1 --> M3["M3 Sensing: 25%"]
    M2 --> M3
    M3 --> M4["M4 Security: 20%"]
    M4 --> M5["M5 Edge feasibility: 10%"]
```

### Objectives and weights

The weight is the share of the working question that a milestone answers. It does not represent effort or time.

| Milestone | Objective | Weight | Why it has this weight |
| --- | --- | ---: | --- |
| **M0. Foundations** | Prove that the data, timing, and metrics are correct | 15% | Answers no research question alone, but an error here invalidates every later result |
| **M1. Baselines** | Measure how much communication history improves on conventional NR beam management | 20% | Sets the reference for every claimed gain |
| **M2. Open models** | Determine whether a pretrained open model beats a small trained model at equal latency | 10% | Affects model choice; the study can continue without a pretrained model |
| **M3. Sensing** | Determine whether sensing improves future-beam selection, and under which conditions | 25% | Tests the central hypothesis |
| **M4. Security** | Measure what confidentiality and sensing privacy cost in throughput and sensing quality | 20% | Separates this study from ordinary beam prediction |
| **M5. Edge feasibility** | Show whether the chosen design meets its deadline on real hardware | 10% | Confirms practicality after the research questions are answered |
| **Total** | | **100%** | |

**Scoring:** a milestone earns its full weight when all its evidence is reported, half when the main comparison is complete but an ablation or confidence interval is missing, and zero otherwise. A well-supported negative result earns full weight, because the score measures how much has been answered and not whether AI or sensing won.

### Milestone details

The numeric targets are **proposed starting values**, not results or standard requirements. Review them in M0, then freeze them before comparing models. Gains in regret are relative reductions in mean beam regret, and a gain counts only if its 95% confidence interval excludes zero.

#### M0. Foundations (15%)

- **Objective:** prove that the data, timing, and metrics are correct.
- **Work:** build the scenario configuration, the `Observation`, `BeamForecast`, and `BeamDecision` records, the metric code, and a small channel with hand-calculated answers.
- **Targets:** regret and secrecy rate match the hand calculation; repeated runs with one seed match; no input is newer than its observation time.
- **Explains:** whether a later difference comes from the method or from a measurement error.
- **Deliverable:** tested evaluation pipeline and frozen targets.
- **If missed:** stop and fix. No later milestone can be trusted.

#### M1. Baselines (20%)

- **Objective:** measure how much communication history alone improves beam selection.
- **Work:** compare P0 with last-best beam, a Kalman filter, and a tuned GRU or LSTM (P1) on DeepMIMO trajectories.
- **Conditions:** 30, 60, and 120 km/h; horizons of 20, 40, 80, and 160 ms; at least five seeds; unseen trajectories.
- **Targets:** P1 reduces regret by at least 10% against P0 at equal probing overhead, in at least one speed and horizon setting.
- **Explains:** where prediction matters, using a speed-by-horizon map of the gain.
- **Deliverable:** reproducible P0 versus P1 benchmark.
- **If missed:** report where conventional beam management is sufficient, and carry the strongest baseline forward.

#### M2. Open models (10%)

- **Objective:** determine whether pretraining is worth its cost.
- **Work:** run Granite TTM and Chronos-2 zero-shot and fine-tuned, with the same inputs and horizons as the GRU.
- **Targets:** at least 5% lower regret than the GRU, with 99th percentile inference time within the same budget (proposed: 10 ms).
- **Explains:** whether a gain comes from pretraining, by comparing 1%, 10%, and 100% of the training data and a randomly initialized copy of the model.
- **Deliverable:** model comparison covering regret, latency, memory, and training data needed.
- **If missed:** keep the GRU for M3.

#### M3. Sensing (25%)

- **Objective:** determine whether sensing improves future-beam selection, and when.
- **Work:** add range, angle, and velocity, the trust gate, and the fallback (P2). Test in Sionna RT for control and on DeepSense 6G for realism, using horizons that its sampling rate supports.
- **Targets:** P2 reduces regret by at least 10% against P1 at equal total resource cost. With sensing lost, regret stays within 2% of P1.
- **Explains:** which input causes the gain, by removing one sensing feature at a time and by masking, delaying, and shuffling sensing. The gain should disappear when sensing is shuffled.
- **Deliverable:** map of when sensing helps by speed, horizon, sensing error, and sensing age.
- **If missed:** report that sensing did not help under these conditions, and run M4 with P1 plus security limits.

#### M4. Security (20%)

- **Objective:** measure what protection costs in throughput and sensing quality.
- **Work:** add the security-aware policy (P3) and test it in Sionna RT against a passive eavesdropper, an adversary inferring target position, spoofed sensing, and jamming.
- **Targets:** secrecy outage of at most 5%, with at most 10% throughput loss and 10% higher sensing error than P2. The trust gate detects at least 90% of spoofed inputs while rejecting at most 5% of valid ones.
- **Explains:** which limit drives each decision, using the recorded reason codes and by switching off one security control at a time.
- **Deliverable:** trade-off curves for secrecy, sensing leakage, throughput, and sensing error across P0 to P3.
- **If missed:** report the achievable trade-off and the conditions in which no beam meets the limits.

#### M5. Edge feasibility (10%)

- **Objective:** show whether the chosen design meets its deadline.
- **Work:** export the selected model and measure the full path from observation to beam switch on named hardware. Mark any radio step that is emulated.
- **Targets:** 99th percentile end-to-end time is shorter than the prediction horizon; regret changes by at most 1% after export; energy per decision is reported.
- **Explains:** which stage uses the time, by breaking latency down by each term in the [timing budget](#timing-budget).
- **Deliverable:** deployment report with latency, memory, and energy.
- **If missed:** use a smaller model or a longer horizon, then repeat the affected comparison.

### What the project can claim at each stage

| After | Cumulative weight | Supported claim |
| --- | ---: | --- |
| **M1** | 35% | How conventional and learned beam selection compare |
| **M2** | 45% | Which open model, if any, justifies its cost |
| **M3** | 70% | Whether sensing improves beam prediction, and when |
| **M4** | 90% | What confidentiality and sensing privacy cost |
| **M5** | 100% | Whether the complete design is practical at the RAN edge |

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

The [initial design decisions](#initial-design-decisions) propose working answers to some of these. They still need to be confirmed.

- What is the exact novelty relative to the direct prior-work match above?
- Which deployment is in scope (for example, vehicular, pedestrian mobility, or fixed wireless), and what prediction horizon and latency budget are realistic?
- Which sensing observations are available to the predictor, where are they processed, and what privacy/security assumptions govern them?
- Which adversary capabilities and security objective will be evaluated, and what baseline protection is assumed?
- Which public data, simulator, channel model, or testbed can reproduce both the conventional and ISAC-assisted cases?

### Disclaimer
*Initial source scan: 2027-01-01. This is a starting bibliography, not an endorsement of results; verify bibliographic details, versions, and claims in the primary sources.*

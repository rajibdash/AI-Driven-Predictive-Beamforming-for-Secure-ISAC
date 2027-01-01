## AI-Driven-Predictive-Beamforming-for-Secure-ISAC

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. Vendor work below informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish it's security.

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

### Suggested study design

Compare at least three policies under the same channel, mobility, antenna, and resource assumptions:

1. Conventional beam management without learned prediction.
2. AI prediction using communication-side history/measurements only.
3. AI prediction with ISAC-derived sensing inputs, plus an explicitly defined security-aware beamforming or mitigation policy.

For each, vary mobility, prediction horizon, sensing/CSI quality and age, feedback or probing budget, and eavesdropper/attacker assumptions. Use train/test splits that separate trajectories or scenarios to reduce leakage between training and evaluation. Include ablations for sensing inputs and security mechanisms, and report uncertainty across runs. Select a channel model, dataset or testbed, and threat model before claiming a quantitative advantage.

### <mark>Refer Priority literature and standards to verify</mark>

- **Potential direct prior work:** *AI-Driven Predictive Beamforming for Secure ISAC in 6G Vehicular Networks* appears in IEEE Xplore and UCL Discovery. It's title closely matches this repository's topic but the deployment is for vehicular network.
  - [IEEE Xplore record](https://ieeexplore.ieee.org/abstract/document/11717704)
  - [UCL Discovery record](https://discovery.ucl.ac.uk/id/eprint/10232064/)
- **RAN / ISAC scope:** 3GPP [TR 22.837, Study on Integrated Sensing and Communication](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=4044).
- **Conventional NR beam-management baseline:** 3GPP [TS 38.214, NR; Physical layer procedures for data](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216).
- **Learned beam prediction example:** *Machine Learning Based Time Domain Millimeter-Wave Beam Prediction for 5G-Advanced and Beyond: Design, Analysis, and Over-The-Air Experiments* ([IEEE Xplore](https://ieeexplore.ieee.org/document/10123939)).
- **Physical-layer security framing:** *Physical Layer Security for Integrated Sensing and Communication: A Survey* ([IEEE Xplore](https://ieeexplore.ieee.org/document/11124234/metrics)).
- **Security and privacy threat survey:** *Secure and privacy-preserving issues in integrated sensing and communication-enabled wireless networks: a survey* ([Springer](https://link.springer.com/article/10.1186/s13634-025-01277-w)).
- **Specific eavesdropper model to examine:** *Joint Beamforming Design for Integrated Sensing and Communication Systems with Hybrid-Colluding Eavesdroppers* ([arXiv:2502.04912](https://arxiv.org/abs/2502.04912)).

### Open questions for the next research pass

- What is the exact novelty relative to the direct prior-work match above?
- Which deployment is in scope (for example, vehicular, pedestrian mobility, or fixed wireless), and what prediction horizon and latency budget are realistic?
- Which sensing observations are available to the predictor, where are they processed, and what privacy/security assumptions govern them?
- Which adversary capabilities and security objective will be evaluated, and what baseline protection is assumed?
- Which public data, simulator, channel model, or testbed can reproduce both the conventional and ISAC-assisted cases?

### Disclaimer
*Initial source scan: 2027-01-01. This is a starting bibliography, not an endorsement of results; verify bibliographic details, versions, and claims in the primary sources.*

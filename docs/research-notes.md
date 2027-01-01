# Initial research notes

[Back to the main README](../README.md)

**Contents**

- [Working question](#working-question)
- [Baseline comparison](#baseline-comparison)
- [Initial findings and hypotheses to test](#initial-findings-and-hypotheses-to-test)
- [Industry perspectives: what vendors are building and testing](#industry-perspectives-what-vendors-are-building-and-testing)
- [AI-specific design implications](#ai-specific-design-implications)
- [Refer Priority literature and standards to verify](#refer-priority-literature-and-standards-to-verify)
- [Open questions for the next research pass](#open-questions-for-the-next-research-pass)

**Status:** Scoping notes for a literature review and case study, not a systematic review. Sources and claims should be checked against the full papers and current 3GPP releases before drawing conclusions.

## Working question

Can sensing observations available in an integrated sensing and communication (ISAC) radio access network (RAN) improve future-beam selection over conventional NR beam management, while preserving communication confidentiality and limiting sensing-information leakage?

## Baseline comparison

- **Without ISAC:** Establish a conventional NR beam-management baseline using reference-signal measurements, beam selection/refinement, and the associated reporting and recovery procedures. 3GPP TS 38.214 is a starting point for the physical-layer procedures. Record measurement and signaling costs rather than treating beam selection as cost-free.
- **With ISAC:** Add sensing-derived observations (for example, target or environment state estimates) as inputs to beam prediction. Treat sensing availability, accuracy, latency, and resource use as explicit costs and constraints.
- **Important distinction:** 3GPP TR 22.837 is a study on ISAC use cases and requirements; it should not be read as proof that a particular AI predictor or security mechanism is standardized. Verify the current version and status of each specification used.

## Initial findings and hypotheses to test

1. Predictive beamforming is motivated by mobility and beam-measurement/feedback delay: a useful predictor must select a beam that will be good when it is applied, not merely classify the current best beam.
2. ISAC may provide extra context for prediction, but any gain must be compared against the non-ISAC baseline at matched overhead, latency, power, and sensing-resource budgets.
3. Accuracy alone is insufficient. Report user throughput or spectral efficiency, beam-selection regret, outage/beam-failure rate, probing and feedback overhead, prediction latency, and energy cost.
4. Security has at least two distinct objectives: protect communication data from eavesdropping, and limit unauthorized inference of sensed targets or environments. A threat model should separately consider passive eavesdropping, malicious or colluding sensing/communication receivers, and integrity/availability risks such as spoofed observations or jamming.
5. A security claim should be measured alongside sensing and communication utility (for example, secrecy rate or leakage, sensing error/SCNR, and availability); a beam that merely points away from one eavesdropper may compromise the other service.

These are research hypotheses and framing questions, not established results for this repository's proposed system.

## Industry perspectives: what vendors are building and testing

Public vendor work points to distinct, concrete parts of this problem; it does not establish that this repository's proposed combination is already proven:

- **Qualcomm — beam prediction in an OTA network:** Qualcomm reported a 28 GHz over-the-air test network with ML beam prediction at both base station and device, targeting lower signaling overhead, higher usable capacity, and longer device battery life. It also described sequential training for multi-vendor channel-state feedback to avoid sharing proprietary neural-network knowledge. This supports including a communication-measurement-only predictor and measuring signaling cost; it is not evidence that ISAC inputs improve prediction or security. [Qualcomm, MWC 2023 demos](https://www.qualcomm.com/news/onq/2023/02/mobile-world-congress-2023-qualcomm-demos-5g-advanced-to-6g)
- **NVIDIA — sensing algorithm and reported detection metrics:** NVIDIA's Aerial Sense material describes NeuralMTI for clutter suppression and denoising in cellular ISAC. NVIDIA reports simulation results of 41.2% higher detection accuracy, 60.7% fewer false detections, and 85x lower clutter power versus traditional ISAC approaches. These are vendor-reported simulation results, not independently reproduced results or beam-prediction/security gains; use them to motivate sensing-quality metrics and reproduce comparable baselines before making claims. [NVIDIA Technical Blog](https://developer.nvidia.com/blog/nvidia-aerial-sense-unlocking-high-fidelity-sensing-in-cellular-networks)
- **Ericsson — RAN-side AI functions:** Ericsson lists AI-managed beamforming, outdoor positioning, and instant coverage prediction. In a separate AI-in-RAN overview, it reports results from 15+ deployments and trials, including up to 20% higher downlink throughput and up to 10% better spectral efficiency. These are portfolio-level vendor claims, not isolated beamforming measurements or evidence for ISAC/security gains. [AI-ready radios and software](https://www.ericsson.com/en/press-releases/2026/2/ericsson-launches-ai-ready-radios-antennas-and-ai-ran-software-to-power-future-networks); [AI in RAN results](https://www.ericsson.com/en/news/2026/6/the-ran-gets-smarter-ericsson-puts-ai-where-it-matters)
- **Keysight — controlled ISAC validation:** Keysight describes a 3GPP-aligned lab workflow combining sensing/channel models and real-time RF channel/target emulation. Its scenarios account for target echoes and environmental backscatter, including delay, Doppler, multipath, path loss, blockage, and interference; it covers monostatic, bistatic, and multistatic setups. This suggests testing predictors under controlled propagation and target changes, not only clean static channels. [Keysight ISAC validation use case](https://www.keysight.com/in/en/use-cases/validate-isac-target-detection-classification-and-tracking.html)

Together, these perspectives motivate separate communication-only and sensing-aided predictors, explicit sensing and signaling budgets, and reproducible dynamic-channel validation. None by itself demonstrates secrecy, privacy, resistance to spoofed sensing inputs, or an end-to-end benefit from combining predictive beamforming with secure ISAC; those remain questions for this study.

## AI-specific design implications

The vendor examples suggest concrete design choices for an AI study, not a single prescribed model:

- **Specify prediction inputs and target time.** Qualcomm describes time- and spatial-domain beam prediction using channel measurements and potentially location, velocity, domain knowledge, and environmental or application context. Define the feature window, beam/RSRP/SINR target, and prediction horizon at which the beam will actually be applied. Ablate each feature group so gains from sensing can be separated from gains due to mobility/context information. [Qualcomm, *Towards an AI-native communications system design*](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/Towards-an-AI-native-communications-system-design.pdf)
- **Treat temporal alignment and preprocessing as part of the model.** NVIDIA's NeuralMTI is a sensing-side example, not a beam predictor: it applies rank-1 SVD clutter suppression, then a 1.35-million-parameter U-Net with shifted-window attention to range-Doppler maps, aligning history by Doppler shear before denoising. This illustrates a hybrid signal-processing/learned pipeline; its architecture or detection results cannot be assumed to transfer to CSI or beam selection. [NVIDIA NeuralMTI technical documentation](https://nvidia.github.io/aerial-isac-sdk/v1.1.0/src/aerial_isac/pipeline/neural_mti/README.html)
- **Measure simulation-to-deployment generalization.** NVIDIA documents an early NeuralMTI model trained on synthetic scenes and target trajectories, with other scenes, trajectories, and measured captures not yet tested in that version. For this case study, separate train/test data by trajectory, speed, scene, and channel realization; then test on measured or independently generated channels where available. Report performance by domain, not only a pooled average. [NVIDIA Aerial ISAC SDK source](https://github.com/NVIDIA/aerial-isac-sdk/blob/main/src/aerial_isac/pipeline/neural_mti/README.md)
- **Budget inference where the beam decision happens.** Nokia describes centralized model training with inference increasingly distributed to RAN-edge nodes, and AI models operating at radio timescales. Compare edge-feasible inference against any centralized option using end-to-end observation-to-action latency, model size, memory, and energy—not offline accuracy alone. [Nokia AI-RAN](https://www.nokia.com/radio-access/ai-ran/)
- **Test distribution shift and stale inputs explicitly.** A published AI/ML beam-management evaluation reports lower prediction accuracy when test mobility differs from training conditions, as beam measurements become outdated faster at higher speed. Split test results by speed and measurement age, and report Top-1/Top-K prediction together with future-beam regret, outage, and throughput; classification accuracy alone does not establish useful beam selection. [AI/ML beam-management evaluation](https://arxiv.org/abs/2404.15326)

## <mark>Refer Priority literature and standards to verify</mark>

- **Potential direct prior work:** *AI-Driven Predictive Beamforming for Secure ISAC in 6G Vehicular Networks* appears in IEEE Xplore and UCL Discovery. Its title closely matches this repository's topic but the deployment is for vehicular network.
  - [IEEE Xplore record](https://ieeexplore.ieee.org/abstract/document/11717704)
  - [UCL Discovery record](https://discovery.ucl.ac.uk/id/eprint/10232064/)
- **RAN / ISAC scope:** 3GPP [TR 22.837, Study on Integrated Sensing and Communication](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=4044).
- **Conventional NR beam-management baseline:** 3GPP [TS 38.214, NR; Physical layer procedures for data](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216).
- **Learned beam prediction example:** *Machine Learning Based Time Domain Millimeter-Wave Beam Prediction for 5G-Advanced and Beyond: Design, Analysis, and Over-The-Air Experiments* ([IEEE Xplore](https://ieeexplore.ieee.org/document/10123939)).
- **Physical-layer security framing:** *Physical Layer Security for Integrated Sensing and Communication: A Survey* ([IEEE Xplore](https://ieeexplore.ieee.org/document/11124234/metrics)).
- **Security and privacy threat survey:** *Secure and privacy-preserving issues in integrated sensing and communication-enabled wireless networks: a survey* ([Springer](https://link.springer.com/article/10.1186/s13634-025-01277-w)).
- **Specific eavesdropper model to examine:** *Joint Beamforming Design for Integrated Sensing and Communication Systems with Hybrid-Colluding Eavesdroppers* ([arXiv:2502.04912](https://arxiv.org/abs/2502.04912)).

## Open questions for the next research pass

Each question names the quantity to be determined and how it affects the beam ID, secrecy, or a [system budget](system-budgets.md#system-budgets). A linked source addresses a related problem. **Own** marks a question arising from this study's design, for which no source has been identified yet.

### Scope and novelty

- What is the exact novelty relative to the direct prior-work match above, and to [secure predictive beamforming with radar tracking of eavesdroppers](https://doi.org/10.1109/TWC.2025.3567799)? A candidate is codebook-constrained beam ID selection with measured NR overhead, latency, and energy.
- Which adversary capabilities and security objective will be evaluated, and what baseline protection is assumed?
- Which public data, simulator, channel model, or testbed can reproduce both the conventional and ISAC-assisted cases?

### AI model and learning (M1 to M3)

- **Output space:** should the model output per-beam RSRP over the codebook, or the beamforming matrix directly as in [predictive ISAC beamforming](https://arxiv.org/abs/2202.03811)? Direct output removes codebook loss but needs hybrid or digital hardware and has no NR beam ID.
- **Loss function:** does training on RSRP error, beam ranking, or regret $`\rho`$ give the lowest secrecy outage when the [decision rule](architecture.md#decision-rule) is applied afterwards? *(Own)*
- **Information gain:** how large is $`I(b^\star_{t+\Delta};\, \mathbf{s}_t \mid \mathbf{h}_{\le t})`$, the information that sensing state $`\mathbf{s}_t`$ adds to communication history $`\mathbf{h}_{\le t}`$, as a function of speed, `Δ`, and LOS state? *(Own)*
- **Fusion point:** does fusion of range-angle and range-Doppler maps, as in [radar-aided beam prediction](https://arxiv.org/abs/2111.09676), outperform fusion of tracked states $`(R, \theta, v_r)`$ enough to justify its compute energy?
- **Calibration:** is the predicted probability of the Top-K set containing $`b^\star`$ accurate enough to choose K for a target miss rate, including at unseen speeds? *(Own)*
- **Input limits:** how much regret is added when the input changes from 16 unquantized beams to a four-beam report with 2 dB differential steps? *(Own)*
- **Generalization:** how does accuracy change with speed, array size, and codebook? Generalization of spatial and temporal prediction is examined in [5G-Advanced beam management](https://arxiv.org/abs/2404.15326).

### Sensing accuracy to beam error (M3)

- **Error propagation:** how do delay, Doppler, and angle errors propagate through the tracker to beam gain loss? [Closed-form results](https://arxiv.org/abs/2611.40561) exist for a Kalman-based chain. Does a learned predictor attenuate or amplify the same errors?
- **Array size:** a 3° error costs 0.6 dB with 8 elements and 14.6 dB with 32. At which array size does sensing accuracy, and not codebook spacing, limit performance? *(Own)*
- **Sensing duty cycle:** what is the smallest $`T_s`$ and longest update period that keep $`\sigma_\theta`$ below a quarter of the beamwidth, and can SSB or CSI-RS echoes meet it without dedicated symbols? *(Own)*
- **Self-interference:** what transmit-to-receive isolation is needed so that the residual stays below the echo level, about −76 dBm at 100 m in the link budget? *(Own)*
- **Target association:** how does wrong target-to-user matching affect regret when vehicles are closer than the angular resolution? [Target-conditioned fusion](https://arxiv.org/abs/2611.37802) addresses crowded road scenes.
- **Blockage:** how early must a blocker be detected to measure and select a reflected-path beam, given the sum of inference, signalling, and switching delays? *(Own)*

### Secure beam selection (M4)

- **Eavesdropper as target:** when the sensed target is the [communication eavesdropper](https://arxiv.org/abs/2507.23234), which split $`\alpha`$ meets both the angle-accuracy limit and $`\mathrm{SINR}_e`$ limit?
- **Unknown eavesdropper:** can secrecy outage be controlled without eavesdropper channel labels? One approach uses [radar echo feedback to guide jamming](https://arxiv.org/abs/2603.05062). Can similar feedback filter beam IDs?
- **Null accuracy:** at which angular separation and $`\sigma_{\theta_e}`$ does a projected null lose its advantage over sensing waveforms used as [artificial noise](https://arxiv.org/abs/2502.04912)?
- **Sensing eavesdropper:** how much target information does an unauthorized receiver obtain? Use [mutual information](https://arxiv.org/abs/2312.00981) or [detection divergence](https://arxiv.org/abs/2512.19974) as the leakage measure, and test how it varies with the chosen beam ID.
- **Beam ID leakage:** how accurately can an observer reconstruct a user's path from the sequence of indicated beam IDs, and does the switching margin reduce this? *(Own)*
- **Model attacks:** what perturbation of RSRP or sensing input, in dB or degrees, moves the decision to a beam with higher $`\mathrm{SINR}_e`$? [Adversarial training](https://arxiv.org/abs/2305.09679) has been studied for beam prediction, but not identified here for secrecy-constrained selection.
- **Power control:** once the user reaches peak MCS, how much should transmit power be reduced to improve secrecy, and what does this do to echo SINR? *(Own)*

### Scheduler, latency, and energy (M3 to M5)

- **Sensing allocation:** should sensing symbols be triggered when forecast entropy exceeds a threshold, in place of a fixed period? *(Own)*
- **Link adaptation:** which MCS back-off, as a function of forecast variance, holds the first-transmission block error rate at 10%? *(Own)*
- **Scheduler coupling:** how much proportional-fair throughput is lost when secrecy limits remove beams that serve several users? *(Own)*
- **Energy break-even:** at which model size and batch size does the added delivered bits per joule exceed inference and sensing energy? *(Own)*
- **Model updates:** which statistic of the regret or calibration error should trigger retraining, and how can updates avoid storing target trajectories? *(Own)*

### Evaluation validity (M0, M3)

- **Channel consistency:** do the communication and sensing channels in simulation share the same scatterers and motion? Independent generation would misstate the information gain. *(Own)*
- **Proxy sensing:** how well do gains from separate LiDAR, as in [measured future-beam prediction](https://arxiv.org/abs/2203.05548), transfer to sensing with the communication waveform?

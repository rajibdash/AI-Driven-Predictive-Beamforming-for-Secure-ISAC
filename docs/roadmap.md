# Implementation roadmap

[Back to the main README](../README.md)

**Contents**

- [Release strategy](#release-strategy)
- [Milestones and objectives](#milestones-and-objectives)
- [Work breakdown](#work-breakdown)
- [Work packages](#work-packages)
- [Expected outcomes](#expected-outcomes)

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

## Release strategy

The first release is a **thin but complete version** of the whole idea: from measured beams to a secure beam decision, for one user in simulation. Later releases add depth to sensing, models, and security. The [limitations](limitations.md) state what the first release cannot show. This shows early whether the approach works before effort goes into ray tracing and hardware.

![Scope of the first release: items included, items planned for later releases, and items not planned](images/release-scope.svg)

| Area | In scope for v1.0 | Out of scope for v1.0 | Planned |
| --- | --- | --- | --- |
| **Network** | One base station, one user | Several users and cells | v2.0 |
| **Radio** | 28 GHz, 120 kHz, DDDSU, 16 × 4 array, 64 beam IDs | Other numerologies and bands | Not planned |
| **Hardware** | Analog beamforming, one beam at a time. Separate 16-channel receiver for echoes, modelled by its errors | 32 baseband ports | v2.0 |
| **Prediction** | Last-best beam, Kalman filter, Bayesian tracker, GRU, and a second network for comparison | Granite TTM, Chronos-2 | v1.1 |
| **Sensing** | Angle and range of the user and of one blocker, with controlled error, age, and loss | Ray-traced echoes, SRS sensing, measured data | v2.0 |
| **Users** | Vehicles on a road | Drones (UC9) | v2.0 |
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

## Milestones and objectives

![Release plan on a cumulative story point axis: first release 178 points, later releases 152 points](images/release-roadmap.svg)

| Milestone | Objective | What is delivered | Complete when | Decision that follows |
| --- | --- | --- | --- | --- |
| **v0.1 Trusted evaluation** (M0) | Calculate the true best beam at `t + Δ` and score any policy | Codebook, channel, slot timing, metrics, tests | Budget functions match the [system budgets](system-budgets.md#system-budgets) within 0.1 dB, the simulated channel matches them within 0.5 dB, the [P0 reference values](specs/measurement.md#reference-values-for-p0) are reproduced within 0.5 points, and CC14 passes | Is the simulator correct enough to compare policies? |
| **v0.2 Prediction from history** (M1) | Find out how much RSRP history alone improves the beam choice | P0, P1, baselines, GRU, a second network, selection logic, and the [messages of all layers](../src/secure_isac/signalling/README.md) | H1 is tested with five seeds and 95% intervals on unseen trajectories | Which predictor and measurement period go into v1.0? |
| **v1.0 Secure sensing-aided beam** (M3 and M4, first part) | Show the gain from sensing and the cost of secrecy in one scenario | P2, P3, trust gate, eavesdropper model, report | P0 to P3 are compared on UC1 to UC4, and all v1.0 corner cases pass | At which angle error and sensing period does sensing stop helping? |
| **v1.1 Open models** (M2) | Find out whether pretraining beats the GRU | Granite TTM and Chronos-2 adapters | H2 is tested at equal latency | Keep the GRU or change the model? |
| **v2.0 Full sensing and security** (M3 and M4, second part) | Replace the sensing model with echoes and add active attacks | Modes A and D, joint beams, UC5 to UC9 | H3 and H4 are tested over all planned conditions | Which sites justify sensing? |
| **v3.0 Edge feasibility** (M5) | Show whether decisions arrive in time | Exported model, latency and energy report | H5 is tested at the 99th percentile and under load | Is a field trial justified? |

v1.0 gives first results for H3 and H4 with modelled sensing. Final conclusions on both wait for v2.0.

## Work breakdown

Story points (SP) express relative effort on the scale 1, 2, 3, 5, 8, 13. An item of 3 SP is one well-understood component with tests. They are first estimates, to be revised after v0.1.

**This table is the only place where the status of work is kept.** It covers all work of the repository, from the design review to v3.0. The approval of single pages is part of DR4, and is recorded in the [review status](review-status.md).

| ID | Work item | SP | Release | Needs | Done when | Status |
| --- | --- | ---: | --- | --- | --- | --- |
| **DR1** | Decide F1 to F5 and F13, and change the specifications | – | Review | None | Decisions are logged, and all pages agree | Done |
| **DR2** | Check the [signalling record](signalling.md#signalling-record) in Release 17 | – | Review | None | S1 to S25 and I1 to I16 name a checked clause, or are marked as new | In progress |
| **DR3** | Decide the open [findings](review-status.md#findings-of-the-cross-check) F6 to F11 and F14 | – | Review | None | Each has a choice in [baseline B1](design-baseline.md#choices-made-for-the-freeze), and the owner has approved it | Done |
| **DR4** | Approve the [pages for v0.1](review-status.md#pages-needed-for-v01) | – | Review | DR1 | All eight pages are approved | Done |
| **DR5** | Compare with the direct prior work in the [research notes](research-notes.md#refer-priority-literature-and-standards-to-verify) | – | Review | None | Novelty is stated in one paragraph | Waiting for owner |
| **DR6** | Choose the external [datasets](datasets.md#open-points), and ask for their licences | – | Review | None | Licence answers are recorded | Waiting for owner |
| **DR7** | CI pipeline for documents | – | Review | None | Checks run on every change | Done |
| **DR8** | Freeze the design and the software architecture as [baseline B1](design-baseline.md) | – | Review | DR1 | The owner has approved B1, and CI protects its pages | Done |
| **M0.1** | Repository setup, configuration, automated tests | 3 | v0.1 | DR4 | Tests run on every change | Done |
| **M0.2** | `Observation`, `BeamForecast`, `BeamDecision`, and `Evaluation` records | 3 | v0.1 | M0.1 | Schema tests pass | Done |
| **M0.3** | Array and 64-beam codebook for 8 × 8 and 16 × 4 | 5 | v0.1 | M0.1 | Gain and beamwidth match theory | Done |
| **M0.4** | Link, SINR, secrecy, and energy functions | 5 | v0.1 | M0.3 | Values of the [system budgets](system-budgets.md#system-budgets) are reproduced | Done |
| **M0.5** | Trajectories and channel with LOS, NLOS, and blockage | 8 | v0.1 | M0.3 | Path loss follows TR 38.901 | Done |
| **M0.6** | Slot timing with DDDSU and uplink limits | 5 | v0.1 | M0.2 | Slot assignments match the [uplink table](signalling.md#uplink-timing-and-3gpp-limits) | Done |
| **M0.7** | Regret, outage, and throughput metrics with MCS selection and intervals | 5 | v0.1 | M0.4, M0.5 | Single-path test matches the analytical result | Done |
| **M0.8** | C++ build, C interface, and test that compares Python and C++ | 3 | v0.1 | M0.2, M0.6 | CI builds the library, and the deadline rule gives equal results | Done |
| **M1.1** | P0 with exhaustive and hierarchical search, and P0-SSB | 5 | v0.2 | M0.6, M0.7 | Measurements take 64 and 8 symbols, and regret matches the [P0 reference values](specs/measurement.md#reference-values-for-p0) | Done |
| **M1.2** | Dataset and split by trajectory, DeepMIMO adapter | 5 | v0.2 | M0.5 | No trajectory is shared between splits | Done |
| **M1.3** | Last-best beam and Kalman filter | 3 | v0.2 | M1.2 | Reference regret is reported | Done |
| **M1.4** | GRU forecast of mean and deviation for 64 beam IDs | 8 | v0.2 | M1.2 | Trains from a fixed seed, calibration is reported | In progress |
| **M1.5** | Selection: Top-1, Top-K probing, search, switching margin | 5 | v0.2 | M1.1, M1.4 | CC7, CC11, and CC12 pass | In review |
| **M1.6** | H1 experiment and graphs | 5 | v0.2 | M1.3, M1.5 | Regret and net throughput by measurement period, and P0 at its best period | Planned |
| **M1.7** | C++ forecast check, model check, and policies P0 to P2 | 5 | v0.2 | M0.8, M1.5 | [Equal results](software-architecture.md#c-beam-core) for 10,000 inputs | In review |
| **M1.8** | L1 and L2 messages for beams: L1-RSRP and L1-SINR report, DCI formats 1_1 and 0_1, TCI activation, and beam failure | 8 | v0.2 | M0.8 | Bits match TS 38.212 and TS 38.321, and Python and C++ agree for 10,000 inputs | In review |
| **M1.9** | L3 messages: device capability, beam measurement, TCI states, SRS, DRX, security activation, and re-establishment | 13 | v0.2 | M1.8 | RRC messages are written and read as defined in TS 38.331, and a device can be set up from them alone | In review |
| **M1.10** | Messages inside the base station: slot commands, beam ID and weights to the radio, echo data, and sensing results | 8 | v0.2 | M1.8 | Each message has a format, and formats of this study are marked | In review |
| **M1.11** | Messages between network units: context and QoS, ciphering state, limits, model version, neighbour beams, and counters | 8 | v0.2 | M1.9 | I1, I2, I15, and I16 pass as messages, and a missing ciphering state counts as off | In review |
| **M1.12** | Closed loop through messages | 8 | v0.2 | M1.5, M1.9, M1.10 | Results are equal with and without messages, and lost or damaged messages are handled | In review |
| **M1.13** | Second network for the forecast, after the [closest article](papers/README.md#the-network-as-a-second-opponent): convolution, attention, and LSTM | 8 | v0.2 | M1.4 | Five seeds are compared with the GRU on validation data, with the same input, loss, and training | In progress |
| **M3.1** | Sensed position of user and blocker, with error, age, and loss | 5 | v1.0 | M0.5 | Error statistics match the configuration | Planned |
| **M3.2** | Target matching and trust gate | 5 | v1.0 | M3.1 | CC3, CC4, and CC5 pass | Planned |
| **M3.3** | P2 and the geometric baseline | 5 | v1.0 | M1.5, M3.2 | P2 without sensing equals P1 | Planned |
| **M3.4** | Masked, delayed, and shuffled sensing tests | 3 | v1.0 | M3.3 | First H3 result | Planned |
| **M4.1** | Passive eavesdropper with uncertain position | 3 | v1.0 | M0.4 | SINR gap matches the [eavesdropper table](system-budgets.md#eavesdropper-sinr-and-the-allowed-beam-ids) | Planned |
| **M4.2** | Secrecy outage and allowed beam IDs | 5 | v1.0 | M4.1, M1.4 | Limits match the table with forecast error | Planned |
| **M4.3** | P3 with PDCP fallback | 5 | v1.0 | M4.2, M3.3 | CC1 and CC15 pass | Planned |
| **M4.4** | Secrecy and throughput experiment | 3 | v1.0 | M4.3 | First H4 result | Planned |
| **M4.12** | C++ secrecy table and policy P3 | 5 | v1.0 | M1.7, M4.3 | Equal results for 10,000 inputs | Planned |
| **R1.1** | Corner case and deadline tests | 5 | v1.0 | M4.3 | All v1.0 corner cases pass | Planned |
| **R1.2** | Graphs, report, model and data descriptions | 5 | v1.0 | M3.4, M4.4 | Each claim links to a result file | Planned |
| **R1.3** | Clean rebuild, licence check, tag | 3 | v1.0 | R1.1, R1.2, M4.12 | A second person reproduces the results | Planned |
| **M2.1** | Granite TTM adapter | 5 | v1.1 | M1.6 | Adapter returns a valid `BeamForecast` for 64 beam IDs | Planned |
| **M2.2** | Chronos-2 adapter | 5 | v1.1 | M1.6 | Adapter returns a valid `BeamForecast` for 64 beam IDs | Planned |
| **M2.3** | Fine-tuning with 1%, 10%, and 100% of the data; CC13 | 8 | v1.1 | M2.1, M2.2 | All three shares are compared with a randomly initialized copy, and CC13 passes | Planned |
| **M2.4** | H2 experiment at equal latency | 3 | v1.1 | M2.3 | H2 result at equal latency | Planned |
| **M3.5** | Mode A echoes in Sionna RT | 13 | v2.0 | R1.3 | Echo SINR is compared with the [sensing specification](specs/sensing.md) | Planned |
| **M3.6** | Mode D sensing with SRS | 8 | v2.0 | R1.3 | Angle error and uplink cost are reported next to mode A | Planned |
| **M3.7** | Check against measured data | 8 | v2.0 | M3.5 | Results on measured data are reported with the differences to the simulation | Planned |
| **M3.8** | H3 over speed, horizon, and angle error | 5 | v2.0 | M3.5, M3.6 | H3 result for all planned conditions, and CC8 passes | Planned |
| **M3.9** | [Drone scenario](use-cases.md#uc9-drone) (UC9): movement in three dimensions, and an air-to-ground channel | 8 | v2.0 | R1.3 | Path loss follows the chosen 3GPP model, and the road results do not change | Planned |
| **M3.10** | Sensing of elevation, and a tracker in three dimensions | 8 | v2.0 | M3.5, M3.9 | The tracker is compared with its [error bound](../src/secure_isac/radio/README.md#error-bound-of-a-target), extended by the height | Planned |
| **M3.11** | UC9 experiment, with networks trained on drone flights | 5 | v2.0 | M3.10 | P0 to P2 are compared by height and speed, also with the networks trained on roads only | Planned |
| **M4.5** | Joint and secure-null weights | 8 | v2.0 | R1.3 | Rate and secrecy are compared with codebook beams | Planned |
| **M4.6** | Separate target and beam pair (UC5) | 8 | v2.0 | M3.5, M4.5 | Question of UC5 is answered | Planned |
| **M4.7** | Spoofing, jamming, and false SRS (CC6) | 8 | v2.0 | M3.5, M3.6 | CC6 passes, and the detection rate is reported | Planned |
| **M4.8** | Multi-user scheduler with [RRM algorithms](scheduler.md#rrm-algorithms-in-the-scheduler) and secrecy limits (UC6) | 13 | v2.0 | R1.3 | One user gives the v1.0 result, CC10 passes, and the UC6 measures are reported | Planned |
| **M4.9** | Neighbouring-cell beams and device rotation (UC7, CC16) | 5 | v2.0 | R1.3 | UC7 is reported, and CC16 passes | Planned |
| **M4.10** | Sensing privacy (UC8) and full H4 experiment | 5 | v2.0 | M4.5 to M4.9 | UC8 is reported, and H4 result for all planned conditions | Planned |
| **M4.11** | Variant with [32 baseband ports](system-budgets.md#variant-with-32-baseband-ports): measurement, P0 reference, and null weights | 8 | v2.0 | R1.3 | P0 reference is calculated for 32 ports, and null weights are compared | Planned |
| **M5.1** | Model export and beam ID comparison | 5 | v3.0 | R1.3 | Changed beam IDs after export are counted | Planned |
| **M5.2** | Latency and energy measurement | 5 | v3.0 | M5.1 | Every term of the timing budget is measured, with the 99th percentile | Planned |
| **M5.3** | Scheduler timing and load test with many users | 8 | v3.0 | M4.8, M5.2 | T2 misses are reported against the number of users | Planned |
| **M5.4** | H5 result and field-trial recommendation | 3 | v3.0 | M5.3 | H5 result | Planned |

**Totals:** v0.1 has 37 SP, v0.2 has 89, and v1.0 has 52, or 178 SP for the first release. v1.1 has 21, v2.0 has 110, and v3.0 has 21, or 152 SP for later releases. Design review items have no story points. "Needs" and "Done when" of the later releases are proposals.

### How the status is kept

| Status | Meaning | Who sets it |
| --- | --- | --- |
| **Planned** | At least one item under "Needs" is not done | Starting value |
| **Ready** | It can start, see below | Owner |
| **In progress** | A branch with the ID of the item exists | Person or agent doing the work |
| **Waiting for owner** | A decision or approval is missing | Person or agent doing the work |
| **In review** | A pull request is open, or the result is with the owner | Person or agent doing the work |
| **Done** | All points below are met | Owner, by merging |

**An item is ready when** everything it needs is done, its specification pages are approved, and no open finding names it.

**An item is done when:**

1. Its "Done when" condition is met, and the evidence is named in the pull request.
2. All tests and CI checks pass, and no test was weakened.
3. Expected values come from the specification, and every new number is calculated, measured, or marked as assumed.
4. Affected pages, the [decision log](decisions/README.md), the [limitations](limitations.md), and the [traceability table](traceability.md) are updated.
5. Training runs are logged, including failed ones.
6. The owner has merged the change, and it contains the new status.

The status changes in the same pull request as the work, so the Git history of this table shows the progress. Dates and percentages are not added by hand.

**Planning rule:** the number of sprints is the remaining story points divided by the points completed per sprint. For example, a team that completes 20 SP per sprint needs 9 sprints for v1.0 and 17 for the full plan. The real rate is measured during v0.1.

**Critical path to v1.0:** M0.1 → M0.3 → M0.5 → M1.2 → M1.4 → M1.5 → M3.3 → M4.3 → M4.4 → R1.2 → R1.3. M3.1, M3.2, M4.1, and M4.2 can run in parallel with it.

| Risk | Effect | Response |
| --- | --- | --- |
| The net gain is small even with good prediction | H1b is not supported | Report the region where P0 is sufficient, and the uplink and device savings separately |
| Sensing gives no gain over history | H3 is not supported | Report the limit of angle error and age; v1.0 remains valid as a benchmark |
| The simulator favours one policy | Wrong conclusions | M0 is checked against analytical cases before any model is trained |
| Dataset licence does not allow use | M1.2 or M3.7 is delayed | v1.0 can run on trajectories generated by M0.5 |
| GRU is overconfident on new trajectories | Unsafe direct selection | Calibrate on validation data, then use Top-K probing |
| Effort is underestimated | v1.0 is late | Reduce the number of conditions first, and keep tests and corner cases |

## Work packages

### M0. Evaluation method

- **Method:** fix the [common constants](specs/README.md#common-constants), codebook, beam IDs, and time reference. Compute the best beam ID at `t + Δ` for every sample, and verify regret and secrecy rate against an analytical single-path channel.
- **Beam selection:** establishes the reference beam ID used to assess all policies.
- **Layer impact (RF, beamforming, and PHY):** array size, weights $`\mathbf{w}_b`$ for each beam ID, SSB and CSI-RS periods, numerology, and beam application delay are fixed and recorded.
- **Budget impact:** reproduce the link, pointing, resource, and energy values of the [system budgets](system-budgets.md#system-budgets) in the simulator.
- **Research contribution:** a reproducible evaluation method that accounts for the delay between measurement and beam application.
- **Operator benefit:** common KPIs for comparing beam-management methods.

### M1. Beam prediction from communication history

- **Method:** predict the RSRP of all 64 beams at `t + Δ` from a measured subset and its history. Compare P0, last-best beam, a Kalman filter, and a GRU on DeepMIMO trajectories.
- **Beam selection:** rank the predicted values and select from the Top-K beam IDs.
- **Measures:** regret, Top-K accuracy, beam-failure rate, and probing overhead.
- **Layer impact (PHY, MAC beam control, and RRC):** the measured CSI-RS set, report period, and number of reported beams are varied. Exhaustive, hierarchical, and predicted searches are compared at equal measurement cost.
- **Budget impact:** compare net throughput at every measurement period, since regret alone hides the overhead.
- **Research contribution:** the longest measurement period that prediction supports, by speed, distance, and beamwidth.
- **Operator benefit:** the uplink symbols and device measurements that can be saved at the same service.

### M2. Open pretrained models

- **Method:** compare Granite TTM and Chronos-2 with the GRU, zero-shot and after fine-tuning on 1%, 10%, and 100% of the training data. A randomly initialized copy isolates the effect of pretraining.
- **Beam selection:** use forecast uncertainty to choose between direct selection, Top-K probing, and a full sweep.
- **Measures:** regret, uncertainty calibration, inference time, and memory.
- **Layer impact (PHY and MAC beam control):** forecast uncertainty sets the probing size K, the MCS margin, and the switching margin.
- **Budget impact:** report inference energy per decision, with and without batching, next to the regret gain.
- **Research contribution:** evidence on whether general time-series pretraining transfers to radio beam dynamics.
- **Operator benefit:** an estimate of the data needed to adapt a model to a new site.

### M3. Sensing-aided prediction

- **Method:** track the target, associate it with the served user, and predict its angle at `t + Δ`. Combine this with communication history. Compare [sensing modes](sensing-and-antennas.md#isac-sensing-modes) A and D in Sionna RT. Use DeepSense 6G and measured SRS captures to check realism.
- **Beam selection:** sensing updates the ranking of beam IDs. The geometric choice $`b_{\text{geo}}`$ is a separate baseline.
- **Measures:** regret during blockage, association error, interruption time, and sensing resource use. Masked, delayed, and time-shuffled sensing isolate its contribution.
- **Layer impact (PHY, MAC scheduler, and RF):** the share of slots and power given to sensing is varied, and its cost is charged to the data rate.
- **Budget impact:** charge sensing its downlink symbols, 0.84% to 6.7%, and 2.5 mJ per update, and compare them with the lower regret during blockage.
- **Research contribution:** the operating region, in speed, horizon, and sensing error, where sensing adds information beyond communication history.
- **Operator benefit:** guidance on which sites and mobility conditions justify sensing resources.

### M4. Secure beam selection

- **Method:** apply secrecy and sensing limits to the predicted beams in Sionna RT. Study a passive eavesdropper first, then sensing inference, spoofed sensing, and jamming.
- **Beam selection:** choose the highest-rate beam ID that meets the limits. Extend this to a communication and sensing beam pair for a separate target.
- **Measures:** secrecy rate and outage, adversary's target-position error, throughput, and sensing error. The ciphered fallback is compared with pausing user data.
- **Layer impact (Beamforming, PHY, and MAC scheduler):** codebook, joint, and secure weights are compared over $`\alpha`$, angular separation, and angle error. The proportional-fair scheduler is extended to several users with secrecy limits.
- **Budget impact:** evaluate the user, target, and eavesdropper link budgets together as transmit power and $`\alpha`$ change.
- **Research contribution:** the trade-off between communication rate, secrecy, and sensing accuracy under prediction error.
- **Operator benefit:** the throughput cost of each protection level, to support service planning.

### M5. Edge feasibility

- **Method:** export the selected model and measure each term of the [timing budget](architecture.md#timing-budget) on named hardware.
- **Beam selection:** compare the beam IDs chosen before and after export, and when decisions arrive late.
- **Measures:** median and 99th percentile latency, memory, energy per decision, and change in regret.
- **Layer impact (MAC scheduler, PHY, and RF):** inference is aligned with the scheduler deadline, and TCI indication and beam switching delay are included.
- **Budget impact:** measure every term of $`E_{\text{dec}}`$ and report delivered bits per joule.
- **Research contribution:** the relation between model size, latency, and usable prediction horizon.
- **Operator benefit:** computing requirements for a field trial.

## Expected outcomes

- **M0 to M2:** a reproducible benchmark of conventional, learned, and pretrained beam prediction.
- **M3:** a quantified account of when sensing improves beam ID selection.
- **M4 and M5:** a characterization of the security trade-off and the practical operating limits.

Each hypothesis may be supported or rejected. Both outcomes are reported, since both inform the working question.

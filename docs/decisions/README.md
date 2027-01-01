# Design decisions

This log records decisions that Rajib Kumar Dash has confirmed. D22 to D32 were approved together with [baseline B1](../design-baseline.md). Proposals that are still open are listed in the [review status](../review-status.md).

| ID | Decision | Reason | Details | Date |
| --- | --- | --- | --- | --- |
| **D1** | If no beam is secure, use the P0 beam with PDCP ciphering, and count a secrecy outage | The two protections are independent, and a stop would be a certain outage | [Reasons](../beam-selection.md#why-transmission-continues-when-no-beam-id-is-secure) | 2027-01-01 |
| **D2** | The 5% secrecy limit applies where a secure beam exists. The remaining share is reported | No policy can meet the limit where no beam is secure | [Policy](../specs/policy.md#how-secrecy-is-reported) | 2027-01-01 |
| **D3** | Straight road, with the base station at 10 m height | Simplest case for the first release | [Scenario](../specs/scenario.md) | 2027-01-01 |
| **D4** | One fixed eavesdropper, 5 m behind the road | Simplest case that tests the policy | [Scenario](../specs/scenario.md#eavesdropper) | 2027-01-01 |
| **D5** | Test sensing (H3) in LOS with blockage, by regret during blockage | The echo is too weak in NLOS | [Evaluation](../evaluation.md#research-questions-and-hypotheses) | 2027-01-01 |
| **D6** | The eavesdropper has its own shadowing, and the policy adds a reflection allowance tuned on validation data | Without it, the real outage exceeds the limit | [Secrecy test](../specs/policy.md#secrecy-test) | 2027-01-01 |
| **D7** | No probing or search between measurements when H1 is decided | A search every 20 ms costs as much as P0 at its shortest period | [Settings](../specs/policy.md#main-and-extended-setting) | 2027-01-01 |
| **D8** | Analog beamforming in v1.0, and 32 baseband ports in v2.0 | Keeps the first release simple | [Comparison](../system-budgets.md#variant-with-32-baseband-ports) | 2027-01-01 |
| **D9** | The truck is ambiguous only if it fits the user's track, and a hidden user is predicted for up to 1.5 s | The first rules rejected sensing when it was needed | [Trust gate](../specs/sensing.md#tracking-and-trust-gate) | 2027-01-01 |
| **D10** | The model receives the sensing state at decision time. Without accepted sensing, P2 and P3 use the P1 model | Newer data, and equal results without sensing | [Predictor](../specs/predictor.md) | 2027-01-01 |
| **D11** | P1 uses the GRU only if it is clearly better than the Kalman filter on validation data | The simplest sufficient method is preferred | [ML11](../ml-requirements.md#requirements-for-a-valid-model) | 2027-01-01 |
| **D12** | Limits for uncertainty: standard deviation of the normalized error from 0.9 to 1.1, and a Top-1 probability within 0.05 on average | The secrecy test relies on the stated deviation | [ML12, ML13](../ml-requirements.md#requirements-for-a-valid-model) | 2027-01-01 |
| **D13** | 250 more validation trajectories for the primary and for the blockage condition | 20 are too few to choose between models | [Trajectories](../specs/scenario.md#trajectories) | 2027-01-01 |
| **D14** | AI agents may build, train, and test models under fixed rules, with at most 20 training configurations per work item. They do not choose beams in operation | Limits cost and overfitting to validation data | [Agent rules](../../AGENTS.md) | 2027-01-01 |
| **D15** | Separate sensing receiver with 16 channels at the base station. Transmission stays analog | Receives while the base station sends, and measures the angle in one update | [Receiver](../specs/sensing.md#receiver) | 2027-01-01 |
| **D16** | A new beam is in use 4.0 ms after the measurement for P1 to P3, and 2.75 ms for P0. T2 is 1.0 ms before use | The earlier limits marked every new forecast as late | [Timing](../specs/measurement.md#timing) | 2027-01-01 |
| **D17** | Each narrow beam is linked to its wide SSB beam, and 4 wide beams are reported | Otherwise even a perfect predictor has 4.8% regret at 160 ms | [Beams that can be used](../specs/measurement.md#beams-that-can-be-used) | 2027-01-01 |
| **D18** | At most 8 beams are active, and the delay for other beams is charged to every policy | Limit of the TCI field in the DCI | [Beams that can be used](../specs/measurement.md#beams-that-can-be-used) | 2027-01-01 |
| **D19** | The secrecy test uses a table calculated in advance | Drawing samples at run time took 1.0 ms, and 0.1 ms is planned | [Secrecy test](../specs/policy.md#secrecy-test) | 2027-01-01 |
| **D20** | No fallback search in the main setting | It would contradict D7 | [Settings](../specs/policy.md#main-and-extended-setting) | 2027-01-01 |
| **D21** | Reject invalid forecasts, check the model during operation, and allow a person to switch the AI off | A wrong model must not control beams unnoticed | [Model guardrails](../specs/policy.md#model-guardrails) | 2027-01-01 |
| **D22** | ML4 is decided with the full sensing cost of 0.84%. The result with 0.42% is reported next to it (FC1) | Keeps the requirement as strict as before | [Signal](../specs/sensing.md#signal) | 2027-01-01 |
| **D23** | The Top-1 and Top-4 probabilities are calibrated separately from the deviation (FC2) | Common shadowing makes the stated probability too low | [Calibration](../specs/policy.md#calibration-of-the-probabilities) | 2027-01-01 |
| **D24** | P0-SSB is a second reference. H1 is decided against P0, and reported against both (FC3) | P0 can follow the wide beams without extra downlink symbols | [P0-SSB](../specs/measurement.md#variant-p0-ssb) | 2027-01-01 |
| **D25** | The cost of SSB and TRS is stated, and not charged (FC4) | It is equal for all policies | [Common cost](../specs/measurement.md#cost-that-is-equal-for-all-policies) | 2027-01-01 |
| **D26** | A blockage warning is given if the truck's tracked shadow reaches the user's predicted position within 1.5 s (FC5) | The trust gate used the term without a definition | [Warning](../specs/sensing.md#blockage-warning) | 2027-01-01 |
| **D27** | CC8 and CC10 move to v2.0 (FC6) | v1.0 has no user closer than 25 m, and no lost DCI or HARQ-ACK | [Corner cases](../use-cases.md#corner-cases) | 2027-01-01 |
| **D28** | Python for the study, and C++ for the decision path, with equal results (FC7) | Shows that the decision can run as in a base station | [Software architecture](../software-architecture.md) | 2027-01-01 |
| **D29** | Per TDD period, 2 sensing symbols use the user's beam and 2 the truck's (FC8) | Only targets inside the transmit beam return a strong echo | [Receiver](../specs/sensing.md#receiver) | 2027-01-01 |
| **D30** | The track of the truck exists from the start (FC9) | Keeps the search out of v1.0. Recorded as L15 | [Error model](../specs/sensing.md#error-model-for-v10) | 2027-01-01 |
| **D31** | Alignment offset of 0.25° in the main setting, and 0° and 0.5° for comparison (FC10) | The tracking filter cannot remove a fixed offset. The value is assumed | [Error model](../specs/sensing.md#error-model-for-v10) | 2027-01-01 |
| **D32** | The order of steps in the policy applies on all pages, and there is no interference forecast (FC11) | Two pages gave different orders | [Policy](../specs/policy.md#steps-at-each-decision) | 2027-01-01 |
| **D33** | PyTorch is locked in M1.4, and not in M0.1. Changes the build plan of baseline B1, and no specified value | Only the GRU needs it. The last version for the owner's Intel Mac, 2.2.2, has known vulnerabilities, so the training machine is chosen first | [Build](../software-architecture.md#build-and-dependencies) | 2027-01-01 |
| **D34** | The user's speed stays between 50% and 150% of its nominal value (F15). Changes the scenario of baseline B1 | Without limits, 5% to 35% of users at 30 km/h would stop before the end of the path. At 120 km/h and up to 100 m, no simulated user reaches a limit, so the P0 reference stays valid | [Movement](../specs/scenario.md#road-and-movement) | 2027-01-01 |
| **D35** | The list of Python functions shows the names and inputs of the code (F16). Changes the software architecture of baseline B1, and no value | Settings must be passed in, as global variables are not allowed | [Interfaces](../software-architecture.md#python-interfaces) | 2027-01-01 |

**To add a decision:** use the next ID, and give the reason and a link to the page that contains the value. A changed decision gets a new row that names the old one. Old rows stay.

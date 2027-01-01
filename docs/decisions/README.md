# Design decisions

This log records decisions that Rajib Kumar Dash has confirmed. Proposals that are still open are listed in the [review status](../review-status.md).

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

**To add a decision:** use the next ID, and give the reason and a link to the page that contains the value. A changed decision gets a new row that names the old one. Old rows stay.

# Limitations

[Back to the main README](../README.md)

**Contents**

- [Which conclusions are affected most](#which-conclusions-are-affected-most)
- [List of limitations](#list-of-limitations)
- [How to use the list](#how-to-use-the-list)

This page collects what the first release (v1.0) cannot show. Values and reasons stay on the linked pages. Limits that only concern the order of work are in the [roadmap](roadmap.md#milestones-and-objectives).

## Which conclusions are affected most

| Claim | Main limits | What may be concluded from v1.0 |
| --- | --- | --- |
| **H1:** beams can be measured less often | L1, L3, L8 | Valid for this simulated road. The gain may be smaller on a real street |
| **H3:** sensing helps during blockage | L12, L13, L14 | The sensing error at which it stops helping, and not that real echoes reach this error |
| **H4:** secrecy can be held at 5% outage | L16, L17, L18 | Valid for one passive eavesdropper with a roughly known position |
| **Gain for the operator** | L2, L9, L21 | An upper limit for one user, and not a cell throughput |

## List of limitations

| ID | Limitation | Effect on the results | Details | Reduced by |
| --- | --- | --- | --- | --- |
| | **Scenario and channel** | | | |
| **L1** | The strongest NLOS path comes from the user's direction | **Favours** the Kalman filter, P1, and P2 over P0 | [Channel](specs/scenario.md#channel) | M3.5 |
| **L2** | One cell and one user | No result on fairness, cell capacity, or beam collisions. A collision can cost 13 to 17 dB | [SINR](system-budgets.md) | M4.8, M4.9 |
| **L3** | Straight road, one truck, and no turns or stops | **Favours** predictors, as the motion is regular | [Movement](specs/scenario.md#road-and-movement) | M3.7 |
| **L27** | Users are on a road at a height of 1.5 m. Drones are not covered by movement, channel, sensing, or training data | No claim for drones, neither as users nor as targets | [UC9](use-cases.md#uc9-drone) | M3.9 to M3.11 |
| **L4** | One carrier, TDD pattern, and array | Results do not transfer to other bands or arrays without a new calculation | [Constants](specs/README.md#common-constants) | M4.11 in part |
| **L5** | The device uses one fixed wide beam | Loss by rotation or a hand is missing for all policies | [CC16](use-cases.md#corner-cases) | M4.9 |
| **L6** | Blockage and foliage losses are assumed | Size of the blockage loss is uncertain, and with it the possible gain of P2 | [Blockage](specs/scenario.md#blockage) | M3.7 |
| | **Measurement, timing, and layers** | | | |
| **L7** | The RSRP error is 1 dB at any SINR | Weak beams are measured better than in practice, for all policies | [Measured value](specs/measurement.md#measured-value) | Open |
| **L8** | The rule for known beams is an interpretation of TS 38.133 | If only reported narrow beams count, even a perfect predictor loses 4.8% at 160 ms, and H1a, with a limit of 4.2%, could not be met | [Beams that can be used](specs/measurement.md#beams-that-can-be-used) | Open |
| **L9** | The device always has data. DRX, RLC repetition, handover, and link failure are not modelled | No result on packet delay, battery life in idle periods, or dropped calls | [Layers](end-to-end.md#what-each-layer-provides) | Not planned |
| **L10** | Inference is assumed to take 1 ms | If it takes more than about 1.4 ms, the DCI misses its slot and the older forecast is used | [Timing](specs/measurement.md#timing) | M5.2 |
| **L11** | Two signals between separate units have no known message: echo samples (I13), and the ciphering state (I15) | A real network needs an agreement between its vendors | [Layers](signalling.md#signalling-between-the-layers) | Standards work, outside this study |
| **L25** | Beam correspondence is assumed for uplink control: the uplink uses the same beam ID as the downlink, without a loss. Forecasts use downlink RSRP only, so they do not need it | Lost HARQ-ACKs and beam reports caused by a mismatch are missing for all policies. SRS as an input would also need a correction between uplink and downlink | [Signalling record](signalling.md#signalling-record) | M3.6 in part |
| **L26** | Every DCI, HARQ-ACK, and uplink grant is received. Errors on PDCCH, PUCCH, and PUSCH are not simulated | **Favours** policies that switch often, and hides the loss when the old beam fails before the DCI arrives | [Physical channels](end-to-end.md#impact-on-the-physical-channels) | CC10 in v2.0 |
| | **Sensing** | | | |
| **L12** | Echoes are not simulated. Positions receive random errors | H3 tests the value of sensing data, and not the sensing itself | [Error model](specs/sensing.md#error-model-for-v10) | M3.5 |
| **L13** | 110 dB isolation and an angle offset of 0.25° between the antennas are assumed | **Favours** P2 and P3 | [Receiver](specs/sensing.md#receiver) | M3.5 |
| **L14** | In NLOS the echo is too weak, so sensing is tested only in LOS with blockage | No claim on sensing in NLOS | [Environment](specs/sensing.md#effect-of-the-environment) | M3.6 |
| **L15** | The track of the truck exists from the start. The search for it is not modelled | **Favours** P2 and P3. The sensing cost of 0.84% does not include a search | [Error model](specs/sensing.md#error-model-for-v10) | M3.5 |
| | **Security** | | | |
| **L16** | One passive, fixed eavesdropper, known to within 3 m | No claim against moving, colluding, unknown, or active attackers | [Eavesdropper](specs/scenario.md#eavesdropper) | M4.7 in part |
| **L17** | No beam is secure in about 54% of positions in the primary condition | Secrecy by beam choice cannot replace ciphering | [Reporting](specs/policy.md#how-secrecy-is-reported) | M4.5 |
| **L18** | This 54% was calculated with a perfect forecast of the user | **Favours** P3. The real share will be higher | [Reporting](specs/policy.md#how-secrecy-is-reported) | M4.2 |
| **L19** | Beam indications are not ciphered, and sensing reveals positions | A beam decision can expose the user's direction. This is not measured in v1.0 | [Exposure](signalling.md#exposure-of-beam-signalling) | M4.10 |
| | **Models and evidence** | | | |
| **L20** | Training and test data come from the same simulator | New positions are tested, but not a new site | [Datasets](datasets.md#what-each-dataset-can-show) | Level 2 test, M3.7 |
| **L21** | All values so far are calculated. Operator gains assume perfect prediction | They are upper limits, and not results | [Operator benefits](operator-benefits.md) | M1.6 |
| **L22** | The limits for uncertainty and for correct sensing have no external source | A pass shows agreement with this study's own limits only | [ML requirements](ml-requirements.md) | M1.5 |
| **L23** | Regret during blockage is known to ±0.8 points at best with 1,000 trajectories | Small differences between P1 and P2 may remain undecided. All policies use the same trajectories, which reduces this | [Trajectories](specs/scenario.md#trajectories) | [Paired statistics](evaluation.md) |
| **L24** | The direct prior work has not been compared in full | Novelty cannot be claimed yet | [Research notes](research-notes.md#refer-priority-literature-and-standards-to-verify) | DR5 |

## How to use the list

- **In a report:** name the limits of the table above next to each claim.
- **For a new limit:** add a row with the next ID, its effect, and the policy it favours.
- **When a limit is removed:** keep the row, and name the release that removed it.

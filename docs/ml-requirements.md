# Machine learning requirements, v1.0

[Back to the main README](../README.md)

**Status:** the limits are confirmed ([decisions D11 to D14](decisions/README.md)). The page as a whole is still in [review](review-status.md). Values come from the [specifications](specs/README.md) and the [evaluation plan](evaluation.md), or from these decisions. No model has been trained, so no requirement has been tested.

**Contents**

- [Learning task](#learning-task)
- [Requirements that decide a hypothesis](#requirements-that-decide-a-hypothesis)
- [Requirements for a valid model](#requirements-for-a-valid-model)
- [Data sets and their use](#data-sets-and-their-use)
- [How a requirement is tested](#how-a-requirement-is-tested)
- [Order of work](#order-of-work)
- [Open points](#open-points)

## Learning task

The model forecasts the RSRP of all 64 beam IDs at the time a beam is used, with a standard deviation for each. The training label is the true RSRP from the simulated channel. The model does **not** choose the beam. The [beam policy](specs/policy.md) does this with fixed rules, so an error can be traced to either the forecast or the policy.

| Item | P1 | P2 and P3 |
| --- | --- | --- |
| Input | 1.28 s of quantized beam reports | The same, and the tracked position of user and truck |
| Output | Mean and deviation for 64 beam IDs | The same |
| Model | GRU, 132,608 parameters | GRU, 141,824 parameters |
| Specification | [predictor.md](specs/predictor.md) | [predictor.md](specs/predictor.md), [sensing.md](specs/sensing.md) |

## Requirements that decide a hypothesis

All use the 16 × 4 array, 120 km/h, 100 m, and a measurement period of 160 ms.

| ID | Objective | Metric | Requirement | Condition | Work item |
| --- | --- | --- | --- | --- | --- |
| **ML1** (H1a) | Predict better than waiting for the next measurement | Mean regret of P1 against P0 at the same period | At least 50% lower. With the P0 reference of 9.6%, this is at most 4.8% | NLOS, no blockage | M1.6 |
| **ML2** (H1b) | Be worth using | Net throughput of P1 against P0 at its best period | Higher. This needs a regret of at most 2.8% | NLOS, no blockage | M1.6 |
| **ML3** (H3) | Gain from sensing | Mean regret during blockage of P2 against P1 | At least 25% lower | LOS, with blockage | M3.4 |
| **ML4** (H3) | Repay the cost of sensing | Net throughput of P2 against P1, with sensing symbols charged | Not lower. This needs about 0.8 points less regret over the whole path | LOS, with blockage | M3.4 |
| **ML5** (H4) | Keep the secrecy limit | Real secrecy outage where P3 claims a secure beam | At most 5% | NLOS, no blockage | M4.4 |
| **ML6** (H4) | Limit the cost of secrecy | Throughput of P3 against P2 | At most 10% lower | NLOS, no blockage | M4.4 |

ML1 and ML2 decide H1 separately, ML3 and ML4 decide H3 together, and ML5 and ML6 decide H4 together. For ML5, the share of decisions without a secure beam is always reported next to the result, because a policy that rejects every beam would also have no outage.

H2 (pretrained models, v1.1) and H5 (measured latency, v3.0) are not part of v1.0.

## Requirements for a valid model

A model that fails one of these is corrected before any hypothesis is tested.

| ID | Objective | Requirement | Source | Work item |
| --- | --- | --- | --- | --- |
| **ML7** | No knowledge of the future | No input is newer than the decision time, and no true position or channel is an input | [records.md](specs/records.md#storage-and-checks) | M1.2 |
| **ML8** | No shared data | No trajectory appears in two data sets | [records.md](specs/records.md#storage-and-checks) | M1.2 |
| **ML9** | Repeatable training | Five seeds, 0 to 4. A repeated run with the same seed, code, and hardware gives the same regret | [predictor.md](specs/predictor.md#training) | M1.4 |
| **ML10** | Comparison with simple methods | Last-best beam and Kalman filter are reported in the same table as the GRU | [predictor.md](specs/predictor.md#simple-predictors) | M1.3 |
| **ML11** | Use of the simplest sufficient method | The GRU is used in P1 only if its regret is lower than that of the Kalman filter on validation data, and the 95% interval of the difference excludes zero | [D11](decisions/README.md) | M1.6 |
| **ML12** | Reliable uncertainty of RSRP | The forecast error divided by the stated deviation has a standard deviation between 0.9 and 1.1, for beams with a true RSRP above −125 dBm | [D12](decisions/README.md) | M1.4 |
| **ML13** | Reliable beam probability | The stated Top-1 probability differs from the observed share by at most 0.05 on average over ten bins | [D12](decisions/README.md) | M1.5 |
| **ML14** | Same result without sensing | If the trust gate rejects sensing, P2 and P3 give exactly the forecast of P1 | [sensing.md](specs/sensing.md#tracking-and-trust-gate) | M3.3 |
| **ML15** | The gain comes from sensing | With sensing shuffled in time, the gain of ML3 disappears | [Evaluation steps](evaluation.md#evaluation-steps) | M3.4 |
| **ML16** | Inference time | 1 ms per decision is assumed in the timing of v1.0. It is measured on named hardware in v3.0 | [measurement.md](specs/measurement.md#timing) | M5.2 |

**Why uncertainty matters:** the secrecy test uses the stated deviation. If the model is too confident, P3 accepts beams that are not secure. ML12 therefore supports ML5.

**Size of the computation for ML16:** one forecast needs about 0.9 million multiplications with 8 history steps, and 6.8 million with 64 steps. This is calculated from the layer sizes. It is not a latency measurement.

## Data sets and their use

| Set | May be used for | How often |
| --- | --- | --- |
| **Training** | Fitting the weights | Without limit |
| **Validation** | Early stopping, model choice, calibration factor, and reflection allowance of the secrecy test | Without limit, and every run is logged |
| **Test** | Final result of a requirement | Once per frozen model and policy |

**Size of the validation set.** With 20 validation trajectories per condition, models cannot be compared reliably in the conditions that decide the hypotheses. The [specification](specs/scenario.md#trajectories) therefore adds 250 trajectories for the primary condition and 250 for the blockage condition:

| Trajectories | Interval of mean regret, primary condition | Interval of regret during blockage |
| ---: | ---: | ---: |
| 20 | ±1.4 points | ±5.8 points |
| **250** | **±0.4 points** | **±1.6 points** |
| 1,000 (test) | ±0.2 points | ±0.9 points |

The values are 95% intervals for P0. Comparing two methods on the same trajectories is more precise, but by how much is not known yet.

## How a requirement is tested

1. Choose the model and all settings with training and validation data only.
2. Freeze them: record the Git commit, the configuration, and the weights.
3. Check ML7 to ML14. Stop if one fails.
4. Run the test set once, with all five seeds and the same trajectories for every policy.
5. Calculate the 95% interval of the difference, by resampling trajectories.
6. A requirement is **met** if the whole interval is on the required side of the limit, **not met** if the whole interval is on the other side, and **undecided** otherwise.
7. Report the result in all three cases.

If a model is changed after the test set has been seen, a new test set with new seeds is needed.

## Order of work

| Step | Result | Requirements | Continue if |
| ---: | --- | --- | --- |
| 1 | Simulator and P0 reference | None | P0 regret is within 0.5 points of the [reference](specs/measurement.md#reference-values-for-p0) |
| 2 | Data sets | ML7, ML8 | Both checks pass |
| 3 | Last-best beam and Kalman filter | ML10 | Results are reported |
| 4 | GRU for P1 | ML9, ML11, ML12, ML13 | Uncertainty is reliable |
| 5 | Test of H1 | ML1, ML2 | Always, whatever the result |
| 6 | GRU with sensing for P2 | ML14 | The check passes |
| 7 | Test of H3 | ML3, ML4, ML15 | Always |
| 8 | P3 and test of H4 | ML5, ML6 | Always |

## Open points

| Point | Affects | Proposal |
| --- | --- | --- |
| Limits of ML12 and ML13 | P1 and P3 | They are starting values of this study, without an external source. Check after the first training whether they are strict enough for ML5 |
| Hardware for the latency test | ML16 | Name it before v3.0. It does not affect v1.0 |
| Alignment error of the sensing receiver | ML3, ML4, ML15 | Add a fixed offset per trajectory to the [error model](specs/sensing.md#error-model-for-v10), and compare 0°, 0.25°, and 0.5° |

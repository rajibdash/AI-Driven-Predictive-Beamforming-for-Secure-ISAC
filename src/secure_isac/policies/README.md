# Beam policies

**Status:** P0, P0-SSB (M1.1), and P1 (M1.5) are built. P2 uses the rules of P1, and follows with its predictor in M3.3. P3 follows in M4.3.

Chooses the beam ID. P0 uses the last measurement, and P1 to P3 use a forecast. P3 also applies the secrecy test.

| | |
| --- | --- |
| **Input** | `BeamForecast` and limits; beam reports |
| **Output** | `BeamDecision` |
| **Specification** | [policy.md](../../../docs/specs/policy.md), [measurement.md](../../../docs/specs/measurement.md#measured-beams) |
| **Work items** | M1.1, M1.5, M4.2, M4.3 |
| **Done when** | P0 matches the reference values, and CC1, CC7, CC11, CC12, and CC15 pass |

| File | Content |
| --- | --- |
| [conventional.py](conventional.py) | P0 and P0-SSB |
| [predicted.py](predicted.py) | P1 and P2: late and invalid forecasts, active beams, switching margin, probing, and search |
| [guardrails.py](guardrails.py) | Valid forecast, and check of the model in operation |
| [probability.py](probability.py) | Top-1 and Top-4 probability, and their calibration |
| [beams.py](beams.py) | Known beams, and the neighbours that P0 keeps active |

## How P1 activates beams in time

An activated beam can be used after 28.75 ms, and a decision is made every 20 ms. A beam that is ordered now is therefore active two decisions later. P1 orders the 8 most likely beams in each decision, and always includes the best one. Until a beam is active, the best of the active ones is used.

## First results of the closed loop

Regret on validation data, primary condition (100 m NLOS, 120 km/h), 60 trajectories. P1 uses the Bayesian tracker and no machine learning:

| $`T_m`$ | P0 | P0-SSB | P1 | Switches per second, P0 and P1 |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 1.9% | 1.9% | 2.5% | 4.7 and 2.6 |
| 40 ms | 2.4% | 2.3% | 2.9% | 3.1 and 2.5 |
| 80 ms | 4.0% | 3.2% | 3.7% | 2.6 and 2.6 |
| 160 ms | 9.1% | 6.1% | **6.0%** | 2.4 and 2.5 |

- **A forecast pays off only if beams are measured rarely.** At 20 and 40 ms, P0 is better.
- **H1a is not reached by this method:** it needs at most 4.8% at 160 ms. The comparison that decides H1 uses more trajectories and the GRU (M1.6).
- **P0-SSB is as good as P1 here.** It follows the 8 wide beams every 20 ms without extra downlink symbols.

- **Blockage is a weakness of the tracker.** In the blockage condition at 160 ms, the regret over the whole path is 2.9% for P1 and 3.3% for P0. During the blockage itself it is 15.3% and 14.2%. At 40 ms, P1 reaches 20.3%, and P0-SSB 5.6%. The tracker expects the strongest beam in the direction of the user, and a blocked user needs a reflection from elsewhere. The sensing of P2 is planned for this case.

**What each rule costs**, 12 trajectories at 160 ms, one change at a time:

| Predictor of P1 | As specified | All 64 beams active | Without the 1 dB margin |
| --- | ---: | ---: | ---: |
| Last-best beam | 12.3% | 9.3% | 13.5% |
| Bayesian tracker | 6.9% | 6.9% | 6.4% |

The last-best beam does not know where the user is going, so the next beam is not activated in time. For the tracker, the activation costs nothing.

## Calibration of the probability

[probability_study.py](../studies/probability_study.py) fits the factors of a model, and compares two models of the errors: independent for each beam, as specified, and with a few errors that the beams share. Bayesian tracker, 50,236 validation decisions of all conditions and periods. The chosen beam is the best in 90.4% of them:

| Errors | Stated Top-1 | ML13 | ML13 after calibration | Log loss | Log loss after calibration |
| --- | ---: | ---: | ---: | ---: | ---: |
| Independent | 65.4% | 0.250 | 0.011 | 0.447 | 0.240 |
| 1 shared | 73.1% | 0.174 | 0.007 | 0.356 | 0.237 |
| 3 shared | 73.5% | 0.169 | 0.006 | 0.352 | 0.238 |
| 8 shared | 77.2% | 0.132 | 0.006 | 0.315 | 0.239 |

- **The calibration does most of the work.** After it, all four models have nearly the same log loss. Shared errors do not replace it.
- **ML13 is met by the tracker after the calibration** (limit 0.05). Each bin counts with its number of decisions since [D46](../../../docs/decisions/README.md). With equal weights, as first specified, the value was 0.123.

```text
python -m secure_isac.studies.probability_study bayes --output results/bayes-probability.yaml
```

# Configurations

**Status:** created in M0.1. The package checks every file when it reads it. A missing, unknown, or wrong value stops the run, and there are no hidden defaults.

Every value that can change between runs is stored here as YAML, and not in the code.

| Subfolder | Content | Specification |
| --- | --- | --- |
| `scenario/` | Distance, speed, LOS or NLOS, blockage, and eavesdropper | [scenario.md](../docs/specs/scenario.md) |
| `radio/` | Carrier, link budget, array, codebook, TDD pattern, processing times, and measurement period | [codebook.md](../docs/specs/codebook.md), [measurement.md](../docs/specs/measurement.md) |
| `signalling/` | Options that set the width of the DCI fields | [Signalling messages](../src/secure_isac/signalling/README.md) |
| `device/` | Values of the RRC messages that set up a device. Assumed | [Setup of a device](../src/secure_isac/signalling/README.md#setup-of-a-device) |
| `sensing/` | Signal, echo assumptions, error levels, and trust limits | [sensing.md](../docs/specs/sensing.md) |
| `predictor/` | Model size and training settings | [predictor.md](../docs/specs/predictor.md) |
| `policy/` | Margins, secrecy limit, and main or extended setting | [policy.md](../docs/specs/policy.md) |
| `weights/` | Optimization of free antenna weights, outside of baseline B1 | [Secure weights](../src/secure_isac/radio/README.md#secure-weights) |
| `dataset/` | Conditions, number of trajectories, and seeds of each data set | [scenario.md](../docs/specs/scenario.md#trajectories) |
| `experiment/` | Combination of the files above for one hypothesis | [Evaluation plan](../docs/evaluation.md) |

An experiment names the files it combines. The experiments here use validation seeds, as a test run needs the owner's approval.

If a value here differs from the specification, the specification is corrected first.

# Configurations

**Status:** planned. This folder contains no configuration files yet.

Every value that can change between runs is stored here as YAML, and not in the code.

| Planned subfolder | Content | Specification |
| --- | --- | --- |
| `scenario/` | Distance, speed, LOS or NLOS, blockage, and eavesdropper | [scenario.md](../docs/specs/scenario.md) |
| `radio/` | Array, codebook, TDD pattern, and measurement period | [codebook.md](../docs/specs/codebook.md), [measurement.md](../docs/specs/measurement.md) |
| `sensing/` | Signal, error levels, and trust limits | [sensing.md](../docs/specs/sensing.md) |
| `predictor/` | Model size and training settings | [predictor.md](../docs/specs/predictor.md) |
| `policy/` | Margins, secrecy limit, and main or extended setting | [policy.md](../docs/specs/policy.md) |
| `experiment/` | Combination of the files above for one hypothesis | [Evaluation plan](../docs/evaluation.md) |

If a value here differs from the specification, the specification is corrected first.

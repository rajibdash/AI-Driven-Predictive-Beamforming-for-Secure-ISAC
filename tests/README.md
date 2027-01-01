# Tests

**Status:** planned. This folder contains no code yet.

| Planned subfolder | What is tested | Source of the expected result |
| --- | --- | --- |
| `unit/` | One function at a time | Equations in the [system budgets](../docs/system-budgets.md) and the [layer model](../docs/cross-layer-model.md) |
| `reference/` | Codebook test values, and P0 regret within 0.5 points | [codebook.md](../docs/specs/codebook.md#tests), [measurement.md](../docs/specs/measurement.md#reference-values-for-p0) |
| `equal_results/` | Python and C++ make the same decisions | [Software architecture](../docs/software-architecture.md#c-beam-core) |
| `corner_cases/` | CC1 to CC5, CC7, CC9, CC11, CC12, CC14, CC15, and CC17 to CC19 for v1.0 (R1.1) | [Corner cases](../docs/use-cases.md#corner-cases) |
| `data_checks/` | No future data, and no trajectory in two data sets | [records.md](../docs/specs/records.md#storage-and-checks) |

Expected values are taken from the specification, never from the output of the code under test.

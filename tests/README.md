# Tests

**Status:** M0.1 tests the configuration and the import rules, M0.2 the records and their storage, M0.3 the codebook, M0.4 the system budgets, M0.5 the road and the channel, M0.6 the slot timing, M0.7 the metrics and intervals, M1.1 the beam reports, P0, P0-SSB, and the closed loop, and M1.2 the data sets, the samples, and the DeepMIMO adapter. M1.5 tests P1, its guardrails, and CC7, CC9, CC11, CC12, and CC17 to CC19. M1.8 tests the [L1 and L2 messages](../src/secure_isac/signalling/README.md), and M1.9 the RRC messages and the setup of a device against bits written out from the 3GPP texts. M0.8 and M1.8 compare Python with [C++](../cpp/README.md). The other tests follow with their work items.

| Subfolder | What is tested | Source of the expected result |
| --- | --- | --- |
| `unit/` | One function at a time | Equations in the [system budgets](../docs/system-budgets.md) and the [layer model](../docs/cross-layer-model.md) |
| `reference/` | Codebook test values, road and channel, and P0 regret within 0.5 points | [codebook.md](../docs/specs/codebook.md#tests), [scenario.md](../docs/specs/scenario.md), [measurement.md](../docs/specs/measurement.md#reference-values-for-p0) |
| `equal_results/` | Python and C++ make the same decisions | [Software architecture](../docs/software-architecture.md#c-beam-core) |
| `corner_cases/` | CC1 to CC5, CC7, CC9, CC11, CC12, CC14, CC15, and CC17 to CC19 for v1.0 (R1.1) | [Corner cases](../docs/use-cases.md#corner-cases) |
| `data_checks/` | No future data, and no trajectory in two data sets | [records.md](../docs/specs/records.md#storage-and-checks) |

## Run the tests

Python 3.12 or later, from the root of the repository:

```text
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install --no-deps -e .
.venv/bin/pytest
```

The comparison with the P0 reference values uses 24 trajectories, and limits of 1.5 points. Before a release, it runs with 250 to 1,000 trajectories and the limit of 0.5 points, which takes about ten minutes:

```text
.venv/bin/pytest --release tests/reference/test_p0_values.py
```

Expected values are taken from the specification, never from the output of the code under test.

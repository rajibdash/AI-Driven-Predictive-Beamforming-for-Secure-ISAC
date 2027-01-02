# Tests

**Status:** all modules built so far have tests, up to M1.12, and with M1.7. The [roadmap](../docs/roadmap.md#work-breakdown) shows which parts exist.

| Subfolder | What is tested | Source of the expected result |
| --- | --- | --- |
| `unit/` | One module at a time. Its subfolders have the names of those in `src/secure_isac/` | Equations in the [system budgets](../docs/system-budgets.md) and the [layer model](../docs/cross-layer-model.md), and bits written out from the 3GPP texts |
| `reference/` | Codebook test values, road and channel, and P0 regret within 0.5 points | [codebook.md](../docs/specs/codebook.md#tests), [scenario.md](../docs/specs/scenario.md), [measurement.md](../docs/specs/measurement.md#reference-values-for-p0) |
| `equal_results/` | Python and C++ give the same results, and refuse the same input | [Software architecture](../docs/software-architecture.md#c-beam-core) |
| `corner_cases/` | One corner case through the whole chain. The [traceability table](../docs/traceability.md#from-corner-case-to-test) shows which ones exist | [Corner cases](../docs/use-cases.md#corner-cases) |
| `data_checks/` | No future data, and no trajectory in two data sets | [records.md](../docs/specs/records.md#storage-and-checks) |
| `helpers/` | No tests: valid records, simple roads, and message loops with chosen faults | – |

Settings, roads, and libraries that several tests use are defined once, in `conftest.py`.

**Errors and asserts.** Wrong messages, files, and settings are refused in every build, and each refusal has a test. An `assert` in Python, and `BM_EXPECT` in C++, only marks a mistake in our own code. `BM_EXPECT` exists only in the two sanitizer builds.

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

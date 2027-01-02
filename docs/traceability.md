# Traceability

[Back to the main README](../README.md)

**Contents**

- [From hypothesis to evidence](#from-hypothesis-to-evidence)
- [From requirement to test](#from-requirement-to-test)
- [From specification to work item](#from-specification-to-work-item)
- [From use case to corner case](#from-use-case-to-corner-case)
- [From corner case to test](#from-corner-case-to-test)
- [Gaps](#gaps)

This page links each hypothesis to the requirement, specification, work item, test, and graph that decide it. It contains IDs only. Limits and definitions stay on the linked pages.

| ID | Meaning | Defined in |
| --- | --- | --- |
| **H** | Hypothesis | [Evaluation plan](evaluation.md#research-questions-and-hypotheses) |
| **ML** | Model requirement | [ML requirements](ml-requirements.md) |
| **M, R** | Work item | [Roadmap](roadmap.md#work-breakdown) |
| **CC, UC** | Corner case, use case | [Use cases](use-cases.md) |
| **G** | Graph | [Evaluation plan](evaluation.md#planned-graphs) |
| **K** | KPI | [KPIs](kpis.md) |
| **SG** | Guardrail | [AI safety](ai-safety.md#guardrails-in-operation) |
| **L** | Limitation | [Limitations](limitations.md#list-of-limitations) |

## From hypothesis to evidence

| Hypothesis | Requirement | Specification | Decided in | Graphs and KPIs | Limits | Release |
| --- | --- | --- | --- | --- | --- | --- |
| **H1a** Prediction works | ML1 | [measurement](specs/measurement.md), [predictor](specs/predictor.md) | M1.6 | G1, G2, G3, G14; K1 to K3 | L1, L3, L8 | v0.2 |
| **H1b** It is worth using | ML2 | [measurement](specs/measurement.md), [policy](specs/policy.md) | M1.6 | G4, G15; K4, K9, K10 | L1, L3, L8 | v0.2 |
| **H2** Pretraining helps | **None, see gap 1** | None yet | M2.4 | G5, G6 | L20 | v1.1 |
| **H3** Sensing helps during blockage | ML3, ML4 | [sensing](specs/sensing.md), [scenario](specs/scenario.md#blockage) | M3.4, then M3.8 | G8, G9, G16, G17; K5 to K7 | L12 to L15 | v1.0, v2.0 |
| **H4** Secrecy can be held | ML5, ML6 | [policy](specs/policy.md#secrecy-test), [scenario](specs/scenario.md#eavesdropper) | M4.4, then M4.10 | G10, G11, G18, G19; K8 | L16 to L19 | v1.0, v2.0 |
| **H5** Decisions arrive in time | ML16, in part | [Timing](specs/measurement.md#timing) | M5.4 | G12, G13 | L10 | v3.0 |

G7 (SINR distribution) supports H3 and H4, and decides neither.

## From requirement to test

| Requirement | Specification | Built in | Tested by | Needed for |
| --- | --- | --- | --- | --- |
| **ML1, ML2** | [P0 reference](specs/measurement.md#reference-values-for-p0) | M1.1, M1.4, M1.5 | `experiments/h1_prediction` | H1 |
| **ML3, ML4** | [Blockage reference](specs/measurement.md#reference-values-for-blockage) | M3.1 to M3.3 | `experiments/h3_sensing` | H3 |
| **ML5, ML6** | [Secrecy test](specs/policy.md#secrecy-test) | M4.1 to M4.3 | `experiments/h4_secrecy` | H4 |
| **ML7, ML8** | [Storage and checks](specs/records.md#storage-and-checks) | M1.2 | `tests/data_checks` | All |
| **ML9** | [Training](specs/predictor.md#training) | M1.4 | Repeated run with the same seed | All |
| **ML10, ML11** | [Simple predictors](specs/predictor.md#simple-predictors) | M1.3, M1.6 | Comparison on validation data | H1 |
| **ML12** | [Predictor](specs/predictor.md) | M1.4 | Validation data, and CC18 in operation | H4, SG2, SG11 |
| **ML13** | [Policy](specs/policy.md#steps-at-each-decision) | M1.5 | Validation data, G6 | SG2, CC12 |
| **ML14** | [Trust gate](specs/sensing.md#tracking-and-trust-gate) | M3.3 | CC3, CC4, CC5 | H3, SG5 |
| **ML15** | [Evaluation steps](evaluation.md#evaluation-steps) | M3.4 | Sensing shuffled in time | H3 |
| **ML16** | [Timing](specs/measurement.md#timing) | M5.2 | Measurement on named hardware | H5 |

## From specification to work item

| Specification | Built in | Tested by |
| --- | --- | --- |
| [records.md](specs/records.md) | M0.1, M0.2 | Schema tests, `tests/data_checks` |
| [codebook.md](specs/codebook.md) | M0.3 | Five test values |
| [scenario.md](specs/scenario.md) | M0.4, M0.5, M4.1 | Path loss, blockage duration, and eavesdropper table |
| [measurement.md](specs/measurement.md) | M0.6, M0.7, M1.1 | Slot table and P0 reference values; CC11, CC14 |
| [predictor.md](specs/predictor.md) | M1.2, M1.3, M1.4 | ML7 to ML12 |
| [sensing.md](specs/sensing.md) | M3.1, M3.2 | Error statistics; CC3, CC4, CC5 |
| [software-architecture.md](software-architecture.md) | M0.1, M0.8, M1.7, M4.12 | Equal results of Python and C++ |
| [signalling.md](signalling.md) | M0.6, M1.8 to M1.12 | Bits written out from the 3GPP texts; equal results of Python and C++ |
| [policy.md](specs/policy.md) | M1.5, M4.2, M4.3, R1.1 | CC1, CC2, CC7, CC9, CC12, CC15, CC17 to CC19 |

R1.2 and R1.3 use all of them. Work items of v1.1 and later have no specification yet, as these pages cover v1.0 only.

## From use case to corner case

| Use case | Hypothesis | Corner cases | Release |
| --- | --- | --- | --- |
| **UC1** Moving vehicle | H1 | CC7, CC11; CC8 in v2.0 | v1.0 |
| **UC2** Slow user | H1 | CC7 | v1.0 |
| **UC3** Blockage | H3 | CC2, CC3, CC4, CC5 | v1.0 |
| **UC4** Eavesdropper | H4 | CC1, CC15 | v1.0 |
| **UC5** Separate target | H4 | None | v2.0 |
| **UC6** Many users | H5 | CC9 | v2.0, v3.0 |
| **UC7** Neighbouring cell | None | CC16 | v2.0 |
| **UC8** Sensing privacy | H4 | CC6 | v2.0 |
| **UC9** Drone | H1, H3 | None | v2.0 |

CC9, CC10, CC12, CC14, and CC17 to CC19 apply to every use case. CC13 belongs to H2.

## From corner case to test

A test of the repository checks this table: each corner case has a test through the whole chain that names it, or the work item that is still missing.

| Corner case | Test, or what is missing |
| --- | --- |
| **CC1** | Not built. Needs P3: M4.3 |
| **CC2** | [test_changes_of_the_channel.py](../tests/corner_cases/test_changes_of_the_channel.py) |
| **CC3** | Not built. Needs sensing: M3.2 |
| **CC4** | Not built. Needs sensing: M3.2 |
| **CC5** | Not built. Needs sensing: M3.2 |
| **CC6** | Not built. Needs false signals: M4.7 |
| **CC7** | [test_changes_of_the_channel.py](../tests/corner_cases/test_changes_of_the_channel.py) |
| **CC8** | Not built. Needs a shorter horizon: M3.8 |
| **CC9** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |
| **CC10** | [test_lost_messages.py](../tests/corner_cases/test_lost_messages.py) |
| **CC11** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |
| **CC12** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |
| **CC13** | Not built. Needs a new site: M2.3 |
| **CC14** | [test_limits_of_3gpp.py](../tests/corner_cases/test_limits_of_3gpp.py) |
| **CC15** | Not built. Needs P3: M4.3 |
| **CC16** | [test_changes_of_the_channel.py](../tests/corner_cases/test_changes_of_the_channel.py) |
| **CC17** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |
| **CC18** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |
| **CC19** | [test_unusable_forecasts.py](../tests/corner_cases/test_unusable_forecasts.py) |

## Gaps

These links were missing when the table was made:

| No. | Gap | Proposal | Needed by |
| ---: | --- | --- | --- |
| **1** | H2 has no model requirement | Add one with the limits of H2 before v1.1 starts | M2.1 |
| **2** | ML16 covers inference only, while H5 needs the whole decision path | Add a requirement for the 99th percentile of the full path | M5.1 |
| **3** | CC8 and CC10 have no rule in the specification | Moved to v2.0 in [baseline B1](design-baseline.md#choices-made-for-the-freeze) | M3.8, M4.8 |
| **4** | UC7 belongs to no hypothesis | Report it without a verdict, or remove it from v2.0 | M4.9 |
| **5** | No specification exists for v1.1 and later | Write it when v1.0 is finished, as results may change the design | M2.1 |

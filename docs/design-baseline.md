# Design baseline B1

[Back to the main README](../README.md)

**Contents**

- [Status](#status)
- [What is frozen](#what-is-frozen)
- [Choices made for the freeze](#choices-made-for-the-freeze)
- [Effect on H1](#effect-on-h1)
- [What is not frozen](#what-is-not-frozen)
- [How a frozen page is changed](#how-a-frozen-page-is-changed)

The baseline is the exact version of the design that is implemented. It ends the period in which values may change without a record.

## Status

| Item | Value |
| --- | --- |
| Baseline | B1, for v0.1, v0.2, and v1.0 |
| Prepared | 2027-01-01 |
| **Approved by the owner** | **2027-01-01** |
| Coding may start | Yes, with M0.1 |

The approval covers the frozen pages and the eight [pages for v0.1](review-status.md#pages-needed-for-v01). The choices below are entered in the [decision log](decisions/README.md) as D22 to D32.

## What is frozen

| Part | Pages |
| --- | --- |
| **Values and behaviour** | All files in [specs](specs/README.md) |
| **Structure and interfaces** | [Architecture](architecture.md), [software architecture](software-architecture.md), [code layout](../src/README.md) |
| **Requirements and method** | [ML requirements](ml-requirements.md), [evaluation plan](evaluation.md) |
| **Radio basis** | [System budgets](system-budgets.md), [signalling](signalling.md), [beam selection](beam-selection.md) |

The file [baseline.sha256](baseline.sha256) holds a checksum for each of them. CI fails if a frozen page differs from its checksum, so no page can change unnoticed. The roadmap is not frozen, as it holds the status of the work.

**Changes after the approval:** [D33](decisions/README.md) (time at which PyTorch is locked), [D34](decisions/README.md) (speed limits of the user), [D35](decisions/README.md) (names and inputs of functions), and [D37 and D38](decisions/README.md) (start of the measurements, and time of the two search rounds), [D43](decisions/README.md) (functions of the C++ interface), [D44 to D48](decisions/README.md) (activation time, extra measurements, weights of ML13, beam probability in C++, and the observation record), [D39 to D42](decisions/README.md) (simple predictors, ML11, missing values of the GRU, and training in NumPy), [D49 to D53](decisions/README.md) (signalling messages, size of two reports, report intervals, the margin of P0-SSB, and the cost of a measurement), and [D54](decisions/README.md) (folders of the source code).

## Choices made for the freeze

These points were open. Each was closed with the proposal already recorded, or with a stricter one. The owner approved them with the baseline.

| ID | Open point | Choice | Specified in |
| --- | --- | --- | --- |
| **FC1** | Cost of sensing (F6) | ML4 is decided with the **full 0.84%**. The result with 0.42%, which charges only the symbols on the truck's beam, is reported next to it. This is stricter than the first proposal and leaves the requirement unchanged | [sensing](specs/sensing.md#signal) |
| **FC2** | Stated beam probability too low (F7) | The Top-1 and Top-4 probabilities get their own calibration. ML13 stays as it is | [policy](specs/policy.md#calibration-of-the-probabilities) |
| **FC3** | P0 can follow free wide beams (F8) | Second variant **P0-SSB**. H1 is decided against P0, and reported against both | [measurement](specs/measurement.md#variant-p0-ssb) |
| **FC4** | Cost of SSB and TRS (F9) | Stated next to the net rate, and not charged, as it is equal for all policies | [measurement](specs/measurement.md#cost-that-is-equal-for-all-policies) |
| **FC5** | Definition of a blockage warning (F10) | The tracked shadow reaches the user's predicted position within 1.5 s | [sensing](specs/sensing.md#blockage-warning) |
| **FC6** | CC8 and CC10 without a rule (F11) | Moved to v2.0. v1.0 has no user closer than 25 m, and does not simulate lost DCI or HARQ-ACK | [use cases](use-cases.md#corner-cases) |
| **FC7** | Use of C++ (F14) | Python for the study, and C++ for the decision path, with equal results. Adds 13 SP to v1.0 | [software architecture](software-architecture.md) |
| **FC8** | Sensing beams for user and truck | 2 of 4 symbols on each, per TDD period | [sensing](specs/sensing.md#receiver) |
| **FC9** | How the truck is found | Its track exists from the start. The search is not modelled, and remains limitation L15 | [sensing](specs/sensing.md#error-model-for-v10) |
| **FC10** | Alignment error of the sensing antenna | Fixed offset per trajectory. **0.25° in the main setting**, and 0° and 0.5° for comparison. Assumed value | [sensing](specs/sensing.md#error-model-for-v10) |
| **FC11** | Order of steps differed between pages | The order of the [policy](specs/policy.md#steps-at-each-decision) applies everywhere. The interference forecast is removed | [beam selection](beam-selection.md) |

## Effect on H1

P0-SSB was calculated for the freeze, and it is a stronger opponent than P0. The values were calculated again with [D51 to D53](decisions/README.md):

| | Against P0 | Against P0-SSB |
| --- | ---: | ---: |
| Regret of the reference at 160 ms | 8.5% | 5.7% |
| P1 regret needed for 50% less regret (H1a) | 4.2% | 2.8% |
| P1 regret needed for more net rate than its best period (H1b) | 2.1% | 2.1% |

If P1 wins only against P0, the conclusion is limited: prediction then helps only a network that does not follow its wide beams. This is stated with the H1 result.

## What is not frozen

| Value | Set in | With |
| --- | --- | --- |
| Reflection allowance of the secrecy test, starting at 10 dB | M4.2 | Validation data |
| Window of the model check, starting at 200 periods | M1.4 | Validation data |
| Calibration factors of deviation and probability | M1.4, M1.5 | Validation data |
| Training settings, within 20 configurations per work item | M1.4, M3.3 | Validation data |
| Story points | After v0.1 | Measured effort |

Their starting values and the method are frozen. The final values are recorded before the test set is used.

Design of v1.1 and later is not part of B1. It is specified after v1.0, as the results may change it.

## How a frozen page is changed

1. Open an issue that names the page, the old and new value, the reason, and the evidence.
2. List the affected hypotheses, tests, and results with the help of the [traceability table](traceability.md).
3. The owner decides. The decision is added to the [log](decisions/README.md).
4. Change the specification first, then the pages that repeat the value, then the code.
5. Run `python3 tools/ci/check_repo.py --freeze`, and commit the new checksums in the same pull request.
6. Repeat every result that used the old value.

A corrected spelling or link also changes the checksum. It needs steps 5 and a note in the pull request only.

After the test set has been used, a change to a requirement, limit, or policy needs a new test set with new seeds.

# AI-Driven Predictive Beamforming for Secure ISAC

![Poster: a base station at night sends beam 18 to the place where a moving car will be, and avoids beam 19, where an eavesdropper listens. Below, one beam decision passes through the RAN in six steps: measure, sense, predict, secure, select, and send](docs/images/poster.jpg)

This repository scopes a reproducible case study of whether sensing-derived context can improve future NR beam choices and selections under mobility while protecting communication confidentiality and limiting sensing information leakage. It compares conventional NR beam management, AI prediction from communication-side history, and AI prediction using ISAC sensing inputs with an explicit security policy. The comparisons here should hold latency, signaling, sensing-resource, and energy budgets constant, and report throughput, beam selection regret, outage/beam failure, sensing error or SCNR, and secrecy or information leakage. [Vendor work](docs/vendors.md#public-work-of-vendors) informs the baseline, KPIs, metrics, RF and test conditions. It does not demonstrate this combined system or establish its security.

**Status:** Architecture, study design, and [implementation specifications](docs/specs/README.md) for the first release, frozen as [design baseline B1](docs/design-baseline.md) on 2027-01-01. The work items of M0 are done, and beam prediction (M1) is being built: the [roadmap](docs/roadmap.md#work-breakdown) shows each status. There are [first results on validation data](src/secure_isac/policies/README.md#first-results-of-the-closed-loop), without machine learning. No hypothesis has been tested yet.

## Table of Contents

- [Research problem and objectives](#research-problem-and-objectives)
- [Comparison policies](#comparison-policies)
- [How it works](#how-it-works)
- [First release at a glance](#first-release-at-a-glance)
- [What the calculations show so far](#what-the-calculations-show-so-far)
- [Benefit for the operator](#benefit-for-the-operator)
- [Releases](#releases)
- [Documentation](#documentation)
- [Repository structure](#repository-structure)
- [Disclaimer](#disclaimer)
- [Citation](#citation)
- [License](#license)

## Research problem and objectives

**Problem.** In mobile 28 GHz links, the best beam changes between measurement and use. Sensing can show where the user is moving, but it consumes radio time and energy, and illuminating a target can expose the user's data or the target's position. Measuring beams often solves the movement problem, but costs radio time and device energy for every user. It is not yet established how much less often beams can be measured when they are predicted, and when sensing adds enough to repay its own cost while meeting a secrecy limit.

![Scenario with four steps, sense, predict, secure, and send: a base station with beams 17, 18, and 19, a moving user, an eavesdropper inside beam 19, a building, and a colliding beam from a neighbouring base station](docs/images/system-scenario.svg)

*The ISAC beamforming case studied. The same beam carries data to the user and produces the echo used to sense the user. It matches the [worked example](docs/beam-selection.md#how-the-beam-id-is-chosen) for beams 17 to 19.*

**Objective.** Define and test a reproducible method that predicts the quality of all 64 beam IDs at application time `t + Δ`, and selects the highest-rate ID that meets limits on secrecy, sensing error, latency, and energy.

**Measurable goals.** The targets are fixed in [design baseline B1](docs/design-baseline.md).

| Goal | Comparison | Measure and target | Package |
| --- | --- | --- | --- |
| Measure beams less often without losing rate | P1 against P0 | At a 160 ms measurement period: at least 50% lower mean regret than P0 at the same period, and net throughput above P0 at its best period | M1 |
| Identify a suitable open model | Granite TTM and Chronos-2 against a GRU | At least 10% and 0.5 percentage points lower mean regret at equal latency | M2 |
| Determine when sensing repays its cost | P2 against P1 | At least 25% lower mean regret during blockage in LOS, with no loss of net throughput after sensing is charged | M3 |
| Keep communication confidential | P3 against P2 | Secrecy outage at or below 5% where a secure beam exists, with forecast error included, and at most 10% throughput loss. The share of time without a secure beam is reported separately | M4 |
| Limit what others learn from sensing | P3 against P2 | Adversary's target-position error, reported with the legitimate sensing error | M4 |
| Act before the beam is needed | Full decision path | 99th percentile time below `Δ`, with energy per decision reported | M5 |

**Conditions.** Results are reported by speed (30 to 120 km/h), measurement period (20 to 160 ms), distance (25 to 200 m), and LOS, NLOS, or blockage, using trajectories not seen in training. This matters because a 3 dB beam error costs no rate at 100 m LOS but 28% at 100 m NLOS.

**Intended use.** The work is meant to help researchers and network engineers decide where sensing-aided beam prediction is worth deploying, and to give an auditable path from hypothesis to edge evaluation. It does not claim that the combined system or its security benefit has already been demonstrated.

## Comparison policies

The architecture supports four policies. Splitting sensing from security shows which of the two causes a gain or a cost.

| ID | Policy | Communication history | Sensing | Security limits |
| --- | --- | :---: | :---: | :---: |
| **P0** | Conventional NR beam management | Current measurements | No | No |
| **P1** | Communication-only prediction | Yes | No | No |
| **P2** | Sensing-aided prediction | Yes | Yes | No |
| **P3** | Sensing-aided prediction with security policy | Yes | Yes | Yes |

These policy names are specific to this study and are unrelated to the P-1, P-2, and P-3 beam procedures used in 3GPP discussions.

P1 with security limits is a useful extra ablation, because it shows whether security gains depend on sensing. Report secrecy and leakage for all policies, including those that do not optimize for them.

## How it works

One decision runs from beam measurement to transmission in six steps:

![Six steps of an AI-driven secure beam decision: measure, sense and check trust, predict, forecast beams 17 to 20, apply the secrecy limit, and transmit on beam 18](docs/images/ai-beam-pipeline.svg)

| Step | What happens in v1.0 | Details |
| --- | --- | --- |
| **1. Measure** | The base station measures 8 wide beams, then the 8 narrow beams under the best one. The wide beams are the SSBs, which are sent in any case, so this takes 8 symbols per measurement period $`T_m`$ | [Measurement](docs/specs/measurement.md) |
| **2. Sense** | Range, angle, and speed of the user and of a possible blocker are estimated. A trust gate rejects sensing data that is old, inconsistent, or matched to the wrong target | [Sensing](docs/specs/sensing.md) |
| **3. Predict** | The model forecasts the RSRP of all 64 beam IDs at application time `t + Δ`, with a deviation for each | [Predictor](docs/specs/predictor.md) |
| **4. Secure** | Beam IDs with a predicted secrecy outage above 5% are removed | [Secrecy test](docs/specs/policy.md#secrecy-test) |
| **5. Select** | The current beam is kept if the best allowed beam is less than 1 dB better. Otherwise the policy selects directly, measures four candidates, or starts a search, depending on its confidence | [Policy](docs/specs/policy.md) |
| **6. Transmit** | The new beam is indicated by DCI and used 4.0 ms after the narrow-beam measurement starts | [Timing](docs/specs/measurement.md#timing) |

**AI safety:** the model only forecasts, and fixed rules choose the beam. Every failure has a defined [fallback](docs/ai-safety.md).

If no beam ID is secure, the policy uses the conventional beam with PDCP ciphering, and the interval counts as a secrecy outage ([reasons](docs/beam-selection.md#why-transmission-continues-when-no-beam-id-is-secure)). The [beam selection flowcharts](docs/beam-selection.md) show every branch.

## First release at a glance

| Item | Value |
| --- | --- |
| **Scenario** | Straight road, one base station at 10 m height, one vehicle that is both user and sensed target |
| **Radio** | 5G NR at 28 GHz (FR2-1), 400 MHz with 264 resource blocks, 120 kHz subcarrier spacing, TDD pattern DDDSU ([carrier and frame](docs/sensing-and-antennas.md#carrier-and-tdd-frame)) |
| **Antenna** | 16 × 4 elements, 1 baseband port, 64 beam IDs, and 1 port for each CSI-RS ([ports](docs/sensing-and-antennas.md#radio-antenna-ports-and-csi-rs-ports)) |
| **Primary condition** | 120 km/h, 100 m, NLOS, measurement period of 160 ms |
| **Blockage condition** | The same in LOS, with a truck that blocks the direct path. Used to test sensing |
| **Predictors** | Last-best beam, Kalman filter, and GRU |
| **Sensing** | Base station monostatic with a separate 16-channel receiver, 56 symbols over 8.75 ms, every 80 ms. Positions are generated with controlled errors, and echoes are not simulated |
| **Eavesdropper** | One, passive, fixed, 5 m behind the road, known to within 3 m |

![Scope of the first release: items included, items planned for later releases, and items not planned](docs/images/release-scope.svg)

## What the calculations show so far

These values are calculated from the stated assumptions. They are not simulation or measurement results of the full system.

**P0 in the primary condition**, with hierarchical search and without shadowing or blockage ([source](docs/specs/measurement.md#reference-values-for-p0)):

| Measurement period | Mean regret | Net rate |
| ---: | ---: | ---: |
| 20 ms | 1.8% | **97.8%** |
| 40 ms | 2.2% | 97.6% |
| 80 ms | 3.6% | 96.2% |
| 160 ms | 8.5% | 91.5% |

Regret is the share of rate lost against the best beam at application time. Net rate also subtracts the measurement symbols. P1 therefore needs a regret of at most 4.2% at 160 ms to halve that of P0, and at most 2.1% to beat P0 at its best period.

| Finding | Consequence for the design | Details |
| --- | --- | --- |
| With a 20 ms period, movement alone costs P0 almost nothing | Prediction is useful because beams can be measured **less often** | [Operating region](docs/evaluation.md#operating-region) |
| Sensing takes 6.7% of downlink symbols every 10 ms, but 0.84% every 80 ms | Sensing runs every 80 ms, with a tracker in between | [TDD pattern](docs/signalling.md#tdd-pattern-and-slot-timing) |
| A 0.5 ms sensing burst cannot separate a passing car from clutter for 59% of its path. Spread over 8.75 ms, this falls to 3% | The 56 sensing symbols are spread over 14 TDD periods | [Sensing](docs/specs/sensing.md) |
| At 100 m NLOS, no beam passes the secrecy test in about 54% of positions, mostly because the eavesdropper's shadowing and reflections are unknown | The 5% limit applies where a secure beam exists, and the remaining share is reported | [Secrecy reporting](docs/specs/policy.md#how-secrecy-is-reported) |
| In NLOS at 100 m, the echo loses 41 dB and the car cannot be detected | Sensing is tested in LOS with blockage | [Sensing](docs/specs/sensing.md#effect-of-the-environment) |
| Inference for one user takes 10 mJ, and measuring 12 beams in place of 64 saves 2.3 mJ | Energy is only saved with a small model or with batches of users | [Energy budget](docs/system-budgets.md#energy-budget) |

## Benefit for the operator

Prediction lets the network measure beams less often while users keep a good beam. The gain in downlink rate is small. The larger savings are in uplink reports and device measurements: moving from a 40 ms to a 160 ms period frees 9.4% of the uplink symbols for 64 users on different beams, and cuts device measurements by 75%. Sensing is expected to help mainly when a beam is blocked.

These are upper limits that assume perfect prediction. [Operator benefits](docs/operator-benefits.md) gives the gain by distance and array, the costs, and the conditions in which conventional beam management is sufficient.

## Releases

![Release plan on a cumulative story point axis: first release 170 points, later releases 131 points](docs/images/release-roadmap.svg)

| Release | Objective | Effort | Decision that follows |
| --- | --- | ---: | --- |
| **v0.1** Trusted evaluation | Calculate the true best beam at `t + Δ` and score any policy | 37 SP | Is the simulator correct enough to compare policies? |
| **v0.2** Prediction from history | Find out how much RSRP history alone improves the beam choice | 89 SP | Which predictor and measurement period go into v1.0? |
| **v1.0** Secure sensing-aided beam | Show the gain from sensing and the cost of secrecy in one scenario | 52 SP | At which angle error and sensing period does sensing stop helping? |
| **v1.1** Open models | Find out whether pretraining beats the GRU | 21 SP | Keep the GRU or change the model? |
| **v2.0** Full sensing and security | Replace the sensing model with echoes and add active attacks | 110 SP | Which sites justify sensing? |
| **v3.0** Edge feasibility | Show whether decisions arrive in time | 21 SP | Is a field trial justified? |

Story points (SP) express relative effort. The [roadmap](docs/roadmap.md) lists each work item with its dependencies and completion test, and the [evaluation plan](docs/evaluation.md) gives the hypotheses, metrics, and graphs.

**To follow or join the work:** the configuration, the data records, the codebook, the radio functions, the simulated road and channel, the slot timing, the metrics, the conventional policies P0 and P0-SSB, the data sets for training, and three [forecasts without machine learning](src/secure_isac/predictors/README.md#results-on-validation-data) exist, with their tests. The GRU is built, but not fully trained yet ([run the tests](tests/README.md#run-the-tests)). The design is frozen, and the [review status](docs/review-status.md) lists known open points. One table shows the [status of all work](docs/roadmap.md#work-breakdown). The [C++ beam core](cpp/README.md) has the slot rules, the slot timer, and the GRU forecast. [P1](src/secure_isac/policies/README.md#first-results-of-the-closed-loop) runs in the closed loop with a forecast. The [messages of L1, L2, and L3](src/secure_isac/signalling/README.md) are written and read as bits in Python and C++: beam reports, DCI, MAC control elements, and RRC. A device can be set up for the beam procedures from the received RRC message alone. The messages inside the base station and between network units follow, and the simulation does not use the messages yet.

**Work items in progress or in review:** M1.4, M1.5, M1.7, M1.8, M1.9, M1.10, M1.11, M1.12, and M1.13.

**Known gaps:** the [findings](docs/review-status.md#findings-of-the-cross-check) F17, F30, F38, and F39 are open.

The [open-source models](docs/open-source-models.md) page lists the tools, datasets, and models considered, with their licences.

## Documentation

| Read this | To find |
| --- | --- |
| **Design** | |
| [Architecture](docs/architecture.md) | Design principles, components, decision rule, and threats |
| [Software architecture](docs/software-architecture.md) | Python and C++ parts, their functions, build, errors, and test levels |
| [Use cases and corner cases](docs/use-cases.md) | UC1 to UC9, and CC1 to CC19 with their expected reactions |
| [Sensing modes, beams, and antennas](docs/sensing-and-antennas.md) | Seven sensing modes, four beamforming modes, radio and carrier, antenna and CSI-RS ports, why 64 beams, and the role of SRS |
| [Beam prediction and beam ID selection](docs/beam-selection.md) | Flowcharts from measurement to beam switch, and a worked example |
| **Analysis** | |
| [System budgets and SINR evaluation](docs/system-budgets.md) | Link, sensing, secrecy, pointing, radio resource, and energy budgets, and SINR per beam ID |
| [Cross-layer design and mathematical model](docs/cross-layer-model.md) | Impact and equations for each layer, from channel to security |
| [End to end](docs/end-to-end.md) | One decision through all layers, layer services, and steps of the implementation (draft) |
| [Signalling and interface impact](docs/signalling.md) | Signals between all layers and the scheduler, interfaces, TDD pattern, and 3GPP uplink limits |
| [Scheduler deadlines and multi-user operation](docs/scheduler.md) | Deadlines T1 to T4, RRM algorithms, and timing profiles |
| [Uplink MU-MIMO with DDDSU](docs/uplink-mu-mimo.md) | Proposal: three device configurations, their rates, and the use of beam prediction |
| **Plan** | |
| [Implementation roadmap](docs/roadmap.md) | Releases, milestones, and risks, and **one table with the status of all work** |
| [Traceability](docs/traceability.md) | Links each hypothesis to its requirement, specification, work item, test, and graph |
| [AI safety and guardrails](docs/ai-safety.md) | What limits the model when it is wrong, late, or attacked |
| [Limitations](docs/limitations.md) | What the study cannot show, and how each limit affects the results |
| [Design review](docs/design-review.md) | Gaps for production quality, and the proposed order of work |
| [KPIs, counters, and events](docs/kpis.md) | Affected 3GPP counters, true and false decisions, and new KPIs (draft) |
| [Evaluation plan](docs/evaluation.md) | Operating region, hypotheses, method, metrics, and graphs |
| [Datasets and final testing](docs/datasets.md) | Own simulation, DeepMIMO, and DeepSense 6G, with fit, limits, and licences (draft) |
| [ML requirements](docs/ml-requirements.md) | Objectives, limits, and tests for the models |
| [Operator benefits](docs/operator-benefits.md) | Calculated gains, costs, and where to use which policy |
| [Vendors](docs/vendors.md) | Objectives, scope, and limits for each vendor role, and public vendor work |
| [Open-source models](docs/open-source-models.md) | Tools, datasets, predictor models, and three ways to start |
| [Research notes](docs/research-notes.md) | Prior work and open questions |
| **Specifications** | |
| [Implementation specifications](docs/specs/README.md) | Exact values for v1.0. If another page differs, the specifications apply to v1.0 |
| [Design baseline B1](docs/design-baseline.md) | What is frozen for v1.0, the choices made for it, and how a frozen page is changed |
| [Design decisions](docs/decisions/README.md) | Confirmed decisions with reasons |
| [Review status](docs/review-status.md) | What has been checked, what is approved, and known open points |

## Repository structure

The repository separates study specifications and supporting descriptions from runnable Python and C++ code. `tools/` holds the scripts of the [CI pipeline](tools/README.md).

```text
├── .github/workflows/            CI pipeline: validation, security, build, package, deployment
├── cpp/                          C++ beam-core and interface implementation
│   ├── include/                  Public C API headers
│   ├── measurements/             Latency and throughput tools
│   ├── runtime/                  Runtime support
│   ├── src/                      Beam core and signalling implementation
│   └── tests/                    C++ unit and interface tests
├── configs/                      Settings for each run
├── data/                         Generated and downloaded data, not in Git
├── docs/                         Design, analysis, and plan
│   ├── decisions/                Log of confirmed decisions
│   ├── images/                   Illustrations
│   ├── specs/                    Exact values for v1.0
│   ├── design-baseline.md        What is frozen, and how it is changed
│   └── review-status.md          What has been checked and approved
├── experiments/                  One experiment per hypothesis
├── reports/                      Graphs and text for each release
├── results/                      Output of each run, not in Git
├── src/
│   └── secure_isac/              Python package
│       ├── config.py             Reads and checks the settings
│       ├── records/              Data formats passed between the parts
│       ├── radio/                Codebook, link, SINR, secrecy, and energy
│       ├── timing/               Slots, TDD pattern, and deadlines
│       ├── scenarios/            Road, movement, channel, and eavesdropper
│       ├── observations/         Beam reports and sensing with errors
│       ├── trust/                Tracking and acceptance of sensing
│       ├── predictors/           Baselines, GRU, and later open models
│       ├── policies/             P0 to P3 beam selection
│       ├── signalling/           L1/L2/L3 beam signalling
│       ├── simulation/           Closed-loop and message-loop simulation
│       ├── studies/              Forecast, probability, and secrecy studies
│       ├── training/             Network training and trajectory sets
│       ├── native/               Python interface to the C++ beam core
│       └── evaluation/           Comparison with the true channel
├── tests/                        Unit, reference, and corner case tests
├── tools/
│   └── ci/                       Repository checks and website build
├── AGENTS.md                     Rules for AI coding agents
├── CONTRIBUTING.md               Way of working
├── LICENSE                       MIT
├── pyproject.toml                Python package, tests, and code style
├── requirements.txt              Exact versions of the packages used
└── README.md                     This page
```

Start with [src](src/README.md) for the code layout, [CONTRIBUTING](CONTRIBUTING.md) for the way of working, and [AGENTS](AGENTS.md) for the rules for AI coding agents.

## Disclaimer

This repository is a research and study design, shared for academic and technical discussion.

- **Research stage:** the architecture, hypotheses, and roadmap are proposals. Target values, package weights, and the worked beam-selection example are illustrative or proposed, and are not measured results.
- **Sources:** the references are a starting bibliography, first collected on 2027-01-01. Performance figures from vendors and papers are as reported by their authors and have not been reproduced here.
- **Standards:** 3GPP procedures are summarized for study purposes. The published specification for the relevant release is the authoritative source.
- **Third-party names:** companies, products, and models are mentioned for technical context only, which does not imply endorsement in either direction. Trademarks belong to their owners.
- **Security:** the secrecy and privacy methods are research topics under stated assumptions. They complement standard network security and do not replace it.

Corrections and suggestions are welcome through [GitHub issues](https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC/issues).

## Citation

If you use the architecture, roadmap, or evaluation method described here, please cite this repository:

> Rajib Ku. Dash, "AI-Driven Predictive Beamforming for Secure ISAC: Architecture and Study Design," GitHub repository, 2027. [Online]. Available: https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC

```bibtex
@misc{dash2027secureisac,
  author       = {Dash, Rajib Kumar},
  title        = {{AI-Driven Predictive Beamforming for Secure ISAC}: Architecture and Study Design},
  year         = {2027},
  howpublished = {GitHub repository},
  url          = {https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC},
  note         = {Accessed: YYYY-MM-DD}
}
```

This document changes over time, so include the access date or the commit hash of the version you used.

## License

This repository is released under the [MIT License](LICENSE). Copyright (c) 2026 Rajib Kumar Dash.

You may use, modify, and distribute its content, including commercially, provided that the copyright and license notice are kept. It is provided without warranty.

The license covers this repository only. The external models, datasets, tools, papers, and standards mentioned here remain under their own terms. See [Getting started with open-source models](docs/open-source-models.md#getting-started-with-open-source-models) for the license notes collected so far.

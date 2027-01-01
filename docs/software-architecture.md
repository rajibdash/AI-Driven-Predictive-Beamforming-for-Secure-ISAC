# Software architecture

[Back to the main README](../README.md)

**Contents**

- [Two languages, one behaviour](#two-languages-one-behaviour)
- [Structure](#structure)
- [Python interfaces](#python-interfaces)
- [C++ beam core](#c-beam-core)
- [One run](#one-run)
- [Errors](#errors)
- [Build and dependencies](#build-and-dependencies)
- [Test levels](#test-levels)

This page fixes how the code of v1.0 is divided, and how the parts call each other. Fields are defined in the [records](specs/records.md), and values in the other [specifications](specs/README.md). The [roadmap](roadmap.md#work-breakdown) shows which parts exist.

## Two languages, one behaviour

| | Python | C++ |
| --- | --- | --- |
| **Purpose** | Run the study: simulate, train, evaluate | Show that the decision can run as it would in a base station |
| **Contains** | All parts | Forecast check, model check, secrecy table, beam policy P0 to P3, deadline rule |
| **Does not contain** | – | Simulation, training, inference, or access to the true channel |
| **Result used for H1, H3, and H4** | Yes | No. It must give the same decisions |
| **Result used for timing** | No | Yes, from v3.0. Times measured earlier are reported without a claim |

The Python version is written first, from the specification. The C++ version is written from the same specification and compared with it. If they differ, the specification decides which one is wrong.

## Structure

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    CF["configs: YAML files"] --> RUN["Runner: one policy, condition, and seed"]
    RUN --> SC["scenarios: true positions and channel"]
    SC --> OB["observations: beam reports and sensed positions, with errors"]
    OB -->|Observation| TR["trust: track, accept, or mask sensing"]
    TR -->|Observation| PR["predictors: RSRP of 64 beams"]
    PR -->|BeamForecast| PO["policies: P0 to P3"]
    PO -->|BeamDecision| EV["evaluation: compare with the true channel"]
    SC -->|true channel| EV
    EV -->|Evaluation| RS["results: Parquet and YAML"]
    CPP["C++ beam core"] -.->|same input, same decision| PO
```

Only the runner connects the parts. `scenarios` and `evaluation` hold the true channel, and no arrow leads from them to `trust`, `predictors`, or `policies` except through `observations`. The [repository check](../tools/README.md) tests the imports.

## Python interfaces

Each part offers the functions below. Everything else in a part is internal. Settings are passed in as an input, as global variables are not allowed. For functions that are not built yet, the table lists the other inputs only.

| Part | Function | Returns |
| --- | --- | --- |
| `radio` | `beam_gain(array, u_h, u_v)` | Gain of 64 beams |
| | `path_sinr_db(array, aligned_constant_db, path_loss, u_h, u_v)` | SINR of 64 beams in dB |
| | `spectral_efficiency(sinr, carrier)` | bit/s/Hz |
| | `secrecy_table(eve, normals, limits)` | Lowest mean SINR, 64 beams × 59 deviations |
| `timing` | `slot_kind(carrier, slot)` | Downlink, special, or uplink |
| | `apply_slot(radio, measured_slot, policy, active)` | First slot with the new beam |
| | `is_late(carrier, policy, decided_slot, apply)` | `true` or `false` |
| `scenarios` | `make_trajectory(radio, scenario, seed)` | True positions, paths, and blockage at each 5 ms step |
| `observations` | `observe(trajectory, t_slot, period, rng)` | `Observation` |
| `trust` | `TrustGate.update(observation)` | `Observation` with accepted or masked sensing |
| `predictors` | `Predictor.forecast(observation)` | Two `BeamForecast`: next interval and reserve |
| `policies` | `Policy.decide(observation, forecasts, state)` | `BeamDecision` and the new state |
| `evaluation` | `evaluate(trajectory, decision)` | `Evaluation` |

**Rules for all functions**

1. Records are immutable. A part returns a new record and does not change its input.
2. State that lasts between decisions (track, active beams, model check) is an object owned by the runner. There are no global variables.
3. Random numbers come from a generator that is passed in. Each part has its own generator, derived from the trajectory seed and the name of the part. A change in one part then leaves the random values of the others unchanged, and all policies see the same channel and the same measurement errors.
4. All predictors have the same interface, so the Kalman filter, the GRU, and later open models can be exchanged by configuration.

## C++ beam core

The core is a library with a plain C interface. Python calls it through `ctypes`, which is part of the standard library, so no binding package is needed.

| Function | Input | Output | Called |
| --- | --- | --- | --- |
| Slot rules: `bc_slot_kind`, `bc_report_slot`, `bc_ack_slot`, `bc_uplink_data_slot`, `bc_use_slot`, `bc_derive_switch`, `bc_apply_slot` | Slot settings, slot number | Slot of the report, HARQ-ACK, uplink data, or beam change | Every beam change |
| `bc_is_late` | Slot settings, margin, slot of the decision, slot of the use | Late or not | Every decision |
| [Slot timer](../cpp/README.md#slot-timer): `bc_slot_timer_start`, `bc_slot_timer_wait`, `bc_slot_timer_tick`, `bc_slot_timer_finish` | Time now, state of the timer | Slot and frame number, missed slots, decision time, work over budget | Every slot |
| `bc_unwrap_slot` | Expected slot, frame and slot number of the PHY | Slot count | Every slot indication |
| `bc_gru_forecast`, `bc_gru_work_size` | Weights, report history, time to the forecast | 64 means, 64 deviations | Every forecast |
| `bc_beam_probability` | 64 means, 64 deviations, usable beams, normal values, calibration | Four best beams, Top-1 and Top-4 probabilities | Every forecast |
| `bc_check_forecast` | 64 means, 64 deviations, target slot, expected slot | Valid or not | Every forecast |
| `bc_model_check_update` | Normalized error, state of the window | New state: pass or fail | Every measurement |
| `bc_secrecy_table` | Eavesdropper SINR for 64 beams × 256 positions, 256 normal values, limits | 64 × 59 table | New eavesdropper position |
| `bc_decide` | Forecasts, last report, active beams, table, switches, limits, deadline | Beam ID, active beams, reason code, probabilities, outage | Every 20 ms |

The [messages between the layers](../src/secure_isac/signalling/README.md) are a second library, `beam_messages`, with an interface of its own (`cpp/include/beam_messages.h`). The beam core does not use it. The rules below apply to both, and a received message is checked in full before its values are used.

**Rules for the core**

1. Every function that is called during operation allocates no memory, takes no lock, reads no file or clock, and has a fixed upper number of steps. The current slot and the time are inputs.
2. It keeps no state of its own. Several users can be handled by several threads, each with its own state. The state of the slot timer belongs to the caller.
3. Random values for the Top-1 and Top-4 probabilities are an input. Python and C++ therefore use the same ones.
4. No exception leaves the library. Every function returns 0, or a negative error code.
5. Limits are an input, filled from the same YAML files. The core contains no value from a specification, except array sizes.

**Equal results** are required for 10,000 random inputs, and for one input on each side of every limit:

| Quantity | Allowed difference |
| --- | --- |
| Beam ID, active beams, reason code, allowed beams | None |
| Slots, late or not, slot timer | None |
| Bits and values of messages, and whether a message is refused | None |
| Mean and deviation of the GRU forecast | 0.01 dB |
| Entries of the secrecy table | 0.01 dB, and the same entries are "never" |
| Probabilities and outage | $`10^{-6}`$ |

An input closer to a limit than the allowed difference is left out of the random test, and counted.

## One run

| Step | At | Part |
| ---: | --- | --- |
| 1 | Start | Runner reads and checks the configuration, and records the Git commit |
| 2 | Start | `scenarios` creates the trajectory; `radio` creates the secrecy table for P3 |
| 3 | Every $`T_m`$ | `observations` adds a beam report |
| 4 | Every sensing update | `observations` adds sensed positions, and `trust` updates the tracks |
| 5 | Every 20 ms | `predictors` forecasts, `policies` decides, and `evaluation` compares |
| 6 | End | Records are checked and stored |

P0 decides only at step 3. For P1 to P3, a decision made without a new report uses the newest forecast input available.

## Errors

| Case | Reaction |
| --- | --- |
| Unknown or missing configuration value | The run stops before it starts |
| Record breaks a [check](specs/records.md#storage-and-checks) | The run stops and is marked as failed. It is not left out of the log |
| Forecast is invalid, late, or the model check fails | No error: the policy reacts with its [reason code](specs/policy.md#model-guardrails) |
| C++ function returns an error code | The run stops |

A wrong input to the policy is part of the study and is handled by it. A wrong program must stop.

## Build and dependencies

| Item | Choice |
| --- | --- |
| Python | 3.12, one package `secure_isac`, built from `pyproject.toml` |
| C++ | C++17, no external library, built with CMake 3.20 or later |
| Warnings | Treated as errors in C++. Tests also run with address and undefined-behaviour checks |
| Python packages | NumPy, PyArrow, PyYAML, and pytest. Exact versions are locked in M0.1. The GRU is trained in NumPy. PyTorch is decided again with the pretrained models of v1.1 ([D42](decisions/README.md)) |
| Without a C++ compiler | The Python package works. The tests that compare both are skipped, and CI always runs them |
| CI | Existing jobs, and one for C++: build, test, compare. CodeQL then also checks C++ |

## Test levels

| Level | Question | Folder |
| --- | --- | --- |
| **Unit** | Does one function give the value of its equation? | `tests/unit`, `cpp/tests` |
| **Reference** | Are the reference values of the specifications reproduced? | `tests/reference` |
| **Data** | Is there no future data, and no shared trajectory? | `tests/data_checks` |
| **Equal results** | Do Python and C++ decide the same? | `tests/equal_results` |
| **Corner cases** | Does the whole chain react as expected? | `tests/corner_cases` |

Unit, data, and equal-result tests run on every change. Reference tests use all trajectories only before a release, and fewer with a wider tolerance on every change.

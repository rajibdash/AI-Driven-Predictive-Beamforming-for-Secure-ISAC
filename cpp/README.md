# C++ beam core

**Status:** M0.8, M1.5, and M1.7 to M1.11. The slot rules, the deadline rule, the slot timer, the forward pass of the GRU, and the beam probability exist. Forecasts for many users run on several threads. The L1 and L2 messages are a library of their own (M1.8), which also writes and reads RRC messages (L3, M1.9), and sets up a device from them. It also holds the messages inside the base station, checks slot commands (M1.10), and holds the messages between network units with the ciphering state and the limits (M1.11). The [beam decision](#beam-decision) covers P0, P0-SSB, P1, and P2 (M1.7). P3 and the secrecy table follow in v1.0.

The core contains the parts that a base station must run on time. Its rules are in the [software architecture](../docs/software-architecture.md#c-beam-core). Python is still the reference: both languages must give equal results.

| Path | Content |
| --- | --- |
| `include/beam_core.h` | The C interface, with the meaning of each input |
| `src/beam_core/timing.cpp` | Slots of reports, HARQ-ACK, grants, and beam changes, and the deadline rule |
| `src/beam_core/slot_timer.cpp` | Start of each slot, missed slots, decision times, work budget, and frame numbers |
| `src/beam_core/gru.cpp` | GRU forecast of mean and deviation for 64 beam IDs |
| `src/beam_core/probability.cpp` | Top-1 and Top-4 probability, and their calibration |
| `src/beam_core/decide.cpp` | Beam decision of P0, P0-SSB, P1, and P2, with the state of each user |
| `src/beam_core/model_check.cpp` | Both guardrails of a model: valid forecast, and error within its stated deviation |
| `include/beam_messages.h` | The C interface of the messages |
| `src/messages/l1/beam_report.cpp`, `src/messages/l1/dci.cpp`, `src/messages/l2/mac.cpp` | [Beam report, DCI, and MAC control elements](../src/secure_isac/signalling/README.md), with all checks of received bits |
| `src/messages/l3/rrc.cpp`, `src/messages/l3/rrc_setup.cpp` | RRC messages, and the setup of a device |
| `src/messages/units/internal.cpp` | [Messages inside the base station](../src/secure_isac/signalling/README.md#messages-inside-the-base-station-m110), rules of a slot command, beam control, and echo samples |
| `src/messages/units/network.cpp` | [Ciphering state and limits](../src/secure_isac/signalling/README.md#messages-between-network-units-m111) in the decision path |
| `src/messages/bit_fields.hpp` | Bit fields and parity bits |
| `runtime/forecast_pool.hpp` | Forecasts for many users on several threads |
| `runtime/latest.hpp` | Passes the newest forecast between two threads without a lock |
| `runtime/slot_loop.cpp` | Real-time loop that uses all of these parts |
| `runtime/main_settings.hpp` | Main setting for programs without Python. A test compares it with `configs/` |
| `src/contract.hpp` | `BM_EXPECT`, which finds mistakes in our own code. Only in the sanitizer builds |
| `tests/` | Tests in C++ and C, in the same folders as the sources |
| `measurements/` | Time of the GRU, of a beam decision, and of the forecasts on several threads |

## Build and test

CMake 3.20 or later and a C++17 compiler are needed. From the root of the repository:

```text
cmake -S cpp -B build/cpp
cmake --build build/cpp
ctest --test-dir build/cpp
.venv/bin/pytest tests/equal_results
```

Add `-DBC_SANITIZE=ON` for address errors and undefined behaviour, or `-DBC_SANITIZE_THREAD=ON` for data races, each in its own build folder. CI runs all three builds.

## Many users on several threads

One cycle of 20 ms needs a forecast for each user. They do not depend on each other, so several threads share them:

```mermaid
flowchart TD
    A["Slot thread: start a cycle<br>one atomic write, no lock"] --> B["First worker: sort users<br>by time left"]
    B --> C["Each worker: take the next user"]
    C --> D{"Deadline passed?"}
    D -- No --> E["GRU forecast, then<br>Top-1 and Top-4 probability"]
    D -- Yes --> F["Skip: the older forecast<br>is used"]
    E --> G["Publish the result<br>for the slot thread"]
    G --> H{"Users left?"}
    F --> H
    H -- Yes --> C
    H -- No --> I["Worker is done"]
```

| Rule | Reason |
| --- | --- |
| The slot thread never waits. If the last cycle is still running, no new one starts | A slot lasts 125 µs, and a cycle many of them |
| The user with the least time left comes first | Rule of the [scheduler](../docs/scheduler.md#how-missed-deadlines-are-avoided) |
| All memory is reserved at the start, and each thread has its own work array | No allocation during operation, and no shared data between forecasts |
| An error stays with its user | One wrong input does not stop the others |

The tests require exactly the same numbers for 1, 2, and 4 threads as for single calls. The thread sanitizer checks for data races in CI.

**Measured** on the laptop below, while three trainings and other programs were running: median of 21 cycles, 160 ms period, 256 samples for the probability.

| Users | 1 thread | 2 threads | 4 threads | 8 threads |
| ---: | ---: | ---: | ---: | ---: |
| 64 | 10.6 ms | 5.6 ms | 3.0 ms | 1.7 ms |
| 256 | 49.9 ms | 22.8 ms | 12.7 ms | 6.4 ms |
| 576 | 97.8 ms | 49.1 ms | 29.6 ms | 17.1 ms |

The [scheduler page](../docs/scheduler.md#condition-for-several-users) plans 1.1 ms for 64 users, and 17 ms for a whole cycle. One thread is too slow for this (finding F30). Repeat with `build/cpp/measure_pool 8`, where 8 is the number of reports in the history.

## Beam decision

`bc_decide` chooses the beam of one user for the next 20 ms, with the rules of the [policy](../docs/specs/policy.md):

```mermaid
flowchart TD
    A["Check settings, input,<br>and state"] --> B{"P1 or P2, and<br>model in use?"}
    B -- No --> C["Rule of P0: strongest reported beam,<br>at least 1 dB better"]
    B -- Yes --> D{"Forecast ready before T2,<br>and valid?"}
    D -- Yes --> E["Newest forecast"]
    D -- No --> F["Reserve of the last decision,<br>reason LATE or INVALID"]
    E --> G["Order the next 8 active beams.<br>Best active beam at least 1 dB better?"]
    F --> G
    F -- No valid reserve --> H["Keep the beam"]
    G -- No --> H
    G -- Yes --> I{"Extended setting,<br>and forecast not sure?"}
    I -- No --> J["Change the beam<br>after 32 slots"]
    I -- Yes --> K["Return the measurement that is needed.<br>The second call completes the decision"]
```

| Property | How it is reached |
| --- | --- |
| The function never waits | If a measurement is needed, it returns with the state unchanged. The same call with the result completes the decision |
| A refused input changes nothing | The function works on a copy of the state, and writes it back at the end |
| Several threads | Each user has a state of its own, and the library has none. Tested with 16 users on 4 threads and the thread sanitizer |
| Equal to Python | 10,000 random decisions, both sides of each limit, and complete trajectories. Beams, reasons, slots, and states are equal, and probabilities agree within 1e-6 |

**Measured** on the laptop below while three trainings were running, with `build/cpp/measure_decision`: median of 20,000 decisions of P1.

| Setting | Median | 99% below |
| --- | ---: | ---: |
| Without probabilities, as in the slot loop | 4.1 µs | 6.0 µs |
| With the probabilities of 256 samples | 32.2 µs | 75.6 µs |

64 users therefore need about 0.26 ms without the probabilities, which is more than one slot. Their decisions must be spread over several slots, or over several threads.

## Slot timer

A slot lasts 125 µs at 120 kHz. At the start of each slot, the loop does the following:

```mermaid
flowchart TD
    A["Wait for the slot start<br>slot 0 + n × 125 µs"] --> B["Tick: slot number, frame,<br>D, S, or U, missed slots"]
    B --> C["Read the newest forecast<br>without waiting"]
    C --> D{"Forecast ready<br>before T2?"}
    D -- Yes --> E["bc_decide with<br>the new forecast"]
    D -- No, T2 passed --> F["bc_decide with the older<br>forecast, reason LATE"]
    D -- No, still time --> G["Check again in the next slot"]
    E --> H{"Decision time<br>every 160 slots?"}
    F --> H
    G --> H
    H -- Yes --> I["Ask the second thread<br>for a new forecast"]
    H -- No --> J["Finish: work within<br>105 µs?"]
    I --> J
    J --> A
```

| Rule | Reason |
| --- | --- |
| Each start is calculated from slot 0, not from the slot before | Delays do not add up |
| A missed slot is counted, and not repeated | Its radio time has passed. The timer continues with the current slot |
| A decision time in a missed slot is reported at the next tick | The forecast for this cycle is still requested |
| Work may take 105 µs | 125 µs without the reserve of 20 µs in the [scheduler plan](../docs/scheduler.md#timing-profile-of-the-mac-scheduler) |
| The time is an input of the core | Each case can be tested exactly, and the core reads no clock |

**In a base station, the PHY starts the slot.** Its slot indication has a system frame number, which starts again after 1,024 frames (10.24 s). `bc_unwrap_slot` turns it into the slot count. It is correct if the expected slot is less than 5.12 s away.

**In the simulation, slots are only counted.** The Python study does not run in real time, so its results do not depend on the speed of the computer. The timer does not change them.

## Measured on a laptop

Intel Mac with four cores and macOS, on 2027-01-02 (GRU: 2027-01-01), **while three trainings and other programs were running**. The values show what the program measures. They are not a result of the study, and do not say what a base station reaches.

| Quantity | Value |
| --- | --- |
| Slots that were started, in 5 s | 36,217 of 40,003. The other 3,786 were counted as missed |
| Start of a slot after its time | Median 3.8 µs, 99% below 89.1 µs |
| Decisions with a forecast on time | 242 of 246. The other 4 used the older forecast, or kept the beam |
| Beam decision in the slot loop | Median 7.1 µs, largest 18.3 µs |
| GRU forecast of one user, median | 0.13 ms at a 160 ms period, 0.26 ms at 80 ms, 0.52 ms at 40 ms, 1.03 ms at 20 ms |

A general operating system can stop a program at any time, so it cannot keep 125 µs in each slot. A base station uses reserved cores and a real-time system. The loop must be measured there in M5.

Repeat the measurement with `build/cpp/slot_loop 5` and `build/cpp/measure_gru`.

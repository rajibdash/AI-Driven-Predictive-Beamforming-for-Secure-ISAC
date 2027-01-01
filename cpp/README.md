# C++ beam core

**Status:** M0.8, M1.5, and M1.8 to M1.11. The slot rules, the deadline rule, the slot timer, the forward pass of the GRU, and the beam probability exist. Forecasts for many users run on several threads. The L1 and L2 messages are a library of their own (M1.8), which also writes and reads RRC messages (L3, M1.9), and sets up a device from them. It also holds the messages inside the base station, checks slot commands (M1.10), and holds the messages between network units with the ciphering state and the limits (M1.11). The beam decision follows in M1.7, and the secrecy table in v1.0.

The core contains the parts that a base station must run on time. Its rules are in the [software architecture](../docs/software-architecture.md#c-beam-core). Python is still the reference: both languages must give equal results.

| Path | Content |
| --- | --- |
| `include/beam_core.h` | The C interface, with the meaning of each input |
| `src/beam_core/timing.cpp` | Slots of reports, HARQ-ACK, grants, and beam changes, and the deadline rule |
| `src/beam_core/slot_timer.cpp` | Start of each slot, missed slots, decision times, work budget, and frame numbers |
| `src/beam_core/gru.cpp` | GRU forecast of mean and deviation for 64 beam IDs |
| `src/beam_core/probability.cpp` | Top-1 and Top-4 probability, and their calibration |
| `include/beam_messages.h` | The C interface of the messages |
| `src/messages/l1/beam_report.cpp`, `src/messages/l1/dci.cpp`, `src/messages/l2/mac.cpp` | [Beam report, DCI, and MAC control elements](../src/secure_isac/signalling/README.md), with all checks of received bits |
| `src/messages/l3/rrc.cpp`, `src/messages/l3/rrc_setup.cpp` | RRC messages, and the setup of a device |
| `src/messages/units/internal.cpp` | [Messages inside the base station](../src/secure_isac/signalling/README.md#messages-inside-the-base-station-m110), rules of a slot command, beam control, and echo samples |
| `src/messages/units/network.cpp` | [Ciphering state and limits](../src/secure_isac/signalling/README.md#messages-between-network-units-m111) in the decision path |
| `src/messages/bit_fields.hpp` | Bit fields and parity bits |
| `runtime/forecast_pool.hpp` | Forecasts for many users on several threads |
| `runtime/latest.hpp` | Passes the newest forecast between two threads without a lock |
| `runtime/slot_loop.cpp` | Real-time loop that uses all of these parts |
| `src/contract.hpp` | `BM_EXPECT`, which finds mistakes in our own code. Only in the sanitizer builds |
| `tests/` | Tests in C++ and C, in the same folders as the sources |
| `measurements/` | Time of the GRU, and of the forecasts on several threads |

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

## Slot timer

A slot lasts 125 µs at 120 kHz. At the start of each slot, the loop does the following:

```mermaid
flowchart TD
    A["Wait for the slot start<br>slot 0 + n × 125 µs"] --> B["Tick: slot number, frame,<br>D, S, or U, missed slots"]
    B --> C["Read the newest forecast<br>without waiting"]
    C --> D{"Forecast ready<br>before T2?"}
    D -- Yes --> E["Use the new forecast"]
    D -- No, T2 passed --> F["Use the older forecast<br>reason code LATE"]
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

Intel Mac with four cores and macOS, on 2027-01-01, **while three trainings and other programs were running**. The values show what the program measures. They are not a result of the study, and do not say what a base station reaches.

| Quantity | Value |
| --- | --- |
| Slots that were started, in 5 s | 31,257 of 40,000. The other 8,743 were counted as missed |
| Start of a slot after its time | Median 6.6 µs, 99% below 113.7 µs |
| Decisions with a forecast on time | 235 of 250. The other 15 used the older forecast |
| GRU forecast of one user, median | 0.13 ms at a 160 ms period, 0.26 ms at 80 ms, 0.52 ms at 40 ms, 1.03 ms at 20 ms |

A general operating system can stop a program at any time, so it cannot keep 125 µs in each slot. A base station uses reserved cores and a real-time system. The loop must be measured there in M5.

Repeat the measurement with `build/cpp/slot_loop 5` and `build/cpp/measure_gru`.

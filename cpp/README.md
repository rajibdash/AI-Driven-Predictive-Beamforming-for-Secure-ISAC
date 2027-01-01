# C++ beam core

**Status:** M0.8. The slot rules, the deadline rule, the slot timer, and the forward pass of the GRU exist. The beam decision follows in M1.7, and the secrecy table in v1.0.

The core contains the parts that a base station must run on time. Its rules are in the [software architecture](../docs/software-architecture.md#c-beam-core). Python is still the reference: both languages must give equal results.

| Path | Content |
| --- | --- |
| `include/beam_core.h` | The C interface, with the meaning of each input |
| `src/timing.cpp` | Slots of reports, HARQ-ACK, grants, and beam changes, and the deadline rule |
| `src/slot_timer.cpp` | Start of each slot, missed slots, decision times, work budget, and frame numbers |
| `src/gru.cpp` | GRU forecast of mean and deviation for 64 beam IDs |
| `runtime/latest.hpp` | Passes the newest forecast between two threads without a lock |
| `runtime/slot_loop.cpp` | Real-time loop that uses all of these parts |
| `tests/` | Tests in C++ and C, and the time measurement of the GRU |

## Build and test

CMake 3.20 or later and a C++17 compiler are needed. From the root of the repository:

```text
cmake -S cpp -B build/cpp
cmake --build build/cpp
ctest --test-dir build/cpp
.venv/bin/pytest tests/equal_results
```

Add `-DBC_SANITIZE=ON` for address errors and undefined behaviour, or `-DBC_SANITIZE_THREAD=ON` for data races, each in its own build folder. CI runs all three builds.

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

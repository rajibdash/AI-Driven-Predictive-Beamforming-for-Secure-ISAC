# Implementation specifications, v1.0

These files give the exact values needed to build the first release. The [main README](../../README.md) gives the overview, and the [architecture](../architecture.md) explains the design.

**Status:** part of [design baseline B1](../design-baseline.md), approved on 2027-01-01. A change needs a decision of the owner. Reference values come from a calculation, not from measurements.

| File | Defines |
| --- | --- |
| [codebook.md](codebook.md) | How each of the 64 beam IDs maps to a direction |
| [scenario.md](scenario.md) | Road, movement, channel, blockage, and eavesdropper |
| [measurement.md](measurement.md) | Which beams are measured, when, and how P0 works |
| [sensing.md](sensing.md) | Sensing signal, echo SINR classes, errors, and trust gate |
| [predictor.md](predictor.md) | Model input, output, loss, size, and training data |
| [policy.md](policy.md) | Beam selection, secrecy test, and fallback |
| [records.md](records.md) | Fields, types, units, and array shapes |

## Common constants

| Name | Value |
| --- | --- |
| Carrier, bandwidth | 28 GHz, 400 MHz (264 resource blocks) |
| Subcarrier spacing, slot | 120 kHz, 0.125 ms |
| TDD pattern | DDDSU, special slot with 10 downlink, 2 guard, and 2 uplink symbols |
| Downlink symbols | 83.2 per ms |
| Decision interval | 20 ms |
| Measurement period $`T_m`$ | 20, 40, 80, 160 ms |
| Simulation step | 5 ms |
| Spectral efficiency | $`\min(\log_2(1+\mathrm{SINR}),\ 7.4)`$ bit/s/Hz |
| Lowest usable SINR | −6.7 dB |
| Random seeds | 0 to 4 for training; trajectory number for scenarios |

**Primary condition (H1, H4):** 16 × 4 array, 120 km/h, 100 m, NLOS, $`T_m`$ = 160 ms.

**Blockage condition (H3):** the same in LOS, with one blockage per trajectory.

## Design decisions behind these values

The values were checked together before they were written down. This led to these changes in the design:

| Topic | Value | Reason |
| --- | --- | --- |
| **Switching margin** | 1 dB, earlier 3 dB | At 160 ms, a 3 dB margin raised P0 regret from 8.9% to 11.5% (calculated before D51). P1 would then miss its own target through the margin alone |
| **P0 regret, primary condition** | 8.5% | The [simple model](../evaluation.md#operating-region) gives 10.2%. This scenario uses a real road, search errors, report intervals, and the 1 dB margin |
| **Sensing signal** | 56 symbols spread over 8.75 ms, earlier 0.5 ms | A short burst cannot separate a passing car from static clutter for 59% of its path |
| **Secrecy target (H4)** | 5% outage where a secure beam exists; the remaining share reported separately | In about half of the positions no beam passes the test, so a 5% limit over all decisions cannot be met |
| **Secrecy test** | Eavesdropper with its own shadowing, and a 10 dB reflection allowance | Without the allowance, the real outage was 8% in beams accepted as secure |
| **Sensing test (H3)** | Regret during blockage in LOS, earlier interruption time in the primary condition | In NLOS the echo is too weak to detect. In LOS a blocked beam loses rate but is not interrupted |
| **Trust gate** | The truck counts as ambiguous only if it fits the user's track, and a hidden user is predicted for up to 1.5 s | The first rules rejected sensing just before and during every blockage in the same direction at 100 m |
| **Current sensing state** | Given to the model at decision time, and not only at beam measurements | Reduces the mean age of the data from 108 to 38 ms |
| **Rejected sensing** | P2 and P3 use the P1 model | Separately trained models would not give equal results |
| **Extra measurements** | No probing or search between measurements when the hypotheses are decided | A search every 20 ms costs as much as P0 at its shortest period |

Confirmed for v1.0: a straight road with a base station at 10 m height, and one fixed eavesdropper 5 m behind the user's lane.

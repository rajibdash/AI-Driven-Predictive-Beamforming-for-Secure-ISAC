# Implementation specifications, v1.0

These files give the exact values needed to build the first release. The [main README](../../README.md) gives the overview, and the [architecture](../architecture.md) explains the design.

**Status:** first version. The main design decisions are confirmed, and the detailed values are open for review. Reference values come from a calculation, not from measurements.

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

**Primary condition:** 16 × 4 array, 120 km/h, 100 m, NLOS, $`T_m`$ = 160 ms.

## Design decisions behind these values

The values were checked together before they were written down. This led to four changes in the design:

| Topic | Value | Reason |
| --- | --- | --- |
| **Switching margin** | 1 dB, earlier 3 dB | At 160 ms, a 3 dB margin raises P0 regret from 8.9% to 11.5%. P1 would then miss its own target through the margin alone |
| **P0 regret, primary condition** | 9.6% | The [simple model](../evaluation.md#operating-region) gives 10.2%. This scenario uses a real road, search errors, and the 1 dB margin |
| **Sensing signal** | 56 symbols spread over 8.75 ms, earlier 0.5 ms | A short burst cannot separate a passing car from static clutter for 59% of its path |
| **Secrecy target (H4)** | 5% outage where a secure beam exists; the remaining share reported separately | In 17% of positions no beam is secure, so a 5% limit over all decisions cannot be met by any policy |

Confirmed for v1.0: a straight road with a base station at 10 m height, and one fixed eavesdropper 5 m behind the user's lane.

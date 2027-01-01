# Beam measurement and the P0 baseline

## Measured beams

| Method | Round 1 | Round 2 | Symbols per period | Use |
| --- | --- | --- | ---: | --- |
| **Hierarchical** | 8 wide beams | 8 narrow beams under the best wide beam | 16 | Default for P0 to P3 |
| **Exhaustive** | 64 narrow beams | None | 64 | P0 comparison, and busy cells |

P1, P2, and P3 use **exactly the same measurements** as P0. They differ only in what they do with them, so the measurement overhead is equal. Probing and search between measurements are off in the main setting ([policy](policy.md#main-and-extended-setting)).

P0 switches if the strongest reported beam is at least 1 dB above its current beam. If its current beam is not in the report, it switches to the strongest reported beam.

Rounds start at 0, $`T_m`$, $`2T_m`$, and so on. Between measurements, P0 keeps its beam, and P1 to P3 make a new forecast every 20 ms.

## Measured value

| Step | Rule |
| --- | --- |
| Signal | RSRP per resource element = SINR − 113.0 dBm (noise power per resource element) |
| Error | Normal, 1 dB deviation, independent per beam and measurement |
| Range | −140 to −44 dBm |
| Strongest beam | Rounded to 1 dB |
| Other beams | Difference to the strongest, in 2 dB steps, up to 30 dB |
| Reported beams | 4 strongest per round. Unreported beams are marked as missing |
| Full-input variant | All measured beams are reported |

## Timing

Times are counted from the start of the narrow-beam measurement in slot 0:

| Event | P0 | P1 to P3 |
| --- | ---: | ---: |
| Report received | Slot 9 | Slot 9 |
| DCI sent | Slot 11 | Slot 21 |
| HARQ-ACK | Slot 14 | Slot 24 |
| New beam in use | Slot 17, **2.125 ms** | Slot 27, **3.375 ms** |

P0 needs no inference time, so it may switch earlier. The user receives no data in two downlink slots at each switch, and this loss is charged to every policy.

## Reference values for P0

Primary condition with measurement error and a 1 dB switching margin, without shadowing or blockage, 100 trajectories:

| $`T_m`$ | Regret, hierarchical | Net rate | Regret, exhaustive | Net rate |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 1.9% | **97.1%** | 0.8% | 95.4% |
| 40 ms | 2.5% | **97.1%** | 1.7% | **96.4%** |
| 80 ms | 4.3% | 95.5% | 3.5% | 95.6% |
| 160 ms | 9.6% | 90.3% | 8.9% | 90.6% |

Net rate includes the measurement symbols and regret, but not the pause at a switch. The simulator must reproduce regret within 0.5 points.

**Targets that follow for P1 at 160 ms:** regret of at most 4.8% for H1a, and at most 2.8% for H1b.

These values were calculated twice with separate programs, which agree within 0.3 points for hierarchical search.

## Reference values for blockage

Blockage condition: 100 m **LOS**, 120 km/h, 16 × 4, hierarchical search, 1,020 trajectories with one blockage each, without shadowing:

| $`T_m`$ | Regret during blockage | Regret over the whole path | Net rate |
| ---: | ---: | ---: | ---: |
| 20 ms | 4.2% | 0.9% | 98.1% |
| 40 ms | 4.8% | 1.0% | **98.5%** |
| 80 ms | 7.2% | 1.4% | 98.3% |
| 160 ms | 11.9% | 2.8% | 97.1% |

Regret during blockage counts the time in which the direct path is fully blocked. It is averaged per trajectory. The values at 160 ms have a 95% interval of ±0.8 points.

**What follows for H3:** sensing every 80 ms takes 0.84% of the downlink symbols. At equal measurement overhead, P2 must therefore lower the regret over the whole path by about 0.8 points against P1 to repay it. P0 loses only 2.8% in total, so this is a demanding test.

**Interruption time** is reported as a second measure. In LOS at 100 m, a blocked beam weakens but stays above −6.7 dB, so there is no interruption. At 100 m NLOS, the mean with P0 is 50 ms per trajectory at a 20 ms period and 89 ms at 160 ms. It counts the time in which the direct path is fully blocked, a beam above −6.7 dB exists, and the selected beam is below it.

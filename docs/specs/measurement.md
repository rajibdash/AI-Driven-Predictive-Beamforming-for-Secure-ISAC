# Beam measurement and the P0 baseline

## Measured beams

| Method | Round 1 | Round 2 | Symbols per period | Use |
| --- | --- | --- | ---: | --- |
| **Hierarchical** | 8 wide beams | 8 narrow beams under the best wide beam | 8 | Default for P0 to P3 |
| **Exhaustive** | 64 narrow beams | None | 64 | P0 comparison, and busy cells |

P1, P2, and P3 use **exactly the same measurements** as P0. They differ only in what they do with them, so the measurement overhead is equal. Probing and search between measurements are off in the main setting ([policy](policy.md#main-and-extended-setting)).

P0 switches if the strongest reported beam is at least 1 dB above its current beam. If its current beam is not in the report, it switches to the strongest reported beam.

Each trajectory has a random start of its measurements: a multiple of 20 ms, below $`T_m`$. Rounds follow every $`T_m`$ from there, and the start is equal for all policies. Both rounds of a hierarchical search see the channel at the same time. Between measurements, P0 keeps its beam, and P1 to P3 make a new forecast every 20 ms.

**Why round 1 costs no symbols (D53):** it falls on an SSB, which the base station sends every 20 ms in any case. Its [cost is stated](#cost-that-is-equal-for-all-policies) next to the net rate. An extra search between two SSBs sends the wide beams again, and takes 16 symbols.

## Measured value

| Step | Rule |
| --- | --- |
| Signal | RSRP per resource element = SINR − 113.0 dBm (noise power per resource element) |
| Error | Normal, 1 dB deviation, independent per beam and measurement |
| Range | −140 to −44 dBm |
| Strongest beam | The device sends the number of a 1 dB interval, such as −81 dBm up to −80 dBm |
| Other beams | The device sends the number of a 2 dB interval for the distance to the strongest beam: 0 dB up to 2 dB, 2 dB up to 4 dB, and so on. The last one means 30 dB or more |
| Value used by the base station | The middle of the interval: −80.5 dBm, and 1, 3, 5 dB below it. An interval without an end, such as 30 dB or more, counts as its known edge |
| Reported beams | 4 strongest per round. Unreported beams are marked as missing |
| Full-input variant | All measured beams are reported |

The intervals follow TS 38.133, Tables 10.1.6.1-1 and 10.1.6.1-2. Two beams less than 2 dB apart are reported as 1 dB apart, so the strongest reported beam always passes the margin of 1 dB. This helps P0: read at the lower edge, such beams would look equal, and P0 would stay on the weaker one.

## Timing

Times are counted from the start of the narrow-beam measurement in slot 0:

| Event | P0 | P1 to P3 |
| --- | ---: | ---: |
| Report received | Slot 9 | Slot 9 |
| DCI sent | Slot 12 | Slot 23 |
| HARQ-ACK | Slot 19 | Slot 29 |
| New beam in use | Slot 22, **2.75 ms** | Slot 32, **4.0 ms** |
| New beam in use, if it was not active | **27.5 ms** | **28.75 ms** |

The scheduler works two slots ahead, which is included. P0 needs no inference time, so it may switch earlier. The user receives no data in two downlink slots at each switch, and this loss is charged to every policy.

## Beams that can be used

A device can switch quickly only to a beam that it knows and that is active ([3GPP rules](../signalling.md#signalling-record)). This applies to all policies.

| Rule | Value |
| --- | --- |
| **Known beam** | Each narrow beam is linked to its wide SSB beam. It is known if the device reported this wide beam, or the narrow beam itself, within the last 1,280 ms |
| **Reports** | 4 wide beams in round 1, and 4 narrow beams in round 2 |
| **Active beams** | At most 8, including the current beam |
| **Active set of P0** | The current beam and its nearest neighbours in the same row, 8 in total |
| **Active set of P1 to P3** | The current beam and the known beams with the highest forecast mean. P3 takes beams that pass its secrecy test first |
| **Beam that is not active** | It is activated by MAC CE, which takes 24.75 ms longer than a switch by DCI: 3 ms after the ACK, up to 20 ms until the next SSB, and 2 ms of processing, in place of 0.25 ms |
| **Time of the change for P1 to P3** | A beam that is ordered in one decision can be used after 28.75 ms, and is therefore active two decisions, or 40 ms, later |
| **During activation** | The current beam or another active beam is used. A new measurement does not restart the activation |

**Interpretation:** TS 38.133 accepts a report on a signal that is linked (QCL) to the target beam. This study reads it as including the wide SSB beam. The further condition of at least −3 dB SNR is not modelled, and is the same for all policies.

**Why P1 to P3 differ from P0 here:** choosing the active beams is part of what a forecast can improve. In 491 simulated blockages, the 8 strongest beams 40 ms earlier always contained the best beam during the blockage. The 8 neighbours contained it in 60% (LOS) and 65% (NLOS) of cases. These values assume perfect knowledge of the channel at that time.

## Reference values for P0

Primary condition with measurement error and a 1 dB switching margin, without shadowing or blockage, 2,000 trajectories:

| $`T_m`$ | Regret, hierarchical | Net rate | Regret, exhaustive | Net rate |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 1.8% | **97.8%** | 0.6% | 95.5% |
| 40 ms | 2.2% | 97.6% | 1.1% | **97.0%** |
| 80 ms | 3.6% | 96.2% | 2.6% | 96.5% |
| 160 ms | 8.5% | 91.5% | 7.6% | 92.0% |

Net rate includes the measurement symbols and regret, but not the pause at a switch. The simulator must reproduce regret within 0.5 points.

**Targets that follow for P1 at 160 ms:** regret of at most 4.2% for H1a, and at most 2.1% for H1b.

A later switch, 2.75 ms in place of 2.125 ms after the measurement, and the limit of 8 active beams change these values by less than the tolerance.

These values were calculated twice with separate programs, which agree within 0.2 points. The second program uses only the specifications, and no code of this repository.

## Variant P0-SSB

The 8 wide SSB beams are sent every 20 ms in any case. A base station can use them between two measurements without extra downlink symbols. This variant shows what conventional beam management can reach at a long period:

| Item | Rule |
| --- | --- |
| Input | RSRP of the 8 wide beams every 20 ms, with the same measurement error |
| Switch | If another wide beam is reported at least 2 dB stronger than the wide beam of the current column pair |
| New beam | In the same row, the narrow beam of the new wide beam that is closest to the current beam |
| At each $`T_m`$ | Same rule as P0 |
| Delay | Same as P0 |
| Extra cost | One more beam report in the uplink every 20 ms. No downlink symbols |

Calculated with 2,000 trajectories each, and checked with the simulator (agreement within 0.2 points):

| $`T_m`$ | Primary condition: regret | Net rate | Blockage condition: regret during blockage | Net rate |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 1.8% | **97.8%** | 5.0% | 98.4% |
| 40 ms | 2.0% | **97.8%** | 5.3% | **98.6%** |
| 80 ms | 2.9% | 97.0% | 6.3% | 98.5% |
| 160 ms | 5.7% | 94.2% | 8.0% | 97.8% |

**Why the margin is 2 dB here (D52):** two different wide beams are always at least 1 dB apart in a report, so a margin of 1 dB could not prevent a switch that only noise causes. With 1 dB, the regret during blockage at 160 ms would be 10.5%.

P1 to P3 do not use these extra reports. [What this means for H1](../design-baseline.md#effect-on-h1) is part of the baseline.

## Cost that is equal for all policies

| Signal | Share of downlink symbols |
| --- | ---: |
| 8 SSB every 20 ms | 1.9% |
| TRS for 8 active beams | 0.2% to 1.9%, depending on its period |

Both are needed by every policy, so they do not change the order of the results. They are stated next to the net rate, and are not subtracted from it.

## Reference values for blockage

Blockage condition: 100 m **LOS**, 120 km/h, 16 × 4, hierarchical search, 2,000 trajectories with one blockage each, 8 active beams, without shadowing:

| $`T_m`$ | Regret during blockage | Regret over the whole path | Net rate |
| ---: | ---: | ---: | ---: |
| 20 ms | 5.0% | 1.1% | 98.4% |
| 40 ms | 5.5% | 1.2% | **98.6%** |
| 80 ms | 7.3% | 1.6% | 98.3% |
| 160 ms | 11.6% | 2.9% | 97.1% |

Regret during blockage counts the time in which the direct path is fully blocked. It is averaged per trajectory. The values at 160 ms have a 95% interval of ±0.5 points. Without the limit of 8 active beams, the regret during blockage at 160 ms would be 10.5%.

**What follows for H3:** sensing every 80 ms takes 0.84% of the downlink symbols. At equal measurement overhead, P2 must therefore lower the regret over the whole path by about 0.8 points against P1 to repay it. P0 loses only 2.9% in total, so this is a demanding test.

**Interruption time** is reported as a second measure. In LOS at 100 m, a blocked beam weakens but stays above −6.7 dB, so there is no interruption. At 100 m NLOS, the mean with P0, calculated before D51, is 66 ms per trajectory at a 20 ms period and 101 ms at 160 ms. It counts the time in which the direct path is fully blocked, a beam above −6.7 dB exists, and the selected beam is below it.

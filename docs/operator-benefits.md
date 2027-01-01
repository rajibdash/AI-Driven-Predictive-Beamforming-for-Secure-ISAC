# Operator benefits

[Back to the main README](../README.md)

**Contents**

- [Calculated gain](#calculated-gain)
- [What the operator gains](#what-the-operator-gains)
- [What it costs the operator](#what-it-costs-the-operator)
- [Where to use which policy](#where-to-use-which-policy)

**In short:** prediction lets the network measure beams less often while users keep a good beam. The benefit is largest with narrow beams, short distances, and many users. The gain in downlink rate is small, at most a few percent. The larger savings are in uplink reports and device measurements.

## Calculated gain

The values follow from the [operating region](evaluation.md#operating-region) and the [net rate equation](cross-layer-model.md#mac-scheduler-net-throughput). They assume **perfect prediction**, so they are upper limits. P0 always uses its best measurement period, and prediction uses 160 ms.

![Share of downlink rate that remains, against measurement period: P0 is best at 40 ms with 97.2 percent, and perfect prediction reaches 99.5 percent at 160 ms](images/operator-gain.svg)

| Distance, NLOS | Elements per row | Best P0 period | Highest downlink gain | With sensing every 80 ms | With sensing every 10 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 50 m | 16 | 40 ms | +3.5% | +2.6% | −3.5% |
| 50 m | 32 | 20 ms | +6.0% | +5.1% | −1.1% |
| 100 m | 16 | 40 ms | +2.4% | +1.6% | −4.5% |
| 100 m | 32 | 20 ms | +4.6% | +3.7% | −2.5% |
| 200 m | 16 | 80 ms | +1.7% | +0.9% | −5.1% |
| 200 m | 32 | 40 ms | +2.8% | +1.9% | −4.2% |

**Savings from a longer measurement period**, for 64 users on different beams:

| Measurement period | Downlink symbols for the sweep | Uplink symbols for reports | Reports per device and second |
| ---: | ---: | ---: | ---: |
| 20 ms | 3.85% | 25% | 50 |
| 40 ms | 1.92% | 12.5% | 25 |
| 80 ms | 0.96% | 6.3% | 12.5 |
| 160 ms | 0.48% | 3.1% | 6.25 |

Moving from 40 to 160 ms frees 9.4% of the uplink symbols and cuts device measurements by 75%. Users that share a beam can report together, so the uplink saving is smaller when beams are shared.

**Interruption after a blockage.** P0 notices a blocked beam at the next measurement, on average half a period later, and needs about 5 ms more to switch:

| Measurement period | Mean interruption with P0 | Share of time at 10 blockages per minute |
| ---: | ---: | ---: |
| 20 ms | 15 ms | 0.25% |
| 40 ms | 25 ms | 0.42% |
| 80 ms | 45 ms | 0.75% |
| 160 ms | 85 ms | 1.42% |

The [road scenario](specs/measurement.md#reference-values-for-p0) gives 66 ms at a 20 ms period and 101 ms at 160 ms at 100 m NLOS. It counts the time in which the direct path is fully blocked, a usable beam exists, and the selected beam is not usable.

In LOS at 100 m, the connection is not interrupted, but the rate falls. With a 160 ms period, P0 loses 13.1% of the rate [during a blockage](specs/measurement.md#reference-values-for-blockage).

Prediction can avoid these losses only if it sees the blockage coming, which RSRP history often cannot. This is where sensing is expected to help. It needs line of sight to the vehicles, so M3 tests it in LOS.

**Correction:** earlier versions of this document gave gains of up to 15%. They assumed a conventional beam that is 3 dB off 30% of the time. The model above does not support that for a 20 or 40 ms period, so those values have been withdrawn.

## What the operator gains

| Gain | In practical terms | Size or KPI | Evidence |
| --- | --- | --- | --- |
| **Less measurement** | More uplink capacity, and lower device effort | Up to 9.4% of uplink symbols for 64 users on different beams, against P0 at 40 ms | M1, M2 |
| **Narrow beams become practical** | 32 elements per row can be used for moving users | Up to 4.6% downlink rate at 100 m, 6.0% at 50 m | M1 |
| **Less loss during blockage** | The beam changes before the direct path is blocked | Up to 13.1% of the rate during a blockage in LOS, at a 160 ms period | M3 |
| **Added confidentiality** | Beams that expose a user are avoided, in addition to encryption | Secrecy outage at or below 5% where a secure beam exists | M4 |
| **Sensing as a service** | The same sites can supply target position and motion | Angle error against throughput given up | M3, M4 |
| **Lower rollout risk** | Conventional beam management takes over when prediction is unsure | Fallback rate, KPI change during fallback | M5 |

## What it costs the operator

| Cost | Calculated size | How to limit it |
| --- | --- | --- |
| Downlink symbols for dedicated sensing | 6.7% every 10 ms, 0.84% every 80 ms | Use a long sensing period, reuse SSB, CSI-RS, and data signals, or activate per user |
| Inference power | 0.5 W per user without batching, 0.008 W with 64 users per batch, at one decision every 20 ms | Batch users, and use the smallest sufficient model |
| Separate sensing receiver | 16 receive channels and a second 16 × 4 antenna per sector, with 110 dB isolation assumed. Price and power are not calculated | Limit sensing to selected sites |
| Model operation | Training data, monitoring, and rollback | Start with one site type |

## Where to use which policy

| Site or user condition | Suggested policy | Reason |
| --- | --- | --- |
| 8 elements per row, or distances of 200 m and more | P0 at 40 to 80 ms | Beams stay good, so there is little to gain |
| Moving users, 16 or more elements per row, up to 100 m | P1 at 160 ms | Beams age quickly, and motion can be predicted from history |
| The same, with frequent blockage | P2, activated per user | Sensing may see the blockage before RSRP does |
| Users needing added confidentiality | P3 | Secrecy limit applied to every beam ID |

These suggestions follow from the calculations and are to be confirmed in M1 to M4. The study reports the net gain with all overhead included:

```math
G_{\text{net}} = \frac{(1 - O_{\text{AI}})\, S_{\text{AI}}}{(1 - O_{\text{P0}})\, S_{\text{P0}}} - 1
```

$`O`$ is the share of resources used for beam measurement, feedback, and sensing, and $`S`$ is the achieved spectral efficiency.

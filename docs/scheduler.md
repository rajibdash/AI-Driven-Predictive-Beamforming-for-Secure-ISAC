# Scheduler deadlines and multi-user operation

[Back to the main README](../README.md)

**Contents**

- [The deadlines](#the-deadlines)
- [Condition for several users](#condition-for-several-users)
- [How missed deadlines are avoided](#how-missed-deadlines-are-avoided)
- [RRM algorithms in the scheduler](#rrm-algorithms-in-the-scheduler)
- [Timing profile of the MAC scheduler](#timing-profile-of-the-mac-scheduler)
- [Computing load](#computing-load)
- [Beam grouping across users](#beam-grouping-across-users)
- [What is measured](#what-is-measured)

The scheduler decides every slot, or every 0.125 ms. Inference takes about 1 ms, so the scheduler must **never wait for the predictor**. The predictor writes beam decisions into a table in advance, and the scheduler reads the newest valid entry.

## The deadlines

| ID | Deadline | Limit | If it is missed |
| --- | --- | --- | --- |
| **T1** | Slot decision | Every 0.125 ms, completed 2 slots (0.25 ms) before transmission | Not affected by inference, as it only reads the table |
| **T2** | Beam table entry for `t + Δ` | At least 1.0 ms before `t + Δ` | The previous forecast for the same time is used |
| **T3** | Beam indication (DCI) | At least 0.75 ms before `t + Δ` | Current beam is kept |
| **T4** | Current beam expires | When its predicted SINR falls below the limit, or it breaks the secrecy limit | Best active beam until the next measurement. P0 search only in the extended setting |

With DDDSU, the HARQ-ACK always falls in an uplink slot, so a new beam always starts in the third slot after one. The last DCI for it is sent six slots earlier, which gives T3. T2 adds the two slots of advance scheduling. An earlier DCI is possible and does not change the start of the beam.

Measurement, reporting, and alignment take up to 2.0 ms. The time left for inference and policy is therefore:

```math
T_{\text{window}} = \Delta - T_{\text{front}} - T_{\text{back}} = 20 - 2.0 - 1.0 = 17.0\ \text{ms}
```

## Condition for several users

With $`U`$ users, batches of $`U_b`$ = 64 users, and $`T_{\text{batch}}`$ = 1.1 ms for inference and policy, two conditions must hold for an update cycle $`T_{\text{cycle}}`$ = 20 ms:

```math
\left\lceil \frac{U}{U_b} \right\rceil T_{\text{batch}} \le T_{\text{window}},
\qquad
\frac{\lceil U/U_b \rceil\, T_{\text{batch}}}{T_{\text{cycle}}} \le 0.5
```

The second condition keeps half of the processor free for delays and other tasks. It allows 9 batches, or 576 users. The batch time is a planning value to be measured in M5.

| Users | Batches | Compute time | Processor use | Downlink symbols for per-user probing | Same, with one shared sweep |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1.1 ms | 5.5% | 0.6% | 3.8% |
| 16 | 1 | 1.1 ms | 5.5% | 2.4% | 3.8% |
| 64 | 1 | 1.1 ms | 5.5% | 8.2% | 3.8% |
| 256 | 4 | 4.4 ms | 22% | 31% | 3.8% |

Per-user probing assumes 8 shared beams plus, on average, 2 more symbols per user: 30% of users probe 4 beams, and 5% need a 16-beam search.

**Consequence:** with many users, radio resources run out before computing time does. Above 28 users, one shared sweep of all 64 beams costs less than probing for each user. In a busy cell, the benefit of prediction is therefore measuring **less often**, and not measuring fewer beams each time. The table uses a 20 ms period; at 160 ms, its two right-hand columns fall by a factor of eight.

## How missed deadlines are avoided

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 330, "padding": 10}}}%%
flowchart TB
    A["Step 1: Calculate slack of every user"] --> B["Step 2: Sort by least slack and form batches of 64"]
    B --> C["Step 3: Predict 20, 40, 80, and 160 ms ahead"]
    C --> D["Step 4: Apply secrecy, sensing, and switching limits"]
    D --> E["Step 5: Write beam table with validity time"]
    E --> F{{"Step 6: Entry for t + Δ ready at T2?"}}
    F -->|yes| G["Use new entry"]
    F -->|no| H{{"Older forecast still valid for t + Δ?"}}
    H -->|yes| I["Use older entry with larger MCS margin"]
    H -->|no| J["Keep best active beam until next measurement"]
    G --> K["Step 7: Scheduler groups users by beam ID"]
    I --> K
    J --> K
    K --> L["Step 8: Send DCI, then data"]
```

The slack of user $`u`$ is the time left before its beam must already have been replaced:

```math
s_u(t) = t_{\text{exp},u} - t - T_{\text{batch}} - T_{\text{back}}
```

$`t_{\text{exp},u}`$ is the time at which the current beam expires (T4). Users with the least slack are processed first.

1. **Separate timing.** The scheduler reads a table and never waits for inference.
2. **Forecasts in reserve.** Each run covers up to 160 ms and runs repeat every 20 ms, so a usable, less accurate entry normally exists even if several runs are late.
3. **Least slack first.** Fast users near the base station are served before slow or distant users.
4. **Adaptive update rate.** A user whose beam stays valid for 664 ms needs fewer updates than one at 166 ms.
5. **Load control.** When processor use passes 50%, the cell first reduces updates for slow users, then uses the GRU in place of a larger model, and then returns the remaining users to P0.
6. **Priority within a slot.** The order is synchronization and control, beam indications by least slack, retransmissions, probing and sensing, and then new data.

A deadline miss cannot be ruled out completely. The design limits how often it happens and what it costs, since a single late run only leads to an older forecast.

## RRM algorithms in the scheduler

The **scheduler** runs the radio resource management (RRM) algorithms in the MAC layer. It first **estimates** what each user can achieve in a future slot, and then **allocates** beam, resource blocks, MCS, and power. AI supplies only the forecast. The allocation follows fixed rules, so each decision can be traced.

![Scheduler: inputs, five estimation algorithms, six allocation algorithms, outputs, and an example resource grid for one DDDSU period](images/rrm-scheduler.svg)

**Estimation**

| ID | Algorithm | Input | Output | Effect of beam prediction |
| --- | --- | --- | --- | --- |
| **E1** | Beam SINR at the target slot | `BeamForecast`: RSRP, interference, deviation | SINR per user and beam ID | Replaces the last report, which may be 20 ms old |
| **E2** | Link adaptation offset | ACK and NACK | Offset $`\delta_{u,b}`$ | Kept per beam ID, as the error on beam 17 says little about beam 18 |
| **E3** | Achievable rate | E1, E2 | $`\hat R_{u,b}`$ per resource block | Includes forecast uncertainty |
| **E4** | Traffic demand | Downlink buffer, uplink buffer status report | Bytes waiting per user | None |
| **E5** | Uplink budget | SRS, power headroom report, path loss of the predicted beam | Largest number of resource blocks | Path loss is taken from the future beam |

**Allocation**

| ID | Algorithm | Rule | Output |
| --- | --- | --- | --- |
| **A1** | Reserve resources | SSB, control, beam indications, sensing, and probing come first | Symbols left for data |
| **A2** | Secrecy filter | Remove beam IDs with a secrecy outage above 5%, per user | Allowed user and beam pairs |
| **A3** | Beam and user group | Highest proportional-fair sum per slot | One beam ID and its users |
| **A4** | Resource blocks | Retransmissions first, then by proportional-fair metric, up to the demand from E4 | Resource blocks per user |
| **A5** | MCS | Highest MCS supported by the SINR from E1 and E2 | MCS and transport block size |
| **A6** | Uplink power | Resource blocks limited by E5, then a power command | Uplink grant and power command |

**Estimated SINR.** The [MCS rule](cross-layer-model.md#phy-from-rsrp-to-mcs) is extended with the offset learned from ACK and NACK:

```math
\gamma_{\text{MCS}} = \hat\gamma_{u,b}(t+\Delta) - z_\epsilon\,\sigma_\gamma + \delta_{u,b},
\qquad
\delta_{u,b} \leftarrow \delta_{u,b} + \begin{cases} s\,\dfrac{\epsilon}{1-\epsilon} & \text{ACK} \\ -s & \text{NACK} \end{cases}
```

With a 10% error target and a step $`s`$ of 1 dB, an ACK adds 0.11 dB and a NACK removes 1 dB. At 100 m NLOS, a forecast of 8.2 dB with 1 dB deviation and an offset of −0.5 dB gives 6.4 dB for MCS selection. After a beam switch, the offset stored for the new beam ID is used, or zero if there is none.

**Uplink resource blocks.** A device has fixed maximum power, so more resource blocks mean less power in each. From the SINR $`\gamma_{264}`$ over all 264 blocks, the limit for a target SINR is:

```math
M_{\max} = \left\lfloor 264 \cdot 10^{\left(\gamma_{264} - \gamma_{\text{target}}\right)/10} \right\rfloor
```

For a 10 dB target, a device at 100 m NLOS (4.2 dB) can use 69 blocks. At 200 m NLOS (−6.4 dB) it can use only 6. A misaligned beam that loses 3 dB halves both values.

**Example of beam and user choice.** User A is the vehicle of the [worked example](beam-selection.md#how-the-beam-id-is-chosen). The other values are illustrative:

| Beam ID | User: predicted rate / average rate | Proportional-fair sum | Outcome |
| ---: | --- | ---: | --- |
| 18 | A: 620 / 400, D: 540 / 600 | 2.45 | **Selected** |
| 19 | A: 680 / 400, D: 600 / 600 | 2.70 | Removed by A2: outage is 9% |
| 20 | C: 500 / 220 | 2.27 | Next slot, as its sum grows while it waits |

The secrecy limit lowers the sum from 2.70 to 2.45, or by 9%. This is the scheduler's view of the security cost measured in M4.

**Time scales.** Estimation and allocation must fit the slot budget below:

| Part of the slot budget | Plan | Algorithms |
| --- | ---: | --- |
| Downlink, 45 µs | 10 + 15 + 15 + 5 µs | Estimate (E1 to E3); filter and group (A2, A3); resource blocks (A4); MCS (A5) |
| Uplink, 30 µs | 6 + 8 + 12 + 4 µs | Estimate (E5); filter and group (A2, A3); resource blocks and power (A4, A6); MCS (A5) |

Reading E4 and the ACK results for E2 is part of the 10 µs input step. Slow parameters, such as fairness weights, the sensing share, the secrecy limit, and the number of admitted users, are set by the near-RT RIC or by configuration, and not in the slot.

| Release | RRM content |
| --- | --- |
| **v1.0**, one user | E1 to E3, A1, A2, and A5 |
| **v2.0**, several users | E4, E5, A3, A4, and A6 |
| **v3.0** | Measured time per algorithm, and load test |

## Timing profile of the MAC scheduler

The first profile shows one slot, and then 16 slots with a beam switch and an uplink grant:

![MAC scheduler profile: planned use of a 125 µs slot, and 16 slots showing prediction, scheduling, DCI, device processing, uplink, decoding, and the beam change](images/mac-scheduler-slots.svg)

| Scheduler task | Plan | Result |
| --- | ---: | --- |
| Read ACK, CSI, and buffer status | 10 µs | Current state of each user |
| Read beam table | 5 µs | Newest valid beam ID for the target slot |
| Downlink: group users by beam, allocate | 45 µs | Beam ID, resource blocks, and MCS per user |
| Uplink: grants and power control | 30 µs | Resource blocks, MCS, power command, and SRS request per user |
| Build DCI, send to PHY | 15 µs | Slot configuration |
| Reserve | 20 µs | Margin for delays |

The task times are planning values, to be measured in M5.

- **Uplink scheduling runs ahead.** The decision in slot 3 is for slot 5, and its uplink grant is for slot 9. The uplink scheduler must therefore use the beam forecast for slot 9, not the current beam.
- **Uplink power control** uses the command in the DCI. The steps are −1, 0, +1, and +3 dB when accumulated, so a large change after a beam switch needs several commands. The path loss of the predicted beam sets the starting power.
- **Pause at the switch.** The device applies the new beam in slot 12. The base station needs about two slots to decode the ACK, and schedules two slots ahead, so it can use the new beam with certainty from slot 15. The user is not scheduled in slots 12 and 13, which costs two downlink slots per switch. A missing ACK is ambiguous. If the DCI was lost, the device is still on the old beam. If only the ACK was lost, the device has already changed. The scheduler therefore sends the next DCI on the old beam and, without a reply, on the new one, before it starts P0.

The second profile covers a 20 ms cycle with 256 users in four batches:

![Scheduler and predictor cycle of 20 ms: four batches on time, and a late batch replaced by an older forecast](images/mac-scheduler-cycle.svg)

In the normal cycle, all entries are ready after 6.4 ms, more than 12 ms before T2. In the late case, batch B4 misses T2, and its 64 users use the forecast made one cycle earlier for the same time. The scheduler still makes all 160 slot decisions.

## Computing load

**In the slot, every 0.125 ms.** The scheduler only reads results, so its work grows slowly:

| Algorithm | Work per slot | 1 user | 64 users, 4 beams each |
| --- | --- | ---: | ---: |
| E1 to E3, rate per user and beam | Users × stored beams | 4 | 256 |
| A2, secrecy filter | One bit per user and beam | 4 | 256 |
| A3, beam and user group | One addition per user and beam, then the largest of 64 sums | 4 | 256 |
| A4, resource blocks | Resource block groups (17 of 16 blocks) × users on the beam | 17 | At most 1,088 |
| A5, MCS | One table lookup per user | 1 | At most 64 |

**Outside the slot, every 20 ms.** The secrecy test and the Top-1 probability draw 256 samples for each of 64 beams. This is 16,384 samples per user, and far more work than the slot itself. Measured with NumPy on a laptop processor, as an indication only:

| Method | 1 user | 64 users |
| --- | ---: | ---: |
| New samples, 64 beams, first version of the specification | 1.0 ms | 53 ms |
| Stored samples, 16 beams in the row of the road | 0.2 ms | 11 ms |
| **Plan in the timing budget** | **0.1 ms** | **0.1 ms per batch** |

**Consequence:** this method does not fit its time budget. The secrecy test therefore uses a [table calculated in advance](specs/policy.md#secrecy-test), with one comparison per beam. The Top-1 probability is not needed for the decision in the main setting, and is calculated afterwards.

**HARQ.** Data of slot 2 is acknowledged in slot 9 and can be repeated from slot 15, with two slots for decoding and two for scheduling. Up to 10 downlink slots are then waiting for an answer. This fits the 16 HARQ processes of Release 15. A repeated transmission after a beam switch uses the new beam.

## Beam grouping across users

An analog panel serves one beam ID at a time. The scheduler collects users with the same predicted beam ID, chooses the beam with the highest proportional-fair sum, and leaves each secrecy limit in force **per user**. A beam ID allowed for one user can be blocked for another, because their SINR and distance to the eavesdropper differ. Other users served on the same beam also receive the signal, so they are treated as possible eavesdroppers in M4.

## What is measured

| Measure | Proposed criterion | Package |
| --- | --- | --- |
| Share of T2 deadlines missed | At most 1% at the 50% processor limit | M5 |
| Share of decisions served by an older forecast | Reported against number of users | M5 |
| Additional regret caused by older forecasts | At most 0.5 dB SINR loss | M5 |
| Users supported per processor | Highest number that meets both conditions | M5 |
| Fairness and 5th percentile throughput | Compared with P0 for 1, 16, 64, and 256 users | M4, M5 |

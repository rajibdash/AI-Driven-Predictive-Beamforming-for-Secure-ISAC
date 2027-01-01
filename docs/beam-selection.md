# Beam prediction and beam ID selection

[Back to the main README](../README.md)

**Contents**

- [How beams are predicted](#how-beams-are-predicted)
- [From sensed target to beam ID](#from-sensed-target-to-beam-id)
- [How the beam ID is chosen](#how-the-beam-id-is-chosen)
- [Why transmission continues when no beam ID is secure](#why-transmission-continues-when-no-beam-id-is-secure)

This section shows how a beam ID gets from measurement to transmission. The codebook has $`N`$ beams, and each **beam ID** is the index of one fixed beam direction. The examples use $`N = 64`$.

**Stage A: predict and apply limits**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    S1["Step 1: Measure L1-RSRP of 8 to 16 beam IDs"] --> S2["Step 2: Add to RSRP history and tag age"]
    S2 --> S3["Step 3: Predict RSRP mean and deviation of 64 IDs at t + Δ"]
    SN["Trusted target angle from sensing, if available"] --> S3
    S3 --> S4["Step 4: Add interference forecast, get SINR and rate"]
    S4 --> S5["Step 5: Keep Top-4 IDs by expected rate"]
    S5 --> S6["Step 6: Remove IDs over the secrecy, sensing, or probing limit"]
    S6 --> D1{{"Allowed ID in Top-4?"}}
    D1 -->|yes| OK(["Allowed IDs: go to Stage B"])
    D1 -->|no| D2{{"Allowed ID among all 64?"}}
    D2 -->|yes| OK
    D2 -->|no| NO(["No allowed ID: go to Stage D"])
```

**Stage B: confirm the choice**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    IN(["Allowed IDs from Stage A"]) --> D3{{"Step 7: Top-1 probability at least 0.9?"}}
    D3 -->|yes| S9["Step 9: Select allowed ID with highest expected rate"]
    D3 -->|no| D4{{"Step 8: Top-K probability at least 0.9?"}}
    D4 -->|yes| PR["Probe the shortlisted IDs"]
    D4 -->|no| SW["Hierarchical search, 16 beams"]
    PR --> UP["Update RSRP and reapply limits"]
    SW --> UP
    UP --> D5{{"Any allowed ID?"}}
    D5 -->|yes| S9
    D5 -->|no| NO(["No allowed ID: go to Stage D"])
    S9 --> OK(["Selected ID: go to Stage C"])
```

**Stage C: switch in time**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    IN(["Selected ID"]) --> D6{{"Step 10: Current beam within limits?"}}
    D6 -->|yes| D7{{"RSRP gain at least 1 dB?"}}
    D7 -->|no| K1["Keep current beam ID"]
    D7 -->|yes| D8{{"Step 11: Time left for TCI and switching?"}}
    D6 -->|no| D8
    D8 -->|yes| S12["Step 12: Indicate TCI state, switch beam"]
    D8 -->|no| F2["Keep best active beam until next measurement"]
    K1 --> S13["Step 13: Record regret, secrecy margin, reason code"]
    S12 --> S13
    F2 --> S13
```

**Stage D: no allowed beam ID**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    NO(["No allowed ID from Stage A or B"]) --> F0{{"PDCP ciphering active?"}}
    F0 -->|yes| F1["Use P0 beam, count secrecy outage"]
    F0 -->|no| F3["Pause user data"]
    F1 --> S13["Step 13: Record regret, secrecy margin, reason code"]
    F3 --> S13
```

**Order in v1.0:** the [policy specification](specs/policy.md#steps-at-each-decision) applies the secrecy limit to all 64 beam IDs first, and checks the switching margin before the Top-1 and Top-4 probabilities. It applies to the first release. Probing and search (Step 8) are used only in its extended setting, and not when the hypotheses are decided. The flowcharts show the general design, which also includes limits on sensing and probing.

## How beams are predicted

Two kinds of prediction are combined. They follow the beam-management cases studied in [3GPP TR 38.843](https://www.3gpp.org/dynareport/38843.htm), where a measured set of beams (Set B) is used to predict a larger or different set (Set A).

| Prediction | Question answered | Input | Output |
| --- | --- | --- | --- |
| **Spatial** (BM-Case1) | How good are the beams that were not measured? | RSRP of a subset, such as 16 of 64 beams | Quality of all 64 beams now |
| **Temporal** (BM-Case2) | How good will each beam be when it is applied? | Recent history of those measurements | Quality of all 64 beams at `t + Δ` |
| **Sensing-aided** (this study) | Where will the target be, and is a path about to be blocked? | Target range, angle, velocity, and their age | Adjusted quality of all 64 beams at `t + Δ` |

The model predicts a **quality value for every beam ID**, not a single ID. This keeps good alternatives available when the strongest beam fails a security limit. Training labels are the true RSRP of every beam at `t + Δ`, and the loss rewards both accurate values and correct ranking of the best beams.

## From sensed target to beam ID

**Stage A: detect, track, and match the target**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    A["Step 1: Receive echoes of SSB, CSI-RS, or sensing symbols"] --> B["Step 2: Form range-Doppler-angle map, suppress clutter"]
    B --> C{{"Step 3: Target above CFAR threshold?"}}
    C -->|yes| D["Step 4: Estimate range, angle, radial speed, variances"]
    D --> E{{"Step 5: Fresh and consistent with track?"}}
    E -->|yes| F["Step 6: Update Kalman track"]
    F --> G{{"Step 7: Range matches timing advance, angle matches serving beam?"}}
    G -->|yes| OK(["Trusted track: go to Stage B"])
    C -->|no| X(["Use P1 with RSRP history only"])
    E -->|no| X
    G -->|no| X
```

**Stage B: convert the track to a beam ID**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 230, "padding": 10}}}%%
flowchart TB
    IN(["Trusted track from Stage A"]) --> H["Step 8: Project angle and variance to t + Δ"]
    H --> I{{"Step 9: Line of sight expected?"}}
    I -->|no| J["Pass track and blockage flag"]
    I -->|yes| K{{"Step 10: Angle error below a quarter beamwidth?"}}
    K -->|no| L["Pass track and variance"]
    K -->|yes| M["Step 11: Map angle to geometric beam ID"]
    J --> N["Step 12: P2 predicts RSRP of 64 beam IDs"]
    L --> N
    M --> N
```

- **Track (Steps 1 to 6):** estimate the target's angle and motion from several sensing updates. One Doppler measurement gives only radial speed, so the angular rate must come from tracking over time.
- **Associate (Step 7):** match the sensed target to the served user, using position and communication measurements. Without a confident match, sensing is not used for that user.
- **Project (Steps 8 to 10):** predict the angle at application time, $`\hat\theta(t+\Delta)`$, with its uncertainty.
- **Map (Step 11):** find the beam ID that points best in that direction:

```math
b_{\text{geo}} = \arg\max_{b \in \{1,\dots,N\}} \left| \mathbf{a}^{H}\!\left(\hat\theta(t+\Delta)\right) \mathbf{w}_b \right|^2
```

Here $`\mathbf{a}`$ is the array response and $`\mathbf{w}_b`$ is the beam with ID $`b`$. This works for a clear line of sight. With blockage or strong reflections the best beam may point elsewhere, so the angle and $`b_{\text{geo}}`$ are inputs to the predictor and never the final choice.

| Target case | Beam IDs selected | Used in |
| --- | --- | --- |
| The served user is also the sensed target, such as a connected vehicle | One ID serves both functions | M3, first scope |
| The sensed target is a separate object | A pair: communication ID and sensing ID, which share power and time | M4 extension |

## How the beam ID is chosen

The flowcharts above use these definitions. The numeric values are proposed and are tuned on validation data.

| Term | Definition | Proposed value |
| --- | --- | --- |
| **Top-1 probability** | Probability that the top allowed beam ID is the best allowed ID at `t + Δ`, from the forecast mean and deviation | Select directly at 0.9 or above |
| **Top-K probability** | Probability that the shortlist contains the best ID | Probe the shortlist at 0.9 or above, otherwise search |
| **Secrecy limit** | Secrecy outage $`P_{\text{out},b}`$ for each beam ID | At most 5% |
| **Switching margin** | Predicted RSRP gain required to leave a beam that is still allowed | 1 dB |
| **Secrecy infeasible** | No beam ID meets the limits, so physical-layer secrecy is not claimed for that interval | P0 beam with PDCP ciphering; counted as a secrecy outage |
| **Deadline missed** | Remaining time is shorter than TCI indication plus beam switching | Keep the best active beam until the next measurement; counted as a fallback, and as a secrecy outage if the current beam breaks the limit |

A current beam that breaks a limit is replaced even when the RSRP gain is below the margin.

## Why transmission continues when no beam ID is secure

When secrecy is infeasible, the policy transmits on the P0 beam with PDCP ciphering and does not stop. The reasons are:

1. **The two protections are independent.** Beam selection limits the eavesdropper's SINR. PDCP ciphering protects the data even when the eavesdropper receives the signal perfectly. Losing the first does not remove the second.
2. **Stopping creates a certain outage to avoid a possible one.** $`P_{\text{out},b}`$ above 5% means the secrecy target may be missed. Stopping reduces throughput to zero. At 758 Mbit/s, a 160 ms pause queues 15.2 MB.
3. **Stopping can prolong the problem.** Without transmission on the serving beam, the RSRP history ages and the next forecast becomes less certain. Echoes of the data signal are also lost for tracking.
4. **An attacker could exploit a stop rule.** Spoofed sensing that makes every beam appear insecure would become a denial-of-service attack.

**What ciphering does not protect:** beam IDs, transmission timing, signal strength, and target information carried by the echoes remain observable. The fallback therefore protects data content only, and sensing leakage is still measured during these intervals.

| Condition | Rule |
| --- | --- |
| Ciphering | PDCP user-plane ciphering must be active with a non-null algorithm. If it is not, the policy pauses user data. |
| Accounting | The interval counts as a secrecy outage, so P3 gains no secrecy credit from the fallback. |
| Return | The limits are checked again at every decision, and P3 resumes as soon as one beam ID is allowed. |
| Comparison | M4 also tests a rule that pauses user data, and reports throughput, delay, and secrecy outage for both. |

**Worked example** (illustrative numbers, `Δ` = 80 ms, secrecy outage limit 5%). A vehicle is moving from beam 17 towards beam 19:

| Beam ID | RSRP now | Predicted RSRP at `t + Δ` | Expected rate | Secrecy outage | Outcome |
| ---: | ---: | ---: | ---: | ---: | --- |
| 17 | −78 dBm | −88 dBm | 410 Mbps | 2% | Best now, but fading |
| 18 | −82 dBm | −81 dBm | 620 Mbps | 3% | **Selected by P3** |
| 19 | −86 dBm | −79 dBm | 680 Mbps | 9% | Highest rate, but breaks the secrecy limit |
| 20 | −91 dBm | −84 dBm | 540 Mbps | 4% | Allowed backup |

P0 stays on beam 17, because it is the strongest when measured. Its predicted RSRP is 7 dB below beam 18, so the 1 dB switching margin is met. P1 or P2 would choose beam 19 if their forecast matched this table. P3 chooses beam 18 and gives up 60 Mbps to meet the secrecy limit. The example shows three separate effects to measure: prediction gain, sensing gain, and security cost.

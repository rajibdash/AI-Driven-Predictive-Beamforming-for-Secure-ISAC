# Evaluation plan

[Back to the main README](../README.md)

**Contents**

- [Operating region](#operating-region)
- [Research questions and hypotheses](#research-questions-and-hypotheses)
- [Common experimental method](#common-experimental-method)
- [Evaluation steps](#evaluation-steps)
- [How performance is measured](#how-performance-is-measured)
- [Planned graphs](#planned-graphs)
- [Reference curves from the calculated model](#reference-curves-from-the-calculated-model)
- [How results lead to a conclusion](#how-results-lead-to-a-conclusion)

Compare P0 to P3 under the same channel, mobility, antenna, and resource assumptions.

## Operating region

The value of prediction depends on how often beams are measured. If P0 measures every 20 ms, movement alone costs it almost nothing. The loss appears when the measurement period $`T_m`$ grows:

![Mean regret of P0 against measurement period at 100 m NLOS, for 8, 16, and 32 elements per row](images/measurement-period.svg)

Just before the next measurement, the last one is $`T_m`$ old, plus the 4.0 ms of the decision path. A new beam must therefore be valid at least this long after the measurement:

```math
\Delta_{\max} = T_m + T_{\text{path}}, \qquad T_{\text{path}} = 4.0\ \text{ms}
```

Mean regret of P0 at 120 km/h in NLOS:

| Distance | Elements per row | 20 ms | 40 ms | 80 ms | 160 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 50 m | 16 | 0.6% | 2.0% | 7.0% | 23.2% |
| 50 m | 32 | 2.4% | 7.8% | 24.4% | 48.2% |
| 100 m | 16 | 0.3% | 0.9% | 3.1% | 10.2% |
| 100 m | 32 | 1.1% | 3.4% | 10.7% | 29.6% |
| 200 m | 16 | 0.0% | 0.3% | 1.2% | 4.1% |
| 200 m | 32 | 0.1% | 1.3% | 4.3% | 12.6% |

These values are calculated for a user moving across the beams, with one path and no noise or blockage. They show the trend. The [specified road scenario](specs/measurement.md#reference-values-for-p0) adds reflections, measurement errors, and search errors, and gives 8.5% for the primary condition.

| Role in the study | Conditions |
| --- | --- |
| **Primary condition** | 16 × 4 array, 120 km/h, 100 m NLOS, $`T_m`$ = 160 ms |
| **Blockage condition** | The same in LOS, with one blockage per trajectory |
| **Main region** | 16 or 32 elements per row, 25 to 100 m, $`T_m`$ of 80 and 160 ms, with and without blockage |
| **Control region** | 8 elements per row, 200 m, or $`T_m`$ = 20 ms, where little gain is expected |

**Fair baseline:** P0 runs at every measurement period, and P1 to P3 must also beat P0 **at its best period**. Comparing only at a long period would favour prediction, and comparing only at 20 ms would hide its benefit.

## Research questions and hypotheses

The weight shows how much each package contributes to the [working question](research-notes.md#working-question).

| Package | Research question | Hypothesis | Weight |
| --- | --- | --- | ---: |
| **M0** | Can beam decisions be evaluated consistently at their application time? | Method validation, no hypothesis | 15% |
| **M1** | How well can future beam quality be predicted from communication history? | H1: at a 160 ms period, P1 has at least 50% lower mean regret than P0 (H1a), and higher net throughput than P0 at its best period (H1b) | 20% |
| **M2** | Does pretraining improve prediction at equal latency? | H2: a pretrained open model has at least 10%, and at least 0.5 percentage points, lower mean regret than a GRU at a 160 ms period | 10% |
| **M3** | When does sensing improve beam ID selection? | H3: in LOS with blockage at a 160 ms period, P2 has at least 25% lower mean regret during blockage than P1, with no lower net throughput after sensing is charged | 25% |
| **M4** | What is the trade-off between secrecy, throughput, and sensing quality? | H4: where a secure beam exists, P3 keeps secrecy outage at or below 5%, with forecast error included, at no more than 10% throughput loss against P2 | 20% |
| **M5** | Can the selected method run within the beam-application deadline? | H5: the 99th percentile end-to-end time is shorter than the prediction horizon | 10% |

H1, H2, and H4 are decided in the [primary condition](#operating-region), and H3 in the blockage condition. No extra probing or search takes place between measurements in these tests ([reason](specs/policy.md#main-and-extended-setting)). H5 is decided on the named hardware. Other conditions are reported, but do not change the verdict. For H1, a 50% reduction means going from 9.6% to 4.8% regret, and H1b needs at most 2.8%. H1a shows that prediction works, and H1b that it is worth using. Both are also reported against the stronger reference [P0-SSB](specs/measurement.md#variant-p0-ssb), without changing the verdict.

For H4, some positions have no secure beam, for example when the eavesdropper is directly behind the user. With the [secrecy test of v1.0](specs/policy.md#how-secrecy-is-reported), this is calculated for about 54% of positions, so the outage cannot stay below 5% over all decisions. Three values are reported: the outage where P3 claims a secure beam (limit 5%), the share of time without a secure beam, and the total. A fallback to P0 with PDCP ciphering always counts as an outage in the total.

For H3, sensing needs line of sight. At 100 m NLOS the echo loses 41 dB, the car is not detected, and P2 equals P1. H4 is decided there, so it measures the cost of the secrecy limit alone. In the blockage condition, P0 has a regret of 13.1% during blockage at a 160 ms period ([reference values](specs/measurement.md#reference-values-for-blockage)).

The thresholds are effect sizes chosen for this study. They are fixed in [baseline B1](design-baseline.md), before any model is trained.

## Common experimental method

The primary measure is normalized beam regret, the share of rate lost by choosing beam $`\hat b`$ over the best beam at application time:

```math
\rho(t+\Delta) = \frac{\max_{b} R_b(t+\Delta) - R_{\hat b}(t+\Delta)}{\max_{b} R_b(t+\Delta)}
```

| Factor | Values |
| --- | --- |
| User speed | 30, 60, and 120 km/h |
| Measurement period $`T_m`$ | 20, 40, 80, and 160 ms; decisions every 20 ms in between |
| Prediction horizon `Δ` | Up to $`T_m`$ + 14 ms for the next interval, and $`T_m`$ + 34 ms for the reserve, as defined in the [predictor specification](specs/predictor.md#input); set by the sampling rate for measured data |
| Sensing period | 10, 20, 40, and 80 ms |
| Distance and propagation | 25, 50, 100, and 200 m; LOS, NLOS, and blockage |
| Array | 64 elements as 8 × 8, 16 × 4, and 32 × 2 |
| Sensing mode | A (base station monostatic) and D (uplink SRS) |
| Codebook and measured beams | 64 beams, with 8, 16, or 32 measured |
| P0 search method | Exhaustive sweep and hierarchical search, each at every measurement period |
| Predictor input | SRS measured at the base station, CSI-RS with a full measured set, and CSI-RS with a quantized four-beam report |
| Shortlist size K | 1, 2, 4, and 8 |
| Sensing quality | Angle error and measurement age, varied independently |
| Data split | Separate trajectories for training, validation, and test |
| Statistics | At least five training seeds; 95% confidence intervals from a paired bootstrap over test trajectories |

## Evaluation steps

**Stage A: prepare the data**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    A["Step 1: Fix array, link budget, speeds, and eavesdropper model"] --> B["Step 2: Generate user, target, and eavesdropper trajectories"]
    B --> C["Step 3: Compute true RSRP of 64 IDs and best ID at t + Δ"]
    C --> D["Step 4: Create inputs up to time t with quantization, noise, age"]
    D --> E["Step 5: Split by trajectory: train, validation, test"]
    E --> F{{"Step 6: Inputs newer than t, or shared trajectories?"}}
    F -->|yes| X(["Correct them: return to Step 4"])
    F -->|no| OK(["Valid data: go to Stage B"])
```

**Stage B: test the hypothesis**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    G["Step 7: Train P1 and P2 with five seeds"] --> H["Step 8: Run P0 to P3 on the same test trajectories"]
    H --> I["Step 9: Compute regret, secrecy, throughput, latency, energy"]
    I --> J["Step 10: Group by speed, horizon, distance, LOS; 95% intervals"]
    J --> K{{"Step 11: Threshold met with interval support?"}}
    K -->|no| N["Not supported: report conditions"]
    K -->|yes| L["Step 12: Mask, delay, or shuffle the tested input"]
    L --> M{{"Gain disappears?"}}
    M -->|yes| O["Supported for these conditions"]
    M -->|no| P["Gain has another cause"]
```

- **Vary:** mobility, prediction horizon, sensing and CSI quality and age, feedback or probing budget, and eavesdropper or attacker assumptions.
- **Split by trajectory or scenario:** random splits place neighbouring samples in both training and test data and inflate the results.
- **Ablate:** sensing inputs and security mechanisms separately.
- **Report uncertainty:** use several seeds and show results by speed and scenario as well as the average.
- **Fix the setup first:** select the channel model, dataset or testbed, and threat model before claiming a quantitative advantage.

## How performance is measured

Every metric is computed for each decision on unseen test trajectories, comparing the selected beam ID $`\hat b`$ with the best ID $`b^\star`$ at `t + Δ`. Here $`N_d`$ is the number of decisions.

| Metric | Calculation | Reported as |
| --- | --- | --- |
| **Beam regret** | $`\rho`$, as defined in the [experimental method](#common-experimental-method) | Mean and 95th percentile |
| **SINR loss** | $`\mathrm{SINR}_{b^\star} - \mathrm{SINR}_{\hat b}`$ in dB | Mean and distribution |
| **Top-K accuracy** | Share of decisions whose shortlist contains $`b^\star`$ | K = 1, 2, 4, 8 |
| **Forecast error** | $`\sqrt{\frac{1}{N_d}\sum(\hat\gamma - \gamma)^2}`$ for SINR in dB | By horizon |
| **Calibration** | Difference between stated Top-K probability and observed share | Mean over probability bins |
| **Regret during blockage** | $`\rho`$ over the time in which the direct path is fully blocked | Mean per trajectory |
| **Interruption time** | Time from the start of a blockage to the use of a working beam ID | Mean and 95th percentile in ms |
| **Beam failure** | Share of time with SINR below the lowest MCS threshold | Percent, and mean duration in ms |
| **Net throughput** | $`T_{\text{net}}`$, after beam measurement, sensing, and block errors | Mean and 5th percentile |
| **Secrecy outage** | Share of decisions with secrecy rate below $`r_{\min}`$ | [Three values](specs/policy.md#how-secrecy-is-reported): policy outage where a secure beam is claimed (limit 5%), share without a secure beam, and total including fallback intervals |
| **Sensing accuracy** | Root mean square error of range and angle for the base station | By distance and clutter level |
| **Sensing leakage** | The same error for the adversary, divided by the base station's error | Ratio; higher is better |
| **Latency** | Time from last measurement to beam use | Median and 99th percentile |
| **Energy efficiency** | Delivered bits divided by radio, sensing, and inference energy | Mbit per joule |

**Comparison method:** P0 to P3 run on the same trajectories with the same random seeds. Differences are calculated per trajectory, and the 95% interval comes from resampling trajectories, because samples within one trajectory are not independent.

## Planned graphs

Each graph answers one question. All show P0 to P3 in the same colours with 95% intervals, and state speed, distance, and propagation condition.

| ID | Graph | Horizontal axis | Vertical axis | What it decides | Package |
| --- | --- | --- | --- | --- | --- |
| **G1** | Regret against measurement period | $`T_m`$, 20 to 160 ms | Mean regret | How rarely beams can be measured | M1 |
| **G2** | Regret against speed | 30 to 120 km/h | Mean regret | The speed above which P1 beats P0 | M1 |
| **G3** | Top-K accuracy | K = 1 to 8 | Share containing best ID | Shortlist size K | M1 |
| **G4** | Net throughput against overhead | Share of symbols used for measurement | Net throughput | Whether prediction beats P0 at its best period | M1 |
| **G5** | Model comparison | Inference time | Mean regret | Which model is best within the time limit | M2 |
| **G6** | Calibration | Stated probability | Observed share | Whether the 0.9 rule can be trusted | M2 |
| **G7** | SINR distribution | SINR | Share of decisions below it | Behaviour at the cell edge and in beam collision | M3 |
| **G8** | Sensing benefit map | Sensing period | Angle error, with regret during blockage as colour | Where sensing repays its cost | M3 |
| **G9** | Blockage timeline | Time around blockage | SINR and selected beam ID, in two panels | Whether the switch happens before the drop | M3 |
| **G10** | Secrecy trade-off | Secrecy outage | Net throughput | Cost of each protection level | M4 |
| **G11** | Sensing and rate trade-off | Angle error | Net throughput, for several $`\alpha`$ | Best power split | M4 |
| **G12** | Delay breakdown | Stage of the decision path | Time | Which stage to shorten | M5 |
| **G13** | Energy efficiency | Users served per inference batch | Mbit per joule | Number of users needed to break even | M5 |
| **G14** | True and false switches | P0 to P3 | Decisions per minute, by class | Whether a policy switches correctly, or only more often | M1 |
| **G15** | Rate lost by cause | P0 to P3 | Regret in points, stacked by cause | Where the remaining loss comes from | M1, M4 |
| **G16** | Blockage warning | False alarms per minute | Share of blockages with a warning, and warning time | Whether sensing warns early enough | M3 |
| **G17** | Trust gate errors | Sensing angle error | False accept and false reject rate | At which error sensing becomes harmful | M3 |
| **G18** | Claimed against real secrecy | Predicted outage | Observed outage | Whether a secrecy claim can be trusted | M4 |
| **G19** | Net gain against P0 | Each gain and cost | Points of net throughput | Whether the effort is worthwhile | M4 |

G14 to G19 explain the results and do not decide a hypothesis. The classes behind them are defined in [KPIs and events](kpis.md#true-and-false-decisions).

## Reference curves from the calculated model

These curves come from the [mathematical model](cross-layer-model.md#mathematical-model-by-layer) and the [system budgets](system-budgets.md#system-budgets). They are **not** simulation or measurement results. They show what the simulated graphs should approach in simple cases, which makes errors in M0 and M1 easier to find.

**Reference for G1: when does an old beam start to cost rate?**

![Rate loss against time since the beam was chosen, for 8, 16, and 32 elements per row: 6, 26, and 92 percent at 160 ms](images/rate-loss-horizon.svg)

**Reading:** at 100 m NLOS, keeping the beam for 160 ms costs 6% with 8 elements per row, 26% with 16, and 92% with 32. An array with 8 elements leaves little for prediction to gain at this distance. Layouts with 16 and 32 elements per row are therefore the main test cases for H1, and the 8-element array is a control. The dashed line marks a 10% rate loss, or about 1 dB. The curve starts at the beam centre. The [operating region](#operating-region) averages over all positions and ages.

**Reference for G10: how close can an eavesdropper be?**

![Secrecy outage against eavesdropper angle, for 8, 16, and 32 elements per row, with the 5 percent limit](images/secrecy-outage-angle.svg)

**Reading:** the 5% limit is met when the eavesdropper is about 10° from the beam centre with 8 elements, 5° with 16, and 2.6° with 32. Inside that angle, the policy must choose another beam ID. The curves assume a perfect forecast. With a 3 dB forecast error at 100 m NLOS, the angles grow by about 1.3°, 0.6°, and 0.3°.

## How results lead to a conclusion

| Result | Conclusion |
| --- | --- |
| P1 is better than P0 in G1, but not in G4 | H1a is supported and H1b is not: prediction works, but measuring often is as good |
| P2 is better than P1 in G8 only with frequent blockage | Activate sensing only in those conditions |
| P2 gain remains when sensing is shuffled | The gain does not come from sensing |
| P3 in G10 loses more than 10% throughput at 5% secrecy outage | H4 is not supported for that condition |
| Late decisions in G12 exceed 1% | The model or the signalling path must be shortened |

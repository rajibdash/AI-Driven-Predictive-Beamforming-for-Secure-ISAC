# Architecture

[Back to the main README](../README.md)

**Contents**

- [Design principles](#design-principles)
- [System view](#system-view)
- [Components and interfaces](#components-and-interfaces)
- [Timing budget](#timing-budget)
- [Decision rule](#decision-rule)
- [Security architecture](#security-architecture)
- [Initial design decisions](#initial-design-decisions)

The design below is a proposal to build and test against. No component has been implemented in this repository yet.

## Design principles

Each principle follows from a property of predictive beamforming for secure ISAC at 28 GHz. The values come from the [system budgets](system-budgets.md#system-budgets) and the [mathematical model](cross-layer-model.md#mathematical-model-by-layer).

| Principle | Technical basis | Design rule | Tested in |
| --- | --- | --- | --- |
| **1. Predict averaged RSRP per beam ID, not instantaneous CSI** | At 120 km/h the channel phase changes within 0.14 ms, but at 100 m a beam stays valid for 664 ms with 8 elements and 166 ms with 32 | The predictor outputs the mean and deviation of L1-RSRP at `t + Δ`, for `Δ` up to the measurement period plus the decision path | M1 |
| **2. Forecast all 64 beam IDs, then select** | The strongest beam may fail the secrecy limit, as beam 19 does in the [worked example](beam-selection.md#how-the-beam-id-is-chosen) | The predictor never selects a beam. The policy ranks the 64 forecasts, applies the limits, and picks the best allowed ID | M1, M4 |
| **3. Use sensing only when it improves the beam decision** | Sensing with 56 symbols takes 6.7% of downlink symbols if repeated every 10 ms, and 0.84% every 80 ms. A 3° angle error costs 0.6 dB with 8 elements and 14.6 dB with 32 | Sensing enters the predictor only if it is fresh, consistent with the track, and matched to the user. A geometric beam ID also needs line of sight and an angle error below a quarter of the beamwidth | M3 |
| **4. Apply secrecy as a limit on each beam ID** | At 100 m NLOS, 5% secrecy outage at 1 bit/s/Hz requires the eavesdropper's mean SINR to be 8.5 dB below the user's with a perfect forecast, and 11.7 dB with a 3 dB forecast error | Beam IDs with $`P_{\text{out},b} > \epsilon`$ are removed before the rate is maximized, so a higher rate cannot compensate for lost secrecy | M4 |
| **5. Share power and beam direction between functions explicitly** | With $`\alpha = 0.8`$, a separate sensing stream towards the user limits user SINR to 6 dB. Sensing with the user's own signal avoids this. Illuminating a target that is also the eavesdropper raises its SINR | The data signal is reused for sensing when the user is the target. Otherwise $`\alpha`$ is chosen subject to the user SINR, sensing error, and secrecy limits together | M3, M4 |
| **6. Finish the decision before the beam is needed** | Measurement, transport, inference, policy, and switching must all fit within `Δ` | The policy checks the remaining time before TCI indication. If it is too short, the current beam is kept and the P0 search starts | M5 |
| **7. Compare methods at equal radio time and energy** | Hierarchical search needs only 16 measurements. Single-user inference at 10 mJ exceeds the 2.3 mJ saved by measuring 12 beams in place of 64 | Gains are reported as net throughput and delivered bits per joule, against P0 at its best measurement period | M1 to M5 |

All predictors, from the Kalman filter and GRU to Granite TTM and Chronos-2, receive the same `Observation` record, with no data newer than time `t`, and return the same `BeamForecast` record. Differences in regret can then be attributed to the predictor.

## System view

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    CH["Scenario: Sionna RT, DeepMIMO, or DeepSense 6G"]
    CH --> CM["L1-RSRP of 8 to 16 measured beams"]
    CH --> SE["Target range, angle, Doppler"]
    CM --> P1["Communication-only predictor"]
    CM --> P2["Sensing-aided predictor"]
    SE --> TG{{"Trust gate passed?"}}
    TG -->|no| P1
    TG -->|yes| P2
    P1 --> BF["Forecast: RSRP and deviation of 64 beam IDs at t + Δ"]
    P2 --> BF
    BF --> PO{{"Allowed beam ID before deadline?"}}
    PO -->|yes| BD["Selected beam ID"]
    PO -->|no| P0["Conventional NR beam management"]
    BD --> EV["Evaluate against the true channel at t + Δ"]
    P0 --> EV
```

## Components and interfaces

| Component | Responsibility | Input | Output |
| --- | --- | --- | --- |
| Scenario source | Produce channels, trajectories, and target states | Scene, speed, array, and codebook settings; seed | Time-stamped channels and ground truth |
| Observation layer | Build features as the network would see them, including noise, delay, and missing samples | Channels, sensing measurements | `Observation` |
| Trust gate | Accept or reject sensing input, and record why | `Observation` | `Observation` with sensing kept or masked |
| Predictor | Forecast the quality of each beam at `t + Δ` | `Observation`, horizon `Δ` | `BeamForecast` |
| Beam policy | Choose the beam or a small probing set under the configured limits | `BeamForecast`, security and resource limits | `BeamDecision` |
| Evaluator | Replay each decision against the true channel at `t + Δ` | `BeamDecision`, ground truth | Metrics by scenario, speed, and horizon |

The three records passed between components are:

| Record | Minimum fields |
| --- | --- |
| `Observation` | Timestamp, beam-measurement history, optional CSI, optional sensing state, age of each input, validity mask |
| `BeamForecast` | Target time, predicted RSRP for every beam ID, predicted interference level, uncertainty of each, model version, inference time |
| `BeamDecision` | Selected communication beam ID, optional sensing beam ID, Top-K shortlist, probing set, fallback level used, reason code, predicted secrecy margin |

## Timing budget

A forecast is only useful if it arrives before the beam has to be applied:

```math
\Delta \ge T_{\text{measure}} + T_{\text{transport}} + T_{\text{align}} + T_{\text{inference}} + T_{\text{policy}} + T_{\text{switch}}
```

![Beam decision timing: each delay from measurement to beam use, and the gain loss if the old beam is kept](images/beam-timing.svg)

The delays are listed under [signalling delay](signalling.md#signalling-delay-and-prediction-horizon). Measure every term and report the 95th or 99th percentile as well as the mean. Count a forecast that misses its deadline as a fallback, and keep it in the results.

## Decision rule

The policy selects from the candidate beams $`\mathcal{B}`$, using expected rate at application time and the limits set for the experiment:

```math
b^\star = \arg\max_{b \in \mathcal{B}} \; \mathbb{E}\left[R_b(t+\Delta)\right]
\quad \text{subject to} \quad
\Pr\left[R^{\text{sec}}_b < R_{\min}\right] \le \epsilon,\quad
E_{\text{sense}} \le E_{\max},\quad
C_{\text{probe}} \le C_{\max}
```

Here $`R^{\text{sec}}_b = \left[R_b - \max_e R_{e,b}\right]^+`$ is the secrecy rate against non-colluding eavesdroppers $`e`$, $`E_{\text{sense}}`$ is the sensing error, and $`C_{\text{probe}}`$ is the probing cost. Colluding eavesdroppers need a joint rate in place of the maximum. The eavesdropper channel is normally unknown, so state whether it is assumed known, bounded, or statistical. If no beam meets the limits, the policy uses the P0 beam with PDCP ciphering and counts the interval as a secrecy outage ([reasons](beam-selection.md#why-transmission-continues-when-no-beam-id-is-secure)).

## Security architecture

| Threat | Where it enters | Proposed control | What to measure |
| --- | --- | --- | --- |
| Passive or colluding eavesdropper | Radio channel | Secrecy limit in the beam policy; artificial noise as an optional extension | Secrecy rate and secrecy outage |
| Unauthorized inference about sensed targets | Sensing waveform, stored features, beam-choice logs | Share only the features needed, limit retention, restrict access | An adversary's estimation error for target position or presence |
| Spoofed or replayed sensing input | Observation layer | Age checks and consistency checks against communication measurements | Attack detection rate, false rejection rate, beam regret under attack |
| Jamming or sensing loss | Radio channel, sensing source | Fall back to communication-only prediction, then to conventional beam management | Outage and recovery time |
| Tampered data or model weights | Training pipeline | Pinned versions, checksums, and preference for `safetensors` over pickle files | Share of artifacts verified before loading |

## Initial design decisions

These are starting assumptions, open to change as evidence arrives.

| Decision | Proposed starting point | Reason |
| --- | --- | --- |
| Deployment | Vehicular, one base station, one served user who is also the sensed target | Strong mobility effect, and the closest match to prior work and public data |
| Prediction target | Per-beam RSRP or rate, then rank the beams | Supports regret and Top-K metrics, and suits forecasting models better than raw beam indices |
| Sensing input | Target range, angle, and velocity, before raw echoes | Easier to audit, and noise can be controlled |
| First eavesdropper | One passive, fixed eavesdropper 5 m behind the road, known to within 3 m | Simplest case that still tests the policy |
| Inference location | RAN edge | Keeps transport delay out of the critical path |
| Model order | Simple baselines first, foundation models later | A large model has to justify its latency and energy cost |

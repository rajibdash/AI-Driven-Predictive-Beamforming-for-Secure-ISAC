# Records

All times are integers in slots of 0.125 ms from the start of the trajectory. Arrays use 32-bit floats unless stated otherwise. Missing values are 0, with a mask of `false`, and never NaN. Every record has `schema_version` = `"1.0"`.

$`N`$ is the number of history steps, from 8 to 64.

## Observation

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id` | integer | | Equal to the scenario seed |
| `t_slot` | integer | slot | No input is newer than this |
| `period_slots` | integer | slot | 160, 320, 640, or 1280 |
| `rsrp_dbm` | `[N, 64]` | dBm | Quantized, oldest step first |
| `rsrp_mask` | boolean `[N, 64]` | | `true` if reported |
| `rsrp_slot` | integer `[N]` | slot | Time of each measurement |
| `current_beam` | integer | beam ID | 0 to 63 |
| `sensing_state` | `[2, 4]` | m, m/s | $`x, y, v_x, v_y`$ for user and truck, predicted to `t_slot` |
| `sensing_var` | `[2, 4]` | m², m²/s² | Variance of each value |
| `sensing_slot` | integer `[2]` | slot | Time of the last update |
| `sensing_valid` | boolean `[2]` | | Result of the trust gate |
| `sensing_reason` | text `[2]` | | `OK`, `HIDDEN` (still valid), or another code from [sensing.md](sensing.md) |

Sensing history is rebuilt from earlier records of the same trajectory.

## BeamForecast

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id` | integer | | |
| `created_slot` | integer | slot | `t_slot` of the input |
| `target_slot` | integer | slot | `created_slot` + 112, or + 272 for the reserve |
| `mean_dbm` | `[64]` | dBm | |
| `std_db` | `[64]` | dB | 0.5 to 15 |
| `model_id` | text | | Name, version, and training seed. Shows the P1 model if sensing was rejected |
| `inference_us` | integer | µs | Measured, or the planned 1000 |

Interference is not forecast in v1.0.

## BeamDecision

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id` | integer | | |
| `policy` | text | | `P0`, `P0-SSB`, `P1`, `P2`, or `P3` |
| `setting` | text | | `main` or `extended`, see [policy.md](policy.md#main-and-extended-setting) |
| `decided_slot` | integer | slot | |
| `apply_slot` | integer | slot | First slot with the chosen beam |
| `beam_id` | integer | beam ID | 0 to 63 |
| `active_beams` | integer `[8]` | beam ID | Beams that a DCI can select, current beam first; −1 if fewer |
| `allowed` | boolean `[64]` | | Result of the secrecy test; all `true` for P0 to P2 |
| `shortlist` | integer `[4]` | beam ID | Highest mean first; −1 if fewer than four are allowed |
| `symbols_used` | integer | symbols | Measurement and probing charged to this decision |
| `top1_prob`, `top4_prob` | number | | 0 to 1, after calibration |
| `secrecy_outage` | number | | Predicted for `beam_id`; 1 if the reason of P3 is `NOT_SECURE`, `MODEL_CHECK`, or `AI_OFF` |
| `data_sent` | boolean | | `false` if user data is paused |
| `blockage_warning_slot` | integer | slot | Predicted start of a blockage; −1 without a [warning](sensing.md#blockage-warning). For K5 and K6 |
| `reason` | text | | Code from [policy.md](policy.md) |

## Evaluation

The evaluator writes one record per decision, with the true channel. It is never an input to a predictor or policy. Values are averaged over the simulation steps of the 20 ms in which the beam is used.

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id`, `policy`, `setting`, `decided_slot` | | | Same as in `BeamDecision` |
| `best_beam` | integer | beam ID | True best beam in the middle of the interval |
| `rate`, `rate_best` | number | bit/s/Hz | Selected beam, and best beam at each step |
| `regret` | number | | 0 to 1 |
| `blocked_share` | number | | Share of steps with full blockage |
| `regret_blocked` | number | | Mean over steps with full blockage; 0 if there are none |
| `interrupted_ms` | number | ms | Definition in [measurement.md](measurement.md#reference-values-for-blockage) |
| `secure_claimed` | boolean | | `false` if the reason is `NOT_SECURE`, `MODEL_CHECK`, or `AI_OFF`; always `false` for P0 to P2 |
| `secrecy_outage_true` | number | | Outage probability with the true mean SINR of user and eavesdropper, before the accounting rule for a fallback |
| `symbols_used` | integer | symbols | Copied from `BeamDecision`, plus sensing symbols |
| `beam_before` | integer | beam ID | Beam in use just before this interval |
| `best_allowed_beam` | integer | beam ID | True best beam among `allowed`; −1 if none |
| `rate_best_allowed` | number | bit/s/Hz | Rate of that beam; 0 if none |
| `sinr_db` | `[4]` | dB | True SINR of the previous, chosen, best, and best allowed beam |
| `switch_class` | text | | `TRUE_SWITCH`, `WRONG_BEAM`, `MISSED_SWITCH`, `FALSE_SWITCH`, `TRUE_KEEP`, or `NO_ALLOWED` |
| `blockage_start_slot` | integer | slot | True start of the next full blockage; −1 if none follows |
| `sensing_correct` | boolean | | The sensing data of the user belongs to the user, with an angle error of at most 1.6°; `false` if there is none |
| `beam_usable` | boolean | | The device can use the chosen beam at once, see [finding F2](../review-status.md#findings-of-the-cross-check) |

The fields from `beam_before` on are needed for the [KPIs for true and false decisions](../kpis.md#true-and-false-decisions). They are evaluated in the middle of the interval.

## Storage and checks

Records are stored as Parquet files, with one file per policy, condition, and seed. The configuration is stored next to them as YAML, with the Git commit.

| Check | Rule |
| --- | --- |
| No future data | `rsrp_slot` and `sensing_slot` are at most `t_slot` |
| Time order | `created_slot` < `target_slot`, and `decided_slot` < `apply_slot` |
| Valid beam | `beam_id` is 0 to 63, and is allowed unless `reason` is `NOT_SECURE`, `LATE`, `INVALID`, `MODEL_CHECK`, or `AI_OFF` |
| No data leak | No `trajectory_id` appears in two data sets |
| Rejected sensing | If `sensing_valid` of the user is `false`, the forecasts of P2 and P3 equal that of P1 |
| Honest fallback | For P3, `NOT_SECURE`, `MODEL_CHECK`, and `AI_OFF` have `secrecy_outage` = 1 |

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
| `sensing_state` | `[2, 4]` | m, m/s | $`x, y, v_x, v_y`$ for user and truck |
| `sensing_var` | `[2, 4]` | m², m²/s² | Variance of each value |
| `sensing_slot` | integer `[2]` | slot | Time of the last update |
| `sensing_valid` | boolean `[2]` | | Result of the trust gate |
| `sensing_reason` | text `[2]` | | `OK`, or a code from [sensing.md](sensing.md) |

Sensing history is rebuilt from earlier records of the same trajectory.

## BeamForecast

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id` | integer | | |
| `created_slot` | integer | slot | `t_slot` of the input |
| `target_slot` | integer | slot | Time for which the forecast is valid |
| `mean_dbm` | `[64]` | dBm | |
| `std_db` | `[64]` | dB | 0.5 to 15 |
| `model_id` | text | | Name, version, and training seed |
| `inference_us` | integer | µs | Measured, or the planned 1000 |

Interference is not forecast in v1.0.

## BeamDecision

| Field | Type and shape | Unit | Notes |
| --- | --- | --- | --- |
| `trajectory_id` | integer | | |
| `policy` | text | | `P0`, `P1`, `P2`, or `P3` |
| `decided_slot` | integer | slot | |
| `apply_slot` | integer | slot | First slot with the chosen beam |
| `beam_id` | integer | beam ID | 0 to 63 |
| `allowed` | boolean `[64]` | | Result of the secrecy test; all `true` for P0 to P2 |
| `shortlist` | integer `[4]` | beam ID | Highest mean first; −1 if fewer than four are allowed |
| `symbols_used` | integer | symbols | Measurement and probing charged to this decision |
| `top1_prob`, `top4_prob` | number | | 0 to 1 |
| `secrecy_outage` | number | | Predicted for `beam_id`; 1 if `NOT_SECURE` |
| `data_sent` | boolean | | `false` if user data is paused |
| `reason` | text | | Code from [policy.md](policy.md) |

## Storage and checks

Records are stored as Parquet files, with one file per policy, condition, and seed. The configuration is stored next to them as YAML, with the Git commit.

| Check | Rule |
| --- | --- |
| No future data | `rsrp_slot` and `sensing_slot` are at most `t_slot` |
| Time order | `created_slot` < `target_slot`, and `decided_slot` < `apply_slot` |
| Valid beam | `beam_id` is 0 to 63, and is allowed unless `reason` is `NOT_SECURE` or `LATE` |
| No data leak | No `trajectory_id` appears in two data sets |
| Honest fallback | `NOT_SECURE` has `secrecy_outage` = 1 |

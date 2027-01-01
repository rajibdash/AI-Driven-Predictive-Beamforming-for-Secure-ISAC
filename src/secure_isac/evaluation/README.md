# Evaluation

**Status:** the [comparison](compare.py) of one decision, the [metrics](metrics.py), the [forecast quality](quality.py), and the [intervals](intervals.py) are built (M0.7).

Compares each decision with the true channel. This is the only part that sees both.

| | |
| --- | --- |
| **Input** | `BeamDecision` and true channel |
| **Output** | `Evaluation`, and metrics with 95% intervals |
| **Specification** | [records.md](../../../docs/specs/records.md#evaluation), [metrics](../../../docs/evaluation.md#how-performance-is-measured) |
| **Work items** | M0.7 |
| **Done when** | The single-path test matches the analytical result |

## Metrics of the evaluation plan

| Metric | Where | Still missing |
| --- | --- | --- |
| Regret, also during blockage; interruption time | `compare.py`, `metrics.per_trajectory` | |
| SINR loss, beam failure, throughput, energy efficiency | `metrics.py` | Energy of the device and of the sensing processing |
| Top-K accuracy, forecast error, calibration (ML12, ML13) | `quality.py` | |
| Secrecy outage, three values | `metrics.secrecy_summary` | True eavesdropper SINR (M4.1) |
| K1 to K4, K8, K9 | `metrics.py` | |
| K5 to K7: blockage warnings and trust gate | | M3.2, as no warning exists yet |
| K10: net gain | | M1.1 |
| Sensing accuracy | | M3.1 |
| Sensing leakage | | M4.10 |
| Latency | | M5.2 |

## Net rate

The rule was set by decision [D36](../../../docs/decisions/README.md):

| Item | Rule |
| --- | --- |
| **Decides H1b** | `metrics.net_rate`, with measurement symbols and regret, as in the [P0 reference values](../../../docs/specs/measurement.md#reference-values-for-p0) |
| **Block errors** | Reported separately, with `metrics.delivered_rate` |
| **Paused user data** | Counts as zero rate |
| **Pause at a switch** | Reported separately, with `metrics.switch_share`. The reference values do not include it |

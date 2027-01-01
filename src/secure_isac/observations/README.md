# Observations

**Status:** the [beam measurement](measurement.py) is built (M1.1): hierarchical and exhaustive search, SSB, error, and quantized reports. The [history](history.py) puts the reports of 1.28 s into an `Observation` (M1.2). Extra measurements between two searches are built for the extended setting (M1.5). Sensed positions follow in M3.1.

Turns the true channel into what the network can know: quantized beam reports and sensed positions with error, age, and loss.

| | |
| --- | --- |
| **Input** | True channel and positions |
| **Output** | `Observation` |
| **Specification** | [measurement.md](../../../docs/specs/measurement.md#measured-value), [sensing.md](../../../docs/specs/sensing.md#error-model-for-v10) |
| **Work items** | M3.1, and the measurement error for M1.1 |
| **Done when** | Error statistics match the configuration |

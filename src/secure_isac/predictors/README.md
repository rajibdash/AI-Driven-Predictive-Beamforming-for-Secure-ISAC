# Predictors

**Status:** the [model input](features.py) is built (M1.2), and is the same in training and operation. The predictors follow in M1.3 and M1.4.

Forecasts the RSRP of 64 beam IDs. All predictors have the same input and output, so that they can be exchanged.

| | |
| --- | --- |
| **Input** | `Observation` and target time |
| **Output** | `BeamForecast` |
| **Specification** | [predictor.md](../../../docs/specs/predictor.md) |
| **Work items** | M1.3, M1.4, M3.3; M2.1 and M2.2 in v1.1 |
| **Done when** | Training repeats from a fixed seed, calibration is reported, and P2 equals P1 without sensing |

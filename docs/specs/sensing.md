# Sensing

v1.0 does not simulate echoes. It generates positions of the user and the truck with the errors below. The signal design is fixed here, because it determines which errors are realistic.

## Signal

| Item | Value |
| --- | --- |
| Mode | A: the serving base station sends and receives |
| Symbols | 56 per update: 4 in each of 14 TDD periods |
| Observation time | 8.75 ms |
| Update period | 80 ms; 10, 20, and 40 ms compared |
| Cost | 0.84% of downlink symbols at 80 ms |
| Range resolution | 0.37 m |
| Radial speed resolution | 0.61 m/s |

**Why the symbols are spread out.** Moving targets are separated from buildings by their radial speed, which is the speed towards or away from the base station. A car that passes sideways has little of it:

| Observation time | Radial speed resolution | Part of the path where a car at 120 km/h is hidden in static clutter |
| ---: | ---: | ---: |
| 0.5 ms, all symbols together | 10.7 m/s | 59% |
| 8.75 ms, spread | 0.61 m/s | 3% |

The number of symbols is the same. With one group every 0.625 ms, speeds near multiples of 8.6 m/s look static. The position of the group therefore changes from period to period.

## Echo SINR classes at the base station

The value that counts is the echo SINR **after processing**, including leftover clutter and self-interference. It differs from the communication SINR of the user.

| Class | Echo SINR | Detected in one update | Angle error limit, 16 elements | Use by the predictor |
| --- | --- | ---: | ---: | --- |
| **Good** | 20 dB or more | 87% or more | 0.28° or better | Used directly |
| **Poor** | 13 to 20 dB | 52% to 87% | 0.28° to 0.63° | Used only with a confirmed track |
| **Bad** | Below 13 dB | Below 52% | Worse than 0.63° | Rejected, P1 is used |

Detection assumes a false alarm probability of $`10^{-6}`$ and a target whose reflection changes from update to update (Swerling 1):

```math
P_d = P_{fa}^{\,1/(1+\mathrm{SINR}_s)}
```

The angle limit is the [theoretical bound](../cross-layer-model.md#phy-from-rsrp-to-mcs). Real errors are larger. The class borders are a choice for this study, not a 3GPP definition.

## Effect of the environment

Calculated for a target at 100 m, with 110 dB isolation, clutter 10 dB above a car, and 40 dB clutter suppression:

| Condition | Main effect | Echo SINR | Class |
| --- | --- | ---: | --- |
| Car in clear view, moving | Leftover clutter is the limit | 30 dB | Good |
| The same in heavy rain, 50 mm/h | 1.8 dB loss over the two-way path | 30 dB | Good |
| Pedestrian, clear view | Reflects 10 dB less than a car | 20 dB | Good, at the border |
| Small drone against open sky | Reflects 30 dB less, little clutter | 24 dB | Good |
| Car, isolation only 70 dB | Own transmission covers the echo | 17 dB | Poor |
| Car behind foliage, 10 dB each way | Echo loses 20 dB, clutter stays | 10 dB | Bad |
| Small drone in front of buildings | Clutter is stronger than the echo | 0 dB | Bad |
| Car in NLOS at 100 m | Echo loses 41 dB over the two-way path, clutter stays | −11 dB | Bad |
| Car with no radial speed | Clutter cannot be suppressed | −10 dB | Bad |
| Car behind a truck, 20 dB each way | Echo loses 40 dB | −10 dB | Bad |

**Reading:** rain matters little at these distances. Clutter, blocked view, and sideways movement matter most. More transmit power does not help in those cases, because the clutter grows with it.

Not included: water on the antenna cover, echoes from the rain itself, moving leaves, and other radar or 5G sources. Foliage and blockage losses are assumed values.

## Error model for v1.0

Each update gives one record for the user and one for the truck:

| Quantity | Nominal | Values compared |
| --- | ---: | --- |
| Angle error, deviation | 0.5° | 0.1°, 0.25°, 0.5°, 1°, 2° |
| Range error, deviation | 0.2 m | Fixed |
| Radial speed error, deviation | 0.5 m/s | Fixed |
| Detection probability | 0.95 | 0.5, 0.87, 0.95 |
| Wrong target matched to the user | 2% of updates | 0%, 2%, 10% |
| Age at the time of the forecast | 10 ms, plus the time since the update | Plus 0, 20, and 80 ms |

Errors are normal and independent between updates. Updates in which the radial speed is below 0.61 m/s are lost. The truck hides the user during full blockage, so only the truck is then seen.

**In NLOS, no update is generated**, because the echo is too weak to be detected. Sensing is then masked, and P2 gives the same result as P1. H3 is therefore tested in LOS.

## Tracking and trust gate

A Kalman filter tracks $`(x, y, v_x, v_y)`$ for each object, with an acceleration deviation of 1 m/s². Sensing is accepted only if **all** tests pass:

| Test | Limit | Reason code if it fails |
| --- | --- | --- |
| Age of the last update | 200 ms | `SENSING_OLD` |
| Distance to the track, squared and normalized, for range and angle | 9.2 (99%) | `SENSING_INCONSISTENT` |
| Range against timing advance | 10 m | `TARGET_MISMATCH` |
| Angle against the serving beam | 1.5 beamwidths; skipped while blockage is predicted | `TARGET_MISMATCH` |
| Second target within the same limits | None | `TARGET_AMBIGUOUS` |

If a test fails, all sensing inputs are masked and the output equals that of P1.

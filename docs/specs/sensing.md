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
| Age of the last update | 200 ms; 1.5 s while the user is hidden, see below | `SENSING_OLD` |
| Distance to the track, squared and normalized, for range and angle | 9.2 (99%) | `SENSING_INCONSISTENT` |
| Range against timing advance | 25 m | `TARGET_MISMATCH` |
| Angle against the serving beam | 1.5 beamwidths; skipped while blockage is predicted | `TARGET_MISMATCH` |
| Second target that also fits the user's track, with a squared distance of at most 9.2 | None | `TARGET_AMBIGUOUS` |

**Result of the tests:** if the user's track fails, all sensing is rejected, and P2 and P3 use the P1 model. Their output is then identical to that of P1. If only the truck's track fails, its values are masked and the P2 model is used.

**Timing advance limit.** The timing error of a device may reach 3.5 · 64 $`T_c`$, which is 17 m in range (TS 38.133, Table 7.1.2-1). One timing advance step adds up to 5 m.

**Truck next to the user.** The truck comes close to the user before every blockage, so its distance alone must not cause a rejection. At 100 m, just before the shadow reaches the user, its squared distance to the user's track is about 100, far above the limit of 9.2. This holds for the nominal angle error of 0.5°. With the largest error compared, 2°, the truck can still be ambiguous for a short time while both are at the same range.

**Hidden user.** During a blockage, no update of the user arrives. Its track is predicted for up to 1.5 s, with reason code `HIDDEN`, if both conditions hold:

- The truck's track is valid and closer to the base station.
- The predicted azimuth of the user lies behind the truck, taken as 12 m long, within two standard deviations.

The consistency, timing advance, and angle tests need an update, so they are skipped during this time. After 1.23 s, the longest blockage in the blockage condition, the position error along the road is about 0.8 m, or 0.45° at 100 m.

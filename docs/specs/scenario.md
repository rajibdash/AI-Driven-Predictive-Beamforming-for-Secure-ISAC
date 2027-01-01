# Scenario

## Road and movement

| Item | Value |
| --- | --- |
| Base station | $`(0, 0)`$, 10 m high |
| Road | Straight, parallel to the panel |
| User distance $`d`$ | 25, 50, 100, 200 m, measured at the closest point |
| User height, speed | 1.5 m; 30, 60, 120 km/h |
| Speed variation | Acceleration with 1 m/s² deviation, correlated over 2 s |
| Evaluated path | Azimuth from −30° to +30°. At 100 m this is 115 m, or 3.5 s at 120 km/h |
| Lead-in | 1.28 s before the evaluated path, used only as history |

## Channel

RSRP is the average over the 400 MHz band, so the powers of the paths are added without phase:

```math
\mathrm{SINR}_b = \sum_{l} 10^{\left(K - PL_l\right)/10}\, g_b(u_l), \qquad K = 132.0\ \text{dB}
```

$`K`$ is set so that an aligned beam gives 8.2 dB at 100 m NLOS, as in the [link budget](../system-budgets.md#communication-link-budget). Path losses follow TR 38.901 urban micro:

| State | Path loss in dB, distance $`r`$ in m | Shadowing deviation | Correlation distance |
| --- | --- | ---: | ---: |
| LOS | $`32.4 + 21\log_{10} r + 20\log_{10} 28`$ | 4 dB | 10 m |
| NLOS | $`22.4 + 35.3\log_{10} r + 21.3\log_{10} 28`$, at least the LOS value | 7.8 dB | 13 m |

| Path | Geometry | Extra loss |
| --- | --- | --- |
| **Direct** | Straight line | None |
| **Two reflections** | Side walls at $`x = \pm 0.8 d`$, mirrored user | LOS loss at the reflected length, plus 6 dB |
| **Four scatterers** | Fixed per trajectory: $`x`$ within ±0.8 $`d`$, $`y`$ from $`d-5`$ to $`d+15`$ m | LOS loss at the total length, plus a normal value with mean 10 and deviation 4 dB |

In NLOS, the reflections and scatterers also receive the difference between NLOS and LOS loss at distance $`d`$. Shadowing is common to all paths and beams. Interference from other cells is left out, as it changes SINR by less than 0.1 dB on average.

**Limit of this model:** the strongest path in NLOS still comes from the user's direction. This favours tracking methods. Ray tracing in v2.0 removes this simplification.

## Blockage

| Item | Value |
| --- | --- |
| Blocker | Truck, 12 m long and 4 m high, one lane (4 m) closer to the base station |
| Speed | 80 km/h, same or opposite direction with equal probability |
| Start | Uniform between 30% and 70% of the evaluated path |
| Shadow length | 12.5 m |
| Duration at 120 km/h | 1.1 s in the same direction, 0.22 s in the opposite direction |
| Loss | 20 dB on the direct path, with a 30 ms linear rise and fall |

Under full blockage at $`x`$ = 20 m in the primary condition, the best beam changes from ID 25 (now −12.2 dB) to ID 30 (−3.2 dB) through the side wall. A working alternative therefore exists.

## Eavesdropper

| Item | Value |
| --- | --- |
| Number, type | One, passive, fixed |
| Position | 5 m behind the user's lane, $`x`$ uniform over the evaluated path |
| Receiver | Same gain and noise figure as the user |
| Channel | Same LOS or NLOS state, with Rayleigh fading per decision |
| Known to the policy | Position with a normal error of 3 m along the road, and the mean path loss |

## Trajectories

| Set | Number | Seeds |
| --- | ---: | --- |
| Training | 100 per condition, 4,800 in total | 0 to 4,799 |
| Validation | 20 per condition, 960 in total | 100,000 and up |
| Test, all conditions | 50 per condition, 2,400 in total | 200,000 and up |
| Test, primary condition with and without blockage | 1,000 each | 300,000 and up |

The 48 conditions combine 4 distances, 3 speeds, LOS or NLOS, and blockage or none. Scatterers, walls, and shadowing are drawn again for each trajectory.

**Why 1,000:** P0 regret varies by 3.1 percentage points between trajectories, which gives a 95% interval of about ±0.2 points. Interruption time varies by 109 ms, which gives about ±7 ms on a mean of 80 ms.

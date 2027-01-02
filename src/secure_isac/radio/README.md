# Radio functions

**Status:** the [codebook](codebook.py) is built (M0.3). The [link](link.py), [echo](echo.py), [secrecy](secrecy.py), and [energy](energy.py) functions are built (M0.4). The table of the secrecy test follows in M4.2. The [error bound of a target](target_bound.py) and the [secure weights](secure_weights.py) are references outside of baseline B1, for M3 and M4.5.

Calculates beam gains, SINR, secrecy outage, overhead, and energy. It contains no random values.

| | |
| --- | --- |
| **Input** | Positions, beam ID, and configuration |
| **Output** | Gains, path loss, SINR, rate, secrecy outage, and energy |
| **Specification** | [codebook.md](../../../docs/specs/codebook.md), [scenario.md](../../../docs/specs/scenario.md#channel), [system budgets](../../../docs/system-budgets.md) |
| **Work items** | M0.3, M0.4 |
| **Done when** | The codebook test values and the system budgets are reproduced |

## Error bound of a target

Range, azimuth, and radial speed are each the slope of a phase over samples at the positions $`p_i`$: subcarriers, antenna columns, and time. For unknown amplitude and start phase:

```math
\sigma_{\text{slope}} \ge \frac{1}{\sqrt{2\,\mathrm{SINR}_s\,\mathrm{Var}(p)}}
```

For the columns of an array this is the [angle bound](../../../docs/cross-layer-model.md#phy-from-rsrp-to-mcs). With the covariance $`\mathbf{P}`$ of the state $`(x, y, v_x, v_y)`$, the movement $`\mathbf{F}, \mathbf{Q}`$, and the derivatives $`\mathbf{H}`$ of the three measurements with covariance $`\mathbf{R}`$, each update gives:

```math
\mathbf{P}_{n+1}^{-1} = \left(\mathbf{F}\mathbf{P}_n\mathbf{F}^T + \mathbf{Q}\right)^{-1} + \mathbf{H}^T\mathbf{R}^{-1}\mathbf{H}
```

One update does not show the speed across the line of sight, so the recursion needs several. The tracker of M3.2 can be tested against this bound: no unbiased tracker has a smaller error.

## Secure weights

For $`K`$ users, $`Q`$ eavesdroppers, and weights $`\mathbf{W}`$ with one column per stream:

```math
\min_{\lVert\mathbf{W}\rVert^2 \le 1}\; -\rho\,R_{\text{sec}} + (1-\rho)\,\bar e + 10\left[r_{\min} - R_{\text{sec}}\right]_+^2,
\qquad R_{\text{sec}} = \min_{k,q}\left(R_k - R_{q,k}\right)
```

$`\bar e`$ is the mean error bound of the targets, divided by the one with full power on each target. The problem is not convex. It is solved with projected gradient steps from up to 12 starts. Two parts have closed solutions, which the tests use: one user with one eavesdropper (a generalized eigenvalue), and sensing alone.

**Result of the [study](../studies/secure_weights_study.py).** The user is at 100 m in LOS, 20 m past the base station. The eavesdropper is 5 m behind the lane, and is also the target. $`\rho`$ = 0.5. Values are the secrecy rate in bit/s/Hz, and the lowest position error of one update:

| Separation along the road | Best fixed beam and power | Free weights | Free weights and a sensing stream |
| ---: | ---: | ---: | ---: |
| 0 m | 2.02 / 1.54 m | 3.11 / 0.28 m | 3.73 / 0.18 m |
| 2 m | 0.22 / 0.17 m | 3.12 / 0.28 m | 3.74 / 0.18 m |
| 5 m | 0.74 / 0.18 m | 6.34 / 0.34 m | 7.33 / 0.19 m |
| 10 m | 2.90 / 0.19 m | 6.33 / 0.35 m | 7.40 / 0.18 m |
| 20 m | 4.52 / 0.23 m | 6.31 / 0.38 m | 7.40 / 0.19 m |

**These are upper references, not results of a policy or for H4.** All positions are known, with one path, no fading, and exact weights. Free weights need amplitude and phase control, and the sensing stream needs a second baseband port. It helps only if the eavesdropper cannot cancel it. Forecast errors, reflections, and fading will lower all values.

```text
python -m secure_isac.studies.secure_weights_study
```

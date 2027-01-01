# Predictor

## Input

The history always covers 1.28 s, so its number of steps depends on $`T_m`$:

| $`T_m`$ | Steps |
| ---: | ---: |
| 20 ms | 64 |
| 40 ms | 32 |
| 80 ms | 16 |
| 160 ms | 8 |

| Feature per step | Size | Scaling |
| --- | ---: | --- |
| RSRP per narrow beam ID | 64 | (RSRP + 100 dBm) / 15 dB; 0 if missing |
| Mask, 1 if reported | 64 | None |
| Time before the forecast | 1 | Seconds |
| **P1 total** | **129** | |
| Sensing, user and truck: $`x/d`$, $`y/d`$, $`v_x`$, $`v_y`$, their position deviation, age, trend of the angle, valid flag | 18 | Speeds / 33 m/s; metres / 10; 0 if masked |
| **P2 and P3 total** | **147** | |

Each object has 9 values: the position deviation is given for $`x`$ and $`y`$. Here $`d`$ is the distance of the tracked object at the time of the step. Wide-beam reports are used for the search but are not a model input. Two inputs are added after the GRU:

- The horizon $`\Delta`$ in seconds.
- For P2 and P3, the 18 sensing values at decision time. The GRU receives sensing only at beam measurements. With $`T_m`$ = 160 ms, that data is 108 ms old on average, against 38 ms at decision time.

**Time of the forecast.** A beam chosen at decision time $`t`$ is used from $`t`$ + 4 ms for 20 ms. The forecast is made for the middle of this interval, $`t`$ + 14 ms. Each run also forecasts the following interval, $`t`$ + 34 ms, as a reserve for a late decision. The horizon is counted from the last measurement:

```math
\Delta = 20\,k + 14\ \text{ms}, \qquad k = 0, \dots, T_m / 20\ \text{ms}
```

The input must not contain true positions, the true channel, or any value measured after time $`t`$.

## Model

| Layer | Size |
| --- | --- |
| GRU | 1 layer, 128 units |
| Dense, ReLU | P1: 129 to 128 (GRU output and horizon). P2 and P3: 147 to 128 (also the current sensing values) |
| Dense | 128 to 128: mean and log variance for 64 beams |
| **Parameters** | 132,608 for P1; 141,824 for P2 and P3 |

The mean is −100 dBm + 15 dB × output, as for the input. The deviation is limited to between 0.5 and 15 dB. P1 and P2 are trained separately, with the same settings. P3 uses the P2 model. If the [trust gate](sensing.md#tracking-and-trust-gate) rejects sensing, both use the P1 model.

## Loss

With true RSRP $`y_b`$, predicted mean $`\mu_b`$, deviation $`\sigma_b`$, and true best beam $`b^\star`$, all in dB:

```math
\mathcal{L} = \frac{1}{64}\sum_{b=0}^{63}\left[\frac{(y_b-\mu_b)^2}{2\sigma_b^2} + \ln\sigma_b\right] - 0.1\,\ln\frac{e^{\mu_{b^\star}}}{\sum_{b} e^{\mu_b}}
```

The first part gives accurate values and deviations, and the second a correct ranking. True RSRP below −125 dBm is set to −125 dBm.

## Training

| Setting | Value |
| --- | --- |
| Optimizer | Adam, learning rate 0.001 |
| Batch size | 256 samples |
| Epochs | At most 50; stop after 5 without a lower validation loss |
| Samples | 100 decision times per trajectory and epoch, drawn at random with replacement. Each condition then has the same weight |
| Horizons | $`k`$ drawn with equal probability |
| Measurement period | Drawn from the four values, with equal probability |
| Sensing in training | For P2, only samples accepted by the trust gate |
| Calibration | One scale factor for $`\sigma_b`$, set on validation data |
| Seeds | 0 to 4 |
| Start of the weights | Uniform within $`1/\sqrt{n}`$; $`n`$ is the number of units of the GRU, or of inputs of a dense layer. The stated deviation starts at about 8 dB |
| Batches | All samples of a batch have the same measurement period |

## Simple predictors

| Method | Definition |
| --- | --- |
| **Last-best beam** | RSRP stays at the last reported value. A beam that is missing in the newest report is at most one reporting step (2 dB) below the weakest beam in it. A beam without any report starts from −125 dBm |
| **Kalman on beam angle** | State: $`u_h`$ and its rate. The measurement is the power-weighted mean of $`u_h`$ over the reported beams in row 1. RSRP follows from the codebook gain |
| **Bayesian tracker** | Probability of each pair of an angle and a speed, calculated from the complete reports of the last 1.28 s. Equations: [predictors](../../src/secure_isac/predictors/README.md#methods) |
| **Geometric** (P2 only) | Tracked position, converted to the beam with the highest gain |

The noise values and the stated deviations of these methods are fitted on training data only, and are stored in `configs/predictor`. Trackers are expected to be strong here, because the strongest path follows the user. The GRU must be compared with the best of the first three methods ([ML11](../ml-requirements.md#requirements-for-a-valid-model)), and not only with P0.

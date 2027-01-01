# System budgets and SINR evaluation

[Back to the main README](../README.md)

**Contents**

- [System budgets](#system-budgets)
- [SINR evaluation for beam ID selection](#sinr-evaluation-for-beam-id-selection)

## System budgets

Four budgets determine whether a better beam ID produces a better system: link, pointing, radio resource, and energy. The values below are calculated from the stated assumptions and are starting points for M0.

| Parameter | Assumed value |
| --- | --- |
| Carrier, bandwidth, subcarrier spacing | 28 GHz, 400 MHz, 120 kHz |
| Base station | 64 elements in any [layout](sensing-and-antennas.md#antenna-element-configuration), 5 dBi each, 30 dBm transmit power, 53.1 dBm EIRP, 7 dB noise figure |
| Device | 4 elements, 11.0 dBi array gain, 10 dB noise figure |
| Additional losses | 10 dB (implementation, polarization, body or vehicle loss) |
| Path loss | 3GPP TR 38.901 urban micro, LOS and NLOS, without shadowing |
| Peak spectral efficiency | 7.4 bit/s/Hz (256-QAM), reached at 22.3 dB SINR by the Shannon formula |

### Communication link budget

```math
\mathrm{SINR}_u = P_{\text{tx}} + G_{\text{tx}}(\theta_u - \theta_b) + G_{\text{rx}} - PL(d) - L - 10\log_{10}\left(10^{N_u/10} + \sum_j 10^{I_j/10}\right)
```

All terms are in dB or dBm. $`N_u`$ = −174 + 10 log₁₀(B) + NF = −78.0 dBm is the noise power, and $`I_j`$ is the interference from cell $`j`$. The table uses the average interference case of the [SINR evaluation](#sinr-evaluation-for-beam-id-selection).

Beam misalignment enters through $`G_{\text{tx}}(\theta_u - \theta_b)`$. Its effect on rate depends on the SINR margin:

| Link | Path loss | SINR | Rate, aligned | Rate, 3 dB misalignment | Rate, 10 dB misalignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 m LOS | 103.3 dB | 28.7 dB | 7.40 bit/s/Hz | 7.40 (0%) | 6.24 (−16%) |
| 200 m LOS | 109.7 dB | 22.4 dB | 7.40 bit/s/Hz | 6.46 (−13%) | 4.20 (−43%) |
| 100 m NLOS | 123.8 dB | 8.2 dB | 2.94 bit/s/Hz | 2.12 (−28%) | 0.74 (−75%) |
| 200 m NLOS | 134.5 dB | −2.4 dB | 0.66 bit/s/Hz | 0.37 (−44%) | 0.08 (−88%) |

**Design consequence:** at 100 m LOS, a 3 dB beam error costs no rate because the link is already at peak MCS. Rate-based regret is informative at the cell edge, in NLOS, and under blockage, so these conditions must be in the test set.

### Sensing link budget

For monostatic sensing with target cross-section $`\sigma`$, the received echo power is:

```math
P_{\text{echo}} = \frac{P_{\text{tx}}\, G_{\text{tx}}\, G_{\text{rx}}\, \lambda^2\, \sigma}{(4\pi)^3\, R^4\, L}
```

With $`\sigma`$ = 10 dBsm (vehicle) and base-station array gain on transmit and receive, the echo is −64.2 dBm at 50 m, −76.3 dBm at 100 m, and −88.3 dBm at 200 m. Coherent processing of 56 symbols, or $`T_s`$ = 0.5 ms in total, adds 53 dB against noise. A beam error is counted twice, because it reduces both transmit and receive gain. The resulting echo SINR, with self-interference and clutter, is given in the [SINR evaluation](#sinr-evaluation-for-beam-id-selection).

### Secrecy link budget

The eavesdropper's SINR follows the same equation with its own distance and the gain $`G_{\text{tx}}(\theta_e - \theta_b)`$. The secrecy rate is then:

```math
R^{\text{sec}}_b = B\left[\min\left(\log_2(1+\mathrm{SINR}_u),\, 7.4\right) - \log_2(1+\mathrm{SINR}_e)\right]^+
```

At high SINR, equal distance, and equal receivers, the uncapped secrecy rate depends only on the gain ratio. A −13 dB sidelobe gives about 4.3 bit/s/Hz. The peak-MCS limit applies to the user but not to the eavesdropper, so extra transmit power beyond that limit **reduces** secrecy.

### Pointing budget

The angle error at application time combines independent terms:

```math
\sigma_\theta^2 = \sigma_{\text{sense}}^2 + \left(\frac{\sigma_v \Delta}{R}\right)^2 + \sigma_{\text{cal}}^2
```

$`\sigma_v`$ is the cross-range velocity error and $`\sigma_{\text{cal}}`$ is the array calibration error. The codebook grid adds a further deterministic error. For a side-on target and $`\Delta`$ = 160 ms:

| Quantity | Value |
| --- | --- |
| User movement at 120 km/h | 6.1° at 50 m, 3.1° at 100 m, 1.5° at 200 m |
| Error from a 1 m/s velocity error | 0.18° at 50 m, 0.09° at 100 m |
| Half-power beamwidth | 12.7° (8 elements), 6.3° (16), 3.2° (32) |
| Gain loss at 3° error | 0.6 dB (8 elements), 2.7 dB (16), 14.6 dB (32) |
| Worst-case loss between adjacent DFT beams | 3.9 dB for any size, without oversampling |

**Design consequence:** in LOS, a kinematic tracker already predicts the angle to a fraction of a beamwidth, which makes the Kalman filter a strong baseline. A learned predictor is expected to add most in NLOS, under blockage, and with larger arrays. Arrays of 16 and 32 elements per row and an oversampled codebook are therefore included.

### Radio resource budget

One beam measurement occupies one OFDM symbol (8.93 µs including the average cyclic prefix). The overhead is the share of time used:

| Beams measured | 20 ms period | 5 ms period |
| ---: | ---: | ---: |
| 64 (exhaustive) | 2.9% | 11.4% |
| 16 (hierarchical) | 0.7% | 2.9% |
| 12 (8 measured + Top-4) | 0.5% | 2.1% |
| 8 (direct selection) | 0.4% | 1.4% |

**Design consequence:** moving from 16 to 12 beams saves less than 1% of radio time in both cases. The saving comes from measuring less often: a 64-beam sweep takes 3.85% of downlink symbols every 20 ms, and 0.48% every 160 ms. Sensing with 56 symbols every 10 ms takes 6.7%, which exceeds that saving, while sensing every 80 ms takes 0.84%. The sensing period is therefore studied together with the measurement period.

### Variant with 32 baseband ports

v1.0 assumes analog beamforming: one baseband port, and one beam at a time. In v2.0, work item M4.11 studies a base station with 32 baseband ports, each connected to 2 of the 64 elements. The device can then measure the channel of 32 ports at once, and the quality of many beams follows from one measurement.

One 32-port CSI-RS resource takes 32 resource elements per resource block, and a symbol has 12. Two analog settings of the element pairs are needed for all 64 beams:

```math
N_{\text{sym}} = \frac{2 \cdot 32}{12} \approx 5.3\ \text{symbols}
```

| Quantity | Analog, v1.0 | 32 ports |
| --- | ---: | ---: |
| Symbols to measure 64 beams | 64, or 8 with hierarchical search on the SSBs | 5.3 |
| Share of downlink symbols at a 20 ms period | 3.85%, or 0.48% | 0.32% |
| Best net rate of P0 | 97.1% | 98.9% |
| Highest gain from perfect prediction at 160 ms | 2.9% | 1.1% |
| Beams that can be formed independently at one time | 1 | 32 |
| Baseband samples in one direction | 11 Gbit/s | 364 Gbit/s |

The values are for the primary condition. They are first estimates with three simplifications:

- The regret of P0 at 20 ms is taken from the [exhaustive search](specs/measurement.md#reference-values-for-p0), 0.8%. Each port sends less power than a full analog beam, so real measurements are noisier.
- The device must report the channel or the beam qualities. This uplink cost is not included.
- Sample rates assume 264 resource blocks, 32 bits per sample, and continuous transmission.

**Design consequence:** with 32 ports, measuring is cheap and prediction has less to gain. The possible benefits are elsewhere: several users can be served at once, and a null can be placed towards the eavesdropper. M4.11 tests whether this reduces the share of positions [without a secure beam](specs/policy.md#how-secrecy-is-reported). H1 to H4 keep the analog base station.

**3GPP limit:** in Release 17, one CSI-RS resource has at most 32 ports ([TS 38.211](https://www.etsi.org/deliver/etsi_ts/138200_138299/138211/), Table 7.4.1.5.3-1).

### Energy budget

The energy used per beam decision, and the resulting efficiency, are:

```math
E_{\text{dec}} = N_{\text{meas}}\, \frac{P_{\text{tx}}}{\eta_{\text{PA}}}\, T_{\text{sym}} + \frac{P_{\text{tx}}}{\eta_{\text{PA}}}\, T_s + E_{\text{proc}} + \frac{P_{\text{inf}}\, T_{\text{inf}}}{N_{\text{batch}}} + E_{\text{UE}},
\qquad
EE = \frac{\text{delivered bits}}{E_{\text{total}}}
```

With 1 W transmit power and 20% amplifier efficiency, the amplifier draws 5 W:

| Item | Energy per decision |
| --- | ---: |
| One beam measurement | 0.045 mJ |
| Saving, 64 to 12 beams | 2.3 mJ |
| Saving, 16 to 12 beams | 0.18 mJ |
| Dedicated sensing, 56 symbols | 2.5 mJ |
| Inference on a 10 W processor for 1 ms, one user | 10 mJ |
| The same inference, if a batch of 64 users takes the same time | 0.16 mJ per user |

**Design consequence:** inference for one user can use more energy than reduced beam measurement saves. An energy benefit requires a small model, batching, or more delivered bits per joule. Device energy $`E_{\text{UE}}`$ and sensing processing energy $`E_{\text{proc}}`$ are measured separately, because they fall on different parties and hardware.

## SINR evaluation for beam ID selection

SINR links the predicted beam ID to all three objectives: user rate, sensing accuracy, and secrecy. Each is evaluated per beam ID $`b`$ at application time `t + Δ`, in linear units.

### Three SINR definitions

**User:** interference comes from the separate sensing stream, if one is used, and from neighbouring cells.

```math
\mathrm{SINR}_{u,b} = \frac{\alpha\, P_r\, g_b(\theta_u)}{(1-\alpha)\,\kappa\, P_r\, g_s(\theta_u) + \sum_j I_j + N_u}
```

$`P_r`$ is the power received with a perfectly aligned beam, $`g_b(\theta)`$ is the normalized gain of beam $`b`$ (1 at its peak), $`g_s`$ is that of the sensing beam, and $`I_j`$ is the interference from cell $`j`$. $`\kappa`$ is the share of the sensing stream the user cannot cancel: 1 for an unknown waveform, and 0 if it is known and fully cancelled.

**Echo:** interference comes from residual self-interference, with transmit-to-receive isolation $`A_{\text{SI}}`$, and from clutter left after Doppler suppression.

```math
\mathrm{SINR}_s = \left[\left(\frac{P_{\text{echo}}\, B T_s}{N_s + P_{\text{tx}}/A_{\text{SI}}}\right)^{-1} + \frac{C_{\text{res}}}{P_{\text{echo}}}\right]^{-1}
```

Self-interference is treated as noise-like, so coherent processing reduces it. Clutter residue $`C_{\text{res}}`$ gains from processing as the echo does, so it sets a ceiling.

**Eavesdropper:** the sensing stream acts as artificial noise if the eavesdropper cannot cancel it.

```math
\mathrm{SINR}_{e,b} = \frac{\alpha\, P_{r,e}\, g_b(\theta_e)}{(1-\alpha)\,\kappa_e\, P_{r,e}\, g_s(\theta_e) + N_e}
```

### User SINR with neighbouring-cell interference

Assumptions: the neighbouring site is 400 m from the serving site, on the far side of the user, with the same transmit power. In the average case, two such cells are active half of the time, with an average gain of 5 dBi at each end because their beams point elsewhere. In a beam collision, one neighbouring beam points directly at the user.

| Serving link | Average interference, NLOS | Collision, NLOS | Collision, LOS |
| --- | ---: | ---: | ---: |
| 100 m LOS | 28.7 dB | 28.6 dB | 15.8 dB |
| 200 m LOS | 22.4 dB | 21.8 dB | 5.9 dB |
| 100 m NLOS | 8.2 dB | 8.1 dB | −4.7 dB |
| 200 m NLOS | −2.4 dB | −3.0 dB | −18.9 dB |

**Consequence:** the serving link is noise-limited on average, so the average interference changes SINR by less than 0.1 dB here. A line-of-sight beam collision lowers it by 13 to 17 dB. At 100 m NLOS the rate falls from 2.94 to 0.42 bit/s/Hz. RSRP does not show this loss, so a predictor trained only on RSRP would keep selecting a beam ID that is in collision. Interference is therefore measured and added to the forecast.

### User SINR with a separate sensing stream

With $`\alpha`$ = 0.8, 8 elements per row, and no cancellation ($`\kappa`$ = 1):

| Sensing direction relative to user | 100 m LOS | 100 m NLOS |
| --- | ---: | ---: |
| Same direction (user is the target) | 6.0 dB | 3.6 dB |
| 10° away | 14.2 dB | 6.5 dB |
| 20° away | 18.5 dB | 7.0 dB |
| Known and cancelled stream ($`\kappa`$ = 0) | 27.7 dB | 7.2 dB |

**Consequence:** when the user is also the target, a separate sensing stream limits SINR to $`\alpha/(1-\alpha)`$, or 6 dB, at any transmit power. M3 therefore senses with the user's own data and reference signals. A separate stream is studied only in M4, for a target in another direction or as artificial noise. The NLOS column applies the same leakage ratio as a simplification.

### Echo SINR and angle accuracy

Assumptions: 110 dB isolation, and clutter residue 30 dB below the echo (clutter 10 dB stronger than the vehicle, with 40 dB Doppler suppression).

| Range | Before processing | After processing | With clutter residue | Angle bound, 8 elements |
| ---: | ---: | ---: | ---: | ---: |
| 50 m | 13.2 dB | 66.2 dB | 30.0 dB | 0.18° |
| 100 m | 1.2 dB | 54.2 dB | 30.0 dB | 0.18° |
| 200 m | −10.8 dB | 42.2 dB | 29.7 dB | 0.18° |

**Consequence:** up to 200 m, clutter suppression limits sensing in LOS, not transmit power. At 100 m NLOS the echo loses a further 41 dB and is not detected. The 0.18° bound is far below the quarter-beamwidth limit of 3.2°, so a longer sensing period can be tested to reduce the overhead. Targets with little movement towards or away from the base station are harder, because they cannot be separated from static clutter.

**Sensing signal:** the 56 symbols are spread over 14 TDD periods, or 8.75 ms. If they were sent together in 0.5 ms, a car passing at 120 km/h would be hidden in clutter for 59% of its path. Spreading reduces this to 3%, with the same number of symbols.

**Detection classes:** after processing, an echo SINR of 20 dB or more is good, 13 to 20 dB is poor, and below 13 dB is bad. The [sensing specification](specs/sensing.md#echo-sinr-classes-at-the-base-station) gives the detection probability for each class, and the effect of rain, foliage, clutter, and blocked view.

### Eavesdropper SINR and the allowed beam IDs

The limit on $`\overline{\mathrm{SINR}}_{e,b}`$ follows from the [secrecy test](cross-layer-model.md#security-which-beam-ids-are-allowed) with $`r_{\min}`$ = 1 bit/s/Hz and 5% outage, including the 7.4 bit/s/Hz peak rate and the forecast error:

| User link | User SINR | Perfect forecast | 1 dB error | 2 dB error | 3 dB error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 m LOS | 28.7 dB | 14.4 dB | 14.4 dB | 14.4 dB | 14.4 dB |
| 200 m LOS | 22.4 dB | 14.4 dB | 14.1 dB | 13.4 dB | 12.6 dB |
| 100 m NLOS | 8.2 dB | −0.3 dB | −0.6 dB | −1.6 dB | −3.5 dB |
| 200 m NLOS | −2.4 dB | None | None | None | None |

The columns give the highest allowed mean eavesdropper SINR. At 200 m NLOS the user rate is below 1 bit/s/Hz, so no limit can be met. At 100 m LOS the user is so far above peak MCS that the error has no effect.

**Consequence:** at 100 m LOS the required 14.3 dB gap exceeds the 13 dB first-sidelobe suppression, so an eavesdropper at equal distance in a sidelobe breaks the limit. Reducing transmit power by 6.4 dB keeps the user at peak rate and lowers the gap to 7.8 dB, which the sidelobe meets. Power control is therefore applied together with beam ID selection at high SINR.

### How SINR is used in prediction and selection

1. **Measure:** L1-RSRP gives the signal per beam ID. Interference is measured on dedicated resources, or reported as L1-SINR where the device supports it.
2. **Predict:** the model forecasts RSRP for all 64 beam IDs and the interference level at `t + Δ`, each with its deviation.
3. **Combine:** the forecast user SINR gives the expected rate and the MCS. The eavesdropper SINR gives $`P_{\text{out},b}`$.
4. **Select:** the policy picks the highest-rate beam ID that meets the secrecy limit while the echo SINR meets the angle-error limit.

### SINR evaluation by work package

| Package | SINR quantity evaluated | Proposed criterion |
| --- | --- | --- |
| **M0** | Simulated against calculated user, echo, and eavesdropper SINR | Within 0.5 dB on a single-path channel |
| **M1** | SINR loss: best beam ID minus selected beam ID at `t + Δ` | Mean at most 0.3 dB in the primary condition, equal to about 2.8% rate loss |
| **M2** | Error deviation $`\sigma_\gamma`$ of forecast SINR, with and without interference input | At most 3 dB, which needs a 3.8 dB MCS back-off |
| **M3** | User SINR during blockage; echo SINR against clutter level | Regret during blockage at least 25% lower with P2 than with P1, in LOS |
| **M4** | User-to-eavesdropper SINR gap for every selected beam ID; effect of $`\alpha`$, $`\kappa_e`$, and power control | Gap meets the table above in at least 95% of decisions |
| **M5** | SINR loss caused by late or quantized decisions | At most 0.1 dB added mean loss |

Results are reported as distributions, grouped by LOS, NLOS, blockage, and beam collision, because the average hides the collision cases.

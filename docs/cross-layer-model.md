# Cross-layer design and mathematical model

[Back to the main README](../README.md)

**Contents**

- [Cross-layer design](#cross-layer-design)
- [Mathematical model by layer](#mathematical-model-by-layer)

## Cross-layer design

A predicted beam ID affects more than the antenna. It changes which reference signals are sent, what the device reports, when the beam can be switched, and which users can be scheduled together.

### Impact by layer

| Layer | Function in NR | Change introduced by prediction | Parameters to study |
| --- | --- | --- | --- |
| **RF and antenna** | Analog beam formed by phase shifters | Beams are prepared before the user arrives | Array size, phase-shifter resolution, switching time |
| **Beamforming** | Codebook of weight vectors, one per beam ID | Codebook is searched by predicted rank | Codebook size, oversampling, wide and narrow beams |
| **PHY** | SSB and CSI-RS measurement, L1-RSRP reporting, link adaptation | Fewer beams measured; MCS selected for the channel at `t + Δ` | CSI-RS resources and period, reported beams, RSRP quantization |
| **MAC beam control** | TCI state activation and indication, beam failure recovery | TCI state is indicated ahead of the channel change | Indication delay, failure thresholds, switching margin |
| **MAC scheduler** | Allocates users, slots, and resource blocks | Uses predicted rate per user and beam; reserves sensing and probing slots | Fairness, users per beam, sensing share |
| **RRC** | Configures measurement resources, reports, and TCI states | Provides the measured set and the candidate set | Resource sets, report period, TCI state list |
| **PDCP** | Ciphering and integrity protection | Unchanged; physical-layer secrecy is an added measure | None |

### Beamforming weights and configuration

For a half-wavelength uniform linear array with $`M`$ elements, beam ID $`b`$ maps to one steering angle $`\theta_b`$ and one weight vector:

```math
[\mathbf{w}_b]_m = \frac{1}{\sqrt{M}}\, e^{\,j\pi m \sin\theta_b}, \qquad m = 0,\dots,M-1
```

A planar array uses the Kronecker product of a horizontal and a vertical vector. Three weight designs are studied in increasing order of hardware demand:

| Design | Weights | Hardware | Used in |
| --- | --- | --- | --- |
| **Codebook selection** | $`\mathbf{w}_b`$ chosen by beam ID | Analog beamforming | M1 to M3 |
| **Joint beam** | $`\mathbf{w} \propto \sqrt{\alpha}\,\mathbf{w}_{\text{comm}} + \sqrt{1-\alpha}\,\mathbf{w}_{\text{sense}}`$, where $`\alpha`$ sets the split between functions | Amplitude and phase control, or hybrid beamforming | M4 |
| **Secure beam** | $`\mathbf{w}_b`$ projected away from the estimated eavesdropper direction $`\mathbf{a}_e`$ | Hybrid or digital beamforming | M4 |

The secure weights, before power normalization, are:

```math
\tilde{\mathbf{w}}_b = \left(\mathbf{I} - \frac{\mathbf{a}_e \mathbf{a}_e^{H}}{\lVert \mathbf{a}_e \rVert^2}\right)\mathbf{w}_b
```

This null is only as accurate as the estimate of the eavesdropper's direction. It also reduces user gain when the two directions are close, so M4 varies the angular separation and the angle error.

### Beam search

| Search method | Beam measurements for 64 beams | Main limitation |
| --- | ---: | --- |
| Exhaustive sweep | 64 | Measurements age during and after the sweep |
| Hierarchical: 8 wide, then 8 narrow | 16 | A wrong wide beam misdirects the second stage; wide beams have lower gain |
| Prediction: 16 measured, then Top-4 | 20 | Depends on prediction accuracy |
| Prediction: 8 measured, then Top-4 | 12 | Less input information for the model |
| Prediction: 8 measured, direct selection | 8 | No check before use |

Hierarchical search already needs only 16 measurements. Prediction must therefore use fewer measurements, or give lower regret at application time, to be worthwhile. P0 includes both the exhaustive and the hierarchical search.

### Scheduler interaction

With analog beamforming, one antenna panel serves one beam direction at a time, so only users covered by that beam can share the same symbols. The scheduler therefore chooses the beam and the users together. A proportional-fair form using predicted rates is:

```math
b^\star(t+\Delta) = \arg\max_{b} \sum_{u \in \mathcal{U}_b} \frac{\hat R_{u,b}(t+\Delta)}{\bar R_u(t)}
```

$`\mathcal{U}_b`$ is the set of users that can be co-scheduled on beam $`b`$, $`\hat R_{u,b}`$ is the predicted rate for the scheduled resources, and $`\bar R_u`$ is the user's average past rate. The security and sensing limits of the [decision rule](architecture.md#decision-rule) still apply.

- **Resource split:** data, CSI-RS, and sensing compete for the same slots.
- **Link adaptation:** an overestimated rate raises the block error rate and HARQ retransmissions, so the MCS is selected with a margin based on forecast uncertainty.
- **Scope:** M1 to M3 use one user, where this reduces to highest predicted rate. A multi-user extension follows in M4. The full list of algorithms is in [RRM algorithms](scheduler.md#rrm-algorithms-in-the-scheduler).

### NR constraints on the predictor

- **Measurement timing:** SSBs are commonly sent every 20 ms, so a 20 ms horizon may span one SSB period. CSI-RS can supply more frequent samples at extra overhead.
- **Limited reports:** conventional L1-RSRP reporting returns only a few beams per report, up to four in the basic configuration. A network-side model therefore may not see all 16 measured beams. The study compares a full-input case with a four-beam report.
- **Quantized input:** reported RSRP has intervals of 1 dB for the strongest beam and 2 dB for the others, and the base station reads the middle of each. The same intervals are applied in training and testing.
- **Beam application delay:** the new TCI state takes effect only after the indication and device processing time, which is part of $`T_{\text{switch}}`$.

Check these values against [TS 38.214](https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3216) and related specifications for the release being simulated.

## Mathematical model by layer

Each layer receives a quantity from the layer before it and passes one on. Together they connect a sensed target to secure user throughput. The examples use the assumptions in [System budgets](system-budgets.md#system-budgets), a user at 120 km/h, and a 10% block error rate.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    CH["Channel: paths and Doppler"] -->|echoes| SEN["Sensing: target angle, variance"]
    CH -->|channel vector| PHY["RF, beamforming, PHY: L1-RSRP"]
    RRC["RRC: CSI-RS sets, TCI list"] --> PHY
    SEN --> AI["AI predictor: RSRP of 64 beam IDs at t + Δ"]
    PHY -->|RSRP history| AI
    AI -->|mean and deviation| SEC["Security: remove IDs over secrecy limit"]
    SEC -->|allowed IDs| MAC["MAC beam control: beam ID and TCI state"]
    MAC -->|beam ID, overhead| SCH["MAC scheduler: users, MCS, sensing share"]
    SCH -->|net throughput| UP["RLC and PDCP: buffering, ciphering"]
```

The selected TCI state sets the RF and beamforming weights used at `t + Δ`, which closes the loop.

| Layer | Input | Output passed on |
| --- | --- | --- |
| Channel | Position, velocity, paths | Channel vector, beam dwell time |
| RF and antenna | Ideal weights | Realized weights with hardware loss |
| Beamforming | Realized weights, predicted angle | RSRP of each beam ID |
| PHY | RSRP of each beam ID | SINR, MCS, angle accuracy |
| MAC beam control | Predicted RSRP and its error | Beam ID, number of measurements |
| RRC | Measured and candidate beam sets | Report size and delay |
| MAC scheduler | Rate, overhead, error rate | Net throughput |
| RLC and PDCP | Net throughput, outage time | Buffer demand |
| Security | User and eavesdropper SINR | Secrecy outage, allowed beam IDs |

### Channel: how long a beam remains valid

```math
\mathbf{h}(t) = \sum_{l=1}^{L_p} \alpha_l\, e^{\,j 2\pi \nu_l t}\, \mathbf{a}(\theta_l(t)),
\qquad T_c \approx \frac{0.423\, c}{v f_c},
\qquad T_{\text{dwell}} \approx \frac{R\, \theta_{\text{3dB}}}{v_\perp}
```

$`L_p`$ is the number of paths, with gain $`\alpha_l`$ and Doppler shift $`\nu_l`$. $`T_c`$ is the channel coherence time, $`\theta_{\text{3dB}}`$ is the half-power beamwidth in radians, and $`v_\perp`$ is the speed across the beam.

- **Example:** the maximum Doppler shift is 3.1 kHz and $`T_c`$ is 0.14 ms. At 100 m, $`T_{\text{dwell}}`$ is 664 ms with 8 elements and 166 ms with 32.
- **Consequence:** the channel phase changes within about one slot, but the best beam lasts for hundreds of milliseconds. At horizons of 20 to 160 ms the model must predict averaged RSRP per beam ID, not instantaneous CSI.

### RF and antenna: hardware loss

```math
L_{\text{PS}} = -20\log_{10}\frac{\sin(\pi/2^q)}{\pi/2^q},
\qquad \Delta\theta_{\text{squint}} \approx \frac{\Delta f}{f_c}\tan\theta_b
```

$`q`$ is the phase-shifter resolution in bits and $`\Delta f`$ is the offset from the carrier frequency.

- **Example:** the loss is 0.9 dB with 2 bits and 0.2 dB with 3 bits. At the edge of a 400 MHz band and a 60° steering angle, squint is 0.7°.
- **Consequence:** 3 bits are sufficient for codebook beams. Squint is small for 8 elements but is 22% of the beamwidth for 32, so it is included in $`\sigma_{\text{cal}}`$ for large arrays.

### Beamforming: gain given up for sensing and secrecy

```math
\mathrm{RSRP}_b = P_{\text{tx}} \left| \mathbf{h}^H \mathbf{w}_b \right|^2,
\qquad L_{\text{comm}} = -10\log_{10}\alpha,
\qquad L_{\text{null}} = -10\log_{10}\left(1 - |\rho_{ue}|^2\right),
\qquad \rho_{ue} = \frac{\mathbf{a}_u^H \mathbf{a}_e}{M}
```

$`L_{\text{comm}}`$ is the user's loss in a joint beam when the two component beams are orthogonal. $`L_{\text{null}}`$ is the user's loss when a null is placed on the eavesdropper.

- **Example:** $`\alpha = 0.8`$ costs the user 1.0 dB and leaves sensing 7.0 dB below a dedicated beam. With 8 elements, the null costs 8.7 dB at 3° separation, 3.4 dB at 6°, and 0.7 dB at 10°. With 32 elements it costs 0.15 dB at 3°.
- **Consequence:** nulling is practical only when the eavesdropper is separated by roughly half a beamwidth or more. Larger arrays improve secrecy but need more accurate prediction.

### PHY: from RSRP to MCS

```math
\gamma_{\text{MCS}} = \hat\gamma_b(t+\Delta) - z_\epsilon\, \sigma_\gamma,
\qquad \sigma_{\text{sense}} \ge \frac{1}{\pi\cos\theta}\sqrt{\frac{6}{\mathrm{SINR}_s\,(M^2-1)}}
```

The first term selects the MCS from the forecast SINR $`\hat\gamma_b`$ in dB, its standard deviation $`\sigma_\gamma`$, and the normal quantile $`z_\epsilon`$. The second is the Cramér–Rao bound in radians for the angle of one target on a half-wavelength array, where $`\mathrm{SINR}_s`$ is the echo SINR after processing and clutter suppression.

- **Example:** an echo SINR of 30 dB gives an angle bound of 0.18° with 8 elements and 0.04° with 32. For a 10% error target, $`z_\epsilon`$ = 1.28. A 3 dB forecast error requires a 3.8 dB back-off, and a 1 dB error requires 1.3 dB. A 2 dB RSRP quantization step alone contributes 0.58 dB of error.
- **Consequence:** better forecasts raise throughput twice, through a better beam and through a smaller MCS back-off.

### MAC beam control: switching and search cost

```math
P_{\text{wrong}} = Q\left(\frac{\delta}{\sqrt{2}\,\sigma_\gamma}\right),
\qquad \mathbb{E}[N_{\text{meas}}] = N_B + p_{\text{probe}} K + p_{\text{sweep}} N
```

$`P_{\text{wrong}}`$ is the probability of ranking two beams in the wrong order when their true difference is $`\delta`$ dB and their errors are independent. $`N_B`$ is the number of beams always measured.

- **Example:** with $`\sigma_\gamma`$ = 3 dB, two beams 3 dB apart are ranked wrongly 24% of the time. With $`N_B`$ = 8, K = 4, 30% probing, and 5% full sweeps, the average is 12.4 measurements.
- **Consequence:** full sweeps dominate the cost when confidence is poor. Beyond $`p_{\text{sweep}}`$ = 10.6%, this method needs more measurements than a 16-beam hierarchical search.

### RRC: reporting cost

```math
N_{\text{bits}} = K_r \lceil \log_2 N \rceil + 7 + 4(K_r - 1)
```

$`K_r`$ is the number of reported beams. The first beam uses 7 bits for RSRP and each further beam uses 4.

- **Example:** a four-beam report needs 43 bits, or 2.2 kbit/s at a 20 ms period. Reporting all 16 measured beams in the same format would need 163 bits.
- **Consequence:** the reporting rate is small. The limit on a network-side model is the missing beam values, not uplink capacity.

### MAC scheduler: net throughput

```math
T_{\text{net}} = B\,\eta_b\,(1 - O_{\text{BM}} - O_{\text{sense}})(1 - \mathrm{BLER}),
\qquad \frac{\eta_{\text{P2}}}{\eta_{\text{P0}}} > \frac{1 - O_{\text{BM,P0}}}{1 - O_{\text{BM,P2}} - O_{\text{sense}}}
```

$`\eta_b`$ is the spectral efficiency on beam $`b`$. The second expression is the break-even condition for sensing. With a mean regret $`\bar\rho(T_m)`$, the net rate relative to an ideal beam is:

```math
\eta_{\text{net}}(T_m) = \left(1 - O_{\text{BM}}(T_m) - O_{\text{sense}}\right)\left(1 - \bar\rho(T_m)\right)
```

A longer period lowers $`O_{\text{BM}}`$ and raises $`\bar\rho`$. For 16 elements per row at 100 m NLOS, with a shared 64-beam sweep:

| Measurement period | Overhead | P0 regret | P0 net rate | Perfect prediction |
| ---: | ---: | ---: | ---: | ---: |
| 20 ms | 3.85% | 0.3% | 95.9% | 96.2% |
| 40 ms | 1.92% | 0.9% | **97.2%** | 98.1% |
| 80 ms | 0.96% | 3.1% | 96.0% | 99.0% |
| 160 ms | 0.48% | 10.2% | 89.4% | **99.5%** |

- **Consequence:** P0 is best at 40 ms. Prediction at 160 ms can add at most 2.4%, and only if its regret stays below 2.4%. The road scenario gives a similar limit of 2.1%, which is the target of H1b.

### RLC and PDCP: effect of an outage

```math
Q_{\text{buf}} = \lambda_{\text{in}}\, T_{\text{out}}, \qquad T_{\text{out}} = T_{\text{detect}} + T_{\text{search}} + T_{\text{switch}}
```

$`\lambda_{\text{in}}`$ is the arriving data rate and $`T_{\text{out}}`$ is the outage time.

- **Example:** a 100 ms blockage at 758 Mbit/s queues 9.5 MB.
- **Consequence:** if prediction moves detection and search ahead of the blockage, only $`T_{\text{switch}}`$ remains. Packet delay is therefore reported along with throughput. PDCP ciphering is unaffected.

### Security: which beam IDs are allowed

For an eavesdropper with Rayleigh fading and mean SINR $`\bar\gamma_{e,b}`$ on beam $`b`$, the probability that the secrecy rate falls below $`r_{\min}`$ (bit/s/Hz), for a **known** user SINR $`\gamma`$, is:

```math
p(\gamma) = \exp\left(-\frac{\left[(1+\gamma)\,2^{-r_{\min}} - 1\right]^+}{\bar\gamma_{e,b}}\right)
```

Above peak MCS, $`1+\gamma`$ is replaced by $`2^{7.4}`$. The policy knows only a forecast, with mean $`\hat\gamma`$ and deviation $`\sigma_\gamma`$ in dB. The outage used for the decision therefore averages over the forecast error:

```math
P_{\text{out},b} = \int p\left(10^{(\hat\gamma_{u,b} + \sigma_\gamma z)/10}\right) \frac{e^{-z^2/2}}{\sqrt{2\pi}}\, dz \;\le\; \epsilon
```

The integral is solved once, and stored as a table of the highest allowed $`\bar\gamma_{e,b}`$ for each pair of $`\hat\gamma`$ and $`\sigma_\gamma`$. At run time the test is a table lookup per beam ID. When the eavesdropper's position is also uncertain, as in v1.0, the average is taken over both errors with [random samples](specs/policy.md#secrecy-test).

- **Example:** at 100 m NLOS the user SINR is 8.2 dB. For $`r_{\min}`$ = 1 bit/s/Hz and $`\epsilon`$ = 5%, the eavesdropper's mean SINR must be at most −0.3 dB with a perfect forecast, and −3.5 dB with a 3 dB error.
- **If the error is ignored,** the real outage at a 3 dB error is 13.3% and not 5%.
- **Consequence:** a longer measurement period raises $`\sigma_\gamma`$, which removes more beam IDs. Better prediction therefore improves secrecy as well as rate. An uncertain eavesdropper position is a second error, and is added in the same way.

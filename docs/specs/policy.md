# Beam policy

## Steps at each decision

1. Turn the forecast into SINR: RSRP + 113.0 dBm.
2. **P3 only:** remove every beam ID that fails the secrecy test.
3. Draw 256 samples of the RSRP of all remaining beams from the forecast, with independent errors. In the main setting, steps 3 to 5 are only logged for ML13, and run after the decision.
4. Calculate the Top-1 probability: the share of samples in which the beam with the highest mean is the best.
5. Calculate the Top-4 probability in the same way, and [calibrate](#calibration-of-the-probabilities) both.
6. Choose the action from the table.
7. Write the `BeamDecision` record.

| Condition, in this order | Action | Reason code |
| --- | --- | --- |
| Decision is later than 1.0 ms before use | Use older forecast for the same time, else keep the beam | `LATE` |
| AI is switched off, or the model check has failed | P0 rule, without a forecast | `AI_OFF` or `MODEL_CHECK` |
| Forecast is not valid | Same action as for `LATE` | `INVALID` |
| No beam ID passes step 2 | P0 beam with PDCP ciphering; pause user data if ciphering is off | `NOT_SECURE` |
| Best allowed beam is not active | Activate it, and apply the rows below to the active beams | Code of that row |
| Current beam is allowed, and the best mean is less than 1 dB higher | Keep current beam | `KEEP` |
| Top-1 probability of 0.9 or more | Use the beam with the highest mean | `DIRECT` |
| Top-4 probability of 0.9 or more | Measure the four beams, use the strongest allowed one | `PROBE` |
| Otherwise | Hierarchical search, use the strongest allowed beam | `SEARCH` |

## Main and extended setting

| Setting | Top-1 probability below 0.9 | Used for |
| --- | --- | --- |
| **Main** | Use the beam with the highest mean, reason code `DIRECT`. No extra measurement | H1 to H4 |
| **Extended** | `PROBE` and `SEARCH` as in the table above | Reported separately, and corner case CC12 |

A search every 20 ms takes 0.96% of the downlink symbols, twice as much as P0 measuring every 20 ms. With it, a result for P1 would not show that beams can be measured less often.

In the extended setting, probing adds 4 symbols and hierarchical search 16, as it falls between two SSBs. Measured beams are used for this choice and for the [known beams](measurement.md#beams-that-can-be-used), but are not added to the history of the forecast, which has one row for each $`T_m`$. Until the result arrives, the current beam is used. P1 and P2 skip step 2.

**Fallback in the main setting (decision D20).** No extra search takes place. After a late decision, or when the forecast for the current beam becomes weak, the best active beam is used until the next measurement. A P0 search between measurements exists only in the extended setting.

## Calibration of the probabilities

Shadowing is common to all beams. It adds to the deviation of each beam, but does not change their order. The share from step 4 is therefore too low: in one example 70%, while the beam was the best in 84% of cases. A separate calibration corrects this:

```math
p_{\text{cal}} = \frac{1}{1 + e^{-\left(a \ln\frac{p}{1-p} + c\right)}}
```

$`p`$ is the share of samples, limited to between 1/512 and 511/512. The factors $`a`$ and $`c`$ are fitted once per model on validation data, by maximum likelihood, and separately for Top-1 and Top-4. All limits in the table above, and ML13, use the calibrated value. The deviation of the forecast is not changed, as the secrecy test needs it.

## Model guardrails

Decision D21 adds three rules. They apply to P1, P2, and P3. The [AI safety page](../ai-safety.md) shows them next to all other guardrails.

**1. Valid forecast.** A forecast is used only if all of these hold. Otherwise the reason code is `INVALID`:

- All 64 means and deviations are finite numbers.
- Every deviation is from 0.5 to 15 dB, and every mean is at most −44 dBm, the top of the report range.
- `target_slot` belongs to the interval that is decided.

**2. Model check.** Each reported RSRP is compared with the latest forecast made before that measurement, for the nearest target time:

| Item | Value |
| --- | --- |
| Error | Reported minus forecast mean, divided by the square root of the forecast variance plus 1 dB² for the measurement error |
| Window | 200 measurement periods, over all trajectories of one model. **Starting value** |
| Limit | Standard deviation of the error from 0.9 to 1.1, as in [ML12](../ml-requirements.md#requirements-for-a-valid-model) |
| Failure | Two windows in a row, without overlap, are outside the limit |
| Reaction | P0 is used from the next measurement, with reason code `MODEL_CHECK`. Only a person can switch the model on again |
| In the tests of H1 to H4 | Logged only, so that the compared policy does not change during a test |

With 200 independent values, the standard deviation is known to about ±0.1 (95%), which is why one window is not enough. Rounding, and the fact that only the strongest beams are reported, also change this value. Window and limit are therefore checked on validation data before the test.

**3. Switch-off.** The setting `ai_enabled` is `true` or `false`. With `false`, all users follow the P0 rule from the next measurement, with reason code `AI_OFF`. This works without a model and without a restart.

With `AI_OFF` or `MODEL_CHECK`, P3 cannot claim a secure beam. The interval counts as a secrecy outage, and user data is paused if ciphering is off.

## Secrecy test

A beam passes if the secrecy outage is at most 5%, with a minimum secrecy rate of 1 bit/s/Hz:

```math
\frac{1}{J}\sum_{j=1}^{J} \exp\left(-\frac{\left[2^{\,\min(\log_2(1+\gamma_j),\,7.4) - 1} - 1\right]^+}{\bar\gamma_{e,j}}\right) \le 0.05
```

$`\gamma_j`$ is a user SINR drawn from the forecast. $`\bar\gamma_{e,j}`$ is the eavesdropper's mean SINR on this beam, at a position drawn from its 3 m error:

```math
\bar\gamma_{e,j} = \Gamma_j \left(g_b(j) + 10^{-A/10}\right), \qquad A = 10\ \text{dB}
```

$`\Gamma_j`$ is the eavesdropper's SINR in the centre of a beam, from its mean path loss, and $`g_b(j)`$ is the codebook gain towards the drawn position. The number of samples is $`J`$ = 256. The [lookup table](../cross-layer-model.md#security-which-beam-ids-are-allowed) covers the forecast error but not the position error.

**Calculated in advance (decision D19).** At run time, no samples are drawn for this test. The left side falls when the forecast mean rises. For each beam and each forecast deviation, there is therefore one lowest mean SINR that passes:

| Item | Value |
| --- | --- |
| Table | 64 beams × 59 deviations, from 0.5 to 15 dB in steps of 0.25 dB |
| Entry | Lowest mean SINR that passes, or "never" |
| Samples | The same 256 normal values and eavesdropper positions for all entries |
| Deviation between two steps | The stricter of the two entries |
| New table | When the estimated position of the eavesdropper changes. In v1.0 this is once per trajectory |
| Work per decision | 64 comparisons |
| Test | The table and the direct calculation give the same result in at least 99% of random cases, and the table is never less strict by more than 0.1 dB |

**Reflection allowance $`A`$.** The policy does not know the eavesdropper's reflections or shadowing. Without an allowance, the beams it accepts exceed the 5% limit. The starting value of 10 dB is tuned on validation data, and fixed before the test.

## How secrecy is reported

Some positions have no secure beam, for example when the eavesdropper stands directly behind the user. Calculated at 100 m NLOS with a perfect forecast for the user:

| Layout | Allowance | No secure beam | Policy outage |
| --- | ---: | ---: | ---: |
| 16 × 4 | 13 dB | 46% | 5.5% (±0.5) |
| **16 × 4** | **10 dB** | **54%** | **4.3% (±0.5)** |
| 16 × 4 | 8 dB | 61% | 3.5% (±0.5) |
| 32 × 2 | 10 dB | 55% | 2.0% (±0.4) |

If the eavesdropper had no shadowing and the policy used no allowance, 17% of positions would have no secure beam with 16 × 4. Most of the difference is therefore caused by what the policy does not know. Forecast errors will raise these values further.

**Scope of H4:** it is decided at 100 m NLOS. At 100 m LOS, the user's SINR is high, but reflections also reach the eavesdropper strongly. None of the allowances tried there reached 5%, and the stricter ones left almost no secure beam. LOS values are reported without a claim.

Three values are therefore reported:

| Value | Definition | Limit |
| --- | --- | ---: |
| **Policy outage** | Secrecy outage over decisions in which P3 claimed a secure beam | 5% (H4) |
| **Infeasible share** | Share of decisions in which no beam passed the test | Reported |
| **Total outage** | Both together; a fallback always counts as an outage | Reported |

## Security checks for the fallback

`NOT_SECURE` never appears as a success. If ciphering is off, the transmitted user data must be zero (corner case CC15).

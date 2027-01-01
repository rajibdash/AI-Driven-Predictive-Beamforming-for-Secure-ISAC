# Beam policy

## Steps at each decision

1. Turn the forecast into SINR: RSRP + 113.0 dBm.
2. **P3 only:** remove every beam ID that fails the secrecy test.
3. Draw 256 samples of the RSRP of all remaining beams from the forecast, with independent errors.
4. Calculate the Top-1 probability: the share of samples in which the beam with the highest mean is the best.
5. Calculate the Top-4 probability in the same way.
6. Choose the action from the table.
7. Write the `BeamDecision` record.

| Condition, in this order | Action | Reason code |
| --- | --- | --- |
| Decision is later than 1.625 ms before use | Use older forecast for the same time, else keep the beam | `LATE` |
| No beam ID passes step 2 | P0 beam with PDCP ciphering; pause user data if ciphering is off | `NOT_SECURE` |
| Current beam is allowed, and the best mean is less than 1 dB higher | Keep current beam | `KEEP` |
| Top-1 probability of 0.9 or more | Use the beam with the highest mean | `DIRECT` |
| Top-4 probability of 0.9 or more | Measure the four beams, use the strongest allowed one | `PROBE` |
| Otherwise | Hierarchical search, use the strongest allowed beam | `SEARCH` |

## Main and extended setting

| Setting | Top-1 probability below 0.9 | Used for |
| --- | --- | --- |
| **Main** | Use the beam with the highest mean, reason code `DIRECT`. No extra measurement | H1 to H4 |
| **Extended** | `PROBE` and `SEARCH` as in the table above | Reported separately, and corner case CC12 |

A search every 20 ms takes 0.96% of the downlink symbols, the same as P0 measuring every 20 ms. With it, a result for P1 would not show that beams can be measured less often.

In the extended setting, probing adds 4 symbols and hierarchical search 16. Measured beams are added to the history. Until the result arrives, the current beam is used. P1 and P2 skip step 2.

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

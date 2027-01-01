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

Probing adds 4 symbols and hierarchical search 16. Measured beams are added to the history. Until the result arrives, the current beam is used. P1 and P2 skip step 2.

## Secrecy test

A beam passes if the secrecy outage is at most 5%, with a minimum secrecy rate of 1 bit/s/Hz:

```math
\frac{1}{J}\sum_{j=1}^{J} \exp\left(-\frac{\left[2^{\,\min(\log_2(1+\gamma_j),\,7.4) - 1} - 1\right]^+}{\bar\gamma_{e,j}}\right) \le 0.05
```

$`\gamma_j`$ is a user SINR drawn from the forecast. $`\bar\gamma_{e,j}`$ is the eavesdropper's mean SINR on this beam, at a position drawn from its 3 m error. $`J`$ = 256. The [lookup table](../cross-layer-model.md#security-which-beam-ids-are-allowed) covers the forecast error but not the position error.

The eavesdropper's SINR follows from the path loss and the codebook gain on the direct path. Its reflections are not known to the policy. They are included in the evaluation.

## How secrecy is reported

Some positions have no secure beam, for example when the eavesdropper stands directly behind the user. With perfect channel knowledge and a 3 m position error, at 100 m NLOS:

| Layout | Positions without a secure beam |
| --- | ---: |
| 16 × 4 | 17% |
| 32 × 2 | 8% |

Three values are therefore reported:

| Value | Definition | Limit |
| --- | --- | ---: |
| **Policy outage** | Secrecy outage over decisions in which P3 claimed a secure beam | 5% (H4) |
| **Infeasible share** | Share of decisions in which no beam passed the test | Reported |
| **Total outage** | Both together; a fallback always counts as an outage | Reported |

## Security checks for the fallback

`NOT_SECURE` never appears as a success. If ciphering is off, the transmitted user data must be zero (corner case CC15).

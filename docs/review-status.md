# Review status

Implementation starts only when every page needed for v0.1 is marked **Approved**. No page has this status yet.

| Level | Meaning |
| --- | --- |
| **Format** | Links, tables, equations, and diagrams work |
| **Values** | Numbers were recalculated, or sources were checked |
| **Approved** | Rajib Kumar Dash has read and accepted the page |

## Pages needed for v0.1

Listed in the proposed order of review. All have passed the format check.

| Order | Page | Values | Approved | Known open points |
| ---: | --- | --- | --- | --- |
| 1 | [scenario.md](specs/scenario.md) | Recalculated | Not yet | Foliage and blockage losses are assumed values |
| 2 | [codebook.md](specs/codebook.md) | Recalculated | Not yet | Wide beams use 8 elements at full power, which needs stronger amplifiers than the narrow beams |
| 3 | [measurement.md](specs/measurement.md) | Recalculated | Not yet | The measurement error of 1 dB does not depend on SINR |
| 4 | [records.md](specs/records.md) | Checked against the other specifications | Not yet | None known |
| 5 | [System budgets](system-budgets.md) | Main link values confirmed, others calculated once | Not yet | The isolation of 110 dB and the clutter values are assumptions |
| 6 | [Signalling](signalling.md) | Uplink limits checked in Release 17 | Not yet | The signalling record S1 to S16 is from general knowledge and not yet checked |
| 7 | [Evaluation plan](evaluation.md) | Simple model calculated once | Not yet | The horizon is given as up to 3.4 ms after the period, while predictor.md defines it for the middle of the interval |
| 8 | [Roadmap](roadmap.md) | Totals checked | Not yet | Story points are first estimates |

## Pages needed later

| Page | Values | Approved | Known open points |
| --- | --- | --- | --- |
| [sensing.md](specs/sensing.md) | Recalculated | Not yet | **Receiver:** the angle accuracy assumes that 16 elements are received separately, while v1.0 assumes one analog beam. One of the two must change |
| [predictor.md](specs/predictor.md) | Sizes recalculated | Not yet | Training settings are proposals |
| [Datasets](datasets.md) | Facts read from the project websites on 2027-01-01 | Not yet | Files not downloaded. Licences are unclear. The choice is a proposal |
| [ML requirements](ml-requirements.md) | Checked against the specifications | Not yet | The limits for uncertainty are starting values without an external source |
| [policy.md](specs/policy.md) | Recalculated | Not yet | Secrecy values assume a perfect user forecast |
| [Architecture](architecture.md) | Not rechecked | Not yet | None known |
| [Use cases](use-cases.md) | Not rechecked | Not yet | None known |
| [Sensing modes and antennas](sensing-and-antennas.md) | Calculated once | Not yet | Same receiver question as in sensing.md |
| [Beam selection](beam-selection.md) | Not rechecked | Not yet | The order of steps in the flowcharts differs from policy.md |
| [Cross-layer model](cross-layer-model.md) | Calculated once | Not yet | None known |
| [Scheduler](scheduler.md) | Calculated once | Not yet | Task times are planning values |
| [Operator benefits](operator-benefits.md) | Interruption times recalculated, others calculated once | Not yet | Gains use the simple model, and not the road scenario |
| [Open-source models](open-source-models.md) | Licences checked on 2027-01-01 | Not yet | Licences of DeepSense 6G and LWM are unclear |
| [Research notes](research-notes.md) | Sources not read in full | Not yet | **Novelty** against IEEE paper 11717704 is not resolved |

"None known" means that no problem has been found so far. It does not mean that the page is correct.

## Questions for each review

1. Is every number calculated, sourced, or marked as an assumption?
2. Does the page agree with the specifications?
3. Is the radio and 3GPP behaviour correct for the chosen release?
4. Could someone implement it without asking a question?
5. Is anything vague, repeated, or not related to secure predictive beamforming?

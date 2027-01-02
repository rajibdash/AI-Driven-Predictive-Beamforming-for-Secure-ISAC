# Design review for production quality

[Back to the main README](../README.md)

**Status:** draft for review, 2027-01-01. The review compared the specifications, the [limitations](limitations.md), the [roadmap](roadmap.md), and the code after M1.4. The notes on built items follow M1.5. Each row is a proposal. Nothing here changes the [baseline](design-baseline.md) until the owner decides. The owner agreed to the [order](#proposed-order) on 2027-01-01.

**What production quality can mean here:** the software can be tested, repeated, observed, and run within its deadlines like a product. It does not mean that the system is ready for a live network. That needs measured data, real radio units, and the tests of a vendor ([vendors](vendors.md)).

## Gaps in the system model

These limit what the study can claim.

| ID | Gap | Why it matters | Planned in | Proposal |
| --- | --- | --- | --- | --- |
| **P1** | **Uplink data and several devices are missing** | Beam prediction also decides which devices can send together | M4.8 and M4.11, v2.0 | Start the [uplink MU-MIMO](uplink-mu-mimo.md) part after M1.5 |
| **P2** | **Link adaptation, HARQ, and lost control messages are missing** ([L26](limitations.md#list-of-limitations)) | Favours policies that switch often. A lost DCI or ACK leaves both sides on different beams | CC10, v2.0 | New work item after M1.6: MCS table, block errors, outer loop, HARQ, and errors on PDCCH and PUCCH |
| **P3** | **Forecast errors of the 64 beams are treated as independent** | Neighbouring beams fade together. The Top-1 probability is corrected by a calibration only ([policy](specs/policy.md#calibration-of-the-probabilities)) | M1.5 | **Compared:** [shared errors](../src/secure_isac/policies/README.md#calibration-of-the-probability) state better probabilities than independent ones before the calibration, and nearly the same after it. Proposal: keep the specified rule |
| **P4** | **Echoes are not simulated** ([L12](limitations.md#list-of-limitations)) | H3 tests the value of sensing data, and not of sensing | M3.5, v2.0 | Keep the order, and add OFDM range-Doppler processing as an own work item before M3.5 |
| **P5** | **Measurement error is 1 dB at any SINR** ([L7](limitations.md#list-of-limitations)) | Weak beams are measured too well | None | Error that depends on the SINR, as a sensitivity test in M1.6 |

## Gaps in the software

| ID | Gap | Why it matters | Planned in | Proposal |
| --- | --- | --- | --- | --- |
| **P6** | **The beam decision does not exist in C++** | The deadlines cannot be shown with Python | M0.8, M1.7, M4.12 | **Built in part:** slot rules, deadline rule, and [slot timer](../cpp/README.md#slot-timer). Since M1.5 also the beam probability, and [forecasts for many users on several threads](../cpp/README.md#many-users-on-several-threads). Since M1.7 also the [beam decision](../cpp/README.md#beam-decision) of P0, P0-SSB, P1, and P2. P3 follows in M4.12 |
| **P7** | **Inference time is not shown on suitable hardware** | The 1 ms for inference is an assumption ([L10](limitations.md#list-of-limitations)) | M5.2, v3.0 | **Built:** GRU forward pass in C++. [Measured on a busy laptop](../cpp/README.md#measured-on-a-laptop): 0.13 ms at a 160 ms period, and 1.03 ms at 20 ms. To be repeated on an idle computer and in M5.2 |
| **P8** | **A training run does not record which data it used** | The run stores code, settings, and seed, but no checksum of the data files. A model could not be traced to its data | M1.4 | **Built:** SHA-256 of both data files in `run.yaml`, and of the weights in `result.yaml`. A run is not continued with other data |
| **P9** | **Which of the five trained models is used by P1 is not specified** | The [test procedure](ml-requirements.md) uses all five seeds, but an operating system needs one model | None | Report all five. For operation, use the one with the lowest validation loss |
| **P10** | **KPIs and events are defined, but not produced** ([KPIs](kpis.md)) | Without them, a fault in operation is not visible | M1.6 in part | Event and counter output of the closed loop, with the names of that page |
| **P11** | **No type check and no measured test coverage in CI** | Errors between the parts are found late | M0.1 | **Built:** `mypy` and `pytest-cov` run in CI. The first type check found 18 places. One was a real gap: code could set a measurement period that the configuration refuses |

## Open points from earlier findings

| ID | Point | Needed by |
| --- | --- | --- |
| **F17** | Recalculate the simple regret table with the delay of D16 | M1.6 |

## Proposed order

1. **Now:** P8 and P11 (both built), as they are small and protect all later results.
2. **M1.5** with F21 and P3, then **M1.6** with F17, P5, and P10. This gives the first answer to H1.
3. **M0.8** and **M1.7** with P6 and P7, and the messages of all layers (**M1.8** to **M1.12**). M1.12 prepares P2.
4. **Uplink MU-MIMO** (P1), and then link adaptation, HARQ, and control errors (P2).
5. **Sensing and secrecy** as planned for v1.0, and echoes (P4) after it.

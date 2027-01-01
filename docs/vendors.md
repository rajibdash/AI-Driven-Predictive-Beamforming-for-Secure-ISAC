# Vendor objectives, scope, and limits

[Back to the main README](../README.md)

**Contents**

- [Vendor roles](#vendor-roles)
- [Public work of vendors](#public-work-of-vendors)
- [What follows for this study](#what-follows-for-this-study)

A base station is often built from parts of several vendors. This page states what each vendor role could gain from the study, what is in scope for it, and where the study stops. **The objectives in the first table are derived from this design, and were not stated by any company.** No vendor takes part in this study.

## Vendor roles

The IDs I1 to I16 are the [signals between the layers](signalling.md#signalling-between-the-layers).

| Role | Objective: question the study answers | In scope for v1.0 | Out of scope | Limit for this role |
| --- | --- | --- | --- | --- |
| **Device and chipset** | How many beam measurements and reports can be saved? | Standard reports and TCI switching (I14) | Model in the device, device beams, L1-SINR | Saved battery energy is calculated for measurements only |
| **Radio unit and antenna** | Which array needs prediction, and what must a sensing receiver deliver? | 16 × 4 array with one beam at a time, and a 16-channel receiver | Hardware design, calibration, price | Echo samples have no standard fronthaul format (I13). 110 dB isolation is assumed |
| **DU software: PHY and MAC** | Does a forecast reach the scheduler in time? | Beam table, active set, and deadlines T1 to T4 (I7 to I10) | Scheduler of a product, many users | The DU must read a beam table. If the predictor and DU come from different vendors, I7 and I8 need an open definition |
| **CU software: PDCP and RRC** | Which new information must be passed down? | Ciphering state (I15), and lists of beams (I2) | Handover, key management | I15 has no standard message |
| **RIC and management** | Which limits and counters are needed? | Names of limits, counters, and events (I16) | Running RIC application | The decision takes about 4 ms, which is too fast for a near-real-time RIC |
| **AI platform** | Which model size is sufficient? | Kalman filter and GRU, 1 ms planned | Measured speed on a product | No hardware is compared before v3.0 |
| **Sensing** | Which angle error and update period are good enough? | Errors from 0.1° to 2° | Detection methods, drones, imaging | Only a road user and one truck are considered |
| **Test equipment** | Which conditions separate a good predictor from a poor one? | Reference values and corner cases | Test with real radio signals | Test cases exist as descriptions only |
| **Operator, integrating all parts** | On which sites does the function pay off? | [Gains and costs](operator-benefits.md) | Prices, field trial | One user and one cell |

## Public work of vendors

Read on 2027-01-01. Figures are the vendors' own and were not reproduced here. The list shows examples and is not complete.

| Vendor | Stated objective | Public evidence | Why it does not answer the question of this study |
| --- | --- | --- | --- |
| **Ericsson** | Drone detection with 5G radios, next to radar | [ISAC system](https://www.ericsson.com/en/press-releases/2026/11/ericsson-brings-drone-detection-capabilities-to-mobile-networks) announced in November 2026, with sensing-only pilots from 2027. Read as a search extract only, as the page could not be opened | Sensing is a separate service. Beam prediction from sensing is not described |
| | AI functions in the RAN | [AI in RAN](https://www.ericsson.com/en/news/2026/6/the-ran-gets-smarter-ericsson-puts-ai-where-it-matters): up to 20% higher downlink throughput in 15+ deployments and trials | Covers many functions, and not beam prediction alone |
| **Huawei** | Sensing at sea, on the ground, and in the air | [Statement](https://carrier.huawei.com/en/winwin/43/Frontispiece) of detection over 20 km | No test conditions are given. Security of the link is not covered |
| **Nokia** | Sensing with communication signals, and AI on shared processors in the RAN | [Demonstrations](https://www.nokia.com/blog/when-ai-becomes-physical-the-network-as-a-distributed-nervous-system/) of drone detection and movement sensing | No figures are given for beams or delay |
| **Samsung** | AI beam prediction from fewer measurements | [Research blog](https://research.samsung.com/blog/6G-AI-ML-for-Physical-layer-Part-I-General-Views) | Close to P1. Sensing and secrecy are not combined with it |
| | ISAC as a 6G feature | [ISAC page](https://www.samsung.com/global/business/networks/solutions/isac/), and [joint research with LG Uplus](https://news.samsung.com/global/samsung-electronics-and-lg-uplus-collaborate-on-isac-technology-for-6g) | First aims are detection of people and network efficiency |
| **ZTE** | Low-altitude monitoring with mmWave | [10 mmWave ISAC base stations](https://www.zte.com.cn/global/about/magazine/zte-technologies/2025/special-topic---5g-a-mmwave/special-topic---5g-a-mmwave/mmwave-isac-driving-low-altitude-economy.html) over 10 km², and an antenna unit that sends and receives at one site | Same sensing arrangement as here, but used for drones and not for beam choice |
| **Qualcomm** | Beam prediction in device and base station, with less signalling | [28 GHz over-the-air network](https://www.qualcomm.com/news/onq/2023/02/mobile-world-congress-2023-qualcomm-demos-5g-advanced-to-6g), and training across vendors without sharing models | Supports P1. Sensing and secrecy are not included |
| **NVIDIA** | AI processing of echoes | [Aerial Sense](https://developer.nvidia.com/blog/nvidia-aerial-sense-unlocking-high-fidelity-sensing-in-cellular-networks): 41.2% higher detection accuracy and 60.7% fewer false detections, in simulation | Improves detection, and not beam prediction |
| **Keysight** | Repeatable ISAC tests in the laboratory | [Test setup](https://www.keysight.com/in/en/use-cases/validate-isac-target-detection-classification-and-tracking.html) with emulated targets, blockage, and interference | A test method, and not a result |

## What follows for this study

- **The gap.** None of these sources shows the combination of beam prediction, sensing, and a secrecy limit on the beam. This describes the pages listed here, and is no proof of novelty ([L24](limitations.md#list-of-limitations)).
- **Model location.** The study uses a model on the network side. Models in the device are left out, because they need support from the chipset vendor.
- **Vendor neutral.** Records, limits, and tests are open, and no product is needed to repeat the results. Sionna RT, an open-source tool from NVIDIA, is planned for v2.0 only.
- **No ranking.** The study does not compare or rate products.

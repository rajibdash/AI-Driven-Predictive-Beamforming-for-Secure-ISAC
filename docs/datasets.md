# Datasets and final testing

[Back to the main README](../README.md)

**Status:** draft for review. Facts about external data were read from the project websites on 2027-01-01. No external dataset has been downloaded, so file contents are not checked. The choice of external datasets is a proposal. The own simulation (level 1) can be generated since M1.2, and the adapter for DeepMIMO (level 2) is tested with paths in its format, but not yet with its files.

**Contents**

- [Summary](#summary)
- [Level 1: own road simulation](#level-1-own-road-simulation)
- [Level 2: independent ray tracing with DeepMIMO](#level-2-independent-ray-tracing-with-deepmimo)
- [Level 3: measured data from DeepSense 6G](#level-3-measured-data-from-deepsense-6g)
- [What each dataset can show](#what-each-dataset-can-show)
- [Rules for external test data](#rules-for-external-test-data)
- [Licences](#licences)
- [Open points](#open-points)
- [Sources](#sources)

## Summary

| Level | Data | Purpose | Release |
| --- | --- | --- | --- |
| **1. Decides the hypotheses** | Own road simulation | Test of H1, H3, and H4 under controlled conditions | v1.0 |
| **2. Independent simulation** | DeepMIMO O1 and DD1, 28 GHz | Shows whether the result holds in a street that this project did not model | v1.0, reported only |
| **3. Measured data** | DeepSense 6G, scenarios 31 to 34, 60 GHz | Shows whether prediction and sensing help on recordings | v2.0 |

Levels 2 and 3 do not decide a hypothesis, because their conditions differ from the primary condition. A result that fails there is reported as a limit of the method.

**No dataset found here contains an eavesdropper.** Secrecy (H4) is therefore tested only in simulation, and every report must say so.

## Level 1: own road simulation

The data is generated from the [scenario specification](specs/scenario.md). All sets use different seeds.

| Set | Trajectories | Use |
| --- | ---: | --- |
| Training | 4,600 | Fitting the weights |
| Validation, all conditions | 920 | Early stopping and calibration |
| Validation, primary and blockage condition | 250 each | Choice of models and settings |
| **Test, primary condition** | **1,000** | **H1 and H4** |
| **Test, blockage condition** | **1,000** | **H3** |
| Test, all 46 conditions | 2,300 | Reported |

**Create a set** from the root of the repository, here the validation set. The command refuses the test sets, which need the owner's approval:

```text
.venv/bin/python -m secure_isac.training.trajectory_set validation
```

The validation set has 448,184 rows of 20 ms and takes 124 MB. It was created in about half a minute on a laptop with 8 threads. Each row holds the beam report and the true RSRP of the next target, so that samples of every measurement period and horizon come from the same file.

**Limit:** training and test data come from the same channel model. This level cannot show that the method works in another environment.

## Level 2: independent ray tracing with DeepMIMO

DeepMIMO provides the paths between base stations and users from a ray tracer, with power, delay, and angles. The RSRP of our 64 beam IDs can be calculated from these paths.

| | **O1** (`o1_28`) | **DD1** (Dynamic Doppler) | O2 Dynamic |
| --- | --- | --- | --- |
| Carrier | 28 GHz | 28 GHz | 3.4 and 3.5 GHz |
| Scene | Two streets, static | Main street of 430 m with 4 lanes, and two cross streets | Like DD1 |
| Moving vehicles | No | Yes. The antenna is on top of each vehicle | Yes, but users are fixed on a grid |
| Time step | None. User positions are 20 cm apart | 100 ms, 2,000 scenes | 100 ms, 1,000 scenes |
| Base stations | 18, at 6 m height | 4, at 4.5 m height | 2, at 6 m height |
| Paths | Up to 4 reflections | Up to 2 reflections and 1 diffuse scattering, with Doppler | Up to 2 reflections and 1 transmission |
| Use here | **Proposed for H1** | **Proposed for traffic** | Not used: wrong carrier |

**Unit of the power.** The DeepMIMO documentation names both dBm and dBW. The [adapter](../src/secure_isac/scenarios/deepmimo.py) reads the power as path gain in dB, which is how the DeepMIMO tool calculates its path loss. It compares the direct paths with the loss in free space, and refuses data that differs by more than 6 dB.

**O1: can beams be measured less often?** A vehicle is moved along a row of user positions. At 120 km/h it covers 0.67 m in 20 ms, which is about 3 positions, so all measurement periods from 20 to 160 ms can be tested. The scene is static, so there is no moving blocker.

**DD1: does it hold in traffic?** Vehicles accelerate, brake, and change lanes. The source does not say how often one vehicle blocks another, and the antennas are on the roofs, so blockage may be rare. With a time step of 100 ms, only measurement periods of 100 and 200 ms can be tested, and not the 160 ms of the primary condition. Values between two scenes are not invented by interpolation.

| Difference from the v1.0 scenario | Consequence |
| --- | --- |
| Base stations are 4.5 to 6 m high, not 10 m | Other elevation angles. The downtilt must be checked |
| The main street is 15 m (DD1) or 40 m (O1) wide | Users can pass closer to the base station than the 100 m of the primary condition, where beams change faster |
| The primary condition is NLOS. The share of NLOS positions in O1 and DD1 is not known yet | LOS and NLOS results are reported separately. The cross streets of O1 are the first place to look for NLOS |
| DD1 has no fixed speed | Results are grouped by measured speed |
| DD1 is listed in the older v3 format, and a search of the current database for dynamic mmWave outdoor scenarios returns none | The current DeepMIMO tool may not read it directly |

## Level 3: measured data from DeepSense 6G

Scenarios 31 to 34 record a car that passes a base station on a city street. The car transmits, and the base station receives.

| Property | Scenarios 31 to 34 | v1.0 | Effect |
| --- | --- | --- | --- |
| Carrier | 60 GHz | 28 GHz | Other path loss and blockage. Absolute rates cannot be compared |
| Base station antenna | 16 elements in a row | 16 × 4 | Similar horizontal beamwidth |
| Codebook | 64 beams, all in azimuth | 64 beams, 16 in azimuth | Beam IDs differ. The model must be trained again |
| Beam measurement | Power of all 64 beams in every sample | 16 beams per period | The true best beam is known. The reports of v1.0 can be imitated by hiding beams |
| Sampling | About 10 samples per second on average | Periods of 20 to 160 ms | Only periods of about 100 ms and its multiples |
| Speed limit of the street | 40 km/h | 120 km/h | Slower ageing of beams |
| Sensing | Radar at 76 to 81 GHz, 3D LiDAR, camera, and GPS, at the base station or in the car | Echo of the 28 GHz signal | **Stands in for ISAC sensing, and does not demonstrate it** |

| Scenario | Samples | Time | Street |
| --- | ---: | --- | --- |
| 31 | 7,012 | Day | McAllister Ave |
| 32 | 3,235 | Day | College Ave |
| 33 | 2,700 | Night | College Ave |
| 34 | 4,439 | Night | College Ave |
| **Total** | **17,386** | About 29 minutes at 10 samples per second | |

Scenario 31 is the only one on a different street. It is therefore proposed as the final test, with training and validation on scenarios 32 to 34.

**Other scenarios considered**

- **17 to 30:** blockage recordings with a fixed transmitter and receiver. The user does not move, so they do not test beam prediction. They may be used later to test blockage detection alone.
- **42 to 44:** described by the project as its first real-world ISAC scenarios. They are indoor, with 2,100 samples each, so they do not match a road.

**U6G-WISE (considered, not used).** Measured data from office rooms and a corridor at 6.954 GHz, with 2 receive channels per sample. It has no beam IDs, no calibrated power, and no road, so it cannot test H1, H3, or H4. The archives take about 167 GB, and its description names no licence for the data. The received OFDM symbols could later test channel estimation.

## What each dataset can show

| Question | Own simulation | DeepMIMO O1 | DeepMIMO DD1 | DeepSense 31 to 34 |
| --- | --- | --- | --- | --- |
| **H1:** measure beams less often | Yes, decides | Yes, if enough NLOS positions exist | Only at 100 and 200 ms | Only at about 100 ms and multiples |
| **H3:** sensing during blockage | Yes, decides | No moving blocker | Only if the files contain blockages, with generated sensing errors | In part, with radar or LiDAR in place of ISAC |
| **H4:** secrecy | Yes, decides | Possible, with a second user position as eavesdropper | Possible in the same way | No |
| **Real hardware effects** | No | No | No | Yes, at 60 GHz |

## Rules for external test data

1. **Never used for training or choice of the v1.0 model.** The first result uses the model trained on level 1 without any change.
2. **A second result may use retraining** on a separate part of the external data. It is reported separately, as it answers another question.
3. **Split by place or drive**, and not by single samples. Neighbouring samples are almost equal.
4. **P0 and the Kalman filter run on the same data.** A result of P1 alone has no meaning.
5. **Run once per frozen model**, as in the [ML requirements](ml-requirements.md#how-a-requirement-is-tested).
6. **State the differences** in the tables above next to every result.

## Licences

| Data | What the project website shows | Meaning for this project |
| --- | --- | --- |
| **DeepMIMO tool** | Apache-2.0 | May be used and changed |
| **DeepMIMO scenarios** | A request to cite the DeepMIMO paper and the ray tracer. No licence text for the data was found | Ask the authors before sharing any data |
| **DeepSense 6G** | **Two different licences:** the home and scenario pages link to CC BY-NC-ND 4.0, and some task pages show CC BY-NC-SA | Ask the authors which one applies |

Both DeepSense licences exclude commercial use. CC BY-NC-ND also does not allow sharing changed versions of the data. Until this is clear:

- No external data is stored in this repository, in original or converted form.
- Only download instructions, code, and result tables are published.
- No model weights trained on DeepSense 6G are published.

This is a careful reading and not legal advice.

## Open points

| Point | Proposal | Needed by |
| --- | --- | --- |
| Use of O1 and DD1 as level 2 | Yes. O1 first, as it needs no new time step | M1.2 |
| Readability of DD1 with the current tool | Check after download. If it fails, use O1 only | M1.2 |
| NLOS positions in O1 and DD1, and blockages in DD1 | Count them after download, before any model is tested | M1.2 |
| Number of trajectories from O1 and DD1 | Set after checking the files, before any model is tested | M1.2 |
| Licence of the DeepMIMO scenarios and of DeepSense 6G | Ask both projects by email | Before M1.2 and M3.7 |
| Work package M1 in the [roadmap](roadmap.md#m1-beam-prediction-from-communication-history) names DeepMIMO as its main data | Change to the own simulation, with DeepMIMO as the independent test | Review of the roadmap |
| Work item for the level 2 test | Part of M1.6, or a new item. The effort is not included in M1.6 today | Review of the roadmap |

## Sources

- DeepMIMO: [scenario O1](https://deepmimo.net/scenarios/v4/o1_28), [scenario DD1](https://deepmimo.net/scenarios/v3/dynamic-doppler-dd1), [scenario O2 Dynamic](https://deepmimo.net/scenarios/v2/o2-dynamic), [licence page](https://deepmimo.net/license), [tool](https://github.com/DeepMIMO/DeepMIMO), and [paper](https://arxiv.org/abs/1902.06435)
- DeepSense 6G: [scenarios](https://www.deepsense6g.net/scenarios/), [testbeds](https://www.deepsense6g.net/data-collection/), and [paper](https://arxiv.org/abs/2211.09769)
- DeepMIMO [conventions](https://github.com/DeepMIMO/DeepMIMO/blob/main/docs/resources/conventions.md) and [file format](https://github.com/DeepMIMO/DeepMIMO/blob/main/docs/resources/specs.md)
- U6G-WISE: [list of files](https://github.com/rajibdash/U6G-WISE/blob/main/URL.txt), and the description files named there
- Use of scenarios 31 to 34: [beam prediction challenge 2022](https://arxiv.org/abs/2209.07519)
- Licence texts: [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/) and [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

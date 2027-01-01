# Getting started with open-source models

[Back to the main README](../README.md)

**Contents**

- [Simulation, data, and sensing tools](#simulation-data-and-sensing-tools)
- [Predictor models](#predictor-models)
- [Three ways to start](#three-ways-to-start)
- [Adding sensing to a pretrained model](#adding-sensing-to-a-pretrained-model)

The project can start with no proprietary model. Every predictor sits behind the same interface, so begin with the smallest one and move up only when it is beaten on regret **within the same latency budget**.

*Licences and versions below were checked on 2027-01-01. Recheck them before use.*

## Simulation, data, and sensing tools

| Layer | Open resource | Role in this design | Licence and limits |
| --- | --- | --- | --- |
| Channel simulation | [Sionna and Sionna RT](https://github.com/NVlabs/sionna) | Ray-traced channels with [moving objects and Doppler](https://nvlabs.github.io/sionna/rt/tutorials/Mobility.html), plus link- and system-level simulation | Apache-2.0. Sionna RT can run on a CPU with LLVM. |
| Channel datasets | [DeepMIMO](https://github.com/DeepMIMO/DeepMIMO) | Ready-made ray-traced scenarios for P0 and P1 | Apache-2.0 for the toolkit. No licence text was found for the scenario data, see [datasets](datasets.md#licences). |
| Measured multimodal data | [DeepSense 6G](https://www.deepsense6g.net/scenarios/) | Real beam data with radar, LiDAR, camera, and position. Scenarios 31–34 were used in the [2022 beam prediction challenge](https://arxiv.org/abs/2209.07519). | The website shows two different non-commercial licences, see [datasets](datasets.md#licences). Its sensors are separate from the communication waveform, so it stands in for ISAC sensing and does not demonstrate it. |
| ISAC sensing chain | [NVIDIA Aerial ISAC SDK](https://github.com/NVIDIA/aerial-isac-sdk) | Range-Doppler processing, detection, and tracking from uplink SRS | Apache-2.0 code. Validated by NVIDIA on GH200 and DGX Spark hardware. |

## Predictor models

| Step | Model | Why use it | What to watch |
| --- | --- | --- | --- |
| 1 | Last-best beam, Kalman filter, small GRU or LSTM trained from scratch | Sets the bar every other model has to clear | Tune these properly, or later gains will be overstated |
| 2 | [Granite TTM r2](https://huggingface.co/ibm-granite/granite-timeseries-ttm-r2) (main checkpoint about 0.8M parameters, Apache-2.0) | Small enough for laptop fine-tuning; accepts extra input variables, so sensing can be added | Pretrained for minute-to-hour data with a context of at least 512 samples. At a 20 ms beam-measurement period that is about 10 seconds of history. |
| 3 | [Chronos-2](https://huggingface.co/amazon/chronos-2) (about 120M parameters, Apache-2.0) | Zero-shot multivariate forecasting with covariates, which allows a quick P1 versus P2 test before any training | Radio time scales differ from its usual forecasting tasks, and its edge latency must be measured |
| 4 | [WiFo](https://github.com/PKU-PCNI/WiFo) ([weights](https://huggingface.co/liuboxun/WiFo), Apache-2.0) | Pretrained on wireless channels and predicts future CSI, from which beam quality can be computed | CSI phase at 28 GHz and 120 km/h changes within about 0.14 ms, so use it at low speed or short horizons. The code repository declares no licence. The weights are pickle files, so load them only in an isolated environment. |
| 4 | [LWM 1.1](https://huggingface.co/wi-lab/lwm-v1.1) | Produces wireless-channel embeddings that can feed a small beam-prediction head | No licence is declared, so ask the authors before reuse. It models antennas and subcarriers, so a temporal layer must be added. |
| Sensing | [NeuralMTI](https://huggingface.co/nvidia/aerial-isac-neural-mti) (1.35M parameters, OpenMDW-1.1) | Cleans range-Doppler maps before detection; it does not predict beams | Early release, trained on one simulated scene and one target type, and not tested on measured captures |

General-purpose language models are an optional later comparison. [Published work](https://arxiv.org/abs/2408.08707) adapts one to mmWave beam prediction and reports better robustness than LSTM baselines. Their inference cost makes them a poor first choice for a RAN-edge deadline.

## Three ways to start

| Path | Best for | Stack | First result |
| --- | --- | --- | --- |
| **A. Laptop** | Proving the pipeline and metrics | DeepMIMO, GRU, Granite TTM | P0 versus P1 on one scenario |
| **B. Measured data** | Testing whether sensing helps on real recordings | DeepSense 6G, GRU with sensing fusion, Chronos-2 | P1 versus P2 on unseen recordings |
| **C. Full ISAC simulation** | Security and controlled sensing experiments | Sionna RT, Aerial ISAC SDK, WiFo or the best earlier model | P0 to P3 with an eavesdropper |

**Recommended route:** start with A, because it settles the interfaces and metrics at low cost. Use B to check that sensing adds value, then C for the security study. DeepSense 6G has no eavesdropper measurements that this project has identified, so security claims depend on path C.

## Adding sensing to a pretrained model

1. Feed the per-beam RSRP history as the multivariate target series.
2. Add range, angle, and velocity as **past** covariates. Supplying their future values would leak ground truth into the prediction.
3. Run zero-shot first, then train a small output head, and fine-tune the full model only if the head is not enough.
4. Repeat with sensing masked, shuffled in time, and delayed. If shuffled sensing performs as well as real sensing, the gain does not come from sensing.
5. Export the chosen model, for example to ONNX, and measure latency on the target hardware.

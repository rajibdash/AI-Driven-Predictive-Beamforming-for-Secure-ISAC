# Articles

[Back to the main README](../../README.md)

Articles that the owner of this repository added as background. They are not part of the [design baseline](../design-baseline.md). The sections below state what the source code takes from them.

**Copyright:** each article belongs to its authors or publisher. The [MIT licence](../../LICENSE) of this repository does not cover it.

| Article | Authors | File |
| --- | --- | --- |
| AI-Driven Predictive Beamforming for Secure ISAC in 6G Vehicular Networks | Junkai Zhang, Faheem A. Khan, Zhiqiang Wei, Zhen Qiao, Jianhua Guo, Xi Gao, Jiang Xue, Christos Masouros, and Zongben Xu | [PDF](zhang-predictive-beamforming-secure-isac.pdf) |

## Comparison with this study

The article is the closest prior work. It lets a network output the antenna weights, while this study forecasts the RSRP of 64 fixed beams and chooses one with rules.

| Point | Article | This study |
| --- | --- | --- |
| **Output** | Weight matrix of a fully digital 8 × 8 array | Beam ID from a codebook, sent by an analog array |
| **Input** | Channel estimates of the last 10 intervals of 20 ms | Beam reports of the last 1.28 s, every 20 to 160 ms, with 2 dB steps |
| **Who moves** | Two eavesdroppers. Three users stand still | The user. One eavesdropper stands still |
| **Channel** | Mostly line of sight | LOS, NLOS, and blockage by a truck |
| **Secrecy** | Mean of the worst-case secrecy rate, at least 1 bit/s/Hz | Outage of at most 5% at 1 bit/s/Hz, with an uncertain position |
| **Sensing** | Cramér-Rao bound in the loss function | Errors of a model in v1.0, and echoes in v2.0 |
| **Network** | Convolution, attention, and LSTM; 0.099 million parameters, trained without labels | GRU; 0.133 million parameters, trained on true RSRP |
| **Signalling in NR** | Not considered | Messages, deadlines, and cost of each measurement |

## What the source code takes from the article

| Idea | Where | Difference |
| --- | --- | --- |
| Worst-case secrecy rate over all users and eavesdroppers | [secure_weights.py](../../src/secure_isac/radio/secure_weights.py) | The user rate ends at the highest MCS, so too much power lowers secrecy |
| Weighted sum of secrecy and sensing, with a power limit and a penalty of 10 | The same file | The sensing error is relative to full illumination, as the article does not state how its two units are balanced. The penalty is squared |
| Gradient descent with known channels, as a reference | The same file | Checked against the closed solution for one user and one eavesdropper |
| Error bound of position and speed | [target_bound.py](../../src/secure_isac/radio/target_bound.py) | Uses the signal of the [sensing specification](../specs/sensing.md#signal), and a whole track |
| **Added here:** a sensing stream without user data | secure_weights.py | The article sends user data only |

Equations and results: [radio functions](../../src/secure_isac/radio/README.md#secure-weights). None of this changes P0 to P3 or a hypothesis of v1.0.

## Not taken over

| Point | Reason |
| --- | --- |
| **The network (TLSTM)** | Its weights need a digital array. Its layers could forecast the 64 beams instead, as a second opponent for the GRU. **Proposal:** compare it after M1.4, with the same data, loss, and five seeds |
| **Signalling cost of O(1)** | The article also uses channel estimates of the last 10 intervals as input. In NR, each needs reference symbols and a report, so this study charges them |
| **Inference time below the coherence time** | The article compares 0.050 ms with a coherence time of 0.136 to 0.161 ms, but its beams are updated every 20 ms. That is more than 100 coherence times. Such a beam can follow the angle, but not the phase of several paths |
| **Random split into 70%, 20%, and 10%** | The article does not say if samples of one trajectory can be in two sets. Here, sets never share a trajectory |
| **Numbers of its figures** | They are not used as expected values. The geometry and the transmit power are not fully stated |

Its open challenges match work that is planned here: conditions unlike the training data ([CC13](../use-cases.md#corner-cases)), and several users with secrecy limits (M4.8).

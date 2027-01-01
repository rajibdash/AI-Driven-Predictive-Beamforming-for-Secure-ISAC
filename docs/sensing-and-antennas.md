# Sensing modes, beams, and antennas

[Back to the main README](../README.md)

**Contents**

- [ISAC sensing modes](#isac-sensing-modes)
- [ISAC beamforming modes](#isac-beamforming-modes)
- [Antenna element configuration](#antenna-element-configuration)
- [Role of SRS in beamforming](#role-of-srs-in-beamforming)

## ISAC sensing modes

ISAC can sense in several ways, which differ in who sends, who receives, and where the target angle becomes known. This matters here because the beam ID needs the angle **at the serving base station**.

![Seven ISAC sensing modes with a legend: base station monostatic, base station to base station, downlink, uplink, device monostatic, device to device, and multistatic](images/isac-sensing-modes.svg)

For a transmitter at distance $`R_1`$ and a receiver at distance $`R_2`$ from the target, the echo power is:

```math
P_{\text{echo}} = \frac{P_{\text{tx}}\, G_{\text{tx}}\, G_{\text{rx}}\, \lambda^2\, \sigma}{(4\pi)^3\, R_1^2\, R_2^2\, L}
```

| Mode | Example distances | Echo power | Echo SINR after processing | Use for beam ID selection | Secrecy and privacy |
| --- | --- | ---: | ---: | --- | --- |
| **A. Base station monostatic** | 100 m, 100 m | −76.3 dBm | 54.2 dB | Direct: angle at the serving site | Target data stays in the base station |
| **B. Base station to base station** | 100 m, 300 m | −85.8 dBm | 48.2 dB | Angle must be converted from the second site | Target data crosses Xn |
| **C. Downlink, device receives** | 100 m, 50 m | −82.3 dBm | 48.7 dB | Indirect: the device must report | The device learns about the target |
| **D. Uplink, device sends SRS** | 50 m, 100 m | −89.3 dBm | 44.7 dB | Direct: angle at the serving site | Target data stays in the base station, but others can also receive SRS |
| **E. Device monostatic** | 50 m, 50 m | −95.3 dBm | 35.7 dB | Needs the device's position and orientation | The device holds the target data |
| **F. Device to device** | 50 m, 50 m | −95.3 dBm | 35.7 dB | Needs both device positions | Two devices hold the target data |
| **G. Multistatic** | Combination | Sum of views | Best of the views or higher | Useful when one path is blocked | More nodes to protect |

The devices transmit 23 dBm and the base stations 30 dBm. Values include 53 dB of processing gain and no clutter. Mode A includes self-interference at 110 dB isolation; mode E does not, so its value is an upper limit.

**Consequences for this study**

- Every mode exceeds the 30 dB clutter ceiling of the [SINR evaluation](system-budgets.md#sinr-evaluation-for-beam-id-selection). The choice therefore depends on isolation, timing, and privacy more than on power.
- **Mode A** is the main simulated mode in M3, because it gives the angle where it is needed. A [separate 16-channel receiver](specs/sensing.md#receiver) takes the echoes while the base station sends.
- **Mode D** is the second mode in M3. It needs no full-duplex radio, and the NVIDIA Aerial ISAC SDK provides measured SRS captures.
- **Modes B and G** are options for blockage and eavesdropper tracking in M4. A timing error of 10 ns between sites shifts the measured path by 3 m.
- **Mode C** is examined only for privacy, as a device that receives echoes can act as a sensing eavesdropper. **Modes E and F** are out of scope.

## ISAC beamforming modes

The sensing mode decides who sends and receives. The beamforming mode decides how the base station's antenna serves the user and the target.

![Calculated beam patterns with a legend: shared beam, time-shared beams, joint beam, and secure beam with a null towards the eavesdropper](images/isac-beam-modes.svg)

| Mode | When it applies | Effect on the user | Effect on sensing | Effect on secrecy |
| --- | --- | --- | --- | --- |
| **1. Shared beam** | User is the target | None | Full gain | Same as the data beam |
| **2. Time-shared beams** | Target is elsewhere, analog hardware | Loses the sensing symbols, 0.84% to 6.7% | Full gain during sensing | Sensing beam carries no user data |
| **3. Joint beam** | Target is elsewhere, amplitude control available | −1.0 dB, plus interference if the sensing stream is not cancelled | −6.8 dB | Part of the signal goes towards the target |
| **4. Secure beam with null** | Eavesdropper angle is known | −0.2 dB at 6° separation | Depends on target angle | Eavesdropper gain is strongly reduced |

If the target is also the eavesdropper, mode 3 points a data lobe at it. In that case the policy uses mode 2, or a sensing stream without user data.

## Antenna element configuration

The number of elements in a row sets the beamwidth, and so decides how quickly a beam becomes outdated and how near an eavesdropper can be. The study keeps 64 elements and 64 beam IDs and changes only the layout, so that differences come from the beam shape and not from gain or power.

![Three antenna layouts with 64 elements, their horizontal beam patterns, and a legend](images/antenna-elements.svg)

| Layout | Horizontal beamwidth | Vertical beamwidth | Role in the study |
| --- | ---: | ---: | --- |
| **8 × 8** | 12.7° | 13° | Control case: beams age slowly |
| **16 × 4** | 6.3° | 26° | Main case: balance of ageing and coverage |
| **32 × 2** | 3.2° | 53° | Hardest case: prediction is essential, and secrecy is best |

A wide row improves secrecy and angle accuracy, but it makes prediction more important. The wider vertical beam suits users on a road, and is less suitable for users on different floors or for drones.

## Role of SRS in beamforming

SRS is an uplink reference signal sent by the device. It supports this design in three ways:

| Use | How it works | Value for this study | Limit |
| --- | --- | --- | --- |
| **Beam quality for prediction** | The base station measures SRS on its receive beams and applies the result to the downlink | The network sees every measured beam, not only the four in a report | Needs calibrated transmit and receive chains, so that the best receive beam is also the best transmit beam |
| **Channel-based weights** | In TDD, the uplink channel gives the downlink weights, $`\mathbf{w} \propto \hat{\mathbf{h}}`$ | Can avoid codebook loss, up to 3.9 dB | Needs digital or hybrid hardware. At 120 km/h the channel phase is valid for only about 0.14 ms |
| **Sensing, mode D** | Echoes of SRS give target range and angle | No full-duplex radio needed | Device power is 7 dB lower |

- **Link budget:** at 100 m NLOS, SRS over the full 400 MHz arrives at 4.2 dB SINR, against 8.2 dB in the downlink. The device sends 7 dB less power, and the base station has a 3 dB lower noise figure. A narrower SRS bandwidth or averaging recovers the difference.
- **Overhead:** with analog beamforming, each receive beam needs its own SRS symbol, so 16 beams cost 16 symbols. Release 15 allows SRS only in the last 6 symbols of a slot, so this takes two DDDSU periods ([uplink limits](signalling.md#uplink-timing-and-3gpp-limits)). With digital reception, one symbol measures all 64 beams.
- **Secrecy:** SRS removes the need to report beam quality over the air. However, an attacker can send a false SRS to draw a beam towards itself, so the trust gate also compares the SRS angle with the sensed track.
- **Decision for this study:** at high speed, SRS is used to measure **averaged beam quality per beam ID**, not to calculate weights directly. M1 compares two inputs at equal overhead: CSI-RS with four-beam reports, and SRS measured at the base station. SRS-based weights are tested only at low speed in M4.

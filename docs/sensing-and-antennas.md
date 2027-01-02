# Sensing modes, beams, and antennas

[Back to the main README](../README.md)

**Contents**

- [ISAC sensing modes](#isac-sensing-modes)
- [ISAC beamforming modes](#isac-beamforming-modes)
- [Radio, antenna ports, and CSI-RS ports](#radio-antenna-ports-and-csi-rs-ports)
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

## Radio, antenna ports, and CSI-RS ports

**The radio is a simulated 5G NR base station at 28 GHz (FR2-1, TDD).** 28 GHz lies in the bands n257 (26.5 to 29.5 GHz) and n261 (27.5 to 28.35 GHz). No radio hardware is used, and no product is modelled.

| Part | v0.1 to v1.0 | v2.0 variant (M4.11) |
| --- | --- | --- |
| Antenna elements | 64, as 16 × 4 | 64, as 16 × 4 |
| Beamforming | Analog: one phase for each element | Hybrid |
| **Baseband ports** | **1**, connected to all 64 elements | **32**, each connected to 2 elements |
| Beams at one time | 1 | Up to 32 |
| Polarization | Not modelled. Its loss is part of the 10 dB of losses | Needed for [four layers of two devices](uplink-mu-mimo.md) |
| **CSI-RS for 64 beams** | 64 resources with **1 port** each | 1 resource with **32 ports**, sent with 2 analog settings |
| Symbols for all 64 beams | 64 | [5.3](system-budgets.md#variant-with-32-baseband-ports) |
| Device | 4 elements, 1 beam, 1 layer | To be defined with M4.11 |

```mermaid
flowchart TD
    A["1 baseband port"] --> B["64 phase shifters<br>weights of one beam ID"]
    B --> C["64 elements, 16 × 4"]
    C --> D["Round 1: SSB on 8 wide beams<br>8 of the 64 elements each"]
    D --> E["Device reports the 4 strongest wide beams"]
    E --> F["Round 2: 8 CSI-RS resources<br>1 port, 1 symbol, 1 narrow beam each"]
    F --> G["Device reports the 4 strongest narrow beams"]
```

**A beam is not a port.** With one port, each beam needs its own symbol, because the phase shifters can form only one beam at a time. 64 beams are therefore 64 CSI-RS resources, and not 64 ports. A CSI-RS resource has [at most 32 ports](system-budgets.md#variant-with-32-baseband-ports) in Release 17.

| CSI-RS for the narrow beams | Value |
| --- | --- |
| Ports, density | 1 port, 3 resource elements in each resource block |
| Resources | 64, in 8 sets of 8. Each set belongs to one wide beam |
| Place in the slot | Symbols 4 to 11, one beam in each |
| Report | The 4 strongest beams, as L1-RSRP |

### Carrier and TDD frame

The approved baseline uses **400 MHz**. The table compares it with a 100 MHz carrier at the same spacing of 120 kHz:

| Item | 400 MHz (baseline) | 100 MHz |
| --- | ---: | ---: |
| Resource blocks at 120 kHz | 264 | 66 |
| Occupied bandwidth | 380.16 MHz | 95.04 MHz |
| Channel bandwidth in n257 and n261 | Optional for the device | Required |
| Transmit power per resource element, at 30 dBm in total | −5.0 dBm | +1.0 dBm |
| SINR at 100 m NLOS | 8.2 dB | 14.2 dB |
| Downlink rate at 100 m NLOS, before overhead | 0.87 Gbit/s | 0.35 Gbit/s |
| CSI-RS resource elements for each beam | 792 | 198 |
| Range resolution of sensing, $`c/2B`$ | 0.37 m | 1.5 m |

- **Equal for both:** the 64 beams, the ports, the slots, the TDD pattern, the time of a beam change, and the share of symbols for measurement. They depend on the subcarrier spacing, and not on the bandwidth.
- **Different with 100 MHz:** if the total power stays at 30 dBm, each resource element gets 6 dB more. RSRP and SINR rise by 6 dB, which changes the secrecy results and the input of the model. The data sets, the training, and the reference values of P0 would have to be calculated again.
- **CSI-RS bandwidth:** it is configured in multiples of 4 resource blocks. 264 fits. For 66, the value 68 is configured, and the device uses only the 66 blocks of its bandwidth part.

One frame has the same structure for both bandwidths:

| TDD frame at 120 kHz | Value |
| --- | --- |
| Frame, slot | 10 ms with 80 slots of 0.125 ms |
| Pattern | `DDDSU`, 0.625 ms, 16 times in a frame |
| Special slot | 10 downlink, 2 guard, and 2 uplink symbols |
| Symbols in a frame | 832 downlink, 32 guard, and 256 uplink, in total 1,120 |
| SSB | 8 wide beams every 20 ms, in downlink symbols of slots 0 to 3 |
| Beam decision | Every 160 slots, which are 2 frames |

Sources: TS 38.101-2, Tables 5.2-1, 5.3.2-1, and 5.3.5-1 for bands and resource blocks; TS 38.214, 5.2.2.3.1, for the CSI-RS bandwidth; both Release 17. Rates and powers are calculated.

## Antenna element configuration

The number of elements in a row sets the beamwidth, and so decides how quickly a beam becomes outdated and how near an eavesdropper can be. The study keeps 64 elements and 64 beam IDs and changes only the layout, so that differences come from the beam shape and not from gain or power.

![Three antenna layouts with 64 elements, their horizontal beam patterns, and a legend](images/antenna-elements.svg)

| Layout | Horizontal beamwidth | Vertical beamwidth | Role in the study |
| --- | ---: | ---: | --- |
| **8 × 8** | 12.7° | 13° | Control case: beams age slowly |
| **16 × 4** | 6.3° | 26° | Main case: balance of ageing and coverage |
| **32 × 2** | 3.2° | 53° | Hardest case: prediction is essential, and secrecy is best |

A wide row improves secrecy and angle accuracy, but it makes prediction more important. The wider vertical beam suits users on a road, and is less suitable for users on different floors or for drones.

### Why 64 beams

**64 is the number of beam IDs, and not the number of beams measured in each period.** In the main setting, a period measures 8 wide beams on the SSBs and then 8 narrow beams, which takes [8 extra symbols](specs/measurement.md#measured-beams). The exhaustive sweep of all 64 is a comparison case. The model still forecasts all 64, so that a beam can be chosen that was not measured.

**Antenna: 64 elements give 64 orthogonal beams.** With half-wavelength spacing, a row of $`M`$ elements has $`M`$ beams that do not overlap at their peaks, $`2/M`$ apart in $`u`$. The 16 × 4 panel therefore has 16 directions along the road and 4 in elevation. The table compares other grids on the same panel, over all directions:

| Beams (horizontal × vertical) | Mean loss, horizontal | Mean loss, vertical | Largest loss of both | Symbols for a full sweep | Share of downlink, every 20 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 32 (16 × 2) | 1.25 dB | 6.97 dB | Gaps without coverage | 32 | 1.92% |
| **64 (16 × 4)** | **1.25 dB** | **1.18 dB** | **7.56 dB** | **64** | **3.85%** |
| 128 (32 × 4) | 0.30 dB | 1.18 dB | 4.58 dB | 128 | 7.69% |

The loss is the distance from the peak gain to the gain of the best beam, calculated with the gain formula of the [codebook](specs/codebook.md#gain). Fewer beams of this width leave gaps. Twice as many gain 0.95 dB on average but double the cost of a full sweep, and neighbouring beams then overlap.

**3GPP: 64 beams fit into one configuration.** The limits are from TS 38.331, Release 17:

| Item | Limit | Use here |
| --- | ---: | --- |
| SSB positions in a burst (`longBitmap`) | 64 | 8 wide beams. DDDSU leaves [at most 48](signalling.md#uplink-timing-and-3gpp-limits), so the narrow beams use CSI-RS |
| CSI-RS in one resource set | 64 | One set could hold the whole sweep. The second round uses sets of 8 |
| Configured TCI states | 128 | 64 narrow and 8 wide beams. 128 narrow beams would leave none for the wide ones |

**What 64 does not mean.** A road user mostly needs the 16 beams of one row, so [Top-K accuracy](specs/codebook.md#beam-id-to-direction) is compared with a random choice among 16 and not 64. The number is a design choice for this panel, and not a requirement of 3GPP.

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

# Uplink MU-MIMO with DDDSU

[Back to the main README](../README.md)

**Contents**

- [Three configurations](#three-configurations)
- [Check against sources](#check-against-sources)
- [What the base station needs](#what-the-base-station-needs)
- [Uplink resources in DDDSU](#uplink-resources-in-dddsu)
- [Calculated rates](#calculated-rates)
- [Why beam prediction matters here](#why-beam-prediction-matters-here)
- [Impact on the layers](#impact-on-the-layers)
- [Proposed work](#proposed-work)

**Status:** draft for review. This page is a proposal, and not part of [baseline B1](design-baseline.md). Nothing on it is built. Values are calculated with the codebook of this study, and are not simulated.

Two devices send on the same resource blocks at the same time. The base station separates them by their direction. H1 to H4 cover the downlink only and do not change.

## Three configurations

**How the names are read** (confirmed by the owner on 2027-01-01): ports are counted per device, and layers over all devices of a group. A device can never send more layers than it has ports, so "1 port, 2 layers" needs two devices.

| ID | Name | Devices × layers each | Precoding in the device | 3GPP, Release 17 |
| --- | --- | --- | --- | --- |
| **U1** | 1 port / 2 layers | 2 × 1 | None | One SRS port, and one DM-RS port for each device |
| **U2** | 2 ports / 2 layers | 2 × 1 | One layer over two ports. TPMI 0 and 1 use one port only. TPMI 2 to 5 combine both, and need a device that sends **coherently** on its two ports | TS 38.211, Table 6.3.1.5-1 |
| **U3** | 2 ports / 4 layers | 2 × 2 | Two layers over two ports. TPMI 0 sends one layer on each port. TPMI 1 and 2 need a coherent device | TS 38.211, Table 6.3.1.5-4 |

One device with 2 ports and 2 layers is single-user MIMO. It is the reference for U3, and not an own configuration. All three fit into one DM-RS symbol, because type 1 offers four ports in it (TS 38.211, Table 6.4.1.1.3-5). U3 uses all four.

## Check against sources

Checked on 2027-01-01. **No source was found that uses the names "1 port / 2 layers", "2 ports / 2 layers", and "2 ports / 4 layers" in this way.** The reading above follows from the rules below, and the owner has confirmed it.

| Statement | Result | Source |
| --- | --- | --- |
| A device needs two SRS ports for two uplink layers | Confirmed | [Amarisoft, NR SA UL MIMO](https://tech-academy.amarisoft.com/NR_SA_ULMIMO.html) |
| Two-port precoding exists for one and for two layers | Confirmed | TS 38.211, 6.3.1.5 |
| The precoders that are allowed depend on the coherence reported by the device | Confirmed. The TPMI numbers of each class are from TS 38.212, which was **not** checked | TS 38.214, 6.1.1.1 |
| Four layers fit into one DM-RS symbol of type 1 | Confirmed | TS 38.211, Table 6.4.1.1.3-5 |
| At mmWave, several layers to one user bring little, and several users are needed | Confirmed for the downlink. It supports U1 and U2, and makes **U3 the least certain** | [Full-stack hybrid beamforming](https://ar5iv.labs.arxiv.org/html/2010.06836) |

The order U1, U2, U3 is also the proposed order of work: each step adds one requirement, first several devices, then two ports, and then two polarizations.

## What the base station needs

| Requirement | v1.0 | Needed |
| --- | --- | --- |
| Baseband ports | 1, so one layer and one direction at a time | At least as many as layers: 2 for U1 and U2, and 4 for U3. The [32-port variant](system-budgets.md#variant-with-32-baseband-ports) (M4.11) meets this |
| Polarization | Not modelled. It is part of the 10 dB of losses | **U3 needs two polarizations.** With one strong path, two layers of one device can only be separated by polarization |
| Receiver | One beam for each device | MMSE over all ports, with the channel from the DM-RS |
| Channel model | Downlink SINR for each beam | Complex uplink channel for each port, device, and polarization |

## Uplink resources in DDDSU

One period of 0.625 ms has 16 uplink symbols: 2 in the special slot, and 14 in the uplink slot.

| Use of the uplink slot, for each period | Symbols |
| --- | ---: |
| PUCCH with HARQ-ACK and beam reports (assumed) | 1 |
| DM-RS for up to 4 layers | 1 |
| PUSCH data | 12 |
| SRS for the choice of devices and TPMI | In the 2 symbols of the special slot |

- **Data share:** 12 of 70 symbols, or 17.1%. With 264 resource blocks, this gives 60.8 million resource elements per second and layer.
- **Grant:** only grants in slots 0 and 1 reach uplink slot 4, as the device needs 36 symbols to prepare ([uplink limits](signalling.md#uplink-timing-and-3gpp-limits)). The two devices must therefore be chosen at least 3 slots, or 0.375 ms, before they send.
- **Conflict:** the special slot also carries SRS for beam measurement. A 16-beam sweep and the SRS for MU-MIMO cannot use the same symbols.

## Calculated rates

For two devices with equal SINR $`\gamma`$ and a correlation $`\rho^2`$ between their directions, the MMSE receiver gives each layer:

```math
\gamma_{\text{MMSE}} = \gamma\left(1 - \rho^2\,\frac{\gamma}{1+\gamma}\right), \qquad \rho^2 = \left|\frac{\sin(16\,\pi\Delta u/2)}{16\,\sin(\pi\Delta u/2)}\right|^2
```

$`\Delta u`$ is the difference of the panel coordinate $`u_h`$, and 0.125 is the distance of two beams. The table shows the sum rate in bit/s/Hz, and the gain over **two one-port devices that share the band**. Each of them then sends with full power on half of the band, and gains 3 dB.

| Uplink SINR of one device | $`\Delta u`$ | Shared band | U1 | U2, upper limit | U3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| **4.2 dB** (100 m NLOS) | 0 | 2.6 | 1.6 (−41%) | 1.8 (−33%) | 2.6 (−2%) |
| | 0.0625 | 2.6 | 3.0 (+14%) | 4.3 (+63%) | 4.0 (+52%) |
| | 0.125 | 2.6 | 3.7 (+41%) | 5.3 (+100%) | 4.8 (+83%) |
| **15 dB** | 0 | 6.0 | 2.0 (−67%) | 2.0 (−67%) | 3.8 (−36%) |
| | 0.0625 | 6.0 | 8.7 (+44%) | 10.6 (+76%) | 13.7 (+128%) |
| | 0.125 | 6.0 | 10.1 (+67%) | 12.0 (+100%) | 16.3 (+171%) |

At 4.2 dB and one beam distance, U1 gives about 226 Mbit/s for both devices together, and U3 about 294 Mbit/s.

**Assumptions:** one path for each device, perfect channel knowledge, equal power of both devices, and the rate limit of 7.4 bit/s/Hz. U2 assumes a coherent device and the full 3 dB from two ports that add in phase. **Without coherence, U2 gives about the rate of U1**, apart from the choice of the better port. U3 assumes perfect polarization and half of the power for each layer.

**Design consequences**

1. **Two devices in the same direction lose rate.** At 4.2 dB, U1 is 41% worse than sharing the band. The choice of the pair decides if MU-MIMO helps.
2. **At the cell edge, U2 is better than U3, if the device is coherent.** Otherwise U3 is better in this calculation. Power is the limit there, so 3 dB more SINR is worth more than a second layer. At 15 dB, U3 is better.

3. **One DM-RS symbol may be too few at 120 km/h.** The largest Doppler shift at 28 GHz is 3.1 kHz. The channel then stays similar for about 0.14 ms (0.42 divided by the Doppler shift), which is close to one slot of 0.125 ms. A second DM-RS symbol would reduce the data symbols from 12 to 11, or the rates by 8%. The simulation must test both.

## Why beam prediction matters here

The receiver can follow the channel in every slot, because it measures the DM-RS. The **choice of the pair, the TPMI, and the MCS** cannot: it is made before the slot, from older information.

Two cars that pass each other at 120 km/h and 100 m distance change their $`\Delta u`$ by 0.013 in 20 ms and by 0.107 in 160 ms. The second value is 85% of the distance between two beams. A pair that could be separated at the last measurement may be in the same beam when it sends. The forecast of this study gives the beam of both devices at the time of sending, which is exactly what the choice needs.

**Possible hypothesis (proposal H5):** with a measurement period of 160 ms, choosing pairs by forecast gives a higher uplink sum rate than choosing them by the last report. The limit must be set before the first simulation.

## Impact on the layers

| Layer | Change |
| --- | --- |
| **RRC** | One or two SRS ports, codebook transmission, highest number of layers by device capability |
| **MAC, scheduler** | Chooses pairs by forecast, estimates the SINR after MMSE, and sets TPMI, DM-RS port, MCS, and power. Extends [A3, A5, and A6](scheduler.md#rrm-algorithms-in-the-scheduler) |
| **PHY** | MMSE receiver over all ports, and channel estimation for up to 4 DM-RS ports |
| **Secrecy** | The secrecy test covers the downlink. Uplink secrecy depends on the direction of the **device** beam, and would need its own model |

## Proposed work

| Step | Content | Needs |
| ---: | --- | --- |
| 1 | Uplink channel for 32 ports and two polarizations, for several devices | Decision on the scope |
| 2 | TPMI choice and MMSE receiver for U1 to U3, in Python, with tests against the equation above | 1 |
| 3 | Uplink resources in DDDSU with PUCCH, DM-RS, and SRS | 1 |
| 4 | Choice of pairs by last report, by forecast, and with perfect knowledge | 2, 3, and M1.5 |
| 5 | The same functions in C++, with equal results | 4 and M0.8 |

The roadmap plans several users and 32 ports for v2.0 (M4.8 and M4.11). Steps 1 to 4 could start earlier, as they use only parts of v0.2.

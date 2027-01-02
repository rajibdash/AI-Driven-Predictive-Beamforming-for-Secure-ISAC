# Use cases and corner cases

[Back to the main README](../README.md)

**Contents**

- [Use cases](#use-cases)
- [Corner cases](#corner-cases)

The figure shows one decision from measurement to transmission. It uses the values of the [worked example](beam-selection.md#how-the-beam-id-is-chosen):

![Six steps of an AI-driven secure beam decision: measure, sense and check trust, predict, forecast beams 17 to 20, apply the secrecy limit, and transmit on beam 18](images/ai-beam-pipeline.svg)

## Use cases

![Eight use cases with a legend: moving vehicle, slow user, blockage, eavesdropper, separate target, many users, neighbouring cell, and sensing privacy](images/use-cases.svg)

| ID | Use case | Question answered | Policies | Main measure | Release |
| --- | --- | --- | --- | --- | --- |
| **UC1** | Vehicle at 30 to 120 km/h, both user and target | How much less often can beams be measured? | P0, P1, P2 | Mean regret | v1.0 |
| **UC2** | Slow or stationary user | Is prediction unnecessary here? | P0, P1 | Regret and probing overhead | v1.0 |
| **UC3** | Blockage by a building or vehicle | Is the alternative path chosen in time? | P0, P1, P2 | Regret during blockage | v1.0 |
| **UC4** | Passive eavesdropper near the user | What does secrecy cost in throughput? | P2, P3 | Secrecy outage and throughput | v1.0 |
| **UC5** | Target separate from the user | How are power and beams shared? | P2, P3 | Rate and sensing error | v2.0 |
| **UC6** | Many users in one cell | Do deadlines and fairness hold? | P0 to P3 | T2 misses, 5th percentile rate | v2.0, v3.0 |
| **UC7** | Beam collision with a neighbouring cell | Does predicted interference change the beam ID? | P1, P3 | SINR | v2.0 |
| **UC8** | Sensing privacy | What can an outsider learn about the target? | P2, P3 | Adversary's position error | v2.0 |
| **UC9** | Drone as the user, and as the target. Not in the figure | Do beam prediction and sensing also work in three dimensions? | P0, P1, P2 | Regret and position error, by height | v2.0 |

### UC9: drone

The study is built for vehicles on a road. This table shows what a drone needs in addition. Nothing of it is built:

| Part | State today | Needed for UC9 | Work item |
| --- | --- | --- | --- |
| **Beams** | The 16 × 4 array has one row of beams centred 29° above the horizon. For heights up to 120 m at 50 to 200 m ground distance, the calculated gain is 3.9 to 7.5 dB below the peak, straight ahead and between two columns. On the road it is 3.9 to 4.2 dB. A constant element gain is assumed | Element pattern at high angles, and a check of the array tilt | M3.9 |
| **Movement** | Straight lane at a height of 1.5 m | Flights with climbs, turns, hovering, and wind | M3.9 |
| **Channel** | Street path loss with walls and scatterers near the road | Air-to-ground model. Candidates to check: TR 36.777, and the sensing channel of TR 38.901 in Release 19 | M3.9 |
| **Sensing** | Azimuth, range, and radial speed, [but not elevation](specs/sensing.md#receiver). A small drone reflects 30 dB less than a car | Receive channels in both directions, or a beam sweep in elevation | M3.10 |
| **Tracking** | Position and speed along and across the road | Height and vertical speed | M3.10 |
| **Forecast** | Networks trained on roads | New training data. The result of the road networks is reported next to it | M3.11 |

**Two cases are kept apart.** A drone that is a user reports its RSRP. A drone that is only a target does not, so it can be found by echoes only.

## Corner cases

Corner cases test the policy where its assumptions fail. Each one becomes an automated test with a fixed input and an expected reason code.

![Eight corner cases with a legend and the expected reaction of the beam policy](images/corner-cases.svg)

| ID | Condition | Expected reaction | Passes when | Release |
| --- | --- | --- | --- | --- |
| **CC1** | No beam ID meets the secrecy limit | P0 beam with PDCP ciphering | Interval is counted as a secrecy outage | v1.0 |
| **CC2** | Sudden blockage | Best active beam now, other beams after the next measurement | No extra search in the main setting, and recovery time is reported | v1.0 |
| **CC3** | Sensed target is not the user | Trust gate rejects sensing | Output equals P1 | v1.0 |
| **CC4** | Two targets fit the user equally well | Sensing is masked | Output equals P1 | v1.0 |
| **CC5** | Sensing data is too old | Sensing is masked | Output equals P1, with the age in the reason code | v1.0 |
| **CC6** | False SRS or spoofed sensing | Input is rejected when angle and track disagree | False beam ID is not selected; detection rate is reported | v2.0 |
| **CC7** | User lies between two beams | Current beam is kept below a 1 dB gain | No repeated switching | v1.0 |
| **CC8** | Very close user: at 20 m and 120 km/h, a beam of the 16 × 4 array lasts 66 ms | Horizon is shortened | No forecast is used beyond the beam's life | v2.0 |
| **CC9** | Prediction misses T2 | Older valid forecast, otherwise current beam | No slot decision is lost | v1.0 |
| **CC10** | HARQ-ACK for the beam switch is missing | DCI is sent again on the old beam, then on the new one, then P0 | Contact is restored whether the DCI or the ACK was lost | v2.0 |
| **CC11** | Beam report is missing | Sample is marked invalid | Forecast runs with a mask and larger uncertainty | v1.0 |
| **CC12** | Low confidence in all beams | Top-K probing, then search, in the [extended setting](specs/policy.md#main-and-extended-setting) | Probing cost is charged to the policy | v1.0 |
| **CC13** | New site, unlike the training data | Calibration check fails, return to P0 | P0 performance is kept | v1.1 |
| **CC14** | Cell radius above 570 m, or SSB in uplink symbols | Configuration is rejected | Error names the 3GPP limit | v1.0 |
| **CC15** | PDCP ciphering is inactive and no beam is secure | User data is paused | No user data is sent | v1.0 |
| **CC16** | Device is turned or covered by a hand | Level drops on all beams, so the beam ID is kept | No false beam change | v2.0 |
| **CC17** | Forecast contains a missing number, or a deviation outside 0.5 to 15 dB | Forecast is rejected, and the older one or the best active beam is used | Reason code is `INVALID`, and no slot decision is lost | v1.0 |
| **CC18** | Forecast errors are larger than stated, in two windows in a row | Return to P0 at the next measurement | Reason code is `MODEL_CHECK`, and the model stays off until a person switches it on | v1.0 |
| **CC19** | A person switches the AI off | Return to P0 at the next measurement | Output equals P0, with reason code `AI_OFF` | v1.0 |

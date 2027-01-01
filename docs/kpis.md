# KPIs, PM counters, and events

[Back to the main README](../README.md)

**Status:** draft for review. Names of 3GPP counters were checked in TS 28.552 version 17.17.0 (Release 17) and 19.9.0. New names and limits on this page are proposals of this study.

**Contents**

- [Why new KPIs are needed](#why-new-kpis-are-needed)
- [Existing counters that are affected](#existing-counters-that-are-affected)
- [True and false decisions](#true-and-false-decisions)
- [New KPIs](#new-kpis)
- [New events](#new-events)
- [Graphs](#graphs)
- [Simulation and live network](#simulation-and-live-network)
- [Sources](#sources)

## Why new KPIs are needed

Mean regret shows **how much** rate is lost. It does not show whether the loss comes from a late switch, a wrong beam, a false switch, or the secrecy limit. Two policies with equal regret can fail for different reasons, and need different corrections.

The standard counters do not close this gap. Neither version of TS 28.552 mentions beam failure, CSI-RS, sensing, or secrecy.

**The hypotheses do not change.** H1 to H4 are decided by the measures in the [evaluation plan](evaluation.md#research-questions-and-hypotheses). The KPIs on this page explain those results.

## Existing counters that are affected

| Counter in TS 28.552 | Meaning | Expected effect | Why it is not enough |
| --- | --- | --- | --- |
| `DRB.UEThpDl` | Mean downlink user rate | Higher with good prediction | Also changes with load and traffic |
| `CARR.PDSCHMCSDist` | Resource blocks per MCS | More blocks at high MCS | Does not name the beam |
| `TB.IntialErrNbrDl`, `TB.TotNbrDlInitial` | First transmission errors and total (3GPP spelling) | Errors rise after a wrong beam | Link adaptation hides part of the error |
| `RRU.PrbTotUl` | Uplink load | Lower with fewer reports | Mixed with user data |
| `L1M.SS-RSRP`, `MR.NRScSSSINR` | Level and SINR of SSB | Little change | Covers the 8 wide beams, and not the 64 narrow beams |
| `MR.IntraCellSSBSwitchReq`, `MR.IntrCellSuccSSBSwitch` | SSB beam switches, requested and successful | **Does not count this design** | Steps on a MAC CE. This study switches narrow beams by DCI |
| `PEE.Energy` | Energy of the equipment | Higher with a sensing receiver and inference | Not split by function |

The related KPIs in TS 28.554 are the RAN user throughput (6.3.6) and the data energy efficiency of the NG-RAN (6.7.1).

## True and false decisions

In simulation, the true quality of every beam is known. Each decision is compared with it at the time the beam is used.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 260, "padding": 10}}}%%
flowchart TB
    A["True SINR of previous, chosen, and best allowed beam"] --> B{{"Best at least 1 dB above previous beam?"}}
    B -->|yes: switch needed| C{{"Was the beam switched?"}}
    B -->|no: not needed| D{{"Was the beam switched?"}}
    C -->|no| MS(["MISSED_SWITCH"])
    C -->|yes| E{{"Chosen beam within 1 dB of best?"}}
    E -->|yes| TS(["TRUE_SWITCH"])
    E -->|no| WB(["WRONG_BEAM"])
    D -->|no| TK(["TRUE_KEEP"])
    D -->|yes| FS(["FALSE_SWITCH"])
```

**Why 1 dB:** it is the switching margin of the [policy](specs/policy.md#steps-at-each-decision). TR 38.843 uses the same margin to count a predicted beam as correct.

**Why "best allowed":** P3 may refuse the strongest beam for secrecy. This must not count as a prediction error, so P3 is compared with the best beam that passes its secrecy test. The remaining loss is assigned to secrecy. For P0 to P2, all beams are allowed.

The same idea applies to the other three decisions:

| Decision | Positive means | True if | False positive | False negative |
| --- | --- | --- | --- | --- |
| **Blockage warning** (P2, P3) | A start of blockage is predicted | Full blockage starts within 200 ms of the predicted start | False alarm | Blockage without warning |
| **Trust gate** | Sensing of the user is accepted | The record belongs to the user, and the angle error is at most 1.6°, a quarter of the beamwidth | **False accept:** the model receives a wrong position | **False reject:** useful data is lost |
| **Secrecy test** (P3) | A beam is claimed as secure | Its outage with the true mean SINR values is at most 5% | **False secure** | **Missed secure beam:** rate is lost |

**False secure is not a failure of H4 by itself.** H4 limits the average outage over all claimed beams to 5%, and not the outage of each decision. The share of false secure decisions shows how the average is reached.

## New KPIs

| ID | KPI | Calculation | Why it is needed |
| --- | --- | --- | --- |
| **K1** | Switch precision | TRUE_SWITCH / (TRUE_SWITCH + WRONG_BEAM + FALSE_SWITCH) | Shows whether a policy is right when it acts |
| **K2** | Switch recall | TRUE_SWITCH / (TRUE_SWITCH + WRONG_BEAM + MISSED_SWITCH) | Shows whether it acts when needed. P0 at 160 ms is expected to fail here |
| **K3** | False switches per minute | FALSE_SWITCH / evaluated time | Each switch costs two downlink slots and one DCI |
| **K4** | Rate lost by cause | Regret split by class, as below | Shows what to improve first |
| **K5** | Warning time | Start of full blockage minus time of the first correct warning, in ms | A correct warning that comes too late has no value |
| **K6** | Warning precision and recall | From the blockage classes | A system that always warns has full recall and no use |
| **K7** | False accept and false reject rate | From the trust gate classes | The gate can fail in both directions |
| **K8** | False secure share | False secure / claimed secure | The most serious error for a secure system |
| **K9** | Unusable beam share | Share of chosen beams that the device cannot use at once, see [finding F2](review-status.md#findings-of-the-cross-check) | A correct forecast has no value if the device must first measure the beam |
| **K10** | Net gain | Rate gained against P0, minus sensing, measurement, and switching cost | The only value that matters to an operator |

**Split of the regret (K4).** With the rate of the best beam $`R_{b^\star}`$, the best allowed beam $`R_a`$, and the chosen beam $`R_{\hat b}`$:

```math
\rho = \underbrace{\frac{R_{b^\star} - R_a}{R_{b^\star}}}_{\text{secrecy}} + \underbrace{\frac{R_a - R_{\hat b}}{R_{b^\star}}}_{\text{decision}}
```

The decision part is added up separately for each switch class. Intervals with `NOT_SECURE` have no allowed beam, and form a separate class.

**Rate and dB can disagree.** At 100 m LOS, many beams exceed the highest MCS. A switch can then be needed by the 1 dB rule without any change in rate. K1 and K2 are therefore always shown together with K4.

**From TR 38.843,** Top-1, Top-K, and the accuracy with a 1 dB margin are also reported, so that results can be compared with the 3GPP study.

## New events

An event is one record for one decision. It allows a single wrong switch to be traced, which a counter cannot do.

| Event | Written when | Main content | Needed for |
| --- | --- | --- | --- |
| `BEAM_DECISION` | Every decision | Old and new beam, reason code, Top-1 probability, age of the input | K1 to K4 |
| `BEAM_OUTCOME` | The beam was used | Switch class, regret, SINR difference | K1 to K4 |
| `BLOCKAGE_WARNING` | A warning starts or ends | Predicted start and real start | K5, K6 |
| `SENSING_GATE` | Each sensing update | Accepted or not, reason code, age, true error | K7 |
| `SECRECY_DECISION` | Each P3 decision | Claim, predicted and true outage | K8 |
| `FALLBACK` | A fallback starts or ends | Cause and duration | K4, K10 |

The events add no new record. They are views of the [`BeamDecision` and `Evaluation` records](specs/records.md), so data is stored once.

## Graphs

| ID | Graph | Horizontal axis | Vertical axis | What it decides |
| --- | --- | --- | --- | --- |
| **G14** | True and false switches | P0 to P3 | Decisions per minute, by class | Whether a policy switches correctly, or only more often |
| **G15** | Rate lost by cause | P0 to P3 | Regret in points, stacked by cause | Where the remaining loss comes from |
| **G16** | Blockage warning | False alarms per minute | Share of blockages with a warning, and warning time in a second panel | Whether sensing warns early enough |
| **G17** | Trust gate errors | Sensing angle error | False accept and false reject rate | At which error sensing becomes harmful |
| **G18** | Claimed against real secrecy | Predicted outage | Observed outage | Whether a secrecy claim can be trusted |
| **G19** | Net gain against P0 | Each gain and cost | Points of net throughput | Whether the effort is worthwhile |

G14 to G19 are also listed in the [evaluation plan](evaluation.md#planned-graphs).

## Simulation and live network

| Needed value | In simulation | In a live network |
| --- | --- | --- |
| True best beam | Known | Only from an occasional sweep of all 64 beams, at 64 symbols each |
| Start of a blockage | Known | Estimated from a sudden drop of L1-RSRP |
| True position of the user | Known | Only with a test device |
| Eavesdropper's SINR | Known | **Never known** |

K1 to K7 can therefore be estimated in a live network, with extra measurements. **K8 exists only in simulation.** An operator must not read a secrecy claim as a measured value.

## Sources

- [TS 28.552](https://www.3gpp.org/ftp/Specs/archive/28_series/28.552/), 5G performance measurements
- [TS 28.554](https://www.3gpp.org/ftp/Specs/archive/28_series/28.554/), 5G end to end KPIs
- [TR 38.843](https://www.3gpp.org/ftp/Specs/archive/38_series/38.843/) version 18.0.0, clause 6.3, KPIs of AI beam prediction

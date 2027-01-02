# Review status

This page tracks the approval of each page. All other work is tracked in the [work breakdown](roadmap.md#work-breakdown).

The owner approved [baseline B1](design-baseline.md) on 2027-01-01. It includes every page needed for v0.1, so implementation can start. The date in the column **Approved** is the date of approval.

| Level | Meaning |
| --- | --- |
| **Format** | Links, tables, equations, and diagrams work |
| **Values** | Numbers were recalculated, or sources were checked |
| **Approved** | Rajib Kumar Dash has read and accepted the page |

## Pages needed for v0.1

Listed in the proposed order of review. All have passed the format check.

| Order | Page | Values | Approved | Known open points |
| ---: | --- | --- | --- | --- |
| 1 | [scenario.md](specs/scenario.md) | Recalculated | 2027-01-01 | Foliage and blockage losses are assumed values |
| 2 | [codebook.md](specs/codebook.md) | Recalculated | 2027-01-01 | Wide beams use 8 elements at full power, which needs stronger amplifiers than the narrow beams |
| 3 | [measurement.md](specs/measurement.md) | Recalculated | 2027-01-01 | The measurement error of 1 dB does not depend on SINR |
| 4 | [records.md](specs/records.md) | Checked against the other specifications | 2027-01-01 | None known |
| 5 | [System budgets](system-budgets.md) | Main link values confirmed, others calculated once | 2027-01-01 | The isolation of 110 dB and the clutter values are assumptions |
| 6 | [Signalling](signalling.md) | Uplink limits and 3GPP entries checked in Release 17 | 2027-01-01 | O-RAN, FAPI, and Xn entries are not checked. They do not affect v1.0 |
| 7 | [Evaluation plan](evaluation.md) | Simple model calculated once | 2027-01-01 | None known |
| 8 | [Roadmap](roadmap.md) | Totals checked | 2027-01-01 | Story points are first estimates |

## Pages needed later

| Page | Values | Approved | Known open points |
| --- | --- | --- | --- |
| [sensing.md](specs/sensing.md) | Recalculated | 2027-01-01 | The alignment offset of 0.25° is assumed, and the search for the truck is not modelled |
| [predictor.md](specs/predictor.md) | Sizes recalculated | 2027-01-01 | Training settings are starting values |
| [Datasets](datasets.md) | Facts read from the project websites on 2027-01-01 | Not yet | Files not downloaded. Licences are unclear. The choice is a proposal |
| [ML requirements](ml-requirements.md) | Checked against the specifications | 2027-01-01 | The limits for uncertainty are starting values without an external source |
| [policy.md](specs/policy.md) | Recalculated | 2027-01-01 | Secrecy values assume a perfect user forecast |
| [Architecture](architecture.md) | Checked against policy.md | 2027-01-01 | None known |
| [Software architecture](software-architecture.md) | Checked against records.md and policy.md | 2027-01-01 | New page |
| [Design baseline](design-baseline.md) | P0-SSB calculated by one program only | 2027-01-01 | New page |
| [Use cases](use-cases.md) | Not rechecked | Not yet | None known |
| [Sensing modes and antennas](sensing-and-antennas.md) | Calculated once | Not yet | None known |
| [Beam selection](beam-selection.md) | Flowcharts checked against policy.md | 2027-01-01 | None known |
| [Cross-layer model](cross-layer-model.md) | Calculated once | Not yet | None known |
| [Scheduler](scheduler.md) | Calculated once | Not yet | Task times are planning values |
| [Operator benefits](operator-benefits.md) | Interruption times recalculated, others calculated once | Not yet | Gains use the simple model, and not the road scenario |
| [Open-source models](open-source-models.md) | Licences checked on 2027-01-01 | Not yet | Licences of DeepSense 6G and LWM are unclear |
| [AI safety](ai-safety.md) | Collected from the other pages | Not yet | New page. The window of SG11 is a starting value |
| [Traceability](traceability.md) | All IDs checked for completeness | Not yet | Five gaps are listed on the page |
| [Limitations](limitations.md) | Collected from the other pages | Not yet | New page |
| [Vendors](vendors.md) | Public pages opened on 2027-01-01, except Ericsson | Not yet | New page. Vendor figures are not reproduced |
| [Research notes](research-notes.md) | Sources not read in full | Not yet | **Novelty** against IEEE paper 11717704 is not resolved |
| [KPIs and events](kpis.md) | 3GPP counter names checked in two releases | Not yet | Limits for a correct warning (200 ms) and correct sensing (1.6°) are proposals |
| [End to end](end-to-end.md) | Slot times calculated | Not yet | Layers left out of v1.0 are listed on the page |
| [Uplink MU-MIMO](uplink-mu-mimo.md) | Rates calculated once | Not yet | New page. A proposal outside the baseline |
| [Design review](design-review.md) | Compared with the other pages and the code | Not yet | New page. Each row needs a decision |

"None known" means that no problem has been found so far. It does not mean that the page is correct.

## Findings of the cross-check

All pages were compared with each other and with the Release 17 texts on 2027-01-01. F1 to F5 were decided by the owner on 2027-01-01, and the specifications were changed. F6 to F11 and F14 have a choice in [baseline B1](design-baseline.md#choices-made-for-the-freeze), approved on 2027-01-01.

**Decided (D16 to D20)**

| ID | Finding | Evidence | Decision |
| --- | --- | --- | --- |
| **F1** | **Every new forecast would be late.** The [policy](specs/policy.md) rejects a decision later than 1.625 ms before use (earlier value). With use at 3.375 ms the limit is 1.75 ms, but the forecast is ready at 2.6 ms. The two slots of advance scheduling are also missing | Calculated from the slot table | Use the new beam at **4.0 ms** for P1 to P3 and **2.75 ms** for P0. Set T2 to 1.0 ms before use. The forecast is then made for t + 14 ms and t + 34 ms. The user moves only 2 cm more |
| **F2** | **A predicted beam may be unknown to the device.** It can switch quickly only to a beam it has reported | TS 38.133, 8.15.2. Simulated for a perfect predictor at 160 ms, 100 m NLOS: regret is 4.8% if only reported narrow beams are allowed. This already equals the limit of H1a | Link each narrow beam to its wide SSB beam, and report 4 wide beams in each round. Regret of the perfect predictor is then 0.2%. Record `beam_usable` in each decision |
| **F3** | **Only 8 beams are active at a time.** Another beam needs up to 24.75 ms more | TS 38.214, 5.1.5; TS 38.133, 8.15.3 | Keep the 8 most likely beams active, and charge the delay for others. A beam outside this set is usable after 28.75 ms. P0 regret during blockage rises from 12.0% to 13.1% |
| **F4** | **The secrecy test does not fit its time.** 0.1 ms is planned | 1.0 ms measured for one user, 53 ms for 64 users, with unoptimized code | Calculate limits per beam in advance, see the [secrecy test](specs/policy.md#secrecy-test) |
| **F5** | **The fallback search contradicts decision D7.** [CC2](use-cases.md#corner-cases) and the [scheduler](scheduler.md#how-missed-deadlines-are-avoided) start a P0 search, but the main setting allows none | Comparison of pages | Main setting: best active beam until the next measurement. Search only in the extended setting |

**Found during implementation**

| ID | Finding | Evidence | Decision |
| --- | --- | --- | --- |
| **F15** | **Slow users could stop or drive backwards.** Nothing limited the [speed variation](specs/scenario.md#road-and-movement), so the deviation grew with time | Counted with the simulator, 1,000 users per condition. At 30 km/h, 5% (25 m) to 35% (200 m) would stop before the end of the path. At 60 km/h it is 1% at 100 m and 5% at 200 m, and at 120 km/h none | **D34:** limit the speed to between 50% and 150% of its nominal value |
| **F16** | **Names and inputs of some functions differ from the [software architecture](software-architecture.md#python-interfaces).** The page names `path_sinr(paths, layout)`, and the code has `path_sinr_db` with the unit in its name. Most functions also receive their settings as an input, such as `make_trajectory(radio, scenario, seed)` | Comparison of page and code after M0.5. Results are not affected | **D35:** correct the page. Rule 2 forbids global variables, so settings must be passed in |
| **F17** | **The simple regret table uses an old delay.** The [evaluation plan](evaluation.md#operating-region) calculated it with a new beam 3.4 ms after the measurement. D16 later set 2.75 ms for P0 | Recalculated with 2.75 ms: 10.1% in place of 10.2% at 100 m and 160 ms. The largest change is 0.5 points. The P0 reference of 9.6% is a separate calculation | **Open.** Proposal: recalculate the table and the graphs that use it |
| **F18** | **Two rules for the net throughput are missing.** The MCS needs a forecast deviation, and P0 has none. It is also not stated if paused user data counts as zero rate | Found while building the metrics. The reference values, and the limit of 2.8% for H1b, contain measurement symbols and regret only, without block errors | **D36:** decide H1b with the same net rate as the reference values, report block errors separately, and count paused data as zero rate. One line of the frozen [evaluation plan](evaluation.md#how-performance-is-measured) still includes block errors in the net throughput. It is corrected together with F17 |
| **F19** | **The first search round is earlier than the second.** Its report must arrive before the second round is triggered. The [reference values](specs/measurement.md#reference-values-for-p0) treat both rounds as simultaneous, and so does the simulator | The slot rules give about 2 ms. Simulated with 5 ms, which the time step allows: P0 regret rises by 0.07 points at 20 ms and by 0.15 points at 160 ms (100 trajectories) | **D38:** keep both rounds at the same time. The effect is far below the tolerance of 0.5 points, and equal for all policies |
| **F20** | **A fixed start of the measurements distorts the result at 160 ms.** The [specification](specs/measurement.md#measured-beams) starts the rounds at 0. All users then meet the beams at nearly the same phase of the measurements | 200 trajectories at 8 start times: exhaustive search gives 8.5% to 10.2% regret, depending on the start. With the fixed start it is 10.2%, in place of the reference of 8.9%. The mean over all starts is 9.3%. A value of P0 that is too high would make H1a easier to reach | **D37:** draw the start for each trajectory, as a multiple of 20 ms, equal for all policies. The reference values were calculated with a random start |
| **F21** | **The `Observation` record has no wide-beam reports.** P0-SSB and the rule for [known beams](specs/measurement.md#beams-that-can-be-used) need them | Comparison of the [records](specs/records.md#observation) with the rules, while building P0-SSB | **D48:** leave the record as it is. P1 keeps the times in its own state |
| **F22** | **The simple predictors are not fully specified.** The [specification](specs/predictor.md#simple-predictors) gives no noise values and no deviation. It also does not say what happens to beams that are missing in the newest report | Found while building them. With the floor of −125 dBm for unknown beams, a beam that was never reported won when the whole report was weaker. This raised the regret of the last-best beam by 1.2 points at 160 ms | **D39:** place a missing beam at most 2 dB below the weakest reported one, and fit the noise values on training data |
| **F23** | **The Kalman filter is a weak opponent for the GRU.** ML11 requires only that the GRU is better than this filter | [Validation data](../src/secure_isac/predictors/README.md#results-on-validation-data): the last-best beam is better than the Kalman filter at 20 and 40 ms, and with blockage at every period. A Bayesian tracker reaches 5.4% at 160 ms in the primary condition, against 8.2% for the Kalman filter and 9.0% for the last-best beam | **D40:** compare the GRU in ML11 with the best simple method for each condition and period, and use that method in P1 if the GRU is not clearly better |
| **F24** | **Some values of the GRU are not specified:** the scale of its output, the start of the weights, and how batches are formed | Found while building it. The values used are listed with the [training](../src/secure_isac/predictors/README.md#training-of-the-networks) | **D41:** add them to the specification |
| **F25** | **PyTorch may not be needed.** [D33](decisions/README.md) plans to lock it in M1.4, on another computer | The GRU and its gradients are written in NumPy. The gradients agree with numerical slopes. Measured on the owner's computer: about 375 s per epoch for three seeds in parallel | **D42:** train in NumPy, and decide on PyTorch again for the pretrained models of v1.1 |
| **F26** | **The slot timer and the GRU are missing in the C++ interface.** The [architecture](software-architecture.md#c-beam-core) lists four functions, and none of them starts a slot, applies the slot rules, or calculates a forecast | The owner asked for slot timer handling on 2027-01-01. The functions are built and tested in [cpp](../cpp/README.md) | **D43:** add the slot rules, the slot timer, and the GRU to the table of that page |
| **F27** | **The time at which the active beams of P1 change is not clear.** [One rule](specs/measurement.md#beams-that-can-be-used) takes the beams with the highest forecast, without a delay. Another one charges 24.75 ms for a beam that is not active | Simulated, 12 trajectories at 160 ms: the delay costs the last-best beam 1.5 to 3.0 points, and the Bayesian tracker nothing | **D44:** state this in the specification. Built with the delay: a beam ordered now is active two decisions later |
| **F28** | **Extra measurements do not fit in the history.** In the extended setting, measured beams [are added to the history](specs/policy.md#main-and-extended-setting). The [`Observation`](specs/records.md#observation) has one row for each $`T_m`$ | Found while building CC12 | **D45:** state in the specification that they are used for the choice and for the known beams, but not for later forecasts |
| **F29** | **ML13 is decided by rare cases.** All ten bins have the same weight | Bayesian tracker after the calibration: 0.123, and the limit is 0.05. In one check with 7,748 decisions, the two lowest bins held 8 of them. Weighted by number, the error was 0.013 | **D46:** weight the bins by their number of decisions. The limit stays |
| **F30** | **A batch of 64 users takes longer than planned.** The [scheduler](scheduler.md#condition-for-several-users) plans 1.1 ms | [Measured on a busy laptop](../cpp/README.md#many-users-on-several-threads): 10.6 ms with one thread, and 1.7 ms with eight | **Open.** With 17 ms for a cycle, about 576 users need eight threads of this computer. Proposal: measure again on an idle computer, then correct the plan |
| **F31** | **The beam probability is missing in the C++ interface** as a function of its own. The [architecture](software-architecture.md#c-beam-core) has it only as an output of `bc_decide` | `bc_beam_probability` is built, because it runs after the decision in the main setting, and for many users at once | **D47:** add it to the table of that page |
| **F32** | **Report values are rounded, and not put in the intervals of TS 38.133.** The [measured value](specs/measurement.md#measured-value) rounds to the nearest step. A device rounds down, so a difference of 0 means less than 2 dB | [Measured](../src/secure_isac/signalling/README.md#how-a-report-value-is-read) with 40 validation trajectories at 160 ms: regret of P0 is 9.3% now, 10.4% if the base station reads the lower edge, and 8.2% if it reads the middle | **D51:** intervals of TS 38.133, read in the middle. The pages follow with the new reference values |
| **F33** | **The size of two beam reports is stated for 64 resources.** The [interface load](signalling.md#interface-load) gives 86 bits | A round has 8 beams, so an index needs 3 bits and not 6. Two reports have 62 bits, or 84 with parity bits | **D50:** correct the page. No result changes |
| **F34** | **The message code is not in the frozen layout.** The [code layout](../src/README.md) and the [architecture](software-architecture.md#c-beam-core) list neither the folder `signalling` nor the library `beam_messages` | Built as M1.8, at the request of the owner. The interface of the beam core is unchanged | **D49:** add both to the pages |
| **F35** | **The margin of 1 dB has no effect with the report intervals of D51.** Two different intervals are read at least 1 dB apart, so noise alone can cause a switch | Calculated with a separate program, 1,000 trajectories at 160 ms: if the wide beams of P0-SSB had to be 3 dB apart in the report, the regret during blockage is 7.7% and not 10.5%. In the primary condition nothing changes (5.7% and 5.6%) | **D52:** P0-SSB follows another wide beam only if it is reported at least 2 dB stronger. The rule of P0 stays at 1 dB |
| **F36** | **Round 1 can use the SSB, which costs no extra symbols.** The [measurement rules](specs/measurement.md#measured-beams) charged 16 symbols per period, 8 of them for the wide beams | Found while building the setup of the device (M1.9). The device must have reported the wide SSB beam for the narrow beam to be known, so the setup requests a report of the SSBs. A periodic report or CSI-RS reaches at most 40 or 80 ms, so both rounds are requested by DCI | **D53:** charge 8 symbols. An extra search between two SSBs still costs 16. The best period of P0 becomes 20 ms, and the limit of H1b 2.1% in place of 2.5% |
| **F37** | **A report carries 4 wide beams, and P0-SSB is calculated with 8.** | Calculated with a separate program, 600 trajectories at 160 ms: with 4 beams, the regret is 5.8% (5.7% with 8), and 7.6% during blockage (8.0% with 8). Both are within the error range | No change needed. The setup of the device uses 4 |
| **F38** | **One lost beam report costs a whole measurement period.** No page says what the base station does if a report does not arrive | Measured with the [closed loop through messages](../src/secure_isac/signalling/README.md#closed-loop-m112), P0, 24 trajectories, 20% of the reports lost: regret rises from 8.3% to 15.3% at 160 ms, and from 1.8% to 2.0% at 20 ms | **Open.** Proposal: ask for the report again at the next SSB, 20 ms later. Decide with P2 of the [design review](design-review.md), which adds real error rates. Results of v1.0 have no lost reports |
| **F39** | **Measurement errors alone can change the beam between two equal beams.** The margin of 1 dB is compared with the forecast, and the error of one report is 1 dB as well. P0 has no margin | Measured with two beams of equal SINR, 232 decisions at a 20 ms period: P0 changes the beam 117 times, and P1 with the Bayesian tracker 19 times. Without measurement errors, neither changes it. At 160 ms: 11 and 9 | **Open.** Each change costs two downlink slots. Proposal: compare margins of 1, 2, and 3 dB in M1.6 on validation data, for P0 as well |

**Closed in baseline B1 (D22 to D32).** The proposals are kept as first written. The final choice is on the baseline page

| ID | Finding | Proposal | Needed by |
| --- | --- | --- | --- |
| **F6** | The [system budgets](system-budgets.md) sense with the user's own data, but the specification charges 56 extra symbols. This decides ML4 | Charge only symbols on the truck's beam: 28 of 56, or 0.42%. Report the full 0.84% as the cautious case | M3.1 |
| **F7** | Stated beam probability is too low, because shadowing is common to all beams and does not change their order. Example: 70% stated, 84% true | Calibrate the Top-1 probability separately. ML13 stays as it is | M1.5 |
| **F8** | SSB are sent every 20 ms in any case. At a 160 ms period, P0 could still follow the wide beams for free, which makes it stronger | Add this as a second P0 variant, and report H1 against both | M1.1 |
| **F9** | Cost of SSB (1.9% of downlink symbols) and of TRS (0.2% to 1.9% for 8 active beams) is not stated | Equal for all policies, so the order does not change. State it next to the net rate | M0.7 |
| **F10** | "Blockage is predicted" is used in the [trust gate](specs/sensing.md#tracking-and-trust-gate), but has no definition | A warning is given if the tracked shadow of the truck reaches the user's predicted position within 1.5 s | M3.2 |
| **F11** | CC8 (shorter horizon for a close user) and CC10 (missing HARQ-ACK) have no rule in the specifications | Add both rules, or move them to v2.0 | R1.1 |
| **F12** | The architecture page listed an interference forecast, which [records](specs/records.md) leave out | **Closed:** the repeated field list was removed, and the page links to the specification | M0.2 |
| **F13** | Three [AI guardrails](ai-safety.md#guardrails-in-operation) were missing | **Closed:** decided in D21 | R1.1 |
| **F14** | The [code layout](../src/README.md) plans Python only, and the owner wants C++ as well | Python for simulation, training, and evaluation. C++ for the parts that must be fast in a base station: forecast checks, secrecy table, beam policy, and deadlines. Both must give the same result for the same input | M0.1 |

**Checked without a finding**

- DDDSU slot assignments for reports and HARQ-ACK, and the 8 SSB positions in downlink symbols
- Downlink symbols per ms, and the cost of beam measurement and sensing
- Number of HARQ processes
- Beam recovery in the device: with SSB every 20 ms in FR2, the required evaluation time is 800 ms (TS 38.133, 8.5.2.2). It is slower than the next measurement of P0, so leaving it out does not weaken the P0 reference

What v1.0 leaves out on purpose is listed in the [limitations](limitations.md).

## Questions for each review

1. Is every number calculated, sourced, or marked as an assumption?
2. Does the page agree with the specifications?
3. Is the radio and 3GPP behaviour correct for the chosen release?
4. Could someone implement it without asking a question?
5. Is anything vague, repeated, or not related to secure predictive beamforming?

# Predictors

**Status:** the [model input](features.py) (M1.2) and three predictors without machine learning (M1.3) are built. The GRU and its training are built (M1.4), and the full training is running. A second network is built (M1.13), and is trained after it.

Forecasts the RSRP of 64 beam IDs. All predictors have the same input and output, so that they can be exchanged.

| | |
| --- | --- |
| **Input** | `Observation` and target time |
| **Output** | Two `BeamForecast`: for the next interval, and for the one after it as a reserve |
| **Specification** | [predictor.md](../../../docs/specs/predictor.md) |
| **Work items** | M1.3, M1.4, M1.13, M3.3; M2.1 and M2.2 in v1.1 |
| **Done when** | Training repeats from a fixed seed, calibration is reported, and P2 equals P1 without sensing |

## Methods

| Method | Code | How it works |
| --- | --- | --- |
| **Last-best beam** | [last_best.py](last_best.py) | Each beam keeps its last reported RSRP. A beam that is missing in the newest report is at most one step (2 dB) below the weakest beam in it |
| **Kalman filter** | [kalman.py](kalman.py) | State: $`u_h`$ and its rate. Each report gives one measured angle, the power-weighted mean over the reported beams in row 1 |
| **Bayesian tracker** | [bayes.py](bayes.py) | Compares 17,622 pairs of an angle and a speed with all reports of the last 1.28 s. |
| **GRU** | [network.py](network.py) | Network of 132,608 parameters, trained by [train_network.py](../training/train_network.py). Forward pass, gradients through time, and the Adam optimizer are written in NumPy |
| **Attention network** | [attention.py](attention.py) | Network of 87,500 parameters: convolution, attention, and LSTM. [Second opponent](../../../docs/papers/README.md#the-network-as-a-second-opponent) for the GRU, outside of baseline B1, and not trained yet |

[trained.py](trained.py) loads the weights of both networks and recognizes the type from the file. The C++ library has the GRU only.

Both trackers share [angle.py](angle.py), which converts an uncertain angle to the mean and deviation of 64 beams.

**If a report is lost (CC11)**, all three methods forecast from the last one that arrived. The horizon grows by its age, and so does the deviation. Without any report in 1.28 s, the forecast is refused and the beam is kept.

**Why the Bayesian tracker uses more of the report.** A hierarchical search reports only the two columns under the best wide beam. The mean angle is therefore pulled to the middle of these two columns. The tracker calculates the probability of the complete report for each angle: which wide beam was the best, which column was stronger, by how much, and if the other one was missing:

```math
p(u, \dot{s} \mid r_1 \dots r_N) \propto \prod_{n=1}^{N} \left[(1-\epsilon)\,p(r_n \mid u_n) + \epsilon / M\right]^{\,e^{-a_n/\tau}}, \qquad s = \frac{u}{\sqrt{1-u^2}}
```

Here $`r_n`$ is a report, $`a_n`$ its age, $`u_n`$ the angle of the hypothesis at that time, $`\epsilon`$ = 0.05 the share of reports that fit to no angle, $`M`$ the number of possible reports, and $`\tau`$ = 0.25 s the memory. On a straight road at constant speed, $`s`$ changes evenly with time, and $`u`$ does not.

## Training of the networks

```bash
python -m secure_isac.training.train_network gru-seed-0 --seed 0 --reason "First full run"
python -m secure_isac.studies.forecast_study validation_primary --every 11 --weights results/gru-seed-*/gru.npz
```

`--method attention` trains the second network. With several networks, the table also has the mean of all seeds. Each row is compared with the best simple method of the same period, as ML11 requires. `--reference last_best` chooses another reference.

Each run gets its own folder in `results/` and one row in `results/training_log.md`, also if it fails or is stopped. The same seed gives the same model on the same computer and version of NumPy.

After each epoch, a checkpoint is stored. A stopped run continues with the same command and `--resume`, and gives the same model as without the interruption. It is refused if the code, the settings, or the data have changed.

To trace a model, `run.yaml` holds the Git commit, the settings, the seed, and the SHA-256 of both data files. `result.yaml` holds the SHA-256 of the weights and the losses of each epoch. The comparison command prints the SHA-256 of its data and weights above the table.

## Results on validation data

Mean regret with its 95% interval, by measurement period. The values are simulated. They show the forecast only: the switching margin, the limit of 8 active beams, and the time to activate a beam are not included. **They cannot be compared with the limits of H1**, which apply to the complete policy P1 (M1.6).

| Data | Method | 20 ms | 40 ms | 80 ms | 160 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| 100 m NLOS, 120 km/h (primary) | Last-best beam | 2.0% (1.7 to 2.3) | 2.6% (2.3 to 2.9) | 4.4% (4.0 to 4.7) | 9.0% (8.4 to 9.5) |
| 100 m NLOS, 120 km/h (primary) | Kalman filter | 3.3% (2.8 to 3.7) | 4.0% (3.6 to 4.5) | 4.3% (3.8 to 4.8) | 8.2% (7.7 to 8.8) |
| 100 m NLOS, 120 km/h (primary) | Bayesian tracker | 2.0% (1.7 to 2.3) | 2.3% (2.0 to 2.6) | 3.1% (2.8 to 3.4) | 5.4% (5.0 to 5.9) |
| LOS with blockage | Last-best beam | 1.1% (0.9 to 1.2) | 1.2% (1.0 to 1.4) | 1.6% (1.4 to 1.9) | 3.4% (3.1 to 3.7) |
| LOS with blockage | Kalman filter | 6.4% (5.6 to 7.2) | 6.8% (6.0 to 7.6) | 6.7% (5.9 to 7.6) | 7.6% (6.9 to 8.4) |
| LOS with blockage | Bayesian tracker | 2.3% (2.1 to 2.6) | 2.2% (2.0 to 2.5) | 2.4% (2.1 to 2.7) | 3.0% (2.7 to 3.3) |
| All 46 conditions | Last-best beam | 1.3% (1.1 to 1.6) | 1.5% (1.3 to 1.8) | 2.1% (1.7 to 2.5) | 4.7% (4.0 to 5.5) |
| All 46 conditions | Kalman filter | 4.0% (3.3 to 4.7) | 4.2% (3.5 to 5.0) | 4.3% (3.6 to 5.1) | 6.5% (5.6 to 7.4) |
| All 46 conditions | Bayesian tracker | 1.8% (1.4 to 2.2) | 1.8% (1.4 to 2.2) | 2.0% (1.6 to 2.4) | 3.2% (2.6 to 3.7) |

Primary condition at 160 ms:

| Method | Difference from last-best beam | Top-1 | Top-4 | Within 1 dB | Error / stated deviation |
| --- | --- | ---: | ---: | ---: | ---: |
| Last-best beam | Reference | 78% | 89% | 81% | 0.93 |
| Kalman filter | −0.8 (−1.3 to −0.1) points | 80% | 100% | 83% | 1.01 |
| Bayesian tracker | −3.5 (−4.0 to −3.1) points | 84% | 100% | 88% | 1.03 |

- **Long period.** In the primary condition at 160 ms, the Bayesian tracker has the lowest regret. Calculated: the user moves by up to 43% of the beam spacing in one period (33.3 m/s × 0.16 s / 100 m = 0.053, and the spacing is 0.125), so its speed matters.
- **Short period.** At 20 ms and 40 ms, no tracker is clearly better than the last-best beam in any of the three data sets.
- **LOS with blockage.** The last-best beam is the best method up to 80 ms. A likely cause is that reflections are the strongest path during a blockage, and a tracker of the user's angle does not expect them. This was not measured separately.
- **Kalman filter.** It is better than the last-best beam only in the primary condition at 160 ms.

**Limit of this comparison:** the channel model favours trackers in NLOS, because the strongest path still comes from the user's direction ([scenario.md](../../../docs/specs/scenario.md)).

## Settings

The values under `simple` in [configs/predictor](../../../configs/predictor/) were fitted on training data only, and the validation data was not used to choose them. The values chosen for `rate_noise` and `memory_s` are the last ones tried in their direction, so a better value may exist beyond them.

Every 11th decision of the two single conditions was evaluated, and every 75th of all conditions. To repeat it, create the data as described in [datasets.md](../../../docs/datasets.md), and run:

```bash
python -m secure_isac.studies.forecast_study validation_primary --every 11
python -m secure_isac.studies.forecast_study validation_blockage --every 11
python -m secure_isac.studies.forecast_study validation --every 75
```

The command refuses the trajectories of a test set.

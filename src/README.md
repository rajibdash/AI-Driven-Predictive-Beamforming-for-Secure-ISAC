# Source code

**Status:** in progress. The [roadmap](../docs/roadmap.md#work-breakdown) shows which parts exist.

The study is one Python package, `secure_isac`. The decision path is also written in C++, in a folder `cpp/` that is created with M0.8. The [software architecture](../docs/software-architecture.md) defines the functions and the C++ part. Each subfolder has one task and passes [records](../docs/specs/records.md) to the next:

```text
scenarios -> observations -> trust -> predictors -> policies -> evaluation
                 uses: radio, timing, records
```

| Folder | Task | Work items |
| --- | --- | --- |
| [records](secure_isac/records/README.md) | Data formats passed between the parts | M0.2 |
| [radio](secure_isac/radio/README.md) | Codebook, link, SINR, secrecy, and energy functions | M0.3, M0.4 |
| [timing](secure_isac/timing/README.md) | Slots, TDD pattern, and deadlines | M0.6 |
| [scenarios](secure_isac/scenarios/README.md) | Road, movement, channel, blockage, and eavesdropper | M0.5, M1.2, M4.1 |
| [observations](secure_isac/observations/README.md) | What the network can measure, with errors | M3.1 |
| [trust](secure_isac/trust/README.md) | Tracking and acceptance of sensing | M3.2 |
| [predictors](secure_isac/predictors/README.md) | Forecast of RSRP for 64 beam IDs | M1.3, M1.4, M3.3 |
| [policies](secure_isac/policies/README.md) | P0 to P3 | M1.1, M1.5, M4.2, M4.3 |
| [signalling](secure_isac/signalling/README.md) | Messages between the layers, as bits | M1.8 to M1.12 |
| [evaluation](secure_isac/evaluation/README.md) | Comparison with the true channel | M0.7 |
| [simulation](secure_isac/simulation/README.md) | Closed loop of all parts, with and without messages | M1.1, M1.5, M1.12 |
| [training](secure_isac/training/README.md) | Training data, and training of the GRU | M1.2, M1.4 |
| [studies](secure_isac/studies/README.md) | Comparison of forecasts and probabilities on a data set | M1.3, M1.5 |
| [native](secure_isac/native/README.md) | Python access to the C++ libraries | M0.8, M1.8 |

## Rules

1. **No access to the truth.** `trust`, `predictors`, and `policies` must not import `scenarios` or `evaluation`. They see only an `Observation`.
2. **One direction.** A part uses only the parts before it, and `radio`, `timing`, `records`, and `signalling`.
3. **No hidden values.** Numbers come from [configs](../configs/README.md), are read and checked by [config.py](secure_isac/config.py), and follow the [specifications](../docs/specs/README.md).
4. **Same result in both languages.** The specification decides if Python and C++ differ.
5. **Fixed seeds.** Every random value comes from a generator that is passed in.

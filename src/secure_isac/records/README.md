# Records

**Status:** built in M0.2. Every record is checked when it is created, and again when it is read from a file.

Defines the data passed between all other parts, and checks it.

| | |
| --- | --- |
| **Input** | None |
| **Output** | `Observation`, `BeamForecast`, `BeamDecision`, and `Evaluation` |
| **Specification** | [records.md](../../../docs/specs/records.md) |
| **Work items** | M0.2 |
| **Done when** | Schema tests pass |

| File | Content |
| --- | --- |
| [types.py](types.py) | The four records and their rules |
| [base.py](base.py) | Types, shapes, and read-only values |
| [storage.py](storage.py) | Parquet files, and the description of a run as YAML |

**Two cases that are treated differently:** a forecast with unusable values is a valid record, because the policy must see it and react with `INVALID`. An object that was never seen by sensing has the reason `SENSING_OLD`, as the specification has no separate code for it.

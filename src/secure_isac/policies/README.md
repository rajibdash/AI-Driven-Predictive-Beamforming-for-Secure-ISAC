# Beam policies

**Status:** [P0 and P0-SSB](conventional.py), and the rules for [active and known beams](beams.py), are built (M1.1). P1 to P3 follow in M1.5, M3.3, and M4.3.

Chooses the beam ID. P0 uses the last measurement, and P1 to P3 use a forecast. P3 also applies the secrecy test.

| | |
| --- | --- |
| **Input** | `BeamForecast` and limits; `Observation` for P0 |
| **Output** | `BeamDecision` |
| **Specification** | [policy.md](../../../docs/specs/policy.md), [measurement.md](../../../docs/specs/measurement.md#measured-beams) |
| **Work items** | M1.1, M1.5, M4.2, M4.3 |
| **Done when** | P0 matches the reference values, and CC1, CC7, CC11, CC12, and CC15 pass |

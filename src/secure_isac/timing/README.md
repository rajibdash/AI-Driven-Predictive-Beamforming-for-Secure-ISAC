# Timing

**Status:** the [slots](slots.py) of all events and the deadline check are built (M0.6). The slots are derived from the 3GPP processing times, and a test compares them with the approved slot table.

Places measurements, reports, and beam changes on slots.

| | |
| --- | --- |
| **Input** | Slot number and TDD pattern |
| **Output** | Slot of each event, and the result of the deadline check |
| **Specification** | [measurement.md](../../../docs/specs/measurement.md#timing), [uplink limits](../../../docs/signalling.md#uplink-timing-and-3gpp-limits) |
| **Work items** | M0.6 |
| **Done when** | Slot assignments match the uplink table |
| **Not included** | Random access, SRS positions, and the cell radius from the guard period. v1.0 does not use them |

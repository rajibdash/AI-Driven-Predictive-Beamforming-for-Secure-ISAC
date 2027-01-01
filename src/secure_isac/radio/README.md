# Radio functions

**Status:** the [codebook](codebook.py) is built (M0.3). The [link](link.py), [echo](echo.py), [secrecy](secrecy.py), and [energy](energy.py) functions are built (M0.4). The table of the secrecy test follows in M4.2.

Calculates beam gains, SINR, secrecy outage, overhead, and energy. It contains no random values.

| | |
| --- | --- |
| **Input** | Positions, beam ID, and configuration |
| **Output** | Gains, path loss, SINR, rate, secrecy outage, and energy |
| **Specification** | [codebook.md](../../../docs/specs/codebook.md), [scenario.md](../../../docs/specs/scenario.md#channel), [system budgets](../../../docs/system-budgets.md) |
| **Work items** | M0.3, M0.4 |
| **Done when** | The codebook test values and the system budgets are reproduced |

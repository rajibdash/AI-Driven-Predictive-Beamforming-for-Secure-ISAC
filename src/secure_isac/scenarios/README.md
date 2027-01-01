# Scenarios

**Status:** the [road](road.py) with the user and the truck, the [channel](channel.py), and the [trajectory](trajectory.py) are built (M0.5). The [data sets](datasets.py) and the [adapter for DeepMIMO](deepmimo.py) are built (M1.2), and no DeepMIMO file has been read yet. The eavesdropper follows in M4.1.

Creates trajectories and the true channel. Adapters for DeepMIMO, and later Sionna RT and DeepSense 6G, belong here.

| | |
| --- | --- |
| **Input** | Configuration and seed |
| **Output** | True positions, paths, blockage state, and RSRP of 64 beam IDs |
| **Specification** | [scenario.md](../../../docs/specs/scenario.md) |
| **Work items** | M0.5, M1.2, M4.1 |
| **Main function** | `make_trajectory(radio, scenario, seed)`. The same seed always gives the same trajectory |
| **Done when** | Path loss follows TR 38.901, and no trajectory is shared between data sets |

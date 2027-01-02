# Access to C++

Python access to the [C++ libraries](../../../cpp/README.md) through ctypes. The path of a library is always given, and its version is checked before use.

| File | Content |
| --- | --- |
| [library.py](library.py) | Loading, and the check of the version |
| [beam_core.py](beam_core.py) | Timing, slot timer, GRU, and beam probability |
| [beam_decision.py](beam_decision.py) | Beam decision and model check, with the inputs and results of [policies](../policies/README.md) |
| [core_structures.py](core_structures.py) | Error codes and structures that both files above use |
| [beam_messages.py](beam_messages.py) | Messages of all layers |

# Simulation

Closed loop of channel, measurement, policy, and evaluation. Only this folder sees both the policies and the truth.

| File | Content |
| --- | --- |
| [closed_loop.py](closed_loop.py) | One policy over one trajectory, and the comparison of policies on the same trajectories |
| [message_loop.py](message_loop.py) | The same loop, with every value as a [message](../signalling/README.md#closed-loop-m112) that can be lost or damaged |

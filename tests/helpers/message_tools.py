#!/usr/bin/env python3
# Author: Rajib Dash
"""Settings of the closed loop through messages, for the tests of both languages."""
from secure_isac.config import load_device_options, load_signalling
from secure_isac.signalling.l3.connection import DeviceCapability
from secure_isac.simulation.closed_loop import run_policy
from secure_isac.simulation.message_loop import MessageLoop
from tests.helpers.roads import jump, without_error

DEVICE = DeviceCapability(
    reported_beams=4, sinr_beams=4, periodic_report=True, aperiodic_report=True,
    joint_states=128, active_states=8, beam_switch_symbols=48, application_symbols=28,
    beam_correspondence=True)


def message_loop(configs, radio, seed=7, loop_class=MessageLoop, **values):
    """Messages for one user, with the settings of the study."""
    values = {"options": load_device_options(configs / "device" / "main.yaml"),
              "capability": DEVICE, **values}
    signalling = load_signalling(configs / "signalling" / "main.yaml")
    return loop_class(radio, signalling=signalling, seed=seed, **values)


class Scripted(MessageLoop):
    """Loses chosen messages of one kind: the numbers count them from 1 on."""

    def __init__(self, *args, kind, numbers, **values):
        super().__init__(*args, **values)
        self.kind, self.numbers, self.seen = kind, numbers, 0

    def _through(self, kind, size):
        result = super()._through(kind, size)
        if self._running and kind == self.kind:
            self.seen += 1
            return "lost" if self.seen in self.numbers else result
        return result


def change_of_beam(h1, configs, policies, **script):
    """Beam 26 is better from 165 ms on. The search in slot 1920 finds it.

    DCI in slot 1932, HARQ-ACK in 1939, and the new beam from 1942 on.
    """
    radio = without_error(h1.radio, 80)
    loop = message_loop(configs, radio, loop_class=Scripted, **script)
    run = run_policy(radio, policies["P0"], jump(26, 33), messages=loop)
    return loop, [(d.decided_slot, d.apply_slot) for d in run.decisions if d.reason == "DIRECT"]

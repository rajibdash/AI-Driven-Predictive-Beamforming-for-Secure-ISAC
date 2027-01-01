#!/usr/bin/env python3
# Author: Rajib Dash
"""CC10: the DCI of a beam change or its HARQ-ACK is lost."""
import pytest

from tests.helpers.message_tools import change_of_beam


@pytest.mark.parametrize("kind, numbers, used, apart", [
    ("beam DCI", (), 1942, 0),
    # Again in slot 1942 on the old beam. HARQ-ACK in 1949
    ("beam DCI", (1,), 1952, 0),
    # The device is on the new beam from 1942 on, and does not hear the DCI on the old beam in
    # 1942. It hears the one on the new beam in 1952, with the HARQ-ACK in 1959
    ("HARQ-ACK", (1,), 1962, 20)])
def test_lost_dci_or_answer(h1, configs, policies, kind, numbers, used, apart):
    """CC10: again on the old beam, and then on the new one."""
    loop, changes = change_of_beam(h1, configs, policies, kind=kind, numbers=numbers)
    assert changes == [(1920, used)]
    assert (loop.apart_slots, loop.failed_switches) == (apart, 0)


def test_change_fails_after_all_attempts(h1, configs, policies):
    """The third DCI goes to the new beam, where the device is not. The next search is at 2560."""
    loop, changes = change_of_beam(h1, configs, policies, kind="beam DCI", numbers=(1, 2))
    assert [decided for decided, _ in changes] == [1920, 2560]
    assert changes[1][1] == 2582
    assert (loop.failed_switches, loop.apart_slots) == (1, 0)


def test_device_recovers_its_beam(h1, configs, policies):
    """Both answers are lost, so the device stays alone on beam 26 from 1942 to 2560."""
    loop, changes = change_of_beam(h1, configs, policies, kind="HARQ-ACK", numbers=(1, 2))
    assert [decided for decided, _ in changes] == [1920, 2560]
    assert loop.sent["beam failure"] == 1
    assert (loop.failed_switches, loop.apart_slots) == (1, 2560 - 1942)

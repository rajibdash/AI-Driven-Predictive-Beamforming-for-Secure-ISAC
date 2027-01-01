#!/usr/bin/env python3
# Author: Rajib Dash
"""Energy used for measurement, sensing, and inference (docs/system-budgets.md)."""
from .. import config


def transmission_mj(radio: config.Radio, symbols):
    """Energy of the amplifier for a number of symbols, in millijoules."""
    transmit_w = 10 ** (radio.link.transmit_power_dbm / 10) / 1000
    return transmit_w / radio.link.amplifier_efficiency * symbols * radio.carrier.symbol_ms


def inference_mj(radio: config.Radio, inference_us, users=1):
    """Energy of one inference per user, in millijoules, if it serves several users at once."""
    return radio.link.inference_power_w * inference_us / 1000 / users

# Author: Rajib Dash
"""Regret of P0 on a single path, against the table in docs/evaluation.md.

The user moves at a constant speed across the beams of one row, without noise. The table was
calculated without the evaluator, so both must give the same regret. It uses a new beam 3.4 ms
after the measurement, which was the value before decision D16.
"""
import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.evaluation import evaluate
from secure_isac.evaluation.metrics import net_rate
from secure_isac.radio import codebook, link

from ..examples import decision, trajectory

SPEED = 120 / 3.6
DELAY = 27  # slots, 3.4 ms
STEP = 2  # slots. Steps of 5 ms would sample the regret 0.9 ms too early on average
PEAK_SINR = {50: 18.8, 100: 8.2, 200: -2.4}  # dB, docs/system-budgets.md, link budget for NLOS


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


def regret_of_p0(e, distance, columns, period_ms):
    """Mean regret in percent over 80 start positions, which together cover whole beams."""
    regrets = []
    time = np.arange(0, period_ms * 8 + 40, STEP) * 0.125e-3
    for start in (np.arange(80) + 0.5) / 80 * 4 / columns:
        u = start + SPEED / distance * time
        centres = (2 * np.arange(columns) - columns + 1) / columns
        sinr = np.full((len(time), 64), -60.0)
        gain = codebook.pattern(columns, u[:, None] - centres)
        sinr[:, :columns] = PEAK_SINR[distance] + 10 * np.log10(np.maximum(gain, 1e-9))
        path, beam = trajectory(sinr, step_slots=STEP), int(sinr[0].argmax())
        for measured in range(0, period_ms * 8, 160):
            begin = measured + DELAY
            d = decision(policy="P0", decided_slot=measured, apply_slot=begin, beam_id=beam,
                         active_beams=[beam] + [-1] * 7, reason="KEEP")
            regrets.append(evaluate(e.radio, e.policies[0], path, d, start_slot=begin,
                                    beam_before=beam).regret)
    return 100 * np.mean(regrets)


@pytest.mark.parametrize("distance, columns, period, regret", [
    (50, 16, 20, 0.6), (50, 16, 80, 7.0), (50, 16, 160, 23.2), (50, 32, 80, 24.4),
    (100, 16, 40, 0.9), (100, 16, 80, 3.1), (100, 16, 160, 10.2), (100, 32, 160, 29.6),
    (200, 16, 160, 4.1), (200, 32, 160, 12.6)])
def test_regret_table(e, distance, columns, period, regret):
    # The table has one decimal, and its few start positions shift it by up to 0.1.
    assert regret_of_p0(e, distance, columns, period) == pytest.approx(regret, abs=0.15)


@pytest.mark.parametrize("period, regret, net", [
    (20, 0.3, 95.9), (40, 0.9, 97.2), (80, 3.1, 96.0), (160, 10.2, 89.4)])
def test_net_rate(e, period, regret, net):  # cross-layer-model.md, net throughput
    overhead = link.downlink_share(e.radio.carrier, 64, period)
    assert 100 * net_rate(regret / 100, overhead) == pytest.approx(net, abs=0.1)
    sensing = link.downlink_share(e.radio.carrier, 56, 80)
    assert net_rate(0, overhead, sensing) == pytest.approx(1 - overhead - 0.0084, abs=1e-4)


@pytest.mark.parametrize("period, regret, net", [
    (20, 1.9, 97.1), (40, 2.5, 97.1), (80, 4.3, 95.5), (160, 9.6, 90.3)])
def test_net_rate_of_the_road_scenario(e, period, regret, net):  # specs/measurement.md
    overhead = link.downlink_share(e.radio.carrier, 16, period)
    assert 100 * net_rate(regret / 100, overhead) == pytest.approx(net, abs=0.1)

#!/usr/bin/env python3
# Author: Rajib Dash
"""Geometry and order of the results of the comparison between fixed beams and free weights."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_weights
from secure_isac.radio import echo, link
from secure_isac.studies import secure_weights_study as study


@pytest.fixture(scope="module")
def line_of_sight(h4):
    return replace(h4, scenario=replace(h4.scenario, propagation="LOS"))


@pytest.fixture(scope="module")
def settings(configs):
    return load_weights(configs / "weights" / "main.yaml")


def test_links_follow_the_link_budget(line_of_sight):  # system-budgets.md
    e = line_of_sight
    links, lowest_m = study.make_links(e, 0.0, 0.0)
    for channel, y in ((links.users, 100), (links.eavesdroppers, 105)):
        distance = np.hypot(y, 8.5)
        loss = link.path_loss_db(e.scenario.channel, "LOS", distance, 28)
        aligned = np.linalg.norm(channel)**2
        assert 10 * np.log10(aligned) == pytest.approx(132.0 - loss)
    assert np.linalg.norm(links.targets) == pytest.approx(1)
    # Echo SINR of 30 dB, so the angle decides the position error
    angle = np.radians(echo.angle_bound_deg(30, 16))
    assert lowest_m == pytest.approx(angle * np.hypot(105, 8.5), rel=0.05)


def test_free_weights_gain_and_a_sensing_stream_gains_more(line_of_sight, settings):
    found = study.compare(line_of_sight, settings, 20.0, 5, 0.5)
    fixed, free, stream = found.values()
    assert fixed[0] < free[0] < stream[0]
    assert stream[1] < free[1]


def test_program_prints_one_row_for_each_case(capsys, monkeypatch, configs):
    monkeypatch.setattr(study, "SEPARATIONS_M", (20,))
    monkeypatch.setattr(study, "RHO", (0.5,))
    study.main(["--experiment", str(configs / "experiment" / "h4_secrecy.yaml"),
                "--weights", str(configs / "weights" / "main.yaml")])
    rows = capsys.readouterr().out.strip().splitlines()
    assert rows[-1].startswith("| 20 m | 0.5 |") and rows[-1].count(" m |") == 4

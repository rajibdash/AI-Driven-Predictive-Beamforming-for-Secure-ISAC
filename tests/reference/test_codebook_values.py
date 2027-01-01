#!/usr/bin/env python3
# Author: Rajib Dash
"""Test values of docs/specs/codebook.md, typed here and not taken from the code."""
import math

import numpy as np
import pytest

from secure_isac.config import load_radio, load_scenario
from secure_isac.radio import codebook


@pytest.fixture(scope="module")
def arrays(configs):
    """The three layouts by their number of columns."""
    names = ("main", "array_8x8", "array_32x2")
    loaded = [load_radio(configs / "radio" / f"{n}.yaml").array for n in names]
    return {a.columns: a for a in loaded}


def user(array, x, distance=100.0):
    """Panel coordinates and distance in metres of a user at 1.5 m height."""
    vector = np.array([x, distance, 1.5 - array.height_m])
    length = np.linalg.norm(vector)
    return *codebook.panel_coordinates(array, vector / length), length


@pytest.mark.parametrize("x, u_h, u_v, beams, sinr_db", [
    (-50, -0.4459, 0.2338, {20}, 6.34),
    (-20, -0.1954, 0.2562, {22}, 7.76),
    (0, 0.0, 0.261, {23, 24}, 4.21),
    (20, 0.1954, 0.2562, {25}, 7.76),
    (50, 0.4459, 0.2338, {27}, 6.34),
])
def test_table(arrays, configs, x, u_h, u_v, beams, sinr_db):  # section Tests
    found_h, found_v, length = user(arrays[16], x)
    assert found_h == pytest.approx(u_h, abs=5e-5)
    # The table gives 0.261 with three decimals, and the other values with four.
    assert found_v == pytest.approx(u_v, abs=5e-4 if x == 0 else 5e-5)
    gain = codebook.beam_gain(arrays[16], found_h, found_v)
    assert set(np.flatnonzero(np.isclose(gain, gain.max(), rtol=1e-9))) == beams
    # Direct path only, in NLOS: SINR = K - path loss + gain (docs/specs/scenario.md)
    channel = load_scenario(configs / "scenario" / "primary.yaml").channel
    loss = 22.4 + 35.3 * math.log10(length) + 21.3 * math.log10(28)
    sinr = channel.aligned_constant_db - loss + 10 * math.log10(gain.max())
    assert sinr == pytest.approx(sinr_db, abs=0.05)


def test_beam_directions(arrays):  # section Beam ID to direction
    u_h, u_v = codebook.beam_directions(arrays[16])
    assert u_h[16] == -0.9375 and u_h[31] == 0.9375
    for row, value in enumerate((0.75, 0.25, -0.25, -0.75)):
        assert (u_v[16 * row:16 * (row + 1)] == value).all()


def test_beams_within_30_degrees(arrays):  # section Beam ID to direction
    best = set()
    for angle in np.radians(np.linspace(-30, 30, 2001)):
        u_h, u_v, _ = user(arrays[16], 100 * math.tan(angle))
        best.add(int(codebook.beam_gain(arrays[16], u_h, u_v).argmax()))
    assert best == set(range(20, 28))


@pytest.mark.parametrize("columns, losses", [
    (16, (3.1, 0.3, 0.0, 0.1)), (8, (2.6, 0.5, 3.3, 1.9)), (32, (2.7, 1.2, 0.7, 0.5))])
def test_loss_between_rows(arrays, columns, losses):  # section Beam ID to direction
    array = arrays[columns]
    rows = codebook.beam_directions(array)[1][::array.columns]
    for distance, expected in zip((25, 50, 100, 200), losses, strict=True):
        x = np.linspace(-1, 1, 401) * distance * math.tan(math.radians(30))
        u_v = np.array([user(array, v, distance)[1] for v in x])
        gain = codebook.pattern(array.rows, u_v[:, None] - rows).max(axis=1)
        loss_db = (-10 * np.log10(gain)).mean()
        assert loss_db == pytest.approx(expected, abs=0.06), distance


def test_gain_and_beamwidth(arrays):  # section Gain, and docs/system-budgets.md
    assert codebook.peak_gain_dbi(arrays[16]) == pytest.approx(18.1 + 5, abs=0.05)
    for columns, width_deg in ((8, 12.7), (16, 6.3), (32, 3.2)):
        u = np.linspace(0, 2 / columns, 200_001)
        half = u[np.argmax(codebook.pattern(columns, u) < 0.5)]
        # The documents use the approximation for many elements, 0.886 wavelengths / length.
        approximation = math.degrees(0.886 * 2 / columns)
        assert approximation == pytest.approx(width_deg, abs=0.05)
        assert math.degrees(2 * math.asin(half)) == pytest.approx(approximation, rel=0.01)


def test_wide_beams(arrays):  # section Wide beams
    array = arrays[16]
    u_h, u_v = codebook.beam_directions(array)
    for k in range(8):
        gain = codebook.wide_beam_gain(array, (2 * k - 7) / 8, 0.3)
        assert gain.argmax() == k
        assert 10 * math.log10(gain[k]) == pytest.approx(-9, abs=0.05)
        narrow = [c + 16 * r for r in range(4) for c in (2 * k, 2 * k + 1)]
        assert codebook.narrow_beams(array, k).tolist() == narrow
        assert (codebook.wide_beam_of(array, np.array(narrow)) == k).all()

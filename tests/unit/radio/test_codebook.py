#!/usr/bin/env python3
# Author: Rajib Dash
"""Properties that every layout of the codebook must have."""
import math
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_radio
from secure_isac.radio import codebook


@pytest.fixture(params=["main", "array_8x8", "array_32x2"])
def array(request, configs):
    return load_radio(configs / "radio" / f"{request.param}.yaml").array


def element_gain(columns, rows, u_h, u_v, beam_h, beam_v):
    """Relative gain from the signals of single elements, half a wavelength apart."""
    def response(h, v):
        phase = math.pi * (np.arange(columns)[:, None] * h + np.arange(rows) * v)
        return np.exp(1j * phase).ravel() / math.sqrt(columns * rows)
    return abs(np.vdot(response(beam_h, beam_v), response(u_h, u_v))) ** 2


def test_gain_equals_sum_over_elements(array):
    rng = np.random.default_rng(1)
    beam_h, beam_v = codebook.beam_directions(array)
    for u_h, u_v in rng.uniform(-1, 1, (50, 2)):
        expected = [element_gain(array.columns, array.rows, u_h, u_v, h, v)
                    for h, v in zip(beam_h, beam_v, strict=True)]
        np.testing.assert_allclose(codebook.beam_gain(array, u_h, u_v), expected, atol=1e-12)


@pytest.mark.parametrize("rows", [1, 2])  # v1.0 uses one row
def test_wide_gain_equals_sum_over_elements(array, rows):
    array = replace(array, wide_rows=rows)
    centres = [(2 * k - 7) / 8 for k in range(8)]
    assert codebook.wide_beam_directions(array).tolist() == centres
    for u_h, u_v in np.random.default_rng(2).uniform(-1, 1, (50, 2)):
        expected = [element_gain(8, rows, u_h, u_v, c, 0) * 8 * rows / 64 for c in centres]
        np.testing.assert_allclose(codebook.wide_beam_gain(array, u_h, u_v), expected, atol=1e-12)


def test_beams_are_orthogonal(array):
    """In the centre of a beam, its gain is 1, and all other beams have a zero."""
    u_h, u_v = codebook.beam_directions(array)
    np.testing.assert_allclose(codebook.beam_gain(array, u_h, u_v), np.eye(64), atol=1e-12)


def test_gains_add_up_to_one(array):
    """The 64 orthogonal beams share the whole power in every direction."""
    u = np.random.default_rng(3).uniform(-1, 1, (2, 200))
    np.testing.assert_allclose(codebook.beam_gain(array, *u).sum(axis=-1), 1, atol=1e-9)


@pytest.mark.parametrize("difference", [0.0, 2.0, -2.0, 1e-12, 2 - 1e-12])
def test_pattern_at_its_peak(difference):
    """The formula is 0 / 0 here. A difference of 2 has the same phase as 0."""
    for elements in (1, 2, 4, 8, 16, 32):
        assert codebook.pattern(elements, difference) == pytest.approx(1)


def test_shapes(array):
    assert codebook.beam_gain(array, 0.1, 0.2).shape == (64,)
    assert codebook.beam_gain(array, np.zeros((3, 5)), np.zeros((3, 5))).shape == (3, 5, 64)
    assert codebook.beam_gain(array, np.zeros(7), 0.2).shape == (7, 64)
    assert codebook.wide_beam_gain(array, np.zeros(7), 0.2).shape == (7, 8)
    u_h, u_v = codebook.panel_coordinates(array, np.ones((4, 6, 3)) / math.sqrt(3))
    assert u_h.shape == u_v.shape == (4, 6)


def test_panel_looks_down_by_the_downtilt(array):
    tilt = math.radians(array.downtilt_deg)
    u_h, u_v = codebook.panel_coordinates(array, [0, math.cos(tilt), -math.sin(tilt)])
    assert (u_h, u_v) == (0, pytest.approx(0))


def test_every_narrow_beam_has_one_wide_beam(array):
    groups = [codebook.narrow_beams(array, k) for k in range(8)]
    assert sorted(np.concatenate(groups)) == list(range(64))
    beam_h, _ = codebook.beam_directions(array)
    for k, group in enumerate(groups):
        assert len(group) == 8
        assert (codebook.wide_beam_of(array, group) == k).all()
        # Its narrow beams lie within the width of the wide beam.
        assert (abs(beam_h[group] - (2 * k - 7) / 8) < 1 / 8).all()

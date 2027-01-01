# Author: Rajib Dash
"""Rules of P0 and P0-SSB (docs/specs/measurement.md)."""
from dataclasses import replace

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.observations import BeamReport, Search
from secure_isac.policies import BeamState, decide, known_beams, neighbour_beams


@pytest.fixture(scope="module")
def e(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


def search(slot, values, wide=None):
    """Result of a search. values is a dictionary from beam ID to reported RSRP."""
    return Search(slot=slot, symbols=16, wide=wide and report(slot, wide),
                  narrow=report(slot, values))


def report(slot, values):
    beams = sorted(values, key=lambda b: -values[b])
    return BeamReport(slot=slot, beams=np.array(beams),
                      rsrp_dbm=np.array([float(values[b]) for b in beams]))


# Active beams ---------------------------------------------------------------------------

@pytest.mark.parametrize("beam, active", [
    (24, {21, 22, 23, 24, 25, 26, 27, 28}),       # the eighth is the one to the right
    (16, set(range(16, 24))), (18, set(range(16, 24))), (31, set(range(24, 32))),
    (47, set(range(40, 48)))])                    # never in another row
def test_neighbours(e, beam, active):
    beams = neighbour_beams(e.radio, beam)
    assert beams[0] == beam and set(beams) == active


def test_neighbours_are_in_order_of_distance(e):
    assert list(neighbour_beams(e.radio, 24)) == [24, 25, 23, 26, 22, 27, 21, 28]


# Switching ------------------------------------------------------------------------------

def run(e, state, slot, *args, policy=0, **kwargs):
    return decide(e.radio, e.policies[policy], 7, slot, state, *args, **kwargs)


@pytest.mark.parametrize("current, strongest, chosen", [
    (-90, -90, 24), (-90, -89, 25), (-90, -88, 25), (-90, -89.5, 24)])
def test_switching_margin(e, current, strongest, chosen):
    """A switch needs at least 1 dB."""
    d, _ = run(e, BeamState(beam=24), 1280, search(1280, {24: current, 25: strongest}))
    assert d.beam_id == chosen
    assert d.reason == ("KEEP" if chosen == 24 else "DIRECT")
    assert d.apply_slot == 1280 + 22 and d.symbols_used == 16


def test_beam_missing_in_the_report(e):
    d, state = run(e, BeamState(beam=24), 0, search(0, {26: -120, 27: -120}))
    assert d.beam_id == 26 and state.pending == 26
    assert list(d.shortlist) == [26, 27, -1, -1]


def test_inactive_beam_is_later(e):
    """A beam in another row is not active, and needs 24.75 ms more."""
    d, state = run(e, BeamState(beam=24), 0, search(0, {8: -80, 24: -90}))
    assert d.beam_id == 8 and d.apply_slot == 220
    assert 8 not in d.active_beams and d.active_beams[0] == 24
    # The next decision is made before the beam is in use, and keeps the order.
    d2, later = run(e, state, 160)
    assert (d2.beam_id, d2.apply_slot, d2.reason) == (8, 220, "KEEP")
    assert later.beam == 24 and later.pending == 8
    # After that it is the current beam, and its neighbours are active.
    d3, last = run(e, later, 320)
    assert (d3.beam_id, d3.apply_slot) == (8, 342)
    assert last.beam == 8 and last.pending == -1 and d3.active_beams[0] == 8


def test_new_measurement_does_not_restart_the_activation(e):
    _, state = run(e, BeamState(beam=24), 0, search(0, {8: -80, 24: -90}))
    d, state = run(e, state, 160, search(160, {9: -70, 24: -90}))
    assert (d.beam_id, d.apply_slot, d.symbols_used) == (8, 220, 16)
    assert state.pending == 8


def test_between_measurements(e):
    d, state = run(e, BeamState(beam=24), 160)
    assert (d.beam_id, d.reason, d.symbols_used) == (24, "KEEP", 0)
    assert d.policy == "P0" and d.trajectory_id == 7 and d.allowed.all() and d.data_sent
    # Nothing is stated about a probability or secrecy
    assert (d.top1_prob, d.top4_prob, d.secrecy_outage) == (0, 0, 1)


# P0-SSB ---------------------------------------------------------------------------------

WIDE = {w: -100 for w in range(8)}  # beam 24 is in column 8, under wide beam 4


@pytest.mark.parametrize("values, chosen", [
    ({4: -90, 5: -90}, 24), ({4: -90, 5: -89}, 24), ({4: -90, 5: -88}, 26), ({4: -90, 3: -88}, 23),
    ({4: -90, 7: -80}, 30), ({4: -90, 0: -80}, 17)])
def test_p0_ssb_follows_the_wide_beams(e, values, chosen):
    """At least 2 dB stronger. Same row, and the closest narrow beam of the new wide beam."""
    d, _ = run(e, BeamState(beam=24), 160, ssb=report(160, {**WIDE, **values}), policy=1)
    assert d.beam_id == chosen and d.symbols_used == 0 and d.policy == "P0-SSB"
    active = 21 <= chosen <= 28
    assert d.apply_slot == 160 + (22 if active else 220)


def test_p0_ssb_uses_the_search_if_there_is_one(e):
    d, _ = run(e, BeamState(beam=24), 0, search(0, {24: -80, 23: -90}),
               ssb=report(0, {**WIDE, 5: -50}), policy=1)
    assert d.beam_id == 24


def test_p0_ignores_the_wide_beams(e):
    with pytest.raises(ValueError, match="P0-SSB"):
        run(e, BeamState(beam=24), 160, ssb=report(160, {**WIDE, 5: -50}))


def test_other_policies_are_refused(e):
    with pytest.raises(ValueError, match="P1"):
        run(e, BeamState(beam=24), 0, policy=2)


# Known beams ----------------------------------------------------------------------------

def test_known_beams(e):
    """Known through its own report, or through that of its wide beam, for 1,280 ms."""
    state = BeamState(beam=24)
    assert not known_beams(e.radio, state, 0).any()
    _, state = run(e, state, 0, search(0, {24: -90}, wide={4: -90, 5: -95}))
    expected = np.isin(np.arange(64) % 16, [8, 9, 10, 11])
    assert (known_beams(e.radio, state, 0) == expected).all()
    _, state = run(e, state, 1280, search(1280, {24: -90, 1: -95}))
    at_limit, after = (known_beams(e.radio, state, s) for s in (10_240, 10_241))
    assert (at_limit == (expected | (np.arange(64) == 1))).all()
    assert set(np.flatnonzero(after)) == {1, 24}


def test_state_is_not_changed(e):
    state = BeamState(beam=24)
    run(e, state, 0, search(0, {8: -80, 24: -90}))
    assert state.pending == -1 and (state.reported_slot < 0).all()


def test_margin_comes_from_the_settings(e):
    policy = replace(e.policies[0], switching_margin_db=3.0)
    d, _ = decide(e.radio, policy, 7, 0, BeamState(beam=24), search(0, {24: -90, 25: -88}))
    assert d.beam_id == 24

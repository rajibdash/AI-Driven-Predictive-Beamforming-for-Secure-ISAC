#!/usr/bin/env python3
# Author: Rajib Dash
"""The configuration files hold the values of the specifications.

The comment behind each test names the page that defines the values.

Expected values are typed here from docs/specs, and not read from the files under test.
"""
from dataclasses import replace

import pytest

from secure_isac.config import (
    load_datasets,
    load_experiment,
    load_policy,
    load_predictor,
    load_radio,
    load_scenario,
)


def test_common_constants(h1):  # specs/README.md
    c = h1.radio.carrier
    assert (c.frequency_ghz, c.bandwidth_mhz, c.resource_blocks) == (28, 400, 264)
    assert (c.subcarrier_spacing_khz, c.tdd_pattern) == (120, "DDDSU")
    assert (c.special_downlink, c.special_guard, c.special_uplink) == (10, 2, 2)
    assert (c.max_spectral_efficiency, c.min_sinr_db) == (7.4, -6.7)
    assert h1.radio.decision_interval_ms == 20
    assert h1.scenario.step_ms == 5


def test_derived_radio_values(h1):  # specs/README.md
    assert h1.radio.carrier.slot_ms == 0.125
    assert h1.radio.carrier.downlink_symbols_per_ms == pytest.approx(83.2)


def test_link(h1):  # system-budgets.md
    k = h1.radio.link
    assert (k.transmit_power_dbm, k.losses_db, k.device_elements) == (30, 10, 4)
    assert (k.device_noise_figure_db, k.station_noise_figure_db) == (10, 7)
    assert (k.amplifier_efficiency, k.inference_power_w) == (0.2, 10)
    assert h1.radio.carrier.symbol_ms == pytest.approx(0.00893, abs=5e-6)


def test_echo(h3):  # system-budgets.md, and sensing.md for the false alarms
    e = h3.sensing.echo
    assert (e.cross_section_dbsm, e.isolation_db) == (10, 110)
    assert (e.clutter_above_target_db, e.clutter_suppression_db) == (10, 40)
    assert e.false_alarm_probability == 1e-6


def test_codebook(h1):  # specs/codebook.md
    a = h1.radio.array
    assert (a.columns, a.rows, a.height_m, a.downtilt_deg) == (16, 4, 10, 20)
    assert (a.wide_beams, a.wide_columns, a.wide_rows) == (8, 8, 1)
    assert a.element_gain_dbi == 5


@pytest.mark.parametrize("name, layout", [("main", (16, 4)), ("array_8x8", (8, 8)),
                                          ("array_32x2", (32, 2))])
def test_array_layouts(configs, name, layout):  # specs/codebook.md
    radio = load_radio(configs / "radio" / f"{name}.yaml")
    assert (radio.array.columns, radio.array.rows) == layout
    # Nothing else differs from the main layout.
    main = load_radio(configs / "radio" / "main.yaml")
    assert replace(radio, array=replace(radio.array, columns=16, rows=4)) == main


def test_measurement(h1):  # specs/measurement.md
    m = h1.radio.measurement
    assert (m.period_ms, m.search, m.reported_beams) == (160, "hierarchical", 4)
    assert (m.error_db, m.noise_dbm_per_re) == (1, -113)
    assert (m.min_dbm, m.max_dbm) == (-140, -44)
    assert (m.strongest_step_db, m.other_step_db, m.other_range_db) == (1, 2, 30)
    assert not m.report_all
    assert (m.known_beam_ms, m.active_beams, m.ssb_period_ms) == (1280, 8, 20)


def test_switch_timing(h1):  # specs/measurement.md, Timing
    s = h1.radio.switching
    assert (s.report_slot, s.inactive_extra_ms, s.lost_downlink_slots) == (9, 24.75, 2)
    p = h1.radio.processing  # signalling.md, uplink timing and signalling delay
    assert (p.report_symbols, p.decoding_symbols, p.grant_symbols) == (56, 24, 36)
    assert (p.application_symbols, p.control_symbols, p.advance_slots) == (28, 1, 2)
    assert (p.alignment_ms, p.policy_ms) == (0.25, 0.1)
    p0, ai = s.conventional, s.predicted
    assert (p0.dci_slot, p0.ack_slot, p0.use_slot) == (12, 19, 22)
    assert (ai.dci_slot, ai.ack_slot, ai.use_slot) == (23, 29, 32)
    slot = h1.radio.carrier.slot_ms
    assert (p0.use_slot * slot, ai.use_slot * slot) == (2.75, 4.0)
    assert (p0.use_slot * slot + s.inactive_extra_ms,
            ai.use_slot * slot + s.inactive_extra_ms) == (27.5, 28.75)


def test_primary_condition(h1, h4):  # specs/README.md
    for e in (h1, h4):
        s = e.scenario
        assert (s.distance_m, s.speed_kmh, s.propagation, s.blockage) == (100, 120, "NLOS", False)


def test_blockage_condition(h3):  # specs/README.md
    s = h3.scenario
    assert (s.distance_m, s.speed_kmh, s.propagation, s.blockage) == (100, 120, "LOS", True)


def test_scenario(h3):  # specs/scenario.md
    s = h3.scenario
    assert (s.user_height_m, s.acceleration_std, s.acceleration_correlation_s) == (1.5, 1, 2)
    assert (s.min_speed_share, s.max_speed_share) == (0.5, 1.5)
    assert (s.max_azimuth_deg, s.lead_in_s) == (30, 1.28)
    b = s.blocker
    assert (b.length_m, b.height_m, b.lane_offset_m, b.speed_kmh) == (12, 4, 4, 80)
    assert (b.earliest_start, b.latest_start, b.loss_db, b.ramp_ms) == (0.3, 0.7, 20, 30)
    e = s.eavesdropper
    assert (e.behind_lane_m, e.position_error_m) == (5, 3)


def test_scenarios_differ_only_in_the_condition(configs):  # specs/README.md
    primary = load_scenario(configs / "scenario" / "primary.yaml")
    blockage = load_scenario(configs / "scenario" / "blockage.yaml")
    assert replace(primary, propagation="LOS", blockage=True) == blockage


def test_channel(h1):  # specs/scenario.md, Channel
    c = h1.scenario.channel
    assert c.aligned_constant_db == 132
    los, nlos = c.los, c.nlos
    assert (los.intercept_db, los.distance_slope, los.frequency_slope) == (32.4, 21, 20)
    assert (los.shadowing_db, los.correlation_m) == (4, 10)
    assert (nlos.intercept_db, nlos.distance_slope, nlos.frequency_slope) == (22.4, 35.3, 21.3)
    assert (nlos.shadowing_db, nlos.correlation_m) == (7.8, 13)
    assert (c.wall_share, c.wall_loss_db) == (0.8, 6)
    assert (c.scatterers, c.scatterer_share, c.scatterer_height_m) == (4, 0.8, 1.5)
    assert (c.scatterer_near_m, c.scatterer_far_m) == (-5, 15)
    assert (c.scatterer_loss_db, c.scatterer_loss_std_db) == (10, 4)


def test_sensing_signal(h3):  # specs/sensing.md, Signal and D22, D29
    s = h3.sensing
    assert (s.symbols, s.symbols_per_tdd_period, s.truck_symbols_per_tdd_period) == (56, 4, 2)
    assert s.update_period_ms == 80
    tdd_ms = len(h3.radio.carrier.tdd_pattern) * h3.radio.carrier.slot_ms
    assert s.symbols / s.symbols_per_tdd_period * tdd_ms == 8.75
    per_update = h3.radio.carrier.downlink_symbols_per_ms * s.update_period_ms
    assert 100 * s.symbols / per_update == pytest.approx(0.84, abs=0.005)
    truck = s.symbols * s.truck_symbols_per_tdd_period / s.symbols_per_tdd_period
    assert 100 * truck / per_update == pytest.approx(0.42, abs=0.005)


def test_sensing_errors(h3):  # specs/sensing.md, Error model
    e = h3.sensing.errors
    assert (e.angle_deg, e.range_m, e.radial_speed_ms) == (0.5, 0.2, 0.5)
    assert (e.alignment_deg, e.detection_probability, e.wrong_target_share) == (0.25, 0.95, 0.02)
    assert (e.processing_age_ms, e.min_radial_speed_ms) == (10, 0.61)


def test_trust_gate(h3):  # specs/sensing.md, Tracking and trust gate
    t = h3.sensing.trust
    assert (t.max_age_ms, t.hidden_max_age_ms, t.max_track_distance) == (200, 1500, 9.2)
    assert (t.max_range_difference_m, t.max_angle_beamwidths) == (25, 1.5)
    assert (t.acceleration_std, t.truck_length_m) == (1, 12)
    assert (t.warning_horizon_ms, t.warning_step_ms) == (1500, 20)


def test_predictors_differ_only_in_the_method(configs):
    """All methods are compared with the same input, loss, and training."""
    files = sorted((configs / "predictor").glob("*.yaml"))
    settings = [load_predictor(f) for f in files]
    assert [s.method for s in settings] == [f.stem for f in files]
    assert len({replace(s, method="gru") for s in settings}) == 1


def test_predictor(h1):  # specs/predictor.md
    p = h1.predictor
    assert p.method == "gru"
    assert (p.history_ms, p.next_ms, p.reserve_ms, p.inference_us) == (1280, 14, 34, 1000)
    assert (p.gru_units, p.dense_units, p.min_std_db, p.max_std_db) == (128, 128, 0.5, 15)
    assert (p.rsrp_offset_dbm, p.rsrp_scale_db, p.rsrp_floor_dbm) == (-100, 15, -125)
    assert p.ranking_weight == 0.1
    t = p.training
    assert (t.learning_rate, t.batch_size, t.max_epochs, t.patience) == (0.001, 256, 50, 5)
    assert (t.decisions_per_trajectory, t.seeds) == (100, (0, 1, 2, 3, 4))


def test_policy(configs):  # specs/policy.md
    for name in ("p0", "p0_ssb", "p1", "p2", "p3"):
        p = load_policy(configs / "policy" / f"{name}.yaml")
        assert p.name == name.upper().replace("_", "-")
        assert (p.setting, p.ai_enabled, p.ciphering) == ("main", True, True)
        assert (p.switching_margin_db, p.wide_beam_margin_db) == (1, 2)
        assert (p.top1_limit, p.top4_limit) == (0.9, 0.9)
        assert (p.probability_samples, p.decision_margin_ms) == (256, 1)
        s = p.secrecy
        assert (s.max_outage, s.min_rate, s.reflection_allowance_db) == (0.05, 1, 10)
        assert (s.samples, s.table_step_db) == (256, 0.25)
        m = p.model_check
        assert (m.window, m.min_std, m.max_std, m.failures, m.active) == (200, 0.9, 1.1, 2, False)


def test_experiments(h1, h3, h4):  # specs/README.md, scenario.md, design-baseline.md
    assert h1.measurement_periods_ms == (20, 40, 80, 160)
    assert [p.name for p in h1.policies] == ["P0", "P0-SSB", "P1"]
    assert [p.name for p in h3.policies] == ["P0", "P0-SSB", "P1", "P2"]
    assert [p.name for p in h4.policies] == ["P0", "P1", "P2", "P3"]
    assert (h1.first_seed, h1.trajectories) == (150_000, 250)
    for e in (h1, h3, h4):  # ml-requirements.md; cross-layer-model.md, from RSRP to MCS
        s = e.statistics
        assert (s.confidence, s.resamples, s.block_error_target) == (0.95, 10_000, 0.1)
        assert (s.probability_bins, s.min_rsrp_dbm) == (10, -125)  # ML13 and ML12
    assert (h3.first_seed, h3.trajectories) == (160_000, 250)
    assert (h4.first_seed, h4.trajectories) == (150_000, 250)


def test_no_experiment_uses_the_test_set(configs):  # specs/scenario.md, AGENTS.md
    for path in (configs / "experiment").glob("*.yaml"):
        e = load_experiment(path)
        assert e.first_seed + e.trajectories <= 200_000, path.name


def test_data_sets(configs):  # specs/scenario.md, Trajectories
    d = load_datasets(configs / "dataset" / "road.yaml")
    assert d.distances_m == (25, 50, 100, 200) and d.speeds_kmh == (30, 60, 120)
    assert {n: (s.conditions, s.per_condition, s.first_seed) for n, s in d.sets.items()} == {
        "training": ("all", 100, 0), "validation": ("all", 20, 100_000),
        "validation_primary": ("primary", 250, 150_000),
        "validation_blockage": ("blockage", 250, 160_000), "test": ("all", 50, 200_000),
        "test_primary": ("primary", 1000, 300_000),
        "test_blockage": ("blockage", 1000, 400_000)}

#!/usr/bin/env python3
# Author: Rajib Dash
"""A wrong configuration stops the run before it starts (docs/software-architecture.md, Errors)."""
import dataclasses

import pytest
import yaml

from secure_isac import config
from secure_isac.config import ConfigError

# Function and one complete file for each kind of configuration
LOADERS = {"radio": config.load_radio, "scenario": config.load_scenario,
           "sensing": config.load_sensing, "predictor": config.load_predictor,
           "policy": config.load_policy,
           "dataset": config.load_datasets, "signalling": config.load_signalling,
           "device": config.load_device_options, "weights": config.load_weights}
MAIN = {"radio": "main", "scenario": "primary", "sensing": "main", "predictor": "gru",
        "policy": "p3", "dataset": "road", "signalling": "main", "device": "main",
        "weights": "main"}


@pytest.fixture
def load_changed(configs, tmp_path):
    """Load a valid file after one change."""
    def run(kind, change):
        data = yaml.safe_load((configs / kind / f"{MAIN[kind]}.yaml").read_text("utf-8"))
        change(data)
        path = tmp_path / "changed.yaml"
        path.write_text(yaml.safe_dump(data), "utf-8")
        return LOADERS[kind](path)
    return run


def put(*keys, value):
    """Return a change that sets one value, given by the names that lead to it."""
    def change(data):
        for k in keys[:-1]:
            data = data[k]
        data[keys[-1]] = value
    return change


def test_every_file_loads(configs):
    count = 0
    for kind, load in {**LOADERS, "experiment": config.load_experiment}.items():
        for path in sorted((configs / kind).glob("*.yaml")):
            load(path)
            count += 1
    assert count == len(list(configs.rglob("*.yaml"))) > 0


@pytest.mark.parametrize("kind", LOADERS)
def test_unknown_value(load_changed, kind):
    with pytest.raises(ConfigError, match="unknown.*typo"):
        load_changed(kind, put("typo", value=1))


@pytest.mark.parametrize("kind", LOADERS)
def test_every_missing_value_is_found(load_changed, configs, kind):
    data = yaml.safe_load((configs / kind / f"{MAIN[kind]}.yaml").read_text("utf-8"))
    # Names on the first level, and inside of each group
    keys = [(k,) for k in data] + [(k, n) for k, v in data.items() if isinstance(v, dict)
                                   for n in v]
    for key in keys:
        def remove(d, key=key):
            for k in key[:-1]:
                d = d[k]
            del d[key[-1]]
        with pytest.raises(ConfigError, match=f"missing.*{key[-1]}"):
            load_changed(kind, remove)


@pytest.mark.parametrize("kind, keys, value, text", [
    ("radio", ("carrier", "resource_blocks"), 264.5, "resource_blocks"),
    ("radio", ("carrier", "resource_blocks"), True, "resource_blocks"),
    ("radio", ("carrier", "frequency_ghz"), "28", "frequency_ghz"),
    ("radio", ("carrier", "frequency_ghz"), float("nan"), "frequency_ghz"),
    ("radio", ("carrier", "frequency_ghz"), float("inf"), "frequency_ghz"),
    ("radio", ("carrier", "tdd_pattern"), "DDDXU", "tdd_pattern"),
    ("radio", ("carrier", "special_guard"), 3, "14 symbols"),
    ("radio", ("carrier",), 5, "carrier"),
    ("radio", ("link", "amplifier_efficiency"), 0, "amplifier_efficiency"),
    ("radio", ("link", "amplifier_efficiency"), 1.2, "amplifier_efficiency"),
    ("sensing", ("echo", "false_alarm_probability"), 1, "false_alarm_probability"),
    ("radio", ("array", "columns"), 15, "64"),
    ("radio", ("measurement", "period_ms"), 100, "period_ms"),
    ("radio", ("measurement", "search"), "random", "search"),
    ("radio", ("measurement", "max_dbm"), -150, "max_dbm"),
    ("radio", ("switching", "predicted", "use_slot"), 20, "order"),
    ("scenario", ("propagation",), "nlos", "propagation"),
    ("scenario", ("blockage",), 1, "blockage"),
    ("scenario", ("distance_m",), -100, "distance_m"),
    ("scenario", ("blocker", "latest_start"), 0.2, "latest_start"),
    ("scenario", ("min_speed_share",), 0, "min_speed_share"),
    ("scenario", ("min_speed_share",), 1.1, "min_speed_share"),
    ("scenario", ("max_speed_share",), 0.9, "max_speed_share"),
    ("sensing", ("symbols",), 57, "symbols"),
    ("sensing", ("truck_symbols_per_tdd_period",), 5, "truck_symbols"),
    ("sensing", ("errors", "detection_probability"), 1.5, "detection_probability"),
    ("sensing", ("errors", "angle_deg"), -0.5, "angle_deg"),
    ("predictor", ("method",), "lstm", "method"),
    ("predictor", ("min_std_db",), 20, "std"),
    ("predictor", ("training", "seeds"), [], "seeds"),
    ("predictor", ("training", "seeds"), [0, 0], "seeds"),
    ("predictor", ("training", "seeds"), [0, "1"], "seeds"),
    ("policy", ("name",), "P4", "name"),
    ("policy", ("ai_enabled",), "yes", "ai_enabled"),
    ("policy", ("top1_limit",), 90, "top1_limit"),
    ("policy", ("secrecy", "max_outage"), 5, "max_outage"),
    ("policy", ("model_check", "min_std"), 1.2, "std"),
])
def test_wrong_value(load_changed, kind, keys, value, text):
    with pytest.raises(ConfigError, match=text):
        load_changed(kind, put(*keys, value=value))


def test_blockage_is_not_tested_at_25_m_and_120_kmh(load_changed):  # specs/scenario.md
    def change(data):
        data.update(distance_m=25, speed_kmh=120, blockage=True)
    with pytest.raises(ConfigError, match="25 m"):
        load_changed("scenario", change)


def test_whole_number_is_accepted_as_float(load_changed):
    value = load_changed("radio", put("carrier", "frequency_ghz", value=28)).carrier.frequency_ghz
    assert isinstance(value, float)


def test_configuration_cannot_be_changed(configs):
    radio = config.load_radio(configs / "radio" / "main.yaml")
    with pytest.raises(dataclasses.FrozenInstanceError):
        radio.carrier.frequency_ghz = 3.5


@pytest.mark.parametrize("text", ["", "- 1", "a: [", "a: 1\na: 2",
                                  "!!python/object/apply:os.getcwd []"])
def test_broken_file(tmp_path, text):
    path = tmp_path / "broken.yaml"
    path.write_text(text, "utf-8")
    with pytest.raises(ConfigError, match="broken.yaml"):
        config.load_radio(path)


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="nothing.yaml"):
        config.load_radio(tmp_path / "nothing.yaml")


def changed_experiment(configs, tmp_path, **values):
    """Write the H1 experiment with other values, next to links to the real files."""
    data = yaml.safe_load((configs / "experiment" / "h1_prediction.yaml").read_text("utf-8"))
    data.update(values)
    for kind in LOADERS:
        (tmp_path / kind).symlink_to(configs / kind)
    (tmp_path / "experiment").mkdir()
    path = tmp_path / "experiment" / "changed.yaml"
    path.write_text(yaml.safe_dump(data), "utf-8")
    return path


@pytest.mark.parametrize("values, text", [
    ({"radio": "nothing"}, "nothing.yaml"),
    ({"radio": "../radio/main"}, "radio"),
    ({"policies": []}, "policies"),
    ({"policies": ["p0", "p0"]}, "policies"),
    ({"measurement_periods_ms": [20, 30]}, "measurement_periods_ms"),
    ({"trajectories": 0}, "trajectories"),
])
def test_wrong_experiment(configs, tmp_path, values, text):
    with pytest.raises(ConfigError, match=text):
        config.load_experiment(changed_experiment(configs, tmp_path, **values))

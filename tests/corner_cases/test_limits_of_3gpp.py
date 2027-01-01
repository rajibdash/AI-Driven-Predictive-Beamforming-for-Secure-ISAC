#!/usr/bin/env python3
# Author: Rajib Dash
"""CC14: a cell that is too large, or an SSB in the uplink, never starts a run.

The limits are worked out by hand from TS 38.211, 38.133, and 38.213.
"""
from dataclasses import replace

import pytest
import yaml

from secure_isac.config import ConfigError, load_experiment, load_radio, max_cell_radius_m


@pytest.fixture
def changed(configs, tmp_path):
    """Copy of the configuration with other values in one file."""
    def run(kind, name, **values):
        for folder in configs.iterdir():
            if folder.is_dir():
                (tmp_path / folder.name).mkdir(exist_ok=True)
                for file in folder.glob("*.yaml"):
                    (tmp_path / folder.name / file.name).write_bytes(file.read_bytes())
        path = tmp_path / kind / f"{name}.yaml"
        data = yaml.safe_load(path.read_text("utf-8"))
        for key, value in values.items():
            part = data["carrier"] if kind == "radio" else data
            assert key in part
            part[key] = value
        path.write_text(yaml.safe_dump(data), "utf-8")
        return tmp_path
    return run


@pytest.mark.parametrize("guard, radius_m", [
    # A symbol is 17,536 T_c. Two symbols less 2 x 13,792 T_c are 7,488 T_c, or 3.81 us
    (2, 570.9),
    # One symbol is shorter than the turnaround and the timing offset together
    (1, -766.1),
    # Each further symbol adds 1,337.0 m
    (3, 1907.9)])
def test_radius_of_the_guard_period(radio, guard, radius_m):
    carrier = replace(radio.carrier, special_guard=guard, special_downlink=12 - guard)
    assert max_cell_radius_m(carrier) == pytest.approx(radius_m, abs=0.1)


def test_cell_radius(changed):
    """At 400 m and 30 degrees, the path ends at 461.9 m, and the lead-in adds 64 m at most."""
    load_experiment(changed("scenario", "primary", distance_m=400) / "experiment"
                    / "h1_prediction.yaml")
    folder = changed("scenario", "primary", distance_m=500)
    with pytest.raises(ConfigError, match=r"h1_prediction.*outside of the cell.*571 m.*38\.211"):
        load_experiment(folder / "experiment" / "h1_prediction.yaml")


def test_lead_in_belongs_to_the_cell(changed):
    """470 m ends at 542.7 m. Only with the lead-in does the user leave the cell."""
    folder = changed("scenario", "primary", distance_m=470)
    with pytest.raises(ConfigError, match="outside of the cell"):
        load_experiment(folder / "experiment" / "h1_prediction.yaml")
    folder = changed("scenario", "primary", distance_m=470, lead_in_s=0.1)
    load_experiment(folder / "experiment" / "h1_prediction.yaml")


@pytest.mark.parametrize("values, ssb", [
    # SSB 0 to 7 start in symbols 4, 8, 16, 20, 32, 36, 44, and 48, so in the slots 0 to 3
    ({"tdd_pattern": "DDSUU"}, 5),            # symbols 8 to 11 of the special slot
    ({"tdd_pattern": "DSUUU"}, 4),
    ({"special_downlink": 9, "special_guard": 3}, 7),                  # ends in symbol 9
    ({"special_downlink": 5, "special_guard": 7}, 6)])
def test_ssb_in_the_uplink(changed, values, ssb):
    path = changed("radio", "main", **values) / "radio" / "main.yaml"
    with pytest.raises(ConfigError, match=rf"main\.yaml.*SSB {ssb} .*TS 38\.213"):
        load_radio(path)


def test_ssb_fits_exactly(changed):
    """SSB 7 uses the symbols 6 to 9 of the special slot, which has 10 downlink symbols."""
    load_radio(changed("radio", "main") / "radio" / "main.yaml")

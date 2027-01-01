# Author: Rajib Dash
"""Read and check the configuration files.

Values and their meaning are defined in docs/specs. There are no defaults: a missing,
unknown, or wrong value raises ConfigError, so a run stops before it starts.
"""
import math
import re
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from typing import Literal, get_args, get_origin, get_type_hints

import yaml

MEASUREMENT_PERIODS_MS = (20, 40, 80, 160)


class ConfigError(ValueError):
    """The configuration cannot be used."""


def _require(condition, message):
    if not condition:
        raise ConfigError(message)


def _positive(obj, *names):
    for name in names:
        _require(getattr(obj, name) > 0, f"{name} must be above 0")


def _not_negative(obj, *names):
    for name in names:
        _require(getattr(obj, name) >= 0, f"{name} must not be negative")


def _share(obj, *names):
    for name in names:
        _require(0 <= getattr(obj, name) <= 1, f"{name} must be from 0 to 1")


# Radio ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Carrier:
    frequency_ghz: float
    bandwidth_mhz: float
    resource_blocks: int
    subcarrier_spacing_khz: Literal[15, 30, 60, 120, 240]
    tdd_pattern: str
    special_downlink: int
    special_guard: int
    special_uplink: int
    max_spectral_efficiency: float
    min_sinr_db: float

    def __post_init__(self):
        _positive(self, "frequency_ghz", "bandwidth_mhz", "resource_blocks",
                  "max_spectral_efficiency")
        _not_negative(self, "special_downlink", "special_guard", "special_uplink")
        _require(re.fullmatch("[DSU]+", self.tdd_pattern),
                 "tdd_pattern may contain only D, S, and U")
        _require(self.special_downlink + self.special_guard + self.special_uplink == 14,
                 "the special slot must have 14 symbols")

    @property
    def slot_ms(self):
        return 15 / self.subcarrier_spacing_khz

    @property
    def downlink_symbols_per_ms(self):
        symbols = (14 * self.tdd_pattern.count("D")
                   + self.special_downlink * self.tdd_pattern.count("S"))
        return symbols / (len(self.tdd_pattern) * self.slot_ms)


@dataclass(frozen=True)
class Array:
    columns: int
    rows: int
    height_m: float
    downtilt_deg: float
    element_gain_dbi: float
    wide_beams: int
    wide_columns: int
    wide_rows: int

    def __post_init__(self):
        _positive(self, "columns", "rows", "height_m", "wide_beams", "wide_columns", "wide_rows")
        _require(self.columns * self.rows == 64, "columns x rows must be 64")
        _require(self.wide_columns <= self.columns and self.wide_rows <= self.rows,
                 "wide_columns and wide_rows must fit into the array")
        _require(-90 < self.downtilt_deg < 90, "downtilt_deg must be between -90 and 90")


@dataclass(frozen=True)
class Measurement:
    period_ms: Literal[20, 40, 80, 160]
    search: Literal["hierarchical", "exhaustive"]
    reported_beams: int
    report_all: bool
    noise_dbm_per_re: float
    error_db: float
    min_dbm: float
    max_dbm: float
    strongest_step_db: float
    other_step_db: float
    other_range_db: float
    known_beam_ms: int
    active_beams: int
    ssb_period_ms: int

    def __post_init__(self):
        _positive(self, "strongest_step_db", "other_step_db", "other_range_db", "known_beam_ms",
                  "ssb_period_ms")
        _not_negative(self, "error_db")
        _require(1 <= self.reported_beams <= 64, "reported_beams must be from 1 to 64")
        _require(1 <= self.active_beams <= 64, "active_beams must be from 1 to 64")
        _require(self.min_dbm < self.max_dbm, "max_dbm must be above min_dbm")


@dataclass(frozen=True)
class SwitchSlots:
    dci_slot: int
    ack_slot: int
    use_slot: int


@dataclass(frozen=True)
class Switching:
    report_slot: int
    conventional: SwitchSlots
    predicted: SwitchSlots
    inactive_extra_ms: float
    lost_downlink_slots: int

    def __post_init__(self):
        _not_negative(self, "report_slot", "inactive_extra_ms", "lost_downlink_slots")
        for s in (self.conventional, self.predicted):
            _require(self.report_slot < s.dci_slot < s.ack_slot < s.use_slot,
                     "slots must be in the order report, DCI, ACK, use")


@dataclass(frozen=True)
class Radio:
    decision_interval_ms: int
    carrier: Carrier
    array: Array
    measurement: Measurement
    switching: Switching

    def __post_init__(self):
        _positive(self, "decision_interval_ms")
        _require(self.measurement.period_ms % self.decision_interval_ms == 0,
                 "period_ms must be a multiple of decision_interval_ms")


# Scenario ------------------------------------------------------------------------------

@dataclass(frozen=True)
class PathLoss:
    intercept_db: float
    distance_slope: float
    frequency_slope: float
    shadowing_db: float
    correlation_m: float

    def __post_init__(self):
        _positive(self, "distance_slope", "frequency_slope", "correlation_m")
        _not_negative(self, "shadowing_db")


@dataclass(frozen=True)
class Channel:
    aligned_constant_db: float
    los: PathLoss
    nlos: PathLoss
    wall_share: float
    wall_loss_db: float
    scatterers: int
    scatterer_share: float
    scatterer_near_m: float
    scatterer_far_m: float
    scatterer_height_m: float
    scatterer_loss_db: float
    scatterer_loss_std_db: float

    def __post_init__(self):
        _positive(self, "wall_share", "scatterer_share")
        _not_negative(self, "wall_loss_db", "scatterers", "scatterer_height_m",
                      "scatterer_loss_std_db")
        _require(self.scatterer_near_m < self.scatterer_far_m,
                 "scatterer_far_m must be above scatterer_near_m")


@dataclass(frozen=True)
class Blocker:
    length_m: float
    height_m: float
    lane_offset_m: float
    speed_kmh: float
    earliest_start: float
    latest_start: float
    loss_db: float
    ramp_ms: float

    def __post_init__(self):
        _positive(self, "length_m", "height_m", "lane_offset_m", "speed_kmh")
        _not_negative(self, "loss_db", "ramp_ms")
        _share(self, "earliest_start", "latest_start")
        _require(self.earliest_start <= self.latest_start,
                 "latest_start must not be below earliest_start")


@dataclass(frozen=True)
class Eavesdropper:
    behind_lane_m: float
    position_error_m: float

    def __post_init__(self):
        _not_negative(self, "behind_lane_m", "position_error_m")


@dataclass(frozen=True)
class Scenario:
    distance_m: float
    speed_kmh: float
    propagation: Literal["LOS", "NLOS"]
    blockage: bool
    user_height_m: float
    acceleration_std: float
    acceleration_correlation_s: float
    max_azimuth_deg: float
    lead_in_s: float
    step_ms: int
    channel: Channel
    blocker: Blocker
    eavesdropper: Eavesdropper

    def __post_init__(self):
        _positive(self, "distance_m", "speed_kmh", "user_height_m", "acceleration_correlation_s",
                  "step_ms")
        _not_negative(self, "acceleration_std", "lead_in_s")
        _require(0 < self.max_azimuth_deg < 90, "max_azimuth_deg must be between 0 and 90")
        _require(self.blocker.lane_offset_m < self.distance_m,
                 "lane_offset_m must be below distance_m")
        _require(not (self.blockage and self.distance_m == 25 and self.speed_kmh == 120),
                 "blockage is not tested at 25 m and 120 km/h, as it lasts longer than the path")


# Sensing -------------------------------------------------------------------------------

@dataclass(frozen=True)
class SensingErrors:
    angle_deg: float
    range_m: float
    radial_speed_ms: float
    alignment_deg: float
    detection_probability: float
    wrong_target_share: float
    processing_age_ms: float
    min_radial_speed_ms: float

    def __post_init__(self):
        _not_negative(self, "angle_deg", "range_m", "radial_speed_ms", "alignment_deg",
                      "processing_age_ms", "min_radial_speed_ms")
        _share(self, "detection_probability", "wrong_target_share")


@dataclass(frozen=True)
class Trust:
    max_age_ms: float
    hidden_max_age_ms: float
    max_track_distance: float
    max_range_difference_m: float
    max_angle_beamwidths: float
    acceleration_std: float
    truck_length_m: float
    warning_horizon_ms: int
    warning_step_ms: int

    def __post_init__(self):
        _positive(self, *(f.name for f in fields(self)))


@dataclass(frozen=True)
class Sensing:
    symbols: int
    symbols_per_tdd_period: int
    truck_symbols_per_tdd_period: int
    update_period_ms: Literal[10, 20, 40, 80]
    errors: SensingErrors
    trust: Trust

    def __post_init__(self):
        _positive(self, "symbols", "symbols_per_tdd_period")
        _require(self.symbols % self.symbols_per_tdd_period == 0,
                 "symbols must be a multiple of symbols_per_tdd_period")
        _require(0 <= self.truck_symbols_per_tdd_period <= self.symbols_per_tdd_period,
                 "truck_symbols_per_tdd_period must be from 0 to symbols_per_tdd_period")


# Predictor -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Training:
    learning_rate: float
    batch_size: int
    max_epochs: int
    patience: int
    decisions_per_trajectory: int
    seeds: tuple[int, ...]

    def __post_init__(self):
        _positive(self, "learning_rate", "batch_size", "max_epochs", "patience",
                  "decisions_per_trajectory")
        _require(self.seeds and len(set(self.seeds)) == len(self.seeds) and min(self.seeds) >= 0,
                 "seeds must be a list of different numbers from 0")


@dataclass(frozen=True)
class Predictor:
    method: Literal["last_best", "kalman", "gru"]
    history_ms: int
    next_ms: int
    reserve_ms: int
    inference_us: int
    min_std_db: float
    max_std_db: float
    rsrp_offset_dbm: float
    rsrp_scale_db: float
    rsrp_floor_dbm: float
    gru_units: int
    dense_units: int
    ranking_weight: float
    training: Training

    def __post_init__(self):
        _positive(self, "history_ms", "next_ms", "min_std_db", "rsrp_scale_db", "gru_units",
                  "dense_units")
        _not_negative(self, "inference_us", "ranking_weight")
        _require(self.next_ms < self.reserve_ms, "reserve_ms must be above next_ms")
        _require(self.min_std_db < self.max_std_db, "max_std_db must be above min_std_db")


# Policy --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Secrecy:
    max_outage: float
    min_rate: float
    reflection_allowance_db: float
    samples: int
    table_step_db: float

    def __post_init__(self):
        _share(self, "max_outage")
        _positive(self, "samples", "table_step_db")
        _not_negative(self, "min_rate")


@dataclass(frozen=True)
class ModelCheck:
    active: bool  # false: the result is only logged
    window: int
    min_std: float
    max_std: float
    failures: int

    def __post_init__(self):
        _positive(self, "window", "failures", "min_std")
        _require(self.min_std < self.max_std, "max_std must be above min_std")


@dataclass(frozen=True)
class Policy:
    name: Literal["P0", "P0-SSB", "P1", "P2", "P3"]
    setting: Literal["main", "extended"]
    ai_enabled: bool
    ciphering: bool
    switching_margin_db: float
    top1_limit: float
    top4_limit: float
    probability_samples: int
    decision_margin_ms: float
    secrecy: Secrecy
    model_check: ModelCheck

    def __post_init__(self):
        _not_negative(self, "switching_margin_db", "decision_margin_ms")
        _share(self, "top1_limit", "top4_limit")
        _positive(self, "probability_samples")


# Experiment ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Experiment:
    radio: Radio
    scenario: Scenario
    sensing: Sensing
    predictor: Predictor
    policies: tuple[Policy, ...]
    measurement_periods_ms: tuple[int, ...]
    first_seed: int
    trajectories: int


@dataclass(frozen=True)
class _ExperimentFile:
    """An experiment as written in YAML: names of the other files."""
    radio: str
    scenario: str
    sensing: str
    predictor: str
    policies: tuple[str, ...]
    measurement_periods_ms: tuple[int, ...]
    first_seed: int
    trajectories: int

    def __post_init__(self):
        for kind in ("radio", "scenario", "sensing", "predictor"):
            _require(re.fullmatch(r"\w+", getattr(self, kind)), f"{kind} must be a file name")
        _require(self.policies and len(set(self.policies)) == len(self.policies)
                 and all(re.fullmatch(r"\w+", p) for p in self.policies),
                 "policies must be a list of different file names")
        periods = self.measurement_periods_ms
        _require(periods and set(periods) <= set(MEASUREMENT_PERIODS_MS)
                 and len(set(periods)) == len(periods),
                 f"measurement_periods_ms must be different values of {MEASUREMENT_PERIODS_MS}")
        _not_negative(self, "first_seed")
        _positive(self, "trajectories")


# Reading -------------------------------------------------------------------------------

class _Loader(yaml.SafeLoader):
    """Safe loader that does not accept a key twice."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(k, deep=True) for k, _ in node.value]
        if any(keys.count(k) > 1 for k in keys):
            raise yaml.YAMLError("a name occurs more than once")
        return super().construct_mapping(node, deep)


def _convert(kind, value, name):
    """Return value as the given type. Only a whole number may become a float."""
    if is_dataclass(kind):
        return _build(kind, value, name)
    if get_origin(kind) is Literal:
        allowed = get_args(kind)
        _require(type(value) in {type(a) for a in allowed} and value in allowed,
                 f"{name} must be one of {allowed}, and not {value!r}")
        return value
    if get_origin(kind) is tuple:
        _require(isinstance(value, list), f"{name} must be a list")
        return tuple(_convert(get_args(kind)[0], v, name) for v in value)
    if kind is float:
        _require(type(value) in (int, float) and math.isfinite(value),
                 f"{name} must be a finite number, and not {value!r}")
        return float(value)
    _require(type(value) is kind, f"{name} must be of type {kind.__name__}, and not {value!r}")
    return value


def _build(cls, data, name):
    _require(isinstance(data, dict), f"{name} must be a group of values")
    types = get_type_hints(cls)
    prefix = f"{name}." if name else ""
    unknown = [f"{prefix}{k}" for k in data if k not in types]
    missing = [f"{prefix}{k}" for k in types if k not in data]
    _require(not unknown, f"unknown values: {', '.join(unknown)}")
    _require(not missing, f"missing values: {', '.join(missing)}")
    return cls(**{k: _convert(t, data[k], f"{prefix}{k}") for k, t in types.items()})


def _load(cls, path):
    try:
        data = yaml.load(Path(path).read_text("utf-8"), Loader=_Loader)
        return _build(cls, data, "")
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ConfigError) as error:
        raise ConfigError(f"{path}: {error}") from error


def load_radio(path):
    return _load(Radio, path)


def load_scenario(path):
    return _load(Scenario, path)


def load_sensing(path):
    return _load(Sensing, path)


def load_predictor(path):
    return _load(Predictor, path)


def load_policy(path):
    return _load(Policy, path)


def load_experiment(path):
    """Load an experiment and the files it names, from the folders next to its own."""
    file = _load(_ExperimentFile, path)
    folder = Path(path).parent.parent
    return Experiment(
        radio=load_radio(folder / "radio" / f"{file.radio}.yaml"),
        scenario=load_scenario(folder / "scenario" / f"{file.scenario}.yaml"),
        sensing=load_sensing(folder / "sensing" / f"{file.sensing}.yaml"),
        predictor=load_predictor(folder / "predictor" / f"{file.predictor}.yaml"),
        policies=tuple(load_policy(folder / "policy" / f"{p}.yaml") for p in file.policies),
        measurement_periods_ms=file.measurement_periods_ms,
        first_seed=file.first_seed, trajectories=file.trajectories)

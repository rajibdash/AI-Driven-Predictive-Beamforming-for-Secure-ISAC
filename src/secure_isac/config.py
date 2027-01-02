#!/usr/bin/env python3
# Author: Rajib Dash
"""Read and check the configuration files.

Values and their meaning are defined in docs/specs. There are no defaults: a missing,
unknown, or wrong value raises ConfigError, so a run stops before it starts.

Each class below is one group of values in a YAML file. The end of a name gives its unit,
for example _db, _ms, or _deg. A method __post_init__ holds the rules that a type alone
cannot express.
"""
import math
import re
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from typing import Literal, get_args, get_origin, get_type_hints

import yaml

MEASUREMENT_PERIODS_MS = (20, 40, 80, 160)  # T_m, docs/specs/README.md


class ConfigError(ValueError):
    """The configuration cannot be used."""


def _require(condition, message):
    """Raise ConfigError with the message if the condition does not hold."""
    if not condition:
        raise ConfigError(message)


def _positive(obj, *names):
    """Each named value must be above 0."""
    for name in names:
        _require(getattr(obj, name) > 0, f"{name} must be above 0")


def _not_negative(obj, *names):
    """Each named value must be 0 or more."""
    for name in names:
        _require(getattr(obj, name) >= 0, f"{name} must not be negative")


def _share(obj, *names):
    """Each named value must be from 0 to 1."""
    for name in names:
        _require(0 <= getattr(obj, name) <= 1, f"{name} must be from 0 to 1")


# Limits of 3GPP that several values must meet together (CC14) ---------------------------

TIME_UNIT_S = 1 / (480_000 * 4096)  # T_c (TS 38.211, 4.1)
TURNAROUND = 13_792  # T_c, from receiving to sending, in FR2 (TS 38.211, Table 4.3.2-3)
TIMING_ADVANCE_OFFSET = 13_792  # T_c, in FR2 (TS 38.133, Table 7.1.2-2)
# First symbols of the SSB positions at 120 kHz, Case D (TS 38.213, 4.1)
SSB_SYMBOLS = tuple(28 * n + first for n in (0, 1, 2, 3, 5, 6, 7, 8, 10, 11, 12, 13, 15, 16, 17, 18)
                    for first in (4, 8, 16, 20))
SSB_LENGTH = 4


def max_cell_radius_m(carrier: "Carrier"):
    """Largest distance of a device that can still switch to sending in the guard period."""
    symbol = 2192 * 64 * 15 // carrier.subcarrier_spacing_khz  # T_c, with its cyclic prefix
    free = carrier.special_guard * symbol - TURNAROUND - TIMING_ADVANCE_OFFSET
    return 299_792_458 / 2 * free * TIME_UNIT_S


def _check_ssb(radio: "Radio"):
    """The wide beams use the first SSB positions, and none may lie in the uplink."""
    c, wide = radio.carrier, radio.array.wide_beams
    _require(c.subcarrier_spacing_khz == 120 and wide <= len(SSB_SYMBOLS),
             "the SSB positions are known for 120 kHz and at most 64 wide beams (TS 38.213, 4.1)")
    downlink = {"D": 14, "S": c.special_downlink, "U": 0}
    for index, first in enumerate(SSB_SYMBOLS[:wide]):
        slot, symbol = divmod(first, 14)
        end = downlink[c.tdd_pattern[slot % len(c.tdd_pattern)]]
        _require(symbol + SSB_LENGTH <= end,
                 f"SSB {index} does not lie in downlink symbols (TS 38.213, 4.1 and 11.1)")


def _check_cell(radio: "Radio", scenario: "Scenario"):
    """No user may be farther away than the guard period allows, also in the lead-in."""
    speed = scenario.speed_kmh / 3.6 * scenario.max_speed_share
    along = (scenario.distance_m * math.tan(math.radians(scenario.max_azimuth_deg))
             + speed * scenario.lead_in_s)
    farthest, limit = math.hypot(scenario.distance_m, along), max_cell_radius_m(radio.carrier)
    _require(farthest <= limit,
             f"a user at {farthest:.0f} m is outside of the cell: {radio.carrier.special_guard} "
             f"guard symbols reach {limit:.0f} m (TS 38.211, 4.3.2 and TS 38.133, 7.1.2)")


# Radio ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Carrier:
    """Carrier, slot structure, and limits of the link."""

    frequency_ghz: float
    bandwidth_mhz: float
    resource_blocks: int
    subcarrier_spacing_khz: Literal[15, 30, 60, 120, 240]
    tdd_pattern: str
    special_downlink: int  # symbols of the special slot S
    special_guard: int
    special_uplink: int
    max_spectral_efficiency: float  # bit/s/Hz
    min_sinr_db: float  # lowest SINR at which data can be sent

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
        """Length of a slot. It is 1 ms at 15 kHz, and halves when the spacing doubles."""
        return 15 / self.subcarrier_spacing_khz

    @property
    def symbol_ms(self):
        """Mean length of a symbol, with its cyclic prefix."""
        return self.slot_ms / 14

    @property
    def downlink_symbols_per_ms(self):
        """Mean over one TDD pattern. Uplink slots count as zero."""
        symbols = (14 * self.tdd_pattern.count("D")
                   + self.special_downlink * self.tdd_pattern.count("S"))
        return symbols / (len(self.tdd_pattern) * self.slot_ms)


@dataclass(frozen=True)
class Link:
    """Power, noise, and losses of docs/system-budgets.md."""

    transmit_power_dbm: float
    losses_db: float  # implementation, polarization, body or vehicle
    device_elements: int  # of the same type as in the base station
    device_noise_figure_db: float
    station_noise_figure_db: float
    amplifier_efficiency: float
    inference_power_w: float

    def __post_init__(self):
        _positive(self, "device_elements", "amplifier_efficiency", "inference_power_w")
        _not_negative(self, "losses_db", "device_noise_figure_db", "station_noise_figure_db")
        _share(self, "amplifier_efficiency")


@dataclass(frozen=True)
class Array:
    """Transmit antenna of the base station, and its wide SSB beams."""

    columns: int  # horizontal elements, and beams per row
    rows: int  # vertical elements, and rows of beams
    height_m: float
    downtilt_deg: float
    element_gain_dbi: float
    wide_beams: int
    wide_columns: int  # elements used for a wide beam
    wide_rows: int

    def __post_init__(self):
        _positive(self, "columns", "rows", "height_m", "wide_beams", "wide_columns", "wide_rows")
        _require(self.columns * self.rows == 64, "columns x rows must be 64")
        _require(self.wide_columns <= self.columns and self.wide_rows <= self.rows,
                 "wide_columns and wide_rows must fit into the array")
        _require(-90 < self.downtilt_deg < 90, "downtilt_deg must be between -90 and 90")


@dataclass(frozen=True)
class Measurement:
    """Beam measurement and report of the device."""

    period_ms: Literal[20, 40, 80, 160]
    search: Literal["hierarchical", "exhaustive"]
    reported_beams: int  # strongest beams per round
    report_all: bool  # full-input variant
    noise_dbm_per_re: float
    error_db: float  # deviation of the normal error
    min_dbm: float
    max_dbm: float
    strongest_step_db: float
    other_step_db: float  # step of the difference to the strongest beam
    other_range_db: float
    known_beam_ms: int  # how long a reported beam stays known to the device
    active_beams: int  # beams that a DCI can select
    ssb_period_ms: int

    def __post_init__(self):
        _positive(self, "strongest_step_db", "other_step_db", "other_range_db", "known_beam_ms",
                  "ssb_period_ms")
        _not_negative(self, "error_db")
        _require(1 <= self.reported_beams <= 64, "reported_beams must be from 1 to 64")
        _require(1 <= self.active_beams <= 64, "active_beams must be from 1 to 64")
        _require(self.min_dbm < self.max_dbm, "max_dbm must be above min_dbm")


@dataclass(frozen=True)
class Processing:
    """Processing times of the device and the base station. They decide the slot of each event."""

    report_symbols: Literal[14, 28, 56]  # from the CSI-RS to the beam report
    decoding_symbols: int  # from the data to the HARQ-ACK
    grant_symbols: int  # from the uplink grant to the uplink data
    application_symbols: int  # from the HARQ-ACK to the new beam
    control_symbols: int  # at the start of a slot, carry the DCI
    advance_slots: int  # how far the scheduler works ahead
    alignment_ms: float  # of beam reports and sensing, before the forecast
    policy_ms: float

    def __post_init__(self):
        _positive(self, "control_symbols")
        _not_negative(self, "decoding_symbols", "grant_symbols", "application_symbols",
                      "advance_slots", "alignment_ms", "policy_ms")


@dataclass(frozen=True)
class SwitchSlots:
    """Slots of one beam switch, counted from the start of the measurement."""

    dci_slot: int
    ack_slot: int
    use_slot: int


@dataclass(frozen=True)
class Switching:
    """Timing of a beam switch for P0 and for P1 to P3."""

    report_slot: int
    conventional: SwitchSlots  # P0 and P0-SSB
    predicted: SwitchSlots  # P1 to P3, with time for inference
    inactive_extra_ms: float  # additional time if the beam was not active
    lost_downlink_slots: int  # slots without data at each switch

    def __post_init__(self):
        _not_negative(self, "report_slot", "inactive_extra_ms", "lost_downlink_slots")
        for s in (self.conventional, self.predicted):
            _require(self.report_slot < s.dci_slot < s.ack_slot < s.use_slot,
                     "slots must be in the order report, DCI, ACK, use")


@dataclass(frozen=True)
class Radio:
    """Everything that describes the base station and its beam management."""

    decision_interval_ms: int
    carrier: Carrier
    link: Link
    array: Array
    measurement: Measurement
    processing: Processing
    switching: Switching

    def __post_init__(self):
        _positive(self, "decision_interval_ms")
        _require(self.measurement.period_ms % self.decision_interval_ms == 0,
                 "period_ms must be a multiple of decision_interval_ms")


# Scenario ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Signalling:
    """Options of the DCI formats. Each one sets the width of a field (TS 38.212, 7.3.1)."""

    bandwidth_part_bits: int
    downlink_time_entries: int
    uplink_time_entries: int
    harq_timing_entries: int
    dynamic_harq_codebook: bool
    tci_in_dci: bool
    downlink_antenna_port_bits: int
    uplink_antenna_port_bits: int
    srs_resource_bits: int
    precoding_bits: int
    csi_request_bits: int
    beta_offset_bits: Literal[0, 2]

    def __post_init__(self):
        for name, low, high in (
                ("bandwidth_part_bits", 0, 2), ("downlink_time_entries", 1, 16),
                ("uplink_time_entries", 1, 16), ("harq_timing_entries", 1, 8),
                ("downlink_antenna_port_bits", 4, 6), ("uplink_antenna_port_bits", 2, 5),
                ("srs_resource_bits", 0, 4), ("precoding_bits", 0, 6),
                ("csi_request_bits", 0, 6)):
            _require(low <= getattr(self, name) <= high,
                     f"{name} must be from {low} to {high}")


@dataclass(frozen=True)
class DeviceOptions:
    """Values of the RRC messages that set up a device and do not follow from other files."""

    cell_id: int
    beam_switch_symbols: Literal[14, 28, 48, 224, 336]
    tracking_period_slots: Literal[80, 160, 320, 640]
    srs_period_slots: Literal[80, 160, 320, 640]
    srs_bandwidth_index: int
    pucch_resource: int
    ciphering: Literal["nea0", "nea1", "nea2", "nea3"]
    integrity: Literal["nia1", "nia2", "nia3"]

    def __post_init__(self):
        for name, high in (("cell_id", 1007), ("srs_bandwidth_index", 63),
                           ("pucch_resource", 127)):
            _require(0 <= getattr(self, name) <= high, f"{name} must be from 0 to {high}")


@dataclass(frozen=True)
class PathLoss:
    """Path loss and shadowing for one state, LOS or NLOS (TR 38.901)."""

    intercept_db: float  # loss = intercept + slopes x log10 of metres and GHz
    distance_slope: float
    frequency_slope: float
    shadowing_db: float
    correlation_m: float  # correlation distance of the shadowing

    def __post_init__(self):
        _positive(self, "distance_slope", "frequency_slope", "correlation_m")
        _not_negative(self, "shadowing_db")


@dataclass(frozen=True)
class Channel:
    """Paths between the base station and a receiver."""

    aligned_constant_db: float  # K: SINR = K - path loss, for an aligned beam
    los: PathLoss
    nlos: PathLoss
    wall_share: float  # distance of the side walls, as a share of the user distance
    wall_loss_db: float
    scatterers: int
    scatterer_share: float  # range along the road, as a share of the user distance
    scatterer_near_m: float  # range across the road, from the lane of the user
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
    """Truck that hides the direct path."""

    length_m: float
    height_m: float
    lane_offset_m: float  # how much closer to the base station it drives
    speed_kmh: float
    earliest_start: float  # start of the blockage, as a share of the evaluated path
    latest_start: float
    loss_db: float
    ramp_ms: float  # time in which the loss rises and falls

    def __post_init__(self):
        _positive(self, "length_m", "height_m", "lane_offset_m", "speed_kmh")
        _not_negative(self, "loss_db", "ramp_ms")
        _share(self, "earliest_start", "latest_start")
        _require(self.earliest_start <= self.latest_start,
                 "latest_start must not be below earliest_start")


@dataclass(frozen=True)
class Eavesdropper:
    """Passive receiver next to the road."""

    behind_lane_m: float
    position_error_m: float  # what the policy does not know about its position

    def __post_init__(self):
        _not_negative(self, "behind_lane_m", "position_error_m")


def _is_tested(distance_m, speed_kmh, blockage):
    """A blockage at 25 m and 120 km/h would last longer than the path."""
    return not (blockage and distance_m == 25 and speed_kmh == 120)


@dataclass(frozen=True)
class Scenario:
    """Road, movement, channel, truck, and eavesdropper of one condition."""

    distance_m: float  # between base station and lane, at the closest point
    speed_kmh: float  # of the user
    propagation: Literal["LOS", "NLOS"]
    blockage: bool
    user_height_m: float
    acceleration_std: float
    acceleration_correlation_s: float
    min_speed_share: float  # limits of the speed, as a share of speed_kmh
    max_speed_share: float
    max_azimuth_deg: float  # the evaluated path ends at this angle on both sides
    lead_in_s: float  # time before the evaluated path, used only as history
    step_ms: int  # time step of the simulation
    channel: Channel
    blocker: Blocker
    eavesdropper: Eavesdropper

    def __post_init__(self):
        _positive(self, "distance_m", "speed_kmh", "user_height_m", "acceleration_correlation_s",
                  "step_ms")
        _not_negative(self, "acceleration_std", "lead_in_s")
        _require(0 < self.min_speed_share <= 1 <= self.max_speed_share,
                 "min_speed_share must be above 0 and up to 1, and max_speed_share at least 1")
        _require(0 < self.max_azimuth_deg < 90, "max_azimuth_deg must be between 0 and 90")
        _require(self.blocker.lane_offset_m < self.distance_m,
                 "lane_offset_m must be below distance_m")
        _require(_is_tested(self.distance_m, self.speed_kmh, self.blockage),
                 "blockage is not tested at 25 m and 120 km/h, as it lasts longer than the path")


# Sensing -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Echo:
    """Assumptions for the echo of a target (docs/system-budgets.md)."""

    cross_section_dbsm: float
    isolation_db: float  # from the transmitter to the sensing receiver
    clutter_above_target_db: float
    clutter_suppression_db: float
    false_alarm_probability: float

    def __post_init__(self):
        _not_negative(self, "isolation_db", "clutter_suppression_db")
        _require(0 < self.false_alarm_probability < 1,
                 "false_alarm_probability must be between 0 and 1")


@dataclass(frozen=True)
class SensingErrors:
    """Errors of the sensed positions. Errors in metres and degrees are deviations."""

    angle_deg: float
    range_m: float
    radial_speed_ms: float  # metres per second
    alignment_deg: float  # fixed offset between the two antennas
    detection_probability: float
    wrong_target_share: float
    processing_age_ms: float  # age of an update when it can first be used
    min_radial_speed_ms: float  # metres per second. Slower targets are lost

    def __post_init__(self):
        _not_negative(self, "angle_deg", "range_m", "radial_speed_ms", "alignment_deg",
                      "processing_age_ms", "min_radial_speed_ms")
        _share(self, "detection_probability", "wrong_target_share")


@dataclass(frozen=True)
class Trust:
    """Limits of the trust gate. Sensing outside of them is rejected."""

    max_age_ms: float
    hidden_max_age_ms: float  # while the truck hides the user
    max_track_distance: float  # squared and normalized distance to the track
    max_range_difference_m: float  # against the timing advance
    max_angle_beamwidths: float  # against the serving beam
    acceleration_std: float
    truck_length_m: float
    warning_horizon_ms: int  # how far a blockage is predicted
    warning_step_ms: int

    def __post_init__(self):
        _positive(self, *(f.name for f in fields(self)))


@dataclass(frozen=True)
class Sensing:
    """Sensing signal, errors, and trust limits."""

    symbols: int  # for one update
    symbols_per_tdd_period: int
    truck_symbols_per_tdd_period: int
    update_period_ms: Literal[10, 20, 40, 80]
    echo: Echo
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
    """Settings for training the GRU."""

    learning_rate: float
    batch_size: int
    max_epochs: int
    patience: int  # epochs without a lower validation loss before it stops
    decisions_per_trajectory: int
    seeds: tuple[int, ...]

    def __post_init__(self):
        _positive(self, "learning_rate", "batch_size", "max_epochs", "patience",
                  "decisions_per_trajectory")
        _require(self.seeds and len(set(self.seeds)) == len(self.seeds) and min(self.seeds) >= 0,
                 "seeds must be a list of different numbers from 0")


@dataclass(frozen=True)
class SimplePredictors:
    """Settings of the predictors without machine learning. Fitted on training data."""

    value_std_db: float  # deviation of a forecast right after the measurement
    value_drift_db: float  # further deviation per second
    unseen_std_db: float  # trackers: further deviation of beams missing in the newest report
    gain_floor_db: float  # lowest gain of a beam, as reflections fill the gaps of the pattern
    angle_std: float  # Kalman filter: deviation of the measured angle
    rate_noise: float  # Kalman filter: change of the rate, per square root of a second
    prior_rate: float  # Kalman filter: deviation of the rate before the first measurement
    memory_s: float  # Bayesian tracker: reports lose their weight over this time
    outlier_share: float  # Bayesian tracker: share of reports that fit to no angle
    difference_std_db: float  # Bayesian tracker: multipath in the difference of two beams
    missing_above_db: float  # Bayesian tracker: a weaker neighbour is not reported
    missing_width_db: float
    residual_s: float  # Bayesian tracker: how long a reflection stays strong

    def __post_init__(self):
        _positive(self, *(f.name for f in fields(self) if f.name != "gain_floor_db"))
        _require(self.gain_floor_db < 0, "gain_floor_db must be below 0")
        _require(self.outlier_share < 1, "outlier_share must be below 1")


@dataclass(frozen=True)
class Attention:
    """Size of the network with convolution, attention, and LSTM."""

    beam_rows: int  # the 64 beams as a picture of rows x columns
    channels: int  # of the convolution
    heads: int
    width: int  # of one step in the attention layer
    forward_units: int
    lstm_units: int

    def __post_init__(self):
        _positive(self, *(f.name for f in fields(self)))
        _require(64 % self.beam_rows == 0 and self.beam_rows % 2 == 0
                 and 64 // self.beam_rows % 2 == 0,
                 "beam_rows must divide 64 beams into an even number of rows and columns")
        _require(self.width % self.heads == 0 and self.width % 2 == 0,
                 "width must be even, and a multiple of heads")


@dataclass(frozen=True)
class Predictor:
    """Forecast method, its input and output, and the size of the networks."""

    method: Literal["last_best", "kalman", "bayes", "gru", "attention"]
    history_ms: int
    next_ms: int  # from the decision to the middle of the next interval
    reserve_ms: int  # to the middle of the interval after it
    inference_us: int
    min_std_db: float
    max_std_db: float
    rsrp_offset_dbm: float  # input = (RSRP - offset) / scale
    rsrp_scale_db: float
    rsrp_floor_dbm: float  # lower true values are set to this one
    gru_units: int
    dense_units: int
    ranking_weight: float  # weight of the second part of the loss
    training: Training
    attention: Attention
    simple: SimplePredictors

    def __post_init__(self):
        _positive(self, "history_ms", "next_ms", "min_std_db", "rsrp_scale_db", "gru_units",
                  "dense_units")
        _not_negative(self, "inference_us", "ranking_weight")
        _require(self.next_ms < self.reserve_ms, "reserve_ms must be above next_ms")
        _require(self.min_std_db < self.max_std_db, "max_std_db must be above min_std_db")


# Policy --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Secrecy:
    """Secrecy test of P3."""

    max_outage: float  # highest accepted secrecy outage
    min_rate: float  # lowest secrecy rate, bit/s/Hz
    reflection_allowance_db: float
    samples: int  # positions of the eavesdropper and values of the user SINR
    table_step_db: float  # step of the forecast deviation in the table

    def __post_init__(self):
        _share(self, "max_outage")
        _positive(self, "samples", "table_step_db")
        _not_negative(self, "min_rate")


@dataclass(frozen=True)
class ModelCheck:
    """Check of the forecast error during operation."""

    active: bool  # false: the result is only logged
    window: int  # measurement periods
    min_std: float
    max_std: float
    failures: int  # windows in a row outside of the limits

    def __post_init__(self):
        _positive(self, "window", "failures", "min_std")
        _require(self.min_std < self.max_std, "max_std must be above min_std")


@dataclass(frozen=True)
class Policy:
    """Rules for choosing the beam."""

    name: Literal["P0", "P0-SSB", "P1", "P2", "P3"]
    setting: Literal["main", "extended"]
    ai_enabled: bool  # false: a person has switched the AI off
    ciphering: bool  # PDCP ciphering of the user data
    switching_margin_db: float
    wide_beam_margin_db: float  # for following the wide beams between two measurements
    top1_limit: float  # probability for using the best beam directly
    top4_limit: float  # probability for measuring only four beams
    probability_samples: int  # for the two probabilities
    decision_margin_ms: float  # a decision must be made this long before use
    secrecy: Secrecy
    model_check: ModelCheck

    def __post_init__(self):
        _not_negative(self, "switching_margin_db", "wide_beam_margin_db", "decision_margin_ms")
        _share(self, "top1_limit", "top4_limit")
        _positive(self, "probability_samples")


# Free weights --------------------------------------------------------------------------

@dataclass(frozen=True)
class Weights:
    """Optimization of free antenna weights for secrecy and sensing."""

    min_rate: float  # lowest worst-case secrecy rate, bit/s/Hz
    penalty: float  # factor of the squared shortfall below min_rate
    sharpness: float  # of the smooth minimum. Its error is ln(number of links) / sharpness
    max_steps: int
    memory: int  # a step may not be worse than the worst of this many before it
    tolerance: float  # stop if 50 steps gain less than this

    def __post_init__(self):
        _not_negative(self, "min_rate", "penalty", "tolerance")
        _positive(self, "sharpness", "max_steps", "memory")


# Data sets -----------------------------------------------------------------------------

@dataclass(frozen=True)
class DataSet:
    """Trajectories of one set. Each one has its own seed."""

    conditions: Literal["all", "primary", "blockage"]
    per_condition: int  # trajectories
    first_seed: int

    def __post_init__(self):
        _positive(self, "per_condition")
        _not_negative(self, "first_seed")


@dataclass(frozen=True)
class DataSets:
    """Conditions and sets of docs/specs/scenario.md. No two sets share a seed."""

    distances_m: tuple[float, ...]
    speeds_kmh: tuple[float, ...]
    training: DataSet
    validation: DataSet
    validation_primary: DataSet
    validation_blockage: DataSet
    test: DataSet
    test_primary: DataSet
    test_blockage: DataSet

    def __post_init__(self):
        for name in ("distances_m", "speeds_kmh"):
            values = getattr(self, name)
            _require(values and len(set(values)) == len(values) and min(values) > 0,
                     f"{name} must be different values above 0")
        sets = sorted((s.first_seed, s.first_seed + self.size(n), n) for n, s in self.sets.items())
        for (_, end, a), (begin, _, b) in zip(sets, sets[1:], strict=False):
            _require(end <= begin, f"{a} and {b} share seeds")

    @property
    def sets(self):
        """All sets by name."""
        return {f.name: getattr(self, f.name) for f in fields(self) if f.type is DataSet}

    def combinations(self):
        """Distance, speed, propagation, and blockage of all conditions."""
        return [(d, v, p, b) for d in self.distances_m for v in self.speeds_kmh
                for p in ("LOS", "NLOS") for b in (False, True) if _is_tested(d, v, b)]

    def size(self, name):
        """Number of trajectories in a set."""
        s = getattr(self, name)
        return s.per_condition * (len(self.combinations()) if s.conditions == "all" else 1)


# Experiment ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Statistics:
    """How results are summarized."""

    confidence: float  # of the intervals
    resamples: int  # of the trajectories, for the bootstrap
    block_error_target: float  # for the choice of the MCS
    probability_bins: int  # for the check of a stated probability
    min_rsrp_dbm: float  # weaker beams are left out of the check of the deviation

    def __post_init__(self):
        _positive(self, "resamples", "probability_bins")
        for name in ("confidence", "block_error_target"):
            _require(0 < getattr(self, name) < 1, f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class Experiment:
    """All settings of one experiment, ready for the runner."""

    radio: Radio
    scenario: Scenario
    sensing: Sensing
    predictor: Predictor
    policies: tuple[Policy, ...]
    measurement_periods_ms: tuple[int, ...]
    first_seed: int  # trajectories use this seed and the following ones
    trajectories: int
    statistics: Statistics

    def __post_init__(self):
        _check_cell(self.radio, self.scenario)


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
    statistics: Statistics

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
    """Create the class from a group of values. Unknown and missing names are errors."""
    _require(isinstance(data, dict), f"{name} must be a group of values")
    types = get_type_hints(cls)
    prefix = f"{name}." if name else ""
    unknown = [f"{prefix}{k}" for k in data if k not in types]
    missing = [f"{prefix}{k}" for k in types if k not in data]
    _require(not unknown, f"unknown values: {', '.join(unknown)}")
    _require(not missing, f"missing values: {', '.join(missing)}")
    return cls(**{k: _convert(t, data[k], f"{prefix}{k}") for k, t in types.items()})


def _load(cls, path, check=None):
    """Read one YAML file. Every error message starts with the name of the file."""
    try:
        data = yaml.load(Path(path).read_text("utf-8"), Loader=_Loader)
        result = _build(cls, data, "")
        if check is not None:
            check(result)
        return result
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ConfigError) as error:
        raise ConfigError(f"{path}: {error}") from error


def load_radio(path):
    """Load a file of configs/radio."""
    return _load(Radio, path, _check_ssb)


def load_device_options(path):
    """Load a file of configs/device."""
    return _load(DeviceOptions, path)


def load_signalling(path):
    """Load a file of configs/signalling."""
    return _load(Signalling, path)


def load_scenario(path):
    """Load a file of configs/scenario."""
    return _load(Scenario, path)


def load_sensing(path):
    """Load a file of configs/sensing."""
    return _load(Sensing, path)


def load_predictor(path):
    """Load a file of configs/predictor."""
    return _load(Predictor, path)


def load_policy(path):
    """Load a file of configs/policy."""
    return _load(Policy, path)


def load_weights(path):
    """Load a file of configs/weights."""
    return _load(Weights, path)


def load_datasets(path):
    """Load a file of configs/dataset."""
    return _load(DataSets, path)


def load_experiment(path):
    """Load an experiment and the files it names, from the folders next to its own."""
    file = _load(_ExperimentFile, path)
    folder = Path(path).parent.parent
    try:
        return Experiment(
            radio=load_radio(folder / "radio" / f"{file.radio}.yaml"),
            scenario=load_scenario(folder / "scenario" / f"{file.scenario}.yaml"),
            sensing=load_sensing(folder / "sensing" / f"{file.sensing}.yaml"),
            predictor=load_predictor(folder / "predictor" / f"{file.predictor}.yaml"),
            policies=tuple(load_policy(folder / "policy" / f"{p}.yaml") for p in file.policies),
            measurement_periods_ms=file.measurement_periods_ms,
            first_seed=file.first_seed, trajectories=file.trajectories, statistics=file.statistics)
    except ConfigError as error:
        if str(error).startswith(str(folder)):
            raise  # it names one of the other files
        raise ConfigError(f"{path}: {error}") from error

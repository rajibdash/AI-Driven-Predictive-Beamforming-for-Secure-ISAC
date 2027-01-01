#!/usr/bin/env python3
# Author: Rajib Dash
"""Metrics over many decisions (docs/evaluation.md, docs/kpis.md, docs/cross-layer-model.md)."""
import math
from collections import Counter
from statistics import NormalDist

import numpy as np

from .. import config
from ..radio import energy, link


def _ratio(part, whole):
    """Share, or NaN if there is nothing to divide by."""
    return part / whole if whole else math.nan


def per_trajectory(trajectory_ids, values, weights=None):
    """Mean value of each trajectory, as a dictionary sorted by its ID.

    Decisions of one trajectory are not independent, so intervals need these means. For the
    regret during blockage, the weights are the blocked shares. Trajectories without any
    weight are left out.
    """
    ids, values = np.asarray(trajectory_ids), np.asarray(values, dtype=float)
    weights = np.ones(len(ids)) if weights is None else np.asarray(weights, dtype=float)
    result = {}
    for i in np.unique(ids):
        own = ids == i
        if weights[own].sum() > 0:
            result[int(i)] = float(np.average(values[own], weights=weights[own]))
    return result


def net_rate(regret, measurement_share, sensing_share=0.0, switch_share=0.0):
    """Net rate relative to an ideal beam without any overhead.

    The reference values in docs/specs/measurement.md do not include the pause at a switch.
    """
    return (1 - measurement_share - sensing_share - switch_share) * (1 - regret)


def net_gain(new, reference):
    """K10: net rate gained against a reference, as a share of the rate of an ideal beam.

    Both inputs are (regret, measurement share, sensing share, switch share). Unlike the net
    rate that decides H1b, this gain also contains the pause at each switch.
    """
    return net_rate(*new) - net_rate(*reference)


def switch_share(radio: config.Radio, switches, time_ms):
    """Share of the slots with downlink symbols that is lost by the pause at each switch."""
    pattern = radio.carrier.tdd_pattern
    usable = 1 - pattern.count("U") / len(pattern)
    return switches * radio.switching.lost_downlink_slots / (
        time_ms / radio.carrier.slot_ms * usable)


def mcs_sinr_db(mean_db, std_db, block_error_target):
    """SINR for which the MCS is chosen, so that only the target share of blocks fails."""
    return mean_db - NormalDist().inv_cdf(1 - block_error_target) * std_db


def delivered_rate(true_sinr_db, mcs_db, carrier: config.Carrier):
    """Rate that arrives in bit/s/Hz, and if the block was lost.

    A block is lost if the true SINR is below that of its MCS. Each rate of the Shannon
    formula is treated as an MCS, as v1.0 has no table with steps.
    """
    lost = np.asarray(true_sinr_db) < mcs_db
    return np.where(lost, 0, link.spectral_efficiency(mcs_db, carrier)), lost


def switch_kpis(switch_classes, interval_ms):
    """K1 precision, K2 recall, and K3 false switches per minute."""
    count = Counter(switch_classes)
    true, wrong = count["TRUE_SWITCH"], count["WRONG_BEAM"]
    minutes = len(switch_classes) * interval_ms / 60_000
    return {"precision": _ratio(true, true + wrong + count["FALSE_SWITCH"]),
            "recall": _ratio(true, true + wrong + count["MISSED_SWITCH"]),
            "false_per_minute": _ratio(count["FALSE_SWITCH"], minutes)}


def loss_by_cause(evaluations):
    """K4: mean share of the rate lost by secrecy, and by the decision in each switch class.

    Without an allowed beam, the whole loss belongs to the class NO_ALLOWED.
    """
    loss: Counter[str] = Counter()
    for e in evaluations:
        allowed = e.rate_best if e.switch_class == "NO_ALLOWED" else e.rate_best_allowed
        loss["secrecy"] += (e.rate_best - allowed) / e.rate_best
        loss[e.switch_class] += (allowed - e.rate) / e.rate_best
    return {cause: value / len(evaluations) for cause, value in loss.items()}


def secrecy_summary(evaluations):
    """The three values of docs/specs/policy.md. Every fallback counts as an outage."""
    claimed = [e.secrecy_outage_true for e in evaluations if e.secure_claimed]
    number = len(evaluations)
    return {"policy_outage": _ratio(sum(claimed), len(claimed)),
            "infeasible_share": sum(e.best_allowed_beam == -1 for e in evaluations) / number,
            "total_outage": (sum(claimed) + number - len(claimed)) / number}


def false_secure_share(evaluations, limits: config.Secrecy):
    """K8: share of the beams claimed as secure whose true outage is above the limit."""
    claimed = [e.secrecy_outage_true > limits.max_outage for e in evaluations if e.secure_claimed]
    return _ratio(sum(claimed), len(claimed))


def unusable_share(evaluations):
    """K9: share of the chosen beams that the device could not use at once."""
    return sum(not e.beam_usable for e in evaluations) / len(evaluations)


def sinr_loss_db(evaluations):
    """SINR of the best beam minus that of the chosen beam, for each decision."""
    return np.array([e.sinr_db[2] - e.sinr_db[1] for e in evaluations])


def summary(values):
    """Mean, and the 5th and 95th percentile."""
    p5, p95 = np.percentile(values, [5, 95])
    return {"mean": float(np.mean(values)), "p5": float(p5), "p95": float(p95)}


def beam_in_use(slot, decisions, first_beam):
    """Beam at each time over a whole trajectory. first_beam is used before all decisions."""
    beams = np.full(len(slot), first_beam)
    for d in sorted(decisions, key=lambda d: d.apply_slot):
        beams[np.asarray(slot) >= d.apply_slot] = d.beam_id
    return beams


def beam_failure(sinr_db, carrier: config.Carrier, step_ms):
    """Share of time below the lowest MCS, and mean length of these periods.

    sinr_db holds the SINR of the beam in use at each step of one trajectory.
    """
    failed = np.asarray(sinr_db) < carrier.min_sinr_db
    periods = np.count_nonzero(np.diff(failed.astype(int), prepend=0) == 1)
    return {"share": float(failed.mean()),
            "mean_ms": float(failed.sum() * step_ms / periods) if periods else 0.0}


def throughput_mbps(rate, carrier: config.Carrier, overhead=0.0, block_errors=0.0):
    """Net throughput in Mbit/s, for a rate in bit/s/Hz over the whole bandwidth.

    Only downlink symbols carry data. overhead is the share of them that is used for
    measurement, sensing, and the pause at a switch.
    """
    downlink = carrier.downlink_symbols_per_ms * carrier.symbol_ms
    return carrier.bandwidth_mhz * rate * downlink * (1 - overhead) * (1 - block_errors)


def control_energy_mj(radio: config.Radio, symbols, inference_us, users=1):
    """Energy for measurement and sensing symbols, and for inference, in millijoules.

    The energy of the device and of the sensing processing is not known, and not included.
    """
    return (energy.transmission_mj(radio, symbols)
            + energy.inference_mj(radio, inference_us, users))


def efficiency_mbit_per_joule(throughput, time_ms, energy_mj):
    """Delivered bits per energy, for a throughput in Mbit/s."""
    return throughput * time_ms / energy_mj

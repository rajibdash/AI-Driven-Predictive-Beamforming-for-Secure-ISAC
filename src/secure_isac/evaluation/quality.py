#!/usr/bin/env python3
# Author: Rajib Dash
"""Quality of a forecast, without any policy (docs/evaluation.md, docs/ml-requirements.md).

mean_dbm, std_db, and true_dbm have one row per forecast and one column per beam.
"""
import numpy as np

from .. import config


def top_k_accuracy(mean_dbm, true_dbm, k):
    """Share of forecasts whose k strongest beams contain the true best beam."""
    strongest = np.argsort(-np.asarray(mean_dbm), axis=1, kind="stable")[:, :k]
    best = np.argmax(true_dbm, axis=1)
    return float((strongest == best[:, None]).any(axis=1).mean())


def margin_accuracy(mean_dbm, true_dbm, margin_db):
    """Share of forecasts whose strongest beam is within a margin of the best (TR 38.843)."""
    true = np.asarray(true_dbm)
    chosen = true[np.arange(len(true)), np.argmax(mean_dbm, axis=1)]
    return float((true.max(axis=1) - chosen <= margin_db).mean())


def error_by_horizon(mean_dbm, true_dbm, horizon_ms):
    """Root mean square error in dB over all beams, for each horizon."""
    squared = ((np.asarray(mean_dbm) - true_dbm) ** 2).mean(axis=1)
    horizon = np.asarray(horizon_ms)
    return {int(h): float(np.sqrt(squared[horizon == h].mean())) for h in np.unique(horizon)}


def normalized_error_std(mean_dbm, std_db, true_dbm, settings: config.Statistics):
    """ML12: deviation of the error divided by the stated deviation. A good model gives 1."""
    true = np.asarray(true_dbm)
    counted = true > settings.min_rsrp_dbm
    return float(((np.asarray(mean_dbm) - true) / std_db)[counted].std())


def probability_error(stated, correct, settings: config.Statistics):
    """ML13: mean difference between stated probability and observed share over all bins.

    Each bin counts with its number of decisions (decision D46).
    """
    stated, correct = np.asarray(stated, dtype=float), np.asarray(correct, dtype=float)
    bins = np.minimum((stated * settings.probability_bins).astype(int),
                      settings.probability_bins - 1)
    return float(sum(abs(stated[bins == b].mean() - correct[bins == b].mean())
                     * np.mean(bins == b) for b in np.unique(bins)))

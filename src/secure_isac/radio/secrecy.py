#!/usr/bin/env python3
# Author: Rajib Dash
"""Probability that an eavesdropper leaves too little secrecy (docs/specs/policy.md).

The eavesdropper has Rayleigh fading, so only its mean SINR on a beam is known. The
forecast of the user SINR has a normal error in dB. Samples of this error are an input.
"""
import numpy as np

from .. import config


def outage(user_sinr_db, eavesdropper_sinr_db, limits: config.Secrecy, carrier: config.Carrier):
    """Probability that the secrecy rate is below its minimum, for a known user SINR."""
    user = np.minimum(np.log2(1 + 10 ** (np.asarray(user_sinr_db) / 10)),
                      carrier.max_spectral_efficiency)
    # Above this SINR, the eavesdropper leaves less than the minimum rate.
    critical = np.maximum(2 ** (user - limits.min_rate) - 1, 0)
    return np.exp(-critical / 10 ** (np.asarray(eavesdropper_sinr_db) / 10))


def mean_outage(mean_db, std_db, normals, eavesdropper_sinr_db, limits: config.Secrecy,
                carrier: config.Carrier):
    """Mean outage over the forecast error, with one sample for each of the normal values.

    eavesdropper_sinr_db is one value, or one for each sample if its position is uncertain.
    """
    user = np.asarray(mean_db)[..., None] + np.asarray(std_db)[..., None] * normals
    return outage(user, eavesdropper_sinr_db, limits, carrier).mean(axis=-1)


def highest_eavesdropper_sinr_db(mean_db, std_db, normals, limits: config.Secrecy,
                                 carrier: config.Carrier):
    """Highest mean SINR of the eavesdropper that meets the outage limit.

    The result is minus infinity if no value meets it. This happens if the user rate itself
    is below the minimum secrecy rate too often.
    """
    def passes(sinr_db):
        return mean_outage(mean_db, std_db, normals, sinr_db, limits, carrier) <= limits.max_outage

    low, high = -100.0, 100.0  # far outside of every real link
    if not passes(low):
        return -np.inf
    while high - low > 1e-6:  # the outage rises with the SINR of the eavesdropper
        middle = (low + high) / 2
        low, high = (middle, high) if passes(middle) else (low, middle)
    return low

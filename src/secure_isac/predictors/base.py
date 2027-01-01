#!/usr/bin/env python3
# Author: Rajib Dash
"""Interface of all predictors (docs/software-architecture.md, Python interfaces)."""
import numpy as np

from .. import config
from ..records import BeamForecast, Observation


class Predictor:
    """Forecast for many samples at once, or for one observation."""

    def __init__(self, settings: config.Predictor, radio: config.Radio):
        self.settings, self.radio = settings, radio
        self.model_id: str = settings.method  # a trained model adds its version and seed
        self.step_s = radio.measurement.period_ms / 1000  # between two measurements

    def predict(self, rsrp_dbm, mask, horizon_s):
        """Mean in dBm and deviation in dB, both samples x 64.

        rsrp_dbm and mask have the shape samples x steps x 64, oldest measurement first.
        horizon_s is the time from the last measurement to the target, for each sample.
        """
        raise NotImplementedError

    def forecast(self, observation: Observation):
        """Forecasts for the next interval, and for the one after it as a reserve."""
        ms = self.radio.carrier.slot_ms
        targets = [observation.t_slot + round(t / ms)
                   for t in (self.settings.next_ms, self.settings.reserve_ms)]
        horizon = (np.array(targets) - observation.rsrp_slot[-1]) * ms / 1000
        rsrp = np.repeat(observation.rsrp_dbm.astype(float)[None], 2, axis=0)
        mask = np.repeat(observation.rsrp_mask[None], 2, axis=0)
        mean, std = self.predict(rsrp, mask, horizon)
        return tuple(BeamForecast(
            trajectory_id=observation.trajectory_id, created_slot=observation.t_slot,
            target_slot=target, mean_dbm=mean[i].astype(np.float32),
            std_db=std[i].astype(np.float32), model_id=self.model_id,
            inference_us=self.settings.inference_us) for i, target in enumerate(targets))

    def from_newest_report(self, rsrp_dbm, mask, horizon_s):
        """The same samples, moved so that the last step holds a report (CC11).

        If the newest reports were lost, the last one that arrived becomes the newest, and the
        horizon grows by its age. A history without any report is not changed.
        """
        steps = mask.shape[1]
        arrived = mask.any(axis=2)
        lost = np.where(arrived.any(axis=1), np.argmax(arrived[:, ::-1], axis=1), 0)
        if not lost.any():
            return rsrp_dbm, mask, horizon_s
        source = np.arange(steps) - lost[:, None]
        before = (source < 0)[..., None]  # steps before the start of the history
        index = np.maximum(source, 0)[..., None]
        mask = np.where(before, False, np.take_along_axis(mask, index, axis=1))
        rsrp = np.where(before, 0, np.take_along_axis(rsrp_dbm, index, axis=1))
        return rsrp, mask, horizon_s + lost * self.step_s

    def limited(self, variance):
        """Deviation within the limits of the specification."""
        return np.clip(np.sqrt(variance), self.settings.min_std_db, self.settings.max_std_db)

    def drift_variance(self, age_s):
        """Variance of a value that was measured some time ago."""
        s = self.settings.simple
        return s.value_std_db**2 + (s.value_drift_db * np.asarray(age_s)) ** 2

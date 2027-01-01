#!/usr/bin/env python3
# Author: Rajib Dash
"""Beam measurement and report of the device (docs/specs/measurement.md).

This part turns the true channel into reports. Everything behind it sees only the reports.
"""
from dataclasses import dataclass

import numpy as np

from .. import config
from ..radio import codebook
from ..scenarios import Trajectory

WIDE, NARROW = "wide report", "narrow report"  # kinds of a report


@dataclass(frozen=True, eq=False)
class BeamReport:
    """Reported beams of one round, strongest first."""

    slot: int              # time of the measurement
    beams: np.ndarray      # narrow beam IDs, or numbers of wide beams
    rsrp_dbm: np.ndarray   # quantized. Equal values keep the order of the measurement

    @classmethod
    def lost(cls, slot: int):
        """A report that did not arrive (CC11)."""
        return cls(slot, np.array([], int), np.array([]))

    def __post_init__(self):
        self.beams.setflags(write=False)
        self.rsrp_dbm.setflags(write=False)


@dataclass(frozen=True, eq=False)
class Search:
    """Result of one beam measurement at a multiple of T_m."""

    slot: int
    symbols: int              # downlink symbols it takes
    wide: BeamReport | None   # first round. None for an exhaustive search
    narrow: BeamReport        # the only round of an exhaustive search, or the second one


def quantize(settings: config.Measurement, rsrp_dbm):
    """Values that the base station reads from a report, for measured values in falling order.

    The device sends the interval of the strongest value, and the interval of the distance to it
    for the others (TS 38.133, 10.1.6). The base station uses the middle of each interval, and
    the known edge of an interval without an end.
    """
    strongest, step, other = rsrp_dbm[0], settings.strongest_step_db, settings.other_step_db
    top = (np.floor(strongest / step) + 0.5) * step
    if strongest < settings.min_dbm or strongest >= settings.max_dbm:
        top = np.clip(strongest, settings.min_dbm, settings.max_dbm)
    distance = (np.floor((strongest - np.asarray(rsrp_dbm)) / other) + 0.5) * other
    values = top - np.minimum(distance, settings.other_range_db)
    values[0] = top
    return np.maximum(values, settings.min_dbm)


class BeamMeasurement:
    """Measures the beams of one trajectory.

    The errors of all beams are drawn at the start, for each time at which an SSB is sent.
    Every policy, period, and search method therefore meets the same errors, and two results
    differ only because of the method.
    """

    def __init__(self, radio: config.Radio, trajectory: Trajectory, rng, transfer=None):
        """transfer carries a report as a message: f(slot, kind, beams, values, on_request).

        It gets the measured values, strongest first, and returns what the base station reads.
        """
        settings = radio.measurement
        self._transfer = transfer
        self._radio = radio
        self._spacing = round(settings.ssb_period_ms / radio.carrier.slot_ms)
        # Steps of the trajectory at which beams can be measured
        steps = np.flatnonzero(trajectory.slot % self._spacing == 0)
        self._index = {int(trajectory.slot[s]): i for i, s in enumerate(steps)}
        noise = settings.noise_dbm_per_re
        wide, narrow = trajectory.wide_sinr_db[steps], trajectory.sinr_db[steps]
        # Two draws, so that the errors of the wide beams do not depend on the codebook size
        self._wide = wide + noise + settings.error_db * rng.normal(size=wide.shape)
        self._narrow = narrow + noise + settings.error_db * rng.normal(size=narrow.shape)
        # Measurements between two searches have errors of their own, one set for each decision
        self._trajectory, self._noise = trajectory, noise
        self._extra_error = settings.error_db * rng.normal(
            size=(len(steps), wide.shape[1] + narrow.shape[1]))

    def search(self, slot: int):
        """Exhaustive or hierarchical search, as set in the configuration.

        Both rounds of a hierarchical search see the channel at the same time. In a real
        system the first one is about 2 ms earlier (decision D38).
        """
        return self._search(slot, *self._values(slot))

    def _search(self, slot, wide_values, narrow_values):
        settings, array = self._radio.measurement, self._radio.array
        if settings.search == "exhaustive":
            beams, wide, symbols = np.arange(array.columns * array.rows), None, 0
        else:
            wide = self._report(slot, wide_values, np.arange(array.wide_beams), kind=WIDE)
            if len(wide.beams) == 0:  # without this report, the second round has no beams
                return Search(slot=slot, symbols=0, wide=wide, narrow=BeamReport.lost(slot))
            beams = codebook.narrow_beams(array, wide.beams[0])
            # An SSB is sent in any case. Between two of them, the wide beams cost symbols
            symbols = 0 if slot % self._spacing == 0 else array.wide_beams
        return Search(slot=slot, symbols=symbols + len(beams), wide=wide,
                      narrow=self._report(slot, narrow_values, beams))

    def probe(self, decided_slot: int, slot: int, beams):
        """Extra measurement of a few narrow beams, ordered by the decision in decided_slot."""
        return self._report(slot, self._extra_values(decided_slot, slot)[1], np.asarray(beams))

    def extra_search(self, decided_slot: int, slot: int):
        """Extra search, ordered by the decision in decided_slot."""
        return self._search(slot, *self._extra_values(decided_slot, slot))

    def ssb(self, slot: int):
        """All wide beams, from the SSB that is sent in any case. Used by P0-SSB only."""
        beams = np.arange(self._radio.array.wide_beams)
        return self._report(slot, self._values(slot)[0], beams, all_beams=True, kind=WIDE)

    def _values(self, slot):
        """Measured values of all wide and of all narrow beams."""
        if slot not in self._index:
            raise ValueError(f"no beam is measured in slot {slot}")
        return self._wide[self._index[slot]], self._narrow[self._index[slot]]

    def _extra_values(self, decided_slot, slot):
        """The same between two searches. The channel is that of the last step before slot."""
        if decided_slot not in self._index or not 0 <= slot - decided_slot < self._spacing:
            raise ValueError(f"no extra beam is measured in slot {slot}")
        t, number = self._trajectory, self._radio.array.wide_beams
        step = np.searchsorted(t.slot, slot, side="right") - 1
        error = self._extra_error[self._index[decided_slot]] + self._noise
        return t.wide_sinr_db[step] + error[:number], t.sinr_db[step] + error[number:]

    def _report(self, slot, measured, beams, all_beams=False, kind=NARROW):
        """Sort the measured beams, keep the strongest ones, and quantize them."""
        settings = self._radio.measurement
        values = measured[beams]
        number = len(beams) if all_beams or settings.report_all else settings.reported_beams
        order = np.argsort(-values, kind="stable")[:number]
        if self._transfer is not None:
            return self._transfer(slot, kind, beams[order], values[order], not all_beams)
        return BeamReport(slot, beams[order], quantize(settings, values[order]))

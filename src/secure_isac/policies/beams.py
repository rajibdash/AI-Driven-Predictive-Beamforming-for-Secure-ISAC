#!/usr/bin/env python3
# Author: Rajib Dash
"""Beams that the device can use (docs/specs/measurement.md, Beams that can be used)."""
from dataclasses import dataclass, field, replace

import numpy as np

from .. import config
from ..observations import Search
from ..radio import codebook
from ..records.base import BEAMS

NEVER = -2**62  # slot of a report that does not exist


def _never(number):
    """Read-only times of reports, before the first one."""
    slots = np.full(number, NEVER)
    slots.setflags(write=False)
    return slots


@dataclass(frozen=True, eq=False)
class BeamState:
    """What lasts from one decision to the next. The runner owns it, and it is never changed.

    A new beam is pending from the decision until the slot in which the device uses it.
    """

    beam: int                # in use
    pending: int = -1        # ordered, and not yet in use. -1 if there is none
    pending_slot: int = -1   # first slot with this beam
    reported_slot: np.ndarray = field(default_factory=lambda: _never(BEAMS))  # of narrow beams
    wide_reported_slot: np.ndarray = field(default_factory=lambda: _never(BEAMS))
    last_report: tuple[int, ...] = ()  # narrow beams of the last report, strongest first

    def at(self, slot: int):
        """State at a later time. A pending beam comes into use in its slot."""
        if self.pending == -1 or slot < self.pending_slot:
            return self
        return replace(self, beam=self.pending, pending=-1, pending_slot=-1)

    def order(self, beam: int, slot: int):
        """State after the decision to use a beam from this slot on."""
        return replace(self, pending=beam, pending_slot=slot)

    def with_search(self, result: Search):
        """Remember when each beam was reported."""
        narrow, wide = self.reported_slot.copy(), self.wide_reported_slot.copy()
        narrow[result.narrow.beams] = result.narrow.slot
        if result.wide is not None:
            wide[result.wide.beams] = result.wide.slot
        for slots in (narrow, wide):
            slots.setflags(write=False)
        return replace(self, reported_slot=narrow, wide_reported_slot=wide,
                       last_report=tuple(int(b) for b in result.narrow.beams))


def known_beams(radio: config.Radio, state: BeamState, slot: int):
    """Beams that the device can switch to: 64 values, true if known.

    A beam is known for some time after a report of itself, or of the wide beam it is linked to.
    """
    oldest = slot - radio.measurement.known_beam_ms / radio.carrier.slot_ms
    linked = codebook.wide_beam_of(radio.array, np.arange(BEAMS))
    return (state.reported_slot >= oldest) | (state.wide_reported_slot[linked] >= oldest)


def neighbour_beams(radio: config.Radio, beam: int):
    """Active beams of P0: the current one and the nearest in its row, nearest first.

    Of two beams at the same distance, the one with the higher ID comes first.
    """
    row = beam - beam % radio.array.columns
    others = np.arange(row, row + radio.array.columns)
    order = np.lexsort((-others, np.abs(others - beam)))
    return others[order][:radio.measurement.active_beams]

"""What an analysis gives, per node and member of the project: the results of a static, a modal
and a buckling analysis, and of an envelope of load combinations. flexus.app.reports solves a
project for them, and flexus.app.envelopes works out the envelopes."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..fea.analyses.cases import CaseResults
from ..fea.mesh import Mesh

STATIONS = 5  # result points per element, both ends included
DIAGRAM_KEYS = ("x", "N", "Vy", "Vz", "T", "My", "Mz")


@dataclass
class StaticResults:
    displacements: dict   # analysis node id -> (ux, uy, uz, rx, ry, rz)
    reactions: dict       # supported project node -> (Fx, Fy, Fz, Mx, My, Mz)
    diagrams: dict        # member id -> arrays along the member, keyed like DIAGRAM_KEYS
    peak_stress: dict     # member id -> peak |stress| in each element, or None
    applied: np.ndarray   # total applied force (Fx, Fy, Fz)
    reaction_total: np.ndarray

    def peak_movement(self):
        nid = max(self.displacements, key=lambda n: np.linalg.norm(self.displacements[n][:3]))
        return nid, float(np.linalg.norm(self.displacements[nid][:3]))

    def peak_stress_member(self):
        """(member id, stress) for the highest extreme-fiber stress, or None."""
        best = None
        for mid, d in self.diagrams.items():
            if "sigma_max" in d:
                value = float(max(np.abs(d["sigma_max"]).max(), np.abs(d["sigma_min"]).max()))
                if best is None or value > best[1]:
                    best = (mid, value)
        return best


def shapes_of(result):
    """The mode shapes of a flexus.fea ModalResult or BucklingResult: for each mode, analysis node
    id -> its 6 values."""
    ids = result.node_ids
    return [{n: result.shapes[6 * i:6 * i + 6, k].copy() for i, n in enumerate(ids)}
            for k in range(result.shapes.shape[1])]


def buckling_of(result):
    """The BucklingResults of a flexus.fea BucklingResult."""
    shapes = shapes_of(result)
    ends = [{bid: result.end_moves[i, :, k].copy() for i, bid in enumerate(result.end_beams)}
            for k in range(len(shapes))]
    return BucklingResults(np.array(result.load_factors), shapes, ends,
                           dict(zip(result.beam_ids, result.axial.tolist(), strict=True)))


@dataclass
class ModalResults:
    frequencies: np.ndarray
    shapes: list          # one dict per mode: analysis node id -> 6 values

    def ends_in(self, k):
        """Nothing: a mode of vibration has its released ends where equilibrium puts them."""
        return {}


@dataclass
class BucklingResults:
    factors: np.ndarray
    shapes: list          # one dict per mode: analysis node id -> 6 values
    #: One dict per mode: the id of each analysis element with a released end -> how far its
    #: ends move beyond where equilibrium puts them, as fea.results.BucklingResult.end_moves
    #: has it. Empty where no member has end releases.
    ends: list = field(default_factory=list)
    #: The axial force (N) in each analysis element under the loads that the factors multiply,
    #: by its id: positive in tension.
    axial: dict = field(default_factory=dict)

    def ends_in(self, k):
        """The released ends' own movements in mode ``k``."""
        return self.ends[k] if k < len(self.ends) else {}


@dataclass
class Extremes:
    """The largest and the smallest of some values over the combinations of an envelope, and the
    combination that each comes from, by its place in the envelope. Values that differ by no
    more than ``slack``, which is rounding, count as equal: then it is the first that gives
    them, on any computer."""

    high: np.ndarray
    low: np.ndarray
    high_by: np.ndarray
    low_by: np.ndarray
    slack: float = 0.0

    @classmethod
    def over(cls, values, slack, lows=None):
        """The extremes of ``values`` over their last axis, the combinations; the smallest are of
        ``lows``, if it is given."""
        lows = values if lows is None else lows
        high, low = values.max(axis=-1), lows.min(axis=-1)
        rounding = np.asarray(slack)[..., None]
        return cls(high, low, _first(values >= high[..., None] - rounding),
                   _first(lows <= low[..., None] + rounding), slack)

    @classmethod
    def joined(cls, parts):
        """Those of all the rows in ``parts``, Extremes of some rows each, in order."""
        return cls(*(np.concatenate([getattr(part, name) for part in parts])
                     for name in ("high", "low", "high_by", "low_by")), parts[0].slack)

    def at(self, index):
        """Those at ``index`` of the arrays: a member's row, say."""
        return Extremes(self.high[index], self.low[index], self.high_by[index],
                        self.low_by[index], self.slack)

    def overall(self):
        """The largest and the smallest over the last axis of the arrays too: along each member,
        for the forces."""
        high, low = self.high.max(axis=-1), self.low.min(axis=-1)
        top = _first(self.high >= high[..., None] - self.slack)[..., None]
        bottom = _first(self.low <= low[..., None] + self.slack)[..., None]
        return Extremes(high, low, np.take_along_axis(self.high_by, top, -1)[..., 0],
                        np.take_along_axis(self.low_by, bottom, -1)[..., 0], self.slack)

    @property
    def idle(self):
        """Where every combination gives 0, but for rounding."""
        return np.maximum(self.high, -self.low) <= self.slack

    def furthest(self):
        """The largest size, whichever way, and the combination it comes from: two arrays."""
        up = self.high >= -self.low - self.slack
        return (np.maximum(self.high, -self.low), np.where(up, self.high_by, self.low_by))


def _first(found):
    """Where along the last axis ``found`` is first true."""
    return found.argmax(axis=-1).astype(np.int32)


@dataclass
class StaticEnvelope:
    """The static results of several load combinations: the extremes of each result over them.
    flexus.app.envelopes.results_of gives those of one of them by itself. The ``factors``
    have a row to each load case in ``cases``, and a column to each combination, as
    ``applied``, ``reaction_total`` and the arrays of ``movements`` do."""

    cases: CaseResults
    node_loads: list      # for each load case, analysis node id -> its load there (6 values)
    factors: np.ndarray
    members: dict         # member id -> its row in the arrays below
    x: np.ndarray         # (members, points): the distance along each member
    forces: dict          # "N", "Vy", ... "Mz" -> Extremes of (members, points)
    stress: Extremes      # (members, points): the high of the largest stress over the section and
                          # the low of the smallest, NaN where a section has no extreme fibres
    peak_stress: np.ndarray     # (members, elements): the largest |stress| in each element, and
    peak_stress_by: np.ndarray  # the combination that gives it
    displacements: Extremes     # (project nodes, 6)
    reactions: Extremes         # (supports, 6)
    applied: np.ndarray         # (3, combinations): the total applied force
    reaction_total: np.ndarray  # (3, combinations)
    movements: list       # for each combination, (analysis node id, how far it moves), the
                          # furthest that a node moves in it

    def peak_movement(self):
        """(analysis node id, its movement, the combination) for the furthest movement."""
        sizes = np.array([size for _, size in self.movements])
        k = int(_first(sizes >= sizes.max() * (1 - 1e-9)))
        return *self.movements[k], k

    def peak_stress_member(self):
        """(member id, stress, the combination) for the highest stress, or None."""
        if np.isnan(self.peak_stress).all():
            return None
        highest = np.nanmax(self.peak_stress)
        row, element = np.argwhere(self.peak_stress >= highest * (1 - 1e-9))[0]
        return (list(self.members)[row], float(highest),
                int(self.peak_stress_by[row, element]))


@dataclass
class BucklingEnvelope:
    """The buckling of several load combinations: for each the flexus.fea BucklingResult of its
    lowest modes, or None where nothing is in compression or it couldn't be worked out."""

    found: list
    #: Why, by its place in the envelope, for each that couldn't be worked out.
    failed: dict = field(default_factory=dict)

    @property
    def governing(self):
        """The combination with the lowest load factor, by its place in the envelope."""
        lowest = np.array([np.inf if r is None else r.load_factors[0] for r in self.found])
        return int(_first(lowest <= lowest.min() * (1 + 1e-9)))


@dataclass
class Results:
    mesh: Mesh
    static: StaticResults | None = None
    modal: ModalResults | None = None
    buckling: BucklingResults | None = None
    notes: list = field(default_factory=list)
    #: The loads that were applied, a flexus.core.model.loads.LoadSet each: one, or those of the
    #: combinations of an envelope.
    loads: list = field(default_factory=list)
    #: In place of ``static`` and ``buckling``, the results of an envelope.
    envelope: StaticEnvelope | None = None
    buckling_envelope: BucklingEnvelope | None = None
    #: The Results of single combinations of the envelope that envelopes.results_of has given.
    each: dict = field(default_factory=dict, repr=False)

    def has(self, kind):
        """Whether they include those of a ``kind`` of study: "static", "modal" or
        "buckling"."""
        envelope = {"static": self.envelope, "buckling": self.buckling_envelope}.get(kind)
        return getattr(self, kind) is not None or envelope is not None


@dataclass
class Table:
    """A results table: column headings, and rows of a label, then numbers in display units, or
    None where there is none. The columns whose places are in ``texts`` hold text instead: in an
    envelope's tables, the names of combinations."""

    title: str
    columns: list
    rows: list
    note: str = ""
    texts: tuple = ()

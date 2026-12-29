"""Force diagrams for a 3D view, for any front end: what the six forces along a member (N, Vy,
Vz, T, My and Mz) look like drawn on every member at once, as plain arrays.

THE SIGN CONVENTION THE SCREEN SHOWS (approved, U5b). Flexus's own My is negative for
sagging: the portal frame's beam has My -38.64 kN·m at 2.81 m, where it sags. The screen shows
moments the way an engineer reads a bending-moment diagram, SAGGING POSITIVE, DRAWN ON THE
TENSION SIDE, and every number on the screen goes through the one function here, ``shown``:
the diagrams, the key, the peak labels and Properties, so the screen never has two
conventions. In terms of a member's local axes (x along it from its first node; z up for a
horizontal member and y = z × x; see flexus.core.geometry.local_axes):

====  ==============================  ==========================  ====================
      the engine's value is positive  shown                       drawn on, if positive
====  ==============================  ==========================  ====================
N     in tension                      N                           local +z
Vy    (the engine's own sign)         Vy                          local +y
Vz    (the engine's own sign)         Vz                          local +z
T     (the engine's own sign)         T                           local +z
My    the fibres at local +z are in   -My: positive is sagging,   local -z, the fibres in
      tension (the member hogs)       the fibres at local -z in   tension
                                      tension
Mz    the fibres at local -y are in   Mz: positive has the        local -y, the fibres in
      tension                         fibres at local -y in       tension
                                      tension
====  ==============================  ==========================  ====================

So for both moments a positive shown moment has the fibres on the NEGATIVE side of its
bending plane in tension (local -z for My, local -y for Mz: for a horizontal member with z
up, "sagging"), and its diagram is drawn on that side; a negative one ("hogging") has the
fibres on the positive side in tension and is drawn there. A moment diagram is always on the
side of the member that is in tension. N is positive in tension; N, Vy, Vz and T keep the
engine's sign and are drawn on the local axis's positive side where they are positive. A
member's diagrams of N, Vz, T and My lie in its local x–z plane, those of Vy and Mz in its
local x–y plane. This is checked on a simply supported beam (sagging, positive, drawn below)
and a cantilever (hogging at the root, negative, drawn above).

The engine's own tables and Export to CSV keep the engine's convention: they hold |My| and
|Mz| (largest values, no sign) and N, whose sign is the same.

AN ENVELOPE of load combinations has two values at each point, the largest and the smallest of
all the combinations, and the combination that each comes from. They are the largest and the
smallest of what the screen shows (``shown_extremes``): the largest sagging is the engine's
smallest My. Each member then has two curves in one diagram, filled from the member to its
largest values on their side and to its smallest on theirs.

Nothing here draws, and nothing imports Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from ..core import units
from ..core.geometry import VERTICAL_LIMIT
from ..core.model.project import VERTICAL_UP
from .results import StaticEnvelope

__all__ = ["AUTO", "FORCES", "KEPT", "Diagram", "Force", "Peak", "Stack", "auto_per_metre",
           "build", "caption", "force_named", "forces_by_view", "interior_peak", "key_texts",
           "member_axes", "member_extremes", "nice",
           "peaks", "per_metre_text", "place", "presets", "shown", "shown_extremes", "signed",
           "stack"]

#: What the scale says while it is chosen for the model.
AUTO = "Auto"
#: The largest ordinate Auto draws, as a share of the model's reference size.
FRACTION = 0.15
#: A value this small next to the largest of its kind (force or moment) is round-off: 0.
ROUND_OFF = 1e-8
#: About as many stations as all the diagrams of a model are drawn through: a larger model has
#: every second, third... station left out (a member's ends never), as a diagram is straight
#: between them to within a pixel.
STATION_BUDGET = 150_000
#: About how many ordinates, as hatching, a member's diagram has.
HATCH = 8
#: How many peaks labelled at most, and how many are looked at to find that many that don't
#: lie over one another.
LABELS, CANDIDATES = 4, 24
#: How many diagrams a tab keeps.
KEPT = 8
#: The mockups' labels: the stem from the point to the chip, in px, and the room kept round a
#: chip, which no other chip comes into.
STEM, ROOM = 26, 4


@dataclass(frozen=True)
class Force:
    """One of the six forces along a member: ``key`` is its array in a member's diagram
    (reports.DIAGRAM_KEYS), ``name`` what the ribbon, the card and the key call it (the name of
    the view too), ``title`` and ``sub`` the key's title, with the letter set below the line,
    ``quantity`` what units takes it in, ``sign`` what the engine's value is multiplied by to
    show it, and ``plane`` the local axis, 1 (y) or 2 (z), and ``side`` the way along it, +1 or
    -1, that a value shown positive is drawn."""

    key: str
    name: str
    title: str
    sub: str
    quantity: str
    sign: int
    plane: int
    side: int
    positive: str
    negative: str
    reading: str

    @property
    def unit(self):
        return units.unit(self.quantity)


FORCES = (
    Force("N", "Axial force N", "Axial force N", "", "force", 1, 2, 1, "Tension", "Compression",
          "Tension is positive, compression is negative."),
    Force("Vy", "Shear Vy", "Shear V", "y", "force", 1, 1, 1, "Positive", "Negative",
          "Shear is drawn on the member's local +y side where it is positive."),
    Force("Vz", "Shear Vz", "Shear V", "z", "force", 1, 2, 1, "Positive", "Negative",
          "Shear is drawn on the member's local +z side where it is positive."),
    Force("T", "Torsion T", "Torsion T", "", "moment", 1, 2, 1, "Positive", "Negative",
          "Torsion is drawn on the member's local +z side where it is positive."),
    Force("My", "Bending moment My", "Bending moment M", "y", "moment", -1, 2, -1, "Sagging",
          "Hogging", "Sagging is positive, hogging is negative."),
    Force("Mz", "Bending moment Mz", "Bending moment M", "z", "moment", 1, 1, -1, "Sagging",
          "Hogging", "Sagging is positive, hogging is negative."),
)


def forces_by_view():
    """The forces by the name of the 3D view that shows each."""
    return {force.name: force for force in FORCES}


def force_named(name):
    """The force the view ``name`` shows, or the one with that ``key``."""
    for force in FORCES:
        if name in (force.name, force.key):
            return force
    raise ValueError(f"no force called {name!r}")


def shown(force, values):
    """What the screen shows for the engine's ``values`` of ``force`` (a Force, a number or an
    array in SI units): in display units (kN, kN·m) and in the convention of the module
    docstring."""
    return force.sign * units.to_display(force.quantity, np.asarray(values, dtype=float))


def shown_extremes(force, extremes):
    """What the screen shows for the engine's ``extremes`` of ``force`` over an envelope's
    combinations (flexus.app.results.Extremes), in display units: the largest and the smallest
    shown, and the combinations they come from. For a force that is shown with the other sign,
    My, the largest shown is the engine's smallest."""
    high, low = shown(force, extremes.high), shown(force, extremes.low)
    slack = units.to_display(force.quantity, extremes.slack)
    if force.sign > 0:
        return replace(extremes, high=high, low=low, slack=slack)
    return replace(extremes, high=low, low=high, high_by=extremes.low_by,
                   low_by=extremes.high_by, slack=slack)


def signed(value):
    """A number as the diagrams, their labels and Properties write it: units.fmt's, with a
    plus sign before a positive one and a minus sign, not a hyphen, before a negative one."""
    text = units.fmt(value).replace("-", "−")
    return f"+{text}" if value is not None and np.isfinite(value) and value > 0 else text


#: What the key says of a force that is 0 on every member, where it has no signs or scale, and
#: of one that is so in every combination of an envelope.
ZERO_TEXT, ZERO_IN_ALL = "Zero everywhere in this case", "Zero in every combination"


def key_texts(force, per_metre, zero=False, envelope=False):
    """What the diagram key says of ``force``, drawn ``per_metre`` display units to the metre:
    (title, sub, unit, positive, negative, scale, name), the scale as "1 m = 4.5 kN·m" and the
    name as a screen reader says the key. For a force that is ``zero`` everywhere, in every
    combination of an ``envelope``, there is no scale to say, and the name says so."""
    plain = force.title + force.sub
    if zero:
        text = ZERO_IN_ALL if envelope else ZERO_TEXT
        return (force.title, force.sub, force.unit, text, "", "",
                f"Diagram key: {plain} in {force.unit}. {text}.")
    scale = per_metre_text(force, per_metre)
    return (force.title, force.sub, force.unit, f"{force.positive} +", f"{force.negative} −",
            scale, f"Diagram key: {plain} in {force.unit}. {force.reading} Scale: {scale}")


def caption(diagram):
    """What a picture of the diagram says over it: "Bending moment My (kN·m). Sagging is
    positive, hogging is negative. Scale: 1 m = 4.5 kN·m"."""
    force = diagram.force
    return (f"{force.title}{force.sub} ({force.unit}). {force.reading} "
            f"Scale: {per_metre_text(force, diagram.per_metre)}")


def per_metre_text(force, per_metre):
    """"1 m = 4.5 kN·m": how much a metre of diagram stands for."""
    length = units.unit("length")
    return f"1 {length} = {units.fmt(per_metre * units.factor('length', length))} {force.unit}"


# ---- the scale ------------------------------------------------------------------------

def nice(value, up=True):
    """The round number, 1, 2, 2.5 or 5 times a power of ten, at or above ``value`` (below it
    with ``up`` false), or 1 for one that isn't above 0."""
    if not value > 0 or not math.isfinite(value):
        return 1.0
    power = 10.0 ** math.floor(math.log10(value))
    steps = [power * f for f in (1.0, 2.0, 2.5, 5.0, 10.0)]
    if up:
        return float(next(step for step in steps if step >= value * (1 - 1e-9)))
    return float(max(step for step in steps if step <= value * (1 + 1e-9)))


def _metres_per_length():
    """How many metres the length unit shown is."""
    return units.factor("length", units.unit("length"))


def auto_per_metre(peak, size):
    """How many display units to the metre Auto draws with: the round number of display units
    to the length unit shown (as the key says it, "1 ft = 20 kip·ft") that draws the largest
    value, ``peak``, no more than FRACTION of ``size`` (metres), the model's reference size."""
    if not (peak > 0 and size > 0):
        return 1.0
    unit = _metres_per_length()
    return nice(peak / (FRACTION * size / unit)) / unit


def presets(auto):
    """The scales the key and the card offer around ``auto``, display units to the metre, from
    the largest drawing to the smallest: a quarter of ``auto``, half, ``auto``, twice and four
    times, as round numbers of display units to the length unit shown."""
    unit = _metres_per_length()
    out = []
    for factor in (0.25, 0.5, 1.0, 2.0, 4.0):
        per_unit = auto * unit * factor
        value = (nice(per_unit, up=False) if factor < 1 else nice(per_unit)) / unit
        if value not in out:
            out.append(value)
    return out


# ---- every member's diagram, stacked ----------------------------------------------------

def member_axes(project, ids):
    """(start points (M, 3), axes (M, 3, 3), lengths (M,)) of the members ``ids``: each
    member's local x, y and z in the rows of its axes, worked out for all at once, as
    ``project.member_axes`` and flexus.core.geometry.local_axes do for one: y and z are the
    principal axes of each member's section, as the analysis takes them."""
    members = [project.members[mid] for mid in ids]
    start = _points(project.nodes[m.start] for m in members)
    axes, length = _axes(start, _points(project.nodes[m.end] for m in members),
                         np.radians(np.array([project.member_turn(mid) for mid in ids],
                                             dtype=float)))
    return start, axes, length


def _points(places):
    return np.array(list(places), dtype=float).reshape(-1, 3)


def _axes(start, end, roll):
    """The axes and lengths that member_axes gives of the members from the points ``start`` to
    ``end`` (M, 3), turned by ``roll`` (radians)."""
    d = end - start
    length = np.linalg.norm(d, axis=1)
    ex = d / length[:, None]
    vertical = np.abs(d[:, 2]) > VERTICAL_LIMIT * length
    up = np.where(vertical[:, None], np.asarray(VERTICAL_UP, dtype=float), [0.0, 0.0, 1.0])
    z0 = up - np.einsum("ij,ij->i", up, ex)[:, None] * ex
    z0 /= np.linalg.norm(z0, axis=1)[:, None]
    y0 = np.cross(z0, ex)
    c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
    ey = c * y0 + s * z0
    ez = -s * y0 + c * z0
    return np.stack([ex, ey, ez], axis=1), length


@dataclass(eq=False)
class Stack:
    """The diagrams of all the members of some results, laid end to end: member k's stations are
    ``offset[k]:offset[k + 1]`` of ``x`` and of each array of ``values`` (the engine's, SI), and
    its ``start`` point and ``axes`` (rows: local x, y, z) are row k of those.
    ``largest`` is the largest value of each quantity ("force", "moment") on any member, and
    ``size`` the reference size the Auto scale goes by. That of an envelope has ``extremes`` in
    place of ``values``: for each force the engine's flexus.app.results.Extremes, with a row to
    each member, and ``combinations``, the names that their places stand for."""

    ids: list
    offset: np.ndarray
    x: np.ndarray
    values: dict
    start: np.ndarray
    axes: np.ndarray
    largest: dict
    size: float
    extremes: dict = field(default_factory=dict)
    combinations: tuple = ()

    def member(self, index):
        return slice(int(self.offset[index]), int(self.offset[index + 1]))


def stack(mesh, static, combinations=()):
    """The Stack of ``static``'s diagrams: a flexus.app.results.StaticResults, or a
    StaticEnvelope with the names of its ``combinations``. Like the deflected shape, they stand
    on the members that were solved, those of the results' ``mesh`` (flexus.fea.mesh.Mesh),
    whatever has been moved, turned or deleted in the project since. The reference size is that
    of the same members (flexus.app.viz.reference_size). Worked out once for a set of results,
    for any force and any scale."""
    from . import viz

    empty, values, extremes = np.zeros(0), {}, {}
    if isinstance(static, StaticEnvelope):
        ids = list(static.members)
        extremes = {force.key: static.forces[force.key] for force in FORCES}
        x = static.x.ravel()
        offset = np.arange(len(ids) + 1, dtype=np.int64) * static.x.shape[1]
    else:
        ids = list(static.diagrams)
        parts = [static.diagrams[mid] for mid in ids]
        counts = np.array([len(d["x"]) for d in parts], dtype=np.int64)
        offset = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
        values = {force.key: np.concatenate([np.asarray(d[force.key], dtype=float)
                                             for d in parts])
                  if parts else empty for force in FORCES}
        x = np.concatenate([np.asarray(d["x"], dtype=float) for d in parts]) if parts else empty
    nodes, beams, chains = mesh.model.nodes, mesh.model.beams, [mesh.chains[mid] for mid in ids]
    start, end = (_points(nodes[chain[k]] for chain in chains) for k in (0, -1))
    axes, _ = _axes(start, end, np.array([beams[mesh.elements[mid][0]].roll for mid in ids],
                                         dtype=float))
    size = viz.reference_size(np.concatenate([start, end]),
                              np.arange(2 * len(ids)).reshape(2, -1).T)
    arrays = {key: (values[key],) if values else (extremes[key].high, extremes[key].low)
              for key in (values or extremes)}
    largest = {quantity: max((float(np.abs(array).max()) if len(x) else 0.0 for f in FORCES
                              if f.quantity == quantity for array in arrays[f.key]), default=0.0)
               for quantity in ("force", "moment")}
    return Stack(ids, offset, x, values, start, axes, largest, float(size), extremes,
                 tuple(combinations))


def cleaned(stacked, force, row=slice(None)):
    """The values to show of ``force`` along all the members, in display units, round-off
    next to the model's largest of their kind made 0. Of an envelope, the Extremes to show, with
    a row to each member, or those of the member in ``row`` alone."""
    floor = ROUND_OFF * stacked.largest[force.quantity]

    def clean(raw):
        return np.where(np.abs(raw) < floor, 0.0, raw)

    if stacked.extremes:
        found = stacked.extremes[force.key].at(row)
        return shown_extremes(force, replace(found, high=clean(found.high),
                                             low=clean(found.low)))
    return shown(force, clean(stacked.values[force.key]))


# ---- what is drawn ----------------------------------------------------------------------

@dataclass(eq=False)
class Diagram:
    """The picture of one force on every member, as one set of arrays, for the front end to
    turn into its own objects. The points are the stations along the members, then the same
    again moved out by the ordinate: ``points[:n]`` stand on the members, ``points[n:]`` at the
    tips. ``value`` is the shown value at each, scaled to run from -1 to 1 (colours go by its
    sign). ``fill`` is triangles of points, ``outline`` and ``hatch`` pairs of them.

    An envelope's has two curves to a member: the points on the members twice over, once for
    each curve's fill, and those where a curve crosses its member; then the tips of the largest
    values, and those of the smallest."""

    force: Force
    per_metre: float
    points: np.ndarray       # (2n, 3) metres
    value: np.ndarray        # (2n,) from -1 to 1
    fill: np.ndarray         # (T, 3) int
    outline: np.ndarray      # (L, 2) int
    hatch: np.ndarray        # (H, 2) int
    peak: float              # the largest |value shown|, display units
    peaks: list              # [Peak], the largest first
    feet: int                # how many points stand on the members: the tips are the rest
    envelope: bool = False
    note: str = ""           # what a saved picture says of the loads it is of


@dataclass(frozen=True)
class Peak:
    """The largest value of a force along one member: where, how much (as shown), and the way
    its diagram points there, to put a label that way. Of an envelope it may be the smallest,
    and ``by`` is the name of the combination that it comes from."""

    member: object
    x: float
    value: float
    point: np.ndarray        # where the diagram's tip is, in the project's coordinates
    outward: np.ndarray      # the direction the diagram is drawn there, a unit vector
    base: np.ndarray         # where it stands on the member
    by: str = ""


def build(stacked, force, per_metre=None, note=""):
    """The Diagram of ``force`` over ``stacked``, drawn ``per_metre`` display units to the
    metre, or with None as Auto draws it. Everything is worked out for all the members at
    once, so a model of 20,000 members takes a fraction of a second. ``note`` is what a saved
    picture says of the loads (flexus.app.views.loads_note)."""
    values = cleaned(stacked, force)
    envelope = bool(stacked.extremes)
    curves = [values.high.ravel(), values.low.ravel()] if envelope else [values]
    total = len(stacked.x)
    peak = max(float(np.abs(v).max()) for v in curves) if total else 0.0
    if per_metre is None:
        per_metre = auto_per_metre(peak, stacked.size)
    counts = np.diff(stacked.offset)
    member_of = np.repeat(np.arange(len(stacked.ids)), counts)
    stride = max(1, math.ceil(total / STATION_BUDGET))
    index = np.arange(total) - stacked.offset[member_of]          # station in member
    last = counts[member_of] - 1
    keep = np.flatnonzero((index % stride == 0) | (index == last))
    kept, at = len(keep), member_of[keep]
    end = (index[keep] == 0) | (index[keep] == last[keep])
    hatched = ~end & (index[keep] % np.maximum(counts[at] // HATCH, 1) == 0)
    axes = stacked.axes[at]
    base = stacked.start[at] + axes[:, 0] * stacked.x[keep][:, None]
    pairs = np.flatnonzero(at[:-1] == at[1:])  # neighbouring kept stations of one member
    curves = [v[keep] for v in curves]
    # What is filled is all of a diagram, but of an envelope the largest values that are on the
    # positive side and the smallest that are on the negative: no place is filled twice. A fill
    # then ends where its curve crosses the member, between two stations.
    fills, crossing = curves, [pairs[:0]] * len(curves)
    if envelope:
        fills = [np.maximum(curves[0], 0.0), np.minimum(curves[1], 0.0)]
        crossing = [pairs[v[pairs] * v[pairs + 1] < 0.0] for v in curves]
    zeros = [base[i] + (v[i] / (v[i] - v[i + 1]))[:, None] * (base[i + 1] - base[i])
             for v, i in zip(curves, crossing, strict=True)]
    tips = [base + (force.side * v / per_metre)[:, None] * axes[:, force.plane] for v in curves]
    points = np.concatenate([*[base] * len(curves), *zeros, *tips])
    zero = len(curves) * kept                         # where the next curve's crossings are
    feet = zero + sum(len(i) for i in crossing)
    value = np.concatenate([*fills, np.zeros(feet - zero), *curves])
    fill, outline, hatch = [], [], []
    for k, (v, side, crosses) in enumerate(zip(curves, fills, crossing, strict=True)):
        foot, tip = k * kept, feet + k * kept
        i = pairs[(side[pairs] != 0.0) | (side[pairs + 1] != 0.0)]
        i = i[~np.isin(i, crosses)]
        fill += [np.stack([foot + i, foot + i + 1, tip + i + 1], axis=1),
                 np.stack([foot + i, tip + i + 1, tip + i], axis=1)]
        between = zero + np.arange(len(crosses))
        fill.append(np.where((side[crosses] != 0.0)[:, None],
                             np.stack([foot + crosses, between, tip + crosses], axis=1),
                             np.stack([between, foot + crosses + 1, tip + crosses + 1], axis=1)))
        zero += len(crosses)
        i = pairs[(v[pairs] != 0.0) | (v[pairs + 1] != 0.0)]
        outline.append(np.stack([tip + i, tip + i + 1], axis=1))
        stems = side != 0.0
        for cells, where in ((outline, stems & end), (hatch, stems & hatched)):
            i = np.flatnonzero(where)
            cells.append(np.stack([foot + i, tip + i], axis=1))
    fill, outline, hatch = (np.concatenate(cells).astype(np.int64)
                            for cells in (fill, outline, hatch))
    return Diagram(force, float(per_metre), points, value / peak if peak > 0 else value, fill,
                   outline, hatch, peak, peaks(stacked, force, per_metre, values), feet,
                   envelope, note)


def interior_peak(values):
    """Where between the ends of ``values`` (a diagram's) it turns, if it does: the index of
    the largest of its interior local extremes, as the Diagrams mockup's "My peak", the sag
    between hogging ends; None for a diagram that runs one way along the member."""
    inner, before, after = values[1:-1], values[:-2], values[2:]
    turns = np.flatnonzero(((inner > before) & (inner >= after))
                           | ((inner < before) & (inner <= after))) + 1
    if not len(turns):
        return None
    return int(turns[np.abs(values[turns]).argmax()])


def peaks(stacked, force, per_metre, values=None, count=CANDIDATES):
    """The peaks of ``force`` to label, for a diagram drawn ``per_metre`` display units to the
    metre, the largest first: on each of the ``count`` members that have most, its largest
    value, and where that is at an end, the largest between the ends as well, if it turns
    there (the sag between hogging ends). Of an envelope they are each member's largest value,
    if it is positive, and its smallest, if that is negative. Two members' peaks at one point
    are one peak. Members whose values are all 0 have none."""
    if values is None:
        values = cleaned(stacked, force)
    if not len(stacked.ids):
        return []
    if stacked.extremes:
        top = np.maximum(values.high, -values.low).max(axis=1)
    else:
        top = np.maximum.reduceat(np.abs(values), stacked.offset[:-1])
    # Equal peaks, as where two members meet at a joint and carry one moment, rank in member
    # order: their last digits are only rounding, which mustn't decide which is labelled.
    scale = float(top.max()) or 1.0
    found = []
    for k in np.argsort(-np.round(top / scale, 9), kind="stable")[:count]:
        if not top[k] > 0:
            break
        if stacked.extremes:
            pair = _extreme_peaks(stacked, force, per_metre, k, values.at(k))
            found += [peak for peak, side in zip(pair, (1, -1), strict=True)
                      if side * peak.value > 0]
            continue
        part = values[stacked.member(k)]
        at = [int(np.argmax(np.abs(part)))]
        inner = interior_peak(part)
        if inner is not None and inner != at[0] and abs(part[inner]) > 0:
            at.append(inner)
        found += [_peak(stacked, force, per_metre, k, i, part[i]) for i in at]
    found.sort(key=lambda peak: -round(abs(peak.value) / scale, 9))
    return _once(found, stacked.size)


def member_extremes(stacked, force, per_metre, member):
    """The largest and the smallest value of ``force`` along ``member`` over the combinations of
    an envelope, as the Peaks to label while it is selected: those that aren't 0, and one of
    them where they are the same."""
    if member not in stacked.ids:
        return []
    k = stacked.ids.index(member)
    pair = _extreme_peaks(stacked, force, per_metre, k, cleaned(stacked, force, k))
    return _once([peak for peak in pair if peak.value != 0.0], stacked.size)


def extreme_places(extremes):
    """Where along a member its largest and its smallest value over an envelope's combinations
    are, ``extremes`` being the Extremes at its points: the first point that has each but for
    rounding, as Extremes.overall takes them."""
    return (int((extremes.high >= extremes.high.max() - extremes.slack).argmax()),
            int((extremes.low <= extremes.low.min() + extremes.slack).argmax()))


def _extreme_peaks(stacked, force, per_metre, k, shown_there):
    """The Peaks of the largest and of the smallest value along the member in row ``k``, whose
    Extremes, as shown, are ``shown_there``."""
    names, (top, bottom) = stacked.combinations, extreme_places(shown_there)
    return [_peak(stacked, force, per_metre, k, i, values[i], names[by[i]])
            for i, values, by in ((top, shown_there.high, shown_there.high_by),
                                  (bottom, shown_there.low, shown_there.low_by))]


def _peak(stacked, force, per_metre, k, i, value, by=""):
    """The Peak ``value`` (as shown) at the ``i``-th station of the member in row ``k``."""
    axis = stacked.axes[k]
    x = float(stacked.x[stacked.offset[k] + i])
    base = stacked.start[k] + axis[0] * x
    tip = base + force.side * value * axis[force.plane] / per_metre
    direction = force.side * math.copysign(1.0, value) * axis[force.plane]
    return Peak(stacked.ids[k], x, float(value), tip, direction, base, by)


def _once(found, size):
    """The peaks ``found`` with those of one value at one point only once, on a model of ``size``
    metres."""
    out, seen = [], set()
    for peak in found:
        place_key = (*np.round(peak.base / (1e-6 * size)).astype(np.int64),
                     round(peak.value, 6))
        if place_key not in seen:
            seen.add(place_key)
            out.append(peak)
    return out


# ---- labels that don't lie over one another -----------------------------------------------

def place(anchors, outward, sizes, bounds, avoid=(), limit=None, lines=None):
    """Where to put the labels of some peaks on the screen so that none lies over another, the
    first being the most important: ``anchors`` are the points' px (x right, y down) on the
    screen, ``outward`` the way the diagram points there (screen px, x right, y down), ``sizes``
    the chips' (width, height), and ``bounds`` the view's (width, height). The answer is one
    ("up" | "down" | "left" | "right", the chip's (x, y, w, h)) or None for each, None where
    the label has no room that doesn't lie over a label already placed, or off the view, or
    over one of the ``avoid`` boxes ((x, y, w, h): the cards over the view). At most ``limit``
    are placed: the rest, which are less important, get None. The labels of one member may stand
    closer: with ``lines``, the boxes of what else is drawn thin there, as its tag's stem is, a
    chip keeps clear of those and of the other labels' stems, but the stems may cross; and where
    the first would leave the last no room, the last is placed first.

    A label stands STEM px from its point on the side the diagram points to, up or down for a
    diagram drawn more along the screen's y than its x, else left or right, as the
    mockup's do; if that side has no room, the others are tried, the opposite first."""
    placed = _placed(anchors, outward, sizes, bounds, avoid, limit, lines)
    if lines is not None and None in placed:
        turned = _placed(anchors[::-1], outward[::-1], sizes[::-1], bounds, avoid, limit, lines)
        if turned.count(None) < placed.count(None):
            return turned[::-1]
    return placed


def _placed(anchors, outward, sizes, bounds, avoid, limit, lines):
    """What place gives, each label placed where those before it leave room."""
    placed, close = [], lines is not None
    taken, thin = ([(x - ROOM, y - ROOM, x + w + ROOM, y + h + ROOM) for x, y, w, h in boxes]
                   for boxes in (avoid, lines or ()))
    for point, away, (w, h) in zip(anchors, outward, sizes, strict=True):
        if limit is not None and sum(c is not None for c in placed) >= limit:
            placed.append(None)
            continue
        vertical = abs(away[1]) >= abs(away[0])
        first = ("down" if away[1] > 0 else "up") if vertical else (
            "right" if away[0] > 0 else "left")
        opposite = {"up": "down", "down": "up", "left": "right", "right": "left"}
        sides = [first, opposite[first]]
        sides += [s for s in ("up", "down", "left", "right") if s not in sides]
        choice = None
        for side in sides:
            x, y = point
            box = {"up": (x - w / 2, y - STEM - h), "down": (x - w / 2, y + STEM),
                   "left": (x - STEM - w, y - h / 2), "right": (x + STEM, y - h / 2)}[side]
            rect = (box[0], box[1], w, h)
            reach = _reach(point, side, rect)
            if close:
                reach, stem = _apart(point, side, rect)
            inside = (rect[0] >= 0 and rect[1] >= 0 and rect[0] + w <= bounds[0]
                      and rect[1] + h <= bounds[1] and 0 <= x <= bounds[0]
                      and 0 <= y <= bounds[1])
            free = not any(_meet(reach, other) for other in taken)
            if close:
                free = free and not (any(_meet(reach, line) for line in thin)
                                     or any(_meet(stem, other) for other in taken))
            if inside and free:
                choice = (side, rect)
                taken.append(reach)
                if close:
                    thin.append(stem)
                break
        placed.append(choice)
    return placed


def _reach(point, side, rect):
    """The box a label takes: its chip and the stem to its point, with ROOM round it."""
    x, y, w, h = rect
    px, py = point
    left, top = min(x, px - 5), min(y, py - 5)
    right, bottom = max(x + w, px + 5), max(y + h, py + 5)
    return (left - ROOM, top - ROOM, right + ROOM, bottom + ROOM)


def _apart(point, side, rect):
    """The box of a label's chip, with ROOM round it, and that of its stem and dot."""
    x, y, w, h = rect
    px, py = point
    stem = [px - 5, py - 5, px + 5, py + 5]
    stem[{"left": 0, "up": 1, "right": 2, "down": 3}[side]] = {
        "left": x + w, "up": y + h, "right": x, "down": y}[side]
    return (x - ROOM, y - ROOM, x + w + ROOM, y + h + ROOM), tuple(stem)


def _meet(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

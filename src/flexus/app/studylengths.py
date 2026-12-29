"""The lengths that members buckle over in a buckling study, for those whose length can't be told
from what holds them.

A structure buckles in a mode when its loads are a load factor times what they are. A member that
buckles in it then carries that many times its own axial force N, so the length it buckles over is
that of a strut with pinned ends whose critical load is as much:

    L = π √(E I / (α N))

Its α is the load factor of the first of the study's modes that moves the members it buckles with
that way. If none of them does, it is that of the last mode, as the one that does is higher still
and gives a shorter length. Of an envelope's combinations it is the one with the lowest α of those
that press the member.

A member that is hardly pressed, or that only follows the others, gets a longer length that way
than it would buckle over by itself, which is on the safe side. It is never longer than the
length found between the points that hold the member (flexus.core.design.lengths), unless the
mode moves those apart, as it does the ends of a column in a frame that sways. For a member that
nothing presses, it is that length.

The study's length is offered where the one found is to look at (Lengths.unsure). Every other
member is held in a way that was found, and keeps that length. take() types the lengths that are
offered.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from ..core import units
from ..core.design.lengths import AXES
from ..core.model.design import MOST_LENGTH, MemberDesign
from ..core.model.project import ProjectError
from ..core.sections import properties
from . import design
from .tables import Edit

__all__ = ["NOTHING_BUCKLES", "StudyLengths", "from_results", "lowest", "missing", "nearest",
           "study_lengths", "take", "typed_length"]

#: Members take part in a mode if they move by this much of its largest movement.
TAKE_PART = 0.1
#: The ends of a run move apart if they do by this much of the largest movement along it.
APART = 0.2
#: An axial force this small next to the largest is round-off.
ROUND_OFF = 1e-9
#: Why a buckling study that was run has no lengths to take: nothing is in compression in it.
NOTHING_BUCKLES = "The buckling study found nothing that buckles, so it has no lengths to take."


class StudyLengths:
    """What a buckling study says of the members of a project, in arrays with a row to each member
    and a column to each of the AXES, as those of ``lines`` (its Lengths): the ``length`` (m) that
    each buckles over, NaN if nothing presses it and nothing holds it, whether the study
    ``offers`` it, and what it is from: the ``factor``, infinite if nothing presses it, the
    ``mode``, from 0, and the place ``by`` of the combination among ``names``."""

    def __init__(self, lines, names):
        shape = lines.found.shape
        self.lines, self.names = lines, names
        self.length = np.full(shape, np.nan)
        self.factor = np.full(shape, np.inf)
        self.mode = np.zeros(shape, dtype=np.int64)
        self.by = np.zeros(shape, dtype=np.int64)
        self.offers = np.zeros(shape, dtype=bool)
        #: The combination that is the nearest to buckling, by its place.
        self.nearest = 0

    def of(self, mid, axis):
        """The length (m) that the study offers for member ``mid`` about ``axis``, or None."""
        row, column = self.lines.row[mid], AXES.index(axis)
        return float(self.length[row, column]) if self.offers[row, column] else None

    def source(self, mid, axis):
        """What the length of a member about ``axis`` is, in words: "The length member 30 buckles
        over in mode 2", or of an envelope, "... in ULS-1, the combination nearest to buckling"."""
        row, column = self.lines.row[mid], AXES.index(axis)
        if np.isinf(self.factor[row, column]):
            return (f"Nothing presses member {mid} in the buckling study, so this is its whole "
                    "length between what holds it")
        mode, by = int(self.mode[row, column]), int(self.by[row, column])
        if len(self.names) < 2:
            where = f"mode {mode + 1}"
        else:
            where = f"{f'mode {mode + 1} of ' if mode else ''}{self.names[by]}"
            if by == self.nearest:
                where += ", the combination nearest to buckling"
        return f"The length member {mid} buckles over in {where}"


#: The latest project and results asked about, and what they came to.
_latest = {"study": (None, None, None)}


def lowest(results_by_study):
    """Of ``results_by_study``, {study id: Results}, the Results of a buckling study with the lowest
    load factor, or None if there are none of buckling."""
    found = [(_lowest_factor(r), n, r) for n, r in enumerate(results_by_study.values())
             if r is not None and r.has("buckling")]
    return min(found)[2] if found else None


def _lowest_factor(results):
    if results.buckling is not None:
        return float(results.buckling.factors[0])
    envelope = results.buckling_envelope
    return float(envelope.found[envelope.governing].load_factors[0])


def missing(project, results_by_study):
    """What to do before a buckling study of ``project`` has lengths to take, as a button that
    would take them says; or "" if there are results of one in ``results_by_study`` (lowest). If
    every one was run and nothing buckles, that instead (NOTHING_BUCKLES)."""
    if lowest(results_by_study) is not None:
        return ""
    there = [sid for sid, study in project.studies.items() if study.kind == "buckling"]
    if there and all(results_by_study.get(sid) is not None for sid in there):
        return NOTHING_BUCKLES
    return f"{'Run the' if there else 'Add and run a'} buckling study first"


def nearest(project, results_by_study):
    """The StudyLengths of ``project`` from the buckling study that is the nearest to buckling, of
    ``results_by_study`` (lowest), and "". Or None, and why there are none (missing)."""
    why = missing(project, results_by_study)
    if why:
        return None, why
    try:
        return study_lengths(project, lowest(results_by_study)), ""
    except ProjectError as refused:
        return None, str(refused)


def study_lengths(project, results):
    """The StudyLengths of ``project`` from the ``results`` of a buckling study of it. They are kept
    for the latest asked about. ProjectError if the study can't tell, which says why."""
    known = _latest["study"]
    if known[0] is not project or known[1] is not results:
        known = _latest["study"] = (project, results, from_results(project, results))
    return known[2]


def from_results(project, results):
    """study_lengths, worked out."""
    lines, mesh = design.lengths_of(project), results.mesh
    count = len(lines.ids)
    if mesh.element_count < 2 * len(mesh.elements):
        raise ProjectError("The buckling study has 1 element in each member, so it can't show how "
                           "a member buckles. Give it 2 or more in its settings and run it again.")
    modes = _modes(results)
    node_ids, beam_ids = modes[0][:2]
    node, beam = ({key: k for k, key in enumerate(keys)} for keys in (node_ids, beam_ids))
    chain = np.array([[node[n] for n in mesh.chains[mid]] for mid in lines.ids]).reshape(count, -1)
    beams = np.array([[beam[b] for b in mesh.elements[mid]] for mid in lines.ids]
                     ).reshape(count, -1)
    ends = np.array([[[node[n] for n in lines.run(mid, axis).ends] for axis in AXES]
                     for mid in lines.ids]).reshape(count, 2, 2)
    _, group = np.unique(lines.together, return_inverse=True)
    group = group.reshape(count, 2)
    stiff = _stiffness(project, lines)

    out = StudyLengths(lines, [loads.name for loads in results.loads])
    sways = np.zeros((count, 2), dtype=bool)
    lowest_of_all = np.inf
    for _, _, by, factors, shapes, axial in modes:
        if factors[0] < lowest_of_all * (1 - 1e-9):
            lowest_of_all, out.nearest = factors[0], by
        moves = shapes.reshape(len(node), 6, -1)[:, :3]  # (nodes, 3, modes)
        largest = np.linalg.norm(moves, axis=1).max(axis=0)
        moved = np.abs(np.einsum("mad,mcdk->mack", lines.ways, moves[chain])).max(axis=2)
        along = np.zeros((group.max() + 1, len(factors)))
        np.maximum.at(along, group.ravel(), moved.reshape(2 * count, -1))
        along = along[group]  # (members, axes, modes): how far the run of each moves that way
        takes = along >= TAKE_PART * largest
        mode = np.where(takes.any(axis=2), takes.argmax(axis=2), len(factors) - 1)

        at = mode[:, :, None]
        drift = np.einsum("mad,madk->mak", lines.ways,
                          moves[ends[:, :, 1]] - moves[ends[:, :, 0]])
        drift, most = (np.take_along_axis(v, at, axis=2)[:, :, 0] for v in (np.abs(drift), along))
        apart = takes.any(axis=2) & (drift > APART * most)

        squeeze = np.maximum(-axial[beams], 0.0).max(axis=1)
        factor = factors[mode]
        better = (squeeze > ROUND_OFF * np.abs(axial).max())[:, None] & (factor < out.factor)
        with np.errstate(divide="ignore"):
            length = math.pi * np.sqrt(stiff / (factor * squeeze[:, None]))
        for array, values in ((out.length, length), (out.factor, factor), (out.mode, mode),
                              (sways, apart)):
            array[better] = values[better]
        out.by[better] = by

    # The one found is NaN where nothing holds the member, the study's where nothing presses it.
    out.length = np.where(sways, out.length, np.fmin(out.length, lines.found * lines.found_k))
    out.length = np.minimum(out.length, MOST_LENGTH)
    out.offers = ~np.isnan(out.length) & lines.unsure
    return out


def _modes(results):
    """The buckling of each set of loads that has some: (the analysis nodes, the beams, its place
    in the envelope, the load factors, the shapes, a column to each mode, the axial forces)."""
    if results.buckling is not None:
        one = results.buckling
        shapes = np.stack([np.concatenate(list(shape.values())) for shape in one.shapes], axis=1)
        return [(list(one.shapes[0]), list(one.axial), 0, one.factors, shapes,
                 np.array(list(one.axial.values())))]
    return [(one.node_ids, one.beam_ids, k, np.asarray(one.load_factors), one.shapes, one.axial)
            for k, one in enumerate(results.buckling_envelope.found) if one is not None]


def _stiffness(project, lines):
    """E I (N m²) of each member about each axis, (M, 2)."""
    each = {}
    for member in project.members.values():
        key = member.section, member.material
        if key not in each:
            E = project.materials[member.material].E
            each[key] = E * properties(project.sections[member.section]).A
    axial = np.array([each[m.section, m.material] for m in project.members.values()])
    return axial[:, None] * lines.radius**2


def typed_length(length):
    """A length (m) of the study's as it is typed for a member: as it is shown."""
    return units.round_length(length)


def take(found, mids, axes=AXES):
    """The edit (tables.Edit) that types the lengths which ``found``, a StudyLengths, offers for the
    members ``mids``, about each of the ``axes``. Those that it offers none keep what they
    have, and its message says why. ProjectError, which says why, if it offers none for any, or
    they have them already.

    The study's length is that of a strut with pinned ends, so its k is 1. It is typed only if
    the ends of what was found say another."""
    typed = {}
    mids = list(dict.fromkeys(mids))
    for mid in mids:
        for axis in axes:
            length = found.of(mid, axis)
            if length is None:
                continue
            other = found.lines.run(mid, axis).found_k not in (None, 1.0)
            typed.setdefault(mid, {}).update({f"length_{axis}": typed_length(length),
                                              f"k_{axis}": 1.0 if other else None})
    columns = [AXES.index(axis) for axis in axes]
    untold = [mid for mid in mids if mid not in typed
              and found.lines.unsure[found.lines.row[mid], columns].any()]
    if not typed:
        raise ProjectError(_nothing_to_take(len(mids) == 1, bool(untold)))
    if all(_has(found.lines, mid, values) for mid, values in typed.items()):
        raise ProjectError(f"Member {next(iter(typed))} has the buckling study's length already."
                           if len(typed) == 1 else
                           "Those members have the buckling study's lengths already.")

    def change(project):
        for mid, values in typed.items():
            its = project.member_design.get(mid, MemberDesign())
            project.set_member_design(mid, replace(its, **values))

    if len(typed) == 1:
        what = f"the length of member {next(iter(typed))}"
    else:
        what = f"the lengths of {len(typed)} members"
    message = f"Took {what} from the buckling study."
    kept = len(mids) - len(typed) - len(untold)
    if kept:
        message += (f" {kept} kept {'its' if kept == 1 else 'theirs'}, as Flexus found what holds "
                    f"{'it' if kept == 1 else 'them'}.")
    if untold:
        message += (f" It has none for {len(untold)}, as nothing presses "
                    f"{'it' if len(untold) == 1 else 'them'}.")
    return Edit(f"Take {what} from the buckling study", change, message)


def _has(lines, mid, values):
    """Whether member ``mid`` is given the lengths that take() would type, its ``values``."""
    row = lines.row[mid]
    return all(lines.length_typed[row, k] and lines.k[row, k] == 1.0
               and lines.length[row, k] == values[name]
               for k, axis in enumerate(AXES) if (name := f"length_{axis}") in values)


def _nothing_to_take(one, untold):
    """Why take() has nothing: for ``one`` member or several, that nothing presses in the study
    (``untold``), or whose lengths were found."""
    if untold:
        return ("The buckling study can't tell how long " + ("that member buckles" if one else
                "those members buckle") + " over, as nothing presses " + ("it" if one else "them")
                + ". Type " + ("its length." if one else "their lengths."))
    return ("The buckling study has nothing to add for " + ("that member" if one else
            "those members") + ": Flexus found what holds " + ("it, and its length is" if one else
            "them, and their lengths are") + " between those points.")

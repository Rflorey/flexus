"""The checks of a project's members to its design code, for any front end.

check() looks at every member that is ready for them (flexus.app.design.status), in every
combination of the loads for strength. It solves each load case once and works the combinations
out from those, as envelopes do, so a hundred of them cost little more than one. What a check is
belongs to the code (flexus.core.design.en1993): how much is asked of a member, as a part of what
it carries. Here the largest is kept for each member, with the combination and the place along
the member that it comes from, and Checked.terms() works one of them out again with the numbers
that lead to it.

The checks of the latest project asked about are kept, as an edit makes another project
(flexus.app.session): don't ask for those of a project that is in the middle of an edit.

docs/design-checks.md says what the checks are and what they leave out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import NamedTuple

import numpy as np

from ..core import jobs
from ..core.design import en1993
from ..core.design.runs import CLASSES, Forces, Runs, acting, spans
from ..core.model.design import CODES
from ..core.model.loads import StudyLoads
from ..core.model.project import ProjectError
from ..fea.analyses.drawn import Drawn
from ..fea.analyses.sway import Sway, solve_sway
from ..fea.mesh import build_mesh
from . import design, envelopes

__all__ = ["Checked", "Outcome", "check", "keep", "kept", "ready"]

#: The checks of each design code there are any for.
CHECKS = {"en-1993": en1993}
#: How many places along members, times combinations, to look at in one go, and how many lengths
#: that buckle: few enough for the numbers to stay close at hand.
PLACES, LENGTHS = 100_000, 20_000
#: Ratios that differ by less than this part are the same, and a member passes up to 1.
ROUNDING = 1e-9
#: Floors that would go sideways by themselves are looked for up to so many times the loads.
FLOORS = 10

#: The latest project checked, and its Checked: one tuple, as a thread of its own may ask.
_latest = {"checked": (None, None)}


class Outcome(NamedTuple):
    """What one check of one member comes to: the ``check`` (flexus.core.design.checks.Check), its
    ``ratio``, the largest there is of what is asked of the member to what it carries, the place
    ``k`` of the combination that it is in, how far along the member, ``x`` (m), None for a
    check of a length that buckles, and the class ``cls`` that the section has there."""

    check: NamedTuple
    ratio: float
    k: int
    x: float | None
    cls: int


@dataclass
class Checked:
    """The checks of a project's members: arrays with a row to each of ``ids``, the members that
    were checked, in the project's order; ``left_out`` has the others, {member: why}, as
    design.status says it.

    ``ratios`` (members, checks) has the largest of each of ``checks``, ``by`` which of ``loads``
    (LoadSets) it is in, ``at`` how far along the member (m; NaN for a length that buckles), and
    ``classes`` the class that the section has there. The letters y and z are the member's own
    axes. ``each`` (members, combinations) is the largest of them all in each combination,
    ``torsion`` how much of the steel's shear strength the torsion takes at the most, which no
    check has, and ``torsion_by`` in which combination. ``sway`` is how near the frame, or a part
    of it, is to swaying over, and its floors to going sideways. ``typed_loads`` says that there
    were no combinations for strength, so that all the loads were taken together, just as they are.

    ``code`` is the design code, one of CODES (flexus.core.model.design). All of it is by value,
    so a job can return it (flexus.app.jobs)."""

    code: str
    checks: tuple
    loads: list
    ids: list
    left_out: dict
    ratios: np.ndarray
    by: np.ndarray
    at: np.ndarray
    each: np.ndarray
    classes: np.ndarray
    torsion: np.ndarray
    torsion_by: np.ndarray
    sway: Sway
    typed_loads: bool
    _work: SimpleNamespace = field(repr=False)

    def __post_init__(self):
        self.row = {mid: row for row, mid in enumerate(self.ids)}
        self.columns = {check.key: column for column, check in enumerate(self.checks)}
        #: How much of what it carries each member is asked for at the most, over all the checks.
        self.utilisation = self.ratios.max(axis=1)
        #: Which of the checks says so: the simplest, of some that say the same.
        self.governing = (self.ratios >= self.utilisation[:, None] * (1 - ROUNDING)).argmax(axis=1)

    @property
    def passes(self):
        """Whether each member passes all of its checks, (members,)."""
        return self.utilisation <= 1 + ROUNDING

    @property
    def failing(self):
        """The members that fail a check, the worst first."""
        passes = self.passes
        return [mid for mid in self.worst() if not passes[self.row[mid]]]

    def worst(self):
        """The members, those of the highest utilisation first."""
        return [self.ids[row] for row in np.argsort(-self.utilisation, kind="stable")]

    def which(self, test):
        """The members that ``test`` is true of, a function of the code's Steel that gives an array
        with a value for each section in it."""
        found = np.zeros(len(self.ids), dtype=bool)
        for steel, members in self._work.steel.kinds():
            found[members] = test(steel)
        return [self.ids[row] for row in np.flatnonzero(found)]

    def length(self, mid):
        """How long the member ``mid`` is (m)."""
        return float(self._work.forces.lengths[self._work.rows[self.row[mid]]])

    def outcome(self, mid, key=None):
        """The Outcome of the check ``key`` of member ``mid``, or of the one that governs."""
        row = self.row[mid]
        column = int(self.governing[row]) if key is None else self.columns[key]
        x = float(self.at[row, column])
        return Outcome(self.checks[column], float(self.ratios[row, column]),
                       int(self.by[row, column]), None if np.isnan(x) else x,
                       int(self.classes[row, column]))

    def terms(self, mid, key, k=None):
        """The numbers that the check ``key`` of member ``mid`` goes by, a list of Terms
        (flexus.core.design.checks), in the ``k``-th combination, or the one where it is the
        largest; and how far along the member (m) they are at, None for a length that buckles.
        There are no terms of a check that isn't made of such a member."""
        code, work, column = CHECKS[self.code], self._work, self.columns[key]
        row, check = self.row[mid], self.checks[column]
        k = int(self.by[row, column]) if k is None else k
        there, steel = np.array([work.rows[row]]), work.steel[row]
        turned = bool(steel.turned[0])
        if turned and check.other:
            key = check.other  # as the code has it
        forces, strong, x = work.forces.only(k), work.held.strong[there], None
        if check.whole:
            acts = acting(forces, forces.largest(), work.runs, work.held, there,
                          work.used[:, :, [k]])
            found = code.members(steel, acts, work.design)
        else:
            places = code.places(steel, forces, there, strong, work.design)
            found = code.sections(steel, forces.at(there, places), strong, work.design)
            most = _first(getattr(found, key)[0, :, 0][None])[0]
            x = float(places[0, most, 0])
            found = code.sections(steel, forces.at(there, places[:, [most]]), strong,
                                  work.design)
        return code.explain(key, steel, found, turned), x

    def given(self, mid):
        """What the checks of member ``mid`` start from, a list of Terms: the strength of its
        steel, the code's factors, and the properties of its section."""
        steel = self._work.steel[self.row[mid]]
        return CHECKS[self.code].given(steel, self._work.design, bool(steel.turned[0]))


def check(project):
    """The checks of ``project``'s members to its design code: a Checked. ProjectError says why
    there can't be any."""
    checked = kept(project)
    if checked is None:
        checked = _check(project)
        keep(project, checked)
    return checked


def kept(project):
    """The Checked of ``project`` if it is the latest one that was checked, else None."""
    its, checked = _latest["checked"]
    return checked if its is project else None


def keep(project, checked):
    """Keep ``checked`` as that of ``project``, as when a job checked a copy of it."""
    _latest["checked"] = (project, checked)


def ready(project):
    """The members of ``project`` that can be checked, in its order. ProjectError says why there
    are none, which takes no analysis to know."""
    chosen = project.design
    if not chosen.code:
        raise ProjectError("Choose a design code first: it says what the members are checked to.")
    if chosen.code not in CHECKS:
        raise ProjectError(f"Flexus can't check members to {CODES[chosen.code].name} yet: only to "
                           f"{' and '.join(CODES[code].name for code in CHECKS)}.")
    if not project.members:
        raise ProjectError("Add at least one member before checking them.")
    status = design.status(project)
    ids = [mid for mid, its in status.items() if its == design.READY]
    if not ids:
        why = list(dict.fromkeys(design.STATUS_TEXT[its] for its in status.values()))
        raise ProjectError(f"No member is ready to check: {'; '.join(why).lower()}.")
    return ids


def _check(project):
    chosen, ids = project.design, ready(project)
    status = design.status(project)
    typed = not project.envelope_combinations("strength")
    sets = project.load_sets(StudyLoads() if typed else StudyLoads("envelope", "strength"))

    code = CHECKS[chosen.code]
    jobs.update(None, "Checking the model")
    # The forces are exact however a member is split, so one element does.
    mesh = build_mesh(project, dict.fromkeys(envelopes.cases_of(project, sets), 1.0),
                      loaded=False, count=1)
    solved = envelopes.solve(project, mesh, sets)
    cases, factors = solved.cases, solved.factors
    forces = Forces(cases.ends[:, :6] @ factors, cases.w @ factors, cases.lengths)
    lengths = design.lengths_of(project)
    runs = Runs(lengths)
    held = spans(project, lengths, runs)
    rows = np.array([lengths.row[mid] for mid in ids])
    work = SimpleNamespace(design=chosen, forces=forces, runs=runs, held=held, rows=rows,
                           steel=_Steels(code, project, ids))
    name = CODES[chosen.code].short
    found = _Found(code.CHECKS, len(ids), len(sets))
    done, whole = 0, 2 * len(ids)
    kinds = list(work.steel.kinds())
    for steel, members in kinds:
        for some in _portions(members, PLACES // forces.places(rows[:1]).size):
            jobs.update(done / whole, f"Checking sections to {name}")
            here, its = rows[some.members], steel.take(some.at)
            places = code.places(its, forces, here, held.strong[here], chosen)
            result = code.sections(its, forces.at(here, places), held.strong[here], chosen)
            found.sections(some.members, result, places, steel.turned[some.at])
            done += len(here)
    # What buckles goes by the class of the section where it is used the most along it, too.
    work.used = np.zeros((CLASSES, len(lengths.ids), len(sets)))
    work.used[:, rows] = found.used
    largest = forces.largest()
    for steel, members in kinds:
        for some in _portions(members, LENGTHS // len(sets)):
            jobs.update(done / whole, f"Checking buckling to {name}")
            here = rows[some.members]
            acts = acting(forces, largest, runs, held, here, work.used)
            result = code.members(steel.take(some.at), acts, chosen)
            found.lengths(some.members, result, steel.turned[some.at])
            done += len(here)
    jobs.update(None, "Working out how the frame sways")
    sway = solve_sway(Drawn(mesh.model, cases, project.settings.planar), factors, upto=1.0,
                      floors=FLOORS)
    return Checked(chosen.code, code.CHECKS, sets, ids,
                   {mid: its for mid, its in status.items() if its != design.READY},
                   found.ratios, found.by, found.at, found.each, found.classes, found.torsion,
                   found.torsion_by, sway, typed, work)


class _Steels:
    """The code's Steel of each of the members ``ids``, those of one kind together."""

    def __init__(self, code, project, ids):
        places, rows, of = {}, {}, []
        for mid in ids:
            member = project.members[mid]
            pair = member.section, member.material
            if pair not in places:
                section, material = project.sections[pair[0]], project.materials[pair[1]]
                kind = code.KINDS[section.shape]
                there = rows.setdefault(kind, [])
                places[pair] = kind, len(there)
                there.append((section, material.strength(section).fy, material.bands[0].fy,
                              material.E, material.nu))
            of.append(places[pair])
        self._of, self._steels = of, {kind: code.Steel.of(kind, those)
                                      for kind, those in rows.items()}

    def __getitem__(self, row):
        """The Steel of the one member in ``row``."""
        kind, place = self._of[row]
        return self._steels[kind].take(np.array([place]))

    def kinds(self):
        """The Steel of all the members of each kind, a row to each, and their rows here."""
        for kind, steel in self._steels.items():
            members = np.array([row for row, (its, _) in enumerate(self._of) if its == kind])
            yield steel.take(np.array([self._of[row][1] for row in members])), members


def _portions(members, most):
    """``members`` in portions of up to ``most`` (at least one), each with the places ``at`` that
    they have among them."""
    most = max(1, most)
    for first in range(0, len(members), most):
        jobs.check()
        at = np.arange(first, min(first + most, len(members)))
        yield SimpleNamespace(at=at, members=members[at])


def _first(values):
    """Where each row of ``values`` is the largest, along the second axis: the first place, of some
    that are the same."""
    return (values >= values.max(axis=1, keepdims=True) * (1 - ROUNDING)).argmax(axis=1)


def _ratios(values, shape):
    """The ratios of a check in an array of the ``shape``. One that isn't a number is more than any
    that is, so that it can't be lost among them and pass."""
    return np.broadcast_to(np.where(np.isnan(values), np.inf, values), shape)


def _class(result, check, shape):
    """The classes that a section has in a ``check`` by the ``result`` of its code, in an array of
    the ``shape``. Where it buckles there is one for each check."""
    cls = result.cls
    return np.broadcast_to(cls[check.key] if isinstance(cls, dict) else cls, shape)


class _Found:
    """The arrays of a Checked, as they fill up, and how much each section is ``used``, as
    runs.acting() takes it."""

    def __init__(self, checks, members, combinations):
        self.checks, size = checks, (members, len(checks))
        self.ratios, self.by = np.zeros(size), np.zeros(size, dtype=np.int32)
        self.at = np.full(size, np.nan)
        self.each = np.zeros((members, combinations))
        self.used = np.zeros((CLASSES, members, combinations))
        self.classes = np.ones(size, dtype=np.int8)
        self.torsion, self.torsion_by = np.zeros(members), np.zeros(members, dtype=np.int32)
        columns = {check.key: column for column, check in enumerate(checks)}
        self._other = [columns.get(check.other, column) for column, check in enumerate(checks)]

    def sections(self, members, result, places, turned):
        """Take what a code's sections() gave for ``members`` at ``places``."""
        rows, classes = np.arange(len(members)), np.broadcast_to(result.cls, places.shape)
        for column, check in enumerate(self.checks):
            if check.whole:
                continue
            values = _ratios(getattr(result, check.key), places.shape)
            by = self._take(column, members, values.max(axis=1), turned)
            place, own = _first(values[rows, :, by]), self._own(column, turned)
            self.at[members, own] = places[rows, place, by]
            self.classes[members, own] = classes[rows, place, by]
        values = _ratios(result.used, places.shape)
        for better, used in enumerate(self.used):
            used[members] = np.where(classes > better, values, 0.0).max(axis=1)
        torsion = np.broadcast_to(result.torsion, places.shape).max(axis=1)
        self.torsion_by[members] = by = _first(torsion)
        self.torsion[members] = torsion[rows, by]

    def lengths(self, members, result, turned):
        """Take what a code's members() gave for ``members``."""
        shape = len(members), self.each.shape[1]
        for column, check in enumerate(self.checks):
            if check.whole:
                values = _ratios(getattr(result, check.key), shape)
                by = self._take(column, members, values, turned)
                self.classes[members, self._own(column, turned)] = _class(
                    result, check, shape)[np.arange(len(members)), by]

    def _own(self, column, turned):
        """The column of the same check about each member's own axes."""
        return np.where(turned, self._other[column], column)

    def _take(self, column, members, values, turned):
        """Keep the largest of the ``values`` (members, combinations) of a check, and give which
        combination has it."""
        by, own = _first(values), self._own(column, turned)
        self.ratios[members, own] = values[np.arange(len(members)), by]
        self.by[members, own] = by
        self.each[members] = np.maximum(self.each[members], values)
        return by

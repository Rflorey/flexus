"""The checks of a project's members to its design code, for any front end.

check() looks at every member that is ready for them (flexus.app.design.status), in every
combination of the loads for strength. It solves each load case once and works the combinations
out from those, as envelopes do, so a hundred of them cost little more than one. For a code that
asks for the forces of the frame as it leans, it works out what that adds to them
(flexus.fea.analyses.second_order). What a check is belongs to the code (flexus.core.design.en1993
and .aisc360): how much is asked of a member, as a part of what it carries. Here the largest is
kept for each member, with the combination and the place along the member that it comes from, and
Checked.terms() works one of them out again with the numbers that lead to it.

The checks of the latest project asked about are kept, as an edit makes another project
(flexus.app.session): don't ask for those of a project that is in the middle of an edit.

docs/design-checks.md and docs/design-checks-aisc.md say what the checks are and what they leave
out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import NamedTuple

import numpy as np

from ..core import jobs
from ..core.design import aisc360, en1993
from ..core.design.runs import CLASSES, Forces, Runs, acting, spans
from ..core.design.steel import KINDS
from ..core.model.design import CODES
from ..core.model.loads import StudyLoads
from ..core.model.project import ProjectError
from ..fea.analyses.drawn import Drawn
from ..fea.analyses.second_order import joined, sagging, second_order, worth
from ..fea.analyses.sway import Sway, solve_sway
from ..fea.mesh import build_mesh
from . import design, envelopes
from .session import copy_project

__all__ = ["CHECKS", "Checked", "Leant", "Outcome", "check", "keep", "kept", "ready"]

#: The checks of each design code.
CHECKS = {"en-1993": en1993, "aisc-lrfd": aisc360, "aisc-asd": aisc360}
#: How many places along members, times combinations, to look at in one go, and how many lengths
#: that buckle: few enough for the numbers to stay close at hand.
PLACES, LENGTHS = 100_000, 20_000
#: Ratios that differ by less than this part are the same, and a member passes up to 1.
ROUNDING = 1e-9
#: Floors that would go sideways by themselves are looked for up to so many times the loads.
FLOORS = 10

#: The latest project checked, a copy of it as it was then, and its Checked: one tuple, as a thread
#: of its own may ask.
_latest = {"checked": (None, None, None)}


class Outcome(NamedTuple):
    """What one check of one member comes to: the ``check`` (flexus.core.design.checks.Check), with
    the clause that the code has it in for this member's section, its ``ratio``, the largest there
    is of what is asked of the member to what it carries, the place ``k`` of the combination that
    it is in, how far along the member, ``x`` (m), None for a check of a length that buckles, and
    the class ``cls`` that the section has there, by the CLASSES of its code. ``along`` is how
    much of the gravity loads pushes the frame sideways as well there, along X and along Y
    (Leant)."""

    check: NamedTuple
    ratio: float
    k: int
    x: float | None
    cls: int
    along: tuple = (0.0, 0.0)


class Leant(NamedTuple):
    """How a frame leans under each combination of loads, for a code that asks for the forces of
    the frame as it does: whether it ``stands`` at all, and how many times as far as an analysis of
    it as it was drawn says the part of it goes that sways the most easily, ``amplified``, inf if
    it doesn't stand; both (combinations,). Where the Sway says no more than that a combination has
    a higher factor, that is the most it can be. A combination may take several analyses, one after
    another, and an analysis may give two sets of forces (second_order.SecondOrder): ``of`` (sets,)
    says which combination each is of, and ``along`` (2, sets) how much of the gravity loads pushes
    the frame sideways as well in it, along X and along Y. ``amplified`` goes by straight members:
    ``sags`` (combinations,) is the least part of its stiffness along its chord that any of those
    has left as it sags which the frame squeezes, 1 where none does."""

    stands: np.ndarray
    amplified: np.ndarray
    of: np.ndarray
    along: np.ndarray
    sags: np.ndarray


@dataclass
class Checked:
    """The checks of a project's members: arrays with a row to each of ``ids``, the members that
    were checked, in the project's order; ``left_out`` has the others, {member: why}, as
    design.status says it. ``overloaded`` has those of the others that are squeezed by more than the
    code lets any strut carry that is as slender, which the checks of the rest count on: {member:
    (how many times as much, in which of loads)}.

    ``ratios`` (members, checks) has the largest of each of ``checks``, ``by`` which of ``loads``
    (LoadSets) it is in, ``at`` how far along the member (m; NaN for a length that buckles), and
    ``classes`` the class that the section has there. ``clauses`` has where the code has the
    checks, a tuple to each member. The letters y and z are the member's own axes. ``each``
    (members, combinations) is the largest of them all in each combination, ``torsion`` how much
    of the steel's shear strength the torsion takes at the most, which no check has, and
    ``torsion_by`` in which combination. ``sway`` is how near the frame, or a part of it, is to
    swaying over, and its floors to going sideways, and ``leant`` how it leans, a Leant, if the
    forces are of the frame as it does.
    ``typed_loads`` says that there were no combinations for strength, so that all the loads were
    taken together, just as they are.

    ``code`` is the design code, one of CODES (flexus.core.model.design). All of it is by value,
    so a job can return it (flexus.app.jobs)."""

    code: str
    checks: tuple
    clauses: list
    loads: list
    ids: list
    left_out: dict
    overloaded: dict
    ratios: np.ndarray
    by: np.ndarray
    at: np.ndarray
    each: np.ndarray
    classes: np.ndarray
    torsion: np.ndarray
    torsion_by: np.ndarray
    sway: Sway
    leant: Leant | None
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

    @property
    def unstable(self):
        """The places of the combinations under which the frame itself can't stand, whatever its
        members carry: it sways over, or something in it buckles as it leans. The one that comes
        the nearest to swaying it over is first."""
        falls = np.flatnonzero(self.sway.factors < 1 if self.leant is None else ~self.leant.stands)
        return falls[_ranked(self.sway.factors[falls])].tolist()

    def worst(self):
        """The members, those of the highest utilisation first, and those that have the same, as
        the two sides of a frame do, in the project's order."""
        return [self.ids[row] for row in _ranked(-self.utilisation)]

    def which(self, test, *each):
        """The members that ``test`` is true of, a function of the code's Steel that gives an array
        with a value for each section in it, and of what the members have of ``each``, arrays with
        a value for each of ids."""
        found = np.zeros(len(self.ids), dtype=bool)
        for steel, members in self._work.steel.kinds():
            found[members] = test(steel, *(values[members] for values in each))
        return [self.ids[row] for row in np.flatnonzero(found)]

    def class_name(self, outcome):
        """What the class of a section in an Outcome is called, or "" if it has none there."""
        return CHECKS[self.code].CLASSES[outcome.cls]

    def length(self, mid):
        """How long the member ``mid`` is (m)."""
        return float(self._work.forces.lengths[self._work.rows[self.row[mid]]])

    def outcome(self, mid, key=None):
        """The Outcome of the check ``key`` of member ``mid``, or of the one that governs."""
        row = self.row[mid]
        column = int(self.governing[row]) if key is None else self.columns[key]
        x = float(self.at[row, column])
        along = (0.0, 0.0)
        if self.leant is not None:
            along = tuple(self.leant.along[:, self._work.analyses[row, column]].tolist())
        return Outcome(self.checks[column]._replace(clause=self.clauses[row][column]),
                       float(self.ratios[row, column]), int(self.by[row, column]),
                       None if np.isnan(x) else x, int(self.classes[row, column]), along)

    def terms(self, mid, key, k=None):
        """The numbers that the check ``key`` of member ``mid`` goes by, a list of Terms
        (flexus.core.design.checks), in the ``k``-th combination, or the one where it is the
        largest; and how far along the member (m) they are at, None for a length that buckles.
        There are no terms of a check that isn't made of such a member."""
        work, row, column = self._work, self.row[mid], self.columns[key]
        check, steel, which = self.checks[column], work.steel[row], work.analyses[row, column]
        if steel.turned[0] and check.other:
            key = check.other  # as the code has it
        if k is not None and k != self.by[row, column]:
            those = np.flatnonzero(work.of == k)
            which = those[_first(self._again(row, check, key, those)[1][None])[0]]
        found, _, x = self._again(row, check, key, [which])
        if x is not None:
            found, _, _ = self._again(row, check, key, [which], x)
        return CHECKS[self.code].explain(key, steel, found), x

    def _again(self, row, check, key, analyses, x=None):
        """The ``check``, which its code has as ``key``, of the member in ``row`` in some of the
        ``analyses`` once more: what the code gives, the largest ratio in each analysis, and how
        far along the member that is in the first of them, None for a length that buckles. With
        ``x`` it is the check at that place alone."""
        code, work = CHECKS[self.code], self._work
        there, steel = np.array([work.rows[row]]), work.steel[row]
        forces = work.forces.only(analyses)
        if check.whole:
            acts = acting(forces, forces.largest(), work.runs, work.held, there,
                          work.used[:, :, analyses])
            found = code.members(steel, acts, work.design)
            return found, _ratios(getattr(found, key), (1, len(analyses)))[0], None
        strong = work.held.strong[there]
        places = (code.places(steel, forces, there, strong, work.design) if x is None else
                  np.full((1, 1, len(analyses)), x))
        found = code.sections(steel, forces.at(there, places), strong, work.design)
        ratios = _ratios(getattr(found, key), places.shape)[0]
        return found, ratios.max(axis=0), float(places[0, _first(ratios[:, 0][None])[0], 0])

    def given(self, mid):
        """What the checks of member ``mid`` start from, a list of Terms: the strength of its
        steel, the code's factors, and the properties of its section."""
        return CHECKS[self.code].given(self._work.steel[self.row[mid]], self._work.design)


def check(project):
    """The checks of ``project``'s members to its design code: a Checked. ProjectError says why
    there can't be any."""
    checked = kept(project)
    if checked is None:
        design.forget()
        checked = _check(project)
        keep(project, checked)
    return checked


def kept(project):
    """The Checked of ``project`` if it is the latest one that was checked and is still as it was
    then, else None."""
    its, was, checked = _latest["checked"]
    return checked if its is project and was == project else None


def keep(project, checked):
    """Keep ``checked`` as that of ``project`` as it is, as when a job checked a copy of it."""
    _latest["checked"] = (project, copy_project(project), checked)


def ready(project):
    """The members of ``project`` that can be checked, in its order. ProjectError says why there
    are none, which takes no analysis to know."""
    chosen = project.design
    if not chosen.code:
        raise ProjectError("Choose a design code first: it says what the members are checked to.")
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
                      loaded=False, count=1, taken=code.designed)
    solved = envelopes.solve(project, mesh, sets)
    lengths = design.lengths_of(project)
    runs = Runs(lengths)
    work = SimpleNamespace(design=chosen, runs=runs, held=spans(project, lengths, runs),
                           rows=np.array([lengths.row[mid] for mid in ids]),
                           steel=_Steels(code, project, ids))
    jobs.update(None, "Working out how the frame sways")
    drawn = Drawn(mesh.model, solved.cases, project.settings.planar)
    work.forces, work.of = _forces_of(solved.cases, solved.factors), np.arange(len(sets))
    if code.SECOND_ORDER:
        sway, leant = _leant(code, project, work, drawn, solved, lengths)
        work.of = leant.of
    else:
        sway, leant = solve_sway(drawn, solved.factors, upto=1.0, floors=FLOORS), None
    forces, held, rows = work.forces, work.held, work.rows
    name = CODES[chosen.code].short
    found = _Found(code.CHECKS, len(ids), len(work.of))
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
    work.used = np.zeros((CLASSES, len(lengths.ids), len(work.of)))
    work.used[:, rows] = found.used
    largest = forces.largest()
    for steel, members in kinds:
        for some in _portions(members, LENGTHS // len(work.of)):
            jobs.update(done / whole, f"Checking buckling to {name}")
            here = rows[some.members]
            acts = acting(forces, largest, runs, held, here, work.used)
            result = code.members(steel.take(some.at), acts, chosen)
            found.lengths(some.members, result, steel.turned[some.at])
            done += len(here)
    work.analyses = found.by
    left_out = {mid: its for mid, its in status.items() if its != design.READY}
    return Checked(chosen.code, code.CHECKS, work.steel.clauses(code, chosen), sets, ids, left_out,
                   _overloaded(code, project, left_out, lengths, drawn.beams, largest.pressed,
                               work.of),
                   found.ratios, work.of[found.by], found.at,
                   np.maximum.reduceat(found.each, _firsts(work.of), axis=1), found.classes,
                   found.torsion, work.of[found.torsion_by], sway, leant, typed, work)


def _overloaded(code, project, left_out, lengths, beams, pressed, of):
    """Checked.overloaded: which of the members ``left_out`` are ``pressed`` (members, analyses) by
    more than the ``code`` lets any strut carry that is as slender as they are about either axis.
    One whose lengths a person should look at isn't slender, for all that is known. ``beams`` are
    those of the members in the analysis, and ``of`` says which combination each analysis is
    of."""
    known = ~lengths.to_look_at & np.isfinite(lengths.slenderness)
    slender, found = np.where(known, lengths.slenderness, 0.0).max(axis=1), {}
    for mid in left_out:
        row = lengths.row[mid]
        beam, k = beams[row], int(pressed[row].argmax())
        most = code.most(slender[row], beam.section.A, beam.material.E, _strength(project, mid),
                         project.design)
        if pressed[row, k] > most * (1 + ROUNDING):
            found[mid] = float(pressed[row, k] / most), int(of[k])
    return found


def _strength(project, mid):
    """The yield strength of the steel of member ``mid``, inf if nobody knows it."""
    member = project.members[mid]
    band = project.materials[member.material].strength(project.sections[member.section])
    return np.inf if band is None else band.fy


def _forces_of(cases, factors, more=None):
    """The Forces along the members in the combinations in ``factors``, a column to each, or with
    what a SecondOrder has ``more``."""
    starts, loads = cases.ends[:, :6] @ factors, cases.w @ factors
    if more is None:
        return Forces(starts, loads, cases.lengths)
    return Forces(starts + more.starts, loads + more.loads, cases.lengths, more.shears)


def _firsts(of):
    """The place of the first analysis of each combination, where ``of`` says which each is of."""
    return np.flatnonzero(np.diff(of, prepend=-1))


def _leant(code, project, work, drawn, solved, lengths):
    """The Sway of a frame, ``drawn``, with what is left of its members' stiffness, and its Leant;
    and in ``work.forces`` its forces as it leans."""
    chosen, factors, yields = work.design, solved.factors, _yields(code, project, lengths, drawn)

    def left(squeezed):
        return code.left(squeezed / yields)

    softer = left(work.forces.largest().pressed)
    least = softer.min(axis=1)  # of all combinations, so none leans any further
    most, count = code.slack_below(chosen), factors.shape[1]
    sway = solve_sway(drawn if (least == 1).all() else drawn.softer(least), factors, upto=most,
                      floors=FLOORS)
    # Whoever types a length that is shorter than the member knows what holds it on the way.
    within = np.minimum(
        np.where(lengths.length_typed, lengths.length / lengths.own[:, None], 1.0), 1.0)
    # A frame whose struts sag holds at least as much of what it does with straight ones as the one
    # that sags the most has left of its stiffness.
    sags = sagging(drawn, factors, code.times(chosen), within, left)
    slack = (softer < 1).any(axis=0) | (sway.factors * sags.min(axis=0) < most)
    of, along, gravity = np.arange(count), np.zeros((2, count)), np.zeros(factors.shape)
    lines, stiff = drawn.lines if drawn.carries else (), np.array(
        [beam.material.E for beam in drawn.beams]) * drawn.cases.sections[:, 0]
    low = worth(drawn)  # the strain that is worth looking at in each beam

    def analysed(of, along, gravity):
        return second_order(drawn, factors, code.times(chosen), of, along[:, None] * gravity,
                            within, left)

    if drawn.carries:
        applied = drawn.loaded(solved.models)
        of, along, gravity = code.notional(applied, factors, slack, lines)
    more = analysed(of, along, gravity)
    if len(lines) == 2:
        # The analyses along the two lines say which way between them is the worst for a beam.
        first = np.flatnonzero(np.diff(more.of, prepend=-1))
        pulled = -(solved.cases.ends[:, 0] @ factors[:, of] + more.starts[:, 0, first])
        further = code.askew(lines, of, along, np.where(more.stands, pulled / stiff[:, None],
                                                        np.nan), low, count)
        if any(map(len, further)):
            of, along, gravity, more = _with_more(
                (of, along, more), code.notional(applied, factors, slack, lines, further),
                analysed)
    stands = np.logical_and.reduceat(more.stands, _firsts(of))
    of, along = of[more.of], along[:, more.of]
    work.forces = _forces_of(solved.cases, factors[:, of], more)
    amplified = np.where(stands, code.amplified(chosen, sway.factors), np.inf)
    # A floor beam sags too, and holds nothing: what counts is a strut that the frame squeezes.
    squeezed = np.maximum.reduceat(work.forces.largest().pressed, _firsts(of), axis=1)
    sags = np.where(squeezed >= low * stiff[:, None], sags, 1.0).min(axis=0)
    return sway, Leant(stands, amplified, of, along, sags)


def _with_more(had, whole, analysed):
    """The analyses of a frame along all of its ways, those of a Notional, ``whole``, where some
    are ``had`` already: which combination each of those is of, which way it is pushed, and their
    SecondOrder. ``analysed`` works out the others, if there are any: a slack frame has been pushed
    halfway between its lines already. What ``whole`` has, and the SecondOrder of all of them."""
    def named(of, along):
        return [(int(k), *np.round(way, 9).tolist()) for k, way in zip(of, along.T, strict=True)]

    of, along, one = had
    places = {name: place for place, name in enumerate(named(whole.of, whole.along))}
    old = np.array([places[name] for name in named(of, along)])
    new = np.setdiff1d(np.arange(len(whole.of)), old)
    parts, where = [one], [old]
    if new.size:
        parts.append(analysed(whole.of[new], whole.along[:, new], whole.gravity[:, new]))
        where.append(new)
    return *whole, joined(parts, where)


def _yields(code, project, lengths, drawn):
    """How much compression makes all of each member's section yield, those that aren't checked
    too, (members, 1): inf where nobody knows the strength of its steel."""
    found, status = np.full(len(drawn.beams), np.inf), design.status(project)
    known = [mid for mid, its in status.items() if its in (design.READY, design.LENGTH)]
    rows = np.array([lengths.row[mid] for mid in known], dtype=int)
    for steel, members in _Steels(code, project, known).kinds():
        found[rows[members]] = code.yields(steel, project.design)
    for mid, its in status.items():
        if its == design.SECTION:  # nobody knows how slender its parts are
            row = lengths.row[mid]
            found[row] = code.yields_all(drawn.beams[row].section.A, _strength(project, mid),
                                         project.design)
    return found[:, None]


class _Steels:
    """The code's Steel of each of the members ``ids``, those of one kind together."""

    def __init__(self, code, project, ids):
        places, rows, of = {}, {}, []
        for mid in ids:
            member = project.members[mid]
            pair = member.section, member.material
            if pair not in places:
                section, material = project.sections[pair[0]], project.materials[pair[1]]
                kind, strength = KINDS[section.shape], material.strength(section)
                there = rows.setdefault(kind, [])
                places[pair] = kind, len(there)
                there.append((section, strength.fy, material.bands[0].fy, material.E, material.nu,
                              strength.fu))
            of.append(places[pair])
        self._of, self._steels = of, {kind: code.Steel.of(kind, those)
                                      for kind, those in rows.items()}

    def __getitem__(self, row):
        """The Steel of the one member in ``row``."""
        kind, place = self._of[row]
        return self._steels[kind].take(np.array([place]))

    def clauses(self, code, chosen):
        """The clauses of the ``code``, for the project's ``chosen`` design, that have the checks
        of each of the members: a list of tuples."""
        found = {kind: code.clauses(steel, chosen) for kind, steel in self._steels.items()}
        return [found[kind][place] for kind, place in self._of]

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


def _ranked(values):
    """The places of the ``values``, from the smallest to the largest. Those that only rounding sets
    apart, which isn't the same on every computer, stay in their order."""
    return np.argsort(np.round(values, 9), kind="stable")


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
    """The arrays of a Checked, as they fill up, with an analysis of the frame where that has a
    combination, and how much each section is ``used``, as runs.acting() takes it."""

    def __init__(self, checks, members, analyses):
        self.checks, size = checks, (members, len(checks))
        self.ratios, self.by = np.zeros(size), np.zeros(size, dtype=np.int32)
        self.at = np.full(size, np.nan)
        self.each = np.zeros((members, analyses))
        self.used = np.zeros((CLASSES, members, analyses))
        self.classes = np.ones(size, dtype=np.int8)
        self.torsion, self.torsion_by = np.zeros(members), np.zeros(members, dtype=np.int32)
        columns = {check.key: column for column, check in enumerate(checks)}
        self._other = [columns.get(check.other, column) for column, check in enumerate(checks)]

    def sections(self, members, result, places, turned):
        """Take what a code's sections() gave for ``members`` at ``places``."""
        rows = np.arange(len(members))
        for column, check in enumerate(self.checks):
            if check.whole:
                continue
            values = _ratios(getattr(result, check.key), places.shape)
            by = self._take(column, members, values.max(axis=1), turned)
            place, own = _first(values[rows, :, by]), self._own(column, turned)
            self.at[members, own] = places[rows, place, by]
            self.classes[members, own] = _class(result, check, places.shape)[rows, place, by]
        values = _ratios(result.used, places.shape)
        classes = 1 if isinstance(result.cls, dict) else result.cls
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
        """Keep the largest of the ``values`` (members, analyses) of a check, and give which
        analysis has it."""
        by, own = _first(values), self._own(column, turned)
        self.ratios[members, own] = values[np.arange(len(members)), by]
        self.by[members, own] = by
        self.each[members] = np.maximum(self.each[members], values)
        return by

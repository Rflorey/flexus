"""The checks that grade a model, and grade(), which runs a task's.

A check is a function of a Context, the model and its solved results, that returns a Check.
The factories here make them. Lengths are read from the project, which holds SI (m, N), and
the details are written in kN, m, mm, kN m and Hz: they hold numbers only, never a name or a
text the agent chose.

The span axis is the horizontal axis, X or Y, along which the members' nodes extend
furthest; the width is the other horizontal extent and the height the extent in Z. "At the
ends" is within 1% of the span from the least or greatest span coordinate, and a vertical
member is within 10 degrees of Z.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from functools import cached_property

import numpy as np

from ...core.model.project import ProjectError
from .. import reports

__all__ = ["Check", "Context", "Grade", "grade"]

AXES = "XYZ"
_PLANAR = ("uy", "rx", "rz")
_QUOTED = re.compile("'[^']*'|\"[^\"]*\"")


@dataclass(frozen=True)
class Check:
    """One check: ``passed`` is True, False or None (not checked, and ``detail`` says why).
    An ``optional`` one, "a current result" or the answer, may be left unchecked."""

    name: str
    passed: bool | None
    detail: str
    optional: bool = False
    value: float | None = None  # the number an answer check found in the replies


@dataclass(frozen=True)
class Grade:
    checks: tuple

    @property
    def passed(self):
        """No check failed, and every one that isn't optional was checked."""
        return all(c.passed or (c.passed is None and c.optional) for c in self.checks)

    @property
    def counts(self):
        """(checks passed, checks made)."""
        made = [c for c in self.checks if c.passed is not None]
        return sum(c.passed for c in made), len(made)

    @property
    def score(self):
        passed, made = self.counts
        return passed / made if made else 0.0

    def rows(self):
        """The checks as a recording holds them."""
        return [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in self.checks]


class Unsolved(Exception):
    """Why the model can't be solved, without the names it quotes."""

    def __init__(self, error):
        super().__init__(_QUOTED.sub("(a name)", str(error)))


class Context:
    """The model a check reads: the session's project, solved here without changing it."""

    def __init__(self, session, replies=None, folder=None, from_file=False):
        self.session, self.project = session, session.project
        self.replies, self.folder, self.from_file = replies, folder, from_file
        used = {n for m in self.project.members.values() for n in (m.start, m.end)}
        #: The nodes that members reach: {number: (x, y, z)}.
        self.points = {n: np.array(xyz, dtype=float)
                       for n, xyz in self.project.nodes.items() if n in used}
        table = np.array(list(self.points.values())) if self.points else np.zeros((1, 3))
        self.low, self.high = table.min(axis=0), table.max(axis=0)
        extent = self.high - self.low
        self.axis = 0 if extent[0] >= extent[1] else 1
        self.span = float(extent[self.axis])
        self.width = float(extent[1 - self.axis])
        self.height = float(extent[2])

    # ---- geometry ------------------------------------------------------------------------
    def along(self, nid):
        """How far the node is along the span, from its least end."""
        return float(self.project.nodes[nid][self.axis] - self.low[self.axis])

    def across(self, nid):
        return float(self.project.nodes[nid][1 - self.axis] - self.low[1 - self.axis])

    def end_of(self, nid):
        """0 or 1 for a node at that end of the span, else None."""
        near = 0.01 * self.span
        if self.along(nid) <= near:
            return 0
        return 1 if self.along(nid) >= self.span - near else None

    def lowest(self, nid):
        return self.project.nodes[nid][2] - self.low[2] <= max(0.01 * self.height, 0.005)

    def vector(self, mid):
        member = self.project.members[mid]
        return (np.array(self.project.nodes[member.end], dtype=float)
                - np.array(self.project.nodes[member.start], dtype=float))

    def length(self, mid):
        return float(np.linalg.norm(self.vector(mid)))

    def slope(self, mid):
        """The member's angle from the vertical, in degrees."""
        v = self.vector(mid)
        return math.degrees(math.atan2(math.hypot(v[0], v[1]), abs(v[2])))

    def material(self):
        """The first member's material."""
        if not self.project.members:
            raise ValueError("the model has no members")
        return self.project.materials[next(iter(self.project.members.values())).material]

    def vertical(self, mid):
        return self.slope(mid) <= 10

    def held(self, nid):
        """The directions the node's support holds, a planar frame's own included."""
        dofs = set(self.project.supports.get(nid, ()))
        return dofs | set(_PLANAR) if self.project.settings.planar else dofs

    # ---- solving -------------------------------------------------------------------------
    def _solve(self, kind, **wanted):
        studies = [(sid, s) for sid, s in self.project.studies.items() if s.kind == kind]
        studies.sort(key=lambda pair: self.session.results_of(pair[0]) is None)
        project = self.project
        if studies:
            project = replace(project, settings=project.study_settings(studies[0][1]))
        if kind == "modal":
            settings = replace(project.settings, modes=max(6, project.settings.modes))
            project = replace(project, settings=settings)
        try:
            return reports.analyze(project, strict=True, **wanted)
        except ProjectError as exc:
            return Unsolved(exc)

    @cached_property
    def _static(self):
        return self._solve("static", static=True, modal=False, buckling=False)

    @cached_property
    def _modal(self):
        return self._solve("modal", static=False, modal=True, buckling=False)

    @property
    def static(self):
        """(StaticResults, the mesh). Raises Unsolved."""
        if isinstance(self._static, Unsolved):
            raise self._static
        return self._static.static, self._static.mesh

    @property
    def modal(self):
        """(ModalResults, the mesh). Raises Unsolved."""
        if isinstance(self._modal, Unsolved):
            raise self._modal
        return self._modal.modal, self._modal.mesh


def check(name, optional=False):
    """Make a check of ``function(context) -> (passed, detail)``."""

    def made(function):
        def run(context):
            value = None
            try:
                passed, detail, *rest = function(context)
                value = rest[0] if rest else None
            except Unsolved as exc:
                passed, detail = False, str(exc)
            except (ArithmeticError, ValueError, KeyError, IndexError):
                passed, detail = False, "The model couldn't be checked."
            return Check(name, None if passed is None else bool(passed), detail, optional, value)

        run.check_name = name
        return run

    return made


def grade(task, session, replies=None, folder=None, *, from_file=False):
    """The Grade of the model in ``session`` against ``task``'s checks. ``replies`` are
    Claude's messages, for a task that asks a question, and ``from_file`` says the project
    was read from a file, which holds no results to check."""
    context = Context(session, replies, folder, from_file)
    return Grade(tuple(run(context) for run in task.checks))


# ---- numbers ------------------------------------------------------------------------------
def number(value, digits=3):
    """``value`` to ``digits`` significant figures, without an exponent."""
    value = float(value)
    if not math.isfinite(value):
        return "no number"
    if abs(value) < 1e-9:  # round-off
        return "0"
    places = max(0, digits - 1 - math.floor(math.log10(abs(value))))
    text = f"{value:.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def within(value, expected, tolerance):
    return abs(value - expected) <= tolerance * abs(expected)


def percent(tolerance):
    return f"±{number(100 * tolerance)}%"


def _dimension(name, value, expected, tolerance):
    return (within(value, expected, tolerance),
            f"{name} {number(value, 4)} m; expected {number(expected)} m "
            f"{percent(tolerance)}.")


# ---- the shape of the model ---------------------------------------------------------------
def span(expected, tolerance=0.005):
    return check("span")(lambda c: _dimension("Span", c.span, expected, tolerance))


def height(expected, tolerance=0.005):
    return check("height")(lambda c: _dimension("Height", c.height, expected, tolerance))


def width(expected, tolerance=0.02):
    return check("width")(lambda c: _dimension("Width", c.width, expected, tolerance))


def flat(name, part=0.01):
    """The height or width is less than ``part`` of the span."""

    @check(name)
    def run(c):
        value = c.height if name == "height" else c.width
        return (c.span > 0 and value < part * c.span,
                f"{name.capitalize()} {number(value)} m; expected less than "
                f"{number(100 * part)}% of the span.")

    return run


# ---- supports -----------------------------------------------------------------------------
NEEDS = {"uz": ("uz",), "pinned": ("ux", "uy", "uz"),
         "fixed": ("ux", "uy", "uz", "rx", "ry", "rz")}
_HELD = {"uz": "holding uz", "pinned": "pinned", "fixed": "fixed"}


def _holding(c, fixity):
    """The supports that hold what ``fixity`` needs."""
    return [n for n in c.project.supports if n in c.points and set(NEEDS[fixity]) <= c.held(n)]


def _found(c, fixity):
    count = len(c.project.supports)
    return (f"{count} support{'' if count == 1 else 's'}, {len(_holding(c, fixity))} "
            f"{_HELD[fixity]}")


def end_supports(count, fixity):
    """``count`` supports (1 or 2), each at an end of the span, and at each end if two."""

    @check("supports")
    def run(c):
        supports = list(c.project.supports)
        ends = [c.end_of(n) for n in supports if n in c.points]
        passed = (len(supports) == count and len(_holding(c, fixity)) == count
                  and len(ends) == count and None not in ends and len(set(ends)) == count)
        where = "at the two ends" if count == 2 else "at one end"
        return passed, f"{_found(c, fixity)}; expected {count} {where}, each {_HELD[fixity]}."

    return run


def base_supports(count, fixity, positions=()):
    """``count`` supports at the lowest level, at ``positions`` (m along the span) if given."""

    @check("supports")
    def run(c):
        supports = list(c.project.supports)
        passed = (len(supports) == count and len(_holding(c, fixity)) == count
                  and all(c.lowest(n) for n in supports))
        if passed and positions:
            at = sorted(c.along(n) for n in supports)
            passed = all(abs(a - p) <= 0.01 * c.span
                         for a, p in zip(at, positions, strict=True))
        where = ""
        if positions:
            where = f" at {', '.join(number(p) for p in positions)} m along the span"
        return passed, (f"{_found(c, fixity)}; expected {count} at the lowest level{where}, "
                        f"each {_HELD[fixity]}.")

    return run


def bearing_supports(least):
    """At least ``least`` supports, all at the span's ends at the lowest level, holding uz."""

    @check("supports")
    def run(c):
        supports = list(c.project.supports)
        ends = [c.end_of(n) for n in supports if n in c.points]
        passed = (len(supports) >= least and len(_holding(c, "uz")) == len(supports)
                  and None not in ends and set(ends) == {0, 1}
                  and all(c.lowest(n) for n in supports))
        return passed, (f"{_found(c, 'uz')}; expected at least {least}, at both ends at the "
                        "lowest level, each holding uz.")

    return run


# ---- sections -----------------------------------------------------------------------------
def rectangle(b, h):
    return ("rectangle", {"b": b, "h": h})


def pipe(d, t):
    return ("pipe", {"d": d, "t": t})


def _matches(project, mid, expected):
    member = project.members[mid]
    section = project.sections[member.section]
    shape, sizes = expected
    if shape == "rectangle" and abs(member.roll % 180 - 90) < 0.5:
        # Turned a quarter, a b × h rectangle is the h × b one: the same section.
        sizes = {"b": sizes["h"], "h": sizes["b"]}
    return section.shape == shape and all(within(section.params[k], v, 0.01)
                                          for k, v in sizes.items())


def _described(expected):
    shape, sizes = expected
    return f"{shape} {' × '.join(number(1000 * v, 4) for v in sizes.values())} mm"


def sections(rule, expected, name="sections"):
    """Every member's section is ``rule(context, member)``'s, a (shape, sizes) in m, or any
    if it is None. ``expected`` says in words what was wanted."""

    @check(name)
    def run(c):
        wrong = 0
        for mid in c.project.members:
            wanted = rule(c, mid)
            wrong += wanted is not None and not _matches(c.project, mid, wanted)
        count = len(c.project.members)
        return (count and not wrong,
                f"{wrong} of {count} members have another section; expected {expected}.")

    return run


def all_sections(shape_sizes):
    return sections(lambda c, mid: shape_sizes, _described(shape_sizes))


def all_of_shape(shape):
    @check("sections")
    def run(c):
        wrong = sum(c.project.sections[m.section].shape != shape
                    for m in c.project.members.values())
        count = len(c.project.members)
        return count and not wrong, (f"{wrong} of {count} members aren't {shape} sections; "
                                     "expected every member to be one.")

    return run


def split_sections(vertical_ones, others):
    return sections(lambda c, mid: vertical_ones if c.vertical(mid) else others,
                    f"{_described(vertical_ones)} for members near vertical, "
                    f"{_described(others)} for the others")


# ---- loads and reactions ------------------------------------------------------------------
def vertical_load(expected_kn, tolerance, *others, horizontal=0.01):
    """The total vertical load is ``expected_kn`` downwards, or one of ``others``, and the
    total horizontal load below ``horizontal`` of it (not checked if None)."""
    wanted = (expected_kn, *others)

    @check("vertical load")
    def run(c):
        static, _ = c.static
        down = -float(static.applied[2]) / 1000
        sideways = float(np.hypot(*static.applied[:2])) / 1000
        passed = any(within(down, w, tolerance) for w in wanted)
        detail = (f"Total vertical load {number(down, 4)} kN downwards; expected "
                  f"{' or '.join(number(w, 4) for w in wanted)} kN {percent(tolerance)}")
        if horizontal is not None:
            passed = passed and sideways <= horizontal * expected_kn
            detail += f"; horizontal {number(sideways)} kN, expected none"
        return passed, detail + "."

    return run


@check("reactions balance")
def balance(c):
    static, _ = c.static
    applied = float(np.linalg.norm(static.applied))
    error = float(np.linalg.norm(static.applied + static.reaction_total))
    return (applied > 0 and error <= 0.005 * applied,
            f"Reactions differ from the loads by {number(error / 1000)} kN of "
            f"{number(applied / 1000, 4)} kN.")


def _reaction(static, nid):
    return np.asarray(static.reactions[nid], dtype=float) / 1000


def end_reactions(expected_kn, tolerance):
    """The vertical reactions at each end of the span add to ``expected_kn``."""

    @check("end reactions")
    def run(c):
        static, _ = c.static
        totals = [0.0, 0.0]
        for nid in c.project.supports:
            if nid in static.reactions and c.end_of(nid) is not None:
                totals[c.end_of(nid)] += float(_reaction(static, nid)[2])
        return (all(within(t, expected_kn, tolerance) for t in totals),
                f"Vertical reactions at the ends {number(totals[0], 4)} and "
                f"{number(totals[1], 4)} kN; expected {number(expected_kn, 4)} kN each "
                f"{percent(tolerance)}.")

    return run


# ---- results ------------------------------------------------------------------------------
def moment(expected_knm, tolerance):
    @check("largest moment")
    def run(c):
        static, _ = c.static
        largest = max(float(np.abs(d[key]).max())
                      for d in static.diagrams.values() for key in ("My", "Mz")) / 1000
        return (within(largest, expected_knm, tolerance),
                f"Largest moment {number(largest, 4)} kN m; expected "
                f"{number(expected_knm, 4)} kN m {percent(tolerance)}.")

    return run


def deflection(expected_of, tolerance=0.05):
    """The largest |uz| is ``expected_of(E)`` m, E being the first member's material's."""

    @check("deflection")
    def run(c):
        static, _ = c.static
        expected = expected_of(c.material().E)
        largest = max(abs(float(d[2])) for d in static.displacements.values())
        return (within(largest, expected, tolerance),
                f"Largest vertical movement {number(1000 * largest, 4)} mm; expected "
                f"{number(1000 * expected, 4)} mm {percent(tolerance)}.")

    return run


def axial(expected_of, tolerance, picked):
    """The largest |N| over the members ``picked(context, member)`` is ``expected_of
    (context)`` kN."""

    @check("chord force")
    def run(c):
        static, _ = c.static
        forces = [float(np.abs(d["N"]).max()) / 1000 for mid, d in static.diagrams.items()
                  if picked(c, mid)]
        expected = expected_of(c)
        largest = max(forces, default=0.0)
        return (within(largest, expected, tolerance),
                f"Largest axial force along the span {number(largest, 4)} kN; expected "
                f"{number(expected, 4)} kN {percent(tolerance)}.")

    return run


def current(kind):
    """The agent ran a study of ``kind``, and its results match the model."""

    @check(f"a current {kind} result", optional=True)
    def run(c):
        have = any(c.session.results_of(sid) is not None
                   for sid, study in c.project.studies.items() if study.kind == kind)
        if have:
            return True, f"A {kind} study's results are current."
        if c.from_file:
            return None, "Not checked: a project file holds no results."
        return False, f"No {kind} study has current results."

    return run

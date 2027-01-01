"""What AISC 360-22 asks of the analysis that the forces come from: the direct analysis method, of
chapter C.

The forces are those in the frame as it leans under its loads (C2.1). It has 0.8 of its stiffness,
as some of the steel yields before all of it does, and in a member under much compression still less
than that in bending: τb of it (C2.3). Its columns don't stand quite upright, for which a small part
of what they carry pushes the frame sideways: the notional loads of C2.2b. In return, columns buckle
over the lengths between their joints, with a K of 1 (C3).

flexus.fea.analyses.second_order makes such an analysis of the forces of an ordinary one. This says
how hard the loads push the frame in it, times(), what is left() of the stiffness of members that
yield in part, by what yields() them, which frames lean so far that they are slack ones,
slack_below(), and which notional loads go with each combination, notional().
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from .member import REDUCED, alpha, softened
from .section import effective, strengths

__all__ = ["LEAN", "SLACK", "Notional", "amplified", "askew", "every", "left", "notional",
           "slack_below", "times", "yields", "yields_all"]

#: Between its two lines, a frame that is square in plan is looked at every LOOK degrees. If an
#: ordinary analysis squeezes or pulls some beam over GAINS more there than along the lines, the
#: frame is pushed there too: along that one way if under MOSTLY of the beam's force comes of the
#: pushes, as in a column, and else every TURN degrees all round, as a frame that isn't square is.
LOOK, TURN, GAINS, MOSTLY = 7.5, 15, 0.005, 0.2
#: The part of what presses down at each level that pushes sideways there (C2-1): what columns do
#: that lean by 1 in 500.
LEAN = 0.002
#: A frame that leans more than this many times as far as one that nothing pushes further is a slack
#: one (C2.2b(d)).
SLACK = 1.7
#: The most of what makes a section yield that a member's stiffness goes down for. The formula has
#: none left once all of it yields, and the member's own check fails from 0.9 of that on.
MOST = 0.96
#: What is less than this part of a load is rounding.
ROUNDING = 1e-6


class Notional(NamedTuple):
    """The analyses that combinations of loads take, those of each combination one after another:
    ``of`` (analyses,) says which combination each is of, ``along`` (2, analyses) how much of the
    gravity load at each level pushes sideways in it, along X and along Y, and ``gravity`` (load
    cases, analyses) which of the load cases are gravity loads there."""

    of: np.ndarray
    along: np.ndarray
    gravity: np.ndarray


def times(design):
    """How many times as hard as they do the loads push the frame in its analysis: that of the loads
    themselves by LRFD, or of 1.6 times those of ASD (C2.1), on a frame with 0.8 of its
    stiffness."""
    return alpha(design) / REDUCED


def amplified(design, factors):
    """How many times as far as in an analysis of the frame as it was drawn it leans, where it takes
    ``factors`` times its loads for it to sway over (sway.Sway): inf if it can't stand."""
    with np.errstate(divide="ignore"):
        left = 1.0 - times(design) / np.asarray(factors, dtype=float)
        return np.where(left > 0, 1.0 / left, np.inf)


def slack_below(design):
    """How many times its loads a frame takes to sway over that leans SLACK times as far for being
    pushed on. One that takes fewer is a slack one."""
    return times(design) * SLACK / (SLACK - 1.0)


def yields(steel, design):
    """How much compression makes all of each section of ``steel`` yield, (sections,): Pns of
    C2.3(b), or in ASD what has to be safe 1.6 times over against that."""
    return yields_all(effective(steel, strengths(steel, design), steel.Fy)[0], steel.Fy, design)


def yields_all(A, Fy, design):
    """The same of a section of which nothing is known but its area ``A`` and its steel's ``Fy``,
    if none of its parts is slender."""
    return Fy * A / alpha(design)


def left(part):
    """How much of their stiffness in bending members have left, beside the 0.8 that all of them
    have, where they are under a compression that is the ``part`` of what yields() them: the τb of
    C2.3(b), 1 up to half of that. Members in tension have all of it."""
    return softened(np.minimum(part, MOST))


def every(lines):
    """The ways every LOOK degrees from the first of the two ``lines`` of a frame that is square in
    plan, (2, 2), round to the second and on: unit vectors (180 / LOOK, 2), those two among them."""
    turns = np.radians(np.arange(0, 180, LOOK))
    lines = np.asarray(lines, dtype=float)
    return np.round(np.outer(np.cos(turns), lines[0]) + np.outer(np.sin(turns), lines[1]), 12) + 0.0


def askew(ways, of, asked, least, count):
    """In which of the ``ways`` of every() beside its two lines a frame is to be pushed as well, for
    each of so many combinations, the ``count``: a list of (ways, 2). An ordinary analysis says
    where some beam is squeezed or pulled more than along either line, by over GAINS (C2.2b(b)).

    If MOSTLY of that beam's force or more comes of the pushes, it is a strut that holds the frame
    at a slant, or a brace of a frame that twists. As the frame leans, the way that is the worst
    for such a beam turns from where an ordinary analysis has it, so the frame is pushed every TURN
    degrees all round, as one that isn't square is. Else it is a column, such as a leg of a tower,
    and the frame is pushed along the way that squeezes it the most. What only bends a beam more
    between the lines doesn't count. That is a column that is bent about both of its axes, which
    the User Note has the two lines for.

    ``asked`` (beams, analyses) is how much an ordinary analysis pulls each beam in the analyses
    that notional() gives for all of the ways in a frame that isn't slack, as a strain, less than
    nothing where it squeezes one. ``of`` says which combination each is of, and ``least`` (beams,
    1) is what is worth looking at. A combination with sideways loads has one analysis, and no
    such ways."""
    found, square, step = [], len(ways) // 2, round(TURN / LOOK)
    around = np.delete(ways[::step], [0, square // step], axis=0)
    for k in range(count):
        some = np.flatnonzero(of == k)
        if len(some) != 2 * len(ways):
            found.append(ways[:0])
            continue
        sides = asked[:, some].reshape(len(asked), len(ways), 2)
        each = np.abs(sides).max(axis=2)
        most, worst = each.max(axis=1), each.argmax(axis=1)
        more = (most > (1 + GAINS) * each[:, [0, square]].max(axis=1)) & (most >= least[:, 0])
        pushed = np.abs(sides[np.arange(len(worst)), worst] @ [0.5, -0.5])  # of the pushes alone
        own = ways[sorted({*worst[more].tolist()} - {0, square})]
        found.append(around if (more & (pushed >= MOSTLY * most)).any() else own)
    return found


def _once(ways):
    """The same ``ways``, each once."""
    seen, found = set(), []
    for way in ways:
        key = tuple(np.round(way, 9).tolist())
        if key not in seen:
            seen.add(key)
            found.append(way)
    return found


def notional(applied, factors, slack, lines, more=None):
    """The Notional loads of combinations of load cases that come to ``applied`` (3, load cases)
    along X, Y and Z, in which those have the ``factors`` (load cases, combinations). ``slack``
    (combinations,) says under which of them the frame may lean more than SLACK times as far for
    being pushed on, or some of a member yields, and ``lines`` (lines, 2) are the ways in plan, unit
    vectors, in which it may be the weakest. ``more`` has further such ways for each combination,
    as askew() finds them, if there are any.

    The gravity loads of a combination are those of the load cases that press down on the frame as
    a whole there. One that lifts it, as wind on a roof does, takes nothing off them.

    Notional loads push where that does the most harm (C2.2b(b)). A combination without sideways
    loads takes an analysis for each way that they may push: along each of the ``lines``, to either
    side. In one with sideways loads they push the same way as those, which AISC has as enough for
    most buildings. They might be left out there in a frame that isn't slack (C2.2b(d)), and Flexus
    doesn't. One that is may be slack some other way than its sideways loads go, so there they push
    along each of the lines as well.

    A slack frame with two lines, which is square in plan, is pushed halfway between them too: one
    that is braced on two sides that meet twists, and is the weakest there."""
    total, down = applied @ factors, -applied[2][:, None] * factors
    gravity = down > ROUNDING * np.linalg.norm(applied, axis=0)[:, None] * np.abs(factors)
    sideways, down = np.hypot(total[0], total[1]), (down * gravity).sum(axis=0)
    lines = np.asarray(lines, dtype=float)
    each = [side * line for line in lines for side in (1, -1)]
    between = [] if len(lines) != 2 else [
        np.round(side * (lines[0] + turn * lines[1]) / math.sqrt(2), 12) + 0.0
        for turn in (1, -1) for side in (1, -1)]
    further = [[side * way for way in ways for side in (1, -1)]
               for ways in ([()] * factors.shape[1] if more is None else more)]
    of, along = [], []
    for k in range(factors.shape[1]):
        ways = _once(each + further[k] + between if slack[k] else each + further[k])
        if not down[k]:
            ways = [np.zeros(2)]
        elif sideways[k] > LEAN * down[k]:
            its = np.round(total[:2, k] / sideways[k], 9)
            every = _once(each + sum(further, []) + between) if slack[k] else []
            ways = [its, *(way for way in every if way @ its < 1 - ROUNDING)]
        of += [k] * len(ways)
        along += ways
    of = np.array(of, dtype=np.int64)
    return Notional(of, LEAN * np.array(along).reshape(-1, 2).T + 0.0, gravity[:, of])

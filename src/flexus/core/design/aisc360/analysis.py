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

#: Between its two lines, a frame that is square in plan is pushed as well where its analyses along
#: the lines say that some beam would be squeezed or pulled over GAINS more: the way that is the
#: worst for it, which is one of those every LOOK degrees.
LOOK, GAINS = 0.5, 0.005
#: How finely that way is taken. Where a beam is asked so many times what the pushes alone do to it,
#: or more, it is to the nearest so many degrees: so that being off by half of that costs the beam
#: no more than a quarter of a percent, and beams that want much the same way share one. Only where
#: under 0.4 % of what the pushes do is left is half a degree too coarse for that.
STEPS = ((5.0, 15.0), (0.86, 7.5), (0.095, 2.5), (0.0, 0.5))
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


def askew(lines, of, along, pulled, least, count):
    """Between the two ``lines`` of a frame that is square in plan, the ways in which it is to be
    pushed as well, for each of so many combinations, the ``count``: a list of (ways, 2), those of
    every() (C2.2b(b)).

    The frame has been worked out as it leans with its notional loads along either line, to either
    side. Those loads are small, so a push some other way does to a beam what those along the lines
    do, each for its part: at the angle t from the first line it pulls g + a cos t + b sin t, and
    g - a cos t - b sin t pushed the other way. So what the pushes do is the most where
    tan t = b / a. To one side it comes on top of the rest, g, and to the other it counts for what
    it has over g. Both count: gravity may pull a strut that the pushes squeeze, and only what
    they have over that pull squeezes it. A strut that holds the frame at a slant has its a and b
    alike, and a brace of a frame that twists gets its b as the frame turns, the more so the
    further it leans. Where either is over GAINS more than along both lines, the frame is pushed
    that way too, as finely as STEPS has it. What only bends a beam more between the lines doesn't
    count. That is a column that is bent about both of its axes, which the User Note has the two
    lines for.

    ``of`` (analyses,) says which combination each analysis is of and ``along`` (2, analyses) which
    way its notional loads push. ``pulled`` (beams, analyses) is how much each beam is pulled in
    it, as a strain: less than nothing where it is squeezed, and NaN where the frame doesn't stand.
    ``least`` (beams, 1) is what is worth looking at. A combination without all four of those
    analyses, as one with sideways loads in a frame that isn't slack, has no such ways. An analysis
    is along a line if notional() would leave out a push along that line as the same."""
    ways, found = every(lines), []
    sides = along.T @ np.asarray(lines, dtype=float).T / LEAN
    for k in range(count):
        some = np.flatnonzero(of == k)
        at = [some[side * sides[some, line] >= 1 - ROUNDING]
              for line in (0, 1) for side in (1, -1)]
        if not all(map(len, at)):
            found.append(ways[:0])
            continue
        one, back, two, other = (pulled[:, its[0]] for its in at)
        g, a, b = np.abs(one + back + two + other) / 4, (one - back) / 2, (two - other) / 2
        pushed, lined, nearest = np.hypot(a, b), np.maximum(np.abs(a), np.abs(b)), set()
        for rest in (g, -g):
            most = rest + pushed
            more = (most > (1 + GAINS) * np.maximum(rest + lined, 0.0)) & (most >= least[:, 0])
            step = np.select([most[more] >= times * pushed[more] for times, _ in STEPS],
                             [degrees for _, degrees in STEPS])
            turn = np.degrees(np.arctan2(b[more], a[more])) % 180
            nearest |= {*(np.rint(np.rint(turn / step) * step / LOOK).astype(int)
                          % len(ways)).tolist()}
        found.append(ways[sorted(nearest - {0, len(ways) // 2})])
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
            others = _once(each + further[k] + between) if slack[k] else []
            ways = [its, *(way for way in others if way @ its < 1 - ROUNDING)]
        of += [k] * len(ways)
        along += ways
    of = np.array(of, dtype=np.int64)
    return Notional(of, LEAN * np.array(along).reshape(-1, 2).T + 0.0, gravity[:, of])

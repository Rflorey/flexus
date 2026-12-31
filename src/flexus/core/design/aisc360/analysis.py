"""What AISC 360-22 asks of the analysis that the forces come from: the direct analysis method, of
chapter C.

The forces are those in the frame as it leans under its loads (C2.1). It has 0.8 of its stiffness,
as some of the steel yields before all of it does (C2.3), and columns that don't stand quite
upright, for which a small part of what they carry pushes the frame sideways: the notional loads
of C2.2b. In return, columns buckle over the lengths between their joints, with a K of 1 (C3).

flexus.fea.analyses.second_order makes such an analysis of the forces of an ordinary one. This says
how hard the loads push the frame in it, times(), and which notional loads go with each
combination, notional().
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from .member import REDUCED, alpha
from .section import effective, strengths

__all__ = ["HARD", "LEAN", "SOFTER", "Notional", "amplified", "notional", "times", "yielding"]

#: The part of what presses down at each level that pushes sideways there (C2-1): what columns do
#: that lean by 1 in 500.
LEAN = 0.002
#: The part that is added to it, in all the combinations, where a column is under so much
#: compression in one of them that τb would be less than 1, in place of that τb (C2.3(c)); and from
#: which part of what its section carries that is.
SOFTER, HARD = 0.001, 0.5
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


def yielding(steel, design, pressed):
    """Whether a compression ``pressed`` (members, combinations) is so much for the sections of
    ``steel``, a row to each member, that τb would be less than 1 (C2-2b)."""
    carried = steel.Fy * effective(steel, strengths(steel, design), steel.Fy)[0]
    return alpha(design) * pressed > HARD * np.reshape(carried, (-1, 1)) * (1 + 1e-9)


def notional(applied, factors, softer, planar=False):
    """The Notional loads of combinations of load cases that come to ``applied`` (3, load cases)
    along X, Y and Z, in which those have the ``factors`` (load cases, combinations), and that put
    some column under so much compression that it is ``softer`` (combinations,).

    The gravity loads of a combination are those of the load cases that press down on the frame as
    a whole there. One that lifts it, as wind on a roof does, takes nothing off them.

    A combination without sideways loads takes an analysis for each way that its notional loads may
    push: along X and along Y, to either side, or along X alone in a frame that is ``planar``. In
    one with sideways loads they push the same way as those. AISC lets them be left out there for a
    frame that doesn't lean much further for being pushed on (C2.2b(d)), and Flexus doesn't. What
    is softer counts for all the combinations as soon as it is so in one of them."""
    total, down = applied @ factors, -applied[2][:, None] * factors
    gravity = down > ROUNDING * np.linalg.norm(applied, axis=0)[:, None] * np.abs(factors)
    sideways, down = np.hypot(total[0], total[1]), (down * gravity).sum(axis=0)
    size = LEAN + (SOFTER if np.any(softer) else 0.0)
    of, along = [], []
    for k in range(factors.shape[1]):
        if not down[k]:
            ways = [(0.0, 0.0)]
        elif sideways[k] > LEAN * down[k]:
            ways = [total[:2, k] / sideways[k]]
        else:
            ways = [(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)][:2 if planar else 4]
        for way in ways:
            of.append(k)
            along.append(size * np.asarray(way))
    of = np.array(of, dtype=np.int64)
    return Notional(of, np.array(along).reshape(-1, 2).T, gravity[:, of])

"""How near a frame is to swaying over under its loads.

Loads that a frame carries down push it further over once it leans: it resists that with its
stiffness against leaning, and at some number of times the loads, αcr in EN 1993-1-1 (5.2.1), no
longer can. While that is large, an analysis of the frame as it was drawn, as every analysis here
is, has nearly all the moments. As it comes down, those that the lean adds grow.

The lowest buckling factor (buckling.py) isn't it, as that is mostly of a member that buckles
between its joints. In a sway the joints move: all of them, or those of a part of the frame, such
as one soft storey or the top chord of a bridge. So of the ways in which the frame can buckle, the
lowest counts in which a joint moves at least half as far as anything does.

There can be many that take less, a few for each slender member. So the joints alone are pushed
first, with each member bending as its ends bend it. The frame leans the way that what comes down
through its members leans it, along X, along Y and round about Z. Two pushes without any pattern go
with these, for a part that no lean of the whole frame starts, such as two chords that move apart.
Then what the loads do to the joints as they have moved pushes them on from there, and again, until
that changes little. Of all the ways to put these together, those that need the least load to go on
by themselves are the ways in which the joints go (the Rayleigh-Ritz method).

From there everything is pushed on: each node every way and round, and each member that is squeezed
or pulled by enough bends out between its ends as well. That matters: a member that is near to
buckling by itself is no help to the others any more, or pushes them further, and one that is pulled
hard stays straighter than its ends would bend it. So the factor is that of the frame's own
buckling, as an analysis with every member in many pieces has it.

What is pulled tight hides those ways for long, as it holds the frame back by far more than the
loads push it on. So where there is such a member, how far a push takes the frame goes by the
stiffness that it has left under the loads that sway its joints alone. That is next to none against
the ways in which it is about to go on by itself, so they come out first (a shift, as eigenvalue
solvers have it).

If no way counts, one that the joints go in alone is so mixed with a member's own buckling, at
nearly the same load, that neither of the two is a sway. Its factor stands then: how much the loads
soften the frame before that member is near to buckling, as under the loads themselves.

Loads come down through members that rise, and a joint where such a member ends is pushed sideways.
One where only level members meet isn't: a girder that bends sideways along with the beams on it is
no sway of the frame, but a floor without a deck. Up and down, a joint is pushed by all that acts on
it, as a flat roof gives way that way. A node in the middle of a straight member that is drawn in
pieces is no joint, for that member buckles by itself. With a hinge between two such pieces it is
one, and gives way to whatever pushes it, level or not.

All of this takes Z to be up. A frame that is drawn lying down, with Y up say, has its loads act
along Y, and no more than a chance sway is found in it. So the way in which the loads press the
frame onto its supports is found too.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

import numpy as np
import scipy.sparse as sp
from numpy.polynomial import legendre
from scipy.sparse.csgraph import connected_components

from ...core import linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["Sway", "solve_sway"]

#: The pushes without a pattern that go with the leans, and how many times the loads push the joints
#: on at the most, and then all of the frame.
OTHERS, PUSHES = 2, 12
#: Where something is pulled tight, the stiffness is that under a little more than the loads that
#: are thought to sway the frame, as none might be left under just those. Unless those that are
#: found are as NEAR to them as this part of them, it looks AGAIN, by the stiffness under what it
#: found, up to so many times.
BEYOND, NEAR, AGAIN = 1.001, 0.1, 6
#: Pushing on stops once no way that moves a joint has changed its factor by more than this part of
#: it: that of the joints alone, and that of all of the frame.
ROUGHLY, CLOSELY = 1e-2, 1e-3
#: A frame that takes more than this many times its loads to sway doesn't: by then its steel is
#: squeezed by as much as its own stiffness, and gives way for that.
NEVER = 1000
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9
#: Members whose directions differ by less than this are one straight member.
STRAIGHT = 1e-6
#: In a sway a joint moves at least the first part of how far anything does. A way in which none
#: moves by the second is of a member alone.
MOVES, STIRS = 0.5, 0.1
#: The ways in which the joints go alone that all of the frame starts from: the easiest FIRST of
#: those that take up to NEXT times as much as the sway. With the members bending out, the order may
#: change, and a sway take up to WIDER times as much as it did.
FIRST, NEXT, WIDER = 6, 2.0, 1.5
#: How many ways there are, about each of its axes, in which a member bends out between its ends:
#: so FEW, and so MANY where one is squeezed or pulled by more than HARD times what would buckle it
#: by itself, with pinned ends. That goes in many short waves, or bends close to its ends alone. One
#: with less than SLIGHT of that when the frame sways bends out too little to matter.
FEW, MANY, HARD, SLIGHT = 8, 24, 40, 0.1
#: The places along a member where to look how far it goes. They are unevenly far apart, so that in
#: no way in which it bends out all of them stay where they are.
PLACES = np.arange(1, 12) * 0.618034 % 1
#: The local dofs of the start of a beam, and so 6 more of its end, that make a hinge of it if they
#: are released: those by which it goes and turns sideways.
HINGED = 1, 2, 4, 5


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the times its loads that it takes
    (inf where they hold the frame upright, as tension does, or where it takes over NEVER times);
    the ids of the ``nodes`` that move the most, of the joints, None where none does; and which way
    each of those ``moves``, (combinations, 3). ``onto`` is the way, (3,), in which some combination
    presses the frame, or a part of it, onto its supports if that isn't down, None if none does."""

    factors: np.ndarray
    nodes: list
    moves: np.ndarray
    onto: np.ndarray | None = None

    @property
    def lowest(self):
        """The place of the combination with the lowest factor: the first, of some with the same."""
        return int((self.factors <= self.factors.min() * (1 + 1e-9)).argmax())


def solve_sway(drawn, factors):
    """The Sway of the frame ``drawn``, a Drawn, in each of the combinations in ``factors`` (a row
    to a load case, a column to a combination)."""
    return _Leaning(drawn).sway(np.asarray(factors, dtype=float))


def _shapes(places):
    """How far a straight member of length 1 goes at the ``places`` along it, and its slope there,
    (4 + MANY, places) each: as its start goes by 1, as it turns by 1, as its end does each, and as
    it bends out between them in each of its bows. Those bend it as the Legendre polynomials from
    the second on, so that none of them does any work with another, or with what the ends do."""
    s = np.asarray(places, dtype=float)
    of = legendre.legvander(2 * s - 1, MANY + 3).T
    n = np.arange(2, MANY + 2)
    m = n[:, None]
    slopes = (of[n + 1] - of[n - 1]) / (2 * (2 * m + 1))
    shapes = ((of[n + 2] - of[n]) / (2 * m + 3) - (of[n] - of[n - 2]) / (2 * m - 1)) / (
        4 * (2 * m + 1))
    return (np.vstack([1 - 3 * s**2 + 2 * s**3, s * (1 - s)**2, 3 * s**2 - 2 * s**3,
                       s**2 * (s - 1), shapes]),
            np.vstack([6 * s**2 - 6 * s, 1 - 4 * s + 3 * s**2, 6 * s - 6 * s**2,
                       3 * s**2 - 2 * s, slopes]))


def _squeezing():
    """What a member of length 1 that is squeezed by 1 is pushed further by as it goes in the shapes
    of _shapes(), (4 + MANY, 4 + MANY), and what is added to that if it is squeezed by 1 more at its
    end than at its start."""
    at, part = legendre.leggauss(MANY + 3)
    at, part = (at + 1) / 2, part / 2
    slopes = _shapes(at)[1]
    return (slopes * part) @ slopes.T, (slopes * part * (at - 0.5)) @ slopes.T


EVEN, UNEVEN = _squeezing()
GOES = _shapes(PLACES)[0]
#: How stiff a member of length 1 with E I = 1 is against each of the ways in which it bends out.
STIFF = 1 / (2 * np.arange(2, MANY + 2) + 1)
#: The local dofs by which a member goes sideways as it bends about its y, and about its z, each
#: with the sign that its turns have.
BENDING = (-1, (2, 4, 8, 10)), (1, (1, 5, 7, 11))


def _only_squeezed(squeezed, more):
    """By how much beams are squeezed, and by how much more at their ends, that are ``squeezed`` and
    ``more`` so, as if nothing pulled them. One that is pulled at one end alone counts as squeezed
    by as much all along as at the other."""
    all_along = squeezed >= np.abs(more) / 2
    return (np.where(all_along, squeezed, np.maximum(squeezed + np.abs(more) / 2, 0.0)),
            np.where(all_along, more, 0.0))


class _Leaning:
    """A frame, ``drawn``, that leans under what it carries."""

    def __init__(self, drawn):
        self.drawn, self.lengths = drawn, drawn.cases.lengths
        self.ends = assembly.released_ends(drawn.model, drawn.planar)
        #: How the ends of each beam move, in its own axes, as its nodes do: a released end goes to
        #: where its beam is in equilibrium.
        self.moves = np.array([
            element.transformation(R) if (own := self.ends.moves.get(beam.id)) is None
            else own[:, :12] for beam, R in zip(drawn.beams, drawn.ways, strict=True)])
        self.EI = np.array([[beam.material.E * beam.section.Iy, beam.material.E * beam.section.Iz]
                            for beam in drawn.beams])
        self.twist = np.array([(beam.section.Iy + beam.section.Iz) / beam.section.A
                               for beam in drawn.beams])
        rises, between = self._steepest()
        #: The joints, those that a sway pushes sideways, and by how much of what acts on them the
        #: nodes are pushed: the joints alone, and then every node.
        self.joints, self._aside = ~between, rises
        weight = np.ones((len(rises), 6))
        weight[:, :2] = rises[:, None]
        self._every = np.where(drawn.free, weight.ravel(), 0.0)[:, None]
        weight[:, 3:] = weight[between] = 0.0
        self._alone = np.where(drawn.free, weight.ravel(), 0.0)[:, None]

    def _steepest(self):
        """Which nodes a member that rises runs to, and which are between the pieces of one straight
        member, with nothing else there. One with a hinge between them isn't among those, and gives
        way to what pushes it even where the pieces are level, so it is among the others."""
        drawn = self.drawn
        count = len(drawn.ids)
        first, sides = np.zeros((count, 3)), np.zeros((count, 2), dtype=bool)
        rises, bent, hinged = np.zeros((3, count), dtype=bool)
        for end in (0, 6):
            for node, along, beam in zip(drawn.dofs[:, end] // 6, drawn.along, drawn.beams,
                                         strict=True):
                rises[node] |= along[2]**2 > STRAIGHT
                away = -along if end else along
                if not sides[node].any():
                    first[node] = away
                same = first[node] @ away
                bent[node] |= abs(same) < 1 - STRAIGHT
                sides[node, int(same > 0)] = True
                hinged[node] |= any(dof - end in HINGED for dof in beam.releases)
        between = sides.all(axis=1) & ~bent
        return rises | between & hinged, between & ~hinged

    # ---- the way in which each combination sways it ------------------------------------------

    def sway(self, factors):
        """The Sway of each combination."""
        found = [self._swaying(column) for column in factors.T]
        return Sway(np.array([its.factor for its in found]),
                    [None if its.node is None else self.drawn.ids[its.node] for its in found],
                    np.array([its.way for its in found]).reshape(-1, 3), self._onto(factors))

    def _swaying(self, factors):
        """The _Found of one combination."""
        squeezed, more = -self.drawn.cases.axial @ factors, self.drawn.more @ factors
        moving, leans = _Moving(self, squeezed, more), self.drawn.leans @ factors
        ways = _Ways(moving)
        others = np.random.default_rng(0).standard_normal((len(leans), OTHERS))
        begin = np.hstack([leans, others]) * self._alone
        on, under = ways.push(begin), NEVER
        start = on.shape[1]
        if moving.tight(ways.factors[0] if len(ways.factors) else NEVER):
            # As if what is pulled didn't hold the frame back, it sways the sooner for it, and in
            # nearly the same way.
            loose = _Moving(self, *_only_squeezed(squeezed, more))
            its = _Ways(loose)
            under = self._settled(
                loose, its, its.push(begin), self._alone, NEVER, ROUGHLY).factor
            on = moving.pushed(its.mixed(self._easiest(its.factors, under)))
            alone = self._looked(moving, ways, on, self._alone, under, NEVER, ROUGHLY)
        else:
            alone = self._settled(moving, ways, on, self._alone, NEVER, ROUGHLY)

        upto = alone.factor if alone.node is not None else NEVER
        moving.bend(upto)
        ways.widen()
        every = np.vstack([self._every, np.ones((moving.size - len(leans), 1))])
        begin = ways.mixed(self._easiest(ways.factors, upto))
        if moving.both or not begin.shape[1]:
            begin = np.hstack([begin, ways.first(start)])
        push = moving.pushed(begin)
        elsewhere = np.abs(leans * (self._every - self._alone)).max(initial=0.0)
        if elsewhere > ROUNDING * np.abs(leans).max(initial=0.0):
            # Some of the load comes in at a node that is no joint, which nothing has pushed yet.
            push = np.hstack([push, np.vstack([
                leans, np.zeros((moving.size - len(leans), leans.shape[1]))])])
        found = self._looked(moving, ways, push, every, min(upto, under) if alone.node is None
                             else upto, min(WIDER * upto, NEVER), CLOSELY)
        if found.node is None or found.factor > alone.factor:
            found = found._replace(factor=alone.factor) if found.node is not None else alone
        return found if found.factor <= NEVER else _Found()

    def _looked(self, moving, ways, push, weight, under, upto, close):
        """The _Found of _settled() from ``push``, how the loads push the frame on in some shapes.
        A push moves it by the stiffness under ``under`` times the loads where something is pulled
        tight, and as long as what is found isn't near to that, by that under so many. From too far
        off it comes on by so little a push that it seems to have settled."""
        for _ in range(AGAIN):
            moving.carry(under)
            found = self._settled(moving, ways, ways.push(push * weight), weight, upto, close)
            if (found.node is None or abs(found.factor - under) <= NEAR * under
                    or not moving.tight(max(found.factor, under))):
                break
            under = found.factor
            push = moving.pushed(ways.mixed(self._easiest(ways.factors, under)))
        return found

    @staticmethod
    def _easiest(factors, upto):
        """The places of the ways that all of the frame starts from, of those with ``factors``,
        where the joints alone sway at ``upto`` times the loads: that one, and the easiest."""
        low = np.flatnonzero(factors <= NEXT * upto)
        this = np.abs(factors[low] - upto) <= ROUNDING * upto
        return np.sort(low[np.argsort(~this, kind="stable")][:FIRST])

    def _settled(self, moving, ways, on, weight, upto, close):
        """The _Found once pushing the frame on, by ``weight`` of what the loads do to it, changes
        the factor of no way that moves a joint by more than this part of it, ``close``. As long as
        there is no such way it goes on: where most of a structure hangs, the small part that stands
        shows late. ``on`` is what the loads do to the shapes that were added last, and ``upto`` the
        times the loads up to which to look."""
        found = self._first(moving, ways, upto)
        for _ in range(PUSHES):
            before, on = found, ways.push(on * weight)
            if not on.shape[1]:
                break  # it has moved in every way that it can
            found = self._first(moving, ways, upto)
            if 0 < len(found.stirring) == len(before.stirring) and (
                    np.abs(found.stirring - before.stirring) <= close * found.stirring).all():
                break
        return found

    def _first(self, moving, ways, upto):
        """The _Found of the first of the ``ways`` that is a sway, of those up to ``upto`` times the
        loads."""
        low, stirring = np.count_nonzero(ways.factors <= upto), []
        for start, stop in pairwise([0, *range(1, low, 8), low] if low else []):
            some = np.arange(start, stop)  # most often the very first is one
            shapes = ways.mixed(some)
            x, y, z = shapes[:len(self.drawn.free)].reshape(-1, 6, len(some)).transpose(1, 0, 2)[:3]
            far = np.sqrt(self._aside[:, None] * (x**2 + y**2) + z**2) * self.joints[:, None]
            part = far.max(axis=0) / np.maximum(moving.furthest(shapes), np.finfo(float).tiny)
            for k in range(len(some)):
                if part[k] >= STIRS:
                    stirring.append(ways.factors[some[k]])
                if part[k] >= MOVES:
                    node = int((far[:, k] >= far[:, k].max() * (1 - 1e-3)).argmax())
                    way = np.array([x[node, k], y[node, k], z[node, k]])
                    return _Found(float(ways.factors[some[k]]), node, way / np.linalg.norm(way),
                                  np.array(stirring))
        return _Found(stirring=np.array(stirring))

    # ---- which way the loads press it onto its supports --------------------------------------

    def _onto(self, factors):
        """Which way some combination presses the frame, or a part of it that nothing connects with
        the rest, onto its supports if that isn't down, (3,): the first such, or None. That is so
        where the loads act more sideways than down, and the supports are in the last third of
        the part that way, along the level. In a frame that stands and the wind blows on, they are
        to both sides of the middle."""
        drawn = self.drawn
        ends, count = drawn.dofs[:, ::6] // 6, len(drawn.ids)
        _, of = connected_components(sp.coo_matrix(
            (np.ones(len(ends)), ends.T), shape=(count, count)), directed=False)
        at = np.array([drawn.model.nodes[n] for n in drawn.ids], dtype=float)
        back = drawn.cases.reactions.reshape(count, 6, -1)[:, :3] @ factors
        for part in range(of.max() + 1):
            here, by = at[of == part], back[of == part]
            size = np.linalg.svd(here - here.mean(axis=0), compute_uv=False)
            if len(size) < 2 or size[1] <= STRAIGHT * size[0]:
                continue  # it is all along one line
            pressed = -by.sum(axis=0)
            force = np.hypot(pressed[0], pressed[1])
            level = force > np.maximum(np.abs(pressed[2]), ROUNDING * np.abs(by).sum(axis=(0, 1)))
            for k in np.flatnonzero(level):
                way = np.array([pressed[0, k], pressed[1, k], 0.0]) / force[k]
                far = here @ way
                feet = far[np.abs(by[:, :, k]).max(axis=1) > ROUNDING * force[k]]
                deep = far.max() - far.min()
                if deep > STRAIGHT * size[0] and feet.mean() > far.max() - deep / 3:
                    return way
        return None


class _Found(NamedTuple):
    """A way in which a frame sways: at ``factor`` times its loads, with the place of the ``node``
    that moves the most, of the joints, None if there is no such way, and which ``way`` that goes.
    ``stirring`` are the factors of the ways up to there that move a joint at all."""

    factor: float = np.inf
    node: int | None = None
    way: np.ndarray = np.zeros(3)
    stirring: np.ndarray = np.zeros(0)


class _Moving:
    """How one combination of the loads on a frame, ``leaning``, pushes it on as it moves. It has
    each beam ``squeezed`` by so much, on average, and by so much ``more`` at its end than at its
    start.

    What moves are the dofs of the nodes, and from bend() on, after those, what some beams do by
    themselves: for each, how far its released ends go from where its beam is in equilibrium, and
    how far it bends out in each of its bows, about its y and about its z. How far a push moves them
    goes by the stiffness of the frame as it was drawn, and from carry() on, where some beam is
    pulled tight, by what is left of that under so many times the loads."""

    def __init__(self, leaning, squeezed, more):
        self._leaning, self._drawn = leaning, leaning.drawn
        self._squeezed, self._more = squeezed, more
        moves = leaning.moves
        self._pushes = np.swapaxes(moves, 1, 2) @ self._squeezing(slice(None), 0) @ moves
        self.bend(0.0)

    def _squeezing(self, rows, bows):
        """The forces with which the beams in ``rows`` push themselves further as their ends move,
        in their own axes, and as they bend out in each of so many ``bows`` about their y, and
        about their z: (rows, 12 + 2 bows, 12 + 2 bows)."""
        leaning = self._leaning
        L, by, more = leaning.lengths[rows], self._squeezed[rows], self._more[rows]
        found = np.zeros((len(L), 12 + 2 * bows, 12 + 2 * bows))
        twist = by * leaning.twist[rows] / L
        found[:, 3, 3] = found[:, 9, 9] = twist
        found[:, 3, 9] = found[:, 9, 3] = -twist
        for axis, (turned, dofs) in enumerate(BENDING):
            dofs = [*dofs, *range(12 + axis * bows, 12 + (axis + 1) * bows)]
            size = np.ones((len(L), len(dofs)))
            size[:, [1, 3]] = turned * L[:, None]
            some = slice(4 + bows)
            both = ((by / L)[:, None, None] * EVEN[some, some]
                    + (more / L)[:, None, None] * UNEVEN[some, some])
            found[np.ix_(range(len(L)), dofs, dofs)] = size[:, :, None] * both * size[:, None]
        return found

    def bend(self, upto):
        """Lets each beam bend out by itself that is squeezed, or pulled, enough for that to matter
        at ``upto`` times the loads."""
        leaning, drawn = self._leaning, self._drawn
        euler, more = np.pi**2 * leaning.EI.min(axis=1) / leaning.lengths**2, abs(self._more) / 2
        by = (np.abs(self._squeezed) + more) / euler * upto
        rows = self._rows = np.flatnonzero(by > SLIGHT)
        bows = self._bows = MANY if by.max() > HARD else FEW
        self._pulled, self._under = ((more - self._squeezed) / euler).max(), 0.0
        #: Whether one of them is pulled at one end and squeezed at the other. The joints of such a
        #: member may have no way to go before it bends out, though the loads can push it over.
        self.both = bool((np.abs(self._more[rows]) / 2 > np.abs(self._squeezed[rows])).any())
        released = [leaning.ends.first.get(drawn.beams[row].id) for row in rows]
        turns = [0 if first is None else leaning.ends.moves[drawn.beams[row].id].shape[1] - 12
                 for row, first in zip(rows, released, strict=True)]
        ends = max(turns, default=0)
        self._own = own = ends + 2 * bows
        self._released = np.zeros((len(rows), 12, ends))
        self._stiff, self._soft = np.zeros((2, len(rows), own, own))
        for at, (row, first, count) in enumerate(zip(rows, released, turns, strict=True)):
            if count:
                some = slice(first, first + count)
                self._released[at, :, :count] = leaning.ends.moves[drawn.beams[row].id][:, 12:]
                stiff = leaning.ends.stiffness[some, some].toarray()
                self._stiff[at, :count, :count] = stiff
                self._soft[at, :count, :count] = np.linalg.inv(stiff)
        stiff = leaning.EI[rows] / leaning.lengths[rows, None]**3
        places = np.arange(ends, own)
        self._stiff[:, places, places] = np.repeat(stiff, bows, axis=1) * np.tile(STIFF[:bows], 2)
        if drawn.planar:  # it stays in the plane, whichever way it is turned about its own line
            both = drawn.ways[rows][:, [1, 2], 1] * [1, -1]
            soft = both[:, :, None] * both[:, None] / (both**2 * stiff).sum(axis=1)[:, None, None]
        else:
            soft = np.eye(2) / stiff[:, None]
        self._soft[:, ends:, ends:] = (
            soft[:, :, None, :, None] * np.diag(1 / STIFF[:bows])[:, None]
        ).reshape(len(rows), 2 * bows, 2 * bows)
        # Of its own movements, the ends' are of the ends, and the others stand by themselves.
        moves = np.zeros((len(rows), 12 + 2 * bows, own))
        moves[:, :12, :ends] = self._released
        moves[:, 12:, ends:] = np.eye(2 * bows)
        pushes = self._squeezing(rows, bows) @ moves
        self._with_nodes = np.swapaxes(leaning.moves[rows], 1, 2) @ pushes[:, :12]
        self._alone = np.swapaxes(moves, 1, 2) @ pushes
        self.size = len(drawn.free) + len(rows) * own

    def tight(self, times):
        """Whether so many ``times`` the loads pull some beam by more than would buckle it if they
        squeezed it."""
        return times * self._pulled > 1

    def carry(self, times):
        """From here on a push moves the frame by the stiffness that it has under so many ``times``
        the loads, if those pull some beam tight. What the beams do by themselves is worked out beam
        by beam, so that only the nodes are left to solve for."""
        drawn = self._drawn
        times = self._under = BEYOND * times if times < NEVER and self.tight(times) else 0.0
        if not times:
            return
        turned = np.swapaxes(self._with_nodes, 1, 2)
        self._give = np.linalg.solve(
            np.eye(self._own) - times * self._soft @ self._alone, self._soft)
        less = times * self._pushes
        less[self._rows] += times**2 * self._with_nodes @ self._give @ turned
        size = len(drawn.free)
        less = sp.coo_matrix((less.ravel(), (np.repeat(drawn.dofs, 12, axis=1).ravel(),
                                             np.tile(drawn.dofs, 12).ravel())), shape=(size, size))
        self._factors = linalg.symmetric_factors(
            (drawn.K - less.tocsr())[drawn.free][:, drawn.free])

    def _parts(self, moved):
        """What ``moved`` (unknowns, ways) has of the nodes, and of the beams that bend out."""
        nodes = len(self._drawn.free)
        return moved[:nodes], moved[nodes:].reshape(len(self._rows), self._own, moved.shape[1])

    def settled(self, push):
        """How far each column of ``push``, the forces on the unknowns, moves them, and the forces
        that hold the frame there, as it was drawn."""
        nodes, own = self._parts(push)
        if not self._under:
            moved = self._drawn.settled(nodes)
            if len(self._rows):
                own = self._soft @ own
                moved = np.vstack([moved, own.reshape(self.size - len(nodes), -1)])
            return moved, push
        drawn, own = self._drawn, self._give @ own
        by = np.zeros((len(drawn.beams), 12, nodes.shape[1]))
        by[self._rows] = self._under * self._with_nodes @ own
        moved = np.zeros(nodes.shape)
        moved[drawn.free] = self._factors.solve((nodes + drawn.on_nodes(by))[drawn.free])
        own += self._under * self._give @ (
            np.swapaxes(self._with_nodes, 1, 2) @ moved[drawn.dofs[self._rows]])
        moved, held = (np.vstack([at_nodes, its.reshape(self.size - len(nodes), push.shape[1])])
                       for at_nodes, its in ((moved, own), (drawn.K @ moved, self._stiff @ own)))
        return moved, held

    def pushed(self, moved):
        """The forces with which the loads push the frame on where it has ``moved``."""
        nodes, own = self._parts(moved)
        ends = nodes[self._drawn.dofs]
        by = self._pushes @ ends
        if not len(self._rows):
            return self._drawn.on_nodes(by)
        by[self._rows] += self._with_nodes @ own
        inner = np.swapaxes(self._with_nodes, 1, 2) @ ends[self._rows] + self._alone @ own
        return np.vstack([self._drawn.on_nodes(by), inner.reshape(self.size - len(nodes), -1)])

    def furthest(self, moved):
        """How far the point of the frame goes that goes the furthest, in each column of ``moved``:
        a node, or one of PLACES along a beam. Where a beam twists, its line stays where it is, so
        its section counts there: a point of that as far out as its radius of gyration."""
        nodes, own = self._parts(moved)
        ends = self._leaning.moves @ nodes[self._drawn.dofs]
        if len(self._rows):
            count = self._released.shape[2]
            ends[self._rows] += self._released @ own[:, :count]
        far = np.multiply.outer(1 - PLACES, ends[:, 0]) + np.multiply.outer(PLACES, ends[:, 6])
        far = far**2
        for axis, (turned, dofs) in enumerate(BENDING):
            its = ends[:, dofs]
            its[:, [1, 3]] *= turned * self._leaning.lengths[:, None, None]
            goes = np.tensordot(GOES[:4], its, axes=(0, 1))
            if len(self._rows):
                bows = own[:, count + axis * self._bows:count + (axis + 1) * self._bows]
                goes[:, self._rows] += np.tensordot(GOES[4:4 + self._bows], bows, axes=(0, 1))
            far += goes**2
        nodes = nodes.reshape(len(nodes) // 6, 6, -1)[:, :3]
        twists = self._leaning.twist[:, None] * np.maximum(ends[:, 3]**2, ends[:, 9]**2)
        return np.sqrt(np.maximum.reduce([
            far.max(axis=(0, 1)), twists.max(axis=0), (nodes**2).sum(axis=1).max(axis=0)]))


class _Ways:
    """Shapes in which a frame moves, ``moving``, and the ways to put them together so that the
    loads hold it there, at ``factors`` times what they are, the lowest first."""

    def __init__(self, moving):
        self._moving = moving
        #: The shapes, a column each, and the forces that hold the frame in each. Those of one do a
        #: work of 1 in that shape, and none in another.
        self._shapes = self._forces = np.zeros((moving.size, 0))
        self._work = np.zeros((0, 0))
        self.factors, self._mixes = np.zeros(0), np.zeros((0, 0))

    def widen(self):
        """Goes on with what else can move by now, which is still in the shapes so far."""
        more = np.zeros((self._moving.size - len(self._shapes), self._shapes.shape[1]))
        self._shapes, self._forces = (np.vstack([these, more])
                                      for these in (self._shapes, self._forces))

    def mixed(self, some):
        """The shapes of the ways at the places ``some``, a column each."""
        return self._shapes @ self._mixes[:, some]

    def first(self, count):
        """The first ``count`` of the shapes, a column each."""
        return self._shapes[:, :count]

    def push(self, forces):
        """Adds the shapes in which the columns of ``forces`` move the frame, as far as they are
        new, and gives the forces with which the loads push it on in those."""
        moved, forces = self._moving.settled(forces)
        size = np.sqrt(np.maximum(np.einsum("dw,dw->w", moved, forces), 0.0))
        some = size > ROUNDING * size.max(initial=0.0)
        moved, forces = (these[:, some] / size[some] for these in (moved, forces))
        for _ in range(2):  # the first time leaves some rounding of those that there are
            old = self._forces.T @ moved
            moved, forces = moved - self._shapes @ old, forces - self._forces @ old
        work = moved.T @ forces
        size, mixes = np.linalg.eigh((work + work.T) / 2)
        some = size > ROUNDING
        mixes = mixes[:, some] / np.sqrt(size[some])
        moved, forces = moved @ mixes, forces @ mixes
        on = self._moving.pushed(moved)
        old, new = self._shapes.T @ on, moved.T @ on
        self._work = np.block([[self._work, old], [old.T, (new + new.T) / 2]])
        self._shapes = np.hstack([self._shapes, moved])
        self._forces = np.hstack([self._forces, forces])
        parts, mixes = np.linalg.eigh(self._work)
        up = np.flatnonzero(parts > ROUNDING * np.abs(parts).max(initial=0.0))[::-1]
        self.factors, self._mixes = 1 / parts[up], mixes[:, up]
        return on

"""A frame whose loads squeeze its members: the stiffness that it has left under so many times them.

The more a member is squeezed, the less it takes to bend it, and the more it pushes its ends on once
it leans; the more it is pulled, the other way round. Between its ends it bends out into other
shapes than the cubic of its element, and here it does so in some bows as well. What those do, and a
released end, is worked out beam by beam, so that only the nodes are left to solve for.

A slender member can buckle by itself, between two joints of the frame, long before the frame does.
There can be many such, and each has a check of its own for that. To see what the frame does
whatever they do, they can be held here: then a member bends out by no more than it does at OWN of
what buckles it by itself, with pinned ends. What squeezes it beyond that only pushes its ends on,
as it does those of a straight bar that leans. No frame gives way then but as its joints move.

A joint can be pushed any way. But where no member rises from it, or comes up to it, it is pushed up
and down alone: girders that bend sideways along with the beams across them, or that go on past the
columns, are no sway of the frame, but a floor without a deck. So sideways a girder that goes
straight on through such joints is one member, from one column to the next. Where members are held
and one ends at such a joint, with nothing but level beams to hold it there, what squeezes it
doesn't count as it goes sideways. What such floors do is asked for apart, of all the joints, with
those pushed every way too. In a part of the frame that nothing connects with the rest, and where no
member rises at all, they all are: it may be drawn lying down.

A node in the middle of a straight member that is drawn in pieces is no joint. With a hinge between
two such pieces it is one, and is pushed every way, level or not.
"""

from __future__ import annotations

from functools import cached_property

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
from numpy.polynomial import legendre
from scipy.sparse.csgraph import connected_components

from ...core import jobs, linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["Frame", "Joints", "Loaded", "Loads"]

#: A member that is held bends out by no more than it does at this part of what buckles it by
#: itself.
OWN = 0.9
#: Members whose directions differ by less than this are one straight member.
STRAIGHT = 1e-6
#: Less than this part of the largest force is nothing but rounding.
ROUNDING = 1e-9
#: In how many bows a member bends out between its ends, about each of its axes, if it is squeezed
#: by up to so many times what buckles it by itself, with pinned ends: the harder that is, the more
#: and the shorter are its waves. One that is pulled bends close to its ends alone, and takes no
#: more than the second. One with less than SLIGHT of that bends out too little to matter.
BOWS, SLIGHT = ((16, 8), (160, 24), (np.inf, 64)), 0.02
FEW, MANY = BOWS[0][1], BOWS[-1][1]
#: How many half waves say what buckles a member by itself whose force changes along it.
WAVES = 8
#: The local dofs of the start of a beam, and so 6 more of its end, that make a hinge of it if they
#: are released: those by which it goes and turns sideways.
HINGED = 1, 2, 4, 5


def _squeezing():
    """What a member of length 1 that is squeezed by 1 is pushed further by as it goes sideways, (4
    + MANY, 4 + MANY), and what is added to that if it is squeezed by 1 more at its end than at its
    start. It goes as its start goes by 1, as that turns by 1, as its end does each, and as it bends
    out between them in each of its bows. Those bend it as the Legendre polynomials from the second
    on, so that none of them does any work with another, or with what the ends do."""
    at, part = legendre.leggauss(MANY + 3)
    s, part = (at + 1) / 2, part / 2
    of = legendre.legvander(at, MANY + 2).T
    n = np.arange(2, MANY + 2)
    slopes = np.vstack([6 * s**2 - 6 * s, 1 - 4 * s + 3 * s**2, 6 * s - 6 * s**2, 3 * s**2 - 2 * s,
                        (of[n + 1] - of[n - 1]) / (2 * (2 * n[:, None] + 1))])
    return (slopes * part) @ slopes.T, (slopes * part * (s - 0.5)) @ slopes.T


EVEN, UNEVEN = _squeezing()
#: How stiff a member of length 1 with E I = 1 is against each of the ways in which it bends out,
#: and as its ends go and turn.
STIFF = 1 / (2 * np.arange(2, MANY + 2) + 1)
ENDS = np.array([[12, 6, -12, 6], [6, 4, -6, 2], [-12, -6, 12, -6], [6, 2, -6, 4]], dtype=float)
#: The local dofs by which a member goes sideways as it bends about its y, and about its z, each
#: with the sign that its turns have; and which of its axes it goes along.
BENDING = (-1, (2, 4, 8, 10)), (1, (1, 5, 7, 11))
ALONG = 2, 1


def _waves():
    """What a member with pinned ends that is squeezed by none on average, and by 1 more at its end
    than at its start, is pushed further by as it bends out in some half waves, each as stiff as the
    first is as it buckles under 1: (WAVES, WAVES)."""
    n = np.arange(1, WAVES + 1)
    odd = (n[:, None] + n) % 2 == 1
    apart = np.where(odd, n[:, None] - n, 1)
    return np.where(odd, -2 / np.pi**2 * (1 / apart**2 + 1 / (n[:, None] + n)**2), 0.0) / (
        n[:, None] * n)


UNEVEN_WAVES = _waves()
EVEN_WAVES = np.diag(1 / np.arange(1, WAVES + 1)**2)


class Joints:
    """The joints of the frame ``drawn``, a Drawn, as forces push them: by the dofs ``pushed``,
    (dofs,)."""

    def __init__(self, drawn, pushed):
        self.drawn, self.pushed = drawn, pushed

    @cached_property
    def _held(self):
        """The stiffness between the dofs that are pushed and all else that moves, and the factors
        of that of all else."""
        jobs.check()
        K, on, rest = self.drawn.K, self.pushed, self.drawn.free & ~self.pushed
        return (K[on][:, on], K[on][:, rest], K[rest][:, on],
                linalg.Factors(K[rest][:, rest]) if rest.any() else None)

    def holding(self, moved):
        """The forces on the joints that hold the frame, as it was drawn, where those have
        ``moved``, (pushed, …)."""
        on, across, back, factors = self._held
        held = on @ moved
        return held if factors is None else held - across @ factors.solve(back @ moved)


class Frame:
    """The frame ``drawn``, a Drawn: its ``joints`` as a sway moves them, a Joints; all of them, as
    its ``floors`` can too, or None if that is the same; and which of its beams are one member as it
    bends about its y, and about its z."""

    def __init__(self, drawn):
        self.drawn, self.lengths = drawn, drawn.cases.lengths
        self.ends = assembly.released_ends(drawn.model, drawn.planar)
        self.released = np.array([beam.id in self.ends.moves for beam in drawn.beams], dtype=bool)
        #: How the ends of each beam move, in its own axes, as its nodes do: a released end goes to
        #: where its beam is in equilibrium.
        self.moves = np.array([
            element.transformation(R) if (own := self.ends.moves.get(beam.id)) is None
            else own[:, :12] for beam, R in zip(drawn.beams, drawn.ways, strict=True)])
        self.EI = np.array([[beam.material.E * beam.section.Iy, beam.material.E * beam.section.Iz]
                            for beam in drawn.beams])
        self.euler = np.pi**2 * self.EI / self.lengths[:, None]**2
        #: What twists a beam as it is squeezed by 1, and how stiff it is against that.
        self.twist = np.array([(beam.section.Iy + beam.section.Iz) / beam.section.A
                               for beam in drawn.beams])
        self.GJ = np.array([beam.material.G * beam.section.J for beam in drawn.beams])
        self.gives = self._gives()
        self._joints()
        self._members()

    def _gives(self):
        """How each beam moves, in its own axes, as its released ends go from where it is in
        equilibrium: in ways that have a stiffness of 1 each, and do no work with one another,
        (beams, 12, the most that any has), zeros for the rest."""
        turns = [0] * len(self.drawn.beams)
        for row in np.flatnonzero(self.released):
            turns[row] = self.ends.moves[self.drawn.beams[row].id].shape[1] - 12
        gives = np.zeros((len(turns), 12, max(turns, default=0)))
        for row in np.flatnonzero(turns):
            its = self.drawn.beams[row].id
            some = slice(self.ends.first[its], self.ends.first[its] + turns[row])
            stiff = np.linalg.cholesky(self.ends.stiffness[some, some].toarray())
            gives[row, :, :turns[row]] = self.ends.moves[its][:, 12:] @ np.linalg.inv(stiff).T
        return gives

    def _joints(self):
        """Finds the joints. Of the nodes, the others are those between the pieces of one straight
        member, with nothing else there. And finds the pairs of beams that go straight on through
        each node, ``_pairs``."""
        drawn = self.drawn
        count, at = len(drawn.ids), [[] for _ in drawn.ids]
        for row, ends in enumerate(drawn.dofs[:, ::6] // 6):
            for end, node in enumerate(ends):
                at[node].append((row, end))
        rises, between, hinged = np.zeros((3, count), dtype=bool)
        self._pairs = []
        for node, its in enumerate(at):
            rows = [row for row, _ in its]
            away = drawn.along[rows] * np.array([1.0 - 2 * end for _, end in its])[:, None]
            across = away @ away.T
            i, j = np.nonzero(np.triu(across < STRAIGHT - 1))
            if len({*i.tolist(), *j.tolist()}) < 2 * len(i):
                # One goes straight on into two others, which are all but in line with each other:
                # it is one member with the one that it is the most in line with.
                taken, kept = set(), []
                for pair in np.argsort(across[i, j], kind="stable").tolist():
                    if not taken & {i[pair], j[pair]}:
                        taken |= {i[pair], j[pair]}
                        kept.append(pair)
                i, j = i[kept], j[kept]
            self._pairs.append([(rows[one], rows[other]) for one, other in zip(i, j, strict=True)])
            rises[node] = (away[:, 2]**2 > STRAIGHT).any()
            between[node] = len(its) == 2 and len(i) == 1
            hinged[node] = any(dof - 6 * end in HINGED for row, end in its
                               for dof in drawn.beams[row].releases)
        straight = np.array([bool(pairs) for pairs in self._pairs], dtype=bool)
        ends = drawn.dofs[:, ::6] // 6
        _, of = connected_components(sp.coo_matrix(
            (np.ones(len(ends)), ends.T), shape=(count, count)), directed=False)
        level = ~rises & np.isin(of, of[rises]) & ~(between & hinged)
        #: The nodes through which a member goes on, up and down, and sideways where it is level;
        #: and the level ones where none does.
        self._inside = between & ~hinged
        self._passed, self._tips = straight & level, level & ~straight
        every = np.zeros((count, 6), dtype=bool)
        every[:, :3] = ~self._inside[:, None]
        some = every.copy()
        some[level, :2] = False
        self.joints = Joints(drawn, some.ravel() & drawn.free)
        self.floors = Joints(drawn, every.ravel() & drawn.free)
        if self.floors.pushed.sum() == self.joints.pushed.sum():
            self.floors = None

    def _members(self):
        """Finds which member each beam is a piece of as it bends about its y, and about its z,
        ``member`` (beams, 2). Of each of those: its ``span``, the ``least`` E I of its ``pieces``,
        the beams that it consists of, and the nodes that it goes ``between``. And finds which of
        the beams ``hang`` as they bend about each axis: that is sideways, and at one of those nodes
        nothing but level beams holds their member."""
        drawn = self.drawn
        nodes = drawn.dofs[:, ::6] // 6
        level = drawn.along[:, 2]**2 <= STRAIGHT
        # A beam that lies on its side, or upright, goes sideways along one of its axes alone.
        aside = np.array([level & (drawn.ways[:, axis, 2]**2 <= STRAIGHT) for axis in ALONG]).T
        links = [], []
        for node in np.flatnonzero(self._inside | self._passed):
            for pair in self._pairs[node]:
                for axis in (0, 1):
                    if self._inside[node] or aside[pair, axis].all():
                        links[axis].append(pair)
        self.member = np.zeros((len(nodes), 2), dtype=int)
        self.span, self.least, self.pieces, self.between = [], [], [], []
        self.hang = np.zeros((len(nodes), 2), dtype=bool)
        for axis, pairs in enumerate(links):
            i, j = np.array(pairs, dtype=int).reshape(-1, 2).T
            count, of = connected_components(sp.coo_matrix(
                (np.ones(len(i)), (i, j)), shape=(len(nodes), len(nodes))), directed=False)
            self.member[:, axis] = of
            self.span.append(np.bincount(of, self.lengths, count))
            least = np.full(count, np.inf)
            np.minimum.at(least, of, self.EI[:, axis])
            self.least.append(least)
            order = np.argsort(of, kind="stable")
            self.pieces.append(np.split(order, np.flatnonzero(np.diff(of[order])) + 1))
            # The two nodes where it ends are those that only one of its pieces has.
            both, once = np.unique(np.c_[np.tile(of, 2), nodes.T.ravel()], axis=0,
                                   return_counts=True)
            self.between.append(both[once == 1, 1].reshape(-1, 2))
            self.hang[:, axis] = aside[:, axis] & self._tips[self.between[-1]].any(axis=1)[of]


class Loads:
    """One combination of loads on the ``frame``, a Frame: what each beam is ``squeezed`` by, on
    average, and by how much ``more`` at its end than at its start."""

    def __init__(self, frame, squeezed, more):
        self.frame, self.squeezed, self.more = frame, squeezed, more
        #: The beams that hang, and that are squeezed all along, about each axis (beams, 2). As a
        #: floor or a roof is taken to hold them, that counts for nothing where members are held.
        self.idle = frame.hang & (squeezed > np.maximum(
            np.abs(more) * (0.5 - ROUNDING), ROUNDING * np.abs(squeezed).max(initial=0)))[:, None]
        self._by = np.where(self.idle, 0.0, squeezed[:, None])
        self._rise = np.where(self.idle, 0.0, more[:, None])
        #: Of each member, as it bends about its y and about its z: what pushes its ends apart as
        #: it leans by 1 there.
        self.leans = []
        # How much of what buckles it by itself it is squeezed by, at the most: as if all of it had
        # its largest force, and least stiffness. And the truth, where that is asked for.
        self._most, self._own = [], []
        most = np.maximum(self._by + np.abs(self._rise) / 2, 0.0)
        for axis in (0, 1):
            of, span = frame.member[:, axis], frame.span[axis]
            self.leans.append(np.bincount(of, self._by[:, axis] * frame.lengths, len(span))
                              / span**2)
            peak = np.zeros(len(span))
            np.maximum.at(peak, of, most[:, axis])
            self._most.append(peak * span**2 / (np.pi**2 * frame.least[axis]))
            self._own.append(np.full(len(span), np.nan))
        #: What twists each beam, over what holds it against that.
        self.twists = np.maximum(squeezed, 0.0) * frame.twist / frame.GJ

    def beyond(self, axis, times):
        """The members that so many ``times`` these loads squeeze by more than OWN of what buckles
        them by themselves, as they bend about this axis; and how much more, as a factor."""
        close = np.flatnonzero(times * self._most[axis] > OWN)
        own, pieces = self._own[axis], self.frame.pieces[axis]
        ask = close[np.isnan(own[close])]
        one = np.array([len(pieces[member]) == 1 for member in ask], dtype=bool)
        if one.any():
            own[ask[one]] = self._of_one(axis, np.array([pieces[member][0] for member in ask[one]]))
        for member in ask[~one]:
            own[member] = self._of_pieces(axis, pieces[member])
        by = times * own[close] / OWN
        return close[by > 1], by[by > 1]

    def holds(self, times):
        """Whether any member has to be held under so many ``times`` these loads."""
        return self.idle.any() or (times * self.twists > OWN).any() or any(
            len(self.beyond(axis, times)[0]) for axis in (0, 1))

    def _of_one(self, axis, beams):
        """How many times what buckles them by themselves, with pinned ends, the members of one
        piece are squeezed by that the ``beams`` are, as they bend about this axis."""
        euler = self.frame.euler[beams, axis]
        by, more = self._by[beams, axis] / euler, self._rise[beams, axis] / euler
        uneven = np.abs(more) > SLIGHT * np.abs(by)
        if uneven.any():
            by[uneven] = np.linalg.eigvalsh(by[uneven, None, None] * EVEN_WAVES
                                            + more[uneven, None, None] * UNEVEN_WAVES)[:, -1]
        return np.maximum(by, 0.0)

    def _of_pieces(self, axis, beams):
        """The same for the one member that all of the ``beams`` are; inf if it has a hinge in
        it."""
        frame, drawn = self.frame, self.frame.drawn
        L, EI = frame.lengths[beams], frame.EI[beams, axis]
        by, more = self._by[beams, axis], self._rise[beams, axis]
        count, bows = len(beams), FEW if len(beams) < 4 else 2
        # One after the other, all the same way.
        along = drawn.along[beams[0]]
        back = drawn.along[beams] @ along < 0
        first = drawn.dofs[beams, np.where(back, 6, 0)] // 6
        order = np.argsort([drawn.model.nodes[drawn.ids[node]] @ along for node in first])
        for place, i in enumerate(order):
            inner = [place > 0, place < count - 1]
            if any(inner[dof // 6 ^ int(back[i])] and dof % 6 in HINGED
                   for dof in drawn.beams[beams[i]].releases):
                return np.inf
        L, EI, by, more = L[order], EI[order], by[order], np.where(back, -more, more)[order]
        size = 2 * (count + 1) + count * bows
        stiff, push = np.zeros((2, size, size))
        some = slice(4 + bows)
        own = np.zeros((4 + bows, 4 + bows))
        own[:4, :4] = ENDS
        own[range(4, 4 + bows), range(4, 4 + bows)] = STIFF[:bows]
        for i in range(count):
            dofs = np.r_[2 * i:2 * i + 4, 2 * (count + 1) + i * bows + np.arange(bows)]
            scale = np.r_[1.0, L[i], 1.0, L[i], np.ones(bows)]
            scale = np.outer(scale, scale)
            stiff[np.ix_(dofs, dofs)] += EI[i] / L[i]**3 * own * scale
            push[np.ix_(dofs, dofs)] += (by[i] * EVEN[some, some]
                                         + more[i] * UNEVEN[some, some]) / L[i] * scale
        free = np.delete(np.arange(size), [0, 2 * count])  # its ends stay on its line
        stiff, push = stiff[np.ix_(free, free)], push[np.ix_(free, free)]
        size = 1 / np.sqrt(np.diag(stiff))
        return max(0.0, sla.eigh(push * size[:, None] * size, stiff * size[:, None] * size,
                                 eigvals_only=True, subset_by_index=[len(free) - 1] * 2)[0])


class Loaded:
    """A frame under so many ``times`` some ``loads``, a Loads, with its members ``held`` or not:
    whether it ``stands``. If it does, or else only if it may as well have gone over, ``falls``, the
    rest can be asked.

    What moves are the dofs of the nodes, and what the beams do by themselves: how far a released
    end goes from where its beam is in equilibrium, and how far a beam bends out in each of its
    bows, about its y and about its z."""

    def __init__(self, loads, times, held, falls=False):
        self.frame, self._falls = loads.frame, falls
        self._squeezed, self._more = times * loads.squeezed, times * loads.more
        self._part, self._twisted = np.ones((len(loads.squeezed), 2)), 1.0
        strings = self._strings(loads, times) if held else None
        moves = self.frame.moves
        less = np.swapaxes(moves, 1, 2) @ self._squeezing(slice(None), 0) @ moves
        self.stands, self._own = True, []
        self._bend(less)
        if self.stands or falls:
            self._solve(less, strings)

    def _strings(self, loads, times):
        """Finds the ``_part`` of what they are that the beams count as squeezed by as they bend
        about each of their axes, (beams, 2), and as they are ``_twisted``, (beams,), if their
        members are held. Gives what is left of it then, which leans those members as straight as
        they are, as a matrix over the nodes, or None if there is nothing."""
        frame, drawn = self.frame, self.frame.drawn
        self._twisted = OWN / np.maximum(times * loads.twists, OWN)
        at, forces = [], []
        for axis in (0, 1):
            members, by = loads.beyond(axis, times)
            if not len(members):
                continue
            part = np.ones(len(frame.span[axis]))
            part[members] = 1 / by
            self._part[:, axis] = part[frame.member[:, axis]]
            way = drawn.ways[[frame.pieces[axis][member][0] for member in members], ALONG[axis]]
            both = np.hstack([way, -way])
            push = (1 - 1 / by) * times * loads.leans[axis][members]
            forces.append(push[:, None, None] * both[:, :, None] * both[:, None])
            at.append((6 * frame.between[axis][members][:, :, None] + np.arange(3)).reshape(-1, 6))
        self._part[loads.idle] = 0.0
        return _summed(np.vstack(forces), np.vstack(at), len(drawn.free)) if at else None

    def _squeezing(self, rows, bows):
        """The forces with which the beams in ``rows`` push themselves further as their ends move,
        in their own axes, and as they bend out in each of so many ``bows`` about their y, and
        about their z: (rows, 12 + 2 bows, 12 + 2 bows)."""
        frame = self.frame
        L, by, more = frame.lengths[rows], self._squeezed[rows], self._more[rows]
        found = np.zeros((len(L), 12 + 2 * bows, 12 + 2 * bows))
        twist = (self._twisted * self._squeezed * frame.twist)[rows] / L
        found[:, 3, 3] = found[:, 9, 9] = twist
        found[:, 3, 9] = found[:, 9, 3] = -twist
        for axis, (turned, dofs) in enumerate(BENDING):
            dofs = [*dofs, *range(12 + axis * bows, 12 + (axis + 1) * bows)]
            size = np.ones((len(L), len(dofs)))
            size[:, [1, 3]] = turned * L[:, None]
            some, part = slice(4 + bows), self._part[rows, axis] / L
            both = ((part * by)[:, None, None] * EVEN[some, some]
                    + (part * more)[:, None, None] * UNEVEN[some, some])
            found[np.ix_(range(len(L)), dofs, dofs)] = size[:, :, None] * both * size[:, None]
        return found

    def _bend(self, less):
        """Adds to ``less``, how much stiffness each beam loses against its nodes' movements,
        (beams, 12, 12), what it loses as it bends out by itself. If one can't stand even as its
        nodes stay where they are, the frame doesn't."""
        frame = self.frame
        by = ((np.abs(self._squeezed) + np.abs(self._more) / 2)[:, None] * self._part
              / frame.euler).max(axis=1)
        bends = (by > SLIGHT) | frame.released & (by > 0)
        pulled = self._squeezed + np.abs(self._more) / 2 <= 0
        hard = np.minimum(np.searchsorted([most for most, _ in BOWS], by), np.where(pulled, 1, 2))
        for place, (_, bows) in enumerate(BOWS):
            rows = np.flatnonzero(bends & (hard == place))
            if not len(rows) or not (self.stands or self._falls):
                continue
            own = self._own_ways(rows, bows)
            pushes = self._squeezing(rows, bows) @ own
            left = np.eye(own.shape[2]) - np.swapaxes(own, 1, 2) @ pushes
            nodes = np.swapaxes(pushes[:, :12], 1, 2) @ frame.moves[rows]
            try:
                root = np.linalg.cholesky(left)
            except np.linalg.LinAlgError:
                self.stands = False
            if self._falls:
                left = np.linalg.inv(left)
                less[rows] += np.swapaxes(nodes, 1, 2) @ left @ nodes
                self._own.append((rows, nodes, left))
            elif self.stands:
                nodes = np.linalg.solve(root, nodes)
                less[rows] += np.swapaxes(nodes, 1, 2) @ nodes

    def _own_ways(self, rows, bows):
        """What the beams in ``rows`` do by themselves: how each such movement goes as their ends
        do and they bend out in so many ``bows``, (rows, 12 + 2 bows, movements), if each has a
        stiffness of 1 and none does any work with another."""
        frame, drawn = self.frame, self.frame.drawn
        gives, ways = frame.gives[rows], 1 if drawn.planar else 2
        ends = gives.shape[2] if gives.any() else 0
        own = np.zeros((len(rows), 12 + 2 * bows, ends + ways * bows))
        own[:, :12, :ends] = gives[:, :, :ends]
        stiff = frame.EI[rows] / frame.lengths[rows, None]**3
        if drawn.planar:  # it stays in the plane, whichever way it is turned about its own line
            both = drawn.ways[rows][:, [1, 2], 1] * [1, -1]
            soft = (both / np.sqrt((both**2 * stiff).sum(axis=1))[:, None])[:, :, None]
        else:
            soft = np.eye(2) / np.sqrt(stiff)[:, None]
        soft = soft[:, :, None, :, None] * np.diag(1 / np.sqrt(STIFF[:bows]))[:, None]
        own[:, 12:, ends:] = soft.reshape(len(rows), 2 * bows, ways * bows)
        return own

    def _solve(self, less, strings):
        """Factorises the stiffness that the frame has left. It stands if there is some against
        every movement of its nodes."""
        drawn = self.frame.drawn
        left = drawn.K - _summed(less, drawn.dofs, len(drawn.free))
        if strings is not None:
            left = left - strings
        left = left[drawn.free][:, drawn.free]
        self._size = 1 / np.sqrt(drawn.K.diagonal()[drawn.free])
        scale = sp.diags(self._size)
        jobs.check()
        self._left = (scale @ left @ scale).tocsr()
        if self._falls:
            self._factors = linalg.Factors(self._left)
            self.stands = self.stands and self._factors.below == 0
        else:
            self._factors = linalg.definite_factors(self._left)
            self.stands = self._factors is not None

    def _moved(self, forces):
        """How far the ``forces`` (dofs, …) on the nodes move them, with that stiffness."""
        free, size, moved = self.frame.drawn.free, self._size[:, None], np.zeros(forces.shape)
        moved[free] = size * self._factors.solve(size * forces[free])
        return moved

    def moved(self, forces):
        """How far the ``forces`` on the joints that are pushed move those, (pushed, …)."""
        pushed = self.frame.joints.pushed
        whole = np.zeros((len(pushed), forces.shape[1]))
        whole[pushed] = forces
        return self._moved(whole)[pushed]

    # ---- if it may have gone over --------------------------------------------------------------

    def freed(self, joints):
        """How many more ways there are in which the frame buckles under fewer loads than these than
        there would be if the ``joints``, a Joints, stayed where they are; 1 if that can't be told.

        The stiffness that is left has as many eigenvalues below zero as there are such ways. What
        the beams do by themselves adds as many to the one as to the other."""
        rest = ~joints.pushed[self.frame.drawn.free]
        fixed = linalg.Factors(self._left[rest][:, rest]).below if rest.any() else 0
        return 1 if None in (self._factors.below, fixed) else self._factors.below - fixed

    @property
    def size(self):
        """How many movements there are, of the nodes and of the beams by themselves."""
        return len(self.frame.drawn.free) + sum(nodes.shape[0] * nodes.shape[1]
                                                for _, nodes, _ in self._own)

    def stiffly(self, whole):
        """The forces that bring about the movements ``whole`` (size, …), of the nodes and then of
        the beams by themselves, in the frame as it was drawn."""
        count = len(self.frame.drawn.free)
        return np.vstack([self.frame.drawn.K @ whole[:count], whole[count:]])

    def answers(self, forces):
        """The movements, as stiffly() has them, that such ``forces`` bring about in the frame as it
        is loaded."""
        drawn, across = self.frame.drawn, forces.shape[1]
        on, place = np.zeros((len(drawn.beams), 12, across)), len(drawn.free)
        parts = []
        for rows, nodes, left in self._own:
            size = nodes.shape[0] * nodes.shape[1]
            by_itself = left @ forces[place:place + size].reshape(*nodes.shape[:2], across)
            on[rows] += np.swapaxes(nodes, 1, 2) @ by_itself
            parts.append(by_itself)
            place += size
        moved = self._moved(forces[:len(drawn.free)] + drawn.on_nodes(on))
        return np.vstack([moved, *(
            (by_itself + left @ (nodes @ moved[drawn.dofs[rows]])).reshape(-1, across)
            for by_itself, (rows, nodes, left) in zip(parts, self._own, strict=True))])


def _summed(parts, dofs, size):
    """The matrix over so many dofs, its ``size``, that has each of ``parts`` at its ``dofs``."""
    count = dofs.shape[1]
    at = np.repeat(dofs, count, axis=1).ravel(), np.tile(dofs, count).ravel()
    return sp.coo_matrix((parts.ravel(), at), shape=(size, size)).tocsr()

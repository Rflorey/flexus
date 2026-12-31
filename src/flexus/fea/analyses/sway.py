"""How near a frame is to swaying over under its loads.

Loads that a frame carries down push it further over once it leans: it resists that with its
stiffness against leaning, and at some number of times the loads, αcr in EN 1993-1-1 (5.2.1), no
longer can. While that is large, an analysis of the frame as it was drawn, as every analysis here
is, has nearly all the moments. As it comes down, those that the lean adds grow.

The lowest buckling factor (buckling.py) isn't it, as that is mostly of a member that buckles
between its joints. In a sway the joints move: all of them, or those of a part of the frame, such
as one soft storey or the top chord of a bridge. To find it, the frame first leans the way that
what comes down through its members leans it, along X, along Y and round about Z. Two pushes
without any pattern go with these, for a part that no lean of the whole frame starts, such as two
chords that move apart. Then what the loads do to the joints as they have moved pushes them on from
there, and again, until that changes nothing more. Of all the ways to put these together, the one
that needs the least load to go on by itself is the way the frame sways (the Rayleigh-Ritz method).
Its factor is never below that of the exact shape, and for most frames it is 1 or 2 % above it.

A member bends here as what its ends do bends it. One that is near to buckling by itself bends more
than that, and the factor is too high: by up to 15 % in frames in which no member is squeezed, by
then, by more than would buckle it with pinned ends. If one is, that member can buckle first, and
the frame then sways sooner, at as little as half the factor. That is so with a column much weaker
than the others that carries as much as they do, say. So the member is named, if the sway bends it
at all. What the factor still says there is how much the loads soften the frame before any member
is near to buckling, as under the loads themselves.

Loads come down through members that rise, those along a member adding up on the way, and a joint is
pushed sideways by as much as the steepest one at it does. It is pushed up and down by all that acts
on it, as a nearly flat roof gives way that way. One where only level members meet isn't pushed at
all: a girder that bends sideways along with the beams on it is no sway of the frame, but a floor
without a deck. Nor is a node in the middle of a straight member that is drawn in pieces, for that
member buckles by itself. If a load comes in there, the node is pushed too, and that counts if it is
still a joint that moves the most, as the top of a post does that carries its load half-way up.

All of this takes Z to be up. A frame that is drawn lying down, with Y up say, has its loads act
along Y, and no more than a chance sway is found in it. So the way in which the loads press the
frame onto its supports is found too.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

from ...core import geometry, jobs, linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["Leaning", "Sway", "solve_sway"]

#: The pushes without a pattern that go with the leans, and how many times the loads push the frame
#: on at the most. They stop as soon as another push lowers no factor by more than this part of it.
OTHERS, PUSHES, CLOSE = 2, 10, 2e-3
#: How many numbers to keep of how the frame moves, for combinations that are done together.
TOGETHER = 20_000_000
#: A frame that takes more than this many times its loads to sway doesn't: by then its steel is
#: squeezed by as much as its own stiffness, and gives way for that.
NEVER = 1000
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9
#: Members whose directions differ by less than this are one straight member.
STRAIGHT = 1e-6
#: A sway bends a member if at least this part of its work does.
BENDS = 1e-4
#: A member rises if at least this part of what it carries comes down: with a slope of 1 in 100.
RISES = 1e-4


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the times its loads that it takes
    (inf where they hold the frame upright, as tension does, or where it takes over NEVER times);
    the ids of the ``nodes`` that move the most, None where none does; which way each of those
    ``moves``, (combinations, 3); and the ids of the beams that can buckle by themselves ``first``,
    so that the frame sways sooner, None where none can. ``onto`` is the way, (3,), in which some
    combination presses the frame, or a part of it, onto its supports if that isn't down, None if
    none does."""

    factors: np.ndarray
    nodes: list
    moves: np.ndarray
    first: list
    onto: np.ndarray | None = None

    @property
    def lowest(self):
        """The place of the combination with the lowest factor: the first, of some with the same."""
        return int((self.factors <= self.factors.min() * (1 + 1e-9)).argmax())


def solve_sway(model, cases, factors, planar=False):
    """The Sway of ``model`` in each of the combinations in ``factors`` (a row to a load case, a
    column to a combination) of the load cases whose CaseResults for it are ``cases``. A frame
    that is ``planar``, in the X–Z plane, leans along X alone."""
    return Leaning(model, cases, planar).sway(factors)


class Leaning:
    """A frame, ``model``, that leans under what it carries in the load cases whose CaseResults
    for it are ``cases``. One that is ``planar``, in the X–Z plane, leans along X alone.

    The combinations that its methods take are the columns of a matrix ``factors`` that has a row
    to each load case."""

    def __init__(self, model, cases, planar=False):
        self._cases, self._beams, self._planar = cases, list(model.beams.values()), planar
        self._K, _, self._ids = model.assemble()
        self._model, self._free = model, ~assembly.constrained(model, self._ids)
        index = {n: i for i, n in enumerate(self._ids)}
        self._dofs = np.array([assembly.beam_dofs(beam, index) for beam in self._beams])
        axes = [geometry.local_axes(model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)
                for beam in self._beams]
        self._along = np.array([R[0] for R, _ in axes])
        self._EI = np.array([[beam.material.E * beam.section.Iy, beam.material.E * beam.section.Iz]
                             for beam in self._beams])
        #: By how much more each load case squeezes the end of each beam than its start, as what
        #: acts along it adds up, and the beams that have any of that.
        self._more = cases.w[:, 0] * cases.lengths[:, None]
        self._uneven = np.flatnonzero(self._more.any(axis=1))
        self._pushes, self._more_pushes, self._turns = self._pushing(axes, planar)
        size = self._dofs.size
        self._gather = sp.csr_matrix((np.ones(size), (self._dofs.ravel(), np.arange(size))),
                                     shape=(len(self._free), size))
        self._factors = None
        self._push = self._leans(planar)

    def _pushing(self, axes, planar):
        """What a compression of 1 N in each beam does as its nodes move: the forces with which it
        pushes them further, in global axes, (beams, 12, 12); and in each that is squeezed
        unevenly, what 1 N more at its end than at its start adds to them. With these, how far
        such moves turn the ends of each beam from the line between them, (beams, 4, 12): both
        about its y and both about its z."""
        ends = assembly.released_ends(self._model, planar)
        moves, bends = [], []
        for beam, (R, L) in zip(self._beams, axes, strict=True):
            jobs.check()
            # A released end goes where its beam is in equilibrium.
            released, s = ends.moves.get(beam.id), beam.section
            moves.append(element.transformation(R) if released is None else released[:, :12])
            bends.append(element.geometric_stiffness(1.0, s.A, s.Iy, s.Iz, L))
        more = [element.uneven_geometric_stiffness(1.0, axes[row][1]) for row in self._uneven]
        moves = np.array(moves)
        # A nose-down turn about y goes with an end that is higher, one about z with one further on.
        lengths = self._cases.lengths[:, None, None]
        rises, goes = ((moves[:, [6 + k]] - moves[:, [k]]) / lengths for k in (2, 1))
        turns = np.concatenate([moves[:, [4, 10]] + rises, moves[:, [5, 11]] - goes], axis=1)
        return [*(np.einsum("bki,bkl,blj->bij", moves[some], np.reshape(those, (-1, 12, 12)),
                            moves[some], optimize=True)
                  for some, those in ((slice(None), bends), (self._uneven, more))), turns]

    def _leans(self, planar):
        """What each load case pushes the frame by as it leans by 1, along X, along Y and round
        about Z, or along X alone, (dofs, leans, cases). What comes down through a member pushes
        its upper end over, and its lower end back."""
        at = np.array([self._model.nodes[n] for n in self._ids], dtype=float)
        x, y, _ = (at - at.mean(axis=0)).T
        ends = self._dofs[:, 0] // 6, self._dofs[:, 6] // 6
        x, y = ((part[ends[0]] + part[ends[1]]) / 2 for part in (x, y))
        leans = ((1, 0),) if planar else ((1, 0), (0, 1), (-y, x))
        down = -self._cases.axial * self._along[:, 2:]
        own = np.zeros((len(self._beams), 12, len(leans), down.shape[1]))
        for lean, sideways in enumerate(leans):
            for axis, part in enumerate(sideways):
                own[:, 6 + axis, lean] = np.multiply(part, down.T).T
                own[:, axis, lean] = -own[:, 6 + axis, lean]
        return self._on_nodes(own)

    def _settled(self, forces):
        """How far each of the ``forces`` (dofs, …) moves the frame as it was drawn."""
        free, moved = self._free, np.zeros(forces.shape)
        if not free.any():
            return moved  # as in a beam that is built in at both ends
        jobs.check()  # neither of these can be stopped part-way
        if self._factors is None:
            self._factors = linalg.symmetric_factors(self._K[free][:, free])
            jobs.check()
        moved[free] = self._factors.solve(forces[free].reshape(free.sum(), -1)).reshape(
            moved[free].shape)
        return moved

    def _pushed(self, factors, moved):
        """The forces with which beams that are squeezed by what the combinations in ``factors``
        put in them push the frame further once its nodes have ``moved`` (dofs, ways,
        combinations): in each beam, (beams, 12, ways, combinations)."""
        own = np.einsum("bij,bjwc->biwc", self._pushes, moved[self._dofs], optimize=True)
        own *= (-self._cases.axial @ factors)[:, None, None]
        if len(some := self._uneven):
            more = np.einsum("bij,bjwc->biwc", self._more_pushes, moved[self._dofs[some]],
                             optimize=True)
            own[some] += more * (self._more[some] @ factors)[:, None, None]
        return own

    def _on_nodes(self, own):
        """The forces ``own`` of the beams, (beams, 12, …), on the nodes' free dofs."""
        found = self._gather @ own.reshape(self._dofs.size, -1)
        found[~self._free] = 0.0
        return found.reshape(len(self._free), *own.shape[2:])

    # ---- how near it is to swaying over ------------------------------------------------------

    def sway(self, factors):
        """The Sway of each combination."""
        steep, between = self._steepest()
        pushed = np.abs(self._push).max(axis=(1, 2)).reshape(-1, 6).max(axis=1)
        loaded = between & (pushed > ROUNDING * pushed.max())
        near = self._near(factors, between)
        lowest, nodes, moves, first = self._swaying(factors, np.where(between, 0.0, steep), near)
        if loaded.any():
            also = self._swaying(factors, np.where(between & ~loaded, 0.0, steep), near)
            better = (also[0] < lowest) & ~between[also[1]]
            lowest, nodes, first = (np.where(better, new, old) for new, old in zip(
                (also[0], also[1], also[3]), (lowest, nodes, first), strict=True))
            moves = np.where(better[:, None], also[2], moves)
        sways = lowest <= NEVER
        return Sway(np.where(sways, lowest, np.inf),
                    [self._ids[node] if one else None
                     for node, one in zip(nodes, sways, strict=True)],
                    np.where(sways[:, None], moves, 0.0),
                    [self._beams[row].id if one and row >= 0 else None
                     for row, one in zip(first, sways, strict=True)], self._onto(factors))

    def _steepest(self):
        """How much of what the steepest member at each node carries comes down through it, and
        which nodes are between the pieces of one straight member, with nothing else there."""
        steep, first = np.zeros(len(self._ids)), np.zeros((len(self._ids), 3))
        members, bent = np.zeros(len(steep), dtype=int), np.zeros(len(steep), dtype=bool)
        for end in (0, 6):
            for node, along in zip(self._dofs[:, end] // 6, self._along, strict=True):
                steep[node] = max(steep[node], along[2]**2)
                if not members[node]:
                    first[node] = along
                bent[node] |= abs(first[node] @ along) < 1 - STRAIGHT
                members[node] += 1
        return steep, (members > 1) & ~bent

    def _near(self, factors, between):
        """How much of what would buckle each beam by itself, about its y and about its z, each
        combination puts in it, (beams, 2, combinations). It goes with the whole straight member
        that it is a piece of, from joint to joint, with pinned ends (N L² / π² E I)."""
        ends, count = self._dofs[:, ::6] // 6, len(self._beams)
        held = ~self._free.reshape(-1, 6)[:, [0, 2] if self._planar else [0, 1, 2]]
        through = (between & ~held.any(axis=1))[ends]
        rows, _ = np.nonzero(through)
        size = count + len(self._ids)
        _, of = connected_components(sp.coo_matrix(
            (np.ones(len(rows)), (rows, count + ends[through])), shape=(size, size)),
            directed=False)
        of = of[:count]
        whole = np.bincount(of, weights=self._cases.lengths)[of]
        squeezed = (np.abs(self._more @ factors) / 2) - self._cases.axial @ factors
        most = np.zeros((of.max() + 1, factors.shape[1]))
        np.maximum.at(most, of, squeezed)
        return most[of][:, None] * (whole[:, None]**2 / (np.pi**2 * self._EI))[:, :, None]

    def _onto(self, factors):
        """Which way some combination presses the frame, or a part of it that nothing connects with
        the rest, onto its supports if that isn't down, (3,): the first such, or None. That is so
        where the loads act more sideways than down, and the supports are in the last third of
        the part that way. In a frame that stands and only the wind blows on, they are to both
        sides of the middle."""
        ends, count = self._dofs[:, ::6] // 6, len(self._ids)
        _, of = connected_components(sp.coo_matrix(
            (np.ones(len(ends)), ends.T), shape=(count, count)), directed=False)
        at = np.array([self._model.nodes[n] for n in self._ids], dtype=float)
        back = self._cases.reactions.reshape(count, 6, -1)[:, :3] @ factors
        for part in range(of.max() + 1):
            here, by = at[of == part], back[of == part]
            size = np.linalg.svd(here - here.mean(axis=0), compute_uv=False)
            if len(size) < 2 or size[1] <= STRAIGHT * size[0]:
                continue  # it is all along one line
            pressed = -by.sum(axis=0)
            force = np.linalg.norm(pressed, axis=0)
            level = np.hypot(pressed[0], pressed[1]) > np.abs(pressed[2])
            for k in np.flatnonzero(level & (force > ROUNDING * np.abs(by).sum(axis=(0, 1)))):
                way = pressed[:, k] / force[k]
                far = here @ way
                feet = far[np.abs(by[:, :, k]).max(axis=1) > ROUNDING * force[k]]
                deep = far.max() - far.min()
                if deep > STRAIGHT * size[0] and feet.mean() > far.max() - deep / 3:
                    return way
        return None

    def _swaying(self, factors, steep, near):
        """The lowest factor of each combination, the place of the node that moves the most then,
        which way it goes, and the place of the beam that can buckle by itself before that, -1 for
        none, with each node pushed by as much of what acts on it as ``steep`` says. ``near`` is
        what _near() gives."""
        ways = (self._push.shape[1] + OTHERS) * (PUSHES + 1)
        most = max(1, TOGETHER // (len(self._free) * ways))
        # Nothing turns a node.
        weight = np.zeros((len(steep), 6))
        weight[:, :2], weight[:, 2] = steep[:, None], steep > RISES
        weight = np.where(self._free, weight.ravel(), 0.0)
        found = [self._together(factors[:, first:first + most], weight[:, None, None],
                                near[:, :, first:first + most])
                 for first in range(0, factors.shape[1], most)]
        return [np.concatenate(part) for part in zip(*found, strict=True)]

    def _together(self, factors, weight, near):
        """What _swaying gives, of combinations that are done together."""
        count, dofs = factors.shape[1], len(self._free)
        others = np.random.default_rng(0).standard_normal((dofs, OTHERS, 1)) * weight
        push = np.concatenate([self._push @ factors * (weight > 0),
                               np.repeat(others, count, axis=2)], axis=1)
        moved = np.zeros((dofs, 0, count))
        stiffness = loads = np.zeros((count, 0, 0))
        before = np.full(count, np.inf)
        for _ in range(PUSHES + 1):
            u = self._settled(push)
            size = np.sqrt((u * push).sum(axis=0))
            size[size == 0] = 1.0
            u, push = u / size, push / size
            on = self._on_nodes(self._pushed(factors, u))
            moved = np.concatenate([moved, u], axis=1)
            stiffness, loads = (_bordered(old, np.einsum("dic,djc->cij", moved, new, optimize=True))
                                for old, new in ((stiffness, push), (loads, on)))
            found = [_least(k, g) for k, g in zip(stiffness, loads, strict=True)]
            lowest = np.array([factor for factor, _ in found])
            if (lowest >= before * (1 - CLOSE)).all() and moved.shape[1] > push.shape[1]:
                break
            before, push = lowest, on * weight
        shapes = np.stack([moved[:, :, k] @ mix for k, (_, mix) in enumerate(found)], axis=1)
        # The work of each shape is 1, and this is the part of it that bends each beam.
        turns = np.einsum("bij,bjc->bic", self._turns, shapes[self._dofs], optimize=True)
        start, end = turns[:, ::2], turns[:, 1::2]
        bends = 4 * (self._EI / self._cases.lengths[:, None])[:, :, None] * (
            start**2 + start * end + end**2) > BENDS
        near = (near * np.where(np.isfinite(lowest), lowest, 0.0) * bends).max(axis=1)
        first = np.where(near.max(axis=0) > 1, near.argmax(axis=0), -1)
        shapes = shapes.reshape(len(self._ids), 6, count)[:, :3]
        far = np.linalg.norm(shapes, axis=1)
        nodes = (far >= far.max(axis=0) * (1 - 1e-3)).argmax(axis=0)
        moves = shapes[nodes, :, np.arange(count)]
        size = np.maximum(np.linalg.norm(moves, axis=1, keepdims=True), np.finfo(float).tiny)
        return lowest, nodes, moves / size, first


def _bordered(old, side):
    """The symmetric matrices ``old`` with the rows and columns ``side`` (…, all, new) added."""
    count, size, _ = side.shape
    kept = old.shape[1]
    found = np.zeros((count, size, size))
    found[:, :kept, :kept] = old
    found[:, :, kept:] = side
    found[:, kept:] = np.swapaxes(side, 1, 2)
    return found


def _least(stiffness, loads):
    """The lowest factor of loads whose work ``loads`` is as much as that of the ``stiffness``, in
    any mix of the shapes that the two matrices are of, and that mix."""
    none = np.inf, np.zeros(len(stiffness))
    size = np.sqrt(np.maximum(np.diag(stiffness), 0.0))
    used = np.flatnonzero(size > ROUNDING * size.max()) if size.any() else []
    if not len(used):
        return none
    scale = np.outer(size[used], size[used])
    stiffness, loads = (part[np.ix_(used, used)] / scale for part in (stiffness, loads))
    own, shapes = np.linalg.eigh((stiffness + stiffness.T) / 2)
    keep = own > ROUNDING * own.max()  # some of the shapes can be a mix of the others
    basis = shapes[:, keep] / np.sqrt(own[keep])
    parts, mixes = np.linalg.eigh(basis.T @ (loads + loads.T) / 2 @ basis)
    if parts[-1] <= ROUNDING * np.abs(parts).max():
        return none
    mix = np.zeros(len(size))
    mix[used] = basis @ mixes[:, -1] / size[used]
    return 1.0 / parts[-1], mix

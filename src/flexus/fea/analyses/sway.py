"""How near a frame is to swaying over under its loads, and what its leaning adds to the forces in
it.

Loads that a frame carries down push it further over once it leans: it resists that with its
stiffness against leaning, and at some number of times the loads, αcr in EN 1993-1-1 (5.2.1), no
longer can. While that is large, an analysis of the frame as it was drawn, as every other analysis
here is, has nearly all the moments. As it comes down, those that the lean adds grow. Leaning looks
at a frame in both ways, for any number of combinations of its load cases at once.

sway() finds the factor. The lowest buckling factor (buckling.py) isn't it, as that is mostly of a
member that buckles between its joints. In a sway the joints move: all of them, or those of a part
of the frame, such as one soft storey or the top chord of a bridge. The frame first leans the way
that what comes down through its members leans it, along X, along Y and round about Z. Two pushes
without any pattern go with these, for a part that no lean of the whole frame starts, such as two
chords that move apart. Then what the loads do to the joints as they have moved pushes them on from
there, and again, until that changes nothing more. Of all the ways to put these together, the one
that needs the least load to go on by itself is the way the frame sways (the Rayleigh-Ritz method).
Its factor is never below that of the exact shape, and for most frames it is 1 or 2 % above it. A
member bends here as what its ends do bends it. One that is near to buckling by itself as the frame
sways bends more than that, and the factor is up to a fifth too high: with a column much weaker
than the others that carries as much as they do, say, or a nearly flat roof that nothing braces.

Loads come down through members that rise, those along a member adding up on the way, and a joint is
pushed by as much as the steepest one at it does. One where only level members meet isn't pushed at
all: a girder that bends sideways along with the beams on it is no sway of the frame, but a floor
without a deck. Nor is a node in the middle of a straight member that is drawn in pieces, for that
member buckles by itself. If a load comes in there, the node is pushed too, and that counts if it is
still a joint that moves the most, as the top of a post does that carries its load half-way up.

second_order() finds what the lean adds. It solves the frame again with what the axial force in
every beam does as the beam moves (its geometric stiffness, as in buckling.py), taken from the
loads as they act on the frame as it was drawn. So it has what a frame's sway adds, and any joint's
that moves by itself (P-Δ). Of what a compression adds between the ends of a member as that bows
(P-δ), it has the part that bends its ends, but not the moments along it: those are for the checks
of the member. A frame that is pushed on harder than it pushes back, whichever way that is, doesn't
stand, and there are no forces for it to have.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import scipy.sparse as sp

from ...core import geometry, jobs, linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["Leaning", "SecondOrder", "Sway", "solve_sway"]

#: The pushes without a pattern that go with the leans, and how many times the loads push the frame
#: on at the most. They stop as soon as another push lowers no factor by more than this part of it.
OTHERS, PUSHES, CLOSE = 2, 10, 2e-3
#: How many numbers to keep of how the frame moves, for combinations that are done together.
TOGETHER = 20_000_000
#: How closely second_order() finds how far the nodes move, as a part of how far they did at
#: first, in how many steps it has to, and how many beams times analyses it does together.
CLOSELY, STEPS, AT_ONCE = 1e-8, 200, 400_000
#: A frame that takes more than this many times its loads to sway doesn't: by then its steel is
#: squeezed by as much as its own stiffness, and gives way for that.
NEVER = 1000
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9
#: Members whose directions differ by less than this are one straight member.
STRAIGHT = 1e-6


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the times its loads that it takes
    (inf where they hold the frame upright, as tension does, or where it takes over NEVER times);
    the ids of the ``nodes`` that move the most, None where none does; and which way each of those
    ``moves``, (combinations, 3)."""

    factors: np.ndarray
    nodes: list
    moves: np.ndarray

    @property
    def lowest(self):
        """The place of the combination with the lowest factor: the first, of some with the same."""
        return int((self.factors <= self.factors.min() * (1 + 1e-9)).argmax())


class SecondOrder(NamedTuple):
    """What a frame's leaning adds to the forces in it: ``starts`` (beams, 6, analyses), to what
    acts on the start of each beam (CaseResults.ends), in its own axes, with what notional loads
    do; and whether it ``stands`` at all under each combination of loads (combinations,). Where it
    doesn't, there are no such forces, and ``starts`` has only what notional loads do to the frame
    as it was drawn."""

    starts: np.ndarray
    stands: np.ndarray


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
        self._cases, self._beams = cases, list(model.beams.values())
        self._K, _, self._ids = model.assemble()
        self._model, self._free = model, ~assembly.constrained(model, self._ids)
        index = {n: i for i, n in enumerate(self._ids)}
        self._dofs = np.array([assembly.beam_dofs(beam, index) for beam in self._beams])
        axes = [geometry.local_axes(model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)
                for beam in self._beams]
        self._along = np.array([R[0] for R, _ in axes])
        #: By how much more each load case squeezes the end of each beam than its start, as what
        #: acts along it adds up, and the beams that have any of that.
        self._more = cases.w[:, 0] * cases.lengths[:, None]
        self._uneven = np.flatnonzero(self._more.any(axis=1))
        self._pushes, self._more_pushes = self._pushing(axes, planar)
        size = self._dofs.size
        self._gather = sp.csr_matrix((np.ones(size), (self._dofs.ravel(), np.arange(size))),
                                     shape=(len(self._free), size))
        self._factors = self._leant = None
        self._push = self._leans(planar)

    @property
    def carries(self):
        """Whether any load comes down through a member that rises, for the frame to lean under."""
        return bool(self._push.any())

    def _pushing(self, axes, planar):
        """What a compression of 1 N in each beam does as its nodes move: the forces with which it
        pushes them further, in global axes, (beams, 12, 12); and in each that is squeezed
        unevenly, what 1 N more at its end than at its start adds to them."""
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
        return [np.einsum("bki,bkl,blj->bij", moves[some], np.reshape(those, (-1, 12, 12)),
                          moves[some], optimize=True)
                for some, those in ((slice(None), bends), (self._uneven, more))]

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
        lowest, nodes, moves = self._swaying(factors, np.where(between, 0.0, steep))
        if loaded.any():
            also = self._swaying(factors, np.where(between & ~loaded, 0.0, steep))
            better = (also[0] < lowest) & ~between[also[1]]
            lowest, nodes = (np.where(better, new, old)
                             for new, old in zip(also[:2], (lowest, nodes), strict=True))
            moves = np.where(better[:, None], also[2], moves)
        sways = lowest <= NEVER
        return Sway(np.where(sways, lowest, np.inf),
                    [self._ids[node] if one else None
                     for node, one in zip(nodes, sways, strict=True)],
                    np.where(sways[:, None], moves, 0.0))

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

    def _swaying(self, factors, steep):
        """The lowest factor of each combination, the place of the node that moves the most then,
        and which way it goes, with each node pushed by as much of what acts on it as ``steep``
        says."""
        ways = (self._push.shape[1] + OTHERS) * (PUSHES + 1)
        most = max(1, TOGETHER // (len(self._free) * ways))
        # Nothing turns a node.
        weight = np.where(self._free, np.outer(steep, [1, 1, 1, 0, 0, 0]).ravel(), 0.0)
        found = [self._together(factors[:, first:first + most], weight[:, None, None])
                 for first in range(0, factors.shape[1], most)]
        return [np.concatenate(part) for part in zip(*found, strict=True)]

    def _together(self, factors, weight):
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
        shapes = shapes.reshape(len(self._ids), 6, count)[:, :3]
        far = np.linalg.norm(shapes, axis=1)
        nodes = (far >= far.max(axis=0) * (1 - 1e-3)).argmax(axis=0)
        moves = shapes[nodes, :, np.arange(count)]
        return lowest, nodes, moves / np.maximum(np.linalg.norm(moves, axis=1, keepdims=True),
                                                 np.finfo(float).tiny)

    # ---- what leaning adds to the forces -----------------------------------------------------

    def second_order(self, factors, times=1.0, of=None, along=None):
        """The SecondOrder of the combinations, where what acts pushes the leaning frame ``times``
        as hard as it does. That is 1 for the frame as it is. One with a part of its stiffness
        leans under its loads as the whole one does under so many times more, so it is 1 over
        that part; and 1.6 times that for loads that have to be safe 1.6 times over.

        A combination can have several analyses, each with other notional loads: ``of``
        (analyses,) says which combination each is of, and ``along`` (2, analyses) how much of the
        load that comes down at each node pushes sideways there as well, along X and along Y.
        Without them there is one of each, with none."""
        of = np.arange(factors.shape[1]) if of is None else np.asarray(of)
        along = np.zeros((2, len(of))) if along is None else np.asarray(along)
        pushing = times * factors
        middle, more = -self._cases.axial @ pushing, self._more @ pushing
        stands = self._stands(np.stack([middle - more / 2, middle + more / 2]))
        pushing[:, ~stands] = 0.0
        if self._leant is None:
            self._leant = self._settled(self._push[:, :2])
        starts = np.zeros((len(self._beams), 6, len(of)))
        most = max(1, AT_ONCE // len(self._beams))
        for first in range(0, len(of), most):
            some = slice(first, first + most)
            starts[:, :, some] = self._added(factors[:, of[some]], pushing[:, of[some]],
                                             along[:, some])
        return SecondOrder(starts, stands)

    def _stands(self, squeeze):
        """Whether the frame holds itself up with the ``squeeze`` at both ends of its beams,
        (ends, beams, combinations), (combinations,). One that does under the most that each end
        has in any of them does so under each of them, as less of it never makes a frame fall."""
        if self._holds(squeeze.max(axis=2)):
            return np.ones(squeeze.shape[2], dtype=bool)
        if squeeze.shape[2] == 1:
            return np.zeros(1, dtype=bool)
        half = squeeze.shape[2] // 2
        return np.concatenate([self._stands(squeeze[:, :, :half]),
                               self._stands(squeeze[:, :, half:])])

    def _holds(self, squeeze):
        """Whether the frame pushes back whichever way its nodes go, with the ``squeeze`` at both
        ends of its beams, (ends, beams)."""
        jobs.check()
        free, own = self._free, self._pushes * squeeze.mean(axis=0)[:, None, None]
        if len(some := self._uneven):
            own[some] += self._more_pushes * np.diff(squeeze[:, some], axis=0)[0][:, None, None]
        at = np.repeat(self._dofs, 12, axis=1).ravel(), np.tile(self._dofs, 12).ravel()
        left = (self._K - sp.csc_matrix((own.ravel(), at), shape=self._K.shape))[free][:, free]
        scale = sp.diags(1 / np.sqrt(self._K.diagonal()[free]))
        return linalg.positive_definite(scale @ left @ scale)

    def _added(self, factors, pushing, along):
        """What the lean and notional loads add to the start of each beam in some analyses, whose
        combinations are ``factors``, and push the frame as it leans as those in ``pushing``."""
        more = sum(self._leant[:, lean] @ factors * part
                   for lean, part in enumerate(along[:self._leant.shape[1]]))
        first = self._cases.u @ factors + more
        further = self._leaning_on(pushing, first)
        return self._starts(more + further, pushing, first + further)

    def _leaning_on(self, pushing, first):
        """How much further than ``first`` (dofs, analyses) the nodes of a frame that stands go as
        the combinations in ``pushing`` push them on, until the frame holds them there.

        These are conjugate gradients, by the stiffness of the frame as it was drawn, for each
        analysis by itself. They get there in about as many steps as there are ways to lean in
        which the push is anything to that stiffness, and those are few."""
        def on(moved):
            return self._on_nodes(self._pushed(pushing, moved[:, None]))[:, 0]
        left = on(first)
        more, step = np.zeros_like(left), self._settled(left)
        held, size = left.copy(), (left * step).sum(axis=0)  # held: what the step takes
        enough = CLOSELY**2 * (first * (self._K @ first)).sum(axis=0)
        for _ in range(STEPS):
            going = size > enough
            if not going.any():
                return more
            force = held - on(step)
            part = np.divide(size, (step * force).sum(axis=0), out=np.zeros(len(size)),
                             where=going)
            more += part * step
            left -= part * force
            next_ = self._settled(left)
            new = (left * next_).sum(axis=0)
            again = np.divide(new, size, out=np.zeros(len(size)), where=going)
            step, held = next_ + again * step, left + again * held
            size = np.where(going, new, size)
        raise np.linalg.LinAlgError("how far the frame leans didn't settle")

    def _starts(self, further, pushing, moved):
        """The forces on the start of each beam in its own axes, (beams, 6, analyses), as its
        nodes go ``further``, and the combinations in ``pushing`` push those that have ``moved``.
        The shears are those across the beam as it leans, so that they go with its moments."""
        found = np.zeros((len(self._beams), 6, further.shape[1]))
        pushed = self._pushed(pushing, moved[:, None])[:, :, 0]
        for row, beam in enumerate(self._beams):
            jobs.check()
            k, _, _, T, L = assembly.local_element(self._model, beam)
            ends = k @ (T @ further[self._dofs[row]]) - T @ pushed[row]
            found[row] = ends[:6]
            found[row, 1] = (ends[5] + ends[11]) / L
            found[row, 2] = -(ends[4] + ends[10]) / L
        return found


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

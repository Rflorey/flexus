"""How near a frame is to swaying over under its loads, and what its leaning adds to the forces in
it.

Loads that a frame carries down push it further over once it leans: it resists that with its
stiffness against leaning, and at some number of times the loads, αcr in EN 1993-1-1 (5.2.1), no
longer can. While that is large, an analysis of the frame as it was drawn, as every other analysis
here is, has nearly all the moments. As it comes down, those that the lean adds grow.

Leaning looks at a frame in both ways, for any number of combinations of its load cases at once.

sway() finds the factor. The lowest buckling factor (buckling.py) isn't it, as that is mostly of a
member that buckles between its joints. Here the frame leans the way that what its columns carry
leans it, turned to push sideways where they take it up: along X, along Y and round about Z. Of all
the ways to put these three together, the one that needs the least load to go on by itself is the
way it sways (the Rayleigh-Ritz method). Its factor is a little above that of the exact shape: by
1.3 % for a post that stands free, and by a few percent for a frame of several storeys.

second_order() finds what the lean adds. It solves the frame again with what the axial force in
every beam does as the beam moves (its geometric stiffness, as in buckling.py), taken from the
loads as they act on the frame as it was drawn. So it has what a frame's sway adds, and any joint's
that moves by itself (P-Δ). Of what a compression adds between the ends of a member as that bows
(P-δ), it has the part that bends its ends, but not the moments along it: those are for the checks
of the member.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

from ...core import geometry, jobs, linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["ALONG_X", "ALONG_Y", "ASKEW", "TWISTING", "Leaning", "SecondOrder", "Sway",
           "solve_sway"]

#: A member counts as a column, or a part of one, if it rises by more than 45 degrees.
STEEP = np.sqrt(0.5) + 1e-9

#: Which way a frame sways: along X, along Y, round about Z, or in a way that is none of these.
ALONG_X, ALONG_Y, TWISTING, ASKEW = range(4)
#: A sway is one of these if more than this part of what it takes is that way.
MOSTLY = 0.8
#: How many beams to work out at once, and how many beams times combinations.
AT_ONCE, TOGETHER = 1000, 400_000
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9
#: How closely second_order() finds how far the nodes move, as a part of how far they did at
#: first, and in how many steps it has to.
CLOSE, STEPS = 1e-8, 200


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the times its loads that it takes
    (inf where they hold the frame upright, as tension does), and which ``way``, one of ALONG_X,
    ALONG_Y, TWISTING and ASKEW."""

    factors: np.ndarray
    way: np.ndarray

    @property
    def lowest(self):
        """The place of the combination with the lowest factor: the first, of some with the same."""
        return int((self.factors <= self.factors.min() * (1 + 1e-9)).argmax())


@dataclass
class SecondOrder:
    """What a frame's leaning adds to the forces in it: ``starts`` (beams, 6, combinations), to
    what acts on the start of each beam (CaseResults.ends), in its own axes; and whether the
    frame ``stands`` under each combination, (combinations,). Where it doesn't, there are no such
    forces, and ``starts`` has only what notional loads do to the frame as it was drawn."""

    starts: np.ndarray
    stands: np.ndarray


def solve_sway(model, cases, factors, planar=False):
    """The Sway of ``model`` in each of the combinations in ``factors`` (a row to a load case, a
    column to a combination) of the load cases whose CaseResults for it are ``cases``. A frame
    that is ``planar``, in the X–Z plane, sways along X alone."""
    return Leaning(model, cases, planar).sway(factors)


class Leaning:
    """A frame, ``model``, that leans under what it carries in the load cases whose CaseResults
    for it are ``cases``. One that is ``planar``, in the X–Z plane, leans along X alone.

    The combinations that its methods take are the columns of a matrix ``factors`` that has a row
    to each load case."""

    def __init__(self, model, cases, planar=False):
        self._cases, self._beams = cases, list(model.beams.values())
        self._K, _, ids = model.assemble()
        self._model, self._free = model, ~assembly.constrained(model, ids)
        index = {n: i for i, n in enumerate(ids)}
        self._dofs = np.array([assembly.beam_dofs(beam, index) for beam in self._beams])
        axes = [geometry.local_axes(model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)
                for beam in self._beams]
        self._pushes = self._pushing(axes, planar)
        self._factors = None
        xy = np.array([model.nodes[n][:2] for n in ids], dtype=float)
        x, y = (xy - xy.mean(axis=0)).T
        leans = ((1, 0),) if planar else ((1, 0), (0, 1), (-y, x))
        down = self._taken_up(index, axes)
        push = np.zeros((len(ids), 6, len(leans), down.shape[1]))
        for lean, sideways in enumerate(leans):
            for axis, part in enumerate(sideways):
                push[:, axis, lean] = np.multiply(part, down.T).T
        self._push = push.reshape(6 * len(ids), len(leans), -1)
        self._push[~self._free] = 0.0
        #: Whether it has any columns that take a load up, for it to lean under.
        self.carries = bool(self._push.any())
        self._leant = np.zeros_like(self._push)
        if self.carries:
            size = self._push.shape
            self._leant = self._settled(self._push.reshape(size[0], -1)).reshape(size)

    def _pushing(self, axes, planar):
        """What a compression of 1 N in each beam does as its nodes move: the forces with which it
        pushes them further, in global axes, (beams, 12, 12)."""
        ends = assembly.released_ends(self._model, planar)
        moves, bends = [], []
        for beam, (R, L) in zip(self._beams, axes, strict=True):
            jobs.check()
            # A released end goes where its beam is in equilibrium.
            released, s = ends.moves.get(beam.id), beam.section
            moves.append(element.transformation(R) if released is None else released[:, :12])
            bends.append(element.geometric_stiffness(1.0, s.A, s.Iy, s.Iz, L))
        moves = np.array(moves)
        return np.einsum("bki,bkl,blj->bij", moves, np.array(bends), moves, optimize=True)

    def _taken_up(self, index, axes):
        """The load that the columns take up at each node in each load case, (nodes, cases): what
        the one below carries more than the one above. The rest of the frame hangs on them, and
        would only bend out of the way of a push of its own."""
        down = np.zeros((len(index), self._cases.ends.shape[2]))
        for beam, (R, _), ends in zip(self._beams, axes, self._cases.ends, strict=True):
            if abs(R[0, 2]) > STEEP:
                down[index[beam.n1]] -= R[:, 2] @ ends[:3]
                down[index[beam.n2]] -= R[:, 2] @ ends[6:9]
        return down

    def _settled(self, forces):
        """How far each of the ``forces`` (dofs, any) moves the frame as it was drawn."""
        free, moved = self._free, np.zeros_like(forces)
        jobs.check()  # neither of these can be stopped part-way
        if self._factors is None:
            self._factors = linalg.factors(self._K[free][:, free].tocsc())
            jobs.check()
        moved[free] = self._factors.solve(forces[free])
        return moved

    # ---- how near it is to swaying over ------------------------------------------------------

    def sway(self, factors):
        """The Sway of each combination."""
        # Each lean is of what the loads of a combination push it by, together.
        push, u = self._push @ factors, self._leant @ factors
        stiffness = np.einsum("dic,djc->cij", u, push)
        found = [_least(k, g) for k, g in zip(stiffness, self._loads(factors, u), strict=True)]
        return Sway(np.array([factor for factor, _ in found]), np.array([way for _, way in found]))

    def _loads(self, factors, u):
        """What the axial forces of each combination do as the frame leans by its shapes ``u``
        (dofs, leans, combinations): the work of any two of them together, positive where
        compression pushes it further, (combinations, leans, leans)."""
        squeeze = -self._cases.axial @ factors
        found = np.zeros((factors.shape[1], u.shape[1], u.shape[1]))
        for first in range(0, len(self._beams), AT_ONCE):
            jobs.check()
            some = slice(first, first + AT_ONCE)
            moved = u[self._dofs[some]]
            pushed = np.einsum("bde,beic->bdic", self._pushes[some], moved, optimize=True)
            found += np.einsum("bdic,bdjc->cij", moved * squeeze[some][:, None, None], pushed,
                               optimize=True)
        return found

    # ---- what leaning adds to the forces -----------------------------------------------------

    def second_order(self, factors, times=1.0, notional=None):
        """The SecondOrder of each combination, where what acts pushes the leaning frame ``times``
        as hard as it does. That is 1 for the frame as it is. One with a part of its stiffness
        leans under its loads as the whole one does under so many times more, so it is 1 over
        that part; and 1.6 times that for loads that have to be safe 1.6 times over.

        ``notional`` (2, combinations) is how much of the load that the columns take up at each
        node pushes sideways there as well, along X and along Y, none if it is left out."""
        count = factors.shape[1]
        starts, stands = np.zeros((len(self._beams), 6, count)), np.zeros(count, dtype=bool)
        most = max(1, TOGETHER // max(len(self._beams), 1))
        for first in range(0, count, most):
            some = slice(first, first + most)
            starts[:, :, some], stands[some] = self._added(
                factors[:, some], times, None if notional is None else notional[:, some])
        return SecondOrder(starts, stands)

    def _added(self, factors, times, notional):
        squeeze = -times * (self._cases.axial @ factors)
        more = np.zeros((len(self._free), factors.shape[1]))
        if notional is not None:
            for lean, part in enumerate(notional[:self._leant.shape[1]]):
                more += self._leant[:, lean] @ factors * part
        first = self._cases.u @ factors + more
        further, stands = self._leaning_on(squeeze, first)
        # Any way that the loads don't start the frame on by themselves counts too.
        stands &= self.sway(factors).factors > times
        further[:, ~stands] = 0.0
        squeeze = np.where(stands, squeeze, 0.0)
        return self._starts(more + further, squeeze, first + further), stands

    def _pushed(self, squeeze, moved):
        """The forces with which beams that have a ``squeeze`` (beams, combinations) in them push
        the frame further once its nodes have ``moved`` (dofs, combinations): in each beam, (beams,
        12, combinations)."""
        own = np.einsum("bij,bjc->bic", self._pushes, moved[self._dofs], optimize=True)
        return own * squeeze[:, None]

    def _on_nodes(self, own):
        """The forces ``own`` of the beams, (beams, 12, combinations), on the nodes' free dofs."""
        if not hasattr(self, "_gather"):
            size = self._dofs.size
            self._gather = sp.csr_matrix((np.ones(size), (self._dofs.ravel(), np.arange(size))),
                                         shape=(len(self._free), size))
        found = self._gather @ own.reshape(self._dofs.size, -1)
        found[~self._free] = 0.0
        return found

    def _leaning_on(self, squeeze, first):
        """How much further than ``first`` (dofs, combinations) the nodes go as the ``squeeze`` in
        the beams pushes them on, until the frame holds them there; and whether it does.

        These are conjugate gradients, by the stiffness of the frame as it was drawn, for each
        combination by itself. They get there in about as many steps as there are ways to lean in
        which the push is anything to that stiffness, and those are few. A frame that doesn't
        stand shows itself on the way: some movement takes no force at all."""
        left = self._on_nodes(self._pushed(squeeze, first))
        more, stands = np.zeros_like(left), np.ones(left.shape[1], dtype=bool)
        step = self._settled(left)
        held, size = left.copy(), (left * step).sum(axis=0)  # held: what the step takes
        enough = CLOSE**2 * (first * (self._K @ first)).sum(axis=0)
        for _ in range(STEPS):
            going = stands & (size > enough)
            if not going.any():
                break
            force = held - self._on_nodes(self._pushed(squeeze, step))
            work = (step * force).sum(axis=0)
            stands &= ~going | (work > 0)
            going &= stands
            along = np.where(going, size / np.where(going, work, 1.0), 0.0)
            more += along * step
            left -= along * force
            next_ = self._settled(left)
            new = (left * next_).sum(axis=0)
            again = np.where(going, new / np.where(going, size, 1.0), 0.0)
            step, held = next_ + again * step, left + again * held
            size = np.where(going, new, size)
        return more, stands & (size <= enough)

    def _starts(self, further, squeeze, moved):
        """The forces on the start of each beam in its own axes, (beams, 6, combinations), as its
        nodes go ``further``, with a ``squeeze`` in it that pushes the nodes that have ``moved``.
        The shears are those across the beam as it leans, so that they go with its moments."""
        found = np.zeros((len(self._beams), 6, further.shape[1]))
        for row, beam in enumerate(self._beams):
            jobs.check()
            k, _, _, T, L = assembly.local_element(self._model, beam)
            dofs = self._dofs[row]
            ends = k @ (T @ further[dofs]) - T @ (self._pushes[row] @ moved[dofs] * squeeze[row])
            found[row] = ends[:6]
            found[row, 1] = (ends[5] + ends[11]) / L
            found[row, 2] = -(ends[4] + ends[10]) / L
        return found


def _least(stiffness, loads):
    """The lowest factor of loads whose work ``loads`` is as much as that of the ``stiffness``, in
    any mix of the shapes that the two matrices are of, and which way that is."""
    size = np.sqrt(np.maximum(np.diag(stiffness), 0.0))
    used = np.flatnonzero(size > ROUNDING * size.max()) if size.any() else []
    if not len(used):
        return np.inf, ASKEW
    scale = np.outer(size[used], size[used])
    stiffness, loads = (part[np.ix_(used, used)] / scale for part in (stiffness, loads))
    own, shapes = np.linalg.eigh((stiffness + stiffness.T) / 2)
    keep = own > ROUNDING * own.max()  # two of the leans can be the same
    basis = shapes[:, keep] / np.sqrt(own[keep])
    parts, mixes = np.linalg.eigh(basis.T @ (loads + loads.T) / 2 @ basis)
    if parts[-1] <= ROUNDING * np.abs(parts).max():
        return np.inf, ASKEW
    mix = (basis @ mixes[:, -1])**2
    most = int(mix.argmax())
    return 1.0 / parts[-1], int(used[most]) if mix[most] > MOSTLY * mix.sum() else ASKEW

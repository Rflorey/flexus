"""How near a frame is to swaying over under its loads.

Loads that a frame carries down push it further over once it leans: it resists that with its
stiffness against leaning, and at some number of times the loads, αcr in EN 1993-1-1 (5.2.1), no
longer can. While that is large, an analysis of the frame as it was drawn, as every analysis here
is, has nearly all the moments. As it comes down, those that the lean adds grow.

The lowest buckling factor (buckling.py) isn't it, as that is mostly of a member that buckles
between its joints. Here the frame leans the way that what its columns carry leans it, turned to
push sideways where they take it up: along X, along Y and round about Z. Of all the ways to put
these three together, the one that needs the least load to go on by itself is the way it sways
(the Rayleigh-Ritz method). Its factor is a little above that of the exact shape: by 1.3 % for a
post that stands free, and by a few percent for a frame of several storeys.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ...core import geometry, jobs, linalg
from .. import assembly
from ..elements import beam as element

__all__ = ["ALONG_X", "ALONG_Y", "ASKEW", "TWISTING", "Sway", "solve_sway"]

#: A member counts as a column, or a part of one, if it rises by more than 45 degrees.
STEEP = np.sqrt(0.5) + 1e-9

#: Which way a frame sways: along X, along Y, round about Z, or in a way that is none of these.
ALONG_X, ALONG_Y, TWISTING, ASKEW = range(4)
#: A sway is one of these if more than this part of what it takes is that way.
MOSTLY = 0.8
#: How many beams to work out at once.
AT_ONCE = 1000
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the times its loads that it takes
    (inf where they hold the frame upright, as tension does), and which ``way``, one of ALONG_X,
    ALONG_Y, TWISTING and ASKEW."""

    factors: np.ndarray
    way: np.ndarray

    @property
    def lowest(self):
        """The place of the combination with the lowest factor."""
        return int(self.factors.argmin())


def solve_sway(model, cases, factors, planar=False):
    """The Sway of ``model`` in each of the combinations in ``factors`` (a row to a load case, a
    column to a combination) of the load cases whose CaseResults for it are ``cases``. A frame
    that is ``planar``, in the X–Z plane, sways along X alone."""
    K, _, ids = model.assemble()
    free = ~assembly.constrained(model, ids)
    axes = [geometry.local_axes(model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)
            for beam in model.beams.values()]
    down = _taken_up(model, cases, ids, axes)
    xy = np.array([model.nodes[n][:2] for n in ids], dtype=float)
    x, y = (xy - xy.mean(axis=0)).T
    leans = ((1, 0),) if planar else ((1, 0), (0, 1), (-y, x))
    push = np.zeros((len(ids), 6, len(leans), down.shape[1]))
    for lean, sideways in enumerate(leans):
        for axis, part in enumerate(sideways):
            push[:, axis, lean] = np.multiply(part, down.T).T
    push = push.reshape(6 * len(ids), len(leans), -1)
    push[~free] = 0.0
    u = np.zeros_like(push)
    if push.any():
        Kff = K[free][:, free].tocsc()
        jobs.check()  # the solve can't be stopped part-way
        u[free] = linalg.solve(Kff, push[free].reshape(free.sum(), -1)).reshape(u[free].shape)
    # Each is of the leans that the loads of a combination give, together.
    push, u = push @ factors, u @ factors
    stiffness = np.einsum("dic,djc->cij", u, push)
    loads = _loads(model, cases, factors, ids, axes, u, planar)
    found = [_least(k, g) for k, g in zip(stiffness, loads, strict=True)]
    return Sway(np.array([factor for factor, _ in found]), np.array([way for _, way in found]))


def _taken_up(model, cases, ids, axes):
    """The load that the columns take up at each node in each load case, (nodes, cases): what the
    one below carries more than the one above. The rest of the frame hangs on them, and would
    only bend out of the way of a push of its own."""
    index = {n: i for i, n in enumerate(ids)}
    down = np.zeros((len(ids), cases.ends.shape[2]))
    for beam, (R, _), ends in zip(model.beams.values(), axes, cases.ends, strict=True):
        if abs(R[0, 2]) > STEEP:
            down[index[beam.n1]] -= R[:, 2] @ ends[:3]
            down[index[beam.n2]] -= R[:, 2] @ ends[6:9]
    return down


def _loads(model, cases, factors, ids, axes, u, planar):
    """What the axial forces of each combination do as the frame leans by its shapes ``u`` (dofs,
    leans, combinations): the work of any two of them together, positive where compression
    pushes it further, (combinations, leans, leans)."""
    index = {n: i for i, n in enumerate(ids)}
    ends = assembly.released_ends(model, planar)
    squeeze = -cases.axial @ factors
    beams = list(model.beams.values())
    found = np.zeros((factors.shape[1], u.shape[1], u.shape[1]))
    for first in range(0, len(beams), AT_ONCE):
        some = slice(first, first + AT_ONCE)
        moves, bends = [], []
        for beam, (R, L) in zip(beams[some], axes[some], strict=True):
            jobs.check()
            # A released end goes where its beam is in equilibrium.
            released, s = ends.moves.get(beam.id), beam.section
            moves.append(element.transformation(R) if released is None else released[:, :12])
            bends.append(element.geometric_stiffness(1.0, s.A, s.Iy, s.Iz, L))
        dofs = np.array([assembly.beam_dofs(beam, index) for beam in beams[some]])
        moved = np.einsum("bde,beic->bdic", np.array(moves), u[dofs], optimize=True)
        bent = np.einsum("bde,beic->bdic", np.array(bends), moved, optimize=True)
        found += np.einsum("bdic,bdjc->cij", moved * squeeze[some][:, None, None], bent,
                           optimize=True)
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

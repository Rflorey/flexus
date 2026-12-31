"""A frame as it was drawn, with what its load cases do to it: what the analyses of how it leans
start from. sway.py finds how near it is to swaying over, and second_order.py what its leaning adds
to the forces in it. Both move it on a little, many times over, and how far a push takes it goes by
the stiffness that it has as it was drawn.
"""

from __future__ import annotations

from functools import cached_property

import numpy as np
import scipy.sparse as sp

from ...core import geometry, jobs, linalg
from .. import assembly

__all__ = ["Drawn"]


class Drawn:
    """The frame ``model``, with ``cases``, the CaseResults of its load cases. One that is
    ``planar``, in the X–Z plane, leans along X alone.

    ``K`` is its stiffness, ``ids`` are its nodes in the order that this has them in, and ``free``
    (dofs,) says which of their dofs nothing holds. ``beams`` are its beams, ``dofs`` (beams, 12)
    those of the nodes at the ends of each, ``ways`` (beams, 3, 3) the axes of each, a row to each
    axis, and ``along`` (beams, 3) the first of them, which goes from its start to its end.
    ``more`` (beams, cases) is by how much more each load case squeezes the end of a beam than its
    start, as what acts along it adds up."""

    def __init__(self, model, cases, planar=False):
        self.model, self.cases, self.planar = model, cases, planar
        self.beams = list(model.beams.values())
        self.K, _, self.ids = model.assemble()
        self.free = ~assembly.constrained(model, self.ids)
        index = {n: i for i, n in enumerate(self.ids)}
        self.dofs = np.array([assembly.beam_dofs(beam, index) for beam in self.beams])
        self.ways = np.array([geometry.local_axes(
            model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)[0]
            for beam in self.beams])
        self.along = self.ways[:, 0]
        self.more = cases.w[:, 0] * cases.lengths[:, None]
        size = self.dofs.size
        self._gather = sp.csr_matrix((np.ones(size), (self.dofs.ravel(), np.arange(size))),
                                     shape=(len(self.free), size))
        self._factors = None

    @cached_property
    def leans(self):
        """What each load case pushes the frame by as it leans by 1, along X, along Y and round
        about Z, or along X alone, (dofs, leans, cases). What comes down through a member pushes
        its upper end over, and its lower end back."""
        at = np.array([self.model.nodes[n] for n in self.ids], dtype=float)
        x, y, _ = (at - at.mean(axis=0)).T
        ends = self.dofs[:, 0] // 6, self.dofs[:, 6] // 6
        x, y = ((part[ends[0]] + part[ends[1]]) / 2 for part in (x, y))
        leans = ((1, 0),) if self.planar else ((1, 0), (0, 1), (-y, x))
        down = -self.cases.axial * self.along[:, 2:]
        own = np.zeros((len(self.beams), 12, len(leans), down.shape[1]))
        for lean, sideways in enumerate(leans):
            for axis, part in enumerate(sideways):
                own[:, 6 + axis, lean] = np.multiply(part, down.T).T
                own[:, axis, lean] = -own[:, 6 + axis, lean]
        return self.on_nodes(own)

    @property
    def carries(self):
        """Whether any load comes down through a member that rises, for the frame to lean under."""
        return bool(self.leans.any())

    def settled(self, forces):
        """How far each of the ``forces`` (dofs, …) on the nodes moves them."""
        free, moved = self.free, np.zeros(forces.shape)
        if not free.any():
            return moved  # as in a beam that is built in at both ends
        jobs.check()  # neither of these can be stopped part-way
        if self._factors is None:
            self._factors = linalg.symmetric_factors(self.K[free][:, free])
            jobs.check()
        moved[free] = self._factors.solve(forces[free].reshape(free.sum(), -1)).reshape(
            moved[free].shape)
        return moved

    def on_nodes(self, own):
        """The forces ``own`` of the beams, (beams, 12, …), on the nodes' free dofs."""
        found = self._gather @ own.reshape(self.dofs.size, -1)
        found[~self.free] = 0.0
        return found.reshape(len(self.free), *own.shape[2:])

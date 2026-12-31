"""A frame as it was drawn, with what its load cases do to it: what the analyses of how it leans
start from. sway.py finds how near it is to swaying over, and second_order.py what its leaning adds
to the forces in it. Both move it on a little, many times over, and how far a push takes it goes by
the stiffness that it has as it was drawn.
"""

from __future__ import annotations

import math
from copy import copy
from dataclasses import replace
from functools import cached_property

import numpy as np
import scipy.sparse as sp

from ...core import geometry, jobs, linalg
from .. import assembly

__all__ = ["Drawn"]

#: What rises by less than this part of its length is level.
LEVEL = 0.01
#: The least part of the members, by their length in plan, that go along a line of the frame or
#: square to it, to within 1 degree; and how many steps there are in a degree.
LINES, STEPS = 0.18, 10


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

    def softer(self, left):
        """The same frame under the same forces, whose beams have only the part ``left`` (beams,)
        of their stiffness in bending."""
        model = copy(self.model)
        model.beams = {bid: beam if part == 1 else replace(beam, section=replace(
            beam.section, Iy=part * beam.section.Iy, Iz=part * beam.section.Iz))
            for (bid, beam), part in zip(model.beams.items(), left.tolist(), strict=True)}
        return Drawn(model, self.cases, self.planar)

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
        return self._pushed(-self.cases.axial * self.along[:, 2:], leans)

    @property
    def pushes(self):
        """What each load case pushes the frame by along X and along Y, or along X alone, (dofs,
        ways, cases), if it pushes sideways as well by as much as it presses down, where it comes
        in. All that comes down through a member that rises pushes its upper end over, and its lower
        end back, whether as an axial force or as a shear, so that nothing is left at a joint where
        no load comes in. Level members only bring their loads to the ones that rise."""
        forces = self.cases.ends.reshape(len(self.beams), 4, 3, -1)[:, [0, 2]]
        start, end = np.einsum("beac,ba->ebc", forces, self.ways[:, :, 2])
        down = np.where(np.abs(self.along[:, 2:]) > LEVEL, (start - end) / 2, 0.0)
        return self._pushed(down, ((1, 0),) if self.planar else ((1, 0), (0, 1)))

    def _pushed(self, down, leans):
        """What comes ``down`` through the beams from their ends to their starts, (beams, cases),
        pushes the nodes by as those lean by so much along X and along Y, in some ``leans``: (dofs,
        leans, cases)."""
        own = np.zeros((len(self.beams), 12, len(leans), down.shape[1]))
        for lean, sideways in enumerate(leans):
            for axis, part in enumerate(sideways):
                own[:, 6 + axis, lean] = np.multiply(part, down.T).T
                own[:, axis, lean] = -own[:, 6 + axis, lean]
        return self.on_nodes(own)

    @property
    def lines(self):
        """The ways in plan that the frame is built along, unit vectors (lines, 2): those that at
        least LINES of its members go, and the ones square to them. It may be built along several,
        as one with five or six sides is, or along none, as a round one is, for which these are X
        and Y and the ways halfway between them. Posts alone go by their own axes, and a frame that
        is planar is along X."""
        if self.planar:
            return np.array([[1.0, 0.0]])
        plan = self.along[:, :2]
        if (np.hypot(*plan.T) < LEVEL).all():
            plan = self.ways[:, 1, :2]
        turned = np.degrees(np.arctan2(plan[:, 1], plan[:, 0])) % 90
        goes = np.bincount(np.rint(turned * STEPS).astype(int) % (90 * STEPS),
                           np.hypot(*plan.T) * self.cases.lengths, 90 * STEPS)
        least, window, ways = LINES * goes.sum(), np.arange(-STEPS, STEPS + 1), []
        while True:
            near = sum(np.roll(goes, shift) for shift in window)
            at = near.argmax()
            if not near[at] >= least > 0:
                break
            there = (at + window) % (90 * STEPS)
            ways.append(at + (window * goes[there]).sum() / near[at])
            goes[there] = 0.0
        ways = np.radians(np.array(ways or [0, 45 * STEPS]) / STEPS)
        square = np.stack([ways, ways + math.pi / 2], axis=1).ravel()
        return np.round(np.stack([np.cos(square), np.sin(square)], axis=1), 12) + 0.0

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

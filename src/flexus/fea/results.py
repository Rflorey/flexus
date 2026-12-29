"""Results of the static, modal and buckling analyses."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..core.dofs import DOF_NAMES
from . import assembly, model  # model only names the type of _model (an import cycle)

__all__ = ["BucklingResult", "ModalResult", "StaticResult"]


@dataclass
class StaticResult:
    """Displacements, reactions and member results from ``Model.solve_static``.

    Member results are computed on request from the model as it stands when
    you call them, so change the model only after you are done with a result.

    Sign convention for internal forces (stress resultants on the positive
    face of a section, in the member's local axes): N is positive in tension,
    Vy and Vz are shears along local y and z, T is torque about x, and My and
    Mz are bending moments about local y and z by the right-hand rule. They
    satisfy dMz/dx = -Vy and dMy/dx = +Vz when no moment load is applied.
    """

    node_ids: list
    displacements: dict   # node id -> array of 6
    reactions: dict       # node id -> array of 6 (zero at free dofs)
    _model: model.Model = field(repr=False, default=None)
    _u: np.ndarray = field(repr=False, default=None)

    def u(self, node, dof):
        return self.displacements[node][DOF_NAMES.index(dof)]

    def reaction(self, node, dof):
        return self.reactions[node][DOF_NAMES.index(dof)]

    def end_forces(self, beam_id):
        """Forces and moments the nodes apply to a member, as a 12-vector in local axes.

        Order: [N1, Vy1, Vz1, T1, My1, Mz1, N2, Vy2, Vz2, T2, My2, Mz2].
        """
        return assembly.member_end_forces(self._model, beam_id, self._u, self.node_ids,
                                          self._node_index)

    @property
    def _node_index(self):
        # Each node's place in node_ids, worked out once for each list node_ids is given:
        # built again for every member, it made the member results of a large model take
        # minutes.
        built = getattr(self, "_built_index", None)
        if built is None or built[0] is not self.node_ids:
            built = self._built_index = (self.node_ids,
                                         {n: i for i, n in enumerate(self.node_ids)})
        return built[1]

    def axial_force(self, beam_id):
        """Axial force in a member, positive in tension (mean of the two ends)."""
        f = self.end_forces(beam_id)
        return 0.5 * (f[6] - f[0])

    def internal_forces(self, beam_id, n=11):
        """Internal forces at ``n`` stations along a member.

        Returns a dict of arrays: ``x`` (distance from node 1), ``N``, ``Vy``,
        ``Vz``, ``T``, ``My``, ``Mz``.
        """
        if n < 2:
            raise ValueError("need at least two stations")
        beam = self._model.beams[beam_id]
        _, L = self._model.beam_axes(beam_id)
        f = self.end_forces(beam_id)
        wx, wy, wz = self._model._beam_loads.get(beam_id, np.zeros(3))
        x = np.linspace(0.0, L, n)
        return {
            "x": x,
            "N": -(f[0] + wx * x),
            "Vy": -(f[1] + wy * x),
            "Vz": -(f[2] + wz * x),
            "T": np.full(n, -f[3]),
            "My": -(f[4] + x * f[2] + wz * x**2 / 2.0),
            "Mz": -(f[5] - x * f[1] - wy * x**2 / 2.0),
        } if beam is not None else {}

    def stresses(self, beam_id, n=11):
        """Extreme-fiber normal stress along a member: N/A plus or minus the bending terms.

        Needs ``cy`` and ``cz`` on the section. Reports the corner fiber that
        sees both bending moments adding to the axial stress. Shear and
        torsional stresses are not included.
        """
        beam = self._model.beams[beam_id]
        s = beam.section
        if s.cy is None or s.cz is None:
            raise ValueError("section needs cy and cz (extreme-fiber distances) for stresses")
        f = self.internal_forces(beam_id, n)
        axial = f["N"] / s.A
        bending = np.abs(f["Mz"]) * s.cy / s.Iz + np.abs(f["My"]) * s.cz / s.Iy
        return {"x": f["x"], "sigma_max": axial + bending, "sigma_min": axial - bending}


@dataclass
class ModalResult:
    frequencies: np.ndarray   # Hz
    shapes: np.ndarray        # (ndof_total, nmodes), mass-normalised
    node_ids: list

    def shape_at(self, mode, node):
        i = self.node_ids.index(node)
        return self.shapes[6 * i:6 * i + 6, mode]


@dataclass
class BucklingResult:
    """Load factors are multipliers on the applied load case."""

    load_factors: np.ndarray
    shapes: np.ndarray        # (ndof_total, nmodes), normalised to unit max displacement
    node_ids: list
    #: The beams with released ends, and how far each one's ends move, in global axes, beyond
    #: where its nodes' movements and its own equilibrium put them: (beams, 12, nmodes). That is
    #: next to nothing where a member is split into several beams, and all there is of a mode in
    #: which a single beam, pinned at both ends, buckles between two nodes that stand still.
    end_beams: list = field(default_factory=list)
    end_moves: np.ndarray = field(default_factory=lambda: np.zeros((0, 12, 0)))
    #: The axial force in each beam under the loads that the factors multiply, positive in
    #: tension, (beams,), and the beams, in that order.
    axial: np.ndarray = field(default_factory=lambda: np.zeros(0))
    beam_ids: list = field(default_factory=list)

    def shape_at(self, mode, node):
        i = self.node_ids.index(node)
        return self.shapes[6 * i:6 * i + 6, mode]

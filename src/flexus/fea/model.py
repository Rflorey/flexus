"""The Model the README uses: define a frame, then solve it.

Model holds the definition: nodes, beams, supports and loads. Its methods build the
matrices with ``flexus.fea.assembly`` and solve with ``flexus.fea.analyses``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..core import geometry
from ..core.dofs import DOF_NAMES
from . import assembly
from .analyses import buckling, modal, static
from .elements import beam as element
from .materials.elastic import Material
from .sections.elastic import Section

__all__ = ["Beam", "Model"]


@dataclass
class Beam:
    id: object
    n1: object
    n2: object
    material: Material
    section: Section
    roll: float = 0.0
    up: tuple | None = None
    releases: tuple = ()
    shear: bool = False


@dataclass
class Model:
    nodes: dict = field(default_factory=dict)
    beams: dict = field(default_factory=dict)
    _supports: dict = field(default_factory=dict)
    _nodal_loads: dict = field(default_factory=dict)
    _beam_loads: dict = field(default_factory=dict)

    # ---- building the model -------------------------------------------------
    def add_node(self, nid, xyz):
        if nid in self.nodes:
            raise ValueError(f"node {nid!r} already exists")
        xyz = np.asarray(xyz, dtype=float)
        if xyz.shape != (3,) or not np.all(np.isfinite(xyz)):
            raise ValueError("node coordinates must be three finite numbers")
        self.nodes[nid] = xyz

    def add_beam(self, bid, n1, n2, material, section, roll=0.0, up=None,
                 releases=(), shear=False):
        """Add a straight beam between two existing nodes.

        ``releases`` lists local dofs freed at an end, such as ``("rz2",)`` for
        a pin about local z at node 2. ``shear=True`` uses Timoshenko beam
        stiffness, which needs ``Asy`` and ``Asz`` on the section.
        """
        if bid in self.beams:
            raise ValueError(f"beam {bid!r} already exists")
        for n in (n1, n2):
            if n not in self.nodes:
                raise KeyError(f"unknown node {n!r}")
        if n1 == n2:
            raise ValueError("a beam needs two different nodes")
        if shear and (section.Asy is None or section.Asz is None):
            raise ValueError("shear=True needs Asy and Asz on the section")
        rel = tuple(element.release_indices(releases))
        beam = Beam(bid, n1, n2, material, section, roll, up, rel, shear)
        self.beams[bid] = beam
        try:
            # catches bad geometry and mechanisms
            assembly.local_element(self, beam, with_mass=True)
        except ValueError:
            del self.beams[bid]
            raise

    def fix(self, nid, dofs="all"):
        """Restrain dofs at a node. ``dofs`` is 'all' or names like ('ux','uy')."""
        if nid not in self.nodes:
            raise KeyError(f"unknown node {nid!r}")
        names = DOF_NAMES if dofs == "all" else tuple(dofs)
        for n in names:
            if n not in DOF_NAMES:
                raise ValueError(f"unknown dof {n!r}")
        self._supports.setdefault(nid, set()).update(names)

    def add_load(self, nid, **components):
        """Nodal load in global axes: fx, fy, fz, mx, my, mz."""
        if nid not in self.nodes:
            raise KeyError(f"unknown node {nid!r}")
        keys = {"fx": 0, "fy": 1, "fz": 2, "mx": 3, "my": 4, "mz": 5}
        v = self._nodal_loads.setdefault(nid, np.zeros(6))
        for k, val in components.items():
            if k not in keys:
                raise ValueError(f"unknown load component {k!r}")
            v[keys[k]] += val

    def add_uniform_load(self, bid, wx=0.0, wy=0.0, wz=0.0, local=True):
        """Uniform line load on a beam, force per length.

        With ``local=True`` the components act along the beam's local axes,
        otherwise along global X, Y, Z.
        """
        R, _ = self.beam_axes(bid)
        w = np.array([wx, wy, wz], dtype=float)
        if not local:
            w = R @ w
        self._beam_loads.setdefault(bid, np.zeros(3))
        self._beam_loads[bid] += w

    # ---- geometry -------------------------------------------------------------
    def beam_axes(self, bid):
        """Return ``(R, L)``: rows of R are the beam's local x, y, z axes in global
        coordinates, and L is its length."""
        beam = self.beams[bid]
        return geometry.local_axes(
            self.nodes[beam.n1], self.nodes[beam.n2], beam.roll, beam.up
        )

    # ---- matrices and solvers ---------------------------------------------------
    def assemble(self, with_mass=False):
        """Return sparse global K (and M) and the ordered node ids."""
        return assembly.assemble(self, with_mass)

    def solve_static(self):
        """Displacements, reactions and member results under the applied loads."""
        return static.solve_static(self)

    def solve_modal(self, n_modes=6):
        """Natural frequencies and mass-normalised mode shapes of the supported model.

        Mass is the consistent translational and torsional mass. Shear
        deformation and rotary inertia are not included in the mass matrix,
        even for beams that use shear-deformable stiffness.
        """
        return modal.solve_modal(self, n_modes)

    def solve_buckling(self, n_modes=3, planar=False):
        """Linear buckling load factors for the current load case.

        Solves the member axial forces from a static analysis, builds the
        geometric stiffness from them, and finds the factors that scale the
        whole load case to the point where K + factor * Kg turns singular.
        Only members in compression give buckling modes.

        ``planar=True`` is for a planar frame: a model in the X–Z plane whose nodes are all held
        against leaving it (uy, rx and rz). There a released end turns in the plane only.

        Limits: first-order axial forces only (no P-delta amplification of
        moments).
        """
        return buckling.solve_buckling(self, n_modes, planar)

"""Model definition, assembly, and the static, modal and buckling solvers."""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from . import elements
from .elements import DOF_NAMES
from .properties import Material, Section

__all__ = [
    "BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult",
]

_DENSE_LIMIT = 1500  # free dofs; above this the eigenproblems use sparse solvers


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
    _model: Model = field(repr=False, default=None)
    _u: np.ndarray = field(repr=False, default=None)

    def u(self, node, dof):
        return self.displacements[node][DOF_NAMES.index(dof)]

    def reaction(self, node, dof):
        return self.reactions[node][DOF_NAMES.index(dof)]

    def end_forces(self, beam_id):
        """Forces and moments the nodes apply to a member, as a 12-vector in local axes.

        Order: [N1, Vy1, Vz1, T1, My1, Mz1, N2, Vy2, Vz2, T2, My2, Mz2].
        """
        return self._model._member_end_forces(beam_id, self._u, self.node_ids)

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

    def shape_at(self, mode, node):
        i = self.node_ids.index(node)
        return self.shapes[6 * i:6 * i + 6, mode]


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
        rel = tuple(elements.release_indices(releases))
        beam = Beam(bid, n1, n2, material, section, roll, up, rel, shear)
        self.beams[bid] = beam
        try:
            self._local_element(beam, with_mass=True)  # catches bad geometry and mechanisms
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

    # ---- geometry and element data --------------------------------------------
    def beam_axes(self, bid):
        """Return ``(R, L)``: rows of R are the beam's local x, y, z axes in global
        coordinates, and L is its length."""
        beam = self.beams[bid]
        return elements.local_axes(
            self.nodes[beam.n1], self.nodes[beam.n2], beam.roll, beam.up
        )

    def _local_element(self, beam, with_mass=False):
        """Local k, m, equivalent nodal load f, transformation T and length L."""
        R, L = elements.local_axes(
            self.nodes[beam.n1], self.nodes[beam.n2], beam.roll, beam.up
        )
        T = elements.transformation(R)
        s, mat = beam.section, beam.material
        asy, asz = (s.Asy, s.Asz) if beam.shear else (None, None)
        k = elements.local_stiffness(mat.E, mat.G, s.A, s.Iy, s.Iz, s.J, L, asy, asz)
        m = elements.local_mass(mat.rho, s.A, s.J, L) if with_mass else None
        w = self._beam_loads.get(beam.id)
        f = elements.uniform_load_vector(w, L) if w is not None else np.zeros(12)
        k, m, f = elements.condense(k, m, f, list(beam.releases))
        return k, m, f, T, L

    # ---- assembly -------------------------------------------------------------
    def _node_list(self):
        return list(self.nodes)

    @staticmethod
    def _beam_dofs(beam, index):
        return np.r_[6 * index[beam.n1] + np.arange(6), 6 * index[beam.n2] + np.arange(6)]

    def _assemble_blocks(self, blocks, ndof, index):
        rows, cols, vals = [], [], []
        for beam, mat in blocks:
            dofs = self._beam_dofs(beam, index)
            r, c = np.meshgrid(dofs, dofs, indexing="ij")
            rows.append(r.ravel())
            cols.append(c.ravel())
            vals.append(mat.ravel())
        return sp.coo_matrix(
            (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
            shape=(ndof, ndof),
        ).tocsr()

    def assemble(self, with_mass=False):
        """Return sparse global K (and M) and the ordered node ids."""
        if not self.beams:
            raise ValueError("model has no beams")
        ids = self._node_list()
        index = {n: i for i, n in enumerate(ids)}
        ndof = 6 * len(ids)
        kb, mb = [], []
        for beam in self.beams.values():
            k, m, _, T, _ = self._local_element(beam, with_mass)
            kb.append((beam, T.T @ k @ T))
            if with_mass:
                mb.append((beam, T.T @ m @ T))
        K = self._assemble_blocks(kb, ndof, index)
        M = self._assemble_blocks(mb, ndof, index) if with_mass else None
        return K, M, ids

    def _load_vector(self, ids):
        index = {n: i for i, n in enumerate(ids)}
        f = np.zeros(6 * len(ids))
        for nid, v in self._nodal_loads.items():
            f[6 * index[nid]:6 * index[nid] + 6] += v
        for beam in self.beams.values():
            if beam.id not in self._beam_loads:
                continue
            _, _, fl, T, _ = self._local_element(beam)
            fg = T.T @ fl
            f[self._beam_dofs(beam, index)] += fg
        return f

    def _constrained(self, ids):
        mask = np.zeros(6 * len(ids), dtype=bool)
        for i, n in enumerate(ids):
            for name in self._supports.get(n, ()):
                mask[6 * i + DOF_NAMES.index(name)] = True
        return mask

    def _member_end_forces(self, bid, u, ids):
        beam = self.beams[bid]
        index = {n: i for i, n in enumerate(ids)}
        k, _, f, T, _ = self._local_element(beam)
        ug = u[self._beam_dofs(beam, index)]
        return k @ (T @ ug) - f

    # ---- solvers ----------------------------------------------------------------
    def solve_static(self):
        K, _, ids = self.assemble()
        f = self._load_vector(ids)
        fixed = self._constrained(ids)
        free = ~fixed
        if not fixed.any():
            raise ValueError("model has no supports")
        u = np.zeros_like(f)
        Kff = K[free][:, free].tocsc()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", spla.MatrixRankWarning)
            u[free] = spla.spsolve(Kff, f[free])
        if not np.all(np.isfinite(u)):
            raise ValueError("singular stiffness matrix: check supports and connectivity")
        r = K @ u - f
        r[free] = 0.0
        return StaticResult(
            ids,
            {n: u[6 * i:6 * i + 6] for i, n in enumerate(ids)},
            {n: r[6 * i:6 * i + 6] for i, n in enumerate(ids)},
            _model=self,
            _u=u,
        )

    def solve_modal(self, n_modes=6):
        """Natural frequencies and mass-normalised mode shapes of the supported model.

        Mass is the consistent translational and torsional mass. Shear
        deformation and rotary inertia are not included in the mass matrix,
        even for beams that use shear-deformable stiffness.
        """
        K, M, ids = self.assemble(with_mass=True)
        fixed = self._constrained(ids)
        free = ~fixed
        Kff = K[free][:, free]
        Mff = M[free][:, free]
        n = Kff.shape[0]
        if n_modes > n:
            raise ValueError("more modes requested than free dofs")
        if n <= _DENSE_LIMIT:
            w2, V = sla.eigh(Kff.toarray(), Mff.toarray(), subset_by_index=[0, n_modes - 1])
        else:
            w2, V = spla.eigsh(Kff.tocsc(), k=n_modes, M=Mff.tocsc(), sigma=-1.0, which="LM")
            order = np.argsort(w2)
            w2, V = w2[order], V[:, order]
        w2 = np.clip(w2, 0.0, None)
        shapes = np.zeros((6 * len(ids), n_modes))
        shapes[free] = V
        return ModalResult(np.sqrt(w2) / (2 * np.pi), shapes, ids)

    def solve_buckling(self, n_modes=3):
        """Linear buckling load factors for the current load case.

        Solves the member axial forces from a static analysis, builds the
        geometric stiffness from them, and finds the factors that scale the
        whole load case to the point where K + factor * Kg turns singular.
        Only members in compression give buckling modes.

        Limits: first-order axial forces only (no P-delta amplification of
        moments), and beams with end releases are not supported.
        """
        if any(b.releases for b in self.beams.values()):
            raise NotImplementedError("buckling does not support beams with end releases")
        res = self.solve_static()
        K, _, ids = self.assemble()
        index = {n: i for i, n in enumerate(ids)}
        blocks = []
        for beam in self.beams.values():
            N = res.axial_force(beam.id)
            R, L = elements.local_axes(
                self.nodes[beam.n1], self.nodes[beam.n2], beam.roll, beam.up
            )
            T = elements.transformation(R)
            s = beam.section
            kg = elements.geometric_stiffness(N, s.A, s.Iy, s.Iz, L)
            blocks.append((beam, T.T @ kg @ T))
        KG = self._assemble_blocks(blocks, 6 * len(ids), index)

        free = ~self._constrained(ids)
        Kff = K[free][:, free]
        Gff = -KG[free][:, free]
        n = Kff.shape[0]
        k_want = min(n_modes, n)
        # (-Kg) phi = mu K phi with mu = 1 / load factor; K is positive definite.
        if n <= _DENSE_LIMIT:
            mu, V = sla.eigh(Gff.toarray(), Kff.toarray())
            order = np.argsort(mu)[::-1]
            mu, V = mu[order], V[:, order]
        else:
            mu, V = spla.eigsh(Gff.tocsc(), k=min(k_want + 4, n - 1), M=Kff.tocsc(), which="LA")
            order = np.argsort(mu)[::-1]
            mu, V = mu[order], V[:, order]
        keep = mu > 1e-12 * max(abs(mu).max(), 1e-300)
        if not keep.any():
            raise ValueError("no member is in compression, so there is no buckling mode")
        mu, V = mu[keep][:k_want], V[:, keep][:, :k_want]
        shapes = np.zeros((6 * len(ids), mu.size))
        shapes[free] = V
        peak = np.abs(shapes).max(axis=0)
        shapes /= np.where(peak > 0, peak, 1.0)
        return BucklingResult(1.0 / mu, shapes, ids)

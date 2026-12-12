"""Model definition, assembly, and the static and modal solvers."""

from __future__ import annotations

from dataclasses import dataclass, field

import warnings

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from . import elements

DOF_NAMES = ("ux", "uy", "uz", "rx", "ry", "rz")


@dataclass(frozen=True)
class Material:
    E: float          # Young's modulus
    G: float          # shear modulus
    rho: float = 0.0  # mass density


@dataclass(frozen=True)
class Section:
    A: float    # area
    Iy: float   # second moment about local y (bends in the x-z plane)
    Iz: float   # second moment about local z (bends in the x-y plane)
    J: float    # torsion constant


@dataclass
class Beam:
    id: object
    n1: object
    n2: object
    material: Material
    section: Section
    roll: float = 0.0
    up: tuple | None = None


@dataclass
class StaticResult:
    node_ids: list
    displacements: dict   # node id -> array of 6
    reactions: dict       # node id -> array of 6 (zero at free dofs)

    def u(self, node, dof):
        return self.displacements[node][DOF_NAMES.index(dof)]

    def reaction(self, node, dof):
        return self.reactions[node][DOF_NAMES.index(dof)]


@dataclass
class ModalResult:
    frequencies: np.ndarray   # Hz
    shapes: np.ndarray        # (ndof_total, nmodes), mass-normalised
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
        self.nodes[nid] = np.asarray(xyz, dtype=float)

    def add_beam(self, bid, n1, n2, material, section, roll=0.0, up=None):
        if bid in self.beams:
            raise ValueError(f"beam {bid!r} already exists")
        for n in (n1, n2):
            if n not in self.nodes:
                raise KeyError(f"unknown node {n!r}")
        self.beams[bid] = Beam(bid, n1, n2, material, section, roll, up)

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
        keys = {"fx": 0, "fy": 1, "fz": 2, "mx": 3, "my": 4, "mz": 5}
        v = self._nodal_loads.setdefault(nid, np.zeros(6))
        for k, val in components.items():
            v[keys[k]] += val

    def add_uniform_load(self, bid, wx=0.0, wy=0.0, wz=0.0, local=True):
        """Uniform line load on a beam, force per length.

        With ``local=True`` the components act along the beam's local axes,
        otherwise along global X, Y, Z.
        """
        beam = self.beams[bid]
        R, _ = self._axes(beam)
        w = np.array([wx, wy, wz], dtype=float)
        if not local:
            w = R @ w
        self._beam_loads.setdefault(bid, np.zeros(3))
        self._beam_loads[bid] += w

    # ---- assembly -------------------------------------------------------------
    def _node_list(self):
        return list(self.nodes)

    def _axes(self, beam):
        return elements.local_axes(
            self.nodes[beam.n1], self.nodes[beam.n2], beam.roll, beam.up
        )

    def _element_matrices(self, beam, with_mass):
        R, L = self._axes(beam)
        T = elements.transformation(R)
        s, m = beam.section, beam.material
        kl = elements.local_stiffness(m.E, m.G, s.A, s.Iy, s.Iz, s.J, L)
        kg = T.T @ kl @ T
        mg = None
        if with_mass:
            ml = elements.local_mass(m.rho, s.A, s.J, L)
            mg = T.T @ ml @ T
        return kg, mg, T, L

    def assemble(self, with_mass=False):
        """Return sparse global K (and M) and the ordered node ids."""
        ids = self._node_list()
        index = {n: i for i, n in enumerate(ids)}
        ndof = 6 * len(ids)
        rows, cols, kv, mv = [], [], [], []
        for beam in self.beams.values():
            kg, mg, _, _ = self._element_matrices(beam, with_mass)
            dofs = np.r_[
                6 * index[beam.n1] + np.arange(6), 6 * index[beam.n2] + np.arange(6)
            ]
            r, c = np.meshgrid(dofs, dofs, indexing="ij")
            rows.append(r.ravel())
            cols.append(c.ravel())
            kv.append(kg.ravel())
            if with_mass:
                mv.append(mg.ravel())
        rows, cols = np.concatenate(rows), np.concatenate(cols)
        K = sp.coo_matrix((np.concatenate(kv), (rows, cols)), shape=(ndof, ndof)).tocsr()
        M = None
        if with_mass:
            M = sp.coo_matrix((np.concatenate(mv), (rows, cols)), shape=(ndof, ndof)).tocsr()
        return K, M, ids

    def _load_vector(self, ids):
        index = {n: i for i, n in enumerate(ids)}
        f = np.zeros(6 * len(ids))
        for nid, v in self._nodal_loads.items():
            f[6 * index[nid]:6 * index[nid] + 6] += v
        for bid, w in self._beam_loads.items():
            beam = self.beams[bid]
            R, L = self._axes(beam)
            T = elements.transformation(R)
            fg = T.T @ elements.uniform_load_vector(w, L)
            f[6 * index[beam.n1]:6 * index[beam.n1] + 6] += fg[:6]
            f[6 * index[beam.n2]:6 * index[beam.n2] + 6] += fg[6:]
        return f

    def _constrained(self, ids):
        mask = np.zeros(6 * len(ids), dtype=bool)
        for i, n in enumerate(ids):
            for name in self._supports.get(n, ()):
                mask[6 * i + DOF_NAMES.index(name)] = True
        return mask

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
        )

    def solve_modal(self, n_modes=6):
        """Natural frequencies and mass-normalised mode shapes of the supported model."""
        K, M, ids = self.assemble(with_mass=True)
        fixed = self._constrained(ids)
        free = ~fixed
        Kff = K[free][:, free]
        Mff = M[free][:, free]
        n = Kff.shape[0]
        if n_modes > n:
            raise ValueError("more modes requested than free dofs")
        if n <= 1500:
            w2, V = sla.eigh(Kff.toarray(), Mff.toarray(), subset_by_index=[0, n_modes - 1])
        else:
            w2, V = spla.eigsh(Kff.tocsc(), k=n_modes, M=Mff.tocsc(), sigma=-1.0, which="LM")
            order = np.argsort(w2)
            w2, V = w2[order], V[:, order]
        w2 = np.clip(w2, 0.0, None)
        shapes = np.zeros((6 * len(ids), n_modes))
        shapes[free] = V
        return ModalResult(np.sqrt(w2) / (2 * np.pi), shapes, ids)

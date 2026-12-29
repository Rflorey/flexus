"""Global matrices and load vectors from the beams of a Model.

Node i owns global dofs 6 i to 6 i + 5, in DOF_NAMES order, with the nodes in the
order the model holds them.
"""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp

from ..core import geometry, jobs
from ..core.dofs import DOF_NAMES
from .elements import beam as element


def local_element(model, beam, with_mass=False, loads=None):
    """Local k, m, equivalent nodal load f, transformation T and length L. f is that of the
    uniform load the model has on the beam, or of ``loads``, in the beam's axes: a matrix with
    a load to a column gives an f to a column."""
    R, L = geometry.local_axes(
        model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up
    )
    T = element.transformation(R)
    s, mat = beam.section, beam.material
    asy, asz = (s.Asy, s.Asz) if beam.shear else (None, None)
    k = element.local_stiffness(mat.E, mat.G, s.A, s.Iy, s.Iz, s.J, L, asy, asz)
    m = element.local_mass(mat.rho, s.A, s.J, L) if with_mass else None
    w = model._beam_loads.get(beam.id) if loads is None else loads
    f = element.uniform_load_vector(w, L) if w is not None else np.zeros(12)
    k, m, f = element.condense(k, m, f, list(beam.releases))
    return k, m, f, T, L


def beam_dofs(beam, index):
    return np.r_[6 * index[beam.n1] + np.arange(6), 6 * index[beam.n2] + np.arange(6)]


def assemble_blocks(blocks, ndof, index):
    rows, cols, vals = [], [], []
    for beam, mat in blocks:
        jobs.check()
        dofs = beam_dofs(beam, index)
        r, c = np.meshgrid(dofs, dofs, indexing="ij")
        rows.append(r.ravel())
        cols.append(c.ravel())
        vals.append(mat.ravel())
    return sp.coo_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(ndof, ndof),
    ).tocsr()


def assemble(model, with_mass=False):
    """Return sparse global K (and M) and the ordered node ids."""
    if not model.beams:
        raise ValueError("model has no beams")
    ids = list(model.nodes)
    index = {n: i for i, n in enumerate(ids)}
    ndof = 6 * len(ids)
    kb, mb = [], []
    for beam in model.beams.values():
        jobs.check()
        k, m, _, T, _ = local_element(model, beam, with_mass)
        kb.append((beam, T.T @ k @ T))
        if with_mass:
            mb.append((beam, T.T @ m @ T))
    K = assemble_blocks(kb, ndof, index)
    M = assemble_blocks(mb, ndof, index) if with_mass else None
    return K, M, ids


def assemble_geometric(model, axial_forces, ids):
    """Global geometric stiffness for an axial force in each beam (beam id -> N, + tension)."""
    index = {n: i for i, n in enumerate(ids)}
    blocks = []
    for beam in model.beams.values():
        jobs.check()
        N = axial_forces[beam.id]
        R, L = geometry.local_axes(
            model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up
        )
        T = element.transformation(R)
        s = beam.section
        kg = element.geometric_stiffness(N, s.A, s.Iy, s.Iz, L)
        blocks.append((beam, T.T @ kg @ T))
    return assemble_blocks(blocks, 6 * len(ids), index)


def load_vector(model, ids):
    index = {n: i for i, n in enumerate(ids)}
    f = np.zeros(6 * len(ids))
    for nid, v in model._nodal_loads.items():
        f[6 * index[nid]:6 * index[nid] + 6] += v
    for beam in model.beams.values():
        jobs.check()
        if beam.id not in model._beam_loads:
            continue
        _, _, fl, T, _ = local_element(model, beam)
        fg = T.T @ fl
        f[beam_dofs(beam, index)] += fg
    return f


def constrained(model, ids):
    mask = np.zeros(6 * len(ids), dtype=bool)
    for i, n in enumerate(ids):
        for name in model._supports.get(n, ()):
            mask[6 * i + DOF_NAMES.index(name)] = True
    return mask


def member_end_forces(model, bid, u, ids, index=None):
    """A beam's end forces in local axes, from the displacements u of the nodes in ids.
    ``index``, each node's place in ids, saves building it again for every beam."""
    beam = model.beams[bid]
    if index is None:
        index = {n: i for i, n in enumerate(ids)}
    k, _, f, T, _ = local_element(model, beam)
    ug = u[beam_dofs(beam, index)]
    return k @ (T @ ug) - f

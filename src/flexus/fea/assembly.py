"""Global matrices and load vectors from the beams of a Model.

Node i owns global dofs 6 i to 6 i + 5, in DOF_NAMES order, with the nodes in the
order the model holds them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.linalg as sla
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
    k = _joined_stiffness(beam, L)
    m = element.local_mass(mat.rho, s.A, s.J, L) if with_mass else None
    w = model._beam_loads.get(beam.id) if loads is None else loads
    f = element.uniform_load_vector(w, L) if w is not None else np.zeros(12)
    k, m, f = element.condense(k, m, f, list(beam.releases))
    return k, m, f, T, L


def _joined_stiffness(beam, L):
    """A beam's local stiffness as if both of its ends were joined to their nodes in full."""
    s, mat = beam.section, beam.material
    asy, asz = (s.Asy, s.Asz) if beam.shear else (None, None)
    return element.local_stiffness(mat.E, mat.G, s.A, s.Iy, s.Iz, s.J, L, asy, asz)


def beam_dofs(beam, index):
    return np.r_[6 * index[beam.n1] + np.arange(6), 6 * index[beam.n2] + np.arange(6)]


def assemble_blocks(blocks, ndof):
    """The sparse sum of ``blocks``, each the dofs it is for and its square matrix."""
    rows, cols, vals = [], [], []
    for dofs, mat in blocks:
        jobs.check()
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
        dofs = beam_dofs(beam, index)
        kb.append((dofs, T.T @ k @ T))
        if with_mass:
            mb.append((dofs, T.T @ m @ T))
    K = assemble_blocks(kb, ndof)
    M = assemble_blocks(mb, ndof) if with_mass else None
    return K, M, ids


@dataclass
class ReleasedEnds:
    """The released ends of a model's beams, as unknowns of their own beside the nodes' dofs.

    A released end turns (or slides) apart from its node. Under loads alone it goes where its
    beam is in equilibrium, which ``elements.beam.condense`` works out, so K needs no unknown
    for it. The geometric stiffness of an axial force moves it away from there, and how far, in
    each direction that is released, is an unknown here. Measured from there, these unknowns
    don't meet the nodes' in the stiffness: it is the model's own K with ``stiffness`` beside
    it, and only the geometric stiffness joins the two.
    """

    beams: list             # the ids of the beams that have any
    first: dict             # beam id -> the place of its first unknown, among these unknowns
    moves: dict             # beam id -> (12, 12 + m): its ends' local movements for a unit of
    #                         each of its nodes' global dofs, and of each of its m unknowns
    stiffness: sp.csr_matrix  # (unknowns, unknowns); None if there are none
    turned: sp.csr_matrix   # (12 x beams, unknowns): their ends' global movements for a unit

    @property
    def count(self):
        return self.stiffness.shape[0] if self.beams else 0

    def movements(self, values):
        """How far each beam's released ends move beyond where equilibrium puts them, in global
        axes, from ``values``, a column of these unknowns for each shape: (beams, 12, shapes)."""
        return (self.turned @ values).reshape(len(self.beams), 12, -1)


def released_ends(model, planar=False):
    """The ReleasedEnds of a model. ``planar=True`` is for a planar frame: a model in the X–Z
    plane whose nodes are all held against leaving it (uy, rx and rz). Its members are held in
    the plane all along, so there an end is released only to turn about global Y, or to slide
    in the plane."""
    beams, first, moves, blocks, count = [], {}, {}, [], 0
    rows, cols, vals = [], [], []  # of ``turned``
    for beam in model.beams.values():
        if not beam.releases:
            continue
        jobs.check()
        R, L = geometry.local_axes(model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up)
        T, released = element.transformation(R), list(beam.releases)
        own = np.eye(12)[:, released]
        if planar:
            out = np.zeros((6, 12))  # the ends' movements along Y and turns about X and Z
            for row, axis, at in ((0, 1, 0), (1, 1, 6), (2, 0, 3), (3, 0, 9), (4, 2, 3), (5, 2, 9)):
                out[row, at:at + 3] = R[:, axis]
            own = own @ sla.null_space(out[:, released], rcond=1e-9)
        size = own.shape[1]
        if not size:
            continue
        k = _joined_stiffness(beam, L)
        places = np.arange(count, count + size)
        rows.append(np.repeat(12 * len(beams) + np.arange(12), size))
        cols.append(np.tile(places, 12))
        vals.append((T.T @ own).ravel())
        beams.append(beam.id)
        first[beam.id] = count
        moves[beam.id] = np.hstack([element.released_movements(k, released) @ T, own])
        blocks.append((places, own.T @ k @ own))
        count += size
    if not count:
        return ReleasedEnds([], {}, {}, None, None)
    turned = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                           shape=(12 * len(beams), count)).tocsr()
    return ReleasedEnds(beams, first, moves, assemble_blocks(blocks, count), turned)


def assemble_geometric(model, axial_forces, ids, ends=None):
    """Global geometric stiffness for an axial force in each beam (beam id -> N, + tension). The
    unknowns of ``ends``, the model's ReleasedEnds, come after the nodes' dofs."""
    index = {n: i for i, n in enumerate(ids)}
    own = ends.moves if ends is not None else {}
    blocks = []
    for beam in model.beams.values():
        jobs.check()
        N = axial_forces[beam.id]
        R, L = geometry.local_axes(
            model.nodes[beam.n1], model.nodes[beam.n2], beam.roll, beam.up
        )
        s = beam.section
        kg = element.geometric_stiffness(N, s.A, s.Iy, s.Iz, L)
        dofs, moves = beam_dofs(beam, index), own.get(beam.id)
        if moves is None:
            moves = element.transformation(R)
        else:
            at = 6 * len(ids) + ends.first[beam.id]
            dofs = np.r_[dofs, at:at + moves.shape[1] - 12]
        blocks.append((dofs, moves.T @ kg @ moves))
    return assemble_blocks(blocks, 6 * len(ids) + (ends.count if own else 0))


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

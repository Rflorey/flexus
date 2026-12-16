"""Deflected shapes between the nodes, from the beam element's own shape functions.

Straight lines through the analysis nodes draw a deflected shape only as well as the
members are split. The element knows how it deflects between its nodes, so it is sampled
there instead, exactly for this element:

- Bending uses cubic Hermite functions, or for a shear beam (``shear=True``) the
  interdependent interpolation that matches its Timoshenko stiffness, with
  phi = 12 E I / (G As L^2). Movement along the axis is linear.
- A beam's own uniform load adds the deflection it causes with both ends held:
  w x^2 (L - x)^2 / (24 E I) across the beam, plus w x (L - x) / (2 G As) for a shear
  beam, and wx x (L - x) / (2 E A) along it.
- A released end turns (or slides) apart from its node, so its movement isn't the node's.
  It is recovered from the element's own equilibrium, the way
  ``elements.beam.condense`` eliminates it.

So one element per member, sampled here, lands on the nodes of the same member split into
many elements. Mode and buckling shapes use the same functions without the load terms.

A BeamTable gathers what the functions need for a model's beams once. Each shape (a static
result, or each mode) is then a few array operations over every beam at once.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..core import geometry, jobs
from .elements import beam as element

__all__ = ["BeamTable", "local_axes_many", "sample_table"]

_GLOBAL_Z = np.array([0.0, 0.0, 1.0])
_GLOBAL_Y = np.array([0.0, 1.0, 0.0])
_VERTICAL = 0.999  # local_axes takes global Y as 'up' for a beam steeper than this


def local_axes_many(p1, p2, roll=0.0, up=None):
    """``core.geometry.local_axes`` for many beams at once: ``(R, L)``, where R is
    (n, 3, 3), each beam's local x, y and z axes as rows, and L is (n,), the lengths.

    ``p1`` and ``p2`` are (n, 3) end points, ``roll`` the angles (n,) in radians, and
    ``up`` (n, 3) vectors. A row of NaN in ``up``, or ``up=None`` for every beam, takes
    local_axes's default: global Z, or global Y for a near-vertical beam.
    """
    p1 = np.asarray(p1, dtype=float).reshape(-1, 3)
    p2 = np.asarray(p2, dtype=float).reshape(-1, 3)
    d = p2 - p1
    L = np.linalg.norm(d, axis=1)
    if np.any(L == 0.0):
        raise ValueError(f"beam {int(np.argmax(L == 0.0))} (counting from 0) has zero length")
    ex = d / L[:, None]
    if up is None:
        given = np.full(d.shape, np.nan)
    else:
        given = np.broadcast_to(np.asarray(up, dtype=float), d.shape)
    takes_default = np.isnan(given).any(axis=1)
    # ex[:, 2] is exactly ex @ Z, the number local_axes compares with the limit.
    steep = np.abs(ex[:, 2]) > _VERTICAL
    up = np.where(takes_default[:, None], np.where(steep[:, None], _GLOBAL_Y, _GLOBAL_Z),
                  given)
    z0 = up - np.einsum("ij,ij->i", up, ex)[:, None] * ex
    nz = np.linalg.norm(z0, axis=1)
    if np.any(nz < 1e-9):
        raise ValueError(f"'up' vector is parallel to the axis of beam "
                         f"{int(np.argmax(nz < 1e-9))} (counting from 0)")
    z0 /= nz[:, None]
    y0 = np.cross(z0, ex)
    roll = np.broadcast_to(np.asarray(roll, dtype=float), L.shape)
    c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
    R = np.stack([ex, c * y0 + s * z0, -s * y0 + c * z0], axis=1)
    # Rounding here can differ from local_axes's in the last bit. That matters only where it
    # could put a beam that takes the default 'up' on the other side of the near-vertical
    # limit, and so give it other axes: local_axes itself works those few out.
    for i in np.flatnonzero(takes_default & (np.abs(np.abs(ex[:, 2]) - _VERTICAL) < 1e-12)):
        R[i], L[i] = geometry.local_axes(p1[i], p2[i], roll[i])
    return R, L


@dataclass(eq=False)
class BeamTable:
    """What the shape functions need for a list of beams, gathered once per model.

    The arrays have a row per beam, in the order of ``beam_ids``, but the last three, which
    have one per beam with end releases. Loads and section properties are in each beam's
    local axes, as the element matrices take them. A table holds only numbers and ids, so
    it pickles: a job can build it and hand it back.
    """

    beam_ids: list
    node_ids: list          # the model's nodes, in the order of a movements array
    n1: np.ndarray          # (n,) where each beam's first node is in node_ids
    n2: np.ndarray          # (n,) and its second
    p1: np.ndarray          # (n, 3) the first node's position
    p2: np.ndarray          # (n, 3) and the second's
    R: np.ndarray           # (n, 3, 3) the local x, y and z axes as rows
    L: np.ndarray           # (n,) lengths
    EA: np.ndarray          # (n,)
    EIy: np.ndarray         # (n,) for bending that moves the beam along local z
    EIz: np.ndarray         # (n,) and along local y
    # Shear beams only; zero for the others, which don't shear:
    phi_y: np.ndarray       # (n,) 12 EIz / (G Asy L^2)
    phi_z: np.ndarray       # (n,) 12 EIy / (G Asz L^2)
    shear_flexibility_y: np.ndarray  # (n,) 1 / (G Asy)
    shear_flexibility_z: np.ndarray  # (n,) 1 / (G Asz)
    load: np.ndarray        # (n, 3) the uniform load (wx, wy, wz), force per length
    released: np.ndarray    # (k,) the rows of the beams with end releases
    recover: np.ndarray     # (k, 12, 12) their ends' local movements from their nodes'
    recover_load: np.ndarray  # (k, 12) and what each beam's own load adds to them

    @classmethod
    def from_model(cls, model, beam_ids=None):
        """The table for the beams ``beam_ids`` of a flexus.fea Model, or for all of them."""
        beam_ids = list(model.beams) if beam_ids is None else list(beam_ids)
        node_ids = list(model.nodes)
        index = {n: i for i, n in enumerate(node_ids)}
        count = len(beam_ids)
        n1 = np.empty(count, dtype=np.intp)
        n2 = np.empty(count, dtype=np.intp)
        roll = np.empty(count)
        up = np.full((count, 3), np.nan)
        props = np.empty((count, 6))  # E, A, Iy, Iz, 1 / (G Asy), 1 / (G Asz)
        load = np.zeros((count, 3))
        released = []
        for i, bid in enumerate(beam_ids):
            jobs.check()
            beam = model.beams[bid]
            n1[i], n2[i] = index[beam.n1], index[beam.n2]
            roll[i] = beam.roll
            if beam.up is not None:
                up[i] = beam.up
            s, m = beam.section, beam.material
            flexibility = ((1.0 / (m.G * s.Asy), 1.0 / (m.G * s.Asz)) if beam.shear
                           else (0.0, 0.0))
            props[i] = (m.E, s.A, s.Iy, s.Iz, *flexibility)
            w = model._beam_loads.get(bid)
            if w is not None:
                load[i] = w
            if beam.releases:
                released.append(i)
        points = np.array([model.nodes[n] for n in node_ids], dtype=float).reshape(-1, 3)
        p1, p2 = points[n1], points[n2]
        R, L = local_axes_many(p1, p2, roll, up)
        E, A, Iy, Iz, flexibility_y, flexibility_z = props.T
        EIy, EIz = E * Iy, E * Iz
        recover, recover_load = _recovery(model, beam_ids, released, L, load)
        return cls(beam_ids, node_ids, n1, n2, p1, p2, R, L, E * A, EIy, EIz,
                   12.0 * EIz * flexibility_y / L**2, 12.0 * EIy * flexibility_z / L**2,
                   flexibility_y, flexibility_z, load, np.array(released, dtype=np.intp),
                   recover, recover_load)

    def movements(self, vectors):
        """Node movements, a mapping of node id to six global values (a static result's
        displacements, or a mode shape), as the (nodes, 6) array sample_table takes."""
        return np.array([vectors[n] for n in self.node_ids], dtype=float).reshape(-1, 6)


def _recovery(model, beam_ids, rows, L, load):
    """For the beams at ``rows``, which have end releases: (k, 12, 12) matrices that give
    the local movements of a beam's ends from those of its nodes, and (k, 12) what the
    beam's own load adds to them.

    A released end carries nothing in its released dofs r, so k_rr d_r + k_rc d_c = f_r,
    with c the other dofs and f the load's fixed-end forces. That gives d_r, as
    elements.beam.condense eliminates it. The other dofs move with their node.
    """
    recover = np.zeros((len(rows), 12, 12))
    recover_load = np.zeros((len(rows), 12))
    for j, i in enumerate(rows):
        jobs.check()
        beam = model.beams[beam_ids[i]]
        s, m = beam.section, beam.material
        asy, asz = (s.Asy, s.Asz) if beam.shear else (None, None)
        k = element.local_stiffness(m.E, m.G, s.A, s.Iy, s.Iz, s.J, L[i], asy, asz)
        f = element.uniform_load_vector(load[i], L[i])
        r = list(beam.releases)
        c = [d for d in range(12) if d not in r]
        krr = k[np.ix_(r, r)]
        recover[j, c, c] = 1.0
        recover[j][np.ix_(r, c)] = -np.linalg.solve(krr, k[np.ix_(r, c)])
        recover_load[j, r] = np.linalg.solve(krr, f[r])
    return recover, recover_load


def _bending(xi, L, phi):
    """The shape functions for v1, theta1, v2 and theta2, each (n, samples), for beams of
    lengths L (n,) and shear parameters phi (n,): cubic Hermite where phi is 0."""
    x = xi[None, :]
    p = phi[:, None]
    c = 1.0 / (1.0 + p)
    length = L[:, None]
    return (c * (1 - 3 * x**2 + 2 * x**3 + p * (1 - x)),
            c * length * (x - 2 * x**2 + x**3 + p * (x - x**2) / 2),
            c * (3 * x**2 - 2 * x**3 + p * x),
            c * length * (-x**2 + x**3 - p * (x - x**2) / 2))


def sample_table(table, movements, samples, loads=True):
    """Points along the table's beams, before and after they move: ``(base, movement)``,
    each (beams, samples, 3) in global axes. The samples are evenly spaced from each beam's
    first node to its second, both ends included.

    ``movements`` is (nodes, 6), the six global movements of each node in the table's node
    order, which is the model's: BeamTable.movements makes it from a mapping, such as a
    static result's displacements or a mode shape, and a column of a ModalResult's shapes
    is one already, flattened. ``loads`` adds the deflection of each beam's own uniform
    load between its nodes, which belongs to a static result only: a mode or buckling
    shape has no load and any scale.
    """
    if samples < 2:
        raise ValueError("need at least two samples per beam")
    n = len(table.beam_ids)
    xi = np.linspace(0.0, 1.0, samples)
    movements = np.asarray(movements, dtype=float).reshape(-1, 6)
    ends = np.concatenate([movements[table.n1], movements[table.n2]], axis=1)
    # Each node's movement and turn in the beam's local axes, in the element's dof order:
    # u1, v1, w1, rx1, ry1, rz1, then the same at node 2.
    local = np.einsum("nij,nkj->nki", table.R, ends.reshape(n, 4, 3)).reshape(n, 12)
    if len(table.released):
        rows = table.released
        local[rows] = np.einsum("kij,kj->ki", table.recover, local[rows])
        if loads:
            local[rows] += table.recover_load

    L = table.L
    u = (1 - xi)[None, :] * local[:, [0]] + xi[None, :] * local[:, [6]]
    h1, h2, h3, h4 = _bending(xi, L, table.phi_y)
    v = h1 * local[:, [1]] + h2 * local[:, [5]] + h3 * local[:, [7]] + h4 * local[:, [11]]
    h1, h2, h3, h4 = _bending(xi, L, table.phi_z)
    # A positive turn about local y tips the beam toward -z, so w's slopes are -ry.
    w = h1 * local[:, [2]] - h2 * local[:, [4]] + h3 * local[:, [8]] - h4 * local[:, [10]]
    if loads and np.any(table.load):
        x = xi[None, :] * L[:, None]
        rest = L[:, None] - x
        wx, wy, wz = (table.load[:, [k]] for k in range(3))
        u = u + wx * x * rest / (2 * table.EA[:, None])
        v = v + wy * (x**2 * rest**2 / (24 * table.EIz[:, None])
                      + table.shear_flexibility_y[:, None] * x * rest / 2)
        w = w + wz * (x**2 * rest**2 / (24 * table.EIy[:, None])
                      + table.shear_flexibility_z[:, None] * x * rest / 2)
    # Back to global axes: the rows of R are the local axes, so global = R^T local.
    movement = np.einsum("nji,nsj->nsi", table.R, np.stack([u, v, w], axis=2))
    base = table.p1[:, None, :] + (table.p2 - table.p1)[:, None, :] * xi[None, :, None]
    base[:, -1] = table.p2  # p1 + (p2 - p1) can miss p2 in the last bit
    return base, movement

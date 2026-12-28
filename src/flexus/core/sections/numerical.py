"""A custom outline's torsion constant, warping constant, shear centre and shear areas, worked
out numerically: linear triangles over a mesh of the outline.

The mesh: points along the rings, no farther apart than the mesh size, and a triangular grid
of points inside, none nearer a ring than half the mesh size, triangulated by
scipy.spatial.Delaunay; the triangles whose centroids are in the material (inside the outer
ring and outside the holes) are kept. The mesh size is a sixth of the outline's mean wall
thickness, 2 A / perimeter, or a fortieth of √A if that is smaller, made coarser if it would
take more than MOST_POINTS points.

On it, with the usual stiffness matrix of the Laplacian:

- the Prandtl stress function φ, ∇²φ = -2 with φ = 0 on the outer ring and a constant of its
  own, found with the rest, on each hole: It = 2 (∫ φ dA + Σ φ_hole A_hole), a lower bound;
- the warping function ω about the centroid, ∇²ω = 0 with ∂ω/∂n = z n_y - y n_z on every
  ring: It = Iy + Iz - ∫ |∇ω|² dA, an upper bound. The torsion constant given is the mean of
  the two bounds, which linear triangles put about equally far either side of the exact
  value; the shear centre is Trefftz's, the pole about which ω is orthogonal to y and z, and
  Iw = ∫ ω² dA about it, with ∫ ω dA = 0;
- the shear functions ψ, ∇²ψ = v / Iu (and u / Iv) with ∂ψ/∂n = 0, whose gradients are the
  shear stresses of a unit shear force along v (and u) through the shear centre; the shear
  area is 1 / ∫ |∇ψ|² dA, the area that stores the same shear strain energy. This is the
  exact (Saint-Venant) shear stress for Poisson's ratio 0, as elementary shear-flow theory
  takes it: a rectangle's is 5/6 A, where Cowper's coefficient at ν = 0.3 gives 0.85 A.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu
from scipy.spatial import Delaunay, cKDTree

__all__ = ["Found", "solve", "mesh"]

#: The most points a mesh may have.
MOST_POINTS = 16000


@dataclass(frozen=True)
class Found:
    It: float
    Iw: float
    ys: float       # the shear centre from the centroid
    zs: float
    Avu: float      # shear areas along the principal axes u and v
    Avv: float
    It_lower: float  # the Prandtl stress function's It
    It_upper: float  # the warping function's It
    points: int
    triangles: int


def _edges(rings):
    starts = np.concatenate(rings)
    ends = np.concatenate([np.roll(r, -1, axis=0) for r in rings])
    return starts, ends


def _inside(q, starts, ends):
    """Whether each point of ``q`` (n, 2) is in the material (even-odd over all rings)."""
    if len(q) == 0:
        return np.zeros(0, dtype=bool)
    z0, z1 = starts[:, 1], ends[:, 1]
    lo, hi = np.minimum(z0, z1), np.maximum(z0, z1)
    zmin, zmax = lo.min(), hi.max()
    bins = max(1, min(400, int(math.sqrt(len(starts))) * 2))
    width = (zmax - zmin) / bins or 1.0
    first = np.clip(((lo - zmin) / width).astype(int), 0, bins - 1)
    last = np.clip(((hi - zmin) / width).astype(int), 0, bins - 1)
    where = np.clip(((q[:, 1] - zmin) / width).astype(int), 0, bins - 1)
    result = np.zeros(len(q), dtype=bool)
    order = np.argsort(where, kind="stable")
    cuts = np.searchsorted(where[order], np.arange(bins + 1))
    for k in range(bins):
        pts = order[cuts[k]:cuts[k + 1]]
        if len(pts) == 0:
            continue
        e = np.nonzero((first <= k) & (last >= k))[0]
        if len(e) == 0:
            continue
        y, z = q[pts, 0][:, None], q[pts, 1][:, None]
        ay, az = starts[e, 0][None, :], starts[e, 1][None, :]
        by, bz = ends[e, 0][None, :], ends[e, 1][None, :]
        spans = (az > z) != (bz > z)
        with np.errstate(divide="ignore", invalid="ignore"):
            cross = ay + (z - az) * (by - ay) / (bz - az)
        hits = spans & (y < cross)
        result[pts] = (np.count_nonzero(hits, axis=1) % 2) == 1
    return result


def mesh(rings):
    """(points (n, 2), triangles (m, 3), the ring each point is on (-1 inside)) for the
    polygons ``rings`` (outer anticlockwise, holes clockwise)."""
    starts, ends = _edges(rings)
    lengths = np.hypot(*(ends - starts).T)
    area = 0.0
    for r in rings:
        y, z = r[:, 0], r[:, 1]
        area += 0.5 * float(np.sum(y * np.roll(z, -1) - np.roll(y, -1) * z))
    perimeter = float(lengths.sum())
    size = min(2 * area / perimeter / 6, math.sqrt(area) / 40)
    while True:
        boundary, owner = [], []
        for k, r in enumerate(rings):
            nxt = np.roll(r, -1, axis=0)
            for a, b in zip(r, nxt, strict=True):
                count = max(1, math.ceil(math.hypot(*(b - a)) / size))
                s = np.arange(count)[:, None] / count
                boundary.append(a + s * (b - a))
                owner.append(np.full(count, k))
        boundary = np.concatenate(boundary)
        owner = np.concatenate(owner)
        lo, hi = starts.min(axis=0), starts.max(axis=0)
        dz = size * math.sqrt(3) / 2
        rows = np.arange(lo[1] + dz / 2, hi[1], dz)
        cols = np.arange(lo[0], hi[0] + size, size)
        gy = cols[None, :] + (np.arange(len(rows)) % 2)[:, None] * size / 2
        gz = np.broadcast_to(rows[:, None], gy.shape)
        grid = np.column_stack([gy.ravel(), gz.ravel()])
        if len(boundary) + _estimate(area, size) <= MOST_POINTS or size > math.sqrt(area):
            break
        size *= math.sqrt((len(boundary) + _estimate(area, size)) / MOST_POINTS)
    grid = grid[_inside(grid, starts, ends)]
    if len(grid):
        near, _ = cKDTree(boundary).query(grid, distance_upper_bound=0.5 * size)
        grid = grid[~np.isfinite(near)]
    points = np.concatenate([boundary, grid])
    ring_of = np.concatenate([owner, np.full(len(grid), -1)])
    tri = Delaunay(points).simplices
    p = points[tri]
    signed = 0.5 * ((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1])
                    - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1]))
    keep = np.abs(signed) > 1e-12 * size * size
    tri, p, signed = tri[keep], p[keep], signed[keep]
    keep = _inside(p.mean(axis=1), starts, ends)
    tri, signed = tri[keep], signed[keep]
    flip = signed < 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    used = np.unique(tri)
    renumber = np.full(len(points), -1)
    renumber[used] = np.arange(len(used))
    return points[used], renumber[tri], ring_of[used]


def _estimate(area, size):
    return area / (size * size * math.sqrt(3) / 2)


def solve(rings, inertia, alpha):
    """The Found of the polygons ``rings`` (outline's arrays, the centroid at the origin),
    whose second moments are ``inertia`` (Iy, Iz, Iyz) and principal angle ``alpha``
    (radians)."""
    points, tri, ring_of = mesh(rings)
    y, z = points[:, 0], points[:, 1]
    p = points[tri]
    y1, y2, y3 = p[:, 0, 0], p[:, 1, 0], p[:, 2, 0]
    z1, z2, z3 = p[:, 0, 1], p[:, 1, 1], p[:, 2, 1]
    area = 0.5 * ((y2 - y1) * (z3 - z1) - (y3 - y1) * (z2 - z1))
    b = np.column_stack([z2 - z3, z3 - z1, z1 - z2]) / (2 * area[:, None])  # dN/dy
    c = np.column_stack([y3 - y2, y1 - y3, y2 - y1]) / (2 * area[:, None])  # dN/dz
    ke = area[:, None, None] * (b[:, :, None] * b[:, None, :] + c[:, :, None] * c[:, None, :])
    n = len(points)
    rows = np.repeat(tri, 3, axis=1).ravel()
    cols = np.tile(tri, (1, 3)).ravel()
    stiffness = sparse.csc_matrix((ke.ravel(), (rows, cols)), shape=(n, n))

    def assemble(values):  # (m, 3) -> (n,)
        return np.bincount(tri.ravel(), values.ravel(), n)

    # the mesh's own centroid and second moments, so that everything is consistent
    total = float(area.sum())
    ym = assemble(area[:, None] / 3 * np.ones((1, 3))) @ y / total
    zm = assemble(area[:, None] / 3 * np.ones((1, 3))) @ z / total
    y, z = y - ym, z - zm
    ty, tz = y[tri], z[tri]

    def integral(f, g):  # ∫ f g dA, both linear on each triangle
        fe, ge = f[tri], g[tri]
        return float(np.sum(area / 12 * (np.sum(fe * ge, axis=1)
                                         + fe.sum(axis=1) * ge.sum(axis=1))))

    iy, iz, iyz = integral(z, z), integral(y, y), integral(y, z)

    # Prandtl: φ = 0 on the outer ring, one unknown on each hole's
    holes = int(ring_of.max()) if len(ring_of) else 0
    free = ring_of == -1
    dof = np.full(n, -1)
    dof[free] = np.arange(int(free.sum()))
    count = int(free.sum())
    for k in range(1, holes + 1):
        dof[ring_of == k] = count
        count += 1
    fixed = dof < 0
    pick = sparse.csc_matrix((np.ones(int((~fixed).sum())), (np.nonzero(~fixed)[0],
                                                              dof[~fixed])), shape=(n, count))
    load = pick.T @ assemble(np.repeat(2 * area[:, None] / 3, 3, axis=1))
    hole_areas = []
    for k in range(1, holes + 1):
        ring = rings[k]
        hole_area = -0.5 * float(np.sum(ring[:, 0] * np.roll(ring[:, 1], -1)
                                        - np.roll(ring[:, 0], -1) * ring[:, 1]))
        hole_areas.append(hole_area)
        load[count - holes + k - 1] += 2 * hole_area
    phi_dofs = splu((pick.T @ stiffness @ pick).tocsc()).solve(load)
    phi = pick @ phi_dofs
    it_lower = 2 * (float(np.sum(area * phi[tri].sum(axis=1) / 3))
                    + sum(phi_dofs[count - holes + k] * a for k, a in enumerate(hole_areas)))

    # warping and shear: one node held, the rest free
    keep = np.arange(1, n)
    reduced = stiffness[keep][:, keep].tocsc()
    lu = splu(reduced)

    def neumann(rhs):
        out = np.zeros(n)
        out[1:] = lu.solve(rhs[1:])
        return out

    zbar, ybar = tz.mean(axis=1), ty.mean(axis=1)
    omega = neumann(assemble(area[:, None] * (zbar[:, None] * b - ybar[:, None] * c)))
    it_upper = iy + iz - float(omega @ (stiffness @ omega))
    i_wy, i_wz = integral(omega, y), integral(omega, z)
    matrix = np.array([[iyz, -iz], [iy, -iyz]])
    ys, zs = np.linalg.solve(matrix, [-i_wy, -i_wz])
    omega_s = omega - zs * y + ys * z
    mean = integral(omega_s, np.ones(n)) / total
    iw = integral(omega_s, omega_s) - mean * mean * total

    ca, sa = math.cos(alpha), math.sin(alpha)
    u, v = y * ca + z * sa, -y * sa + z * ca
    iu, iv = integral(v, v), integral(u, u)
    shear = []
    for coord, moment in ((u, iv), (v, iu)):
        ce = coord[tri]
        rhs = assemble(area[:, None] / 12 * (ce + ce.sum(axis=1)[:, None])) / moment
        psi = neumann(-rhs)
        shear.append(1.0 / float(psi @ (stiffness @ psi)))
    return Found(It=(it_lower + it_upper) / 2, Iw=max(iw, 0.0), ys=float(ys + ym),
                 zs=float(zs + zm), Avu=shear[0], Avv=shear[1], It_lower=it_lower,
                 It_upper=it_upper, points=n, triangles=len(tri))

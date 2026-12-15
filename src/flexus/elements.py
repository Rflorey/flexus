"""Element matrices for a straight 3D Euler-Bernoulli beam.

Local axes: x runs from node 1 to node 2, y and z are the section's
principal axes. The 12 degrees of freedom per element are ordered

    [u1, v1, w1, rx1, ry1, rz1, u2, v2, w2, rx2, ry2, rz2]

Bending in the x-y plane uses Iz (rotation about z). Bending in the x-z
plane uses Iy (rotation about y). Shear deformation and rotary inertia
are neglected, so the element is exact for cubic deflection only.
"""

from __future__ import annotations

import numpy as np

DOF_NAMES = ("ux", "uy", "uz", "rx", "ry", "rz")

_GLOBAL_Z = np.array([0.0, 0.0, 1.0])
_GLOBAL_Y = np.array([0.0, 1.0, 0.0])


def local_axes(p1, p2, roll=0.0, up=None):
    """Return the 3x3 rotation matrix whose rows are the local x, y, z axes.

    The local z axis is the component of ``up`` perpendicular to the
    member (global Z by default, global Y for near-vertical members).
    ``roll`` then rotates the section about local x, in radians.
    """
    p1 = np.asarray(p1, dtype=float)
    p2 = np.asarray(p2, dtype=float)
    d = p2 - p1
    length = np.linalg.norm(d)
    if length == 0.0:
        raise ValueError("beam has zero length")
    ex = d / length

    if up is None:
        up = _GLOBAL_Y if abs(ex @ _GLOBAL_Z) > 0.999 else _GLOBAL_Z
    up = np.asarray(up, dtype=float)
    z0 = up - (up @ ex) * ex
    nz = np.linalg.norm(z0)
    if nz < 1e-9:
        raise ValueError("'up' vector is parallel to the beam axis")
    z0 /= nz
    y0 = np.cross(z0, ex)

    c, s = np.cos(roll), np.sin(roll)
    ey = c * y0 + s * z0
    ez = -s * y0 + c * z0
    return np.vstack([ex, ey, ez]), length


def transformation(R):
    """12x12 transformation from global to local element dofs."""
    T = np.zeros((12, 12))
    for i in range(4):
        T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = R
    return T


def _shear_ratio(E, I, G, As, L):
    """Timoshenko parameter 12 E I / (G As L^2); zero means Euler-Bernoulli."""
    return 0.0 if As is None else 12.0 * E * I / (G * As * L**2)


def local_stiffness(E, G, A, Iy, Iz, J, L, Asy=None, Asz=None):
    """12x12 local stiffness. Give shear areas ``Asy``/``Asz`` for Timoshenko beams."""
    k = np.zeros((12, 12))

    # axial: u1, u2
    a = E * A / L
    k[np.ix_([0, 6], [0, 6])] = a * np.array([[1, -1], [-1, 1]])

    # torsion: rx1, rx2
    t = G * J / L
    k[np.ix_([3, 9], [3, 9])] = t * np.array([[1, -1], [-1, 1]])

    # bending in x-y (v, rz), uses Iz
    phi = _shear_ratio(E, Iz, G, Asy, L)
    c = E * Iz / ((1.0 + phi) * L**3)
    kb = c * np.array([
        [12, 6 * L, -12, 6 * L],
        [6 * L, (4 + phi) * L**2, -6 * L, (2 - phi) * L**2],
        [-12, -6 * L, 12, -6 * L],
        [6 * L, (2 - phi) * L**2, -6 * L, (4 + phi) * L**2],
    ])
    idx = [1, 5, 7, 11]
    k[np.ix_(idx, idx)] = kb

    # bending in x-z (w, ry), uses Iy. Coupling terms change sign
    # because positive ry tips the section toward -z.
    phi = _shear_ratio(E, Iy, G, Asz, L)
    c = E * Iy / ((1.0 + phi) * L**3)
    kb = c * np.array([
        [12, -6 * L, -12, -6 * L],
        [-6 * L, (4 + phi) * L**2, 6 * L, (2 - phi) * L**2],
        [-12, 6 * L, 12, 6 * L],
        [-6 * L, (2 - phi) * L**2, 6 * L, (4 + phi) * L**2],
    ])
    idx = [2, 4, 8, 10]
    k[np.ix_(idx, idx)] = kb
    return k


def local_mass(rho, A, J, L):
    """Consistent mass matrix (no rotary inertia or shear terms in bending)."""
    m = np.zeros((12, 12))
    mm = np.array([[2, 1], [1, 2]])

    m[np.ix_([0, 6], [0, 6])] = rho * A * L / 6 * mm
    m[np.ix_([3, 9], [3, 9])] = rho * J * L / 6 * mm  # polar inertia rho*J per length

    c = rho * A * L / 420
    mb = c * np.array([
        [156, 22 * L, 54, -13 * L],
        [22 * L, 4 * L**2, 13 * L, -3 * L**2],
        [54, 13 * L, 156, -22 * L],
        [-13 * L, -3 * L**2, -22 * L, 4 * L**2],
    ])
    m[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])] = mb

    mb = c * np.array([
        [156, -22 * L, 54, 13 * L],
        [-22 * L, 4 * L**2, -13 * L, -3 * L**2],
        [54, -13 * L, 156, 22 * L],
        [13 * L, -3 * L**2, 22 * L, 4 * L**2],
    ])
    m[np.ix_([2, 4, 8, 10], [2, 4, 8, 10])] = mb
    return m


def uniform_load_vector(w, L):
    """Equivalent nodal loads for a uniform line load in local axes.

    ``w`` is (wx, wy, wz) in force per unit length along local x, y, z.
    Returns the 12-vector of fixed-end forces that act on the nodes.
    """
    wx, wy, wz = w
    f = np.zeros(12)
    f[0] = f[6] = wx * L / 2
    f[1] = f[7] = wy * L / 2
    f[5] = wy * L**2 / 12
    f[11] = -wy * L**2 / 12
    f[2] = f[8] = wz * L / 2
    f[4] = -wz * L**2 / 12
    f[10] = wz * L**2 / 12
    return f


def geometric_stiffness(N, A, Iy, Iz, L):
    """Local geometric (initial stress) stiffness for an axial force ``N``.

    ``N`` is positive in tension. Uses the cubic shape functions, so it pairs
    with ``local_stiffness`` for linear buckling. The torsion term carries the
    polar radius of gyration, (Iy + Iz) / A.
    """
    kg = np.zeros((12, 12))
    kg[np.ix_([3, 9], [3, 9])] = N * (Iy + Iz) / (A * L) * np.array([[1, -1], [-1, 1]])

    c = N / (30.0 * L)
    kg[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])] = c * np.array([
        [36, 3 * L, -36, 3 * L],
        [3 * L, 4 * L**2, -3 * L, -L**2],
        [-36, -3 * L, 36, -3 * L],
        [3 * L, -L**2, -3 * L, 4 * L**2],
    ])
    kg[np.ix_([2, 4, 8, 10], [2, 4, 8, 10])] = c * np.array([
        [36, -3 * L, -36, -3 * L],
        [-3 * L, 4 * L**2, 3 * L, -L**2],
        [-36, 3 * L, 36, 3 * L],
        [-3 * L, -L**2, 3 * L, 4 * L**2],
    ])
    return kg


def release_indices(names):
    """Map names like ``"rz1"`` (node 1 end) or ``"ry2"`` (node 2 end) to local dof indices."""
    out = []
    for name in names:
        if len(name) != 3 or name[:2] not in DOF_NAMES or name[2] not in "12":
            raise ValueError(
                f"bad release {name!r}: use a dof name plus the end, e.g. 'rz1' or 'ry2'"
            )
        out.append(DOF_NAMES.index(name[:2]) + (0 if name[2] == "1" else 6))
    return sorted(set(out))


def condense(k, m, f, released):
    """Statically condense released dofs out of an element.

    Returns 12x12 matrices and a 12-vector with zeros in the released rows and
    columns, so a released end carries no force or moment in that dof.
    """
    if not released:
        return k, m, f
    r = list(released)
    c = [i for i in range(12) if i not in r]
    krr = k[np.ix_(r, r)]
    if np.linalg.cond(krr) > 1e12:
        raise ValueError("these end releases make the element a mechanism")
    G = -np.linalg.solve(krr, k[np.ix_(r, c)])
    S = np.zeros((12, len(c)))
    S[c, np.arange(len(c))] = 1.0
    S[r, :] = G

    def embed_matrix(a):
        out = np.zeros((12, 12))
        out[np.ix_(c, c)] = a
        return out

    kc = embed_matrix(S.T @ k @ S)
    mc = None if m is None else embed_matrix(S.T @ m @ S)
    fc = None
    if f is not None:
        fc = np.zeros(12)
        fc[c] = S.T @ f
    return kc, mc, fc

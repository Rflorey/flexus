"""Static results against closed-form beam theory."""

import numpy as np
import pytest

from frame3d import Material, Model, Section

from conftest import E, G, MAT, SEC, straight_beam

L = 3.0
P = 10e3
RTOL = 1e-9


def test_cantilever_tip_load_both_planes():
    # Load in global Y bends about local z (Iz); load in global Z bends about local y (Iy).
    for load, inertia in (("fy", SEC.Iz), ("fz", SEC.Iy)):
        m = straight_beam((0, 0, 0), (L, 0, 0), 1)
        m.fix(0)
        m.add_load(1, **{load: P})
        res = m.solve_static()
        disp = P * L**3 / (3 * E * inertia)
        rot = P * L**2 / (2 * E * inertia)
        dof = "uy" if load == "fy" else "uz"
        assert res.u(1, dof) == pytest.approx(disp, rel=RTOL)
        # Tip rotation: +rz for load along +y, -ry for load along +z
        rdof, sign = ("rz", 1) if load == "fy" else ("ry", -1)
        assert res.u(1, rdof) == pytest.approx(sign * rot, rel=RTOL)
        # Reactions at the wall
        assert res.reaction(0, dof) == pytest.approx(-P, rel=RTOL)


def test_cantilever_wall_moment():
    m = straight_beam((0, 0, 0), (L, 0, 0), 4)
    m.fix(0)
    m.add_load(4, fy=P)
    res = m.solve_static()
    assert res.reaction(0, "rz") == pytest.approx(-P * L, rel=RTOL)


def test_axial_and_torsion():
    m = straight_beam((0, 0, 0), (L, 0, 0), 3)
    m.fix(0)
    m.add_load(3, fx=P, mx=500.0)
    res = m.solve_static()
    assert res.u(3, "ux") == pytest.approx(P * L / (E * SEC.A), rel=RTOL)
    assert res.u(3, "rx") == pytest.approx(500.0 * L / (G * SEC.J), rel=RTOL)


def test_simply_supported_uniform_load():
    n = 2  # one node at midspan
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0, ("ux", "uy", "uz", "rx"))
    m.fix(n, ("uy", "uz"))
    w = 5e3
    for b in range(n):
        m.add_uniform_load(b, wy=w)
    res = m.solve_static()
    mid = 5 * w * L**4 / (384 * E * SEC.Iz)
    assert res.u(1, "uy") == pytest.approx(mid, rel=RTOL)
    assert res.u(0, "rz") == pytest.approx(w * L**3 / (24 * E * SEC.Iz), rel=RTOL)
    assert res.reaction(0, "uy") == pytest.approx(-w * L / 2, rel=RTOL)
    assert res.reaction(n, "uy") == pytest.approx(-w * L / 2, rel=RTOL)


def test_simply_supported_uniform_load_weak_axis():
    n = 2
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0, ("ux", "uy", "uz", "rx"))
    m.fix(n, ("uy", "uz"))
    w = 5e3
    for b in range(n):
        m.add_uniform_load(b, wz=w)
    res = m.solve_static()
    assert res.u(1, "uz") == pytest.approx(5 * w * L**4 / (384 * E * SEC.Iy), rel=RTOL)


def test_fixed_fixed_uniform_load_end_moment():
    n = 4
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0)
    m.fix(n)
    w = 2e3
    for b in range(n):
        m.add_uniform_load(b, wy=w)
    res = m.solve_static()
    assert res.u(n // 2, "uy") == pytest.approx(w * L**4 / (384 * E * SEC.Iz), rel=RTOL)
    assert res.reaction(0, "rz") == pytest.approx(-w * L**2 / 12, rel=RTOL)
    assert res.reaction(n, "rz") == pytest.approx(w * L**2 / 12, rel=RTOL)


def test_fixed_pinned_midspan_point_load():
    # Propped cantilever, point load at midspan: tip reaction 5P/16 at the prop.
    n = 2
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0)
    m.fix(n, ("uy", "uz"))
    m.add_load(1, fy=-P)
    res = m.solve_static()
    assert res.reaction(n, "uy") == pytest.approx(5 * P / 16, rel=RTOL)
    assert res.reaction(0, "uy") == pytest.approx(11 * P / 16, rel=RTOL)


def test_portal_frame_sway():
    """Fixed-base portal under a lateral load at beam level.

    Closed form (axial strain neglected, so the area is made very large):
        delta = H h^3 (4 + 6k) / (24 E Ic (1 + 6k)),  k = (Ib/Lb) / (Ic/h)
    """
    h, Lb, H = 4.0, 6.0, 20e3
    big = 1e3
    col = Section(A=SEC.A * big, Iy=SEC.Iy, Iz=SEC.Iz, J=SEC.J)
    beam = Section(A=SEC.A * big, Iy=SEC.Iy, Iz=SEC.Iz * 3, J=SEC.J)
    m = Model()
    for nid, xyz in {1: (0, 0, 0), 2: (0, 0, h), 3: (Lb, 0, h), 4: (Lb, 0, 0)}.items():
        m.add_node(nid, xyz)
    m.add_beam("c1", 1, 2, MAT, col, up=(1, 0, 0))
    m.add_beam("bm", 2, 3, MAT, beam)
    m.add_beam("c2", 4, 3, MAT, col, up=(1, 0, 0))
    m.fix(1)
    m.fix(4)
    m.add_load(2, fx=H)

    # Sway in global X: columns bend about the axis that carries x-z plane bending.
    # Columns run along Z with up=X, so local z = X and bending in X uses Iy.
    # The beam runs along X with up=Z, so its in-plane bending uses Iy as well.
    col_y = Section(A=col.A, Iy=SEC.Iz, Iz=SEC.Iy, J=SEC.J)
    beam_y = Section(A=beam.A, Iy=SEC.Iz * 3, Iz=SEC.Iy, J=SEC.J)
    m = Model()
    for nid, xyz in {1: (0, 0, 0), 2: (0, 0, h), 3: (Lb, 0, h), 4: (Lb, 0, 0)}.items():
        m.add_node(nid, xyz)
    m.add_beam("c1", 1, 2, MAT, col_y, up=(1, 0, 0))
    m.add_beam("bm", 2, 3, MAT, beam_y)
    m.add_beam("c2", 4, 3, MAT, col_y, up=(1, 0, 0))
    m.fix(1)
    m.fix(4)
    m.add_load(2, fx=H)
    res = m.solve_static()

    Ic, Ib = SEC.Iz, SEC.Iz * 3
    k = (Ib / Lb) / (Ic / h)
    expected = H * h**3 * (4 + 6 * k) / (24 * E * Ic * (1 + 6 * k))
    assert res.u(2, "ux") == pytest.approx(expected, rel=2e-3)
    assert res.u(3, "ux") == pytest.approx(expected, rel=2e-3)
    # Global equilibrium
    assert res.reaction(1, "ux") + res.reaction(4, "ux") == pytest.approx(-H, rel=1e-9)


def test_equilibrium_on_a_skew_frame():
    rng = np.random.default_rng(7)
    m = Model()
    pts = {1: (0, 0, 0), 2: (2.0, 0.5, 3.0), 3: (4.0, -1.0, 3.5), 4: (5.0, 2.0, 0.0)}
    for k, v in pts.items():
        m.add_node(k, v)
    m.add_beam("a", 1, 2, MAT, SEC, roll=0.3)
    m.add_beam("b", 2, 3, MAT, SEC, roll=-0.7)
    m.add_beam("c", 3, 4, MAT, SEC)
    m.fix(1)
    m.fix(4, ("ux", "uy", "uz"))
    f = rng.normal(size=3) * 1e3
    mom = rng.normal(size=3) * 1e3
    m.add_load(2, fx=f[0], fy=f[1], fz=f[2], mx=mom[0], my=mom[1], mz=mom[2])
    m.add_uniform_load("b", wy=300.0, wz=-200.0)
    res = m.solve_static()

    # Sum the reactions and the applied loads about the origin.
    ids = res.node_ids
    xyz = {n: np.asarray(m.nodes[n]) for n in ids}
    force = np.zeros(3)
    moment = np.zeros(3)
    for n in ids:
        r = res.reactions[n]
        force += r[:3]
        moment += r[3:] + np.cross(xyz[n], r[:3])
    applied_f = f.copy()
    applied_m = mom + np.cross(xyz[2], f)
    # distributed load on beam b, in global axes
    R, L = m._axes(m.beams["b"])
    wg = R.T @ np.array([0.0, 300.0, -200.0])
    mid = 0.5 * (xyz[2] + xyz[3])
    applied_f += wg * L
    applied_m += np.cross(mid, wg * L)
    assert force + applied_f == pytest.approx(np.zeros(3), abs=1e-6)
    assert moment + applied_m == pytest.approx(np.zeros(3), abs=1e-6)


def test_unsupported_model_raises():
    m = straight_beam((0, 0, 0), (L, 0, 0), 1)
    m.add_load(1, fy=1.0)
    with pytest.raises(ValueError):
        m.solve_static()


def test_mechanism_raises():
    m = straight_beam((0, 0, 0), (L, 0, 0), 1)
    m.fix(0, ("ux", "uy", "uz"))  # still free to rotate about the support
    m.add_load(1, fy=1.0)
    with pytest.raises(ValueError):
        m.solve_static()

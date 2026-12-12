"""Linear buckling against Euler column loads."""

import numpy as np
import pytest

from frame3d import Model

from conftest import E, MAT, SEC, straight_beam

L = 3.0
PI2EI = np.pi**2 * E * SEC.Iz  # weak axis governs
P_REF = 1e3


def column(n, ends):
    """Column along X with a unit-ish compressive load; ends: 'pp', 'fp', 'ff', 'fc'."""
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    if ends[0] == "f":
        m.fix(0)
    else:
        m.fix(0, ("ux", "uy", "uz", "rx"))
    if ends[1] == "p":
        m.fix(n, ("uy", "uz"))
    elif ends[1] == "f":
        m.fix(n, ("uy", "uz", "ry", "rz", "rx"))
    m.add_load(n, fx=-P_REF)
    return m


def critical_load(m):
    return m.solve_buckling(1).load_factors[0] * P_REF


def test_pinned_pinned():
    assert critical_load(column(24, "pp")) == pytest.approx(PI2EI / L**2, rel=1e-5)


def test_fixed_free():
    m = straight_beam((0, 0, 0), (L, 0, 0), 16)
    m.fix(0)
    m.add_load(16, fx=-P_REF)
    assert critical_load(m) == pytest.approx(PI2EI / (4 * L**2), rel=1e-5)


def test_fixed_pinned():
    # Effective length 0.699 L; the exact factor solves tan(x) = x, x = 4.4934
    x = 4.493409457909064
    assert critical_load(column(24, "fp")) == pytest.approx(x**2 * E * SEC.Iz / L**2, rel=1e-5)


def test_fixed_fixed():
    assert critical_load(column(24, "ff")) == pytest.approx(4 * PI2EI / L**2, rel=1e-5)


def test_second_mode_of_pinned_pinned():
    lam = column(32, "pp").solve_buckling(2).load_factors * P_REF
    assert lam[0] == pytest.approx(PI2EI / L**2, rel=1e-5)
    assert lam[1] == pytest.approx(4 * PI2EI / L**2, rel=1e-4)


def test_mesh_refinement_converges_from_above():
    coarse = critical_load(column(2, "pp"))
    fine = critical_load(column(8, "pp"))
    exact = PI2EI / L**2
    assert coarse >= fine >= exact * (1 - 1e-12)
    assert abs(fine / exact - 1) < abs(coarse / exact - 1)


def test_load_factor_scales_inversely_with_load():
    m = column(8, "pp")
    base = m.solve_buckling(1).load_factors[0]
    m2 = column(8, "pp")
    m2.add_load(8, fx=-P_REF)  # doubles the compression
    assert m2.solve_buckling(1).load_factors[0] == pytest.approx(base / 2, rel=1e-9)


def test_orientation_does_not_change_the_load():
    """A cantilever column laid along a skew direction, rolled, loaded along its axis."""
    d = np.array([1.0, 2.0, 3.0])
    d /= np.linalg.norm(d)
    n = 16
    m = Model()
    for i in range(n + 1):
        m.add_node(i, L * d * i / n)
    for i in range(n):
        m.add_beam(i, i, i + 1, MAT, SEC, roll=0.4)
    m.fix(0)
    m.add_load(n, fx=-P_REF * d[0], fy=-P_REF * d[1], fz=-P_REF * d[2])
    assert critical_load(m) == pytest.approx(PI2EI / (4 * L**2), rel=1e-5)


def test_tension_only_has_no_buckling_mode():
    m = straight_beam((0, 0, 0), (L, 0, 0), 4)
    m.fix(0)
    m.add_load(4, fx=P_REF)
    with pytest.raises(ValueError):
        m.solve_buckling()


def test_releases_are_not_supported():
    m2 = Model()
    m2.add_node(0, (0, 0, 0))
    m2.add_node(1, (L, 0, 0))
    m2.add_beam(0, 0, 1, MAT, SEC, releases=("rz2",))
    m2.fix(0)
    m2.fix(1, ("uy", "uz", "ry", "rz", "rx"))
    m2.add_load(1, fx=-1.0)
    with pytest.raises(NotImplementedError):
        m2.solve_buckling()

"""End releases and Timoshenko shear deformation against closed-form results."""

import pytest

from frame3d import Model, Section

from conftest import E, G, MAT, SEC

L = 3.0
RTOL = 1e-9


def fixed_pinned(n, w):
    """Fixed at node 0, pinned at node n by releasing rz at that end of the last beam."""
    m = Model()
    for i in range(n + 1):
        m.add_node(i, (L * i / n, 0, 0))
    for i in range(n):
        rel = ("rz2",) if i == n - 1 else ()
        m.add_beam(i, i, i + 1, MAT, SEC, releases=rel)
    m.fix(0)
    m.fix(n)  # translations and the node rotation; the release frees the beam end
    for i in range(n):
        m.add_uniform_load(i, wy=w)
    return m


def test_fixed_pinned_uniform_load_reactions():
    w = 4e3
    res = fixed_pinned(4, w).solve_static()
    n = 4
    # Prop reaction 3wL/8, fixed-end shear 5wL/8, fixed-end moment wL^2/8
    assert res.reaction(n, "uy") == pytest.approx(-3 * w * L / 8, rel=RTOL)
    assert res.reaction(0, "uy") == pytest.approx(-5 * w * L / 8, rel=RTOL)
    assert res.reaction(0, "rz") == pytest.approx(-w * L**2 / 8, rel=RTOL)
    # The released end passes no moment to its support
    assert res.reaction(n, "rz") == pytest.approx(0.0, abs=1e-6)
    assert abs(res.internal_forces(n - 1, n=2)["Mz"][-1]) < 1e-6


def test_hinge_turns_the_left_span_into_a_cantilever():
    """Fixed at node 0, hinge at node 1, roller at node 2, load P at the hinge.

    The hinge passes no moment, so the left span behaves as a cantilever of
    length a carrying all of P at its tip. The right span, with no load on
    it, only rotates rigidly about the roller and carries no force.
    """
    a = L / 2
    P = 8e3
    m = Model()
    for i, x in enumerate((0.0, a, 2 * a)):
        m.add_node(i, (x, 0, 0))
    m.add_beam(0, 0, 1, MAT, SEC, releases=("rz2",))
    m.add_beam(1, 1, 2, MAT, SEC)
    m.fix(0)
    m.fix(2, ("ux", "uy", "uz", "rx"))
    m.add_load(1, fy=-P)
    res = m.solve_static()
    assert res.u(1, "uy") == pytest.approx(-P * a**3 / (3 * E * SEC.Iz), rel=RTOL)
    assert res.reaction(0, "uy") == pytest.approx(P, rel=RTOL)
    assert abs(res.reaction(0, "rz")) == pytest.approx(P * a, rel=RTOL)
    assert res.reaction(2, "uy") == pytest.approx(0.0, abs=1e-6)
    assert abs(res.internal_forces(0, n=2)["Mz"][-1]) < 1e-6


def test_mechanism_from_releases_is_rejected():
    m = Model()
    m.add_node(0, (0, 0, 0))
    m.add_node(1, (L, 0, 0))
    with pytest.raises(ValueError):
        m.add_beam(0, 0, 1, MAT, SEC, releases=("rx1", "rx2"))
    assert 0 not in m.beams
    with pytest.raises(ValueError):
        m.add_beam(0, 0, 1, MAT, SEC, releases=("zz1",))


def test_timoshenko_cantilever_tip_deflection():
    sec = Section.rectangle(0.1, 0.2)
    P = 10e3
    for load, inertia, area_s, dof in (
        ("fy", sec.Iz, sec.Asy, "uy"),
        ("fz", sec.Iy, sec.Asz, "uz"),
    ):
        m = Model()
        for i in range(3):
            m.add_node(i, (L * i / 2, 0, 0))
        for i in range(2):
            m.add_beam(i, i, i + 1, MAT, sec, shear=True)
        m.fix(0)
        m.add_load(2, **{load: P})
        got = m.solve_static().u(2, dof)
        expected = P * L**3 / (3 * E * inertia) + P * L / (G * area_s)
        assert got == pytest.approx(expected, rel=RTOL)


def test_timoshenko_uniform_load_midspan():
    sec = Section.rectangle(0.1, 0.2)
    w = 5e3
    m = Model()
    for i in range(3):
        m.add_node(i, (L * i / 2, 0, 0))
    for i in range(2):
        m.add_beam(i, i, i + 1, MAT, sec, shear=True)
        m.add_uniform_load(i, wy=w)
    m.fix(0, ("ux", "uy", "uz", "rx"))
    m.fix(2, ("uy", "uz"))
    got = m.solve_static().u(1, "uy")
    expected = 5 * w * L**4 / (384 * E * sec.Iz) + w * L**2 / (8 * G * sec.Asy)
    assert got == pytest.approx(expected, rel=RTOL)


def test_shear_matters_more_for_deep_members():
    # Tip deflection with shear is larger, and the gap grows as the span shortens.
    ratios = []
    for length in (6.0, 1.0):
        sec = Section.rectangle(0.1, 0.2)
        out = []
        for shear in (False, True):
            m = Model()
            m.add_node(0, (0, 0, 0))
            m.add_node(1, (length, 0, 0))
            m.add_beam(0, 0, 1, MAT, sec, shear=shear)
            m.fix(0)
            m.add_load(1, fz=1e3)
            out.append(m.solve_static().u(1, "uz"))
        assert out[1] > out[0]
        ratios.append(out[1] / out[0])
    assert ratios[1] > ratios[0]


def test_shear_needs_shear_areas():
    m = Model()
    m.add_node(0, (0, 0, 0))
    m.add_node(1, (L, 0, 0))
    with pytest.raises(ValueError):
        m.add_beam(0, 0, 1, MAT, SEC, shear=True)  # conftest section has no shear areas

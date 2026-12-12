"""Results must not depend on how the member sits in global space."""

import numpy as np
import pytest

from frame3d import Section

from conftest import E, SEC, straight_beam

L, P = 3.0, 10e3


def test_roll_swaps_the_bending_axis():
    # Same load along global Y. Without roll it bends about local z (Iz);
    # rolled 90 degrees the same load bends about local y (Iy).
    base = straight_beam((0, 0, 0), (L, 0, 0), 1, roll=0.0)
    rolled = straight_beam((0, 0, 0), (L, 0, 0), 1, roll=np.pi / 2)
    for m in (base, rolled):
        m.fix(0)
        m.add_load(1, fy=P)
    d0 = base.solve_static().u(1, "uy")
    d90 = rolled.solve_static().u(1, "uy")
    assert d0 == pytest.approx(P * L**3 / (3 * E * SEC.Iz), rel=1e-9)
    assert d90 == pytest.approx(P * L**3 / (3 * E * SEC.Iy), rel=1e-9)


def test_roll_by_45_degrees_couples_the_axes():
    m = straight_beam((0, 0, 0), (L, 0, 0), 1, roll=np.pi / 4)
    m.fix(0)
    m.add_load(1, fy=P)
    res = m.solve_static()
    # A load not on a principal axis moves the tip sideways as well.
    assert abs(res.u(1, "uz")) > 0.1 * abs(res.u(1, "uy"))
    # The work done by the load equals half of load times displacement.
    c = np.cos(np.pi / 4)
    compliance = (c**2 / SEC.Iz + c**2 / SEC.Iy) * L**3 / (3 * E)
    assert res.u(1, "uy") == pytest.approx(P * compliance, rel=1e-9)


@pytest.mark.parametrize("direction", [(1, 2, 3), (-2, 1, 0.5), (0, 0, 1), (0, 1, 0)])
def test_modal_frequencies_independent_of_direction(direction):
    d = np.asarray(direction, float)
    d /= np.linalg.norm(d)
    ref = straight_beam((0, 0, 0), (L, 0, 0), 12)
    rot = straight_beam((0, 0, 0), L * d, 12, roll=0.4)
    for m in (ref, rot):
        m.fix(0)
    f_ref = ref.solve_modal(8).frequencies
    f_rot = rot.solve_modal(8).frequencies
    assert f_rot == pytest.approx(f_ref, rel=1e-7)


def test_free_body_has_six_rigid_modes():
    m = straight_beam((0, 0, 0), (L, 1.0, 0.5), 6, roll=0.2)
    K, M, _ = m.assemble(with_mass=True)
    import scipy.linalg as sla

    w2 = sla.eigh(K.toarray(), M.toarray(), eigvals_only=True)
    scale = w2[-1]
    assert np.all(np.abs(w2[:6]) < 1e-9 * scale)
    assert w2[6] > 1e-6 * scale


def test_stiffness_and_mass_are_symmetric():
    m = straight_beam((0, 0, 0), (L, 1.0, 0.5), 5, roll=0.2)
    K, M, _ = m.assemble(with_mass=True)
    assert abs(K - K.T).max() < 1e-6 * abs(K).max()
    assert abs(M - M.T).max() < 1e-12 * abs(M).max()

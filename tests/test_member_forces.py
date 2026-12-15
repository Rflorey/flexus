"""Member end forces, internal force diagrams, and stress."""

import numpy as np
import pytest

from flexus import Section
from flexus.fea import assembly

from conftest import straight_beam

L, P = 3.0, 10e3


def test_cantilever_forces_and_root_stress():
    sec = Section.rectangle(0.1, 0.2)
    m = straight_beam((0, 0, 0), (L, 0, 0), 4, section=sec)
    m.fix(0)
    m.add_load(4, fy=P, fx=2e3)
    res = m.solve_static()
    f = res.internal_forces(0, n=2)  # first element, x = 0 and x = L/4
    # Root: shear P, moment magnitude P*L, axial tension 2 kN
    assert f["Vy"][0] == pytest.approx(P, rel=1e-9)
    assert abs(f["Mz"][0]) == pytest.approx(P * L, rel=1e-9)
    assert f["N"][0] == pytest.approx(2e3, rel=1e-9)
    s = res.stresses(0, n=2)
    expected = 2e3 / sec.A + P * L * sec.cy / sec.Iz
    assert s["sigma_max"][0] == pytest.approx(expected, rel=1e-9)
    # The moment falls to zero at the tip
    tip = res.internal_forces(3, n=2)
    assert abs(tip["Mz"][-1]) < 1e-6


def test_moment_diagram_of_a_uniformly_loaded_span():
    n = 2
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0, ("ux", "uy", "uz", "rx"))
    m.fix(n, ("uy", "uz"))
    w = 5e3
    for b in range(n):
        m.add_uniform_load(b, wy=w)
    res = m.solve_static()
    a = res.internal_forces(0, n=21)
    b = res.internal_forces(1, n=21)
    mid_a, mid_b = abs(a["Mz"][-1]), abs(b["Mz"][0])
    assert mid_a == pytest.approx(w * L**2 / 8, rel=1e-9)
    assert mid_b == pytest.approx(w * L**2 / 8, rel=1e-9)
    # The diagram follows w x (L - x) / 2 along the first half
    x = a["x"]
    assert np.abs(a["Mz"]) == pytest.approx(w * x * (L - x) / 2, rel=1e-9, abs=1e-6)
    # Shear at the left support is wL/2 and passes through zero at midspan
    assert abs(a["Vy"][0]) == pytest.approx(w * L / 2, rel=1e-9)
    assert abs(b["Vy"][0]) < 1e-6


def test_moment_and_shear_diagrams_agree():
    """dMz/dx = -Vy and dMy/dx = +Vz, including under distributed load."""
    m = straight_beam((0, 0, 0), (L, 0.5, 0.2), 1, roll=0.3)
    m.fix(0)
    m.add_uniform_load(0, wy=3e3, wz=-2e3)
    res = m.solve_static()
    f = res.internal_forces(0, n=401)
    dx = f["x"][1] - f["x"][0]
    dMz = np.gradient(f["Mz"], dx, edge_order=2)
    dMy = np.gradient(f["My"], dx, edge_order=2)
    assert dMz == pytest.approx(-f["Vy"], rel=1e-6, abs=1e-3)
    assert dMy == pytest.approx(f["Vz"], rel=1e-6, abs=1e-3)


def test_free_end_carries_only_the_applied_load():
    m = straight_beam((0, 0, 0), (L, 0, 0), 3)
    m.fix(0)
    m.add_load(3, fy=P, mx=300.0)
    res = m.solve_static()
    tip = res.internal_forces(2, n=2)
    assert tip["Vy"][-1] == pytest.approx(P, rel=1e-9)
    assert tip["T"][-1] == pytest.approx(300.0, rel=1e-9)
    for key in ("N", "Vz", "My", "Mz"):
        assert abs(tip[key][-1]) < 1e-6, key
    # Torque is constant along the member
    assert res.internal_forces(0)["T"] == pytest.approx(300.0, rel=1e-9)


def test_axial_force_sign():
    m = straight_beam((0, 0, 0), (L, 0, 0), 2)
    m.fix(0)
    m.add_load(2, fx=-4e3)
    assert m_axial(m) == pytest.approx(-4e3, rel=1e-9)


def m_axial(m):
    return m.solve_static().axial_force(0)


def test_stresses_need_fiber_distances():
    m = straight_beam((0, 0, 0), (L, 0, 0), 1)  # conftest section has no cy, cz
    m.fix(0)
    m.add_load(1, fy=1.0)
    with pytest.raises(ValueError):
        m.solve_static().stresses(0)


def test_end_forces_are_the_same_with_the_node_index_kept():
    m = straight_beam((0, 0, 0), (L, 1.0, -0.5), 5)
    m.fix(0)
    m.add_load(5, fx=1e3, fy=-2e3, fz=3e3, mx=40.0)
    m.add_uniform_load(2, wy=-4e3)
    res = m.solve_static()
    for bid in m.beams:  # the result keeps each node's place; built afresh, it is the same
        fresh = assembly.member_end_forces(m, bid, res._u, res.node_ids)
        assert np.array_equal(res.end_forces(bid), fresh)
    kept = res._node_index
    res.node_ids = list(res.node_ids)  # given another list, the result works it out again
    assert res._node_index is not kept and res._node_index == kept


def test_section_helpers():
    sq = Section.rectangle(0.1, 0.1)
    assert sq.J == pytest.approx(0.1406 * 0.1**4, rel=2e-3)
    assert Section.circle(0.1).J == pytest.approx(np.pi * 0.1**4 / 32, rel=1e-12)
    pipe = Section.pipe(0.2, 0.01)
    assert pipe.A == pytest.approx(np.pi * (0.2**2 - 0.18**2) / 4, rel=1e-12)
    with pytest.raises(ValueError):
        Section.pipe(0.2, 0.1)

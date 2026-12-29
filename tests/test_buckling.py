"""Linear buckling against Euler column loads."""

import numpy as np
import pytest

import golden
from flexus import Model
from flexus.core import linalg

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


# ---- released ends -----------------------------------------------------------------------------

def held_column(n, releases, d=(1.0, 0.0, 0.0), roll=0.0, held=("uy", "uz", "rx", "ry", "rz")):
    """A column of n beams between two nodes that can't turn, whose ``releases`` let it turn
    there itself. It runs along ``d``, and is pushed along it."""
    d = np.array(d) / np.linalg.norm(d)
    m = Model()
    for i in range(n + 1):
        m.add_node(i, L * d * i / n)
    for i in range(n):
        ends = [r for r in releases if (r[-1] == "1" and i == 0) or (r[-1] == "2" and i == n - 1)]
        m.add_beam(i, i, i + 1, MAT, SEC, roll=roll, releases=ends)
    m.fix(0)
    m.fix(n, held)
    m.add_load(n, fx=-P_REF * d[0], fy=-P_REF * d[1], fz=-P_REF * d[2])
    return m


BOTH = ("ry1", "rz1", "ry2", "rz2")


def test_a_column_pinned_to_its_nodes_by_releases_buckles_as_one_on_pins():
    assert critical_load(held_column(24, BOTH)) == pytest.approx(PI2EI / L**2, rel=1e-5)
    x = 4.493409457909064  # as in test_fixed_pinned
    for end in (BOTH[:2], BOTH[2:]):
        assert critical_load(held_column(24, end)) == pytest.approx(x**2 * E * SEC.Iz / L**2,
                                                                     rel=1e-5)
    assert critical_load(held_column(24, ())) == pytest.approx(4 * PI2EI / L**2, rel=1e-5)


def test_pins_by_releases_give_the_modes_that_pins_by_supports_do():
    released, supported = held_column(8, BOTH), column(8, "pp")
    ours, theirs = released.solve_buckling(5), supported.solve_buckling(5)
    assert ours.load_factors == pytest.approx(theirs.load_factors, rel=1e-9)
    inner = slice(6, 6 * 8)  # the nodes between: at its ends only the column turns, not the node
    for k in range(5):
        a, b = ours.shapes[inner, k], theirs.shapes[inner, k]
        a, b = a / np.abs(a).max(), b / np.abs(b).max()
        assert min(np.abs(a - b).max(), np.abs(a + b).max()) < 1e-6
    # The ends turn by what those on the supports do: where equilibrium puts them, and a little
    # further, which end_moves has.
    assert ours.end_beams == [0, 7] and ours.end_moves.shape == (2, 12, 5)
    turn = np.abs(theirs.shapes[4:6, 0]).max()
    assert 0 < np.abs(ours.end_moves[:, :, 0]).max() < 1e-3 * turn


def test_one_beam_with_both_ends_released_buckles_between_nodes_that_stand_still():
    """With one beam to the column its nodes hold everything but its own ends, which turn. The
    beam's cubic shape makes it 12 E I / L^2, not pi^2 E I / L^2."""
    result = held_column(1, BOTH).solve_buckling(3)
    assert result.load_factors[0] * P_REF == pytest.approx(12 * E * SEC.Iz / L**2, rel=1e-9)
    assert np.abs(result.shapes).max() < 1e-9
    moves = result.end_moves[0, :, 0]
    assert np.abs(moves).max() == pytest.approx(1.0)
    turned = np.flatnonzero(np.abs(moves) > 1e-9)
    assert list(turned) == [5, 11] and moves[5] == pytest.approx(-moves[11])


def test_a_column_at_an_angle_buckles_the_same_and_its_ends_turn_in_global_axes():
    """Held at both ends, where supports along the global axes hold it whatever its direction,
    and pushed along its length from the middle."""
    found = []
    for d in ((1.0, 0.0, 0.0), (1.0, 2.0, 3.0)):
        m = held_column(4, BOTH, d, roll=0.4, held="all")
        m.add_load(2, **dict(zip(("fx", "fy", "fz"), -P_REF * m.beam_axes(0)[0][0], strict=True)))
        result = m.solve_buckling(2)
        assert result.end_beams == [0, 3]
        local = [result.end_moves[i, :, 0].reshape(4, 3) @ m.beam_axes(bid)[0].T
                 for i, bid in enumerate(result.end_beams)]
        found.append((result.load_factors, np.array(local) / np.abs(local).max()))
    (factors, ends), (same, turned) = found
    assert factors == pytest.approx(same, rel=1e-9)
    assert min(np.abs(ends - turned).max(), np.abs(ends + turned).max()) < 1e-6


def test_a_pinned_strut_in_a_frame_buckles_at_its_own_euler_load():
    """A cantilever propped by a strut pinned to it and to the ground. The strut's own mode pushes
    on neither node, so what it is joined to doesn't matter."""
    m = straight_beam((0, 0, 2.0), (2.0, 0, 2.0), 4)
    m.fix(0)
    foot = np.array([0.5, 0.0, 0.0])
    m.add_node("foot", foot)
    m.fix("foot")
    n, places, tip = 12, ["foot"], m.nodes[4]
    for i in range(1, n):
        m.add_node(("strut", i), foot + (tip - foot) * i / n)
        places.append(("strut", i))
    places.append(4)
    for i in range(n):
        m.add_beam(("strut", i), places[i], places[i + 1], MAT, SEC,
                   releases=(BOTH[:2] if i == 0 else ()) + (BOTH[2:] if i == n - 1 else ()))
    m.add_load(4, fz=-P_REF)
    push = -m.solve_static().axial_force(("strut", 0))
    length = np.linalg.norm(tip - foot)
    assert push > 0.5 * P_REF
    assert m.solve_buckling(1).load_factors[0] * push == pytest.approx(PI2EI / length**2, rel=1e-4)


@pytest.mark.parametrize("sparse", [False, True])
def test_partly_released_ends_match_a_model_with_an_unknown_for_each(sparse, monkeypatch):
    """Ends released about one axis only, or in torsion, or both. The golden files' own way to the
    eigenvalues, with nothing taken out of either matrix, is another way to the same ones."""
    if sparse:
        monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    m = golden.releases_model()
    full = golden.spectrum("buckling", m, {n: golden.DOFS for n in (1, 4, 6)})
    result = m.solve_buckling(10)
    assert result.load_factors == pytest.approx(1 / full[:10], rel=1e-9)
    assert result.end_beams == [202, 400, 600, 602]


def test_a_planar_frames_released_ends_turn_in_its_plane_only():
    """The nodes of a planar frame are all held in its plane. An end that could turn out of it
    would let one beam buckle between two of them, where the frame as drawn can't."""
    def planar(n, roll):
        m = held_column(n, BOTH, roll=roll, held=("uy", "uz", "rx", "ry", "rz"))
        for i in range(n):
            m.fix(i, ("uy", "rx", "rz"))
        return m
    for roll, second_moment in ((0.0, SEC.Iy), (np.pi / 2, SEC.Iz),
                                (0.5, SEC.Iy * np.cos(0.5) ** 2 + SEC.Iz * np.sin(0.5) ** 2)):
        exact = np.pi**2 * E * second_moment / L**2
        held = planar(12, roll).solve_buckling(1, planar=True).load_factors[0] * P_REF
        assert held == pytest.approx(exact, rel=1e-4)
        one = planar(1, roll).solve_buckling(4, planar=True)
        assert one.load_factors * P_REF == pytest.approx(
            np.array([12, 60]) * E * second_moment / L**2, rel=1e-9)
    # Released to turn about its own z only, which is out of the plane, it doesn't turn at all.
    m = held_column(1, ("rz1", "rz2"))
    with pytest.raises(ValueError, match="no buckling mode"):
        m.solve_buckling(1, planar=True)
    assert m.solve_buckling(1).load_factors[0] * P_REF == pytest.approx(
        12 * E * SEC.Iz / L**2, rel=1e-9)

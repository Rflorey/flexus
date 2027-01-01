"""What the shape of a moment diagram does to a member's buckling (flexus.core.design.en1993.
moments): the critical moment against published results and an energy method worked out another way,
and the factors of the code's tables."""

import math

import numpy as np
import pytest
from numpy.polynomial import polynomial
from steel_books import ALONG, beam, line

from flexus.core.design.en1993 import moments

#: An IPE 500, as in the thesis below: h, and E Iz, G It and E Iw.
H, E, G = 0.5, 210e9, 210e9 / 2.6
SIDE, TORSION, WARPING = E * 2.14169e-5, G * 8.901e-7, E * 1.254258e-6
ONE = np.ones(1)
UNIFORM = 0 * ALONG + 1.0
PARABOLA, TRIANGLE = 4 * ALONG * (1 - ALONG), 2 * np.minimum(ALONG, 1 - ALONG)
#: The same between ends that can't turn, as parts of the largest between pins.
FIXED_PARABOLA, FIXED_TRIANGLE = 1.5 * PARABOLA - 1, 2 * TRIANGLE - 1


def critical(diagram, length=8.0, height=0.0, free=False):
    """Mcr of the IPE 500, in kN m."""
    times = moments.critical(np.atleast_2d(diagram) * 1.0, length * ONE, SIDE * ONE, TORSION * ONE,
                             WARPING * ONE, height * ONE, free)
    return times[0] * np.abs(diagram).max() / 1e3


# ---- the critical moment -------------------------------------------------------------------

#: From the program LTBeam, in appendix E of M. Ahnlén and J. Westlund, "Lateral torsional buckling
#: of I-beams", Master's thesis 2013:59, Chalmers University of Technology: the largest moment in an
#: 8 m or a 16 m beam as it turns over, with the loads on its axis, its top flange or its bottom
#: flange.
LTBEAM = [
    ("uniform moment", UNIFORM, 8.0, 0, 279.348), ("uniform moment", UNIFORM, 16.0, 0, 119.275),
    ("load at mid-span", TRIANGLE, 8.0, 0, 380.40), ("load at mid-span", TRIANGLE, 8.0, 1, 269.30),
    ("load at mid-span", TRIANGLE, 8.0, -1, 534.09),
    ("load at mid-span", TRIANGLE, 16.0, 0, 161.90),
    ("uniform load", PARABOLA, 8.0, 0, 316.02), ("uniform load", PARABOLA, 8.0, 1, 238.72),
    ("uniform load", PARABOLA, 8.0, -1, 417.99), ("uniform load", PARABOLA, 16.0, 0, 134.76),
    ("load at mid-span, fixed ends", FIXED_TRIANGLE, 8.0, 1, 214.98),
    ("load at mid-span, fixed ends", FIXED_TRIANGLE, 8.0, -1, 1055.8),
    ("uniform load, fixed ends", FIXED_PARABOLA, 8.0, 1, 305.37),
    ("uniform load, fixed ends", FIXED_PARABOLA, 8.0, -1, 1698.9),
]


@pytest.mark.parametrize("what, diagram, length, top, published", LTBEAM)
def test_the_critical_moment_is_that_of_ltbeam(what, diagram, length, top, published):
    assert critical(diagram, length, top * H / 2) == pytest.approx(published, rel=3e-3)
    # which way round the member is, or bends, makes no difference
    assert critical(diagram[::-1], length, top * H / 2) == pytest.approx(
        critical(diagram, length, top * H / 2), rel=1e-9)
    assert critical(-diagram, length, -top * H / 2) == pytest.approx(
        critical(diagram, length, top * H / 2), rel=1e-9)


def test_a_uniform_moment_has_a_formula():
    formula = moments.uniform_critical(np.array([8.0, 0.0]), SIDE, TORSION, WARPING)
    assert formula[0] / 1e3 == pytest.approx(critical(UNIFORM), rel=1e-9)
    assert formula[1] == math.inf  # held all along


@pytest.mark.parametrize("ratio, published", [
    (1.0, 1.00), (0.75, 1.14), (0.5, 1.31), (0.25, 1.52), (0.0, 1.77), (-0.25, 2.05),
    (-0.5, 2.33), (-0.75, 2.57), (-1.0, 2.55)])
def test_the_factor_of_straight_diagrams_is_that_of_sn003b(ratio, published):
    """C1 of table 3.1 of the NCCI SN003b, for moments that go straight from one end to the other,
    ``ratio`` times as large. The table has one value for every beam: that of a long one, which its
    torsion holds. Its warping lets a shorter one carry a little more."""
    factors = [critical(line(1.0, ratio), length) / critical(UNIFORM, length)
               for length in (64.0, 16.0, 8.0, 4.0)]
    assert factors[0] == pytest.approx(published, rel=0.01)
    assert (np.diff(factors) >= -1e-9).all() and factors[-1] < 1.13 * published


@pytest.mark.parametrize("diagram, classic", [
    (UNIFORM, math.pi / 2), (ALONG - 1, 4.013), (-(1 - ALONG)**2, 6.43)])
def test_a_cantilever_without_warping_has_the_classic_critical_moments(diagram, classic):
    """Timoshenko and Gere: a moment at the tip, a load at the tip, and a uniform load."""
    times = moments.critical(np.atleast_2d(diagram) * 1.0, ONE, ONE, ONE, 0 * ONE, 0 * ONE, True)
    assert times[0] == pytest.approx(classic, rel=1e-3)


def tip_load(height, terms=6):
    """The tip load at which a cantilever with E Iz = G It = L = 1 and no warping turns over, when
    it acts ``height`` above the axis: the energy written out on powers of x, not sine waves."""
    powers = [np.eye(terms + 1)[n] for n in range(1, terms + 1)]

    def inside(p):
        return polynomial.polyval(1, polynomial.polyint(p))

    slopes = [polynomial.polyder(p) for p in powers]
    twist = np.array([[inside(polynomial.polymul(p, q)) for q in slopes] for p in slopes])
    bend = np.array([[inside(polynomial.polymul(polynomial.polymul([1, -2, 1], p), q))
                      for q in powers] for p in powers])
    push = np.ones((terms, terms)) * height  # the twist at the tip, squared
    scale = np.linalg.cholesky(np.linalg.inv(twist))
    low, high = 0.1, 20.0
    for _ in range(60):
        load = (low + high) / 2
        most = np.linalg.eigvalsh(scale.T @ (load**2 * bend + load * push) @ scale)[-1]
        low, high = (low, load) if most > 1 else (load, high)
    return load


@pytest.mark.parametrize("height", [0.0, 0.02, 0.05, 0.1, -0.02, -0.05, -0.1])
def test_the_height_of_a_cantilevers_tip_load_counts_as_the_energy_says(height):
    # A load that hangs from the tip gives moments below 0; the side that those above 0 would
    # compress is the top one, where the load pushes the member further over.
    times = moments.critical(np.atleast_2d(ALONG - 1), ONE, ONE, ONE, 0 * ONE, height * ONE, True)
    assert times[0] == pytest.approx(tip_load(height), rel=1e-3)


def test_many_diagrams_at_once_are_as_one_by_one():
    rng = np.random.default_rng(3)
    many = [beam(6.0, *rng.normal(size=2), points=[(rng.normal(), 2.0)], load=rng.normal())
            for _ in range(20)]
    heights, lengths = rng.choice([0.0, 0.2, -0.2], 20), rng.uniform(2, 12, 20)
    together = moments.critical(np.array(many), lengths, np.full(20, SIDE), np.full(20, TORSION),
                                np.full(20, WARPING), heights)
    for diagram, length, height, times in zip(many, lengths, heights, together, strict=True):
        assert times * np.abs(diagram).max() / 1e3 == pytest.approx(
            critical(diagram, length, height), rel=1e-9)


def test_no_moment_never_turns_a_member_over():
    times = moments.critical(np.array([0 * ALONG, UNIFORM]), 8 * np.ones(2), np.full(2, SIDE),
                             np.full(2, TORSION), np.full(2, WARPING), np.zeros(2))
    assert times[0] == math.inf and np.isfinite(times[1])


# ---- the factors of the tables ---------------------------------------------------------------

def equivalent(diagram):
    return moments.equivalent(moments.shape(np.atleast_2d(diagram)))[0]


def correction(diagram, C1=1e9):
    return moments.correction(moments.shape(np.atleast_2d(diagram)), np.array([C1]))[0]


@pytest.mark.parametrize("ratio", [1.0, 0.5, 0.0, -0.25, -0.5, -0.75, -1.0])
def test_straight_diagrams_have_the_factors_of_the_tables(ratio):
    for size in (1.0, -30.0):
        diagram = size * line(1.0, ratio)
        assert equivalent(diagram) == pytest.approx(max(0.6 + 0.4 * ratio, 0.4))
        assert correction(diagram) == pytest.approx(1 / (1.33 - 0.33 * ratio))
        assert correction(diagram[::-1]) == pytest.approx(correction(diagram))


def table_b3(alpha, ratio, uniform, span):
    """Table B.3 as it is printed, for a moment at an end or, with ``span``, between them."""
    if span:
        if alpha >= 0:
            return 0.95 + 0.05 * alpha if uniform else 0.90 + 0.10 * alpha
        if ratio >= 0:
            return 0.95 + 0.05 * alpha if uniform else 0.90 + 0.10 * alpha
        return 0.95 + 0.05 * alpha * (1 + 2 * ratio) if uniform else \
            0.90 + 0.10 * alpha * (1 + 2 * ratio)
    if alpha >= 0:
        return max(0.2 + 0.8 * alpha, 0.4)
    if ratio >= 0:
        return max(0.1 - 0.8 * alpha if uniform else -0.8 * alpha, 0.4)
    return max(0.1 * (1 - ratio) - 0.8 * alpha if uniform else -0.2 * ratio - 0.8 * alpha, 0.4)


@pytest.mark.parametrize("uniform", [True, False])
@pytest.mark.parametrize("ratio", [1.0, 0.6, 0.0, -0.4, -1.0])
@pytest.mark.parametrize("middle", [-3.0, -1.5, -0.9, -0.5, 0.0, 0.3, 0.8, 1.6, 4.0])
def test_the_equivalent_moment_factor_is_table_b3s(uniform, ratio, middle):
    """The table's own diagrams: an end moment of 1, the other ``ratio`` times it, and a load that
    brings the one at mid-span to ``middle``."""
    ends = line(1.0, ratio)
    diagram = ends + (middle - ends[24]) * (PARABOLA if uniform else TRIANGLE)
    between = np.abs(diagram).max() > 1 + 1e-9
    if between:
        most = diagram[np.abs(diagram).argmax()]
        wanted = table_b3(1.0 / most, ratio, uniform, True)
    else:
        wanted = table_b3(middle, ratio, uniform, False)
        # If it is larger that way somewhere else between the ends than half way, that counts.
        other = diagram[1:-1].min()
        if other < min(ratio, 0.0) - 1e-9:
            wanted = max(wanted, table_b3(other, ratio, uniform, False))
    # The bow of a parabola through 49 points is 0.17 % less full than the parabola itself.
    close = pytest.approx(wanted, abs=2e-4 if uniform else 1e-9)
    assert equivalent(diagram) == close and equivalent(-5 * diagram[::-1]) == close


@pytest.mark.parametrize("diagram, published", [
    (UNIFORM, 1.0), (PARABOLA, 0.94), (FIXED_PARABOLA, 0.90), (PARABOLA - ALONG, 0.91),
    (TRIANGLE, 0.86), (FIXED_TRIANGLE, 0.77), (4 / 3 * TRIANGLE - ALONG, 0.82)])
def test_the_correction_factor_is_table_6_6s(diagram, published):
    assert correction(diagram) == pytest.approx(published, abs=5e-3)
    assert correction(-diagram[::-1]) == pytest.approx(correction(diagram), rel=1e-9)
    # never less than what the critical moment says of the diagram's shape
    assert correction(diagram, 1.05) == pytest.approx(max(published, 1 / math.sqrt(1.05)), abs=5e-3)


def test_a_diagram_between_two_of_the_table_has_a_factor_between_theirs():
    hardly_loaded = line(1.0, 0.2) + 0.02 * PARABOLA
    assert correction(hardly_loaded) == pytest.approx(correction(line(1.0, 0.2)), abs=0.01)
    mixed = PARABOLA / 2 + TRIANGLE / 2
    assert correction(TRIANGLE) < correction(mixed) < correction(PARABOLA)
    assert equivalent(TRIANGLE) < equivalent(mixed) < equivalent(PARABOLA)


def test_the_bending_factor_is_that_of_table_a2():
    many = np.array([PARABOLA, TRIANGLE, UNIFORM, np.sin(math.pi * ALONG), 0 * ALONG])
    # 1 + 0.03 and 1 - 0.18 of the table are 1.028 and 0.822 rounded; a sine wave gives 1
    assert moments.bending(many) == pytest.approx([1.028, 0.8225, 1.2337, 1.0, 1.0], abs=1e-3)


def test_a_moment_at_the_held_end_of_a_cantilever_alone_turns_nothing_over():
    """As where a girder that goes on past its column carries nothing out there."""
    diagram = np.zeros_like(ALONG)
    diagram[0] = 1.0
    assert critical(diagram, free=True) == math.inf


def test_the_bending_factor_of_a_length_that_sways_is_that_of_a_cantilever():
    """π² E I δ / ((2 L)² M), with δ = M L² / 2 E I at the tip for an even moment and M L² / 3 E I
    for a load at the tip, whichever end is the held one."""
    many = np.array([UNIFORM, line(1, 0), line(0, -1), np.cos(math.pi / 2 * ALONG), 0 * ALONG])
    assert moments.swaying(many) == pytest.approx(
        [math.pi**2 / 8, math.pi**2 / 12, math.pi**2 / 12, 1.0, 1.0], abs=1e-5)


def test_a_diagram_of_nothing_has_factors_too():
    nothing = moments.shape(np.zeros((1, len(ALONG))))
    assert nothing.largest[0] == 0 and nothing.straight[0]
    assert np.isfinite(moments.equivalent(nothing)).all()
    assert np.isfinite(moments.correction(nothing, ONE)).all()


def test_a_shape_says_what_a_diagram_is_like():
    found = moments.shape(np.array([beam(8, -40, -20, load=5.0), line(3, -6)]))
    assert found.end.tolist() == [-40, -6] and found.ratio == pytest.approx([0.5, -0.5])
    assert found.largest == pytest.approx([40, 6]) and found.between.tolist() == [False, False]
    assert found.uniform[0] == pytest.approx(1.0, abs=2e-3) and found.bow[0] == pytest.approx(40)
    # both ends hog, 60 together, against twice the bow of the load, 80
    assert found.fixed[0] == pytest.approx(0.75)
    assert found.straight.tolist() == [False, True]

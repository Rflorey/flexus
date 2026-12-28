"""Section shapes and their properties (flexus.core.sections): exact integrals against closed
forms and hand calculations, outlines, principal axes, the formulas for It and Iw, and a custom
outline's numbers against the closed forms. The catalogues' sizes are held to the published
tables in tests/test_section_catalogues.py."""

import math
import time
from types import SimpleNamespace

import numpy as np
import pytest

from flexus.core.sections import (ShapeError, check_params, geometry, numerical, outline,
                                  principal_angle, properties)
from flexus.core.sections.shapes import rings_of
from flexus.fea.sections.elastic import Section

C = (10 - 3 * math.pi) / (12 - 3 * math.pi)   # a fillet piece's centroid, from its corner / r
PIECE = 1 - math.pi / 4                       # its area / r²
OWN = 1 - 5 * math.pi / 16                    # its second moment about a side / r⁴


def section(shape, **params):
    if shape not in ("rectangle", "circle", "pipe"):
        params = check_params(shape, params)
    return SimpleNamespace(shape=shape, params=params)


def as_outline(s):
    """``s`` drawn as a custom outline, its corners those outline() gives."""
    return section("outline", rings=[r.tolist() for r in outline(s)])


def polygon_area(ring):
    y, z = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(y * np.roll(z, -1) - np.roll(y, -1) * z))


# ---- the rectangle, circle and pipe keep what the solver had -----------------------------

@pytest.mark.parametrize("nu", [0.0, 0.3, 0.45])
def test_the_rectangle_circle_and_pipe_are_the_solvers_sections_exactly(nu):
    for s, built in ((section("rectangle", b=0.1, h=0.2), Section.rectangle(0.1, 0.2, nu)),
                     (section("rectangle", b=0.3, h=0.05), Section.rectangle(0.3, 0.05, nu)),
                     (section("circle", d=0.08), Section.circle(0.08, nu)),
                     (section("pipe", d=0.1683, t=0.008), Section.pipe(0.1683, 0.008, nu))):
        p = properties(s, nu)
        assert (p.A, p.Iu, p.Iv, p.It, p.cy, p.cz, p.Avu, p.Avv) == (
            built.A, built.Iy, built.Iz, built.J, built.cy, built.cz, built.Asy, built.Asz)
        assert p.alpha == 0.0 and p.Iyz == 0.0 and (p.ys, p.zs) == (0.0, 0.0)


def test_the_closed_forms_of_the_rectangle_circle_and_pipe():
    p = properties(section("rectangle", b=0.1, h=0.2))
    assert p.Wel_y == pytest.approx(0.1 * 0.2 ** 2 / 6) and p.Wpl_y == pytest.approx(0.001)
    assert p.Wel_z == pytest.approx(0.2 * 0.1 ** 2 / 6) and p.Wpl_z == pytest.approx(0.0005)
    assert (p.yc, p.zc) == (0.05, 0.1) and p.Iw is None
    d, t = 0.1683, 0.008
    p = properties(section("pipe", d=d, t=t), rho=7850)
    assert p.Wpl_y == pytest.approx((d ** 3 - (d - 2 * t) ** 3) / 6)
    assert p.Wel_y == pytest.approx(p.Iy / (d / 2)) and p.Iw == 0.0
    assert p.mass == pytest.approx(7850 * math.pi * (d - t) * t)  # CHS 168.3x8: 31.6 kg/m
    assert properties(section("circle", d=0.1)).Wpl_z == pytest.approx(0.1 ** 3 / 6)


@pytest.mark.parametrize("shape, params", [
    ("rectangle", {"b": 0.1, "h": 0.25}), ("circle", {"d": 0.1}),
    ("pipe", {"d": 0.1143, "t": 0.006}), ("box", {"h": 0.2, "b": 0.1, "t": 0.008}),
    ("box", {"h": 0.1, "b": 0.1, "t": 0.005, "ro": 0.01}),
    ("box", {"h": 0.3, "b": 0.2, "t": 0.01, "ro": 0.0, "ri": 0.0})])
def test_the_symmetric_shapes_closed_forms_are_their_outlines_integrals(shape, params):
    """The rectangle, circle, pipe and box are worked out by closed forms: they are what the
    exact integrals over their outlines give."""
    s = section(shape, **params)
    p = properties(s)
    area, sy, sz, syy, szz, syz = geometry.moments(geometry.prepare(rings_of(shape, s.params)))
    assert p.A == pytest.approx(area, rel=1e-12)
    assert (p.yc, p.zc) == pytest.approx((sy / area, sz / area), rel=1e-12)
    assert p.Iy == pytest.approx(szz - sz * sz / area, rel=1e-11)
    assert p.Iz == pytest.approx(syy - sy * sy / area, rel=1e-11)
    o = properties(as_outline(s))  # the outline's polygon: plastic moduli to its accuracy
    assert (o.Wpl_y, o.Wpl_z) == pytest.approx((p.Wpl_y, p.Wpl_z), rel=1e-4)
    assert (o.Wel_y, o.Wel_z) == pytest.approx((p.Wel_y, p.Wel_z), rel=1e-3)


# ---- I and H -------------------------------------------------------------------------------

def test_a_welded_i_against_the_hand_calculation():
    h, b, tw, tf = 0.4, 0.2, 0.008, 0.012
    p = properties(section("i", h=h, b=b, tw=tw, tf=tf))
    hw = h - 2 * tf
    assert p.A == pytest.approx(2 * b * tf + hw * tw, rel=1e-12)
    assert p.Iy == pytest.approx((b * h ** 3 - (b - tw) * hw ** 3) / 12, rel=1e-12)
    assert p.Iz == pytest.approx((2 * tf * b ** 3 + hw * tw ** 3) / 12, rel=1e-12)
    assert p.Wel_y == pytest.approx(p.Iy / (h / 2), rel=1e-12)
    assert p.Wpl_y == pytest.approx(b * tf * (h - tf) + tw * hw ** 2 / 4, rel=1e-10)
    assert p.Wpl_z == pytest.approx(tf * b * b / 2 + hw * tw * tw / 4, rel=1e-10)
    assert p.Iw == pytest.approx(tf * b ** 3 / 24 * (h - tf) ** 2, rel=1e-12)
    assert (p.alpha, p.Iyz, p.ys, p.zs) == (0.0, 0.0, pytest.approx(0, abs=1e-15),
                                            pytest.approx(0, abs=1e-15))
    assert (p.yc, p.zc) == pytest.approx((b / 2, h / 2))
    # Design Guide 9: two plates with free edges, the web, and two junctions (r = 0)
    plate = b * tf ** 3 * (1 / 3 - 0.21 * tf / b * (1 - tf ** 4 / (12 * b ** 4)))
    alpha = tw / tf * 0.15
    d = (tf ** 2 + tw * tw / 4) / tf
    assert p.It == pytest.approx(2 * plate + hw * tw ** 3 / 3 + 2 * alpha * d ** 4, rel=1e-12)
    assert p.Avz == pytest.approx(hw * tw) and p.Avy == pytest.approx(p.A - hw * tw)


def test_a_rolled_i_against_en_10365s_closed_forms_with_the_root_fillets():
    """IPE 300's sizes: the fillets as four corner pieces, (1 - π/4) r² each."""
    h, b, tw, tf, r = 0.300, 0.150, 0.0071, 0.0107, 0.015
    p = properties(section("i", h=h, b=b, tw=tw, tf=tf, r=r))
    hw = h - 2 * tf
    piece = PIECE * r * r
    own = OWN * r ** 4 - piece * (C * r) ** 2  # a piece's second moment about its centroid
    assert p.A == pytest.approx(2 * b * tf + hw * tw + 4 * piece, rel=1e-12)
    iy = (b * h ** 3 - (b - tw) * hw ** 3) / 12 + 4 * (own + piece * (hw / 2 - C * r) ** 2)
    iz = (2 * tf * b ** 3 + hw * tw ** 3) / 12 + 4 * (own + piece * (tw / 2 + C * r) ** 2)
    assert p.Iy == pytest.approx(iy, rel=1e-12) and p.Iz == pytest.approx(iz, rel=1e-12)
    # EN 10365's (ArcelorMittal's) Wpl,y = tw h² / 4 + (b - tw)(h - tf) tf + (4 - π) / 2 r²
    # (h - 2 tf) + (3π - 10) / 3 r³, and Wpl,z with its own fillet terms: exact for the
    # outline, to the polyline's accuracy
    wpl_y = (tw * h * h / 4 + (b - tw) * (h - tf) * tf + (4 - math.pi) / 2 * r * r * hw
             + (3 * math.pi - 10) / 3 * r ** 3)
    wpl_z = (b * b * tf / 2 + hw * tw * tw / 4 + r ** 3 * (10 / 3 - math.pi)
             + (2 - math.pi / 2) * tw * r * r)
    assert p.Wpl_y == pytest.approx(wpl_y, rel=2e-5)
    assert p.Wpl_z == pytest.approx(wpl_z, rel=2e-5)
    # EN 1993-1-1 6.2.6(3)(a): IPE 300's Avz is 25.68 cm² in the tables
    assert p.Avz == pytest.approx(p.A - 2 * b * tf + (tw + 2 * r) * tf, rel=1e-12)
    assert p.Avz == pytest.approx(25.68e-4, rel=1e-3)


def test_a_singly_symmetric_i():
    h, b, tf, b2, tf2, tw = 0.5, 0.15, 0.012, 0.3, 0.03, 0.01
    p = properties(section("i", h=h, b=b, tw=tw, tf=tf, b2=b2, tf2=tf2))
    hw = h - tf - tf2
    parts = ((b * tf, h - tf / 2), (b2 * tf2, tf2 / 2), (hw * tw, tf2 + hw / 2))
    area = sum(a for a, _ in parts)
    zc = sum(a * z for a, z in parts) / area
    assert p.A == pytest.approx(area) and p.zc == pytest.approx(zc)
    assert p.yc == pytest.approx(b2 / 2) and p.alpha == 0.0
    # the shear centre is nearer the bigger flange: hs I_top / (I_top + I_bottom) above the
    # bottom flange's middle
    top, bottom = tf * b ** 3 / 12, tf2 * b2 ** 3 / 12
    hs = h - tf / 2 - tf2 / 2
    assert p.zs == pytest.approx(tf2 / 2 + hs * top / (top + bottom) - zc)
    assert p.ys == pytest.approx(0, abs=1e-15)
    assert p.Iw == pytest.approx(hs * hs * top * bottom / (top + bottom))
    assert p.Wel_y == pytest.approx(p.Iy / max(zc, h - zc))
    # the equal-area axis is in the bottom flange: ∫ |z - z_p| dA by hand
    zp = area / 2 / b2
    assert zp < tf2
    wpl = (b2 * zp * zp / 2 + b2 * (tf2 - zp) ** 2 / 2
           + hw * tw * (tf2 + hw / 2 - zp) + b * tf * (h - tf / 2 - zp))
    assert p.Wpl_y == pytest.approx(wpl, rel=1e-10)


def test_a_sloped_flange_is_tf_thick_halfway_along_its_outstand():
    """An IPN-like flange, 14 % sloped: the same area as a parallel one of tf, no fillets."""
    flat = properties(section("i", h=0.3, b=0.125, tw=0.0108, tf=0.0162))
    sloped = properties(section("i", h=0.3, b=0.125, tw=0.0108, tf=0.0162, slope=14))
    assert sloped.A == pytest.approx(flat.A, rel=1e-12)
    assert sloped.Iz < flat.Iz and sloped.Iw < flat.Iw  # thinner tips
    assert sloped.alpha == 0.0


# ---- channel, tee, angle, box -----------------------------------------------------------------

def test_a_channel_against_the_hand_calculation():
    h, b, tw, tf = 0.2, 0.075, 0.0085, 0.0115
    p = properties(section("channel", h=h, b=b, tw=tw, tf=tf))
    hw = h - 2 * tf
    parts = ((2 * b * tf, b / 2), (hw * tw, tw / 2))
    area = sum(a for a, _ in parts)
    yc = sum(a * y for a, y in parts) / area
    assert p.A == pytest.approx(area) and p.yc == pytest.approx(yc)
    assert p.zc == pytest.approx(h / 2) and p.alpha == 0.0
    assert p.Iy == pytest.approx((b * h ** 3 - (b - tw) * hw ** 3) / 12)
    assert p.Wel_z == pytest.approx(p.Iz / max(yc, b - yc))
    # thin-walled theory: the shear centre behind the web, e = 3 b'² tf / (6 b' tf + h' tw)
    bb, hh = b - tw / 2, h - tf
    e = 3 * bb * bb * tf / (6 * bb * tf + hh * tw)
    assert p.ys == pytest.approx(tw / 2 - e - yc) and p.zs == pytest.approx(0, abs=1e-15)
    assert p.Iw == pytest.approx(tf * bb ** 3 * hh ** 2 / 12 * (3 * bb * tf + 2 * hh * tw)
                                 / (6 * bb * tf + hh * tw))


def test_a_tee_against_the_hand_calculation():
    h, b, tw, tf = 0.15, 0.15, 0.01, 0.015
    p = properties(section("tee", h=h, b=b, tw=tw, tf=tf))
    parts = ((b * tf, h - tf / 2), ((h - tf) * tw, (h - tf) / 2))
    area = sum(a for a, _ in parts)
    zc = sum(a * z for a, z in parts) / area
    assert p.A == pytest.approx(area) and p.zc == pytest.approx(zc)
    iy = (b * tf ** 3 / 12 + b * tf * (h - tf / 2 - zc) ** 2
          + tw * (h - tf) ** 3 / 12 + (h - tf) * tw * ((h - tf) / 2 - zc) ** 2)
    assert p.Iy == pytest.approx(iy)
    assert p.zs == pytest.approx(h - tf / 2 - zc) and p.alpha == 0.0
    assert p.cz == pytest.approx(max(zc, h - zc))


def test_an_equal_angle_sits_at_45_degrees_with_its_shear_centre_at_the_heel():
    b, t = 0.1, 0.01
    p = properties(section("angle", h=b, b=b, t=t))
    area = (2 * b - t) * t
    c = (b * t * t / 2 + (b - t) * t * (t + (b - t) / 2)) / area
    assert p.A == pytest.approx(area) and (p.yc, p.zc) == pytest.approx((c, c))
    assert p.alpha == pytest.approx(45.0, abs=1e-9)
    iy = (b * t ** 3 / 12 + b * t * (t / 2 - c) ** 2 + t * (b - t) ** 3 / 12
          + (b - t) * t * (t + (b - t) / 2 - c) ** 2)
    iyz = b * t * (b / 2 - c) * (t / 2 - c) + (b - t) * t * (t / 2 - c) * (t + (b - t) / 2 - c)
    assert p.Iy == pytest.approx(iy) and p.Iz == pytest.approx(iy)
    assert p.Iyz == pytest.approx(iyz) and iyz < 0
    assert (p.Iu, p.Iv) == pytest.approx((iy - iyz, iy + iyz))
    assert p.I1 == p.Iu and p.I2 == p.Iv
    assert (p.ys, p.zs) == pytest.approx((t / 2 - c, t / 2 - c))
    assert p.It == pytest.approx((2 * b - t) * t ** 3 / 3)
    # the solver's extreme fibres: the heel is farthest along u, a toe farthest across it
    assert p.cy == pytest.approx(math.sqrt(2) * c) and p.cz == pytest.approx(b / math.sqrt(2))
    assert p.Wel_u == pytest.approx(p.Iu / p.cz) and p.Wel_v == pytest.approx(p.Iv / p.cy)
    assert p.Wel_y == pytest.approx(iy / (b - c))
    assert principal_angle(section("angle", h=b, b=b, t=t)) == p.alpha


def test_an_unequal_angles_principal_axes():
    s = section("angle", h=0.1, b=0.05, t=0.008)
    p = properties(s)
    assert p.Iy > p.Iz and 0 < p.alpha < 45  # the long leg along z: u is near y
    tan = math.tan(math.radians(p.alpha))
    assert tan == pytest.approx(-2 * p.Iyz / (p.Iy - p.Iz) / (1 + math.sqrt(
        1 + (2 * p.Iyz / (p.Iy - p.Iz)) ** 2)), rel=1e-9)
    # Iu and Iv are the extremes of the second moment over every direction
    angles = np.radians(np.linspace(-90, 90, 7201))
    inertia = (p.Iy * np.cos(angles) ** 2 + p.Iz * np.sin(angles) ** 2
               - 2 * p.Iyz * np.sin(angles) * np.cos(angles))
    assert inertia.max() == pytest.approx(p.Iu, rel=1e-6)
    assert inertia.min() == pytest.approx(p.Iv, rel=1e-6)


def test_a_box_against_en_10210s_torsion_constant():
    """SHS 100x100x5, hot-finished: ro = 1.5 t and ri = t; EN 10210-2 lists It = 441 cm⁴."""
    p = properties(section("box", h=0.1, b=0.1, t=0.005))
    assert p.A == pytest.approx(2 * 0.005 * (0.2 - 0.01) - (4 - math.pi) * (0.0075 ** 2
                                                                            - 0.005 ** 2))
    assert p.It == pytest.approx(441e-8, rel=0.01)
    assert p.Iw == 0.0 and p.Avz == pytest.approx(p.A / 2)
    rect = properties(section("box", h=0.2, b=0.1, t=0.008))
    assert rect.Iw > 0 and rect.Avz == pytest.approx(rect.A * 2 / 3)


# ---- outlines ----------------------------------------------------------------------------------

SHAPES = [
    ("rectangle", {"b": 0.1, "h": 0.2}), ("circle", {"d": 0.05}),
    ("pipe", {"d": 0.0483, "t": 0.0032}), ("pipe", {"d": 0.508, "t": 0.0063}),
    ("i", {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015}),
    ("i", {"h": 0.3, "b": 0.125, "tw": 0.0108, "tf": 0.0162, "r": 0.0108, "r2": 0.0065,
           "slope": 14}),
    ("i", {"h": 0.5, "b": 0.15, "tw": 0.01, "tf": 0.012, "b2": 0.3, "tf2": 0.02, "r": 0.01}),
    ("channel", {"h": 0.2, "b": 0.075, "tw": 0.0085, "tf": 0.0115, "r": 0.0115, "r2": 0.006,
                 "slope": 8}),
    ("tee", {"h": 0.15, "b": 0.15, "tw": 0.01, "tf": 0.015, "r": 0.015}),
    ("angle", {"h": 0.1, "b": 0.1, "t": 0.01, "r1": 0.012, "r2": 0.006}),
    ("angle", {"h": 0.15, "b": 0.09, "t": 0.012, "r1": 0.012, "r2": 0.006}),
    ("box", {"h": 0.05, "b": 0.05, "t": 0.005}),
    ("box", {"h": 0.0508, "b": 0.0508, "t": 0.0059182, "ro": 2 * 0.0059182}),
    ("outline", {"rings": [[[0, 0], [0.2, 0], [0.2, 0.1], [0, 0.1]],
                           [[0.05, 0.03], [0.05, 0.07], [0.09, 0.07], [0.09, 0.03]]]})]


@pytest.mark.parametrize("shape, params", SHAPES, ids=lambda v: v if isinstance(v, str) else "")
def test_the_outline_has_the_sections_area_and_centroid(shape, params):
    s = section(shape, **params)
    p = properties(s)
    rings = outline(s)
    assert polygon_area(rings[0]) > 0 and all(polygon_area(r) < 0 for r in rings[1:])
    assert sum(polygon_area(r) for r in rings) == pytest.approx(p.A, rel=1e-4)  # 0.01 %
    every = np.concatenate(rings)
    size = float(np.ptp(every, axis=0).max())
    o = properties(as_outline(s))
    assert (o.yc + every[:, 0].min(), o.zc + every[:, 1].min()) == pytest.approx(
        (0.0, 0.0), abs=1e-6 * size)  # its centroid is at the origin
    assert not any(r.flags.writeable for r in rings)


def test_a_general_section_has_no_outline():
    s = SimpleNamespace(shape="general", params={"A": 1e-3, "Iy": 1e-6, "Iz": 1e-7,
                                                  "J": 1e-8})
    assert outline(s) == ()
    p = properties(s)
    assert (p.A, p.Iu, p.Iv, p.It, p.alpha) == (1e-3, 1e-6, 1e-7, 1e-8, 0.0)
    assert p.Wpl_y is None and p.cy is None


def test_a_custom_outlines_turned_through_theta_turns_its_principal_axes_through_theta():
    base = section("angle", h=0.1, b=0.065, t=0.007, r1=0.01, r2=0.005)
    rings = outline(base)
    first = properties(as_outline(base))
    for theta in (30.0, -50.0):
        c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))
        turned = [(r @ np.array([[c, s], [-s, c]])).tolist() for r in rings]
        p = properties(section("outline", rings=turned))
        assert (p.Iu, p.Iv) == pytest.approx((first.Iu, first.Iv), rel=1e-9)
        assert p.A == pytest.approx(first.A, rel=1e-12)
        assert p.It == pytest.approx(first.It, rel=0.01)
        assert (p.alpha - first.alpha - theta + 90) % 180 - 90 == pytest.approx(0, abs=1e-6)


# ---- a custom outline's numbers --------------------------------------------------------------

def test_a_custom_outlines_torsion_constant_against_the_closed_forms():
    """A rectangle, a thin plate, a pipe and a welded I drawn as custom outlines: It within
    2 % of the closed forms, and the bounds either side of it."""
    for s in (section("rectangle", b=0.1, h=0.2), section("rectangle", b=0.02, h=0.2),
              section("pipe", d=0.1683, t=0.008),
              section("i", h=0.4, b=0.2, tw=0.008, tf=0.012)):
        exact = properties(s)
        found = numerical.solve(outline(s), (exact.Iy, exact.Iz, 0.0), 0.0)
        assert found.It == pytest.approx(exact.It, rel=0.02)
        assert found.It_lower < found.It < found.It_upper


def test_a_rolled_is_fillets_make_the_formulas_torsion_constant_2_percent_high():
    """IPE 300 drawn as a custom outline: the exact value is between the bounds, and the
    El Darwish and Johnston formula of the tables is about 2 % above it (20.21 against
    19.7 cm⁴; EN 10365 lists 20.12)."""
    s = section("i", h=0.3, b=0.15, tw=0.0071, tf=0.0107, r=0.015)
    exact = properties(s)
    found = numerical.solve(outline(s), (exact.Iy, exact.Iz, 0.0), 0.0)
    assert found.It_upper < exact.It
    assert found.It == pytest.approx(exact.It, rel=0.035)
    assert found.Iw == pytest.approx(exact.Iw, rel=0.02)


def test_a_custom_outlines_shear_centre_warping_and_shear_areas():
    rect = section("rectangle", b=0.1, h=0.2)
    p = properties(as_outline(rect))
    assert (p.Avy, p.Avz) == pytest.approx((5 / 6 * p.A, 5 / 6 * p.A), rel=0.01)  # ν = 0
    assert (p.ys, p.zs) == pytest.approx((0, 0), abs=1e-6)
    circle = properties(as_outline(section("circle", d=0.1)))
    assert circle.Avy == pytest.approx(6 / 7 * circle.A, rel=0.01)  # Cowper at ν = 0
    channel = section("channel", h=0.2, b=0.075, tw=0.0085, tf=0.0115)
    exact = properties(channel)
    p = properties(as_outline(channel))
    assert p.ys == pytest.approx(exact.ys, rel=0.03) and p.zs == pytest.approx(0, abs=1e-6)
    assert p.Iw == pytest.approx(exact.Iw, rel=0.05)
    i = section("i", h=0.4, b=0.2, tw=0.008, tf=0.012)
    assert properties(as_outline(i)).Iw == pytest.approx(properties(i).Iw, rel=0.02)
    angle = properties(as_outline(section("angle", h=0.1, b=0.1, t=0.01)))
    # thin-walled theory puts it where the legs' middles meet, 0.3 mm from the exact place
    assert (angle.ys, angle.zs) == pytest.approx((0.005 - angle.yc, 0.005 - angle.zc),
                                                 abs=5e-4)


def test_a_custom_outline_with_a_hole_takes_its_torsion_by_the_hole():
    """A square tube 100 × 100 × 3 with sharp corners, drawn as a ring with a hole: Bredt's
    formula, which the box's is, within 2 %."""
    box = section("box", h=0.1, b=0.1, t=0.003, ro=0.0, ri=0.0)
    p = properties(as_outline(box))
    assert p.It == pytest.approx(properties(box).It, rel=0.02)


def test_a_custom_outlines_properties_take_under_half_a_second():
    s = as_outline(section("i", h=0.3, b=0.15, tw=0.0071, tf=0.0107, r=0.015))
    start = time.perf_counter()
    numerical.solve(outline(s), (8356e-8, 603.8e-8, 0.0), 0.0)
    assert time.perf_counter() - start < 0.5


# ---- the checks --------------------------------------------------------------------------------

@pytest.mark.parametrize("shape, params, message", [
    ("i", {"h": 0.1, "b": 0.1, "tw": 0.005, "tf": 0.05}, "tf must be less than half the depth"),
    ("i", {"h": 0.1, "b": 0.1, "tw": 0.1, "tf": 0.01}, "web thickness tw must be less"),
    ("i", {"h": 0.1, "b": 0.1, "tw": 0.005, "tf": 0.01, "tf2": 0.095}, "add up to less"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01, "tf": 0.01, "r": 0.05}, "root radius r is too big"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01, "tf": 0.01, "slope": 60}, "no thickness at its tip"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01, "tf": -0.01}, "must be greater than zero"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01, "tf": 0.01, "r": -0.01}, "can't be negative"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01}, "Flange thickness tf is required"),
    ("i", {"h": 0.3, "b": 0.1, "tw": 0.01, "tf": 0.01, "d": 0.2}, "has no value called 'd'"),
    ("channel", {"h": 0.2, "b": 0.07, "tw": 0.08, "tf": 0.01}, "less than the flange width"),
    ("tee", {"h": 0.01, "b": 0.1, "tw": 0.01, "tf": 0.02}, "less than the depth h"),
    ("angle", {"h": 0.05, "b": 0.1, "t": 0.06}, "less than each leg"),
    ("angle", {"h": 0.05, "b": 0.1, "t": 0.005, "r2": 0.01}, "toe radius r2"),
    ("box", {"h": 0.05, "b": 0.1, "t": 0.03}, "less than half the width b and the depth"),
    ("box", {"h": 0.1, "b": 0.1, "t": 0.005, "ro": 0.06}, "outer corner radius ro"),
    ("outline", {"rings": [[[0, 0], [1, 0]]]}, "at least three corners"),
    ("outline", {"rings": [[[0, 0], [2, 2], [2, 0], [0, 1]]]}, "crosses itself"),
    ("outline", {"rings": [[[0, 0], [1, 0], [1, 1], [0, 1]],
                           [[0.5, 0.5], [1.5, 0.5], [1.5, 0.7], [0.5, 0.7]]]},
     "A hole of the custom outline crosses its outer boundary."),
    ("outline", {"rings": [[[0, 0], [1, 0], [1, 1], [0, 1]],
                           [[2, 2], [3, 2], [3, 3]]]}, "outside its outer boundary"),
    ("outline", {"rings": [[[0, 0], [1, 0], [1, 1], [0, 1]],
                           [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
                           [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3]]]}, "Two holes"),
    ("outline", {"rings": [[[0, 0], [1, 0], ["x", 1]]]}, "must be a number"),
    ("outline", {"rings": []}, "needs its outer boundary"),
])
def test_sizes_a_shape_cant_have_are_refused_in_a_sentence(shape, params, message):
    with pytest.raises(ShapeError, match=message):
        check_params(shape, params)


def test_an_outline_is_kept_tidy():
    clean = check_params("outline", {"rings": [[[0, 0], [1, 0], [1, 0], [1, 1], [0, 1],
                                                [0, 0]]]})
    assert clean == {"rings": (((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),)}
    # clockwise outer rings are turned round: the same section either way
    backwards = check_params("outline", {"rings": [[[0, 1], [1, 1], [1, 0], [0, 0]]]})
    a = properties(SimpleNamespace(shape="outline", params=clean))
    b = properties(SimpleNamespace(shape="outline", params=backwards))
    assert a.A == pytest.approx(b.A) and a.A == pytest.approx(1.0)


def test_a_box_takes_en_10210s_corners_unless_told_otherwise():
    from flexus.core.sections.shapes import box_radii
    assert box_radii({"t": 0.01}) == (0.015, 0.01)
    assert box_radii({"t": 0.01, "ro": 0.02}) == (0.02, 0.01)
    assert box_radii({"t": 0.01, "ro": 0.02, "ri": 0.005}) == (0.02, 0.005)

"""What a section carries to AISC 360-22 (flexus.core.design.aisc360.section): beside the published
examples that docs/verification.md lists, and by hand where there is none."""

import math
from dataclasses import replace

import numpy as np
import pytest
from aisc_books import (
    ASD,
    FT,
    IN,
    KIP,
    KIP_FT,
    KIP_IN,
    KSI,
    LRFD,
    NU,
    E,
    at,
    box,
    plates,
    rounded,
    steel,
    tube,
    w,
)
from steel_books import one

from flexus.core.design import aisc360
from flexus.core.design.aisc360 import section as sections
from flexus.core.design.aisc360.section import COMPACT, NONCOMPACT, SLENDER
from flexus.core.design.steel import KINDS

BOTH = pytest.mark.parametrize("design", [LRFD, ASD], ids=["LRFD", "ASD"])

#: What each example finds may be used of a strength, by LRFD and by ASD: its number, the section,
#: Fy and Fu (ksi), what the strength is called here, its unit, and the two of it.
PUBLISHED = [
    ("D.1", w("W8x21"), 50, 65, "Pct", KIP, 277, 184),
    ("D.4", w("HSS6x4x3/8"), 46, 58, "Pct", KIP, 256, 170),
    ("D.5", tube(6, 0.465), 42, 58, "Pct", KIP, 306, 203),
    ("F.1-1A", w("W18x50"), 50, None, "Mcx", KIP_FT, 378.8, 252.0),
    ("F.3A, noncompact flanges", w("W21x48"), 50, None, "Mcx", KIP_FT, 397.7, 264.6),
    ("F.4", w("W24x55"), 50, None, "Mcx", KIP_FT, 502.5, 334.3),
    ("F.5, weak axis", w("W12x58"), 50, None, "Mcy", KIP_FT, 121.9, 81.2),
    ("F.6", box(3.5, 3.5, 0.116), 50, None, "Mcx", KIP_FT, 7.22, 4.80),
    ("F.7, noncompact flange", w("HSS10x6x3/16"), 50, None, "Mcx", KIP_FT, 59.8, 39.8),
    ("F.8, slender flange", w("HSS8x8x3/16"), 50, None, "Mcx", KIP_FT, 46.28, 30.79),
    ("F.9", w("Pipe 8 XS"), 35, None, "Mcx", KIP_FT, 81.38, 54.14),
    ("2022, a box of plates", box(4, 7, 0.25, made="welded"), 65, None, "Mcx", KIP_IN, 703.8,
     468.2),
    ("2022, its weak axis", box(4, 7, 0.25, made="welded"), 65, None, "Mcy", KIP_IN, 455.3, 302.9),
    ("G.1", w("W24x62"), 50, None, "Vcx", KIP, 306, 204),
    ("G.4", w("HSS6x4x3/8"), 46, None, "Vcx", KIP, 86.0, 57.2),
    ("G.5", w("HSS16.000x0.375"), 42, None, "Vcx", KIP, 195, 130),
    ("G.6, weak axis", w("W21x48"), 50, None, "Vcy", KIP, 189, 125.8),
    ("H.1B, weak axis", w("W14x99"), 50, None, "Mcy", KIP_FT, 311, 207),
]


@BOTH
@pytest.mark.parametrize("name, section, fy, fu, called, unit, lrfd, asd", PUBLISHED,
                         ids=[its[0].split(",")[0] + (" weak" if "weak" in its[0] else "")
                              for its in PUBLISHED])
def test_the_strengths_of_the_published_examples(design, name, section, fy, fu, called, unit, lrfd,
                                                 asd):
    found = one(getattr(at(section, fy, design, fu=fu), called)) / unit
    assert found == pytest.approx(lrfd if design is LRFD else asd, rel=0.007)


def test_the_numbers_of_the_guide_to_the_manual():
    """Nominal strengths of "A Beginner's Guide to the Steel Construction Manual"."""
    assert one(at(w("W10x49"), 50).Mnx) / KIP_FT == pytest.approx(251.7, rel=0.003)
    assert one(at(w("W10x49"), 50).Mny) / KIP_FT == pytest.approx(117.9, rel=0.003)
    assert one(at(w("W12x65"), 50).Vcx) / KIP == pytest.approx(142, rel=0.004)
    r = at(w("W18x35"), 50)
    assert one(r.Lp) / IN == pytest.approx(51.7, rel=0.002)
    assert one(r.Lr) / IN == pytest.approx(148.6, rel=0.002)
    assert one(r.Mr) / KIP_IN == pytest.approx(2016, rel=0.001)
    # A web that is slender in compression, at the stress at which the column buckles.
    kind = steel(w("W16x31"), 50)
    Ae, _, he = sections.effective(kind, sections.strengths(kind, LRFD), 49.62 * KSI)
    assert one(Ae) / IN**2 == pytest.approx(8.21, rel=0.002)
    assert one(he) / IN == pytest.approx(10.84, rel=0.003)


def test_how_slender_the_parts_of_an_example_are():
    """The W6x15 of 70 ksi in Bentley's example of the 2022 edition."""
    kind = steel(w("W6x15"), 70)
    r = sections.strengths(kind, LRFD)
    assert one(r.flange.slender) == pytest.approx(11.5, rel=0.002)
    assert one(r.flange.compact) == pytest.approx(7.735, rel=0.001)
    assert one(r.flange.noncompact) == pytest.approx(20.35, rel=0.001)
    assert one(r.limit_f) == pytest.approx(11.40, rel=0.001) and one(r.slim)
    assert one(r.web.slender) == pytest.approx(21.6, rel=0.003)
    assert one(r.limit_w) == pytest.approx(30.33, rel=0.001)
    assert [int(cls[0]) for cls in sections.classes(kind, r)] == [NONCOMPACT, NONCOMPACT]


# ---- plate girders, by hand (F4 and F5) ------------------------------------------------------

ROOT = math.sqrt(29000 / 50)


def girder(d, bf, tw, tf):
    """The properties of an I of plates, in inches: h, S and Z about x."""
    h = d - 2 * tf
    inertia = (bf * d**3 - (bf - tw) * h**3) / 12
    return h, inertia / (d / 2), bf * tf * (d - tf) + tw * h**2 / 4


def test_a_noncompact_web_leaves_a_part_of_the_plastic_moment():
    """F4: Rpc goes down from Mp / My to 1 as the web gets more slender."""
    h, S, Z = girder(50, 14, 0.4, 1.0)
    slender = h / 0.4
    assert 3.76 * ROOT < slender < 5.70 * ROOT
    shape = Z / S
    Rpc = shape - (shape - 1) * (slender - 3.76 * ROOT) / ((5.70 - 3.76) * ROOT)
    r = at(plates(50, 14, 0.4, 1.0), 50)
    assert 1 < Rpc < shape
    assert one(r.Mnx) / KIP_IN == pytest.approx(Rpc * 50 * S, rel=1e-4)
    # Its flanges, noncompact now: a straight line to FL Sx = 0.7 Fy Sx.
    h, S, Z = girder(50, 18, 0.4, 0.75)
    shape, slender, flange = Z / S, h / 0.4, 18 / (2 * 0.75)
    Rpc = shape - (shape - 1) * (slender - 3.76 * ROOT) / ((5.70 - 3.76) * ROOT)
    kc = 4 / math.sqrt(slender)
    least, most = 0.38 * ROOT, 0.95 * math.sqrt(kc * 29000 / 35)
    assert least < flange < most
    Mn = Rpc * 50 * S - (Rpc * 50 * S - 35 * S) * (flange - least) / (most - least)
    assert one(at(plates(50, 18, 0.4, 0.75), 50).Mnx) / KIP_IN == pytest.approx(Mn, rel=1e-4)


def test_a_slender_web_leaves_more_to_the_flange():
    """F5: Rpg, with a flange that is compact, noncompact and slender."""
    for bf, tf in ((16, 1.0), (20, 0.75), (24, 0.5)):
        h, S, _ = girder(60, bf, 0.375, tf)
        slender, aw = h / 0.375, h * 0.375 / (bf * tf)
        assert slender > 5.70 * ROOT
        Rpg = 1 - aw / (1200 + 300 * aw) * (slender - 5.70 * ROOT)
        kc = max(4 / math.sqrt(slender), 0.35)
        flange, least, most = bf / (2 * tf), 0.38 * ROOT, 0.95 * math.sqrt(kc * 29000 / 35)
        if flange <= least:
            Fcr = 50
        elif flange <= most:
            Fcr = 50 - 15 * (flange - least) / (most - least)
        else:
            Fcr = 0.9 * 29000 * kc / flange**2
        r = at(plates(60, bf, 0.375, tf), 50)
        assert one(r.Mnx) / KIP_IN == pytest.approx(Rpg * Fcr * S, rel=1e-4)
        assert one(r.cls["bending_strong"]) == SLENDER
        # and in shear, G2.1 without stiffeners
        Vn = 0.6 * 50 * 60 * 0.375 * 1.10 * math.sqrt(5.34) * ROOT / slender
        assert one(r.Vnx) / KIP == pytest.approx(Vn, rel=1e-4)
        assert one(r.Vcx) == pytest.approx(0.9 * one(r.Vnx))


def test_an_i_about_its_weak_axis():
    """F6, with flanges that are compact, noncompact and slender. F6-4 has 0.70 since the edition of
    2022: with that, what a slender flange has starts where a noncompact one's ends."""
    for tf, cls in ((1.0, COMPACT), (0.5, NONCOMPACT), (0.25, SLENDER)):
        flange = 16 / (2 * tf)
        S = (2 * tf * 16**3 + (20 - 2 * tf) * 0.5**3) / 12 / 8
        Z = (2 * tf * 16**2 + (20 - 2 * tf) * 0.5**2) / 4
        Mp = min(50 * Z, 1.6 * 50 * S)
        Mn = {COMPACT: Mp,
              NONCOMPACT: Mp - (Mp - 35 * S) * (flange / ROOT - 0.38) / (1 - 0.38),
              SLENDER: 0.70 * 29000 / flange**2 * S}[cls]
        r = at(plates(20, 16, 0.5, tf), 50)
        assert one(r.cls["bending_weak"]) == cls
        assert one(r.Mny) / KIP_IN == pytest.approx(Mn, rel=1e-4)
    before, after = (one(at(plates(20, 2 * slender * 0.25, 0.5, 0.25), 50).Mny)
                     for slender in (ROOT * (1 - 1e-6), ROOT * (1 + 1e-6)))
    assert before == pytest.approx(after, rel=1e-5)


# ---- how the numbers hang together ------------------------------------------------------------

def test_a_strength_never_jumps_up_as_a_part_gets_more_slender():
    """Each formula takes over from the one before where it says it does. AISC's own limits are
    rounded, so a small step is left at some."""
    def check(make, least, names, most):
        those = [make(t) for t in np.geomspace(1.0, least, 120)]
        kind = aisc360.Steel.of(KINDS[those[0].shape],
                                [(its, 50 * KSI, 50 * KSI, E, NU, None) for its in those])
        for design in (LRFD, ASD):
            r = sections.strengths(kind, design)
            for name in names:
                found = getattr(r, name)
                assert (np.diff(found) / found[:-1]).max() < most, (design.code, name)

    # The flanges of an I, thinner and thinner, then the web of one, without fillets, so that
    # nothing else changes, and the walls of tubes.
    check(lambda t: plates(20, 12, 0.5, t), 0.15, ("Mcx", "Mcy", "Vcy"), 0.002)
    check(lambda t: plates(50, 14, t, 1.0), 0.15, ("Mcx", "Vcx"), 0.002)
    for made in ("hot", "welded"):
        check(lambda t, made=made: box(20, 12, t, made=made), 0.15, ("Mcx", "Mcy", "Vcx"), 0.003)
    check(lambda t: tube(30, t), 0.04, ("Mcx", "Vcx"), 0.002)


@BOTH
def test_a_strength_is_what_the_code_lets_be_used_of_it(design):
    lrfd = design is LRFD
    r = at(w("W21x48"), 50, design, fu=65)
    bends, shears = (0.9, 1.0) if lrfd else (1 / 1.67, 1 / 1.5)
    assert one(r.Mcx) == pytest.approx(bends * one(r.Mnx))
    assert one(r.Vcx) == pytest.approx(shears * one(r.Vnx))  # a stocky rolled web: G2.1(a)
    assert one(r.Vcy) == pytest.approx(bends * one(r.Vny))
    yields, breaks = (0.9, 0.75) if lrfd else (1 / 1.67, 1 / 2)
    area = one(steel(w("W21x48"), 50).A)
    assert one(r.Pct) == pytest.approx(yields * 50 * KSI * area)
    # Steel that breaks before it yields all over, which a typed strength could say.
    assert one(at(w("W21x48"), 50, design, fu=55).Pct) == pytest.approx(breaks * 55 * KSI * area)
    # and one that nobody knows Fu of
    assert one(at(w("W21x48"), 50, design).Pct) == pytest.approx(yields * 50 * KSI * area)


def test_a_round_tube_takes_its_moments_and_its_shears_together():
    pipe = tube(8.625, 0.465)
    r = at(pipe, 50, Mx=30, My=40, Vx=12, Vy=5)
    same = at(pipe, 50, Mx=50, Vx=13)
    assert one(r.bending_strong) == pytest.approx(one(same.bending_strong))
    assert one(r.shear_strong) == pytest.approx(one(same.shear_strong))
    assert one(r.bending_weak) == one(r.shear_weak) == 0


def test_a_box_on_its_side_is_the_same_box():
    up, over = box(10, 6, 0.349), box(6, 10, 0.349)
    kind = steel(over, 50)
    assert bool(kind.turned[0]) and not steel(up, 50).turned[0]
    for name in ("Pct", "Mcx", "Mcy", "Vcx", "Vcy", "Lp", "Lr"):
        assert one(getattr(at(over, 50), name)) == pytest.approx(one(getattr(at(up, 50), name)))


def test_the_wall_of_a_european_tube_counts_for_less_than_its_nominal_thickness():
    """B4.2: for 0.93 of it. A size of AISC's has that taken off already, and what is typed counts
    as it is typed."""
    for name in ("RHS 200x100x8", "SHS 100x100x5", "CHS 168.3x8"):
        t = w(name).params["t"]
        for made in (None, "cold"):
            section = replace(w(name), made=made)
            assert aisc360.designed(section).params == {**section.params, "t": 0.93 * t}
            assert one(steel(section, 50).tw) == 0.93 * t
    assert one(steel(w("CHS 168.3x8"), 50).A) == pytest.approx(
        math.pi * (168.3 - 7.44) * 7.44e-6)
    for same in (w("HSS8x4x5/16"), w("Pipe 8 XS"), w("W14x90"), box(8, 4, 0.3), tube(8, 0.3),
                 replace(w("RHS 200x100x8"), made="welded")):
        assert aisc360.designed(same) is same


@pytest.mark.parametrize("section, corner", [
    (box(12, 8, 0.5), 1.5), (box(12, 8, 0.5, made="hot"), 1.5), (box(12, 8, 0.5, made="welded"), 1),
    (rounded(12, 8, 0.5, 1.0, 0.5), 1.5), (rounded(12, 8, 0.5, 0.75, 0.25), 1.5),
    (rounded(12, 8, 0.5, 0.75, 0.1), 1.2), (rounded(12, 8, 0.5, 0, 0), 1)])
def test_how_wide_the_walls_of_a_tube_count_for(section, corner):
    """B4.1b(d): what is clear between the walls across them, less the inner radius of the corner at
    each end, or all but 3 times their thickness where nobody knows that. Here it is never less
    than the second, which only makes them more slender."""
    its = steel(section, 50)
    assert one(its.h) == pytest.approx((12 - corner) * IN)
    assert one(its.b) == pytest.approx((8 - corner) * IN)


#: Rectangular tubes and boxes, and how much of their depth and of their width carries a shear (G4),
#: in inches: less the walls across it and the inner radii of the corners, or less 3 times the
#: wall's thickness where nobody knows those.
SHEARED = {
    "corners typed": (rounded(12, 8, 0.5, 1.5, 1.0), 9, 5),
    "short walls": (rounded(12, 4, 0.5, 1.5, 1.0), 9, 1),
    "square corners typed": (rounded(12, 8, 0.5, 0, 0), 11, 7),
    "corners not typed": (box(12, 8, 0.5), 10.5, 6.5),
    "hot, corners not typed": (box(12, 8, 0.5, made="hot"), 10.5, 6.5),
    "of AISC's": (w("HSS12x8x1/2"), 12 - 3 * 0.465, 8 - 3 * 0.465),
    "of plates": (box(24, 12, 0.5, made="welded"), 23, 11),
    "European": (w("RHS 200x100x8"), (200 - 2 * (7.44 + 8)) / 25.4, (100 - 2 * (7.44 + 8)) / 25.4),
    "European, cold formed": (replace(w("RHS 200x100x8"), made="cold"),
                              (200 - 3 * 7.44) / 25.4, (100 - 3 * 7.44) / 25.4),
    "all corners": (rounded(4, 4, 0.5, 2, 1.5), 0, 0),
    "thick walls": (box(6, 2.5, 1.0), 3, 0)}


@BOTH
@pytest.mark.parametrize("name", SHEARED)
def test_the_part_of_a_tubes_walls_that_carries_a_shear(design, name):
    section, deep, wide = SHEARED[name]
    r = at(section, 50, design)
    t, part = one(steel(section, 50).tw), 0.9 if design is LRFD else 1 / 1.67
    for found, width in ((r.Vcx, deep), (r.Vcy, wide)):
        assert one(found) == pytest.approx(part * 0.6 * 50 * KSI * 2 * width * IN * t)
    # Standing or lying, a tube is the same.
    over = replace(section, params={**section.params, "h": section.params["b"],
                                    "b": section.params["h"]}, size=None, made="cold")
    if section.size is None and section.made is None:
        assert one(at(over, 50, design).Vcy) == pytest.approx(one(r.Vcy))


def test_a_tubes_wall_buckles_in_shear_by_the_part_that_carries_it():
    deep = rounded(20, 6, 0.174, 0.6, 0.426)
    h = 20 - 2 * (0.174 + 0.426)
    r = at(deep, 50)
    assert h / 0.174 > 1.37 * math.sqrt(5) * ROOT  # it does while it is elastic
    assert one(r.Cvx) == pytest.approx(1.51 * 5 * 29000 / 50 / (h / 0.174)**2)
    assert one(r.Vcx) / KIP == pytest.approx(0.9 * 0.6 * 50 * 2 * h * 0.174 * one(r.Cvx))


def test_a_shear_that_nothing_carries_passes_no_check():
    """What is left of a wall between its corners may be nothing."""
    for section in (rounded(4, 4, 0.5, 2, 1.5), box(6, 2.5, 1.0)):
        assert one(at(section, 50, Vy=1).shear_weak) == math.inf
        assert one(at(section, 50).shear_weak) == 0


def test_a_tube_too_thin_for_the_code_counts_as_of_weaker_steel():
    kind = steel(tube(60, 0.2), 50)
    assert bool(kind.thin[0])
    assert one(kind.Fy) == pytest.approx(0.45 * E * 0.2 / 60)
    assert not steel(tube(40, 0.2), 50).thin[0]


def test_torsion_is_told_as_a_part_of_the_strength_in_shear():
    """H.5B of the Design Examples: a round tube carries 180 kip in by LRFD and 120 by ASD."""
    round_one = tube(5.0, 0.233)
    assert one(at(round_one, 42, T=180 / 12).torsion) == pytest.approx(1.0, rel=0.005)
    assert one(at(round_one, 42, ASD, T=120 / 12).torsion) == pytest.approx(1.0, rel=0.005)
    # and H.5A, a rectangular one
    assert one(at(w("HSS6x4x1/4"), 46, T=251 / 12).torsion) == pytest.approx(1.0, rel=0.06)


def test_the_clauses_are_those_that_a_section_goes_by():
    keys = [check.key for check in aisc360.CHECKS]

    def of(section, fy=50):
        return dict(zip(keys, aisc360.clauses(steel(section, fy), LRFD)[0], strict=True))

    stocky = of(w("W14x132"))
    assert [stocky[key] for key in ("compression_weak", "bending_strong", "lateral")] == [
        "E3", "F2", "F2"]
    assert (stocky["bending_weak"], stocky["shear_strong"], stocky["shear_weak"]) == (
        "F6", "G2", "G6")
    assert of(w("W14x90"))["bending_strong"] == "F3" and of(w("W14x90"))["lateral"] == "F2"
    assert of(w("W16x31"))["compression_strong"] == "E7"  # by its web
    assert of(plates(50, 14, 0.4, 1.0))["lateral"] == "F4"
    assert of(plates(60, 16, 0.375, 1.0))["bending_strong"] == "F5"
    hollow = of(box(8, 6, 0.349))
    assert (hollow["bending_weak"], hollow["lateral"], hollow["shear_strong"]) == ("F7", "F7", "G4")
    assert of(tube(8.625, 0.465))["shear_strong"] == "G5"
    # Each of some sections at once has its own.
    kinds = aisc360.Steel.of("i", [(section, 50 * KSI, 50 * KSI, E, 0.3, None) for section in
                                   (w("W14x90"), plates(60, 16, 0.375, 1.0))])
    assert [its[4] for its in aisc360.clauses(kinds, ASD)] == ["F3", "F5"]


def test_the_classes_have_words():
    r = at(w("W14x90"), 50, N=-1, Mx=1)
    assert aisc360.CLASSES[int(one(r.cls["bending_strong"]))] == "noncompact"
    assert aisc360.CLASSES[r.cls["tension"]] == ""
    assert aisc360.CLASSES[COMPACT] == "compact" and FT == 12 * IN

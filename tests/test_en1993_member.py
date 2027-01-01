"""Whether members buckle, to EN 1993-1-1 (flexus.core.design.en1993.member): the worked examples of
books, and what must be true of any member."""

import math
from dataclasses import replace

import numpy as np
import pytest
from steel_books import E, acting, at, beam, box, i, line, member, one, part, steel, tube

from flexus.core.design import en1993
from flexus.core.design.en1993.member import reduction
from flexus.core.design.en1993.section import effective
from flexus.core.design.runs import ALONG
from flexus.core.model.design import Design

UKB_67, UKB_82 = i(453.4, 189.9, 8.5, 12.7, 10.2), i(460.0, 191.3, 9.9, 16.0, 10.2)
UKC_46, UKC_97 = i(203.2, 203.6, 7.2, 11.0, 10.2), i(307.9, 305.3, 9.9, 15.4, 15.2)
UKC_129 = i(355.6, 368.6, 10.4, 17.5, 15.2)
IPE_360, IPE_400 = i(360, 170, 8, 12.7, 18), i(400, 180, 8.6, 13.5, 21)
IPE_450, IPE_500 = i(450, 190, 9.4, 14.6, 21), i(500, 200, 10.2, 16, 21)
HEB_320, HEB_340 = i(320, 300, 11.5, 20.5, 27), i(340, 300, 12, 21.5, 27)

#: The moments (kN m) that the examples below have along their members.
P364_3 = beam(9, -260, -223, [(140, 3), (70, 6)], 3.7)
P364_4 = beam(9, 0, 0, [(140, 3), (70, 6)], 3.7)
P364_5 = beam(9, -330, -280, [(240, 3), (120, 6)], 5.6)
P364_12 = beam(6, 0, 0, [(92, 3)], 1.8)
JRC_4 = beam(6, -93.7, -111.4, [((114.3 + (93.7 + 111.4) / 2) * 4 / 6, 3)])
JRC_5 = beam(10, -100, 0, load=12)
ECCS_5 = beam(3.75, -100, -100, load=170)

#: The books (those of test_en1993_section.py): the section, fy (MPa), what steel_books.acting()
#: takes, how the code's choices are made, and what they find. Left out is what a book has from an
#: approximation of its own.
BOOKS = {
    # kc is the UK's, 1 / √C1; with Table 6.6's, which the code recommends, M / Mb,Rd is 1.01
    "P364 example 3": (UKB_67, 275, dict(y=P364_3, Lt=9), dict(lateral_by="rolled"), dict(
        cls=1, Mcr=355.7, Mcr0=134.2, C1=2.65, slender_lt=1.07, chi_table=0.60)),
    # λLT is by way of tables of U and V, and 1 / √C1 = 0.92 from another
    "P364 example 4": (UKB_82, 275, dict(y=part(P364_4, 1 / 3, 2 / 3), Lt=3, factor=0.92**-2),
                       dict(lateral_by="rolled"), dict(
        slender_lt=0.62, chi_table=0.87, kc=0.92, f=0.96)),
    "P364 example 5": (UKC_97, 355, dict(y=P364_5, Lt=9), dict(lateral_by="rolled"), dict(
        cls=3, Mcr=607.7, Mcr0=460.5, C1=1.32, slender_lt=0.92, chi_table=0.74, lateral=0.81)),
    "P364 example 9": (UKC_129, 345, dict(N=3500, Ly=6, Lz=6, Lt=6), {}, dict(
        slender_z=0.82, chi_z=0.65, Nbz=3678, buckling_z=0.95, slender_t=0.72, chi_t=0.71,
        NbT=4017, torsional=0.87)),
    "P364 example 10": (UKC_97, 275, dict(N=2850, Ly=6, Lz=3, Lt=3), {}, dict(
        slender_z=0.45, chi_z=0.88, slender_y=0.52, chi_y=0.87, Nby=2943, buckling_y=0.97,
        slender_t=0.43, chi_t=0.88, NbT=2977, torsional=0.96)),
    # held to the book's rounded factors; SCI's Blue Book gives 0.62 and 0.97 for the last two
    "P364 example 11": (UKC_46, 275, dict(N=590, y=line(30, 0), z=line(1, 0), Ly=5, Lz=5, Lt=5),
                        dict(lateral_by="rolled"), dict(
        slender_z=1.13, chi_z=0.47, slender_y=0.66, chi_y=0.80, both_y=0.62, both_z=0.97)),
    "P364 example 12": (UKB_67, 355, dict(N=1100, y=P364_12, lateral=part(P364_12, 0, 0.5), Ly=6,
                                          Lz=3, Lt=3), dict(lateral_by="rolled"), dict(
        cls=3, slender_z=0.96, chi_z=0.62, slender_y=0.43, chi_y=0.94, chi_lt=1, both_y=0.70,
        both_z=0.88)),
    "P374 example 2": (box(200, 200, 6.3), 355, dict(N=920, Ly=6, Lz=6), {}, dict(
        slender_y=1.00, chi_y=0.67, Nby=1151, buckling_y=0.80)),
    "P374 example 5": (box(150, 150, 6.3), 355, dict(N=600, y=line(20, 0), z=line(5, 0), Ly=3.5,
                                                     Lz=3.5), {}, dict(
        chi_y=0.81, kyy=0.81, kyz=0.49, both_y=0.86, both_z=0.79)),
    "P374 example 6": (box(150, 150, 5), 355, dict(N=525, y=beam(3.6, points=[(11.2, 1.8)]), Ly=3.6,
                                                   Lz=1.8), {}, dict(
        chi_y=0.80, chi_z=0.95)),
    "JRC example 3": (HEB_340, 355, dict(N=3326, Ly=4.335, Lz=4.335, Lt=4.335), {}, dict(
        slender_y=0.39, slender_z=0.75, chi_z=0.69, Nbz=4186.2)),
    # Mcr is 1778.8 with an approximate C1
    "JRC example 4": (IPE_400, 355, dict(y=part(JRC_4, 0, 0.5), Lt=3), {}, dict(
        chi_lt=0.89, MbRd=412.9, lateral=0.28)),
    "JRC example 5": (IPE_450, 275, dict(y=JRC_5, Lt=10, top=1.0), {}, dict(
        Mcr=133.4, slender_lt=1.87, chi_lt=0.24, MbRd=112.3, lateral=0.93)),
    "JRC example 6": (IPE_360, 355, dict(N=280, y=line(0, 220), lateral=line(110, 220), Ly=6, Lz=3,
                                         Lt=3), dict(lateral_by="rolled"), dict(
        slender_y=0.53, slender_z=1.04, chi_z=0.58, Mcr=649.9, slender_lt=0.75, chi_table=0.79,
        kc=0.86, f=0.93, chi_lt=0.85, Cmy=0.60, CmLT=0.80, kyy=0.624, kzy=0.966, both_y=0.56,
        both_z=0.88)),
    "JRC example 7": (HEB_320, 355, dict(N=1704, y=line(24.8, -10.7), Ly=4.335, Lz=4.335,
                                         Lt=4.335), dict(lateral_by="rolled"), dict(
        chi_y=0.92, chi_z=0.69, slender_lt=0.39, kc=0.68, f=0.89, chi_lt=1.0, Cmy=0.43, kyy=0.46,
        kzy=0.82, both_y=0.34, both_z=0.46)),
    "JRC example 8, Annex A": (box(200, 150, 8), 355, dict(N=965, y=line(67.5, -33.8), Ly=4.2,
                                                           Lz=4.2), dict(interaction="A"), dict(
        chi_y=0.83, chi_z=0.72, Ncry=3490.8, Ncrz=2225.4, Cmy0=0.60, Cyy=1.13, Czy=1.04, kyy=0.69,
        kzy=0.40, both_y=0.99, both_z=0.93)),
    "JRC example 8, Annex B": (box(200, 150, 8), 355, dict(N=965, y=line(67.5, -33.8), Ly=4.2,
                                                           Lz=4.2), {}, dict(
        Cmy=0.40, kyy=0.53, both_y=0.90)),
    # the book divides the general case's χLT by f too, which the code has for the other alone
    "ECCS 119 example 5, method 2": (IPE_500, 235, dict(
        N=500, y=ECCS_5, z=line(25, 0), Ly=3.75, Lz=3.75, Lt=3.75), dict(lateral_by="rolled"), dict(
        cls=1, Ncry=71038, Ncrz=3157, slender_y=0.195, slender_z=0.927, chi_z=0.644, C1=1.2,
        Mcr=1079, Mcr0=899, slender_lt=0.691, kc=0.907, f=0.954, Cmy=0.925, Cmz=0.6, CmLT=0.925,
        kyy=0.924, kyz=0.489, kzy=0.961, kzz=0.815, both_y=0.752, both_z=0.974)),
    "ECCS 119 example 5, method 1": (IPE_500, 235, dict(
        N=500, y=ECCS_5, z=line(25, 0), Ly=3.75, Lz=3.75, Lt=3.75), dict(interaction="A"), dict(
        chi_lt=0.789, Cmy0=0.999, Cmz=0.771, lam0=0.757, Cyy=0.981, Cyz=0.863, Czy=0.843,
        Czz=1.014)),
}


def value(found, name):
    kilo = 1e3 if name[0] in "NM" else 1.0
    return one(getattr(found, name) if hasattr(found, name) else
               getattr(found.actions, name)) / kilo


@pytest.mark.parametrize("book", BOOKS)
def test_a_member_buckles_as_the_book_says(book):
    section, fy, acts, choices, published = BOOKS[book]
    found = member(section, fy, **choices, **acts)
    wrong = {}
    for name, wanted in published.items():
        # The books go on from factors that they have rounded to two places.
        close = dict(abs=0.0135) if wanted <= 1.05 else dict(rel=0.02)
        if value(found, name) != pytest.approx(wanted, **close):
            wrong[name] = value(found, name), wanted
    assert not wrong


# ---- buckling -------------------------------------------------------------------------------

@pytest.mark.parametrize("letter, wanted", [
    ("a0", 0.7253), ("a", 0.6656), ("b", 0.5970), ("c", 0.5399), ("d", 0.4671)])
def test_the_reduction_is_that_of_the_five_curves(letter, wanted):
    """At a slenderness of 1, as the tables of the curves of figure 6.4 have it."""
    alpha = en1993.section.ALPHA[letter]
    assert reduction(np.array([1.0]), alpha)[0] == pytest.approx(wanted, abs=5e-5)
    assert reduction(np.array([0.0, 0.2]), alpha) == pytest.approx([1.0, 1.0])
    slim = reduction(np.array([10.0]), alpha)[0]
    assert 0.8 / 100 < slim < 1 / 100  # Euler's, less what it isn't straight by


def test_the_most_that_any_strut_carries():
    """That of a hot-finished tube of S460, whose curve is the best there is: what the members that
    can't be checked are held against."""
    section, design = box(200, 200, 16, made="hot"), Design("en-1993", gamma_m1=1.1)
    for length in (0.5, 3.0, 8.0, 20.0):
        found = member(section, 460, N=1000, Ly=length, Lz=length, gammas=(1.0, 1.1))
        kind = steel(section, 460)
        most = en1993.most(length / math.sqrt(one(kind.Iy) / one(kind.A)), one(kind.A), E, 460e6,
                           design)
        assert 1000e3 / most == pytest.approx(one(found.buckling_y), rel=1e-6)
    # Of a steel whose strength nobody knows it is Euler's load that counts.
    assert en1993.most(150.0, 0.01, E, math.inf, design) == pytest.approx(
        math.pi**2 * E / 150**2 * 0.01 / 1.1)
    assert en1993.most(0.0, 0.01, E, 460e6, design) == pytest.approx(460e6 * 0.01 / 1.1)


def test_rolled_sections_have_a_longer_plateau():
    assert reduction(np.array([0.4, 0.41]), 0.49, 0.4, 0.75) == pytest.approx([1.0, 0.99], abs=0.01)
    assert reduction(np.array([0.4]), 0.49, 0.4, 0.75)[0] == 1.0


def test_a_member_that_is_held_all_along_does_not_buckle():
    found = member(IPE_360, 355, N=1000, y=line(100, 100), z=line(5, 5))
    whole = at(IPE_360, 355, N=-1000, My=100, Mz=5)
    assert one(found.chi_y) == one(found.chi_z) == one(found.chi_lt) == 1
    assert one(found.buckling_y) == pytest.approx(one(whole.compression))
    assert one(found.lateral) == 0 and one(found.torsional) == pytest.approx(
        one(whole.compression))
    # 6.61, with none of the factors above those of a stub
    assert one(found.both_y) == pytest.approx(one(found.buckling_y) + one(found.kyy) * one(
        whole.bending_y) + one(found.kyz) * one(whole.bending_z))


def test_nothing_acting_uses_nothing():
    for section in (IPE_360, box(200, 100, 8), tube(219.1, 8)):
        for interaction in "AB":
            found = member(section, 355, Ly=5, Lz=5, Lt=5, interaction=interaction)
            for key in KEYS:
                assert one(getattr(found, key)) == 0


def test_a_tube_never_turns_over():
    for section in (box(200, 200, 8), tube(219.1, 8)):
        found = member(section, 355, N=300, y=line(50, 50), Ly=8, Lz=8, Lt=8)
        assert one(found.lateral) == one(found.torsional) == 0 and one(found.chi_lt) == 1
        assert one(found.kzy) == pytest.approx(0.6 * one(found.kyy))  # Table B.1


def test_a_deep_box_hardly_turns_over():
    """P374 example 4: over 5 m, a 250 x 150 one is so stiff in torsion that it can be let be."""
    deep = member(box(250, 150, 16), 355, y=line(182, 182), Ly=5, Lz=5, Lt=5)
    assert one(deep.slender_lt) < 0.4 and one(deep.chi_lt) == 1
    assert one(deep.lateral) == pytest.approx(0.57, abs=0.005)
    slim = member(box(400, 100, 6, made="welded"), 355, y=line(100, 100), Lt=20)
    assert one(slim.slender_lt) > 0.4 and one(slim.chi_lt) < 0.95


KEYS = tuple(check.key for check in en1993.CHECKS if check.whole)
SHAPES = [IPE_360, HEB_320, i(800, 300, 8, 14, 0, made="welded"),
          i(900, 300, 6, 12, 0, made="welded"), box(200, 100, 8), box(300, 200, 5), tube(219.1, 8),
          tube(500, 6)]


def random_member(rng, section):
    """What acts along a member of some length, in all sorts of ways, up to well past what it
    carries."""
    whole = at(section, 355)
    length = rng.uniform(1, 12)
    size = [rng.choice([0, 0.1, 0.4, 0.8]) * one(most) / 1e3 for most in
            (whole.Nc, whole.Mcy, whole.Mcz)]
    y = beam(length, *rng.normal(size=2), points=[(rng.normal(), length / 2)], load=rng.normal())
    return dict(N=size[0], y=size[1] * y / np.abs(y).max(), z=size[2] * line(1, rng.uniform(-1, 1)),
                Ly=length, Lz=length * rng.choice([0.25, 0.5, 1]),
                Lt=length * rng.choice([0, 0.5, 1]), top=rng.choice([-1.0, 0.0, 1.0]))


@pytest.mark.parametrize("interaction", "AB")
@pytest.mark.parametrize("lateral_by", ["general", "rolled"])
@pytest.mark.parametrize("section", SHAPES)
def test_every_member_has_ratios_that_grow_with_the_forces(section, lateral_by, interaction):
    rng = np.random.default_rng(12)
    how = dict(lateral_by=lateral_by, interaction=interaction)
    for _ in range(25):
        acts = random_member(rng, section)
        small, large = (member(section, 355, **how, **dict(
            acts, **{name: scale * acts[name] for name in "Nyz"})) for scale in (1.0, 1.1))
        for key in KEYS:
            before, after = one(getattr(small, key)), one(getattr(large, key))
            assert math.isfinite(before) and before >= 0, key
            if key.startswith("both") and interaction == "A" and max(
                    one(large.buckling_y), one(large.buckling_z)) > 0.95:
                continue  # its factors go by 1 / (1 - N / Ncr), and end there
            assert after >= before * (1 - 1e-9), key
        # A moment only adds to what the compression asks for.
        assert one(small.both_y) >= one(small.buckling_y) * (1 - 1e-9)
        assert one(small.both_z) >= one(small.buckling_z) * (1 - 1e-9)


def test_a_box_on_its_side_is_the_same_member():
    rng = np.random.default_rng(13)
    upright, lying = steel(box(200, 100, 8), 355), steel(box(100, 200, 8), 355)
    for _ in range(20):
        acts = acting(box(200, 100, 8), **random_member(rng, box(200, 100, 8)))
        stands = en1993.members(upright, acts, Design("en-1993"))
        lies = en1993.members(lying, acts, Design("en-1993"))
        for key in KEYS:
            assert one(getattr(lies, key)) == pytest.approx(one(getattr(stands, key)))


def test_a_slender_section_buckles_with_what_still_acts_of_it():
    """All the strength of the steel, of the area that acts in compression, and of the modulus that
    acts under the moment alone."""
    section, fy = i(900, 300, 6, 12, 0, made="welded"), 355e6
    kind = steel(section, 355)
    acts = effective(kind)
    area, modulus = one(acts.A * kind.A), one(acts.Wel_y * kind.Wel_y)
    assert area < 0.8 * one(kind.A) and modulus < 0.97 * one(kind.Wel_y)
    found = member(section, 355, N=800, y=line(200, 50), z=line(10, 10), Ly=9, Lz=4.5, Lt=4.5,
                   gammas=(1.0, 1.1))
    assert one(found.cls) == 4 and one(found.fy) == fy

    def carried(size, critical, alpha):
        return one(reduction(math.sqrt(size * fy / critical), alpha)) * size * fy / 1.1

    for axis, length, alpha in (("y", 9, 0.34), ("z", 4.5, 0.49)):  # curves b and c
        euler = math.pi**2 * E * one(getattr(kind, f"I{axis}")) / length**2
        assert one(getattr(found, f"Nb{axis}")) == pytest.approx(carried(area, euler, alpha))
    assert one(found.NbT) == pytest.approx(carried(area, one(found.NcrT), 0.49))
    assert one(found.MbRd) == pytest.approx(carried(modulus, one(found.actions.Mcr), 0.76))
    assert one(found.MzRd) == pytest.approx(one(acts.Wel_z * kind.Wel_z) * fy / 1.1)
    asked = [one(getattr(found.actions, name)) for name in ("Ny", "My1", "Mz1")]
    assert one(found.both_y) == pytest.approx(
        asked[0] / one(found.Nby) + one(found.kyy) * asked[1] / one(found.MbRd)
        + one(found.kyz) * asked[2] / one(found.MzRd))


@pytest.mark.parametrize("section, fy, acts, how, part, wanted", [
    # Steps by hand, Annex A: 0.1768 + 1.0190 x 0.2728 + 1.1030 x 0.5598
    (box(400, 200, 10), 460, dict(N=735, y=beam(4.4, load=62), z=line(183, 183), Ly=4.4, Lz=4.4,
                                  Lt=4.4), dict(interaction="A"), 0.892, 1.072),
    (i(890, 300, 16, 30, 30), 355, dict(N=5700, y=line(0, 1520), Ly=2.2, Lz=2.2, Lt=2.2),
     dict(lateral_by="rolled"), 0.907, 1.037)])
def test_slender_sections_that_a_weaker_steel_was_too_good_for(section, fy, acts, how, part,
                                                               wanted):
    """Members that passed, at 0.99, with the steel lowered until the section was of class 3."""
    found = member(section, fy, nu=0.3, **how, **acts)
    assert one(found.cls) == 4
    assert one(found.A) / one(steel(section, fy).A) == pytest.approx(part, abs=6e-4)
    assert one(found.both_z) == pytest.approx(wanted, abs=6e-4)


def test_a_slender_round_tube_buckles_as_one_of_a_weaker_steel():
    """Its wall isn't flat, so it has no effective widths. It is of the steel that is just weak
    enough for class 3, with the buckling curve of that."""
    section, acts = tube(500, 4), dict(N=800, y=line(60, 20), Ly=9, Lz=9)
    found = member(section, 460, **acts)
    least = one(found.least)
    assert one(found.cls) == 4 and least == pytest.approx(90 * 235 / 460 / 125, rel=1e-6)
    weaker = member(section, 460 * least * (1 - 1e-8), **acts)
    assert one(weaker.cls) == 3 and one(found.alpha_y) == one(weaker.alpha_y) == 0.21
    assert one(member(tube(500, 12), 460, **acts).alpha_y) == 0.13
    for key in ("Nby", "MyRd", "both_y", "both_z"):
        assert one(getattr(found, key)) == pytest.approx(one(getattr(weaker, key)), rel=1e-6), key


def test_the_class_is_the_worse_of_that_of_the_largest_forces_and_of_the_most_used_place():
    """RHS 400x200x10 of S355 with moments that are the largest at different places. Under both
    of them together it is of class 2. 3 m along it is of class 3, and used more than anywhere."""
    tubes, design = box(400, 200, 10), Design("en-1993")
    acts = acting(tubes, N=300, y=beam(4, load=195), z=line(0, 120), Ly=4, Lz=4, Lt=4)
    largest, there = at(tubes, 355, N=-300, My=390, Mz=120), at(tubes, 355, N=-300, My=292, Mz=90.1)
    assert one(largest.cls) == 2 and one(there.cls) == 3
    kind = steel(tubes, 355)

    def found(about_y, about_z):
        classes = np.array([about_y, about_z]).reshape(1, 2, 1)
        return en1993.members(kind, replace(acts, cls=classes), design)

    before, after = en1993.members(kind, acts, design), found(3, 3)
    assert {one(cls) for cls in before.cls.values()} == {2}
    assert {one(cls) for cls in after.cls.values()} == {3}
    assert one(before.about_y.Wy) == one(kind.Wpl_y) and one(after.about_y.Wy) == one(kind.Wel_y)
    assert one(before.both_y) < 0.95 and one(after.both_y) == pytest.approx(1.22, abs=0.005)
    # One that is of a better class there is still of that under the largest forces.
    better = found(1, 1)
    for key in KEYS:
        assert one(getattr(better, key)) == one(getattr(before, key)), key
    # The lengths that it buckles over about y and about z can have a class each.
    for classes in ((3, 1), (1, 3)):
        mixed = found(*classes)
        for key in KEYS:
            other = after if classes[key not in ("buckling_y", "both_y")] == 3 else before
            assert one(getattr(mixed, key)) == one(getattr(other, key)), key
            assert mixed.cls[key] == other.cls[key]


def test_a_slender_section_keeps_the_curves_of_its_steel():
    assert one(member(IPE_500, 460, N=800, Ly=9, Lz=9, Lt=9).cls) == 4
    for fy, curves in ((355, (0.21, 0.34)), (460, (0.13, 0.13))):  # a and b, a0 for S460
        found = member(IPE_500, fy, N=800, Ly=9, Lz=9, Lt=9)
        assert (one(found.alpha_y), one(found.alpha_z)) == curves


# ---- compression with bending ---------------------------------------------------------------

@pytest.mark.parametrize("gamma", [1.0, 1.1])
def test_annex_a_gives_a_member_with_no_slenderness_its_plastic_limit(gamma):
    """Two flanges bent about z carry M = Mpl (1 - n²) with N = n Npl, which (6.62) has to say too.
    γM1 divides the strengths there, but not the N_Rk of Table A.1's n_pl, whose factor is γM0."""
    section, part = steel(HEB_340, 235), 0.5
    squash = one(section.A * section.fy) / 1e3
    moment = one(section.Wpl_z * section.fy) / 1e3 * (1 - part**2)
    found = member(HEB_340, 235, N=part * squash, z=line(moment, moment), interaction="A",
                   gammas=(1.0, gamma))
    assert one(found.cls) <= 2
    assert one(found.Czz) == pytest.approx(1 + (1.5 - 1) * 2 * part, rel=1e-9)
    assert one(found.both_z) == pytest.approx(gamma, rel=1e-9)


# ---- how the shape of the moments counts ----------------------------------------------------

def test_a_member_whose_ends_sway_has_larger_factors():
    acts = dict(N=500, y=line(100, -100), z=line(5, -5), Ly=6, Lz=6, Lt=6)
    braced, sways = member(IPE_500, 355, **acts), member(IPE_500, 355, **acts, sways=(True, True))
    assert one(braced.actions.Cmy) == 0.4 and one(sways.actions.Cmy) == 0.9
    assert one(braced.actions.Cmz) == 0.4 and one(sways.actions.Cmz) == 0.9
    assert one(sways.actions.CmLT) == 0.4  # that is of the moments between lateral restraints
    by_a = member(IPE_500, 355, **acts, sways=(True, True), interaction="A")
    assert one(by_a.Cmy0) >= 1 and one(by_a.Cmz) >= 1
    assert one(sways.both_y) > one(braced.both_y)


@pytest.mark.parametrize("tip, wanted", [(100, 1.1206), (70, 1.0551), (0, 1.0)])
def test_annex_a_goes_by_how_far_the_moments_move_a_free_end(tip, wanted):
    """Table A.2 is for ends that don't move. With half of the critical load on a cantilever, its Cm
    grows by half of what the moments bend it more than a quarter of a sine wave would."""
    Ncr = math.pi**2 * E * steel(IPE_500, 355).Iy[0] / 6**2 / 1e3
    found = member(IPE_500, 355, N=Ncr / 2, y=line(100, tip), Ly=6, sways=(True, True),
                   interaction="A")
    assert one(found.Cmy0) == pytest.approx(wanted, abs=1e-4)


def test_a_length_that_sways_is_never_better_off_than_one_that_is_held():
    """Two loads near the ends of a HEB 300 bend it more in its middle than they move its ends: then
    it is Table A.2's own factor that counts, with ends that sway too."""
    section = i(300, 300, 11, 19, 27)
    acts = dict(N=2900, y=beam(9, points=[(40, 1.71), (40, 7.29)]), Ly=9)
    for sways in (False, True):
        found = member(section, 355, **acts, sways=(sways, sways), interaction="A")
        assert one(found.Cmy0) == pytest.approx(1.0787, abs=1e-4)
        assert one(found.both_y) == pytest.approx(1.0013, abs=1e-4)
    rng = np.random.default_rng(14)
    for _ in range(60):
        acts = random_member(rng, section)
        # With Mz as well, a larger Cmz has Annex A take less off for turning over (dLT).
        for interaction, about_z in (("B", acts["z"]), ("A", None)):
            held, sways = (member(section, 355, **dict(acts, z=about_z), sways=(free, free),
                                  interaction=interaction) for free in (False, True))
            for key in KEYS:
                assert one(getattr(sways, key)) >= one(getattr(held, key)) * (1 - 1e-9), key


def test_a_typed_moment_factor_takes_the_place_of_the_diagrams():
    acts = dict(y=line(100, 0), Ly=6, Lz=6, Lt=6)
    plain = member(IPE_500, 355, y=line(100, 100), Ly=6, Lz=6, Lt=6)
    typed = member(IPE_500, 355, **acts, factor=1.3, lateral_by="rolled")
    assert one(typed.actions.Mcr) == pytest.approx(1.3 * one(plain.actions.Mcr))
    assert one(typed.actions.kc) == pytest.approx(1 / math.sqrt(1.3))
    # The height of the loads still counts, in the same proportion.
    loaded = dict(y=beam(6, load=20), Ly=6, Lz=6, Lt=6)
    level, high = (member(IPE_500, 355, **loaded, top=top) for top in (0.0, 1.0))
    typed = member(IPE_500, 355, **loaded, top=1.0, factor=1.3)
    assert one(typed.actions.Mcr) == pytest.approx(
        1.3 * one(plain.actions.Mcr) * one(high.actions.Mcr) / one(level.actions.Mcr))


def test_moments_that_are_not_known_along_a_length_are_taken_as_even():
    """Along a length that a person typed, the largest moment is taken to be everywhere, and the
    load on the member itself to act all along."""
    acts = dict(N=400, y=line(100, -50), z=line(5, 0), Ly=7, Lz=5, Lt=5)
    unsure = member(IPE_500, 355, **acts, known=(False,) * 3, lateral_by="rolled")
    even = member(IPE_500, 355, **dict(acts, y=line(100, 100), z=line(5, 5)), lateral_by="rolled")
    for key in KEYS:
        assert one(getattr(unsure, key)) == pytest.approx(one(getattr(even, key))), key
    assert one(unsure.actions.C1) == 1 and one(unsure.actions.kc) == 1
    # a load on the top flange: M² / E Iz + q h = stiffness, for a half wave of twist
    here = steel(IPE_500, 355)
    turn = math.pi / 5
    stiff = here.G[0] * here.It[0] * turn**2 + E * here.Iw[0] * turn**4
    loaded = member(IPE_500, 355, y=line(100, 100), Lt=5, known=(True, True, False), top=1.0,
                    load=30.0)
    times = one(loaded.actions.Mcr) / 100e3
    assert (times * 100e3)**2 / (E * here.Iz[0]) + times * 30e3 * 0.25 == pytest.approx(stiff)
    lifted = member(IPE_500, 355, y=line(100, 100), Lt=5, known=(True, True, False), top=1.0,
                    load=-30.0)
    assert one(lifted.actions.Mcr) > one(even.actions.Mcr) > one(loaded.actions.Mcr)


def test_a_cantilever_turns_over_about_its_held_end():
    """A tip load on an IPE 500 that sticks out 4 m, held against turning sideways and twisting at
    its root alone: on the axis, on the top flange and hanging from the bottom one."""
    tip = -100 * (1 - ALONG)
    held = member(IPE_500, 355, y=tip, Lt=4)
    found = [one(member(IPE_500, 355, y=tip, Lt=4, free=True, top=top).actions.Mcr) for top in
             (1.0, 0.0, -1.0)]
    assert found[0] < found[1] < found[2] and found[1] < one(held.actions.Mcr)
    assert one(member(IPE_500, 355, y=tip, Lt=4, free=True, lateral_by="rolled").actions.kc) == 1


def test_c1_of_a_cantilever_is_over_its_own_even_moment():
    """The critical one is π √(E Iz G It) / 2 L where warping counts for nothing, as in a tube."""
    tall, tip = box(300, 100, 8), -100 * (1 - ALONG)
    found, its = member(tall, 355, y=tip, Lt=4, free=True).actions, steel(tall, 355)
    even = math.pi * math.sqrt(E * its.Iz[0] * its.G[0] * its.It[0]) / (2 * 4)
    assert one(found.Mcr0) == pytest.approx(even, rel=1e-3)
    assert one(found.C1) == pytest.approx(one(found.Mcr) / even, rel=1e-3)
    typed = member(tall, 355, y=tip, Lt=4, free=True, factor=1.5).actions
    assert one(typed.Mcr) == pytest.approx(1.5 * even, rel=1e-3)


def test_a_cantilever_twists_as_half_of_a_column_twice_as_long():
    both, one_end = (member(HEB_340, 355, N=1000, Ly=2 * Lt, Lz=2 * Lt, Lt=Lt, free=free)
                     for Lt, free in ((6.0, False), (3.0, True)))
    assert one(one_end.NcrT) == pytest.approx(one(both.NcrT))
    assert one(one_end.torsional) == pytest.approx(one(both.torsional))
    assert one(one_end.torsional) > 1.05 * one(member(HEB_340, 355, N=1000, Lt=3).torsional)


@pytest.mark.parametrize("interaction, wanted", [("B", 1.176), ("A", 1.173)])
def test_the_moments_of_a_cantilever_count_as_those_of_a_length_that_sways(interaction, wanted):
    """Table B.3 goes by the moments between points that are held, and its tip isn't. HEB 300 of
    S355, 3 m, a uniform load and a push: its analysis of the second order comes to 1.04, and with
    the CmLT of the moments' shape, 0.4, (6.62) came to 0.98."""
    acts = dict(N=1924, y=-340 * (1 - ALONG)**2, Ly=6, Lz=6, Lt=3, sways=(True, True))
    section = i(300, 300, 11, 19, 27)
    held = member(section, 355, **acts, interaction=interaction)
    free = member(section, 355, **acts, free=True, interaction=interaction)
    assert one(held.actions.CmLT) == pytest.approx(0.4) and one(free.actions.CmLT) == 0.9
    assert one(free.both_z) == pytest.approx(wanted, abs=0.001)
    assert one(free.both_z) > one(held.both_z)

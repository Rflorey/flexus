"""What cross-sections carry to EN 1993-1-1 (flexus.core.design.en1993.section): the worked
examples of books, and what must be true of any section."""

import math

import numpy as np
import pytest
from steel_books import at, box, i, one, steel, tube

from flexus.core.design import en1993
from flexus.core.design.en1993 import section as checks
from flexus.core.design.runs import Forces
from flexus.core.design.steel import KINDS
from flexus.core.model.design import Design
from flexus.core.model.project import SectionDef
from flexus.core.sections import catalogues

UKB_67, UKB_82 = i(453.4, 189.9, 8.5, 12.7, 10.2), i(460.0, 191.3, 9.9, 16.0, 10.2)
UKC_46, UKC_97 = i(203.2, 203.6, 7.2, 11.0, 10.2), i(307.9, 305.3, 9.9, 15.4, 15.2)
UKC_129 = i(355.6, 368.6, 10.4, 17.5, 15.2)
IPE_300, IPE_360 = i(300, 150, 7.1, 10.7, 15), i(360, 170, 8, 12.7, 18)
IPE_400, IPE_450 = i(400, 180, 8.6, 13.5, 21), i(450, 190, 9.4, 14.6, 21)
IPE_500, HEA_900 = i(500, 200, 10.2, 16, 21), i(890, 300, 16, 30, 30)
HEB_320, HEB_340 = i(320, 300, 11.5, 20.5, 27), i(340, 300, 12, 21.5, 27)

#: The books: the section, its fy (MPa) and the forces on it (kN, kN m; tension positive), and what
#: they find: the class, the slenderness of the web and of the flange, areas (mm²), forces (kN) and
#: moments (kN m) that it carries, and how much of that is used.
#: SCI P364, "Steel Building Design: Worked Examples - Open Sections"; SCI P374, the same for
#: "Hollow Sections"; "Eurocodes: Background & Applications. Design of Steel Buildings", European
#: Commission JRC96658; and example 5 of ECCS publication 119, as SCIA's benchmark 21 has it.
BOOKS = {
    "P364 example 3": (UKB_67, 275, dict(My=260, Vz=137), dict(
        cls=1, web=47.95, flange=6.34, Avz=4093.57, Vplz=650, shear_z=0.21, Mcy=404,
        bending_y=0.64, combined=0.64)),
    "P364 example 4": (UKB_82, 275, dict(My=382, Vz=133), dict(
        cls=1, web=41.17, flange=5.03, Avz=4763.2, Vplz=756, shear_z=0.18, Mcy=503,
        bending_y=0.76)),
    "P364 example 5": (UKC_97, 355, dict(My=330, Vz=225), dict(
        cls=3, flange=8.6, shear_z=0.31, Mcy=515, bending_y=0.64)),
    "P364 example 9": (UKC_129, 345, dict(N=-3500), dict(
        cls=3, web=27.90, flange=9.37, Nc=5658, compression=0.62)),
    "P364 example 10": (UKC_97, 275, dict(N=-2850), dict(cls=2, Nc=3383, compression=0.84)),
    "P364 example 11": (UKC_46, 275, dict(N=-590, My=30, Mz=1), dict(
        cls=1, Npl=1614.3, n=0.37, a=0.24, MNy=97.9, MNz=61.6, alpha=2, beta=1.85, both=0.09)),
    "P364 example 12": (UKB_67, 355, dict(N=-1100, My=146.1, Vz=51.4), dict(
        cls=3, Vplz=839, combined=241 / 355)),
    "P374 example 2": (box(200, 200, 6.3), 355, dict(N=-920), dict(
        cls=2, web=28.75, Nc=1718, compression=0.54)),
    "P374 example 3": (box(250, 150, 16), 355, dict(My=182, Vz=83), dict(
        cls=1, web=12.63, flange=6.38, Avz=7187.5, Vplz=1473, shear_z=0.06, Mcy=322,
        bending_y=0.57)),
    "P374 example 5": (box(150, 150, 6.3), 355, dict(N=-600, My=20, Mz=5), dict(
        cls=1, web=20.81, n=0.47, MNy=47, MNz=47, alpha=2.21, both=0.16)),
    "P374 example 6": (box(150, 150, 5), 355, dict(N=-525, My=10.1, Vz=11.2), dict(
        cls=2, web=27, Avz=1435, Vplz=294, MNy=35, combined=0.29)),
    "JRC example 3": (HEB_340, 355, dict(N=-3326), dict(cls=1, web=20.25, flange=5.44, Nc=6067.0)),
    "JRC example 4": (IPE_400, 355, dict(My=114.3), dict(cls=1, Avz=4269, Vplz=875.0)),
    "JRC example 5": (IPE_450, 275, dict(My=104), dict(cls=1, Avz=5085, Vplz=807.4)),
    "JRC example 6": (IPE_360, 355, dict(N=-280, My=220), dict(cls=1, Npl=2581.9, Mcy=361.7)),
    "JRC example 7": (HEB_320, 355, dict(N=-1704, My=24.8), dict(
        cls=1, n=0.30, a=0.24, Mcy=762.9, MNy=606.9)),
    "JRC example 8": (box(200, 150, 8), 355, dict(N=-965, My=67.5, Vz=16.9), dict(
        cls=1, web=22.0, Avz=3014, Vplz=617.7, n=0.52, Mcy=127.4, MNy=81.5)),
    "ECCS 119 example 5": (IPE_500, 235, dict(N=-500, My=199, Mz=12.5), dict(
        cls=1, web=41.8, Npl=2715, Mcy=516, Mcz=78.9)),
}


def value(found, name, section, fy):
    if name in ("web", "flange"):
        return one(next(part.slenderness for part in found.parts if part.name == name))
    if name in ("Avz", "Avy"):
        return one(getattr(steel(section, fy), name)) * 1e6
    kilo = 1e3 if name[0] in "NMV" else 1.0
    return one(getattr(found, name)) / kilo


@pytest.mark.parametrize("book", BOOKS)
def test_a_section_carries_what_the_book_says(book):
    section, fy, forces, published = BOOKS[book]
    found = at(section, fy, **forces)
    for name, wanted in published.items():
        # The books give a ratio to two places, and work from areas and from an n that they have
        # rounded to three figures or two.
        close = dict(abs=0.0101) if wanted < 1 else dict(rel=0.015)
        assert value(found, name, section, fy) == pytest.approx(wanted, **close), name


# ---- the class ------------------------------------------------------------------------------

def limits(section, fy, name, **forces):
    """The slenderness limits of a part, over what the grade makes of them."""
    part = next(part for part in at(section, fy, **forces).parts if part.name == name)
    eps = math.sqrt(235 / fy)
    return [one(limit) / eps for limit in part.limits]


@pytest.mark.parametrize("section, name, forces, table", [
    (IPE_300, "web", dict(My=50), (72, 83, 124)), (IPE_300, "web", dict(N=-500), (33, 38, 42)),
    (IPE_300, "flange", dict(My=50), (9, 10, 14)), (IPE_300, "flange", dict(N=-500), (9, 10, 14)),
    (box(300, 200, 6), "web", dict(My=50), (72, 83, 124)),
    (box(300, 200, 6), "flange", dict(My=50), (33, 38, 42)),
    (box(300, 200, 6), "web", dict(Mz=50), (33, 38, 42)),
    (box(300, 200, 6), "flange", dict(Mz=50), (72, 83, 124))])
def test_the_limits_are_those_of_table_5_2(section, name, forces, table):
    for fy in (235, 355, 460):
        assert limits(section, fy, name, **forces) == pytest.approx(table, rel=1e-6)


def plates(h, b, t):
    """Small cells of a box made of plates, in mm: how far each is across and up from the centre,
    and its area."""
    walls = []
    for y, z, wide, deep in ((-(b - t) / 2, 0, t, h - 2 * t), ((b - t) / 2, 0, t, h - 2 * t),
                             (0, (h - t) / 2, b, t), (0, -(h - t) / 2, b, t)):
        across, up = np.meshgrid(*(at + size * ((np.arange(n) + 0.5) / n - 0.5) for at, size, n in
                                   ((y, wide, 6 if wide == t else 2000),
                                    (z, deep, 6 if deep == t else 2000))))
        walls.append((across.ravel(), up.ravel(), np.full(across.size, wide * deep / across.size)))
    return tuple(np.concatenate(parts) for parts in zip(*walls, strict=True))


def rolled(h, b, t, corner):
    """The same of a tube whose corners are round, of the radius ``corner`` outside."""
    size = t / 10
    across, up = (part.ravel() for part in np.meshgrid(*(
        size * (np.arange(round(wide / size)) + 0.5) - wide / 2 for wide in (b, h))))

    def inside(less, radius):
        y, z = (np.abs(at) - (wide / 2 - less - radius) for at, wide in ((across, b), (up, h)))
        return (y < radius) & (z < radius) & ((y < 0) | (z < 0) | (np.hypot(y, z) < radius))

    wall = inside(0, corner) & ~inside(t, corner - t)
    return across[wall], up[wall], np.full(wall.sum(), size**2)


def yielded(cells, slope, middle, fy=355):
    """The forces N (kN), My and Mz (kN m) that yield all of a section of ``cells``: pressed above
    a line that is ``middle`` over the centre and rises by ``slope``, and pulled below it. What
    adding them up leaves of a moment that isn't there is made 0, as Forces does."""
    across, up, area = cells
    force = np.where(up > middle + slope * across, -fy, fy) * area
    return np.round(np.array([force.sum(), -(force * up).sum(), (force * across).sum()])
                    / (1e3, 1e6, 1e6), 9)


@pytest.mark.parametrize("h, b, t, rise, middle", [
    (400, 200, 8, 0, 0), (400, 200, 8, 60, 0), (400, 200, 8, 130, 0), (400, 200, 8, 50, -60),
    (250, 150, 5, 30, -70), (250, 150, 5, 0, -50), (250, 150, 5, 0, 40), (200, 200, 6, 40, -20)])
def test_a_tubes_web_is_classed_by_the_stresses_of_the_yielded_section(h, b, t, rise, middle):
    """How much of the web is pressed, α, is what the line leaves of its outer face, whatever part
    of the moments that yield the section act on it: they are taken to grow in proportion."""
    slope = rise / ((b - t) / 2)
    N, My, Mz = yielded(plates(h, b, t), slope, middle)
    pressed = 0.5 + (slope * b / 2 - middle) / (h - 2 * t)
    for part in (1.0, 0.6):
        one, two, three = limits(box(h, b, t, made="welded"), 355, "web", N=N, My=part * My,
                                 Mz=part * Mz)
        over = 13 * pressed - 1 if pressed > 0.5 else None
        wanted = (396 / over, 456 / over) if over else (36 / pressed, 41.5 / pressed)
        assert (one, two) == pytest.approx([min(limit, three) for limit in wanted], rel=0.02)


def class_2(pressed):
    """How slender class 2 lets a wall be of which so much is pressed, over ε (Table 5.2)."""
    pressed = min(pressed, 1.0)
    return 456 / (13 * pressed - 1) if pressed > 0.5 else 41.5 / pressed


def pulled(h, b, t, cells, many, seed=12):
    """Forces that yield all of a tube, a tension among them that leaves some of both webs pressed,
    some of one or only a corner of the tube: with each, where the line is, by its slope and its
    height over the centre."""
    rng = np.random.default_rng(seed)
    for tilt, y, z in rng.uniform((0.05, -b / 2, -0.1 * h), (1.45, b / 2, 0.5 * h), (many, 3)):
        slope = math.tan(tilt)
        middle = z - slope * y  # it goes through (y, z)
        forces = yielded(cells, slope, middle)
        if min(forces) > 0:
            yield dict(zip(("N", "My", "Mz"), forces, strict=True)), slope, middle


@pytest.mark.parametrize("h, b, t", [(400, 200, 8), (400, 100, 5), (200, 200, 6), (300, 150, 8)])
def test_a_tension_never_puts_a_tube_in_too_low_a_class(h, b, t):
    """Each wall is taken as pressed at least as much as it is along its middle, and no more than
    its outer face is, which the line crosses a little further on."""
    corners = 0
    for forces, slope, middle in pulled(h, b, t, plates(h, b, t), 120):
        rise = slope * (b - t) / 2
        corners += middle + rise > h / 2 > middle - rise > -h / 2
        for name, inside, outside in (
                ("web", 0.5 + (rise - middle) / (h - 2 * t),
                 0.5 + (slope * b / 2 - middle) / (h - 2 * t)),
                ("flange", 0.5 + ((h - t) / 2 - middle) / slope / (b - 2 * t),
                 0.5 + (h / 2 - middle) / slope / (b - 2 * t))):
            _, two, three = limits(box(h, b, t, made="welded"), 355, name, **forces)
            if two == math.inf or inside <= 0:
                continue  # none of it is pressed, by the forces as they are or in the end
            assert two <= 1.001 * min(class_2(inside), three), (name, inside)
            assert two >= 0.99 * min(class_2(outside), three, 200), (name, outside)
    assert corners > 10


@pytest.mark.parametrize("h, b, t, made, corner", [
    (400, 200, 10, "hot", 1.5), (300, 100, 8, "hot", 1.5), (250, 150, 5, "cold", 2),
    (200, 200, 10, "cold", 2.5), (300, 200, 12.5, "cold", 3)])
def test_round_corners_never_put_a_tube_in_too_low_a_class_either(h, b, t, made, corner):
    """The rule is for thin walls that meet at a point. In a real tube, the flat parts between the
    corners, which Table 5.2 goes by, are never pressed further than it says."""
    flat, seen = 2 * min(corner, 1.5) * t, 0
    for forces, slope, middle in pulled(h, b, t, rolled(h, b, t, corner * t), 40):
        for name, pressed in (("web", 0.5 + (slope * (b - t) / 2 - middle) / (h - flat)),
                              ("flange", 0.5 + ((h - t) / 2 - middle) / slope / (b - flat))):
            _, two, three = limits(box(h, b, t, made), 355, name, **forces)
            if two < math.inf and pressed > 0.1:
                seen += 1
                assert two <= 1.005 * min(class_2(pressed), three), (name, pressed)
    assert seen > 25


@pytest.mark.parametrize("sizes, fy, N, My, Mz, cls, ratio", [
    # In class 1 only for the tension of 0.3 Npl: that counts with next to no Mz too.
    ((400, 100, 5), 355, 519, 101.8, 0, 1, 0.536), ((400, 100, 5), 355, 0, 101.8, 0, 3, 0.657),
    # Nearly along the webs, the line goes down inside the thickness of one: all of it is pressed.
    ((400, 200, 10), 275, 1390, 0, 163, 3, 1.173), ((200, 400, 10), 275, 1390, 163, 0, 3, 1.173)])
def test_a_little_moment_the_other_way_leaves_a_pulled_tube_in_its_class(sizes, fy, N, My, Mz, cls,
                                                                         ratio):
    for little in (0.0, 1e-6, 1e-3, 0.1):
        found = at(box(*sizes), fy, N=N, My=My or little, Mz=Mz or little,
                   strong=int(sizes[1] > sizes[0]))  # one on its side is stronger about its z
        assert one(found.cls) == cls
        assert one(found.combined) == pytest.approx(ratio, abs=0.0015)


def test_a_tube_bent_about_both_axes_can_be_of_class_3():
    """RHS 400x200x8 of S355, with c / t = 47: under My alone half of the web is pressed, and it
    is of class 1. Mz as well has 0.716 of it pressed, and 0.725 of its outer face, so class 2
    goes up to 44.0 only."""
    section, forces = box(400, 200, 8), dict(My=385.2, Mz=86.6)
    assert one(at(section, 355, My=385.2).cls) == 1
    found = at(section, 355, **forces)
    assert one(found.cls) == 3 and one(found.combined) == pytest.approx(1.48, abs=0.005)
    assert limits(section, 355, "web", **forces)[1] * math.sqrt(235 / 355) == pytest.approx(
        44.0, abs=0.2)


def test_a_round_tubes_limits_go_by_epsilon_squared():
    part, = at(tube(500, 8), 355, N=-100).parts
    assert [one(limit) for limit in part.limits] == pytest.approx(
        [limit * 235 / 355 for limit in (50, 70, 90)])
    assert one(part.slenderness) == pytest.approx(62.5)
    for t, cls in ((20, 1), (12, 2), (9, 3), (8, 4)):
        assert one(at(tube(500, t), 355, N=-100).cls) == cls


def test_a_part_in_tension_is_never_slender():
    slender = i(800, 300, 5, 6, 0, made="welded")
    found = at(slender, 460, N=500)
    assert one(found.cls) == 1 and one(found.least) == 1
    assert one(at(slender, 460, N=-500).cls) == 4
    # A tension that is larger than what the moment compresses leaves the whole web in tension.
    assert one(at(slender, 460, N=2000, My=50).cls) == 1


def test_a_little_moment_does_not_make_a_columns_web_stocky():
    """An axial force that is small leaves the web nearly balanced once the section is plastic, but
    if there is next to no moment, all of the web is evenly compressed."""
    alone = at(IPE_300, 355, N=-100)
    nearly = at(IPE_300, 355, N=-100, My=1e-3)
    assert one(alone.cls) == 4 and one(nearly.cls) == 4
    assert one(nearly.least) == pytest.approx(one(alone.least), rel=1e-3)
    assert one(at(IPE_300, 355, N=-100, My=100).cls) == 1


# ---- a slender section: a weaker steel --------------------------------------------------------

@pytest.mark.parametrize("section, forces", [
    (IPE_300, dict(N=-800)), (i(500, 200, 6, 16, 0, made="welded"), dict(N=-900, My=40, Mz=5)),
    (i(400, 400, 10, 11, 12), dict(My=100)), (box(300, 200, 5), dict(N=-500, My=20)),
    (box(300, 100, 4), dict(Mz=10)), (tube(500, 6), dict(N=-1000, My=50, Mz=30))])
def test_a_slender_section_is_checked_as_of_the_steel_that_makes_it_class_3(section, forces):
    found = at(section, 355, **forces)
    least = one(found.least)
    assert one(found.cls) == 4 and 0.2 < least < 1
    weaker = at(section, 355 * least * (1 - 1e-8), **forces)
    assert one(weaker.cls) == 3
    slack = min(one(part.limits[2]) / one(part.slenderness) for part in weaker.parts)
    assert slack == pytest.approx(1.0, rel=1e-6)  # only just
    assert one(found.Nc) == pytest.approx(one(weaker.Nc), rel=1e-6)
    # The stresses are compared part by part, and only the slender ones are of the weaker steel.
    assert one(found.combined) <= one(weaker.combined) * (1 + 1e-6)
    assert one(found.combined) >= one(weaker.combined) * least
    # What it carries of one moment goes by that alone.
    for axis in "y" if section.shape == "pipe" else "yz":
        part, carried = one(getattr(found, f"least_{axis}")), one(getattr(found, f"Mc{axis}"))
        assert least * (1 - 1e-9) <= part <= 1
        assert carried == pytest.approx(
            one(getattr(steel(section, 355), f"Wel_{axis}")) * 355e6 * part)
        if part > least * (1 + 1e-9):  # or all the forces together leave it more
            alone = {f"M{axis}": carried / 1e3}
            assert one(at(section, 355 * part * (1 - 1e-8), **alone).cls) <= 3
            assert part == 1 or one(at(section, 355 * part * (1 + 1e-6), **alone).cls) == 4


#: How much of the area of rolled sections acts in compression, of S355 and of S460, as
#: ArcelorMittal's "Orange Book" has it (orangebook.arcelormittal.com, nodes 7, 17 and 163), and
#: None for one that isn't of class 4. The last are typed: (h, b, tw, tf, r).
ORANGE_BOOK = {
    "IPE 600": (0.933, 0.906), "IPE 550": (0.938, 0.912), "IPE 500": (0.939, 0.911),
    "IPE 450": (0.949, 0.922), "IPE 400": (0.961, 0.936), "IPE 360": (0.967, 0.943),
    "IPE 330": (0.974, 0.950), "IPE 300": (0.979, 0.955), "IPE 270": (None, 0.966),
    "IPE 220": (None, 0.984), "HEA 1000": (0.883, 0.856), "HEB 1000": (0.915, 0.887),
    "HEM 1000": (0.939, 0.911), "HEA 900": (0.910, 0.884), "HEB 900": (0.941, 0.915),
    "HEA 800": (0.931, 0.907), "HEA 700": (0.957, 0.935), "HEB 700": (None, 0.964),
    "HEA 600": (0.974, 0.955), "HEB 600": (None, 0.983), "HEA 500": (None, 0.981),
    (970, 300, 16, 21, 30): (0.852, 0.821),  # HE 1000 AA
    # These have slender flanges. The book leaves a web of class 3 whole then, which Flexus doesn't.
    (283, 300, 7.5, 10.5, 27): (None, 0.951),  # HE 300 AA
    (244, 260, 6.5, 9.5, 24): (None, 0.969), (224, 240, 6.5, 9, 21): (None, 0.975),
    (205, 220, 6, 8.5, 18): (None, 0.981)}


@pytest.mark.parametrize("size", ORANGE_BOOK, ids=str)
def test_the_area_that_acts_in_compression_is_that_of_the_tables(size):
    section = i(*size) if isinstance(size, tuple) else catalogues.lookup(size)
    thick = section.params["tf"] > 0.016 * (1 + 1e-9)  # and S355 has 345 MPa, S460 440
    for fy, wanted in zip((345, 440) if thick else (355, 460), ORANGE_BOOK[size], strict=True):
        squeezed = at(section, fy, N=-1)
        assert (one(squeezed.cls) == 4) == (wanted is not None)
        if wanted:
            acts = checks.effective(steel(section, fy))
            assert one(acts.A) == pytest.approx(wanted, abs=1e-3) and one(acts.strength) == 1


def acts_of_width(slender, fy, k, less, whole):
    """ρ of EN 1993-1-5, 4.4, of a part as ``slender`` as its width over its thickness."""
    slim = slender / (28.4 * math.sqrt(235 / fy) * math.sqrt(k))
    return 1.0 if slim <= whole else (slim - less) / slim**2


def between(slender, fy, ratio):
    k = 7.81 - 6.29 * ratio + 9.78 * ratio**2 if ratio < 0 else 8.2 / (1.05 + ratio)
    return acts_of_width(slender, fy, k, 0.055 * (3 + ratio),
                         0.5 + math.sqrt(0.085 - 0.055 * ratio))


def least_modulus(strips, deep):
    """The elastic modulus of ``strips`` (width, from, to), at the farther edge of all the
    ``deep`` section that they are left of."""
    area = sum(wide * (to - start) for wide, start, to in strips)
    middle = sum(wide * (to**2 - start**2) / 2 for wide, start, to in strips) / area
    stiff = sum(wide * ((to - middle)**3 - (start - middle)**3) / 3 for wide, start, to in strips)
    return stiff / max(deep - middle, middle)


@pytest.mark.parametrize("h, b, tw, tf, fy", [
    (900, 300, 6, 12, 355), (600, 400, 5, 10, 460), (1500, 500, 9, 25, 355),
    (300, 600, 8, 12, 420)])
def test_what_acts_of_a_plate_girder_under_each_moment(h, b, tw, tf, fy):
    """Put together again from the strips of it that are left, in mm from its lower edge."""
    acts, whole = (its(section) for section in [i(h, b, tw, tf, 0, made="welded")]
                   for its in (lambda s: checks.effective(steel(s, fy)), lambda s: steel(s, fy)))
    c, deep = (b - tw) / 2, h - 2 * tf
    flange = acts_of_width(c / tf, fy, 0.43, 0.188, 0.748)
    # The upper flange is the compressed one. The web's stresses go by it, and all of the web.
    left = [(b, 0, tf), (tw, tf, h - tf), (tw + 2 * flange * c, h - tf, h)]
    axis = (sum(wide * (to**2 - start**2) / 2 for wide, start, to in left)
            / sum(wide * (to - start) for wide, start, to in left))
    pressed = h - tf - axis
    web = between(deep / tw, fy, -(axis - tf) / pressed)
    left[1:2] = [(tw, tf, axis + 0.6 * web * pressed),
                 (tw, h - tf - 0.4 * web * pressed, h - tf)]
    assert one(acts.Wel_y) * one(whole.Wel_y) * 1e9 == pytest.approx(least_modulus(left, h))
    # About z, two of the four outstands are pressed, the most at their tips.
    ratio = tw / b
    tip = acts_of_width(c / tf, fy, 0.57 - 0.21 * ratio + 0.07 * ratio**2, 0.188, 0.748)
    left = [(2 * tf, 0, c), (h, c, c + tw), (2 * tf, c + tw, c + tw + tip * c)]
    assert one(acts.Wel_z) * one(whole.Wel_z) * 1e9 == pytest.approx(least_modulus(left, b))
    assert one(acts.Wel_y) < 1 or one(acts.Wel_z) < 1
    # And under a compression.
    lost = 4 * (1 - flange) * c * tf + (1 - between(deep / tw, fy, 1)) * deep * tw
    assert one(acts.A) * one(whole.A) * 1e6 == pytest.approx(one(whole.A) * 1e6 - lost)


@pytest.mark.parametrize("h, b, t, fy", [(600, 300, 6, 355), (500, 500, 5, 460), (400, 80, 4, 275)])
def test_what_acts_of_a_box_of_plates_under_each_moment(h, b, t, fy):
    section = box(h, b, t, made="welded")
    acts, whole = checks.effective(steel(section, fy)), steel(section, fy)
    areas = 0
    for deep, wide, name in ((h, b, "y"), (b, h, "z")):
        web, flat = deep - 2 * t, wide - 2 * t
        lost = (1 - between(flat / t, fy, 1)) * flat  # out of the middle of the pressed side
        areas += 2 * lost * t
        left = [(wide, 0, t), (2 * t, t, deep - t), (wide - lost, deep - t, deep)]
        axis = (sum(across * (to**2 - start**2) / 2 for across, start, to in left)
                / sum(across * (to - start) for across, start, to in left))
        pressed = deep - t - axis
        part = between(web / t, fy, -(axis - t) / pressed)
        left[1:2] = [(2 * t, t, axis + 0.6 * part * pressed),
                     (2 * t, deep - t - 0.4 * part * pressed, deep - t)]
        modulus = one(getattr(acts, f"Wel_{name}")) * one(getattr(whole, f"Wel_{name}"))
        assert modulus * 1e9 == pytest.approx(least_modulus(left, deep)), name
    assert one(acts.A) * one(whole.A) * 1e6 == pytest.approx(one(whole.A) * 1e6 - areas)


def test_what_acts_of_sections_of_any_shape_is_a_part_of_them():
    """With flat widths of any size, none among them, and an axis that leaves the web."""
    rng = np.random.default_rng(31)
    for _ in range(300):
        h, b = rng.uniform(40, 1500, 2)
        tw, tf = rng.uniform(2, min(h, b) / 8), rng.uniform(2, h / 5)
        for section in (i(h, b, tw, tf, 0, made="welded"),
                        box(max(h, b), min(h, b), min(h, b) * rng.uniform(0.005, 0.3))):
            acts = checks.effective(steel(section, rng.choice([235, 355, 460])))
            assert all(0 < one(part) <= 1 for part in acts), section
    # Only a tube's wall that is slender is of a weaker steel, and then all of it acts.
    for t, wanted in ((10, 1.0), (4, 90 * 235 / 355 / 125)):
        acts = checks.effective(steel(tube(500, t), 355))
        assert one(acts.strength) == pytest.approx(wanted, rel=1e-6)
        assert [one(part) for part in acts[1:]] == [1] * 5


def test_a_next_to_nothing_axial_force_takes_next_to_nothing_off_a_moment():
    """It puts the web of this section in class 4, which a moment about z doesn't press at all."""
    slim = i(1000, 300, 6, 14, 0, made="welded")
    alone, both = at(slim, 355, Mz=100), at(slim, 355, Mz=100, N=-1)
    assert one(alone.cls) == 3 and one(both.cls) == 4 and one(both.least) < 0.1
    assert one(both.bending_z) == one(alone.bending_z)
    assert one(both.combined) == pytest.approx(one(alone.combined), rel=1e-3)


def test_no_ratio_jumps_where_a_large_shear_meets_class_4():
    """HEA 1000 under a compression and a shear that its web can only just carry. As the moment
    grows its web goes from class 4 to class 3, and what the shear leaves of it is the same."""
    found = [at(i(990, 300, 16.5, 31, 30), 460, N=-1270, Vz=3595, My=My) for My in (860, 880)]
    assert [one(result.cls) for result in found] == [4, 3]
    assert one(found[0].combined) == pytest.approx(one(found[1].combined), rel=0.02)


def test_how_much_a_section_is_used_is_that_of_the_books_column():
    """Figure 1.37 of the JRC's "Design of Steel Buildings with Worked Examples", example 6: IPE 360
    of S355 with 280 kN in it. It is used to 0.61 where the moment is 220 kN m. At the end without
    one that is 0.11, though the section is of class 4 there: with all its strength."""
    bent, end = at(IPE_360, 355, N=-280, My=220), at(IPE_360, 355, N=-280)
    assert one(bent.used) == pytest.approx(0.61, abs=0.005)
    assert one(end.used) == pytest.approx(0.11, abs=0.005)
    assert one(end.cls) == 4 and one(end.compression) > one(end.used)
    # A shear alone doesn't count, and one that is with a moment does.
    assert one(at(IPE_360, 355, Vz=300).used) == 0
    assert one(at(IPE_360, 355, Vz=600, My=100).used) > one(at(IPE_360, 355, My=100).used)


@pytest.mark.parametrize("section, fy", [
    (IPE_300, 355), (HEA_900, 460), (box(400, 200, 10), 355), (box(300, 100, 6), 355),
    (box(200, 400, 9), 420), (i(700, 250, 9, 14, 0, made="welded"), 355)])
def test_the_places_find_where_a_section_loses_its_plastic_strength(section, fy):
    """Members with random forces, against every 2,000th of their lengths. At places that are only
    evenly spaced, or where a moment is the largest, some would have too low a ratio."""
    rng, many = np.random.default_rng(31), 300
    kind = en1993.Steel.of(KINDS[section.shape],
                           [(section, fy * 1e6, fy * 1e6, 210e9, 0.3)] * many)
    whole, design = at(section, fy), Design("en-1993")
    N, My, Mz = (one(getattr(whole, name)) for name in ("Npl", "Mcy", "Mcz"))
    strong, lengths, rows = kind.turned.astype(int), np.full(many, 5.0), np.arange(many)
    y, z = (4, 5) if not strong[0] else (5, 4)
    starts, loads = np.zeros((many, 6, 1)), np.zeros((many, 3, 1))
    starts[:, 0, 0] = rng.uniform(-0.3, 0.6, many) * N
    for column, most in ((y, My), (z, Mz)):
        start, end, load = rng.uniform(-0.6, 0.6, (3, many)) * most * rng.choice([0, 1], (3, many))
        slope, way = (end - start) / 5 + 4 * load / 5, 1 if column == 4 else -1
        starts[:, column, 0] = -start
        starts[:, 6 - column, 0] = -way * slope
        loads[:, 6 - column, 0] = way * 8 * load / 25
    forces = Forces(starts, loads, lengths)

    def largest(x):
        found = en1993.sections(kind, forces.at(rows, x), strong, design)
        ratios = np.max([np.broadcast_to(getattr(found, key), x.shape) for key in CHECKS], axis=0)
        return ratios.max(axis=1)[:, 0], np.broadcast_to(found.cls, x.shape)[:, :, 0]

    dense = np.linspace(0, 5, 2001)[None, :, None]
    scan, classes = largest(np.broadcast_to(dense, (many, 2001, 1)))
    found, _ = largest(en1993.places(kind, forces, rows, strong, design))
    plain, _ = largest(forces.places(rows))
    changes = (classes.min(axis=1) <= 2) & (classes.max(axis=1) > 2)
    assert changes.sum() > 15
    near = (scan > 0.3) & (scan < 1.2)
    assert (found[near] > scan[near] * 0.995).all()
    assert (plain[near] < scan[near] * 0.99).any()


def test_a_section_that_is_never_slender_is_only_looked_at_where_it_was():
    solid = steel(box(200, 100, 8), 355)
    forces = Forces(np.ones((1, 6, 2)) * 1e4, np.zeros((1, 3, 2)), np.array([4.0]))
    row = np.array([0])
    x = en1993.places(solid, forces, row, row, Design("en-1993"))
    assert (x == forces.places(row)).all()


def test_tension_uses_all_of_a_slender_sections_strength():
    found = at(IPE_300, 355, N=900)
    assert one(found.tension) == pytest.approx(900e3 / (steel(IPE_300, 355).A[0] * 355e6))
    assert one(found.compression) == 0


@pytest.mark.parametrize("section, fy, webs, deep, thick", [
    (HEA_900, 460, 1, 830, 16), (i(1000, 300, 8, 20, 0, made="welded"), 355, 1, 960, 8),
    (box(600, 300, 8, made="welded"), 355, 2, 584, 8), (box(500, 300, 6), 460, 2, 488, 6)])
def test_a_slender_web_buckles_in_shear(section, fy, webs, deep, thick):
    """EN 1993-1-5, 5.2 and 5.3, for stiffeners at the supports alone, whose ends aren't rigid:
    χw hw tw fy / (√3 γM1), χw = 0.83 / λ̄w and λ̄w = hw / (86.4 tw ε)."""
    slender = deep / (86.4 * thick * math.sqrt(235 / fy))
    assert 0.83 < slender < 2.5 and one(en1993.slender_webs(steel(section, fy))) == 1
    carried = 0.83 / slender * webs * deep * thick * fy / math.sqrt(3)
    found = at(section, fy, Vz=1000, gamma_m0=1.0, gamma_m1=1.1)
    assert one(found.slender_wz) == pytest.approx(slender)
    assert one(found.chi_wz) == pytest.approx(0.83 / slender)
    assert one(found.Vplz) == pytest.approx(carried / 1.1)
    assert one(found.shear_z) == pytest.approx(1.1e6 / carried)


def test_a_web_that_is_not_so_slender_yields_in_shear():
    stocky = i(560, 300, 8, 20, 0, made="welded")  # hw / tw = 65
    found = at(stocky, 235, Vz=1, gamma_m1=1.1)
    assert one(found.Vplz) == pytest.approx(0.52 * 0.008 * 235e6 / math.sqrt(3))
    assert one(found.chi_wz) == 1 and not en1993.slender_webs(steel(stocky, 235))[0]
    # HEA 900 of S460 is past 72 ε, 51.5, by next to nothing: with a γM0 that takes off more than
    # its χw of 0.988, yielding comes first.
    first = at(HEA_900, 460, Vz=1, gamma_m0=1.25, gamma_m1=1.0)
    assert one(first.chi_wz) == 1
    assert one(first.Vplz) == pytest.approx(steel(HEA_900, 460).Avz[0] * 460e6 / math.sqrt(3)
                                            / 1.25)
    for section in (tube(500, 6), box(200, 100, 8)):
        assert not en1993.slender_webs(steel(section, 355))[0]


def test_the_wide_sides_of_a_box_buckle_in_shear_too():
    """Shear across a tube goes through its flanges, which can be as slender as its webs."""
    square = box(500, 500, 6, made="welded")
    found = at(square, 355, Vy=100, Vz=100)
    assert one(found.shear_y) == pytest.approx(one(found.shear_z)) and one(found.chi_wy) < 1


def test_a_shear_that_is_not_a_number_does_not_pass():
    found = at(IPE_300, 355, N=math.nan, My=10)
    assert math.isnan(one(found.combined)) and math.isnan(one(found.compression))
    assert one(at(IPE_300, 355, N=100, Vz=math.nan).tension) < 1


# ---- forces together --------------------------------------------------------------------------

def test_a_large_shear_leaves_less_for_the_moment():
    """6.30, for an I or H section with equal flanges: (Wpl,y - ρ Aw² / 4 tw) fy."""
    whole = steel(IPE_300, 355)
    shear = one(at(IPE_300, 355, Vz=1).Vplz)
    for part, rho in ((0.5, 0.0), (0.8, 0.36), (1.0, 1.0)):
        found = at(IPE_300, 355, My=100, Vz=part * shear / 1e3)
        web = 0.2786 * 0.0071
        left = (whole.Wpl_y[0] - rho * web**2 / (4 * 0.0071)) * 355e6
        assert one(found.rho_z) == pytest.approx(rho, abs=1e-9)
        assert one(found.combined) == pytest.approx(100e3 / left, rel=1e-6)
        assert one(found.bending_y) == pytest.approx(100e3 / (whole.Wpl_y[0] * 355e6))


def test_a_large_shear_leaves_less_for_the_axial_force():
    """6.2.10(3) takes ρ off the strength of the whole shear area, 25.7 of the 53.8 cm² of an
    IPE 300, not off the web's alone."""
    shear = one(at(IPE_300, 355, Vz=1).Vplz) / 1e3
    found, whole = at(IPE_300, 355, N=900, Vz=shear), steel(IPE_300, 355)
    left = whole.A[0] - whole.Avz[0]
    assert left == pytest.approx(28.1e-4, abs=0.05e-4)
    assert one(found.combined) == pytest.approx(900e3 / (left * 355e6), rel=1e-6)
    assert one(found.tension) < one(found.combined)
    assert one(at(IPE_300, 355, N=1500).combined) == 0  # nothing but what 6.2.3 checks


#: hw / tw = 61.9, over 72 ε = 58.6, but of class 1 and 2 as it bends.
SLIM = i(1000, 300, 15.5, 20, 0, made="welded")


def test_a_slender_web_in_shear_goes_by_en_1993_1_5():
    """7.1 with 5.4(2), by hand: the flanges alone carry 2130 kN each, less half of the axial force,
    at 0.98 m from each other, and the shear takes ρ of what the section carries over that."""
    whole = steel(SLIM, 355)
    assert whole.A[0] == pytest.approx(26880e-6) and whole.Wpl_y[0] == pytest.approx(9.4512e-3)
    shear = one(at(SLIM, 355, Vz=1).Vplz) / 1e3
    for N in (1500, -1500):
        alone, flanges = 9.4512 * 355, (2130 - 750) * 0.98
        for part, rho in ((0.8, 0.36), (0.9, 0.64), (1.0, 1.0)):
            left = alone - rho * (alone - flanges)
            found = at(SLIM, 355, N=N, Vz=part * shear, My=left / 2)
            if one(found.cls) <= 2:
                assert one(found.combined) == pytest.approx(0.5) and one(found.web_y)
            else:  # by the stresses, which add up to more
                assert one(found.combined) > 0.5
    # With no axial force it is what 6.2.8 has, and without a large shear none of it counts.
    found = at(SLIM, 355, Vz=0.9 * shear, My=1000)
    assert one(found.combined) == pytest.approx(
        1000 / (355 * (9.4512 - 0.64 * 0.0155 * 0.96**2 / 4 * 1e3)))
    assert not one(at(SLIM, 355, N=1500, Vz=0.5 * shear, My=1000).web_y)
    # A web that yields in shear before it buckles goes by 6.2.10 alone.
    stocky = i(1000, 300, 17, 20, 0, made="welded")
    assert not one(at(stocky, 355, N=1500, Vz=0.9 * shear, My=1000).web_y)


@pytest.mark.parametrize("size, fy, N, V, left", [("W16x26", 355, 176.0, 434.0, 179.2),
                                                  ("W12x14", 420, 112.6, 302.1, 78.4)])
def test_a_rolled_section_with_a_slender_web_in_shear(size, fy, N, V, left):
    """As an independent set of the checks has it; 6.2.10 alone allows 196 and 89 kN m."""
    found = at(catalogues.lookup(size), fy, N=N, Vz=V, My=left)
    assert one(found.combined) == pytest.approx(1.0, abs=0.002) and one(found.web_y)


def test_a_slender_box_in_shear_goes_by_en_1993_1_5_both_ways():
    """A square one of plates that a tension keeps from being pressed anywhere: so it can yield."""
    square, N = box(500, 500, 6, made="welded"), 1500
    shear, f = 0.9 * one(at(square, 355, Vz=1).Vplz) / 1e3, 355e3
    area, modulus = 0.5**2 - 0.488**2, (0.5**3 - 0.488**3) / 4
    alone = modulus * f * (1 - N / (area * f)) / (1 - 0.5 * (1 - 2 * 0.5 * 0.006 / area))
    flanges = (0.5 * 0.006 * f - N / 2) * 0.494
    left = alone - 0.64 * (alone - flanges)
    along_z = at(square, 355, N=N, Vz=shear, My=200)
    along_y = at(square, 355, N=N, Vy=shear, Mz=200)
    assert one(along_z.cls) == one(along_y.cls) == 1
    assert one(along_z.combined) == pytest.approx(200 / left) == one(along_y.combined)
    # A shear the other way too, with a ρ of 0.04, takes that part of the flanges.
    both = at(square, 355, N=N, Vz=shear * 7 / 9, Vy=shear * 6 / 9, My=200)
    wide, web = 0.96 * 0.5 * 0.006, 2 * 0.006 * 0.488**2 / 4
    kept, modulus = area - 0.04 * 2 * 0.006 * 0.488, 0.96 * (modulus - web) + web
    alone = modulus * f * (1 - N / (kept * f)) / (1 - 0.5 * min(1 - 2 * wide / kept, 0.5))
    left = alone - 0.16 * (alone - (wide * f - N / 2) * 0.494)
    assert one(both.one_y) == pytest.approx(200 / left)


def test_a_slender_web_in_shear_counts_in_class_3_too():
    """RHS 500x100x5 of S355 under a tension of 325 kN: its stresses add up to 0.97, and the moment
    is more than that of what EN 1993-1-5 leaves for it."""
    deep = box(500, 100, 5)
    whole, shear = steel(deep, 355), 0.9723 * one(at(deep, 355, Vz=1).Vplz) / 1e3
    found = at(deep, 355, N=325, Vz=shear, My=36)
    alone = whole.Wpl_y[0] * 355e3  # which the tension takes nothing off yet
    flanges = ((whole.A[0] - 2 * 0.49 * 0.005) / 2 * 355e3 - 325 / 2) * 0.495
    left = alone - (2 * 0.9723 - 1)**2 * (alone - flanges)
    assert one(found.cls) == 3 and one(found.by_webs)
    assert one(found.combined) == pytest.approx(36 / left)
    assert one(found.total) == pytest.approx(0.970, abs=0.001) and 36 / left > 0.98


@pytest.mark.parametrize("section", [SLIM, i(650, 209, 7.5, 10.5, 0, made="welded"),
                                     box(600, 300, 9.5, made="welded"), box(500, 100, 5),
                                     box(500, 500, 6, made="welded")])
def test_no_ratio_jumps_as_a_shear_passes_half_of_what_the_web_carries(section):
    """Up to there it counts for nothing, and from there on ρ grows from 0, whatever else acts: a
    large shear in the flanges too. Where the section fails, though, the sum of the ratios stands
    in for the rule, and has the shear's in it from there on."""
    rng, many, whole = np.random.default_rng(13), 4000, at(section, 355)
    most = dict(N=whole.Npl, Vy=whole.Vply, Vz=whole.Vplz, My=whole.Mcy, Mz=whole.Mcz)
    forces = {name: rng.uniform(size=many) * rng.choice([0, 0.5, 1], many) * one(carried)
              for name, carried in most.items()} | {"T": np.zeros(many)}
    forces["N"] *= rng.choice([-1, 1], many)
    for shear in ("Vz", "Vy"):
        worst = []
        for part in (0.4999, 0.5001):
            found = every(section, 355, dict(forces, **{
                shear: np.full(many, part * one(most[shear]))}))
            worst.append(np.max([found[name] for name in CHECKS], axis=0))
        passes = worst[0] < 0.99
        assert passes.sum() > 500
        assert worst[1][passes] == pytest.approx(worst[0][passes], rel=0.0005)


SOLID = [IPE_300, HEB_340, box(200, 100, 8), box(100, 200, 8), tube(219.1, 10),
         i(400, 200, 12, 20, 0, made="welded"), box(300, 200, 12, made="welded")]


@pytest.mark.parametrize("section", SOLID)
def test_the_checks_agree_at_the_limit_of_each_force(section):
    """A force that is all of what the section carries of it is all of it by every check."""
    first = at(section, 355, N=1, My=1, Mz=1)
    for name, carried in (("N", "Npl"), ("My", "Mcy"), ("Mz", "Mcz")):
        most = one(getattr(at(section, 355, **{name: 1.0}), carried)) / 1e3
        found = at(section, 355, **{name: most})
        assert max(one(getattr(found, key)) for key in (
            "tension", "bending_y", "bending_z", "combined")) == pytest.approx(1.0)
    assert one(first.combined) < 1


@pytest.mark.parametrize("section", SOLID)
def test_a_moment_that_is_all_of_what_is_left_is_all_of_it(section):
    for n in (0.05, 0.3, 0.6, 0.9):
        axial = n * one(at(section, 355, N=1).Npl) / 1e3
        for about in ("My", "Mz"):
            left = one(getattr(at(section, 355, N=axial, **{about: 1e-3}), {
                "My": "MNy", "Mz": "MNz"}[about] if section.shape != "pipe" else "MNy")) / 1e3
            assert one(at(section, 355, N=axial, **{about: left}).combined) == pytest.approx(1.0)
            assert one(at(section, 355, N=axial, **{about: left / 2}).combined) == pytest.approx(
                0.5)


def random_forces(rng, section, many):
    """Forces of all kinds but torsion, up to about 1.5 times what the section carries of each."""
    alone = at(section, 355)
    most = dict(N=alone.Npl, Vy=alone.Vply, Vz=alone.Vplz, My=alone.Mcy, Mz=alone.Mcz)
    return {name: rng.normal(size=many) * rng.choice([0, 0.2, 0.7], many) * one(carried)
            for name, carried in most.items()} | {"T": np.zeros(many)}


CHECKS = ("tension", "compression", "bending_y", "bending_z", "shear_z", "shear_y", "combined")


def every(section, fy, forces, strong=0):
    shaped = {name: value[None, :, None] for name, value in forces.items()}
    found = en1993.sections(steel(section, fy), shaped, np.array([strong]), Design("en-1993"))
    return {name: np.broadcast_to(getattr(found, name), (1, len(forces["N"]), 1))[0, :, 0]
            for name in (*CHECKS, "cls")}


@pytest.mark.parametrize("section", [*SOLID, SLIM, i(800, 300, 6, 12, 0, made="welded"),
                                     box(300, 200, 5), tube(500, 6)])
def test_larger_forces_are_never_checked_as_less(section):
    """But where a larger tension leaves less of a web pressed, and puts it in a better class."""
    rng = np.random.default_rng(7)
    forces = random_forces(rng, section, 400)
    small = every(section, 355, forces)
    large = every(section, 355, {name: 1.05 * value for name, value in forces.items()})
    better, worse = large["cls"] < small["cls"], large["cls"] > small["cls"]
    assert (forces["N"][better] > 0).all() and better.sum() <= 4
    for name in CHECKS:
        assert np.isfinite(small[name]).all() and (small[name] >= 0).all(), name
        # One that fails anyway goes by other sums in another class.
        fails = worse & (small[name] > 1) & (large[name] > 1)
        assert (better | fails | (large[name] >= small[name] * (1 - 1e-9))).all(), name


@pytest.mark.parametrize("section", [*SOLID, SLIM, i(800, 300, 6, 12, 0, made="welded"),
                                     box(300, 200, 5), tube(500, 6)])
def test_forces_that_are_too_much_together_add_up_to_more_than_1(section):
    """The sum of the ratios, which stands in for the code's rule once a section fails, never says
    that one that fails by the rule is good, nor changes the ratio of one that passes."""
    rng = np.random.default_rng(11)
    forces = random_forces(rng, section, 4000)
    shaped = {name: value[None, :, None] for name, value in forces.items()}
    found = en1993.sections(steel(section, 355), shaped, np.array([0]), Design("en-1993"))
    rule = np.where(found.cls <= 2, found.by_plastic, found.by_stress)
    assert (rule > 1).sum() > 100 and (rule <= 1).sum() > 100
    assert (found.sum[rule > 1] >= 1 - 1e-9).all()
    assert (found.sum[rule <= 1] >= rule[rule <= 1] * (1 - 1e-9)).all()


def test_shears_that_leave_nothing_have_ratios_all_the_same():
    plates = i(400, 200, 12, 20, 0, made="welded")
    alone = at(plates, 355)
    forces = dict(N=-10, Vy=one(alone.Vply) / 1e3, Vz=one(alone.Vplz) / 1e3, My=1, Mz=1)
    found = at(plates, 355, **forces)
    assert 2 <= one(found.combined) < 2.1
    assert 1 <= one(at(tube(219.1, 10), 355, Vz=5000, My=10).combined) < 10


@pytest.mark.parametrize("section", SOLID)
def test_the_signs_of_the_forces_do_not_matter_but_for_the_axial_one(section):
    rng = np.random.default_rng(8)
    forces = random_forces(rng, section, 100)
    turned = {name: value * (1 if name == "N" else rng.choice([-1, 1], 100))
              for name, value in forces.items()}
    one_way, other = every(section, 355, forces), every(section, 355, turned)
    for name in CHECKS:
        assert other[name] == pytest.approx(one_way[name])


def test_a_section_on_its_side_is_the_same_section():
    rng = np.random.default_rng(9)
    upright, lying = box(200, 100, 5), box(100, 200, 5)
    forces = random_forces(rng, upright, 200)
    swapped = dict(forces, Vy=forces["Vz"], Vz=forces["Vy"], My=forces["Mz"], Mz=forces["My"])
    stands, lies = every(upright, 355, forces), every(lying, 355, swapped, strong=1)
    for name in CHECKS:
        assert lies[name] == pytest.approx(stands[name], rel=1e-9), name
    assert steel(lying, 355).turned[0] and not steel(upright, 355).turned[0]


def test_nothing_acting_uses_nothing():
    for section in SOLID:
        found = at(section, 355)
        assert one(found.cls) == 1
        assert all(one(getattr(found, name)) == 0 for name in CHECKS)


def test_many_sections_at_once_are_as_one_by_one():
    rng = np.random.default_rng(10)
    sections = [IPE_300, HEB_340, UKB_67, i(800, 300, 6, 12, 0, made="welded")]
    of = steel(sections[0], 355).__class__.of(
        "i", [(section, fy * 1e6, fy * 1e6, 210e9, 0.3) for section, fy in
              zip(sections, (355, 275, 460, 355), strict=True)])
    rows = np.array([3, 0, 2, 1, 1])
    forces = {name: rng.normal(size=(5, 4, 3)) * size for name, size in
              dict(N=5e5, Vy=1e5, Vz=2e5, T=1e3, My=1e5, Mz=2e4).items()}
    together = en1993.sections(of.take(rows), forces, np.zeros(5, dtype=int), Design("en-1993"))
    for k, row in enumerate(rows):
        own = {name: value[k:k + 1] for name, value in forces.items()}
        alone = en1993.sections(of.take([row]), own, np.zeros(1, dtype=int), Design("en-1993"))
        for name in (*CHECKS, "torsion"):
            assert np.broadcast_to(getattr(together, name), (5, 4, 3))[k] == pytest.approx(
                np.broadcast_to(getattr(alone, name), (1, 4, 3))[0], rel=1e-12), name


def test_the_safety_factor_divides_the_strength():
    plain, safer = at(IPE_300, 355, N=-300, My=60), at(IPE_300, 355, N=-300, My=60, gamma_m0=1.1)
    assert one(safer.compression) == pytest.approx(1.1 * one(plain.compression))
    assert one(safer.bending_y) == pytest.approx(1.1 * one(plain.bending_y))


@pytest.mark.parametrize("section, stress", [
    # T r / Ip in a round tube
    (tube(219.1, 8), lambda T: T * 0.10955 / (math.pi / 32 * (0.2191**4 - 0.2031**4))),
    # Bredt's T / (2 Am t) in a box, on its side too
    (box(200, 100, 8), lambda T: T / (2 * 0.192 * 0.092 * 0.008)),
    (box(100, 200, 8), lambda T: T / (2 * 0.192 * 0.092 * 0.008)),
    # T t / It in the thickest part of an open section: 20.1 cm⁴ for an IPE 300 in the tables
    (IPE_300, lambda T: T * 0.0107 / 20.1e-8)])
def test_torsion_is_told_by_the_shear_stress_that_it_makes(section, stress):
    for T, gamma in ((2.0, 1.0), (-2.0, 1.1)):
        found = at(section, 355, T=T, gamma_m0=gamma)
        assert one(found.torsion) == pytest.approx(
            stress(2e3) / (355e6 / math.sqrt(3) / gamma), rel=0.01)
        assert one(found.combined) == 0  # no check has it


# ---- what a Steel is ----------------------------------------------------------------------------

@pytest.mark.parametrize("section, fy, curves", [
    (IPE_300, 355, ("a", "b", "a", "b")), (IPE_500, 355, ("a", "b", "b", "c")),
    (HEB_340, 355, ("b", "c", "a", "b")), (IPE_500, 460, ("a0", "a0", "b", "c")),
    (HEB_340, 460, ("a", "a", "a", "b")),
    (box(200, 100, 8), 355, ("a", "a", "d", "")), (box(200, 100, 8), 460, ("a0", "a0", "d", "")),
    (box(200, 100, 8, made="cold"), 355, ("c", "c", "d", "")),
    (tube(219.1, 8), 355, ("a", "a", "", "")),
    (i(500, 200, 10, 16, 0, made="welded"), 355, ("b", "c", "d", "d"))])
def test_the_buckling_curves_are_those_of_tables_6_2_6_4_and_6_5(section, fy, curves):
    found = steel(section, fy)
    assert tuple(found.curves[0]) == curves
    wanted = [checks.ALPHA.get(letter, math.nan) for letter in curves]
    assert [one(array) for array in (found.alpha_y, found.alpha_z, found.alpha_lt,
                                     found.alpha_ltr)] == pytest.approx(wanted, nan_ok=True)


def test_thick_parts_of_s460_keep_its_curves():
    """S460 has fy = 440 MPa over 16 or 40 mm, and its own curves whatever the thickness."""
    thick = steel(HEB_340, 440, nominal=460)
    assert tuple(thick.curves[0]) == ("a", "a", "a", "b") and thick.fy[0] == 440e6


def test_a_square_box_is_not_turned():
    assert not steel(box(150, 150, 5), 355).turned[0]
    assert KINDS[SectionDef("pipe", dict(d=0.1, t=0.01)).shape] == "tube"

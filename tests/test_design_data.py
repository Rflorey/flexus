"""What the checks of steel members go by (S2): the grades and their strengths
(flexus.core.design.grades), the buckling curves (.curves), and what a project keeps of them:
its design code, its materials' grades, how its sections are made and what is typed of its
members (flexus.core.model.design and .project)."""

import math
from dataclasses import replace
from pathlib import Path

import pytest

from flexus.app import templates
from flexus.core.design import curves, grades
from flexus.core.design.grades import KSI, MPA
from flexus.core.model.design import CODES, GAMMAS
from flexus.core.model.project import (Design, MaterialDef, MemberDesign, Project, ProjectError,
                                       SectionDef)
from flexus.core.sections import catalogues, properties


def size(name, **more):
    """The SectionDef of a catalogue size."""
    found = catalogues.lookup(name)
    section = SectionDef(found.shape, dict(found.params), found.size, **more)
    section.check()
    return section


def shape(kind, made=None, **params):
    section = SectionDef(kind, params, made=made)
    section.check()
    return section


def rolled(h, b, tf):
    return shape("i", h=h, b=b, tw=0.01, tf=tf, r=0.015)


def refused(words):
    return pytest.raises(ProjectError, match=words)


# ---- grades ------------------------------------------------------------------------------

@pytest.mark.parametrize("name, thin, thick", [
    # EN 1993-1-1:2005, Table 3.1: fy, fu up to 40 mm, and over 40 up to 80 mm
    ("S235", (235, 360), (215, 360)), ("S275", (275, 430), (255, 410)),
    ("S355", (355, 490), (335, 470)), ("S450", (440, 550), (410, 550)),
    ("S235H", (235, 360), (215, 340)), ("S275H", (275, 430), (255, 410)),
    ("S355H", (355, 510), (335, 490)), ("S420NH", (420, 540), (390, 520)),
    ("S460NH", (460, 560), (430, 550)),
])
def test_the_strengths_of_the_en_grades(name, thin, thick):
    grade = grades.GRADES[name]
    assert grade.source == "EN 1993-1-1, Table 3.1" and grade.unit == MPA and grade.E == 210e9
    for thickness, strengths in ((0.005, thin), (0.040, thin), (0.0401, thick), (0.080, thick)):
        band = grades.band_for(grade.bands, thickness)
        assert (band.fy, band.fu) == pytest.approx([s * MPA for s in strengths])
    assert grades.band_for(grade.bands, 0.081) is None
    # Where the thickness isn't known, the weakest is taken.
    assert grades.band_for(grade.bands, None).fy == pytest.approx(thick[0] * MPA)


@pytest.mark.parametrize("name, fy, fu", [("A992", 50, 65), ("A572 Gr. 50", 50, 65),
                                          ("A500 Gr. C", 50, 62), ("A36", 36, 58)])
def test_the_strengths_of_the_astm_grades(name, fy, fu):
    grade = grades.GRADES[name]
    assert grade.source == "ASTM" and grade.unit == KSI
    assert KSI == pytest.approx(6.894757e6, rel=1e-6) and grade.E == pytest.approx(199.948e9)
    for thickness in (0.001, 0.2, None):
        assert grades.band_for(grade.bands, thickness) == (None, fy * KSI, fu * KSI)


@pytest.mark.parametrize("typed, name", [
    ("S355", "S355"), ("s355", "S355"), ("S 355 J2+N", "S355"), ("S275JR", "S275"),
    ("S235J0H", "S235H"), ("S355 J2H", "S355H"), ("s460nh", "S460NH"), ("a992", "A992"),
    ("ASTM A572 grade 50", "A572 Gr. 50"), ("A500 Gr C", "A500 Gr. C"), ("A-36", "A36"),
    ("S355X", None), ("steel", None), ("", None), ("A500 Gr. B", None), ("355", None),
])
def test_a_grade_is_found_however_it_is_typed(typed, name):
    found = grades.find(typed)
    assert (found and found.name) == name


def test_every_grade_is_found_by_its_own_name_and_listed_under_its_standard():
    assert [grades.find(name).name for name in grades.GRADES] == list(grades.GRADES)
    assert {g.standard for g in grades.GRADES.values()} == set(grades.STANDARDS)
    for grade in grades.GRADES.values():
        assert all(band.fu >= band.fy > 0 for band in grade.bands)


@pytest.mark.parametrize("section, thickness, part", [
    (size("IPE 300"), 0.0107, "flange"), (size("W14x22"), 0.0085090, "flange"),
    (shape("i", h=0.5, b=0.2, tw=0.02, tf=0.012), 0.02, "web"),
    (shape("i", h=0.5, b=0.2, tw=0.01, tf=0.012, tf2=0.03), 0.03, "flange"),
    (shape("pipe", d=0.1683, t=0.008), 0.008, "wall"), (size("L 100x100x10"), 0.010, "leg"),
    (shape("rectangle", b=0.05, h=0.2), 0.05, "plate"), (shape("circle", d=0.06), 0.06, "bar"),
    (shape("general", A=1e-3, Iy=1e-6, Iz=1e-6, J=1e-7), None, ""),
])
def test_the_thickest_part_of_a_section(section, thickness, part):
    found, called = grades.thickest(section)
    assert called == part
    assert found == (None if thickness is None else pytest.approx(thickness, rel=1e-3))


# ---- buckling curves ---------------------------------------------------------------------

S355, S460 = 355e6, 460e6


@pytest.mark.parametrize("section, usual, strong", [
    # EN 1993-1-1:2005, Table 6.2: about y and z, up to S420 and for S460
    (size("IPE 300"), "a b", "a0 a0"), (rolled(0.6, 0.3, 0.05), "b c", "a a"),
    (size("HE 200 B"), "b c", "a a"), (rolled(0.6, 0.5, 0.12), "d d", "c c"),
    (rolled(0.36, 0.30, 0.03), "b c", "a a"), (rolled(0.3601, 0.30, 0.03), "a b", "a0 a0"),
    (shape("i", h=0.5, b=0.2, tw=0.01, tf=0.040), "b c", "b c"),
    (shape("i", h=0.5, b=0.2, tw=0.01, tf=0.041), "c d", "c d"),
    (size("CHS 168.3x8"), "a a", "a0 a0"), (shape("pipe", d=0.1683, t=0.008), "c c", "c c"),
    (shape("pipe", made="hot", d=0.1683, t=0.008), "a a", "a0 a0"),
    (size("HSS5x5x1/4"), "c c", "c c"), (size("SHS 100x100x5"), "a a", "a0 a0"),
    (shape("box", made="welded", h=0.4, b=0.4, t=0.012), "b b", "b b"),
    (shape("box", made="welded", h=0.4, b=0.4, t=0.020), "c c", "c c"),
    (size("L 100x100x10"), "b b", "b b"), (size("UPN 200"), "c c", "c c"),
    (shape("tee", h=0.15, b=0.15, tw=0.01, tf=0.015), "c c", "c c"),
    (shape("rectangle", b=0.05, h=0.2), "c c", "c c"),
])
def test_the_buckling_curves_of_table_6_2(section, usual, strong):
    assert curves.buckling_curves(section, S355) == tuple(usual.split())
    assert curves.buckling_curves(section, S460) == tuple(strong.split())


def test_typed_in_properties_have_no_curve():
    assert curves.buckling_curves(shape("general", A=1e-3, Iy=1e-6, Iz=1e-6, J=1e-7), S355) is None


def test_how_a_section_is_made_unless_it_says():
    assert curves.how_made(size("IPE 300")) == curves.how_made(size("W14x22")) == "rolled"
    assert curves.how_made(rolled(0.3, 0.15, 0.01)) == "rolled"
    assert curves.how_made(shape("i", h=0.3, b=0.15, tw=0.01, tf=0.01)) == "welded"
    assert curves.how_made(size("CHS 168.3x8")) == "hot"
    assert curves.how_made(size("HSS5x5x1/4")) == "cold"
    assert curves.how_made(shape("box", h=0.1, b=0.1, t=0.005)) == "cold"
    assert curves.how_made(size("L 100x100x10")) is None


@pytest.mark.parametrize("h, b, t, area", [
    # EN 10219-2's tables, in cm²: corners of 2 t, 2.5 t and 3 t
    (0.1, 0.1, 0.005, 18.4), (0.2, 0.1, 0.006, 33.6), (0.2, 0.2, 0.008, 59.2),
    (0.2, 0.2, 0.0125, 87.0)])
def test_a_cold_formed_tube_has_the_corners_of_its_standard(h, b, t, area):
    typed = shape("box", h=h, b=b, t=t)
    assert curves.cornerless(typed)
    assert properties(curves.as_made(typed), 0.3).A == pytest.approx(area * 1e-4, abs=0.06e-4)
    assert properties(typed, 0.3).A > area * 1.01e-4  # that of a hot finished one


def test_a_listed_tube_that_is_said_to_be_cold_formed_has_the_corners_of_one():
    """RHS 200x100x12.5 has 67.1 cm² by EN 10210-2, and 62.0 by EN 10219-2."""
    listed = size("RHS 200x100x12.5")
    cold = replace(listed, made="cold")
    assert properties(listed, 0.3).A == pytest.approx(67.1e-4, abs=0.05e-4)
    assert curves.cornerless(cold) and not curves.cornerless(listed)
    assert properties(curves.as_made(cold), 0.3).A == pytest.approx(62.0e-4, abs=0.05e-4)
    typed = shape("box", made="cold", h=0.2, b=0.1, t=0.0125)
    assert curves.as_made(cold).params == curves.as_made(typed).params
    # AISC's are listed with the corners of cold formed ones, and no list has welded ones.
    for section in (replace(size("HSS5x5x1/4"), made="cold"), replace(listed, made="welded")):
        assert not curves.cornerless(section)


def test_only_a_tube_without_corners_is_given_some():
    known = [shape("box", made="cold", h=0.2, b=0.2, t=0.0125, ro=0.02),
             shape("box", made="hot", h=0.2, b=0.2, t=0.0125), size("SHS 200x200x12.5"),
             size("HSS5x5x1/4"), shape("pipe", d=0.2, t=0.01), size("IPE 300")]
    for section in known:
        assert not curves.cornerless(section) and curves.as_made(section) is section
    plates = curves.as_made(shape("box", made="welded", h=0.3, b=0.2, t=0.01))
    assert properties(plates, 0.3).A == pytest.approx(0.3 * 0.2 - 0.28 * 0.18)
    small = curves.as_made(shape("box", h=0.05, b=0.03, t=0.0075))  # no room for 2.5 t
    small.check()
    assert small.params["ro"] == 0.015 and properties(small, 0.3).A > 0


def test_the_imperfection_factors():
    assert curves.ALPHA == {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}


# ---- what docs/design-data.md says of them -------------------------------------------------

def rows_of_the_page():
    """The rows of the page's tables, as lists of cells."""
    page = Path(__file__).parents[1] / "docs" / "design-data.md"
    return [[cell.strip() for cell in line.strip("| ").split("|")]
            for line in page.read_text(encoding="utf-8").splitlines() if line.startswith("|")]


def test_the_page_has_every_grade_with_its_strengths():
    said = {row[0]: row[1:] for row in rows_of_the_page() if row[0] in grades.GRADES}
    assert list(said) == list(grades.GRADES)
    for name, (standard, *strengths) in said.items():
        grade = grades.GRADES[name]
        unit = {MPA: "MPa", KSI: "ksi"}[grade.unit]
        assert standard == grade.standard
        assert strengths == [f"{band.fy / grade.unit:g} / {band.fu / grade.unit:g} {unit}"
                             for band in grade.bands]


def test_the_page_has_the_buckling_curve_of_every_section():
    welded, tube = dict(made="welded", tw=0.01), dict(d=0.1683, t=0.008)
    sections = [  # as the page's rows go, with the curves that it says S460 has
        (rolled(0.6, 0.3, 0.02), "a0 a0"), (rolled(0.6, 0.3, 0.06), "a a"),
        (rolled(0.3, 0.3, 0.06), "a a"), (rolled(0.6, 0.5, 0.12), "c c"),
        (shape("i", h=0.5, b=0.2, tf=0.02, **welded), None),
        (shape("i", h=0.5, b=0.2, tf=0.05, **welded), None),
        (shape("pipe", made="hot", **tube), "a0 a0"), (shape("pipe", made="cold", **tube), None),
        (shape("box", made="welded", b=0.3, h=0.3, t=0.010), None),
        (shape("box", made="welded", b=0.3, h=0.3, t=0.011), None),
        (size("L 100x100x10"), None), (size("UPN 200"), None),
    ]
    rows = rows_of_the_page()
    rows = rows[rows.index(["Section", "About y", "About z"]) + 2:]
    assert len(rows) == len(sections)
    for (words, *said), (section, strong) in zip(rows, sections, strict=True):
        usual = curves.buckling_curves(section, S355)
        assert said == list(usual), words
        assert curves.buckling_curves(section, S460) == (tuple(strong.split()) if strong
                                                         else usual), words


# ---- a section's making, in a project ----------------------------------------------------

def test_a_section_keeps_how_it_is_made_only_where_that_says_something_new():
    assert size("CHS 168.3x8", made="hot").made is None      # what its size says already
    assert size("CHS 168.3x8", made="cold").made == "cold"
    assert shape("pipe", d=0.1, t=0.005, made="cold").made is None
    assert shape("rectangle", b=0.1, h=0.2, made="hot").made is None  # has no such way
    assert shape("i", h=0.3, b=0.15, tw=0.01, tf=0.01, made="hot").made is None
    with refused("cold, hot, rolled and welded, not 'cast'"):
        shape("pipe", d=0.1, t=0.005, made="cast")


# ---- a material's strengths --------------------------------------------------------------

def material(**more):
    made = MaterialDef(E=210e9, nu=0.3, rho=7850.0, **more)
    made.check()
    return made


def test_a_material_of_a_grade_takes_its_strengths_by_the_thickest_part():
    steel = material(grade="s355 J2")
    assert steel.grade == "S355" and steel.strengths == ()
    assert steel.strength(size("IPE 300")).fy == 355e6
    assert steel.strength(rolled(0.4, 0.3, 0.05)).fy == 335e6
    assert steel.strength(rolled(0.4, 0.3, 0.09)) is None
    assert steel.E == 210e9


def test_strengths_typed_take_the_place_of_the_grades():
    steel = material(grade="S355", strengths=[(0.016, 355e6, 470e6), (0.040, 345e6, 470e6)])
    assert steel.strength(size("IPE 300")).fy == 355e6
    assert steel.strength(rolled(0.4, 0.3, 0.02)).fy == 345e6
    assert steel.strength(rolled(0.4, 0.3, 0.05)) is None
    assert material(strengths=[(None, 250e6, 400e6)]).strength(size("IPE 300")).fu == 400e6
    assert material(strengths=[(None, 250e6, None)]).strength(size("IPE 300")) == (
        None, 250e6, None)
    assert material().bands == () and material().strength(size("IPE 300")) is None


@pytest.mark.parametrize("more, words", [
    (dict(grade="S999"), "no steel grade called 'S999' here. There are S235, S275"),
    (dict(strengths=[(0.01, 355e6)]), "needs a thickness, fy and fu"),
    (dict(strengths=[(None, 355e6, 490e6), (0.01, 300e6, 400e6)]), "Only the last strength"),
    (dict(strengths=[(0.04, 355e6, 490e6), (0.04, 300e6, 400e6)]), "greater than the one before"),
    (dict(strengths=[(0.0, 355e6, 490e6)]), "greater than zero"),
    (dict(strengths=[(0.04, 0.0, 490e6)]), "fy must be greater than zero"),
    (dict(strengths=[(0.04, 355e6, 300e6)]), "fu can't be less than"),
    (dict(strengths=[(0.04, None, 300e6)]), "yield strength fy"),
    (dict(strengths=[(0.04, math.nan, 300e6)]), "fy"),
])
def test_a_materials_strengths_are_checked(more, words):
    with refused(words):
        material(**more)


# ---- the design code ---------------------------------------------------------------------

def test_a_project_has_no_design_code_until_one_is_chosen():
    project = Project()
    assert project.design == Design() and project.design.family == ""
    project.set_design(Design("en-1993", gamma_m1=1))
    assert project.design.family == "en" and project.design.gamma_m1 == 1.0
    assert [code.family for code in CODES.values()] == ["en", "aisc", "aisc"]
    assert GAMMAS == {"gamma_m0": 1.0, "gamma_m1": 1.0, "gamma_m2": 1.25}


@pytest.mark.parametrize("design, words", [
    (Design("en-1999"), "The design code must be '', 'en-1993', 'aisc-lrfd' or 'aisc-asd', not"),
    (Design(lateral="simple"), "lateral-torsional buckling must be 'general' or 'rolled'"),
    (Design(interaction="C"), "compression with bending must be 'B' or 'A', not 'C'"),
    (Design(gamma_m2=0.1), "γM2 must be from 0.5 to 3"), (Design(gamma_m0="x"), "γM0"),
    (Design(gamma_m1=math.inf), "γM1"),
])
def test_a_design_is_checked(design, words):
    project = Project()
    with refused(words):
        project.set_design(design)
    assert project.design == Design()


# ---- what is typed of a member -----------------------------------------------------------

def test_what_is_typed_of_a_member_goes_with_it():
    project = templates.portal_frame()
    typed = MemberDesign(length_y=3, k_z=0.7, loads_at="centre")
    project.set_member_design(2, typed)
    assert project.member_design[2].typed == {"length_y": 3.0, "k_z": 0.7, "loads_at": "centre"}
    project.update_member(2, 20, project.members[2])
    assert project.member_design == {20: typed}
    project.set_member_design(20, MemberDesign())  # nothing typed: nothing kept
    assert project.member_design == {}
    project.set_member_design(20, typed)
    project.member_loads.pop(2, None)
    project.member_loads.pop(20, None)
    project.delete_member(20)
    assert project.member_design == {}
    with refused("Member 20"):
        project.set_member_design(20, typed)


@pytest.mark.parametrize("typed, words", [
    (dict(length_y=-1.0), "The length about y can't be negative. 0 means held all along"),
    (dict(length_z=2e4), "The length about z must be 10000 m or less"),
    (dict(k_y=0.0), "k about y must be greater than zero"), (dict(k_z=200.0), "100 or less"),
    (dict(length_lt="far"), "The length for lateral-torsional buckling"),
    (dict(moment_factor=-1.0), "The moment factor must be greater than zero"),
    (dict(loads_at="side"), "must act at 'top', 'centre' or 'bottom', not 'side'"),
])
def test_what_is_typed_of_a_member_is_checked(typed, words):
    project = templates.portal_frame()
    with refused(words):
        project.set_member_design(1, MemberDesign(**typed))
    assert project.member_design == {}


def test_a_length_of_zero_is_one_that_is_held_all_along():
    typed = MemberDesign(length_z=0, length_lt=0.0).checked()
    assert typed.typed == {"length_z": 0.0, "length_lt": 0.0}
    assert replace(typed, length_z=None).typed == {"length_lt": 0.0}

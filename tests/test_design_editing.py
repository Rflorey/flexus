"""Editing the design data in Properties (flexus.app.editing): the design code with its factors,
how long members are when they buckle, how sections are made, and a material's grade with the
strengths typed in place of the grade's. What is said beside the fields is test_design_doc.py's,
and the tables' cells are test_design_tables.py's."""

import pytest

from flexus.app import editing, tables
from flexus.app.doclines import AUTO, LOOK
from flexus.core import units
from flexus.core.design import grades
from flexus.core.model.project import (Design, MaterialDef, MemberDesign, ProjectError, SectionDef)
from test_design_doc import bridge
from test_editing import made

CODE, STEEL = ("design", None), ("material", "S355")
#: A top chord of the footbridge, a round tube that nothing holds sideways; and two cross-beams.
CHORD, BEAM = ("member", 30), ("member", 101)
BEAMS = ("many", (BEAM, ("member", 102)))
ALL_THREE = ("many", (CHORD, BEAM, ("member", 102)))


@pytest.fixture(autouse=True)
def metric():
    units.use(None)
    yield
    units.use(None)


def after(project, selection, *typed):
    """The project once each (field, text) of ``typed`` has been typed in Properties, in turn."""
    for key, text in typed:
        edit = editing.commit(project, selection, key, text)
        project = project if edit is None else made(project, edit)[0]
    return project


def box(project, selection, key):
    """What the field ``key`` says: what is typed, or what Flexus works out until something is, and
    whether a person should look at that."""
    control = editing.control(project, selection, key)
    assert not (control.text and control.auto)
    return control.text or control.auto, control.state


# ---- the design code ---------------------------------------------------------------------------

def test_the_design_code_is_chosen_in_one_step_of_its_own():
    project = bridge("")
    assert box(project, CODE, "design.code") == ("None", "")
    edit = editing.commit(project, CODE, "design.code", "EN 1993-1-1:2005")
    assert (edit.label, edit.message) == ("Change the design code", "Updated the design code.")
    project = made(project, edit)[0]
    assert project.design == Design("en-1993")
    assert editing.commit(project, CODE, "design.code", "EN 1993-1-1:2005") is None
    with pytest.raises(ValueError, match="The design code must be None, EN 1993-1-1:2005, AISC"):
        editing.commit(project, CODE, "design.code", "BS 5950")
    assert after(project, CODE, ("design.code", "None")).design.code == ""


def test_what_eurocode_3_leaves_open_is_kept_while_another_code_is_chosen():
    project = after(bridge(), CODE, ("design.gamma_m0", "1.05"), ("design.interaction", "Annex A"),
                    ("design.lateral", "Rolled sections, 6.3.2.3"),
                    ("design.code", "AISC 360-22, LRFD"))
    assert project.design.code == "aisc-lrfd"
    project = after(project, CODE, ("design.code", "EN 1993-1-1:2005"))
    assert project.design == Design("en-1993", gamma_m0=1.05, lateral="rolled", interaction="A")


def test_a_partial_factor_that_is_cleared_is_the_recommended_one_again():
    edit = editing.commit(bridge(), CODE, "design.gamma_m2", "1.1")
    assert (edit.label, edit.message) == ("Change the design settings",
                                          "Updated the design settings.")
    project = made(bridge(), edit)[0]
    assert project.design.gamma_m2 == 1.1
    assert after(project, CODE, ("design.gamma_m2", "")).design.gamma_m2 == 1.25
    with pytest.raises(ValueError, match="γM2 must be a number, not 'about 1'"):
        editing.commit(project, CODE, "design.gamma_m2", "about 1")
    with pytest.raises(ProjectError, match="γM2 must be from 0.5 to 3"):
        after(project, CODE, ("design.gamma_m2", "0"))


def test_the_design_code_is_nothing_to_delete():
    assert editing.deletion(bridge(), CODE) is None


# ---- how long a member is when it buckles ------------------------------------------------------

def test_a_field_says_what_flexus_works_out_until_a_person_types_in_it():
    def says(selection):
        return [box(bridge(), selection, f"member_design.{key}")
                for key in tables.MemberDesignSpec.typed]

    assert says(BEAM) == [("3.00", AUTO), ("1.0", AUTO), ("3.00", AUTO), ("1.0", AUTO),
                          ("3.00", AUTO), ("auto", AUTO), ("Top flange", AUTO)]
    assert says(CHORD) == [("3.00", AUTO), ("1.0", AUTO), ("33.00", LOOK), ("1.0", AUTO),
                           ("–", AUTO), ("–", AUTO), ("–", AUTO)]


def test_a_length_is_typed_and_cleared_to_go_back():
    project = after(bridge(), CHORD, ("member_design.length_z", "4.72"))
    assert box(project, CHORD, "member_design.length_z") == ("4.72", "")
    assert project.member_design == {30: MemberDesign(length_z=4.72)}
    project = after(project, CHORD, ("member_design.length_z", ""))
    assert box(project, CHORD, "member_design.length_z") == ("33.00", LOOK)
    assert project.member_design == {}
    # nothing is typed by clearing what is clear
    assert editing.commit(project, CHORD, "member_design.length_z", " ") is None


def test_a_length_that_is_the_one_found_is_still_a_persons_own():
    """Theirs stays when the model changes, as the one that was found might not."""
    project = after(bridge(), BEAM, ("member_design.length_y", "3"))
    assert project.member_design == {101: MemberDesign(length_y=3.0)}
    assert box(project, BEAM, "member_design.length_y") == ("3", "")


@pytest.mark.parametrize("key, text, says", [
    ("length_y", "long", "The length about y must be a number, not 'long'."),
    ("length_y", "-1", "The length about y can't be negative. 0 means held all along."),
    ("k_z", "0", "k about z must be greater than zero."),
    ("moment_factor", "0", "The moment factor must be greater than zero."),
    ("loads_at", "The middle", "Where the loads act must be Top flange, Shear centre or Bottom "
     "flange, not 'The middle'.")])
def test_what_cannot_be_typed_of_a_member(key, text, says):
    with pytest.raises(ValueError) as refused:
        after(bridge(), BEAM, (f"member_design.{key}", text))
    assert str(refused.value) == says


def test_a_member_that_is_gone_has_no_fields():
    gone = ("member", 999)
    assert editing.control(bridge(), gone, "member_design.length_y") is None
    assert editing.control(bridge(), ("many", (BEAM, gone)), "member_design.length_y") is None
    with pytest.raises(ProjectError, match=r"Member 999 doesn't exist\."):
        editing.commit(bridge(), gone, "member_design.length_y", "2")


def test_lengths_are_typed_in_the_units_in_use():
    units.use("US · kip, ft")
    project = after(bridge("aisc-lrfd"), BEAM, ("member_design.length_y", "10"))
    assert project.member_design[101].length_y == pytest.approx(3.048, abs=1e-12)
    assert box(project, BEAM, "member_design.length_y") == ("10", "")
    assert box(project, BEAM, "member_design.length_z") == ("9.84", AUTO)


# ---- several members ---------------------------------------------------------------------------

def test_several_members_say_the_value_they_share_or_that_they_differ():
    def of(selection, key, project=None):
        control = editing.control(project or bridge(), selection, f"member_design.{key}")
        return control.text or control.auto, control.mixed, control.state

    assert of(BEAMS, "length_y") == ("3.00", False, AUTO)
    assert of(BEAMS, "loads_at") == ("Top flange", False, AUTO)
    # one is to look at, so what they say together is too
    assert of(ALL_THREE, "length_z") == ("", True, LOOK)
    assert of(ALL_THREE, "length_lt") == ("", True, AUTO)  # and one has none
    one_typed = after(bridge(), BEAM, ("member_design.length_y", "2"))
    assert of(BEAMS, "length_y", one_typed) == ("", True, "")
    both = after(one_typed, BEAMS, ("member_design.length_y", "2"))
    assert of(BEAMS, "length_y", both) == ("2", False, "")
    # one's own that is what Flexus finds for the other is a value they share
    one_typed = after(bridge(), BEAM, ("member_design.length_y", "3"))
    assert of(BEAMS, "length_y", one_typed) == ("3", False, "")
    assert after(one_typed, BEAMS, ("member_design.length_y", "")).member_design == {}


def test_a_length_typed_of_several_is_given_to_each_in_one_step():
    edit = editing.commit(bridge(), ALL_THREE, "member_design.length_z", "2")
    assert (edit.label, edit.message) == ("Change the design of 3 members",
                                          "Updated the design of 3 members.")
    project = made(bridge(), edit)[0]
    assert project.member_design == dict.fromkeys((30, 101, 102), MemberDesign(length_z=2.0))
    assert after(project, ALL_THREE, ("member_design.length_z", "")).member_design == {}


def test_what_cannot_be_typed_of_some_is_given_to_the_others():
    """Tubes don't turn over, so they have no length for it."""
    edit = editing.commit(bridge(), ALL_THREE, "member_design.length_lt", "1.5")
    assert edit.message == "Updated the design of 2 members."
    project = made(bridge(), edit)[0]
    assert project.member_design == dict.fromkeys((101, 102), MemberDesign(length_lt=1.5))
    chords = ("many", (CHORD, ("member", 31)))
    with pytest.raises(ValueError, match=r"Round tubes don't buckle this way\."):
        editing.commit(bridge(), chords, "member_design.length_lt", "1.5")


# ---- a choice that is Flexus's own -------------------------------------------------------------

def test_choosing_what_flexus_takes_anyway_leaves_it_to_flexus():
    where = "member_design.loads_at"
    assert editing.commit(bridge(), BEAM, where, "Top flange") is None
    project = after(bridge(), BEAM, (where, "Bottom flange"))
    assert project.member_design == {101: MemberDesign(loads_at="bottom")}
    assert box(project, BEAM, where) == ("Bottom flange", "")
    project = after(project, BEAM, (where, "Top flange"))
    assert project.member_design == {} and box(project, BEAM, where) == ("Top flange", AUTO)


def test_how_a_section_is_made_is_flexus_to_say_until_another_way_is_chosen():
    project = bridge()
    project.add_section("Girder", SectionDef("i", dict(h=0.6, b=0.2, tw=0.01, tf=0.015)))
    girder, tube = ("section", "Girder"), ("section", "CHS 168.3x8")
    assert box(project, girder, "sections.made") == ("Welded from plates", AUTO)
    assert box(project, tube, "sections.made") == ("Hot finished, EN 10210", AUTO)
    rolled = after(project, girder, ("sections.made", "Rolled"))
    assert rolled.sections["Girder"].made == "rolled"
    assert box(rolled, girder, "sections.made") == ("Rolled", "")
    again = after(rolled, girder, ("sections.made", "Welded from plates"))
    assert again.sections["Girder"].made is None
    assert editing.commit(again, girder, "sections.made", "Welded from plates") is None


# ---- the grade of a material -------------------------------------------------------------------

def test_the_grades_are_listed_by_standard_with_the_strengths_of_thin_parts():
    grade = editing.control(bridge(), STEEL, "materials.grade")
    assert (grade.text, grade.chosen, grade.kind) == ("S355, EN 10025-2", "S355", "choice")
    none, plates, tubes, astm, others = grade.groups
    assert (none.title, none.items) == ("", (("None", "", ""),))
    assert (plates.title, plates.unit) == ("EN 10025-2, plates and shapes", "MPa")
    assert plates.items[2] == ("S355", "S355", "355 / 490")
    assert (tubes.title, tubes.unit) == ("EN 10210-1, hot finished tubes", "MPa")
    assert tubes.items[2] == ("S355H", "S355H", "355 / 510")
    # as their own standards write them, whatever the units in use
    assert (astm.title, astm.unit) == ("ASTM", "ksi")
    assert [(name, note) for name, _, note in astm.items] == [
        ("A992", "50 / 65"), ("A572 Gr. 50", "50 / 65"), ("A500 Gr. C", "50 / 62"),
        ("A36", "36 / 58")]
    assert (others.title, others.unit) == ("Other materials", "")
    assert {note for _, _, note in others.items} == {""}
    listed = [name for group in (plates, tubes, astm) for name, _, _ in group.items]
    assert listed == list(grades.GRADES)
    # each is a choice, as any box offers its own
    assert grade.choices == tuple((shown, read) for group in grade.groups
                                  for shown, read, _ in group.items)


def test_a_material_of_no_grade_says_so_and_is_not_offered_none():
    project = bridge(grade="")
    grade = editing.control(project, STEEL, "materials.grade")
    assert (grade.text, grade.chosen) == ("None", "")
    assert grade.groups[0].title.startswith("EN 10025-2")


def test_a_grade_that_is_chosen_changes_the_strengths_and_nothing_else():
    before = bridge().materials["S355"]
    edit = editing.commit(bridge(), STEEL, "materials.grade", "S275")
    assert (edit.label, edit.message) == ("Change material S355", "Updated material S355.")
    steel = made(bridge(), edit)[0].materials["S355"]
    assert (steel.grade, steel.E, steel.nu, steel.rho) == ("S275", before.E, before.nu, before.rho)
    assert [round(band.fy / 1e6) for band in steel.bands] == [275, 255]
    assert after(bridge(), STEEL, ("materials.grade", "")).materials["S355"].bands == ()
    assert editing.commit(bridge(), STEEL, "materials.grade", "S355") is None
    with pytest.raises(ProjectError, match="There is no steel grade called 'S999' here"):
        after(bridge(), STEEL, ("materials.grade", "S999"))


def test_a_material_that_is_no_steel_takes_the_grade_away():
    timber = after(bridge(), STEEL, ("materials.grade", "Softwood timber")).materials["S355"]
    assert timber.grade == "" and timber.bands == () and timber.E < 20e9


def test_a_material_that_is_gone():
    gone = ("material", "Another")
    for key in ("grade", "E", "fy", "band:0:fy"):
        assert editing.control(bridge(), gone, f"materials.{key}") is None
        with pytest.raises(ProjectError, match=r"Material Another doesn't exist\."):
            editing.commit(bridge(), gone, f"materials.{key}", "S355" if key == "grade" else "300")
    with pytest.raises(ProjectError, match=r"Material Another doesn't exist\."):
        editing.strengths_edit(bridge(), "Another", "own_strengths")


# ---- strengths by thickness --------------------------------------------------------------------

def bands(project):
    """The strengths typed of the steel: (up to how many mm, fy, fu in MPa) of each band."""
    return [(thickness and round(thickness * 1e3, 6), round(fy / 1e6, 6), fu and round(fu / 1e6, 6))
            for thickness, fy, fu in project.materials["S355"].strengths]


def does(project, do):
    """The project after the link ``do`` under the strengths, with what the edit is called."""
    edit = editing.strengths_edit(project, "S355", do)
    return made(project, edit)[0], edit.label, edit.message


def own():
    """The footbridge with the strengths of its S355 typed, as its grade has them."""
    return does(bridge(), "own_strengths")[0]


def test_typing_the_strengths_starts_from_those_of_the_grade_and_can_go_back():
    project, label, message = does(bridge(), "own_strengths")
    assert (label, message) == ("Type the strengths of S355",
                                "You can now type the strengths of S355.")
    assert bands(project) == [(40, 355, 490), (80, 335, 470)]
    assert project.materials["S355"].grade == "S355"
    typed = after(project, STEEL, ("materials.band:1:fy", "325"))
    back, label, message = does(typed, "grade_strengths")
    assert (label, message) == ("Take the strengths of S355",
                                "S355 has its grade's strengths again.")
    assert back.materials["S355"] == bridge().materials["S355"]


def test_each_strength_by_thickness_is_a_field():
    def says(project):
        return [editing.control(project, STEEL, f"materials.band:{place}:{what}").text
                for place in range(len(bands(project))) for what in ("thickness", "fy", "fu")]

    project = after(own(), STEEL, ("materials.band:0:thickness", "16"),
                    ("materials.band:1:fy", "345"), ("materials.band:1:fu", ""))
    assert says(project) == ["16", "355", "490", "80", "345", ""]
    assert bands(project) == [(16, 355, 490), (80, 345, None)]
    # typed as it reads, nothing changes
    for key, text in (("0:thickness", "16"), ("0:fy", "355.0"), ("1:fu", " ")):
        assert editing.commit(project, STEEL, f"materials.band:{key}", text) is None
    assert editing.control(project, STEEL, "materials.band:2:fy") is None


@pytest.mark.parametrize("key, text, says", [
    ("0:fy", "", "The yield strength fy is required."),
    ("0:fy", "high", "The yield strength fy must be a number, not 'high'."),
    ("0:fy", "0", "The yield strength fy must be greater than zero."),
    ("0:fu", "300", "The tensile strength fu can't be less than the yield strength fy."),
    ("0:thickness", "thin", "The thickness must be a number, not 'thin'."),
    ("0:thickness", "90", "The thicknesses that the strengths go up to must be greater than zero, "
     "each greater than the one before."),
    ("7:fy", "355", "That is no longer selected.")])
def test_a_strength_that_cannot_be(key, text, says):
    with pytest.raises(ValueError) as refused:
        after(own(), STEEL, (f"materials.band:{key}", text))
    assert str(refused.value) == says


def test_a_thickness_that_is_cleared_takes_its_strengths_out():
    project = after(own(), STEEL, ("materials.band:0:thickness", ""))
    assert bands(project) == [(80, 335, 470)]
    # the last one left is for parts of any thickness
    project = after(project, STEEL, ("materials.band:0:thickness", ""))
    assert bands(project) == [(None, 335, 470)]
    assert editing.commit(project, STEEL, "materials.band:0:thickness", "") is None


def test_adding_a_thickness_gives_thicker_parts_strengths_of_their_own():
    project, label, message = does(own(), "add_band")
    assert (label, message) == ("Add a thickness to S355",
                                "Added a thickness to S355. Type its strengths.")
    assert bands(project) == [(40, 355, 490), (80, 335, 470), (100, 335, 470)]
    # with one for any thickness, that is what thicker parts keep
    project = after(bridge(grade=""), STEEL, ("materials.fy", "300"), ("materials.fu", "400"))
    assert bands(project) == [(None, 300, 400)]
    project = does(project, "add_band")[0]
    assert bands(project) == [(40, 300, 400), (None, 300, 400)]
    project = does(project, "add_band")[0]
    assert bands(project) == [(40, 300, 400), (60, 300, 400), (None, 300, 400)]


def test_a_thickness_starts_at_a_round_number_of_inches_where_they_are_in_use():
    units.use("US · kip, in")
    project = after(bridge("aisc-lrfd", grade="A992"), STEEL)
    project = does(does(project, "own_strengths")[0], "add_band")[0]
    project = does(project, "add_band")[0]
    says = [editing.control(project, STEEL, f"materials.band:{place}:{what}").text
            for place in range(2) for what in ("thickness", "fy", "fu")]
    assert says == ["2", "50", "65", "3", "50", "65"]
    project = after(project, STEEL, ("materials.band:0:thickness", "2.5"))
    assert project.materials["S355"].bands[0].thickness == pytest.approx(0.0635, abs=1e-12)


def test_another_grade_brings_its_own_strengths():
    project = after(own(), STEEL, ("materials.grade", "S275"))
    assert bands(project) == [] and project.materials["S355"].bands[0].fy == 275e6


# ---- a new material ----------------------------------------------------------------------------

def test_a_grade_fills_in_a_new_material_and_names_it_until_a_person_does():
    project = bridge()

    def then(form, key, text):
        return editing.refill(form, project, f"materials.{key}", text)

    def says(form):
        return [form.texts[key] for key in ("name", "grade", "E", "nu", "rho")]

    form = editing.new_form("material", project)
    assert editing.form_control(project, form, "grade").text == editing.GRADE_PROMPT == "Choose…"
    assert [row.label for row in editing.form_rows(form, project)] == [
        "Name", "Grade", "E", "ν", "Density"]
    form = then(form, "grade", "S275")
    assert says(form) == ["S275", "S275", "210", "0.3", "7850"]
    assert editing.form_control(project, form, "grade").text == "S275, EN 10025-2"
    form = then(form, "grade", "Concrete")  # which is of no grade
    assert says(form) == ["Concrete", "", "30", "0.2", "2400"]
    assert editing.form_control(project, form, "grade").text == "Choose…"
    form = then(then(form, "name", "Main steel"), "grade", "S235")
    assert says(form) == ["Main steel", "S235", "210", "0.3", "7850"]
    form = then(then(form, "name", " "), "grade", "S450")  # a name cleared is one to fill in
    assert says(form)[:2] == ["S450", "S450"]
    after_, name = made(project, editing.add(project, form))
    assert name == "S450" and after_.materials["S450"] == MaterialDef(210e9, 0.3, 7850.0, "S450")

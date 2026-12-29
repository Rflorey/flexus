"""The design data in the tables (flexus.app.tables): values that Flexus works out until one is
typed, the Member design table, a material's grade and strengths, how a section is made, and the
one row of the design code; and the classic app, which has no fields for them, keeping them."""

from dataclasses import replace

import pytest

from flexus.app import design, tables, templates
from flexus.app.session import ProjectSession
from flexus.app.tables import Auto
from flexus.core import units
from flexus.core.model.project import (Design, MaterialDef, MemberDef, MemberDesign, Project,
                                       ProjectError, SectionDef)
from flexus.core.sections import catalogues

SPECS = {spec.name: spec for spec in (*tables.SPECS, *tables.DESIGN_SPECS)}
MEMBER_DESIGN, DESIGN = SPECS["member_design"], SPECS["design"]
MATERIALS, SECTIONS = SPECS["materials"], SPECS["sections"]


def footbridge(code="en-1993"):
    project = templates.footbridge_with_combinations()
    project.set_design(Design(code))
    return project


def shown(spec, project, key):
    """{column key: what the table shows} of one row."""
    row = spec.row(project, key)
    return {c.key: c.show(row[c.key]) for c in spec.shown_columns(project)}


def typed(project, key, column, text, spec=MEMBER_DESIGN):
    """The project after ``text`` is typed into a cell, as a session makes it."""
    session = ProjectSession(project)
    edit = tables.set_cell(spec, session.project, key, spec.column(column, session.project), text)
    if edit is None:
        return None
    session.edit(edit.label, edit.change)
    return session.project


# ---- a value that Flexus works out ---------------------------------------------------------

def test_a_cell_that_flexus_works_out_shows_its_value_and_its_editor_starts_blank():
    column = MEMBER_DESIGN.column("length_y")
    for value, text, copied, exported in (
            (Auto(3.0), "3.00", "3.00", "3"), (Auto(3.0, look=True), "3.00", "3.00", "3"),
            (Auto(), "–", "–", ""), (Auto(text="auto"), "auto", "auto", "auto"),
            (8.497, "8.50", "8.497", "8.497"), (None, "", "", "")):
        assert column.show(value) == text
        assert column.edit_text(value) == ("8.497" if value == 8.497 else "")
        assert tables.copy_text(column, value) == copied
        assert tables.export_cell(column, value) == exported
    assert [column.parse(text) for text in ("", "auto", " Auto ", "–", "-")] == [None] * 5
    assert column.parse("4.72") == 4.72 and column.parse("0") == 0.0
    with pytest.raises(ValueError, match="The length about y must be a number, not 'x'."):
        column.parse("x")


# ---- Member design -------------------------------------------------------------------------

def test_the_member_design_table_of_the_footbridge():
    project = footbridge()
    assert MEMBER_DESIGN.keys(project) == list(project.members)
    columns = MEMBER_DESIGN.shown_columns(project)
    assert [(c.over, c.short_heading) for c in columns] == [
        ("", "Member"), ("", "Section"),
        # (in braces what is drawn as it is: a table draws its headings in small capitals)
        *[("About y, up and down", text) for text in ("Length (m)", "{k}", "{L/i}")],
        *[("About z, sideways", text) for text in ("Length (m)", "{k}", "{L/i}")],
        *[("Lateral-torsional buckling", text) for text in ("Length (m)", "{C}_{1}", "Loads at")]]
    assert [c.heading for c in columns] == [
        "Member", "Section", "Length about y (m)", "k about y", "L/i about y",
        "Length about z (m)", "k about z", "L/i about z",
        "Length for lateral-torsional buckling (m)", "C1", "Loads at"]
    # A top chord, a tube that nothing holds sideways, and a cross-beam
    assert list(shown(MEMBER_DESIGN, project, 30).values()) == [
        "30", "CHS 168.3x8", "3.00", "1.0", "53", "33.00", "1.0", "582", "–", "–", "–"]
    assert list(shown(MEMBER_DESIGN, project, 101).values()) == [
        "101", "IPE 300", "3.00", "1.0", "24", "3.00", "1.0", "90", "3.00", "auto", "Top flange"]
    row = MEMBER_DESIGN.row(project, 30)
    assert row["length_z"] == Auto(pytest.approx(33.0), look=True)
    assert row["length_y"] == Auto(pytest.approx(3.0)) and not row["k_y"].look
    assert not (row["slenderness_z"].look or row["k_z"].look)  # the length is what to look at
    assert MEMBER_DESIGN.rows(project, [30, 999, 101]) == [
        row, None, MEMBER_DESIGN.row(project, 101)]
    with pytest.raises(KeyError):
        MEMBER_DESIGN.row(project, 999)


def test_the_table_says_which_members_a_person_should_look_at():
    project = footbridge()
    chords = list(range(25, 47))
    assert MEMBER_DESIGN.to_look_at(project) == chords
    project = typed(project, 30, "length_z", "4.72")
    assert MEMBER_DESIGN.to_look_at(project) == [mid for mid in chords if mid != 30]
    # the other tables have nothing that Flexus works out and isn't sure of
    assert not any(SPECS[name].to_look_at(project) for name in SPECS if name != "member_design")


def test_the_columns_are_in_the_words_of_the_design_code():
    def headings(code):
        project = footbridge(code)
        return [c.short_heading for c in MEMBER_DESIGN.shown_columns(project)]

    lengths = ["Member", "Section", *["Length (m)", "{k}", "{L/i}"] * 2, "Length (m)"]
    assert headings("") == lengths
    assert headings("en-1993") == [*lengths, "{C}_{1}", "Loads at"]
    aisc = ["Member", "Section", *["Length (m)", "{K}", "{L}_{c}{/r}"] * 2, "Length (m)",
            "{C}_{b}"]
    assert headings("aisc-lrfd") == headings("aisc-asd") == aisc
    project = footbridge("aisc-lrfd")
    assert MEMBER_DESIGN.shown_columns(project) is MEMBER_DESIGN.shown_columns(project)
    assert "Lc/r is the length times K over" in MEMBER_DESIGN.hint_for(project)
    assert "L/i is the length times k over" in MEMBER_DESIGN.hint_for(footbridge())
    units.use("US · kip, ft")
    assert MEMBER_DESIGN.shown_columns(project)[2].short_heading == "Length (ft)"
    assert shown(MEMBER_DESIGN, project, 30)["length_z"] == "108.27"


def test_typing_a_length_and_clearing_it():
    project = typed(footbridge(), 30, "length_z", "4.72")
    assert project.member_design == {30: MemberDesign(length_z=4.72)}
    assert shown(MEMBER_DESIGN, project, 30)["length_z"] == "4.72"
    row = MEMBER_DESIGN.row(project, 30)
    assert row["length_z"] == 4.72 and row["k_z"] == Auto(1.0)  # nothing to look at now
    assert shown(MEMBER_DESIGN, project, 30)["slenderness_z"] == "83"
    # Cleared, by any of the ways to say so, it goes back.
    for text in ("", "auto", "–"):
        assert typed(project, 30, "length_z", text).member_design == {}
    # The one that Flexus found, typed, is a person's own: they have looked at it.
    project = typed(footbridge(), 30, "length_z", "33")
    assert project.member_design == {30: MemberDesign(length_z=33.0)}
    assert design.to_look_at(project) == [mid for mid in range(25, 47) if mid != 30]
    # Left as it was, a cell changes nothing.
    assert typed(footbridge(), 30, "length_z", "") is None
    assert typed(footbridge(), 30, "length_z", "auto") is None
    assert typed(project, 30, "length_z", "33") is None


def test_an_edit_of_the_lengths_says_what_it_did():
    project = footbridge()
    edit = tables.set_cell(MEMBER_DESIGN, project, 30, MEMBER_DESIGN.column("k_y"), "0.9")
    assert (edit.label, edit.message) == ("Change the design of member 30",
                                          "Updated the design of member 30.")
    edit = tables.update_rows(MEMBER_DESIGN, project, range(25, 47), {"length_z": "4.7"})
    assert (edit.label, edit.message) == ("Change the design of 22 members",
                                          "Updated the design of 22 members.")
    session = ProjectSession(project)
    session.edit(edit.label, edit.change)
    assert session.project.member_design == dict.fromkeys(range(25, 47),
                                                          MemberDesign(length_z=4.7))
    edit = tables.delete_rows(MEMBER_DESIGN, [25, 26], session.project)
    assert (edit.label, edit.message) == ("Clear the design of members 25 and 26",
                                          "Cleared the design of members 25 and 26.")
    session.edit(edit.label, edit.change)
    assert list(session.project.member_design) == list(range(27, 47))


def test_an_edit_does_not_ask_for_the_lengths_of_a_project_it_is_changing():
    # They are kept by project: worked out in the middle of an edit, they would be out of date.
    session = ProjectSession(footbridge())
    for text, length in (("5", "5.00"), ("6", "6.00"), ("", "33.00")):
        edit = tables.set_cell(MEMBER_DESIGN, session.project, 30,
                               MEMBER_DESIGN.column("length_z"), text)
        session.edit(edit.label, edit.change)
        assert shown(MEMBER_DESIGN, session.project, 30)["length_z"] == length
    plan = tables.plan_paste(MEMBER_DESIGN, session.project, [30, 31], [(0, 5, "7"), (1, 5, "8")])
    session.edit(plan.label, plan.change)
    assert [shown(MEMBER_DESIGN, session.project, mid)["length_z"] for mid in (30, 31)] == [
        "7.00", "8.00"]


def test_a_tube_has_no_length_for_lateral_torsional_buckling():
    project = footbridge()
    for column in ("length_lt", "moment_factor", "loads_at"):
        with pytest.raises(ValueError, match="Round tubes don't buckle this way."):
            typed(project, 30, column, "1")
        assert typed(project, 30, column, "–") is None
    assert MEMBER_DESIGN.row(project, 30)["length_lt"].refuses
    # What was typed while it was a beam is kept, for when it is one again.
    beam = typed(project, 101, "length_lt", "2")
    member = beam.members[101]
    beam.update_member(101, 101, replace(member, section="CHS 168.3x8"))
    tube = typed(beam, 101, "k_y", "0.8")
    assert tube.member_design[101] == MemberDesign(k_y=0.8, length_lt=2.0)
    rows = tables.update_row(MEMBER_DESIGN, tube, 101, {"k_z": "0.7"})
    rows.change(tube)
    assert tube.member_design[101] == MemberDesign(k_y=0.8, k_z=0.7, length_lt=2.0)


@pytest.mark.parametrize("section, words", [
    (("pipe", dict(d=0.1, t=0.005)), "Round tubes"), (("box", dict(h=0.1, b=0.1, t=0.005)),
                                                      "Square tubes"),
    (("circle", dict(d=0.05)), "Round bars"), (("rectangle", dict(b=0.05, h=0.05)),
                                               "Square bars")])
def test_the_sections_that_do_not_turn_over(section, words):
    project = Project()
    project.add_material("Steel", MaterialDef(210e9, 0.3))
    project.add_section("S", SectionDef(*section))
    project.add_node(1, (0, 0, 0))
    project.add_node(2, (4, 0, 0))
    project.add_member(1, MemberDef(1, 2, "S", "Steel"))
    assert MEMBER_DESIGN.row(project, 1)["length_lt"].refuses == (
        f"{words} don't buckle this way.")


def test_the_moment_factor_and_where_the_loads_act():
    project = footbridge()
    project = typed(project, 101, "moment_factor", "1.13")
    project = typed(project, 101, "loads_at", "Shear centre")
    assert project.member_design[101] == MemberDesign(moment_factor=1.13, loads_at="centre")
    cells = shown(MEMBER_DESIGN, project, 101)
    assert (cells["moment_factor"], cells["loads_at"]) == ("1.13", "Shear centre")
    assert MEMBER_DESIGN.column("loads_at").choices(project) == ["Top flange", "Shear centre",
                                                                 "Bottom flange"]
    assert typed(project, 101, "loads_at", "").member_design[101] == MemberDesign(
        moment_factor=1.13)
    with pytest.raises(ProjectError, match="The moment factor must be greater than zero."):
        typed(project, 101, "moment_factor", "0")


def test_pasting_lengths():
    project = footbridge()
    keys = MEMBER_DESIGN.keys(project)

    def pasted(cells):
        edit = tables.plan_paste(MEMBER_DESIGN, project, keys, cells)
        if edit is None:
            return None, ""
        session = ProjectSession(project)
        session.edit(edit.label, edit.change)
        return session.project.member_design, edit.message

    # A row copied from here and pasted back on itself leaves Flexus's values its own.
    columns = MEMBER_DESIGN.shown_columns(project)
    row = MEMBER_DESIGN.row(project, 30)
    text = [tables.copy_text(c, row[c.key]) for c in columns]
    at = keys.index(30)
    assert pasted([(at, c, cell) for c, cell in enumerate(text)])[0] in (None, {})
    # On another, what differs is typed.
    made, message = pasted([(keys.index(101), c, cell) for c, cell in enumerate(text[:8])])
    assert made == {101: MemberDesign(length_z=33.0)}
    assert "Member, Section, L/i about y and L/i about z are worked out" in message
    made, _ = pasted([(at, 5, "4.72"), (at + 1, 5, "4.79"), (at + 2, 5, "")])
    assert made == {30: MemberDesign(length_z=4.72), 31: MemberDesign(length_z=4.79)}
    with pytest.raises(tables.CellError, match="Row 30, .*Round tubes don't buckle this way."):
        pasted([(at, 8, "3")])
    with pytest.raises(tables.CellError, match="Row 132: Every member has its row here."):
        pasted([(len(keys), 2, "3")])


def test_the_whole_table_is_read_at_once():
    project = footbridge()
    keys = MEMBER_DESIGN.keys(project)
    assert MEMBER_DESIGN.rows(project, keys) == [MEMBER_DESIGN.row(project, k) for k in keys]
    heads, rows = tables.export_texts(MEMBER_DESIGN, project, [30, 101])
    assert heads[2:4] == ["Length about y (m)", "k about y"]
    assert rows[0][:8] == ["30", "CHS 168.3x8", "3", "1", "53", "33", "1", "582"]
    assert rows[1][8:] == ["3", "auto", "Top flange"]


# ---- materials ---------------------------------------------------------------------------------

def of_grade(grade="S355", strengths=()):
    """The footbridge with its material of ``grade``, which IPE 300 (10.7 mm) decides."""
    project = footbridge()
    name = next(iter(project.materials))
    material = project.materials[name]
    project.update_material(name, name, MaterialDef(material.E, material.nu, material.rho, grade,
                                                    strengths))
    return project, name


def strengths_of(project, name):
    cells = shown(MATERIALS, project, name)
    return cells["grade"], cells["fy"], cells["fu"]


def test_a_materials_grade_gives_its_strengths():
    project, name = of_grade()
    assert strengths_of(project, name) == ("S355", "355", "490")
    row = MATERIALS.row(project, name)
    assert row["fy"] == Auto(355e6) and row["fu"] == Auto(490e6)
    # Another grade, however it is written, and none
    other = typed(project, name, "grade", "s275 jr", MATERIALS)
    assert strengths_of(other, name) == ("S275", "275", "430")
    assert other.materials[name].E == project.materials[name].E
    assert strengths_of(typed(project, name, "grade", "", MATERIALS), name) == ("", "", "")
    with pytest.raises(ProjectError, match="There is no steel grade called 'S999' here."):
        typed(project, name, "grade", "S999", MATERIALS)
    assert MATERIALS.column("grade").choices(project)[:3] == ["S235", "S275", "S355"]
    units.use("US · kip, ft")
    assert strengths_of(project, name)[1] == "51.49"  # ksi


def test_strengths_typed_take_the_place_of_the_grades():
    project, name = of_grade()
    own = typed(project, name, "fy", "345", MATERIALS)
    assert own.materials[name].strengths == ((None, 345e6, 490e6),)
    assert own.materials[name].grade == "S355"  # which its buckling curve goes by
    assert MATERIALS.row(own, name)["fy"] == 345e6
    both = typed(own, name, "fu", "470", MATERIALS)
    assert strengths_of(both, name) == ("S355", "345", "470")
    for column in ("fy", "fu"):  # cleared, they are the grade's again
        assert typed(both, name, column, "", MATERIALS).materials[name].strengths == ()
    # Another grade has its own.
    assert typed(both, name, "grade", "S235", MATERIALS).materials[name].strengths == ()

    project, name = of_grade("")
    assert strengths_of(project, name) == ("", "", "")
    own = typed(project, name, "fy", "300", MATERIALS)
    assert own.materials[name].strengths == ((None, 300e6, None),)
    assert strengths_of(own, name) == ("", "300", "")
    own = typed(own, name, "fu", "400", MATERIALS)
    assert own.materials[name].strengths == ((None, 300e6, 400e6),)
    assert typed(own, name, "fu", "", MATERIALS).materials[name].strengths == (
        (None, 300e6, None),)
    assert typed(own, name, "fy", "", MATERIALS).materials[name].strengths == ()
    with pytest.raises(ProjectError, match="fu can't be less than the yield"):
        typed(own, name, "fu", "200", MATERIALS)


def test_strengths_by_thickness_are_changed_in_properties():
    project, name = of_grade("S355", ((0.008, 360e6, 500e6), (0.016, 340e6, 480e6)))
    assert strengths_of(project, name) == ("S355", "340", "480")  # the flange of IPE 300
    with pytest.raises(ValueError, match="typed by thickness. Change them in Properties."):
        typed(project, name, "fy", "355", MATERIALS)
    # The rest can be changed, and they are kept.
    changed = typed(project, name, "nu", "0.29", MATERIALS)
    assert changed.materials[name].strengths == project.materials[name].strengths
    # None is for parts as thick as these.
    project, name = of_grade("S355", ((0.008, 360e6, 500e6),))
    assert strengths_of(project, name) == ("S355", "–", "–")
    assert MATERIALS.row(project, name)["fy"].look


def test_a_new_material_of_a_grade_is_filled_in():
    project = Project()
    edit = tables.add_row(MATERIALS, project, {"grade": "S355"})
    assert edit.message == "Added material S355."
    assert edit.change(project) == "S355"
    assert project.materials["S355"] == MaterialDef(210e9, 0.3, 7850.0, "S355")
    tables.add_row(MATERIALS, project, {"name": "Beams", "grade": "A992"}).change(project)
    assert project.materials["Beams"].E == pytest.approx(199.948e9, rel=1e-4)
    tables.add_row(MATERIALS, project, {"name": "Own", "E": "205", "grade": "S275",
                                        "fy": "270"}).change(project)
    own = project.materials["Own"]
    assert (own.E, own.grade, own.strengths) == (205e9, "S275", ((None, 270e6, 430e6),))
    with pytest.raises(ValueError, match="Young's modulus E is required."):
        tables.add_row(MATERIALS, project, {"name": "None"})


def test_pasting_materials():
    project, name = of_grade("S235")
    project.add_material("Tubes", MaterialDef(210e9, 0.3, 7850.0, "S355H"))
    keys = MATERIALS.keys(project)
    # A block of the first four columns, as before there were grades
    edit = tables.plan_paste(MATERIALS, project, keys, [
        (2, 0, "New"), (2, 1, "200"), (2, 2, "0.3"), (2, 3, "7850")])
    edit.change(project)
    assert project.materials["New"] == MaterialDef(200e9, 0.3, 7850.0)
    # A whole row, copied from one to another: the strengths are the grade's still.
    row = MATERIALS.row(project, "Tubes")
    cells = [(0, c, tables.copy_text(column, row[column.key]))
             for c, column in enumerate(MATERIALS.columns) if column.key != "name"]
    tables.plan_paste(MATERIALS, project, keys, cells).change(project)
    assert project.materials[name] == MaterialDef(210e9, 0.3, 7850.0, "S355H")
    # Strengths other than those that the row shows for its grade are typed ones, even where the
    # grade has them for thicker parts.
    tables.plan_paste(MATERIALS, project, keys, [
        (0, 4, "S355H"), (0, 5, "335"), (0, 6, "490")]).change(project)
    assert project.materials[name].strengths == ((None, 335e6, 490e6),)


def test_pasting_back_the_strength_that_a_thick_part_has_leaves_it_the_grade_s():
    project = Project()
    project.add_material("Steel", MaterialDef(210e9, 0.3, 7850.0, "S355"))
    project.add_section("Plate", SectionDef("rectangle", {"b": 0.3, "h": 0.05}))
    for nid in (1, 2):
        project.add_node(nid, (3.0 * nid, 0.0, 0.0))
    project.add_member(1, MemberDef(1, 2, "Plate", "Steel"))
    assert shown(MATERIALS, project, "Steel")["fy"] == "335"
    row, keys = MATERIALS.row(project, "Steel"), MATERIALS.keys(project)
    cells = [(0, c, tables.copy_text(column, row[column.key]))
             for c, column in enumerate(MATERIALS.columns) if column.key != "name"]
    edit = tables.plan_paste(MATERIALS, project, keys, cells)
    if edit is not None:
        edit.change(project)
    assert project.materials["Steel"] == MaterialDef(210e9, 0.3, 7850.0, "S355")


# ---- how a section is made -----------------------------------------------------------------------

def test_how_a_section_is_made_is_a_field_of_the_shapes_it_matters_for():
    project = Project()
    for name in ("CHS 168.3x8", "IPE 300", "UPN 200"):
        found = catalogues.lookup(name)
        project.add_section(name, SectionDef(found.shape, dict(found.params), found.size))

    def made(name):
        fields = {c.key: c for c in SECTIONS.form_columns(SECTIONS.row(project, name))}
        return fields["made"].show(SECTIONS.row(project, name)["made"])

    assert made("CHS 168.3x8") == "Hot finished, EN 10210" and made("IPE 300") == "Rolled"
    with pytest.raises(KeyError):
        made("UPN 200")
    tables.update_row(SECTIONS, project, "CHS 168.3x8", {"made": "cold"}).change(project)
    tube = project.sections["CHS 168.3x8"]
    assert (tube.made, tube.size) == ("cold", "CHS 168.3x8")
    assert made("CHS 168.3x8") == "Cold formed, EN 10219"
    # A new size keeps it, and cleared it goes back.
    tables.update_row(SECTIONS, project, "CHS 168.3x8", {"t": "10"}).change(project)
    assert project.sections["CHS 168.3x8"].made is None  # what a typed tube is taken for
    tables.update_row(SECTIONS, project, "IPE 300", {"made": "Welded from plates"}
                      ).change(project)
    assert project.sections["IPE 300"].made == "welded"
    tables.update_row(SECTIONS, project, "IPE 300", {"made": ""}).change(project)
    assert project.sections["IPE 300"].made is None


# ---- the design code --------------------------------------------------------------------------

def test_the_design_code_is_one_row():
    project = Project()
    assert DESIGN.keys(project) == [tables.DESIGN_KEY]
    assert shown(DESIGN, project, tables.DESIGN_KEY) == {
        "code": "None", "gamma_m0": "1", "gamma_m1": "1", "gamma_m2": "1.25",
        "lateral": "General case, 6.3.2.2", "interaction": "Annex B"}
    edit = tables.update_row(DESIGN, project, tables.DESIGN_KEY, {
        "code": "EN 1993-1-1:2005", "gamma_m1": "1.1", "interaction": "annex a"})
    assert (edit.label, edit.message) == ("Change the design settings",
                                          "Updated the design settings.")
    edit.change(project)
    assert project.design == Design("en-1993", gamma_m1=1.1, interaction="A")
    # What AISC 360 fixes isn't asked for, and what was chosen for EN 1993 is kept.
    fields = DESIGN.form_columns({**DESIGN.row(project, "design"), "code": "aisc-lrfd"})
    assert [c.key for c in fields] == ["code"]
    tables.set_cell(DESIGN, project, "design", DESIGN.column("code"), "AISC 360-22, LRFD"
                    ).change(project)
    assert project.design == Design("aisc-lrfd", gamma_m1=1.1, interaction="A")
    # A factor cleared is the one that EN 1993-1-1 recommends.
    tables.set_cell(DESIGN, project, "design", DESIGN.column("gamma_m1"), "").change(project)
    assert project.design.gamma_m1 == 1.0
    with pytest.raises(ProjectError, match="γM0 must be from 0.5 to 3."):
        tables.set_cell(DESIGN, project, "design", DESIGN.column("gamma_m0"), "9").change(project)
    with pytest.raises(ValueError, match="The design code must be None, EN 1993-1-1:2005, "):
        DESIGN.column("code").parse("BS 5950")

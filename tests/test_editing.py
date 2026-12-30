"""flexus.app.editing and what U8 adds under it: the fields of what is selected as the specs
(flexus.app.tables) read them, what committing one does, several things at once, the New forms
and Delete, with no UI toolkit. The window's own behaviour is
tests/gui_qt/test_editing_window.py."""

import time

import pytest

from flexus.app import browser, editing, inspector, templates
from flexus.app.session import ProjectSession
from flexus.app.studies import StudyRuns
from flexus.core.model.project import (Combination, LoadCase, MaterialDef, MemberDef,
                                       MemberLoad, NodeLoad, Project, ProjectError, SectionDef,
                                       StudyLoads)
from test_load_cases import frame, with_combinations


@pytest.fixture
def portal():
    return templates.portal_frame()


def made(project, edit):
    """Make ``edit`` as a session does, on a copy: the project afterwards, and the result."""
    session = ProjectSession(project)
    result = session.edit(edit.label, edit.change)
    return session.project, result


def line_of(doc, label):
    return next(line for line in doc.sections[0].lines if line.label == label)


def doc_of(project, selection, editable=True):
    project.ensure_studies()
    studies = StudyRuns().studies(project, {})
    return inspector.build(selection, project, {}, studies, next(iter(project.studies)), None,
                           editable)


# ---- what a selection stands for ---------------------------------------------------------------

def test_a_selection_stands_for_its_rows_of_the_tables(portal):
    assert editing.rows_of(("node", 1), portal) == {"nodes": (1,), "supports": (1,)}
    assert editing.rows_of(("node", 2), portal) == {"nodes": (2,)}
    assert editing.rows_of(("member", 2), portal) == {"members": (2,), "member_design": (2,)}
    assert editing.rows_of(("node_load", (1, 2)), portal) == {"node_loads": ((1, 2),)}
    assert editing.rows_of(("member_load", (1, 2)), portal) == {"member_loads": ((1, 2),)}
    assert editing.rows_of(("section", "IPE 300"), portal) == {"sections": ("IPE 300",)}
    assert editing.rows_of(("many", (("member", 1), ("member", 3))), portal) == {
        "members": (1, 3), "member_design": (1, 3)}
    assert editing.rows_of(("design", None), portal) == {"design": ("design",)}
    assert editing.rows_of(("many", (("node", 1), ("node", 2))), portal) == {"nodes": (1, 2)}
    assert editing.rows_of(("many", (("node", 1), ("member", 2))), portal) == {}  # mixed kinds
    assert editing.rows_of(("self_weight", None), portal) == {}
    assert editing.rows_of(None, portal) == {}


def test_a_load_row_of_the_browser_selects_the_load_and_marks_its_node_or_member(portal):
    from flexus.app import browser as listing

    rows = {row.key: row for row in listing.model_rows(portal)[5].children}
    assert listing.row_selection(rows[("load", 1, (1, 2))]) == ("node_load", (1, 2))
    assert listing.row_selection(rows[("load", 2, (1, 2))]) == ("member_load", (1, 2))
    assert listing.row_selection(rows[("load", 0, (1, 0))]) == ("self_weight", None)
    assert listing.highlight_of(("node_load", (1, 2)), portal) == ("node", 2)
    assert listing.highlight_of(("member_load", (1, 2)), portal) == ("member", 2)
    assert listing.exists(("node_load", (1, 2)), portal)
    assert not listing.exists(("node_load", (1, 3)), portal)
    assert not listing.exists(("node_load", (9, 2)), portal)  # a load case that is gone
    assert listing.selected_text(("member_load", (1, 2)), portal) == "1 member selected"
    assert listing.head_of(("node_load", (1, 2)), portal)[1:] == ("Node 2", "Point load")
    assert listing.base(("node_load", (1, 2))) == ("node", 2)


# ---- the fields ---------------------------------------------------------------------------------

def test_numbers_of_several_things_that_differ_show_nothing_and_those_alike_show_theirs(portal):
    doc = doc_of(portal, ("many", (("node", 2), ("node", 3))))
    position = line_of(doc, "Position")
    assert position.values == ("", "0", "4")  # x differs, y and z are alike
    assert [c.mixed for c in position.controls] == [True, False, False]
    doc = doc_of(portal, ("many", (("member", 1), ("member", 3))))
    assert line_of(doc, "Section").values == ("HEB 200",) and line_of(doc, "Roll").values == ("0",)


def test_a_member_has_a_choice_for_each_of_its_parts_and_numbers_for_its_nodes_and_roll(portal):
    section = editing.control(portal, ("member", 2), "members.section")
    assert (section.kind, section.text, section.choices) == (
        "choice", "IPE 300", (("HEB 200", "HEB 200"), ("IPE 300", "IPE 300")))
    releases = editing.control(portal, ("member", 2), "members.releases")
    assert releases.text == "none" and [c[0] for c in releases.choices] == [
        "none", "start", "end", "both ends"]
    assert editing.control(portal, ("member", 2), "members.start") == editing.Control(
        "members.start", "2", "number")
    assert editing.control(portal, ("member", 2), "members.roll").text == "0"
    assert editing.control(portal, ("member", 2), "members.shear").kind == "check"
    assert editing.control(portal, ("member", 2), "members.nothing") is None
    assert editing.control(portal, ("member", 2), "nodes.x") is None


def test_numbers_start_with_every_figure_the_value_is_kept_with(portal):
    portal.nodes[2] = (0.123456789012, 0.0, 4.0)
    assert editing.control(portal, ("node", 2), "nodes.x").text == "0.123456789"
    doc = doc_of(portal, ("node", 2))
    assert line_of(doc, "Position").values[0] == "0.1235"  # the row says it in 4 figures


def test_a_node_with_a_support_has_its_kind_and_what_it_holds(portal):
    doc = doc_of(portal, ("node", 1))
    assert [c.key for c in line_of(doc, "Position").controls] == [
        "nodes.x", "nodes.y", "nodes.z"]
    assert line_of(doc, "Support").values == ("Fixed",)
    holds = line_of(doc, "Holds")
    assert holds.kind == "ticks" and [c.text for c in holds.controls] == ["1"] * 6
    assert [line.label for line in doc_of(portal, ("node", 2)).sections[0].lines] == [
        "Position", "Load", "Members"]
    member = doc_of(portal, ("member", 2))
    assert line_of(member, "Roll").unit == "°" and line_of(member, "Nodes").values == ("2", "3")
    assert line_of(member, "Shear").kind == "ticks"


def test_a_point_load_and_a_member_load_have_the_components_and_the_axes(portal):
    doc = doc_of(portal, ("node_load", (1, 2)))
    assert [line.label for line in doc.sections[0].lines] == ["Load", "Force", "Moment"]
    assert line_of(doc, "Force").values == ("10", "0", "0") and line_of(doc, "Force").unit == "kN"
    assert line_of(doc, "Moment").unit == "kN·m"
    assert line_of(doc, "Load").values[0].startswith("Fx 10")
    doc = doc_of(portal, ("member_load", (1, 2)))
    assert line_of(doc, "Load").values == ("0", "0", "−15") and line_of(doc, "Load").unit == "kN/m"
    assert line_of(doc, "Axes").values == ("Global (X, Y, Z)",)
    axes = line_of(doc, "Axes").controls[0]
    assert [c[0] for c in axes.choices] == ["Global (X, Y, Z)", "Member (x, y, z)"]


def test_a_section_shows_the_size_fields_of_its_shape_and_a_material_its_grade(portal):
    portal.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    doc = doc_of(portal, ("section", "Box"))
    assert [line.label for line in doc.sections[0].lines] == [
        "Name", "Shape", "Width b", "Depth h", "Used by", "Members"]
    assert line_of(doc, "Width b").values == ("100",) and line_of(doc, "Width b").unit == "mm"
    portal.add_section("Typed", SectionDef("general", {"A": 1e-3, "Iy": 2e-6, "Iz": 1e-6,
                                                       "J": 5e-7}))
    general = doc_of(portal, ("section", "Typed"))
    assert [line.label for line in general.sections[0].lines][:8] == [
        "Name", "Shape", "Area A", "Iy", "Iz", "J", "cy", "cz"]
    # IPE 300, from the catalogue: its designation, then its sizes, the optional ones blank
    rolled = doc_of(portal, ("section", "IPE 300"))
    assert [line.label for line in rolled.sections[0].lines][:12] == [
        "Name", "Shape", "Size", "Depth h", "Flange b", "Web tw", "Flange tf", "Root r",
        "Bottom b2", "Bottom tf2", "Slope", "Toe r2"]
    assert line_of(rolled, "Size").values == ("IPE 300",)
    assert line_of(rolled, "Flange tf").values == ("10.7",)
    assert line_of(rolled, "Slope").unit == "%" and line_of(rolled, "Slope").values == ("",)
    doc = doc_of(portal, ("material", "Steel"))
    assert [line.label for line in doc.sections[0].lines] == [
        "Name", "Grade", "E", "ν", "Density", "Used by"]
    assert line_of(doc, "E").values == ("200",) and line_of(doc, "E").unit == "GPa"
    grade = line_of(doc, "Grade").controls[0]
    assert grade.text == "None"
    offered = [c[0] for c in grade.choices]
    assert offered[0] == "S235" and "A992" in offered
    others = list(editing.SPECS["materials"].presets(portal))
    assert "Concrete" in others and offered[-len(others):] == others  # after the steels


def test_read_only_when_an_analysis_runs_it_is_the_row_u4_listed(portal):
    doc = doc_of(portal, ("member", 2), editable=False)
    assert all(not line.controls for line in doc.sections[0].lines)
    assert [line.kind for line in doc.sections[0].lines][:2] == ["box", "box"]
    assert line_of(doc, "Nodes").values == ("2 to 3",)


# ---- committing one --------------------------------------------------------------------------

def test_a_choice_commits_as_the_tk_table_does(portal):
    edit = editing.commit(portal, ("member", 2), "members.section", "HEB 200")
    assert (edit.label, edit.message) == ("Change member 2", "Updated member 2.")
    project, key = made(portal, edit)
    assert project.members[2].section == "HEB 200" and key == 2
    assert portal.members[2].section == "IPE 300"  # the project it came from, as it was


def test_text_typed_back_as_it_was_changes_nothing(portal):
    assert editing.commit(portal, ("member", 2), "members.section", "IPE 300") is None
    assert editing.commit(portal, ("node", 2), "nodes.x", "0") is None
    assert editing.commit(portal, ("node", 2), "nodes.x", " 0.0 ") is None
    assert editing.commit(portal, ("member", 2), "members.releases", "none") is None


@pytest.mark.parametrize(("selection", "key", "text", "message"), [
    (("node", 2), "nodes.x", "abc", "X must be a number, not 'abc'."),
    (("node", 2), "nodes.z", "", "Z is required."),
    (("member", 2), "members.roll", "turn", "The roll angle must be a number, not 'turn'."),
    (("node_load", (1, 2)), "node_loads.fx", "ten", "Fx must be a number, not 'ten'."),
    (("material", "Steel"), "materials.E", "-1", None),
])
def test_text_that_cannot_be_read_is_refused_with_the_tk_apps_words(
        portal, selection, key, text, message):
    try:
        edit = editing.commit(portal, selection, key, text)
        made(portal, edit)  # the project refuses it as it is made
    except ValueError as exc:
        if message:
            assert str(exc) == message
    else:
        pytest.fail("nothing refused it")


def test_the_project_refuses_what_it_checks(portal):
    edit = editing.commit(portal, ("node", 2), "nodes.z", "0")  # node 1 is at the origin
    with pytest.raises(ProjectError, match="Node 1 is already at that position"):
        made(portal, edit)
    edit = editing.commit(portal, ("member", 2), "members.start", "3")
    with pytest.raises(ProjectError, match="A member needs two different nodes"):
        made(portal, edit)
    edit = editing.commit(portal, ("member", 2), "members.end", "9")
    with pytest.raises(ProjectError, match="Node 9 doesn't exist"):
        made(portal, edit)


def test_a_support_kind_and_each_direction_commit(portal):
    edit = editing.commit(portal, ("node", 1), "supports.type", "Pinned")
    project, _ = made(portal, edit)
    assert set(project.supports[1]) == {"ux", "uy", "uz"} and edit.message == "Updated support 1."
    edit = editing.commit(portal, ("node", 1), "supports.rz", "0")
    project, _ = made(portal, edit)
    assert "rz" not in project.supports[1] and "rx" in project.supports[1]


def test_another_material_fills_in_a_materials_values_but_not_its_name(portal):
    edit = editing.commit(portal, ("material", "Steel"), "materials.grade", "Concrete")
    project, _ = made(portal, edit)
    material = project.materials["Steel"]
    assert (material.E, material.nu, material.rho, material.grade) == (30e9, 0.2, 2400.0, "")


def test_a_sections_shape_change_is_refused_until_its_sizes_are_given(portal):
    portal.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    with pytest.raises(ValueError, match="Diameter d is required"):
        editing.commit(portal, ("section", "Box"), "sections.shape", "circle")
    edit = editing.commit(portal, ("section", "Box"), "sections.h", "300")
    project, _ = made(portal, edit)
    assert project.sections["Box"].params["h"] == 0.3


def test_a_name_that_is_changed_follows_the_members_that_use_it(portal):
    edit = editing.commit(portal, ("section", "IPE 300"), "sections.name", "IPE 330")
    project, key = made(portal, edit)
    assert key == "IPE 330" and project.members[2].section == "IPE 330"
    assert edit.message == "Updated section IPE 330."


def test_a_load_commits_in_display_units(portal):
    edit = editing.commit(portal, ("node_load", (1, 2)), "node_loads.fz", "-2.5")
    project, _ = made(portal, edit)
    assert project.node_loads[2].fz == -2500.0 and project.node_loads[2].fx == 10e3
    edit = editing.commit(portal, ("member_load", (1, 2)), "member_loads.axes", "Member (x, y, z)")
    project, _ = made(portal, edit)
    assert project.member_loads[2].axes == "local"


# ---- several at once --------------------------------------------------------------------------

def test_several_members_show_the_value_they_share_or_are_mixed(portal):
    many = ("many", (("member", 1), ("member", 3)))
    assert editing.control(portal, many, "members.section").text == "HEB 200"
    mixed = editing.control(portal, ("many", (("member", 1), ("member", 2))), "members.section")
    assert mixed.mixed and mixed.text == ""
    doc = doc_of(portal, ("many", (("member", 1), ("member", 2))))
    assert line_of(doc, "Section").values == ("",) and line_of(doc, "Section").controls[0].mixed
    assert not line_of(doc, "Material").controls[0].mixed


def test_a_mixed_tick_starts_unticked_and_a_choice_of_several_reads_every_choice(portal):
    portal.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    portal.members[1].section = portal.members[2].section = "Box"
    portal.members[1].shear = True
    mixed = editing.control(portal, ("many", (("member", 1), ("member", 2))), "members.shear")
    assert mixed.mixed and mixed.text == ""
    for key in ("members.releases", "members.section", "members.material",
                "member_loads.axes", "supports.type", "materials.grade"):
        selection = ("member_load", (1, 2)) if key.startswith("member_loads") else (
            ("node", 1) if key.startswith("supports") else (
                ("material", "Steel") if key.startswith("materials") else ("member", 2)))
        for shown, read in editing.control(portal, selection, key).choices:
            edit = editing.commit(portal, selection, key, read)  # each, as the menu gives it
            if edit is not None:
                project, _ = made(portal, edit)
                assert project is not None, (key, shown, read)
    edit = editing.commit(portal, ("member", 2), "members.releases", "both")
    project, _ = made(portal, edit)
    assert project.members[2].releases == "both"
    assert editing.control(project, ("member", 2), "members.releases").text == "both ends"


def test_a_field_of_several_is_set_on_all_in_one_edit(portal):
    many = ("many", (("member", 1), ("member", 2), ("member", 3)))
    edit = editing.commit(portal, many, "members.section", "HEB 200")
    # Only member 2 reads otherwise: the message counts what changes, not what was selected.
    assert (edit.label, edit.message) == ("Change member 2", "Updated member 2.")
    roll = editing.commit(portal, many, "members.roll", "15")
    assert (roll.label, roll.message) == ("Change 3 members", "Updated 3 members.")
    project, _ = made(portal, edit)
    assert {m.section for m in project.members.values()} == {"HEB 200"}
    assert editing.commit(project, many, "members.section", "HEB 200") is None  # all as it says


def test_several_with_one_that_the_project_refuses_change_none(portal):
    many = ("many", (("member", 1), ("member", 2)))
    edit = editing.commit(portal, many, "members.end", "1")  # member 1 would join node 1 to 1
    with pytest.raises(ProjectError):
        made(portal, edit)
    assert portal.members[2].end == 3


def test_several_nodes_move_together(portal):
    many = ("many", (("node", 2), ("node", 3)))
    edit = editing.commit(portal, many, "nodes.y", "1.5")
    project, _ = made(portal, edit)
    assert project.nodes[2][1] == project.nodes[3][1] == 1.5


# ---- the New forms -----------------------------------------------------------------------------

def test_each_new_form_starts_as_the_spec_starts_a_row(portal):
    texts = {kind: editing.new_form(kind, portal).texts for kind in editing.FORM_KINDS}
    assert texts["node"] == {"id": "5", "x": "0", "y": "0", "z": "0"}
    assert texts["member"]["id"] == "4" and texts["member"]["section"] == "HEB 200"
    assert texts["section"] == {"name": "", "shape": "Rectangle (solid)", "b": "", "h": ""}
    assert texts["material"]["nu"] == "0.3" and texts["material"]["name"] == ""
    assert texts["support"]["node"] == "2" and texts["support"]["ux"] is True
    assert texts["node_load"]["node"] == "4" and texts["node_load"]["fx"] == ""
    assert texts["member_load"]["member"] == "1" and texts["member_load"]["axes"] == (
        "Global (X, Y, Z)")


def test_a_new_form_takes_its_defaults_from_what_is_selected(portal):
    form = editing.new_form("member", portal, ("many", (("node", 3), ("node", 1))))
    assert (form.texts["start"], form.texts["end"]) == ("3", "1")
    form = editing.new_form("member", portal, ("node", 2))
    assert (form.texts["start"], form.texts["end"]) == ("2", "3")  # the next node, not itself
    assert editing.new_form("support", portal, ("node", 3)).texts["node"] == "3"
    assert editing.new_form("support", portal, ("node_load", (1, 2))).texts["node"] == "2"
    assert editing.new_form("node_load", portal, ("node", 1)).texts["node"] == "1"
    assert editing.new_form("member_load", portal, ("member", 3)).texts["member"] == "3"
    assert editing.new_form("member_load", portal, ("member_load", (1, 2))).texts["member"] == "2"
    assert editing.new_form("node", portal, ("node", 3)).texts["id"] == "5"


def test_a_form_adds_one_part_and_the_edit_says_what_it_added(portal):
    form = editing.new_form("node", portal)
    form = editing.refill(form, portal, "nodes.x", "3")
    form = editing.refill(form, portal, "nodes.z", "9")
    edit = editing.add(portal, form)
    project, key = made(portal, edit)
    assert key == 5 and project.nodes[5] == (3.0, 0.0, 9.0)
    assert (edit.label, edit.message) == ("Add node 5", "Added node 5.")
    assert editing.selection_of("node", 5) == ("node", 5)
    assert editing.selection_of("support", 5) == ("node", 5)
    assert editing.selection_of("node_load", (1, 5)) == ("node_load", (1, 5))


def test_a_form_the_project_or_the_spec_refuses_says_which_field(portal):
    form = editing.refill(editing.new_form("node", portal), portal, "nodes.x", "abc")
    with pytest.raises(ValueError) as caught:
        editing.add(portal, form)
    assert editing.locate_error(form, portal, str(caught.value)) == "x"
    form = editing.new_form("node", portal)  # at the origin, where node 1 is
    with pytest.raises(ProjectError) as caught:
        made(portal, editing.add(portal, form))
    assert editing.locate_error(form, portal, str(caught.value)) == "x"
    form = editing.refill(editing.new_form("member", portal), portal, "members.end", "9")
    with pytest.raises(ProjectError) as caught:
        made(portal, editing.add(portal, form))
    assert editing.locate_error(form, portal, str(caught.value)) == "end"
    form = editing.new_form("member", portal, ("many", (("node", 1), ("node", 2))))
    form = editing.refill(form, portal, "members.start", "7")
    with pytest.raises(ProjectError) as caught:
        made(portal, editing.add(portal, form))
    assert editing.locate_error(form, portal, str(caught.value)) == "start"
    assert editing.locate_error(form, portal, "Something about the whole.") is None


def test_a_sections_form_follows_its_shape_and_a_materials_its_grade(portal):
    form = editing.refill(editing.new_form("section", portal), portal, "sections.name", "Rod")
    form = editing.refill(form, portal, "sections.shape", "circle")
    assert form.texts == {"name": "Rod", "shape": "circle", "d": ""}
    assert [row.label for row in editing.form_rows(form)] == ["Name", "Shape", "Diameter d"]
    form = editing.refill(form, portal, "sections.d", "20")
    project, key = made(portal, editing.add(portal, form))
    assert project.sections["Rod"].params == {"d": 0.02} and key == "Rod"
    form = editing.refill(editing.new_form("material", portal), portal, "materials.grade",
                          "Concrete")
    assert form.texts["name"] == "Concrete" and form.texts["E"] == "30"
    assert form.texts["grade"] == ""  # it is no steel, so it has no strengths to check with
    project, key = made(portal, editing.add(portal, form))
    assert project.materials["Concrete"].E == 30e9


def test_a_supports_form_holds_what_its_kind_says(portal):
    form = editing.refill(editing.new_form("support", portal), portal, "supports.type",
                          "Roller (Z)")
    assert [form.texts[d] for d in editing.DOF_NAMES] == [False, False, True, False, False,
                                                          False]
    assert editing.form_control(portal, form, "type").text == "Roller (Z)"
    assert editing.form_control(portal, editing.new_form("support", portal),
                                "type").text == "Fixed"
    project, _ = made(portal, editing.add(portal, form))
    assert project.supports[2] == ("uz",)


def test_the_forms_rows_are_the_parts_fields_in_the_order_the_mockups_style_them(portal):
    rows = {kind: [(r.label, r.keys, r.unit, r.kind)
                   for r in editing.form_rows(editing.new_form(kind, portal))]
            for kind in editing.FORM_KINDS}
    assert rows["node"] == [("Number", ("id",), "", "boxes"),
                            ("Position", ("x", "y", "z"), "m", "boxes")]
    assert rows["node_load"][1:] == [("Force", ("fx", "fy", "fz"), "kN", "boxes"),
                                     ("Moment", ("mx", "my", "mz"), "kN·m", "boxes")]
    assert rows["member_load"][1] == ("Load", ("wx", "wy", "wz"), "kN/m", "boxes")
    assert rows["support"][2] == ("Holds", editing.DOF_NAMES, "", "ticks")


# ---- Delete --------------------------------------------------------------------------------------

def test_deleting_a_node_asks_with_what_goes_with_it(portal):
    deletion = editing.deletion(portal, ("node", 2))
    assert (deletion.title, deletion.question) == (
        "Delete node", "Delete node 2, its 2 members and its load?")
    assert deletion.edit.message == "Deleted node 2, its 2 members and its load."
    project, _ = made(portal, deletion.edit)
    assert 2 not in project.nodes and set(project.members) == {3}
    assert 2 not in project.node_loads
    plain = editing.deletion(portal, ("node", 4))
    assert plain.question == "Delete node 4, its member and its support?"


def test_several_nodes_are_asked_about_with_their_members_supports_and_loads(portal):
    deletion = editing.deletion(portal, ("many", (("node", 1), ("node", 2))))
    assert deletion.question == (
        "Delete nodes 1 and 2, their 2 members, 1 support and 1 load?")
    deletion = editing.deletion(portal, ("many", (("node", 1), ("node", 4))))
    assert deletion.question == "Delete nodes 1 and 4, their 2 members and 2 supports?"
    assert deletion.edit.message == "Deleted nodes 1 and 4, their 2 members and 2 supports."


def test_the_question_names_a_nodes_members_by_count(portal):
    project = templates.portal_frame()
    project.add_node(9, (1.0, 0.0, 1.0))
    assert editing.deletion(project, ("node", 9)).question == "Delete node 9?"
    project.add_node(10, (2.0, 0.0, 1.0))
    project.add_member(4, MemberDef(9, 10, "HEB 200", "Steel"))
    project.add_member(5, MemberDef(9, 1, "HEB 200", "Steel"))
    assert editing.deletion(project, ("node", 9)).question == "Delete node 9 and its 2 members?"


def test_a_member_a_load_a_support_and_several_are_deleted_as_chosen(portal):
    assert editing.deletion(portal, ("member", 2)).question == "Delete member 2 and its load?"
    assert editing.deletion(portal, ("member", 2)).edit.message == (
        "Deleted member 2 and its load.")
    assert editing.deletion(portal, ("member", 1)).question == "Delete member 1?"
    deletion = editing.deletion(portal, ("member_load", (1, 2)))
    assert deletion.question == "Delete the load on member 2?"
    project, _ = made(portal, deletion.edit)
    assert 2 in project.members and 2 not in project.member_loads
    deletion = editing.deletion(portal, ("node", 1), ("support", 1))
    assert deletion.question == "Delete the support at node 1?"
    project, _ = made(portal, deletion.edit)
    assert 1 in project.nodes and 1 not in project.supports
    deletion = editing.deletion(portal, ("node", 2), ("load", 1, (1, 2)))
    project, _ = made(portal, deletion.edit)
    assert 2 in project.nodes and 2 not in project.node_loads
    deletion = editing.deletion(portal, ("many", (("member", 1), ("member", 3))))
    assert deletion.question == "Delete members 1 and 3?"
    assert deletion.edit.message == "Deleted members 1 and 3."
    project, _ = made(portal, deletion.edit)
    assert set(project.members) == {2}


def test_there_is_nothing_to_delete_in_what_is_not_a_part(portal):
    assert editing.deletion(portal, ("self_weight", None)) is None
    assert editing.deletion(portal, ("study", 1)) is None
    assert editing.deletion(portal, None) is None


def test_a_section_that_members_use_is_refused_by_the_project(portal):
    deletion = editing.deletion(portal, ("section", "IPE 300"))
    assert deletion.question == "Delete section IPE 300?"
    assert "IPE 300" in deletion.refusal  # said before anything is asked
    with pytest.raises(ProjectError):
        made(portal, deletion.edit)
    assert editing.deletion(portal, ("member", 1)).refusal == ""


# ---- several load cases ---------------------------------------------------------------------
# frame()'s: 1 Self-weight, 2 Floor 5 kN/m², with a load on member 2, and 3 Wind, at node 2.

def test_a_load_case_and_a_combination_are_edited_as_rows_of_their_tables():
    project = with_combinations()
    case, combination = ("load_case", 2), ("combination", 1)
    assert editing.rows_of(case, project) == {"load_cases": (2,)}
    assert editing.rows_of(combination, project) == {"combinations": (1,)}
    category = editing.control(project, case, "load_cases.category")
    assert category.text == "C: where people gather" and len(category.choices) == 7
    assert editing.control(project, combination, "combinations.factor3").text == "0.9"
    edit = editing.commit(project, case, "load_cases.name", "Crowd")
    assert (edit.label, edit.message) == (
        "Change load case Floor 5 kN/m²", "Updated load case Crowd.")
    after, _ = made(project, edit)
    assert [c.heading for c in editing.SPECS["combinations"].shown_columns(after)][3] == "Crowd (Q)"
    after, _ = made(project, editing.commit(project, combination, "combinations.factor3", "0"))
    assert after.combinations[1].factors == {1: 1.35, 2: 1.5}
    assert editing.commit(project, combination, "combinations.purpose", "Strength (ULS)") is None


def test_a_new_load_says_its_load_case_first_only_where_there_are_several(portal):
    assert [row.label for row in editing.form_rows(editing.new_form("node_load", portal))] == [
        "Node", "Force", "Moment"]
    project = frame()
    project.current_case = 3
    form = editing.new_form("node_load", project, ("member_load", (2, 2)))
    assert [row.label for row in editing.form_rows(form)] == [
        "Load case", "Node", "Force", "Moment"]
    control = editing.form_control(project, form, "case")
    assert (control.text, [text for text, _ in control.choices]) == (
        "Wind", ["Self-weight", "Floor 5 kN/m²", "Wind"])
    form = editing.refill(form, project, "node_loads.case", "Self-weight")
    form = editing.refill(form, project, "node_loads.fz", "-2")
    after, key = made(project, editing.add(project, form))
    assert key == (1, 4) and after.load_cases[1].node_loads == {4: NodeLoad(fz=-2e3)}
    # one selected at a load takes its node or member, whichever load case it is in
    assert editing.new_form("node_load", project, ("node_load", (3, 2))).texts["node"] == "2"
    assert editing.new_form("member_load", project, ("member_load", (2, 2))).texts["member"] == "2"


def labels(form, project):
    return [row.label for row in editing.form_rows(form, project)]


@pytest.mark.parametrize("kind", ["node_load", "member_load"])
def test_a_new_loads_form_goes_by_the_load_cases_that_there_are_now(portal, kind):
    """An undo or redo leaves the form open, over a project with other load cases."""
    several, where = frame(), kind.partition("_")[0]
    several.current_case = 3
    for project in (portal, several):
        for case in project.load_cases.values():
            getattr(case, f"{kind}s").clear()

    def added(form, project):
        for key, text in ((where, "2"), ({"node": "fz"}.get(where, "wz"), "-2")):
            form = editing.refill(form, project, f"{kind}s.{key}", text)
        after, (lid, number) = made(project, editing.add(project, form))
        assert number == 2 and getattr(after.load_cases[lid], f"{kind}s")[2] == {
            "node": NodeLoad(fz=-2e3), "member": MemberLoad(wz=-2e3)}[where]
        return lid

    # it was opened with several, and there is one: that isn't asked for, and the load goes in it
    form = editing.new_form(kind, several)
    assert form.texts["case"] == "Wind" and editing.refit(form, several) is form
    form = editing.refit(form, portal)
    assert labels(form, portal)[0] == where.title() and added(form, portal) == 1
    assert editing.refit(form, portal) is form
    # and there are several again: it is asked for, and starts at the current one
    form = editing.refit(form, several)
    assert labels(form, several)[:2] == ["Load case", where.title()]
    assert editing.form_control(several, form, "case").text == "Wind"
    assert added(form, several) == 3
    # one chosen stays, while it is there
    form = editing.refill(form, several, f"{kind}s.case", "Floor 5 kN/m²")
    assert editing.refit(form, several) is form and added(form, several) == 2
    several.delete_load_case(2)
    form = editing.refit(form, several)
    assert form.texts["case"] == "Wind" and added(form, several) == 3
    form = editing.new_form("node", portal)
    assert editing.refit(form, several) is form  # which has no load case to be in


def test_a_new_load_case_starts_as_a_live_one_and_is_the_current_one_once_added(portal):
    form = editing.new_form("load_case", portal)
    assert labels(form, portal) == ["Name", "Type", "Category", "Own weight"]
    assert [form.texts[key] for key in ("name", "type", "category", "self_weight")] == [
        "Load case 2", "Live", "A: homes", False]
    # a type with other categories starts with its first, and one with none asks for none
    form = editing.refill(form, portal, "load_cases.type", "Snow")
    assert editing.form_control(portal, form, "category").text == "Up to 1000 m above sea level"
    form = editing.refill(form, portal, "load_cases.type", "Wind")
    assert labels(form, portal) == ["Name", "Type", "Own weight"]
    edit = editing.add(portal, editing.refill(form, portal, "load_cases.name", "Gale"))
    assert (edit.label, edit.message) == ("Add load case Gale", "Added load case Gale.")
    session = ProjectSession(portal)
    assert session.edit(edit.label, edit.change) == 2 == session.project.current_case
    case = session.project.load_cases[2]
    assert (case.name, case.kind, case.category, case.self_weight) == ("Gale", "wind", "", False)
    session.undo()
    assert list(session.project.load_cases) == [1] and session.project.current_case == 1


def test_a_new_combination_starts_as_a_sum_of_every_load_case(portal):
    project = frame()
    form = editing.new_form("combination", project)
    assert form.texts["purpose"] == "Strength (ULS)"
    assert labels(form, project) == ["Name", "For", "Self-weight", "Floor 5 kN/m²", "Wind"]
    doc = inspector.build_new(form, project)
    definition, factors = doc.sections
    assert [line.label for line in definition.lines] == ["Name", "For"]
    assert [(line.label, line.data, line.values) for line in factors.lines[:-1]] == [
        ("Self-weight", "G", ("1",)), ("Floor 5 kN/m²", "Q", ("1",)), ("Wind", "W", ("1",))]
    assert factors.lines[-1].kind == "buttons"
    form = editing.refill(form, project, "combinations.factor2", "1.5")
    form = editing.refill(form, project, "combinations.factor3", "0")
    after, key = made(project, editing.add(project, form))
    assert after.combinations[key] == Combination("Combination 1", "strength", {1: 1.0, 2: 1.5})
    assert editing.selection_of("combination", key) == ("combination", key)


def test_a_load_cases_and_a_combinations_form_say_which_field_is_refused():
    project = with_combinations()
    for kind, key, text, field in (("load_case", "name", "wind", "name"),
                                   ("load_case", "name", "", "name"),
                                   ("combination", "name", "uls-1", "name"),
                                   ("combination", "factor3", "x", "factor3")):
        form = editing.new_form(kind, project)
        form = editing.refill(form, project, f"{form.spec.name}.{key}", text)
        with pytest.raises(ValueError) as caught:
            made(project, editing.add(project, form))
        assert editing.locate_error(form, project, str(caught.value)) == field, caught.value


@pytest.mark.parametrize("selection, key, text, after", [
    (("section", "IPE 300"), "sections.name", " Rafter ", ("section", "Rafter")),
    (("node_load", (3, 2)), "node_loads.case", "Self-weight", ("node_load", (1, 2))),
    (("member_load", (2, 2)), "member_loads.wz", "-3", ("member_load", (2, 2))),
    (("load_case", 3), "load_cases.name", "Gale", ("load_case", 3)),
    (("node", 1), "supports.type", "Pinned", ("node", 1)),
])
def test_what_is_selected_is_followed_to_its_new_name_or_load_case(selection, key, text, after):
    project = frame()
    edit = editing.commit(project, selection, key, text)
    assert editing.followed(project, selection, key, text) == after
    edit.change(project)
    assert browser.exists(after, project)
    assert browser.exists(selection, project) is (after == selection)


def test_loads_deleted_are_named_with_their_load_cases():
    project = frame()
    project.add_node_load(2, NodeLoad(fz=-5e3), case=2)
    project.add_node_load(3, NodeLoad(fz=-5e3), case=2)
    project.add_member_load(2, MemberLoad(wy=1e3), case=3)

    def asked(name, *keys):
        deletion = editing.deletion_of(project, name, keys)
        assert deletion.edit.message == deletion.question.replace("Delete", "Deleted")[:-1] + "."
        return deletion.question

    assert editing.deletion(project, ("node_load", (3, 2))).question == (
        "Delete the point load at node 2 in Wind?")
    assert asked("node_loads", (2, 2), (2, 3)) == (
        "Delete the point loads at nodes 2 and 3 in Floor 5 kN/m²?")
    assert asked("node_loads", (2, 2), (3, 2)) == (
        "Delete the point loads at node 2 in Floor 5 kN/m² and node 2 in Wind?")
    # a node's and a member's go in every load case
    assert asked("nodes", 2) == "Delete node 2, its 2 members and its 2 loads?"
    assert asked("members", 1, 2) == "Delete members 1 and 2 and 2 loads?"


def test_deleting_a_load_case_asks_with_what_goes_with_it():
    project = with_combinations()
    project.add_combination(Combination("Mine", "strength", {1: 1.2, 3: 1.5}))
    deletion = editing.deletion(project, ("load_case", 3))
    assert deletion.title == "Delete load case" and not deletion.refusal
    assert deletion.question == ("Delete load case Wind, its load, the 9 generated combinations "
                                 "that include it and its factor in combination Mine?")
    after, _ = made(project, deletion.edit)
    assert list(after.load_cases) == [1, 2] and after.combinations[16].factors == {1: 1.2}
    project.add_load_case(LoadCase("Empty"))
    assert editing.deletion(project, ("load_case", 4)).question == "Delete load case Empty?"


def test_a_load_case_or_combination_that_cant_go_says_why_in_the_projects_words(portal):
    assert editing.deletion(portal, ("load_case", 1)).refusal == (
        "A project keeps at least one load case.")
    project = with_combinations()
    project.add_study("static", loads=StudyLoads("case", 3))
    project.add_study("static", loads=StudyLoads("combination", 2))
    for selection in (("load_case", 3), ("combination", 2)):
        deletion = editing.deletion(project, selection)
        with pytest.raises(ProjectError) as refused:
            made(project, deletion.edit)
        assert deletion.refusal == str(refused.value) and deletion.refusal.startswith("Study ")


def test_generated_combinations_are_deleted_unasked_and_typed_ones_are_asked_about():
    project = with_combinations()
    project.add_combination(Combination("Mine", "strength", {1: 1.2}))
    deletion = editing.deletion(project, ("combination", 1))
    assert (deletion.question, deletion.edit.message) == ("", "Deleted combination ULS-1.")
    assert editing.deletion_of(project, "combinations", (1, 2, 3)).question == ""
    assert editing.deletion(project, ("combination", 16)).question == "Delete combination Mine?"
    assert editing.deletion_of(project, "combinations", (1, 16)).question == (
        "Delete combinations ULS-1 and Mine?")


# ---- the project's batch ---------------------------------------------------------------------

def test_update_members_checks_each_as_update_member_does_and_changes_none_if_one_is_refused():
    project = templates.portal_frame()
    project.update_members([(1, MemberDef(1, 2, "IPE 300", "Steel")),
                            (3, MemberDef(4, 3, "IPE 300", "Steel"))])
    assert [m.section for m in project.members.values()] == ["IPE 300"] * 3
    with pytest.raises(ProjectError, match="Member 2 already joins nodes 2 and 3"):
        project.update_members([(1, MemberDef(2, 3, "IPE 300", "Steel"))])
    assert project.members[1].start == 1
    with pytest.raises(ProjectError, match="Member 4 doesn't exist"):
        project.update_members([(4, MemberDef(1, 2, "IPE 300", "Steel"))])
    # two changed to join the same pair: the second is refused, though neither does now
    with pytest.raises(ProjectError, match="Member 1 already joins nodes 4 and 1"):
        project.update_members([(1, MemberDef(1, 4, "IPE 300", "Steel")),
                                (2, MemberDef(4, 1, "IPE 300", "Steel"))])
    assert (project.members[1].start, project.members[2].start) == (1, 2)
    # two changed together may swap: neither joins what the other still does
    project.update_members([(1, MemberDef(2, 3, "IPE 300", "Steel")),
                            (2, MemberDef(1, 2, "IPE 300", "Steel"))])
    assert (project.members[1].start, project.members[2].start) == (2, 1)


# ---- speed --------------------------------------------------------------------------------------

def long_project(count):
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    project.add_section("Big", SectionDef("rectangle", {"b": 0.2, "h": 0.4}))
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    project.supports = {1: ("ux", "uy", "uz", "rx", "ry", "rz")}
    return project


def test_editing_a_large_model_is_quick():
    project = long_project(20_000)
    session = ProjectSession(project)
    started = time.perf_counter()
    edit = editing.commit(session.project, ("member", 7), "members.section", "Big")
    session.edit(edit.label, edit.change)
    assert time.perf_counter() - started < 0.5
    many = ("many", tuple(("member", m) for m in range(1, 1001)))
    started = time.perf_counter()
    edit = editing.commit(session.project, many, "members.section", "Big")
    session.edit(edit.label, edit.change)
    assert time.perf_counter() - started < 0.7
    assert all(session.project.members[m].section == "Big" for m in range(1, 1001))
    started = time.perf_counter()
    edit = editing.add(session.project, editing.refill(
        editing.new_form("member", session.project), session.project, "members.start", "5"))
    del edit  # reading the form and its defaults, before it is made
    assert time.perf_counter() - started < 0.2


def test_a_node_of_a_large_model_is_deleted_in_a_moment():
    session = ProjectSession(long_project(20_000))
    started = time.perf_counter()
    deletion = editing.deletion(session.project, ("node", 10_000))
    session.edit(deletion.edit.label, deletion.edit.change)
    assert time.perf_counter() - started < 0.7
    assert 10_000 not in session.project.nodes and 9_999 not in session.project.members


def test_the_point_loads_of_a_model_that_has_them_still_build_a_doc():
    project = templates.cantilever()
    project.node_loads[2] = NodeLoad(fz=-1.0)
    doc = doc_of(project, ("node_load", (1, 2)))
    assert line_of(doc, "Force").values[2] == "−0.001"


# ---- the findings of the review ------------------------------------------------------------------

def test_the_new_section_form_has_its_size_rows_from_the_start(portal):
    form = editing.new_form("section", portal)
    assert form.texts["shape"] == "Rectangle (solid)"  # held as shown
    assert [r.label for r in editing.form_rows(form)] == ["Name", "Shape", "Width b", "Depth h"]
    control = editing.form_control(portal, form, "b")
    assert control.key == "sections.b"
    form = editing.refill(form, portal, "sections.shape", "pipe")
    assert [r.label for r in editing.form_rows(form)] == ["Name", "Shape", "Outer D", "Wall t"]


def test_a_sections_shape_changes_with_its_sizes_in_one_edit(portal):
    project = portal
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    assert [k for k, *_ in editing.shape_sizes("pipe")] == ["d", "t"]
    assert [req for *_, req in editing.shape_sizes("general")] == [True] * 4 + [False] * 2
    with pytest.raises(ValueError, match="Wall thickness t is required"):
        editing.commit_shape(project, ("section", "Box"), "pipe", {"d": "100", "t": ""})
    edit = editing.commit_shape(project, ("section", "Box"), "pipe", {"d": "100", "t": "5"})
    changed, _ = made(project, edit)
    assert changed.sections["Box"].shape == "pipe"
    assert changed.sections["Box"].params == {"d": 0.1, "t": 0.005}
    assert editing.commit_shape(project, ("section", "Box"), "rectangle",
                                {"b": "100", "h": "200"}) is None


def test_the_new_forms_word_the_messages_without_the_table(portal):
    said = "Node 1 already has a support. Select it in the table to change it."
    assert editing.new_message(said) == "Node 1 already has a support. Select it to change it."
    assert editing.new_message("Member 1 already exists.") == "Member 1 already exists."


def test_a_members_releases_are_removed_alone_by_deleting_its_release_row(portal):
    portal.members[3].releases = "start"
    deletion = editing.deletion(portal, ("member", 3), ("release", 3))
    assert deletion.question == "Remove member 3's end releases?"
    project, _ = made(portal, deletion.edit)
    assert project.members[3].releases == "none" and 3 in project.members
    assert deletion.edit.message == "Removed member 3's end releases."


def test_deleting_several_members_names_their_loads(portal):
    deletion = editing.deletion(portal, ("many", (("member", 1), ("member", 2))))
    assert deletion.question == "Delete members 1 and 2 and 1 load?"
    assert editing.deletion(portal, ("material", "Steel")).refusal.endswith(
        "Give them another material first.")

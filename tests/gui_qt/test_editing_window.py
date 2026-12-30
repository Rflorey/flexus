"""U8: editing the model in the new window, through its real widgets: Properties' fields (a
number, a name, a choice, a tick), what committing, refusing and Escape do, a load case and a
combination, several things of a kind at once, the Geometry, Model and Loads ribbons' New forms
and their Add and Cancel, Delete from the ribbon, the 3D view and the Browser, what an analysis
that runs forbids, and what an edit makes out of date. Clicks and keys go to the widgets; the
project is read back from the session. What the boxes, rules and buttons look like is
test_editing_look.py's.
"""

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import editing, templates
from flexus.app import studies as runs
from flexus.core.model.project import MemberDef, SectionDef, StudyLoads
from flexus.gui.qt.properties import FieldEdit, SelectBox, TickBox
from flexus.gui.qt.window import NOTHING_TO_DELETE, TABS, WAIT
from test_load_cases import with_combinations

from .runners import ManualRunner
from .test_browser import click, rect_of, tree_of
from .test_properties import end_run, open_groups


@pytest.fixture
def portal(window, qtbot):
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def project(window):
    return window.session.project


def panel(window):
    return window.properties_panel


def field(window, key):
    widget = window.properties_panel.field(key)
    assert widget is not None, (key, list(window.properties_panel.body.fields))
    return widget


def type_into(widget, text, key=Qt.Key.Key_Return):
    """Type ``text`` over what the field holds, as a person does, and press ``key``."""
    widget.setFocus(Qt.FocusReason.TabFocusReason)
    widget.selectAll()
    QTest.keyClicks(widget, text)
    if key is not None:
        QTest.keyClick(widget, key)


def choose(window, key, text):
    """Open the select ``key`` and choose ``text`` in its menu, or in its list of groups."""
    box = field(window, key)
    assert isinstance(box, SelectBox)
    box.open_menu()
    if box.control.groups:
        rows = box.menu.list
        item = next(item for item in box.menu.choices() if item.text() == text)
        rows.scrollToItem(item)
        QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton,
                         pos=rows.visualItemRect(item).center())
        return
    action = next(a for a in box.menu.actions() if a.text() == text)
    action.trigger()
    box.menu.hide()


def status(window):
    return window.message.text()


def errors_of(window):
    return dict(window.properties_panel.body.errors)


def rows_of(window):
    return {row.line.label: row for view in panel(window).body.sections for row in view.rows}


def ribbon_button(window, tab, name):
    page = window.ribbon.pages.widget(TABS.index(tab))
    return next(b for g in page.groups for b in g.buttons
                if b.defaultAction().iconText() == name)


# ---- the ribbon ----------------------------------------------------------------------------------

def test_the_tabs_are_the_mockups_in_their_order_with_the_editing_commands(window):
    assert [tab.text() for tab in window.command_bar.tabs] == [
        "Home", "Geometry", "Model", "Loads", "Design", "Studies", "Results", "View"]
    names = {tab: [[b.defaultAction().iconText() for b in g.buttons]
                   for g in window.ribbon.pages.widget(TABS.index(tab)).groups]
             for tab in ("Geometry", "Model", "Loads", "Design")}
    assert names == {"Geometry": [["Node", "Member"], ["Delete"]],
                     "Model": [["Section", "Material"], ["Support"], ["Tables"]],
                     "Loads": [["New case"], ["Point load", "Member load"], ["Self-weight"],
                               ["New combination", "Generate", "Table"]],
                     "Design": [["Design code"], ["Buckling lengths", "Table"],
                                ["Steel grades"]]}
    titles = {tab: [g.title for g in window.ribbon.pages.widget(TABS.index(tab)).groups]
              for tab in ("Geometry", "Model", "Loads", "Design")}
    assert titles == {"Geometry": ["Add", "Edit"], "Model": ["Properties", "Supports", "Tables"],
                      "Loads": ["Load cases", "Loads", "Gravity", "Combinations"],
                      "Design": ["Code", "Members", "Materials"]}


# ---- a number ------------------------------------------------------------------------------------

def test_a_number_typed_and_returned_is_one_edit_and_keeps_the_keyboard(portal):
    portal.select(("node", 2))
    revision = portal.session.revision
    type_into(field(portal, "nodes.z"), "4.5")
    assert project(portal).nodes[2] == (0.0, 0.0, 4.5)
    assert status(portal) == "Updated node 2."
    assert portal.session.dirty and portal.session.revision != revision
    assert panel(portal).title.text() == "Node 2"
    box = field(portal, "nodes.z")
    assert box.hasFocus() and box.text() == "4.5"  # the keyboard is where it was
    assert portal.selection == ("node", 2)


def test_tab_commits_and_goes_on_to_the_next_field_which_keeps_the_keyboard(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "0.5", key=Qt.Key.Key_Tab)
    assert project(portal).nodes[2] == (0.5, 0.0, 4.0)
    assert QApplication.focusWidget() is field(portal, "nodes.y")
    assert status(portal) == "Updated node 2."


def test_leaving_a_field_commits_it(portal, qtbot):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.y"), "2", key=None)
    portal.browser_panel.tree.setFocus()  # a click elsewhere
    assert project(portal).nodes[2] == (0.0, 2.0, 4.0)


def test_text_that_reads_as_the_value_changes_nothing_and_the_project_stays_clean(portal):
    portal.select(("node", 2))
    portal.session.save_as(Path(portal.settings.fileName()).with_name("clean.json"))
    revision = portal.session.revision
    type_into(field(portal, "nodes.z"), "4")  # the value, typed back
    type_into(field(portal, "nodes.z"), " 4.0 ")
    field(portal, "nodes.x").setFocus(Qt.FocusReason.TabFocusReason)  # and out again
    field(portal, "nodes.y").setFocus(Qt.FocusReason.TabFocusReason)
    assert portal.session.revision == revision and not portal.session.dirty
    assert errors_of(portal) == {}


def test_a_value_kept_to_more_figures_than_the_row_shows_is_not_changed_by_looking_at_it(portal):
    portal.session.edit("x", lambda p: p.update_node(2, 2, (0.123456789, 0.0, 4.0)))
    portal.session.save_as(Path(portal.settings.fileName()).with_name("clean2.json"))
    portal.select(("node", 2))
    assert field(portal, "nodes.x").text() == "0.1235"  # as the row says it
    box = field(portal, "nodes.x")
    box.setFocus(Qt.FocusReason.TabFocusReason)
    assert box.text() == "0.123456789"  # every figure, to edit
    revision = portal.session.revision
    field(portal, "nodes.y").setFocus(Qt.FocusReason.TabFocusReason)
    assert portal.session.revision == revision and not portal.session.dirty
    assert field(portal, "nodes.x").text() == "0.1235"
    # What the row shows is not the value: typing it is an edit (the 4 figures are the value).
    type_into(field(portal, "nodes.x"), "0.1235")
    assert portal.session.revision != revision and project(portal).nodes[2][0] == 0.1235


def test_escape_puts_the_shown_value_back(portal):
    portal.select(("node", 2))
    revision = portal.session.revision
    box = field(portal, "nodes.z")
    box.setFocus(Qt.FocusReason.TabFocusReason)
    box.selectAll()
    QTest.keyClicks(box, "99")
    assert box.text() == "99"
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert box.text() == "4" and portal.session.revision == revision
    assert errors_of(portal) == {}


# ---- refused -------------------------------------------------------------------------------------

def test_text_that_is_not_a_number_is_refused_in_place_with_the_specs_words(portal):
    portal.select(("node", 2))
    revision = portal.session.revision
    type_into(field(portal, "nodes.x"), "abc")
    box = field(portal, "nodes.x")
    assert box.text() == "abc" and box.error and box.hasFocus()  # what was typed stays
    assert errors_of(portal) == {"nodes.x": "X must be a number, not 'abc'."}
    row = rows_of(portal)["Position"]
    assert " ".join(c.full for c in row._error_cells) == "X must be a number, not 'abc'."
    assert portal.session.revision == revision and not portal.session.dirty
    assert project(portal).nodes[2] == (0.0, 0.0, 4.0)
    look = portal.look
    assert row._error_cells[0].palette().color(row._error_cells[0].foregroundRole()) == (
        look.color("warning"))
    assert row._error_cells[0].geometry().top() == round(look.px("ctrlH")) + 4  # under the boxes
    assert row.box.height() == round(look.px("ctrlH")) + 4 + 16 * len(row._error_cells)


def test_a_refused_value_stays_while_the_keyboard_goes_elsewhere_and_leaves_with_escape(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "abc", key=Qt.Key.Key_Tab)
    assert field(portal, "nodes.x").text() == "abc" and field(portal, "nodes.x").error
    assert "nodes.x" in errors_of(portal)
    field(portal, "nodes.x").setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(field(portal, "nodes.x"), Qt.Key.Key_Escape)
    assert field(portal, "nodes.x").text() == "0" and errors_of(portal) == {}
    assert not field(portal, "nodes.x").error and not rows_of(portal)["Position"]._error_cells


def test_a_good_commit_clears_a_refused_one_and_so_does_another_selection(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "abc")
    type_into(field(portal, "nodes.x"), "0.5")
    assert errors_of(portal) == {} and project(portal).nodes[2][0] == 0.5
    type_into(field(portal, "nodes.z"), "zz")
    assert errors_of(portal)
    portal.select(("node", 3))
    assert errors_of(portal) == {} and not field(portal, "nodes.z").error


def test_what_the_project_refuses_is_shown_in_place_too(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.z"), "0")  # node 1 is at the origin, node 2 at (0, 0, 0)
    assert errors_of(portal) == {"nodes.z": "Node 1 is already at that position."}
    assert project(portal).nodes[2] == (0.0, 0.0, 4.0) and not portal.session.dirty
    portal.select(("member", 2))
    type_into(field(portal, "members.end"), "9")
    assert errors_of(portal) == {"members.end": "Node 9 doesn't exist."}
    type_into(field(portal, "members.end"), "2")
    assert errors_of(portal) == {"members.end": "A member needs two different nodes."}


def test_the_message_wraps_under_its_row_in_a_narrow_panel(portal, qtbot):
    portal.select(("node", 2))
    portal.main.setSizes([100, 640, 160])
    qtbot.waitUntil(lambda: panel(portal).width() < 200, timeout=1000)
    type_into(field(portal, "nodes.x"), "abc")
    cells = rows_of(portal)["Position"]._error_cells
    assert len(cells) > 1 and " ".join(c.full for c in cells) == (
        "X must be a number, not 'abc'.")
    assert all(c.width() <= panel(portal).body.width() for c in cells)


# ---- a choice ------------------------------------------------------------------------------------

def test_a_choice_commits_at_once_and_the_row_shows_it(portal):
    portal.select(("member", 2))
    choose(portal, "members.section", "HEB 200")
    assert project(portal).members[2].section == "HEB 200"
    assert status(portal) == "Updated member 2."
    assert field(portal, "members.section").text() == "HEB 200"
    assert panel(portal).subtitle.text().endswith("HEB 200")
    choose(portal, "members.releases", "both ends")
    assert project(portal).members[2].releases == "both"
    choose(portal, "members.releases", "start")
    assert project(portal).members[2].releases == "start"
    assert field(portal, "members.releases").text() == "start"


def test_a_choice_has_its_chevron_and_the_menu_checks_the_one_made(portal):
    portal.select(("member", 2))
    box = field(portal, "members.material")
    box.open_menu()
    assert [(a.text(), a.isChecked()) for a in box.menu.actions()] == [("Steel", True)]
    assert box.menu.minimumWidth() == box.width()
    box.menu.hide()
    box.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(box, Qt.Key.Key_Down)  # the keyboard opens it too
    assert box.menu is not None
    box.menu.hide()


def test_a_tick_commits_at_once(portal):
    portal.select(("node", 1))
    tick = field(portal, "supports.rz")
    assert isinstance(tick, TickBox) and tick.checked
    QTest.mouseClick(tick, Qt.MouseButton.LeftButton)
    assert "rz" not in project(portal).supports[1] and status(portal) == "Updated support 1."
    assert not field(portal, "supports.rz").checked
    QTest.keyClick(field(portal, "supports.rz"), Qt.Key.Key_Space)
    assert "rz" in project(portal).supports[1]


def test_a_support_kind_sets_what_it_holds(portal):
    portal.select(("node", 1))
    choose(portal, "supports.type", "Pinned")
    assert set(project(portal).supports[1]) == {"ux", "uy", "uz"}
    assert field(portal, "supports.type").text() == "Pinned"
    assert not field(portal, "supports.rx").checked


def test_a_tick_the_project_refuses_shows_the_reason(portal):
    # A general section has no shear areas (the example's IPE 300 is a catalogue I now)
    portal.session.edit("x", lambda p: p.add_section("Typed", SectionDef("general", {
        "A": 1e-3, "Iy": 2e-6, "Iz": 1e-6, "J": 5e-7})))
    portal.session.edit("x", lambda p: p.update_member(2, 2, MemberDef(2, 3, "Typed", "Steel")))
    portal.select(("member", 2))
    QTest.mouseClick(field(portal, "members.shear"), Qt.MouseButton.LeftButton)
    assert "general section's typed-in properties have no shear areas" in errors_of(portal)[
        "members.shear"]
    assert project(portal).members[2].shear is False and field(portal, "members.shear").error


def test_a_ticked_shear_on_a_section_that_allows_it(portal):
    portal.session.edit("x", lambda p: p.add_section("Box", SectionDef("rectangle", {
        "b": 0.1, "h": 0.2})))
    portal.session.edit("x", lambda p: p.update_member(2, 2, MemberDef(2, 3, "Box", "Steel")))
    portal.select(("member", 2))
    QTest.mouseClick(field(portal, "members.shear"), Qt.MouseButton.LeftButton)
    assert project(portal).members[2].shear is True and errors_of(portal) == {}


# ---- the other parts -----------------------------------------------------------------------------

def test_a_member_has_its_nodes_and_roll_as_boxes(portal):
    portal.select(("member", 3))
    type_into(field(portal, "members.roll"), "30")
    assert project(portal).members[3].roll == 30.0
    type_into(field(portal, "members.start"), "1")
    assert project(portal).members[3].start == 1 and status(portal) == "Updated member 3."


def test_a_sections_name_and_sizes_edit_and_its_name_is_followed(portal):
    portal.session.edit("x", lambda p: p.add_section("Box", SectionDef("rectangle", {
        "b": 0.1, "h": 0.2})))
    portal.select(("section", "Box"))
    type_into(field(portal, "sections.h"), "300")
    assert project(portal).sections["Box"].params["h"] == 0.3
    type_into(field(portal, "sections.name"), "Slab")
    assert "Slab" in project(portal).sections and portal.selection == ("section", "Slab")
    assert panel(portal).title.text() == "Slab"
    assert status(portal) == "Updated section Slab."
    choose(portal, "sections.shape", "Circle (solid)")  # waits for its size: no edit yet
    assert errors_of(portal) == {} and project(portal).sections["Slab"].shape == "rectangle"
    assert portal.pending_shape == (("section", "Slab"), "circle")


def test_a_material_edits_and_fills_in_from_the_other_materials(portal):
    portal.select(("material", "Steel"))
    type_into(field(portal, "materials.E"), "210")
    assert project(portal).materials["Steel"].E == 210e9
    choose(portal, "materials.grade", "Concrete")
    m = project(portal).materials["Steel"]
    assert (m.E, m.nu, m.rho) == (30e9, 0.2, 2400.0) and portal.selection == ("material", "Steel")
    type_into(field(portal, "materials.nu"), "0.7")
    assert "Poisson's ratio must be between" in errors_of(portal)["materials.nu"]
    type_into(field(portal, "materials.name"), "Mild steel")
    assert "Mild steel" in project(portal).materials
    assert project(portal).members[1].material == "Mild steel"


def test_a_load_chosen_in_the_browsers_loads_rows_has_its_own_properties(portal, qtbot):
    open_groups(portal)
    click(qtbot, portal, ("load", 1, (1, 2)))
    assert portal.selection == ("node_load", (1, 2))
    assert (panel(portal).title.text(), panel(portal).subtitle.text()) == ("Node 2", "Point load")
    assert portal.view.selection == ("node", 2)  # the 3D view marks the node
    type_into(field(portal, "node_loads.fz"), "-5")
    assert project(portal).node_loads[2].fz == -5000.0 and project(portal).node_loads[2].fx == 10e3
    click(qtbot, portal, ("load", 2, (1, 2)))
    assert portal.selection == ("member_load", (1, 2))
    type_into(field(portal, "member_loads.wz"), "-20")
    assert project(portal).member_loads[2].wz == -20000.0
    choose(portal, "member_loads.axes", "Member (x, y, z)")
    assert project(portal).member_loads[2].axes == "local"
    click(qtbot, portal, ("member", 2))  # the member's own Properties list no load fields
    assert panel(portal).field("member_loads.wz") is None


# ---- a load case, a combination ------------------------------------------------------------------

@pytest.fixture
def cased(window, qtbot):
    """The portal frame with three load cases, 1 its own weight, 2 a floor load and 3 a wind, and
    the combinations of EN 1990 for them."""
    window.session.load(with_combinations())
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def words_of(window, key):
    """The lines without a name of a section of Properties, which are paragraphs."""
    return [line.values[0] for line in panel(window).section(key).section.lines
            if line.kind in ("note", "words")]


def test_a_load_case_is_edited_in_its_properties(cased):
    cased.select(("load_case", 2))
    type_into(field(cased, "load_cases.name"), "Crowd")
    assert project(cased).load_cases[2].name == "Crowd" == panel(cased).title.text()
    assert status(cased) == "Updated load case Crowd."
    choose(cased, "load_cases.category", "E: storage")
    assert project(cased).load_cases[2].category == "E"
    assert [field(cased, f"load_cases.psi{k}").text() for k in range(3)] == ["1", "0.9", "0.8"]
    total = rows_of(cased)["Fz"].line.values[0]
    QTest.mouseClick(field(cased, "load_cases.self_weight"), Qt.MouseButton.LeftButton)
    assert project(cased).load_cases[2].self_weight and field(
        cased, "load_cases.self_weight").checked
    assert rows_of(cased)["Fz"].line.values[0] != total
    choose(cased, "load_cases.type", "Wind")  # which has no category, and other factors
    assert project(cased).load_cases[2].kind == "wind"
    assert "load_cases.category" not in panel(cased).body.fields
    assert field(cased, "load_cases.psi0").text() == "0.6"
    choose(cased, "load_cases.type", "Dead")
    assert panel(cased).section("psi") is None
    type_into(field(cased, "load_cases.name"), "Wind")
    assert "already a load case called" in errors_of(cased)["load_cases.name"]


def test_a_typed_psi_factor_says_so_and_clearing_it_brings_the_recommended_one_back(cased):
    cased.select(("load_case", 3))
    type_into(field(cased, "load_cases.psi0"), "0.5")
    assert project(cased).load_cases[3].psi == (0.5, 0.2, 0.0)
    assert words_of(cased, "psi") == [
        "Typed values. Clear a box to go back to the recommended one."]
    type_into(field(cased, "load_cases.psi0"), "1.5")
    assert "from 0 to 1" in errors_of(cased)["load_cases.psi0"]
    box = field(cased, "load_cases.psi0")
    box.selectAll()
    QTest.keyClick(box, Qt.Key.Key_Delete)
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert project(cased).load_cases[3].psi is None
    assert field(cased, "load_cases.psi0").text() == "0.6"
    assert words_of(cased, "psi")[0].startswith("Recommended values.")


def test_a_factor_typed_in_a_generated_combination_makes_it_a_typed_one(cased):
    cased.select(("combination", 1))
    assert words_of(cased, "factors") == [
        "EN 1990, 6.10. Floor leads, so Wind is × ψ₀: 1.5 × 0.6 = 0.9."]
    type_into(field(cased, "combinations.name"), "Floor and wind")  # its name alone doesn't
    assert project(cased).combinations[1].generated
    type_into(field(cased, "combinations.factor3"), "1")
    made = project(cased).combinations[1]
    assert made.factors == {1: 1.35, 2: 1.5, 3: 1.0} and not made.generated
    assert words_of(cased, "factors") == []
    choose(cased, "combinations.purpose", "Service (SLS)")
    assert project(cased).combinations[1].purpose == "service"
    assert panel(cased).subtitle.text() == "Combination · service"


def test_add_a_study_of_it_runs_the_combination(cased):
    cased.select(("combination", 2))
    button = panel(cased).section("total").rows[-1].cells[0]
    assert button.text() == "Add a study of it" and button.isEnabled()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    sid = cased.current_study
    made = project(cased).studies[sid]
    assert (made.kind, made.name) == ("static", "ULS-2")
    assert made.loads == StudyLoads("combination", 2) and cased.selection == ("study", sid)
    cased.run_analysis()
    loads = cased.session.study_results[sid].loads
    assert [(s.name, s.factors) for s in loads] == [("ULS-2", {1: 1.35, 2: 1.05, 3: 1.5})]


# ---- several of a kind ---------------------------------------------------------------------------

def many(kind, *ids):
    return ("many", tuple((kind, i) for i in ids))


def test_several_members_show_what_they_share_and_mixed_where_they_differ(portal):
    portal.select(many("member", 1, 2, 3))
    assert panel(portal).title.text() == "3 members"
    assert field(portal, "members.material").text() == "Steel"
    mixed = field(portal, "members.section")
    assert mixed.text() == "" and mixed.control.mixed
    shot = mixed.grab().toImage()
    assert shot.width() > 0
    edit = field(portal, "members.roll")
    assert isinstance(edit, FieldEdit) and edit.text() == "0" and edit.placeholderText() == ""
    type_into(field(portal, "members.roll"), "15")
    assert {m.roll for m in project(portal).members.values()} == {15.0}
    assert status(portal) == "Updated 3 members."


def test_a_choice_of_several_is_set_on_all_in_one_edit(portal):
    portal.select(many("member", 1, 2, 3))
    seen = []
    stop = portal.session.subscribe(seen.append)
    choose(portal, "members.section", "HEB 200")
    stop()
    assert [e.kind for e in seen] == ["edited"]  # one edit
    assert {m.section for m in project(portal).members.values()} == {"HEB 200"}
    assert status(portal) == "Updated member 2."  # the only one that read otherwise
    assert field(portal, "members.section").text() == "HEB 200"
    assert not field(portal, "members.section").control.mixed


def test_mixed_shows_its_placeholder_and_a_blank_commits_nothing(portal):
    portal.select(many("member", 1, 2))
    box = field(portal, "members.section")
    assert box.control.mixed and box.full == ""
    revision = portal.session.revision
    node_many = many("node", 1, 2)
    portal.select(node_many)
    z = field(portal, "nodes.z")
    assert z.placeholderText() == "Mixed" and z.text() == ""
    z.setFocus(Qt.FocusReason.TabFocusReason)
    field(portal, "nodes.y").setFocus(Qt.FocusReason.TabFocusReason)  # out again: no edit
    assert portal.session.revision == revision and not portal.session.dirty
    type_into(field(portal, "nodes.y"), "0")  # all at 0 already: no edit
    assert portal.session.revision == revision


def test_a_mixed_tick_shows_a_dash_and_a_click_ticks_all(portal):
    portal.session.edit("x", lambda p: p.add_section("Box", SectionDef("rectangle", {
        "b": 0.1, "h": 0.2})))
    portal.session.edit("x", lambda p: p.update_members([
        (1, MemberDef(1, 2, "Box", "Steel", shear=True)),
        (2, MemberDef(2, 3, "Box", "Steel"))]))
    portal.select(many("member", 1, 2))
    tick = field(portal, "members.shear")
    assert tick.mixed
    QTest.mouseClick(tick, Qt.MouseButton.LeftButton)
    assert project(portal).members[1].shear and project(portal).members[2].shear


def test_several_things_of_different_kinds_stay_read_only(portal):
    portal.select(("many", (("node", 1), ("member", 2))))
    assert panel(portal).body.fields == {}
    assert panel(portal).title.text() == "2 items"


def test_ctrl_click_builds_a_selection_of_one_kind(portal, monkeypatch):
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier.ControlModifier))
    portal.select(("node", 1))
    portal.view.viewport.picked.emit(("node", 3))
    assert portal.selection == ("many", (("node", 1), ("node", 3)))
    portal.view.viewport.picked.emit(("node", 1))  # again: taken off
    assert portal.selection == ("node", 3)
    portal.view.viewport.picked.emit(("member", 2))  # another kind: just that
    assert portal.selection == ("member", 2)


# ---- adding --------------------------------------------------------------------------------------

def test_the_ribbon_adds_a_node_through_a_new_form(portal):
    ribbon_button(portal, "Geometry", "Node").click()
    assert panel(portal).title.text() == "New node"
    assert panel(portal).doc.kind == "new:node"
    assert field(portal, "nodes.id").text() == "5"
    type_into(field(portal, "nodes.x"), "3", key=None)
    type_into(field(portal, "nodes.z"), "9", key=None)
    assert not portal.session.dirty  # nothing is made until Add
    QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                     Qt.MouseButton.LeftButton)
    assert project(portal).nodes[5] == (3.0, 0.0, 9.0)
    assert status(portal) == "Added node 5."
    assert portal.selection == ("node", 5) and panel(portal).title.text() == "Node 5"
    assert panel(portal).field("nodes.x") is not None  # Properties shows it as any node
    assert portal.view.selection == ("node", 5)


def test_return_in_a_field_adds(portal):
    portal.add_part("node")
    type_into(field(portal, "nodes.z"), "7", key=Qt.Key.Key_Return)
    assert project(portal).nodes[5] == (0.0, 0.0, 7.0) and portal.selection == ("node", 5)


def test_a_new_member_takes_its_nodes_from_two_selected_nodes(portal, monkeypatch):
    portal.select(many("node", 4, 2))
    ribbon_button(portal, "Geometry", "Member").click()
    assert (field(portal, "members.start").text(), field(portal, "members.end").text()) == (
        "4", "2")
    assert field(portal, "members.section").text() == "HEB 200"
    QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                     Qt.MouseButton.LeftButton)
    assert project(portal).members[4].start == 4 and project(portal).members[4].end == 2
    assert status(portal) == "Added member 4." and portal.selection == ("member", 4)


def test_a_new_support_or_load_takes_the_selected_node_and_a_member_load_the_member(portal):
    portal.select(("node", 3))
    ribbon_button(portal, "Model", "Support").click()
    assert field(portal, "supports.node").text() == "3"
    choose(portal, "supports.type", "Roller (Z)")
    assert not field(portal, "supports.ux").checked and field(portal, "supports.uz").checked
    type_into(field(portal, "supports.node"), "3", key=Qt.Key.Key_Return)
    assert project(portal).supports[3] == ("uz",) and portal.selection == ("node", 3)
    assert status(portal) == "Added support 3."
    portal.select(("node", 3))
    ribbon_button(portal, "Loads", "Point load").click()
    assert field(portal, "node_loads.node").text() == "3"
    type_into(field(portal, "node_loads.fz"), "-12", key=None)
    type_into(field(portal, "node_loads.mx"), "4", key=Qt.Key.Key_Return)
    load = project(portal).node_loads[3]
    assert load.fz == -12000.0 and load.mx == 4000.0
    assert portal.selection == ("node_load", (1, 3)) and status(portal) == (
        "Added point load at node 3.")
    portal.select(("member", 3))
    ribbon_button(portal, "Loads", "Member load").click()
    assert field(portal, "member_loads.member").text() == "3"
    type_into(field(portal, "member_loads.wz"), "-8", key=Qt.Key.Key_Return)
    assert project(portal).member_loads[3].wz == -8000.0
    assert portal.selection == ("member_load", (1, 3))


def test_a_new_section_follows_its_shape_and_a_new_material_what_it_is_filled_in_from(portal):
    ribbon_button(portal, "Model", "Section").click()
    type_into(field(portal, "sections.name"), "Bar", key=None)
    choose(portal, "sections.shape", "Circle (solid)")
    assert field(portal, "sections.name").text() == "Bar"  # what was typed is kept
    assert panel(portal).field("sections.b") is None and field(portal, "sections.d")
    type_into(field(portal, "sections.d"), "40", key=Qt.Key.Key_Return)
    assert project(portal).sections["Bar"].params == {"d": 0.04}
    assert portal.selection == ("section", "Bar") and status(portal) == "Added section Bar."
    ribbon_button(portal, "Model", "Material").click()
    choose(portal, "materials.grade", "Concrete")
    assert field(portal, "materials.name").text() == "Concrete"
    assert field(portal, "materials.E").text() == "30"
    QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                     Qt.MouseButton.LeftButton)
    assert project(portal).materials["Concrete"].rho == 2400.0
    assert portal.selection == ("material", "Concrete")


def test_an_add_that_is_refused_says_why_under_the_field_it_is_about(portal):
    portal.add_part("node")  # at the origin, where node 1 is
    QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                     Qt.MouseButton.LeftButton)
    assert errors_of(portal) == {"nodes.x": "Node 1 is already at that position."}
    assert panel(portal).doc.kind == "new:node" and 5 not in project(portal).nodes
    assert not portal.session.dirty and field(portal, "nodes.x").error
    type_into(field(portal, "nodes.x"), "abc", key=Qt.Key.Key_Return)
    assert errors_of(portal) == {"nodes.x": "X must be a number, not 'abc'."}
    assert field(portal, "nodes.x").text() == "abc"
    type_into(field(portal, "nodes.x"), "2", key=Qt.Key.Key_Return)
    assert 5 in project(portal).nodes


def test_a_refusal_about_the_whole_goes_at_the_top_of_the_form(portal):
    portal.add_part("member")
    type_into(field(portal, "members.id"), "1", key=Qt.Key.Key_Return)
    assert errors_of(portal) == {"members.id": "Member 1 already exists."}
    portal.cancel_new()
    portal.add_part("support")
    type_into(field(portal, "supports.node"), "9", key=Qt.Key.Key_Return)
    assert list(errors_of(portal)) == ["supports.node"]
    panel(portal).show_error("", "Something about the whole.")
    body = panel(portal).body
    assert body.notice.isVisible() and body.notice.text() == "Something about the whole."


def test_cancel_and_escape_leave_the_form_with_the_selection_as_it_was(portal):
    portal.select(("member", 2))
    portal.add_part("node")
    assert panel(portal).title.text() == "New node"
    panel(portal).section("definition").rows[-1].cells[1].click()  # Cancel
    assert panel(portal).title.text() == "Member 2" and portal.selection == ("member", 2)
    assert not portal.session.dirty and portal.new_form is None
    portal.add_part("member_load")
    QTest.keyClick(field(portal, "member_loads.wz"), Qt.Key.Key_Escape)
    assert panel(portal).title.text() == "Member 2" and not portal.session.dirty
    portal.add_part("node")
    portal.select(("node", 1))  # something else picked: the form goes
    assert panel(portal).title.text() == "Node 1" and portal.new_form is None


def test_the_form_has_the_keyboard_in_its_first_field_and_tab_goes_down_it(portal):
    portal.add_part("member")
    assert QApplication.focusWidget() is field(portal, "members.id")
    order = []
    for _ in range(9):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        widget = QApplication.focusWidget()
        order.append(getattr(getattr(widget, "control", None), "key", type(widget).__name__))
    assert order[:8] == ["members.start", "members.end", "members.section", "members.material",
                         "members.releases", "members.roll", "members.shear", "DialogButton"]
    assert order[8] == "DialogButton"  # Add, then Cancel


def test_a_form_that_started_from_a_selection_survives_an_edit_elsewhere(portal):
    portal.select(("node", 2))
    portal.add_part("node")
    type_into(field(portal, "nodes.x"), "5", key=None)
    assert panel(portal).doc.kind == "new:node" and field(portal, "nodes.x").text() == "5"


# ---- deleting ------------------------------------------------------------------------------------

def test_delete_asks_and_deletes_a_node_with_its_members_as_one_edit(portal):
    portal.select(("node", 2))
    portal.dialogs.answers.append(("confirm", True))
    ribbon_button(portal, "Geometry", "Delete").click()
    assert portal.dialogs.asked[-1] == ("confirm", "Delete node",
                                        "Delete node 2, its 2 members and its load?")
    assert 2 not in project(portal).nodes and set(project(portal).members) == {3}
    assert status(portal) == "Deleted node 2, its 2 members and its load."
    assert portal.selection is None and panel(portal).doc.hint


def test_delete_that_is_not_confirmed_changes_nothing(portal):
    portal.select(("member", 2))
    portal.dialogs.answers.append(("confirm", False))
    revision = portal.session.revision
    assert portal.delete_selected() is False
    assert portal.dialogs.asked[-1][2] == "Delete member 2 and its load?"
    assert 2 in project(portal).members and portal.session.revision == revision
    assert portal.selection == ("member", 2)


def test_the_delete_key_in_the_3d_view_deletes_the_selection(portal):
    portal.select(("member", 3))
    portal.dialogs.answers.append(("confirm", True))
    portal.view.viewport.deleteRequested.emit()
    assert 3 not in project(portal).members and status(portal) == "Deleted member 3."
    portal.view.viewport.deleteRequested.emit()  # nothing selected now
    assert status(portal) == NOTHING_TO_DELETE


def test_the_delete_key_in_the_browser_deletes_the_row_chosen(portal, qtbot):
    open_groups(portal)
    click(qtbot, portal, ("member", 1))
    tree = tree_of(portal)
    portal.dialogs.answers.append(("confirm", True))
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    assert 1 not in project(portal).members
    # A Supports row deletes the support, not the node; a Loads row the load.
    click(qtbot, portal, ("support", 4))
    portal.dialogs.answers.append(("confirm", True))
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    assert 4 in project(portal).nodes and 4 not in project(portal).supports
    assert portal.dialogs.asked[-1][2] == "Delete the support at node 4?"
    click(qtbot, portal, ("load", 1, (1, 2)))
    portal.dialogs.answers.append(("confirm", True))
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    assert 2 in project(portal).nodes and 2 not in project(portal).node_loads
    click(qtbot, portal, ("load", 2, (1, 2)))
    portal.dialogs.answers.append(("confirm", True))
    ribbon_button(portal, "Geometry", "Delete").click()
    assert 2 in project(portal).members and 2 not in project(portal).member_loads


def test_a_support_row_chosen_and_then_the_node_picked_in_the_view_deletes_the_node(portal, qtbot):
    open_groups(portal)
    click(qtbot, portal, ("support", 4))
    portal.view.viewport.picked.emit(("node", 4))
    portal.dialogs.answers.append(("confirm", True))
    portal.delete_selected()
    assert 4 not in project(portal).nodes and 3 not in project(portal).members


def test_a_section_that_members_use_cannot_be_deleted_and_says_so(portal):
    portal.select(("section", "IPE 300"))
    revision = portal.session.revision
    assert portal.delete_selected() is False
    assert portal.dialogs.asked == []  # refused before asking, the reason in the status bar
    assert "IPE 300" in status(portal) and portal.session.revision == revision
    portal.session.edit("x", lambda p: p.add_section("Spare", SectionDef("circle", {"d": 0.1})))
    portal.select(("section", "Spare"))
    portal.dialogs.answers.append(("confirm", True))
    assert portal.delete_selected() and "Spare" not in project(portal).sections


def test_several_selected_are_deleted_in_one_edit(portal):
    portal.select(many("member", 1, 3))
    portal.dialogs.answers.append(("confirm", True))
    portal.delete_selected()
    assert set(project(portal).members) == {2}
    assert status(portal) == "Deleted members 1 and 3."


# ---- while an analysis runs ----------------------------------------------------------------------

@pytest.fixture
def running(window, qtbot):
    window.jobs.runner = ManualRunner()
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):
        window.activateWindow()
    window.select(("member", 2))
    window.run_analysis()
    assert window.jobs.running
    return window


def test_nothing_can_be_edited_while_an_analysis_runs(running):
    assert panel(running).body.fields == {}  # every field is read-only
    assert panel(running).section("definition").rows[0].line.kind == "box"
    for kind in editing.FORM_KINDS:
        running.add_part(kind)  # what a key or a script would do: the buttons are off
        assert running.new_form is None and status(running) == WAIT
    for action in running.editing_actions:
        assert not action.isEnabled() and action.toolTip() == WAIT
    revision = running.session.revision
    assert running.delete_selected() is False and status(running) == WAIT
    assert running.session.revision == revision
    running.set_self_weight(False)
    assert running.session.revision == revision and running.self_weight_action.isChecked()
    running._field_committed("members.section", "HEB 200")
    assert running.session.revision == revision


def test_a_load_case_and_a_combination_are_read_only_while_an_analysis_runs(window):
    window.jobs.runner = ManualRunner()
    window.session.load(with_combinations())
    window.run_analysis()
    window.select(("load_case", 2))
    assert panel(window).body.fields == {}
    window.select(("combination", 1))
    assert panel(window).body.fields == {}
    assert not panel(window).section("total").rows[-1].cells[0].isEnabled()


def test_when_the_analysis_ends_the_fields_and_commands_are_back(running):
    end_run(running)
    assert "members.section" in panel(running).body.fields
    assert all(a.isEnabled() and a.toolTip() != WAIT for a in running.editing_actions)


def test_a_new_form_open_when_an_analysis_starts_is_dropped(window, qtbot):
    window.jobs.runner = ManualRunner()
    window.new_example("Portal frame (2D)")
    window.add_part("node")
    assert window.new_form is not None
    window.run_analysis()
    assert window.new_form is None and panel(window).body.fields == {}


# ---- what an edit does to the rest ---------------------------------------------------------------

def test_an_edit_makes_every_study_out_of_date_and_the_view_draws_its_results_greyed(portal):
    portal.run_all()
    assert all(portal.studies.state_of(s) == runs.DONE for s in project(portal).studies)
    shown = len(portal.view.viewport.calls)
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "0.25")
    assert all(portal.studies.state_of(s) == runs.STALE for s in project(portal).studies)
    assert portal.session.study_results == {}
    assert all(portal.session.stale_of(s) for s in project(portal).studies)
    assert len(portal.view.viewport.calls) > shown
    assert "The results are out of date." in status(portal)
    assert portal.view.stale is not None  # the results the view has are greyed


def test_an_edit_is_logged_and_saved_and_reopened_with_the_file(portal, tmp_path):
    portal.select(("member", 2))
    choose(portal, "members.section", "HEB 200")
    portal.add_part("node")
    type_into(field(portal, "nodes.x"), "12", key=Qt.Key.Key_Return)
    assert "Updated member 2." in portal.results_panel.log.toPlainText()
    target = tmp_path / "edited.json"
    portal.dialogs.answers.append(("save_path", str(target)))
    portal.save_as()
    portal.new_example("Cantilever beam")
    portal.open(target)
    assert project(portal).members[2].section == "HEB 200" and project(portal).nodes[5][0] == 12.0
    assert not portal.session.dirty


def test_the_self_weight_button_toggles_the_models_self_weight(portal):
    assert project(portal).self_weight and portal.self_weight_action.isChecked()
    portal.self_weight_action.trigger()
    assert not project(portal).self_weight and status(portal) == (
        "Self-weight not included.")
    assert not portal.self_weight_action.isChecked()
    portal.self_weight_action.trigger()
    assert project(portal).self_weight and portal.self_weight_action.isChecked()
    assert status(portal).startswith("Self-weight included.")
    portal.dialogs.answers.append(("ask_save", "discard"))
    portal.new_example("Cantilever beam")  # without it: the button follows the project
    assert not portal.self_weight_action.isChecked()


def test_the_focus_goes_where_it_was_through_an_edit_and_the_order_holds(portal):
    portal.select(("member", 2))
    first = field(portal, "members.start")
    first.setFocus(Qt.FocusReason.TabFocusReason)
    order = []
    for _ in range(4):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        widget = QApplication.focusWidget()
        order.append(getattr(getattr(widget, "control", None), "key", type(widget).__name__))
    assert order == ["members.end", "members.roll", "members.shear", "Heading"]
    type_into(field(portal, "members.end"), "4", key=Qt.Key.Key_Tab)  # an edit on the way
    assert project(portal).members[2].end == 4
    assert QApplication.focusWidget() is field(portal, "members.roll")


def test_every_part_kind_can_be_added_from_its_ribbon_button(portal):
    expected = {"node": "Added node 5.", "member": "Added member 4."}
    portal.select(many("node", 1, 3))
    for kind in ("node", "member"):
        portal.add_actions[kind].trigger()
        if kind == "node":
            type_into(field(portal, "nodes.x"), "20", key=None)
        QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                         Qt.MouseButton.LeftButton)
        assert status(portal) == expected[kind]
        portal.select(many("node", 1, 3))
    assert 4 in project(portal).members


def test_the_whole_of_a_model_is_built_from_nothing_with_the_forms_alone(window, qtbot):
    """The portal frame of the examples, built in an empty project through the New forms,
    Properties' fields and the ribbon's switches, and solved: the golden file's numbers."""
    import golden

    from flexus.app import reports

    from .edits import edit

    with qtbot.waitActive(window):
        window.activateWindow()
    window.new()
    assert len(project(window).nodes) == 0 and "Steel" in project(window).materials

    def fill(kind, **values):
        window.add_part(kind)
        for key, text in values.items():
            column = key.split(".")[1] if "." in key else key
            name = f"{editing.FORM_SPEC[kind]}.{column}"
            widget = field(window, name)
            if isinstance(widget, SelectBox):
                choose(window, name, text)
            else:
                type_into(field(window, name), text, key=None)
        QTest.mouseClick(panel(window).section("definition").rows[-1].cells[0],
                         Qt.MouseButton.LeftButton)
        assert panel(window).doc.kind != f"new:{kind}", errors_of(window)

    for name, (a, iy, iz, j, cy, cz) in (("HEB 200", (7808, 56.96, 20.03, 0.5928, 100, 100)),
                                         ("IPE 300", (5381, 83.56, 6.038, 0.2012, 75, 150))):
        window.add_part("section")
        type_into(field(window, "sections.name"), name, key=None)
        choose(window, "sections.shape", "General (type in properties)")
        for key, text in (("A", a), ("Iy", iy), ("Iz", iz), ("J", j), ("cy", cy), ("cz", cz)):
            type_into(field(window, f"sections.{key}"), str(text), key=None)
        QTest.keyClick(field(window, "sections.cz"), Qt.Key.Key_Return)
        assert window.selection == ("section", name)
    for x, z in ((0, 0), (0, 4), (6, 4), (6, 0)):
        fill("node", x=str(x), z=str(z))
    for a, b, section in ((1, 2, "HEB 200"), (2, 3, "IPE 300"), (4, 3, "HEB 200")):
        window.select(("many", (("node", a), ("node", b))))
        window.add_part("member")
        choose(window, "members.section", section)
        QTest.keyClick(field(window, "members.roll"), Qt.Key.Key_Return)
    for node in (1, 4):
        window.select(("node", node))
        window.add_part("support")
        QTest.keyClick(field(window, "supports.node"), Qt.Key.Key_Return)
    window.select(("node", 2))
    fill("node_load", fx="10")
    window.select(("member", 2))
    fill("member_load", wz="-15")
    window.self_weight_action.trigger()
    edit(window, planar=True)
    project(window).title = "Portal frame"
    window.run_all()
    assert all(window.studies.state_of(s) == runs.DONE for s in project(window).studies)
    case = next(c for c in golden.cases() if c.name == "portal_frame")
    solved = golden.from_app(project(window), reports.analyze(project(window)))
    assert not golden.compare(golden.read(case), solved)
    shown = window.session.results_of(1).static  # and the window's own run says as much
    assert shown.peak_stress and max(abs(v[2]) for v in shown.displacements.values()) > 0


# ---- a large model -------------------------------------------------------------------------------

def timed(function):
    import time

    started = time.perf_counter()
    function()
    return time.perf_counter() - started


def test_editing_a_model_of_20000_members_through_the_window_is_quick(window, qtbot):
    from .test_browser_fixes import big

    with qtbot.waitActive(window):
        window.activateWindow()
    window.session.load(big(20_000, sections=2))
    window.select(("member", 500))
    assert timed(lambda: type_into(field(window, "members.roll"), "5")) < 1.0
    assert project(window).members[500].roll == 5.0
    window.select(many("member", *range(1, 1001)))
    assert panel(window).title.text() == "1000 members"
    assert field(window, "members.section").control.mixed
    assert timed(lambda: choose(window, "members.section", "Box0")) < 1.0
    assert {project(window).members[m].section for m in range(1, 1001)} == {"Box0"}
    assert status(window) == "Updated 500 members."  # the half that did not have Box0 already
    window.select(("node", 7))

    def add_a_member():
        window.select(many("node", 5, 9))
        window.add_part("member")
        QTest.keyClick(field(window, "members.id"), Qt.Key.Key_Return)

    assert timed(add_a_member) < 1.0
    assert project(window).members[20_001].end == 9
    window.select(("node", 10_000))
    window.dialogs.answers.append(("confirm", True))
    assert timed(window.delete_selected) < 1.0
    assert 10_000 not in project(window).nodes
    assert timed(lambda: window.select(("member", 12_345))) < 0.5  # Properties as quick as U4's


# ---- what is typed is committed before anything else acts ---------------------------------------

def typed_x(window, text="7"):
    """Select node 2 and type ``text`` in its X without pressing Return."""
    window.select(("node", 2))
    type_into(field(window, "nodes.x"), text, key=None)
    return field(window, "nodes.x")


def test_what_is_typed_is_committed_before_a_ribbon_add_opens_its_form(portal):
    typed_x(portal)
    ribbon_button(portal, "Geometry", "Member").click()  # was: a KeyError in the rebuild
    assert project(portal).nodes[2][0] == 7.0 and status(portal) != WAIT
    assert portal.new_form is not None and portal.new_form.kind == "member"


def test_what_is_typed_is_committed_before_the_selection_moves(portal):
    typed_x(portal)
    portal.select(("node", 3))  # was: node 3 took node 2's X
    assert project(portal).nodes[2][0] == 7.0 and project(portal).nodes[3][0] == 6.0
    portal.select(("node", 2))
    type_into(field(portal, "nodes.y"), "0.5", key=None)
    portal.view.viewport.picked.emit(("node", 4))  # a pick in the 3D view
    assert project(portal).nodes[2][1] == 0.5 and project(portal).nodes[4][1] == 0.0


def test_what_is_typed_is_in_the_file_that_is_saved_and_the_project_is_then_clean(portal, tmp_path):
    path = tmp_path / "p.json"
    portal.session.save_as(path)
    typed_x(portal)
    assert portal.save() is True  # was: wrote the old X, and the project read clean
    assert '"x": 7.0' in path.read_text() or '"x":7.0' in path.read_text().replace(" ", "")
    assert not portal.session.dirty


def test_what_is_typed_makes_the_project_ask_before_an_example_replaces_it(portal, dialogs):
    typed_x(portal)
    dialogs.answers.append(("ask_save", "discard"))  # was: replaced it with no question
    portal.new_example(next(name for name in templates.EXAMPLES if "Portal" not in name))
    assert dialogs.asked[-1][0] == "ask_save"


def test_what_is_typed_is_solved_when_run_is_pressed(window, qtbot):
    window.jobs.runner = ManualRunner()
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):
        window.activateWindow()
    typed_x(window)
    window.run_action.trigger()
    assert window.jobs.running and project(window).nodes[2][0] == 7.0  # was: solved the old one


def test_a_refused_value_stops_the_command_and_stays_with_its_reason(portal):
    typed_x(portal, "abc")
    ribbon_button(portal, "Geometry", "Member").click()
    assert portal.new_form is None and not portal.session.dirty
    box = field(portal, "nodes.x")
    assert box.text() == "abc" and box.error and "nodes.x" in errors_of(portal)
    assert portal.delete_selected() is False and portal.dialogs.asked == []
    assert portal.save() is False and not portal.session.dirty


def test_moving_on_from_a_refused_value_shows_why_first_and_goes_the_second_time(portal):
    typed_x(portal, "abc")
    portal.select(("node", 3))
    assert portal.selection == ("node", 2) and field(portal, "nodes.x").text() == "abc"
    assert "nodes.x" in errors_of(portal)
    portal.select(("node", 3))
    assert portal.selection == ("node", 3) and errors_of(portal) == {}


def test_a_commit_for_fields_that_were_dropped_or_for_another_selection_is_ignored(portal):
    portal.select(("node", 2))
    old = field(portal, "nodes.x")
    portal.select(("node", 3))
    old.setText("9")
    old.commit()  # fired after the selection moved: node 3 does not take it
    assert project(portal).nodes[3][0] == 6.0 and project(portal).nodes[2][0] == 0.0
    assert old.built_for == ("node", 2) and field(portal, "nodes.x").built_for == ("node", 3)


# ---- the keyboard coming back ------------------------------------------------------------------

@pytest.mark.parametrize("reason", [Qt.FocusReason.ActiveWindowFocusReason,
                                    Qt.FocusReason.PopupFocusReason])
def test_the_keyboard_coming_back_does_not_reload_what_was_typed(portal, reason):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent
    box = typed_x(portal)
    QApplication.sendEvent(box, QFocusEvent(QEvent.Type.FocusIn, reason))
    assert box.text() == "7"
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert project(portal).nodes[2][0] == 7.0


def test_typing_what_the_row_shows_of_a_longer_value_is_an_edit(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "1.23456")
    assert field(portal, "nodes.x").shown == "1.235"
    type_into(field(portal, "nodes.x"), "1.235")
    assert project(portal).nodes[2][0] == 1.235


def test_a_minus_sign_from_the_display_is_read_as_one(portal):
    portal.select(("member_load", (1, 2)))
    box = field(portal, "member_loads.wz")
    box.setFocus(Qt.FocusReason.TabFocusReason)
    box.setText("\u221220")  # typed keys of this character crash the offscreen platform
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert errors_of(portal) == {} and project(portal).member_loads[2].wz == -20000.0


# ---- the New section form and a section's shape -------------------------------------------------

def test_the_new_section_form_has_its_size_rows_from_the_start(portal):
    portal.select(None)
    portal.add_part("section")
    assert {"sections.name", "sections.shape", "sections.b", "sections.h"} <= set(
        panel(portal).body.fields)
    assert [r.label for r in editing.form_rows(portal.new_form)] == [
        "Name", "Shape", "Width b", "Depth h"]
    type_into(field(portal, "sections.name"), "R2", key=None)
    type_into(field(portal, "sections.b"), "100", key=None)
    type_into(field(portal, "sections.h"), "200", key=Qt.Key.Key_Return)
    assert project(portal).sections["R2"].params == {"b": 0.1, "h": 0.2}


@pytest.fixture
def boxed(portal):
    portal.session.edit("x", lambda p: p.add_section("Box", SectionDef("rectangle", {
        "b": 0.1, "h": 0.2})))
    portal.select(("section", "Box"))
    return portal


def test_choosing_another_shape_shows_its_sizes_empty_and_changes_nothing_yet(boxed):
    revision = boxed.session.revision
    choose(boxed, "sections.shape", "Pipe (round tube)")
    assert boxed.session.revision == revision and errors_of(boxed) == {}
    assert {"sections.d", "sections.t"} <= set(panel(boxed).body.fields)
    assert "sections.b" not in panel(boxed).body.fields
    assert field(boxed, "sections.d").text() == "" and field(boxed, "sections.t").text() == ""
    assert field(boxed, "sections.shape").full == "Pipe (round tube)"  # the shape, pending
    assert QApplication.focusWidget() is field(boxed, "sections.d")


def test_the_shape_changes_in_one_edit_once_the_required_sizes_are_typed(boxed):
    choose(boxed, "sections.shape", "Pipe (round tube)")
    revision = boxed.session.revision
    type_into(field(boxed, "sections.d"), "100", key=Qt.Key.Key_Tab)
    assert boxed.session.revision == revision  # the wall is still to come
    type_into(field(boxed, "sections.t"), "5")
    assert boxed.session.revision == revision + 1  # one edit
    section = project(boxed).sections["Box"]
    assert section.shape == "pipe" and section.params == {"d": 0.1, "t": 0.005}
    assert status(boxed) == "Updated section Box." and boxed.pending_shape is None
    assert field(boxed, "sections.shape").full == "Pipe (round tube)"


def test_a_refused_size_of_a_pending_shape_shows_in_place_and_keeps_it_pending(boxed):
    choose(boxed, "sections.shape", "Circle (solid)")
    type_into(field(boxed, "sections.d"), "-5")
    assert "sections.d" in errors_of(boxed) and project(boxed).sections["Box"].shape == (
        "rectangle")
    assert boxed.pending_shape is not None


def test_a_pending_shape_goes_with_escape_the_old_shape_or_leaving(boxed, portal):
    choose(boxed, "sections.shape", "Circle (solid)")
    QTest.keyClick(field(boxed, "sections.d"), Qt.Key.Key_Escape)
    assert boxed.pending_shape is None and "sections.b" in panel(boxed).body.fields
    choose(boxed, "sections.shape", "Circle (solid)")
    choose(boxed, "sections.shape", "Rectangle (solid)")  # the shape it has: back
    assert boxed.pending_shape is None and "sections.b" in panel(boxed).body.fields
    choose(boxed, "sections.shape", "Circle (solid)")
    boxed.select(("node", 1))
    boxed.select(("section", "Box"))
    assert boxed.pending_shape is None and "sections.b" in panel(boxed).body.fields
    assert project(boxed).sections["Box"].shape == "rectangle"
    choose(boxed, "sections.shape", "Circle (solid)")
    boxed.browser_panel.tree.setFocus()  # the keyboard leaves the panel
    assert boxed.pending_shape is None and "sections.b" in panel(boxed).body.fields


# ---- selects and ticks pressed while another field holds text ---------------------------------

def open_menus():
    from PySide6.QtWidgets import QMenu
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and w.isVisible()]


def test_pressing_a_select_commits_the_field_that_holds_text_and_opens_the_rebuilt_box(
        portal, qtbot):
    portal.select(("member", 1))
    type_into(field(portal, "members.roll"), "15", key=None)
    box = field(portal, "members.section")
    QTest.mouseClick(box, Qt.MouseButton.LeftButton)
    assert project(portal).members[1].roll == 15.0
    assert field(portal, "members.section") is not box  # the boxes were rebuilt
    qtbot.waitUntil(lambda: bool(open_menus()), timeout=2000)
    new = field(portal, "members.section")
    assert new.menu is not None and box.menu is None  # the dropped one was never touched
    assert open_menus()[0].pos() == new.mapToGlobal(QPoint(0, new.height()))
    open_menus()[0].hide()


def test_pressing_a_select_while_a_refusal_stands_opens_nothing(portal, qtbot):
    portal.select(("node", 1))
    type_into(field(portal, "nodes.x"), "abc", key=None)
    QTest.mouseClick(field(portal, "supports.type"), Qt.MouseButton.LeftButton)
    qtbot.wait(30)
    assert field(portal, "supports.type").menu is None and not open_menus()
    assert "nodes.x" in errors_of(portal) and field(portal, "nodes.x").text() == "abc"
    assert field(portal, "nodes.x").hasFocus()  # the field has the keyboard back


def test_pressing_a_tick_commits_the_field_that_holds_text_and_toggles_it(portal, qtbot):
    portal.select(("node", 1))
    type_into(field(portal, "nodes.x"), "0.5", key=None)
    tick = field(portal, "supports.rx")
    held = "rx" in project(portal).supports[1]
    QTest.mouseClick(tick, Qt.MouseButton.LeftButton, pos=QPoint(5, tick.height() // 2))
    qtbot.waitUntil(lambda: ("rx" in project(portal).supports[1]) is not held, timeout=2000)
    assert project(portal).nodes[1][0] == 0.5 and errors_of(portal) == {}


# ---- deleting, again ---------------------------------------------------------------------------

def ctrl_click_row(qtbot, window, key):
    rect = rect_of(window, key)
    qtbot.mouseClick(tree_of(window).viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ControlModifier, QPoint(rect.center().x(),
                                                                 rect.center().y()))


def test_delete_in_the_browser_on_one_of_several_selected_deletes_them_all(portal, qtbot,
                                                                         monkeypatch):
    open_groups(portal)
    click(qtbot, portal, ("node", 1))
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier.ControlModifier))
    ctrl_click_row(qtbot, portal, ("node", 4))
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier.NoModifier))
    assert portal.selection == ("many", (("node", 1), ("node", 4)))
    portal.dialogs.answers.append(("confirm", False))
    QTest.keyClick(tree_of(portal), Qt.Key.Key_Delete)
    assert portal.dialogs.asked[-1][2].startswith("Delete nodes 1 and 4")  # was: node 4 alone
    assert portal.selection == ("many", (("node", 1), ("node", 4)))


def test_delete_on_a_release_row_removes_the_releases_only(portal, qtbot):
    portal.session.edit("x", lambda p: setattr(p.members[3], "releases", "start"))
    open_groups(portal)
    click(qtbot, portal, ("release", 3))
    portal.dialogs.answers.append(("confirm", True))
    QTest.keyClick(tree_of(portal), Qt.Key.Key_Delete)
    assert portal.dialogs.asked[-1][2] == "Remove member 3's end releases?"
    assert 3 in project(portal).members and project(portal).members[3].releases == "none"
    assert status(portal) == "Removed member 3's end releases."


def test_a_section_or_material_in_use_is_refused_before_anything_is_asked(portal):
    portal.select(("material", "Steel"))
    assert portal.delete_selected() is False
    assert portal.dialogs.asked == [] and "Steel" in status(portal)


# ---- wording -----------------------------------------------------------------------------------

def test_the_new_forms_say_select_it_not_select_it_in_the_table(portal):
    portal.select(("node", 1))
    portal.add_part("support")
    portal.confirm_new()
    assert errors_of(portal) == {"supports.node": "Node 1 already has a support. "
                                                  "Select it to change it."}


def test_renaming_with_tab_keeps_the_selection_and_the_keyboard_goes_on(portal):
    portal.select(("material", "Steel"))
    type_into(field(portal, "materials.name"), "S355", key=Qt.Key.Key_Tab)
    assert portal.selection == ("material", "S355")
    widget = QApplication.focusWidget()
    assert getattr(getattr(widget, "control", None), "key", None) == "materials.grade"
    type_into(field(portal, "materials.name"), "S275")
    assert portal.selection == ("material", "S275")
    assert field(portal, "materials.name").hasFocus()


def test_a_scrollbar_appearing_keeps_what_is_typed_its_refusal_and_the_keyboard(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "abc")
    assert field(portal, "nodes.x").error
    scroll = panel(portal)
    scroll.resize(scroll.width() - 17, scroll.height())  # as a scrollbar's room does
    scroll.body._lay_out()
    box = field(portal, "nodes.x")
    assert box.text() == "abc" and box.error and "nodes.x" in errors_of(portal)
    assert box.hasFocus()
    assert " ".join(c.full for c in rows_of(portal)["Position"]._error_cells)

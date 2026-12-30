"""The Loads tab (docs/design/mockups/LoadCases and Combinations .dc.html), through its real
widgets: the way from loads to an envelope that the guide tells, the New forms of a load case
and a combination, Generate and its one step of Undo, the Load cases and Combinations tables
with their rows and the selection, Self-weight's tip, the right-click menus of the Browser's
rows, what an analysis that runs turns off, and the example that opens with load cases. What
they look like is test_loads_tab_look.py's; the dialog itself is test_generate.py's.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest

from flexus.app import generating
from flexus.core.combinations import Options, generate
from flexus.core.model.project import LoadCase, NodeLoad, StudyLoads
from flexus.gui.qt.browser import RowRole
from flexus.gui.qt.window import WAIT, WEIGHT_TIP
from test_load_cases import frame, with_combinations

from .edits import edit
from .runners import ManualRunner
from .test_browser import index_of, tree_of
from .test_editing_window import (choose, errors_of, field, panel, project, ribbon_button, rows_of,
                                  status, type_into)
from .test_tables_window import click_cell, no_held_keys, pump, shown  # noqa: F401 (a fixture)


@pytest.fixture
def framed(window, qtbot):
    """The window with the portal frame's loads in three load cases, Self-weight, Floor
    5 kN/m² and Wind, and no combinations."""
    window.session.load(frame())
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def answer_of(project, options=None):
    """What the Generate combinations dialog gives with ``options`` for ``project``."""
    options = options or Options()
    return generating.Answer({}, generate(project.load_cases, options).combinations, options)


def add(window):
    """Press the New form's Add."""
    row = panel(window).body.sections[-1].rows[-1]
    QTest.mouseClick(row.cells[0], Qt.MouseButton.LeftButton)


def menu_of(window, key):
    """Right-click the Browser's row ``key``: the actions of the menu it opens, by their text,
    or None if it has no menu."""
    tree, index = tree_of(window), index_of(window, key)
    parent = index.parent()
    while parent.isValid():
        tree.expand(parent)
        parent = parent.parent()
    tree.scrollTo(index)
    tree.close_menu()
    spot = tree.visualRect(index).center()
    tree.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, spot,
                                            tree.viewport().mapToGlobal(spot)))
    return tree.menu and {action.text(): action for action in tree.menu.actions()}


def choose_from(window, key, *names):
    """Choose the command ``names`` of the menu of the Browser's row ``key``: its text, after
    that of the menu it is under, if it is under one."""
    actions = menu_of(window, key)
    for name in names[:-1]:
        actions = {action.text(): action for action in actions[name].menu().actions()}
    actions[names[-1]].trigger()
    tree_of(window).close_menu()


# ---- from loads to an envelope -------------------------------------------------------------------

def test_the_five_steps_of_the_guide_go_from_loads_to_an_envelope(window):
    """The steps of docs/load-cases.md, by the commands that it names."""
    window.new_example("Portal frame (2D)")  # its loads are in the one load case, Load case 1
    ribbon_button(window, "Loads", "New case").click()
    type_into(field(window, "load_cases.name"), "Wind", key=None)
    choose(window, "load_cases.type", "Wind")
    add(window)
    window.select(("load_case", 1))
    choose(window, "load_cases.type", "Live")
    window.select(("load_case", 2))
    window.select(("node", 2))
    ribbon_button(window, "Loads", "Point load").click()
    type_into(field(window, "node_loads.fx"), "8")  # Return is Add
    assert project(window).load_cases[2].node_loads == {2: NodeLoad(fx=8e3)}
    window.dialogs.answers.append(("generate", answer_of))
    ribbon_button(window, "Loads", "Generate").click()
    edit(window, loads=StudyLoads("envelope", "strength"))  # Studies ▸ Settings
    window.run_action.trigger()
    assert index_of(window, ("study", 1)).data(RowRole).subtitle == "Finished · 4 combinations"
    window.select(("member", 2))
    # the beam is pressed least by the wind alone, and most by the live load with the wind
    assert [name for name, _ in rows_of(window)["N"].line.links] == ["ULS-4", "ULS-1"]


# ---- a new load case and a new combination ------------------------------------------------------

def test_a_new_load_case_is_selected_and_new_loads_go_into_it(window, qtbot):
    window.new_example("Portal frame (2D)")
    window.select(("node", 2))
    ribbon_button(window, "Loads", "New case").click()
    assert panel(window).title.text() == "New load case"
    assert field(window, "load_cases.name").text() == "Load case 2"
    type_into(field(window, "load_cases.name"), "Wind", key=None)
    choose(window, "load_cases.type", "Wind")  # which has no categories: what is typed stays
    assert field(window, "load_cases.name").text() == "Wind"
    assert "load_cases.category" not in panel(window).body.fields
    add(window)
    assert status(window).startswith("Added load case Wind.")
    assert window.selection == ("load_case", 2) and project(window).current_case == 2
    window.add_part("node_load")
    assert field(window, "node_loads.case").text() == "Wind"
    window.undo()  # the one step takes the load case back, and what was current is again
    assert list(project(window).load_cases) == [1] and project(window).current_case == 1
    assert window.selection is None
    window.redo()
    assert project(window).load_cases[2].name == "Wind"


def test_a_new_form_stays_open_with_what_is_typed_as_an_undo_changes_what_it_asks(window):
    window.new_example("Portal frame (2D)")
    window.bridge.edit("Add load case Wind", lambda project: project.add_load_case(
        LoadCase("Wind", "wind")), "Added load case Wind.")
    window.add_part("node_load")
    assert field(window, "node_loads.case").text() == "Load case 1"
    choose(window, "node_loads.case", "Wind")
    type_into(field(window, "node_loads.fx"), "7", key=None)
    window.undo()  # and there is one left, which isn't asked for
    assert panel(window).title.text() == "New point load"
    assert "node_loads.case" not in panel(window).body.fields
    assert field(window, "node_loads.fx").text() == "7"
    window.redo()
    assert field(window, "node_loads.case").text() == "Load case 1"
    assert field(window, "node_loads.fx").text() == "7"
    choose(window, "node_loads.case", "Wind")
    add(window)
    assert window.selection == ("node_load", (2, 4))
    assert project(window).load_cases[2].node_loads == {4: NodeLoad(fx=7e3)}

    # a combination's asks for a factor for each load case, those typed staying too
    window.undo(2)
    window.add_part("combination")
    assert "combinations.factor2" not in panel(window).body.fields
    type_into(field(window, "combinations.factor1"), "1.35", key=None)
    type_into(field(window, "combinations.name"), " ", key=None)
    add(window)  # refused: it has no name
    type_into(field(window, "combinations.name"), "Both", key=None)
    window.redo()
    assert [field(window, f"combinations.{key}").text() for key in (
        "name", "factor1", "factor2")] == ["Both", "1.35", ""]
    type_into(field(window, "combinations.factor2"), "1.5", key=None)
    add(window)
    assert project(window).combinations[1].factors == {1: 1.35, 2: 1.5}
    window.session.load(project(window))  # which isn't to be asked about


def test_a_tick_of_a_new_form_can_be_taken_back(window):
    window.new_example("Portal frame (2D)")
    for kind, key in (("load_case", "load_cases.self_weight"), ("member", "members.shear")):
        window.add_part(kind)
        ticked = field(window, key).checked
        for now in (not ticked, ticked):
            QTest.mouseClick(field(window, key), Qt.MouseButton.LeftButton)
            assert field(window, key).checked is now, kind


def test_a_new_combination_is_a_sum_of_the_load_cases_to_change(framed):
    ribbon_button(framed, "Loads", "New combination").click()
    assert [view.section.title for view in panel(framed).body.sections] == [
        "Definition", "Factors"]
    assert [field(framed, f"combinations.factor{k}").text() for k in (1, 2, 3)] == ["1"] * 3
    type_into(field(framed, "combinations.name"), "ULS", key=None)
    type_into(field(framed, "combinations.factor2"), "x", key=None)
    add(framed)
    assert "must be a number" in errors_of(framed)["combinations.factor2"]
    type_into(field(framed, "combinations.factor2"), "1.5")  # Return is Add
    assert framed.selection == ("combination", 1)
    made = project(framed).combinations[1]
    assert (made.name, made.purpose, made.factors) == ("ULS", "strength", {1: 1, 2: 1.5, 3: 1})
    framed.undo()
    assert not project(framed).combinations and framed.selection is None


# ---- Generate -----------------------------------------------------------------------------------

def test_generate_adds_the_combinations_in_one_step_of_undo(framed):
    framed.dialogs.answers.append(("generate", None))
    ribbon_button(framed, "Loads", "Generate").click()
    assert not project(framed).combinations and not framed.session.can_undo  # cancelled
    framed.dialogs.answers.append(("generate", answer_of))
    ribbon_button(framed, "Loads", "Generate").click()
    assert len(project(framed).combinations) == 15
    assert status(framed) == (
        "Added 15 combinations. Study settings choose which of them a study runs.")
    assert framed.undo_action.toolTip() == "Undo Generate combinations (Ctrl+Z)"
    framed.undo()
    assert not project(framed).combinations and not framed.session.can_undo


def test_generate_says_no_more_once_a_study_runs_a_combination(window):
    window.session.load(with_combinations())
    window.new_study("static", StudyLoads("combination", 1))
    window.dialogs.answers.append(("generate", answer_of))
    window.generate_combinations()
    assert status(window) == "Added 15 combinations."


# ---- Self-weight's tip --------------------------------------------------------------------------

def test_self_weights_tip_names_its_load_case_where_there_are_several(window):
    window.new_example("Portal frame (2D)")
    assert window.self_weight_action.toolTip() == WEIGHT_TIP
    window.session.load(frame())
    assert window.self_weight_action.toolTip() == f"{WEIGHT_TIP}. In Self-weight."
    window.self_weight_action.trigger()
    assert not project(window).self_weight and window.self_weight_action.toolTip() == WEIGHT_TIP


# ---- the tables ---------------------------------------------------------------------------------

def test_the_combinations_table_opens_from_the_ribbon_and_generates(framed):
    ribbon_button(framed, "Loads", "Table").click()
    page = framed.table_pages["combinations"]
    assert framed.results_panel.current_model_title() == "Combinations"
    assert [button.text() for button in page.strip.buttons] == ["Generate…", "Add", "Delete"]
    assert page.strip.count_text() == "0 combinations"
    framed.dialogs.answers.append(("generate", answer_of))
    page.strip.generate.click()
    assert page.strip.count_text() == "15 combinations"
    assert framed.table_item.text() == "Combinations: 15 rows"
    assert [shown(page, 3, key) for key in ("name", "purpose", "factor1", "factor3", "origin")] == [
        "ULS-3", "Strength (ULS)", "1.35", "–", "6.10 · Floor, no wind"]
    page.strip.add.click()
    assert panel(framed).title.text() == "New combination"


def test_a_row_of_the_combinations_and_what_is_selected_are_the_same(window):
    window.session.load(with_combinations())
    page = window.open_table("combinations")
    click_cell(page, 2, "name")
    assert window.selection == ("combination", 2) and window.selected.text() == "ULS-2 selected"
    window.select(("combination", 4))
    assert page.selected_keys() == [4]
    click_cell(page, 6, "name", Qt.KeyboardModifier.ShiftModifier)
    assert page.selected_keys() == [4, 5, 6] and window.selection == ("combination", 4)
    page.strip.delete.click()  # generated ones come back when generated again: nothing to ask
    assert [k for k in (4, 5, 6) if k in project(window).combinations] == []
    assert window.selection is None


def test_the_combinations_columns_are_not_squeezed_by_many_load_cases(window):
    project = with_combinations()
    window.session.load(project)
    view = window.open_table("combinations").view

    def widths():
        return [view.columnWidth(i) for i in range(len(view.columns))]

    assert sum(widths()) == 660  # the mockup's least, for its three load cases, in this window
    for k in range(7):
        project.add_load_case(LoadCase(f"Temperature {k}", "other"))
    window.session.load(project)
    assert len(widths()) == 13
    assert all(w >= column.width for w, column in zip(widths(), view.columns, strict=True))


def test_a_row_of_the_load_cases_makes_its_load_case_the_current_one(framed):
    page = framed.open_table("load_cases")
    assert not any(b.text() == "Generate…" for b in page.strip.buttons)
    click_cell(page, 3, "name")
    assert framed.selection == ("load_case", 3) and project(framed).current_case == 3
    framed.select(("load_case", 2))
    assert page.selected_keys() == [2]
    page.strip.add.click()
    assert panel(framed).title.text() == "New load case"
    framed.cancel_new()
    framed.dialogs.answers.append(("confirm", True))
    page.strip.delete.click()
    assert framed.dialogs.asked.pop()[2] == "Delete load case Floor 5 kN/m² and its load?"
    assert list(project(framed).load_cases) == [1, 3]


# ---- the right-click menus -----------------------------------------------------------------------

LOADS, COMBINATIONS = ("part", "Loads"), ("part", "Combinations")


def test_the_loads_menu_adds_a_load_case_or_a_load(window):
    window.new_example("Portal frame (2D)")
    assert list(menu_of(window, LOADS)) == ["New load case…", "New point load…",
                                            "New member load…"]
    for text, title in (("New load case…", "New load case"), ("New point load…", "New point load"),
                        ("New member load…", "New member load")):
        choose_from(window, LOADS, text)
        assert panel(window).title.text() == title
    # with one load case and no combination, the loads under it have no menu, as before
    assert menu_of(window, ("load", 1, (1, 2))) is None


def test_a_load_cases_menu_adds_a_load_to_it_where_the_selection_is(framed):
    assert list(menu_of(framed, ("case", 2))) == ["New point load…", "New member load…",
                                                  "Add a study of it", "Delete"]
    framed.select(("node", 3))
    choose_from(framed, ("case", 2), "New point load…")
    assert framed.selection == ("load_case", 2) and project(framed).current_case == 2
    assert field(framed, "node_loads.case").text() == "Floor 5 kN/m²"
    assert field(framed, "node_loads.node").text() == "3"
    type_into(field(framed, "node_loads.fz"), "-5")  # Return is Add
    assert framed.selection == ("node_load", (2, 3))
    choose_from(framed, ("case", 3), "New member load…")
    assert field(framed, "member_loads.case").text() == "Wind"


def test_a_load_case_and_a_combination_have_a_study_added_or_are_deleted(window):
    window.session.load(with_combinations())
    window.dialogs.answers.append(("confirm", False))
    choose_from(window, ("case", 3), "Delete")
    assert window.selection == ("load_case", 3) and 3 in project(window).load_cases
    choose_from(window, ("case", 2), "Add a study of it")
    study = project(window).studies[window.current_study]
    assert (study.kind, study.loads) == ("static", StudyLoads("case", 2))
    assert window.selection == ("study", window.current_study)
    assert list(menu_of(window, ("combination", 1))) == ["Add a study of it", "Delete"]
    choose_from(window, ("combination", 1), "Add a study of it")
    assert project(window).studies[window.current_study].loads == StudyLoads("combination", 1)
    choose_from(window, ("combination", 2), "Delete")
    assert 2 not in project(window).combinations


def test_a_load_is_moved_to_another_load_case_and_stays_selected(framed):
    wind = ("load", 1, (3, 2))
    menu = menu_of(framed, wind)
    assert list(menu) == ["Move to", "Delete"]
    assert [(a.text(), a.isCheckable()) for a in menu["Move to"].menu().actions()] == [
        ("Self-weight", False), ("Floor 5 kN/m²", False)]
    page = framed.open_table("node_loads")
    choose_from(framed, wind, "Move to", "Floor 5 kN/m²")
    assert framed.selection == ("node_load", (2, 2)) and page.selected_keys() == [(2, 2)]
    assert field(framed, "node_loads.case").text() == "Floor 5 kN/m²"
    assert framed.undo_action.toolTip() == "Undo Change point load at node 2 in Wind (Ctrl+Z)"
    framed.undo()
    assert list(project(framed).load_cases[3].node_loads) == [2]
    # where there is a load already, it stays, and the status bar says why
    framed.session.edit("Add", lambda p: p.add_node_load(2, NodeLoad(fx=1.0), case=2))
    choose_from(framed, wind, "Move to", "Floor 5 kN/m²")
    assert status(framed) == "Node 2 already has a load in Floor 5 kN/m²."
    assert framed.selection == ("node_load", (3, 2))
    framed.dialogs.answers.append(("confirm", True))
    choose_from(framed, wind, "Delete")
    assert not project(framed).load_cases[3].node_loads


def test_choosing_a_loads_load_case_in_properties_keeps_it_selected(framed):
    page = framed.open_table("node_loads")
    click_cell(page, (3, 2), "node")
    choose(framed, "node_loads.case", "Self-weight")
    assert framed.selection == ("node_load", (1, 2)) and page.selected_keys() == [(1, 2)]
    assert field(framed, "node_loads.case").text() == "Self-weight"


def test_the_combinations_menu_adds_one_generates_and_opens_the_table(window):
    window.session.load(with_combinations())
    for key in (COMBINATIONS, ("combinations", "strength"), ("combinations", "service")):
        assert list(menu_of(window, key)) == ["New combination…", "Generate…", "Open the table"]
    choose_from(window, COMBINATIONS, "New combination…")
    assert panel(window).title.text() == "New combination"
    window.dialogs.answers.append(("generate", None))
    choose_from(window, COMBINATIONS, "Generate…")
    assert window.dialogs.asked.pop()[0] == "generate"
    choose_from(window, ("combinations", "service"), "Open the table")
    assert window.results_panel.current_model_title() == "Combinations"


def test_the_menus_are_off_while_an_analysis_runs(window):
    window.jobs.runner = ManualRunner()
    window.session.load(with_combinations())
    window.run_analysis()
    for key in (LOADS, ("case", 2), ("load", 1, (3, 2)), COMBINATIONS, ("combination", 1)):
        assert not any(action.isEnabled() for action in menu_of(window, key).values()), key
    tree_of(window).close_menu()


# ---- while an analysis runs, and the search -----------------------------------------------------

def test_the_loads_tab_is_off_while_an_analysis_runs(window):
    window.jobs.runner = ManualRunner()
    window.session.load(with_combinations())
    page = window.open_table("combinations")
    window.run_analysis()
    buttons = [b for g in window.ribbon.pages.widget(3).groups for b in g.buttons]
    assert len(buttons) == 7
    assert not any(b.isEnabled() for b in (*buttons, *page.strip.buttons, page.foot))
    assert {b.defaultAction().toolTip() for b in buttons} == {WAIT}
    assert window.generate_combinations() is False and window.dialogs.asked == []
    assert status(window) == WAIT


def test_the_search_finds_the_loads_tabs_commands(window):
    found = {c.name: c.where for c in window._search_commands()}
    assert [found[name] for name in ("New load case", "New combination", "Generate combinations…",
                                     "Combinations table", "Combinations")] == [
        "Loads ▸ Load cases", *["Loads ▸ Combinations"] * 3, "Model ▸ Tables"]


# ---- the example --------------------------------------------------------------------------------

def test_the_footbridge_example_opens_on_its_load_cases_with_the_wind_current(window):
    """Its name in the menu says that it has them, and all is there to look at: the load cases,
    the combinations and studies of their envelope. A new load would go into Wind."""
    item = next(a for a in window.examples.actions() if a.text() == "Footbridge 36 m")
    assert window.examples.toolTipsVisible() and "are load cases" in item.toolTip()
    item.trigger()
    counts = window.browser_panel.counts()
    assert (counts["Loads"], counts["Combinations"]) == ("3 load cases", "15 combinations")
    tree_of(window).expand(index_of(window, LOADS))
    cases = [index_of(window, ("case", lid)).data(RowRole) for lid in (1, 2, 3)]
    assert [(row.label, row.current) for row in cases] == [
        ("Self-weight", False), ("Crowd 5 kN/m²", False), ("Wind", True)]
    assert [index_of(window, ("study", sid)).data(RowRole).label for sid in (1, 2, 3)] == [
        "Static — Strength envelope", "Buckling — Strength envelope", "Modal — 12 modes"]
    window.add_part("member_load")
    assert field(window, "member_loads.case").text() == "Wind"
    assert not window.session.dirty and not window.session.can_undo

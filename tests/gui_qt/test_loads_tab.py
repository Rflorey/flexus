"""The Loads tab (docs/design/mockups/LoadCases and Combinations .dc.html), through its real
widgets: the New forms of a load case and a combination, Generate and its one step of Undo,
the Load cases and Combinations tables with their rows and the selection, Self-weight's tip,
the right-click menus of the Browser's rows, and what an analysis that runs turns off. What
they look like is test_loads_look.py's; the dialog itself is test_generate.py's.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import generating
from flexus.core.combinations import Options, generate
from flexus.core.model.project import StudyLoads
from flexus.gui.qt.window import WAIT, WEIGHT_TIP
from test_load_cases import frame, with_combinations

from .runners import ManualRunner
from .test_editing_window import (choose, errors_of, field, panel, project, ribbon_button, status,
                                  type_into)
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

"""U10: undo and redo in the new window, through its real widgets: the two buttons in the tab
row and their tips, the shortcuts and what a focused text field does with them, every kind of
edit taken back and made again, the study card's Undo for results that are out of date, what an
analysis that runs forbids, and the results coming back in colour. What the buttons and the
greyed results look like is test_undo_look.py's."""

from dataclasses import asdict

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import studies as runs
from flexus.core.model.project import Combination
from flexus.gui.qt.window import NOTHING_TO_REDO, NOTHING_TO_UNDO, WAIT

from .runners import ManualRunner
from .test_browser import RowRole, tree_of
from .test_diagrams_view import shown_diagram
from .test_editing_window import choose, field, panel, project, status, type_into
from .test_tables_window import click_cell, double_click, edit_cell, editor, paste, pump


@pytest.fixture
def portal(window, qtbot):
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


@pytest.fixture
def solved(portal):
    portal.run_analysis()
    assert portal.session.results_of(portal.current_study) is not None
    return portal


def snapshot(window):
    session = window.session
    return asdict(session.project), session.revision, session.dirty


def undo_button(window):
    return window.command_bar.undo_button


def redo_button(window):
    return window.command_bar.redo_button


# ---- the buttons -----------------------------------------------------------------------------

def test_the_buttons_stand_in_the_tab_row_and_say_there_is_nothing_to_undo(portal):
    bar = portal.command_bar
    assert not undo_button(portal).isEnabled() and not redo_button(portal).isEnabled()
    assert undo_button(portal).toolTip() == NOTHING_TO_UNDO
    assert redo_button(portal).toolTip() == NOTHING_TO_REDO
    # left of Run, Undo before Redo, with the rule between them and Run
    xs = [w.mapTo(bar, w.rect().topLeft()).x() for w in (
        undo_button(portal), redo_button(portal), bar.history_rule, bar.run_button)]
    assert xs == sorted(xs) and len(set(xs)) == 4


def test_the_tips_name_what_they_would_undo_and_redo_and_the_key(portal):
    portal.select(("member", 2))
    choose(portal, "members.section", "HEB 200")
    label = portal.session.undo_label
    assert label and undo_button(portal).isEnabled()
    assert undo_button(portal).toolTip() == f"Undo {label} (Ctrl+Z)"
    assert redo_button(portal).toolTip() == NOTHING_TO_REDO
    undo_button(portal).click()
    assert redo_button(portal).isEnabled() and not undo_button(portal).isEnabled()
    assert redo_button(portal).toolTip() == f"Redo {label} (Ctrl+Y)"
    assert undo_button(portal).toolTip() == NOTHING_TO_UNDO


def test_the_status_bar_says_what_was_undone_and_redone(portal):
    portal.select(("member", 2))
    choose(portal, "members.section", "HEB 200")
    label = portal.session.undo_label
    undo_button(portal).click()
    assert status(portal) == f"Undid {label}."
    redo_button(portal).click()
    assert status(portal) == f"Redid {label}."


def test_the_keys_are_the_ones_the_actions_say(portal):
    assert portal.undo_action.shortcuts() == [QKeySequence("Ctrl+Z")]
    assert portal.redo_action.shortcuts() == [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")]


CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier


def key(widget, which, modifiers=CTRL):
    """Press a key on the widget that has the keyboard, in the active window, as a person
    does: Qt looks for a shortcut first, the widget's own text editing before the window's."""
    window = widget.window()
    if QApplication.activeWindow() is not window:
        window.raise_()
        window.activateWindow()
        assert QTest.qWaitForWindowActive(window, 2000), "the window is not active"
    widget.setFocus(Qt.FocusReason.TabFocusReason)
    assert QApplication.focusWidget() is widget
    QTest.keyClick(widget, which, modifiers)
    pump()


def edit_a_section(window):
    window.select(("member", 2))
    choose(window, "members.section", "HEB 200")
    assert project(window).members[2].section == "HEB 200"


def undone(window):
    return project(window).members[2].section != "HEB 200"


@pytest.mark.parametrize("redo", [(Qt.Key.Key_Y, CTRL), (Qt.Key.Key_Z, CTRL | SHIFT)],
                         ids=["Ctrl+Y", "Ctrl+Shift+Z"])
def test_the_keys_undo_and_redo_with_the_3d_view_focused(portal, redo):
    edit_a_section(portal)
    portal.view.setFocus(Qt.FocusReason.TabFocusReason)
    target = QApplication.focusWidget() or portal.view
    key(target, Qt.Key.Key_Z)
    assert undone(portal) and status(portal).startswith("Undid")
    key(target, *redo)
    assert not undone(portal) and status(portal).startswith("Redid")


def test_the_keys_work_from_the_browser_and_a_table(portal):
    edit_a_section(portal)
    key(tree_of(portal), Qt.Key.Key_Z)
    assert undone(portal)
    key(tree_of(portal), Qt.Key.Key_Y)
    assert not undone(portal)
    page = portal.open_table("nodes")
    click_cell(page, 3, "z")
    key(page.view, Qt.Key.Key_Z)
    assert undone(portal)


def test_a_properties_field_after_return_leaves_ctrl_z_to_the_project(portal):
    edit_a_section(portal)
    portal.select(("node", 2))
    box = field(portal, "nodes.x")
    type_into(box, "0.25")  # Return commits; the field keeps the keyboard
    assert project(portal).nodes[2][0] == 0.25
    key(field(portal, "nodes.x"), Qt.Key.Key_Z)
    assert project(portal).nodes[2][0] != 0.25 and not undone(portal)
    key(field(portal, "nodes.x"), Qt.Key.Key_Z)
    assert undone(portal)
    key(field(portal, "nodes.x"), Qt.Key.Key_Y)
    assert not undone(portal) and project(portal).nodes[2][0] != 0.25
    key(field(portal, "nodes.x"), Qt.Key.Key_Z, CTRL | SHIFT)
    assert project(portal).nodes[2][0] == 0.25


def test_a_properties_field_with_typed_text_undoes_that_text_first(portal):
    edit_a_section(portal)
    portal.select(("node", 2))
    box = field(portal, "nodes.x")
    original = box.text()
    box.setFocus(Qt.FocusReason.TabFocusReason)
    box.selectAll()
    QTest.keyClicks(box, "0.5")
    assert box.text() == "0.5"
    for _ in range(6):
        if not box.isUndoAvailable():
            break
        key(box, Qt.Key.Key_Z)
        assert not undone(portal)  # the project's edit stays while the text has some to undo
    assert box.text() == original and not box.isUndoAvailable()
    key(box, Qt.Key.Key_Z)  # nothing left of the text: the project's
    assert undone(portal)


def test_the_tables_filter_leaves_ctrl_z_to_the_project_until_it_has_text(portal):
    edit_a_section(portal)
    page = portal.open_table("nodes")
    box = page.strip.filter
    key(box, Qt.Key.Key_Z)
    assert undone(portal)
    key(box, Qt.Key.Key_Y)
    assert not undone(portal)
    QTest.keyClicks(box, "2")
    key(box, Qt.Key.Key_Z)  # its own text first
    assert box.text() == "" and not undone(portal)
    key(box, Qt.Key.Key_Z)
    assert undone(portal)


def test_the_browsers_filter_leaves_ctrl_z_to_the_project(portal):
    edit_a_section(portal)
    portal.browser_panel.open_filter()
    box = portal.browser_panel.field
    key(box, Qt.Key.Key_Z)
    assert undone(portal)
    key(box, Qt.Key.Key_Y)
    assert not undone(portal)


def test_a_table_cell_editor_keeps_its_own_text_undo_while_it_is_open(portal):
    edit_a_section(portal)
    page = portal.open_table("nodes")
    double_click(page, 3, "z")
    box = editor(page)
    before = box.line.text()
    QTest.keyClicks(box.line, "7")
    assert box.line.text() != before
    QTest.keyClick(box.line, Qt.Key.Key_Z, CTRL)
    pump()
    assert box.line.text() == before and not undone(portal)


def test_undo_does_nothing_while_an_analysis_runs_and_says_so(portal):
    portal.jobs.runner = ManualRunner()
    portal.select(("member", 2))
    choose(portal, "members.section", "HEB 200")
    portal.run_analysis()
    assert portal.jobs.running
    assert portal.undo() is False and status(portal) == WAIT
    assert project(portal).members[2].section == "HEB 200"
    assert portal.session.undo_steps == 1


# ---- every kind of edit ----------------------------------------------------------------------

def _property(window):
    window.select(("member", 2))
    choose(window, "members.section", "HEB 200")


def _number_field(window):
    window.select(("node", 2))
    type_into(field(window, "nodes.x"), "0.25")


def _new_node(window):
    window.add_part("node")
    type_into(field(window, "nodes.x"), "12")


def _new_member(window):
    window.add_part("member")
    type_into(field(window, "members.start"), "1")
    type_into(field(window, "members.end"), "4")


def _cell(window):
    page = window.open_table("nodes")
    edit_cell(page, 3, "z", "1.5")


def _paste(window):
    page = window.open_table("nodes")
    click_cell(page, 3, "x")
    paste(page, "1.25\t2.5\t3.75\n4\t5\t6\n")


def _delete(window):
    window.select(("node", 2))
    window.dialogs.answers.append(("confirm", True))
    assert window.delete_selected()


def _units(window):
    assert window.set_units("US · kip, ft")


def _self_weight(window):
    window.self_weight_action.trigger()


def _study_add(window):
    window.new_study("modal")


def _study_rename(window):
    window.rename_study(window.current_study, "Mine")


def _study_delete(window):
    window.dialogs.answers.append(("confirm", True))
    assert window.delete_study(list(project(window).studies)[-1])


def _study_settings(window):
    from flexus.gui.qt import study

    values = study.values_of(project(window), window.current_study)
    window.dialogs.answers.append(("study_settings", {
        **values, "elements_per_member": values["elements_per_member"] + 1}))
    window.study_settings_action.trigger()


EDITS = [_property, _number_field, _new_node, _new_member, _cell, _paste, _delete, _units,
         _self_weight, _study_add, _study_rename, _study_delete, _study_settings]


@pytest.mark.parametrize("make", EDITS, ids=[e.__name__.strip("_") for e in EDITS])
def test_every_kind_of_edit_is_undone_and_redone(portal, make):
    before = snapshot(portal)
    make(portal)
    pump()
    after = snapshot(portal)
    assert after[0] != before[0] or after[1] != before[1]
    assert portal.session.can_undo
    portal.undo_action.trigger()
    assert snapshot(portal) == before  # the project, the revision and dirty, as they were
    assert portal.session.can_redo and not portal.session.can_undo
    portal.redo_action.trigger()
    assert snapshot(portal) == after
    assert portal.session.can_undo and not portal.session.can_redo


def test_an_undo_shows_the_project_as_an_edit_does(portal):
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "0.25")
    shown = len(portal.view.viewport.calls)
    portal.undo_action.trigger()
    assert project(portal).nodes[2][0] != 0.25
    assert field(portal, "nodes.x").text() != "0.25"  # Properties
    assert len(portal.view.viewport.calls) > shown  # the 3D view
    assert portal.selection == ("node", 2)  # the selection stays where it still exists
    assert not portal.isWindowModified()


def test_an_undo_of_an_added_node_drops_a_selection_that_is_gone(portal):
    portal.add_part("node")
    type_into(field(portal, "nodes.x"), "12")
    new = max(project(portal).nodes)
    portal.select(("node", new))
    portal.undo_action.trigger()
    assert new not in project(portal).nodes
    assert portal.selection is None


def test_the_open_tables_follow_an_undo(portal):
    page = portal.open_table("nodes")
    edit_cell(page, 3, "z", "1.5")
    portal.undo_action.trigger()
    assert page.model.index(page.model.row_of(3), 3).data() != "1.5"
    portal.redo_action.trigger()
    assert project(portal).nodes[3][2] == 1.5


def test_the_camera_stays_where_it_was_through_an_undo(portal):
    portal.view.set_view("Front")
    portal.select(("node", 2))
    type_into(field(portal, "nodes.x"), "0.25")
    portal.undo_action.trigger()
    assert portal.view.view == "Front"


# ---- results out of date ---------------------------------------------------------------------

def test_an_edit_greys_the_results_and_undoing_it_brings_them_back_in_colour(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    assert solved.session.results_of(sid) is None
    assert solved.session.stale_of(sid)[0] is results
    assert solved.view.stale == (1, f"Undo {solved.session.undo_label} (Ctrl+Z)")
    assert solved.view.card.stale is not None and solved.view.card.undo_button.isVisibleTo(
        solved.view.card)
    assert "The results are out of date." in status(solved)
    solved.undo_action.trigger()
    assert solved.session.results_of(sid) is results
    assert solved.view.stale is None
    assert solved.studies.state_of(sid) == runs.DONE
    solved.redo_action.trigger()
    assert solved.view.stale is not None and solved.studies.state_of(sid) == runs.STALE


def test_the_cards_undo_takes_back_all_the_edits_since_the_run_in_one_go(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    for text in ("HEB 200", "IPE 300"):
        solved.select(("member", 2))
        choose(solved, "members.section", text)
    assert solved.view.stale[0] == 2
    card = solved.view.card
    assert card.undo_button.text() == "Undo 2 edits"
    heard = []
    solved.bridge.edited.connect(heard.append)
    card.undo_button.click()
    assert len(heard) == 1 and heard[0].steps == 2
    assert solved.session.results_of(sid) is results
    assert status(solved) == "Undid 2 edits."


def test_the_cards_undo_reads_undo_for_one_edit_and_is_hidden_past_the_history(solved):
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    assert solved.view.card.undo_button.text() == "Undo"
    from flexus.app import session

    sid = solved.current_study
    revision = solved.session.stale_of(sid)[1]
    for i in range(session.HISTORY + 1):
        solved.session.edit("e", lambda p, i=i: setattr(p.members[2], "roll", float(i)))
    assert solved.session.steps_back_to(revision) is None
    assert solved.session.steps_back_to_results(sid) is None
    solved._show_results()
    assert not solved.view.card.undo_button.isVisibleTo(solved.view.card)
    assert solved.view.card.run_button.isVisibleTo(solved.view.card)


def test_the_cards_run_runs_the_study_again_and_replaces_the_greyed_results(solved):
    sid = solved.current_study
    old = solved.session.results_of(sid)
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    solved.view.card.run_button.click()
    new = solved.session.results_of(sid)
    assert new is not None and new is not old
    assert solved.session.stale_of(sid) is None and solved.view.stale is None
    assert not solved.view.card.run_button.isVisibleTo(solved.view.card)


def test_the_browser_says_out_of_date_and_the_results_rows_are_muted(solved):
    solved.run_all()
    sid = solved.current_study
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    tree = tree_of(solved)
    row = tree.model().index_of(("study", sid)).data(RowRole)
    assert row.subtitle == "Out of date · press Run (F5)" and row.mark == "stale" and row.current
    others = [tree.model().index_of(("study", s)).data(RowRole) for s in project(solved).studies
              if s != sid]
    assert others and all(r.mark == "stale" for r in others)
    results = [tree.model().index_of(("result", sid, key)).data(RowRole)
               for key in ("deflected", "stress")]
    assert all(r.muted for r in results)
    solved.undo_action.trigger()
    assert not tree.model().index_of(("result", sid, "deflected")).data(RowRole).muted


def test_properties_notes_the_results_are_from_the_last_run(solved):
    solved.select(("member", 2))
    assert panel(solved).section("results") is not None
    choose(solved, "members.section", "HEB 200")
    section = panel(solved).section("results")
    assert section is not None
    assert section.section.lines[0].kind == "stale"
    assert section.section.lines[0].values == (runs.STALE_NOTE,)
    assert all(line.muted for line in section.section.lines[1:])


def test_result_tables_that_are_open_stay_open_with_their_rows_muted(solved):
    assert solved.results_panel.open_table("Member forces")
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    view = solved.results_panel.views["Member forces"]
    assert "Member forces" in solved.results_panel.titles()
    assert view.model().muted is not None
    solved.undo_action.trigger()
    assert view.model().muted is None


def test_a_study_whose_edit_is_studies_only_keeps_the_other_results_in_colour(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    solved.rename_study(solved.current_study, "Mine")
    assert solved.session.results_of(sid) is results and solved.view.stale is None


def test_an_edit_of_the_combinations_keeps_the_results_of_other_loads(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    solved.session.edit("Add Mine", lambda p: p.add_combination(
        Combination("Mine", "strength", {1: 1.5})))
    for action in (None, solved.undo_action, solved.redo_action):
        if action is not None:
            action.trigger()
        assert solved.session.results_of(sid) is results and solved.view.stale is None
        assert solved.studies.state_of(sid) == runs.DONE


def test_undo_and_redo_bring_results_back_by_their_own_state(solved):
    sid = solved.current_study
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    solved.run_analysis()  # solved again, for the edited project
    again = solved.session.results_of(sid)
    solved.undo_action.trigger()
    assert solved.session.results_of(sid) is not again
    solved.redo_action.trigger()
    assert solved.session.results_of(sid) is again


# ---- undo across a units change, the card's count, a missing study, a study's own panel -------

def test_undoing_several_steps_across_a_units_change_shows_the_model_it_goes_back_to(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    solved.select(("node", 2))
    type_into(field(solved, "nodes.x"), "0.25")
    assert solved.set_units("US · kip, ft")
    assert solved.view.stale is not None and solved.view.project.nodes[2][0] == 0.25
    solved.view.card.undo_button.click()
    assert solved.session.results_of(sid) is results
    assert solved.view.project is project(solved)
    assert solved.view.project.nodes[2][0] != 0.25
    assert solved.view.stale is None and solved.view.results is results
    assert solved.studies.state_of(sid) == runs.DONE
    assert status(solved) == "Undid 2 edits."
    solved.redo_action.trigger()
    assert solved.view.project is project(solved) and solved.view.project.nodes[2][0] == 0.25
    assert solved.view.stale is not None


def test_a_force_diagram_first_drawn_after_an_edit_is_in_its_place_when_it_is_undone(solved):
    """A node is moved, which greys the results, and only then is a force chosen. Its diagram
    stands on the members as they were solved, as the deflected shape does, so once the move is
    undone, and the results are the project's again, it stands on the project's members."""
    corners = np.array(list(project(solved).nodes.values()))
    solved.select(("node", 2))
    type_into(field(solved, "nodes.x"), "-3")
    assert solved.view.stale is not None and project(solved).nodes[2][0] == -3.0
    solved.view.choose("Bending moment My")
    greyed = shown_diagram(solved)
    for name in ("min", "max"):
        np.testing.assert_allclose(getattr(greyed.points[:greyed.feet], name)(axis=0),
                                   getattr(corners, name)(axis=0), atol=1e-12)
    solved.undo_action.trigger()
    assert solved.view.stale is None and solved.view.show == "Bending moment My"
    np.testing.assert_array_equal(shown_diagram(solved).points, greyed.points)
    np.testing.assert_allclose(np.array(list(project(solved).nodes.values())), corners)


def test_the_cards_undo_counts_only_the_edits_that_took_the_results_out_of_date(solved):
    sid = solved.current_study
    results = solved.session.results_of(sid)
    other = [s for s in project(solved).studies if s != sid][0]
    solved.rename_study(other, "Mine")
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    assert solved.view.stale[0] == 1
    assert solved.view.card.undo_button.text() == "Undo"
    solved.view.card.undo_button.click()
    assert solved.session.results_of(sid) is results
    assert project(solved).studies[other].name == "Mine"  # the rename stays


def test_undoing_add_study_leaves_a_study_that_is_gone_unselected(portal):
    portal.new_study("modal")
    new = max(project(portal).studies)
    portal.choose_study(new)
    portal.select(("study", new))
    assert panel(portal).title.text() != ""
    portal.undo_action.trigger()
    assert new not in project(portal).studies
    assert portal.selection is None
    assert panel(portal).title.text() == ""  # the hint for nothing, not a blank study


def test_redoing_delete_study_leaves_a_study_that_is_gone_unselected(portal):
    new = portal.duplicate_study()
    portal.select(("study", new))
    portal.dialogs.answers.append(("confirm", True))
    assert portal.delete_study(new)
    assert portal.selection is None
    portal.undo_action.trigger()
    portal.select(("study", new))
    portal.redo_action.trigger()
    assert new not in project(portal).studies and portal.selection is None


def section_lines(window, key):
    section = panel(window).section(key)
    return None if section is None else section.section.lines


def test_a_selected_study_shows_its_out_of_date_results_with_the_note_and_muted(solved):
    sid = solved.current_study
    solved.select(("study", sid))
    fresh = section_lines(solved, "results")
    assert fresh and fresh[0].kind != "stale" and not any(line.muted for line in fresh)
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    solved.select(("study", sid))
    lines = section_lines(solved, "results")
    assert lines[0].kind == "stale" and lines[0].values == (runs.STALE_NOTE,)
    assert all(line.muted for line in lines[1:])
    assert [line.label for line in lines[1:]] == [line.label for line in fresh]
    solved.undo_action.trigger()
    assert not any(line.muted for line in section_lines(solved, "results"))


def test_another_study_selected_shows_its_out_of_date_results_too(solved):
    solved.run_all()
    first = solved.current_study
    other = [s for s in project(solved).studies if s != first][0]
    solved.select(("study", other))
    fresh = section_lines(solved, "results")
    solved.select(("member", 2))
    choose(solved, "members.section", "HEB 200")
    solved.select(("study", other))
    lines = section_lines(solved, "results")
    assert lines is not None and lines[0].kind == "stale"
    assert all(line.muted for line in lines[1:]) and len(lines) == len(fresh) + 1


# ---- a large model -------------------------------------------------------------------------------

def best_of(count, function):
    import time

    times = []
    for _ in range(count):
        started = time.perf_counter()
        function()
        times.append(time.perf_counter() - started)
    return min(times)


def test_undo_and_redo_of_a_model_of_20000_members_through_the_window_are_quick(window, qtbot):
    """Under a second each (the best of three: the machine may be loaded), and the history of the
    edits made keeps to its cap for a model this size."""
    from flexus.app import session as sessions

    from .test_browser_fixes import big

    with qtbot.waitActive(window):
        window.activateWindow()
    window.session.load(big(20_000, sections=2))
    window.select(("member", 500))
    for roll in (1.0, 2.0, 3.0, 4.0):
        window.session.edit(f"Roll {roll}", lambda p, roll=roll: setattr(p.members[500], "roll",
                                                                         roll))
    assert window.session.undo_steps == 4
    undone = best_of(3, lambda: window.undo())
    redone = best_of(3, lambda: window.redo())
    assert window.session.redo_steps + window.session.undo_steps == 4
    assert undone < 1.0, undone
    assert redone < 1.0, redone
    assert sessions.history_limit(project(window)) == 49
    window.session.save_as(window.settings.fileName().replace("s.ini", "big.json"))

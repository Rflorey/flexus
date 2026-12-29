"""U7: a project's studies, through the window's real widgets: adding, copying, renaming and
deleting them in the Studies ribbon and the Browser, running one or all, the results each
keeps, and what an edit makes out of date. Clicks and keys go to the widgets at their places;
the Browser's rows are read back from its model.
"""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QLineEdit

from flexus.app import studies as runs
from flexus.app import templates
from flexus.app.jobs import JobEvent
from flexus.core.model.project import ProjectError, StudyLoads
from flexus.gui.qt import study
from flexus.gui.qt.window import BUSY, NO_LAST_DELETE, TABS
from flexus.io import native_json

from test_load_cases import with_combinations

from .allresults import BUCKLING, MODAL, STATIC
from .runners import ManualRunner
from .test_browser import click, rect_of, tree_of

V1 = Path(__file__).parents[1] / "data" / "projects" / "v1"


def titles(window):
    """The titles of the studies the Browser lists, in order."""
    return [row.label for row in window.browser_panel.model.study_rows]


def marks(window):
    return [row.mark for row in window.browser_panel.model.study_rows]


def rows(window):
    return {row.key[1]: row for row in window.browser_panel.model.study_rows}


def button(window, name):
    """The Studies ribbon's button called ``name``."""
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    return next(b for g in page.groups for b in g.buttons
                if b.defaultAction().iconText() == name)


def menu_item(menu, text):
    return next(action for action in menu.actions() if action.text() == text)


def rename_to(qtbot, window, sid, text, key=Qt.Key.Key_Return):
    """Edit study ``sid``'s name in its row as a person would: open the field, type, and press
    ``key``."""
    tree = tree_of(window)
    assert tree.edit_study(sid)
    editor = tree.editor
    assert isinstance(editor, QLineEdit) and tree.editing == sid
    editor.selectAll()
    if text:
        qtbot.keyClicks(editor, text)
    else:
        qtbot.keyClick(editor, Qt.Key.Key_Delete)
    qtbot.keyClick(editor, key)


@pytest.fixture
def portal(window):
    """The window with a project that can be solved."""
    window.new_example("Portal frame (2D)")
    return window


@pytest.fixture
def solved(portal):
    portal.run_all()
    return portal


@pytest.fixture
def manual(window):
    """A window whose jobs end when the test says, on a project that can be solved."""
    window.jobs.runner = ManualRunner()
    window.new_example("Portal frame (2D)")
    return window, window.jobs.runner


def end_job(window, runner, index=-1):
    """Finish the job the manual ``runner`` took last, with what it works out."""
    handle, fn, args = runner.jobs[index]
    handle.ended.append(JobEvent("done", fn(*args)))
    window.jobs.poll()


# ---- the three a new project has --------------------

def test_a_new_project_lists_its_three_studies_with_static_current(window):
    assert titles(window) == ["Static — All loads", "Modal — 6 modes", "Buckling — All loads"]
    assert window.current_study == STATIC and list(window.session.project.studies) == [1, 2, 3]
    assert [row.current for row in window.browser_panel.model.study_rows] == [True, False, False]


# ---- New study --------------------

def test_new_study_is_a_button_with_a_menu_of_the_three_kinds(window):
    window.command_bar.tabs[TABS.index("Studies")].click()
    assert button(window, "New study").menu() is window.new_study_menu
    assert [a.text() for a in window.new_study_menu.actions()] == ["Static", "Modal", "Buckling"]


@pytest.mark.parametrize("kind, title", [("static", "Static — All loads (2)"),
                                        ("modal", "Modal — 6 modes (2)"),
                                        ("buckling", "Buckling — All loads (2)")])
def test_a_new_study_of_each_kind_takes_the_defaults_goes_last_and_is_current_and_selected(
        window, kind, title):
    window.session.project.settings.elements_per_member = 5  # what a new study starts from
    window.new_study_menu.actions()[runs.KINDS.index(kind)].trigger()
    assert titles(window)[-1] == title and len(titles(window)) == 4
    sid = max(window.session.project.studies)
    assert window.current_study == sid and window.selection == ("study", sid)
    study_ = window.session.project.studies[sid]
    assert (study_.kind, study_.elements_per_member, study_.modes) == (kind, 5, 6)
    assert rows(window)[sid].current and window.session.dirty
    assert window.results_panel.log.toPlainText().strip().endswith(f"Added the study {title}.")
    assert window.session.results_of(sid) is None
    assert rows(window)[sid].subtitle == "Not run · press Run (F5)"


def test_a_new_study_runs_the_strength_envelope_where_there_is_one(window):
    window.session.load(with_combinations())
    for action in (*window.new_study_menu.actions(), window.new_study_menu.actions()[0]):
        action.trigger()
    assert titles(window)[3:] == ["Static — Strength envelope", "Modal — 6 modes (2)",
                                  "Buckling — Strength envelope", "Static — All loads (2)"]


def test_a_study_named_by_its_loads_goes_by_those_chosen_in_study_settings(window, dialogs):
    window.session.load(with_combinations())
    values = study.values_of(window.session.project, STATIC)
    dialogs.answers.append(("study_settings", {
        **values, "loads": StudyLoads("envelope", "strength")}))
    window.study_settings_action.trigger()
    assert titles(window)[0] == "Static — Strength envelope"
    window.undo()
    assert titles(window)[0] == "Static — All loads"


def test_the_name_of_a_new_study_is_made_unique_by_two_three_and_four(window):
    for _ in range(3):
        window.new_study("modal")
    assert titles(window)[3:] == ["Modal — 6 modes (2)", "Modal — 6 modes (3)",
                                  "Modal — 6 modes (4)"]
    window.session.project.settings.modes = 1
    window.new_study("modal")
    assert titles(window)[-1] == "Modal — 1 mode"


# ---- Duplicate --------------------

def test_duplicate_copies_the_current_study_with_its_settings_and_no_results(solved):
    solved.choose_study(MODAL)
    solved.session.project.studies[MODAL].modes = 4  # (as an edit would have)
    button(solved, "Duplicate").click()
    assert titles(solved)[3:] == ["Modal — 6 modes (2)"]
    assert solved.current_study == 4 and solved.selection == ("study", 4)
    assert solved.session.project.studies[4].modes == 4
    assert solved.session.results_of(4) is None and solved.session.results_of(MODAL) is not None
    assert rows(solved)[4].mark == "" and rows(solved)[MODAL].mark == "done"
    solved.duplicate_study(MODAL)  # of another than the current one, as the context menu does
    assert titles(solved)[4:] == ["Modal — 6 modes (3)"]


# ---- Rename --------------------

def test_a_name_is_edited_in_place_after_the_dash_and_kept_with_enter(window, qtbot):
    tree = tree_of(window)
    assert tree.edit_study(MODAL)
    editor = tree.editor
    rect = rect_of(window, ("study", MODAL))
    assert editor.text() == "6 modes" and editor.isVisible()
    assert editor.geometry().left() > rect.left() + 46  # past the icon and "Modal — "
    editor.selectAll()
    qtbot.keyClicks(editor, "  Wind gusts ")
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert tree.editor is None
    assert window.session.project.studies[MODAL].name == "Wind gusts"  # trimmed
    assert titles(window)[1] == "Modal — Wind gusts"
    assert window.message.text() == "Renamed the study."
    assert window.session.dirty and "Renamed Modal — 6 modes to Modal — Wind gusts." in (
        window.results_panel.log.toPlainText())


def test_f2_on_a_study_row_opens_the_field_and_escape_drops_the_edit(window, qtbot):
    tree = tree_of(window)
    click(qtbot, window, ("study", BUCKLING))
    tree.setFocus()
    qtbot.keyClick(tree, Qt.Key.Key_F2)
    assert tree.editor is not None and tree.editing == BUCKLING
    qtbot.keyClicks(tree.editor, "zzz")
    qtbot.keyClick(tree.editor, Qt.Key.Key_Escape)
    assert tree.editor is None and titles(window)[2] == "Buckling — All loads"
    assert not window.session.dirty
    tree.setCurrentIndex(tree.model().index(0, 0))  # a row that isn't a study's
    qtbot.keyClick(tree, Qt.Key.Key_F2)
    assert tree.editor is None


@pytest.mark.parametrize("text, said", [
    ("", "Give the study a name."),
    ("   ", "Give the study a name."),
    ("x" * 61, "Keep the study's name to 60 characters or fewer."),
])
def test_a_refused_name_says_why_in_the_status_bar_and_keeps_the_old_one(
        window, qtbot, text, said):
    rename_to(qtbot, window, MODAL, text)
    assert window.message.text() == said
    assert titles(window)[1] == "Modal — 6 modes" and not window.session.dirty


def test_a_name_another_study_of_the_kind_has_is_refused_in_any_case(window, qtbot):
    window.new_study("modal")  # "6 modes (2)"
    rename_to(qtbot, window, 4, "6 MODES")
    assert window.message.text() == ("Another modal study is called '6 MODES' already. "
                                     "Give this one another name.")
    assert titles(window)[3] == "Modal — 6 modes (2)"
    rename_to(qtbot, window, 1, "6 modes")  # another kind may have it
    assert titles(window)[0] == "Static — 6 modes"
    rename_to(qtbot, window, 4, "6 MODES (2)")  # its own, in another case, is fine
    assert titles(window)[3] == "Modal — 6 MODES (2)"


def test_the_sixty_character_name_is_kept(window, qtbot):
    rename_to(qtbot, window, STATIC, "n" * 60)
    assert titles(window)[0] == "Static — " + "n" * 60


def test_a_name_may_hold_a_dash(window, qtbot):
    tree = tree_of(window)
    assert tree.edit_study(STATIC)
    tree.editor.setText("A — B")  # (QTest can't type a dash under the offscreen platform)
    qtbot.keyClick(tree.editor, Qt.Key.Key_Return)
    assert titles(window)[0] == "Static — A — B"
    assert tree.edit_study(STATIC) and tree.editor.text() == "A — B"
    tree.close_editor(keep=False)


def test_leaving_the_field_keeps_the_name_typed(window, qtbot):
    tree = tree_of(window)
    tree.edit_study(STATIC)
    tree.editor.setText("Dead load")
    click(qtbot, window, ("study", BUCKLING))  # a real click elsewhere takes the keyboard
    qtbot.waitUntil(lambda: tree.editor is None)
    assert tree.editor is None and titles(window)[0] == "Static — Dead load"


def test_a_study_can_not_be_renamed_while_an_analysis_runs(manual):
    window, _ = manual
    window.run_analysis()
    assert window.jobs.running
    assert tree_of(window).edit_study(MODAL) is False
    assert window.rename_study(MODAL, "x") is False and window.message.text() == BUSY


# ---- Delete --------------------

def test_delete_asks_first_and_the_answer_no_deletes_nothing(solved, dialogs):
    dialogs.answers.append(("confirm", False))
    assert solved.delete_study(MODAL) is False
    assert dialogs.asked[-1] == ("confirm", "Delete study",
                                 "Delete the study Modal — 6 modes? Its results go with it.")
    assert len(titles(solved)) == 3 and solved.session.results_of(MODAL) is not None


def test_delete_removes_the_study_and_its_results_and_the_one_before_it_becomes_current(
        solved, dialogs):
    solved.choose_study(BUCKLING)
    dialogs.answers.append(("confirm", True))
    assert solved.delete_study() is True
    assert titles(solved) == ["Static — All loads", "Modal — 6 modes"]
    assert solved.current_study == MODAL
    assert solved.session.results_of(BUCKLING) is None
    assert solved.session.results_of(STATIC) is not None  # the others' stay
    assert solved.message.text() == "Deleted the study Buckling — All loads."
    solved.choose_study(STATIC)  # deleting the first makes the next one current
    dialogs.answers.append(("confirm", True))
    solved.delete_study()
    assert titles(solved) == ["Modal — 6 modes"] and solved.current_study == MODAL


def test_deleting_a_study_that_is_not_current_leaves_the_current_one(solved, dialogs):
    solved.choose_study(STATIC)
    dialogs.answers.append(("confirm", True))
    solved.delete_study(BUCKLING)
    assert solved.current_study == STATIC and titles(solved)[-1] == "Modal — 6 modes"


def test_the_last_study_cannot_be_deleted(window, dialogs):
    for sid in (1, 2):
        dialogs.answers.append(("confirm", True))
        window.delete_study(sid)
    assert titles(window) == ["Buckling — All loads"]
    assert window.delete_study() is False  # no question asked: the guard comes first
    assert window.message.text() == NO_LAST_DELETE == "A project keeps at least one study."
    assert dialogs.asked[-1][0] == "confirm" and len(dialogs.asked) == 2


def test_the_delete_key_on_a_study_row_deletes_it_after_asking(window, qtbot, dialogs):
    tree = tree_of(window)
    click(qtbot, window, ("study", MODAL))
    tree.setFocus()
    dialogs.answers.append(("confirm", True))
    qtbot.keyClick(tree, Qt.Key.Key_Delete)
    assert titles(window) == ["Static — All loads", "Buckling — All loads"]
    tree.setCurrentIndex(tree.model().index(0, 0))  # on the model's rows it does nothing
    qtbot.keyClick(tree, Qt.Key.Key_Delete)
    assert len(titles(window)) == 2


# ---- the context menu --------------------

def open_menu(window, key):
    """Right-click the study row ``key``: the menu it opens."""
    tree = tree_of(window)
    where = rect_of(window, key).center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, where,
                              tree.viewport().mapToGlobal(where))
    QApplication.sendEvent(tree.viewport(), event)
    assert tree.menu is not None, key
    return tree.menu


def test_a_study_rows_menu_has_run_rename_duplicate_delete_and_settings(window):
    menu = open_menu(window, ("study", MODAL))
    assert [a.text() for a in menu.actions()] == ["Run", "Rename", "Duplicate", "Delete",
                                                  "Settings…"]
    assert all(a.isEnabled() for a in menu.actions()) and menu.toolTipsVisible()
    menu.close()


def test_other_rows_have_no_menu(window):
    tree = tree_of(window)
    where = tree.visualRect(tree.model().index(0, 0)).center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, where,
                              tree.viewport().mapToGlobal(where))
    QApplication.sendEvent(tree.viewport(), event)
    assert tree.menu is None


def test_the_menu_runs_renames_duplicates_deletes_and_opens_settings(portal, dialogs):
    window = portal
    menu_item(open_menu(window, ("study", MODAL)), "Run").trigger()
    assert window.current_study == MODAL and window.session.results_of(MODAL) is not None
    assert window.session.results_of(STATIC) is None
    menu_item(open_menu(window, ("study", BUCKLING)), "Rename").trigger()
    tree = tree_of(window)
    assert tree.editing == BUCKLING
    tree.close_editor(keep=False)
    menu_item(open_menu(window, ("study", STATIC)), "Duplicate").trigger()
    assert titles(window)[-1] == "Static — All loads (2)" and window.current_study == 4
    dialogs.answers.append(("study_settings", None))
    menu_item(open_menu(window, ("study", MODAL)), "Settings…").trigger()
    assert window.current_study == MODAL and dialogs.kinds[-1] == "modal"
    dialogs.answers.append(("confirm", True))
    menu_item(open_menu(window, ("study", 4)), "Delete").trigger()
    assert len(titles(window)) == 3


def test_delete_is_off_in_the_menu_of_the_last_study_and_says_why(window, dialogs):
    for sid in (1, 2):
        dialogs.answers.append(("confirm", True))
        window.delete_study(sid)
    menu = open_menu(window, ("study", BUCKLING))
    delete = menu_item(menu, "Delete")
    assert not delete.isEnabled() and delete.toolTip() == "A project keeps at least one study."
    assert menu_item(menu, "Run").isEnabled()
    menu.close()


def test_the_menu_is_off_while_an_analysis_runs(manual):
    window, _ = manual
    window.run_analysis()
    menu = open_menu(window, ("study", MODAL))
    assert [(a.text(), a.isEnabled()) for a in menu.actions()] == [
        ("Run", False), ("Rename", False), ("Duplicate", False), ("Delete", False),
        ("Settings…", False)]
    menu.close()


# ---- Run, Run all, Stop --------------------

def test_run_solves_only_the_current_study_and_leaves_the_others_results_alone(portal):
    window = portal
    window.choose_study(MODAL)
    window.run_analysis()
    modal = window.session.results_of(MODAL)
    assert modal is not None and modal.modal is not None and modal.static is None
    assert window.session.results_of(STATIC) is None
    assert window.session.results_of(BUCKLING) is None
    assert marks(window) == ["", "done", ""]
    window.choose_study(STATIC)
    window.run_analysis()
    assert window.session.results_of(MODAL) is modal  # not solved again, not replaced
    assert window.session.results_of(STATIC).static is not None


def test_run_names_its_job_and_log_entry_by_the_studys_title(portal):
    window = portal
    window.choose_study(MODAL)
    window.run_analysis()
    assert [r.name for r in window.job_list.records] == ["Modal — 6 modes"]
    log = window.results_panel.log.toPlainText()
    assert "Started Modal — 6 modes." in log and "Modal — 6 modes finished in" in log
    assert "NATURAL FREQUENCIES" in log  # the study's summary


def test_run_all_runs_every_study_one_after_another_each_with_its_own_job_and_log_entry(portal):
    window = portal
    window.run_all()
    assert [r.name for r in window.job_list.records] == [
        "Static — All loads", "Modal — 6 modes", "Buckling — All loads"]
    assert [r.state for r in window.job_list.records] == ["Finished"] * 3
    assert all(window.session.results_of(sid) is not None for sid in (1, 2, 3))
    log = window.results_panel.log.toPlainText()
    starts = [log.index(f"Started {t}.") for t in ("Static — All loads", "Modal — 6 modes",
                                                   "Buckling — All loads")]
    assert starts == sorted(starts) and log.count(" finished in ") == 3
    assert window.message.text() == "Ran 3 studies." and marks(window) == ["done"] * 3


def test_run_all_includes_a_study_added_since(portal):
    window = portal
    window.new_study("modal")
    window.run_all()
    assert len(window.job_list.records) == 4
    assert window.session.results_of(4).modal is not None


def test_the_study_commands_are_off_while_anything_runs(manual):
    window, _ = manual
    window.run_all()
    for action in (window.new_study_action, window.duplicate_study_action,
                   window.study_settings_action, window.run_action, window.run_all_action):
        assert not action.isEnabled(), action.text()
    assert window.stop_action.isEnabled()
    assert window.new_study("static") is None
    assert window.message.text() == BUSY and len(titles(window)) == 3
    assert window.duplicate_study() is None
    assert window.delete_study() is False and window.message.text() == BUSY


def test_run_all_starts_the_next_study_when_one_ends(manual):
    window, runner = manual
    window.run_all()
    assert len(runner.jobs) == 1 and window.studies.state_of(1) == runs.RUNNING
    end_job(window, runner)
    assert len(runner.jobs) == 2 and window.studies.state_of(1) == runs.DONE
    assert window.studies.state_of(2) == runs.RUNNING
    assert [r.name for r in window.job_list.records] == ["Static — All loads", "Modal — 6 modes"]
    end_job(window, runner)
    end_job(window, runner)
    assert len(runner.jobs) == 3 and not window.jobs.running
    assert all(window.session.results_of(i) is not None for i in (1, 2, 3))


def test_stop_stops_the_running_study_and_drops_those_still_waiting(manual):
    window, runner = manual
    window.run_all()
    end_job(window, runner)  # Static is done; Modal runs
    window.stop_analysis()
    assert window.studies.state_of(2) == runs.RUNNING and window.jobs.stopping
    runner.jobs[-1][0].ended.append(JobEvent("cancelled"))
    window.jobs.poll()
    assert not window.jobs.running and len(runner.jobs) == 2  # Buckling never started
    assert window.studies.state_of(1) == runs.DONE
    assert window.studies.state_of(2) == window.studies.state_of(3) == runs.NOT_RUN
    assert window.session.results_of(1) is not None and window.session.results_of(2) is None
    assert window.message.text() == "The analysis was stopped."
    assert "Modal — 6 modes was stopped after" in window.results_panel.log.toPlainText()
    assert window.run_action.isEnabled() and window.run_all_action.isEnabled()


def test_cancel_in_the_progress_window_drops_the_waiting_studies_too(manual):
    """The progress window's Cancel asks the job controller, not the window's Stop."""
    window, runner = manual
    window.run_all()
    window.jobs.cancel()
    end_job(window, runner)  # finished before it could stop
    assert len(runner.jobs) == 1 and not window.jobs.running
    assert window.studies.state_of(1) == runs.DONE and window.studies.state_of(2) == runs.NOT_RUN


def test_stop_drops_the_waiting_studies_even_if_the_study_ends_instead_of_stopping(manual):
    """Stop was pressed, but the analysis finished before it reached a point where it could
    stop: the studies still waiting aren't started."""
    window, runner = manual
    window.run_all()
    window.stop_analysis()
    end_job(window, runner)  # done, not cancelled
    assert len(runner.jobs) == 1 and not window.jobs.running
    assert window.session.results_of(1) is not None and window.session.results_of(2) is None


def test_a_study_the_project_refuses_stops_run_all_and_says_why(manual, dialogs):
    window, runner = manual
    window.run_all()
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=ProjectError("Add a support.")))
    window.jobs.poll()
    assert len(runner.jobs) == 1 and not window.jobs.running
    assert window.studies.state_of(1) == runs.DIDNT_RUN
    assert dialogs.asked[-1] == ("error", "Can't run the analysis", "Add a support.")
    assert "Static — All loads was refused after" in window.results_panel.log.toPlainText()


def test_a_project_that_changes_while_run_all_runs_drops_the_results_and_the_queue(manual):
    window, runner = manual
    window.run_all()
    window.session.edit("Move", lambda p: p.update_node(2, 2, (0.0, 0.0, 4.5)))
    end_job(window, runner)
    assert window.studies.state_of(1) == runs.STALE and len(runner.jobs) == 1
    assert window.session.results_of(1) is None
    assert window.message.text().startswith("The project changed while the analysis ran")


def test_f5_runs_the_current_study_and_shift_f5_runs_all_when_idle_and_stops_when_running(
        manual, qtbot):
    window, runner = manual
    window.choose_study(BUCKLING)
    qtbot.keyClick(window, Qt.Key.Key_F5)
    assert len(runner.jobs) == 1 and window.studies.state_of(BUCKLING) == runs.RUNNING
    qtbot.keyClick(window, Qt.Key.Key_F5, Qt.KeyboardModifier.ShiftModifier)  # Stop, now
    assert window.jobs.stopping
    runner.jobs[-1][0].ended.append(JobEvent("cancelled"))
    window.jobs.poll()
    qtbot.keyClick(window, Qt.Key.Key_F5, Qt.KeyboardModifier.ShiftModifier)  # Run all, idle
    assert window.studies.state_of(STATIC) == runs.RUNNING


@pytest.mark.parametrize("kind, table", [("static", "Member forces"), ("buckling", "Buckling")])
def test_a_study_of_an_envelope_runs_and_its_tables_open(window, kind, table):
    project = with_combinations()
    sid = project.add_study(kind, loads=StudyLoads("envelope", "strength"))
    count = len(project.envelope_combinations("strength"))
    window.session.load(project)
    window.choose_study(sid)
    window.run_analysis()
    assert rows(window)[sid].mark == "done"
    assert rows(window)[sid].subtitle == f"Finished · {count} combinations"
    # Nothing that is opened or selected with it fails.
    for row in window.browser_panel.model.result_rows:
        window.show_result(row.key)
    for selection in (("study", sid), ("member", 2), ("node", 2), ("load_case", 2),
                      ("combination", 1), ("many", (("member", 1), ("member", 2))), None):
        window.select(selection)
    window.show_result(("table", sid, table))
    model = window.results_panel.views[table].model()
    shown = {model.index(row, column).data() for row in range(model.rowCount())
             for column in range(model.columnCount())}
    assert shown & {c.name for c in project.combinations.values()}
    window.session.edit("Move", lambda p: p.update_node(2, 2, (0.0, 0.0, 4.5)))
    assert rows(window)[sid].mark == "stale"
    window.undo()
    assert rows(window)[sid].mark == "done"


# ---- the results each study keeps --------------------

def test_choosing_a_study_shows_its_results_everywhere(solved):
    solved.choose_study(MODAL)
    assert solved.view.results is solved.session.results_of(MODAL)
    assert solved.view.show == "Mode shapes"
    assert [t.title for t in solved._solved[MODAL].tables] == ["Natural frequencies"]
    assert [r.label for r in solved.browser_panel.model.result_rows] == [
        "Modes 1–6", "Natural frequencies"]
    solved.choose_study(STATIC)
    assert solved.view.results is solved.session.results_of(STATIC)
    assert [r.label for r in solved.browser_panel.model.result_rows] == [
        "Deflected shape", "Stress", "Displacements", "Member forces", "Reactions"]
    assert [t.title for t in solved._solved[STATIC].tables] == [
        "Displacements", "Reactions", "Member forces"]


def test_two_studies_of_a_kind_keep_their_own_results(solved):
    solved.session.edit("Settings", lambda p: setattr(p.studies[STATIC], "elements_per_member", 2),
                        drops=(STATIC,))
    solved.run_analysis()
    solved.duplicate_study(STATIC)
    solved.session.edit("Settings", lambda p: setattr(p.studies[4], "elements_per_member", 6),
                        drops=(4,))
    solved.run_analysis()  # the copy, now current
    coarse, fine = solved.session.results_of(STATIC), solved.session.results_of(4)
    assert coarse.mesh.element_count != fine.mesh.element_count
    solved.choose_study(STATIC)
    assert solved.view.results is coarse
    solved.choose_study(4)
    assert solved.view.results is fine
    assert marks(solved) == ["done"] * 4


def test_rerunning_a_study_replaces_only_its_own_results(solved):
    before = {sid: solved.session.results_of(sid) for sid in (1, 2, 3)}
    solved.choose_study(MODAL)
    solved.run_analysis()
    assert solved.session.results_of(MODAL) is not before[MODAL]
    assert solved.session.results_of(STATIC) is before[STATIC]
    assert solved.session.results_of(BUCKLING) is before[BUCKLING]


# ---- what an edit makes out of date --------------------

def test_an_edit_of_the_model_makes_every_studys_results_out_of_date(solved):
    solved.bridge.edit("Move a node", lambda p: p.update_node(2, 2, (0.0, 0.0, 4.5)), "Moved.")
    assert marks(solved) == ["stale"] * 3 and solved.session.study_results == {}
    assert all(solved.studies.state_of(sid) == runs.STALE for sid in (1, 2, 3))


def test_a_studys_own_settings_make_only_its_results_out_of_date(solved, dialogs):
    solved.choose_study(MODAL)
    values = study.values_of(solved.session.project, MODAL)
    dialogs.answers.append(("study_settings", {**values, "modes": 4}))
    solved.study_settings_action.trigger()
    assert marks(solved) == ["done", "stale", "done"]
    assert solved.session.results_of(MODAL) is None
    assert solved.session.results_of(STATIC) is not None
    assert solved.session.results_of(BUCKLING) is not None
    assert solved.session.project.studies[MODAL].modes == 4
    assert titles(solved)[1] == "Modal — 6 modes"  # the name is its own, not made from modes
    assert solved.view.results is not None and solved.view.stale is not None  # kept, greyed


def test_the_models_planar_makes_every_study_out_of_date(solved, dialogs):
    values = study.values_of(solved.session.project, STATIC)
    dialogs.answers.append(("study_settings", {**values, "planar": not values["planar"]}))
    solved.study_settings_action.trigger()
    assert marks(solved) == ["stale"] * 3 and solved.session.study_results == {}


def test_a_dialog_that_changes_nothing_edits_nothing(solved, dialogs):
    values = study.values_of(solved.session.project, STATIC)
    saved = solved.session.revision
    dialogs.answers.append(("study_settings", dict(values)))
    solved.study_settings_action.trigger()
    assert solved.session.revision == saved and marks(solved) == ["done"] * 3


def test_adding_renaming_and_deleting_studies_leave_every_result_alone(solved, dialogs):
    solved.new_study("static")
    solved.rename_study(MODAL, "Wind")
    dialogs.answers.append(("confirm", True))
    solved.delete_study(4)
    assert marks(solved) == ["done"] * 3
    assert all(solved.session.results_of(sid) is not None for sid in (1, 2, 3))


def test_a_study_edit_keeps_the_3d_view_on_the_result_it_showed(solved):
    solved.choose_study(STATIC)
    solved.view.choose("Stress")
    solved.rename_study(MODAL, "Wind")
    assert solved.view.show == "Stress" and solved.current_study == STATIC


# ---- the Settings dialog, per kind --------------------

@pytest.mark.parametrize("kind, shown, hidden", [
    ("static", ["elements_per_member"], ["modes", "buckling_modes"]),
    ("modal", ["elements_per_member", "modes"], ["buckling_modes"]),
    ("buckling", ["elements_per_member", "buckling_modes"], ["modes"]),
])
def test_the_dialog_has_the_boxes_of_the_studys_kind_and_the_models_apart(
        qtbot, kind, shown, hidden):
    values = {"planar": True, "elements_per_member": 6, "modes": 4, "buckling_modes": 2}
    dialog = study.StudySettingsDialog(values, kind=kind)
    qtbot.addWidget(dialog)
    dialog.show()
    labelled = {label.buddy() for label in dialog.labels}
    assert {dialog.boxes[n] for n in shown} == labelled
    assert all(dialog.boxes[n] not in labelled for n in hidden)
    assert set(dialog.values()) == {"planar", *shown}
    assert [h.text().casefold() for h in dialog.headings] == ["this study",
                                                              "the model, for every study"]
    assert dialog.note.text().startswith("These belong to the model")
    assert dialog.boxes["elements_per_member"].value() == 6


def test_the_window_gives_the_dialog_the_current_studys_values_and_kind(window, dialogs):
    window.choose_study(BUCKLING)
    window.session.project.studies[BUCKLING].buckling_modes = 2
    dialogs.answers.append(("study_settings", None))
    window.study_settings_action.trigger()
    assert dialogs.kinds[-1] == "buckling"
    asked = dict(dialogs.asked[-1][1])
    del asked["choices"]  # what the loads can be: test_study.py
    assert asked == {"planar": False, "loads": StudyLoads(), "elements_per_member": 8,
                     "modes": 6, "buckling_modes": 2}


def test_edit_in_properties_is_the_same_dialog_for_the_current_study(window, dialogs):
    window.choose_study(MODAL)
    dialogs.answers.append(("study_settings", None))
    window.properties_panel.editRequested.emit()
    assert dialogs.kinds[-1] == "modal"


# ---- Properties of a study --------------------

def test_a_studys_properties_show_its_own_values_in_analysis(window):
    def own(project):
        project.studies[MODAL].modes, project.studies[MODAL].elements_per_member = 9, 5

    window.session.edit("Settings", own, drops=())
    window.select(("study", MODAL))
    analysis = next(s for s in window.properties_panel.doc.sections if s.key == "analysis")
    assert [(line.label, line.values[0]) for line in analysis.lines] == [
        ("Type", "Modal"), ("Elements per member", "5"), ("Modes", "9")]  # not the model's 8
    window.select(("study", STATIC))
    analysis = next(s for s in window.properties_panel.doc.sections if s.key == "analysis")
    assert [(line.label, line.values[0]) for line in analysis.lines] == [
        ("Type", "Static"), ("Elements per member", "8")]
    assert window.properties_panel.doc.title == "Static — All loads"


# ---- saving and opening --------------------

def test_a_saved_project_reopens_with_its_studies_but_not_its_results(solved, tmp_path, dialogs):
    solved.new_study("modal")
    solved.rename_study(4, "Wind")
    solved.session.edit("Settings", lambda p: setattr(p.studies[4], "modes", 3), drops=())
    path = tmp_path / "frame.json"
    dialogs.answers.append(("save_path", str(path)))
    assert solved.save_as()
    assert [s.name for s in native_json.load(path).studies.values()] == [
        "All loads", "6 modes", "All loads", "Wind"]
    solved.new()
    assert titles(solved) == ["Static — All loads", "Modal — 6 modes", "Buckling — All loads"]
    assert solved.open(path)
    assert titles(solved)[3] == "Modal — Wind" and solved.session.project.studies[4].modes == 3
    assert solved.session.study_results == {} and marks(solved) == [""] * 4
    assert solved.current_study == 1 and not solved.session.dirty


def test_opening_a_version_1_file_gives_three_studies(window):
    assert window.open(V1 / "portal_frame.json")
    assert titles(window) == ["Static — All loads", "Modal — 6 modes", "Buckling — All loads"]


def test_a_file_newer_than_the_app_is_refused_with_a_message(window, tmp_path, dialogs):
    data = native_json.to_dict(templates.cantilever())
    data["version"] = native_json.FILE_VERSION + 1
    path = tmp_path / "newer.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert window.open(path) is False
    assert dialogs.asked[-1][:2] == ("error", "Couldn't open the project")
    assert "newer version of Flexus" in dialogs.asked[-1][2]


def test_loading_another_project_starts_over_with_its_first_study_current(solved):
    solved.choose_study(BUCKLING)
    solved.new_example("Cantilever beam")
    assert solved.current_study == STATIC and solved.session.study_results == {}
    assert marks(solved) == [""] * 3


# ---- the Studies ribbon --------------------

def test_the_studies_ribbon_has_new_study_duplicate_settings_run_and_run_all(portal):
    window = portal
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    assert [(g.title, [b.defaultAction().iconText() for b in g.buttons]) for g in page.groups] == [
        ("Study", ["New study", "Duplicate", "Settings"]), ("Run", ["Run", "Run all"])]
    window.command_bar.tabs[TABS.index("Studies")].click()
    button(window, "Duplicate").click()
    assert len(titles(window)) == 4
    button(window, "Run all").click()
    assert all(window.session.results_of(sid) is not None for sid in (1, 2, 3, 4))


def test_the_commands_tips_say_what_they_do_and_their_keys(window):
    assert "Static, Modal or Buckling" in window.new_study_action.toolTip()
    assert "Shift+F5" in window.run_all_action.toolTip()
    assert "F5" in window.run_action.toolTip()


# ---- a large model --------------------

def test_adding_renaming_and_switching_studies_of_a_20000_member_model_stays_quick(window):
    """The limit the Browser's own test of 20,000 members holds its loading to, 4 s (CI's slow
    runners; a small part of it here): a study edit doesn't draw the model again."""
    import time

    from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef

    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    count = 20_000
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    project.members[count] = MemberDef(count, 1, "Box", "Steel")
    window.session.load(project)
    took = {}

    def timed(name, work):
        start = time.perf_counter()
        work()
        took[name] = time.perf_counter() - start

    timed("add", lambda: window.new_study("modal"))
    timed("duplicate", lambda: window.duplicate_study())
    timed("rename", lambda: window.rename_study(4, "Wind"))
    timed("switch", lambda: [window.choose_study(sid) for sid in (1, 2, 3, 4, 1, 2)])
    timed("settings", lambda: window._settings_changed(
        {**study.values_of(window.session.project, 2), "modes": 4}))
    assert len(titles(window)) == 5 and all(t < 4.0 for t in took.values()), took
    assert window.session.project.members.keys() == project.members.keys()


# ---- findings of the behaviour review ------------------------------------------------------
def test_a_rename_that_changes_nothing_is_not_an_edit(window, qtbot):
    tree = tree_of(window)
    assert tree.edit_study(MODAL)
    qtbot.keyClick(tree.editor, Qt.Key.Key_Return)  # the name as it was
    assert not window.session.dirty
    assert window.message.text() != "Renamed the study."
    assert "Renamed" not in window.results_panel.log.toPlainText()
    assert tree.edit_study(MODAL)
    tree.editor.setText(f"  {tree.editor.text()}  ")  # the same name, padded
    qtbot.keyClick(tree.editor, Qt.Key.Key_Return)
    assert not window.session.dirty


def test_a_noop_rename_keeps_the_results(solved, qtbot):
    tree = tree_of(solved)
    assert tree.edit_study(MODAL)
    qtbot.keyClick(tree.editor, Qt.Key.Key_Return)
    assert marks(solved) == ["done"] * 3


def test_run_all_that_was_stopped_but_finished_does_not_say_it_ran_them_all(manual):
    window, runner = manual
    window.run_all()
    window.stop_analysis()
    end_job(window, runner)  # it finished before it could stop
    assert len(runner.jobs) == 1  # the others were dropped
    assert "Ran 3 studies" not in window.message.text()


def test_the_settings_of_a_failed_study_make_it_out_of_date(manual, dialogs):
    window, runner = manual
    window.choose_study(MODAL)
    window.run_analysis()
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=RuntimeError("boom"), details="tb"))
    window.jobs.poll()
    assert window.studies.state_of(MODAL) == runs.FAILED
    values = study.values_of(window.session.project, MODAL)
    dialogs.answers.append(("study_settings", {**values, "modes": values["modes"] + 1}))
    window.study_settings_action.trigger()
    assert window.studies.state_of(MODAL) == runs.STALE
    assert window.studies.state_of(STATIC) == runs.NOT_RUN  # others not touched


def test_a_study_keeps_the_mode_it_showed_while_another_of_its_kind_is_chosen(solved):
    window = solved
    window.choose_study(MODAL)
    window.duplicate_study(MODAL)  # 4
    window.session.edit("s", lambda p: setattr(p.studies[4], "modes", 3), drops=(4,))
    window.run_analysis()
    window.choose_study(MODAL)
    window.view.choose("Mode shapes", 5)  # the sixth mode
    window.choose_study(4)
    assert window.view.modes["Mode shapes"] <= 2
    window.choose_study(MODAL)
    assert window.view.modes["Mode shapes"] == 5
    assert window.browser_panel.model.result_rows[0].subtitle  # it says so too
    window.choose_study(BUCKLING)
    window.view.choose("Buckling shapes", 1)
    window.choose_study(MODAL)
    window.choose_study(BUCKLING)
    assert window.view.modes["Buckling shapes"] == 1

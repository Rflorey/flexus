"""The bottom panel's tab bar and Log, through the real window: the tabs the mockups draw
(Plot, Problems, Log, Jobs, with Export plot and Maximise at the right), the Log's entry for a
project made new, opened or saved and for a run that starts, finishes (with the time it took and
its summary), is refused, fails or is stopped, and its text, which can be selected and copied.
The window runs its analyses on a ManualRunner here, which leaves each running until the test
ends it."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from flexus.app import reports
from flexus.app.jobs import JobEvent
from flexus.core.model.project import ProjectError
from flexus.gui.qt.logview import EMPTY

from .allresults import all_results
from .runners import ManualRunner
from .test_jobs import solved


@pytest.fixture
def runner():
    return ManualRunner()


def lines(window):
    """The Log's entries as (kind, text), oldest first."""
    return [(entry.kind, entry.text) for entry in window.event_log.entries]


def finish(window, runner, qtbot):
    runner.jobs[-1][0].ended.append(JobEvent("done", solved(runner)))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)


def test_the_tabs_are_the_mockups_in_their_order_with_export_plot_and_maximise(window):
    panel = window.results_panel
    assert panel.titles() == ["Plot", "Problems", "Log", "Jobs"]
    assert panel.tabs.tabText(panel.tabs.currentIndex()) == "Plot"
    bar = panel.tabs.tabBar()
    assert not any(bar.closable(i) for i in range(bar.count()))
    assert panel.export_button.toolTip() == "Export plot"
    assert panel.tabs.maximise_button.toolTip() == "Maximise panel"
    assert not hasattr(panel, "summary")  # the summary moved into the Log


def test_the_log_starts_empty_and_says_so(window):
    """A blank project at start-up: nothing has happened but the app opening."""
    assert window.results_panel.log.toPlainText().strip() == EMPTY
    assert window.event_log.entries == []


def test_a_new_project_an_example_an_open_and_a_save_each_leave_an_entry(window, tmp_path,
                                                                          dialogs):
    window.new()
    window.new_example("Cantilever beam")
    path = tmp_path / "beam.json"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save()
    assert window.open(path)
    assert [text for _, text in lines(window)] == [
        "Started a new project.", "Started the “Cantilever beam” example.", f"Saved {path}",
        f"Opened {path}"]
    assert {kind for kind, _ in lines(window)} == {"project"}
    text = window.results_panel.log.toPlainText()
    assert f"Saved {path}" in text and text.index("Started a new") < text.index("Opened")


def test_an_edit_leaves_the_log_alone(window):
    window.new_example("Cantilever beam")
    before = len(window.event_log.entries)
    window.session.edit("Add a node", lambda project: project.add_node(9, (0.0, 0.0, 9.0)))
    assert len(window.event_log.entries) == before


def test_a_run_that_finishes_logs_its_start_and_its_summary_with_the_time_it_took(
        window, runner, qtbot):
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    assert lines(window)[-1] == ("run", "Started Static — All loads.")
    finish(window, runner, qtbot)
    kind, text = lines(window)[-1]
    first, *rest = text.splitlines()
    assert kind == "run" and first.startswith("Static — All loads finished in ")
    assert first.endswith(" s.")
    assert rest == reports.summary(all_results(window), window.session.project)
    shown = window.results_panel.log.toPlainText()
    assert "REACTIONS" in shown or "DISPLACEMENTS" in shown or rest[0] in shown
    assert all(line in shown for line in rest if line.strip())
    # One entry for the run, not one per line of the summary.
    assert [k for k, _ in lines(window)].count("run") == 2


def test_each_run_adds_an_entry_and_the_summary_headings_are_bold(window, runner, qtbot):
    window.new_example("Cantilever beam")
    for _ in range(2):
        window.run_analysis()
        finish(window, runner, qtbot)
    assert [k for k, _ in lines(window)].count("run") == 4  # started and finished, twice
    log = window.results_panel.log
    document = log.document()
    heading = next(line for line in reports.summary(all_results(window),
                                                   window.session.project) if line.isupper())
    block = document.find(heading).block()
    assert block.charFormat().fontWeight() >= 600 or block.begin().fragment().charFormat(
    ).fontWeight() >= 600


def test_a_refused_run_logs_why(window, runner, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    why = "Add a support (Supports tab) so the structure is held in place."
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=ProjectError(why)))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    kind, text = lines(window)[-1]
    assert kind == "run" and text.startswith("Static — All loads was refused after ")
    assert text.endswith(why)


def test_a_run_that_fails_in_the_solver_logs_the_reason(window, runner, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=ValueError("singular"),
                                             details="trace"))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    kind, text = lines(window)[-1]
    assert kind == "run" and "failed after" in text
    assert text.endswith("The analysis failed inside the solver: ValueError: singular")


def test_a_stopped_run_logs_it(window, runner, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    window.stop_analysis()
    runner.jobs[-1][0].ended.append(JobEvent("cancelled"))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    kind, text = lines(window)[-1]
    assert kind == "run" and text.startswith("Static — All loads was stopped after ")


def test_results_dropped_because_the_project_changed_are_logged_as_that(window, runner, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    results = solved(runner)
    window.session.edit("Add a node", lambda project: project.add_node(9, (0.0, 0.0, 9.0)))
    runner.jobs[-1][0].ended.append(JobEvent("done", results))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    assert "the project changed meanwhile, so its results were dropped" in lines(window)[-1][1]


def test_log_text_can_be_selected_and_copied(window):
    window.new_example("Cantilever beam")
    window.new()
    log = window.results_panel.log
    assert log.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    assert log.isReadOnly()
    log.selectAll()
    log.copy()
    copied = QGuiApplication.clipboard().text()
    assert "Started a new project." in copied and "Cantilever beam" in copied


def test_the_log_scrolls_to_the_newest_entry_while_it_is_at_the_foot(window, runner, qtbot):
    window.resize(900, 700)
    window.results_panel.tabs.setCurrentIndex(2)
    for _ in range(80):
        window.log("project", "Another entry.")
    log = window.results_panel.log
    qtbot.waitUntil(lambda: log.verticalScrollBar().maximum() > 0, timeout=1000)
    bar = log.verticalScrollBar()
    assert bar.value() == bar.maximum()
    bar.setValue(0)  # read an old one: a new entry doesn't pull the view away
    window.log("project", "A last one.")
    assert bar.value() == 0
    assert time.time() - window.event_log.entries[-1].when < 5


def test_each_entry_starts_with_the_time_as_hours_minutes_and_seconds(window):
    import re

    window.new()
    window.log("project", "Two\nlines")
    text = window.results_panel.log.toPlainText().splitlines()
    assert re.fullmatch(r"\d\d:\d\d:\d\d   Started a new project\.", text[0])
    assert re.fullmatch(r"\d\d:\d\d:\d\d   Two", text[1]) and text[2] == "lines"
    assert re.fullmatch(r"\d\d:\d\d:\d\d  Started a new project\.",
                        window.event_log.entries[0].line())
    assert window.event_log.text().count("\n") == 2

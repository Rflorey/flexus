"""Analyses in the background: the progress window, Cancel, and what the window allows
while an analysis runs, as the Tk window's tests of them check it, then the same on a
real worker thread, and how the app ends while one is stopping.

The window here runs its analyses on a ManualRunner, which leaves each running until the
test ends it, as the Tk tests' does. JobController.poll() and show_progress() stand in for
the time that passes, but in the tests of when the progress window opens: the window
polls every 50 ms, and opens the progress window once an analysis has run for 0.4 s.
"""

import sys
import threading
import time

import pytest
import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from flexus.app import analysis, reports, templates
from flexus.app.jobs import JobEvent, ThreadJobRunner
from flexus.core import jobs
from flexus.core.model.project import ProjectError
from flexus.gui.qt import boot
from flexus.gui.qt import window as window_module
from flexus.gui.qt.jobs import POLL_MS, PROGRESS_DELAY_MS, STOPPING
from flexus.gui.qt.window import BUSY, CHANGED, RUNNING, STOP_AND_CLOSE, STOPPED, MainWindow
from flexus.io import native_json

from .edits import edit

#: Long enough for the progress window to open, if it is going to.
LONG_ENOUGH = PROGRESS_DELAY_MS + 4 * POLL_MS


class ManualHandle:
    """A job that makes progress, and ends, when the test says so."""

    def __init__(self):
        self.progress = (None, "")
        self.ended = []
        self.cancelled = False
        self.finished = False

    def poll(self):
        events, self.ended = self.ended, []
        self.finished = self.finished or bool(events)
        return events

    def cancel(self):
        self.cancelled = True


class ManualRunner:
    """Takes jobs, and leaves the test to end them."""

    def __init__(self):
        self.jobs = []

    def submit(self, fn, /, *args, **kwargs):
        handle = ManualHandle()
        self.jobs.append((handle, fn, args))
        return handle


@pytest.fixture
def runner():
    return ManualRunner()


def solved(runner):
    """The outcome of the analysis the window submitted last, worked out here."""
    _, fn, args = runner.jobs[-1]
    return fn(*args)


def gone(dialog):
    """Whether ``dialog`` has closed: it is hidden, or deleted already, as it is once Qt's
    events have run."""
    return not shiboken6.isValid(dialog) or not dialog.isVisible()


class Blocks(QObject):
    """Notes each time a box blocks the window ``watched``, and lets go of it again, as Qt
    tells the window (QEvent.WindowBlocked and WindowUnblocked). Qt ignores the clicks and
    keys a blocked window is given, and the close button on its title bar."""

    def __init__(self, watched):
        super().__init__(watched)
        self.seen = []
        watched.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.WindowBlocked, QEvent.Type.WindowUnblocked):
            self.seen.append(event.type().name)
        return False


def real_box(window, title):
    """A box over ``window`` that keeps the person out of every other window, as those of
    QMessageBox's functions do, but shown rather than run, so that the test goes on while
    it is open."""
    box = QMessageBox(QMessageBox.Icon.Question, title, "", QMessageBox.StandardButton.Ok,
                      window)
    box.setWindowModality(Qt.WindowModality.ApplicationModal)
    return box


def test_an_analysis_runs_in_the_background(window, runner, qtbot):
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    handle, fn, args = runner.jobs[-1]
    assert fn is analysis.solve and args[0] is window.session.project
    assert window.jobs.running and window.session.results is None
    assert window.jobs.dialog is None  # not for an analysis that ends at once
    handle.progress = (None, "Static analysis: solving")
    qtbot.waitUntil(lambda: window.jobs.dialog is not None, timeout=2000)  # it took a while
    dialog = window.jobs.dialog
    assert dialog.isVisible() and dialog.windowModality() == Qt.WindowModality.WindowModal
    assert dialog.windowTitle() == "Running the analysis"
    qtbot.waitUntil(lambda: dialog.label.text() == "Static analysis: solving", timeout=1000)
    assert dialog.bar.maximum() == 0  # moving to and fro: the job can't say how far it is
    handle.ended.append(JobEvent("done", solved(runner)))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=1000)  # it kept checking
    assert window.jobs.dialog is None and gone(dialog)
    assert window.session.results.static is not None
    assert window.message.text().startswith("Analysis finished")


def test_cancel_stops_the_analysis(window, runner, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    handle.progress = (0.25, "Static analysis: assembling")
    window.jobs.show_progress()
    dialog = window.jobs.dialog
    # As it opens, not only once the window next checks on the analysis.
    assert dialog.label.text() == "Static analysis: assembling" and dialog.bar.value() == 250
    qtbot.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
    assert handle.cancelled and not dialog.cancel_button.isEnabled()
    assert dialog.cancel_button.text() == "Stopping…" and dialog.label.text() == STOPPING
    assert window.message.text() == "Stopping the analysis…"
    handle.progress = (0.5, "Static analysis: solving")
    window.jobs.poll()
    assert dialog.label.text() == STOPPING  # progress doesn't hide that it's stopping
    assert dialog.bar.value() == 500
    handle.ended.append(JobEvent("cancelled"))
    window.jobs.poll()
    assert not window.jobs.running and window.jobs.dialog is None
    assert window.session.results is None and window.message.text() == STOPPED


def run_and_stop(window):
    """The buttons that stand for Run and Stop, as (run, stop): in the command bar, then on
    the ribbon's Studies tab."""
    studies = window.ribbon.pages.widget(1)
    [ribbon] = [group.buttons for group in studies.groups if group.title == "Run"]
    return [window.command_bar.run_button, *ribbon[:1]], [window.command_bar.stop_button,
                                                          *ribbon[1:]]


def test_stop_analysis_cancels_before_the_progress_window_opens(window, runner, qtbot):
    """Run is off and Stop on, in the command bar and on the ribbon, until the analysis
    ends."""
    window.new_example("Cantilever beam")
    runs, stops = run_and_stop(window)
    assert [button.defaultAction() for button in runs + stops] == [
        window.run_action, window.run_action, window.stop_action, window.stop_action]

    def shown(running):
        return (all(button.isEnabled() is not running for button in runs)
                and all(button.isEnabled() is running for button in stops))

    assert shown(running=False)
    window.run_action.trigger()
    assert not window.run_action.isEnabled() and window.stop_action.isEnabled()
    qtbot.waitUntil(lambda: shown(running=True), timeout=1000)
    window.stop_action.trigger()
    assert runner.jobs[-1][0].cancelled and not window.stop_action.isEnabled()
    runner.jobs[-1][0].ended.append(JobEvent("cancelled"))
    window.jobs.poll()
    assert window.run_action.isEnabled() and not window.stop_action.isEnabled()
    qtbot.waitUntil(lambda: shown(running=False), timeout=1000)


def test_shift_f5_stops_the_analysis_as_f5_starts_it(window, runner, qtbot):
    """Before the progress window opens, which then takes Escape and Cancel."""
    window.new_example("Cantilever beam")
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    QTest.keySequence(window, QKeySequence("F5"))
    assert len(runner.jobs) == 1 and window.jobs.running
    QTest.keySequence(window, QKeySequence("Shift+F5"))
    assert runner.jobs[-1][0].cancelled and window.message.text() == "Stopping the analysis…"


class Clock:
    """Stands in for the time module in the window: the monotonic clock says ``times`` in
    turn, and the wall clock something else altogether."""

    def __init__(self, *times):
        self.times = list(times)

    def monotonic(self):
        return self.times.pop(0)

    def time(self):
        return 1.7e9


def test_the_status_bar_says_how_long_the_analysis_took(window, runner, monkeypatch, qtbot):
    """As the mockups' "Solved in 4.2 s", from Run to the results, whenever they come."""
    monkeypatch.setattr(window_module, "time", Clock(100.0, 104.2))
    window.new_example("Cantilever beam")
    window.run_analysis()
    assert not window.solved_item.isVisible()
    runner.jobs[-1][0].ended.append(JobEvent("done", solved(runner)))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=1000)  # the window kept checking
    assert window.solved_item.isVisible() and window.solved_item.text() == "Solved in 4.2 s"


def test_shift_f5_stops_the_analysis_from_its_progress_window_too(window, runner, qtbot):
    """The progress window has the keyboard once it opens, 0.4 s in, so it takes Stop's key
    too (review: Shift+F5 did nothing from then on, as the window's key no longer matched)."""
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    window.jobs.show_progress()
    # To the progress window's own window, as the platform gives a key to the one in front.
    QTest.keySequence(window.jobs.dialog.windowHandle(), QKeySequence("Shift+F5"))
    assert handle.cancelled and window.message.text() == "Stopping the analysis…"


@pytest.mark.parametrize("how", ["title bar", "Escape"])
def test_closing_the_progress_window_cancels(window, runner, qtbot, how):
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    window.jobs.show_progress()
    dialog = window.jobs.dialog
    if how == "title bar":
        dialog.close()  # what the title bar's close button does
    else:
        qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert handle.cancelled
    assert dialog.isVisible() and window.jobs.dialog is dialog  # until the analysis stops


def test_a_progress_window_opened_while_stopping_says_so(window, runner):
    window.new_example("Cantilever beam")
    window.run_analysis()
    window.stop_analysis()  # before the progress window has opened
    window.jobs.show_progress()
    assert window.jobs.dialog.label.text().startswith("Stopping")
    assert not window.jobs.dialog.cancel_button.isEnabled()


def test_other_events_than_an_end_leave_the_analysis_running(window, runner):
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    handle.ended.append(JobEvent("log", result="a line of progress"))
    window.jobs.poll()
    assert window.jobs.running and window.session.results is None
    handle.ended.append(JobEvent("done", solved(runner)))
    window.jobs.poll()
    assert not window.jobs.running and window.session.results is not None


def test_nothing_else_starts_while_an_analysis_runs(window, runner, dialogs, tmp_path):
    """Each asked for from code, as their menu items and keys are off meanwhile (the next
    test), but for Save, which is on, and asks where to save a new project, as Save as
    does. Each says the analysis is running, and brings its progress window to the front."""
    window.new_example("Cantilever beam")
    project = window.session.project
    native_json.save(templates.portal_frame(), tmp_path / "other.json")
    window.run_analysis()
    window.jobs.show_progress()  # it has run for a while
    raised = []
    window.jobs.dialog.raise_ = lambda: raised.append("raised")
    window.run_analysis()
    window.new()
    window.new_example("3D frame")
    assert window.open(tmp_path / "other.json") is False
    assert window.save_as() is False
    assert window.save() is False  # Ctrl+S
    window.edit_study_settings()  # as Edit in Properties would, if it were on
    assert raised == ["raised"] * 7  # for each of them
    assert len(runner.jobs) == 1 and window.session.project is project
    assert window.session.path is None
    assert window.properties_panel.settings_rows.values()[2] == (
        "Elements per member", str(project.settings.elements_per_member))
    assert window.message.text() == BUSY and dialogs.asked == []
    disabled = (window.new_action, window.examples_action, window.open_action,
                window.save_as_action, window.study_settings_action,
                window.properties_panel.edit)
    assert not any(part.isEnabled() for part in disabled)
    assert window.save_action.isEnabled() and window.stop_action.isEnabled()
    runner.jobs[0][0].ended.append(JobEvent("done", solved(runner)))
    window.jobs.poll()
    assert window.session.results is not None
    assert all(part.isEnabled() for part in disabled) and window.export_action.isEnabled()


def test_the_keys_of_what_waits_do_nothing_while_an_analysis_runs(window, runner, qtbot):
    """F5, Ctrl+N, Ctrl+O, Ctrl+Shift+S and Alt+Enter, before the progress window opens,
    which then keeps the person out of the window. Run is off, so F5 does nothing: it
    doesn't stop the analysis either, which Shift+F5 does."""
    window.new_example("Cantilever beam")
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    QTest.keySequence(window, QKeySequence("F5"))
    assert len(runner.jobs) == 1 and window.jobs.running
    assert not window.run_action.isEnabled()
    triggered = []
    for action in (window.run_action, window.stop_action, window.new_action,
                   window.open_action, window.save_as_action, window.study_settings_action):
        action.triggered.connect(lambda _checked=False, action=action:
                                 triggered.append(action.text()))
    for keys in ("F5", "Ctrl+N", "Ctrl+O", "Ctrl+Shift+S", "Alt+Return"):
        QTest.keySequence(window, QKeySequence(keys))
    assert triggered == [] and len(runner.jobs) == 1
    assert window.jobs.running and not window.jobs.stopping
    assert window.message.text() == RUNNING


def test_results_of_a_project_changed_meanwhile_are_dropped(window, runner):
    window.new_example("Cantilever beam")
    window.run_analysis()
    results = solved(runner)
    window.session.edit("Add a node", lambda project: project.add_node(9, (0.0, 0.0, 9.0)))
    runner.jobs[-1][0].ended.append(JobEvent("done", results))
    window.jobs.poll()
    assert window.session.results is None and window.message.text() == CHANGED
    assert not window.export_action.isEnabled()
    assert window.results_panel.tabs.count() == 1  # the summary, saying how to get results


def test_a_failed_analysis_says_why(window, runner, dialogs, caplog):
    window.new_example("Cantilever beam")
    window.run_analysis()
    runner.jobs[-1][0].ended.append(
        JobEvent("failed", error=ProjectError("Add a support."), details="Traceback ...\n"))
    window.jobs.poll()
    assert dialogs.asked[-1] == ("error", "Can't run the analysis", "Add a support.")
    assert window.message.text() == "The analysis didn't run. The message says what to fix."
    window.run_analysis()
    runner.jobs[-1][0].ended.append(
        JobEvent("failed", error=RuntimeError("a bug"), details="Traceback (most recent ...\n"))
    window.jobs.poll()
    assert dialogs.asked[-1] == ("error", "Unexpected error", "Something went wrong inside "
                                 "the solver:\n\nRuntimeError: a bug",
                                 "Traceback (most recent ...\n")  # under Show details
    assert "The analysis failed:\nTraceback (most recent ..." in caplog.text
    assert window.message.text() == "The analysis failed." and window.session.results is None


def test_closing_during_an_analysis_asks_first(window, runner, dialogs, qtbot):
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    dialogs.answers.append(("confirm", False))
    assert window.close() is False
    assert window.isVisible() and not handle.cancelled
    dialogs.answers.append(("confirm", True))
    assert window.close()
    assert handle.cancelled and not window.isVisible()
    assert dialogs.asked == [("confirm", "Analysis running", STOP_AND_CLOSE)] * 2
    qtbot.wait(LONG_ENOUGH)  # closed before its progress window opened, which never does
    assert window.jobs.dialog is None


@pytest.mark.parametrize("question", ["confirm", "ask_save"])
def test_a_question_on_closing_as_the_analysis_starts_is_never_blocked(
        window, runner, dialogs, qtbot, monkeypatch, question):
    """Closing the window just after Run asks whether to stop the analysis, then about
    unsaved changes, and the progress window's moment comes while the person reads the
    question. Opened over the question, it would block it until the analysis ended, and
    the person couldn't answer: it waits for the question instead."""
    window.new_example("Cantilever beam")
    edit(window)
    window.run_analysis()
    seen = []

    def ask(*_):
        box = real_box(window, "A question")
        blocks = Blocks(box)
        box.show()
        qtbot.wait(LONG_ENOUGH)  # the person reads it
        seen.append((list(blocks.seen), window.jobs.dialog))
        box.hide()
        box.deleteLater()
        return {"confirm": False, "ask_save": "cancel"}[question]  # the window stays

    if question == "ask_save":
        dialogs.answers.append(("confirm", True))  # stop it and close, answered at once
    monkeypatch.setattr(dialogs, question, ask)
    assert window.close() is False
    assert seen == [([], None)]
    qtbot.waitUntil(lambda: window.jobs.dialog is not None, timeout=2000)  # a moment later
    assert window.jobs.stopping is (question == "ask_save")


def test_the_progress_window_waits_for_a_box_opened_before_it(window, runner, qtbot):
    """As Help ▸ About, opened as the analysis starts."""
    window.new_example("Cantilever beam")
    window.run_analysis()
    box = real_box(window, "About Flexus")
    blocks = Blocks(box)
    box.show()
    qtbot.wait(LONG_ENOUGH)
    assert window.jobs.dialog is None and blocks.seen == []
    box.hide()
    box.deleteLater()
    qtbot.waitUntil(lambda: window.jobs.dialog is not None, timeout=2000)  # a moment later
    assert blocks.seen == []


def stop_and_close(window, runner, dialogs, *answers):
    """Close the window during a long analysis of a new, edited project, answering Yes to
    stopping the analysis, then the questions that follow with ``answers``. Returns whether
    the window closed, and the analysis's handle."""
    window.new_example("Cantilever beam")
    edit(window)  # unsaved, and never saved to a file
    window.run_analysis()
    window.jobs.show_progress()  # the progress window is open
    dialogs.answers += [("confirm", True), *answers]
    return window.close(), runner.jobs[-1][0]


def test_closing_during_an_analysis_can_save_a_new_project(window, runner, dialogs, tmp_path):
    path = tmp_path / "kept.json"
    closed, handle = stop_and_close(window, runner, dialogs, ("ask_save", "save"),
                                    ("save_path", str(path)))  # Save asks where, as Save as
    assert closed and handle.cancelled and not window.isVisible()
    assert native_json.load(path).title == window.session.project.title == "kept"
    assert window.jobs.dialog is None  # gone with the window, while the analysis stops


def test_cancelling_the_last_question_keeps_the_analysis_until_it_stops(window, runner,
                                                                         dialogs):
    closed, handle = stop_and_close(window, runner, dialogs, ("ask_save", "cancel"))
    assert not closed and handle.cancelled and window.isVisible()
    assert window.jobs.running and window.jobs.stopping  # still running until it stops
    assert not window.jobs.dialog.cancel_button.isEnabled()
    assert window.message.text() == "Stopping the analysis…"
    assert not window.stop_action.isEnabled() and not window.run_action.isEnabled()
    # Save as is on again, for a project never saved, but nothing else that waits.
    assert window.save_as_action.isEnabled()
    assert not any(action.isEnabled() for action in (window.new_action, window.open_action,
                                                     window.examples_action))
    window.run_analysis()  # from code, as F5 is off: it starts no second analysis
    assert len(runner.jobs) == 1
    handle.ended.append(JobEvent("cancelled"))
    window.jobs.poll()
    assert not window.jobs.running and window.message.text() == STOPPED


def test_once_the_analysis_is_stopping_the_window_can_be_used_and_closed_again(
        window, runner, dialogs, qtbot):
    """Until Cancel, the progress window keeps the person out of the window, its menus and
    the close button on its title bar among them: Qt ignores them while a box blocks the
    window. While the analysis stops, which a large model's solve can't do part-way, the
    window can be used and closed again, as the Tk window can, and closing then asks only
    about unsaved changes."""
    window.new_example("Cantilever beam")
    edit(window)
    window.run_analysis()
    blocks = Blocks(window)
    window.jobs.show_progress()
    dialog = window.jobs.dialog
    assert blocks.seen == ["WindowBlocked"] and QApplication.activeModalWidget() is dialog
    dialog.move(dialog.pos() + QPoint(60, 40))
    dialog.setAttribute(Qt.WidgetAttribute.WA_Moved, False)  # as the person's drag leaves it
    where = dialog.pos()
    qtbot.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
    assert blocks.seen == ["WindowBlocked", "WindowUnblocked"]
    assert QApplication.activeModalWidget() is None
    assert window.jobs.dialog is dialog and dialog.isVisible() and dialog.pos() == where
    assert dialog.label.text() == STOPPING and window.save_as_action.isEnabled()
    dialogs.answers.append(("ask_save", "discard"))
    assert window.close()
    assert dialogs.asked == [("ask_save",)]  # not again whether to stop the analysis
    assert window.jobs.running and window.jobs.dialog is None and gone(dialog)


def test_a_window_destroyed_another_way_cancels_its_analysis(qtbot, runner, dialogs, settings):
    """As by deleteLater, without closing: its analysis stops, and nothing polls it any
    more, which would fail this test with an error in a deleted object."""
    window = MainWindow(dialogs=dialogs, settings=settings, runner=runner)
    window.new_example("Cantilever beam")
    window.run_analysis()
    handle = runner.jobs[-1][0]
    shiboken6.delete(window)
    assert handle.cancelled
    qtbot.wait(150)  # time for the polls that would have come


# ---- on a worker thread ---------------------------------------------------------------
# Jobs are module-level functions, so that the runner can copy them by value.
def count_until_cancelled(delay):
    """A long job: it counts, saying how far it has got, until it is cancelled, or for at
    most 30 s."""
    for step in range(1, int(30 / delay)):
        jobs.check()
        jobs.update(min(step / 100, 1.0), f"Step {step}")
        time.sleep(delay)


@pytest.fixture
def threaded(qtbot, dialogs, settings):
    """A window that runs its analyses on worker threads, as the app does. A job still
    running at the end is cancelled, and its thread waited for."""
    shown = MainWindow(dialogs=dialogs, settings=settings, runner=ThreadJobRunner())
    qtbot.addWidget(shown)
    with qtbot.waitExposed(shown):
        shown.show()
    yield shown
    shown.jobs.cancel()
    qtbot.waitUntil(lambda: not shown.runner.busy(), timeout=10000)


def test_a_long_job_on_a_thread_shows_its_progress_and_stops_when_cancelled(threaded, qtbot):
    controller = threaded.jobs
    controller.start(count_until_cancelled, 0.01)
    assert controller.running and controller.dialog is None
    qtbot.waitUntil(lambda: controller.dialog is not None and controller.dialog.isVisible(),
                    timeout=3000)
    dialog = controller.dialog
    qtbot.waitUntil(lambda: dialog.label.text().startswith("Step ") and dialog.bar.value() > 0,
                    timeout=3000)
    with qtbot.waitSignal(controller.cancelled, timeout=5000):
        qtbot.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
    assert not controller.running and controller.dialog is None and gone(dialog)
    assert threaded.message.text() == STOPPED


def test_an_analysis_on_a_thread_gives_what_one_at_once_gives(threaded, qtbot):
    threaded.new_example("3D frame")
    threaded.run_analysis()
    assert threaded.jobs.running  # on its thread, at first
    qtbot.waitUntil(lambda: threaded.session.results is not None, timeout=30000)
    project = threaded.session.project
    direct = analysis.solve(project)
    assert threaded.results_panel.summary.toPlainText() == "\n".join(direct.summary)
    assert [view.model().table for view in threaded.results_panel.views.values()] == \
        direct.tables
    assert threaded.message.text().startswith("Analysis finished: static, natural frequencies")
    assert reports.tables(threaded.session.results, project) == direct.tables


# ---- how the app ends while an analysis stops -----------------------------------------
release = threading.Event()  # lets go of the jobs below that stay in their solver


def stay_in_the_solver():
    """A job still inside a solver when the window closes."""
    release.wait(30)


started = []  # the jobs these tests start, to let go of and join afterwards


class StandInWindow:
    """Stands in for MainWindow in boot.run. With ``analyse`` set, it starts an analysis on
    the runner run() gives it, one still inside its solver when the window closes."""

    analyse = False

    def __init__(self, settings=None, runner=None):
        if StandInWindow.analyse:
            started.append(runner.submit(stay_in_the_solver))

    def show(self):
        pass


class StandInApp:
    """Stands in for the QApplication in boot.run: its event loop ends at once."""

    def platformName(self):
        return "stand-in"

    def exec(self):
        return 0


class Exited(Exception):
    pass


@pytest.fixture
def exits(monkeypatch):
    """Run boot.run with no window, and note the os._exit calls."""
    for name, stand_in in (("prepare", lambda: None), ("application", StandInApp),
                           ("show_unexpected_errors", lambda log_path: None),
                           ("close_on_ctrl_c", lambda window: None), ("settings", lambda: None)):
        monkeypatch.setattr(boot, name, stand_in)
    monkeypatch.setattr(window_module, "MainWindow", StandInWindow)
    monkeypatch.setattr(StandInWindow, "analyse", False)
    calls = []

    def _exit(code):
        calls.append(code)
        raise Exited

    monkeypatch.setattr(boot.os, "_exit", _exit)
    release.clear()
    yield calls
    release.set()
    for handle in started:
        handle._thread.join(30)
    started.clear()


def test_run_returns_once_the_window_closes(exits):
    assert boot.run([]) == 0 and exits == []


def test_run_ignores_jobs_that_are_not_the_windows(exits):
    started.append(ThreadJobRunner().submit(stay_in_the_solver))  # a script's own, say
    assert boot.run([]) == 0 and exits == []


@pytest.mark.parametrize("streams", ["console", "none", "closed"])
def test_run_leaves_at_once_while_its_analysis_is_running(exits, monkeypatch, tmp_path,
                                                          streams):
    if streams == "none":  # pythonw, which the flexus-gui launcher runs, has neither
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
    elif streams == "closed":  # flushing them raises ValueError
        closed = open(tmp_path / "output.txt", "w")
        closed.close()
        monkeypatch.setattr(sys, "stdout", closed)
        monkeypatch.setattr(sys, "stderr", closed)
    monkeypatch.setattr(StandInWindow, "analyse", True)
    with pytest.raises(Exited):
        boot.run([])
    assert exits == [0]
    if streams == "closed":  # taken for none, as Python 3.14's argparse asks stdout questions
        assert sys.stdout is None and sys.stderr is None


def test_settings_stays_on_while_an_analysis_runs(window, runner, dialogs):
    """R1.5: a look isn't part of the project, so Home ▸ Settings stays on, and opens, while
    an analysis runs, when New, Open and the study's settings are off."""
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    assert window.jobs.running and not window.study_settings_action.isEnabled()
    assert window.settings_action.isEnabled()
    dialogs.answers.append(("settings", False))
    window.settings_action.trigger()
    assert dialogs.asked[-1] == ("settings",) and window.jobs.running

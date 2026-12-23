"""The bottom panel's Jobs tab through the real window: each background run of the analysis, its
state in a chip in the Properties panel's style (Queued, Running, Finished, Failed, Stopped), its
bar and words of progress, how long it has run, and Stop for one that runs."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import eventlog
from flexus.app.jobs import JobEvent
from flexus.gui.qt.jobsview import NONE, StateChip

from .runners import ManualRunner
from .test_jobs import solved

JOBS = 3  # the tab's place


class Clock:
    """The Jobs tab's own clock, which a test moves."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def manual(window):
    window.jobs.runner = runner = ManualRunner()
    window.job_list._clock = window_clock = Clock()
    runner.clock = window_clock
    return window, runner


def jobs_view(window):
    return window.results_panel.jobs_view


def row_texts(row):
    return (row.name.text(), row.chip.state, row.message.text(), row.elapsed.text())


def end(window, qtbot, runner, event):
    runner.jobs[-1][0].ended.append(event)
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)


def test_before_any_run_the_tab_says_to_press_run(window):
    view = jobs_view(window)
    assert view.empty.text() == NONE and not view.empty.isHidden() and view.rows == []
    assert window.job_list.records == []


def test_a_run_that_finishes_is_listed_with_its_chip_its_full_bar_and_its_time(manual, qtbot):
    window, runner = manual
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    [row] = jobs_view(window).rows
    assert jobs_view(window).empty.isHidden()
    assert row.record.name == "Static, Modal, Buckling" and row.chip.state == "Running"
    assert not row.stop.isHidden() and row.stop.isEnabled()
    runner.clock.now += 4.2
    runner.jobs[-1][0].progress = (0.5, "Static analysis: solving")
    window.jobs.poll()
    assert row.record.fraction == 0.5 and row.message.text() == "Static analysis: solving"
    assert row.bar.fraction == 0.5 and row.elapsed.text() == "4.2 s"
    end(window, qtbot, runner, JobEvent("done", solved(runner)))
    assert row_texts(row) == ("Static, Modal, Buckling", "Finished", "", "4.2 s")
    assert row.bar.fraction == 1.0 and row.stop.isHidden()
    assert window.job_list.records == [row.record] and not row.record.running


def test_a_run_whose_progress_is_unknown_has_a_bar_that_goes_to_and_fro(manual):
    window, runner = manual
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    [row] = jobs_view(window).rows
    assert row.record.fraction is None and row.bar.fraction is None and row.bar.running
    steps = row.bar.step
    jobs_view(window).refresh()
    assert row.bar.step == steps + 1  # moved on a tick: its piece is drawn a little on
    assert jobs_view(window)._timer.isActive()


def test_stop_asks_the_run_to_stop_and_it_ends_as_stopped(manual, qtbot):
    window, runner = manual
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    [row] = jobs_view(window).rows
    runner.clock.now += 2.0
    QTest.mouseClick(row.stop, Qt.MouseButton.LeftButton)
    assert runner.jobs[-1][0].cancelled and window.jobs.stopping
    assert row.message.text() == "Stopping…" and not row.stop.isEnabled()
    end(window, qtbot, runner, JobEvent("cancelled"))
    assert row_texts(row) == ("Static, Modal, Buckling", "Stopped", "", "2.0 s")
    assert row.stop.isHidden() and not jobs_view(window)._timer.isActive()
    assert window.stop_action.isEnabled() is False


def test_a_run_that_fails_is_listed_as_failed_and_a_refused_one_too(manual, qtbot):
    window, runner = manual
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    end(window, qtbot, runner, JobEvent("failed", error=ValueError("x"), details="trace"))
    window.run_analysis()
    from flexus.core.model.project import ProjectError

    end(window, qtbot, runner, JobEvent("failed", error=ProjectError("Add a support.")))
    states = [row.chip.state for row in jobs_view(window).rows]
    assert states == ["Failed", "Failed"]
    assert [r.state for r in window.job_list.records] == ["Failed", "Failed"]


def test_the_newest_run_is_on_top_and_each_has_its_own_row(manual, qtbot):
    window, runner = manual
    window.new_example("Portal frame (2D)")
    window.run_analysis()
    end(window, qtbot, runner, JobEvent("done", solved(runner)))
    window.run_analysis()
    end(window, qtbot, runner, JobEvent("cancelled"))
    window.run_analysis()
    rows = jobs_view(window).rows
    assert [row.chip.state for row in rows] == ["Running", "Stopped", "Finished"]
    assert window.job_list.records[::-1] == [row.record for row in rows]
    assert [row.stop.isHidden() for row in rows] == [False, True, True]
    # The one that runs updates; the ended ones keep their numbers as they were.
    kept = [row.elapsed.text() for row in rows[1:]]
    runner.clock.now += 9.0
    jobs_view(window).refresh()
    assert rows[0].elapsed.text() == "9.0 s"
    assert [row.elapsed.text() for row in rows[1:]] == kept
    end(window, qtbot, runner, JobEvent("cancelled"))


def test_the_chips_are_the_properties_chips_20_px_high_with_a_dot_for_the_state(window, qtbot):
    from flexus.gui.qt.properties import CHIP

    for state in eventlog.STATES:
        chip = StateChip(state)
        qtbot.addWidget(chip)
        assert chip.height() == CHIP == 20 and chip.accessibleName() == state
        assert chip.width() >= 6 + 6 + 4 + 6
    assert StateChip.DOTS["Failed"] == StateChip.DOTS["Stopped"] == "warning"
    assert StateChip.DOTS["Finished"] == StateChip.DOTS["Running"] == "accent"


def test_a_run_by_the_inline_runner_ends_at_once_and_is_listed_finished(window):
    window.new_example("Cantilever beam")
    window.run_analysis()
    [row] = jobs_view(window).rows
    assert row.chip.state == "Finished" and row.stop.isHidden()
    assert row.record.ended is not None and row.record.fraction == 1.0


def test_the_jobs_tab_takes_a_new_look(window):
    window.new_example("Cantilever beam")
    window.run_analysis()
    [row] = jobs_view(window).rows
    window.look_actions["midnight"].trigger()
    pal = row.name.palette()
    assert pal.color(row.name.foregroundRole()) == window.look.color("text")
    assert row.name.font().families() == list(window.look.theme.families("ui"))


@pytest.mark.parametrize("seconds, text", [(0.04, "0.0 s"), (0.4, "0.4 s"), (4.2, "4.2 s"),
                                           (9.94, "9.9 s"), (9.96, "10 s"), (42.0, "42 s"),
                                           (58.4, "58 s"), (65.0, "1 min 5 s"),
                                           (600.0, "10 min 0 s")])
def test_how_long_a_run_has_gone_on_is_written_as_the_status_bar_writes_it(seconds, text):
    assert eventlog.elapsed_text(seconds) == text

"""An agent's tools (flexus.app.agent) on the window's session: what they change shows in the
window at once, its Undo takes it back, and they wait while an analysis runs."""

import pytest

from flexus.app.agent import Toolbox
from flexus.app.studies import DONE
from flexus.gui.qt.window import BUSY

from .runners import ManualRunner


@pytest.fixture
def runner():
    return ManualRunner()


def toolbox(window):
    return Toolbox(window.session, busy=lambda: BUSY if window.jobs.running else "")


def test_rows_added_show_at_once_and_undo_takes_them_back(window):
    window.new_example("Cantilever beam")
    geometry = window.browser_panel.counts()["Geometry"]
    result = toolbox(window).call("add_rows", {"table": "nodes", "rows": [{"x": 4}, {"x": 5}]})
    assert result["keys"] == [3, 4]
    assert geometry.endswith("2 nodes")
    assert window.browser_panel.counts()["Geometry"].endswith("4 nodes")
    assert window.undo_action.isEnabled() and "Add 2 nodes" in window.undo_action.toolTip()
    window.undo()
    assert window.browser_panel.counts()["Geometry"] == geometry


def test_results_of_a_run_show_in_the_window(window):
    window.new_example("Cantilever beam")
    result = toolbox(window).call("run_studies", {"studies": [window.current_study]})
    assert result["studies"][0]["state"] == "Finished"
    assert window.session.results_of(window.current_study) is not None
    assert window.export_action.isEnabled()
    listed = window.studies.studies(window.session.project, window.session.study_results)
    assert listed[0].state == DONE


def test_edits_and_runs_wait_while_an_analysis_runs(window, runner):
    window.new_example("Cantilever beam")
    project = window.session.project
    window.run_analysis()
    box = toolbox(window)
    for name, arguments in (("add_rows", {"table": "nodes", "rows": [{"x": 9}]}),
                            ("delete_rows", {"table": "nodes", "keys": [2]}),
                            ("run_studies", {})):
        assert box.call(name, arguments) == {"error": BUSY}
    assert window.session.project is project and len(runner.jobs) == 1

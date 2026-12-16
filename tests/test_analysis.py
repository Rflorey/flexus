"""The analyses a front end runs as background jobs (flexus.app.analysis)."""

import threading

import numpy as np
import pytest

from flexus.app import analysis, reports, templates
from flexus.app.jobs import InlineJobRunner, ThreadJobRunner
from flexus.core import jobs
from flexus.core.jobs import JobCancelled, Progress


def ended(handle, timeout=60.0):
    """How the job of ``handle`` ended, once it has, with its thread stopped."""
    pause = threading.Event()
    for _ in range(int(timeout / 0.01)):
        events = handle.poll()
        if events:
            if handle._thread is not None:
                handle._thread.join(timeout)
            return events[-1]
        pause.wait(0.01)
    raise AssertionError("the job didn't end")


def numbers(results):
    """Every number of an analysis's results, for comparing them bit for bit."""
    out = [results.static.reaction_total, results.static.applied]
    out += [v for d in results.static.displacements.values() for v in d]
    out += [v for d in results.static.diagrams.values() for a in d.values() for v in a]
    if results.modal is not None:
        out += [results.modal.frequencies, *[s for m in results.modal.shapes for s in m.values()]]
    if results.buckling is not None:
        out += [results.buckling.factors,
                *[s for m in results.buckling.shapes for s in m.values()]]
    return np.concatenate([np.ravel(np.asarray(v, dtype=float)) for v in out])


def test_solve_gives_the_results_and_their_report():
    project = templates.portal_frame()
    solved = analysis.solve(project)
    assert solved.tables == reports.tables(solved.results, project)
    assert solved.summary == reports.summary(solved.results, project)
    assert np.array_equal(numbers(solved.results), numbers(reports.analyze(project)))


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_thread_and_inline_runners_solve_as_a_direct_call_does(name):
    project = templates.EXAMPLES[name]()
    direct = analysis.solve(project)
    for runner in (InlineJobRunner(), ThreadJobRunner()):
        event = ended(runner.submit(analysis.solve, project))
        assert event.kind == "done", event.details
        solved = event.result
        assert np.array_equal(numbers(solved.results), numbers(direct.results))
        assert solved.tables == direct.tables and solved.summary == direct.summary


class StopAtTheReport(Progress):
    """A job's progress that is cancelled as soon as the job says it writes the report."""

    def __init__(self):
        self.messages = []

    def update(self, fraction=None, message=""):
        self.messages.append(message)

    def check(self):
        if self.messages[-1:] == ["Writing the result tables"]:
            raise JobCancelled


def test_an_analysis_cancelled_as_it_ends_stops_before_its_report(monkeypatch):
    written = []
    monkeypatch.setattr(reports, "tables", lambda *args: written.append(args))
    progress = StopAtTheReport()
    with jobs.running(progress), pytest.raises(JobCancelled):
        analysis.solve(templates.portal_frame())
    assert progress.messages[0] == "Checking the model" and written == []

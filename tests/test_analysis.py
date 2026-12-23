"""The analyses a front end runs as background jobs (flexus.app.analysis)."""

import threading

import numpy as np
import pytest

from flexus.app import analysis, reports, templates, viz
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


def same_lines(geometry, other):
    """Whether two viz.ResultGeometry draw the same lines, point for point."""
    a, b = geometry.lines, other.lines
    return (np.array_equal(a.points, b.points) and np.array_equal(a.segments, b.segments)
            and np.array_equal(a.owner, b.owner) and a.ids == b.ids
            and a.node_ids == b.node_ids and geometry.size == other.size)


def test_solve_gives_the_results_their_report_and_the_lines_to_draw_them_on():
    project = templates.portal_frame()
    solved = analysis.solve(project)
    assert solved.tables == reports.tables(solved.results, project)
    assert solved.summary == reports.summary(solved.results, project)
    assert np.array_equal(numbers(solved.results), numbers(reports.analyze(project)))
    assert same_lines(solved.geometry, viz.result_geometry(solved.results.mesh, planar=True))


def test_a_planar_frames_lines_are_laid_out_held_in_its_plane(monkeypatch):
    """As planar frame mode holds a member split into elements (see flexus.fea.shapes)."""
    laid_out = []
    real = viz.result_geometry

    def result_geometry(mesh, **options):
        laid_out.append(options)
        return real(mesh, **options)

    monkeypatch.setattr(viz, "result_geometry", result_geometry)
    project = templates.portal_frame()
    analysis.solve(project)
    project.settings.planar = False
    analysis.solve(project)
    assert laid_out == [{"planar": True}, {"planar": False}]


def test_a_problem_laying_out_the_lines_costs_none_of_the_results(monkeypatch):
    """The lines are only for drawing: with no geometry, a 3D view lays them out itself when
    it first draws a result, and says there what went wrong."""
    def result_geometry(mesh, **options):
        raise ValueError("the lines couldn't be laid out")

    monkeypatch.setattr(viz, "result_geometry", result_geometry)
    project = templates.portal_frame()
    solved = analysis.solve(project)
    assert solved.geometry is None
    assert solved.tables == reports.tables(solved.results, project)
    assert solved.summary == reports.summary(solved.results, project)
    assert np.array_equal(numbers(solved.results), numbers(reports.analyze(project)))


def test_an_analysis_cancelled_while_its_lines_are_laid_out_stops(monkeypatch):
    """flexus.fea.shapes checks for a cancel as it samples the shapes: the cancel isn't
    taken for a problem laying out the lines."""
    def result_geometry(mesh, **options):
        raise JobCancelled

    monkeypatch.setattr(viz, "result_geometry", result_geometry)
    with pytest.raises(JobCancelled):
        analysis.solve(templates.portal_frame())


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_thread_and_inline_runners_solve_as_a_direct_call_does(name):
    project = templates.EXAMPLES[name]()
    direct = analysis.solve(project)
    for runner in (InlineJobRunner(), ThreadJobRunner()):
        event = ended(runner.submit(analysis.solve, project))
        assert event.kind == "done", event.details
        solved = event.result
        assert np.array_equal(numbers(solved.results), numbers(direct.results))
        assert solved.tables == direct.tables and solved.summary == direct.summary
        assert same_lines(solved.geometry, direct.geometry)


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


class StopAtThe3dView(StopAtTheReport):
    """A job's progress that is cancelled as soon as the job says it lays out the 3D
    view."""

    def check(self):
        if self.messages[-1:] == ["Laying out the 3D view of the results"]:
            raise JobCancelled


def test_an_analysis_cancelled_after_its_report_stops_before_the_3d_view(monkeypatch):
    laid_out = []
    monkeypatch.setattr(viz, "result_geometry", lambda *args, **kwargs: laid_out.append(args))
    progress = StopAtThe3dView()
    with jobs.running(progress), pytest.raises(JobCancelled):
        analysis.solve(templates.portal_frame())
    assert "Writing the result tables" in progress.messages and laid_out == []

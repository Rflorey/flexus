"""The analyses a front end runs as background jobs (flexus.app.jobs), and what they give
back.

A job takes the project by value and gives back everything the front end shows of its
outcome, so the window's own thread only shows it. solve() works out the report and the
lines the results are drawn on too, since for a large model each takes a noticeable time:
the tables 0.23 s at 7,686 members, and the lines 0.2 to 0.35 s at 19,760.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..core import jobs
from . import reports, viz


@dataclass
class Solved:
    """An analysis of a project and its report: the results, the result tables (a
    reports.Table each) and the summary (a line of text each), as the Results tab shows
    them, and the viz.ResultGeometry that a 3D view draws the results on, or None if that
    is still to be worked out."""

    results: reports.Results
    tables: list
    summary: list
    geometry: viz.ResultGeometry | None = None


class Restated:
    """The report of results (as Solved has it: ``results``, ``tables``, ``summary`` and
    ``geometry``) with its tables and summary worked out the first time they are asked for,
    in the units in use then. For results whose report was worked out in other units: a
    change of units need not make the tables of a large model until one is opened. ``report``
    is the project as it was solved (flexus.app.reports' second argument)."""

    def __init__(self, results, report, geometry=None):
        self.results, self.report, self.geometry = results, report, geometry
        self._tables = self._summary = None

    @property
    def tables(self):
        if self._tables is None:
            self._tables = reports.tables(self.results, self.report)
        return self._tables

    @property
    def summary(self):
        if self._summary is None:
            self._summary = reports.summary(self.results, self.report)
        return self._summary


def solve(project, study=None):
    """Check and solve ``project``, as reports.analyze does, and work out the report of its
    results and the lines they are drawn on in 3D. The job behind Run analysis in the
    desktop app. An analysis cancelled while it solved stops before the report.

    With ``study``, a StudyDef of the project, it solves only that study's kind, with the loads
    it applies, its own elements per member, modes or buckling modes and the model's planar
    (a buckling study solves the static load state it needs itself). The report then says
    those settings. Without it, all three are solved with the project's settings and all its
    load cases together.

    The lines are only for drawing, so a problem laying them out costs none of the results:
    their geometry is then None, and a 3D view lays them out when it first draws a result,
    saying in its place what went wrong."""
    if study is not None:
        project = replace(project, settings=project.study_settings(study))
    results = reports.analyze(project, static=study is None or study.kind == "static",
                              modal=study is None or study.kind == "modal",
                              buckling=study is None or study.kind == "buckling",
                              loads=None if study is None else study.loads)
    jobs.update(None, "Writing the result tables")
    jobs.check()
    tables, summary = reports.tables(results, project), reports.summary(results, project)
    jobs.update(None, "Laying out the 3D view of the results")
    jobs.check()
    try:
        geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    except Exception:  # a cancel goes on: jobs.JobCancelled is no Exception
        geometry = None
    return Solved(results, tables, summary, geometry)

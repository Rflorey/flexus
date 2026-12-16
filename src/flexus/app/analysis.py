"""The analyses a front end runs as background jobs (flexus.app.jobs), and what they give
back.

A job takes the project by value and gives back everything the front end shows of its
outcome, so the window's own thread only shows it. solve() works out the report too,
since the tables of a large model take a noticeable time to build: 0.23 s at 7,686
members.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core import jobs
from . import reports


@dataclass
class Solved:
    """An analysis of a project and its report: the results, the result tables (a
    reports.Table each) and the summary (a line of text each), as the Results tab shows
    them."""

    results: reports.Results
    tables: list
    summary: list


def solve(project):
    """Check and solve ``project``, as reports.analyze does, and work out the report of its
    results. The job behind Run analysis in the desktop app. An analysis cancelled while
    it solved stops before the report."""
    results = reports.analyze(project)
    jobs.update(None, "Writing the result tables")
    jobs.check()
    return Solved(results, reports.tables(results, project), reports.summary(results, project))

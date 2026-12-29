"""Running studies and reading their results.

A Toolbox runs studies through one callable, ``run(study_ids) -> {study id: RunOutcome}``.
It must solve those studies of the session's project and keep their results in the session
(ProjectSession.accept_study_results) before it returns. run_inline does that in this
thread; a window can give its own, which goes through its job queue.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

from ...core.model.project import ProjectError
from .. import analysis, envelopes, reports, studies
from .common import Tool, ToolError, obj, page

__all__ = ["RunOutcome", "removed_outcome", "run_inline", "tools"]

TABLES = ("Displacements", "Reactions", "Member forces", "Natural frequencies", "Buckling")


@dataclass(frozen=True)
class RunOutcome:
    """How a study's run ended: its ``state`` (flexus.app.studies.STATES), how many
    ``seconds`` it took, its ``summary`` lines, and a ``note``: why it was skipped or didn't
    run."""

    state: str
    seconds: float | None = None
    summary: tuple = ()
    note: str = ""


def removed_outcome():
    """The outcome of a study that was removed, by Undo say, while it waited or ran."""
    return RunOutcome(studies.DIDNT_RUN, note="The study was removed while it ran.")


def run_inline(session, ids):
    """Solve the studies ``ids`` one after another, here, and keep their results."""
    outcomes = {}
    for sid in ids:
        project, revision = session.project, session.revision
        definition = project.studies[sid]
        began = time.monotonic()
        try:
            solved = analysis.solve(project, definition)
        except ProjectError as exc:
            outcomes[sid] = RunOutcome(studies.DIDNT_RUN, time.monotonic() - began,
                                       note=str(exc))
            continue
        except Exception as exc:  # the solver failed, as a window's job can: say so, go on
            outcomes[sid] = RunOutcome(studies.FAILED, time.monotonic() - began,
                                       note=f"Something went wrong in the solver: {exc}")
            continue
        took = time.monotonic() - began
        if not session.accept_study_results(sid, solved.results, revision):
            outcomes[sid] = RunOutcome(studies.STALE, took,
                                       note="The project changed while it ran.")
            continue
        study = studies.StudyRun().study(sid, definition, solved.results)
        outcomes[sid] = RunOutcome(study.state, took, tuple(solved.summary), study.note)
    return outcomes


def require(project, sid):
    sid = int(sid)
    if sid not in project.studies:
        have = ", ".join(str(s) for s in project.studies)
        raise ToolError(f"Study {sid} doesn't exist. The studies are {have}.")
    return sid


def report_of(project, sid):
    """The project as the study ``sid`` solves it, for its report."""
    return replace(project, settings=project.study_settings(project.studies[sid]))


def _run_studies(box, args):
    box.wait()
    session = box.session
    wanted = args.get("studies")
    if wanted is None:
        ids = [s for s in session.project.studies if session.results_of(s) is None]
    elif wanted == "all":
        ids = list(session.project.studies)
    else:
        ids = list(dict.fromkeys(require(session.project, s) for s in wanted))
    if not ids:
        return {"studies": [], "note": "Every study's results are current already."}
    asked = {sid: session.project.studies[sid] for sid in ids}
    outcomes = box.run(ids)
    listed = []
    for sid in ids:
        definition = session.project.studies.get(sid)
        outcome = outcomes.get(sid)
        if definition is None:  # removed while the others ran
            definition, outcome = asked[sid], removed_outcome()
        if outcome is None:
            continue
        if outcome.state == studies.DIDNT_RUN and sid in session.project.studies:
            box.refused[sid] = (session.revision, outcome.note)
        else:
            box.refused.pop(sid, None)
        listed.append({"study": sid, "type": definition.kind, "name": definition.name,
                       "state": studies.STATE_NAMES[outcome.state],
                       "seconds": None if outcome.seconds is None else round(outcome.seconds, 2),
                       "summary": list(outcome.summary), "note": outcome.note})
    return {"studies": listed}


def _column(table, heading):
    """The place of the column of numbers ``heading`` of ``table``: given whole, or without its
    unit."""
    numbers = [i for i in range(1, len(table.columns)) if i not in table.texts]
    for short in (False, True):
        found = [i for i, name in enumerate(table.columns)
                 if i and (name.split(" (")[0] if short else name).lower() == heading.lower()]
        if len(found) == 1:
            break
    else:
        raise ToolError(f"{table.title} has no column {heading!r}. Its columns are "
                        f"{', '.join(table.columns[1:])}.")
    if found[0] not in numbers:
        raise ToolError(f"{table.columns[found[0]]!r} holds names, not numbers. The columns of "
                        f"numbers are {', '.join(table.columns[i] for i in numbers)}.")
    return found[0]


def _combination(results, asked):
    """The place among the loads of an envelope's ``results`` of the combination ``asked``, a
    name or a number."""
    if results.envelope is None and results.buckling_envelope is None:
        raise ToolError("Only an envelope's results have those of each combination. These are of "
                        "one set of loads, so leave combination out.")
    text = str(int(asked) if isinstance(asked, float) else asked).strip().casefold()
    for names in ([loads.name.casefold() for loads in results.loads],
                  [str(loads.combination) for loads in results.loads]):
        if text in names:
            return names.index(text)
    have = [loads.name for loads in results.loads]
    more = f" and {len(have) - 20} more" if len(have) > 20 else ""
    raise ToolError(f"The envelope has no combination {asked!r}. It is of {', '.join(have[:20])}"
                    f"{more}.")


def _cell(value):
    return value if value is None or isinstance(value, str) else (
        int(value) if isinstance(value, int) else float(value))


def _get_results(box, args):
    session, project = box.session, box.session.project
    sid = require(project, args["study"])
    results, stale = session.results_of(sid), False
    if results is None:
        pair = session.stale_of(sid)
        if pair is None:
            raise ToolError(f"Study {sid} has no results. Run it with run_studies.")
        results, stale = pair[0], True
    report = report_of(project, sid)
    result = {"study": sid, "out_of_date": stale}
    if "combination" in args:
        k = _combination(results, args["combination"])
        result["combination"] = results.loads[k].name
        results = envelopes.results_of(results, k)
    if stale:
        result["warning"] = ("The model was edited after this run, so these results don't "
                             "match it. Run the study again.")
    found = {table.title: table for table in reports.tables(results, report)}
    if "table" not in args:
        if "largest" in args or "keys" in args:
            raise ToolError("Name a table to pick rows from.")
        result["summary"] = reports.summary(results, report)
        result["tables"] = [{"table": t.title, "headings": t.columns, "rows": len(t.rows)}
                            for t in found.values()]
        return result
    table = found.get(args["table"])
    if table is None:
        have = ", ".join(found) or "none (see the summary)"
        raise ToolError(f"Study {sid} has no table {args['table']!r}. Its tables are: {have}.")
    rows = [[_cell(v) for v in row] for row in table.rows]
    if "keys" in args:
        wanted = {str(key) for key in args["keys"]}
        rows = [row for row in rows if str(row[0]) in wanted]
        missing = wanted - {str(row[0]) for row in rows}
        if missing:
            raise ToolError(f"{table.title} has no row {sorted(missing)[0]}.")
    if "largest" in args:
        column = _column(table, args["largest"])
        rows = [row for row in rows if row[0] != "Total" and row[column] is not None]
        rows.sort(key=lambda row: -abs(row[column]))
        rows = rows[:int(args.get("count", 10))]
    offset, limit = int(args.get("offset", 0)), int(args.get("limit", 100))
    taken = page(rows, offset, limit)
    result.update(table=table.title, headings=table.columns, note=table.note, rows=taken,
                  total=len(rows), offset=offset)
    if offset + len(taken) < len(rows):
        result["next_offset"] = offset + len(taken)
    return result


def tools(box):
    study = {"type": "integer", "minimum": 1}
    return [
        Tool("run_studies",
             "Solve studies and keep their results. studies is a list of study ids or \"all\"; "
             "left out, it runs those whose results aren't current. It returns for each study "
             "its state, the seconds it took, summary lines in the project's units, and a note "
             "saying why if it was skipped or didn't run. A large model can take a while; run "
             "check_project first.",
             obj(studies={"oneOf": [
                 {"type": "string", "enum": ["all"]},
                 {"type": "array", "items": study, "minItems": 1, "maxItems": 100}]}),
             lambda args: _run_studies(box, args), "run"),
        Tool("get_results",
             "Read a study's results in the project's units. Without table it returns the summary "
             "and the tables there are; with table (Displacements, Reactions, Member forces, "
             "Natural frequencies or Buckling) it returns that table's rows, by node, member or "
             "mode number, which keys can narrow. largest (a column heading, such as uz) returns "
             "the count rows (10 by default) with the largest absolute value there. An envelope's "
             "tables give the largest and smallest of each value, and the combination it is from; "
             "combination (a name or number) gives that one's own results. It says when results "
             "are out of date, and returns at most 500 rows a call.",
             obj(("study",), study=study, table={"type": "string", "enum": list(TABLES)},
                 combination={"type": ["string", "integer"]},
                 keys={"type": "array", "items": {"type": ["integer", "string"]},
                       "maxItems": 500},
                 offset={"type": "integer", "minimum": 0},
                 limit={"type": "integer", "minimum": 1, "maximum": 500},
                 largest={"type": "string"},
                 count={"type": "integer", "minimum": 1, "maximum": 500}),
             lambda args: _get_results(box, args), "read"),
    ]

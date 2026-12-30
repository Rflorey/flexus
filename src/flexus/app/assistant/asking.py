"""What Flexus asks the user before a tool runs: before a study runs (the setting ask_run),
and before a tool that can lose work (ask_delete), in plain words made from its arguments."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import editing
from ..agent.common import FIND, SPECS, case_named, row_key
from ..agent.editing_tools import WORDS
from ..agent.schema import SchemaError, validate
from ..agent.toolbox import DESTRUCTIVE

__all__ = ["NOT_ALLOWED", "Question", "question"]

NOT_ALLOWED = {"error": "The user didn't allow this."}

_PREFIX = {"nodes": "N", "members": "B"}
_UNDO = "You can undo it."


@dataclass(frozen=True)
class Question:
    """An approval card: its ``title``, the ``text`` under it and the ``yes`` button's word;
    the other button is "Don't allow"."""

    title: str
    text: str
    yes: str


def question(name, arguments, *, session, tools, ask_run=True, ask_delete=True):
    """The Question before the call of ``name`` with ``arguments`` on ``session``, or None if
    none is needed: a call that can't be made, or changes nothing, isn't asked about."""
    tool = next((tool for tool in tools if tool.name == name), None)
    if tool is None:
        return None
    try:
        validate(arguments, tool.input_schema)
    except SchemaError:
        return None  # the tool refuses it
    if name == "run_studies":
        return _run(arguments, session) if ask_run else None
    if name not in DESTRUCTIVE or not ask_delete:
        return None
    return _MAKERS[name](arguments, session)


def _many(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _run(arguments, session):
    studies = session.project.studies
    wanted = arguments.get("studies")
    if wanted is None:
        ids = [s for s in studies if session.results_of(s) is None]
    elif wanted == "all":
        ids = list(studies)
    else:
        ids = list(dict.fromkeys(int(s) for s in wanted))
        if any(s not in studies for s in ids):
            return None
    if not ids:
        return None
    if len(ids) <= 2:
        what = _many([studies[s].name for s in ids])
    else:
        what = f"{len(ids)} studies"
    return Question(f"Run {what}?", "Claude wants to run the analysis.", "Run")


def _delete_rows(arguments, session):
    if arguments.get("dry_run"):
        return None
    table, keys = arguments["table"], list(dict.fromkeys(arguments["keys"]))
    where = ""
    try:
        if table in FIND:
            return _delete_named(table, keys, session.project)
        if table in ("node_loads", "member_loads") and len(session.project.load_cases) > 1:
            lid = case_named(SPECS[table], session.project, arguments.get("load_case"))
            where = f" in {session.project.load_cases[lid].name}"
    except ValueError:
        return None  # the tool refuses it
    one, many = WORDS[table]
    if table == "member_design":  # the members stay
        whose = f"{_PREFIX['members']}{keys[0]}" if len(keys) == 1 else f"{len(keys)} members"
        return Question(f"Clear the design data of {whose}?",
                        "Claude wants to clear the buckling lengths and other design data typed "
                        f"for {whose}. {_UNDO}", "Clear")
    if len(keys) == 1:
        key = keys[0]
        if table in _PREFIX:
            named = f"{_PREFIX[table]}{key}"
            title, said = f"Delete {one} {named}?", named
        elif table == "supports":
            title, said = f"Delete the support at N{key}?", f"the support at N{key}"
        else:
            title, said = f"Delete {one} {key}{where}?", f"{one} {key}{where}"
    else:
        title = f"Delete {len(keys)} {many}{where}?"
        if table in _PREFIX and len(keys) <= 6:
            said = _many([f"{_PREFIX[table]}{k}" for k in keys])
        else:
            said = f"{len(keys)} {many}{where}"
    return Question(title, f"Claude wants to delete {said}. {_UNDO}", "Delete")


def _delete_named(table, keys, project):
    """The question before load cases or combinations are deleted: which, and what goes with a
    load case. None if the project refuses."""
    spec = SPECS[table]
    ids = list(dict.fromkeys(row_key(spec, project, key) for key in keys))
    if editing.deletion_of(project, table, ids).refusal:
        return None
    named = spec.named(ids, project)
    title = named if len(ids) == 1 else f"{len(ids)} {spec.plural}"
    also = spec.goes_with(project, ids) if table == "load_cases" else []
    return Question(f"Delete {title}?", f"Claude wants to delete {_many([named, *also])}. {_UNDO}",
                    "Delete")


def _delete_study(arguments, session):
    study = session.project.studies.get(int(arguments["study"]))
    if study is None:
        return None
    return Question(f"Delete study {study.name}?",
                    f"Claude wants to delete the study {study.name}. {_UNDO}", "Delete")


def _lost(arguments, session):
    if arguments.get("discard_changes") and session.dirty:
        return "Its unsaved changes are lost."
    return "Undo can't bring back the one that is open."


def _new_project(arguments, session):
    return Question("Start a new project?",
                    f"Claude wants to start a new project. {_lost(arguments, session)}", "Start")


def _open_project(arguments, session):
    name = Path(arguments["path"]).name
    return Question(f"Open {name}?", f"Claude wants to open {name}. "
                                     f"{_lost(arguments, session)}", "Open")


def _file_name(path, suffix):
    path = Path(path)
    return path.name if path.suffix or not path.name else path.name + suffix


def _save_project(arguments, session):
    if "path" not in arguments:
        if session.path is None:
            return None  # refused: it has no file
        return Question("Save the project?",
                        f"Claude wants to save the project to {session.path.name}.", "Save")
    name = _file_name(arguments["path"], ".json")
    over = " It replaces a file of that name." if arguments.get("overwrite") else ""
    return Question(f"Save the project as {name}?",
                    f"Claude wants to save the project as {name}.{over}", "Save")


def _export_csv(arguments, session):
    name = _file_name(arguments["path"], ".csv")
    over = " It replaces a file of that name." if arguments.get("overwrite") else ""
    return Question(f"Export results to {name}?",
                    f"Claude wants to write the results to {name}.{over}", "Export")


_MAKERS = {"delete_rows": _delete_rows, "delete_study": _delete_study,
           "new_project": _new_project, "open_project": _open_project,
           "save_project": _save_project, "export_csv": _export_csv}

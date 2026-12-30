"""The tools that start, open, save and export. Relative paths start at the toolbox's
workdir, and they return whole paths."""

from __future__ import annotations

from pathlib import Path

from ...core.model.project import ProjectError
from .. import reports, templates
from .common import Tool, ToolError, obj
from .folder import check_private
from .running import report_of, require

__all__ = ["tools"]


def _path(box, text, suffix):
    """The whole path of ``text``, with ``suffix`` if it has none."""
    if not text.strip() or "\0" in text:
        raise ToolError("path: give a file name.")
    path = box.workdir / text
    if not path.name:
        raise ToolError("path: give a file name.")
    path = path if path.suffix else path.with_name(path.name + suffix)
    check_private(path)
    return path


def _keep_changes(box, args):
    box.wait()
    if box.session.dirty and not args.get("discard_changes", False):
        raise ToolError("The open project has unsaved changes. Save it with save_project, or "
                        "pass discard_changes true if the user agrees to lose them.")


def _loaded(box):
    project = box.session.project
    path = box.session.path
    return {"name": project.title, "file": None if path is None else str(path),
            "units": project.units.name,
            "rows": {"nodes": len(project.nodes), "members": len(project.members)}}


def _new_project(box, args):
    _keep_changes(box, args)
    name = args.get("example")
    box.session.load(templates.blank() if name is None else templates.EXAMPLES[name]())
    box.refused.clear()
    return _loaded(box)


def _open_project(box, args):
    _keep_changes(box, args)
    path = _path(box, args["path"], ".json")
    try:
        box.session.open(path)
    except ProjectError as exc:
        raise ToolError(f"Couldn't open {path}: {exc}") from None
    box.refused.clear()
    return _loaded(box)


def _taken(path, args):
    if path.exists() and not args.get("overwrite", False):
        raise ToolError(f"{path} already exists. Pass overwrite true to replace it.")


def _save_project(box, args):
    session = box.session
    if "path" not in args:
        if session.path is None:
            raise ToolError("The project has no file yet. Give a path.")
        session.save()
        return {"saved": str(session.path.absolute())}
    path = _path(box, args["path"], ".json")
    if session.path is None or Path(session.path).absolute() != path:
        box.wait()
        _taken(path, args)
    session.save_as(path)
    return {"saved": str(path)}


def _export_csv(box, args):
    session, project = box.session, box.session.project
    if "study" in args:
        sid = require(project, args["study"])
    else:
        sid = next((s for s in project.studies if session.results_of(s) is not None), None)
    results = None if sid is None else session.results_of(sid)
    if results is None:
        raise ToolError("There are no current results to export. Run the study with "
                        "run_studies first.")
    path = _path(box, args["path"], ".csv")
    _taken(path, args)
    reports.write_csv(results, report_of(project, sid), path)
    return {"exported": str(path), "study": sid}


def tools(box):
    def tool(name, description, schema, handler):
        return Tool(name, description, schema, lambda args: handler(box, args), "file")

    path = {"type": "string"}
    flag = {"type": "boolean"}
    return [
        tool("new_project",
             "Start a new project: blank (steel and one rectangular section) or one of the "
             "worked examples. It replaces the open project and its Undo history, and starts in "
             "SI units (kN, m), but the office frame in US units (kip, ft). It is refused if "
             "there are unsaved changes, unless discard_changes is true: ask the user before "
             "setting it.",
             obj(example={"type": "string", "enum": list(templates.EXAMPLES)},
                 discard_changes=flag),
             _new_project),
        tool("open_project",
             "Open a Flexus project file (.json), replacing the open project and its Undo "
             "history. A relative path starts at the working folder. It is refused if there are "
             "unsaved changes, unless discard_changes is true: ask the user before setting it. "
             "Returns the project's name, whole path and size.",
             obj(("path",), path=path, discard_changes=flag), _open_project),
        tool("save_project",
             "Save the project: to its own file, or with path, to that file, which becomes the "
             "project's (.json is added if the name has no ending). Another file that exists is "
             "not replaced unless overwrite is true. Returns the whole path saved to.",
             obj(path=path, overwrite=flag), _save_project),
        tool("export_csv",
             "Write a study's summary and result tables to a CSV file that opens in Excel, in "
             "the project's units; .csv is added if the name has no ending. Without study, it "
             "exports the first study with current results. It needs current results, and "
             "doesn't replace a file that exists unless overwrite is true. Returns the whole "
             "path written.",
             obj(("path",), path=path, study={"type": "integer", "minimum": 1}, overwrite=flag),
             _export_csv),
    ]

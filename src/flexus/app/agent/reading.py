"""The tools that only read: the project, its tables, their rows and its problems."""

from __future__ import annotations

from types import SimpleNamespace

from ...core import units
from ...core.combinations import CODES
from ...core.model.loads import CATEGORIES, PURPOSES
from ...core.model.project import ProjectError
from ...core.sections import catalogues, properties
from .. import problems, reports, studies, tables
from ..importing import REQUIRED
from .combining import shown_loads
from .common import (FIND, SPECS, Tool, ToolError, case_named, key_list, number_of, obj, page,
                     row_key, shown_keys)
from .designing import described_design

__all__ = ["described", "tools"]

#: The most sections, materials, load cases and studies that describe_project lists, and choices
#: that describe_table lists.
FIRST = 50
_TABLE = {"type": "string", "enum": list(SPECS)}
#: What a material's columns take, beside what their headings say.
_MATERIAL = {
    "E": "left out, a steel grade's own, as nu and rho are: then grade is enough",
    "grade": "a steel grade, for the design checks: it gives fy and fu, by how thick the parts "
             "are",
    "fy": "the yield strength, for the design checks; left out, the grade's",
    "fu": "the ultimate strength, for the design checks; left out, the grade's"}
#: And those of a member's design data.
_LENGTH = "null, the length Flexus finds between the points that hold it; 0, held all along"
_MEMBER_DESIGN = {
    "length_y": _LENGTH, "length_z": _LENGTH,
    "k_y": "null, 1, or what the ends of the length say; it multiplies the length",
    "k_z": "null, 1, or what the ends of the length say; it multiplies the length",
    "length_lt": "null, the length between the points that keep the compression flange from "
                 "moving sideways, taken as the one about the weak axis; 0, held all along",
    "moment_factor": "null, worked out from the moments in each combination",
    "loads_at": "null, the top flange, the cautious choice for loads that push down"}
#: What the columns of some tables take, by their keys.
_TAKES = {"materials": _MATERIAL, "member_design": _MEMBER_DESIGN}


def study_state(box, sid):
    """(state, note, results) of the study ``sid``: its state as flexus.app.studies has it,
    what was said of a skipped or refused one, and "current", "out of date" or "missing"."""
    session = box.session
    results = session.results_of(sid)
    if results is not None:
        definition = session.project.studies[sid]
        study = studies.StudyRun().study(sid, definition, results)
        return study.state, study.note, "current"
    refused = box.refused.get(sid)
    stale = "out of date" if session.stale_of(sid) is not None else "missing"
    if refused is not None and refused[0] == session.revision:
        return studies.DIDNT_RUN, refused[1], stale
    return (studies.STALE if stale == "out of date" else studies.NOT_RUN), "", stale


def find_problems(box):
    """The project's problems: what a run would refuse or warn about."""
    project = box.session.project
    notes, error = [], ""
    try:
        notes += reports.check(project).warnings
    except ProjectError as exc:
        error = str(exc)
    for results in box.session.study_results.values():
        notes += [note for note in results.notes if note not in notes]
    return problems.collect(project, SimpleNamespace(notes=notes), error)


def history(session):
    return {"undo": session.undo_label, "redo": session.redo_label}


def _listing(spec, project):
    keys = spec.keys(project)
    headings, rows = tables.export_texts(spec, project, keys[:FIRST])
    return {"headings": headings, "rows": rows, "more": max(0, len(keys) - FIRST)}


def described(project, sid):
    """The study ``sid`` of ``project`` and its own settings."""
    d = project.studies[sid]
    return {"study": sid, "type": d.kind, "name": d.name,
            "elements_per_member": d.elements_per_member,
            **({"modes": d.modes} if d.kind == "modal" else {}),
            **({"buckling_modes": d.buckling_modes} if d.kind == "buckling" else {}),
            **({"loads": shown_loads(project, d.loads)} if d.kind != "modal" else {})}


def _combinations(project):
    """How many combinations there are of each purpose, and the code of the generated ones."""
    code = next((CODES[c.code] for c in project.combinations.values() if c.generated), None)
    return {**{purpose: len(project.envelope_combinations(purpose)) for purpose in PURPOSES},
            "code": code}


def _describe_project(box, args):
    session, project = box.session, box.session.project
    box_of = None
    if project.nodes:
        axes = list(zip(*project.nodes.values(), strict=True))
        box_of = {name: [float(units.to_display("length", pick(axis))) for axis in axes]
                  for name, pick in (("min", min), ("max", max))}
    listed = []
    for sid in list(project.studies)[:FIRST]:
        state, _, results = study_state(box, sid)
        listed.append({**described(project, sid), "state": studies.STATE_NAMES[state],
                       "results": results})
    return {
        "name": project.title,
        "file": None if session.path is None else str(session.path.absolute()),
        "unsaved_changes": session.dirty,
        "units": {"system": project.units.name, **project.units.as_dict()},
        "settings": {"planar": project.settings.planar,
                     "self_weight": project.self_weight},
        "rows": {name: len(spec.keys(project)) for name, spec in SPECS.items()
                 if name != "member_design"},
        "bounding_box": box_of,
        "sections": _listing(SPECS["sections"], project),
        "materials": _listing(SPECS["materials"], project),
        "load_cases": [{"number": lid, "name": case.name, "type": case.kind,
                        "self_weight": case.self_weight, "loads": case.count}
                       for lid, case in list(project.load_cases.items())[:FIRST]],
        "more_load_cases": max(0, len(project.load_cases) - FIRST),
        "combinations": _combinations(project),
        "design": described_design(project),
        "studies": listed,
        "more_studies": max(0, len(project.studies) - FIRST),
        "problems": problems.count(find_problems(box)),
        "history": history(session),
    }


def _field(column, project, default):
    """A column of a table, as describe_table gives it."""
    field = {"column": column.key, "heading": column.heading}
    if column.kind == "computed":
        field["worked_out"] = True
        return field
    field["required"] = (column.kind != "check" and not column.optional
                         and not column.automatic and column.default is None
                         and default in (None, ""))
    if column.labels is not None:
        field["choices"] = list(column.labels)
    elif column.options is not None:
        choices = column.choices(project)
        field["choices"] = choices[:FIRST]
        if len(choices) > FIRST:
            field["more_choices"] = len(choices) - FIRST
    elif column.kind == "check":
        field["choices"] = [True, False]
    field["default"] = default
    return field


def _describe_table(box, args):
    project = box.session.project
    spec = SPECS[args["table"]]
    texts = tables.form_texts(spec, spec.defaults(project), project)
    form = {c.key: c for c in spec.form_columns({"shape": "rectangle"})}
    columns = []
    # A combination's factors are one value to a tool, not a column for each load case.
    shown = spec.columns if spec.name == "combinations" else spec.shown_columns(project)
    for column in shown:
        if spec.name == "sections" and column.key == "shape":
            column = spec.form_shape
        default = texts.get(column.key)
        if column.key == "shape":
            default = "rectangle"
        elif column.key == "releases":
            default = "none"
        elif column.key == "case" or column.key in REQUIRED.get(spec.name, ()):
            default = None  # what the form starts with is for a person, who sees it there
        if column.key == "size":  # a section's catalogue size: given, not worked out
            columns.append({"column": column.key, "heading": column.heading, "required": False,
                            "default": None, "takes": "a catalogue designation, such as IPE "
                            "300 or W14x22 (find_sections), which fills in the shape and its "
                            "sizes; shown as the size in words otherwise"})
            continue
        columns.append(_field(column, project, default))
        if column.key == "category":
            columns[-1]["choices"] = {kind: spec.choices(project, column, {"type": kind})
                                      for kind in CATEGORIES}
        elif column.key.startswith("psi"):
            columns[-1]["takes"] = "0 to 1; left out, the one that EN 1990 recommends"
        elif column.key in _TAKES.get(spec.name, ()):
            columns[-1]["takes"] = _TAKES[spec.name][column.key]
    if spec.name == "combinations":
        names = [case.name for case in project.load_cases.values()]
        columns.insert(2, {"column": "factors", "heading": "Factors", "required": True,
                           "load_cases": names[:FIRST], "takes": "the factor of each load case "
                           "in it, by name: {\"Dead\": 1.35, \"Wind\": 1.5}"})
    result = {"table": spec.name, "key": "name" if spec.name in FIND else spec.key_column,
              "columns": columns}
    if spec.name == "sections":
        result["shapes"] = {
            shape: [_field(c, project, texts.get(c.key) if c.key in form else "")
                    for c in fields]
            for shape, fields in spec.params.items()}
    return result


def _loads_at(spec, keys, asked):
    """Those of the loads ``keys`` that are at the nodes or on the members ``asked``, in each
    load case that has one."""
    at = {}
    for key in keys:
        at.setdefault(key[1], []).append(key)
    numbers = [number_of(value) for value in asked]
    for number in numbers:
        if number not in at:
            raise ToolError(spec.missing.format(number))
    return [key for number in numbers for key in at[number]]


def _typed(spec, project, keys):
    """Of the rows ``keys`` of a table with values that Flexus works out until others are typed:
    which were typed, and the rows with one that a person should look at."""
    columns = [c.key for c in spec.shown_columns(project) if c.automatic]
    if not columns:
        return {}
    typed, look = [], []
    for key in keys:
        row = spec.row(project, key)
        automatic = {name for name in columns if isinstance(row[name], tables.Auto)}
        own = [name for name in columns if name not in automatic and row[name] is not None]
        if own:
            typed.append({"key": key, "columns": own})
        if any(row[name].look for name in automatic):
            look.append(key)
    return {"typed": typed, **({"to_look_at": look} if spec.name == "member_design" else {})}


def _list_rows(box, args):
    project = box.session.project
    spec = SPECS[args["table"]]
    loads = isinstance(spec, tables.LoadsSpec)
    if "load_case" in args:
        keys = spec.keys(project, case_named(spec, project, args["load_case"]))
    else:
        keys = spec.keys(project)
    if "keys" in args:
        keys = (_loads_at(spec, keys, args["keys"]) if loads else
                [row_key(spec, project, key) for key in args["keys"]])
    offset, limit = int(args.get("offset", 0)), int(args.get("limit", 100))
    headings, rows = tables.export_texts(spec, project, keys[offset:offset + limit])
    taken = page(rows, 0, limit)
    end = offset + len(taken)
    listed = keys[offset:end]
    if loads:
        listed = [number for _, number in listed]
    elif spec.name in FIND:
        listed = shown_keys(spec, project, listed)
    result = {"table": spec.name, "headings": headings, "keys": listed, "rows": taken,
              "total": len(keys), "offset": offset,
              **_typed(spec, project, keys[offset:end])}
    if end < len(keys):
        result["next_offset"] = end
    return result


def _find_sections(box, args):
    try:
        found = catalogues.find(args.get("text", ""), args.get("standard"))
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    limit = int(args.get("limit", 30))
    listed = []
    for e in found[:limit]:
        worked = properties(catalogues.lookup(e.designation), rho=7850.0)
        listed.append({
            "designation": e.designation, "standard": e.standard, "family": e.family,
            "shape": e.shape,
            "dimensions": {key: (value if key == "slope" else
                                 float(units.fmt_display("dim", value, 5)))
                           for key, value in e.params},
            "A": float(units.fmt_display("area", worked.A, 5)),
            "Iy": float(units.fmt_display("inertia", worked.Iy, 5)),
            "Iz": float(units.fmt_display("inertia", worked.Iz, 5)),
            "mass": float(units.fmt_display("mass_length", worked.mass, 4))})
    return {"sizes": listed, "found": len(found), "more": max(0, len(found) - limit),
            "units": {"dimensions": units.unit("dim"), "A": units.unit("area"),
                      "Iy": units.unit("inertia"), "Iz": units.unit("inertia"),
                      "mass": units.unit("mass_length"), "slope": "%"}}


def _about(problem):
    """What a Problem is about, for a result."""
    if problem.entity is None:
        return None
    kind, key = problem.entity
    if kind == "many":  # of one kind
        return {"kind": key[0][0], "keys": key_list(number for _, number in key)}
    return {"kind": kind, "key": problem.name or key}


def _check_project(box, args):
    found = find_problems(box)
    listed = [{"severity": p.severity, "message": p.message, "about": _about(p)}
              for p in found[:FIRST]]
    return {"problems": listed, "errors": problems.count(found, problems.ERROR),
            "warnings": problems.count(found, problems.WARNING),
            "more": max(0, len(found) - FIRST)}


def tools(box):
    def tool(name, description, schema, handler):
        return Tool(name, description, schema, lambda args: handler(box, args), "read")

    return [
        tool("describe_project",
             "Summarise the open project: its name and file, units, analysis settings, how many "
             "rows each table has, the box around the nodes (in the length unit), its sections "
             "and materials, its load cases, how many combinations it has, its studies with their "
             "loads and states, its design code and what the checks to it still need, the number "
             "of problems and what Undo and Redo would do. Call it first, and again when you are "
             "unsure what the model holds. It lists at most 50 of each, and counts the rest.",
             obj(), _describe_project),
        tool("describe_table",
             "Say which columns a row of one input table has: each column's key (use it in "
             "add_rows and update_rows), its heading with the unit in use, whether it is "
             "required, its choices and the value a new row starts with. Call it before adding "
             "or changing rows of a table you haven't used yet. A section's size columns depend "
             "on its shape, so they are listed by shape; its size column takes a catalogue "
             "designation (find_sections) and fills them in. A custom outline's rings are JSON "
             "text, [[[y, z], ...], ...] in the dimension unit, the first ring the outer "
             "boundary and the rest holes. Columns marked worked_out can't be set.",
             obj(("table",), table=_TABLE), _describe_table),
        tool("list_rows",
             "List the rows of one input table as the app shows them, with the headings and their "
             "units, the key of each row and the total. Use it to find keys and to check what was "
             "added. Numbers are texts with up to 6 significant figures, in the project's units. "
             "Loads are those of every load case, or of load_case alone. member_design has each "
             "member's buckling lengths: those typed are listed under typed, the rest are worked "
             "out, and to_look_at has the members whose length a person should give. It returns "
             "at most 500 rows, fewer if they are long; pass next_offset as offset for the rest.",
             obj(("table",), table=_TABLE, load_case={"type": ["string", "integer"]},
                 keys={"type": "array", "items": {"type": ["integer", "string"]},
                       "maxItems": 500},
                 offset={"type": "integer", "minimum": 0},
                 limit={"type": "integer", "minimum": 1, "maximum": 500}),
             _list_rows),
        tool("find_sections",
             "Search the catalogues of standard sections by designation, as a person types "
             "it, case and spaces ignored: 'IPE 3', 'w14', 'L100', 'HSS 8x4'. EN has IPE, HEA, "
             "HEB, HEM, UPN, UPE, angles (L 100x100x10), CHS, RHS and SHS; AISC has W, HSS and "
             "Pipe. Returns the matching sizes in table order (at most limit, 30 by default), "
             "each with its shape, dimensions, A, Iy, Iz and mass per length (steel, 7850 "
             "kg/m³) in the project's units. To use one, add a section with its designation as "
             "its size: add_rows on sections with {\"name\": \"IPE 300\", \"size\": \"IPE "
             "300\"} takes its shape and dimensions.",
             obj(text={"type": "string"}, standard={"type": "string", "enum": ["EN", "AISC"]},
                 limit={"type": "integer", "minimum": 1, "maximum": 100}),
             _find_sections),
        tool("check_project",
             "List what would stop an analysis or is worth a warning, such as a missing support, "
             "an unconnected member or, with a design code, a buckling length to look at, each "
             "with the nodes or members it is about. Use it after "
             "building or changing a model and before run_studies. It returns at most 50 "
             "problems and counts the rest. An unstable structure can still be refused only "
             "when a study runs.",
             obj(), _check_project),
    ]

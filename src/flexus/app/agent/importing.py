"""The tools that import a table file or a drawing into the project. Each shows what it
would add first, and then makes one edit through the session, all or nothing."""

from __future__ import annotations

import hashlib
import json

from ...core import units
from ...io.dxf import read_dxf
from ...io.files import ReadError
from ...io.sheets import read_sheets
from .. import importing, tables
from ..session import copy_project
from .common import SPECS, Tool, ToolError, case_named, key_list, obj, shown_keys
from .editing_tools import WORDS
from .folder import file_path, sheet_of

__all__ = ["tools"]

#: The most problems that a preview lists, and rows it shows.
_PROBLEMS, _SHOWN = 20, 10
_PREVIEW_FIRST = ("Preview the import first, with apply false, and tell the user what it will "
                  "add.")
_CHANGED = "The file or the project has changed since the preview; preview it again."


class _Nothing(Exception):
    """An import that would change nothing: no Undo step."""


def _token(box, tool, path, args):
    """What a preview gives and apply must give back: it stands for the arguments, the file
    as it was and the project as it was."""
    stat = path.stat()
    asked = {k: v for k, v in args.items() if k not in ("apply", "preview", "path")}
    state = [tool, str(path), stat.st_size, stat.st_mtime_ns, box.session.revision, asked]
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:16]


def _check_token(box, args, token):
    """Refuse to apply unless ``args`` give the token of a preview made, still ``token``."""
    box.wait()
    given = args.get("preview")
    if given not in box.previews:
        raise ToolError(_PREVIEW_FIRST)
    if given != token:
        raise ToolError(_CHANGED)


def _problems(found):
    listed = [{**({"row": row} if row is not None else {}), "problem": text}
              for row, text in found[:_PROBLEMS]]
    return {"problems": listed, "problem_count": len(found)}


def _refuse(found):
    """Raise ToolError for the (where, sentence) that an import found, if any."""
    if found:
        where, text = found[0]
        where = f"row {where}: " if isinstance(where, int) else ""
        more = f" There are {len(found) - 1} more." if len(found) > 1 else ""
        raise ToolError(f"Nothing was imported. {where}{text}{more}")


def _label(counts, path):
    """"Import 24 members from frame.xlsx", or "Import 3 tables from ...", of ``counts``
    {table: rows}."""
    counts = {name: n for name, n in counts.items() if n}
    if len(counts) == 1:
        (name, n), = counts.items()
        one, many = WORDS[name]
        what = f"a {one}" if n == 1 else f"{n} {many}"
    else:
        what = f"{len(counts)} tables"
    return f"Import {what} from {path.name}"


def _file_units(given):
    found = {}
    for quantity, label in given.items():
        if quantity not in units.QUANTITIES:
            raise ToolError(f"units: {quantity!r} isn't a quantity. They are "
                            f"{', '.join(units.QUANTITIES)}.")
        found[quantity] = importing.unit_label(quantity, label)
        if found[quantity] is None:
            raise ToolError(f"units: {label!r} isn't a unit of {quantity}. Give one of "
                            f"{', '.join(units.UNIT_TABLE[quantity])}.")
    return found


def _plans(path, args, project):
    """The TablePlan of each part, with the name of its sheet."""
    sheets = read_sheets(path)
    file_units = _file_units(args.get("units", {}))
    plans = []
    for index, part in enumerate(args["parts"]):
        sheet = sheet_of(sheets, part.get("sheet"), path)
        span = part.get("rows")
        if span is not None and not 1 <= span[0] <= span[1]:
            raise ToolError(f"parts[{index}]: rows is [first, last] row numbers of the file.")
        fill = dict(part.get("fill") or {})
        if "load_case" in part:
            case_named(SPECS[part["table"]], project, part["load_case"])
            fill["case"] = part["load_case"]
        try:
            plan = importing.plan_table(
                part["table"], sheet.rows, columns=part.get("columns"),
                header_row=part.get("header_row"), span=span, fill=fill,
                file_units=file_units)
        except ValueError as exc:
            raise ToolError(f"parts[{index}]: {exc}") from None
        if not plan.records:
            raise ToolError(f"parts[{index}]: the sheet {sheet.name!r} has no rows to import.")
        plans.append((plan, sheet.name))
    count = sum(len(plan.records) for plan, _ in plans)
    if count > importing.MOST_ROWS:
        raise ToolError(f"That is {count} rows, and one import takes {importing.MOST_ROWS}. "
                        "Import it in parts with rows [first, last].")
    return plans


def _import_tables(box, args):
    path = file_path(box, args["path"])
    existing = args.get("existing", "refuse")
    apply = args.get("apply", False)
    token = _token(box, "import_tables", path, {**args, "existing": existing,
                                                "units": args.get("units", {})})
    if apply:
        _check_token(box, args, token)
    try:
        plans = _plans(path, args, box.session.project)
    except ReadError as exc:
        raise ToolError(str(exc)) from None
    only = [plan for plan, _ in plans]

    trial = copy_project(box.session.project)
    results = importing.apply_tables(trial, only, existing)
    ordered = sorted(plans, key=lambda p: importing.ORDER.index(p[0].table))
    found = [(row, f"{r.table}: {text}" if len(results) > 1 else text)
             for r in results for row, text in r.problems]
    if not apply:
        parts = []
        for (plan, sheet), result in zip(ordered, results, strict=True):
            spec = SPECS[plan.table]
            headings, rows = tables.export_texts(spec, trial,
                                                 (result.added + result.updated)[:_SHOWN])
            parts.append({
                "table": plan.table, "sheet": sheet, "header_row": plan.header_row,
                "columns": [{"file": m.header, "column": m.column,
                             **({"unit": m.unit} if m.unit else {})} for m in plan.matched],
                **({"ignored": plan.ignored} if plan.ignored else {}),
                "add": len(result.added), "update": len(result.updated),
                "skip": result.skipped, "unchanged": result.unchanged,
                "headings": headings, "rows": rows, **_problems(result.problems)})
        box.previews.add(token)
        return {"applied": False, "file": str(path), "parts": parts, "preview": token,
                "note": "Nothing has changed. Tell the user what this will add, then call "
                        "again with the same arguments, apply true and this preview."}

    _refuse(found)
    counts = {r.table: 0 for r in results}
    for r in results:
        counts[r.table] += len(r.added) + len(r.updated)
    if not any(counts.values()):
        return {"applied": False, "note": "Every row is in the project already, so nothing "
                                          "changed."}
    label = _label(counts, path)

    def change(project):
        done = importing.apply_tables(project, only, existing)
        _refuse([problem for r in done for problem in r.problems])
        return done

    done = box.edit(label, change)
    return {"applied": True, "label": label,
            "parts": [{"table": r.table, "added": len(r.added), "updated": len(r.updated),
                       "skipped": r.skipped, "unchanged": r.unchanged,
                       "keys": shown_keys(SPECS[r.table], box.session.project,
                                          r.added + r.updated)} for r in done]}


def _import_dxf(box, args):
    path = file_path(box, args["path"])
    apply = args.get("apply", False)
    asked = {**args, "plane": args.get("plane", "as_drawn"),
             "existing_nodes": args.get("existing_nodes", True)}
    token = _token(box, "import_dxf", path, asked)
    if apply:
        _check_token(box, args, token)
    try:
        drawing = read_dxf(path)
    except ReadError as exc:
        raise ToolError(str(exc)) from None
    length = units.unit("length")
    unit = drawing.unit
    if "units" in args:
        unit = importing.unit_label("length", args["units"])
        if unit is None:
            raise ToolError(f"units: give one of {', '.join(units.UNIT_TABLE['length'])}.")
    if unit is None:
        said = (f"says it is in {drawing.unit_name}, which Flexus doesn't have"
                if drawing.unit_name else "doesn't say its unit")
        raise ToolError(f"The drawing {said}. Give units, the drawing's length unit "
                        f"({', '.join(units.UNIT_TABLE['length'])}); ask the user if unsure.")
    project = box.session.project
    try:
        plan = importing.plan_dxf(
            project, drawing, args["layers"], unit=unit, plane=asked["plane"],
            at=args.get("at"), tolerance=args.get("tolerance"),
            existing_nodes=asked["existing_nodes"])
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    if len(plan.members) > importing.MOST_ROWS or len(plan.nodes) > importing.MOST_ROWS:
        raise ToolError(f"That is {len(plan.members)} members and {len(plan.nodes)} nodes, and "
                        f"one import takes {importing.MOST_ROWS} of each. Import fewer layers "
                        "at a time.")
    trial = copy_project(project)
    nodes, members, problems = importing.apply_dxf(trial, plan)
    found = [(None, text) for text in problems]
    if not apply:
        by_layer = dict.fromkeys(args["layers"], 0)
        for layer, *_ in plan.members:
            by_layer[layer] += 1
        ends = [trial.nodes[n] for m in members
                for n in (trial.members[m].start, trial.members[m].end)]
        extents = None
        if ends:
            axes = list(zip(*ends, strict=True))
            extents = {name: [round(float(units.to_display("length", pick(a))), 6)
                              for a in axes]
                       for name, pick in (("min", min), ("max", max))}
        headings, rows = tables.export_texts(SPECS["members"], trial, members[:_SHOWN])
        result = {"applied": False, "file": str(path), "drawing_unit": unit,
                  "length_unit": length, "nodes": {"new": len(nodes), "reused": len(plan.reused)},
                  "members": {"total": len(members), "by_layer": by_layer},
                  "skipped": dict(plan.skipped), "extents": extents, "headings": headings,
                  "rows": rows, **_problems(found)}
        if drawing.unit and unit != drawing.unit:
            result["unit_warning"] = (f"The drawing says it is in {drawing.unit}; it was read "
                                      f"in {unit} as units asked.")
        if project.settings.planar and ends and any(p[1] for p in ends):
            result["warning"] = ("The model is a planar frame in X-Z, but some of these nodes "
                                 "are off that plane. Choose plane \"xz\", or turn planar off "
                                 "with set_analysis_settings.")
        box.previews.add(token)
        result["preview"] = token
        result["note"] = ("Nothing has changed. Tell the user what this will add, then call "
                          "again with the same arguments, apply true and this preview.")
        return result

    _refuse(found)
    if not members:
        raise ToolError("Those layers give no new members, so nothing was imported.")
    label = _label({"members": len(members)}, path)

    def change(project):
        added_nodes, added_members, refused = importing.apply_dxf(project, plan)
        _refuse([(None, text) for text in refused])
        return added_nodes, added_members

    added_nodes, added_members = box.edit(label, change)
    return {"applied": True, "label": label,
            "added": {"nodes": key_list(added_nodes), "members": key_list(added_members)},
            "reused_nodes": len(plan.reused), "skipped": dict(plan.skipped)}


def tools(box):
    def tool(name, description, schema, handler):
        return Tool(name, description, schema, lambda args: handler(box, args), "edit")

    text = {"type": "string"}
    number = {"type": "number"}
    flag = {"type": "boolean"}
    cells = {"type": "object",
             "additionalProperties": {"type": ["number", "string", "boolean", "null"]}}
    part = obj(("table",), table={"type": "string", "enum": list(importing.SPECS)}, sheet=text,
               columns={"type": "object", "additionalProperties": {"type": ["string", "null"]}},
               header_row={"type": "integer", "minimum": 0},
               rows={"type": "array", "items": {"type": "integer"}, "minItems": 2,
                     "maxItems": 2},
               fill=cells, load_case={"type": ["string", "integer"]})
    releases = {"type": "string", "enum": ["none", "start", "end", "both"]}
    chosen = obj(("section", "material"), section=text, material=text, releases=releases)
    return [
        tool("import_tables",
             "Add the rows of a CSV or Excel file to the input tables, as one Undo step. Read "
             "the file with read_file first. parts says which sheet and rows go to which table. "
             "Headers are matched to the column keys and titles that describe_table lists, with "
             "a unit in brackets read off them (\"X (mm)\"); columns maps other headers, or "
             "column letters, to column keys (null leaves one out). fill gives values, in the "
             "project's units, for rows that don't have them, such as the material; nothing is "
             "filled in silently. Loads go in the load case that a Case column names, or that "
             "load_case does; it must be in the project. units {quantity: unit} says the file's "
             "units where headers don't; else they are the project's. A row whose key is in the "
             "project is refused, or with existing \"update\" changed, or with \"skip\" passed "
             "over. Members can use nodes imported with them. First call it with apply false "
             "(the default): it changes nothing and returns the matched columns, the counts, "
             "the first rows as Flexus reads them, every problem by file row, and preview. Tell "
             "the user, then call again with apply true and that preview. It is all or nothing.",
             obj(("path", "parts"), path=text,
                 parts={"type": "array", "items": part, "minItems": 1, "maxItems": 20},
                 units={"type": "object", "additionalProperties": text},
                 existing={"type": "string", "enum": ["refuse", "update", "skip"]},
                 apply=flag, preview=text),
             _import_tables),
        tool("import_dxf",
             "Make members from the straight lines of a DXF drawing, as one Undo step. Read it "
             "with read_file first. layers names the layers to import, each with the section, "
             "material and releases its members take; other layers are left out. Each line is a "
             "member, and ends within tolerance (project length units; 1 mm by default) share a "
             "node, with existing_nodes (the default) also with nodes already in the model. "
             "units is the drawing's length unit, needed if it says none: never guess it. plane "
             "\"as_drawn\" keeps x, y, z; \"xz\" takes an elevation, the drawing's y being up "
             "(model Z); \"yz\" takes x as model Y and y as Z. at [x, y, z] is where the "
             "drawing's origin goes. Lines that cross are not split: they join only at ends. "
             "First call it with apply false (the default): it changes nothing and returns new "
             "and reused nodes, members by layer, what is skipped, extents, the first members "
             "and preview. Tell the user, then call again with apply true and that preview.",
             obj(("path", "layers"), path=text,
                 layers={"type": "object", "additionalProperties": chosen}, units=text,
                 plane={"type": "string", "enum": ["as_drawn", "xz", "yz"]},
                 at={"type": "array", "items": number, "minItems": 3, "maxItems": 3},
                 tolerance={"type": "number", "minimum": 0}, existing_nodes=flag, apply=flag,
                 preview=text),
             _import_dxf),
    ]

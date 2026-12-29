"""The tools that change the project. Each makes one edit through the session, so it is one
Undo step, shown by whatever listens to the session, and all or nothing."""

from __future__ import annotations

import math
from itertools import product

from ...core import units
from ...core.dofs import DOF_NAMES
from .. import editing, tables
from ..importing import MOST_ROWS, REQUIRED, RESTRAINTS, add_row, row_texts
from ..session import copy_project
from .combining import LOADS, study_loads
from .common import SPECS, Tool, ToolError, case_named, key_list, obj, row_key, shown_keys
from .generate import PATTERNS
from .reading import described, history
from .schema import validate

__all__ = ["WORDS", "tools"]

#: What one row, and several, of each table are called in an edit's label.
WORDS = {"nodes": ("node", "nodes"), "members": ("member", "members"),
         "sections": ("section", "sections"), "materials": ("material", "materials"),
         "supports": ("support", "supports"), "node_loads": ("point load", "point loads"),
         "member_loads": ("member load", "member loads"),
         "load_cases": ("load case", "load cases"),
         "combinations": ("combination", "combinations"),
         "member_design": ("member's design data", "members' design data")}
_TABLE = {"type": "string", "enum": list(SPECS)}
_KEY = {"type": ["integer", "string"]}
_FACTORS = {"type": "object", "additionalProperties": {"type": ["number", "string", "null"]}}
_VALUES = {"type": "object", "properties": {"factors": _FACTORS},
           "additionalProperties": {"type": ["number", "string", "boolean", "null"]}}
_CASE = {"type": ["string", "integer"]}
_STUDY = {"type": "integer", "minimum": 1}
_STUDY_SETTINGS = obj(elements_per_member={"type": "integer"}, modes={"type": "integer"},
                      buckling_modes={"type": "integer"})


def _counted(name, count, verb):
    one, many = WORDS[name]
    return f"{verb} a {one}" if count == 1 else f"{verb} {count} {many}"


def _as_columns(spec, project, row):
    """The values of ``row`` by the columns of ``spec``'s table, where each load case has one for
    its factor in a combination, which a tool gives as "factors", by load case."""
    if spec.name != "combinations":
        return row
    values = dict(row)
    factors = values.pop("factors", {})
    for key in values:
        if key not in ("name", "purpose"):
            raise ToolError(f"combinations has no column {key!r} here. Its columns are name, "
                            "purpose, factors.")
    for name, factor in factors.items():
        values[spec.factor_key(tables.find_case(project, name))] = factor
    return values


def _add_rows(box, args):
    box.wait()
    spec, rows = SPECS[args["table"]], args["rows"]
    if "load_case" in args:
        case_named(spec, box.session.project, args["load_case"])
        rows = [{"case": args["load_case"], **row} for row in rows]

    for index, row in enumerate(rows):
        missing = [key for key in REQUIRED.get(spec.name, ()) if key not in row]
        if spec.name == "supports":
            missing += [key for key in RESTRAINTS if key not in row]
        if missing:
            raise ToolError(f"rows[{index}]: give {', '.join(missing)}: they aren't filled in "
                            "for you.")

    def change(project):
        keys = []
        for index, row in enumerate(rows):
            try:
                keys.append(add_row(spec, project, _as_columns(spec, project, row)))
            except ValueError as exc:  # ProjectError is one
                raise ToolError(f"rows[{index}]: {exc}") from None
        return keys

    keys = box.edit(_counted(spec.name, len(rows), "Add"), change)
    return {"table": spec.name, "added": len(keys),
            "keys": shown_keys(spec, box.session.project, keys)}


def _update_rows(box, args):
    box.wait()
    spec, changes = SPECS[args["table"]], args["changes"]
    changed = []

    def change(project):
        for index, item in enumerate(changes):
            try:
                key = row_key(spec, project, item["key"],
                              item.get("load_case", args.get("load_case")))
                shape = project.sections[key].shape if spec.name == "sections" else None
                texts = row_texts(spec, project, _as_columns(spec, project, item["values"]),
                                  shape)
                edit = tables.update_row(spec, project, key, texts)
                if edit is not None:
                    changed.append(edit.change(project))
            except ValueError as exc:
                raise ToolError(f"changes[{index}]: {exc}") from None
        if not changed:
            raise _Nothing

    try:
        box.edit(_counted(spec.name, len(changes), "Change"), change)
    except _Nothing:
        return {"table": spec.name, "changed": 0, "keys": [],
                "note": "Every row already had those values, so nothing changed."}
    return {"table": spec.name, "changed": len(changed),
            "keys": shown_keys(spec, box.session.project, changed)}


class _Nothing(Exception):
    """An edit that would change nothing: no Undo step."""


def _removed(before, after):
    """The keys of what is gone, by table. A member's row of member_design goes with it."""
    return {name: shown_keys(spec, before, gone) for name, spec in SPECS.items()
            if name != "member_design"
            and (gone := [k for k in spec.keys(before) if not spec.has(after, k)])}


def _less(before, after):
    """The combinations that a deletion took the factor of a load case out of, by table: {} if
    there are none."""
    less = [cid for cid, c in after.combinations.items()
            if c.factors != before.combinations[cid].factors]
    return {"combinations": shown_keys(SPECS["combinations"], after, less)} if less else {}


def _delete_rows(box, args):
    spec = SPECS[args["table"]]
    project = box.session.project
    keys = [row_key(spec, project, key, args.get("load_case")) for key in args["keys"]]
    dry_run = args.get("dry_run", False)
    if spec.name == "member_design":
        return _clear_design(box, [key for key in keys if key in project.member_design], dry_run)
    deletion = editing.deletion_of(project, spec.name, keys)
    if deletion.refusal:
        raise ToolError(deletion.refusal)

    def change(project):
        try:
            deletion.edit.change(project)
        except ValueError as exc:
            raise ToolError(str(exc)) from None

    if dry_run:
        after = copy_project(project)
        change(after)
        less = _less(project, after)
        return {"dry_run": True, "would_delete": _removed(project, after),
                **({"would_change": less} if less else {})}
    box.wait()
    box.edit(deletion.edit.label, change)
    less = _less(project, box.session.project)
    return {"deleted": _removed(project, box.session.project),
            **({"changed": less} if less else {})}


def _clear_design(box, keys, dry_run):
    """Clear what was typed of the design of the members ``keys``, who stay."""
    if dry_run:
        return {"dry_run": True, "would_clear": key_list(keys)}
    box.wait()
    if not keys:
        return {"cleared": [], "note": "Nothing was typed for them, so nothing changed."}
    edit = editing.deletion_of(box.session.project, "member_design", keys).edit
    box.edit(edit.label, edit.change)
    return {"cleared": key_list(keys)}


class _Nodes:
    """The project's nodes filed by position, to find the one within 1e-9 m of a point."""

    CELL = 2e-9

    def __init__(self, nodes):
        self.cells = {}
        for nid, xyz in nodes.items():
            self.add(nid, xyz)

    def _cell(self, xyz):
        # clamped, so a point too far out to file is still refused by the project, not here
        return tuple(math.floor(max(-1e290, min(1e290, v)) / self.CELL) for v in xyz)

    def add(self, nid, xyz):
        self.cells.setdefault(self._cell(xyz), []).append((nid, xyz))

    def find(self, xyz):
        cell = self._cell(xyz)
        for offset in product((-1, 0, 1), repeat=3):
            for nid, p in self.cells.get(tuple(map(sum, zip(cell, offset, strict=True))), ()):
                if max(abs(a - b) for a, b in zip(p, xyz, strict=True)) <= 1e-9:
                    return nid
        return None


def _chosen(project, args, what):
    """The section or material (``what``) that the generated members take."""
    held = getattr(project, f"{what}s")
    name = args.get(what)
    if name is None:
        if not held:
            raise ToolError(f"The project has no {what}. Add one to the {what}s table first.")
        return next(iter(held))
    if name not in held:
        have = ", ".join(repr(n) for n in list(held)[:20]) or "none"
        raise ToolError(f"There is no {what} called {name!r}. The project has: {have}.")
    return name


def _generate(box, args):
    box.wait()
    project = box.session.project
    pattern, params = args["pattern"], args["params"]
    make, schema = PATTERNS[pattern]
    validate(params, schema, "params")
    section, material = (_chosen(project, args, what) for what in ("section", "material"))
    structure = make(**params, planar=project.settings.planar)
    origin = args.get("origin", [0, 0, 0])
    added = {"nodes": [], "members": [], "supports": []}
    reused = {"nodes": 0, "members": 0, "supports": 0}

    def change(project):
        found = _Nodes(project.nodes)
        ids = []
        for xyz in structure.nodes:
            at = [float(v + o) for v, o in zip(xyz, origin, strict=True)]
            si = tuple(units.to_si("length", v) for v in at)
            nid = found.find(si)
            if nid is None:
                values = {"x": at[0], "y": at[1], "z": at[2]}
                nid = add_row(SPECS["nodes"], project, values)
                found.add(nid, project.nodes[nid])
                added["nodes"].append(nid)
            else:
                reused["nodes"] += 1
            ids.append(nid)
        joined = {frozenset((m.start, m.end)) for m in project.members.values()}
        for start, end in structure.members:
            pair = frozenset((ids[start], ids[end]))
            if pair in joined:
                reused["members"] += 1
                continue
            joined.add(pair)
            added["members"].append(add_row(SPECS["members"], project, {
                "start": ids[start], "end": ids[end], "section": section,
                "material": material}))
        for node, held in structure.supports.items():
            if ids[node] in project.supports:
                reused["supports"] += 1
                continue
            values = {"node": ids[node], **{dof: dof in held for dof in DOF_NAMES}}
            added["supports"].append(add_row(SPECS["supports"], project, values))
        if not any(added.values()):
            raise ToolError("All of that structure is in the model already.")

    def checked(project):
        try:
            change(project)
        except ToolError:
            raise
        except ValueError as exc:  # ProjectError is one
            raise ToolError(str(exc)) from None

    box.edit(f"Add a {pattern.replace('_', ' ')}", checked)
    result = {"pattern": pattern, "section": section, "material": material,
              "added": {name: key_list(keys) for name, keys in added.items()},
              "already_there": reused}
    if box.session.project.settings.planar and any(y + origin[1] for _, y, _ in structure.nodes):
        result["warning"] = ("The model is a planar frame in X-Z, but this structure has nodes "
                             "off that plane. Turn planar off with set_analysis_settings.")
    return result


def _set_units(box, args):
    box.wait()
    if not args:
        raise ToolError("Give a system, quantities, or both.")
    now = box.session.project.units
    try:
        choice = units.Units.from_json(args["system"]) if "system" in args else now
        if "quantities" in args:
            choice = units.Units.of({**choice.as_dict(), **args["quantities"]})
    except (ValueError, TypeError) as exc:
        raise ToolError(str(exc)) from None
    if choice != now:
        def change(project):
            project.units = choice

        box.edit("Change the units", change, drops=(), model=False)
    return {"changed": choice != now, "units": {"system": choice.name, **choice.as_dict()}}


def _set_settings(box, args):
    box.wait()
    if not args:
        raise ToolError("Give planar, self_weight, or both.")
    project = box.session.project
    now = {"planar": project.settings.planar, "self_weight": project.self_weight}
    changes = {name: value for name, value in args.items() if now[name] != value}
    if changes:
        def change(project):
            if "planar" in changes:
                project.settings.planar = changes["planar"]
            if "self_weight" in changes:
                project.self_weight = changes["self_weight"]

        box.edit("Change the analysis settings", change)
    return {"changed": bool(changes), **now, **changes,
            "self_weight_in": [case.name for case in box.session.project.load_cases.values()
                               if case.self_weight]}


def _study(project, sid):
    sid = int(sid)
    if sid not in project.studies:
        have = ", ".join(str(s) for s in project.studies)
        raise ToolError(f"Study {sid} doesn't exist. The studies are {have}.")
    return sid


def _set_study(definition, settings):
    """Give the StudyDef ``definition`` the ``settings`` its kind has."""
    own = {"modal": "modes", "buckling": "buckling_modes"}.get(definition.kind)
    for name, value in settings.items():
        if name not in ("elements_per_member", own):
            raise ToolError(f"A {definition.kind} study has no setting {name!r}.")
        setattr(definition, name, int(value))
    definition.check()


def _loads_given(project, kind, args):
    """The StudyLoads that ``args`` give a study of ``kind``, or None."""
    if "loads" not in args:
        return None
    if kind == "modal":
        raise ToolError("A modal study applies no loads, so leave loads out.")
    return study_loads(project, args["loads"])


def _add_study(box, args):
    box.wait()
    loads = _loads_given(box.session.project, args["kind"], args)

    def change(project):
        sid = project.add_study(args["kind"], args.get("name"), loads=loads)
        _set_study(project.studies[sid], args.get("settings", {}))
        return sid

    sid = box.edit("Add a study", change, drops=(), model=False)
    return described(box.session.project, sid)


def _change_study(box, args):
    box.wait()
    sid = _study(box.session.project, args["study"])
    before, study = described(box.session.project, sid), box.session.project.studies[sid]
    settings, name = args.get("settings", {}), args.get("name")
    loads = _loads_given(box.session.project, study.kind, args) or study.loads
    if name is None and not settings and "loads" not in args:
        raise ToolError("Give a name, settings or loads.")
    new_settings = loads != study.loads or any(before.get(key) != value
                                               for key, value in settings.items())
    renamed = name is not None and name.strip() != before["name"]

    def change(project):
        project.set_study_loads(sid, loads)  # which may name it, unless a name is given
        if name is not None:
            project.rename_study(sid, name)
        _set_study(project.studies[sid], settings)

    if renamed or new_settings:
        label = "Change the study's settings" if new_settings else "Rename a study"
        box.edit(label, change, drops=(sid,) if new_settings else (), model=False)
    return {"changed": renamed or new_settings, **described(box.session.project, sid)}


def _delete_study(box, args):
    box.wait()
    sid = _study(box.session.project, args["study"])
    box.edit("Delete a study", lambda project: project.delete_study(sid),
                     drops=(sid,), model=False)
    return {"deleted": sid, "studies": list(box.session.project.studies)}


def _step(box, args, step):
    box.wait()
    session = box.session
    there = session.undo_steps if step == "undo" else session.redo_steps
    steps = int(args.get("steps", 1))
    if not there:
        raise ToolError(f"There is nothing to {step}.")
    if steps > there:
        raise ToolError(f"There are {there} edits to {step}, not {steps}.")
    event = getattr(session, step)(steps)
    return {"undone" if step == "undo" else "redone": event.label, "steps": event.steps,
            "history": history(session)}


def tools(box):
    def tool(name, description, schema, handler):
        return Tool(name, description, schema, lambda args: handler(box, args), "edit")

    values = {**_VALUES, "description": "Column key to value, as describe_table lists them."}
    change = obj(("key", "values"), key=_KEY, load_case=_CASE, values=values)
    return [
        tool("add_rows",
             "Add rows to one input table: nodes, members, sections, materials, supports, point "
             "loads (node_loads), member loads, load cases or combinations. Give values in the "
             "project's units, by the column keys describe_table lists. A member must give start, "
             "end, section and material; a support its node and true or false for each of ux, uy, "
             "uz, rx, ry and rz; a load its node or member; a section its name and either a shape "
             "with its sizes or a catalogue size alone, {\"name\": \"IPE 300\", \"size\": \"IPE "
             "300\"} (find_sections); a load case its name and type; a combination its name, "
             "purpose and factors, {\"Dead\": 1.35, \"Wind\": 1.5}. If there are several load "
             "cases, load_case, or a row's case, says which one a load goes in. Other columns "
             "left out take the value a new form starts with. It is one Undo step and all or "
             "nothing: a refused row is named by its place in rows (from 0) and nothing is added. "
             "Returns the keys added; at most 5000 rows a call, and use generate_structure for "
             "regular structures.",
             obj(("table", "rows"), table=_TABLE,
                 rows={"type": "array", "items": values, "minItems": 1, "maxItems": MOST_ROWS},
                 load_case=_CASE),
             _add_rows),
        tool("update_rows",
             "Change values in existing rows of one input table, giving each row's key and only "
             "the columns to change, in the project's units. Changing a key column renumbers or "
             "renames the row, and what refers to it follows. If there are several load cases, "
             "load_case, for the call or for one change, says which the loads are in; a new case "
             "moves a load to that one. A combination's factors change only the load cases they "
             "name, and 0 takes one out. member_design has a row for each member already: change "
             "its buckling lengths here, and give null for a value to go back to the one Flexus "
             "works out. It is one Undo step and all or nothing, and returns the keys of the rows "
             "that changed. At most 5000 rows a call.",
             obj(("table", "changes"), table=_TABLE,
                 changes={"type": "array", "items": change, "minItems": 1,
                          "maxItems": MOST_ROWS},
                 load_case=_CASE),
             _update_rows),
        tool("delete_rows",
             "Delete rows of one input table by key. Deleting a node also deletes its members, "
             "support and loads, deleting a member its load, and deleting a load case its loads, "
             "the generated combinations with it and its factor in the typed ones. A section or "
             "material that members use, or a load case or combination that a study runs, is "
             "refused. In member_design it clears what was typed for the members, and they stay. "
             "Set dry_run true to see what would be deleted without changing anything. "
             "load_case says which one the loads are in, if there are several. It is one Undo "
             "step and returns the keys deleted, by table.",
             obj(("table", "keys"), table=_TABLE,
                 keys={"type": "array", "items": _KEY, "minItems": 1, "maxItems": MOST_ROWS},
                 load_case=_CASE, dry_run={"type": "boolean"}),
             _delete_rows),
        tool("generate_structure",
             "Add a whole regular structure in one Undo step; lengths are in the project's "
             "length unit, Z is up, and it starts at origin. params by pattern: continuous_beam "
             "{spans}; portal_frame {bays, storeys, base?, frames?, frame_spacing?} in X-Z, "
             "repeated along Y; truss {type: pratt|howe|warren, span, depth, panels} in X-Z; "
             "building_frame {bays_x, bays_y, storeys, base?}; lattice_tower {height, "
             "base_width, top_width, panels, bracing?: x|k, base?}. Members are rigidly joined "
             "beams of one section and material (by default the project's first), supports are "
             "added but no loads, and nodes, members and supports already in the model are "
             "reused. Returns the keys added, by table; at most 5000 members.",
             obj(("pattern", "params"), pattern={"type": "string", "enum": list(PATTERNS)},
                 params={"type": "object"}, section={"type": "string"},
                 material={"type": "string"},
                 origin={"type": "array", "items": {"type": "number"}, "minItems": 3,
                         "maxItems": 3}),
             _generate),
        tool("set_units",
             "Change the units the project's values are shown and given in, by a unit system, "
             "by single quantities, or both (quantities override the system). Use it when the "
             "user works in other units; the model itself and its results don't change. "
             "Quantities are length, dim, area, inertia, disp, rotation, force, moment, "
             "line_load, stress, modulus (E), density, section_modulus (W), warping (Iw) and "
             "mass_length. It is one Undo step and returns the units now in use.",
             obj(system={"type": "string", "enum": list(units.SYSTEMS)},
                 quantities={"type": "object", "additionalProperties": {"type": "string"}}),
             _set_units),
        tool("set_analysis_settings",
             "Turn the model's planar frame mode or self-weight on or off; every study uses them. "
             "Planar analyses a frame in the X-Z plane only; self-weight adds each member's "
             "weight downward, from its material's density, to a load case, which self_weight_in "
             "names. It is one Undo step, puts all results out of date and returns both settings.",
             obj(planar={"type": "boolean"}, self_weight={"type": "boolean"}), _set_settings),
        tool("add_study",
             "Add a study (static, modal or buckling) at the end of the list. settings may give "
             "elements_per_member (1 to 50), modes (modal, 1 to 30) or buckling_modes (buckling, "
             "1 to 20). loads says what a static or buckling study applies: apply \"all\", the "
             "default, every load case together; \"case\" or \"combination\", the one that of "
             "names; \"envelope\", the largest and smallest of every result over the combinations "
             "that of says, \"strength\", \"service\" or \"every\". A name another study of that "
             "kind has gets a number after it. It is one Undo step and returns the study with its "
             "id.",
             obj(("kind",), kind={"type": "string", "enum": ["static", "modal", "buckling"]},
                 name={"type": "string"}, settings=_STUDY_SETTINGS, loads=LOADS),
             _add_study),
        tool("change_study",
             "Rename a study or change its settings: elements_per_member (1 to 50), modes for a "
             "modal study (1 to 30), buckling_modes for a buckling one (1 to 20); or its loads, "
             "as add_study takes them: a study still named after its loads is then named after "
             "the new ones. Changing settings or loads puts that study's results out of date. It "
             "is one Undo step and returns the study.",
             obj(("study",), study=_STUDY, name={"type": "string"}, settings=_STUDY_SETTINGS,
                 loads=LOADS),
             _change_study),
        tool("delete_study",
             "Delete a study and its results, by id. A project keeps at least one study, so the "
             "last can't be deleted. It is one Undo step and returns the ids left.",
             obj(("study",), study=_STUDY), _delete_study),
        tool("undo",
             "Take back the last edits, as the app's Undo does, including edits the user made. "
             "Use it to reverse a mistake; redo brings them back. Returns the label of the "
             "latest edit taken back, how many were, and what Undo and Redo would do next.",
             obj(steps={"type": "integer", "minimum": 1}),
             lambda box, args: _step(box, args, "undo")),
        tool("redo",
             "Make again the edits that undo took back. Any new edit clears what can be redone. "
             "Returns the label of the first edit made again, how many were, and what Undo and "
             "Redo would do next.",
             obj(steps={"type": "integer", "minimum": 1}),
             lambda box, args: _step(box, args, "redo")),
    ]

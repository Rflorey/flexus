"""Editing the model from Properties and the ribbon, for any front end: which fields of what is
selected can be changed, what changing one does, what a New form starts with and what Delete
deletes, with no UI toolkit.

Every field is a column of one of the input tables (flexus.app.tables), named ``spec.column``:
"members.section", "nodes.x", "supports.ux". The specs stay the single source of how text is
read and what is refused: a field's text is turned into an edit by tables.update_rows, and a
New form's by tables.add_row, so the messages are the Tk app's ("X must be a number, not
'abc'.") and the project checks every edit as it checks any other. A front end shows
control() for each field, and makes the Edit that commit() reads, through its
ProjectSession, which makes it on a copy of the project, all or nothing:

    edit = editing.commit(project, selection, "members.section", "HEB 200")
    if edit is not None:
        bridge.edit(edit.label, edit.change, edit.message)

What a selection stands for in the tables is rows_of(): a node, its row of Nodes and of
Supports if it has a support; a member, its row of Members; a section or material, its own;
a point load or a member load, its row of those tables (the selection kinds "node_load" and
"member_load", which the Browser's Loads rows give); and several nodes or several members
together, their rows of Nodes or Members, a field then showing the value they share or being
mixed. Changing a field of several sets it on all of them, in one edit.

A New form (new_form) is a part's fields as the spec starts them, from what is selected
(a member takes its two nodes from two selected nodes, a support or point load the selected
node, a member load the selected member); add() reads it, and the front end then selects
what was added (selection_of). Delete (deletion) names what it deletes with it, a node's
members, support and load, in the question to ask first.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from ..core import units
from ..core.dofs import DOF_NAMES
from . import tables

__all__ = ["DOF_NAMES", "FORM_KINDS", "FORM_TITLES", "Control", "Deletion", "FieldRow",
           "NewForm", "add", "commit", "commit_shape", "control", "deletion", "deletion_of",
           "form_control", "form_rows", "locate_error", "new_form", "new_message", "refill",
           "reunit", "rows_of", "selection_of", "shape_sizes"]

SPECS = {spec.name: spec for spec in tables.SPECS}
#: The spec of each kind of thing selected, and of each kind of part a form adds.
KIND_SPEC = {"node": "nodes", "member": "members", "section": "sections",
             "material": "materials", "node_load": "node_loads", "member_load": "member_loads"}
FORM_SPEC = {"node": "nodes", "member": "members", "section": "sections",
             "material": "materials", "support": "supports", "node_load": "node_loads",
             "member_load": "member_loads"}
#: The parts a form adds, in the ribbon's order, and what each form is headed.
FORM_KINDS = tuple(FORM_SPEC)
FORM_TITLES = {"node": "New node", "member": "New member", "section": "New section",
               "material": "New material", "support": "New support",
               "node_load": "New point load", "member_load": "New member load"}
#: How a member's releases are worded in Properties' box, and read back (the value).
RELEASE_CHOICES = (("none", "none"), ("start", "start"), ("end", "end"), ("both ends", "both"))
#: The kinds of support the box offers, by what each holds (the spec's quick sets), and the
#: word Properties says for a support that matches none ("Custom").
SUPPORT_CHOICES = tuple(text for text, _ in tables.SupportsSpec.quick_sets if text != "None")
#: What each size field of a section is called in Properties, which is narrow: the diameter
#: of a circle is d, of a pipe D.
SIZE_LABELS = {"b": "Width b", "h": "Depth h", "t": "Wall t", "A": "Area A", "Iy": "Iy",
               "Iz": "Iz", "J": "J", "cy": "cy", "cz": "cz", "tw": "Web tw", "tf": "Flange tf",
               "r": "Root r", "r1": "Root r1", "r2": "Toe r2", "b2": "Bottom b2",
               "tf2": "Bottom tf2", "slope": "Slope", "ro": "Corner ro", "ri": "Corner ri",
               "rings": "Outline"}
#: The labels that differ by shape.
_SHAPE_SIZE_LABELS = {("angle", "h"): "Leg h", ("angle", "b"): "Leg b",
                      ("angle", "t"): "Thickness t", ("i", "b"): "Flange b",
                      ("channel", "b"): "Flange b", ("tee", "b"): "Flange b",
                      ("tee", "tw"): "Stem tw"}


def size_label(shape, key):
    """What a section's size field ``key`` is called, for its shape."""
    if key == "d":
        return "Outer D" if shape == "pipe" else "Diameter d"
    return _SHAPE_SIZE_LABELS.get((shape, key), SIZE_LABELS[key])


#: What the box of presets says before one is chosen.
PRESET_PROMPT = "Choose…"


@dataclass(frozen=True)
class Control:
    """An editor for one field: ``key`` ("members.section"), what it starts with (``text``: the
    number to full precision, the choice as it is worded, "1" or "" for a tick), its ``kind``
    ("number", "text", "choice" or "check"), for a choice the (shown, read) pairs it offers
    (``choices``), and whether the several things selected disagree (``mixed``: it is blank,
    saying Mixed)."""

    key: str
    text: str = ""
    kind: str = "number"
    choices: tuple = ()
    mixed: bool = False


@dataclass(frozen=True)
class FieldRow:
    """A row of a New form: its ``label`` and the keys of the columns it holds, in boxes
    (``kind`` "boxes", with ``unit`` after), as one box or select ("box"), or as tick
    boxes ("ticks", each named by its key)."""

    label: str
    keys: tuple
    unit: str = ""
    kind: str = "boxes"


@dataclass(frozen=True)
class NewForm:
    """A New form: the ``kind`` of part it adds, and what its fields say (``texts``, by
    column key: text, or True or False in a tick box, as tables.form_texts gives them)."""

    kind: str
    texts: dict = field(default_factory=dict, compare=True)

    @property
    def spec(self):
        return SPECS[FORM_SPEC[self.kind]]

    @property
    def title(self):
        return FORM_TITLES[self.kind]


@dataclass(frozen=True)
class Deletion:
    """What Delete does to a selection: ``title`` and ``question`` to ask first, and the
    ``edit`` that deletes, with the words of its status message."""

    title: str
    question: str
    edit: tables.Edit
    #: Why it can't be done, if it can't: the project would refuse it (a section or material
    #: that members use), so there is nothing to ask. Then there is no question to put.
    refusal: str = ""


# ---- what a selection stands for ------------------------------------------------------------

def rows_of(selection, project):
    """The rows of the input tables that ``selection`` stands for, by table name: a tuple of
    keys for each. Empty for what can't be edited (Self-weight, a study, a result, several
    things of different kinds)."""
    if selection is None:
        return {}
    kind, key = selection
    if kind == "node":
        rows = {"nodes": (key,)}
        if key in project.supports:
            rows["supports"] = (key,)
        return rows
    if kind in KIND_SPEC:
        return {KIND_SPEC[kind]: (key,)}
    if kind == "many":
        kinds = {k for k, _ in key}
        if kinds == {"node"}:
            return {"nodes": tuple(i for _, i in key)}
        if kinds == {"member"}:
            return {"members": tuple(i for _, i in key)}
    return {}


def selection_of(kind, key):
    """The selection that stands for the part of ``kind`` ("node", "member", "section",
    "material", "support", "node_load" or "member_load") with ``key``."""
    return ("node" if kind == "support" else kind, key)


# ---- the fields of what is selected ----------------------------------------------------------

def _choices(spec, column, project, current=None):
    """The (shown, read) pairs a choice column offers in ``project``: for a section's shape,
    those whose sizes are typed in boxes, and the custom outline only where it is ``current``,
    the shape the section has."""
    if spec.name == "members" and column.key == "releases":
        return RELEASE_CHOICES
    if column.key == "shape":
        return tuple((tables.SHAPE_TEXT[shape], shape) for shape in tables.SHAPE_TEXT
                     if shape in tables.TYPED_SHAPES or shape == current)
    if column.labels is not None:
        return tuple((text, text) for text in column.labels.values())
    return tuple((text, text) for text in column.choices(project))


def _shown(spec, column, value):
    """What a choice says for ``value``, as _choices words it."""
    if spec.name == "members" and column.key == "releases":
        return next(text for text, read in RELEASE_CHOICES if read == value)
    if column.key == "shape":
        return tables.SHAPE_TEXT[value]
    return column.show(value)


def _column(spec, key, values):
    """The column ``key`` of ``spec``'s table or of its form for a row with ``values``."""
    for column in spec.form_columns(values):
        if column.key == key:
            return column
    return spec.column(key)


def control(project, selection, key):
    """The Control for field ``key`` of what ``selection`` stands for, or None if it isn't a
    field of it: with several things selected, the value they share, or mixed."""
    name, _, col = key.partition(".")
    keys = rows_of(selection, project).get(name)
    if not keys:
        return None
    spec = SPECS[name]
    if name == "supports" and col == "type":
        kinds = {_support_kind(spec.row(project, k)) for k in keys}
        return Control(key, kinds.pop() if len(kinds) == 1 else "", "choice",
                       tuple((text, text) for text in SUPPORT_CHOICES))
    if name == "materials" and col == "preset":
        return Control(key, PRESET_PROMPT, "choice",
                       tuple((text, text) for text in spec.presets(project)))
    rows = [spec.row(project, k) for k in keys]
    try:
        column = _column(spec, col, rows[0])
    except KeyError:
        return None
    values = [row.get(col) for row in rows]
    mixed = any(value != values[0] for value in values[1:])
    if column.kind == "check":
        return Control(key, "1" if values[0] and not mixed else "", "check", mixed=mixed)
    if column.kind == "choice" and column.numeric:  # a node's number: a box to type it in
        return Control(key, "" if mixed else str(values[0]), "number", mixed=mixed)
    if column.kind == "choice":
        return Control(key, "" if mixed else _shown(spec, column, values[0]), "choice",
                       _choices(spec, column, project, values[0]), mixed)
    if column.kind == "number":
        return Control(key, "" if mixed else column.edit_text(values[0]), "number", mixed=mixed)
    if column.kind == "id":
        return Control(key, "" if mixed else str(values[0]), "number", mixed=mixed)
    return Control(key, "" if mixed else str(values[0]), "text", mixed=mixed)


def _support_kind(row):
    """Which kind of support (SUPPORT_CHOICES) a Supports row is: the quick set it holds, or
    "Custom"."""
    held = {dof: row[dof] for dof in DOF_NAMES}
    return next((text for text, values in tables.SupportsSpec.quick_sets
                 if values == held and text != "None"), "Custom")


def _texts_for(spec, col, text):
    """The texts of a form's fields that setting field ``col`` to ``text`` is: one field, or
    for a kind of support or a preset material, those it fills in."""
    if spec.name == "supports" and col == "type":
        return dict(dict(spec.quick_sets)[text])
    if spec.name == "materials" and col == "preset":
        preset = spec.presets(None)[text]
        return {key: spec.column(key).edit_text(preset[key]) for key in ("E", "nu", "rho")}
    return {col: text}


def commit(project, selection, key, text):
    """The edit that gives field ``key`` of what ``selection`` stands for the value ``text``
    (or True or False for a tick), on all of them if several are selected: a
    tables.Edit, or None if every one already reads as that. Raises ValueError, which says
    why, for text that can't be read or a value the project refuses to check (the edit's own
    ProjectError comes when it is made)."""
    name, _, col = key.partition(".")
    keys = rows_of(selection, project).get(name)
    if not keys:
        raise ValueError("That is no longer selected.")
    spec = SPECS[name]
    return tables.update_rows(spec, project, keys, _texts_for(spec, col, text))


def shape_sizes(shape):
    """The size fields a section of ``shape`` has, as (key, label, unit, required): the
    boxes Properties shows, empty, while a change to that shape waits for its sizes."""
    spec = SPECS["sections"]
    return [(c.key, size_label(shape, c.key), c.field_unit, not c.optional)
            for c in spec.params[shape]]


def commit_shape(project, selection, shape, texts):
    """The edit that gives the section ``selection`` the ``shape`` with the sizes ``texts``
    say (by column key): a tables.Edit, or None if that is the section as it is. Raises
    ValueError, which says why, for a size that can't be read or is missing."""
    kind, name = selection
    if kind != "section" or name not in project.sections:
        raise ValueError("That is no longer selected.")
    return tables.update_row(SPECS["sections"], project, name, {"shape": shape, **texts})


# ---- New forms ------------------------------------------------------------------------------

def _node_of(selection):
    """The node a selection is at: a node, a point load's or the first of several."""
    if selection is None:
        return None
    kind, key = selection
    if kind in ("node", "node_load"):
        return key
    if kind == "many":
        return next((i for k, i in key if k == "node"), None)
    return None


def _member_of(selection):
    if selection is None:
        return None
    kind, key = selection
    if kind in ("member", "member_load"):
        return key
    if kind == "many":
        return next((i for k, i in key if k == "member"), None)
    return None


def new_form(kind, project, selection=None):
    """The New form for a part of ``kind``, its fields as the spec starts a new row, and from
    ``selection`` where it says: two selected nodes are a member's ends (one is its start),
    the selected node a support's or point load's, the selected member a member load's."""
    spec = SPECS[FORM_SPEC[kind]]
    values = spec.defaults(project)
    if kind == "member":
        if selection and selection[0] == "many":
            nodes = [i for k, i in selection[1] if k == "node"]
        else:
            node = _node_of(selection)
            nodes = [] if node is None else [node]
        if nodes:
            values["start"] = nodes[0]
            if len(nodes) > 1:
                values["end"] = nodes[1]
            else:  # the node after it, as the Tk form goes on along a line of nodes
                ids = list(project.nodes)
                values["end"] = ids[(ids.index(nodes[0]) + 1) % len(ids)] if len(ids) > 1 else None
    elif kind in ("support", "node_load") and _node_of(selection) is not None:
        values["node"] = _node_of(selection)
    elif kind == "member_load" and _member_of(selection) is not None:
        values["member"] = _member_of(selection)
    return NewForm(kind, tables.form_texts(spec, values))


def reunit(form, was, now):
    """``form`` with each number typed in a field of a quantity re-stated in the units ``now``
    instead of ``was`` (flexus.core.units.Units), so that it still means what was typed; text
    that isn't a number is kept as it is."""
    columns = {c.key: c for c in form.spec.columns}
    for params in getattr(form.spec, "params", {}).values():
        columns.update({c.key: c for c in params})
    texts = dict(form.texts)
    for key, text in form.texts.items():
        column = columns.get(key)
        if column is None or not column.quantity or not isinstance(text, str):
            continue
        try:
            value = units.parse(text, key)
        except ValueError:
            continue
        quantity = column.quantity
        texts[key] = units.field_text(units.convert(quantity, value, was.label(quantity),
                                                    now.label(quantity)))
    return NewForm(form.kind, texts)


def refill(form, project, key, text):
    """``form`` after field ``key`` ("members.section") is given ``text`` (or True or False):
    with the field set, and for a section's shape, the sizes of the old shape cleared, for a
    kind of support, what it holds, and for a preset, the material's values filled in, as
    the Tk forms do."""
    name, _, col = key.partition(".")
    spec = form.spec
    if name != spec.name:
        raise KeyError(key)
    texts = dict(form.texts)
    if name == "sections" and col == "shape":
        texts = {"name": texts.get("name"), "shape": text,
                 **{c.key: "" for c in spec.size_columns({"shape": _shape_value(text)})}}
    elif name == "supports" and col == "type":
        texts.update(_texts_for(spec, col, text))
    elif name == "materials" and col == "preset":
        preset = spec.presets(project)[text]
        texts.update({"name": preset["name"],
                      **{k: spec.column(k).edit_text(preset[k]) for k in ("E", "nu", "rho")}})
    else:
        texts[col] = text
    return NewForm(form.kind, texts)


def _shape_value(text):
    """A section's shape as the project keeps it ("rectangle") for ``text``, which a form
    holds as it shows it ("Rectangle (solid)") or as a choice reads it."""
    return next((shape for shape, shown in tables.SHAPE_TEXT.items() if text in (shape, shown)),
                text)


def _form_values(form):
    """What decides the fields of ``form``: its texts, a section's shape as a value."""
    if form.kind == "section" and "shape" in form.texts:
        return {**form.texts, "shape": _shape_value(form.texts["shape"])}
    return form.texts


def form_rows(form):
    """The rows of ``form``, top to bottom, as FieldRows."""
    spec, texts = form.spec, _form_values(form)
    fields = {c.key: c for c in spec.form_columns(texts)}

    def unit(*keys):
        return next((fields[k].field_unit for k in keys if k in fields), "")

    kind = form.kind
    if kind == "node":
        return [FieldRow("Number", ("id",)),
                FieldRow("Position", ("x", "y", "z"), units.unit("length"))]
    if kind == "member":
        return [FieldRow("Number", ("id",)), FieldRow("Nodes", ("start", "end")),
                FieldRow("Section", ("section",), kind="box"),
                FieldRow("Material", ("material",), kind="box"),
                FieldRow("Releases", ("releases",), kind="box"),
                FieldRow("Roll", ("roll",), "°"),
                FieldRow("Shear", ("shear",), kind="ticks")]
    if kind == "section":
        rows = [FieldRow("Name", ("name",), kind="box"), FieldRow("Shape", ("shape",), kind="box")]
        for column in spec.size_columns(texts):
            if column.kind == "number":  # a custom outline's corners aren't typed in a box
                rows.append(FieldRow(size_label(texts["shape"], column.key), (column.key,),
                                     column.field_unit))
        return rows
    if kind == "material":
        return [FieldRow("Name", ("name",), kind="box"),
                FieldRow("Fill in from", ("preset",), kind="box"),
                FieldRow("E", ("E",), unit("E")), FieldRow("ν", ("nu",)),
                FieldRow("Density", ("rho",), unit("rho"))]
    if kind == "support":
        return [FieldRow("Node", ("node",)), FieldRow(spec.quick_set_label, ("type",), kind="box"),
                FieldRow("Holds", DOF_NAMES, kind="ticks")]
    if kind == "node_load":
        return [FieldRow("Node", ("node",)), FieldRow("Force", ("fx", "fy", "fz"), unit("fx")),
                FieldRow("Moment", ("mx", "my", "mz"), unit("mx"))]
    return [FieldRow("Member", ("member",)), FieldRow("Load", ("wx", "wy", "wz"), unit("wx")),
            FieldRow("Axes", ("axes",), kind="box")]


def form_control(project, form, key):
    """The Control for field ``key`` of ``form``, holding what the form says."""
    spec, texts = form.spec, form.texts
    values = _form_values(form)
    if form.kind == "support" and key == "type":
        held = {dof: bool(texts.get(dof)) for dof in DOF_NAMES}
        kind = next((text for text, values in spec.quick_sets if values == held), "Custom")
        return Control(f"{spec.name}.type", "" if kind in ("None", "Custom") else kind, "choice",
                       tuple((text, text) for text in SUPPORT_CHOICES))
    if form.kind == "material" and key == "preset":
        return Control(f"{spec.name}.preset", PRESET_PROMPT, "choice",
                       tuple((text, text) for text in spec.presets(project)))
    column = _column(spec, key, values)
    name = f"{spec.name}.{key}"
    text = texts.get(key)
    if column.kind == "check":
        return Control(name, "1" if text else "", "check")
    if column.kind == "choice":
        if column.numeric:  # a node or member number: a box to type in, as Properties' own
            return Control(name, "" if text is None else str(text))
        try:
            shown = _shown(spec, column, column.parse(text)) if text else ""
        except ValueError:
            shown = str(text)
        return Control(name, shown, "choice", _choices(spec, column, project))
    if column.kind == "id":
        return Control(name, "" if text is None else str(text))
    return Control(name, "" if text is None else str(text), "text" if column.kind == "text"
                   else "number")


#: What the project says that a front end with no table to select in says otherwise.
_NEW_WORDS = (("Select it in the table to change it.", "Select it to change it."),)


def new_message(message):
    """``message``, which refusing a form raised, as the new window says it: its words about
    selecting a row in a table say selecting the part."""
    for old, new in _NEW_WORDS:
        message = message.replace(old, new)
    return message


def add(project, form):
    """The edit that adds the part ``form`` says: a tables.Edit, whose change returns the new
    part's key. Raises ValueError, which says why, for a field that can't be read."""
    return tables.add_row(form.spec, project, form.texts)


def locate_error(form, project, message):
    """The key of the field of ``form`` that ``message``, which refusing it raised, is about,
    or None if it is about the form: for the form to show it under that field."""
    spec = form.spec
    columns = spec.form_columns(_form_values(form))
    for column in columns:
        label = column.label or column.heading
        if label and message.lower().startswith(label.lower()):
            return column.key
    for pattern, key in _ABOUT.get(spec.name, ()):
        if re.search(pattern, message):
            return key(form, message) if callable(key) else key
    return None


def _node_in(form, message, keys):
    """The one of ``keys`` of the form whose node number ``message`` names."""
    number = re.search(r"\b(\d+)\b", message)
    for key in keys:
        if number and str(form.texts.get(key, "")).strip() == number[1]:
            return key
    return keys[0]


_ABOUT = {
    "nodes": ((r"already exists", "id"), (r"already at that position", "x")),
    "members": ((r"already exists", "id"), (r"already joins", "end"),
                (r"different nodes", "end"), (r"start node", "start"), (r"end node", "end"),
                (r"Node \d+ doesn't exist", lambda f, m: _node_in(f, m, ("start", "end"))),
                (r"section", "section"), (r"material", "material"), (r"release", "releases"),
                (r"roll", "roll"), (r"Shear", "shear")),
    "sections": ((r"already", "name"), (r"[Nn]ame", "name"), (r"shape", "shape")),
    "materials": ((r"already", "name"), (r"[Nn]ame", "name"), (r"Young", "E"),
                  (r"Poisson", "nu"), (r"[Dd]ensity", "rho")),
    "supports": ((r"node", "node"), (r"Node", "node"), (r"[Hh]old|direction", "ux")),
    "node_loads": ((r"node", "node"), (r"Node", "node")),
    "member_loads": ((r"member", "member"), (r"Member", "member"), (r"axes", "axes")),
}


# ---- Delete ---------------------------------------------------------------------------------

def _plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _also(project, spec_name, keys):
    """What deleting rows ``keys`` of the table ``spec_name`` deletes with them, as phrases:
    "its 2 members", "its support", "its load" for one node, "their" for several."""
    chosen = set(keys)
    one = len(chosen) == 1
    its = "its" if one else "their"
    parts = []
    if spec_name == "members":
        loaded = [k for k in chosen if k in project.member_loads]
        if loaded:
            parts.append(f"{its} load" if one else _plural(len(loaded), "load"))
        return parts
    if spec_name != "nodes":
        return []
    members = [k for k, m in project.members.items() if m.start in chosen or m.end in chosen]
    if members:
        parts.append(f"{its} {'member' if len(members) == 1 else f'{len(members)} members'}")
    for what, held in (("support", project.supports), ("load", project.node_loads)):
        at = [k for k in chosen if k in held]
        if at:
            parts.append(f"{its} {what}" if one else _plural(len(at), what))
    return parts


def _sentence(parts):
    """``parts`` as a list in words: "a", "a and b", "a, b and c"."""
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _refusal(project, spec, keys):
    """Why deleting the section or material ``keys`` is refused (members use it), or ""."""
    if spec.name not in ("sections", "materials") or len(keys) != 1:
        return ""
    try:
        spec.delete(copy.deepcopy(project), keys[0])
    except ValueError as exc:
        return str(exc)
    return ""


def _releases_removed(project, key):
    """The Deletion of member ``key``'s end releases: they go back to none, the member stays."""
    spec = SPECS["members"]

    def change(project):
        values = spec.row(project, key)
        values["releases"] = "none"
        return spec.update(project, key, values)

    label = f"Remove member {key}'s end releases"
    return Deletion("Remove releases", f"{label}?",
                    tables.Edit(label, change, f"Removed member {key}'s end releases."))


def deletion(project, selection, row=None):
    """What Delete does to ``selection``: a Deletion, or None if it stands for nothing to
    delete (Self-weight, a study, a result). ``row`` is the Browser's row it was chosen in,
    which narrows it: the key of a Supports row ("support", node) deletes that support alone,
    a Loads row's, ("load", 1, node) or ("load", 2, member), that load, not the node or
    member it is at."""
    if selection is None:
        return None
    kind, key = selection
    row = row if isinstance(row, tuple) else ()
    if kind == "member" and row[:1] == ("release",) and key in project.members:
        return _releases_removed(project, key)
    if kind == "node" and row[:1] == ("support",) and key in project.supports:
        name, keys = "supports", (key,)
    elif kind == "node" and row[:2] == ("load", 1) and key in project.node_loads:
        name, keys = "node_loads", (key,)
    elif kind == "member" and row[:2] == ("load", 2) and key in project.member_loads:
        name, keys = "member_loads", (key,)
    elif kind in ("node_load", "member_load"):
        name, keys = KIND_SPEC[kind], (key,)
    else:
        rows = rows_of(selection, project)
        if not rows:
            return None
        name = next(iter(rows))  # a node's own row, not its support's
        keys = rows[name]
    return deletion_of(project, name, keys)


#: Where the rows of a table of the model's parts are, for naming several in a sentence.
_WHERE = {"supports": "at nodes", "node_loads": "at nodes", "member_loads": "on members"}


def deletion_of(project, name, keys):
    """What Delete does to the rows ``keys`` of the table ``name`` ("nodes", "supports", ...):
    a Deletion, as deletion() makes it for what is selected. The tables of the bottom panel
    delete the rows selected in them by this, which leaves a node alone when it is its
    support that is selected."""
    keys = tuple(dict.fromkeys(keys))
    spec = SPECS[name]
    named = spec.named(keys)
    if name == "supports":
        named = f"the support at node {keys[0]}" if len(keys) == 1 else named
    elif name == "node_loads":
        named = f"the point load at node {keys[0]}" if len(keys) == 1 else named
    elif name == "member_loads":
        named = f"the load on member {keys[0]}" if len(keys) == 1 else named
    if len(keys) > 1 and name in _WHERE and not named[0].isdigit():
        # not "supports 1 and 13", which reads as numbered supports: where they are
        named = named.replace(f"{spec.plural} ", f"the {spec.plural} {_WHERE[name]} ", 1)
    also = _also(project, name, keys)
    edit = tables.delete_rows(spec, keys)
    said = _sentence([named, *also])
    title = f"Delete {spec.noun if len(keys) == 1 else spec.plural}"
    if name in ("supports", "node_loads", "member_loads"):
        title = ("Delete support" if name == "supports" else "Delete load") + (
            "s" if len(keys) > 1 else "")
    done = tables.Edit(edit.label, edit.change, f"Deleted {said}.")
    return Deletion(title, f"Delete {said}?", done, _refusal(project, spec, keys))


"""Planning an import into the input tables, for any front end, with no UI toolkit.

From a table file: its header matched to a table's columns, the values converted to the
project's units, and each row added or changed as the table's form reads it (plan_table,
apply_tables). From a drawing: each straight line a member, and its ends nodes, merged where
they meet (plan_dxf, apply_dxf). The apply functions change the project they are given and
say what the project refused; the caller runs them on a copy to show what an import would do,
and in one edit of the session to make it. Values are read and shown in the units in use
(flexus.core.units.use).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import product

from ..core import units
from ..core.dofs import DOF_NAMES
from . import tables

__all__ = ["MOST_ROWS", "ORDER", "REQUIRED", "RESTRAINTS", "DxfPlan", "Match", "PartResult",
           "TablePlan", "add_row", "apply_dxf", "apply_tables", "cell_text", "column_letter",
           "plan_dxf", "plan_table", "row_texts", "text_row", "unit_label"]

SPECS = {spec.name: spec for spec in tables.SPECS}
#: The most rows that one import, or one call of add_rows, adds or changes.
MOST_ROWS = 5000
#: The columns a new row must give: a New form starts with them filled in, from what is selected
#: say, which a person sees before adding, but an agent or a file wouldn't, so they are asked for.
REQUIRED = {"members": ("start", "end", "section", "material"), "supports": ("node",),
            "node_loads": ("node",), "member_loads": ("member",),
            "load_cases": ("name", "type"), "combinations": ("name", "purpose", "factors")}
#: A support says which of these it holds; one left out would be filled in as held.
RESTRAINTS = tuple(DOF_NAMES)
#: The tables in the order they are imported: each after those its rows name.
ORDER = ("materials", "sections", "nodes", "members", "supports", "node_loads", "member_loads")
#: The rows that are searched for a table's header.
_HEADER_ROWS = 30
_BRACKETS = re.compile(r"^(.*?)\s*[\(\[]([^()\[\]]*)[\)\]]\s*$")
_DEGREES = ("°", "deg", "degree", "degrees")


# ---- rows, as the forms read them ----------------------------------------------------------

def cell_text(value):
    """What a person would type for ``value``, for the table's own reading of it."""
    if value is None:
        return ""
    if isinstance(value, (bool, str)):
        return value
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def row_texts(spec, project, values, shape):
    """``values`` of a row of ``project`` as the form's fields would hold them, refusing a
    column the row doesn't have, which the form would pass over, but for the table's inputs
    (a section's catalogue "size", TableSpec.given), and leaving out what only repeats another
    (TableSpec.said_once). ``shape`` is a section's shape before."""
    texts = {key: cell_text(value) for key, value in values.items()}
    if spec.name == "sections" and "shape" in texts:
        shape = spec.form_shape.parse(texts["shape"])
    elif spec.name == "sections" and str(texts.get("size") or "").strip():
        shape = spec.given(texts)["shape"]  # a catalogue size: its shape's fields may follow
    known = {c.key: c for c in spec.form_columns({"shape": shape}, project)}
    for key in texts:
        if key in spec.inputs:
            continue
        if key not in known:
            if any(c.key == key and not c.editable for c in spec.shown_columns(project)):
                raise ValueError(f"{key!r} is worked out from the rest of the row, so it can't "
                                 "be set.")
            raise ValueError(f"{spec.name} has no column {key!r} here. Its columns are "
                             f"{', '.join(known)}.")
        if known[key].kind != "check" and isinstance(texts[key], bool):
            raise ValueError(f"{key!r} takes a number or text, not true or false.")
    return spec.said_once(texts)


def add_row(spec, project, values):
    """Add a row with ``values`` (column -> number or text) to ``project``, read and checked
    as the table's form reads it; returns its key. Of several load cases, a load has to say
    which it is in: the form starts with the current one, which a person sees."""
    if isinstance(spec, tables.LoadsSpec):
        tables.find_case(project, values.get("case"))
    texts = row_texts(spec, project, values, "rectangle")
    return tables.add_row(spec, project, texts).change(project)


# ---- headers and units ---------------------------------------------------------------------

def column_letter(index):
    """A spreadsheet's name of the column ``index`` (from 0): A, B ... Z, AA."""
    name = ""
    index += 1
    while index:
        index, digit = divmod(index - 1, 26)
        name = chr(65 + digit) + name
    return name


def _letter_index(text):
    """The column (from 0) that the letters ``text`` name, or None."""
    if not re.fullmatch(r"[A-Za-z]{1,2}", text):
        return None
    index = 0
    for letter in text.upper():
        index = index * 26 + ord(letter) - 64
    return index - 1


def _squeezed(text):
    """``text`` as headers are compared: case, spaces and underscores ignored."""
    return re.sub(r"[\s_]+", "", str(text)).casefold()


def _split(header):
    """(the header without its unit, the unit in brackets or None): "X (mm)" -> ("X", "mm")."""
    found = _BRACKETS.match(header)
    if found and found[1]:
        return found[1], found[2].strip()
    return header, None


def unit_label(quantity, text):
    """The unit of ``quantity`` that ``text`` means, such as "mm²" for "mm2" or "mm^2", or
    None."""
    labels = units.UNIT_TABLE[quantity]
    if text in labels:
        return text
    if quantity == "rotation" and text.casefold() in _DEGREES:
        return "°"

    def plain(label):
        label = label.translate(str.maketrans("²³⁴⁶", "2346"))
        return re.sub(r"[\s^·.*×\-]", "", label).lstrip("x")

    for fold in (str, str.casefold):
        found = [label for label in labels if fold(plain(label)) == fold(plain(text))]
        if len(found) == 1:
            return found[0]
    return None


def _columns_of(spec):
    """The columns a row of ``spec`` can be given, by key: every shape's for a section, and
    the load case for a load, however many the project has."""
    if spec.name == "sections":
        found = [spec.columns[0], spec.form_shape,
                 *(c for fields in spec.params.values() for c in fields)]
    elif isinstance(spec, tables.LoadsSpec):
        found = [spec.case, *spec.form_columns({})]
    else:
        found = list(spec.form_columns({}))
    columns = {}
    for column in found:
        columns.setdefault(column.key, column)
    return columns, found


def _names_of(spec):
    """Each name a header may give a column of ``spec`` by -> the column's key."""
    names = {}
    columns, found = _columns_of(spec)
    for key in columns:  # the keys first, so that none is taken by another's title
        names[_squeezed(key)] = key
    for column in found:
        for text in (_split(column.header)[0], column.label, column.form_label):
            if text:
                names.setdefault(_squeezed(text), column.key)
    key = columns.get(spec.key_column)
    if key is not None:
        names.setdefault("id", key.key)
        if key.kind == "text":
            names.setdefault(_squeezed(spec.noun), key.key)
    return names


def _column_named(spec, text):
    return _names_of(spec).get(_squeezed(_split(str(text))[0]))


def text_row(rows):
    """The number (from 1) of the row that seems to be the header: the first whose cells are
    mostly text, of those with two cells or more if the sheet is that wide. None if none is."""
    wide = min(2, max(map(len, rows[:_HEADER_ROWS]), default=0))
    for number, row in enumerate(rows[:_HEADER_ROWS], 1):
        cells = [cell for cell in row if cell is not None]
        if len(cells) >= max(wide, 1) and 2 * sum(isinstance(c, str) for c in cells) > len(cells):
            return number
    return None


def _header_row(spec, rows, columns):
    """The row (from 1) that names the most columns, or 0 if the sheet has none."""
    mapped = {_squeezed(header) for header in columns}
    best, most = None, 0
    for number, row in enumerate(rows[:_HEADER_ROWS], 1):
        count = sum(isinstance(cell, str)
                    and (_squeezed(cell) in mapped or _column_named(spec, cell) is not None)
                    for cell in row)
        if count > most:
            best, most = number, count
    if best is not None:
        return best
    if columns and all(_letter_index(header) is not None for header in columns):
        return text_row(rows) or 0
    raise ValueError(f"No header of this sheet names a column of {spec.name}. Say which is "
                     "which with columns, by header or column letter.")


# ---- a table of a file ---------------------------------------------------------------------

@dataclass(frozen=True)
class Match:
    """A column of the file that is read: its header (or letter), its place (from 0), the
    table's column it gives and the unit its values are in, if they have one."""

    header: str
    index: int
    column: str
    unit: str | None = None


@dataclass
class TablePlan:
    table: str
    header_row: int
    matched: list
    ignored: list  # headers of columns that aren't read
    records: list  # (file row, {column: value in the project's units})


def plan_table(table, rows, *, columns=None, header_row=None, span=None, fill=None,
               file_units=None):
    """The TablePlan that reads the sheet ``rows`` into ``table``.

    ``columns`` maps a header or column letter to a column key, or to None to leave it out;
    other headers are matched by the columns' keys and titles. ``header_row`` is the header's
    number (0: there is none), ``span`` (first, last) the rows to read, ``fill`` {column:
    value} for the rows that don't give it, and ``file_units`` {quantity: unit} the units of
    the columns whose headers don't say. Raises ValueError, which says why.
    """
    spec = SPECS[table]
    columns, fill, file_units = dict(columns or {}), dict(fill or {}), dict(file_units or {})
    known, _ = _columns_of(spec)
    if header_row is None:
        header_row = _header_row(spec, rows, columns)
    elif header_row > len(rows):
        raise ValueError(f"header_row {header_row} is past the sheet's {len(rows)} rows.")
    header = rows[header_row - 1] if header_row else []
    headers = [None if cell is None else str(cell_text(cell)).strip() for cell in header]
    width = max(map(len, rows), default=0)
    headers += [None] * (width - len(headers))

    chosen = {}  # index -> column key, or None to leave out
    for name, target in columns.items():
        index = next((i for i, h in enumerate(headers)
                      if h is not None and _squeezed(h) == _squeezed(name)), None)
        if index is None:
            index = _letter_index(name)
        if index is None or index >= width:
            have = ", ".join(repr(h) for h in headers if h) or "no headers"
            raise ValueError(f"columns: the sheet has no column {name!r}. It has {have}; a "
                             "column letter such as \"C\" names one too.")
        if target:
            key = target if target in known else _column_named(spec, target)
            if key is None:
                raise ValueError(f"columns: {table} has no column {target!r}. Its columns are "
                                 f"{', '.join(known)}.")
            chosen[index] = key
        else:
            chosen[index] = None
    explicit = set(chosen.values())
    for index, name in enumerate(headers):
        if index not in chosen and name:
            key = _column_named(spec, name)
            if key is not None and key not in explicit:
                chosen[index] = key

    matched, ignored, by_column = [], [], {}
    for index, name in enumerate(headers):
        key = chosen.get(index)
        shown = name or column_letter(index)
        if key is None:
            if name:
                ignored.append(name)
            continue
        if key in by_column:
            raise ValueError(f"{by_column[key]!r} and {shown!r} both give the column {key}. "
                             "Say which with columns, and map the other to null.")
        by_column[key] = shown
        matched.append(Match(shown, index, key,
                             _unit_of(known[key], name, file_units)))
    if not matched:
        raise ValueError(f"None of the sheet's columns is one of {table}: "
                         f"{', '.join(known)}. Say which is which with columns.")
    for key in fill:
        if key not in known:
            raise ValueError(f"fill: {table} has no column {key!r}. Its columns are "
                             f"{', '.join(known)}.")

    first, last = span or (header_row + 1, len(rows))
    records = []
    for number in range(max(first, header_row + 1), min(last, len(rows)) + 1):
        row = rows[number - 1]
        if all(cell is None for cell in row):
            continue
        values = {}
        for match in matched:
            value = row[match.index] if match.index < len(row) else None
            if value is not None:
                values[match.column] = _converted(known[match.column], value, match.unit)
        for key, value in fill.items():
            if value is not None:
                values.setdefault(key, value)
        records.append((number, values))
    return TablePlan(table, header_row, matched, ignored, records)


def _unit_of(column, header, file_units):
    """The unit the values of ``column`` are in under ``header``: the header's, else what
    ``file_units`` gives, else the project's; None for a column with no unit."""
    quantity = column.quantity
    text = _split(header)[1] if header else None
    if quantity is None:
        if column.unit == "°" and text and text.casefold() not in _DEGREES:
            raise ValueError(f"The header {header!r} gives {text!r}, but {column.key} is read "
                             "in degrees.")
        return None
    if text:
        label = unit_label(quantity, text)
        if label is not None:
            return label
        if quantity not in file_units:
            raise ValueError(f"The header {header!r} gives a unit Flexus doesn't know for "
                             f"{units.QUANTITIES[quantity].lower()}. Give units "
                             f"{{\"{quantity}\": one of "
                             f"{', '.join(units.UNIT_TABLE[quantity])}}}.")
    return file_units.get(quantity) or units.unit(quantity)


def _converted(column, value, unit):
    """``value`` of the file in the project's unit; text that is no number stays, for the
    table to refuse in its own words."""
    if unit is None or unit == units.unit(column.quantity):
        return value
    try:
        number = units.parse(value, column.key) if isinstance(value, str) else value
    except ValueError:
        return value
    number = units.convert(column.quantity, number, unit, units.unit(column.quantity))
    return float(f"{number:.12g}")


@dataclass
class PartResult:
    table: str
    added: list = field(default_factory=list)  # keys
    updated: list = field(default_factory=list)
    skipped: int = 0
    unchanged: int = 0
    problems: list = field(default_factory=list)  # (file row, sentence)


def apply_tables(project, plans, existing="refuse"):
    """Add the rows of ``plans`` to ``project``, in ORDER, and return a PartResult for each,
    in that order. A row whose key the project had before is refused, changed or passed over
    as ``existing`` says ("refuse", "update" or "skip"); a row the project refuses is left out
    and listed, so a caller that wants all or nothing raises if there are any."""
    before = {name: set(SPECS[name].keys(project)) for name in ORDER}
    results = []
    for plan in sorted(plans, key=lambda p: ORDER.index(p.table)):
        spec, result = SPECS[plan.table], PartResult(plan.table)
        results.append(result)
        key_column = _columns_of(spec)[0].get(spec.key_column)
        for number, values in plan.records:
            try:
                key = None
                if spec.key_column in values:
                    key = key_column.parse(cell_text(values[spec.key_column]))
                    key = spec.key_of(project, {**values, spec.key_column: key})
                if key is None or key not in before[spec.name]:
                    _add(spec, project, values, result)
                elif existing == "skip":
                    result.skipped += 1
                elif existing == "update":
                    _update(spec, project, key, values, result)
                else:
                    named = spec.named([key], project)
                    raise ValueError(f"{named[0].upper()}{named[1:]} is in the project "
                                     "already. Pass existing \"update\" or \"skip\".")
            except ValueError as exc:  # ProjectError is one
                result.problems.append((number, str(exc)))
    return results


def _add(spec, project, values, result):
    missing = [key for key in REQUIRED.get(spec.name, ()) if key not in values]
    if spec.name == "supports":
        missing += [key for key in RESTRAINTS if key not in values]
    if missing:
        raise ValueError(f"Give {', '.join(missing)}: they aren't filled in for you.")
    result.added.append(add_row(spec, project, values))


def _update(spec, project, key, values, result):
    shape = project.sections[key].shape if spec.name == "sections" else None
    edit = tables.update_row(spec, project, key, row_texts(spec, project, values, shape))
    if edit is None:
        result.unchanged += 1
    else:
        result.updated.append(edit.change(project))


# ---- a drawing's lines ---------------------------------------------------------------------

#: How the drawing's (x, y, z) become the model's, Z up, by plane.
PLANES = {"as_drawn": lambda x, y, z: (x, y, z),
          "xz": lambda x, y, z: (x, -z, y),  # an elevation: the drawing's y is up
          "yz": lambda x, y, z: (z, x, y)}


class _Points:
    """Points filed by position, to find the nearest one within ``tolerance``."""

    def __init__(self, tolerance):
        self.tolerance = max(tolerance, 1e-9)
        self.cells = {}

    def _cell(self, xyz):
        # clamped, so a point too far out to file is still refused by the project, not here
        return tuple(math.floor(max(-1e18, min(1e18, v)) / self.tolerance) for v in xyz)

    def add(self, ref, xyz):
        self.cells.setdefault(self._cell(xyz), []).append((ref, xyz))

    def find(self, xyz):
        cell = self._cell(xyz)
        near = ((math.dist(p, xyz), ref)
                for offset in product((-1, 0, 1), repeat=3)
                for ref, p in self.cells.get(tuple(map(sum, zip(cell, offset, strict=True))), ()))
        found = min(near, key=lambda item: item[0], default=None)
        return None if found is None or found[0] > self.tolerance else found[1]


@dataclass
class DxfPlan:
    """What a drawing's lines become: ``nodes``, the places of the new ones in the project's
    units, and ``members``, (layer, start, end) with the ends ("old", node number) or ("new",
    place in nodes)."""

    layers: dict  # layer -> {"section", "material", "releases"?}
    nodes: list = field(default_factory=list)
    members: list = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)  # reason -> count

    @property
    def reused(self):
        """The numbers of the project's nodes that the members use."""
        return sorted({ref[1] for _, *ends in self.members for ref in ends if ref[0] == "old"})


def plan_dxf(project, drawing, layers, *, unit, plane="as_drawn", at=None, tolerance=None,
             existing_nodes=True):
    """The DxfPlan of the lines on ``layers`` ({name: {"section", "material", "releases"?}}) of
    a flexus.io.dxf.Drawing whose length unit is ``unit``. ``at`` is where its origin goes, and
    ``tolerance`` how near two ends must be to share a node (by default 1 mm), both in the
    project's length unit. Raises ValueError, which says why."""
    for name, parts in layers.items():
        if name not in drawing.layers:
            have = ", ".join(repr(n) for n in drawing.layers[:30])
            raise ValueError(f"The drawing has no layer {name!r}. Its layers are {have}.")
        for what in ("section", "material"):
            held = getattr(project, f"{what}s")
            if parts[what] not in held:
                have = ", ".join(repr(n) for n in list(held)[:20]) or "none"
                raise ValueError(f"There is no {what} called {parts[what]!r}. The project has: "
                                 f"{have}.")
        if "releases" in parts:
            SPECS["members"].form_releases.parse(parts["releases"])
    length = units.unit("length")
    scale = units.convert("length", 1.0, unit, length)
    if tolerance is None:
        tolerance = units.convert("length", 1.0, "mm", length)
    origin = at or (0.0, 0.0, 0.0)

    def place(point):
        xyz = PLANES[plane](*(v * scale for v in point))
        return tuple(float(f"{v + o:.12g}") + 0.0 for v, o in zip(xyz, origin, strict=True))

    plan = DxfPlan(dict(layers))
    points = _Points(tolerance)
    if existing_nodes:
        for nid, xyz in project.nodes.items():
            points.add(("old", nid), tuple(units.to_display("length", v) for v in xyz))
    joined = {frozenset((("old", m.start), ("old", m.end))) for m in project.members.values()}

    def node(xyz):
        ref = points.find(xyz)
        if ref is None:
            ref = ("new", len(plan.nodes))
            plan.nodes.append(xyz)
            points.add(ref, xyz)
        return ref

    for segment in drawing.segments:
        if segment.layer not in layers:
            continue
        start, end = place(segment.start), place(segment.end)
        if math.dist(start, end) <= points.tolerance:
            plan.skipped["a line no longer than the tolerance"] += 1
            continue
        a, b = node(start), node(end)
        if a == b:
            plan.skipped["both ends at one node"] += 1
        elif frozenset((a, b)) in joined:
            plan.skipped["a second member between the same two nodes"] += 1
        else:
            joined.add(frozenset((a, b)))
            plan.members.append((segment.layer, a, b))
    for (kind, layer), count in drawing.skipped.items():
        if layer in layers:
            plan.skipped[kind if " " in kind else f"{kind} entities"] += count
    return plan


def apply_dxf(project, plan):
    """Add the nodes and members of ``plan`` to ``project``; returns (node numbers, member
    numbers, the sentences of what the project refused)."""
    problems = []
    numbers = []
    for xyz in plan.nodes:
        try:
            numbers.append(add_row(SPECS["nodes"], project,
                                   dict(zip("xyz", xyz, strict=True))))
        except ValueError as exc:  # ProjectError is one
            numbers.append(None)
            problems.append(str(exc))
    members = []
    for layer, *ends in plan.members:
        start, end = (ref[1] if ref[0] == "old" else numbers[ref[1]] for ref in ends)
        if start is None or end is None:
            continue
        try:
            members.append(add_row(SPECS["members"], project,
                                   {"start": start, "end": end, **plan.layers[layer]}))
        except ValueError as exc:
            problems.append(f"Layer {layer!r}: {exc}")
    return [n for n in numbers if n is not None], members, list(dict.fromkeys(problems))

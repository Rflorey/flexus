"""The input tables of the desktop app, and their forms, for any front end: what each one
shows, reads and refuses, as the Tk app's input tabs do, with no UI toolkit.

A TableSpec describes one table: Nodes, Members, Sections, Materials, Supports, Point loads
or Member loads (SPECS, in the Tk app's order), or one of those that the Tk app has no tab for:
Load cases and Combinations, which say how the loads act together (LOAD_SPECS), and Member
design, the buckling lengths of each member, with the one row of the project's design code
(DESIGN_SPECS). It reads
a project's rows by their keys: row() gives a row's values by column, in SI units as the
project keeps them, and defaults() those a new row starts with, as the Tk app's forms start
one. Its Columns, and the fields of its form (form_columns), turn a value into the text a
table shows (Column.show) or an editor starts with (Column.edit_text), and text typed or
pasted back into a value (Column.parse), with the messages of the Tk app's forms, such as "X
must be a number, not 'abc'.".

The tables of loads have those of every load case: a row's key is the load case's id and the
node's or member's number, (2, 7), and a project with several load cases shows which one each
row is in, in a first column, Case. So a table's columns are those of a project
(shown_columns): Combinations has one for each load case, and those of Member design are named
as its design code names them.

A value that Flexus works out until a person types another in its place, as a buckling length, is
an Auto in its row, in a column that is ``automatic``. The table shows it muted, its editor starts
blank, and a cell that is cleared goes back to it.

A spec also lays its form out, as the Tk app lays out the form under each table: the lines
of its fields (form_lines), the label and unit of each (Column.field_label and field_unit),
tick boxes on a line of their own, named after their group ("Holds"), and the buttons and
boxes that fill in several fields at once, Supports' quick sets (quick_sets) and Materials'
presets (presets). Once the form has added a row, it goes on to the values that after_add
gives, as the Tk forms go on: to the next node, at the same place, or to the next member,
from the end of the one added.

Nothing here changes a project that a front end holds. Each thing a person does to a table
is read first: typing into a cell (set_cell), adding a row or changing one from the form
(add_row, update_row), deleting rows (delete_rows) and pasting cells (plan_paste). Text
that can't be read raises ValueError, which says why. Otherwise each comes back as an
Edit, or as None if it would change nothing, such as text typed back as a cell showed it.
A front end makes the Edit through its ProjectSession, which makes it on a copy of the
project, all or nothing, and names it with the Edit's label in its "edited" Event:

    edit = tables.set_cell(spec, session.project, key, column, text)
    if edit is not None:
        key = session.edit(edit.label, edit.change)

The new desktop app's window makes it through its SessionBridge, which also says
edit.message in the status bar, as the Tk window does ("Updated node 2."), adding that the
results were cleared: bridge.edit(edit.label, edit.change, edit.message). edit.change
writes through the project's own add_, update_ and delete_ methods, so the project checks
an edit as it checks any other. An edit it refuses raises ValueError, and then nothing
changes: the project's own ProjectError, in the Tk app's words, or for a paste, CellError,
which also says which row the project refused. Before deleting rows, ask the spec's
delete_question, as the Tk app asks before it deletes a node and its members.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, NamedTuple

import numpy as np

from ..core import combinations, units
from ..core.design import curves, grades
from ..core.dofs import DOF_NAMES
from ..core.model.common import listed
from ..core.model.design import CODES, GAMMAS, INTERACTION, LATERAL, LOADS_AT
from ..core.model.loads import CATEGORIES, KINDS, PURPOSES
from ..core.model.project import (SHAPE_PARAMS, Combination, Design, LoadCase, MaterialDef,
                                  MemberDef, MemberDesign, MemberLoad, NodeLoad, ProjectError,
                                  SectionDef, numbered, support_type)
from ..core.sections import catalogues
from ..core.sections import properties as section_properties
from . import design, templates

__all__ = ["AXES_TEXT", "DESIGN_KEY", "DESIGN_SPECS", "LOADS_ACT_AT", "LOAD_SPECS", "NOTHING",
           "NOT_TICKED",
           "RELEASE_FORM_TEXT", "RELEASE_TEXT", "SHAPE_TEXT", "SPECS", "TICKED", "Auto",
           "CellError", "Column", "CombinationsSpec", "DesignSpec", "Edit", "LoadCasesSpec",
           "LoadsSpec", "MaterialsSpec", "MemberDesignSpec", "MemberLoadsSpec", "MembersSpec",
           "NodeLoadsSpec", "NodesSpec", "Question", "SectionsSpec", "Selection", "SupportsSpec",
           "TableSpec", "add_row", "apply_paste", "copy_text", "delete_rows", "find_case",
           "find_combination", "form_texts", "key_after", "plan_paste", "refuses", "set_cell",
           "update_row", "update_rows"]

#: Text that a tick box reads as ticked, and as not, in any case: the Tk tables mark a tick
#: with ✓ (Supports) or Yes (Members), and a spreadsheet's cells may say it either way.
TICKED = frozenset({"✓", "yes", "y", "true", "1", "x"})
NOT_TICKED = frozenset({"", "no", "n", "false", "0"})
#: Text that says no value of a person's own, in any case, where Flexus works one out (Auto).
AUTOMATIC = frozenset({"", "auto", "–", "-"})

#: How the Tk app names each end release: its Members table, and its form, in full.
RELEASE_TEXT = {"none": "None", "start": "Start", "end": "End", "both": "Both"}
RELEASE_FORM_TEXT = {"none": "None (rigid)", "start": "Pin at start", "end": "Pin at end",
                     "both": "Pin at both ends"}
#: How the Tk app's form names each section shape. Its Sections table says the first word.
SHAPE_TEXT = {"rectangle": "Rectangle (solid)", "circle": "Circle (solid)",
              "pipe": "Pipe (round tube)", "general": "General (type in properties)",
              "i": "I or H (rolled or welded)", "channel": "Channel (U)", "tee": "Tee (T)",
              "angle": "Angle (L)", "box": "Box (RHS or SHS)",
              "outline": "Custom outline (corners)"}
#: The shapes a form or Properties offers to change a section to: a custom outline's corners
#: aren't typed in a box (the agent's tools set them, and the Section dialog will draw them).
TYPED_SHAPES = tuple(shape for shape in SHAPE_TEXT if shape != "outline")
#: How the Tk app names the axes a member's load is in.
AXES_TEXT = {"global": "Global (X, Y, Z)", "local": "Member (x, y, z)"}

#: The most rows that a sentence names by their keys. It counts more than that: "Deleted 12
#: nodes.", so that a whole table deleted at once is still a short sentence.
_MOST_NAMED = 5
#: The most load cases or combinations that a message lists, to say what there is.
_MOST_LISTED = 12


class CellError(ValueError):
    """A paste that can't be made, with a message that says why: a pasted cell that can't
    be read, named by its row and column ("Row 3, Z (m): Z must be a number, not 'x'."), a
    row the project refuses ("Row 3: Node 2 is already at that position."), cells pasted
    past the last column, or cells pasted into worked-out columns alone."""


@dataclass(frozen=True)
class Selection:
    """What rows selected in a table mark in the 3D view, as the Tk app's tabs mark them,
    by ``kind``: "node", nodes by number; "member", members by number; or "members", the
    members that use the sections or materials selected. Empty, it marks nothing, and is
    false: a TableSpec then gives NOTHING."""

    kind: str = ""
    keys: tuple = ()

    def __bool__(self):
        return bool(self.keys)

    @property
    def highlight(self):
        """The selection as the 3D view's highlight(kind, key) takes it: ("node", number)
        or ("member", number) for one row, ("members", numbers) for several members, or for
        the members that use a section or material, and (None, None) for nothing. The view
        marks one node at a time, so of several nodes it marks the first."""
        if not self.keys:
            return None, None
        if self.kind == "members" or (self.kind == "member" and len(self.keys) > 1):
            return "members", self.keys
        return self.kind, self.keys[0]


#: No selection.
NOTHING = Selection()


@dataclass(frozen=True)
class Edit:
    """An edit that a table or its form makes, ready for ProjectSession.edit: ``label``
    names it, as in "Change node 2", and ``change(project)`` makes it to the project it is
    given, returning the key of the row it added or changed, (row, key) for each row a
    paste wrote (apply_paste), or None for a delete. ``message`` is what the status bar
    then says, as the Tk window's does: "Updated node 2."."""

    label: str
    change: Callable[[Any], Any]
    message: str


#: What a cell says that has nothing: that there is nothing there to work out.
NOTHING_THERE = "–"


@dataclass(frozen=True)
class Auto:
    """A value of a row that Flexus works out, until a person types another in its place:
    ``value``, or None where there is none to show, and then what the cell says is ``text``: a
    dash, or "auto" for one that is worked out later. ``look`` marks one that a person should
    look at. ``refuses`` says why nothing can be typed in its place, where nothing can."""

    value: Any = None
    text: str = NOTHING_THERE
    look: bool = False
    refuses: str = ""


def refuses(value):
    """Why nothing can be typed in place of a row's ``value``, or "" if something can."""
    return value.refuses if isinstance(value, Auto) else ""


class Question(NamedTuple):
    """A question to answer Yes or No before an edit, with the title of its box."""

    title: str
    text: str


@dataclass(frozen=True, eq=False)
class Column:
    """One column of a table, or one field of a form: a value of each row, by ``key``.

    ``kind`` says what the value is, and how text typed in reads as one:

    - "id": the row's own number, a node's or a member's;
    - "number": a number, typed in the display unit of ``quantity`` if it has one, and kept
      in SI;
    - "text": a name, a section's or a material's;
    - "choice": one of the values that ``options`` offers in a project, such as its nodes,
      or one of those ``labels`` names, typed as its text, as its text up to any brackets
      ("Member" for "Member (x, y, z)"), as its text in ``other_labels`` or as itself;
      ``numeric`` if they are node or member numbers;
    - "check": a tick box, ticked or not;
    - "computed": worked out from the rest of the row, as a member's length is, so shown
      but never typed in;
    - "outline": a custom outline's rings of corners, shown as "custom outline (12
      corners)" and read from JSON, [[[y, z], ...], ...], in the unit of ``quantity``: set by
      the agent's tools, never offered to type in a box.

    An id or a name that the project doesn't have, typed or chosen, reads as it is typed:
    the project then refuses it in its own words, as it refuses one the Tk app's forms pass
    it ("Node 9 doesn't exist."). Text that names none of the choices ``labels`` names is
    refused here, with the choices: "Load axes must be Global (X, Y, Z) or Member (x, y,
    z), not 'up'.".
    """

    key: str  # the value's name in a row
    header: str  # what the table's heading says: "X (m)"
    kind: str = "number"
    label: str = ""  # names the value in messages, as the Tk forms do: "X"
    quantity: str | None = None  # one of flexus.core.units.UNITS, shown in its display unit
    digits: int = 4  # the significant figures that a table shows
    default: float | None = None  # what a number left blank reads as; None: it's required
    optional: bool = False  # a number left blank reads as no number (None), as cy may be
    labels: dict | None = None  # value -> the text shown for it, where it isn't the value
    #: value -> the text shown for it in the other place it is chosen, which reads as it
    #: too: the Members table's Pinned ends reads the form's "Pin at start", and back.
    other_labels: dict | None = None
    options: Callable[[Any], list] | None = None  # a choice's values offered in a project
    numeric: bool = False  # node or member numbers, shown in full
    #: What a table shows in a ticked box's place, as the Tk table does, and what a cell
    #: copied from it says. A table that draws the box itself shows no text beside it.
    tick: str = "✓"
    width: int = 80  # the table's width for it, in pixels at 100% scaling, as Tk's
    align: str = "right"  # "left", "center" or "right"
    #: What the form says beside the field, where that isn't ``label``, as the Tk forms say
    #: "Node number" where their messages say "The node number" (field_label).
    form_label: str = ""
    #: The unit the form shows after the field, where it has no ``quantity`` to give one:
    #: "°" for the roll angle (field_unit).
    unit: str = ""
    #: The group of tick boxes the form shows the field in, on a line of their own, named
    #: after it: "Holds", for the directions a support holds.
    group: str = ""
    #: What a table shows for the number 0, where that isn't "0", which reads as it too: a
    #: dash, for the factor of a load case that a combination leaves out.
    zero: str = ""
    #: Whether a computed column says something of the row in words, as where a combination
    #: comes from, and isn't a result: a table then draws it as it does any text.
    words: bool = False
    #: Whether Flexus works out its value until one is typed (Auto): left blank, or cleared, it
    #: reads as None.
    automatic: bool = False
    #: How a table writes its numbers, where that isn't to ``digits`` figures: the text of a
    #: value in SI, as that of a length with the decimals that every length has.
    writes: Callable[[float], str] | None = None
    #: What a table with two lines of headings says over it and the columns beside it that say
    #: the same: "About y, up and down".
    over: str = ""
    #: What a table's heading says as it is drawn, where that isn't ``header`` (short_heading),
    #: as under ``over``, which would say it twice: "Length (m)". A symbol in it is marked, so as
    #: to keep its case, and what is under its line too: "{k}", "{C}_{1}" (sectioncalc.runs).
    short: str = ""

    @property
    def heading(self):
        """``header`` with the unit it ends in, "X (m)", in the unit shown now."""
        return self._with_unit(self.header)

    @property
    def short_heading(self):
        """``heading`` as a table draws it (``short``)."""
        return self._with_unit(self.short or self.header)

    def _with_unit(self, text):
        if not self.quantity or units.unit(self.quantity) == units.default_unit(self.quantity):
            return text
        return re.sub(r"\([^()]*\)$", f"({units.unit(self.quantity)})", text)

    @property
    def editable(self):
        """Whether text can be typed in: in any column but one worked out."""
        return self.kind != "computed"

    @property
    def field_label(self):
        """What the form says beside the field, as the Tk forms do: ``form_label``, or else
        ``label``, with "(optional)" after it for a number that may be left blank, as in
        "Half-width cy (optional)". A tick box of a group says it on the box: "ux"."""
        text = self.form_label or self.label
        return f"{text} (optional)" if self.optional else text

    @property
    def field_unit(self):
        """The unit the form shows after the field, as the Tk forms do: the display unit of
        its quantity, such as "m" or "kN·m", or else ``unit``, if it has one."""
        return units.unit(self.quantity) if self.quantity else self.unit

    def show(self, value):
        """The text a table shows for ``value``: none for None, or for a box not ticked."""
        if value is None:
            return ""
        if isinstance(value, Auto):
            return value.text if value.value is None else self.show(value.value)
        if self.kind == "check":
            return self.tick if value else ""
        if self.kind == "outline":
            return f"custom outline ({sum(len(ring) for ring in value)} corners)"
        if self.labels is not None and value in self.labels:
            return self.labels[value]
        if isinstance(value, str) or self.kind in ("id", "text", "choice") or self.numeric:
            return str(value)
        if self.zero and value == 0:
            return self.zero
        if self.writes:
            return self.writes(value)
        return units.fmt(self._display(value), self.digits)

    def edit_text(self, value):
        """The text an editor starts with for ``value``: what the table shows, but a number
        to 10 significant figures, as the Tk forms show one, so that text left as it was
        reads as the same value. It starts blank where Flexus works the value out (Auto)."""
        if isinstance(value, Auto):
            return ""
        if value is not None and (self.kind == "number"
                                  or (self.kind == "computed" and self.quantity)):
            return units.field_text(self._display(value))
        if value is not None and self.kind == "outline":
            return json.dumps([[[float(units.field_text(self._display(c))) for c in corner]
                                for corner in ring] for ring in value])
        return self.show(value)

    def field_text(self, value):
        """What the form's field shows for ``value``: the text its editor starts with
        (edit_text), or in a tick box, True or False."""
        return bool(value) if self.kind == "check" else self.edit_text(value)

    def choices(self, project):
        """The texts that a drop-down offers in ``project``: one for each value ``options``
        gives, or each value ``labels`` names."""
        values = self.options(project) if self.options else list(self.labels or ())
        return [self.show(value) for value in values]

    def parse(self, text):
        """The value of ``text`` typed or pasted, or for a tick box, of True or False too.
        Raises ValueError, which says why, for text that can't be a value here, as the Tk
        forms do: "X must be a number, not 'abc'.", or "X is required." for a required
        number left blank."""
        if self.kind == "check" and isinstance(text, bool):
            return text
        text = str(text).strip()
        if self.kind == "computed":
            raise ValueError(f"{self.heading} is worked out from the rest of the row, so it "
                             "can't be typed in.")
        if self.automatic and text.lower() in AUTOMATIC:
            return None
        if self.kind == "check":
            if text.lower() in TICKED:
                return True
            if text.lower() in NOT_TICKED:
                return False
            raise ValueError(f"{self.label} must be yes or no, not {text!r}.")
        if self.kind == "number":
            if self.optional and not text:
                return None
            if self.zero and text == self.zero:
                return 0.0
            value = units.parse(text, self.label, default=self.default)
            return units.to_si(self.quantity, value) if self.quantity else value
        if self.kind == "outline":
            return self._rings(text)
        if self.optional and not text:
            return None
        if self.labels is not None:
            for value in self.labels:
                if text.lower() in self._names(value):
                    return value
            raise ValueError(f"{self.label} must be {listed(self.labels.values(), 'or')}, "
                             f"not {text!r}.")
        if self.kind == "id" or self.numeric:
            try:
                return int(text)
            except ValueError:
                pass
        return text

    def _rings(self, text):
        """A custom outline's rings from JSON text, in SI; the project checks the rest."""
        problem = (f"{self.label} must be JSON: a list of rings, each a list of [y, z] corners "
                   f"in {units.unit(self.quantity)}, the first the outer boundary and the "
                   "rest holes.")
        try:
            rings = json.loads(text)
        except ValueError:
            raise ValueError(problem) from None
        if not isinstance(rings, list) or not all(
                isinstance(ring, list) and all(isinstance(c, list) and len(c) == 2 and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in c)
                    for c in ring) for ring in rings):
            raise ValueError(problem)
        return tuple(tuple((units.to_si(self.quantity, y), units.to_si(self.quantity, z))
                           for y, z in ring) for ring in rings)

    def _names(self, value):
        """The texts, in lower case, that read as the choice ``value``: the value, and its
        text here and in other_labels, each in full or up to any brackets, as the Tk table
        shortens "Member (x, y, z)" to "Member"."""
        names = {str(value).lower()}
        for text in (self.labels[value], (self.other_labels or {}).get(value)):
            if text:
                names |= {text.lower(), text.split(" (")[0].lower()}
        return names

    def _display(self, value):
        return units.to_display(self.quantity, value) if self.quantity else value


class TableSpec:
    """One of a project's input tables, with its form: what the Tk app's input tab of the
    same title holds. A subclass describes a table by the attributes and methods below, and
    front ends need nothing else to show it, edit it and add to it."""

    #: The attribute of a Project that holds the rows, by key: "nodes".
    name = ""
    #: What the Tk app calls the tab, and its form: "Nodes", and "Node".
    title = ""
    form_title = ""
    #: What a row is called in a sentence, before its key, and rows before theirs: "Added
    #: node 3.", "Deleted nodes 3 and 4.".
    noun = ""
    plural = ""
    #: The grey hint over the table (hint_for).
    hint = ""
    #: The columns that the table has in every project, in order (shown_columns).
    columns: tuple[Column, ...] = ()
    #: What a row's key is called among its values (key_of): the column of the node's number,
    #: or for a load case or a combination, "id", which no column shows.
    key_column = ""
    #: What selecting rows marks in the 3D view: a Selection's kind.
    selects = ""
    #: The table that has the keys of this one's rows: "nodes" for Nodes, and for Supports
    #: and Point loads, each of whose rows is a node's. A key changed in a table that has
    #: its own keys, whose name is its keyed_by (Nodes, Members, Sections and Materials),
    #: renames it in every table keyed by it, as renaming a node renames its support and
    #: its load; renaming a section or material renames it in the members that use it too.
    #: A key changed in any other table moves that one row, and renames nothing else:
    #: changing a support's node moves the support to that node.
    keyed_by = ""
    #: What the project says of a row it doesn't have, with the row's key, as when a front
    #: end's table is a step behind it. Its own words: "Node {} doesn't exist.".
    missing = ""
    #: Fields that the form shows beside another, on its line, by key: the key of the field
    #: each comes after, as the Tk forms show each moment beside its force (form_lines).
    beside = {}
    #: Buttons that set several fields of the form at once, as the Tk Supports form's Quick
    #: set does: (text, values by column key) for each, the values as a row has them. The
    #: form names their line quick_set_label, and its box of presets (presets) preset_label.
    quick_sets = ()
    quick_set_label = "Quick set"
    preset_label = "Fill in from"
    #: What deleting rows is called, and what it is called once done.
    deletes = "Delete", "Deleted"
    #: Whether a field that the form comes to show, as another field changes, has the value it
    #: was kept with, rather than starting blank.
    keeps_hidden = False

    def shown_columns(self, project):
        """The columns of the table while it shows ``project``, in order: ``columns``, unless
        the table says otherwise."""
        return self.columns

    def _columns(self, project):
        return self.columns if project is None else self.shown_columns(project)

    def column(self, key, project=None):
        """The table's column ``key``: one that it has in every project, or with ``project``,
        while it shows that one."""
        for column in self._columns(project):
            if column.key == key:
                return column
        raise KeyError(key)

    def choices(self, project, column, values):
        """The texts that a drop-down in ``column`` offers for a row with ``values``."""
        return column.choices(project)

    def to_look_at(self, project):
        """The keys of the rows with a value that a person should look at (Auto)."""
        return ()

    def hint_for(self, project):
        """The hint over the table while it shows ``project``."""
        return self.hint

    def keys(self, project):
        """The keys of the table's rows in ``project``, in the project's order."""
        return list(getattr(project, self.name))

    def has(self, project, key):
        """Whether the table has the row ``key`` in ``project``."""
        return key in getattr(project, self.name)

    def lacks(self, project, key):
        """What ``project`` says of the row ``key``, which it doesn't have, in its own words."""
        return self.missing.format(key)

    def key_of(self, project, values):
        """The key that a row with ``values`` has in ``project``."""
        return values[self.key_column]

    def named(self, keys, project=None):
        """Rows named in a sentence by their keys: "node 3" or "nodes 3, 4 and 7", or past
        a few, counted: "12 nodes". What a key doesn't say is read from ``project``: the name
        of a load case, and the one a load is in, if there are several."""
        return self._named(list(keys))

    def _named(self, words):
        if len(words) == 1:
            return f"{self.noun} {words[0]}"
        if len(words) > _MOST_NAMED:
            return self.counted(len(words))
        return f"{self.plural} {listed(words)}"

    def counted(self, count):
        """So many rows, in a sentence: "12 nodes"."""
        return f"{count} {self.plural}"

    def row_named(self, project, values):
        """A row with ``values`` named as ``named`` does one: a new one, or one as an edit
        leaves it."""
        return self.named([self.key_of(project, values)], project)

    def changed(self, values, changes):
        """The values of a row with ``values`` once ``changes``, by column key, are made to
        it."""
        return {**values, **changes}

    def form_columns(self, values, project=None):
        """The fields of the table's form, in order, for a row with ``values``, of
        ``project`` if it is given (column): the table's columns but those worked out, unless
        the table says otherwise."""
        return tuple(c for c in self._columns(project) if c.editable)

    def form_lines(self, values, project=None):
        """The fields of the form for a row with ``values`` (form_columns), line by line, as
        the form lays them out: a tuple of the fields on each line, in order. Each field has
        a line of its own, as in the Tk forms, but for a field beside another (beside), which
        is on that one's line, after it, and tick boxes of one group, which share a line."""
        lines, line_of = [], {}
        for column in self.form_columns(values, project):
            after = self.beside.get(column.key)
            if after in line_of:
                line = line_of[after]
            elif column.group and lines and lines[-1][-1].group == column.group:
                line = len(lines) - 1
            else:
                line = len(lines)
                lines.append(())
            lines[line] += (column,)
            line_of[column.key] = line
        return tuple(lines)

    def selection(self, project, keys):
        """What selecting the rows ``keys`` marks in the 3D view: a Selection, or NOTHING
        if that marks nothing."""
        keys = tuple(dict.fromkeys(keys))  # a row once, however many of its cells are selected
        return Selection(self.selects, keys) if keys else NOTHING

    def delete_question(self, project, keys):
        """What to ask before deleting the rows ``keys``, as the Tk app asks it, if deleting
        them deletes more: a Question, or None. It names a few rows by their keys and counts
        more, as delete_rows does."""
        return None

    def _deletes_too(self, keys, also, project=None):
        """The question for deleting the rows ``keys``, which deletes what the phrases ``also``
        say too, if there are any."""
        if not also:
            return None
        return Question(f"Delete {self.noun if len(keys) == 1 else self.plural}",
                        f"Deleting {self.named(keys, project)} also deletes:\n\n"
                        + "\n".join(f"  • {part}" for part in also) + "\n\nContinue?")

    def row(self, project, key):
        """The values of row ``key`` by column key, in SI units, with those that only its
        form shows."""
        raise NotImplementedError

    def rows(self, project, keys):
        """``row`` of each of ``keys``, in a list: None for one the project doesn't have. A
        table may read them together faster than one by one, as a filter reads them all."""
        found = []
        for key in keys:
            try:
                found.append(self.row(project, key))
            except KeyError:
                found.append(None)
        return found

    def kept(self, project, key):
        """``row``, for an edit that is being made to ``project`` to write back: a table whose
        rows show more than the project keeps, which takes working out, gives what it keeps."""
        return self.row(project, key)

    def defaults(self, project):
        """The values a new row starts with, by column key, as the Tk app's form starts a
        new one: None for a field left blank."""
        raise NotImplementedError

    def presets(self, project):
        """The rows that the form can be filled in from, by name: the values of each by
        column key, as a row has them, as the Tk Materials form's Fill in from box offers
        the usual materials. Most tables have none: an empty dict."""
        return {}

    def after_add(self, project, key):
        """The values that the form shows once it has added row ``key`` to ``project``, ready
        for the next row, as the Tk forms go on: those a new row starts with (defaults),
        unless the table says otherwise."""
        return self.defaults(project)

    def add(self, project, values):
        """Add a row with ``values`` to ``project``, and return its key."""
        raise NotImplementedError

    def update(self, project, key, values):
        """Give row ``key`` of ``project`` the ``values``, and return its key, which they
        may change."""
        raise NotImplementedError

    def delete(self, project, key):
        """Delete row ``key`` from ``project``, with whatever the project deletes with it."""
        raise NotImplementedError

    #: Keys a row's texts may give besides its form's fields (given): a section's "size".
    inputs = ()

    def given(self, texts):
        """What the texts of a row's ``inputs`` fill in before its form's fields are read, as
        a catalogue size fills in a section's shape and sizes (SectionsSpec): values by
        column key. Raises ValueError for text that can't be read. Most tables have none: {}."""
        return {}

    def said_once(self, texts):
        """The ``texts`` of a row that a file or an agent gives in one go, with those blank that
        only repeat what another of them says, as a steel grade's own strengths beside its name
        do (MaterialsSpec)."""
        return texts

    def update_many(self, project, changes):
        """Give each row of ``changes``, (key, values) pairs, its values, as update does one."""
        for key, values in changes:
            self.update(project, key, values)


def _node_ids(project):
    return list(project.nodes)


def _member_ids(project):
    return list(project.members)


def _case_names(project):
    return [case.name for case in project.load_cases.values()]


def find_case(project, name):
    """The id of the load case that is called ``name``, in any case, or else has that number;
    with no name (None, or blank), of the only one there is. If that finds none, raises
    ProjectError, which says which there are."""
    return _find(project.load_cases, name, "load case")


def find_combination(project, name):
    """The id of the combination called ``name``, as find_case finds a load case."""
    return _find(project.combinations, name, "combination")


def _find(items, name, what):
    if isinstance(name, float) and name.is_integer():
        name = int(name)  # every number that a file gives is one
    text = "" if name is None else str(name).strip()
    if not text and len(items) == 1:
        return next(iter(items))
    for key, item in items.items():
        if item.name.casefold() == text.casefold():
            return key
    if text.isdecimal() and int(text) in items:
        return int(text)
    names = [item.name for item in items.values()]
    if len(names) > _MOST_LISTED:
        names[_MOST_LISTED:] = [f"{len(names) - _MOST_LISTED} more"]
    wrong = f"There is no {what} called {text!r}" if text else f"Say which {what}"
    raise ProjectError(f"{wrong}: the project has {listed(names) or 'none'}.")


def _at(items, index):
    """items[index], or None where it has none, as the Tk forms leave a field blank."""
    return items[index] if -len(items) <= index < len(items) else None


class NodesSpec(TableSpec):
    name, title, form_title, noun, plural = "nodes", "Nodes", "Node", "node", "nodes"
    hint = "Nodes are the joints of the frame. Coordinates are in metres, and Z points up."
    columns = (
        Column("id", "Node", "id", "The node number", width=64, align="right",
               form_label="Node number"),
        *(Column(axis, f"{axis.upper()} (m)", label=axis.upper(), quantity="length", digits=6,
                 width=96) for axis in "xyz"),
    )
    key_column, selects, keyed_by = "id", "node", "nodes"
    missing = "Node {} doesn't exist."

    def row(self, project, key):
        x, y, z = project.nodes[key]
        return {"id": key, "x": x, "y": y, "z": z}

    def defaults(self, project):
        return {"id": project.next_node_id(), "x": 0.0, "y": 0.0, "z": 0.0}

    def after_add(self, project, key):
        # The next number at the same place, as the Tk form keeps the coordinates typed, so
        # that the next node needs only those that differ.
        return {**self.row(project, key), "id": project.next_node_id()}

    def add(self, project, values):
        return project.add_node(values["id"], (values["x"], values["y"], values["z"]))

    def update(self, project, key, values):
        return project.update_node(key, values["id"], (values["x"], values["y"], values["z"]))

    def delete(self, project, key):
        project.delete_node(key)

    def delete_question(self, project, keys):
        keys = list(dict.fromkeys(keys))
        if len(keys) == 1:
            also = project.node_dependents(keys[0])
        else:
            chosen = set(keys)
            members = [k for k, m in project.members.items() if {m.start, m.end} & chosen]
            also = [_numbered("member", members)] if members else []
            loads = [case.node_loads for case in project.load_cases.values()]
            for what, tables in (("support", [project.supports]), ("load", loads)):
                at = {k: count for k in keys if (count := sum(k in held for held in tables))}
                if at:
                    also.append(f"the {what}{'s' if sum(at.values()) > 1 else ''} at "
                                f"{_numbered('node', list(at))}")
        return self._deletes_too(keys, also)


class MembersSpec(TableSpec):
    name, title, form_title, noun, plural = "members", "Members", "Member", "member", "members"
    hint = ("Members are straight beams between two nodes. Each one's local x axis runs from "
            "its start node to its end node.")
    columns = (
        Column("id", "Member", "id", "The member number", width=58, align="right",
               form_label="Member number"),
        Column("start", "Start", "choice", "The start node", options=_node_ids, numeric=True,
               width=46, align="right", form_label="Start node"),
        Column("end", "End", "choice", "The end node", options=_node_ids, numeric=True,
               width=46, align="right", form_label="End node"),
        Column("length", "Length (m)", "computed", quantity="length", digits=5, width=72),
        Column("section", "Section", "choice", "The section",
               options=lambda project: list(project.sections), width=100, align="left",
               form_label="Section"),
        Column("material", "Material", "choice", "The material",
               options=lambda project: list(project.materials), width=100, align="left",
               form_label="Material"),
        Column("releases", "Pinned ends", "choice", "End releases", labels=RELEASE_TEXT,
               other_labels=RELEASE_FORM_TEXT, width=80, align="left"),
        Column("roll", "Roll (°)", label="The roll angle", default=0.0, width=54,
               form_label="Roll angle", unit="°"),
        Column("shear", "Shear", "check", "Shear deformation", tick="Yes", width=46,
               align="center"),
    )
    key_column, selects, keyed_by = "id", "member", "members"
    missing = "Member {} doesn't exist."
    beside = {"end": "start"}
    #: The form's End releases box, which names each release in full, as the Tk form does.
    form_releases = replace(next(c for c in columns if c.key == "releases"),
                            header="End releases", labels=RELEASE_FORM_TEXT,
                            other_labels=RELEASE_TEXT)

    def form_columns(self, values, project=None):
        return tuple(self.form_releases if c.key == "releases" else c
                     for c in self.columns if c.editable)

    def row(self, project, key):
        m = project.members[key]
        return {"id": key, "start": m.start, "end": m.end, "length": project.member_length(key),
                "section": m.section, "material": m.material, "releases": m.releases,
                "roll": m.roll, "shear": m.shear}

    def rows(self, project, keys):
        # the lengths all at once: one norm, not one for each member
        try:
            found = [project.members[key] for key in keys]
            start = [project.nodes[m.start] for m in found]
            end = [project.nodes[m.end] for m in found]
        except KeyError:  # a member or a node that isn't there: one by one
            return super().rows(project, keys)
        start, end = (np.array(at, dtype=float).reshape(-1, 3) for at in (start, end))
        lengths = np.linalg.norm(end - start, axis=1).tolist()
        return [{"id": key, "start": m.start, "end": m.end, "length": length,
                 "section": m.section, "material": m.material, "releases": m.releases,
                 "roll": m.roll, "shear": m.shear}
                for key, m, length in zip(keys, found, lengths, strict=True)]

    def defaults(self, project):
        nodes = list(project.nodes)
        return {"id": project.next_member_id(), "start": _at(nodes, 0), "end": _at(nodes, 1),
                "section": next(iter(project.sections), None),
                "material": next(iter(project.materials), None), "releases": "none",
                "roll": 0.0, "shear": False}

    def after_add(self, project, key):
        # On from the end of the member added to the node after it, with the same section,
        # material and the rest, as the Tk form goes on along a line of nodes.
        values = self.row(project, key)
        nodes = list(project.nodes)
        return {**values, "id": project.next_member_id(), "start": values["end"],
                "end": _at(nodes, nodes.index(values["end"]) + 1)}

    @staticmethod
    def _member(values):
        return MemberDef(start=values["start"], end=values["end"], section=values["section"],
                         material=values["material"], roll=values["roll"],
                         releases=values["releases"], shear=values["shear"])

    def add(self, project, values):
        return project.add_member(values["id"], self._member(values))

    def update(self, project, key, values):
        return project.update_member(key, values["id"], self._member(values))

    def delete(self, project, key):
        project.delete_member(key)

    def update_many(self, project, changes):
        # One check of all of them: update_member compares a member with every member.
        if all(values["id"] == key for key, values in changes):
            project.update_members((key, self._member(values)) for key, values in changes)
        else:
            super().update_many(project, changes)

    def delete_question(self, project, keys):
        keys = list(dict.fromkeys(keys))
        loads = [case.member_loads for case in project.load_cases.values()]
        loaded = {k: count for k in keys if (count := sum(k in held for held in loads))}
        if not loaded:
            return None
        have = ("have loads" if len(loaded) > 1 else
                "has loads" if sum(loaded.values()) > 1 else "has a load")
        return Question(f"Delete {self.noun if len(keys) == 1 else self.plural}",
                        f"{_numbered('Member', list(loaded))} {have}, which will be deleted "
                        "too. Continue?")


class SectionsSpec(TableSpec):
    name, title, form_title, noun, plural = "sections", "Sections", "Section", "section", "sections"
    hint = ("b (width) runs along a member's local y axis and h (depth) along local z. On "
            "horizontal and sloping members h is vertical; on vertical members it runs along X. "
            "Iy resists bending in the h direction.")
    columns = (
        Column("name", "Name", "text", "Name", width=100, align="left"),
        Column("shape", "Shape", "computed",
               labels={shape: text.split(" (")[0] for shape, text in SHAPE_TEXT.items()},
               width=70, align="left"),
        Column("size", "Size", "computed", width=112, align="left"),
        Column("area", "A (mm²)", "computed", quantity="area", width=64),
        Column("inertia_y", "Iy (10⁶ mm⁴)", "computed", quantity="inertia", width=82),
        Column("inertia_z", "Iz (10⁶ mm⁴)", "computed", quantity="inertia", width=82),
        Column("torsion", "J (10⁶ mm⁴)", "computed", quantity="inertia", width=82),
    )
    key_column, selects, keyed_by = "name", "members", "sections"
    missing = "Section {} doesn't exist."
    #: A row's texts may give its "size", a catalogue designation, which fills in its shape
    #: and sizes before the form's fields are read (given).
    inputs = ("size",)
    #: The form's Shape box. The shape chosen decides the fields after it.
    form_shape = Column("shape", "Shape", "choice", "Shape", labels=SHAPE_TEXT, align="left")
    #: Each shape's fields: its sizes, or for a general section its properties, as
    #: SHAPE_PARAMS lists them and the Tk form labels them; a custom outline's corners.
    params = {shape: tuple(Column(key, text if required else f"{text} (optional)", label=text,
                                  kind="outline" if key == "rings" else "number",
                                  quantity=quantity, optional=not required,
                                  unit="%" if key == "slope" else "")
                           for key, text, quantity, required in fields)
              for shape, fields in SHAPE_PARAMS.items()}
    #: The field for how a section is made, of the shapes that are made in several ways.
    made = {shape: Column("made", "Made", "choice", "How it is made", labels=dict(ways),
                          align="left", automatic=True, form_label="Made")
            for shape, ways in curves.MADE.items()}

    def form_columns(self, values, project=None):
        made = self.made.get(values.get("shape"))
        return (self.columns[0], self.form_shape, *self.size_columns(values),
                *([made] if made else ()))

    def size_columns(self, values):
        """The fields of a row's sizes (or a general section's properties): those after the
        Shape box."""
        return self.params.get(values.get("shape"), ())

    def given(self, texts):
        """What a catalogue size given as the text "size" fills in: its shape, its sizes and
        the designation, which the section keeps (SectionDef.size) until a size changes. Text
        that names no catalogue size raises ValueError; blank text, none."""
        size = texts.get("size")
        if size is None or not str(size).strip():
            return {}
        section = catalogues.lookup(str(size))
        return {"shape": section.shape, "size": section.size,
                **{c.key: section.params.get(c.key) for c in self.params[section.shape]}}

    def row(self, project, key):
        # Iy and Iz about the section's own axes: an angle's principal ones are in Properties
        section = project.sections[key]
        worked = section_properties(section)
        return {"name": key, "shape": section.shape, "size": section.size_text(),
                "area": worked.A, "inertia_y": worked.Iy, "inertia_z": worked.Iz,
                "torsion": worked.It, "made": section.made or Auto(curves.how_made(section)),
                **{c.key: section.params.get(c.key) for c in self.params[section.shape]}}

    def defaults(self, project):
        return {"name": None, "shape": "rectangle",
                **{c.key: None for c in self.params["rectangle"]}}

    def _section(self, values):
        """The section with ``values``: of their shape, with its fields that aren't blank, and
        the catalogue size (the size's text, which the project keeps only if it is a catalogue
        designation whose sizes these still are). A shape the project doesn't know has none,
        for the project to refuse."""
        shape = values["shape"]
        return SectionDef(shape, {c.key: values[c.key] for c in self.params.get(shape, ())
                                  if values.get(c.key) is not None}, size=values.get("size"),
                          made=_typed(values.get("made")))

    def add(self, project, values):
        return project.add_section(values["name"], self._section(values))

    def update(self, project, key, values):
        return project.update_section(key, values["name"], self._section(values))

    def delete(self, project, key):
        project.delete_section(key)

    def selection(self, project, keys):
        chosen = set(keys)
        return super().selection(project, [k for k, m in project.members.items()
                                           if m.section in chosen])


def _close(value, other):
    """Whether two numbers are the same but for the units that one of them was written in."""
    return None not in (value, other) and math.isclose(value, other, rel_tol=1e-6)


class MaterialsSpec(TableSpec):
    name, title, form_title = "materials", "Materials", "Material"
    noun, plural = "material", "materials"
    hint = ("Materials are linear-elastic and the same in every direction. Density is needed for "
            "self-weight and for natural frequencies. The strengths fy and fu are for design "
            "checks: a steel grade has its own, by how thick the parts are.")
    columns = (
        Column("name", "Name", "text", "Name", width=140, align="left"),
        Column("E", "E (GPa)", label="Young's modulus E", quantity="modulus", width=84),
        Column("nu", "Poisson ν", label="Poisson's ratio", width=84,
               form_label="Poisson's ratio ν", short="Poisson {ν}"),
        Column("rho", "Density (kg/m³)", label="Density", quantity="density", default=0.0,
               width=120),
        Column("grade", "Grade", "choice", "The steel grade", optional=True, width=100,
               options=lambda project: list(grades.GRADES), align="left", form_label="Grade"),
        Column("fy", "fy (MPa)", label="The yield strength fy", quantity="stress", width=76,
               automatic=True, form_label="fy", short="{f}_{y} (MPa)"),
        Column("fu", "fu (MPa)", label="The tensile strength fu", quantity="stress", width=76,
               automatic=True, form_label="fu", short="{f}_{u} (MPa)"),
    )
    key_column, selects, keyed_by = "name", "members", "materials"
    missing = "Material {} doesn't exist."

    def form_columns(self, values, project=None):
        # The grade after the name, as it fills in the rest.
        name, *rest, grade, fy, fu = self.columns
        return (name, grade, *rest, fy, fu)

    def row(self, project, key):
        # ``strengths``, those typed by thickness, are in no column
        m = project.materials[key]
        return {"name": key, "E": m.E, "nu": m.nu, "rho": m.rho, "grade": m.grade,
                "strengths": m.strengths, **self._strength(m, design.strength_in(project, key))}

    @staticmethod
    def _strength(material, used):
        """What the columns fy and fu say of ``material``, of whose strengths ``used`` is the
        design.Used, or None if it has none."""
        if used is None:
            return {"fy": None, "fu": None}
        band = used.band
        if [thickness for thickness, _, _ in material.strengths] == [None]:
            return {"fy": band.fy, "fu": band.fu}  # typed here
        why = ""
        if material.strengths:
            why = ("Its strengths are typed by thickness. Change them in Properties.")
        if band is None:
            return dict.fromkeys(("fy", "fu"), Auto(look=True, refuses=why))
        return {"fy": Auto(band.fy, refuses=why), "fu": Auto(band.fu, refuses=why)}

    def defaults(self, project):
        return {"name": None, "E": None, "nu": 0.3, "rho": None, "grade": "", "strengths": (),
                "fy": None, "fu": None}

    def presets(self, project):
        # The Tk form's: the usual materials, each named after itself.
        return {name: {"name": name, "E": m.E, "nu": m.nu, "rho": m.rho}
                for name, m in templates.MATERIALS.items()}

    def changed(self, values, changes):
        """The values with ``changes``: another grade has its own strengths, and fills in the
        rest of a new material. A strength typed takes the place of the grade's, for parts of
        any thickness, and one cleared gives them back."""
        before, values = values, super().changed(values, changes)
        typed = {key: changes[key] for key in ("fy", "fu") if key in changes}
        if "grade" in changes:
            grade = grades.find(changes["grade"] or "")
            values.update(strengths=(), fy=None, fu=None)
            if grade:
                values.update(fy=Auto(grade.bands[0].fy), fu=Auto(grade.bands[0].fu))
                if values["E"] is None:
                    values.update(E=grade.E, nu=grade.nu, rho=grade.rho,
                                  name=values["name"] or grade.name)
            # Pasted with the grade, the strengths that the row would have, or has, are the
            # grade's own and not typed ones.
            own = {key: [values[key], before[key] if before["grade"] == values["grade"] else None]
                   for key in typed}
            typed = {key: value for key, value in typed.items() if value is not None
                     and not any(isinstance(a, Auto) and _close(value, a.value) for a in own[key])}
        if typed:
            fy, fu = (value.value if isinstance(value, Auto) else value
                      for value in ({**values, **typed}[key] for key in ("fy", "fu")))
            back = fy is None or (values["grade"] and None in typed.values())
            values.update(strengths=() if back else ((None, fy, fu),), fy=fy, fu=fu)
        return values

    def said_once(self, texts):
        # A list of materials often has a grade's strengths beside its name. They are the
        # grade's own, which go down as parts get thicker, and not typed ones, which don't.
        grade = grades.find(str(texts.get("grade") or ""))
        said = {key: texts[key] for key in ("fy", "fu") if str(texts.get(key) or "").strip()}
        try:
            if grade and all(_close(self.column(key).parse(text), getattr(grade.bands[0], key))
                             for key, text in said.items()):
                return {**texts, **dict.fromkeys(said, "")}
        except ValueError:
            pass  # as the field is read, it says what is wrong
        return texts

    @staticmethod
    def _material(values):
        return MaterialDef(values["E"], values["nu"], values["rho"], values["grade"],
                           values["strengths"])

    def add(self, project, values):
        return project.add_material(values["name"], self._material(values))

    def update(self, project, key, values):
        return project.update_material(key, values["name"], self._material(values))

    def delete(self, project, key):
        project.delete_material(key)

    def selection(self, project, keys):
        chosen = set(keys)
        return super().selection(project, [k for k, m in project.members.items()
                                           if m.material in chosen])


class SupportsSpec(TableSpec):
    name, title, form_title, noun, plural = "supports", "Supports", "Support", "support", "supports"
    hint = ("Tick what each support holds: u is movement along an axis and r is rotation about "
            "it. Fixed holds everything. Pinned holds movement but lets the node turn.")
    columns = (
        Column("node", "Node", "choice", "The node number", options=_node_ids, numeric=True,
               width=64, align="right", form_label="Node"),
        Column("type", "Type", "computed", width=80, align="left"),
        *(Column(dof, dof, "check", dof, width=44, align="center", group="Holds")
          for dof in DOF_NAMES),
    )
    key_column, selects, keyed_by = "node", "node", "nodes"
    missing = "The support at node {} doesn't exist."
    #: The Tk form's Quick set buttons: what each kind of support holds.
    quick_sets = tuple((text, {dof: dof in held for dof in DOF_NAMES})
                       for text, held in (("Fixed", DOF_NAMES), ("Pinned", ("ux", "uy", "uz")),
                                          ("Roller (Z)", ("uz",)), ("None", ())))

    def hint_for(self, project):
        planar = " Planar frame mode already holds uy, rx and rz at every node."
        return self.hint + (planar if project.settings.planar else "")

    def row(self, project, key):
        dofs = project.supports[key]
        return {"node": key, "type": support_type(dofs, project.settings.planar),
                **{dof: dof in dofs for dof in DOF_NAMES}}

    def defaults(self, project):
        free = [n for n in project.nodes if n not in project.supports]
        return {"node": _at(free, 0), **dict.fromkeys(DOF_NAMES, True)}

    def add(self, project, values):
        return project.add_support(values["node"], [d for d in DOF_NAMES if values[d]])

    def update(self, project, key, values):
        return project.update_support(key, values["node"], [d for d in DOF_NAMES if values[d]])

    def delete(self, project, key):
        project.delete_support(key)


class LoadsSpec(TableSpec):
    """A table of loads, one for each node or member that a load case loads: those of every
    load case, in the load cases' order. A row's key is the load case's id and the node's or
    member's number, (2, 7)."""

    #: The load case that a load is in, by its name: another one typed moves the load there. A
    #: project with several load cases shows it.
    case = Column("case", "Case", "choice", "The load case", options=_case_names, width=90,
                  align="left", form_label="Load case")
    inputs = ("case",)

    def shown_columns(self, project):
        return (self.case, *self.columns) if len(project.load_cases) > 1 else self.columns

    def _loads(self, project, lid):
        """The loads of this table that the load case ``lid`` holds: none if there isn't one."""
        case = project.load_cases.get(lid)
        return {} if case is None else getattr(case, self.name)

    def keys(self, project, case=None):
        """The keys of the loads of every load case, or of the one with id ``case``."""
        cases = list(project.load_cases) if case is None else [case]
        return [(lid, number) for lid in cases for number in self._loads(project, lid)]

    def has(self, project, key):
        lid, number = key
        return number in self._loads(project, lid)

    def in_case(self, project, lid):
        """" in Wind", where there are several load cases to tell apart, else ""."""
        if project is None or len(project.load_cases) == 1 or lid not in project.load_cases:
            return ""
        return f" in {project.load_cases[lid].name}"

    def lacks(self, project, key):
        lid, number = key
        if lid not in project.load_cases:
            return f"Load case {lid} doesn't exist."
        return self.missing.format(f"{number}{self.in_case(project, lid)}")

    def key_of(self, project, values):
        return find_case(project, values.get("case")), values[self.key_column]

    def given(self, texts):
        # Whichever load case a file or an agent says, though the form shows no field for the
        # only one there is.
        case = str(texts.get("case") or "").strip()
        return {"case": case} if case else {}

    def named(self, keys, project=None):
        """Loads named in a sentence: "point load at node 3 in Wind", or "point loads at nodes 3
        and 4 in Wind", or where they are in several load cases, "point loads at node 3 in Crowd
        and node 3 in Wind"."""
        keys = list(keys)
        where = dict.fromkeys(self.in_case(project, lid) for lid, _ in keys)
        if len(where) > 1 and len(keys) <= _MOST_NAMED:
            each = [f"{self.selects} {number}{self.in_case(project, lid)}" for lid, number in keys]
            return f"{self.plural.rpartition(' ')[0]} {listed(each)}"
        named = self._named([number for _, number in keys])
        return named + (next(iter(where)) if len(where) == 1 else "")

    def _load(self, values):
        """The load that a row's ``values`` say."""
        raise NotImplementedError

    def add(self, project, values):
        lid = find_case(project, values["case"])
        add = getattr(project, f"add_{self.selects}_load")
        return lid, add(values[self.key_column], self._load(values), lid)

    def update(self, project, key, values):
        lid, number = key
        to = find_case(project, values["case"])
        update = getattr(project, f"update_{self.selects}_load")
        return to, update(number, values[self.key_column], self._load(values), lid, to)

    def delete(self, project, key):
        lid, number = key
        getattr(project, f"delete_{self.selects}_load")(number, lid)

    def selection(self, project, keys):
        return super().selection(project, [number for _, number in keys])


class NodeLoadsSpec(LoadsSpec):
    name, title, form_title = "node_loads", "Point loads", "Point load at a node"
    noun, plural = "point load at node", "point loads at nodes"
    hint = ("Forces in kN and moments in kN·m, applied at nodes in the global directions. Z "
            "points up, so a downward load has a negative Fz. Self-weight is switched on in the "
            "toolbar.")
    columns = (
        Column("node", "Node", "choice", "The node number", options=_node_ids, numeric=True,
               width=60, align="right", form_label="Node"),
        *(Column(f"f{axis}", f"F{axis} (kN)", label=f"F{axis}", quantity="force", default=0.0,
                 width=72) for axis in "xyz"),
        *(Column(f"m{axis}", f"M{axis} (kN·m)", label=f"M{axis}", quantity="moment",
                 default=0.0, width=82) for axis in "xyz"),
    )
    key_column, selects, keyed_by = "node", "node", "nodes"
    missing = "The load at node {} doesn't exist."
    parts = ("fx", "fy", "fz", "mx", "my", "mz")
    beside = {f"m{axis}": f"f{axis}" for axis in "xyz"}

    def form_columns(self, values, project=None):
        # Each force, then the moment beside it, as the Tk form lays them out and reads them.
        *where, fx, fy, fz, mx, my, mz = self._columns(project)
        return (*where, fx, mx, fy, my, fz, mz)

    def row(self, project, key):
        lid, node = key
        load = self._loads(project, lid)[node]
        return {"case": project.load_cases[lid].name, "node": node,
                **{part: getattr(load, part) for part in self.parts}}

    def defaults(self, project):
        return {"case": project.load_case().name, "node": _at(list(project.nodes), -1),
                **dict.fromkeys(self.parts)}

    def _load(self, values):
        return NodeLoad(**{part: values[part] for part in self.parts})


class MemberLoadsSpec(LoadsSpec):
    name, title, form_title = "member_loads", "Member loads", "Uniform load along a member"
    noun, plural = "uniform load on member", "uniform loads on members"
    hint = ("Loads spread evenly along whole members, in kN per metre. In global directions a "
            "downward load has a negative wz. Member directions use the member's own x, y and z "
            "axes, so the load turns with the member.")
    columns = (
        Column("member", "Member", "choice", "The member number", options=_member_ids,
               numeric=True, width=64, align="right", form_label="Member"),
        *(Column(f"w{axis}", f"w{axis} (kN/m)", label=f"w{axis}", quantity="line_load",
                 default=0.0, width=80) for axis in "xyz"),
        Column("axes", "Axes", "choice", "Load axes", labels=AXES_TEXT, width=120, align="left",
               form_label="Directions"),
    )
    key_column, selects, keyed_by = "member", "member", "members"
    missing = "The load on member {} doesn't exist."
    parts = ("wx", "wy", "wz")
    beside = {"axes": "wx"}  # as in the Tk form, top right

    def row(self, project, key):
        lid, member = key
        load = self._loads(project, lid)[member]
        return {"case": project.load_cases[lid].name, "member": member,
                **{part: getattr(load, part) for part in self.parts}, "axes": load.axes}

    def defaults(self, project):
        return {"case": project.load_case().name, "member": _at(list(project.members), 0),
                **dict.fromkeys(self.parts), "axes": "global"}

    def _load(self, values):
        return MemberLoad(**{part: values[part] for part in self.parts}, axes=values["axes"])


class NamedSpec(TableSpec):
    """A table whose rows, keyed by an id that no column shows, go by their names."""

    key_column = "id"

    def named(self, keys, project=None):
        held = {} if project is None else getattr(project, self.name)
        return self._named([held[key].name if key in held else key for key in keys])

    def _named(self, words):
        # "Load case 2", which it is called at first, not "load case Load case 2"
        if len(words) <= _MOST_NAMED and all(
                str(word).casefold().startswith(self.noun) for word in words):
            return listed(words)
        return super()._named(words)

    def row_named(self, project, values):
        return self._named([values["name"]])

    def selection(self, project, keys):
        return NOTHING  # nothing of the model is a load case's, or a combination's


class LoadCasesSpec(NamedSpec):
    name, title, form_title = "load_cases", "Load cases", "Load case"
    noun, plural = "load case", "load cases"
    hint = ("A load case holds loads that act together. Its type says how a design code combines "
            "it with the others; a live or snow load's category gives its ψ factors, for "
            "EN 1990. A ψ left empty is the recommended one.")
    #: The psi factors that the combinations of EN 1990 take a load case by.
    psi = ("psi0", "psi1", "psi2")
    columns = (
        Column("name", "Name", "text", "Name", width=140, align="left"),
        Column("type", "Type", "choice", "The type", width=90, align="left",
               labels={kind: words.name for kind, words in KINDS.items()}),
        Column("self_weight", "Own weight", "check", "Own weight", tick="Yes", align="center"),
        Column("category", "Category", "choice", "The category", optional=True, width=150,
               align="left", labels={key: words for categories in CATEGORIES.values()
                                     for key, (words, _) in categories.items()}),
        *(Column(key, f"ψ{key[-1]}", label=f"ψ{key[-1]}", optional=True, width=50)
          for key in psi),
        Column("loads", "Loads", "computed", width=60),
    )
    keyed_by = "load_cases"
    missing = "Load case {} doesn't exist."

    def choices(self, project, column, values):
        if column.key != "category":
            return super().choices(project, column, values)
        return [words for words, _ in CATEGORIES.get(values["type"], {}).values()]

    def row(self, project, key):
        case = project.load_cases[key]
        return {"id": key, "name": case.name, "type": case.kind, "self_weight": case.self_weight,
                "category": case.category,
                **dict(zip(self.psi, case.psi_factors or (None,) * 3, strict=True)),
                "loads": str(case.count)}

    def defaults(self, project):
        return {"id": None, "name": _next_name("Load case", _case_names(project)),
                "type": "other", "self_weight": False, "category": "",
                **dict.fromkeys(self.psi)}

    def changed(self, values, changes):
        # The psi factors are of its type and category: with another, the recommended ones.
        if any(changes.get(key, values[key]) != values[key] for key in ("type", "category")):
            values = {**values, **dict.fromkeys(self.psi)}
        return super().changed(values, changes)

    def _case(self, values, before=None):
        """The load case that a row's ``values`` say. ``before`` is what it was: where EN 1990
        recommends no psi factors, one of them typed is all that the case has, the others 0,
        until one is cleared."""
        case = LoadCase(values["name"], values["type"], values["self_weight"],
                        values["category"] or "")
        psi = [values[key] for key in self.psi]
        recommended = case.recommended_psi
        cleared = recommended is None and before is not None and before.psi is not None
        if any(v is not None for v in psi) and not (cleared and None in psi):
            case.psi = tuple(r if v is None else v
                             for v, r in zip(psi, recommended or (0.0,) * 3, strict=True))
        return case

    def add(self, project, values):
        return project.add_load_case(self._case(values))

    def update(self, project, key, values):
        return project.update_load_case(key, self._case(values, project.load_case(key)))

    def delete(self, project, key):
        project.delete_load_case(key)

    def goes_with(self, project, keys):
        """What deleting the load cases ``keys`` deletes with them, as phrases: their loads, the
        generated combinations that include them, and their factors in the typed ones."""
        chosen = set(keys)
        cases = [project.load_cases[lid] for lid in chosen]
        its, them = ("its", "it") if len(chosen) == 1 else ("their", "them")
        loads = sum(case.count for case in cases)
        parts = ["the members' own weight"] if any(case.self_weight for case in cases) else []
        if loads:
            parts.append(f"{its} load" if loads == 1 else f"{its} {loads} loads")
        used = [c for c in project.combinations.values() if chosen & set(c.factors)]
        generated = sum(c.generated for c in used)
        if generated:
            parts.append(f"the generated combination that includes {them}" if generated == 1 else
                         f"the {generated} generated combinations that include {them}")
        typed = [c.name for c in used if not c.generated]
        if typed:
            what = "factor" if len(chosen) == 1 else "factors"
            where = (f"combination{'s' if len(typed) > 1 else ''} {listed(typed)}"
                     if len(typed) <= _MOST_NAMED else f"{len(typed)} typed combinations")
            parts.append(f"{its} {what} in {where}")
        return parts

    def delete_question(self, project, keys):
        keys = list(dict.fromkeys(keys))
        return self._deletes_too(keys, self.goes_with(project, keys), project)


class CombinationsSpec(NamedSpec):
    name, title, form_title = "combinations", "Combinations", "Combination"
    noun, plural = "combination", "combinations"
    hint = ("Each combination adds the load cases, each times its factor. An empty factor leaves "
            "the case out.")
    #: The table has a column for the factor of each load case besides, before From.
    columns = (
        Column("name", "Name", "text", "Name", width=86, align="left"),
        Column("purpose", "For", "choice", "What it is for", labels=PURPOSES, width=124,
               other_labels={"strength": "ULS", "service": "SLS"}, align="left"),
        Column("origin", "From", "computed", width=272, align="left", words=True),
    )
    keyed_by = "combinations"
    missing = "Combination {} doesn't exist."

    @staticmethod
    def factor_key(lid):
        """The key of the column of the factors of the load case ``lid``."""
        return f"factor{lid}"

    def shown_columns(self, project):
        letters = combinations.letters(project.load_cases, project.combinations.values())
        return (*self.columns[:2],
                *(_factor(lid, case.name, letters[lid])
                  for lid, case in project.load_cases.items()), self.columns[2])

    def row(self, project, key):
        c = project.combinations[key]
        return {"id": key, "name": c.name, "purpose": c.purpose,
                **{self.factor_key(lid): c.factors.get(lid, 0.0) for lid in project.load_cases},
                "origin": combinations.origin(c, project.load_cases)}

    def defaults(self, project):
        names = [c.name for c in project.combinations.values()]
        return {"id": None, "name": _next_name("Combination", names), "purpose": "strength",
                **{self.factor_key(lid): 0.0 for lid in project.load_cases}}

    def _changes(self, project, values):
        return {"name": values["name"], "purpose": values["purpose"],
                "factors": {lid: values[self.factor_key(lid)] for lid in project.load_cases}}

    def add(self, project, values):
        return project.add_combination(Combination(**self._changes(project, values)))

    def update(self, project, key, values):
        c = project.combinations[key]
        return project.update_combination(key, replace(c, **self._changes(project, values)))

    def delete(self, project, key):
        project.delete_combination(key)


@cache
def _factor(lid, name, letter):
    """The column of a load case's factors in the combinations: one object for the same load
    case, as columns are told apart by which they are."""
    heading = f"{name} ({letter})"
    return Column(CombinationsSpec.factor_key(lid), heading, label=f"The factor of {name}",
                  default=0.0, digits=6, zero="–", width=max(82, 8 * len(heading)),
                  form_label=name)


def _factor_text(value):
    """A factor with a decimal at least: "1.0", "0.85"."""
    text = units.fmt(value)
    return text if "." in text or "e" in text else f"{text}.0"


def _whole(value):
    return f"{value:.0f}"


def _typed(value):
    """``value``, or None if it is one that Flexus works out."""
    return None if isinstance(value, Auto) else value


@cache
def _design_columns(family, over_y, over_z):
    """The columns of Member design in the words of a ``family`` of codes (design.family), the
    lengths about each axis under ``over_y`` and ``over_z``: the same objects for the same
    words, as columns are told apart by which they are."""
    aisc = family == "aisc"
    k, slender = ("K", "Lc/r") if aisc else ("k", "L/i")
    drawn = "{L}_{c}{/r}" if aisc else "{L/i}"
    columns = [Column("member", "Member", "computed", numeric=True, words=True, width=64),
               Column("section", "Section", "computed", words=True, width=100, align="left")]
    for axis, over in (("y", over_y), ("z", over_z)):
        columns += (
            Column(f"length_{axis}", f"Length about {axis} (m)", label=f"The length about {axis}",
                   quantity="length", automatic=True, writes=units.fmt_length, width=80,
                   over=over, short="Length (m)"),
            Column(f"k_{axis}", f"{k} about {axis}", label=f"{k} about {axis}", automatic=True,
                   writes=_factor_text, width=52, over=over, short=f"{{{k}}}"),
            Column(f"slenderness_{axis}", f"{slender} about {axis}", "computed", writes=_whole,
                   width=62, over=over, short=drawn))
    # its whole name only over three columns: it is too long for fewer
    over = "Lateral-torsional buckling" if family == "en" else "Lateral-torsional"
    columns.append(Column("length_lt", "Length for lateral-torsional buckling (m)",
                          label="The length for lateral-torsional buckling", quantity="length",
                          automatic=True, writes=units.fmt_length, width=80, over=over,
                          short="Length (m)"))
    if family:
        columns.append(Column("moment_factor", "Cb" if aisc else "C1", label="The moment factor",
                              automatic=True, writes=_factor_text, width=56, over=over,
                              short="{C}_{b}" if aisc else "{C}_{1}"))
    if family == "en":
        columns.append(Column("loads_at", "Loads at", "choice", "Where the loads act",
                              labels=LOADS_AT, automatic=True, width=104, align="left",
                              over=over))
    return tuple(columns)


class MemberDesignSpec(TableSpec):
    """Member design: how long each member is when it buckles, a row for every member. What the
    project keeps is what was typed of them (MemberDesign); Flexus works out the rest."""

    name, title, form_title = "member_design", "Member design", "Buckling lengths"
    noun, plural = "the design of member", "the design of members"
    columns = _design_columns("en", "About y", "About z")
    key_column, selects, keyed_by = "member", "member", "members"
    missing = "Member {} doesn't exist."
    deletes = "Clear", "Cleared"
    #: What a person can type of a member, as MemberDesign keeps it.
    typed = ("length_y", "k_y", "length_z", "k_z", "length_lt", "moment_factor", "loads_at")

    def hint_for(self, project):
        k, slender = ("K", "Lc/r") if design.family(project) == "aisc" else ("k", "L/i")
        return ("How long each member is when it buckles about its y and z axes, and between the "
                "points that keep its compression flange from moving sideways. Flexus works these "
                f"out from what holds each member. {slender} is the length times {k} over the "
                "radius of gyration.")

    def shown_columns(self, project):
        return _design_columns(design.family(project), design.axis_heading(project, "y"),
                               design.axis_heading(project, "z"))

    def to_look_at(self, project):
        return design.to_look_at(project)

    def counted(self, count):
        return f"the design of {count} members"

    def keys(self, project):
        return list(project.members)

    def has(self, project, key):
        return key in project.members

    def row(self, project, key):
        values = self.rows(project, [key])[0]
        if values is None:
            raise KeyError(key)
        return values

    def rows(self, project, keys):
        # A column at a time, for all of them at once: a table can have 20,000 rows.
        lines, members = design.lengths_of(project), project.members
        there = [key for key in keys if key in members]
        at = [lines.row[key] for key in there]
        shared = {}  # one Auto for all the numbers that are the same

        def autos(numbers, looks):
            return [shared.get(pair) or shared.setdefault(pair, _auto(*pair))
                    for pair in zip(numbers.tolist(), looks.tolist(), strict=True)]

        sections = [members[key].section for key in there]
        cells = {"member": there, "section": sections}
        to_look_at, never = lines.to_look_at[at], np.zeros(len(at), dtype=bool)
        for column, axis in enumerate("yz"):
            look, k = to_look_at[:, column], lines.k[at, column]
            cells[f"length_{axis}"] = autos(lines.length[at, column], look)
            # a k only if there is none to give
            cells[f"k_{axis}"] = autos(k, look & np.isnan(k))
            cells[f"slenderness_{axis}"] = autos(lines.slenderness[at, column], never)
        weak = lines.weak[at]
        cells["length_lt"] = autos(lines.lateral[at], to_look_at[np.arange(len(at)), weak])
        cells["moment_factor"] = [Auto(text="auto")] * len(at)
        cells["loads_at"] = [Auto(LOADS_ACT_AT)] * len(at)
        found = {key: dict(zip(cells, row, strict=True))
                 for key, row in zip(there, zip(*cells.values(), strict=True), strict=True)}
        for key, typed in project.member_design.items():
            if key in found:
                found[key].update((name, value) for name in self.typed
                                  if (value := getattr(typed, name)) is not None)
        steady = {name: dict.fromkeys(self.typed[4:],
                                      Auto(refuses=design.cannot_turn_over(section)))
                  for name, section in project.sections.items()}
        for row in (weak < 0).nonzero()[0].tolist():
            found[there[row]].update(steady[sections[row]])
        return [found.get(key) for key in keys]

    def kept(self, project, key):
        typed = project.member_design.get(key, _NOTHING_TYPED)
        return {"member": key, **{name: getattr(typed, name) for name in self.typed}}

    def defaults(self, project):
        return {column.key: None for column in self.columns}

    def add(self, project, values):
        raise ProjectError("Every member has its row here. Add a member to the model for another.")

    def update(self, project, key, values):
        before = project.member_design.get(key, _NOTHING_TYPED)
        now = {}
        for name in self.typed:
            value = values.get(name)
            # What can't be typed of the section it has now is kept, for another.
            now[name] = (getattr(before, name) if isinstance(value, Auto) and value.refuses
                         else _typed(value))
        project.set_member_design(key, MemberDesign(**now))
        return key

    def delete(self, project, key):
        project.set_member_design(key, MemberDesign())


_NOTHING_TYPED = MemberDesign()
#: Where a beam's loads act until a person says otherwise: where they make it buckle the soonest.
LOADS_ACT_AT = "top"


def _auto(value, look=False):
    """The Auto of a number that Flexus works out: a dash for one that isn't one, NaN."""
    return Auto(None if value != value else value, look=bool(look))


#: The key of the one row that the project's design code has.
DESIGN_KEY = "design"


class DesignSpec(TableSpec):
    """The project's design code and what it leaves open, in one row. What EN 1993-1-1 leaves
    open is kept, though not shown, while the code is another."""

    name, title, form_title = "design", "Design", "Design code"
    keeps_hidden = True
    noun = plural = "the design settings"
    hint = ("The design code that the members are checked to. EN 1993-1-1 leaves its partial "
            "factors and two methods open; a National Annex may say which to take.")
    columns = (
        Column("code", "Design code", "choice", "The design code", width=160, align="left",
               labels={"": "None", **{key: code.name for key, code in CODES.items()}}),
        *(Column(key, f"γM{key[-1]}", label=f"γM{key[-1]}", default=value, width=60)
          for key, value in GAMMAS.items()),
        Column("lateral", "Lateral-torsional buckling", "choice",
               "The method for lateral-torsional buckling", labels=LATERAL, width=180,
               align="left"),
        Column("interaction", "Compression with bending", "choice",
               "The method for compression with bending", labels=INTERACTION, width=150,
               align="left"),
    )
    key_column = "id"
    missing = "There is no {} here."

    def _named(self, words):
        return self.noun

    def keys(self, project):
        return [DESIGN_KEY]

    def has(self, project, key):
        return key == DESIGN_KEY

    def row_named(self, project, values):
        return self.noun

    def key_of(self, project, values):
        return DESIGN_KEY

    def form_columns(self, values, project=None):
        en = values["code"] in CODES and CODES[values["code"]].family == "en"
        return self.columns if en else self.columns[:1]

    def row(self, project, key):
        return {"id": key, **{c.key: getattr(project.design, c.key) for c in self.columns}}

    def defaults(self, project):
        return {"id": DESIGN_KEY, **{c.key: getattr(Design(), c.key) for c in self.columns}}

    def update(self, project, key, values):
        project.set_design(Design(**{c.key: values[c.key] for c in self.columns}))
        return key

    def selection(self, project, keys):
        return NOTHING


def _next_name(base, taken):
    """"Combination 1", or the first number that none of the names ``taken`` has."""
    taken = {name.casefold() for name in taken}
    number = 1
    while f"{base} {number}".casefold() in taken:
        number += 1
    return f"{base} {number}"


#: The input tables, in the order of the Tk app's tabs.
SPECS = (NodesSpec(), MembersSpec(), SectionsSpec(), MaterialsSpec(), SupportsSpec(),
         NodeLoadsSpec(), MemberLoadsSpec())
#: Those that say how the loads act together, which are not among them.
LOAD_SPECS = (LoadCasesSpec(), CombinationsSpec())
#: Those that say how the members are designed: the code, and each member's buckling lengths.
DESIGN_SPECS = (DesignSpec(), MemberDesignSpec())


# ---- the edits a person makes ------------------------------------------------------------
# What text typed into a cell or a field reads as when it leaves the value as it was.
_SAME = object()


def _read(column, value, text):
    """What ``text`` typed in place of ``value`` reads as: _SAME if it is the text the editor
    started with, or reads as ``value``. A number typed in place of one that Flexus worked out
    is a person's own, though it be the same one."""
    if isinstance(text, str) and value is not None and text.strip() == column.edit_text(value):
        return _SAME
    if isinstance(value, Auto) and value.refuses and str(text).strip().lower() not in AUTOMATIC:
        raise ValueError(value.refuses)
    new = column.parse(text)
    return _SAME if new == value or (new is None and isinstance(value, Auto)) else new


def copy_text(column, value):
    """The text of a cell as it is copied, which reads as ``value`` where it is pasted: what an
    editor of it starts with, or for a tick box or a value that Flexus works out, what the table
    shows (plan_paste leaves one of those as it is where it is pasted back)."""
    if column.kind == "check" or isinstance(value, Auto):
        return column.show(value)
    return column.edit_text(value)


def export_cell(column, value):
    """The text of a cell in an exported table: numbers in the display unit to 6 significant
    figures, as Results ▸ CSV writes them, a tick box as yes or no, and else what the table
    shows."""
    if isinstance(value, Auto):
        if value.value is None:
            return "" if value.text == Auto.text else value.text
        value = value.value
    if value is None:
        return ""
    if column.kind == "check":
        return "yes" if value else "no"
    if column.kind == "number" or (column.kind == "computed" and column.quantity):
        return f"{column._display(value):.6g}"
    return column.show(value)


def export_texts(spec, project, keys):
    """The table ``spec`` as an export writes it, of the rows ``keys`` (those the table shows,
    its filter applied): (the headings, with their units, the rows as the texts of their
    cells). A row the project no longer has is left out."""
    columns, rows = spec.shown_columns(project), []
    for key in keys:
        try:
            values = spec.row(project, key)
        except KeyError:
            continue
        rows.append([export_cell(c, values[c.key]) for c in columns])
    return [c.heading for c in columns], rows


def form_texts(spec, values, project=None):
    """What the fields of ``spec``'s form show for a row with ``values``: text by column
    key, or True or False in a tick box, for the fields it has in ``project``
    (spec.form_columns). For spec.defaults, this is the form the Tk app starts a new row with,
    and for spec.row, the form it shows a row in."""
    return {c.key: c.field_text(values.get(c.key)) for c in spec.form_columns(values, project)}


def _row(spec, project, key):
    """Row ``key`` of ``spec``'s table in ``project`` (spec.row). If the project has no such
    row, as when a front end's table is a step behind it, raises the ProjectError that the
    project itself would: "Node 9 doesn't exist."."""
    if not spec.has(project, key):
        raise ProjectError(spec.lacks(project, key))
    return spec.row(project, key)


def _form_values(spec, project, texts, start):
    """The values of ``spec``'s form when its fields hold ``texts`` (as form_texts gives
    them) after it showed a row with the values ``start``. Fields are read in order, as the
    Tk forms read them, so the first that can't be read raises its ValueError. A field left
    out of ``texts``, or holding the text it showed, keeps its value, though a required
    field left blank is still refused. A field's value can decide the fields after it, as a
    section's shape decides its sizes, so the fields are asked for again after each one is
    read. A field the form didn't show, as a size of a shape newly chosen, starts blank, as
    the Tk form clears a section's sizes when its shape changes: a circle's diameter d
    isn't a pipe's outer diameter, though both are kept as d. Where a hidden field keeps its
    meaning (TableSpec.keeps_hidden), it keeps its value too."""
    values, read = dict(start), set()
    given = spec.given(texts)  # a catalogue size: its shape and sizes, as if the form had them
    values.update(given)
    columns = shown = spec.form_columns(values, project)
    while column := next((c for c in columns if c.key not in read), None):
        read.add(column.key)
        if column not in shown and not spec.keeps_hidden:
            # By identity, as Columns compare: a pipe's d isn't a circle's.
            values[column.key] = None
        value = values.get(column.key)
        new = _read(column, value, texts.get(column.key, column.edit_text(value)))
        if new is not _SAME:
            values = spec.changed(values, {column.key: new})
            columns = spec.form_columns(values, project)
    return values


def set_cell(spec, project, key, column, text):
    """The edit that types ``text`` into ``column`` of row ``key`` of ``spec``'s table in
    ``project``, or into a tick box True or False; or None if that leaves the cell as it
    was, as the text its editor started with does (Column.edit_text). Raises ValueError,
    which says why, if the column can't read the text, or if the project has no row ``key``
    (ProjectError). The edit writes the row back through the project (spec.update), which
    may refuse it, and returns the row's key afterwards. Text typed into the key column
    gives the row a new key: in a table that has the keys, as Nodes has, the rows keyed by
    them in other tables follow, as in the Tk app's forms, and in any other table, as in
    Supports, the row moves to another node or member (TableSpec.keyed_by)."""
    row = _row(spec, project, key)
    new = _read(column, row[column.key], text)
    if new is _SAME:
        return None

    def change(project):
        return spec.update(project, key, spec.changed(spec.kept(project, key), {column.key: new}))

    after = spec.row_named(project, spec.changed(row, {column.key: new}))
    return Edit(f"Change {spec.named([key], project)}", change, f"Updated {after}.")


def key_after(spec, project, key, column, text):
    """The key that row ``key`` of ``spec``'s table has once ``text`` is typed into its
    ``column``: a new one for a node's number, a section's name or a load's load case, which
    whatever shows the row follows."""
    values = spec.changed(spec.row(project, key), {column.key: column.parse(text)})
    return spec.key_of(project, values)


def add_row(spec, project, texts):
    """The edit that adds a row to ``spec``'s table in ``project`` from its form, whose
    fields hold ``texts`` (as form_texts gives them). A field left out holds what a new row
    starts with (spec.defaults). Raises ValueError for a field that can't be read, as the Tk
    form does; the project checks the rest as the edit is made."""
    values = _form_values(spec, project, texts, spec.defaults(project))
    named = spec.row_named(project, values)
    return Edit(f"Add {named}", lambda project: spec.add(project, values), f"Added {named}.")


def update_row(spec, project, key, texts):
    """The edit that changes row ``key`` of ``spec``'s table in ``project`` to what its form
    holds, read as add_row reads it, a field left out keeping the row's value; or None if
    every field reads as the row's value. A new key renames or moves the row as set_cell's
    does. A section's sizes are blank once its shape changes, unless typed in, as the Tk
    form clears them, so a front end shows them blank too. With no row, ``key`` None,
    raises ValueError with the Tk app's message, and for a row the project doesn't have,
    the project's ProjectError."""
    if key is None:
        raise ValueError("Select a row in the table to change it, or press Add for a new "
                         f"{spec.noun}.")
    row = _row(spec, project, key)
    values = _form_values(spec, project, texts, row)
    if values == row:
        return None
    return Edit(f"Change {spec.named([key], project)}",
                lambda project: spec.update(project, key, values),
                f"Updated {spec.row_named(project, values)}.")


def update_rows(spec, project, keys, texts):
    """The edit that gives each of the rows ``keys`` of ``spec``'s table in ``project`` what
    ``texts`` (as form_texts gives them, though only the fields that change need be there)
    say, as update_row does one row, all of them in one edit; or None if every row reads as it
    is. With one row, it is update_row's. Its label and message count the rows that change:
    "Change 5 members", "Updated 5 members.". The rows are read before anything changes, so a text
    that can't be read raises ValueError, which says why."""
    keys = list(dict.fromkeys(keys))
    if len(keys) == 1:
        return update_row(spec, project, keys[0], texts)
    changes = []
    for key, row in zip(keys, spec.rows(project, keys), strict=True):
        if row is None:
            raise ProjectError(spec.lacks(project, key))
        values = _form_values(spec, project, texts, row)
        if values != row:
            changes.append((key, values))
    if not changes:
        return None
    # Only the rows that change are counted: those that already read as it say nothing.
    count = (spec.named([changes[0][0]], project) if len(changes) == 1
             else spec.counted(len(changes)))
    return Edit(f"Change {count}", lambda project: spec.update_many(project, changes),
                f"Updated {count}.")


def delete_rows(spec, keys, project=None):
    """The edit that deletes the rows ``keys`` of ``spec``'s table at once, and what the
    project deletes with them, such as a node's members: ask spec.delete_question first. Its
    label and message name a few rows by their keys and count more: "Deleted 12 nodes.",
    reading from ``project`` what a key doesn't say (spec.named). With no rows, raises
    ValueError with the Tk app's message."""
    keys = list(dict.fromkeys(keys))  # a row once, however many of its cells are selected
    if not keys:
        raise ValueError("Select a row in the table to delete it.")

    def change(project):
        for key in keys:
            spec.delete(project, key)

    named = spec.named(keys, project)
    delete, deleted = spec.deletes
    return Edit(f"{delete} {named}", change, f"{deleted} {named}.")


def plan_paste(spec, project, keys, cells):
    """The edit that pastes ``cells`` into ``spec``'s table in ``project``, whose rows have
    ``keys`` in the order shown: (row, column, text) for each cell, counted from 0 as shown,
    a row past the last being a new one. Every cell is read before anything changes, so one
    that can't be read refuses the paste, with CellError naming it: "Row 3, Z (m): Z must be
    a number, not 'x'.". Worked-out columns are passed over, which the edit's message says.
    None if the paste leaves every cell as it was. The edit writes the rows in order, each as
    if typed in (apply_paste)."""
    changes, rows, skipped, columns = {}, {}, [], spec.shown_columns(project)
    for r, c, text in cells:
        if r < 0 or c < 0:
            raise ValueError(f"cells are counted from row 0 and column 0, not ({r}, {c})")
        if c >= len(columns):
            raise CellError(f"The pasted cells run past the last column, {columns[-1].heading}.")
        column = columns[c]
        if not column.editable:
            if column.heading not in skipped:
                skipped.append(column.heading)
            continue
        key = keys[r] if r < len(keys) else None
        if key is not None and key not in rows:
            rows[key] = _row(spec, project, key)
        try:
            if key is None:
                new = column.parse(text)
            elif (isinstance(rows[key][column.key], Auto)
                  and text.strip() == column.show(rows[key][column.key])):
                new = _SAME  # copied from here, and worked out still
            else:
                new = _read(column, rows[key][column.key], text)
        except ValueError as exc:
            raise CellError(f"Row {r + 1}, {column.heading}: {exc}") from None
        changes.setdefault(r, {})
        if new is not _SAME:
            changes[r][column.key] = new
    note = ""
    if skipped:
        one = len(skipped) == 1
        worked_out = (f"{listed(skipped)} {'is' if one else 'are'} worked out from the rest of "
                      "the row")
        if not changes:
            raise CellError(f"Nothing was pasted: {worked_out}.")
        note = f" {worked_out}, so {'it was' if one else 'they were'} left out."
    plan = [(r, keys[r] if r < len(keys) else None, changes[r]) for r in sorted(changes)
            if changes[r] or r >= len(keys)]
    if not plan:
        return None
    rows_named = f"{len(plan)} row{'s' if len(plan) > 1 else ''} of {spec.title}"
    return Edit(f"Paste into {rows_named}", lambda project: apply_paste(spec, project, plan),
                f"Pasted into {rows_named}.{note}")


def apply_paste(spec, project, plan):
    """Write the rows of a paste to ``project``: ``plan`` holds (row, key, values) for each,
    in order, where the key is None for a new row, which starts as spec.defaults. Each row
    is written as if typed in, after those before it. Returns (row, key) for each: its key
    afterwards, by which a front end follows a row whose key the paste changed, or finds a
    new one. A row the paste left as it was isn't in the plan, and keeps its key. A row the
    project refuses raises CellError naming it: "Row 3: Node 2 is already at that
    position.". plan_paste's edit runs this in ProjectSession.edit, and then nothing
    changes."""
    written = []
    for r, key, values in plan:
        try:
            if key is None:
                start = spec.changed(spec.defaults(project), values)
                key = spec.add(project, _form_values(spec, project, {}, start))
            else:
                key = spec.update(project, key, spec.changed(spec.kept(project, key), values))
        except ValueError as exc:  # ProjectError is one
            raise CellError(f"Row {r + 1}: {exc}") from None
        written.append((r, key))
    return written


def _numbered(word, items):
    """Items named in a sentence by their numbers, as numbered() names them: "member 3" or
    "members 3, 4 and 7"; or past a few, counted: "12 members"."""
    if len(items) > _MOST_NAMED:
        return f"{len(items)} {word.lower()}s"
    return numbered(word, items)

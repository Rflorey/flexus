"""What the Properties panel is made of, for any front end: a Doc, the panel's head and its sections
of rows (flexus.app.inspector, flexus.app.designdoc).

A Line is one row. Its ``kind`` is how the row is drawn:
  "box"    a label and a box, as the mockups' selects (read-only here): ``values[0]``;
  "boxes"  a label and boxes in a row, for numbers, in the mono font, with ``unit`` after;
  "plain"  a label and a value without a box, the mono font for ``mono``, ``note`` under it;
           ``low`` for one that is no higher than its text and starts where a box would, as the
           DesignPanels board has Used by;
  "case"   a plain row named by a load case, whose name wraps;
  "chip"   a label and a chip, as the mockups' Status, a table's row, with ``note`` beside it;
  "result" a row of the Results table: name, value (``values[0]``), ``unit`` and ``note``
           (after the unit, as "kN · tension"); ``strong`` for the heavier value of a total,
           ``indent`` for a part of the row above;
  "wide"   a "result" row whose name has the wider column the SolidStress mockup's Results
           give it, as Max compression;
  "setting" a row of the Study settings table, its value wrapping as the mockups' do;
  "columns" the names of the columns of an envelope's results, ``values``, in the label font;
  "extremes" a row under them: a name over its ``unit`` and ``note``, and in each column a
           value, the largest and the smallest over the combinations ("–" for none), over the
           combination it is from, a link to its results: ``links`` has its name and its place
           in the envelope for each of ``values``, or None. A row of one value has the last
           column's;
  "hint"   what the links do, small and muted, a little under the table;
  "text"   a paragraph, muted;
  "stale"  the note of results that are out of date: a loop and ``values[0]``, muted;
  "ticks"  a label and tick boxes, each named by ``values`` (editing only);
  "tick"   a label and one tick box, whose words, ``values[0]``, wrap (editing only);
  "pairs"  boxes in a row, for numbers, each after a label of its own (``data``);
  "factor" the factor of the load case ``label`` in a combination: the load case's letter in the
           combinations' sums (``data``) after its name, then a box for a number;
  "words"  a paragraph in the size and colour of the text;
  "note"   a paragraph on the rows it is under, small and muted;
  "study"  the button, ``values[0]``, that adds a study of a combination: ``data`` is its id, and
           whether the button is on;
  "section" the SECTION block of the section ``label``: its drawing from ``data`` (its
           SectionDef, and whether it may be edited), its name, and its rows (label, value,
           unit) in ``values``, with ``note`` under them, then Edit section…;
  "buttons" the New form's Add and Cancel (``values``).
Those of the design data, as the S2 boards draw them (DesignCode, MemberDesign, DesignPanels):
  "part"   the heading of a part of a "parts" section, heavy, and ``note`` after it, muted:
           "About y" · "up and down". The rows down to the next are the part's;
  "length" a length for buckling, and the factor that goes with it, in two boxes: ``label`` and
           ``data`` are their labels, as "Length" and "k", and ``unit`` the length's;
  "doubt"  a paragraph after the warning sign, small;
  "action" words to click, ``values[0]``, small: ``data`` is what a click does, an Action, and
           ``note`` its tip;
  "strength" values on one line, each after its label (``data``), with one ``unit``;
  "heads"  the names of the columns of the rows of strengths, ``values``, over boxes to type them
           in or not (``data``);
  "band"   the strengths of parts of some thickness: ``label`` says which, in the size of the
           text, and ``values`` are fy and fu, with ``unit`` after each. While they are typed
           (``controls``), the thickness is in a box too, the first of ``values``, before its
           unit (``data``), unless ``label`` stands for it;
  "short"  a label with a select beside it, as Loads act at;
  "above"  a select as wide as the section, under its label, if it has one;
  "fixed"  a name and its value at the right, in the mono font;
  "need"   something the checks need: ``label``, ticked if there is enough of it, else with the
           warning sign, then ``values[0]``, words to click for its Action (``data``), if any;
  "foot"   a "note" on all of the section, after its parts.
A Line can be edited (build with ``editable``): its ``controls``, one for each of its values,
say what edits it (flexus.app.editing.Control): its key, what the editor starts with, and
whether the several things selected disagree. A line with none is read-only.
``states`` say of each of ``values`` whether Flexus worked it out (AUTO), and if so whether a
person should look at it (LOOK), or it was typed ("").
A Section is (key, title, lines); ``layout`` is "stack" (the DEFINITION's gap of 8 px between
rows), "spaced" (10 px), "parts" (5 px, and 12 between its parts), "block" or "table";
``qualifier`` the mono text after a table's title (``at``: "Results at λ = 0.90", else "Results
· SLS-1"), or in a "parts" or "spaced" one, the small text at the right of its title; ``edit``
gives the section Edit at its right, as Study settings, and ``summary`` is what it says in a line
while it is folded. ``folds`` puts its chevron at the left of its title, as the MemberDesign board
has it, and ``folded`` says it starts folded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["AUTO", "LOOK", "Action", "Doc", "Line", "Section"]

#: What a Line says of a value that Flexus works out until another is typed, and of one of those
#: that a person should look at.
AUTO, LOOK = "auto", "look"


@dataclass(frozen=True)
class Action:
    """What a click on words in a row does: ``do`` names it, for what (``of``).

    "select" selects ``of``, a selection; "study_lengths" types the lengths of a buckling study
    for what is selected, about the axes ``of``; "generate" opens the dialog that generates
    combinations; "own_strengths" types a material's strengths in place of its grade's,
    "grade_strengths" goes back to those, and "add_band" adds a range of thickness to the ones
    typed (flexus.app.editing.strengths_edit)."""

    do: str
    of: object = None


@dataclass(frozen=True)
class Line:
    kind: str
    label: str = ""
    values: tuple = ()
    unit: str = ""
    note: str = ""
    strong: bool = False
    indent: bool = False
    mono: bool = False
    controls: tuple = ()  # one editing.Control for each of values, or none: read-only
    links: tuple = ()  # for each of values, the (name, place) of the combination it is from
    muted: bool = False  # drawn muted, as the values of results that are out of date are
    data: object = None  # what a "section" block draws, and as the kinds above say
    states: tuple = ()  # for each of values, AUTO, LOOK or "" for one typed; or none
    low: bool = False  # a "plain" row drawn as the kinds above say


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    lines: tuple
    layout: str = "stack"
    qualifier: str = ""
    at: bool = False
    edit: bool = False
    summary: str = ""  # what a folded section says in a line, as the mockups' Study settings
    folds: bool = False
    folded: bool = False


@dataclass(frozen=True)
class Doc:
    """What Properties shows: ``kind`` of what is selected (the key of its sections' folded
    state, as "member"), the head's ``icon``, ``title`` and ``subtitle`` (None while nothing
    is selected, when ``hint`` says how to select something), and the ``sections``. In another
    ``mode`` of the window, as while it shows the buckling lengths, which sections are folded is
    kept apart."""

    kind: str
    icon: str = ""
    title: str = ""
    subtitle: str = ""
    sections: tuple = field(default_factory=tuple)
    hint: bool = False
    mode: str = ""

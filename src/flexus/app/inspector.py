"""What Properties lists of whatever is selected, for any front end: a Doc, which is the panel's
head (icon, title, subtitle) and its sections of rows, as the mockups' Properties draws them
(docs/design/mockups/Main.dc.html, Dynamics.dc.html and Multibody.dc.html).

A member, node, section, material, Self-weight, a study, a result of a study, or several of
these at once each has a DEFINITION (what the person entered, read-only here), RESULTS for the
current study when it has them (at the step the 3D view shows, for a study of modes), and the
current study's settings. A study has its run information too: its status with how long it
took beside it, when it ran, and the analysis's notes. A load case or a combination has what
the S1 boards (LoadCases, Combinations) show of it: its DEFINITION, its factors, its TOTAL LOAD,
which needs no analysis, and for a load case the combinations it is USED IN.

A Line is one row. Its ``kind`` is how the row is drawn:
  "box"    a label and a box, as the mockups' selects (read-only here): ``values[0]``;
  "boxes"  a label and boxes in a row, for numbers, in the mono font, with ``unit`` after;
  "plain"  a label and a value without a box, the mono font for ``mono``, ``note`` under it;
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
A Line can be edited (build with ``editable``): its ``controls``, one for each of its values,
say what edits it (flexus.app.editing.Control): its key, what the editor starts with, and
whether the several things selected disagree. A line with none is read-only.
A Section is (key, title, lines); ``layout`` is "stack" (the DEFINITION's gap of 8 px between
rows) or "table"; ``qualifier`` the mono text after a table's title (``at``: "Results at λ =
0.90", else "Results · SLS-1"); ``edit`` gives the section Edit at its right, as Study settings,
and ``summary`` is what it says in a line while it is folded.

The results of an envelope of load combinations are the largest and the smallest of each value
that the results of one set of loads list, and the combination that each is from.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

import numpy as np

from ..core import combinations, units
from ..core.model.loads import CATEGORIES, KINDS, PSI, PURPOSES
from ..core.model.project import DOF_NAMES, support_type
from ..core.sections import properties as section_properties
from . import browser as listing
from . import diagrams, editing, envelopes, loads, sectioncalc, solids, tables
from . import studies as runs
from . import views as rules
from .results import Extremes

__all__ = ["Doc", "Line", "Section", "build", "build_new", "copy_text", "step_of", "when"]

#: A component of a member's forces: its name, which of its diagram's arrays it is, and the
#: quantity its values are in.
COMPONENTS = (("N", "N", "force"), ("Vy", "Vy", "force"), ("Vz", "Vz", "force"),
              ("T", "T", "moment"), ("My", "My", "moment"), ("Mz", "Mz", "moment"))
#: A value this small next to the largest of its kind is round-off, shown as 0 or left out.
ROUND_OFF = 1e-8
#: Two values are the same if they are apart by no more than this part of them.
TIED = 1e-9
#: How many members a list of them names before "and N more".
NAMED = 6
MINUS = listing.MINUS
#: The columns of an envelope's results, what stands under them, and what stands for a value that
#: there is none of: the smallest of what has no sign, as the peak stress.
COLUMNS, HINT, NONE = ("Largest", "Smallest"), "Click a combination to see its results.", "–"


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
    data: object = None  # what a "section" block draws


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


@dataclass(frozen=True)
class Doc:
    """What Properties shows: ``kind`` of what is selected (the key of its sections' folded
    state, as "member"), the head's ``icon``, ``title`` and ``subtitle`` (None while nothing
    is selected, when ``hint`` says how to select something), and the ``sections``."""

    kind: str
    icon: str = ""
    title: str = ""
    subtitle: str = ""
    sections: tuple = field(default_factory=tuple)
    hint: bool = False


def number(value):
    """A number as units.fmt writes it, with a minus sign rather than a hyphen."""
    return listing.signed(value)


def fmt_display(quantity, value):
    """``value`` of ``quantity`` in display units, written as ``number`` does."""
    return units.fmt_display(quantity, value).replace("-", MINUS)


def length_text(value):
    """A length, in the length unit shown: "36 m", "118.1 ft"."""
    return f"{fmt_display('length', value)} {units.unit('length')}"


def positions(xyz):
    """The coordinates ``xyz`` (m), as texts in the length unit shown."""
    return tuple(fmt_display("length", v) for v in xyz)


#: What was worked out once for the results of one solve: the model-wide scales of its
#: values, the shapes' largest movements, its peaks. Selecting is then not a scan of the
#: whole model each time. Only the latest results are kept.
_memory = {"results": None, "values": {}}


def _once(results, key, compute):
    """``compute()`` for ``key`` of ``results``, the first time only for each results."""
    if _memory["results"] is not results:
        _memory["results"], _memory["values"] = results, {}
    values = _memory["values"]
    if key not in values:
        values[key] = compute()
    return values[key]


def _largest_of(table, columns):
    """The largest absolute value in ``columns`` of the rows of ``table`` ({id: values})."""
    if not table:
        return 0.0
    return float(np.abs(np.array(list(table.values()), dtype=float)[:, columns]).max())


def _scale(results, quantity):
    """The largest value of ``quantity`` in the whole of the static results: "movement" and
    "turn" of the nodes, "force" and "moment" of the reactions."""
    static = results.static
    table, columns = {"movement": (static.displacements, slice(0, 3)),
                       "turn": (static.displacements, slice(3, 6)),
                       "force": (static.reactions, slice(0, 3)),
                       "moment": (static.reactions, slice(3, 6))}[quantity]
    return _once(results, ("scale", quantity), lambda: _largest_of(table, columns))


def when(stamp, now=None):
    """When an analysis started, from ``stamp`` (seconds since the epoch): the time of day
    for today ("14:03:22"), else with the date ("2026-12-14 14:03")."""
    now = time.time() if now is None else now
    then, today = time.localtime(stamp), time.localtime(now)
    if then[:3] == today[:3]:
        return time.strftime("%H:%M:%S", then)
    return time.strftime("%Y-%m-%d %H:%M", then)


def step_of(kind, modes):
    """The mode of the study ``kind`` the 3D view shows or last showed (from 0), if it is a
    study of modes, else None; ``modes`` is {view: mode from 0}, as ViewTab.modes."""
    view = listing.MODE_VIEWS.get(kind)
    return None if view is None else modes.get(view, 0)


# ---- the head ------------------------------------------------------------------------------

def _study_of(sid, studies):
    return next(study for study in studies if study.id == sid)


def _head(selection, project, studies):
    """(icon, title, subtitle) of ``selection``."""
    kind, key = selection
    if kind == "study":
        study = _study_of(key, studies)
        return runs.ICONS[study.kind], study.title, runs.STATE_NAMES[study.state]
    if kind == "result":
        study = _study_of(key[1], studies)
        row = _result_row(key, study.kind)
        return row[1], row[0], f"Result · {study.title}"
    if kind == "many":
        return _many_head(key, project)
    return listing.head_of(selection, project)


def _many_head(items, project):
    kinds = {kind for kind, _ in items}
    if kinds <= {"member"}:
        return "member", f"{listing.counted(len(items), 'member')}", "Selected"
    if kinds <= {"node"}:
        return "pickNode", f"{listing.counted(len(items), 'node')}", "Selected"
    return "geometry", f"{len(items)} items", "Selected"


#: A result row's name and icon, by the kind of its key.
RESULT_NAMES = {"deflected": ("Deflected shape", "deformed"), "stress": ("Stress", "stress")}


def _result_row(key, study):
    """(title, icon) of a result row's key, as the Browser lists it, of a study of kind
    ``study``."""
    kind = key[0]
    if kind == "result":
        return RESULT_NAMES[key[2]]
    if kind == "mode":
        return f"Mode {key[2]}", runs.ICONS[study]
    if kind == "modes":
        return ("Modes" if study == runs.MODAL else "Buckling modes"), runs.ICONS[study]
    return key[2], {"Displacements": "disp", "Member forces": "forces",
                    "Reactions": "reactions"}.get(key[2], "csv")


# ---- the whole -----------------------------------------------------------------------------

def build(selection, project, results, studies, current, modes=None, editable=False,
          pending=None, stale=False, stale_studies=()):
    """The Doc for ``selection`` (flexus.app.browser's Selection, or a study ("study", its id),
    a result row ("result", its key in the Browser) or several, ("many", (selections...)), or
    None for nothing) in ``project``, whose session holds ``results`` (a dict of each study's
    by its id, or None); ``studies`` are flexus.app.studies's of it, ``current`` the id of the
    current one, and ``modes`` the 3D view's mode in each view of shapes ({view: mode from
    0}). Of an envelope that the current study solved, ``results`` may hold in its place those
    of the one of its combinations that is shown (flexus.app.envelopes.results_of).
    With ``editable``, what the spec can change in a part is editable in its DEFINITION
    (flexus.app.editing), with the rows that takes; ``pending`` is the shape a selected
    section is about to change to, whose sizes wait to be typed. With ``stale``, the current
    study's ``results`` are out of date (the session's stale results): the RESULTS say so in a
    note, and their values are muted. ``stale_studies`` are the ids of the studies, in
    ``results``, whose results are out of date in that way: a study selected shows its own
    summary of them so."""
    modes = modes or {}
    results = results or {}
    study = _study_of(current, studies)
    here = results.get(current)
    if selection is None or not listing.exists(selection, project):
        sections = _study_sections(study, project, here, modes, nothing=True)
        return Doc("none", sections=sections, hint=True)
    icon, title, subtitle = _head(selection, project, studies)
    kind, key = selection
    if kind == "study":
        study = _study_of(key, studies)
        sections = _study_sections(study, project, results.get(key), modes)
        if key in stale_studies or (stale and key == current):
            sections = tuple(_stale_results(section) if section.key == "results" else section
                             for section in sections)
        # The study's own: its definition is its run, then its results, then its settings.
        return Doc(kind, icon, title, subtitle, sections)
    if kind in ("load_case", "combination"):
        made = _case_sections if kind == "load_case" else _combination_sections
        return Doc(kind, icon, title, subtitle, made(key, project, editable))
    shown = _results(selection, project, here, study, modes)
    if stale:
        shown = tuple(_stale_results(section) for section in shown)
    sections = (_definition(selection, project, results, editable, pending)
                + _section_block(selection, project, pending, editable) + shown
                + (_settings(project, study.id),))
    return Doc(kind, icon, title, subtitle, tuple(s for s in sections if s is not None))


def _stale_results(section):
    """``section``, a RESULTS section, for results that are out of date: its values muted, and
    a note first that they are from the last run."""
    lines = tuple(replace(line, muted=True) for line in section.lines)
    return replace(section, lines=(Line("stale", "", (runs.STALE_NOTE,)), *lines))


# ---- DEFINITION ----------------------------------------------------------------------------

def _definition(selection, project, results, editable=False, pending=None):
    kind, key = selection
    if editable and kind in ("member", "node", "section", "material", "node_load",
                             "member_load", "many"):
        lines = _editable_lines(selection, project, pending)
    elif kind == "member":
        lines = _member_lines(key, project)
    elif kind == "node":
        lines = _node_lines(key, project)
    elif kind == "section":
        lines = _section_lines(key, project)
    elif kind == "material":
        lines = _material_lines(key, project)
    elif kind == "self_weight":
        lines = _weight_lines(project)
    elif kind == "result":
        lines = _result_lines(key, project, results)
    elif kind in ("node_load", "member_load"):
        lines = _load_lines(selection, project, False)
    else:
        lines = _many_lines(key, project)
    return (Section("definition", "Definition", tuple(lines)),)


#: What the SECTION block says of a general section, which has no drawing.
TYPED = "Typed-in properties"


def _section_block(selection, project, pending=None, editable=False):
    """The SECTION section of a selected member or section, as the Solid board draws it
    under the DEFINITION; none while a section's new shape waits for its sizes. Its data is
    the SectionDef and whether Edit section… is on."""
    kind, key = selection
    if kind == "member":
        name = project.members[key].section
    elif kind == "section" and not (pending and pending != project.sections[key].shape):
        name = key
    else:
        return ()
    section = project.sections.get(name)
    if section is None:
        return ()
    try:
        rows = tuple(sectioncalc.block_rows(section))
    except (KeyError, ValueError):
        return ()  # a section of values the solver would refuse: shown as typed
    note = TYPED if section.shape == "general" else ""
    line = Line("section", name, rows, note=note, data=(section, editable))
    return (Section("section", "Section", (line,), "block"),)


def _ends_text(release):
    return {"none": "none", "start": "start", "end": "end", "both": "both ends"}[release]


def _member_lines(mid, project):
    m = project.members[mid]
    lines = [Line("box", "Section", (m.section,)), Line("box", "Material", (m.material,)),
             Line("plain", "Length", (length_text(project.member_length(mid)),), mono=True),
             Line("box", "Releases", (_ends_text(m.releases),)),
             Line("plain", "Nodes", (f"{m.start} to {m.end}",), mono=True)]
    if m.roll:
        lines.append(Line("plain", "Roll", (f"{number(m.roll)}°",), mono=True))
    return lines + _loads_on("member", mid, project)


def _loads_on(on, key, project):
    """A line for each load on the node or member (``on``) ``key``: named by its load case, if
    the project has several."""
    several = len(project.load_cases) > 1
    label = "Load" if on == "node" else "Line load"
    return [Line("case", project.load_cases[lid].name, (listing.load_text(load),), mono=True)
            if several else Line("plain", label, (listing.load_text(load),), mono=True)
            for lid, load in project.loads_on(on, key).items()]


def _node_lines(nid, project):
    lines = [Line("boxes", "Position", positions(project.nodes[nid]), unit=units.unit("length"))]
    dofs = project.supports.get(nid)
    if dofs is not None:
        lines.append(Line("box", "Support", (support_type(dofs, project.settings.planar),)))
        held = " ".join(d for d in DOF_NAMES if d in dofs) or "nothing"
        lines.append(Line("plain", "Holds", (held,), mono=True))
    lines += _loads_on("node", nid, project)
    users = sorted(mid for mid, m in project.members.items() if nid in (m.start, m.end))
    lines.append(Line("plain", "Members", (_named(users),)))
    return lines


def _named(ids):
    """Ids as "1, 2, 3", or "1, 2, 3, 4, 5, 6 and 4 more"; "none" for no one."""
    if not ids:
        return "none"
    shown = ", ".join(str(i) for i in ids[:NAMED])
    return shown if len(ids) <= NAMED else f"{shown} and {len(ids) - NAMED} more"


def _section_lines(name, project):
    section = project.sections[name]
    users = sorted(project.section_users(name))
    lines = [Line("plain", "Shape", (section.shape,)),
             Line("plain", "Size", (section.size_text(),))]
    lines += _worked_out_lines(section)
    lines += [Line("plain", "Used by", (listing.counted(len(users), "member"),)),
              Line("plain", "Members", (_named(users),))]
    return lines


def _worked_out_lines(section):
    """Where a section's principal axes are at an angle to its own y and z (an angle's), its
    second moments about y and z and how far u is from y: the analysis takes u and v as its
    members' local y and z, and the SECTION block shows Iu and Iv. The rest of its properties
    are in that block."""
    try:
        props = section_properties(section)
    except (KeyError, ValueError):
        return []  # a section of values the solver would refuse: shown as typed
    if not props.alpha:
        return []
    inertia = units.unit("inertia")
    return [Line("plain", "Iy", (fmt_display("inertia", props.Iy),), unit=inertia, mono=True),
            Line("plain", "Iz", (fmt_display("inertia", props.Iz),), unit=inertia, mono=True),
            Line("plain", "Axis u", (f"{number(round(props.alpha, 2))}° from y",), mono=True)]


def _material_lines(name, project):
    material = project.materials[name]
    users = sorted(mid for mid, m in project.members.items() if m.material == name)
    return [Line("plain", "E", (fmt_display("modulus", material.E),),
                 unit=units.unit("modulus"), mono=True),
            Line("plain", "ν", (number(material.nu),), mono=True),
            Line("plain", "Density", (fmt_display("density", material.rho),),
                 unit=units.unit("density"), mono=True),
            Line("plain", "Used by", (listing.counted(len(users), "member"),)),
            Line("plain", "Members", (_named(users),))]


# ---- DEFINITION, editable -------------------------------------------------------------------

def _ctl(project, selection, *keys):
    """The controls for the fields ``keys`` of what ``selection`` stands for."""
    return tuple(editing.control(project, selection, key) for key in keys)


def _choice(project, selection, label, key, shown):
    """A box with a drop-down, the field ``key`` of the selection: ``shown`` is what the box
    says, or nothing for several things that disagree."""
    (control,) = _ctl(project, selection, key)
    return Line("box", label, ("" if control.mixed else shown,), controls=(control,))


def _numbers(project, selection, label, keys, shown, unit="", mono=True):
    """Boxes to type numbers in: the fields ``keys``, ``shown`` their values as the boxes
    say them, or nothing where the several things selected disagree."""
    controls = _ctl(project, selection, *keys)
    values = tuple("" if c.mixed else text for c, text in zip(controls, shown, strict=True))
    return Line("boxes", label, values, unit=unit, controls=controls)


def _ticks(project, selection, label, keys, captions):
    return Line("ticks", label, tuple(captions), controls=_ctl(project, selection, *keys))


def _editable_lines(selection, project, pending=None):
    kind, key = selection
    if kind == "member":
        return _member_edit_lines(key, project)
    if kind == "node":
        return _node_edit_lines(key, project)
    if kind == "section":
        return _section_edit_lines(key, project, pending)
    if kind == "material":
        return _material_edit_lines(key, project)
    if kind == "many":
        return _many_edit_lines(key, project)
    return _load_lines(selection, project, True)


def _member_edit_lines(mid, project):
    selection = ("member", mid)
    m = project.members[mid]
    lines = [_choice(project, selection, "Section", "members.section", m.section),
             _choice(project, selection, "Material", "members.material", m.material),
             Line("plain", "Length", (length_text(project.member_length(mid)),), mono=True),
             _choice(project, selection, "Releases", "members.releases", _ends_text(m.releases)),
             _numbers(project, selection, "Nodes", ("members.start", "members.end"),
                      (str(m.start), str(m.end))),
             _numbers(project, selection, "Roll", ("members.roll",), (number(m.roll),), "°"),
             _ticks(project, selection, "Shear", ("members.shear",), ("Shear deformation",))]
    return lines + _loads_on("member", mid, project)


def _node_edit_lines(nid, project):
    selection = ("node", nid)
    lines = [_numbers(project, selection, "Position", ("nodes.x", "nodes.y", "nodes.z"),
                      positions(project.nodes[nid]), units.unit("length"))]
    dofs = project.supports.get(nid)
    if dofs is not None:
        lines.append(_choice(project, selection, "Support", "supports.type",
                             support_type(dofs, project.settings.planar)))
        lines.append(_ticks(project, selection, "Holds", tuple(f"supports.{d}" for d in DOF_NAMES),
                            DOF_NAMES))
    lines += _loads_on("node", nid, project)
    users = sorted(mid for mid, m in project.members.items() if nid in (m.start, m.end))
    lines.append(Line("plain", "Members", (_named(users),)))
    return lines


def _pending_section_lines(name, project, pending):
    """A section about to change to the shape ``pending``: its shape box says so, with the
    sizes of that shape empty, to be typed, and no worked-out rows, which would be the old
    shape's."""
    choices = tuple((text, read) for read, text in tables.SHAPE_TEXT.items())
    shape = editing.Control("sections.shape", tables.SHAPE_TEXT[pending], "choice", choices)
    users = sorted(project.section_users(name))
    lines = [Line("box", "Name", (name,),
                  controls=_ctl(project, ("section", name), "sections.name")),
             Line("box", "Shape", (shape.text,), controls=(shape,))]
    for key, label, unit, _required in editing.shape_sizes(pending):
        lines.append(Line("boxes", label, ("",), unit=unit,
                          controls=(editing.Control(f"sections.{key}", "", "number"),)))
    lines += [Line("text", "", (PENDING_SHAPE,)),
              Line("plain", "Used by", (listing.counted(len(users), "member"),)),
              Line("plain", "Members", (_named(users),))]
    return lines


#: What Properties says while a section's new shape waits for its sizes.
PENDING_SHAPE = "Type the sizes of the new shape to change it. Esc goes back."


def _section_edit_lines(name, project, pending=None):
    selection = ("section", name)
    section = project.sections[name]
    if pending and pending != section.shape:
        return _pending_section_lines(name, project, pending)
    spec = editing.SPECS["sections"]
    users = sorted(project.section_users(name))
    lines = [Line("box", "Name", (name,), controls=_ctl(project, selection, "sections.name")),
             _choice(project, selection, "Shape", "sections.shape",
                     tables.SHAPE_TEXT[section.shape])]
    row = spec.row(project, name)
    if section.size:
        lines.append(Line("plain", "Size", (section.size,)))
    for column in spec.size_columns(row):
        value = row.get(column.key)
        if column.kind == "outline":  # its corners aren't typed in a box
            lines.append(Line("plain", "Outline", (column.show(value),)))
            continue
        shown = "" if value is None else number(units.to_display(column.quantity, value)
                                                if column.quantity else value)
        lines.append(_numbers(project, selection, editing.size_label(section.shape, column.key),
                              (f"sections.{column.key}",),
                              (shown,), column.field_unit))
    if section.shape != "general":
        lines += _worked_out_lines(section)
    lines += [Line("plain", "Used by", (listing.counted(len(users), "member"),)),
              Line("plain", "Members", (_named(users),))]
    return lines


def _material_edit_lines(name, project):
    selection = ("material", name)
    material = project.materials[name]
    users = sorted(mid for mid, m in project.members.items() if m.material == name)
    return [Line("box", "Name", (name,), controls=_ctl(project, selection, "materials.name")),
            _numbers(project, selection, "E", ("materials.E",),
                     (fmt_display("modulus", material.E),), units.unit("modulus")),
            _numbers(project, selection, "ν", ("materials.nu",), (number(material.nu),)),
            _numbers(project, selection, "Density", ("materials.rho",),
                     (fmt_display("density", material.rho),),
                     units.unit("density")),
            Line("box", editing.SPECS["materials"].preset_label, (editing.PRESET_PROMPT,),
                 controls=_ctl(project, selection, "materials.preset")),
            Line("plain", "Used by", (listing.counted(len(users), "member"),)),
            Line("plain", "Members", (_named(users),))]


def _load_lines(selection, project, editable):
    """A load, after the load case it is in, if the project has several."""
    kind, (lid, key) = selection
    ctl = (lambda *keys: _ctl(project, selection, *keys)) if editable else (lambda *keys: ())
    case = project.load_cases[lid]
    if len(project.load_cases) > 1:
        lines = [Line("box", "Load case", (case.name,), controls=ctl(f"{kind}s.case"))]
    else:
        lines = []
    if kind == "node_load":
        load = case.node_loads[key]
        forces = tuple(number(units.to_display("force", getattr(load, a))) for a in
                       ("fx", "fy", "fz"))
        moments = tuple(number(units.to_display("moment", getattr(load, a))) for a in
                        ("mx", "my", "mz"))
        lines.append(Line("plain", "Load", (listing.load_text(load),), mono=True))
        for label, keys, shown, unit in (
                ("Force", ("fx", "fy", "fz"), forces, units.unit("force")),
                ("Moment", ("mx", "my", "mz"), moments, units.unit("moment"))):
            controls = ctl(*(f"node_loads.{k}" for k in keys))
            lines.append(Line("boxes", label, shown, unit=unit, controls=controls))
        return lines
    load = case.member_loads[key]
    shown = tuple(number(units.to_display("line_load", getattr(load, a))) for a in
                  ("wx", "wy", "wz"))
    controls = ctl(*(f"member_loads.{k}" for k in ("wx", "wy", "wz")))
    axes_control = ctl("member_loads.axes")
    axes = tables.AXES_TEXT[load.axes]
    return [*lines, Line("plain", "Line load", (listing.load_text(load),), mono=True),
            Line("boxes", "Load", shown, unit=units.unit("line_load"), controls=controls),
            Line("box", "Axes", (axes,), controls=axes_control)]


def _many_edit_lines(items, project):
    selection = ("many", items)
    lines = _many_lines(items, project)
    kinds = {kind for kind, _ in items}
    if kinds == {"node"}:
        first = project.nodes[items[0][1]]
        lines.append(_numbers(project, selection, "Position", ("nodes.x", "nodes.y", "nodes.z"),
                              positions(first), units.unit("length")))
    elif kinds == {"member"}:
        m = project.members[items[0][1]]
        lines += [_choice(project, selection, "Section", "members.section", m.section),
                  _choice(project, selection, "Material", "members.material", m.material),
                  _choice(project, selection, "Releases", "members.releases",
                          _ends_text(m.releases)),
                  _numbers(project, selection, "Roll", ("members.roll",), (number(m.roll),),
                           "°"),
                  _ticks(project, selection, "Shear", ("members.shear",),
                         ("Shear deformation",))]
    return lines


# ---- a load case, a combination -------------------------------------------------------------

#: The types of load case whose psi factors the combinations of EN 1990 go by: those it gives
#: some, and rain, whose are typed. It takes the dead load and an earthquake whole.
WITH_PSI = {*CATEGORIES, *PSI, "rain"}
#: What a load case's tick for the members' own weight says.
OWN_WEIGHT = "Include the members' own weight"
#: The command that adds a study of a load case or a combination, here and in the Browser.
STUDY_OF_IT = "Add a study of it"


def _case_sections(lid, project, editable):
    """The sections of the load case ``lid``."""
    case, spec = project.load_cases[lid], editing.SPECS["load_cases"]

    def ctl(*keys):
        return _ctl(project, ("load_case", lid), *(f"load_cases.{k}" for k in keys)
                    ) if editable else ()

    lines = [Line("box", "Name", (case.name,), controls=ctl("name")),
             Line("box", "Type", (KINDS[case.kind].name,), controls=ctl("type"))]
    if case.kind in CATEGORIES:
        words = spec.column("category").show(case.category)
        lines.append(Line("box", "Category", (words,), controls=ctl("category")))
    lines.append(Line("tick", "Own weight", (OWN_WEIGHT,),
                      controls=ctl("self_weight")) if editable else
                 Line("plain", "Own weight", ("Included" if case.self_weight else
                                              "Not included",)))
    sections = [Section("definition", "Definition", tuple(lines)),
                _total_section(project, {lid: 1.0})]
    if case.kind in WITH_PSI and (project.generated_with is None
                                  or project.generated_with.european):
        shown = tuple("" if v is None else number(v) for v in case.psi_factors or (None,) * 3)
        sections.append(Section("psi", "EN 1990 factors", (
            Line("pairs", "", shown, data=tuple(spec.column(key).label for key in spec.psi),
                 controls=ctl(*spec.psi)),
            Line("note", "", (_psi_note(case),)))))
    sections.append(Section("used", "Used in", (
        Line("words", "", (loads.used_in(project, lid),)),)))
    return tuple(sections)


def _psi_note(case):
    """Whose the psi factors of a load case are, and how to have others."""
    if case.recommended_psi is None:
        none = f"EN 1990 gives {KINDS[case.kind].word} no ψ factors"
        return (f"{none}. Type those of your National Annex." if case.psi is None
                else f"Typed values: {none}.")
    if case.psi is None:
        return "Recommended values. Change them if your National Annex differs."
    return "Typed values. Clear a box to go back to the recommended one."


def _combination_sections(cid, project, editable):
    """The sections of the combination ``cid``."""
    c, cases, spec = (project.combinations[cid], project.load_cases,
                      editing.SPECS["combinations"])

    def ctl(key):
        return _ctl(project, ("combination", cid), f"combinations.{key}") if editable else ()

    letters = combinations.letters(cases, project.combinations.values())
    factors = []
    for lid, case in cases.items():
        key = spec.factor_key(lid)
        shown = spec.column(key, project).show(c.factors.get(lid, 0.0)).replace("-", MINUS)
        factors.append(Line("factor", case.name, (shown,), data=letters[lid], controls=ctl(key)))
    if c.generated:
        factors.append(Line("note", "", (loads.source_of(c, cases),)))
    return (Section("definition", "Definition", (
                Line("box", "Name", (c.name,), controls=ctl("name")),
                Line("box", "For", (PURPOSES[c.purpose],), controls=ctl("purpose")))),
            Section("factors", "Factors", tuple(factors)),
            _total_section(project, c.factors, Line("study", "", (STUDY_OF_IT,),
                                                    data=(cid, editable))))


def _total_section(project, factors, *after):
    """TOTAL LOAD: the force of the load cases in ``factors``, each times its factor, and the
    lines ``after`` it."""
    try:
        total = units.to_display("force", loads.total_load(project, factors))
    except (KeyError, ValueError):
        total = ()  # a section of values the solver would refuse, which weighs nothing known
    unit = units.unit("force")
    return Section("total", "Total load", (
        *(Line("result", name, (diagrams.signed(value),), unit)
          for name, value in zip(("Fx", "Fy", "Fz"), total, strict=False)), *after), "table")


# ---- a New form ----------------------------------------------------------------------------

#: The icon of each kind of part a New form adds.
FORM_ICONS = {"node": "pickNode", "member": "member", "section": "section",
              "material": "material", "support": "support", "load_case": "load",
              "node_load": "load", "member_load": "crowd", "combination": "combo"}
FORM_SUBTITLES = {"node": "Add a joint to the frame", "member": "Add a beam between two nodes",
                  "section": "Add a cross-section", "material": "Add a material",
                  "support": "Hold a node in place", "load_case": "Loads that act together",
                  "node_load": "Load a node", "member_load": "Load a member along its length",
                  "combination": "Load cases, each times a factor"}


def build_new(form, project):
    """The Doc of the New form ``form`` (flexus.app.editing.NewForm): its fields as editable
    rows, filled in as the form says, a combination's factors in a section of their own, then
    Add and Cancel."""
    kind = form.kind
    lines, factors = [], []
    letters = {editing.SPECS["combinations"].factor_key(lid): letter for lid, letter in
               combinations.letters(project.load_cases, project.combinations.values()).items()}
    for row in editing.form_rows(form, project):
        controls = tuple(editing.form_control(project, form, key) for key in row.keys)
        shown = tuple(control.text for control in controls)
        if row.kind == "ticks":
            captions = row.keys if kind == "support" else ("Shear deformation",)
            lines.append(Line("ticks", row.label, captions, controls=controls))
        elif row.kind == "tick":
            lines.append(Line("tick", row.label, (OWN_WEIGHT,), controls=controls))
        elif row.kind == "box":
            lines.append(Line("box", row.label, shown, controls=controls))
        elif row.kind == "factor":
            factors.append(Line("factor", row.label, shown, data=letters[row.keys[0]],
                                controls=controls))
        else:
            lines.append(Line("boxes", row.label, shown, unit=row.unit, controls=controls))
    buttons = Line("buttons", "", ("Add", "Cancel"))
    if factors:
        sections = (Section("definition", "Definition", tuple(lines)),
                    Section("factors", "Factors", (*factors, buttons)))
    else:
        sections = (Section("definition", "Definition", (*lines, buttons)),)
    return Doc(f"new:{kind}", FORM_ICONS[kind], form.title, FORM_SUBTITLES[kind], sections)


def _weight_lines(project):
    return [Line("plain", "Direction", ("−Z (down)",), mono=True),
            Line("plain", "Gravity", (number(units.GRAVITY),), unit="m/s²", mono=True),
            Line("plain", "Acts on", (listing.counted(len(project.members), "member"),)),
            Line("plain", "Set by", ("Self-weight, on the Loads tab",))]


def _result_lines(key, project, results):
    study = project.studies[key[1]].kind
    results = results.get(key[1])
    lines = [Line("plain", "Study", (runs.TYPES[study],))]
    kind = key[0]
    if kind == "mode":
        values = _mode_values(study, results)
        if values is not None and key[2] <= len(values):
            lines.append(Line("plain", "Frequency" if study == runs.MODAL else "Load factor",
                              (number(values[key[2] - 1]),),
                              unit="Hz" if study == runs.MODAL else "", mono=True))
    elif kind == "result":
        lines.append(Line("plain", "Shows", (
            "the shape the loads bend the model into" if key[2] == "deflected"
            else "the stress along each member",)))
    elif kind in ("table", "modes"):
        lines.append(Line("plain", "Shows", (_table_note(key),)))
    return lines


def _table_note(key):
    return {"Displacements": "how far each node moves and turns",
            "Member forces": "the forces along each member",
            "Reactions": "what the supports hold the frame with",
            "Natural frequencies": "each mode's frequency, period and ω",
            "Buckling": "the load factors"}.get(key[2] if key[0] == "table" else "",
                                                "the study's modes")


def _mode_values(study, results):
    if results is None or not results.has(study):
        return None
    return [float(v) for v in (results.modal.frequencies if study == runs.MODAL
                               else rules.buckling_factors(results))]


def _many_lines(items, project):
    members = sorted(key for kind, key in items if kind == "member")
    nodes = sorted(key for kind, key in items if kind == "node")
    lines = []
    if members:
        lines.append(Line("plain", "Members", (_named(members),)))
        lines.append(Line("plain", "Total length", (
            length_text(sum(project.member_length(m) for m in members)),), mono=True))
        for label, attribute in (("Sections", "section"), ("Materials", "material")):
            names = sorted({getattr(project.members[m], attribute) for m in members})
            lines.append(Line("plain", label, (", ".join(names),)))
        released = sum(1 for m in members if project.members[m].releases != "none")
        lines.append(Line("plain", "Released", (listing.counted(released, "member"),)))
    if nodes:
        lines.append(Line("plain", "Nodes", (_named(nodes),)))
        held = sum(1 for n in nodes if n in project.supports)
        lines.append(Line("plain", "Supported", (listing.counted(held, "node"),)))
    return lines


# ---- RESULTS -------------------------------------------------------------------------------

def _results(selection, project, results, study, modes):
    """The RESULTS section of ``selection`` for the current ``study``, or () if the study has
    none for it."""
    current = study.kind
    if results is None or not results.has(current):
        return ()
    if selection[0] not in ("node", "member", "many"):
        return ()  # a section, a material or Self-weight has no results of its own
    loads = rules.loads_of(project, project.studies[study.id], results)
    if current == runs.STATIC:
        lines = (_envelope_lines(selection, project, results, loads)
                 if rules.is_envelope(results) else _static_lines(selection, project, results))
        qualifier = _qualifier(current, loads)
        at = False
    else:
        values = _mode_values(current, results)
        if not values:
            return ()
        step = min(max(step_of(current, modes) or 0, 0), len(values) - 1)
        word = "mode" if current == runs.MODAL else "buckling mode"
        qualifier, governs = f"{word} {step + 1}", ""
        if rules.is_envelope(results):  # its shapes are those of the combination that governs
            place, governs = rules.governing(results, rules.BUCKLING)
            results = envelopes.results_of(results, place)
        elif current == runs.BUCKLING and loads.shown != rules.LOAD_CASE:
            qualifier += f" · {loads.shown}"
        lines = _shape_lines(selection, project, results, current, step)
        at = True
        lines = [Line("result", "Frequency" if current == runs.MODAL else "Load factor",
                      (number(values[step]),), "Hz" if current == runs.MODAL else "", governs,
                      strong=True)] + lines
    if not lines:
        return ()
    return (Section("results", "Results at" if at else "Results", tuple(lines), "table",
                    qualifier, at),)


def _qualifier(kind, loads):
    """What the title of a study's RESULTS says after it: the ``loads`` that they are of, or
    where all the load cases act together, the kind of study."""
    if kind == runs.MODAL or loads.shown == rules.LOAD_CASE:
        return runs.TYPES[kind]
    return loads.shown


def _force(value):
    return units.to_display("force", value)


def _static_lines(selection, project, results):
    static = results.static
    kind, key = selection
    if kind == "member":
        member = project.members.get(key)
        section = project.sections.get(member.section) if member is not None else None
        principal = section is not None and section.principal_angle != 0.0
        return _member_force_lines(key, static, principal)
    if kind == "node":
        return _node_result_lines(key, project, results)
    if kind == "many":
        return _many_static_lines(key, static)
    return []


def _clean(values, reference):
    """``values`` with round-off next to ``reference`` made 0."""
    values = np.asarray(values, dtype=float)
    return np.where(np.abs(values) < ROUND_OFF * reference, 0.0, values)


#: The names of a member's forces about its section's principal axes u and v, where they are
#: at an angle to the section's own y and z (as an angle's are): the member's local y and z.
PRINCIPAL_NAMES = {"Vy": "Vu", "Vz": "Vv", "My": "Mu", "Mz": "Mv"}


def _member_force_lines(mid, static, principal=False):
    """A member's forces, each as the diagrams show them (flexus.app.diagrams): with a plus sign
    where positive, and a moment sagging positive. With ``principal``, the member's section
    has its principal axes at an angle, which the analysis takes as local y and z: the
    forces along and about them are named u and v (PRINCIPAL_NAMES)."""
    diagram = static.diagrams.get(mid)
    if diagram is None:
        return []
    x = np.asarray(diagram["x"], dtype=float)
    reference = {quantity: max(float(np.abs(diagram[name]).max())
                               for name, key, q in COMPONENTS if q == quantity)
                 for quantity in ("force", "moment")}
    lines = []
    forces = {force.key: force for force in diagrams.FORCES}
    for name, key, quantity in COMPONENTS:
        raw = np.asarray(diagram[key], dtype=float)
        if not reference[quantity] or np.abs(raw).max() < ROUND_OFF * reference[quantity]:
            continue
        if principal:
            name = PRINCIPAL_NAMES.get(name, name)
        # As the 3D view's diagrams and labels show it: sagging positive (diagrams.shown).
        values = diagrams.shown(forces[key], _clean(raw, reference[quantity]))
        unit = units.unit(quantity)
        signed = diagrams.signed
        low, high = float(values.min()), float(values.max())
        if high - low <= 1e-6 * max(abs(low), abs(high)):  # the same all along it
            note = ""
            if name == "N":
                note = "tension" if values[0] > 0 else "compression"
            lines.append(Line("result", name, (signed(values[0]),), unit, note))
            continue
        lines.append(Line("result", f"{name} end i", (signed(values[0]),), unit))
        at = diagrams.interior_peak(values)
        if at is not None:
            lines.append(Line("result", f"{name} peak", (signed(values[at]),), unit,
                              f"x {units.to_display('length', x[at]):.2f} {units.unit('length')}"))
        lines.append(Line("result", f"{name} end j", (signed(values[-1]),), unit))
    peaks = static.peak_stress.get(mid)
    if peaks is not None:
        lines.append(Line("result", "Peak stress",
                          (fmt_display("stress", float(np.max(peaks))),), units.unit("stress"),
                          strong=True))
    return lines


def _components(names, values, unit, indent=True):
    return [Line("result", name, (number(value),), unit, indent=indent)
            for name, value in zip(names, values, strict=True)]


def _node_result_lines(nid, project, results):
    static = results.static
    lines = []
    if nid in static.displacements:
        both = np.asarray(static.displacements[nid], dtype=float)
        move = _clean(both[:3], _scale(results, "movement"))
        movement = units.to_display("disp", move)
        lines.append(Line("result", "Movement", (number(np.linalg.norm(movement)),),
                          units.unit("disp"),
                          strong=True))
        if movement.any():  # a support's, held exactly, has none to list
            lines += _components(("ux", "uy", "uz"), movement, units.unit("disp"))
        turn = units.to_display("rotation", _clean(both[3:], _scale(results, "turn")))
        if turn.any():
            lines.append(Line("result", "Rotation", (number(np.linalg.norm(turn)),),
                              units.unit("rotation"), strong=True))
            lines += _components(("rx", "ry", "rz"), turn, units.unit("rotation"))
    if nid in static.reactions:
        reaction = np.asarray(static.reactions[nid], dtype=float)
        force = _force(_clean(reaction[:3], _scale(results, "force")))
        lines.append(Line("result", "Reaction", (number(np.linalg.norm(force)),),
                          units.unit("force"),
                          strong=True))
        lines += _components(("Fx", "Fy", "Fz"), force, units.unit("force"))
        lines += _moment_lines(nid, project, reaction[3:], _scale(results, "moment"))
    return lines


def _moment_lines(nid, project, moment, scale):
    """The moment rows of a support's reaction: those of the turns it holds, 0 or not; a
    support that holds no turn carries no moment."""
    held = project.supports.get(nid, ())
    which = [i for i, name in enumerate(("rx", "ry", "rz")) if name in held]
    if not which:
        return []
    values = units.to_display("moment", _clean(moment, scale))
    return _components([("Mx", "My", "Mz")[i] for i in which], values[which], units.unit("moment"))


def _many_static_lines(items, static):
    lines = []
    members = [key for kind, key in items if kind == "member" and key in static.diagrams]
    nodes = [key for kind, key in items if kind == "node" and key in static.displacements]
    if members:
        for name, key, quantity in COMPONENTS:
            peak = max(float(np.abs(static.diagrams[m][key]).max()) for m in members)
            floor = ROUND_OFF * max(float(np.abs(static.diagrams[m][k]).max())
                                    for m in members for n, k, q in COMPONENTS if q == quantity)
            if peak > floor:
                lines.append(Line("result", f"|{name}| max",
                                  (fmt_display(quantity, peak),), units.unit(quantity)))
        stresses = [float(np.max(static.peak_stress[m])) for m in members
                    if static.peak_stress.get(m) is not None]
        if stresses:
            lines.append(Line("result", "Peak stress",
                              (fmt_display("stress", max(stresses)),), units.unit("stress"),
                              strong=True))
    if nodes:
        largest = max(float(np.linalg.norm(static.displacements[n][:3])) for n in nodes)
        lines.append(Line("result", "Largest movement", (fmt_display("disp", largest),),
                          units.unit("disp"), strong=True))
    return lines


# ---- an envelope's results ---------------------------------------------------------------------

def _envelope_lines(selection, project, results, loads):
    """What an envelope's results say of ``selection``: the largest and the smallest, over the
    combinations that ``loads`` names, of what _static_lines lists of one set of loads. What is
    0 in every combination is left out."""
    kind, key = selection
    where = _places(results)[1]
    items = key if kind == "many" else [selection]
    members = [k for what, k in items if what == "member" and k in results.envelope.members]
    nodes = [k for what, k in items if what == "node" and k in where]
    lines = []
    if members:
        section = project.sections.get(project.members[members[0]].section)
        lines += _member_extremes(members, results.envelope, loads, kind == "member"
                                  and section is not None and section.principal_angle != 0.0)
    if nodes:
        lines += (_node_extremes(key, results, loads) if kind == "node"
                  else _furthest(nodes, results, loads))
    if not lines:
        return [Line("text", "", (diagrams.ZERO_IN_ALL + ".",))] if members or nodes else []
    return [Line("columns", "", COLUMNS), *lines, Line("hint", "", (HINT,))]


def _places(results):
    """Where in the arrays of an envelope's ``results`` each node is, by its id: among the
    analysis nodes, the project's nodes and the supports."""
    return _once(results, "places", lambda: tuple(
        {nid: k for k, nid in enumerate(ids)} for ids in (
            results.envelope.cases.node_ids, results.mesh.nodes, results.mesh.supports)))


def _link(place, loads):
    return loads.combinations[int(place)], int(place)


def _extremes(name, quantity, found, loads, write=number, **how):
    """The row for ``found``, the Extremes of one value of ``quantity``, in display units."""
    values = tuple(write(0.0 if abs(v) <= found.slack else float(v))
                   for v in (found.high, found.low))
    return Line("extremes", name, values, units.unit(quantity),
                links=(_link(found.high_by, loads), _link(found.low_by, loads)), **how)


def _largest(name, quantity, value, place, loads, **how):
    """The row for a size, which has no sign and so no smallest: its largest, ``value`` (SI), in
    the combination at ``place``."""
    return Line("extremes", name, (fmt_display(quantity, value), NONE), units.unit(quantity),
                links=(_link(place, loads), None), **how)


def _member_extremes(members, envelope, loads, principal=False):
    """The forces in ``members``, each as the diagrams show it (_member_force_lines), and their
    peak stress: along the one, or over all of several."""
    rows = [envelope.members[mid] for mid in members]
    lines = []
    for name, key, quantity in COMPONENTS:
        along = envelope.forces[key].at(rows)
        if along.idle.all():
            continue
        if principal:
            name = PRINCIPAL_NAMES.get(name, name)
        found = diagrams.shown_extremes(diagrams.force_named(key), along.overall().overall())
        lines.append(_extremes(name, quantity, found, loads, diagrams.signed))
    peaks = envelope.peak_stress[rows]
    highest = 0.0 if np.isnan(peaks).all() else np.nanmax(peaks)
    if highest > envelope.stress.slack:
        place = envelope.peak_stress_by[rows][peaks >= highest * (1 - TIED)][0]
        lines.append(_largest("Peak stress", "stress", highest, place, loads))
    return lines


def _node_extremes(nid, results, loads):
    """How the node moves and turns, and a support's reaction, as _node_result_lines has them."""
    envelope = results.envelope
    every, analysed, held = _places(results)

    def each(values):
        """The node's 6 of ``values`` in each combination."""
        return values.reshape(len(every), 6, -1)[every[nid]] @ envelope.factors

    moves, moved = each(envelope.cases.u), envelope.displacements.at(analysed[nid])
    lines = [*_three("Movement", ("ux", "uy", "uz"), "disp", 0, moves, moved, loads),
             *_three("Rotation", ("rx", "ry", "rz"), "rotation", 3, moves, moved, loads)]
    if nid in held:
        push, pushed = each(envelope.cases.reactions), envelope.reactions.at(held[nid])
        lines += [*_three("Reaction", ("Fx", "Fy", "Fz"), "force", 0, push, pushed, loads),
                  *_three("", ("Mx", "My", "Mz"), "moment", 3, push, pushed, loads)]
    return lines


def _three(name, parts, quantity, first, values, extremes, loads):
    """The rows for three of a node's 6 values, from the ``first``: the size of the three
    together, called ``name`` if it has one, of the ``values`` in each combination; then each of
    the ``parts``, of the ``extremes`` over them."""
    lines = []
    for k, part in enumerate(parts, first):
        high, low, slack = (units.to_display(quantity, v[k])
                            for v in (extremes.high, extremes.low, extremes.slack))
        found = Extremes(high, low, extremes.high_by[k], extremes.low_by[k], slack)
        if not found.idle:
            lines.append(_extremes(part, quantity, found, loads, indent=True))
    if lines and name:
        size = Extremes.over(np.linalg.norm(values[first:first + 3], axis=0),
                             extremes.slack[first])
        lines.insert(0, _largest(name, quantity, size.high, size.high_by, loads, strong=True))
    return lines


def _furthest(nodes, results, loads):
    """The row for how far any of ``nodes`` moves in any combination."""
    envelope, every = results.envelope, _places(results)[0]
    moves = envelope.cases.u.reshape(len(every), 6, -1)[[every[nid] for nid in nodes], :3]
    size = Extremes.over(np.linalg.norm(moves @ envelope.factors, axis=1).max(axis=0),
                         envelope.displacements.slack[0])
    return [] if size.idle else [_largest("Movement", "disp", size.high, size.high_by, loads,
                                          strong=True)]


def _envelope_summary(results, loads):
    """How far an envelope's results move at most and their highest stress, or the lowest load
    factor of a buckling study's, each with the combination that it is from."""
    if results.buckling_envelope is not None:
        lines = [Line("extremes", "Lowest load factor",
                      (number(rules.buckling_factors(results)[0]),),
                      links=(_link(results.buckling_envelope.governing, loads),))]
    else:
        where, move, place = results.envelope.peak_movement()
        lines = [Line("extremes", "Largest movement", (fmt_display("disp", move),),
                      units.unit("disp"), f"at {results.mesh.describe(where)}",
                      links=(_link(place, loads),))]
        peak = _once(results, "peak_stress", results.envelope.peak_stress_member)
        if peak:
            lines.append(Line("extremes", "Highest stress", (fmt_display("stress", peak[1]),),
                              units.unit("stress"), f"member {peak[0]}",
                              links=(_link(peak[2], loads),)))
    return [*lines, Line("hint", "", (HINT,))]


# ---- a shape -----------------------------------------------------------------------------------

def _shape_largest(results, current, step):
    """The largest movement of any node in mode ``step`` of the current study's shapes, or 1 where
    none moves: in one that only turns the members about their own axes, or bends one between
    two nodes that stand still, what the nodes move by is rounding."""
    part = getattr(results, current)

    def largest():
        shape = part.shapes[step]
        move = max(float(np.linalg.norm(v[:3])) for v in shape.values())
        turns = [np.abs(v[3:]).max() for v in shape.values()]
        turns += [np.abs(v).max() for v in part.ends_in(step).values()]
        return move if move > 1e-9 * float(max(turns)) else 1.0
    return _once(results, ("largest", current, step), largest)


def _shape_lines(selection, project, results, current, step):
    """A node's or member's movement in the mode or buckling shape ``step``, relative to the
    largest in the shape (a shape's size is arbitrary)."""
    shape = getattr(results, current).shapes[step]
    largest = _shape_largest(results, current, step)
    kind, key = selection

    def relative(nid):
        if nid not in shape:
            return None
        return _clean(np.asarray(shape[nid][:3], dtype=float) / largest, 1.0)

    if kind == "node":
        move = relative(key)
        if move is None:
            return []
        return [Line("result", "Relative movement", (number(np.linalg.norm(move)),),
                     strong=True)] + [Line("result", n, (number(v),), indent=True)
                                      for n, v in zip(("ux", "uy", "uz"), move, strict=True)]
    if kind == "member":
        return _member_shape_lines(key, project, results, relative)
    nodes = [relative(k) for kind_, k in key if kind_ == "node"]
    nodes = [n for n in nodes if n is not None]
    if nodes:
        return [Line("result", "Largest relative movement",
                     (number(max(float(np.linalg.norm(n)) for n in nodes)),), strong=True)]
    return []


def _member_shape_lines(mid, project, results, relative):
    """A member's movement in a shape: at each end, and the largest along it, from the
    analysis nodes between its ends (its ends alone for a mesh that lists none)."""
    member = project.members[mid]
    ends = [relative(member.start), relative(member.end)]
    if any(e is None for e in ends):
        return []
    lines = [Line("result", f"Relative movement end {name}", (number(np.linalg.norm(e)),))
             for name, e in zip("ij", ends, strict=True)]
    along = [relative(n) for n in getattr(results.mesh, "chains", {}).get(mid, ())]
    along = [float(np.linalg.norm(m)) for m in along if m is not None]
    if along:
        lines.append(Line("result", "Largest relative movement", (number(max(along)),),
                          strong=True))
    return lines


# ---- the study -----------------------------------------------------------------------------

def loads_text(project, loads):
    """What a study of ``loads`` (a StudyLoads) applies, as Study settings says it: "All load
    cases", a load case's or a combination's name, "Envelope of Strength (ULS), 10
    combinations"."""
    if loads.what == "all":
        return "All load cases"
    if loads.what != "envelope":
        return project.loads_name(loads)
    count = len(project.envelope_combinations(loads.key))
    if loads.key == "every":
        return f"Envelope of {'all ' if count > 1 else ''}{listing.counted(count, 'combination')}"
    return f"Envelope of {PURPOSES[loads.key]}, {listing.counted(count, 'combination')}"


def _settings(project, sid):
    """Study settings, as the Properties panel lists them and the dialog has them: the model's
    planar, and the study's own, in a folding section with Edit. A project with one load case
    and no combinations has no choice of loads, so nothing is said of them."""
    s, study = project.settings, project.studies[sid]
    rows = [("Planar frame (X–Z)", "Yes" if s.planar else "No")]
    parts = [f"{'Planar' if s.planar else '3D'} frame"]
    if study.kind != runs.MODAL and (len(project.load_cases) > 1 or project.combinations):
        applied = loads_text(project, study.loads)
        rows.append(("Loads", applied))
        parts.append(applied if study.loads.what in ("case", "combination")
                     else applied[:1].lower() + applied[1:])
    rows.append(("Elements per member", str(study.elements_per_member)))
    parts.append(f"{listing.counted(study.elements_per_member, 'element')} per member")
    if study.kind == runs.MODAL:
        rows.append(("Modes", str(study.modes)))
        parts.append(listing.counted(study.modes, "mode"))
    elif study.kind == runs.BUCKLING:
        rows.append(("Buckling modes", str(study.buckling_modes)))
        parts.append(listing.counted(study.buckling_modes, "buckling mode"))
    lines = tuple(Line("setting", title, (value,)) for title, value in rows)
    return Section("settings", "Study settings", lines, "table", edit=True,
                   summary=", ".join(parts))


def _study_sections(study, project, results, modes, nothing=False):
    """A study's sections: ANALYSIS (what it is), RUN INFO (how it went: its Status, how long
    it took beside it, when it ran, and why it didn't run), its RESULTS in brief, and its
    settings, as the Dynamics mockup's Properties has them. With ``nothing`` selected, a static
    study's RESULTS are the SolidStress mockup's: the largest tension and compression on the
    members' surfaces and the largest displacement."""
    analysis = [Line("plain", "Type", (runs.TYPES[study.kind],), note=_TYPE_NOTES[study.kind])]
    own = project.studies[study.id]
    analysis.append(Line("plain", "Elements per member", (str(own.elements_per_member),),
                         mono=True))
    if study.kind == runs.MODAL:
        analysis.append(Line("plain", "Modes", (str(own.modes),), mono=True))
    elif study.kind == runs.BUCKLING:
        analysis.append(Line("plain", "Buckling modes", (str(own.buckling_modes),), mono=True))
    took = None if study.took is None else f"in {runs.seconds(study.took)}"
    run = [Line("chip", "Status", (runs.STATE_NAMES[study.state],), note=took or "")]
    if study.ran is not None:
        run.append(Line("plain", "Ran", (when(study.ran),), mono=True))
    why = runs.reason(study.note, study.kind)
    if why and study.state in (runs.SKIPPED, runs.DIDNT_RUN, runs.FAILED):
        run.append(Line("plain", "Why", (why[:1].upper() + why[1:],)))
    sections = [Section("analysis", "Analysis", tuple(analysis)),
                Section("run", "Run info", tuple(run), "table")]
    loads = rules.loads_of(project, own, results)
    if rules.is_envelope(results):
        summary = _envelope_summary(results, loads)
    elif nothing and study.kind == runs.STATIC and results is not None and results.has("static"):
        summary = _extreme_lines(results)
    else:
        summary = _study_results(study, results)
    if summary:
        sections.append(Section("results", "Results", tuple(summary), "table",
                                _qualifier(study.kind, loads)))
    notes = _notes(study, results)
    if notes:
        sections.append(Section("notes", "Notes", tuple(Line("text", "", (n,)) for n in notes),
                                "table"))
    sections.append(_settings(project, study.id))
    return tuple(sections)


_TYPE_NOTES = {runs.STATIC: "linear, beam elements", runs.MODAL: "natural frequencies",
               runs.BUCKLING: "linear, load factors"}


def _notes(study, results):
    """The analysis's notes that bear on ``study``: those of the model's checks. A study's
    skip note is its Why, not said again here."""
    if results is None:
        return []
    return [n for n in results.notes
            if not any(n.startswith(p) for p in runs.SKIP_NOTES.values())]


def _extreme_lines(results):
    """Max tension, Max compression and Max displacement in the static results, as the
    SolidStress mockup's Properties lists them with nothing selected, and the members the
    stresses are in: the normal stress on the members' surfaces (flexus.app.solids.extremes),
    a tension written with its +."""
    high, low = _once(results, "extremes", lambda: solids.extremes(results))
    unit = units.unit("stress")
    lines = []
    if high is not None:
        lines.append(Line("wide", "Max tension", ("+" + fmt_display("stress", high[0]),), unit))
    if low is not None:
        lines.append(Line("wide", "Max compression", (fmt_display("stress", low[0]),), unit))
    _, move = _once(results, "peak_movement", results.static.peak_movement)
    lines.append(Line("wide", "Max displacement", (fmt_display("disp", move),),
                      units.unit("disp")))
    named = [f"{where[1]} ({word})" for where, word in ((high, "tension"),
                                                        (low, "compression")) if where]
    if named:
        lines.append(Line("text", "", (f"Largest in {'members' if len(named) > 1 else 'member'} "
                                       f"{' and '.join(named)}.",)))
    return lines


def _study_results(study, results):
    part = None if results is None else getattr(results, study.kind, None)
    if part is None:
        # One combination of an envelope can have none where the others have: it says why.
        why = "" if results is None or study.state == runs.SKIPPED else runs.reason(
            runs.skip_note(results, study.kind), study.kind)
        return [Line("text", "", (why[:1].upper() + why[1:],))] if why else []
    if study.kind == runs.STATIC:
        where, move = _once(results, "peak_movement", part.peak_movement)
        lines = [Line("result", "Largest movement", (fmt_display("disp", move),),
                      units.unit("disp"),
                      f"at {results.mesh.describe(where)}")]
        peak = _once(results, "peak_stress", part.peak_stress_member)
        if peak:
            lines.append(Line("result", "Highest stress", (fmt_display("stress", peak[1]),),
                              units.unit("stress"), f"member {peak[0]}"))
        applied = np.asarray(part.applied, dtype=float)
        lines.append(Line("result", "Applied Fz", (number(_force(applied[2])),),
                          units.unit("force")))
        return lines
    values = _mode_values(study.kind, results) or []
    unit = "Hz" if study.kind == runs.MODAL else ""
    return [Line("result", f"Mode {k}", (number(v),), unit) for k, v in enumerate(values, 1)]


# ---- copying -------------------------------------------------------------------------------

def copy_text(doc, folded=()):
    """The panel's rows as text for the clipboard: the head, then each section's title and,
    unless its key is in ``folded``, its rows, a row's cells tab-separated: label, values, each
    with the combination it is from after it if it has one, unit (and note)."""
    lines = []
    if doc.title:
        lines.append("\t".join(part for part in (doc.title, doc.subtitle) if part))
    for section in doc.sections:
        title = section.title
        if section.qualifier:
            title += f" {section.qualifier}"
        lines.append(title)
        if section.key in folded:
            continue
        for line in section.lines:
            if line.kind == "section":  # its name, then a row to a line
                lines.append(line.label)
                lines += ["\t".join((sectioncalc.plain(label), value, unit))
                          for label, value, unit in line.values]
                if line.note:
                    lines.append(line.note)
                continue
            if line.kind in ("study", "hint"):  # a button, and what a click does
                continue
            values = line.values
            if line.kind == "columns":
                values = [cell for name in values for cell in (name, "Combination")]
            elif line.links:
                values = [cell for value, link in zip(values, line.links, strict=True)
                          for cell in (value, link[0] if link else "")]
            cells = [line.label, *values, line.unit, line.note]
            if line.kind == "tick":
                cells[1] = "yes" if line.controls[0].text else "no"
            elif line.kind == "pairs":
                cells = [cell for pair in zip(line.data, line.values, strict=True)
                         for cell in pair]
            elif line.kind == "factor":
                cells[0] += f" ({line.data})"
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append("\t".join(cells))
    return "\n".join(lines)

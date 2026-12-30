"""What Properties says of the design of the members, for any front end, as the S2 boards have it
(docs/design/mockups/DesignCode.dc.html, MemberDesign.dc.html, MemberDesignAisc.dc.html and
DesignPanels.dc.html): the project's design code and what the checks need, the DESIGN of a member,
of several at once and of a section, and a material's STRENGTH.

What is said of a member's lengths is what its row of the Member design table says
(flexus.app.tables), so that the two agree: what Flexus works out, what was typed in its place,
and what a person should look at. What holds the member, and so where a length is from, is said
under it. A symbol's subscript is in braces, "f_{y}" (flexus.app.sectioncalc.runs).
"""

from __future__ import annotations

import math
from dataclasses import replace
from functools import cached_property

import numpy as np

from ..core import units
from ..core.design import grades
from ..core.design.curves import ALPHA, MADE, buckling_curves, how_made
from ..core.design.lengths import AXES, FREE, JOINED, RING
from ..core.model.common import listed, spanned
from ..core.model.design import CODES, GAMMAS, RESISTANCE
from . import design, editing, studylengths, tables
from .doclines import AUTO, Action, Line, Section

__all__ = ["GREY", "MIXED", "code_sections", "member_section", "section_section",
           "strength_section"]

CODE, MEMBERS = editing.SPECS["design"], editing.SPECS["member_design"]
MATERIALS, SECTIONS = editing.SPECS["materials"], editing.SPECS["sections"]
#: What stands for a value that the several things selected don't share.
MIXED = "Mixed"
#: What the grey values of a member are, under all of them.
GREY = "Grey values are worked out. Type over one to change it; clear it to go back."
#: What the note under the partial factors says of those that are the recommended ones.
RECOMMENDED = "Recommended values. Change them if your National Annex differs."
#: What there is to choose, for a project with no design code.
NO_CODE = ("Choose the code that the steel members are checked to. It changes no analysis, and "
           "you can change it later.")
#: How loads across a beam's depth, away from its middle, tell on how it turns over.
LOADS_AT_SAYS = {"top": "Loads on the top flange make the beam buckle sooner.",
                 "bottom": "Loads on the bottom flange make the beam buckle later."}


def _length(value):
    """A length as the rows of lengths say it, with its unit: "33.00 m"."""
    return f"{units.fmt_length(value)} {units.unit('length')}"


def _thickness(value):
    return f"{units.fmt_display('dim', value)} {units.unit('dim')}"


def _stress(value):
    return units.fmt_display("stress", value)


# ---- the design code ----------------------------------------------------------------------

def code_sections(project, editable=False):
    """What the Browser's Design row shows: the project's design code, the factors and methods
    that it leaves open or fixes, and what the checks to it need."""
    chosen, selection = project.design, ("design", None)
    row = CODE.row(project, tables.DESIGN_KEY)

    def ctl(*keys):
        return tuple(editing.control(project, selection, f"design.{key}") for key in keys
                     ) if editable else ()

    def select(label, key):
        return Line("above", label, (CODE.column(key).show(row[key]),), controls=ctl(key))

    if not chosen.code:
        return (Section("code", "Code", (select("", "code"), Line("note", "", (NO_CODE,)))),)
    sections = [Section("code", "Code", (select("", "code"),))]
    if chosen.family == "en":
        shown = tuple(_two_places(getattr(chosen, key)) for key in GAMMAS)
        note = RECOMMENDED
        if any(getattr(chosen, key) != value for key, value in GAMMAS.items()):
            advised = listed(_two_places(value) for value in GAMMAS.values())
            note = f"Typed values. {CODES[chosen.code].short} recommends {advised}."
        sections += (
            Section("factors", "Partial factors", (
                Line("pairs", "", shown, data=tuple(f"γ_{{M{key[-1]}}}" for key in GAMMAS),
                     controls=ctl(*GAMMAS)), Line("note", "", (note,)))),
            Section("methods", "Methods", (select("Lateral-torsional buckling", "lateral"),
                                           select("Compression with bending", "interaction"))))
    else:
        lrfd = chosen.code == "aisc-lrfd"
        rows = [Line("fixed", name, (f"{phi if lrfd else omega:.2f}",))
                for name, (phi, omega) in RESISTANCE.items()]
        other = ("ASD divides by its safety factors Ω" if lrfd else
                 "LRFD multiplies by its resistance factors φ")
        rows.append(Line("foot", "", (f"Set by the code. {other} instead.",)))
        sections.append(Section("factors", "Resistance factors {φ}" if lrfd else
                                "Safety factors {Ω}", tuple(rows), "table"))
    sections.append(Section("ready", "Ready to check",
                            tuple(_need(need, editable) for need in design.needs(project)),
                            "table"))
    return tuple(sections)


def _two_places(value):
    """A factor with two decimals, or with those that were typed: "1.00", "1.125"."""
    text = f"{value:.2f}"
    return text if float(text) == value else units.fmt(value, 6)


def _need(need, editable):
    """The row of one thing that the checks need (design.Need), and what a click does about it:
    it selects what is in the way, or if nothing is there yet, generates it."""
    does = None
    if not need.ok:
        members = tuple(entity for entity in need.entities if entity[0] == "member")
        if len(members) > 1:
            does = Action("select", ("many", members))
        elif need.entities:
            does = Action("select", need.entities[0])
        elif need.tip and editable:
            does = Action("generate")
    return Line("need", need.name, (need.text,), note=need.tip, data=does, strong=need.ok)


# ---- the DESIGN of members -----------------------------------------------------------------

def member_section(project, mids, editable=False, studied=None, shown=False):
    """The DESIGN of the members ``mids``, in a tuple: how long each is when it buckles, about
    each axis and as it turns over, and the strength of its steel. It is there for a project with
    a design code, or while the window's buckling lengths are ``shown``, and else (). ``studied``
    are the results of the project's studies, {study id: Results}: a buckling study's give the
    lengths that Flexus can't tell. A single member's starts folded, unless they are shown or
    something in it is to look at."""
    if not mids or not (project.design.code or shown):
        return ()
    one, its = len(mids) == 1, _Members(project, tuple(mids), editable, studied or {})
    lines = []
    if one and project.design.code and not design.covered(
            project.sections[project.members[mids[0]].section]):
        lines.append(Line("note", "", (f"The checks cover {design.COVERED} so far, not this "
                                       "section.",)))
    for axis in AXES:
        lines += its.about(axis)
    lines += its.turning_over()
    if one and project.design.code:
        lines += _strength_of_member(project, mids[0])
    if editable:
        whom = "both" if len(mids) == 2 else f"all {len(mids)}"
        lines.append(Line("foot", "", (GREY if one else f"What you type here goes to {whom}.",)))
    code = project.design.code
    look = any(line.kind == "doubt" for line in lines)
    return (Section("design", "Design", tuple(lines), "parts",
                    qualifier=CODES[code].short if code else "", folds=True,
                    folded=one and not shown and not look),)


class _Members:
    """What DESIGN says of the lengths of the members ``mids``, one or several."""

    def __init__(self, project, mids, editable, studied):
        self.project, self.mids, self.editable, self.studied = project, mids, editable, studied
        self.one = len(mids) == 1
        self.rows = MEMBERS.rows(project, mids)
        self.columns = {column.key: column for column in MEMBERS.shown_columns(project)}
        self.lines = design.lengths_of(project)
        self.at = np.array([self.lines.row[mid] for mid in mids])
        self.aisc = design.family(project) == "aisc"
        # one member of each section: what an axis is called goes by its section
        self.kinds = tuple({project.members[mid].section: mid for mid in mids}.values())

    @cached_property
    def study(self):
        """The StudyLengths that the lengths may be taken from, or None, and then why not."""
        return studylengths.nearest(self.project, self.studied)

    def boxes(self, kind, label, *keys, **how):
        """A row of ``kind`` with a box for each of the columns ``keys``, for the members that
        something can be typed of in it."""
        shown, states, controls = [], [], []
        for key in keys:
            rows = [row for row in self.rows if not tables.refuses(row[key])]
            text, state, mixed = editing.said(self.columns[key], [row[key] for row in rows])
            shown.append(MIXED if mixed and not self.editable else text)
            states.append(state)
            controls.append(editing.control_of(MEMBERS, self.project, self.columns[key], rows))
        return Line(kind, label, tuple(shown), states=tuple(states),
                    controls=tuple(controls) if self.editable else (), **how)

    def slender(self, values):
        """How slender the members are, as a sentence: "Slenderness 53.", "L_{c}/r 24 to 90.", or
        "" if that isn't known of any."""
        known = [f"{value:.0f}" for value in (np.nanmin(values), np.nanmax(values))
                 ] if not np.isnan(values).all() else []
        word = "L_{c}/r" if self.aisc else "Slenderness"
        return f"{word} {' to '.join(dict.fromkeys(known))}." if known else ""

    def about(self, axis):
        """The rows of the length about ``axis``."""
        names = {design.axis_name(self.project, mid, axis) for mid in self.kinds}
        ways = {design.way(self.project, mid, axis) for mid in self.mids}
        name = names.pop() if len(names) == 1 else f"About {axis}"
        moves = ways.pop() if len(ways) == 1 else ""
        said = self._held(axis) if self.one else self._several(axis, moves)
        return [Line("part", name, note=moves),
                self.boxes("length", "Length", f"length_{axis}", f"k_{axis}",
                           unit=units.unit("length"), data="K" if self.aisc else "k"),
                said, *self._from_study(axis)]

    # -- what holds them
    def _held(self, axis):
        """What holds the one member as it buckles about ``axis``, and so where its length is
        from, or that nothing does, which is something to look at."""
        mid, project = self.mids[0], self.project
        run, column = self.lines.run(mid, axis), AXES.index(axis)
        moves, letter = design.way(project, mid, axis), design.axis_letter(project, mid, axis)
        slender = "" if run.slenderness is None else self.slender(np.array([run.slenderness]))
        (first, first_held), (last, last_held) = sorted(zip(run.ends, run.held, strict=True))
        between = f"from node {first} to {last}"
        known = run.found_k is not None
        if run.length_typed:
            text = "Typed." if run.length else "Held all along."
            text += (f" Flexus finds {_length(run.found)}, {between}." if known else
                     " Flexus finds nothing that holds it.")
        elif not known:
            text = design.unheld("it", moves, letter)
            if RING in run.held:
                text = (f"It is part of a ring of {run.count} members that nothing holds "
                        f"{moves}").rstrip()
            text += (", so Flexus can't tell how long it buckles over." if not run.k_typed else ".")
            if not run.k_typed:
                text += " Type its length."
        elif self.lines.unsure[self.at[0], column]:
            text = f"{design.unheld('it', moves, letter)} {between}, so it counts as part of one "
            text += f"{_length(run.found)} strut"
            if FREE in run.held:
                text += f", free at node {first if first_held == FREE else last}"
            text += "."
        else:
            text = _holds(run, self.lines.members(mid, axis))
        return Line("doubt" if run.to_look_at else "note", "", (f"{text} {slender}".rstrip(),))

    def _several(self, axis, moves):
        """What there is to say of the lengths of several members about ``axis``: which of them
        nothing holds, and how slender they are."""
        lines, column = self.lines, AXES.index(axis)
        slender = self.slender(lines.slenderness[self.at, column])
        rows = self.at[lines.to_look_at[self.at, column]]
        if not len(rows):
            return Line("note", "", (slender,))
        one = len(rows) == 1
        whom = ("them" if len(rows) == len(self.mids) else f"member {lines.ids[rows[0]]}" if one
                else f"{len(rows)} of them")
        text = design.unheld(whom, moves, axis, one)
        found = {None if math.isnan(k) else units.fmt_length(length) for k, length in
                 zip(lines.found_k[rows, column], lines.found[rows, column], strict=True)}
        if None in found:
            theirs = "it buckles" if one else "they buckle"
            text += f", so Flexus can't tell how long {theirs} over."
        elif len(found) == 1:
            text += (f", so {'it' if one else 'each'} counts as part of a {found.pop()} "
                     f"{units.unit('length')} strut.")
        else:
            text += ", so each counts as part of a longer strut."
        return Line("doubt", "", (f"{text} {slender}".rstrip(),))

    # -- what a buckling study says
    def _from_study(self, axis):
        """The words to click that take the lengths about ``axis`` from a buckling study, for
        members whose length Flexus can't tell; or what to do to have them."""
        lines, column = self.lines, AXES.index(axis)
        unsure = [(mid, row) for mid, row in zip(self.mids, self.at.tolist(), strict=True)
                  if lines.unsure[row, column]]
        if not unsure or not self.editable:
            return []
        look = any(lines.to_look_at[row, column] for _, row in unsure)
        found, why = self.study
        if found is None:
            its = "its length" if self.one else "their lengths"
            text = why if why.endswith(".") else f"{why}, to take {its} from it."
            return [Line("note", "", (text,))] if look else []
        offered = {row: studylengths.typed_length(length) for mid, row in unsure
                   if (length := found.of(mid, axis)) is not None}
        left = [row for row, length in offered.items() if not (
            lines.length_typed[row, column] and math.isclose(lines.length[row, column], length))]
        if not left:
            it = "it" if self.one else "them"
            text = f"Nothing presses {it} in the buckling study, so it can't tell either."
            return [Line("note", "", (text,))] if look else []
        ends = dict.fromkeys(units.fmt_length(length) for length in
                             (min(offered.values()), max(offered.values())))
        lengths = f"{' to '.join(ends)} {units.unit('length')}"
        if self.one:
            words = f"Use {lengths}, from the buckling study"
            tip = found.source(self.mids[0], axis)
        else:
            words = f"Use the buckling study's, {lengths}"
            tip = "Each member takes its own length from the study"
        return [Line("action", "", (words,), note=tip, data=Action("study_lengths", (axis,)))]

    # -- turning over
    def turning_over(self):
        """The rows of lateral-torsional buckling, or why there is none."""
        title = Line("part", "Lateral-torsional buckling")
        why = dict.fromkeys(tables.refuses(row["length_lt"]) for row in self.rows)
        if "" not in why:
            text = (next(iter(why)) if len(why) == 1 else
                    "Sections like these don't buckle this way.")
            return [title, Line("note", "", (text,))]
        moments = "moment_factor" in self.columns
        symbol = "C_{b}" if self.aisc else "C_{1}"
        row = self.boxes("length", "L_{b}" if self.aisc else "Length", "length_lt",
                         *(["moment_factor"] if moments else []), unit=units.unit("length"),
                         data=symbol if moments else None)
        lines, notes = [title, row], []
        if moments and row.states[1] == AUTO:
            notes.append(f"{symbol} is worked out from the moments in each combination.")
        if "loads_at" in self.columns:
            lines.append(self.boxes("short", "Loads act at", "loads_at"))
            where = {_value(row["loads_at"]) for row in self.rows if not
                     tables.refuses(row["loads_at"])}
            if len(where) == 1:
                notes.append(LOADS_AT_SAYS.get(where.pop(), ""))
        others = sum(bool(tables.refuses(row["length_lt"])) for row in self.rows)
        if others:
            notes.append(f"{others} of them {'does' if others == 1 else 'do'}n't buckle this way.")
        text = " ".join(note for note in notes if note)
        return [*lines, Line("note", "", (text,))] if text else lines


def _value(value):
    """What a cell holds, whether Flexus worked it out or it was typed."""
    return value.value if isinstance(value, tables.Auto) else value


def _holds(run, members):
    """What is at the ends of a run (lengths.Run) of the ``members`` that is held: "Held at nodes 2
    and 4 (members 20 to 22)."."""
    ends = {}
    for node, held in sorted(zip(run.ends, run.held, strict=True)):
        ends.setdefault(held, []).append(node)
    free, joined = ends.pop(FREE, []), ends.pop(JOINED, [])
    held = [node for nodes in ends.values() for node in nodes]

    def at(nodes):
        return f"node{'' if len(nodes) == 1 else 's'} {listed(nodes)}"

    parts = [f"held at {at(held)}"] if held else []
    if joined:
        parts.append(f"taken as held at {at(joined)}, where other members join it")
    if free:
        parts.append(f"free at {at(free)}" + ("" if run.k_typed else ", so its k is 2"))
    comma = "," if joined and len(parts) > 1 else ""
    text = f"{comma} and ".join(parts)
    text = text[:1].upper() + text[1:]
    several = f" ({spanned('member', members)})" if run.count > 1 else ""
    return f"{text}{several}."


def _strength_of_member(project, mid):
    """The rows of the strength of a member's steel, as thick as its section is, or what is
    missing for it to have one."""
    member = project.members[mid]
    material, section = project.materials[member.material], project.sections[member.section]
    name, band = member.material, material.strength(section)
    called = name if material.grade in ("", name) else f"{name}, {material.grade}"
    title = Line("part", "Strength", note=called)
    if band is not None:
        return [title, _strengths(project, band)]
    to_it = Action("select", ("material", name))
    if not material.bands:
        return [title, Line("doubt", "", (f"{name} has no strength yet.",)),
                Line("action", "", ("Give it a steel grade",), note=f"Select {name}", data=to_it)]
    return [title, Line("doubt", "", (_too_thick(design.strength_of(material, section,
                                                                    member.section)),)),
            Line("action", "", ("Change its strengths",), note=f"Select {name}", data=to_it)]


def _strengths(project, band):
    letter = "F" if design.family(project) == "aisc" else "f"
    pairs = [("y", band.fy)] + ([] if band.fu is None else [("u", band.fu)])
    return Line("strength", "", tuple(_stress(value) for _, value in pairs),
                unit=units.unit("stress"), data=tuple(f"{letter}_{{{of}}}" for of, _ in pairs))


def _too_thick(used):
    """Why a material has no strength for a section: it is thicker than any that it has one for."""
    return (f"The {used.part} of {used.section} is {_thickness(used.thickness)} thick, more than "
            "it has a strength for.")


# ---- the DESIGN of a section ---------------------------------------------------------------

#: The way of making a section that is told of beside its own.
OTHER = {("pipe", "hot"): "cold", ("pipe", "cold"): "hot", ("box", "hot"): "cold",
         ("box", "cold"): "hot", ("box", "welded"): "hot", ("i", "rolled"): "welded",
         ("i", "welded"): "rolled"}
#: What a section made in each way is called.
CALLED = {"hot": "hot finished tube", "cold": "cold formed tube", "rolled": "rolled section",
          "welded": "welded section"}


def section_section(project, name, editable=False):
    """The DESIGN of the section ``name``, in a tuple, for a project whose code is EN 1993-1-1: how
    it is made, and the buckling curves that it takes for that. The curves of S460 are others'
    than those of the steels below it, so they are told for the steel of its members. () for
    another code, whose curve is one, and for typed-in properties, whose shape isn't known."""
    section = project.sections[name]
    if design.family(project) != "en" or section.shape == "general":
        return ()
    lines = []
    if section.shape in MADE:
        column = SECTIONS.made[section.shape]
        row = SECTIONS.row(project, name)
        controls = (editing.control_of(SECTIONS, project, column, [row]),) if editable else ()
        lines.append(Line("box", "Made", (column.show(row["made"]),), controls=controls))
    by_curves, (y, z) = {}, "uv" if section.principal_angle else "yz"
    for steel, fy in _steels(project, name):
        by_curves.setdefault(buckling_curves(section, fy), []).append(steel)
    for curves, steels in by_curves.items():
        about = f"{curves[0]} about {y}, {curves[1]} about {z}"
        if len(by_curves) > 1:
            about += f", for {listed(steels)}"
        lines.append(Line("plain", "Curve", (about,), low=True))
    steels = [steel for named in by_curves.values() for steel in named]
    text = f"From EN 1993-1-1, Table 6.2, for {listed(steels)}."
    if len(by_curves) == 1:
        text += _made_otherwise(section, *next(iter(by_curves)), _steels(project, name)[0][1])
    lines.append(Line("note", "", (text,)))
    return (Section("design", "Design", tuple(lines), "spaced", qualifier=CODES["en-1993"].short,
                    folds=True),)


def _steels(project, name):
    """What the members of the section ``name`` are made of: (what it is called, its yield
    strength (Pa) as the curves take it, that of thin parts) for each of their materials that has
    one; with no such member, the steels below S460."""
    materials = dict.fromkeys(m.material for m in project.members.values() if m.section == name)
    found = {}
    for material in materials:
        its = project.materials[material]
        if its.bands:
            found.setdefault(its.grade or material, its.bands[0].fy)
    return list(found.items()) or [("steels below S460", 0.0)]


def _made_otherwise(section, about_y, about_z, fy):
    """What would be so of ``section``, which takes these curves, if it were made in the other
    way, as a sentence, or "" if it would be no different."""
    other = OTHER.get((section.shape, how_made(section)))
    if other is None:
        return ""
    curves = buckling_curves(replace(section, made=other), fy)
    change = [ALPHA[a] - ALPHA[b] for a, b in zip(curves, (about_y, about_z), strict=True)]
    if not any(change) or min(change) < 0 < max(change):
        return ""
    named = (f"curve {curves[0]}" if curves[0] == curves[1] else
             f"curves {curves[0]} and {curves[1]}")
    return (f" A {CALLED[other]} takes {named}, so it carries "
            f"{'less' if max(change) > 0 else 'more'}.")


# ---- the STRENGTH of a material ------------------------------------------------------------

#: What is said of a material that has no strength: to look at, and to type one in.
NO_STRENGTH = "It has no strength yet. The checks need one."
TYPE_STRENGTH = "The checks need these. Choose a grade above, or type them here."


def strength_section(project, name, editable=False):
    """The STRENGTH of the material ``name``, in a tuple: its yield and tensile strengths by how
    thick the steel is, those of its grade or those typed, and which of them are used here. For a
    material that has none, there is something to say only once a design code is chosen: ()."""
    material = project.materials[name]
    if not (material.bands or project.design.code):
        return ()
    if not (material.bands or editable):
        return (Section("strength", "Strength", (Line("note", "", (NO_STRENGTH,)),)),)
    letter = "F" if design.family(project) == "aisc" else "f"
    typed = bool(editable and (material.strengths or not material.bands))
    lines = [Line("heads", "", ("Thickness", f"{letter}_{{y}}", f"{letter}_{{u}}"), data=typed)]
    lines += _typed_bands(project, name) if typed else [
        Line("band", _parts_of(material.bands, place), (_stress(band.fy), "–" if band.fu is None
                                                        else _stress(band.fu)),
             unit=units.unit("stress")) for place, band in enumerate(material.bands)]
    lines += _strength_notes(project, name, typed)
    if typed:
        if material.bands:
            lines.append(Line("action", "", ("Add a thickness",), data=Action("add_band"),
                              note="Give thicker parts a strength of their own"))
        if material.grade:
            lines.append(Line("action", "", (f"Go back to the strengths of {material.grade}",),
                              data=Action("grade_strengths")))
    elif editable:
        lines.append(Line("action", "", ("Type my own strengths",), data=Action("own_strengths"),
                          note="Type others in place of the grade's"))
    return (Section("strength", "Strength", tuple(lines)),)


def _parts_of(bands, place):
    """Which parts the band at ``place`` is of: "up to 40 mm", "40 to 80 mm", "any thickness"."""
    low = bands[place - 1].thickness if place else None
    high = bands[place].thickness
    if high is None:
        return "any thickness" if low is None else f"over {_thickness(low)}"
    return (f"up to {_thickness(high)}" if low is None else
            f"{units.fmt_display('dim', low)} to {_thickness(high)}")


def _typed_bands(project, name):
    """The rows to type the strengths of a material in, by thickness. One that is for parts of any
    thickness is the fy and fu of its row of the Materials table."""
    bands, selection = project.materials[name].bands, ("material", name)

    def ctl(*keys):
        return tuple(editing.control(project, selection, f"materials.{key}") for key in keys)

    unit = units.unit("stress")
    if not bands or bands[0].thickness is None:
        shown = tuple("" if value is None else _stress(value) for value in
                      (bands[0].fy, bands[0].fu)) if bands else ("", "")
        return [Line("band", "any thickness", shown, unit=unit, controls=ctl("fy", "fu"))]
    lines = []
    for place, band in enumerate(bands):
        strengths = (_stress(band.fy), "" if band.fu is None else _stress(band.fu))
        keys = [f"band:{place}:{what}" for what in ("thickness", "fy", "fu")]
        if band.thickness is None:
            lines.append(Line("band", _parts_of(bands, place), strengths, unit=unit,
                              controls=ctl(*keys[1:])))
        else:
            lines.append(Line("band", "", (units.fmt_display("dim", band.thickness), *strengths),
                              unit=unit, data=units.unit("dim"), controls=ctl(*keys)))
    return lines


def _strength_notes(project, name, typed):
    """Where the strengths of the material ``name`` are from, and which of them are used."""
    material, used = project.materials[name], design.strength_in(project, name)
    if used is None:
        return [Line("note", "", (TYPE_STRENGTH,))]
    several = len(material.bands) > 1
    text = ""
    if not material.strengths:
        grade = grades.GRADES[material.grade]
        text = (f"From {grade.source}." if grade.source != grade.standard else
                f"The least that {grade.standard} {grade.name} may have.")
    elif typed and several:
        text = "Up to each thickness. Clear a thickness to take its row out."
    if used.band is None:
        return [*([Line("note", "", (text,))] if text else []),
                Line("doubt", "", (_too_thick(used),))]
    if several and used.section:
        # an fu that wasn't typed isn't told
        values = listed(_stress(value) for value in used.band[1:] if value is not None)
        one = used.band.fu is None
        if used.thickness is None:
            where = f"How thick {used.section} is isn't known, so the last"
        else:
            where = (f"The thickest part here is {_thickness(used.thickness)}, the {used.part} of "
                     f"{used.section}, so")
        text += f" {where} {values} {'is' if one else 'are'} used."
    return [Line("note", "", (text.strip(),))] if text else []

"""What the checks of a project's members come to, in words and tables, for any front end: the
summary() of all of them with its notes(), a table() with a row to each member, and the
calculation() of one.

They are made of a Checked (flexus.app.checks) and its project when they are asked for, in the
units in use then. What is said in the words of one design code alone is in
flexus.app.checknotes.
"""

from __future__ import annotations

import math
import re
import unicodedata

import numpy as np

from ..core import units
from ..core.model.common import ProjectError
from ..core.model.design import CODES
from ..core.model.project import listed
from . import checknotes, design
from .checknotes.words import LEAST, count, members, moves, the_loads
from .loads import OUTDATED, outdated
from .reports import few
from .results import Table

__all__ = ["calculation", "check_text", "floor_text", "formula_text", "left_out_text", "notes",
           "ratio_text", "summary", "sway_text", "table", "value_text", "verdict", "where_text"]

#: How many sections, members that fail, and reasons not to check some, the summary lists.
MOST_SECTIONS, MOST_FAILING, MOST_DOUBTS = 10, 8, 3


# ---- parts of a sentence -----------------------------------------------------------------

def ratio_text(ratio):
    """A utilisation: "0.67", with a third decimal if it takes one to see that it is over 1."""
    if ratio >= 100:
        return units.fmt(ratio)
    if ratio > 1 and round(ratio, 2) <= 1:
        return f"{max(math.ceil(ratio * 1000) / 1000, 1.001):.3f}"
    return f"{ratio:.2f}"


def check_text(check):
    """What a check is called, in a sentence: "lateral-torsional buckling (6.3.2)"."""
    return f"{check.name[:1].lower()}{check.name[1:]} ({check.clause})"


def where_text(checked, mid, outcome):
    """Where an Outcome of the member ``mid`` is: " in ULS-1, 3.00 m along it". Nothing is said of
    the loads if they are simply all of them, nor of the place if it is a whole length."""
    text = "" if checked.typed_loads else f" in {checked.loads[outcome.k].name}"
    if outcome.x is None:
        return text
    long, near = checked.length(mid), 1e-6
    place = ("at its start" if outcome.x <= near * long else
             "at its end" if outcome.x >= (1 - near) * long else
             f"{units.fmt_length(outcome.x)} {units.unit('length')} along it")
    return f"{text}, {place}" if text else f" {place}"


def formula_text(text):
    """A symbol or a formula of a Term as plain text: "N_b,y,Rd" for "N_{b,y,Rd}"."""
    return re.sub(r"[{}]", "", text)


def value_text(term):
    """The value of a Term with its unit: "410.2 kN"."""
    if not term.quantity:
        return units.fmt(term.value)
    return f"{units.fmt_display(term.quantity, term.value)} {units.unit(term.quantity)}"


def _notes_of(checked):
    """The module with the words of the design code of ``checked``."""
    return checknotes.CODES[checked.code]


# ---- the summary -------------------------------------------------------------------------

def summary(checked, project):
    """Plain-language lines on the checks of all the members, with the notes() last."""
    total, done = len(project.members), len(checked.ids)
    those = count(done, "member") if done == total else f"{done} of {total} members"
    lines = [f"{project.title}: {those} checked to {CODES[checked.code].name}."]
    if not checked.typed_loads:
        lines.append(f"Loads: {count(len(checked.loads), 'strength combination')}, "
                     f"{few([loads.name for loads in checked.loads])}.")
    lines += ["", "MEMBER CHECKS", verdict(checked), *_of_sections(checked, project)]
    sways = [text for text in (sway_text(checked), floor_text(checked)) if text]
    if sways:
        lines += ["", _notes_of(checked).SWAY, *sways]
    return [*lines, "", "NOTES", *(f"• {note}" for note in notes(checked, project))]


def verdict(checked):
    """Whether the members pass, which fail, and how many weren't checked, or would fail of those,
    in a line. A frame that can't stand under its loads comes first, whatever its members carry."""
    failing, done, others = checked.failing, len(checked.ids), len(checked.left_out)
    if not failing:
        text = f"Member {checked.ids[0]} passes." if done == 1 else f"All {done} pass."
    elif done == 1:
        text = f"Member {checked.ids[0]} fails."
    elif len(failing) > MOST_FAILING:
        text = (f"{len(failing)} of {done} fail, the worst of them members "
                f"{listed(failing[:MOST_FAILING])}.")
    else:
        text = (f"{len(failing)} of {done} fail: member{'' if len(failing) == 1 else 's'} "
                f"{listed(failing)}.")
    falls = checked.unstable
    if falls:
        more = "" if len(falls) == 1 else f" and {count(len(falls) - 1, 'other')}"
        text = (f"The frame itself fails: it can't stand under {the_loads(checked, falls[0])}"
                f"{more}. Its members by themselves: {text[:1].lower()}{text[1:]}")
    if not others:
        return text
    over = len(checked.overloaded)
    more = "" if not over else ", and it would fail" if others == 1 else (
        f", and {'all' if over == others else over} of them would fail")
    return (f"{text} {count(others, 'member')} {'was' if others == 1 else 'were'}n't "
            f"checked{more}.")


def _of_sections(checked, project):
    """The member of each section with the highest utilisation, a line each, the highest first."""
    worst = {}
    for mid in checked.worst():
        worst.setdefault(project.members[mid].section, mid)
    lines = ["The highest utilisation of each section:"] if len(worst) > 1 else []
    for name, mid in list(worst.items())[:MOST_SECTIONS]:
        outcome = checked.outcome(mid)
        if outcome.ratio > 0:
            lines.append(f"{name}: {ratio_text(outcome.ratio)} in member {mid}, from "
                         f"{check_text(outcome.check)}{where_text(checked, mid, outcome)}.")
        else:
            lines.append(f"{name}: 0, as nothing acts on it.")
    if len(worst) > MOST_SECTIONS:
        lines.append(f"{len(worst) - MOST_SECTIONS} more sections have lower ones.")
    return lines


def sway_text(checked):
    """What the frame's swaying means for the checks, in the words of their design code, or "" if
    there is nothing to say of it."""
    return _notes_of(checked).sway(checked)


def floor_text(checked):
    """That level beams would go sideways together with the beams across them if nothing else holds
    them, and when, or "" if they wouldn't before the frame sways."""
    floor = checked.sway.floor
    if floor is None:
        return ""
    times = units.fmt(floor.factor, 3)
    means = "brace them" if float(times) >= 1 else "they can't carry these loads: brace them"
    most = moves(floor.node, floor.moves)
    return ("Some level beams are held sideways by each other alone: they would go sideways "
            f"together at {times} times {the_loads(checked, floor.k)}. {most[:1].upper()}"
            f"{most[1:]}. {_notes_of(checked).FLOOR} If nothing does, {means}.")


# ---- notes ------------------------------------------------------------------------------

def notes(checked, project):
    """What a person has to know of the checks, a sentence or two each: what they went by that may
    not be right, which members they leave out and why, and what they don't look at."""
    found = _on_loads(checked, project)
    by = {}
    for mid, why in checked.left_out.items():
        by.setdefault(why, []).append(mid)
    for why, mids in by.items():
        found += _LEFT_OUT[why](project, mids)
    found += _on_overloaded(checked)
    code = _notes_of(checked)
    return [*found, *code.on_sections(checked, project), *code.on_steel(checked, project),
            *_on_torsion(checked), code.LEAVES_OUT]


def _on_loads(checked, project):
    if checked.typed_loads:
        return ["There are no combinations for strength, so all the loads were taken together, "
                f"just as they are. Generate {design.loads_for(checked.code)}, then check again."]
    wrong = design.of_another_code(project)
    found = [design.another_code_text(project, wrong[0])] if wrong else []
    return [*found, OUTDATED] if outdated(project) else found


def left_out_text(project, mid, why):
    """Why the member ``mid`` wasn't checked, as Checked.left_out says it, and what to do."""
    return " ".join(_LEFT_OUT[why](project, [mid]))


def _no_section(project, mids):
    who, one = members(mids)
    return [f"{who} {'was' if one else 'were'}n't checked: the checks cover {design.COVERED} so "
            "far."]


def _no_strength(project, mids):
    found = {}
    for mid in mids:
        found.setdefault(project.members[mid].material, []).append(mid)
    lines = []
    for name, those in found.items():
        who, one = members(those)
        thick = " for parts as thick as theirs" if project.materials[name].bands else ""
        lines.append(f"{who} {'was' if one else 'were'}n't checked: {name} has no strength"
                     f"{thick.replace('theirs', 'its') if one else thick}. Give it a steel grade, "
                     "or type its strength.")
    return lines


def _no_length(project, mids):
    who, one = members(mids)
    those = set(mids)
    doubts = [doubt for doubt in design.doubts(project) if those & set(doubt.members)]
    lines = [f"{who} {'was' if one else 'were'}n't checked, as {'its' if one else 'their'} "
             "buckling lengths need a look first."]
    if doubts:
        lines[0] += f" {design.doubt_text(project, doubts[0])}"
    lines += [design.doubt_text(project, doubt) for doubt in doubts[1:MOST_DOUBTS]]
    if len(doubts) > MOST_DOUBTS:
        rest = {mid for doubt in doubts[MOST_DOUBTS:] for mid in doubt.members}
        lines.append(f"{count(len(rest), 'more member')} "
                     f"{'has' if len(rest) == 1 else 'have'} a buckling length to look at.")
    return lines


_LEFT_OUT = {design.SECTION: _no_section, design.STRENGTH: _no_strength,
             design.LENGTH: _no_length}


def _on_overloaded(checked):
    if not checked.overloaded:
        return []
    who, one = members(checked.overloaded)
    worst, (times, k) = max(checked.overloaded.items(), key=lambda its: its[1][0])
    name, clause = CODES[checked.code].short, _notes_of(checked).STRUTS
    its, them = ("it", "it") if one else (f"member {worst}", "them")
    where = "" if checked.typed_loads else f" in {checked.loads[k].name}"
    return [f"{who} would fail, which no check says: {its} is squeezed{where} by "
            f"{units.fmt(max(times, 1.01), 3)} times the most that {name} lets any strut so "
            f"slender carry ({clause}). The checks of the other members count on {them} all the "
            "same."]


def _on_torsion(checked):
    code = _notes_of(checked)
    those = np.flatnonzero(code.torsion_over(checked))
    if not those.size:
        return []
    row = int(those[np.round(checked.torsion[those], 9).argmax()])  # the first of equal ones
    where = "" if checked.typed_loads else f" in {checked.loads[checked.torsion_by[row]].name}"
    share = f"{units.fmt(100 * checked.torsion[row], 2)} % of the steel's strength in shear"
    if len(those) == 1:
        return [f"Torsion takes {share} in member {checked.ids[row]}{where}, which no check has in "
                "it."]
    return [f"Torsion takes up to {share}, in member {checked.ids[row]}{where}, which no check has "
            f"in it. It is {code.OVER} in {len(those)} members."]


# ---- the table ---------------------------------------------------------------------------

def table(checked, project):
    """A Table with a row to each member: its utilisation, what it comes from, and the ratio of
    each check, None if it doesn't ask anything of the member. Those that weren't checked are
    in it, with why."""
    columns = ["Member", "Section", "Material", "Class", "Utilisation", "Governing check", "Clause",
               "Combination", f"Along it ({units.unit('length')})",
               *(check.name for check in checked.checks)]
    rows, nothing, class_cell = [], [None] * len(checked.checks), _notes_of(checked).class_cell
    none = class_cell(checked, None)
    for mid, member in project.members.items():
        row = [mid, member.section, member.material]
        why = checked.left_out.get(mid)
        if why is not None:
            rows.append([*row, none, None, f"Not checked: {design.STATUS_TEXT[why].lower()}", "",
                         "", None, *nothing])
            continue
        outcome = checked.outcome(mid)
        x = None if outcome.x is None else units.to_display("length", outcome.x)
        ratios = checked.ratios[checked.row[mid]].tolist()
        rows.append([*row, class_cell(checked, outcome), outcome.ratio, outcome.check.name,
                     outcome.check.clause, checked.loads[outcome.k].name, x,
                     *(ratio or None for ratio in ratios)])
    return Table("Member checks", columns, rows,
                 "The utilisation is the highest of the checks' ratios: how much is asked of the "
                 "member, as a part of what it carries. Up to 1 it passes.",
                 (1, 2, *((3,) if isinstance(none, str) else ()), 5, 6, 7))


# ---- one member --------------------------------------------------------------------------

def calculation(checked, project, mid, key=None):
    """The lines on member ``mid``: what each check says, and the numbers behind the check
    ``key``, or the one that governs. ProjectError says why there are none."""
    if mid not in project.members:
        raise ProjectError(f"Member {mid} doesn't exist.")
    if mid in checked.left_out:
        raise ProjectError(left_out_text(project, mid, checked.left_out[mid]))
    member, governing = project.members[mid], checked.outcome(mid)
    counts = checked.class_name(governing)
    lines = [f"Member {mid}: {member.section}, {member.material}{', ' if counts else ''}{counts}.",
             f"It {'passes' if checked.passes[checked.row[mid]] else 'fails'}: its utilisation is "
             f"{ratio_text(governing.ratio)}.",
             "", f"CHECKS TO {CODES[checked.code].name}"]
    outcomes = [checked.outcome(mid, check.key) for check in checked.checks]
    for outcome in outcomes:
        if outcome.ratio >= LEAST:
            lines.append(f"{outcome.check.name} ({outcome.check.clause}): "
                         f"{ratio_text(outcome.ratio)}{where_text(checked, mid, outcome)}")
    if any(0 < outcome.ratio < LEAST for outcome in outcomes):
        lines.append(f"The others come to less than {LEAST:g}.")
    if governing.ratio == 0:
        lines.append("Nothing acts on it.")
    asked = governing if key is None else checked.outcome(mid, key)
    terms, _ = checked.terms(mid, asked.check.key)
    if not terms or (key is None and governing.ratio == 0):
        return lines
    title, code = f"{asked.check.name.upper()} ({asked.check.clause})", _notes_of(checked)
    first = [text for text in (code.on_forces(checked, asked), code.on_axes(checked, mid)) if text]
    return [*lines, "", f"{title}{where_text(checked, mid, asked)}", *first,
            *_aligned([*checked.given(mid), *terms])]


def _aligned(terms):
    """``terms`` a line each: the symbols, the values and the formulas in columns."""
    rows = [(formula_text(term.symbol), value_text(term), formula_text(term.formula))
            for term in terms]
    wide = [max(_width(row[column]) for row in rows) for column in range(2)]
    return ["  ".join((*(cell + " " * (size - _width(cell))
                         for cell, size in zip(row, wide, strict=False)), row[2])).rstrip()
            for row in rows]


def _width(text):
    """How many columns ``text`` takes: the bar over λ̄ takes none."""
    return int(np.sum([not unicodedata.combining(letter) for letter in text]))

"""What the checks of a project's members come to, in words and tables, for any front end: the
summary() of all of them with its notes(), a table() with a row to each member, and the
calculation() of one.

They are made of a Checked (flexus.app.checks) and its project when they are asked for, in the
units in use then.
"""

from __future__ import annotations

import math
import re
import unicodedata

import numpy as np

from ..core import units
from ..core.design import en1993
from ..core.design.curves import cornerless, how_made
from ..core.model.common import ProjectError, spanned
from ..core.model.design import CODES
from ..core.model.project import listed
from . import design
from .loads import OUTDATED, outdated
from .reports import few
from .results import Table

__all__ = ["calculation", "check_text", "formula_text", "left_out_text", "notes", "ratio_text",
           "summary", "sway_text", "table", "value_text", "verdict", "where_text"]

#: The checks that don't go by the class of a section.
UNCLASSED = ("tension", "shear_z", "shear_y")
#: How many sections, members that fail, and reasons not to check some, the summary lists.
MOST_SECTIONS, MOST_FAILING, MOST_DOUBTS = 10, 8, 3
#: Ratios below this aren't listed for a member, and torsion that takes more than this part of a
#: section's strength in shear is worth a note.
LEAST, TORSION = 0.005, 0.05
#: What steel is, to EN 1993-1-1: how stiff (3.2.6, and what others take it to be), how strong at
#: the most (3.2.1), and how thick at the least (1.1.2).
STIFFNESS, STRONGEST, THINNEST = (190e9, 215e9), 460e6, 3e-3
#: The factor from which on a frame may be taken not to sway (5.2.1(3)), and the one below which
#: the moments that swaying adds can't be told from it (5.2.2(5)).
STIFF, SLACK = 10, 3
#: The factor that is found may be too high (flexus.fea.analyses.sway): it is surely STIFF or more
#: from the first of these on, and from the second where a member can buckle by itself first.
SURE, SURE_THEN = 12, 20
#: A joint moves along an axis if more than this part of how far it goes is along that.
MOSTLY = 0.9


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


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _members(mids):
    """``mids`` at the start of a sentence, and whether they are one member."""
    text = spanned("member", mids)
    return text[:1].upper() + text[1:], len(mids) == 1


# ---- the summary -------------------------------------------------------------------------

def summary(checked, project):
    """Plain-language lines on the checks of all the members, with the notes() last."""
    total, count = len(project.members), len(checked.ids)
    those = _count(count, "member") if count == total else f"{count} of {total} members"
    lines = [f"{project.title}: {those} checked to {CODES[checked.code].name}."]
    if not checked.typed_loads:
        lines.append(f"Loads: {_count(len(checked.loads), 'strength combination')}, "
                     f"{few([loads.name for loads in checked.loads])}.")
    lines += ["", "MEMBER CHECKS", verdict(checked), *_of_sections(checked, project)]
    sways = sway_text(checked)
    if sways:
        lines += ["", "SWAY", sways]
    return [*lines, "", "NOTES", *(f"• {note}" for note in notes(checked, project))]


def verdict(checked):
    """Whether the members pass, which fail, and how many weren't checked, in a line."""
    failing, count, others = checked.failing, len(checked.ids), len(checked.left_out)
    if not failing:
        text = f"Member {checked.ids[0]} passes." if count == 1 else f"All {count} pass."
    elif count == 1:
        text = f"Member {checked.ids[0]} fails."
    elif len(failing) > MOST_FAILING:
        text = (f"{len(failing)} of {count} fail, the worst of them members "
                f"{listed(failing[:MOST_FAILING])}.")
    else:
        text = (f"{len(failing)} of {count} fail: member{'' if len(failing) == 1 else 's'} "
                f"{listed(failing)}.")
    if not others:
        return text
    return f"{text} {_count(others, 'member')} {'was' if others == 1 else 'were'}n't checked."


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
    """How near the frame, or a part of it, is to swaying over (5.2.1), and what that means for
    the checks, or "" if no load can make it sway."""
    sway, k = checked.sway, _nearest(checked.sway)
    factor, first = float(sway.factors[k]), sway.first[k]
    # The analysis takes Z to be up.
    lying = "" if sway.onto is None else (
        f"The loads press the frame, or a part of it, onto its supports{_along(sway.onto)}. Flexus "
        "takes Z to be up, and looks for a sway (αcr, 5.2.1) only in what comes down through "
        "members that rise. If this frame stands, draw it along Z.")
    if not math.isfinite(factor):
        return lying
    most = f"Node {sway.nodes[k]} moves the most{_along(sway.moves[k])}."
    loads = "the loads" if checked.typed_loads else f"the loads in {checked.loads[k].name}"
    if factor < 1:
        text = (f"The frame, or a part of it, sways over under {loads}, at {units.fmt(factor, 3)} "
                f"times them (αcr, 5.2.1). {most} It can't carry them: stiffen it or brace it.")
        return f"{text} {lying}".rstrip()
    unless = "" if first is None else f", unless member {first} buckles by itself before that"
    text = (f"The frame, or a part of it, would sway over at {units.fmt(factor, 3)} times {loads} "
            f"(αcr, 5.2.1){unless}. {most}")
    if factor >= (SURE if first is None else SURE_THEN):
        means = lying or (
            f"From {STIFF} on, what swaying adds to the moments may be left out, as it is here.")
        return f"{text} {means}"
    more = units.fmt(100 / (factor - 1), 2)  # 1 / (1 - 1 / αcr) - 1
    if factor < SLACK:
        means = (f"Below {SLACK}, what swaying adds to the moments takes an analysis that Flexus "
                 "can't do yet (5.2.2), so these checks don't say enough. Stiffen the frame or "
                 "brace it. For a simple one, it will also do to check the members that sway with "
                 "the buckling lengths of a buckling study (5.2.2(3)).")
    elif factor >= STIFF and first is not None:
        means = (f"If member {first} does buckle, the frame sways sooner, at as little as half of "
                 f"that. Below {STIFF}, what swaying adds to the moments counts (5.2.2), and these "
                 "checks leave it out. Look at a buckling study to see how near the frame is to "
                 "that.")
    else:
        below = (f"Below {STIFF}," if factor < STIFF else
                 f"That can be up to 15 % too high, and below {STIFF},")
        also = "" if first is None else f", and more if member {first} does buckle"
        means = (f"{below} what swaying adds to the moments counts: up to {more} % of those from "
                 f"sideways loads (5.2.2){also}. These checks leave it out, so stiffen the frame "
                 "or brace it, or allow for it.")
    return f"{text} {means} {lying}".rstrip()


def _nearest(sway):
    """The place of the combination to speak of: the one with the lowest factor, unless that is
    surely STIFF or more, and that of another isn't, as a member can buckle first there."""
    k = sway.lowest
    if sway.first[k] is None and sway.factors[k] >= SURE:
        unsure = [other for other, first in enumerate(sway.first)
                  if first is not None and sway.factors[other] < SURE_THEN]
        k = min(unsure, key=lambda other: sway.factors[other], default=k)
    return k


def _along(move):
    """Which way a joint goes that ``move``s, (3,): ", along Y", or "" if that is no axis."""
    axis = int(np.abs(move).argmax())
    return f", along {'XYZ'[axis]}" if abs(move[axis]) > MOSTLY else ""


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
    found += _on_sections(checked, project) + _on_steel(checked, project)
    found += _on_torsion(checked)
    return [*found, "The checks leave out joints, bolt holes, torsion, loads that crush a web, the "
                    "frame's imperfections (5.3.2), deflections and fatigue. A qualified engineer "
                    "has to look at the results."]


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
    who, one = _members(mids)
    return [f"{who} {'was' if one else 'were'}n't checked: the checks cover {design.COVERED} so "
            "far."]


def _no_strength(project, mids):
    found = {}
    for mid in mids:
        found.setdefault(project.members[mid].material, []).append(mid)
    lines = []
    for name, those in found.items():
        who, one = _members(those)
        thick = " for parts as thick as theirs" if project.materials[name].bands else ""
        lines.append(f"{who} {'was' if one else 'were'}n't checked: {name} has no strength"
                     f"{thick.replace('theirs', 'its') if one else thick}. Give it a steel grade, "
                     "or type its strength.")
    return lines


def _no_length(project, mids):
    who, one = _members(mids)
    those = set(mids)
    doubts = [doubt for doubt in design.doubts(project) if those & set(doubt.members)]
    lines = [f"{who} {'was' if one else 'were'}n't checked, as {'its' if one else 'their'} "
             "buckling lengths need a look first."]
    if doubts:
        lines[0] += f" {design.doubt_text(project, doubts[0])}"
    lines += [design.doubt_text(project, doubt) for doubt in doubts[1:MOST_DOUBTS]]
    if len(doubts) > MOST_DOUBTS:
        rest = {mid for doubt in doubts[MOST_DOUBTS:] for mid in doubt.members}
        lines.append(f"{_count(len(rest), 'more member')} "
                     f"{'has' if len(rest) == 1 else 'have'} a buckling length to look at.")
    return lines


_LEFT_OUT = {design.SECTION: _no_section, design.STRENGTH: _no_strength,
             design.LENGTH: _no_length}


def _on_sections(checked, project):
    """On sections with slender or thin parts, and those whose corners aren't known."""
    found, slender = [], []
    for mid in checked.ids:
        outcome = checked.outcome(mid)
        if outcome.cls == 4 and outcome.check.key not in UNCLASSED:
            slender.append(mid)
    if slender:
        who, one = _members(slender)
        tubes = [project.sections[project.members[mid].section].shape == "pipe" for mid in slender]
        lower = "a lower strength for the steel, that at which the section is of class 3 (5.5.2(9))"
        if all(tubes):
            how = f"The checks took {lower}."
        else:
            how = (f"The checks of cross-sections took {lower}. Those of buckling took the part of "
                   "the section that still acts (EN 1993-1-5, 4.4)"
                   f"{', but in round tubes the lower strength' if any(tubes) else ''}.")
        found.append(f"{who} {'counts' if one else 'count'} as class 4: a part of the section is "
                     f"so slender that it buckles before the steel yields. {how}")
    webs = [mid for mid in checked.which(en1993.slender_webs) if _sheared(checked, mid)]
    if webs:
        who, one = _members(webs)
        found.append(f"{who} {'has' if one else 'have'} a web so slender that shear can buckle it. "
                     f"{'It' if one else 'Each'} needs stiffeners at its supports, which the "
                     "checks count on (EN 1993-1-5, 5.1).")
    thin = [mid for mid in checked.ids if _thinnest(project, mid) < THINNEST * (1 - 1e-9)]
    if thin:
        who, one = _members(thin)
        found.append(f"{who} {'has' if one else 'have'} parts thinner than "
                     f"{units.fmt_display('dim', THINNEST)} {units.unit('dim')}, which EN 1993-1-1 "
                     "isn't for (1.1.2).")
    rounder = [name for name in dict.fromkeys(project.members[mid].section for mid in checked.ids)
               if cornerless(project.sections[name]) and how_made(project.sections[name]) == "cold"]
    if rounder:
        one = len(rounder) == 1
        found.append(f"The corner radii of {few(rounder)} aren't typed. The checks took those of "
                     f"{'a cold formed tube' if one else 'cold formed tubes'} (EN 10219-2), with a "
                     "little less steel than the analysis has. Type the radii, or say that "
                     f"{'it is' if one else 'they are'} hot finished.")
    return found


def _sheared(checked, mid):
    """Whether the member ``mid`` has any shear to speak of."""
    ratios = checked.ratios[checked.row[mid]]
    return max(ratios[checked.columns[key]] for key in ("shear_z", "shear_y")) >= LEAST


def _thinnest(project, mid):
    sizes = project.sections[project.members[mid].section].params
    return min(sizes[name] for name in ("t", "tw", "tf") if name in sizes)


def _on_steel(checked, project):
    """On materials that aren't what the code takes steel to be."""
    found, (least, most) = [], STIFFNESS
    for name in dict.fromkeys(project.members[mid].material for mid in checked.ids):
        material = project.materials[name]
        if not least <= material.E <= most:
            found.append(f"{name} isn't as stiff as steel is: its E is "
                         f"{units.fmt_display('modulus', material.E)} "
                         f"{units.unit('modulus')}. The checks are for steel alone.")
        if material.bands[0].fy > STRONGEST * (1 + 1e-9):
            found.append(f"{name} is stronger than S460, the strongest steel that EN 1993-1-1 is "
                         "for (3.2.1).")
    return found


def _on_torsion(checked):
    those = [mid for mid, its in zip(checked.ids, checked.torsion, strict=True) if its > TORSION]
    if not those:
        return []
    row = int(checked.torsion.argmax())
    where = "" if checked.typed_loads else f" in {checked.loads[checked.torsion_by[row]].name}"
    share = f"{units.fmt(100 * checked.torsion[row], 2)} % of the steel's strength in shear"
    if len(those) == 1:
        return [f"Torsion takes {share} in member {those[0]}{where}, which no check has in it."]
    return [f"Torsion takes up to {share}, in member {checked.ids[row]}{where}, which no check has "
            f"in it. It is over {100 * TORSION:g} % in {len(those)} members."]


# ---- the table ---------------------------------------------------------------------------

def table(checked, project):
    """A Table with a row to each member: its utilisation, what it comes from, and the ratio of
    each check, None if it doesn't ask anything of the member. Those that weren't checked are
    in it, with why."""
    columns = ["Member", "Section", "Material", "Class", "Utilisation", "Governing check", "Clause",
               "Combination", f"Along it ({units.unit('length')})",
               *(check.name for check in checked.checks)]
    rows, nothing = [], [None] * len(checked.checks)
    for mid, member in project.members.items():
        row = [mid, member.section, member.material]
        why = checked.left_out.get(mid)
        if why is not None:
            rows.append([*row, None, None, f"Not checked: {design.STATUS_TEXT[why].lower()}", "",
                         "", None, *nothing])
            continue
        outcome = checked.outcome(mid)
        x = None if outcome.x is None else units.to_display("length", outcome.x)
        ratios = checked.ratios[checked.row[mid]].tolist()
        rows.append([*row, outcome.cls, outcome.ratio, outcome.check.name, outcome.check.clause,
                     checked.loads[outcome.k].name, x, *(ratio or None for ratio in ratios)])
    return Table("Member checks", columns, rows,
                 "The utilisation is the highest of the checks' ratios: how much is asked of the "
                 "member, as a part of what it carries. Up to 1 it passes.", (1, 2, 5, 6, 7))


# ---- one member --------------------------------------------------------------------------

def calculation(checked, project, mid, key=None):
    """The lines on member ``mid``: what each check says, and the numbers behind the check
    ``key``, or the one that governs. ProjectError says why there are none."""
    if mid not in project.members:
        raise ProjectError(f"Member {mid} doesn't exist.")
    if mid in checked.left_out:
        raise ProjectError(left_out_text(project, mid, checked.left_out[mid]))
    member, governing = project.members[mid], checked.outcome(mid)
    lines = [f"Member {mid}: {member.section}, {member.material}, class {governing.cls}.",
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
    title = f"{asked.check.name.upper()} ({asked.check.clause})"
    return [*lines, "", f"{title}{where_text(checked, mid, asked)}",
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

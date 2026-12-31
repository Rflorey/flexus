"""What there is to say of the checks to EN 1993-1-1:2005 in its own words."""

from __future__ import annotations

import math

import numpy as np

from ...core import units
from ...core.design import en1993
from ...core.design.curves import cornerless, how_made
from ..reports import few
from .words import LEAST, lying, members, moves, not_steel, the_loads

__all__ = ["LEAVES_OUT", "OVER", "SWAY", "class_cell", "on_axes", "on_forces", "on_sections",
           "on_steel", "sway", "torsion_over"]

SWAY = "SWAY"
LEAVES_OUT = ("The checks leave out joints, bolt holes, torsion, loads that crush a web, the "
              "frame's imperfections (5.3.2), deflections and fatigue. A qualified engineer has to "
              "look at the results.")
#: Torsion that takes more than this part of a section's strength in shear is worth a note.
TORSION = 0.05
OVER = f"over {100 * TORSION:g} %"
#: The checks that don't go by the class of a section.
UNCLASSED = ("tension", "shear_z", "shear_y")
#: What steel is, to EN 1993-1-1: how strong at the most (3.2.1), and how thick at the least
#: (1.1.2).
STRONGEST, THINNEST = 460e6, 3e-3
#: The factor from which on a frame may be taken not to sway (5.2.1(3)), and the one below which
#: the moments that swaying adds can't be told from it (5.2.2(5)).
STIFF, SLACK = 10, 3
#: The factor that is found may be too high (flexus.fea.analyses.sway): it is surely STIFF or more
#: from the first of these on, and from the second where a member can buckle by itself first.
SURE, SURE_THEN = 12, 20


def class_cell(checked, outcome):
    """The class of a section in an Outcome: its number, or None for None, that of a member that
    wasn't checked."""
    return None if outcome is None else outcome.cls


def sway(checked):
    """How near the frame, or a part of it, is to swaying over (5.2.1), and what that means for
    the checks, or "" if no load can make it sway."""
    sways, k = checked.sway, _nearest(checked.sway)
    factor, first = float(sways.factors[k]), sways.first[k]
    lies = lying(sways, "and looks for a sway (αcr, 5.2.1) only in what comes down through members "
                        "that rise")
    if not math.isfinite(factor):
        return lies
    most, loads = moves(sways.nodes[k], sways.moves[k]), the_loads(checked, k)
    most = f"{most[:1].upper()}{most[1:]}."
    if factor < 1:
        text = (f"The frame, or a part of it, sways over under {loads}, at {units.fmt(factor, 3)} "
                f"times them (αcr, 5.2.1). {most} It can't carry them: stiffen it or brace it.")
        return f"{text} {lies}".rstrip()
    unless = "" if first is None else f", unless member {first} buckles by itself before that"
    text = (f"The frame, or a part of it, would sway over at {units.fmt(factor, 3)} times {loads} "
            f"(αcr, 5.2.1){unless}. {most}")
    if factor >= (SURE if first is None else SURE_THEN):
        means = lies or (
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
    return f"{text} {means} {lies}".rstrip()


def _nearest(sways):
    """The place of the combination to speak of: the one with the lowest factor, unless that is
    surely STIFF or more, and that of another isn't, as a member can buckle first there."""
    k = sways.lowest
    if sways.first[k] is None and sways.factors[k] >= SURE:
        unsure = [other for other, first in enumerate(sways.first)
                  if first is not None and sways.factors[other] < SURE_THEN]
        k = min(unsure, key=lambda other: sways.factors[other], default=k)
    return k


def on_axes(checked, mid):
    """Nothing: the code's letters are those of the member's own axes."""
    return ""


def on_forces(checked, outcome):
    """Nothing: the forces are those that an analysis of the loads gives."""
    return ""


def on_sections(checked, project):
    """On sections with slender or thin parts, and those whose corners aren't known."""
    found, slender = [], []
    for mid in checked.ids:
        outcome = checked.outcome(mid)
        if outcome.cls == 4 and outcome.check.key not in UNCLASSED:
            slender.append(mid)
    if slender:
        who, one = members(slender)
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
        who, one = members(webs)
        found.append(f"{who} {'has' if one else 'have'} a web so slender that shear can buckle it. "
                     f"{'It' if one else 'Each'} needs stiffeners at its supports, which the "
                     "checks count on (EN 1993-1-5, 5.1).")
    thin = [mid for mid in checked.ids if _thinnest(project, mid) < THINNEST * (1 - 1e-9)]
    if thin:
        who, one = members(thin)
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


def on_steel(checked, project):
    """On materials that aren't what the code takes steel to be."""
    found = []
    for name in dict.fromkeys(project.members[mid].material for mid in checked.ids):
        material = project.materials[name]
        found += not_steel(name, material)
        if material.bands[0].fy > STRONGEST * (1 + 1e-9):
            found.append(f"{name} is stronger than S460, the strongest steel that EN 1993-1-1 is "
                         "for (3.2.1).")
    return found


def torsion_over(checked):
    """Whether the torsion in each member is more than may be left out, (members,)."""
    return np.asarray(checked.torsion) > TORSION

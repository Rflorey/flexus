"""What there is to say of the checks to AISC 360-22 in its own words, by LRFD or by ASD."""

from __future__ import annotations

import math

import numpy as np

from ...core import units
from ...core.design import aisc360
from ...core.design.curves import cornerless, how_made
from ...core.design.lengths import AXES
from ...core.design.steel import TUBE, I
from ...core.model.design import Design, MemberDesign
from .. import design
from ..reports import few
from .words import LEAST, count, lying, members, moves, not_steel, the_loads

__all__ = ["LEAVES_OUT", "OVER", "STRUTS", "SWAY", "class_cell", "floor", "on_axes", "on_forces",
           "on_sections", "on_steel", "sway", "torsion_over"]

SWAY = "SECOND-ORDER EFFECTS"
#: Where the code has how much a strut carries.
STRUTS = "E3, and no more than 0.9 of what buckles it in the analysis of chapter C"
LEAVES_OUT = ("The checks leave out joints, bolt holes, torsion, loads that crush a web, "
              "deflections and fatigue. A qualified engineer has to look at the results.")
#: The part of a section's strength in shear that torsion may take before it is worth a note, and
#: that of a tube's, up to which the code itself leaves it out (H3.2).
TORSION, TUBES = 0.05, 0.2
OVER = f"over {100 * TORSION:g} %, or {100 * TUBES:g} % of a tube's (H3.2),"
#: A frame that leans more than this many times as far for being pushed on is a slack one; and how
#: near to swaying over one that can't stand is taken to do that, and not to buckle somewhere.
SLACK, NEAR = 1.5, 1.1
#: A strut that has less than this part of its stiffness left for sagging makes the frame lean
#: further than its sway factor says, which goes by straight members.
SAGS = 0.9
_SAGS = ("That is with its struts straight: one that it squeezes sags, and the frame leans further "
         "for it, which the forces have.")
_PUSHED = " and with notional loads for columns that aren't quite upright"
#: The slenderness that the code advises against going over, in compression (E2) and in tension
#: (D1), and the yield strength of the strongest steels that it is for (A3.1).
COMPRESSED, PULLED, STRONGEST = 200.0, 300.0, 690e6


def class_cell(checked, outcome):
    """How a section counts in an Outcome: "compact", or "" where that doesn't matter, or for None,
    that of a member that wasn't checked."""
    return "" if outcome is None else checked.class_name(outcome)


def sway(checked):
    """What the forces are of: the frame as it leans (C2), and how far that takes it."""
    lost, sways = checked.unstable, checked.sway
    lies = lying(sways, "and takes for gravity loads, which the notional loads go with (C2.2b), "
                        "only those that press down along it")
    if lost:
        k, how = lost[0], "something in it buckles. A buckling study shows what."
        floor, most = sways.floor, NEAR * aisc360.times(Design(checked.code))
        if sways.factors[k] <= most:
            how = (f"it, or a part of it, sways over, and {moves(sways.nodes[k], sways.moves[k])}. "
                   "Stiffen it or brace it.")
        elif floor is not None and floor.k in lost and floor.factor <= most:
            k, how = floor.k, ("level beams that only each other hold sideways go over together. "
                               "Brace them, or put in the model what holds them.")
        more = "" if len(lost) == 1 else f" Nor can it under {count(len(lost) - 1, 'other')}."
        text = (f"The frame can't stand under {the_loads(checked, k)} as chapter C asks, with 0.8 "
                f"of its stiffness: {how}{more} The checks there go by the forces in the frame as "
                "it was drawn, so they say too little.")
        return f"{text} {lies}".rstrip()
    pushed = checked.leant.along.any()
    text = ("The forces are of the structure as it leans under its loads, with 0.8 of its "
            f"stiffness{_PUSHED if pushed else ''} (C2).")
    k = sways.lowest
    more = float(checked.leant.amplified[k])
    sags = f" {_SAGS}" if checked.leant.sags.min() < SAGS else ""
    if lies and more <= SLACK:
        return f"{text} {lies}"  # the most that it leans may not be what was found
    if units.fmt(more, 3) == "1":
        return f"{text} It leans no further than a first-order analysis says.{sags}"
    if not pushed and not lies:
        lies = ("It has no notional loads (C2.2b): Flexus takes Z to be up, and nothing presses "
                "the frame down along it.")
    where = f"under {the_loads(checked, k)}, where {moves(sways.nodes[k], sways.moves[k])}"
    text += (f" It leans up to about {units.fmt(more, 3)} times as far as a first-order analysis "
             f"says: {where}." if more < np.inf else f" It is close to swaying over {where}.")
    if more > SLACK:
        text += f" {'That is a lot: s' if more < np.inf else 'S'}tiffen it or brace it."
    return f"{text}{sags if more < np.inf else ''} {lies}".rstrip()


def floor(checked, times):
    """What the checks suppose of level beams that only each other hold sideways, and that would
    go so at ``times`` the loads with all of the frame's stiffness, and what to do. Chapter C asks
    for more than 1 times them: whether they hold goes by whether the frame stands in its
    analysis, if they are what is nearest to going over."""
    asked = aisc360.times(Design(checked.code))
    how = "0.8 of its stiffness and 1.6 times the loads" if checked.code == "aisc-asd" else (
        "0.8 of its stiffness")
    floor = checked.sway.floor
    fails = floor.k in checked.unstable and floor.factor <= NEAR * asked  # as sway() has it
    means = "they can't carry these loads as chapter C asks: brace them" if fails else "brace them"
    return (f"That is with all of the frame's stiffness: chapter C asks for {units.fmt(asked, 3)} "
            f"times the loads, as it takes {how}. Their buckling lengths take it that a floor, a "
            "roof or bracing holds them, but the forces are of the frame as it is drawn. If "
            f"something holds them, put it in the model. If nothing does, {means}.")


def on_axes(checked, mid):
    """Which of the member's own axes AISC's letters x and y are: "" for a round tube, which is as
    strong about any."""
    if mid in checked.which(lambda steel: np.full(len(steel.A), steel.kind == TUBE)):
        return ""
    strong, weak = "zy" if mid in checked.which(lambda steel: steel.turned) else "yz"
    return (f"Here x is the strong axis, the member's own {strong}, and y the weak one, its "
            f"{weak}.")


def on_forces(checked, outcome):
    """Which notional loads the forces of an Outcome have in them, a sentence, or "" for none."""
    x, y = outcome.along
    if not (x or y):
        return ""
    axis = "X" if not y else "Y" if not x else ""
    where = (f"along {'-' if x + y < 0 else ''}{axis}" if axis else
             f"{units.fmt(math.degrees(math.atan2(y, x)) % 360, 3)}° round from X towards Y")
    return (f"The forces have in them notional loads of {units.fmt(math.hypot(x, y), 2)} times the "
            f"gravity loads, {where} (C2.2b).")


def on_sections(checked, project):
    """On members and walls that are more slender than the code is for, members that count as held
    on their way, beams that may not carry loads on their top flange, and tubes whose walls count as
    thinner than they are called, or whose corners aren't known."""
    lengths, squeezed, pulled, held = design.lengths_of(project), [], [], []
    asked = checked.ratios[:, [checked.columns[key] for key in (
        "compression_strong", "compression_weak", "tension")]]
    for mid, (strong, weak, tension) in zip(checked.ids, asked.tolist(), strict=True):
        row = lengths.row[mid]
        if max(strong, weak) >= LEAST and np.nanmax(lengths.slenderness[row]) > COMPRESSED:
            squeezed.append(mid)
        elif tension >= LEAST and (lengths.length[row] / lengths.radius[row]).max() > PULLED:
            pulled.append(mid)
        short = lengths.length[row] < lengths.own[row] * (1 - 1e-6)
        if max(strong, weak) >= LEAST and (
                lengths.length_typed[row] & (lengths.length[row] > 0) & short).any():
            held.append(mid)
    found = []
    for mids, most, what, clause in ((squeezed, COMPRESSED, "compression", "E2"),
                                     (pulled, PULLED, "tension", "D1")):
        if mids:
            who, one = members(mids)
            found.append(f"{who} {'is' if one else 'are'} more slender than AISC 360 advises for "
                         f"{'a member' if one else 'members'} in {what}: over {most:g} ({clause}).")
    if held:
        who, one = members(held)
        typed, its, them, ends = (
            ("has a typed buckling length", "it is", "it", "its") if one else
            ("have typed buckling lengths", "they are", "them", "their"))
        found.append(f"{who} {typed} shorter than {its}, so the checks count on something that "
                     f"holds {them} on the way (C3). If only {ends} ends do, type k instead.")
    beams = _tender(checked, project, lengths)
    if beams:
        who, one = members(beams)
        found.append(f"{who} {'passes' if one else 'pass'} with {'its' if one else 'their'} loads "
                     "at mid-depth, which is where AISC 360 supposes them (F1), but may not if "
                     "the loads push on the flange that is in compression. Type a lower Cb for "
                     f"{'it' if one else 'them'} if they do.")
    walls = checked.which(lambda steel: steel.thin)
    if walls:
        who, one = members(walls)
        found.append(f"{who} {'is a tube' if one else 'are tubes'} with a wall thinner than AISC "
                     "360 has rules for (E7.2, F8). A lower strength was taken for the steel, that "
                     "at which they begin.")
    for webs, what in ((checked.which(_slim_web), "a web more slender than AISC 360 allows"),
                       (checked.which(_wide_web), "a slender web of more than 10 times the area of "
                                                  "a flange, which AISC 360 doesn't allow")):
        if webs:
            who, one = members(webs)
            found.append(f"{who} {'has' if one else 'have'} {what} (F13.2).")
    names = list(dict.fromkeys(project.members[mid].section for mid in checked.ids))
    thinner = [name for name in names
               if aisc360.designed(project.sections[name]) is not project.sections[name]]
    if thinner:
        found.append(f"The walls of {few(thinner)} count as 0.93 times as thick as they are "
                     "called, as AISC 360 has it for most tubes (B4.2). The checks went by that, "
                     "and so did the analysis for them.")
    rounder = [name for name in names
               if cornerless(project.sections[name]) and how_made(project.sections[name]) == "cold"]
    if rounder:
        found.append(f"The corner radii of {few(rounder)} aren't typed. The checks took "
                     f"{'its' if len(rounder) == 1 else 'their'} outer corners as round as AISC "
                     "does, twice the wall's thickness, with a little less steel than the analysis "
                     "has.")
    return found


def _tender(checked, project, lengths):
    """The beams that pass, but might not if the loads between the points that keep them from
    turning over push on the flange in compression: those that nobody typed a Cb of, nor that
    their loads are somewhere else."""
    lateral, combined = (checked.ratios[:, checked.columns[key]] for key in ("lateral", "combined"))
    length = np.nan_to_num(lengths.lateral[[lengths.row[mid] for mid in checked.ids]])
    chosen = Design(checked.code)

    def fails(steel, passes, lateral, combined, length):
        if steel.kind != I:
            return False
        left = aisc360.on_top(steel, np.where(length > 0, length, 1.0), chosen)
        more = np.where(length > 0, lateral * (1 / left - 1), 0.0)
        return passes & (np.maximum(lateral, combined) + more > 1 + 1e-9)

    found = []
    for mid in checked.which(fails, checked.passes, lateral, combined, length):
        typed = project.member_design.get(mid, MemberDesign())
        if (typed.moment_factor is None and typed.loads_at in (None, "top")
                and _loaded(project, lengths, mid)):
            found.append(mid)
    return found


def _loaded(project, lengths, mid):
    """Whether any load acts on the member ``mid``, or on those in line with it, between the points
    that keep it from turning over: other than weight, which acts at mid-depth."""
    axis = AXES[lengths.weak[lengths.row[mid]]]
    along, between = lengths.members(mid, axis), lengths.nodes(mid, axis)[1:-1]
    return any(not case.member_loads.keys().isdisjoint(along)
               or not case.node_loads.keys().isdisjoint(between)
               for case in project.load_cases.values())


def _slim_web(steel):
    """Whether an I has a web that is more slender than any may be that has no stiffeners
    (F13.2)."""
    if steel.kind != I:
        return np.zeros(len(steel.A), dtype=bool)
    return steel.h / steel.tw > np.minimum(0.4 * steel.E / steel.Fy, 260.0)


def _wide_web(steel):
    """Whether an I has a slender web of more than 10 times the area of its compression flange
    (F13.2)."""
    if steel.kind != I:
        return np.zeros(len(steel.A), dtype=bool)
    slender = steel.h / steel.tw > 5.70 * np.sqrt(steel.E / steel.Fy)
    return slender & (steel.h * steel.tw > 10 * steel.bf * steel.tf * (1 + 1e-9))


def on_steel(checked, project):
    """On materials that aren't what the code takes steel to be, or whose tensile strength isn't
    known."""
    found, pulled = [], checked.ratios[:, checked.columns["tension"]] >= LEAST
    names = [project.members[mid].material for mid in checked.ids]
    for name in dict.fromkeys(names):
        material = project.materials[name]
        found += not_steel(name, material)
        if material.bands[0].fy > STRONGEST * (1 + 1e-9):
            found.append(f"{name} is stronger than the steels that AISC 360 is for (A3.1).")
        unknown = any(band.fu is None for band in material.bands)
        if unknown and any(its == name and pulls for its, pulls in zip(names, pulled, strict=True)):
            found.append(f"{name} has no tensile strength, so the checks can't say whether its "
                         "members break before they yield (D2).")
    return found


def torsion_over(checked):
    """Whether the torsion in each member is more than may be left out, (members,)."""
    tubes = set(checked.which(lambda steel: np.full(len(steel.A), steel.kind != I)))
    most = np.array([TUBES if mid in tubes else TORSION for mid in checked.ids])
    return np.asarray(checked.torsion) > most

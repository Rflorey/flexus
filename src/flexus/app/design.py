"""What a project's design data comes to, for any front end: how long each member is when it
buckles, with the words that say about which axis and which way, what the checks of its design
code still need, and which members are ready for them.

The lengths are those of flexus.core.design.lengths. They are kept for the latest project asked
about, as an edit makes another project (flexus.app.session), so those of one never change: don't
ask for the lengths of a project that is in the middle of an edit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache

import numpy as np

from ..core import combinations
from ..core.design import grades
from ..core.design.lengths import AXES, survey
from ..core.model.design import CODES

__all__ = ["COVERED", "LENGTH", "Need", "READY", "SECTION", "STATUS_TEXT", "STRENGTH", "Used",
           "axis_heading", "axis_name", "cannot_turn_over", "covered", "family", "lengths_of",
           "needs", "status", "strength_in", "to_look_at", "way"]

#: Which way a member moves as it buckles, in words: none, for one that moves askew.
ASKEW, UP_DOWN, SIDEWAYS, ALONG_X, ALONG_Y = range(5)
WAYS = ("", "up and down", "sideways", "along X", "along Y")
#: A movement is called one of WAYS if it is within 15 degrees of it.
NEAR, FAR = math.cos(math.radians(15.0)), math.sin(math.radians(15.0))
#: A member is level, for these words, if it rises by no more than 45 degrees.
LEVEL = math.sqrt(0.5) - 1e-9

#: The shapes that the checks cover so far, as a sentence lists them.
COVERED = "I and H sections, and round and rectangular tubes"
#: What a member is, for the checks: ready, or not, and why.
READY, STRENGTH, SECTION, LENGTH = "ready", "strength", "section", "length"
STATUS_TEXT = {READY: "Ready to check", STRENGTH: "No strength", SECTION: "Section not covered yet",
               LENGTH: "Buckling length to look at"}

#: The latest project asked about, with what was worked out for it: one tuple of each, as an
#: analysis may ask from a thread of its own.
_latest = {"lengths": (None, None), "ways": (None, None), "status": (None, None)}


def _once(name, project, work_out):
    known = _latest[name]
    if known[0] is not project:
        known = _latest[name] = (project, work_out(project))
    return known[1]


def lengths_of(project):
    """The Lengths of ``project``'s members (flexus.core.design.lengths)."""
    return _once("lengths", project, survey)


def to_look_at(project):
    """The members whose buckling length a person should look at, in the project's order."""
    lines = lengths_of(project)
    return [lines.ids[row] for row in np.flatnonzero(lines.to_look_at.any(axis=1))]


# ---- words -------------------------------------------------------------------------------

def _ways(project):
    """Which of WAYS each member moves when it buckles about each axis, (M, 2), and which
    members are level, (M,)."""
    lines = lengths_of(project)
    level = np.hypot(lines.along[:, 0], lines.along[:, 1])
    x, y, z = np.moveaxis(np.abs(lines.ways), 2, 0)
    flat, across = level >= LEVEL, np.hypot(x, y)
    ways = np.full(x.shape, ASKEW)
    # What moves up the most, square to a member on a slope, rises by as much as it is level.
    ways[flat[:, None] & (z >= NEAR * level[:, None])] = UP_DOWN
    ways[flat[:, None] & (z <= FAR * level[:, None])] = SIDEWAYS
    ways[~flat[:, None] & (x >= NEAR * across)] = ALONG_X
    ways[~flat[:, None] & (y >= NEAR * across)] = ALONG_Y
    return ways, flat


def way(project, mid, axis):
    """Which way member ``mid`` moves when it buckles about ``axis`` ("y" or "z"): "up and down"
    or "sideways", or for a steep one, as a column, "along X" or "along Y". "" if it is askew
    to all of them, as a member that is rolled by 45 degrees moves."""
    ways, _ = _once("ways", project, _ways)
    return WAYS[ways[lengths_of(project).row[mid], AXES.index(axis)]]


def family(project):
    """Whose words the design data is in: "en" or "aisc", as the project's design code, or "" if
    it has none."""
    return project.design.family


def _stronger(project):
    """The axis (0 or 1) that each member is the stronger about, or -1 if neither, (M,)."""
    weak = lengths_of(project).weak
    return np.where(weak < 0, -1, 1 - weak)


def axis_name(project, mid, axis):
    """What an axis of member ``mid`` is called: "About y", or in AISC 360's words, "Strong axis
    (y)" or "Weak axis (z)". The principal axes of an angle are u and v."""
    letter = axis
    if project.sections[project.members[mid].section].principal_angle:
        letter = {"y": "u", "z": "v"}[axis]
    strong = _stronger(project)[lengths_of(project).row[mid]]
    if family(project) != "aisc" or strong < 0:
        return f"About {letter}"
    return f"{'Strong' if AXES[strong] == axis else 'Weak'} axis ({letter})"


def axis_heading(project, axis):
    """What an axis is called over the lengths of all the members: "About z, sideways". It says
    what is so for every member: which way only if all the level ones move the same way, and
    the strong axis only if it is that of all of them."""
    ways, flat = _once("ways", project, _ways)
    column = AXES.index(axis)
    moved = ways[flat if flat.any() else slice(None), column]
    same = moved[0] if len(moved) and (moved == moved[0]).all() else ASKEW
    name = f"About {axis}"
    if family(project) == "aisc":
        strong = _stronger(project)
        strong = strong[strong >= 0]
        if len(strong) and (strong == strong[0]).all():
            name = f"{'Strong' if strong[0] == column else 'Weak'} axis ({axis})"
    return f"{name}, {WAYS[same]}" if same else name


#: What beams of the sections that don't turn over as they bend are called, by their shape: those
#: of a tube or a bar that is as strong about either axis (Lengths.weak).
STEADY = {"pipe": "Round tubes", "box": "Square tubes", "circle": "Round bars",
          "rectangle": "Square bars"}


def cannot_turn_over(section):
    """Why there is no length for lateral-torsional buckling of a ``section`` (a SectionDef) that
    doesn't buckle that way."""
    return f"{STEADY.get(section.shape, 'Sections like this')} don't buckle this way."


# ---- strengths ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Used:
    """The strengths that a material has in a project: the ``band`` (grades.Band) of its weakest
    member's section, or None if that is thicker than any of them allows, and the part that
    says so: how thick it is (m), what it is called and the section it is of, (0.0107,
    "flange", "IPE 300"). The thickness is None where it isn't known, or where no member is of
    the material, whose thinnest parts' strengths they are then."""

    band: grades.Band | None
    thickness: float | None = None
    part: str = ""
    section: str = ""


def strength_in(project, name):
    """The Used strengths of the material ``name``, or None if it has none."""
    bands = project.materials[name].bands
    if not bands:
        return None
    sections = dict.fromkeys(m.section for m in project.members.values() if m.material == name)
    found = [Used(bands[0])]
    for section in sections:
        thickness, part = grades.thickest(project.sections[section])
        found.append(Used(grades.band_for(bands, thickness), thickness, part, section))
    # Of the sections with the same strengths, the one with the thickest part says why.
    return min(found[1:] or found, key=lambda used: (
        used.band.fy if used.band else -1.0, -(used.thickness or 0.0)))


# ---- what the checks need ----------------------------------------------------------------

@dataclass(frozen=True)
class Need:
    """Something that the checks need of the project: its ``name``, what there is of it
    (``text``, as "131 members" or "22 to look at"), and whether that is enough (``ok``). If
    not, ``tip`` says what to do, and ``entities`` are what to select for it, ("member", 25) or
    ("material", "Steel"), or if there are none, it is the combinations to generate."""

    name: str
    text: str
    ok: bool
    tip: str = ""
    entities: tuple = ()


def covered(section):
    """Whether the checks cover a section (a SectionDef) of this shape: an I or H with two equal
    flanges, or a round, square or rectangular tube."""
    p = section.params
    if section.shape == "i":
        return p.get("b2", p["b"]) == p["b"] and p.get("tf2", p["tf"]) == p["tf"]
    return section.shape in ("pipe", "box")


def _status(project):
    """{member: READY, or what it isn't ready for}, in the project's order."""
    @cache
    def kind(section, material):
        definition = project.sections[section]
        if not covered(definition):
            return SECTION
        return READY if project.materials[material].strength(definition) else STRENGTH

    lines = lengths_of(project)
    unsure = lines.to_look_at.any(axis=1).tolist()
    found = {}
    for (mid, member), look in zip(project.members.items(), unsure, strict=True):
        what = kind(member.section, member.material)
        found[mid] = LENGTH if what == READY and look else what
    return found


def status(project):
    """What each member is for the checks: {member: READY}, or the first thing it isn't ready
    for: SECTION, one that the checks don't cover, STRENGTH, a material without a strength for
    it, or LENGTH, a buckling length to look at."""
    return _once("status", project, _status)


def needs(project):
    """What the checks of the project's design code need, each a Need: the strength of every
    member's steel, a section that they cover, its buckling lengths, and combinations of the
    code's loads."""
    found, count = status(project), len(project.members)
    everyone = f"{count} member{'' if count == 1 else 's'}"
    if not count:
        everyone = "No members yet"
    by = {what: [mid for mid, its in found.items() if its == what]
          for what in (SECTION, STRENGTH)}
    unsure = to_look_at(project)
    parts = [_strength_need(project, everyone, by[STRENGTH]),
             Need("Sections", everyone, bool(count)),
             Need("Buckling lengths", everyone, bool(count))]
    if by[SECTION]:
        parts[1] = Need("Sections", f"{len(by[SECTION])} not covered yet", False,
                        f"The checks cover {COVERED} so far", _members(by[SECTION]))
    if unsure:
        parts[2] = Need("Buckling lengths", f"{len(unsure)} to look at", False,
                        "Select them", _members(unsure))
    return (*parts, _combinations_need(project))


def _members(mids):
    return tuple(("member", mid) for mid in mids)


def _strength_need(project, everyone, without):
    """The Need of a strength: of the materials that have none for the members ``without`` it."""
    if not without:
        return Need("Strength", everyone, bool(project.members))
    names = tuple(dict.fromkeys(project.members[mid].material for mid in without))
    some = f"{len(without)} member{'' if len(without) == 1 else 's'} without one"
    what = names[0] if len(names) == 1 else "each material"
    return Need("Strength", some, False, f"Give {what} a steel grade, or type its strength",
                tuple(("material", name) for name in names))


def _combinations_need(project):
    """The Need of strength combinations, from the loading code that goes with the design code."""
    name = "Combinations"
    there = project.envelope_combinations("strength")
    if not there:
        return Need(name, "None yet", False, "Generate the combinations of the loads")
    generated = [c for c in there.values() if c.generated]
    if not generated:
        return Need(name, f"{len(there)}, typed", True)
    wrong = [c for c in generated if not _goes_with(project.design.code, c.code)]
    source = _source(wrong[0].code if wrong else generated[0].code)
    typed = " and typed" if len(generated) < len(there) else ""
    text = f"{len(there)}, from {source}{typed}"
    if wrong:
        return Need(name, text, False, f"{CODES[project.design.code].name} goes with "
                                       f"{_loads_for(project.design.code)}. Generate them again")
    return Need(name, text, True)


def _source(code):
    """Where the combinations of a loading code (combinations.CODES) are from: "EN 1990", or "ASCE
    7-22"."""
    first, second = combinations.CODES[code].split(", ")
    return first if combinations.is_european(code) else second


def _goes_with(design, code):
    """Whether the combinations of the loading code ``code`` are ones for the design code
    ``design``. With no design code, any are."""
    if not design:
        return True
    if design == "en-1993":
        return combinations.is_european(code)
    return code.startswith("lrfd" if design == "aisc-lrfd" else "asd")


def _loads_for(design):
    return {"en-1993": "the combinations of EN 1990", "aisc-lrfd": "LRFD combinations",
            "aisc-asd": "ASD combinations"}[design]

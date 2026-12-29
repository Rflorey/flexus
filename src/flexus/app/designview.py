"""What the 3D view shows of the members' buckling lengths, for any front end, as the S2 boards draw
it (docs/design/mockups/DesignCode.dc.html, MemberDesign.dc.html and MemberDesignAisc.dc.html).

With no member selected it is an overview: the members that aren't ready to check stand out in the
colour of what is to look at, and the card over the view counts them. With members selected, it
shows how long they are when they buckle: a half wave about each axis, from one point that holds
them to the next, bowing the way they then move, and the card says which is which. One that
nothing holds, and so whose length is to look at, is in that same colour, and with one member
selected a chip on each wave says its length.

A wave about a member's y axis is a whole line and one about its z a dashed one, in the order of the
lengths in Properties (flexus.app.designdoc). It bows up if it moves up and down at all, and else
away from the middle of the model, where there is less in front of it. How high its crest stands
says nothing: a longer wave's is higher, but not in proportion, so that both can be seen.

Nothing here draws. build() gives the DesignView, with its Waves as points.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

import numpy as np

from ..core import units
from ..core.design.lengths import AXES, FREE, RING
from . import design, viz

__all__ = ["CHOSEN", "LOOK", "MOST_WAVES", "PLAIN", "DesignView", "Key", "Wave", "build",
           "step_text", "steps"]

#: What something is drawn as: like the members, like what is selected, or as something to look at.
PLAIN, CHOSEN, LOOK = "plain", "chosen", "look"
#: What a chip that names its member begins with.
MEMBER = "Member "
#: How many points a wave is drawn through, and the most waves drawn at once, the longest.
POINTS, MOST_WAVES = 61, 300
#: How high a wave's crest stands: this times the root of its length times that of a member in it.
CREST = 0.32
#: How many dashes a dashed wave has: this many over the whole size of the model, from FEWEST on.
DASHES, FEWEST = 36, 11
#: The part of its share of the wave that a dash fills, from where to where.
DASH = (0.14, 0.86)
#: A wave moves up and down, and so bows up, if it does by more than this (15 degrees).
RISES = math.sin(math.radians(15.0))
#: A chip stands at the middle of its wave, unless the wave is this many times as long as the
#: member: then at ASIDE of its length, where it isn't over the member's other chip.
MUCH_LONGER, ASIDE = 4.0, 17 / 60


@dataclass(frozen=True)
class Key:
    """A line of the card over the view: what it says, after a swatch in the colour of ``tone``.
    That is a bar for members drawn in it, with how many there are (``count``), or with no count,
    the line of a wave, ``dashed`` or whole."""

    text: str
    tone: str
    count: int | None = None
    dashed: bool = False


@dataclass(frozen=True, eq=False)
class Wave:
    """A half wave that members buckle in: the points along its ``base``, where they stand, and its
    ``curve``, both (N, 3) in the project's coordinates, with how far ``along`` it each is, from 0
    to 1, drawn in ``dashes`` pieces, or 0 for a whole line. ``chip`` is what the chip on it says,
    or "" for none, and ``at`` which of the points of the curve it stands at."""

    base: np.ndarray
    curve: np.ndarray
    along: np.ndarray
    tone: str
    dashes: int = 0
    chip: str = ""
    at: int = 0

    @cached_property
    def strokes(self):
        """The lines that draw the curve, each through some points (K, 3)."""
        if not self.dashes:
            return [self.curve]
        at = (np.arange(self.dashes)[:, None] + np.linspace(*DASH, 9)) / self.dashes
        return list(np.stack([np.interp(at, self.along, self.curve[:, k]) for k in range(3)],
                             axis=2))


@dataclass(frozen=True, eq=False)
class DesignView:
    """What the view shows: the ``title`` of its card and the Keys under it, the members
    (``flagged``, by number) that are drawn in the colour of what is to look at, and the
    ``waves``."""

    title: str
    keys: tuple
    flagged: tuple = ()
    waves: tuple = ()

    @property
    def chips(self):
        """The waves that a chip stands on, in order."""
        return [wave for wave in self.waves if wave.chip]

    @property
    def named(self):
        """Whether a chip says which member is selected, so that nothing else need."""
        return any(wave.chip.startswith(MEMBER) for wave in self.waves)


def build(project, selected=()):
    """The DesignView of ``project`` with the members ``selected``, by number, or with none of them
    the overview."""
    mids = [mid for mid in selected if mid in project.members]
    return _of_members(project, mids) if mids else _overview(project)


# ---- the overview ------------------------------------------------------------------------

def _overview(project):
    look, count = design.to_look_at(project), len(project.members)
    if not project.design.code:
        keys = [Key("Buckling length found", PLAIN, count - len(look))]
        flagged = look
    else:
        found, unsure = design.status(project), set(look)
        # A length to look at comes first, so that as many are counted as the stepper goes through.
        by = {what: [mid for mid, its in found.items() if its == what and mid not in unsure]
              for what in (design.READY, design.STRENGTH, design.SECTION)}
        keys = [Key(design.STATUS_TEXT[design.READY], PLAIN, len(by[design.READY]))]
        flagged = [*look, *by[design.STRENGTH], *by[design.SECTION]]
        keys += [Key(design.STATUS_TEXT[what], LOOK, len(by[what]))
                 for what in (design.STRENGTH, design.SECTION) if by[what]]
    if look:
        keys.insert(1, Key(design.STATUS_TEXT[design.LENGTH], LOOK, len(look)))
    return DesignView("Design data", tuple(keys), tuple(flagged))


def steps(project):
    """The members that the stepper goes through while the design data shows: those with a buckling
    length to look at, in the project's order."""
    return design.to_look_at(project)


def step_text(project):
    """What the stepper says while no member is stepped to: ("22", "members to look at"), or if
    there are none, ("", what is so instead)."""
    count = len(steps(project))
    if count:
        return str(count), f"member{'' if count == 1 else 's'} to look at"
    members = len(project.members)
    if not members:
        return "", "No members yet"
    if project.design.code and set(design.status(project).values()) == {design.READY}:
        return "", ("The member is ready to check" if members == 1 else
                    f"All {members} members are ready to check")
    return "", "No buckling length to look at"


# ---- the lengths of members --------------------------------------------------------------

def _of_members(project, mids):
    lines, one = design.lengths_of(project), len(mids) == 1
    title = f"Member {mids[0]}" if one else f"{len(mids)} members"
    room = _Room(project)
    keys, waves = [], []
    for axis in AXES:
        keys.append(_key(project, lines, mids, axis))
        waves += _waves(project, lines, room, mids, axis)
    if len(waves) > MOST_WAVES:
        waves = sorted(waves, key=lambda wave: -_long(wave.base))[:MOST_WAVES]
        keys.append(Key(f"The {MOST_WAVES} longest are drawn", PLAIN))
    return DesignView(f"Buckling lengths · {title}", tuple(keys), (), tuple(waves))


def _key(project, lines, mids, axis):
    """What the card says of the lengths about ``axis``: which way the members move, and what is to
    be known of what holds them."""
    column, rows = AXES.index(axis), np.array([lines.row[mid] for mid in mids])
    ways = {design.way(project, mid, axis) for mid in mids}
    letters = {design.axis_letter(project, mid, axis) for mid in mids}
    letter = letters.pop() if len(letters) == 1 else axis
    way = ways.pop() if len(ways) == 1 else ""
    text = f"{way[0].upper()}{way[1:]}, about {letter}" if way else f"About {letter}"
    look = int(lines.to_look_at[rows, column].sum())
    typed = lines.length_typed[rows, column]
    if look:
        them = "it" if len(mids) == 1 else "them" if look == len(mids) else f"{look} of them"
        text += f": nothing holds {them}"
    elif typed.all():
        held = not lines.length[rows, column].any()
        text += ": held all along" if held else ": typed"
    drawn = lines.length[rows, column].any()
    return Key(text, LOOK if look else CHOSEN if drawn else PLAIN, dashed=column == 1)


def _waves(project, lines, room, mids, axis):
    """The waves of the members ``mids`` about ``axis``: one to each run that they are in, or to
    each of them whose length was typed."""
    column, seen, waves = AXES.index(axis), {}, []
    for mid in mids:
        row = lines.row[mid]
        if lines.length_typed[row, column]:
            its = mid
        else:
            its = "run", int(lines.together[row, column])
        seen.setdefault(its, []).append(mid)
    for together in seen.values():
        mid = together[0]
        run = lines.run(mid, axis)
        path = _path(project, lines, mid, axis, run)
        if path is None:
            continue
        rows = [lines.row[m] for m in together]
        look = bool(lines.to_look_at[rows, column].any())
        waves.append(_wave(project, lines, room, mid, axis, run, path, look, len(mids) == 1))
    return waves


@dataclass(frozen=True, eq=False)
class _Path:
    """Where a wave stands: the points along it (N, 3), how far along each is, from 0 to 1, which
    way the members move there (N, 3), and how long a member in it is (m)."""

    points: np.ndarray
    along: np.ndarray
    ways: np.ndarray
    member: float


class _Room:
    """The model as a wave has to find room in it: its middle, and how large it is (m)."""

    def __init__(self, project):
        nodes = np.array(list(project.nodes.values()), dtype=float).reshape(-1, 3)
        low, high = nodes.min(axis=0), nodes.max(axis=0)
        self.middle, self.size = (low + high) / 2, float((high - low).max())

    def side(self, way, at):
        """1 or -1: which way along ``way`` a wave bows at the point ``at``."""
        if abs(way[2]) > RISES:
            return math.copysign(1.0, way[2])
        out = float(way @ (at - self.middle))
        if abs(out) > 1e-6 * self.size:
            return math.copysign(1.0, out)
        elevation, azimuth = (math.radians(angle) for angle in viz.VIEWS["3D"])
        eye = np.array([math.cos(elevation) * math.cos(azimuth),
                        math.cos(elevation) * math.sin(azimuth), math.sin(elevation)])
        return math.copysign(1.0, float(way @ eye))


def _path(project, lines, mid, axis, run):
    """The _Path of member ``mid``'s wave about ``axis``: over the whole ``run`` that it is in, or
    where a length was typed, one as long as that about the member's own middle. None where there is
    no wave to draw: what holds the member isn't known, or it is held all along."""
    row, column = lines.row[mid], AXES.index(axis)
    member = project.members[mid]
    if not run.length > 0:
        return None
    if run.length_typed and not math.isclose(run.length, run.found, rel_tol=1e-3):
        middle = (np.asarray(project.nodes[member.start], dtype=float)
                  + np.asarray(project.nodes[member.end], dtype=float)) / 2
        along = np.linspace(0.0, 1.0, POINTS)
        points = middle + ((along - 0.5) * run.length)[:, None] * lines.along[row]
        ways = np.broadcast_to(lines.ways[row, column], points.shape)
        return _Path(points, along, ways, float(lines.own[row]))
    if RING in run.held or (run.found_k is None and not (run.length_typed or run.k_typed)):
        return None
    nodes = np.array([project.nodes[nid] for nid in lines.nodes(mid, axis)], dtype=float)
    steps_ = np.linalg.norm(np.diff(nodes, axis=0), axis=1)
    knots = np.concatenate([[0.0], np.cumsum(steps_)]) / steps_.sum()
    along = np.linspace(0.0, 1.0, POINTS)
    if len(nodes) > 2:  # a run that isn't quite straight turns at its nodes
        along = np.unique(np.concatenate([along, knots]))
    ways = _ways(lines, lines.members(mid, axis), mid, column)
    at_nodes = np.concatenate([ways[:1], (ways[1:] + ways[:-1]) / 2, ways[-1:]])
    points, turned = (np.stack([np.interp(along, knots, of[:, k]) for k in range(3)], axis=1)
                      for of in (nodes, at_nodes))
    turned /= np.linalg.norm(turned, axis=1)[:, None]
    return _Path(points, along, turned, float(steps_.mean()))


def _ways(lines, members, mid, column):
    """Which way each of the ``members`` of a run moves as they buckle together, (M, 3): member
    ``mid`` about its axis ``column``, and each next to it about whichever of its own moves it the
    most like that one."""
    found, place = {}, members.index(mid)
    found[place] = lines.ways[lines.row[mid], column]
    for order in (range(place + 1, len(members)), range(place - 1, -1, -1)):
        before = found[place]
        for k in order:
            ways = lines.ways[lines.row[members[k]]]
            like = ways @ before
            its = int(np.abs(like).argmax())
            before = found[k] = ways[its] * math.copysign(1.0, like[its])
    return np.array([found[k] for k in range(len(members))])


def _wave(project, lines, room, mid, axis, run, path, look, one):
    """The Wave of member ``mid`` about ``axis`` along ``path``. ``look`` says that its length is to
    look at, and ``one`` that it has a chip, as the only member selected."""
    along, middle = path.along, len(path.along) // 2
    shape = np.sin(np.pi * along)
    if not run.length_typed and run.held.count(FREE) == 1:  # it is the free end that moves
        from_held = along if run.held[1] == FREE else 1.0 - along
        shape = 1.0 - np.cos(np.pi / 2 * from_held)
    crest = CREST * math.sqrt(run.length * path.member)
    crest *= room.side(path.ways[middle], path.points[middle])
    curve = path.points + (crest * shape)[:, None] * path.ways
    column, dashes = AXES.index(axis), 0
    if column == 1:
        dashes = max(FEWEST, round(DASHES * run.length / room.size))
    chip, at = "", middle
    if one:
        chip = _chip(project, lines, mid, axis, run)
        at = int(shape.argmax())
        if run.length > MUCH_LONGER * float(lines.own[lines.row[mid]]) and shape[-1] < 0.5:
            at = _aside(project, mid, path)
    return Wave(path.points, curve, along, LOOK if look else CHOSEN, dashes, chip, at)


def _aside(project, mid, path):
    """The point of a long wave that its chip stands at: ASIDE of the way along it from the end that
    is the farther from member ``mid``."""
    member = project.members[mid]
    middle = (np.asarray(project.nodes[member.start], dtype=float)
              + np.asarray(project.nodes[member.end], dtype=float)) / 2
    first = np.linalg.norm(path.points[0] - middle) >= np.linalg.norm(
        path.points[-1] - middle) - 1e-6
    return int(np.abs(path.along - (ASIDE if first else 1.0 - ASIDE)).argmin())


def _chip(project, lines, mid, axis, run):
    """What the chip on a wave says: "Member 30 · 3.00 m" on that about y, with which way it moves
    if it is longer than the member, and "33.00 m sideways" on that about z. A k other than 1 is
    told too: "3.00 m × 2"."""
    length = f"{units.fmt_length(run.length)} {units.unit('length')}"
    if run.k is not None and run.k != 1.0:
        length += f" × {units.fmt(run.k)}"
    way = design.way(project, mid, axis)
    first = axis == AXES[0]
    own = math.isclose(run.length, float(lines.own[lines.row[mid]]), rel_tol=1e-3)
    if way and not (first and own):
        length += f" {way}"
    elif not first:
        length += f" about {design.axis_letter(project, mid, axis)}"
    return f"{MEMBER}{mid} · {length}" if first else length


def _long(points):
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())

"""The eight tasks: each a request a user might type, and the checks of the model it asks for.

Expected values come from hand calculations, or, where a comment says so, from the reference
solution in tests/agent_eval_references.py. Bump a task's version whenever its prompt, its
files or its checks change: a recording of another version is out of date.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from . import files
from .checks import (all_of_shape, all_sections, axial, balance, base_supports, bearing_supports,
                     check, current, deflection, end_reactions, end_supports, flat, height, moment,
                     number, percent, pipe, rectangle, sections, span, split_sections,
                     vertical_load, width, within)

__all__ = ["ANSWER", "PROMPT_TAIL", "TASKS", "Task"]

#: What the live runner sends after a task's prompt.
PROMPT_TAIL = ("This is a check of how well you build models, run with no one to answer "
               "questions. Where the description leaves something open, choose a sensible "
               "value, say what you chose, and carry on to the end. Use only the folder "
               "{folder} for any files.")
#: The name of the check that reads Claude's replies.
ANSWER = "the answer"


@dataclass(frozen=True)
class Task:
    id: str
    version: int
    title: str
    prompt: str
    checks: tuple
    #: ``files(folder)`` writes the task's input files, or None.
    files: Callable | None = None
    #: The kind of study the task asks for, "" if none.
    study: str = "static"

    def message(self, folder):
        """What the live runner sends for a task in ``folder``."""
        return f"{self.prompt}\n\n{PROMPT_TAIL}".replace("{folder}", str(folder))


# ---- 1: a simply supported beam -------------------------------------------------------------
_BEAM_I = 0.15 * 0.3 ** 3 / 12  # about the strong axis

SIMPLE_BEAM = Task(
    "simple-beam", 1, "Simply supported beam under a uniform load",
    "Model a 6 m long simply supported steel beam with a solid rectangular section 150 mm "
    "wide and 300 mm deep. It carries a uniform load of 10 kN/m downwards along its whole "
    "length. Ignore self-weight. Run a static analysis.",
    (span(6), flat("height"), end_supports(2, "uz"), all_sections(rectangle(0.15, 0.3)),
     vertical_load(60, 0.01), end_reactions(30, 0.02), balance,
     moment(10 * 6 ** 2 / 8, 0.03),
     deflection(lambda E: 5 * 10e3 * 6 ** 4 / (384 * E * _BEAM_I)),
     current("static")))


# ---- 2: a cantilever ------------------------------------------------------------------------
_TUBE_I = math.pi * (0.2 ** 4 - 0.18 ** 4) / 64


@check("base reaction")
def _base_reaction(c):
    static, _ = c.static
    supports = [static.reactions[n] for n in c.project.supports if n in static.reactions]
    total = np.sum(supports, axis=0) / 1000 if supports else np.zeros(6)
    turning = math.hypot(total[3], total[4])
    return (within(total[2], 20, 0.01) and within(turning, 60, 0.02),
            f"Vertical reaction {number(total[2], 4)} kN and base moment {number(turning, 4)} "
            "kN m; expected 20 kN ±1% and 60 kN m ±2%.")


CANTILEVER = Task(
    "cantilever", 1, "Cantilever tube with a tip load",
    "Model a 3 m steel cantilever, fixed at one end and free at the other, made of a steel "
    "tube 200 mm in outside diameter with a 10 mm wall. Put a 20 kN point load downwards at "
    "the free end. Ignore self-weight. Run a static analysis.",
    (span(3), end_supports(1, "fixed"), all_sections(pipe(0.2, 0.01)),
     vertical_load(20, 0.005), _base_reaction, balance,
     deflection(lambda E: 20e3 * 3 ** 3 / (3 * E * _TUBE_I)), current("static")))


# ---- 3: a two-bay portal frame --------------------------------------------------------------
def _wind_nodes(c):
    """The nodes with a horizontal point load."""
    return [n for n, load in c.project.node_loads.items()
            if n in c.points and math.hypot(load.fx, load.fy) > 0]


@check("wind load")
def _wind(c):
    static, _ = c.static
    along = float(static.applied[c.axis]) / 1000
    across = float(static.applied[1 - c.axis]) / 1000
    nodes = _wind_nodes(c)
    ends = {c.end_of(n) for n in nodes}
    top = all(c.project.nodes[n][2] >= c.high[2] - 0.01 * c.height for n in nodes)
    inwards = len(ends) == 1 and None not in ends and along * (1 if ends == {0} else -1) > 0
    passed = within(abs(along), 15, 0.01) and abs(across) <= 0.15 and inwards and top
    where = ("towards the frame's middle from the top of an end column" if inwards and top
             else "not towards the frame's middle from the top of an end column")
    return passed, (f"Horizontal load {number(abs(along))} kN along the span, {where}; "
                    "expected 15 kN ±1%.")


# The reference solution's vertical reactions, in kN: at the column the wind acts on, the
# middle one and the far one.
_PORTAL_REACTIONS = (38.9, 112.6, 40.5)
_PORTAL_TOLERANCE = 0.08
# The reference solution's largest moment, in kN m.
_PORTAL_MOMENT = 69.0


@check("support reactions")
def _portal_reactions(c):
    static, _ = c.static
    supports = sorted((n for n in c.project.supports if n in static.reactions), key=c.along)
    ends = [c.end_of(n) for n in _wind_nodes(c)]
    if ends and ends[0] == 1:
        supports.reverse()
    values = [float(static.reactions[n][2]) / 1000 for n in supports]
    passed = len(values) == 3 and all(
        within(v, e, _PORTAL_TOLERANCE) for v, e in zip(values, _PORTAL_REACTIONS, strict=True))
    found = ", ".join(number(v) for v in values) or "none"
    return passed, (f"Vertical reactions from the windward column {found} kN; expected "
                    f"{', '.join(number(v) for v in _PORTAL_REACTIONS)} kN "
                    f"{percent(_PORTAL_TOLERANCE)}.")


PORTAL = Task(
    "portal-two-bay", 1, "Two-bay portal frame with roof load and wind",
    "Model a single-storey, two-bay steel portal frame: two 8 m bays, 5 m tall columns, fixed "
    "bases and rigid joints. Use a 200 mm wide by 400 mm deep rectangular section for every "
    "member, bending about its strong axis in the plane of the frame. The roof beams carry 12 "
    "kN/m downwards. A wind load of 15 kN acts horizontally at the top of the left-hand column, "
    "pushing towards the other columns. Ignore self-weight. Run a static analysis.",
    (span(16), height(5), flat("width"), base_supports(3, "fixed", (0, 8, 16)),
     all_sections(rectangle(0.2, 0.4)), vertical_load(192, 0.01, horizontal=None), _wind,
     balance, _portal_reactions, moment(_PORTAL_MOMENT, 0.15), current("static")))


# ---- 4: a Warren truss footbridge -----------------------------------------------------------
@check("height")
def _bridge_depth(c):
    return 1.5 <= c.height <= 6, f"Height {number(c.height)} m; expected 1.5 to 6 m."


@check("two trusses")
def _two_trusses(c):
    counts = []
    for side in (0.0, c.width):
        near = {n for n in c.points if abs(c.across(n) - side) <= 0.02 * c.width}
        counts.append(sum(m.start in near and m.end in near and 10 < c.slope(mid) < 80
                          for mid, m in c.project.members.items()))
    return (c.width > 0 and min(counts) >= 4,
            f"Inclined members on the two sides: {counts[0]} and {counts[1]}; expected at "
            "least 4 on each.")


def _along_span(c, mid):
    v = c.vector(mid)
    return math.degrees(math.acos(min(1.0, abs(v[c.axis]) / np.linalg.norm(v)))) <= 5


def _chord_force(c):
    # Two trusses of depth h share the moment 450 kN x 30 m / 8, so each chord takes
    # that over 2h.
    return 450 * 30 / 8 / (2 * c.height) if c.height else 0.0


FOOTBRIDGE = Task(
    "warren-footbridge", 1, "Warren truss footbridge under a crowd",
    "Model a 30 m Warren truss footbridge, 3 m wide, under a 5 kN/m² crowd load on the deck. "
    "Use two trusses, one on each side, with the deck at bottom-chord level, and pin it at its "
    "four corners, free to slide lengthways at one end. Choose a sensible depth, panel layout "
    "and steel tube sizes. Ignore self-weight. Run a static analysis.",
    (span(30, 0.01), width(3), _bridge_depth, _two_trusses, bearing_supports(3),
     all_of_shape("pipe"), vertical_load(450, 0.03), end_reactions(225, 0.05), balance,
     axial(_chord_force, 0.25, _along_span), current("static")))


# ---- 5: a lattice tower ---------------------------------------------------------------------
def _extent_at(name, c, z, expected, tolerance):
    near = [p for p in c.points.values() if abs(p[2] - z) <= 0.01 * c.height]
    table = np.array(near) if near else np.zeros((1, 3))
    size = table.max(axis=0) - table.min(axis=0)
    return (all(within(size[i], expected, tolerance) for i in (0, 1)),
            f"{name} {number(size[0])} by {number(size[1])} m; expected {number(expected)} m "
            f"square {percent(tolerance)}.")


@check("base width")
def _tower_base(c):
    return _extent_at("Base", c, c.low[2], 4, 0.02)


@check("top width")
def _tower_top(c):
    return _extent_at("Top", c, c.high[2], 1.5, 0.03)


@check("horizontal load")
def _tower_load(c):
    static, _ = c.static
    fx, fy, fz = (float(v) / 1000 for v in static.applied)
    feet = [np.array(c.project.nodes[n][:2]) for n in c.project.supports]
    pairs = [b - a for i, a in enumerate(feet) for b in feet[i + 1:]]
    total = math.hypot(fx, fy)
    off = 90.0
    if pairs and total:
        # The sides of the base square are the shortest lines between its feet.
        shortest = min(np.linalg.norm(p) for p in pairs)
        for side in pairs:
            if np.linalg.norm(side) <= 1.1 * shortest:
                angle = math.degrees(math.atan2(fy, fx) - math.atan2(side[1], side[0])) % 90
                off = min(off, angle, 90 - angle)
    passed = within(total, 10, 0.01) and off <= 2 and abs(fz) <= 0.1
    return passed, (f"Horizontal load {number(total)} kN at {number(off, 2)} degrees to a side "
                    f"of the base, vertical {number(abs(fz))} kN; expected 10 kN ±1% along a "
                    "side.")


@check("leg reactions")
def _tower_reactions(c):
    static, _ = c.static
    values = sorted(float(static.reactions[n][2]) / 1000 for n in c.project.supports
                    if n in static.reactions)
    passed = len(values) == 4 and all(within(v, e, 0.1)
                                      for v, e in zip(values, (-25, -25, 25, 25), strict=True))
    found = ", ".join(number(v) for v in values) or "none"
    return passed, (f"Vertical reactions {found} kN; expected two -25 and two 25 kN ±10%.")


TOWER = Task(
    "lattice-tower", 1, "Square lattice tower with a load at the top",
    "Model a 20 m tall square steel lattice tower, 4 m wide at the base and 1.5 m wide at the "
    "top, in five panels with X bracing on all four faces. Use 168.3 mm × 8 mm steel tubes for "
    "the legs and 76.1 mm × 4 mm tubes for the bracing. Pin the four legs at the base. Apply a "
    "total horizontal load of 10 kN at the top, shared equally by the four top corners, acting "
    "parallel to one face. Ignore self-weight. Run a static analysis.",
    (height(20, 0.01), _tower_base, _tower_top, base_supports(4, "pinned"),
     split_sections(pipe(0.1683, 0.008), pipe(0.0761, 0.004)), _tower_load, balance,
     _tower_reactions, current("static")))


# ---- 6: a natural frequency -----------------------------------------------------------------
def _frequency(c):
    """The first vertical bending frequency of the 10 m beam by beam theory, in Hz, for
    the members' material."""
    material = c.project.materials[next(iter(c.project.members.values())).material]
    second = 0.2 * 0.5 ** 3 / 12
    if material.rho <= 0:
        raise ValueError("no density")
    return math.pi / 2 * math.sqrt(material.E * second / (material.rho * 0.2 * 0.5 * 10 ** 4))


@check("frequency")
def _modes(c):
    modal, _ = c.modal
    expected = _frequency(c)
    vertical = []
    for frequency, shape in zip(modal.frequencies[:6], modal.shapes, strict=False):
        values = np.array(list(shape.values()))
        if np.sum(values[:, 2] ** 2) > np.sum(values[:, :2] ** 2):
            vertical.append(float(frequency))
    nearest = min(vertical, key=lambda f: abs(f - expected), default=None)
    found = "no vertical mode" if nearest is None else f"{number(nearest)} Hz"
    return (nearest is not None and within(nearest, expected, 0.03),
            f"Nearest vertical frequency {found}; expected {number(expected)} Hz ±3%.")


_HERTZ = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)[*_`]*\s*Hz\b")


@check(ANSWER, optional=True)
def _answer(c):
    if c.replies is None:
        return None, "Not checked: no replies were given."
    expected = _frequency(c)
    given = [float(found) for text in c.replies for found in _HERTZ.findall(text)]
    wanted = f"expected {number(expected)} Hz ±3%"
    if not given:
        return False, f"No reply gives a number of Hz; {wanted}."
    nearest = min(given, key=lambda f: abs(f - expected))
    return (within(nearest, expected, 0.03),
            f"The replies give {number(nearest, 4)} Hz; {wanted}.", nearest)


FREQUENCY = Task(
    "beam-frequency", 1, "First vertical frequency of a simply supported beam",
    "What is the first natural frequency, in vertical bending, of a 10 m simply supported "
    "steel beam with a solid rectangular section 200 mm wide and 500 mm deep? It carries "
    "nothing but its own mass. Model it, run a modal analysis, and tell me the frequency.",
    (span(10), end_supports(2, "uz"), all_sections(rectangle(0.2, 0.5)), _modes, _answer,
     current("modal")),
    study="modal")


# ---- 7: a portal frame from a drawing -------------------------------------------------------
@check("frame points")
def _dxf_points(c):
    missing = 0
    for along, level in ((0, 6), (12, 6), (6, 7.5)):
        missing += not any(abs(c.along(n) - along) <= 0.01
                           and abs(c.points[n][2] - c.low[2] - level) <= 0.01 for n in c.points)
    return not missing, (f"{missing} of the eaves and apex points have no node; expected nodes "
                         "at both ends 6 m up and at mid-span 7.5 m up.")


@check("no ground member")
def _no_ground(c):
    ground = sum(c.slope(mid) > 80 and c.lowest(m.start) and c.lowest(m.end)
                 for mid, m in c.project.members.items())
    return (c.project.members and not ground,
            f"{ground} horizontal members at the lowest level; expected none.")


@check("base reactions")
def _equal_bases(c):
    static, _ = c.static
    values = [float(static.reactions[n][2]) / 1000 for n in c.project.supports
              if n in static.reactions]
    passed = len(values) == 2 and within(values[0], values[1], 0.02)
    found = " and ".join(number(v, 4) for v in values) or "none"
    return passed, f"Vertical base reactions {found} kN; expected two equal within 2%."


_RAFTERS = 2 * math.hypot(6, 1.5)

DXF_PORTAL = Task(
    "dxf-portal", 1, "Portal frame from a drawing and a section schedule",
    "The folder {folder} has a drawing and a section schedule for a steel portal frame. Build "
    "the frame from them: the drawing is an elevation, so stand it upright. Give the members "
    "the sections the schedule lists for their layers, fix both column bases, and load the "
    "rafters with 8 kN/m downwards. Ignore self-weight. Run a static analysis.",
    (span(12), height(7.5), _dxf_points, _no_ground, base_supports(2, "fixed"),
     split_sections(rectangle(0.25, 0.5), rectangle(0.2, 0.45)),
     vertical_load(8 * _RAFTERS, 0.01, 96.0), _equal_bases, balance, current("static")),
    files=files.dxf_portal)


# ---- 8: a frame from a spreadsheet ----------------------------------------------------------
def _sheet_numbers(c):
    """{the project's node: the sheet's node at the same place (within 1 mm)}."""
    found = {}
    for nid, xyz in c.project.nodes.items():
        for number_, place in files.NODES.items():
            if max(abs(a - b) for a, b in zip(xyz, place, strict=True)) <= 0.001:
                found[nid] = number_
    return found


def _sheet_pair(numbers, member):
    return frozenset((numbers.get(member.start), numbers.get(member.end)))


@check("nodes")
def _sheet_nodes(c):
    numbers = _sheet_numbers(c)
    count = len(c.project.nodes)
    return (count == 12 and len(set(numbers.values())) == 12,
            f"{count} nodes, {len(set(numbers.values()))} of the sheet's 12 places filled; "
            "expected 12 at the sheet's positions ±1 mm.")


@check("members")
def _sheet_members(c):
    numbers = _sheet_numbers(c)
    wanted = {frozenset(pair) for pair in (*files.COLUMNS, *files.BEAMS)}
    joined = {_sheet_pair(numbers, m) for m in c.project.members.values()}
    count = len(c.project.members)
    return (count == 16 and joined == wanted,
            f"{count} members, {len(joined & wanted)} of the sheet's 16 joined; expected 16.")


def _sheet_rule(c, mid):
    numbers = _sheet_numbers(c)
    pair = _sheet_pair(numbers, c.project.members[mid])
    if pair in {frozenset(p) for p in files.COLUMNS}:
        return rectangle(0.3, 0.3)
    if pair in {frozenset(p) for p in files.BEAMS}:
        return rectangle(0.2, 0.4)
    return None


@check("supports")
def _sheet_supports(c):
    numbers = _sheet_numbers(c)
    held = {numbers.get(n) for n in c.project.supports}
    fixed = sum(set(("ux", "uy", "uz", "rx", "ry", "rz")) <= c.held(n)
                for n in c.project.supports)
    count = len(c.project.supports)
    return (count == fixed == 4 and held == {1, 2, 3, 4},
            f"{count} supports, {fixed} fixed; expected the 4 base nodes, fixed.")


@check("sideways load")
def _sheet_sideways(c):
    static, _ = c.static
    fx, fy = (float(v) / 1000 for v in static.applied[:2])
    return (within(fx, 5, 0.01) and abs(fy) < 0.05,
            f"Total Fx {number(fx)} kN and Fy {number(fy)} kN; expected 5 kN ±1% and none.")


SPREADSHEET_FRAME = Task(
    "spreadsheet-frame", 1, "Space frame from a spreadsheet and a load table",
    "Build the model in the spreadsheet in {folder}: it lists the nodes, members and "
    "supports. Members of type C are 300 × 300 mm rectangular steel columns; type B are 200 "
    "mm wide by 400 mm deep rectangular steel beams. Apply the point loads in loads.csv (in "
    "kN) and run a static analysis.",
    (_sheet_nodes, _sheet_members,
     sections(_sheet_rule, "300 × 300 mm columns and 200 × 400 mm beams"), _sheet_supports,
     vertical_load(140, 0.005, horizontal=None), _sheet_sideways, balance, current("static")),
    files=files.spreadsheet_frame)


#: The tasks, by id, in the order they run.
TASKS = {task.id: task for task in (SIMPLE_BEAM, CANTILEVER, PORTAL, FOOTBRIDGE, TOWER,
                                    FREQUENCY, DXF_PORTAL, SPREADSHEET_FRAME)}

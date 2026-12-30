"""Scenes for a 3D view of a project and its results, as plain arrays, for any front end.

A Scene is what a view draws for a project: its members as line segments that know which
member they belong to, its nodes, and the supports and loads to draw glyphs for. A
FrameSequence moves and colours lines for a result, frame by frame: the deflected shape,
member stresses, a mode or buckling shape, and later load increments and time steps. A
front end turns these into its own objects once, then writes new points and colours into
them, so a new frame or exaggeration rebuilds nothing.

A deflected or mode shape is drawn as straight pieces through points sampled from each
analysis element's own shape functions (flexus.fea.shapes), about 8 pieces to a member. At
the default 8 elements per member, each element is one piece, straight between its
analysis nodes, as the Tk app draws it. A member split into fewer elements gets points
between its analysis nodes too, so it is drawn bending as its elements bend, not straight
from node to node.

In a view's Solid mode, the members are drawn as the solids their sections make
(flexus.app.solids): a Scene's ``solids`` say what each member's is, and a FrameSequence's
``solid`` carries the solid of its lines with how its points move and what colours them
(with_solid), the normal stress on its surface among them (normal_stress_sequence).

The rest is what a view does on the screen: VIEWS and fit_view place a camera, fit_clear
one that keeps the model from under the cards over the view, and screen_cache, pick and
readout find and describe what is under the pointer, through the front end's own camera.
Everything here is NumPy, with no UI toolkit, so it is tested without a display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from itertools import chain, product
from operator import attrgetter

import numpy as np

from ..core import units
from ..core.model.project import StudyLoads, support_type
from ..fea.shapes import BeamTable, sample_table
from . import solids

__all__ = ["DIVERGING", "LABEL_LIMIT", "SEGMENT_BUDGET", "STRESS_ENDS", "SUPPORT_KINDS", "VIEWS",
           "Arrows", "Camera", "Frame", "FrameSequence", "Lines", "ResultGeometry",
           "SamplePlan", "Scene", "ScreenCache", "SolidFrames", "auto_scale", "fit_clear",
           "fit_view", "loaded_geometry", "mode_sequence", "model_scene", "normal_stress_sequence",
           "pick", "pieces_per_element", "readout", "reference_size", "result_geometry",
           "screen_cache", "span", "static_sequence", "stress_sequence", "symmetric_limit",
           "to_screen", "view_pose", "with_loads", "with_solid"]

#: View name -> (elevation, azimuth) in degrees, the Tk app's views (flexus.gui.plots keeps
#: its own copy) and Left, from -X, which only the new app's view cube has. The eye looks
#: from the direction (cos e cos a, cos e sin a, sin e).
VIEWS = {"3D": (24.0, -58.0), "Front": (0.0, -90.0), "Top": (90.0, -90.0), "Side": (0.0, 0.0),
         "Left": (0.0, 180.0)}
#: A model is drawn no smaller than this share of its size to stand clear of the cards over the
#: view (fit_clear). Hiding a hundredth of it counts for as much as drawing it a quarter smaller,
#: and so does moving it by a quarter of the viewport.
LEAST_SIZE, HIDING_COSTS = 0.6, 25.0
#: A view that shows all it should stays as it is while it draws the model at least this share
#: of the size that fitting it again would.
GOOD_SIZE = 0.9
#: The kinds of support, as core.model.project.support_type names them, each drawn its own way.
SUPPORT_KINDS = ("Fixed", "Pinned", "Roller", "Custom")
#: A view labels every node, member and load while there are at most this many nodes and
#: members together. Above it, it labels none unless asked, as thousands of labels take
#: seconds to draw; labelling just what is selected there is still to come. The limit is
#: new: the Tk app labels everything, at any size, while its Labels box is ticked.
LABEL_LIMIT = 150
#: About how many straight pieces result_geometry draws a whole model with, unless told
#: otherwise. Each element is still drawn as one piece at least, so a model of more
#: elements than this is drawn with more.
SEGMENT_BUDGET = 100_000
#: The colour scale of a result whose values run either side of 0, as the normal stress on
#: the solids does: blue below, grey at 0, red above, as the SolidStress mockup draws it.
DIVERGING = ("coolwarm", 0.0, 1.0)
#: What the legend of the normal stress says at its top and its foot.
STRESS_ENDS = ("Tension", "Compression")

_GLOBAL_Z = np.array([0.0, 0.0, 1.0])


# ---- the model --------------------------------------------------------------------------

@dataclass(eq=False)
class Lines:
    """Straight segments between points, each one part of a member.

    The first ``len(node_ids)`` points are the project's nodes, which can be picked; the
    rest are points along the members. A segment's owner is the member it is part of, as an
    index into ``ids``. On a ResultGeometry each segment also knows the analysis element it
    lies along, for results given per element, such as stress.
    """

    points: np.ndarray      # (P, 3) metres
    segments: np.ndarray    # (S, 2) int64 indices into points
    owner: np.ndarray       # (S,) int64 indices into ids
    ids: list               # member ids
    node_ids: list          # the nodes the first points are
    element: np.ndarray | None = None  # (S,) int64 indices into a SamplePlan's beams


@dataclass(eq=False)
class Arrows:
    """Load arrows of one kind. Arrow i runs from ``tails[i]`` along ``vectors[i]``, already
    as long as it is drawn, and has one head, or two for a moment. Its owner is where its
    load is: an index into the scene's node_ids, or for a line load into its member ids."""

    kind: str               # "force", "moment" or "line_load"
    tails: np.ndarray       # (G, 3)
    vectors: np.ndarray     # (G, 3)
    heads: int
    owner: np.ndarray       # (G,) int64
    values: np.ndarray      # (L,) how large each load is, SI, times its factor in a combination
    lines: np.ndarray | None = None   # (L, 2, 3) for a line load, the line along its tails
    figures: int = 3        # how many figures the labels say the values with

    @property
    def labels(self):
        """[(position, text)]: each load's value, in the units shown now, at its far end: for a
        force where it starts, for a moment at its heads, for a line load halfway along its line.
        They are made when they are asked for, as a large model is drawn without any."""
        if self.lines is not None:
            ends = self.lines.mean(axis=1)
        else:
            ends = self.tails if self.heads == 1 else self.tails + self.vectors
        unit = units.unit(self.kind)
        return [(end, f"{units.fmt_display(self.kind, value, self.figures)} {unit}")
                for end, value in zip(ends, self.values, strict=True)]


@dataclass(eq=False)
class Scene:
    """A project as a view draws it, before any results.

    ``size`` sizes its glyphs and load arrows. It counts every node, as the Tk app's model
    view does. A result is drawn to its ResultGeometry's size, which counts only the
    members analysed.
    """

    title: str
    nodes: np.ndarray       # (N, 3) all of the project's nodes, in the order of node_ids
    node_ids: list
    members: Lines          # one segment per member, between the nodes above
    supports: dict          # support kind -> (k,) int64 indices into nodes
    loads: list             # [Arrows]
    span: float             # the model's largest extent, metres
    size: float             # what glyphs and load arrows are sized by (reference_size)
    solids: solids.Shapes | None = None  # the members' solids, in a view's Solid mode

    @property
    def label_count(self):
        """How many labels the model has: one for each node and each member."""
        return len(self.node_ids) + len(self.members.ids)

    @property
    def node_labels(self):
        """[(position, text)]: each node's number, at the node."""
        return [(point, str(nid)) for point, nid in zip(self.nodes, self.node_ids, strict=True)]

    @property
    def member_labels(self):
        """[(position, text)]: each member's number, at its middle."""
        lines = self.members
        middles = (lines.points[lines.segments[:, 0]] + lines.points[lines.segments[:, 1]]) / 2
        return [(point, str(mid)) for point, mid in zip(middles, lines.ids, strict=True)]


def span(points):
    """The largest extent of some points along X, Y or Z, or 1 m if they have none (no
    points, or all in one place), as the Tk app has it."""
    if not isinstance(points, np.ndarray):
        points = list(points)
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    extent = float((points.max(axis=0) - points.min(axis=0)).max()) if len(points) else 0.0
    return extent if extent > 0 else 1.0


def reference_size(points, segments):
    """The length glyphs, arrows and the automatic exaggeration go by.

    It is the span of ``points``, as in the Tk app, but no more than 2.5 times the median
    length of ``segments``, which are pairs of indices into the points. On a large model the
    span would draw an arrow across several members, and movements metres long.
    """
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    segments = np.asarray(segments, dtype=np.int64).reshape(-1, 2)
    whole = span(points)
    if not len(segments):
        return whole
    lengths = np.linalg.norm(points[segments[:, 1]] - points[segments[:, 0]], axis=1)
    typical = 2.5 * float(np.median(lengths))
    return min(whole, typical) if typical > 0 else whole


def auto_scale(peak, size):
    """The automatic exaggeration: the scale that draws the largest movement, ``peak``, at
    12% of ``size``, to two significant figures, or 1 if nothing moves. It is the Tk app's
    rule when ``size`` is the span of the nodes analysed. Give it a ResultGeometry's size
    instead, which is also no more than 2.5 member lengths, or a 150 m frame of 20,000 short
    members is drawn with movements of 18 m and folds up."""
    return float(f"{0.12 * size / peak:.2g}") if peak > 0 else 1.0


def model_scene(project, loads=None, arrows_per_line_load=None):
    """The project as entered: its members, nodes and supports, and its loads: those of all its
    load cases, or those that ``loads`` (a StudyLoads) says, as with_loads draws them."""
    node_ids = list(project.nodes)
    nodes = np.array([project.nodes[nid] for nid in node_ids], dtype=float).reshape(-1, 3)
    index = {nid: i for i, nid in enumerate(node_ids)}
    member_ids = list(project.members)
    segments = np.array([(index[m.start], index[m.end]) for m in project.members.values()],
                        dtype=np.int64).reshape(-1, 2)
    members = Lines(nodes, segments, np.arange(len(member_ids), dtype=np.int64), member_ids,
                    node_ids)
    size = reference_size(nodes, segments)

    held = {}
    for nid, dofs in project.supports.items():
        held.setdefault(support_type(dofs, project.settings.planar), []).append(index[nid])
    supports = {kind: np.array(held[kind], dtype=np.int64) for kind in SUPPORT_KINDS
                if kind in held}

    scene = Scene(project.title, nodes, node_ids, members, supports, [], span(nodes), size)
    return with_loads(scene, project, loads or StudyLoads(), arrows_per_line_load)


def with_loads(scene, project, loads, arrows_per_line_load=None):
    """``scene``, a model_scene of ``project``, with the arrows of ``loads`` (a StudyLoads: all the
    load cases, one, or a combination) in place of its own, and all else as it is.

    Each load case's loads are drawn on their own, so a member that two cases load has the arrows
    of both; those of a combination are sized and labelled by what they are times the case's
    factor. The members' own weight has no arrows.

    Arrows are sized as the Tk app sizes them, from the reference size, the largest load drawn the
    longest. A member load is drawn as ``arrows_per_line_load`` arrows along the member: by
    default 7, or 3 where there are more than 300, so a large model isn't drawn as a thicket.
    """
    (shown,) = project.load_sets(loads)
    cases = [(project.load_cases[lid], factor) for lid, factor in shown.factors.items()]
    if arrows_per_line_load is None:
        count = sum(len(case.member_loads) for case, _ in cases)
        arrows_per_line_load = 7 if count <= 300 else 3
    # A load times a factor takes a figure more than the load: 1.5 × 7.5 is 11.25.
    figures = 3 if all(factor == 1 for _, factor in cases) else 4
    drawn = _node_arrows(scene, cases, figures)
    line_loads = _line_load_arrows(scene, project, cases, figures, arrows_per_line_load)
    if line_loads is not None:
        drawn.append(line_loads)
    return replace(scene, loads=drawn)


def _values(loads, *names):
    """What each of ``loads`` holds as ``names``, (L, len(names)). They are read straight into the
    array: a list for each load of a large model would have Python stop to clear up its memory."""
    each = chain.from_iterable(map(attrgetter(*names), loads))
    return np.fromiter(each, float, len(loads) * len(names)).reshape(-1, len(names))


def _scaled(vectors, longest, shortest, size):
    """Which of ``vectors`` (n, 3) aren't zero, and those as arrows to draw: each as long
    as ``size`` times a share that grows with its magnitude, from ``shortest`` for none to
    ``longest`` for the largest."""
    magnitude = np.linalg.norm(vectors, axis=1)
    loaded = magnitude > 0
    if not loaded.any():
        return loaded, vectors[:0]
    share = shortest + (longest - shortest) * magnitude[loaded] / magnitude.max()
    return loaded, vectors[loaded] / magnitude[loaded, None] * (size * share)[:, None]


def _node_arrows(scene, cases, figures):
    """Arrows for the node loads of ``cases``, [(load case, factor)], as in the Tk app: a force
    ends at its node and a moment starts at it, with two heads."""
    loads = [load for case, _ in cases for load in case.node_loads.values()]
    if not loads:
        return []
    index = {nid: i for i, nid in enumerate(scene.node_ids)}
    at = np.array([index[nid] for case, _ in cases for nid in case.node_loads], dtype=np.int64)
    factors = np.repeat([factor for _, factor in cases], [len(c.node_loads) for c, _ in cases])
    out = []
    for kind, names, longest, shortest in (("force", ("fx", "fy", "fz"), 0.22, 0.10),
                                           ("moment", ("mx", "my", "mz"), 0.18, 0.08)):
        values = _values(loads, *names) * factors[:, None]
        loaded, vectors = _scaled(values, longest, shortest, scene.size)
        if not loaded.any():
            continue
        where = scene.nodes[at[loaded]]
        out.append(Arrows(kind, where - vectors if kind == "force" else where, vectors,
                          1 if kind == "force" else 2, at[loaded],
                          np.linalg.norm(values[loaded], axis=1), figures=figures))
    return out


def _line_load_arrows(scene, project, cases, figures, per_member):
    """Arrows for the member loads of ``cases``, [(load case, factor)], as in the Tk app:
    ``per_member`` along each loaded member, ending on it, joined by a line along their tails."""
    members = [mid for case, _ in cases for mid in case.member_loads]
    loads = [load for case, _ in cases for load in case.member_loads.values()]
    w = _values(loads, "wx", "wy", "wz")
    for i, load in enumerate(loads):
        if load.axes == "local":
            w[i] = project.member_axes(members[i]).T @ w[i]
    w *= np.repeat([factor for _, factor in cases],
                   [len(case.member_loads) for case, _ in cases])[:, None]
    loaded, vectors = _scaled(w, 0.12, 0.06, scene.size)
    if not loaded.any():
        return None
    place = {mid: k for k, mid in enumerate(scene.members.ids)}
    on = np.array([place[mid] for mid in members], dtype=np.int64)[loaded]
    ends = scene.nodes[scene.members.segments[on]]          # (M, 2, 3)
    p1, p2 = ends[:, 0], ends[:, 1]
    along = np.linspace(0.0, 1.0, per_member)
    tips = p1[:, None, :] + (p2 - p1)[:, None, :] * along[None, :, None]  # (M, per_member, 3)
    return Arrows("line_load", (tips - vectors[:, None, :]).reshape(-1, 3),
                  np.repeat(vectors, per_member, axis=0), 1, np.repeat(on, per_member),
                  np.linalg.norm(w[loaded], axis=1), lines=ends - vectors[:, None, :],
                  figures=figures)


# ---- results --------------------------------------------------------------------------

@dataclass(eq=False)
class Frame:
    """What one frame of a FrameSequence shows: how far each point has moved, before any
    exaggeration, and the colour values."""

    displacement: np.ndarray | None = None      # (P, 3)
    point_values: np.ndarray | None = None      # (P,)
    segment_values: np.ndarray | None = None    # (S,)


@dataclass(eq=False)
class SolidFrames:
    """A result on the members' solids: the ``solid`` (flexus.app.solids.Solid) built on the
    result's lines, how far each of its points ``moves`` and how its normal ``turns`` for the
    lines' displacement (both None for a result that doesn't move), and the ``values`` that
    colour its points, in display units, or None to draw it plain."""

    solid: solids.Solid
    moves: np.ndarray | None = None     # (V, 3)
    turns: np.ndarray | None = None     # (V, 3)
    values: np.ndarray | None = None    # (V,)


@dataclass(eq=False)
class FrameSequence:
    """The frames of one result over ``lines``: one frame for a static result, a cycle for
    a mode shape, and later load increments and time steps.

    The displacement is stored once, and frame i moves the points by ``amplitudes[i]`` times
    it, so a frame of a mode costs one multiplication. Frame 0 is what a still picture
    shows. Colours come from ``point_values`` (interpolated along the lines) or
    ``segment_values``, in display units over a ``value_range`` that holds for every frame,
    so colours don't jump. A NaN value has no colour: a front end draws it grey.

    In a view's Solid mode, ``solid`` (SolidFrames) is the result on the members' solids,
    whose values colour it in place of the lines'. ``scale`` is the colour scale it is drawn
    in, (map, low, high), where it isn't the look's own, and ``ends`` what the legend says at
    the top and the foot of its bar, as the normal stress's Tension and Compression.
    """

    kind: str                   # "static", "stress", "mode" or "buckling"
    title: str
    lines: Lines
    quantity: str               # what the colours show, as a colour bar title: "Stress (MPa)"
    value_range: tuple
    displacement: np.ndarray | None = None      # (P, 3)
    point_values: np.ndarray | None = None      # (P,)
    segment_values: np.ndarray | None = None    # (S,)
    axis_name: str = ""         # what the frames step through: "phase", later "time (s)"
    amplitudes: np.ndarray = field(default_factory=lambda: np.ones(1))
    periodic: bool = False      # whether the frames repeat, as a mode's cycle does
    peak: float = 0.0           # the largest movement in displacement: metres, or 1 for a shape
    note: str = ""              # what else the view must say about the result
    solid: SolidFrames | None = None
    scale: tuple | None = None  # the colour scale, where it isn't the look's
    ends: tuple = ()            # (top, foot): what the legend says at the ends of its bar

    def __len__(self):
        return len(self.amplitudes)

    @property
    def values(self):
        """The values that colour what is drawn: the solid's, its lines' points' or its
        segments', or None."""
        if self.solid is not None:
            return self.solid.values
        return self.point_values if self.point_values is not None else self.segment_values

    def frame(self, i):
        """Frame i, with the displacement scaled by its amplitude. A periodic sequence
        repeats, so any i is one of its frames."""
        amplitude = self.amplitudes[i % len(self) if self.periodic else i]
        moved = None if self.displacement is None else float(amplitude) * self.displacement
        return Frame(moved, self.point_values, self.segment_values)


@dataclass(eq=False)
class SamplePlan:
    """Where the samples along each analysis element land among a Lines' points: element
    k's samples, evenly spaced from its first node to its second, are points ``at[k]``."""

    beams: list             # the analysis elements, member by member, each from its start
    at: np.ndarray          # (elements, samples) int64 indices into the points
    samples: int            # per element, both ends included


@dataclass(eq=False)
class ResultGeometry:
    """The lines every result of one analysis is drawn on: each member in straight pieces,
    ``per_element`` along each of its analysis elements, and what the shape functions need
    to move them. Build it once per analysis. It pickles, so an analysis job can build it
    and hand it back.

    ``size`` is what auto_scale goes by: the reference size of the members analysed. A node
    no member uses is left out of the analysis, and so out of the size, as the Tk app
    leaves it out of its exaggeration; it would otherwise stretch the span.
    """

    lines: Lines
    plan: SamplePlan
    table: BeamTable
    per_element: int
    size: float             # reference_size of the members analysed, metres
    planar: bool = False    # a planar frame, drawn held in its plane


def pieces_per_element(members, elements_per_member, budget=SEGMENT_BUDGET, smooth=8):
    """How many straight pieces to draw each analysis element as: enough for about
    ``smooth`` along each member, while the whole model takes no more than ``budget``, but
    at least one per element."""
    want = max(1, -(-smooth // elements_per_member))
    room = budget // max(1, members * elements_per_member)
    return int(max(1, min(want, room)))


def result_geometry(mesh, *, planar, per_element=None):
    """The ResultGeometry of an analysis mesh (flexus.fea.mesh.Mesh).

    ``planar`` is the project's planar frame setting: a planar frame is drawn held in its
    plane between the nodes, as its analysis holds it there (see flexus.fea.shapes). Each
    element is drawn as ``per_element`` straight pieces, by default as pieces_per_element
    has it. With 1, the lines run straight through the analysis nodes, as the Tk app draws
    them.
    """
    ids = list(mesh.chains)
    counts = {len(mesh.elements[mid]) for mid in ids}
    if len(counts) > 1:
        raise ValueError("every member must be split into the same number of elements")
    per_member = counts.pop() if counts else 1
    if per_element is None:
        per_element = pieces_per_element(len(ids), per_member)
    if per_element < 1:
        raise ValueError("need at least one piece per element")
    plan, segments, owner, element, count = _layout(mesh, ids, per_member, per_element)
    table = BeamTable.from_model(mesh.model, plan.beams, planar=planar)
    base, _ = sample_table(table, np.zeros((len(table.node_ids), 6)), plan.samples, loads=False)
    lines = Lines(_scatter(plan, base, count), segments, owner, ids, list(mesh.nodes), element)
    # Each member's pieces run in turn from its start node to its end node.
    pieces = per_member * per_element
    ends = np.stack([segments[::pieces, 0], segments[pieces - 1::pieces, 1]], axis=1)
    size = reference_size(lines.points[:len(lines.node_ids)], ends)
    return ResultGeometry(lines, plan, table, per_element, size, planar)


def loaded_geometry(geometry, mesh):
    """``geometry`` for the results of ``mesh``, the mesh it was made for under other loads, as
    those of one combination of an envelope are: a member bends between its nodes by its own
    load, so its shape needs the loads of the very results that are drawn."""
    return replace(geometry, table=BeamTable.from_model(mesh.model, geometry.plan.beams,
                                                        planar=geometry.planar))


def _layout(mesh, ids, per_member, per_element):
    """How the members ``ids`` of a mesh are drawn: (plan, segments, owner, element, point
    count). The points are numbered the project's nodes first (mesh.nodes), shared by the
    members that meet at them, then each member's inner points in turn, so a member is the
    polyline from its start node through its inner points to its end node. An element's
    samples land on the member's polyline, its ends on the element's own nodes."""
    index = {nid: i for i, nid in enumerate(mesh.nodes)}
    members = len(ids)
    pieces = per_member * per_element           # segments along each member
    inner = pieces - 1                          # points inside each member
    polyline = np.empty((members, pieces + 1), dtype=np.int64)
    polyline[:, 0] = [index[mesh.chains[mid][0]] for mid in ids]
    polyline[:, -1] = [index[mesh.chains[mid][-1]] for mid in ids]
    polyline[:, 1:-1] = (len(index) + inner * np.arange(members, dtype=np.int64)[:, None]
                         + np.arange(inner, dtype=np.int64)[None, :])
    segments = np.stack([polyline[:, :-1], polyline[:, 1:]], axis=2).reshape(-1, 2)
    owner = np.repeat(np.arange(members, dtype=np.int64), pieces)
    element = np.repeat(np.arange(members * per_member, dtype=np.int64), per_element)
    columns = per_element * np.arange(per_member)[:, None] + np.arange(per_element + 1)[None, :]
    at = polyline[:, columns].reshape(members * per_member, per_element + 1)
    plan = SamplePlan([bid for mid in ids for bid in mesh.elements[mid]], at, per_element + 1)
    return plan, segments, owner, element, len(index) + members * inner


def _scatter(plan, samples, count):
    """Values at each element's samples (elements, samples, 3) as one (count, 3) array over
    the points. A point shared by elements, such as a node, gets a value from each: they
    are the same but for rounding in the last bits."""
    out = np.empty((count, 3))
    out[plan.at.ravel()] = samples.reshape(-1, 3)
    return out


def _movement(geometry, vectors, loads, ends=None):
    """How far each of the geometry's points moves, (P, 3), when the analysis nodes move by
    ``vectors``, a mapping of node to its six movements: a static result's displacements,
    or a mode shape. ``loads`` adds the bending of each element under its own load, which
    belongs to a static result only, and ``ends`` what its released ends move by beyond that
    in a buckling shape (BucklingResults.ends)."""
    table = geometry.table
    _, move = sample_table(table, table.movements(vectors), geometry.plan.samples, loads, ends)
    return _scatter(geometry.plan, move, len(geometry.lines.points))


def _static(results):
    if results.static is None:
        raise ValueError("these results have no static analysis")
    return results.static


def static_sequence(results, geometry):
    """The deflected shape of the static result, coloured by how far each point moves
    (mm). Its peak, the largest movement drawn, in metres, is what auto_scale needs."""
    displacement = _movement(geometry, _static(results).displacements, loads=True)
    distance = np.linalg.norm(displacement, axis=1)
    values = units.to_display("disp", distance)
    return FrameSequence("static", "Deflected shape", geometry.lines,
                         f"Movement ({units.unit('disp')})",
                         (0.0, float(values.max(initial=0.0)) or 1.0), displacement,
                         point_values=values, peak=float(distance.max(initial=0.0)))


def stress_sequence(results, geometry):
    """The members where they stand, coloured by the peak extreme-fibre stress in each
    element (MPa), of an envelope's results the largest over its combinations. A member whose
    section has no cy and cz has no stress: its value is NaN, and the note says why, as in the
    Tk app."""
    lines, envelope = geometry.lines, results.envelope
    if envelope is not None:
        rows = [envelope.members[mid] for mid in lines.ids]
        stress = units.to_display("stress", envelope.peak_stress[rows])
    else:
        peak_stress = _static(results).peak_stress
        per_member = len(geometry.plan.beams) // max(1, len(lines.ids))
        stress = np.full((len(lines.ids), per_member), np.nan)
        for k, mid in enumerate(lines.ids):
            peaks = peak_stress.get(mid)
            if peaks is not None:
                stress[k] = units.to_display("stress", np.asarray(peaks, dtype=float))
    values = stress.ravel()[lines.element]
    finite = values[np.isfinite(values)]
    note = "" if len(finite) == len(values) else (
        "Grey members have no cy and cz on their section, so no stress.")
    return FrameSequence("stress", "Peak normal stress along each member", lines,
                         f"Stress ({units.unit('stress')})",
                         (0.0, float(finite.max(initial=0.0)) or 1.0),
                         segment_values=values, note=note)


def mode_sequence(results, kind, k, geometry, frames=48):
    """Mode shape k (from 0) of the modal analysis (``kind`` "mode") or of the buckling
    analysis ("buckling"), as a cycle of ``frames`` frames, phi cos(2 pi i / frames): frame
    0 is the whole shape.

    The shape is scaled so that its largest movement, between the nodes too, is 1, as in
    the Tk app, and coloured by each point's movement on that scale. A shape that turns the
    members about their own axes doesn't move them at all, so it stays still, with a note
    that says so, rather than scaling round-off up to full size.
    """
    analyses = {"mode": results.modal, "buckling": results.buckling}
    if kind not in analyses:
        raise ValueError(f"kind must be 'mode' or 'buckling', not {kind!r}")
    part = analyses[kind]
    if part is None:
        raise ValueError(f"these results have no {'modal' if kind == 'mode' else kind} "
                         "analysis")
    if frames < 1:
        raise ValueError("need at least one frame")
    vectors = part.shapes[k]
    displacement = _movement(geometry, vectors, loads=False, ends=part.ends_in(k))
    peak = float(np.linalg.norm(displacement, axis=1).max(initial=0.0))
    turn = max(float(np.linalg.norm(np.asarray(v, dtype=float)[3:])) for v in vectors.values())
    note = ""
    if peak <= 1e-6 * turn * span(geometry.lines.points):
        note = "The members twist; the nodes don't move."
        displacement = np.zeros_like(displacement)
        peak = 0.0
    else:
        displacement /= peak
        peak = 1.0
    if kind == "mode":
        title = f"Mode {k + 1}: {units.fmt(part.frequencies[k])} Hz"
    else:
        title = f"Buckling mode {k + 1}: load factor {units.fmt(part.factors[k])}"
    phase = np.arange(frames) / frames
    return FrameSequence(kind, title, geometry.lines, "Relative movement", (0.0, 1.0),
                         displacement, point_values=np.linalg.norm(displacement, axis=1),
                         axis_name="phase", amplitudes=np.cos(2 * np.pi * phase),
                         periodic=True, peak=peak, note=note)


def symmetric_limit(peak):
    """The end of a colour scale symmetric about 0 that holds values up to ``peak`` either
    way: the next round number at or above it, 1, 1.5, 2, 2.5, 3, 4, 5, 6 or 8 times a power
    of ten, so its half is round too, as the SolidStress mockup's ±150 with ±75. 1 for no
    peak."""
    if not peak > 0 or not math.isfinite(peak):
        return 1.0
    power = 10.0 ** math.floor(math.log10(peak))
    for step in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0):
        if step * power >= peak * (1 - 1e-9):
            return float(f"{step * power:.12g}")
    return 10.0 * power


def with_solid(sequence, shapes):
    """``sequence`` on the members' solids, ``shapes``, its results' own
    (flexus.app.solids.solved_shapes): each member's solid built on its lines, its points
    moving with them, coloured by the values of its lines' points, as the deflected shape and
    the mode shapes are."""
    solid = solids.build(shapes, sequence.lines)
    moves = turns = values = None
    if sequence.displacement is not None:
        moves, turns = solids.deflect(solid, sequence.lines, sequence.displacement)
    if sequence.point_values is not None:
        values = solids.point_values(solid, sequence.point_values)
    return replace(sequence, solid=SolidFrames(solid, moves, turns, values))


def normal_stress_sequence(results, geometry, shapes):
    """The normal stress on the members' solids, ``shapes``, the results' own
    (flexus.app.solids.solved_shapes), at each point of their surface, N/A + My.v/Iy - Mz.u/Iz
    (flexus.app.solids.normal_stress), drawn on the deflected shape: tension red, compression
    blue, on a scale symmetric about 0 (DIVERGING) that ends at a round number at or above the
    largest either way (symmetric_limit), with the legend saying which end is which
    (STRESS_ENDS). Its movements are the deflected shape's, so it is exaggerated as that is. A
    general section's square has no stress: it is grey, and the note says why."""
    static = static_sequence(results, geometry)
    solid = solids.build(shapes, geometry.lines)
    moves, turns = solids.deflect(solid, geometry.lines, static.displacement)
    stress = solids.normal_stress(solid, shapes, results)
    finite = stress[np.isfinite(stress)]
    limit = symmetric_limit(float(np.abs(finite).max(initial=0.0)))
    note = "" if len(finite) == len(stress) else (
        "Grey members are typed-in sections, which have no outline, so no stress.")
    return FrameSequence("normal_stress", "Normal stress", geometry.lines,
                         f"Normal stress ({units.unit('stress')})", (-limit, limit),
                         static.displacement, peak=static.peak, note=note,
                         solid=SolidFrames(solid, moves, turns, stress), scale=DIVERGING,
                         ends=STRESS_ENDS)


# ---- cameras ----------------------------------------------------------------------------

@dataclass(eq=False)
class Camera:
    """A camera with a parallel projection, in the terms VTK's vtkCamera takes."""

    focal_point: np.ndarray     # (3,) what the view is centred on
    position: np.ndarray        # (3,) the eye, out from the focal point toward the viewer
    view_up: np.ndarray         # (3,) +Z, or the screen's up in a view along Z
    parallel_scale: float       # half the view's height, in metres


def view_pose(elevation, azimuth):
    """The screen's axes in a view from (elevation, azimuth), in degrees, as VIEWS has them:
    (toward the eye, up, right), unit vectors at right angles to each other. Right is level,
    so Z points straight up the screen in any view but one along Z."""
    e, a = math.radians(elevation), math.radians(azimuth)
    eye = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    right = np.array([-math.sin(a), math.cos(a), 0.0])
    up = np.cross(eye, right)
    return eye, up / np.linalg.norm(up), right


#: How many points _outermost goes through at a time: few enough to stay in the processor's
#: cache, which makes it many times quicker than going through all of a large model's at once.
AT_ONCE = 8192


def _outermost(points, *ways):
    """Those of ``points`` (N, 3) that stand furthest along each axis and each of ``ways``,
    in both directions: all that a fit goes by, of the many that a large model's loads have."""
    ways = np.vstack([np.eye(3), *ways])

    def furthest(some):
        along = ways @ some.T
        return some[np.unique([along.argmin(axis=1), along.argmax(axis=1)])]

    while len(points) > AT_ONCE:
        points = np.concatenate([furthest(points[start:start + AT_ONCE])
                                 for start in range(0, len(points), AT_ONCE)])
    return furthest(points)


def fit_view(points, elevation, azimuth, aspect, margin=1.08, reserve_right=0.0, pad=0.0,
             reserve_top=0.0, reserve_left=0.0, reserve_bottom=0.0):
    """The Camera that fits ``points`` in a view from (elevation, azimuth), on a viewport
    ``aspect`` times as wide as it is high, centred on the points as seen from there.

    ``reserve_right`` keeps that share of the width clear on the right, for a colour bar,
    and ``reserve_top`` that share of the height clear at the top, for a title;
    ``reserve_left`` and ``reserve_bottom`` do the same on the other two sides. ``pad`` adds
    room around the points, in metres, for what is drawn around them, such as support
    glyphs, and ``margin`` a little more, as a factor. As in the Tk app, the view is at
    least 0.3 of the points' span across each way, so a model seen end on, or a lone node,
    isn't magnified to fill it. With no points at all, as in an empty project, the view is
    of the metre around the origin.

    The camera's view up is +Z, so that turning the view keeps Z up, except in a view along
    Z, such as Top, where it is the screen's up.
    """
    for name, share, of in (("reserve_right", reserve_right, "width"),
                            ("reserve_top", reserve_top, "height"),
                            ("reserve_left", reserve_left, "width"),
                            ("reserve_bottom", reserve_bottom, "height")):
        if not 0.0 <= share < 1.0:
            raise ValueError(f"{name} is a share of the {of}, from 0 up to 1, not {share}")
    clear_width, clear_height = (1.0 - reserve_right - reserve_left,
                                 1.0 - reserve_top - reserve_bottom)
    if clear_width <= 0.0 or clear_height <= 0.0:
        raise ValueError("what is reserved on opposite sides leaves no room between")
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    if not len(points):
        points = np.array([[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]])
    eye, up, right = view_pose(elevation, azimuth)
    points = _outermost(points, right, up)
    centre = (points.min(axis=0) + points.max(axis=0)) / 2
    across, upward = (points - centre) @ right, (points - centre) @ up
    centre = (centre + right * (across.max() + across.min()) / 2
              + up * (upward.max() + upward.min()) / 2)
    whole = span(points)
    half_width = max((across.max() - across.min()) / 2, 0.15 * whole) + pad
    half_height = max((upward.max() - upward.min()) / 2, 0.15 * whole) + pad
    # A viewport squashed to no width or no height, as in a window being resized, still gets
    # a camera.
    aspect = min(max(aspect, 1e-6), 1e6)
    scale = float(max(half_height / clear_height, half_width / (aspect * clear_width)) * margin)
    # The points sit in the middle of the part left clear: the view's centre is to their
    # right by half the width reserved there, and above them by half the height reserved there.
    focal = (centre + right * ((reserve_right - reserve_left) * scale * aspect)
             + up * ((reserve_top - reserve_bottom) * scale))
    position = focal + (4.0 * whole + 2.0 * pad + 1.0) * eye
    view_up = up if abs(eye[2]) > 0.9999 else _GLOBAL_Z.copy()
    return Camera(focal, position, view_up, scale)


def fit_clear(points, drawn, elevation, azimuth, aspect, cards, now=None, margin=1.08, pad=0.0,
              reserve_right=0.0, reserve_top=0.0):
    """The Camera of fit_view, or where the cards that stand over the viewport would hide some
    of the model, one that moves it out from under them, and draws it smaller if it must.

    ``cards`` are where they stand, (left, top, right, bottom) each, in shares of the viewport's
    width and height from its top left, and ``drawn`` are points all over what is drawn, which
    they are not to hide. Each card can be kept clear of by leaving the viewport free from one
    of its sides to the edge beyond. Of all the ways to do so for all the cards, the one chosen
    is the best for how little it hides, how large it leaves the model and how near the middle
    (HIDING_COSTS), but the model is always LEAST_SIZE of what fit_view makes it or more. So in
    a viewport too small for the model and the cards, they go on hiding some of it.

    ``now`` is the Camera that a viewport of the same shape already looks through from the same
    direction. It is given back if it still does: all of the points are in sight, no more of
    what is drawn is hidden than would be, and none of it is drawn much smaller (GOOD_SIZE).
    Then a view stays still while what it shows changes a little, as from one combination of
    an envelope to the next.
    """
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    _, up, right = view_pose(elevation, azimuth)
    if len(points):
        points = _outermost(points, right, up)
    whole = fit_view(points, elevation, azimuth, aspect, margin, reserve_right, pad, reserve_top)
    aspect = min(max(aspect, 1e-6), 1e6)
    drawn = np.asarray(drawn, dtype=float).reshape(-1, 3)
    across, upward = drawn @ right, drawn @ up

    def fit(left, top, end, foot):
        return fit_view(points, elevation, azimuth, aspect, margin, end, pad, top, left, foot)

    def shares(camera, across, upward):
        """Where points that far along the screen's axes land, in shares from the top left."""
        half = camera.parallel_scale
        return (0.5 + (across - camera.focal_point @ right) / (2.0 * half * aspect),
                0.5 - (upward - camera.focal_point @ up) / (2.0 * half))

    def hidden(camera):
        """The share of the points drawn that stand under a card."""
        x, y = shares(camera, across, upward)
        under = np.zeros(len(drawn), dtype=bool)
        for left, top, end, foot in cards:
            under |= (x > left) & (x < end) & (y > top) & (y < foot)
        return float(under.mean()) if len(under) else 0.0

    best, least = whole, hidden(whole)
    if least > 0.0:
        kept = (0.0, reserve_top, reserve_right, 0.0)  # on the left, at the top, right and foot
        largest = whole.parallel_scale / LEAST_SIZE

        def between(rooms):
            """The camera that leaves those shares free, or None if too little is left."""
            if rooms[0] + rooms[2] >= 1.0 or rooms[1] + rooms[3] >= 1.0:
                return None
            camera = fit(*rooms)
            return camera if camera.parallel_scale <= largest else None

        choices = []
        for side, room in enumerate(kept):
            beyond = {(end, foot, 1.0 - left, 1.0 - top)[side] for left, top, end, foot in cards}
            choices.append([room, *sorted(
                more for more in beyond if room < more < 1.0
                and between((*kept[:side], more, *kept[side + 1:])) is not None)])
        cost = HIDING_COSTS * least
        for rooms in product(*choices):
            camera = between(rooms)
            if camera is None:
                continue
            under = hidden(camera)
            smaller = 1.0 - whole.parallel_scale / camera.parallel_scale
            left, top, end, foot = np.subtract(rooms, kept) / 2.0
            found = HIDING_COSTS * under + smaller + abs(left - end) + abs(top - foot)
            if found < cost - 1e-9:
                best, least, cost = camera, under, found
    if now is not None and len(points):
        # The room around the points is part of what a view shows: the support glyphs stand in it.
        x, y = shares(now, points @ right + [[-pad], [pad]], points @ up + [[-pad], [pad]])
        if (x.min() >= 0.0 and x.max() <= 1.0 - reserve_right and y.min() >= reserve_top
                and y.max() <= 1.0 and hidden(now) <= least
                and now.parallel_scale * GOOD_SIZE <= best.parallel_scale):
            return now
    return best


# ---- picking ------------------------------------------------------------------------------

def to_screen(points, matrix, width, height):
    """Where points land on a viewport ``width`` by ``height`` pixels: ``(xy, depth)``.

    ``xy`` (P, 2) are pixels from the bottom left, x right and y up, as VTK's display
    coordinates are, and ``depth`` (P,) is smaller nearer the eye. ``matrix`` is the
    camera's transform from world to normalised device coordinates, as a 4 x 4 array. VTK's
    vtkCamera.GetCompositeProjectionTransformMatrix(aspect, -1, 1) gives it as a
    vtkMatrix4x4, which pyvista.array_from_vtkmatrix turns into one.

    The work is done in the points' own precision, float32 as a front end draws them, or
    float64. Far from the origin float32 is too coarse to pick by: a 6 m frame 500 km out
    lands about 5 px off. A front end that draws there draws relative to an origin nearby.
    """
    points = np.asarray(points)
    if points.dtype not in (np.float32, np.float64):
        points = points.astype(float)
    m = np.asarray(matrix, dtype=points.dtype)
    clip = points @ m[:3, :3].T + m[:3, 3]
    ndc = clip / (points @ m[3, :3] + m[3, 3])[:, None]
    xy = np.empty((len(points), 2), dtype=np.float32)
    xy[:, 0] = (ndc[:, 0] + 1.0) * (0.5 * width)
    xy[:, 1] = (ndc[:, 1] + 1.0) * (0.5 * height)
    return xy, ndc[:, 2]


@dataclass(eq=False)
class ScreenCache:
    """Lines as one camera sees them, for picking. Hovering moves only the pointer, so one
    is kept until the camera, the viewport or the drawn points change."""

    lines: Lines
    xy: np.ndarray          # (P, 2) float32 pixels, x right and y up
    depth: np.ndarray       # (P,) smaller nearer the eye
    box: np.ndarray         # (4, S) float32: each segment's least and greatest x, then y


def screen_cache(lines, matrix, width, height, points=None):
    """``lines`` projected for picking, through a camera ``matrix`` (see to_screen).
    ``points`` are where the lines' points are drawn, if they have moved, as in a deflected
    or playing shape; by default they are lines.points. Picks then find what is drawn where
    it is drawn."""
    points = lines.points if points is None else points
    if len(points) != len(lines.points):
        raise ValueError(f"the lines have {len(lines.points)} points, not {len(points)}")
    xy, depth = to_screen(points, matrix, width, height)
    a, b = xy[lines.segments[:, 0]], xy[lines.segments[:, 1]]
    box = np.stack([np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0]),
                    np.minimum(a[:, 1], b[:, 1]), np.maximum(a[:, 1], b[:, 1])])
    return ScreenCache(lines, xy, depth, box)


def pick(cache, cursor, node_tolerance=8.0, member_tolerance=6.0, node_bias=2.0, radii=None):
    """What is under the pointer at ``cursor``, (x, y) in the pixels of the ScreenCache:
    ``("node", id)``, ``("member", id)`` or None.

    The nearest node within ``node_tolerance`` pixels and the nearest member within
    ``member_tolerance`` are found, and the node wins unless the member is more than
    ``node_bias`` pixels nearer. So a node can be picked where members meet, yet in a dense
    view, where a node is nearly always in reach, the members around it can be picked too.
    Of two at the same distance, to the pixel, the one nearer the eye wins.

    Where the members are drawn as solids, ``radii`` (M,) say how far each one's solid
    reaches from its line, in pixels, by the lines' ids: a member is as near as the surface
    of the tube round its line, and on it, at none; of members the pointer is on, the
    nearest the eye wins, as a click on a solid in front of another picks the one in front.
    """
    x, y = float(cursor[0]), float(cursor[1])
    lines = cache.lines
    node = _nearest_node(cache, x, y, node_tolerance)
    segment = _nearest_segment(cache, x, y, member_tolerance, radii)
    if node is not None and (segment is None or node[0] <= segment[0] + node_bias):
        return "node", lines.node_ids[node[1]]
    if segment is not None:
        return "member", lines.ids[int(lines.owner[segment[1]])]
    return None


def _nearest_node(cache, x, y, tolerance):
    """(distance, index) of the project node nearest (x, y) within ``tolerance`` pixels,
    or None."""
    count = len(cache.lines.node_ids)
    if not count:
        return None
    xy = cache.xy[:count]
    distance = np.hypot(xy[:, 0] - x, xy[:, 1] - y)
    near = np.flatnonzero(distance <= tolerance)
    if not len(near):
        return None
    best = near[np.lexsort((cache.depth[near], np.round(distance[near])))[0]]
    return float(distance[best]), int(best)


def _nearest_segment(cache, x, y, tolerance, radii=None):
    """(distance, index) of the segment nearest (x, y) within ``tolerance`` pixels, or
    None; with ``radii``, of each member's tube (see pick). The bounding boxes rule out all
    but a few segments; only those are measured."""
    box = cache.box
    if radii is None:
        reach = 0.0
    else:
        reach = np.asarray(radii, dtype=np.float32)[cache.lines.owner]
    grown = tolerance + reach
    close = np.flatnonzero((box[0] <= x + grown) & (box[1] >= x - grown)
                           & (box[2] <= y + grown) & (box[3] >= y - grown))
    if not len(close):
        return None
    segments = cache.lines.segments[close]
    start = cache.xy[segments[:, 0]].astype(float)
    along = cache.xy[segments[:, 1]].astype(float) - start
    to_cursor = np.array([x, y]) - start
    length = np.einsum("ij,ij->i", along, along)
    t = np.clip(np.einsum("ij,ij->i", to_cursor, along) / np.maximum(length, 1e-12), 0.0, 1.0)
    distance = np.hypot(*(to_cursor - t[:, None] * along).T)
    if radii is not None:
        distance = np.maximum(distance - reach[close], 0.0)
    within = np.flatnonzero(distance <= tolerance)
    if not len(within):
        return None
    depth_start = cache.depth[segments[within, 0]]
    depth = depth_start + t[within] * (cache.depth[segments[within, 1]] - depth_start)
    best = within[np.lexsort((depth, np.round(distance[within])))[0]]
    return float(distance[best]), int(close[best])


# ---- readouts -----------------------------------------------------------------------------

def readout(hit, project, results=None, sequence=None):
    """What a pick found, in one line for a status bar: a node's position, or a member's
    ends, length and section, and what the results say about it.

    ``results`` (flexus.app.reports.Results) are the project's, if it is solved, and
    ``sequence`` is the FrameSequence on show, if any. With a static result, a node gets
    its movement and any reaction, with its moments if it has any, and a member the range
    of its axial force and its peak stress. While a mode or buckling shape is on show, a
    node gets its movement in that shape instead. A hit that is no longer in the project,
    from a view drawn before an edit, reads as nothing.
    """
    if hit is None:
        return ""
    kind, key = hit
    shape = sequence if sequence is not None and sequence.kind in ("mode", "buckling") else None
    static = None if results is None or shape is not None else results.static
    if kind == "node":
        return _node_readout(key, project, static, shape)
    if kind == "member":
        return _member_readout(key, project, static)
    raise ValueError(f"a hit is a node or a member, not {kind!r}")


def _node_readout(nid, project, static, shape):
    if nid not in project.nodes:
        return ""
    where = ", ".join(units.fmt_display("length", v) for v in project.nodes[nid])
    text = f"Node {nid} at ({where}) {units.unit('length')}"
    if shape is not None:
        if nid in shape.lines.node_ids:
            value = shape.point_values[shape.lines.node_ids.index(nid)]
            text += f"; relative movement {units.fmt(value)}"
    elif static is not None:
        if nid in static.displacements:
            move = units.to_display("disp", np.asarray(static.displacements[nid][:3], float))
            if not move.any():  # a support's, held exactly
                text += "; doesn't move"
            else:
                text += (f"; moves {units.fmt(np.linalg.norm(move))} {units.unit('disp')} "
                         f"({_components(('ux', 'uy', 'uz'), move)})")
        if nid in static.reactions:
            reaction = np.asarray(static.reactions[nid], dtype=float)
            force = units.to_display("force", reaction[:3])
            text += f"; reaction {_components(('Fx', 'Fy', 'Fz'), force)} {units.unit('force')}"
            moment = units.to_display("moment", reaction[3:])
            if moment.any():  # a support that holds no turn carries no moment
                text += f", {_components(('Mx', 'My', 'Mz'), moment)} {units.unit('moment')}"
    return text


def _member_readout(mid, project, static):
    member = project.members.get(mid)
    if member is None:
        return ""
    text = (f"Member {mid}: node {member.start} to {member.end}, "
            f"{units.fmt_display('length', project.member_length(mid))} {units.unit('length')}, "
            f"{member.section}")
    if static is not None and mid in static.diagrams:
        diagram = static.diagrams[mid]
        # N is shown as 0 where it is round-off next to the member's largest force (N, Vy or
        # Vz). The tables measure round-off the same way, but against every member's forces.
        largest = max(float(np.abs(diagram[key]).max()) for key in ("N", "Vy", "Vz"))
        axial = np.asarray(diagram["N"], dtype=float)
        axial = units.to_display("force", np.where(np.abs(axial) < 1e-8 * largest, 0.0, axial))
        low, high = units.fmt(axial.min()), units.fmt(axial.max())
        unit = units.unit("force")
        text += f"; N {low} {unit}" if low == high else f"; N {low} to {high} {unit}"
        peaks = static.peak_stress.get(mid)
        if peaks is not None:
            peak = units.fmt_display("stress", float(np.max(peaks)))
            text += f", peak stress {peak} {units.unit('stress')}"
    return text


def _components(names, values):
    """'ux 1.2, uy 0, uz -3.4': values with their names, round-off next to the largest
    shown as 0."""
    largest = float(np.abs(values).max())
    values = np.where(np.abs(values) < 1e-9 * largest, 0.0, values)
    return ", ".join(f"{name} {units.fmt(v)}" for name, v in zip(names, values, strict=True))

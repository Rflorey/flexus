"""Draws flexus.app.viz scenes and results with VTK, through PyVista, on any PyVista plotter.

A SceneRenderer draws on the plotter it is given: in the window, pyvistaqt's QtInteractor,
which the interactive 3D view is, and elsewhere an off-screen pyvista.Plotter, for the
picture view, for pictures saved to files and for tests. It imports no Qt, so it is tested
without a window.

It draws a project's model (show_model), with its members' buckling lengths as half waves
(show_design), or one of its results (show_result) as the Tk app draws them: the deflected shape, or
a mode or buckling shape, coloured by how far each point moves, over the members' original position
in grey; or the members coloured by their stress. A colour bar on the right says what the colours
mean, and a title over the view what the result is (flexus.app.views.title). The colours are the
look's (set_colors), the result's those of the look's colour scale, a part of one of matplotlib's
colour maps, or with none given, the Tk app's ramp.

Each layer of a drawing is one VTK object, however big the model: the members are one set
of lines, the nodes one set of points, each kind of support one set of glyphs, and each kind
of load one set of shafts and one of heads, which the graphics card draws as copies of one
cone. A result is one set of lines too, and a new exaggeration writes its points into VTK's
own array rather than build anything again. A second VTK renderer draws the selection and
what is under the pointer over everything else, on the drawn lines' own points, so they
need nothing rebuilt to follow them, and a third the labels, the title and the colour bar
over those, so that the number of what is selected still shows.

In Solid mode (a scene with ``solids``, a result whose sequence has its ``solid``), the
members are drawn as the solids their sections make (flexus.app.solids): one lit surface for
the whole model, in the look's member colour or the result's colours, with its edges, as the
design's renders draw them. Its points move with a result's frames as the lines' do, and its
normals turn with them. The selection colours a member of the model, outlined in the ink; over
a result's colours, which the accent could be taken for one of, it is only outlined.

VTK draws points fastest in float32, which carries about seven digits: a frame 500 km from
its origin, in a surveyor's coordinates, would be drawn and picked pixels off. So points go
to VTK measured from an origin in the middle of the model, and the camera, picks and labels
all work from that origin too.
"""

from __future__ import annotations

import functools
import logging
import math

import numpy as np
import pyvista as pv
from vtkmodules.vtkCommonCore import vtkDoubleArray
from vtkmodules.vtkFiltersHybrid import vtkPolyDataSilhouette
from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
from vtkmodules.vtkRenderingCore import (vtkGlyph3DMapper, vtkPolyDataMapper, vtkRenderer,
                                         vtkTextActor)

from ...app import designview, diagrams, solids, stale, views, viz
from .. import palette

LOG = logging.getLogger("flexus.gui")

#: Support glyphs are this share of the scene's reference size across, as the Tk app's
#: markers are.
SUPPORT_SIZE = 0.07
#: A load arrow's head is this share of the scene's reference size long.
HEAD_SIZE = 0.045
#: Room left around the model in a fitted view, as a share of the scene's reference size,
#: for the support glyphs.
PAD = 0.08
#: Room left between the model in a fitted view and the cards that the window stands over the
#: view, in pixels at a device pixel ratio of 1.
CARD_GAP = 12.0
#: How many points of what is drawn a fit looks for under those cards: about this many in all,
#: and of each member as many as that allows, from its two ends to this many.
LOOKED_AT, ALONG_MEMBER = 4000, 25
#: Sizes in pixels at a device pixel ratio of 1: line widths, point sizes and font sizes.
MEMBER_WIDTH = 2.0
LOAD_WIDTH = 1.6
#: A result's lines, as the Tk app draws them: a moving shape wider than the members, the
#: stress wider still, and the original position under a shape in grey, thinner.
SHAPE_WIDTH = 2.6
STRESS_WIDTH = 3.0
ORIGINAL_WIDTH = 1.0
#: A force diagram as the Diagrams mockup draws it: the members under it a thin plain line, its
#: fill this opaque, its outline 1.5 px, and its hatching 1 px and this opaque.
DIAGRAM_MEMBER_WIDTH, DIAGRAM_OUTLINE, DIAGRAM_HATCH = 1.0, 1.5, 1.0
DIAGRAM_FILL, DIAGRAM_HATCH_OPACITY = 0.34, 0.55
#: The members' buckling lengths, as the S2 boards draw them: a member to look at as wide a line as
#: this, a half wave's line and the dot at each of its ends, in px, and how opaque the fill
#: under it is, in a light look and in a dark one.
FLAGGED_WIDTH, WAVE_WIDTH, WAVE_END = 4.0, 2.5, 9.0
WAVE_FILL_LIGHT, WAVE_FILL_DARK = 0.22, 0.26
NODE_SIZE = 7.0
#: Above this many nodes, node dots are drawn smaller, so they don't cover the members.
MANY_NODES = 2000
NODE_SIZE_MANY = 3.0
SELECTED_NODE = 16.0
HOVERED_NODE = 13.0
LABEL_FONT = 12
LOAD_FONT = 11
#: A result's title, top left, and its colour bar's title and marks.
TITLE_FONT = 13
BAR_TITLE_FONT = 12
BAR_LABEL_FONT = 11
#: Where a result's title starts, as shares of the view's width and height from its top
#: left corner.
TITLE_AT = (0.012, 0.985)
#: The share of the width a result's view keeps clear on the right, for its colour bar. The
#: bar and its marks stand in it from BAR_AT, BAR_SIZE across and high, as shares of the
#: view's, the bar itself BAR_WIDTH of that across, with its title over it.
BAR_ROOM = 0.16
BAR_AT = (0.865, 0.12)
BAR_SIZE = (0.12, 0.64)
BAR_WIDTH = 0.22
#: Samples a pixel in a picture saved to a file: smoother lines than the view's FXAA gives,
#: and too slow on integrated graphics to turn a large model at.
PICTURE_SAMPLES = 4
#: The layers of a drawing, each a list of actors.
LAYERS = ("members", "nodes", "supports", "loads", "labels", "original", "result", "diagram",
          "design", "legend", "dimensions", "selection", "hover")
#: The dimension lines' width in px, and the chips' font in a saved picture.
DIMENSION_WIDTH = 1.2
#: How the solids are lit, as the design's renders light them (flexus_renders.mat): in a
#: light look and in a dark one, and coloured by a result, which keeps the scale's colours
#: true, as flexus_renders_solid.py has it.
SOLID_LIGHT = {"ambient": 0.20, "diffuse": 0.85, "specular": 0.30, "specular_power": 26.0}
SOLID_DARK = {"ambient": 0.30, "diffuse": 0.80, "specular": 0.40, "specular_power": 30.0}
VALUES_LIGHT = {"ambient": 0.32, "diffuse": 0.72, "specular": 0.15, "specular_power": 26.0}
VALUES_DARK = {"ambient": 0.40, "diffuse": 0.65, "specular": 0.15, "specular_power": 30.0}
#: The solids' edges, round each end and along the sharp corners, as the renders draw them:
#: a dark line, part see-through, in a light look and a darker in a dark one; 1 px wide.
EDGE_LIGHT, EDGE_DARK, EDGE_WIDTH = ("#2A3038", 0.6), ("#0B0C0F", 0.75), 1.0
#: The ink's outline round a selected solid, as the Solid mockup draws it, in px; and how
#: much of the accent a solid under the pointer is tinted with.
SILHOUETTE_WIDTH, HOVER_TINT = 1.5, 0.5
#: The accent's outline round a selected solid that keeps a result's colours, in px: alone, as
#: the ink's under it would cover a flange, whose colour is what the solid is there to show.
MARK_WIDTH = 2.0
#: How much brighter a selected solid's accent is drawn than the accent itself: the renders
#: light it with more ambient light than the members (flexus_renders.mat's "accent"), which
#: one surface can't, so its colour makes up for it, in a light look and in a dark one.
ACCENT_LIFT_LIGHT, ACCENT_LIFT_DARK = 1.14, 1.19


def lines_poly(points, segments):
    """A PolyData of the lines ``segments`` (S, 2), pairs of indices into ``points`` (P, 3),
    stored in float32, with no other cells, so that cell i is segment i.
    pyvista.PolyData(points) would add a vertex cell for each point ahead of the lines.
    The points are a copy, whatever they are given as: PyVista would take an array of float32
    as it is, and writing into the drawing's points would write into it."""
    poly = pv.PolyData()
    poly.points = np.array(points, dtype=np.float32, order="C")
    poly.lines = pv.CellArray.from_regular_cells(
        np.ascontiguousarray(segments, dtype=np.int64).reshape(-1, 2))
    return poly


def middle(points):
    """The middle of the box around ``points`` (P, 3), or the origin if there are none."""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    if not len(points):
        return np.zeros(3)
    return (points.min(axis=0) + points.max(axis=0)) / 2


def vtk_colour(hex_colour):
    """``hex_colour``, "#rrggbb", as VTK takes a colour: red, green and blue from 0 to 1."""
    return tuple(int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))


@functools.cache
def scale_table(scale):
    """The 256 colours, red, green and blue from 0 to 1, of a colour scale ``scale``, (map,
    low, high), with for results that are out of date a fourth part, the colour "#rrggbb" of the
    ground to grey the colours on (flexus.app.stale): the matplotlib colour map ``map`` from
    ``low`` to ``high`` of its length, as
    the design's renders sample it. Only matplotlib's colour maps are loaded, so no pyplot
    and no backend. The table is shared by every caller, so it can't be written to."""
    import matplotlib

    name, low, high, *ground = scale
    table = matplotlib.colormaps[name](np.linspace(low, high, 256))[:, :3]
    if ground:  # greyed on the ground, as for results that are out of date
        table = np.array(stale.grey_scale(tuple(map(tuple, table.tolist())), ground[0]))
    table.setflags(write=False)
    return table


@functools.cache
def _ramp_instead(problem):
    """Say, once for each ``problem``, that results are drawn in the Tk app's ramp, as the
    colour scales can't be loaded."""
    LOG.warning("Results are drawn in the classic blue ramp: matplotlib's colour maps "
                "couldn't be loaded (%s)", problem)


def lookup_table(low, high, scale=None):
    """The colours of values from ``low`` to ``high``: a colour scale's, ``scale`` as
    scale_table takes it, or with None, as the Tk app colours a result, the steps of
    palette.RAMP, light to dark, blended evenly over 256 colours, as matplotlib blends them;
    and grey (palette.AXIS) for no value, NaN. Where matplotlib is installed but won't load,
    a scale is drawn as the ramp, which needs none of it, and the log says so once."""
    colours = None
    if scale is not None:
        try:
            colours = scale_table(tuple(scale))
        except ImportError as problem:
            _ramp_instead(str(problem))
    if colours is None:
        stops = np.array([vtk_colour(step) for step in palette.RAMP])
        along, knots = np.linspace(0.0, 1.0, 256), np.linspace(0.0, 1.0, len(stops))
        colours = np.column_stack([np.interp(along, knots, stops[:, j]) for j in range(3)])
    table = np.column_stack([colours, np.ones(len(colours))])
    lut = pv.LookupTable()
    lut.values = np.round(table * 255).astype(np.uint8)
    lut.scalar_range = (low, high)
    lut.nan_color = palette.AXIS
    return lut


def _value_colours(values, lut):
    """The colours of ``values`` (V,) that ``lut`` (lookup_table's) gives them, as bytes (V, 3),
    and its grey for no value, NaN."""
    table = np.asarray(lut.values)[:, :3]
    low, high = lut.scalar_range
    values = np.asarray(values, dtype=float)
    span = high - low if high > low else 1.0
    index = np.clip(np.floor((values - low) / span * len(table)), 0, len(table) - 1)
    known = np.isfinite(index)
    out = np.empty((len(values), 3), dtype=np.uint8)
    out[known] = table[index[known].astype(np.int64)]
    out[~known] = np.round(np.array(lut.nan_color.float_rgb) * 255)
    return out


@functools.cache
def diagram_table(negative, positive):
    """The colours of a force diagram's values, which run from -1 to 1: 256 colours, the
    first half ``negative`` and the second ``positive``, both "#rrggbb", so a value's sign is
    its colour and the change is at 0."""
    lut = pv.LookupTable()
    colours = np.zeros((256, 4), dtype=np.uint8)
    colours[:128, :3] = np.round(np.array(vtk_colour(negative)) * 255)
    colours[128:, :3] = np.round(np.array(vtk_colour(positive)) * 255)
    colours[:, 3] = 255
    lut.values = colours
    lut.scalar_range = (-1.0, 1.0)
    return lut


@functools.cache
def support_shapes():
    """Each kind of support's glyph, about one unit across, around its node as the Tk app
    draws its markers: Fixed a cube centred on it, Pinned a cone with its tip at it, Roller
    the same cone on two rollers, and Custom an octahedron centred on it."""
    pinned = pv.Cone(center=(0.0, 0.0, -0.45), direction=(0.0, 0.0, 1.0), height=0.9,
                     radius=0.5, resolution=16)
    rollers = [pv.Sphere(radius=0.16, center=(x, 0.0, -1.07), theta_resolution=12,
                         phi_resolution=8) for x in (-0.22, 0.22)]
    return {"Fixed": pv.Cube(x_length=0.8, y_length=0.8, z_length=0.8), "Pinned": pinned,
            "Roller": pinned.append_polydata(*rollers), "Custom": pv.Octahedron(radius=0.55)}


@functools.cache
def head_shape():
    """A load arrow's head: a cone one unit long with its tip at the origin, pointing
    along +x, for the arrow's direction to turn and its size to scale."""
    return pv.Cone(center=(-0.5, 0.0, 0.0), direction=(1.0, 0.0, 0.0), height=1.0, radius=0.32,
                   resolution=12)


#: The colours the renderer draws with until set_colors gives it a look's: the Tk app's.
#: "background" (and "top", the colour it shades to at the top, or None), "ink" for nodes, labels,
#: titles, the axes' letters and the outline of what is selected, "accent" for what is selected,
#: "warning" for the members whose design data is to look at, "muted" for the colour bar's numbers,
#: "surface" behind the members' labels, "member" and "support" for the members' plain lines and the
#: supports (the Tk app's, which the window greys while the results shown are out of date), "scale",
#: the colour scale of results, as scale_table takes it, or None for palette.RAMP, and "solid", the
#: look's member colour, which the members' solids are drawn in.
DEFAULT_COLORS = {"background": palette.SURFACE, "top": None, "ink": palette.INK,
                  "accent": palette.INK, "warning": "#B45309", "muted": palette.INK_2,
                  "surface": palette.SURFACE,
                  "scale": None, "diag_pos": "#0F766E", "diag_neg": "#EA580C",
                  "member": palette.MEMBER, "support": palette.SUPPORT,
                  "dimension": "#334155", "dimension_chip": "#FFFFFF", "solid": palette.MEMBER}


class SceneRenderer:
    """A 3D view's drawing on a PyVista ``plotter``: the model of a viz.Scene, or a result
    of it, a viz.FrameSequence, what is selected in it, and what is under the pointer.

    Line widths and point sizes are multiplied by ``pixel_ratio``, the screen's device
    pixel ratio, since VTK draws in the screen's own pixels, which Qt counts as more than
    one on a screen scaled beyond 100%. Fonts follow the render window's DPI instead, which
    pyvistaqt sets from the same ratio. Nothing here renders: the view calls the plotter's
    render() once it has made its changes.

    Lines are smoothed with FXAA, which costs a fraction of what multisampling does on
    integrated graphics, or with ``smoothing="msaa"``, by multisampling, for a picture saved
    to a file, which is drawn once.
    """

    def __init__(self, plotter, pixel_ratio=1.0, smoothing="fxaa"):
        if smoothing not in ("fxaa", "msaa"):
            raise ValueError(f"smoothing is 'fxaa' or 'msaa', not {smoothing!r}")
        self.plotter = plotter
        self.pixel_ratio = pixel_ratio
        self.scene = None
        #: The result drawn, a viz.FrameSequence, or None while the model is.
        self.sequence = None
        #: The force diagram drawn, a flexus.app.diagrams.Diagram, or None.
        self.diagram = None
        #: The peaks of it that the window labels, in its order, or None for the largest: what
        #: a picture saved to a file labels, so as to say what the screen does.
        self.peaks = None
        #: The buckling lengths drawn, a flexus.app.designview.DesignView, or None.
        self.design = None
        #: Called after each render, the window's way to move what it draws over the view
        #: (the peak labels) with the camera.
        self.on_render = None
        #: How many times their size the result's movements are drawn.
        self.scale = 1.0
        #: Where the drawing's points are measured from, in the project's coordinates.
        self.origin = np.zeros(3)
        #: What highlight() last marked: ("node" | "member" | "members", key), or None.
        self.selection = None
        #: What hover() last marked: ("node" | "member", id), or None.
        self.hovered = None
        #: Whether the nodes, members and loads are labelled.
        self.labels = False
        #: Whether the colour bar and its heading are drawn in the picture. The app's own
        #: view turns it off and has the window draw one over it (overlays.Legend); a
        #: picture saved to a file keeps it, there being no window to draw it over.
        self.colour_bar = True
        #: The colours of the colour bar, as RGB rows, while one is drawn, else None: what an
        #: animation keeps exact in its palette.
        self.legend_colours = None
        #: Whether the result's title is drawn in the picture, as the colour bar is: the
        #: app's own view has the window say it in the study card over the view.
        self.title_text = True
        #: What a result shows of itself: its movements drawn (a shape that isn't deformed
        #: stays where the members are), the members' original position under it in grey,
        #: and the layers hidden, by LAYERS' names.
        self.deformed = self.ghost = True
        self.hidden = frozenset()
        #: The overall dimensions drawn on the model (flexus.app.dimensions.Dimensions), or
        #: None; and whether their values are drawn too, in the picture: the app's own view
        #: has the window draw them as chips over it.
        self.dimensions = None
        self.dimension_words = True
        #: The axes of the dimensions too short on the screen to draw (set_hidden_dimensions).
        self.dimensions_hidden = frozenset()
        #: Which of the sequence's frames is drawn, from 0: a still picture shows the first.
        self.phase = 0
        self._actors = {}
        self._lines = None          # the viz.Lines drawn: the model's members, or a result's
        self._poly = None           # their PolyData, whose points the overlays share
        self._base = None           # a result's points before they move, from the origin
        self._moves = None          # and how far each moves, both float32, for a shape
        self._title = None          # the result's title, a vtkTextActor
        self._node_index = {}       # node id -> its point
        self._member_index = {}     # member id -> its index in the drawn lines' ids
        self._points_version = 0    # counts changes to the drawn points, for the pick cache
        self._cache = self._cache_key = None
        self._solid = None          # the solids.Solid drawn, or None while members are lines
        self._solid_poly = None     # its PolyData, whose points and normals frames write
        self._solid_base = self._solid_moves = None    # float32, from the origin
        self._solid_normals = self._solid_turns = None
        self._solid_rgb = None      # (V, 3) bytes: each point's own colour, unmarked
        self._solid_plain = True    # whether that is the member colour, not a result's
        # (the solids.Shapes, the viz.Lines, the solid of those members), as last built
        self._built = (None, None, None)
        self._reach = None          # (solid, each drawn line's member's reach, metres)
        # ((elevation, azimuth), window size) while the camera is as a fit left it.
        self._fitted = None
        self._camera = None     # the viz.Camera of the last fit
        self._fit_scale = None  # the camera's parallel scale as the last fit left it
        self._kind = None       # what is drawn: a "model", a "result" or a "diagram"
        self._again = False     # whether that, of the same scene, was drawn before it too
        #: Where the window's cards stand over the view, which a fitted view keeps the model
        #: clear of: None for no cards, or a function that a fit calls for a (left, top, right,
        #: bottom) of each, in pixels at a device pixel ratio of 1 from the view's top left.
        self.cards = None
        self.colors = dict(DEFAULT_COLORS)
        plotter.set_background(self.colors["background"])
        # Either is turned on in VTK itself: pyvista's enable_anti_aliasing("fxaa") first
        # makes a render window of VTK's own, to ask whether VTK draws with EGL, and that
        # leaves Qt believing an OpenGL context is current when none is, which crashed Qt's
        # compositor (see gl.forget_current_context).
        if smoothing == "fxaa":
            plotter.render_window.SetMultiSamples(0)
            plotter.renderer.UseFXAAOn()
        else:
            plotter.render_window.SetMultiSamples(PICTURE_SAMPLES)
        self._axes = plotter.add_axes(interactive=False, line_width=3, color=self.colors["ink"],
                                      viewport=(0.0, 0.0, 0.12, 0.18))
        # The selection and the pointer's highlight: a renderer of their own on a layer of
        # its own, sharing the camera, so they are drawn over everything else. Then the
        # labels on the layer above, so the number of what is selected shows over the line
        # that marks it, as the Tk app draws them, with a result's title and colour bar.
        # FreeType smooths their text already, and FXAA there would smooth all that is
        # under them again.
        window = plotter.render_window
        layer = window.GetNumberOfLayers()
        window.SetNumberOfLayers(layer + 2)
        self.overlay = vtkRenderer()
        if smoothing == "fxaa":
            self.overlay.UseFXAAOn()
        self.label_renderer = vtkRenderer()
        for above, layered in enumerate((self.overlay, self.label_renderer)):
            layered.SetLayer(layer + above)
            layered.InteractiveOff()
            layered.SetActiveCamera(plotter.renderer.GetActiveCamera())
            window.AddRenderer(layered)
        plotter.renderer.AddObserver("StartEvent", self._keep_fitted)
        plotter.renderer.AddObserver("EndEvent", self._rendered)

    def set_colors(self, **colors):
        """Draw with ``colors``, by the names DEFAULT_COLORS has: a look's, as the window
        changes it. The background and the axes' letters change at once; the rest, the
        result's colour scale too, with the next drawing, which the view makes."""
        unknown = set(colors) - set(DEFAULT_COLORS)
        if unknown:
            raise ValueError(f"no colours called {sorted(unknown)}")
        self.colors.update(colors)
        if self.colors["top"] is None:
            self.plotter.set_background(self.colors["background"])
        else:
            self.plotter.set_background(self.colors["background"], top=self.colors["top"])
        ink = vtk_colour(self.colors["ink"])
        for caption in (self._axes.GetXAxisCaptionActor2D(), self._axes.GetYAxisCaptionActor2D(),
                        self._axes.GetZAxisCaptionActor2D()):
            caption.GetCaptionTextProperty().SetColor(*ink)

    # ---- the model ------------------------------------------------------------------------
    def show_model(self, scene, labels=None):
        """Draw ``scene``, a viz.Scene, in place of whatever was drawn. ``labels`` says
        whether to label it, and by default it is labelled if it is small enough
        (viz.LABEL_LIMIT). The selection stays if this is the scene drawn already, and is
        dropped for another one: in another project, member 2 is another member. A view
        that nobody has moved since it was fitted is fitted to the new drawing; one that
        was turned, panned or zoomed by hand stays as it is."""
        self._start(scene, None)
        self._draw_members(scene)
        self._draw_supports(scene)
        self._draw_loads(scene)
        self.show_labels(scene.label_count <= viz.LABEL_LIMIT if labels is None else labels)
        self._apply_display()
        self._finish()

    def _draw_members(self, scene):
        """The model's members as lines, with its nodes, or as their solids, which cover the
        nodes, as the Solid mockup draws them."""
        lines = scene.members
        self._draw_lines(lines, lines_poly(lines.points - self.origin, lines.segments))
        solid = self._model_solid(scene)
        if solid is not None:
            self._draw_solid(solid, "members")
            return
        # pyvista refuses a mesh with nothing to draw, as a project without members has.
        if len(lines.segments):
            self._add("members", self.plotter.add_mesh(
                self._poly, color=self.colors["member"], line_width=self._px(MEMBER_WIDTH),
                lighting=False, pickable=False, reset_camera=False, render=False))
        self._draw_nodes(scene)

    def show_loads(self, scene):
        """Draw the loads of ``scene`` in place of those drawn: it is the model drawn now, with
        other loads (viz.with_loads). All else stays, the camera too, so that going from one load
        case to the next moves nothing but the arrows; only a view that nobody has moved is
        fitted again, if an arrow would run out of it or under a card."""
        self.scene = scene
        self._remove("loads")
        self._draw_loads(scene)
        if self.labels:
            self.show_labels(True)  # they say the loads' values
        else:
            self._apply_display()
        if self._fitted is not None and not self._in_sight(scene.loads):
            self._look(*self._fitted[0], again=True)

    def _in_sight(self, loads):
        """Whether the window shows both ends of every arrow of ``loads``, [viz.Arrows], and none
        of them under a card."""
        size = self.plotter.render_window.GetSize()
        cards = self._card_shares(*size)
        for arrows in loads:
            xy, _ = self.to_display(np.concatenate([arrows.tails, arrows.tails + arrows.vectors]))
            if (xy < 0).any() or (xy > size).any():
                return False
            x, y = xy[:, 0] / size[0], 1.0 - xy[:, 1] / size[1]
            for left, top, right, foot in cards:
                if ((x > left) & (x < right) & (y > top) & (y < foot)).any():
                    return False
        return True

    def _start(self, scene, sequence, diagram=None, design=None):
        """Clear the drawing for ``scene``, and ``sequence`` or ``diagram`` if a result of it
        is drawn, or ``design`` if its buckling lengths are."""
        kind = ("result" if sequence is not None else "diagram" if diagram is not None
                else "model" if design is None else "design")
        self._again = scene is self.scene and kind == self._kind
        self._kind = kind
        if scene is not self.scene:
            self.selection = None
        self._remove(*LAYERS)
        self.labels = False  # a new drawing is labelled only once it is asked to be
        self.hovered = None
        self.scene, self.sequence = scene, sequence
        self._base = self._moves = self._title = None
        self._solid = self._solid_poly = self._solid_rgb = None
        self._solid_base = self._solid_moves = self._solid_normals = self._solid_turns = None
        self.diagram, self.design = diagram, design
        self.origin = middle(scene.nodes)

    def _draw_lines(self, lines, poly):
        """Make ``lines``, drawn as ``poly``, what picks find and overlays mark."""
        self._lines, self._poly = lines, poly
        self._node_index = {nid: i for i, nid in enumerate(lines.node_ids)}
        self._member_index = {mid: k for k, mid in enumerate(lines.ids)}
        self._points_version += 1

    def _finish(self):
        """Mark the selection again, on what is drawn now, and fit a view that nobody has
        moved to it: one that showed the same scene the same way just before, as another
        combination of an envelope, only if it doesn't show this one well as it is."""
        self._draw_dimensions()
        if self.selection is not None:
            self.highlight(*self.selection)
        if self._fitted is not None:
            self._look(*self._fitted[0], again=self._again)

    def set_dimensions(self, dimensions):
        """Draw the overall dimensions ``dimensions`` (flexus.app.dimensions.Dimensions) on
        the model, or none for None. They hold for the drawings that follow, and are drawn
        again now."""
        self.dimensions = dimensions
        if self.scene is not None:
            self._draw_dimensions()
            if self._fitted is not None:  # a view nobody moved holds them as it holds the model
                self._look(*self._fitted[0])

    def set_hidden_dimensions(self, axes):
        """Leave out the dimensions along ``axes`` ("x", "y", "z"), their lines, arrowheads
        and words, as they are too short on the screen to read, as one along the line of
        sight. The view is fitted to all of them, so hiding one moves nothing."""
        axes = frozenset(axes)
        if axes != self.dimensions_hidden:
            self.dimensions_hidden = axes
            if self.scene is not None:
                self._draw_dimensions()

    def _draw_dimensions(self):
        """The extension lines and dimension lines in the look's dimension colour, with a
        filled arrowhead at each end, on the undeformed model."""
        self._remove("dimensions")
        found = self.dimensions
        if not found or self.scene is None:
            return
        pieces, segments, count = [], [], 0
        for a, b in found.extensions:
            pieces += [a, b]
            segments.append((count, count + 1))
            count += 2
        kept = [d for d in found.dimensions if d.axis not in self.dimensions_hidden]
        for d in kept:
            pieces += [d.a, d.b]
            segments.append((count, count + 1))
            count += 2
        colour = self.colors["dimension"]
        lines = lines_poly(np.array(pieces) - self.origin, segments)
        self._add("dimensions", self.plotter.add_mesh(
            lines, color=colour, line_width=self._px(DIMENSION_WIDTH), lighting=False,
            pickable=False, reset_camera=False, render=False))
        arrows = np.concatenate([found.arrows[2 * k:2 * k + 2] for k, d in
                                 enumerate(found.dimensions)
                                 if d.axis not in self.dimensions_hidden] or [found.arrows[:0]])
        if len(arrows):
            flat = (arrows.reshape(-1, 3) - self.origin).astype(np.float32)
            faces = np.column_stack([np.full(len(arrows), 3),
                                     np.arange(len(flat)).reshape(-1, 3)]).ravel()
            heads = pv.PolyData(flat, faces)
            self._add("dimensions", self.plotter.add_mesh(
                heads, color=colour, lighting=False, pickable=False, reset_camera=False,
                render=False))
        if self.dimension_words and kept:
            actor = self.plotter.add_point_labels(
                self._local([d.at for d in kept]),
                [d.text for d in kept], font_size=LABEL_FONT,
                text_color=self.colors["ink"], bold=True, show_points=False,
                always_visible=True, reset_camera=False, render=False, shape="rounded_rect",
                shape_color=self.colors["dimension_chip"], shape_opacity=1.0)
            self.plotter.remove_actor(actor, render=False)
            self.label_renderer.AddViewProp(actor)
            self._add("dimensions", actor)

    def pixels_per_metre(self):
        """How many px of the view a metre of the model is drawn with: one scale everywhere,
        as the projection is parallel. Display px, as VTK counts them."""
        camera = self.plotter.renderer.GetActiveCamera()
        height = self.plotter.render_window.GetSize()[1]
        scale = camera.GetParallelScale()
        return height / (2.0 * scale) if scale > 0 else 0.0

    def _draw_nodes(self, scene):
        if not len(scene.nodes):
            return
        size = NODE_SIZE if len(scene.nodes) <= MANY_NODES else NODE_SIZE_MANY
        self._add("nodes", self.plotter.add_mesh(
            pv.PolyData(self._local(scene.nodes)), color=self.colors["ink"],
            point_size=self._px(size), render_points_as_spheres=True, pickable=False,
            reset_camera=False, render=False))

    def _draw_supports(self, scene, drawn=None):
        """Each kind of support as one set of glyphs at its nodes: at all of them, or only
        at those of the nodes ``drawn`` holds, by id."""
        shapes = support_shapes()
        for kind, at in scene.supports.items():
            if drawn is not None:
                at = at[[scene.node_ids[i] in drawn for i in at]]
                if not len(at):
                    continue
            glyphs = pv.PolyData(self._local(scene.nodes[at])).glyph(
                geom=shapes[kind], orient=False, scale=False, factor=SUPPORT_SIZE * scene.size)
            # Lit, to show their shape, but with light enough all round that every face
            # stays near the supports' colour.
            self._add("supports", self.plotter.add_mesh(
                glyphs, color=self.colors["support"], smooth_shading=False, ambient=0.35,
                diffuse=0.75, pickable=False, reset_camera=False, render=False))

    def _draw_loads(self, scene):
        """Each kind of load arrow as one set of shafts and one of heads. A force ends at
        its node and a moment starts there with two heads, as in the Tk app; a member
        load's arrows end on the member, joined by a line along their tails."""
        head = HEAD_SIZE * scene.size
        for arrows in scene.loads:
            tails = arrows.tails - self.origin
            tips = tails + arrows.vectors
            unit = arrows.vectors / np.linalg.norm(arrows.vectors, axis=1)[:, None]
            count = len(tails)
            # The shaft stops inside the head, so it doesn't show through the cone's tip.
            points = [tails, tips - unit * (0.8 * head)]
            segments = [np.stack([np.arange(count), np.arange(count) + count], axis=1)]
            if arrows.lines is not None and len(arrows.lines):
                along = len(arrows.lines)
                points.append(arrows.lines.reshape(-1, 3) - self.origin)
                segments.append(2 * count + np.arange(2 * along).reshape(along, 2))
            self._add("loads", self.plotter.add_mesh(
                lines_poly(np.concatenate(points), np.concatenate(segments)),
                color=palette.LOAD, line_width=self._px(LOAD_WIDTH), lighting=False,
                pickable=False, reset_camera=False, render=False))
            heads = [tips] if arrows.heads == 1 else [tips, tips - unit * (0.9 * head)]
            self._add("loads", self._instanced(np.concatenate(heads),
                                               np.concatenate([unit] * len(heads)), head))

    def _instanced(self, points, directions, size):
        """A load head at each of ``points``, pointing along ``directions``: copies of one
        cone that the graphics card draws, rather than a mesh with a cone for each."""
        source = pv.PolyData(np.ascontiguousarray(points, dtype=np.float32))
        source.point_data["direction"] = np.ascontiguousarray(directions, dtype=np.float32)
        mapper = vtkGlyph3DMapper()
        mapper.SetInputData(source)
        mapper.SetSourceData(head_shape())
        mapper.SetOrientationArray("direction")
        mapper.SetOrientationModeToDirection()
        # Every copy ``size`` long. With scaling off, the scale factor would be ignored too.
        mapper.ScalingOn()
        mapper.SetScaleModeToNoDataScaling()
        mapper.SetScaleFactor(size)
        mapper.ScalarVisibilityOff()  # or the directions would colour the cones
        actor = pv.Actor(mapper=mapper)
        actor.prop.color = palette.LOAD
        actor.prop.lighting = False  # flat, in the shafts' colour, as the Tk app draws them
        actor.SetPickable(False)
        self.plotter.add_actor(actor, reset_camera=False, render=False)
        return actor

    def show_labels(self, on):
        """Label the model's nodes and members with their numbers, and its loads with their
        values, or take the labels away. A result is labelled where the model stands, and has
        no loads to label, since it draws none, as the buckling lengths don't."""
        self._remove("labels")
        self.labels = bool(on)
        scene = self.scene
        if not on or scene is None:
            return
        node_labels = [(point, f"  {text}") for point, text in scene.node_labels]
        load_labels = [label for arrows in scene.loads for label in arrows.labels
                       ] if self._kind == "model" else []
        for labels, font, options in (
                (node_labels, LABEL_FONT, {"justification_horizontal": "left"}),
                (scene.member_labels, LABEL_FONT, {"shape": "rounded_rect",
                                                   "shape_color": self.colors["surface"],
                                                   "shape_opacity": 0.9}),
                (load_labels, LOAD_FONT, {})):
            if labels:
                options = {"shape": None, **options}
                actor = self.plotter.add_point_labels(
                    self._local([point for point, _ in labels]), [text for _, text in labels],
                    font_size=font, text_color=self.colors["ink"], bold=False,
                    show_points=False, always_visible=True, reset_camera=False, render=False,
                    **options)
                self.plotter.remove_actor(actor, render=False)
                self.label_renderer.AddViewProp(actor)  # over the selection
                self._add("labels", actor)
        self._apply_display()

    # ---- solids ---------------------------------------------------------------------------
    def _model_solid(self, scene):
        """The solid of ``scene``'s members where it has their solids, built once for the same
        solids on the same lines, whatever loads are drawn on them, else None."""
        if scene.solids is None:
            return None
        shapes, lines, solid = self._built
        if shapes is not scene.solids or lines is not scene.members:
            solid = solids.build(scene.solids, scene.members)
            self._built = (scene.solids, scene.members, solid)
        return solid

    def _dark(self):
        """Whether the view's background is dark, as a dark look's is."""
        red, green, blue = vtk_colour(self.colors["background"])
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.5

    def _result_scale(self, sequence):
        """The colour scale ``sequence`` is drawn in: its own, as the normal stress's, greyed
        as the look's is while the results are out of date, or the look's."""
        scale = self.colors["scale"]
        if sequence.scale is None:
            return scale
        ground = tuple(scale[3:]) if scale is not None else ()
        return (*sequence.scale, *ground)

    def _draw_solid(self, solid, layer, values=None, lut=None):
        """Draw ``solid`` (flexus.app.solids.Solid) as one lit surface, in the look's member
        colour, or with ``values`` at its points in the colours ``lut`` gives them (grey for
        none), with its edges over it, as the design's renders draw the solids."""
        base = np.array(solid.points - self.origin, dtype=np.float32, order="C")
        normals = np.array(solid.normals, dtype=np.float32, order="C")
        poly = pv.PolyData()
        poly.points = base.copy()
        if len(solid.triangles):
            poly.faces = pv.CellArray.from_regular_cells(
                np.ascontiguousarray(solid.triangles, dtype=np.int64))
        poly.point_data["Normals"] = normals.copy()
        poly.point_data.active_normals_name = "Normals"
        if values is None:
            rgb = np.empty((len(base), 3), dtype=np.uint8)
            rgb[:] = np.round(np.array(vtk_colour(self.colors["solid"])) * 255)
        else:
            rgb = _value_colours(values, lut)
        poly.point_data["rgb"] = rgb.copy()
        self._solid, self._solid_poly = solid, poly
        self._solid_base, self._solid_normals, self._solid_rgb = base, normals, rgb
        self._solid_plain = values is None
        if not len(solid.triangles):
            return
        mapper = pv.DataSetMapper(poly)
        mapper.SetScalarModeToUsePointFieldData()
        mapper.SelectColorArray("rgb")
        mapper.SetColorModeToDirectScalars()
        mapper.ScalarVisibilityOn()
        actor = pv.Actor(mapper=mapper)
        dark = self._dark()
        material = (VALUES_DARK if dark else VALUES_LIGHT) if values is not None else (
            SOLID_DARK if dark else SOLID_LIGHT)
        for name, value in material.items():
            setattr(actor.prop, name, value)
        actor.prop.interpolation = "Phong"
        actor.SetPickable(False)
        self.plotter.add_actor(actor, reset_camera=False, render=False)
        self._add(layer, actor)
        edges = pv.PolyData()
        edges.SetPoints(poly.GetPoints())  # shared: the edges follow the surface
        edges.lines = pv.CellArray.from_regular_cells(
            np.ascontiguousarray(solid.edges, dtype=np.int64))
        colour, opacity = EDGE_DARK if dark else EDGE_LIGHT
        line = pv.Actor(mapper=pv.DataSetMapper(edges))
        line.prop.color = colour
        line.prop.opacity = opacity
        line.prop.line_width = self._px(EDGE_WIDTH)
        line.prop.lighting = False
        line.SetPickable(False)
        self.plotter.add_actor(line, reset_camera=False, render=False)
        self._add(layer, line)

    def _paint_solid(self):
        """Colour the solid's points as what is marked says: each its own colour, those of a
        member under the pointer tinted with the accent, and the selected members' the
        accent, as the Solid mockup draws its selected cross beam. In a result's colours they
        all keep their own, and what is marked is only outlined (highlight, hover): the accent
        would hide what is asked of the member, and could be read as a value, Daylight's blue
        as the normal stress's compression."""
        if self._solid is None or self._solid_poly is None or not self._solid_plain:
            return
        rgb = np.asarray(self._solid_poly.point_data["rgb"])
        rgb[:] = self._solid_rgb
        lift = ACCENT_LIFT_DARK if self._dark() else ACCENT_LIFT_LIGHT
        accent = np.minimum(np.round(np.array(vtk_colour(self.colors["accent"])) * 255 * lift),
                            255)
        hovered = self._marked_members(self.hovered)
        if len(hovered):
            on = np.isin(self._solid.member, hovered)
            rgb[on] = np.round(rgb[on] * (1 - HOVER_TINT) + accent * HOVER_TINT)
        chosen = self._marked_members(self.selection)
        if len(chosen):
            rgb[np.isin(self._solid.member, chosen)] = accent
        self._solid_poly.GetPointData().GetArray("rgb").Modified()

    def _marked_members(self, marked):
        """The solid's members (indices) that ``marked``, ("member" | "members", key) as
        highlight and hover take it, names; none for a node or nothing."""
        if marked is None or self._solid is None:
            return np.zeros(0, dtype=np.int64)
        kind, key = marked
        if kind not in ("member", "members"):
            return np.zeros(0, dtype=np.int64)
        wanted = {key} if kind == "member" else set(key)
        return np.array([k for k, mid in enumerate(self._solid.ids) if mid in wanted],
                        dtype=np.int64)

    def _silhouette(self, members, colour, width):
        """The outline of the solids of ``members`` (indices) as the camera sees them, in
        ``colour``, over everything, as a selected line is drawn."""
        solid = self._solid
        cells = solid.same[solid.triangles[np.isin(solid.owner, members)]]
        if not len(cells):
            return None
        poly = pv.PolyData()
        poly.SetPoints(self._solid_poly.GetPoints())  # shared: it follows the frames
        poly.faces = pv.CellArray.from_regular_cells(np.ascontiguousarray(cells, dtype=np.int64))
        outline = vtkPolyDataSilhouette()
        outline.SetInputData(poly)
        outline.SetCamera(self.plotter.renderer.GetActiveCamera())
        outline.SetDirectionToCameraVector()  # the view is a parallel projection
        outline.SetEnableFeatureAngle(False)
        outline.BorderEdgesOn()
        mapper = vtkPolyDataMapper()
        mapper.SetInputConnection(outline.GetOutputPort())
        actor = pv.Actor(mapper=mapper)
        actor.prop.color = colour
        actor.prop.line_width = self._px(width)
        actor.prop.lighting = False
        self.overlay.AddActor(actor)
        return actor

    def _solid_radii(self):
        """How far each member's solid reaches from its line on the screen, in display px, by
        the drawn lines' ids, for picking: none where there is no solid."""
        if self._solid is None:
            return None
        if self._reach is None or self._reach[0] is not self._solid:
            reach = dict(zip(self._solid.ids, self._solid.reach, strict=True))
            self._reach = (self._solid, np.array([reach.get(mid, 0.0) for mid in self._lines.ids],
                                                 dtype=np.float32))
        return self._reach[1] * np.float32(self.pixels_per_metre())

    # ---- results --------------------------------------------------------------------------
    def show_result(self, scene, sequence, scale=1.0):
        """Draw ``sequence``, a viz.FrameSequence of a result of the project that ``scene``
        draws, in place of whatever was drawn: a shape moved ``scale`` times the size of its
        movements, over the members' original position in grey, and coloured by how far
        each point moves; or the members where they stand, coloured by a value of each
        piece, such as its stress, and grey where it has none. A still picture shows the
        sequence's first frame, which for a mode is its whole shape. The supports are drawn
        as in the model, but only at the nodes the result has, as in the Tk app: the
        analysis leaves out a node that no member uses, with its support. The nodes, loads
        and labels aren't drawn. A colour bar on the right says what the colours mean, and
        the title over the view what the result is. The selection stays, as in show_model,
        and is marked on the result's lines."""
        self._start(scene, sequence)
        self.scale = float(scale)
        self.phase = 0
        lines = sequence.lines
        self._base = np.array(lines.points - self.origin, dtype=np.float32, order="C")
        self._draw_lines(lines, lines_poly(self._base, lines.segments))
        lut = lookup_table(*sequence.value_range, scale=self._result_scale(sequence))
        frames = sequence.solid
        if frames is not None:  # on the solids, whose lines are only picked, not drawn
            self._draw_solid(frames.solid, "result", frames.values, lut)
            if frames.moves is not None:
                self._solid_moves = np.array(frames.moves, dtype=np.float32, order="C")
                self._solid_turns = np.array(frames.turns, dtype=np.float32, order="C")
        if sequence.displacement is not None:
            self._moves = np.array(sequence.displacement, dtype=np.float32, order="C")
            self._write_points()
            self._add("original", self.plotter.add_mesh(
                lines_poly(self._base, lines.segments), color=palette.AXIS,
                line_width=self._px(ORIGINAL_WIDTH), lighting=False, pickable=False,
                reset_camera=False, render=False))
        if frames is None:
            self._add("result", self._coloured(lut))
        self._draw_supports(scene, self._node_index)
        self._draw_legend(lut)
        self._apply_display()
        self._finish()

    def _coloured(self, lut):
        """An actor drawing the result's lines in the colours ``lut`` gives its values: at
        its points, blended along each line, or one to each line."""
        sequence, poly = self.sequence, self._poly
        mapper = pv.DataSetMapper(poly)
        if sequence.point_values is not None:
            poly.point_data["value"] = np.asarray(sequence.point_values, dtype=float)
            mapper.SetScalarModeToUsePointFieldData()
            # Blended through the colours between, as matplotlib does, rather than straight
            # from one end's colour to the other's, which would cut across the ramp.
            mapper.SetInterpolateScalarsBeforeMapping(True)
        else:
            poly.cell_data["value"] = np.asarray(sequence.segment_values, dtype=float)
            mapper.SetScalarModeToUseCellFieldData()
        mapper.SelectColorArray("value")
        mapper.SetLookupTable(lut)
        mapper.SetScalarRange(*sequence.value_range)  # the same for every frame
        mapper.SetColorModeToMapScalars()
        mapper.ScalarVisibilityOn()
        actor = pv.Actor(mapper=mapper)
        actor.prop.line_width = self._px(STRESS_WIDTH if self._moves is None else SHAPE_WIDTH)
        actor.prop.lighting = False
        actor.SetPickable(False)
        self.plotter.add_actor(actor, reset_camera=False, render=False)
        return actor

    def _draw_legend(self, lut):
        """The result's title, top left, and its colour bar, on the right, marked at round
        values (views.ticks), drawn over the rest with the labels. As in the Tk app, there is
        no colour bar where nothing has a value, as in the stress of members whose sections
        have no cy and cz."""
        sequence = self.sequence
        self.legend_colours = None
        self._title = self._text(TITLE_AT, TITLE_FONT)
        self._title.GetTextProperty().SetVerticalJustificationToTop()  # hangs from TITLE_AT
        self._set_title()
        self._title.SetVisibility(self.title_text)  # its room stays, for the card
        self._add_legend(self._title)
        values = sequence.values
        if not self.colour_bar or values is None or not np.isfinite(values).any():
            return
        self.legend_colours = np.asarray(lut.values)[:, :3]
        bar = vtkScalarBarActor()
        bar.SetLookupTable(lut)
        bar.SetMaximumNumberOfColors(lut.GetNumberOfColors())
        bar.SetOrientationToVertical()
        bar.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        bar.SetPosition(*BAR_AT)
        bar.SetWidth(BAR_SIZE[0])
        bar.SetHeight(BAR_SIZE[1])
        bar.SetBarRatio(BAR_WIDTH)
        # The marks at their font's own size, rather than one that VTK fits to the box.
        bar.SetUnconstrainedFontSize(True)
        self._style(bar.GetLabelTextProperty(), BAR_LABEL_FONT, self.colors["muted"])
        marks = vtkDoubleArray()
        for value in views.ticks(*sequence.value_range):
            marks.InsertNextValue(value)
        bar.SetUseCustomLabels(True)
        bar.SetCustomLabels(marks)
        bar.SetLabelFormat("%g")
        self._add_legend(bar)
        # What the colours mean, over the bar and on two lines, so it fits in the strip kept
        # for the bar: VTK would centre a title of its own over the whole box, not the bar.
        heading = self._text((BAR_AT[0] + BAR_WIDTH * BAR_SIZE[0] / 2,
                              BAR_AT[1] + BAR_SIZE[1] + 0.02), BAR_TITLE_FONT)
        heading.GetTextProperty().SetJustificationToCentered()  # and stands on its point
        head, _, tail = sequence.quantity.rpartition(" ")
        heading.SetInput(f"{head}\n{tail}" if head else tail)
        self._add_legend(heading)

    def _add_legend(self, actor):
        actor.SetPickable(False)
        self.label_renderer.AddViewProp(actor)
        self._add("legend", actor)

    def _text(self, at, size):
        """A text in the ink's colour at ``at``, in shares of the view's width and height
        from its bottom left: its bottom left corner, unless it is justified otherwise."""
        text = vtkTextActor()
        text.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        text.SetPosition(*at)
        self._style(text.GetTextProperty(), size, self.colors["ink"])
        return text

    @staticmethod
    def _style(text, size, ink):
        text.SetFontSize(size)
        text.SetColor(*vtk_colour(ink))
        text.SetBold(False)
        text.SetItalic(False)
        text.SetShadow(False)

    def _set_title(self):
        self._title.SetInput(views.title(self.sequence, self.scale))

    def set_scale(self, scale):
        """Draw the result's movements ``scale`` times their size, writing its points into
        VTK's own array rather than build anything again, and say so in its title. A view
        that nobody has moved is fitted to the shape as it now is."""
        self.scale = float(scale)
        if self.sequence is None:
            return
        if self._moves is not None:
            self._write_points()
        self._set_title()
        if self._fitted is not None:
            self._look(*self._fitted[0])

    def set_display(self, deformed=True, ghost=True, hidden=()):
        """Draw a shape deformed or not, with the original position under it or not, and
        leave out the layers in ``hidden``, by LAYERS' names ("supports", "loads" and
        "labels" can be left out). It holds for the drawings that follow too."""
        self.deformed, self.ghost, self.hidden = bool(deformed), bool(ghost), frozenset(hidden)
        if self.sequence is not None and self._moves is not None:
            self._write_points()
        self._apply_display()

    def _apply_display(self):
        """Show or hide each layer as the display says: the original position (the ghost)
        only while the shape is deformed, since where it isn't, it lies under the shape."""
        for layer in ("supports", "loads", "labels"):
            for actor in self._actors.get(layer, ()):
                actor.SetVisibility(layer not in self.hidden)
        for actor in self._actors.get("original", ()):
            actor.SetVisibility(self.ghost and self.deformed)

    def set_phase(self, index):
        """Draw frame ``index`` of the result's sequence, which a mode's cycle has many of,
        writing the points into VTK's own array as set_scale does, and nothing more: the
        selection and labels follow the points. A sequence of one frame has no other."""
        if self.sequence is None or self._moves is None:
            return
        self.phase = index % len(self.sequence)
        self._write_points()

    def _write_points(self):
        """Move the result's lines to the frame ``phase``, the first, a still picture, unless
        the view is playing it, with the exaggeration ``scale``, in VTK's own points, which
        the overlays share. Not moved at all while the shape isn't to be drawn deformed."""
        amplitudes = self.sequence.amplitudes
        amplitude = float(amplitudes[self.phase % len(amplitudes)]) * self.scale
        if not self.deformed:
            amplitude = 0.0
        points = np.asarray(self._poly.points)  # a plain view of VTK's memory
        np.multiply(self._moves, amplitude, out=points)
        points += self._base
        self._poly.GetPoints().Modified()
        if self._solid_moves is not None:
            points = np.asarray(self._solid_poly.points)
            np.multiply(self._solid_moves, amplitude, out=points)
            points += self._solid_base
            self._solid_poly.GetPoints().Modified()
            normals = self._solid_poly.GetPointData().GetNormals()
            turned = np.asarray(self._solid_poly.point_data["Normals"])
            np.multiply(self._solid_turns, amplitude, out=turned)
            turned += self._solid_normals
            normals.Modified()
        self._points_version += 1

    # ---- force diagrams -------------------------------------------------------------------
    def show_diagram(self, scene, diagram, labels=None):
        """Draw ``diagram``, a flexus.app.diagrams.Diagram of the project ``scene`` draws, in
        place of whatever was drawn, as the Diagrams mockup does: the members as they stand
        in a thin plain line, the supports, and on every member the force as a band, filled
        translucent, outlined and hatched, in the look's colour for a positive value and for a
        negative one (set_colors' diag_pos and diag_neg): of an envelope, with two curves to a
        member. The diagram is four VTK objects however many members, built from its arrays.
        ``labels`` as for show_model."""
        self._start(scene, None, diagram)
        lines = scene.members
        self._draw_lines(lines, lines_poly(lines.points - self.origin, lines.segments))
        if len(lines.segments):
            self._add("members", self.plotter.add_mesh(
                self._poly, color=self.colors["member"],
                line_width=self._px(DIAGRAM_MEMBER_WIDTH),
                lighting=False, pickable=False, reset_camera=False, render=False))
        self._draw_supports(scene)
        self._draw_diagram(diagram)
        if self.title_text:  # a picture saved to a file, which has no window to say it
            self._draw_diagram_words(diagram)
        self.show_labels(False if labels is None else labels)
        self._apply_display()
        self._finish()

    def _draw_diagram(self, diagram):
        """The diagram's fill, outline and hatching, each one VTK object on the points the
        diagram gives, which are measured from the origin."""
        if not (len(diagram.fill) or len(diagram.outline) or len(diagram.hatch)):
            return
        points = np.array(diagram.points - self.origin, dtype=np.float32, order="C")
        value = np.asarray(diagram.value, dtype=np.float32)
        lut = diagram_table(self.colors["diag_neg"], self.colors["diag_pos"])
        for cells, kind, width, opacity in (
                (diagram.fill, "polys", None, DIAGRAM_FILL),
                (diagram.hatch, "lines", DIAGRAM_HATCH, DIAGRAM_HATCH_OPACITY),
                (diagram.outline, "lines", DIAGRAM_OUTLINE, 1.0)):
            if not len(cells):
                continue
            poly = pv.PolyData()
            poly.points = points
            array = pv.CellArray.from_regular_cells(np.ascontiguousarray(cells, dtype=np.int64))
            if kind == "polys":
                poly.faces = array
            else:
                poly.lines = array
            poly.point_data["value"] = value
            mapper = pv.DataSetMapper(poly)
            mapper.SetScalarModeToUsePointFieldData()
            # The colour is looked up from the value at each pixel, so it changes where the
            # value crosses 0 and not at a station.
            mapper.SetInterpolateScalarsBeforeMapping(True)
            mapper.SelectColorArray("value")
            mapper.SetLookupTable(lut)
            mapper.SetScalarRange(-1.0, 1.0)
            mapper.SetColorModeToMapScalars()
            mapper.ScalarVisibilityOn()
            actor = pv.Actor(mapper=mapper)
            actor.prop.lighting = False
            actor.prop.opacity = opacity
            if width is not None:
                actor.prop.line_width = self._px(width)
            actor.SetPickable(False)
            self.plotter.add_actor(actor, reset_camera=False, render=False)
            self._add("diagram", actor)

    def _draw_diagram_words(self, diagram):
        """What the diagram is, in its top left corner, and its largest peaks labelled at their
        tips: what the window's key and labels (diagramcards) say over the interactive view."""
        title = self._text(TITLE_AT, TITLE_FONT)
        title.GetTextProperty().SetVerticalJustificationToTop()
        words = diagrams.caption(diagram).replace(". ", ".\n", 1)
        title.SetInput(f"{words}\n{diagram.note}" if diagram.note else words)
        self._add_legend(title)
        peaks = (diagram.peaks[:diagrams.LABELS] if self.peaks is None else self.peaks)
        if not peaks:
            return
        actor = self.plotter.add_point_labels(
            self._local([peak.point for peak in peaks]),
            [f"{peak.member}: {diagrams.signed(peak.value)}" + (f" · {peak.by}" if peak.by else "")
             for peak in peaks],
            font_size=LABEL_FONT, text_color=self.colors["ink"], bold=False, show_points=False,
            always_visible=True, reset_camera=False, render=False, shape="rounded_rect",
            shape_color=self.colors["surface"], shape_opacity=0.9)
        self.plotter.remove_actor(actor, render=False)
        self.label_renderer.AddViewProp(actor)
        self._add("legend", actor)

    # ---- buckling lengths -----------------------------------------------------------------
    def show_design(self, scene, design, labels=None, selection=None):
        """Draw ``design``, a flexus.app.designview.DesignView of the project ``scene`` draws, in
        place of whatever was drawn, as the S2 boards do: the model without its loads, the
        members it flags in the look's colour for what is to look at (set_colors' warning), and
        each half wave as a line over a translucent fill, with a dot at each end, in that colour
        or the accent. The waves are three VTK objects for each of the two, however many.
        ``labels`` as for show_model. ``selection`` is what is marked, (kind, key) as highlight
        takes them, or None for nothing: the waves are those of what is selected."""
        self._start(scene, None, design=design)
        self.selection = selection
        self._draw_members(scene)
        self._draw_supports(scene)
        self._draw_flagged(design.flagged)
        for tone, colour in ((designview.CHOSEN, "accent"), (designview.LOOK, "warning")):
            waves = [wave for wave in design.waves if wave.tone == tone]
            if waves:
                self._draw_waves(waves, self.colors[colour])
        if self.title_text:  # a picture saved to a file, which has no window to say it
            self._draw_design_words(design)
        self.show_labels(scene.label_count <= viz.LABEL_LIMIT if labels is None else labels)
        self._apply_display()
        self._finish()

    def _draw_flagged(self, members):
        """Draw ``members``, by number, in the colour of what is to look at: their lines, wider
        than the others, or the solids' own points."""
        if not members:
            return
        colour = self.colors["warning"]
        if self._solid is not None:
            on = np.isin(self._solid.member, self._marked_members(("members", members)))
            lift = ACCENT_LIFT_DARK if self._dark() else ACCENT_LIFT_LIGHT
            self._solid_rgb[on] = np.minimum(np.round(np.array(vtk_colour(colour)) * 255 * lift),
                                             255)
            self._paint_solid()
            return
        actor = self._lines_of(members, colour, FLAGGED_WIDTH)
        if actor is not None:
            self.plotter.add_actor(actor, reset_camera=False, render=False)
            self._add("design", actor)

    def _draw_waves(self, waves, colour):
        """Draw ``waves`` (flexus.app.designview.Wave) in ``colour``: the fill between each one's
        base and its curve, its line, and the dots at its ends."""
        dark = self._dark()
        points, faces, count = [], [], 0
        for wave in waves:
            along = len(wave.curve)
            first = count + np.arange(along - 1)
            points += [wave.base, wave.curve]
            faces.append(np.column_stack([first, first + 1, first + along + 1, first + along]))
            count += 2 * along
        fill = pv.PolyData()
        fill.points = self._local(np.concatenate(points))
        fill.faces = pv.CellArray.from_regular_cells(np.concatenate(faces).astype(np.int64))
        strokes = [stroke for wave in waves for stroke in wave.strokes]
        starts = np.cumsum([0, *(len(stroke) for stroke in strokes[:-1])])
        at = np.concatenate([first + np.arange(len(stroke) - 1)
                             for first, stroke in zip(starts, strokes, strict=True)])
        line = lines_poly(np.concatenate(strokes) - self.origin, np.stack([at, at + 1], axis=1))
        ends = pv.PolyData(self._local(np.concatenate([wave.base[[0, -1]] for wave in waves])))
        for poly, style in (
                (fill, {"opacity": WAVE_FILL_DARK if dark else WAVE_FILL_LIGHT}),
                (line, {"line_width": self._px(WAVE_WIDTH)}),
                (ends, {"point_size": self._px(WAVE_END), "render_points_as_spheres": True})):
            self._add("design", self.plotter.add_mesh(
                poly, color=colour, lighting=False, pickable=False, reset_camera=False,
                render=False, **style))

    def _draw_design_words(self, design):
        """What the buckling lengths drawn are, in the top left corner, and what the chips on the
        waves say: what the window's card and chips say over the interactive view."""
        lines = [design.title]
        for key in design.keys:
            if key.count is not None:
                lines.append(f"{key.text}: {key.count}")
            elif design.waves and key.tone != designview.PLAIN:
                which = "Dashed" if key.dashed else "Whole line"
                lines.append(f"{which}: {key.text[0].lower()}{key.text[1:]}")
            else:
                lines.append(key.text)
        title = self._text(TITLE_AT, TITLE_FONT)
        title.GetTextProperty().SetVerticalJustificationToTop()
        title.SetInput("\n".join(lines))
        self._add_legend(title)
        chips = design.chips
        if chips:
            actor = self.plotter.add_point_labels(
                self._local([wave.curve[wave.at] for wave in chips]),
                [wave.chip for wave in chips], font_size=LABEL_FONT, text_color=self.colors["ink"],
                bold=False, show_points=False, always_visible=True, reset_camera=False,
                render=False, shape="rounded_rect", shape_color=self.colors["surface"],
                shape_opacity=0.9)
            self.plotter.remove_actor(actor, render=False)
            self.label_renderer.AddViewProp(actor)
            self._add("legend", actor)

    def _rendered(self, _renderer, _event):
        if self.on_render is not None:
            self.on_render()

    # ---- the camera -----------------------------------------------------------------------
    def set_view(self, name):
        """Look at the model from view ``name`` of viz.VIEWS ("3D", "Front", "Top" or
        "Side"), with a parallel projection, as the Tk app draws, and fitted to the window,
        load arrows included. Z points up the screen in every view but Top."""
        if name not in viz.VIEWS:
            raise ValueError(f"no view called {name!r}: choose one of {', '.join(viz.VIEWS)}")
        self._look(*viz.VIEWS[name])

    def fit(self):
        """Fit the model to the window again, load arrows included, looking from where the
        view looks now, however it was turned: only the zoom and the pan change, and Z
        points up the screen again, unless the view looks along Z."""
        camera = self.plotter.renderer.GetActiveCamera()
        eye = np.subtract(camera.GetPosition(), camera.GetFocalPoint())
        eye /= np.linalg.norm(eye)
        elevation = math.degrees(math.asin(np.clip(eye[2], -1.0, 1.0)))
        if abs(eye[2]) > 0.9999:
            # Looking along Z, as from the top, the screen's up says which way round, as
            # viz.view_pose makes it from the azimuth.
            up, sign = camera.GetViewUp(), math.copysign(1.0, eye[2])
            azimuth = math.degrees(math.atan2(-sign * up[1], -sign * up[0]))
        else:
            azimuth = math.degrees(math.atan2(eye[1], eye[0]))
        self._look(elevation, azimuth)

    def _look(self, elevation, azimuth, again=False):
        """Look at the model from (elevation, azimuth), in degrees, as viz.VIEWS has them,
        fitted to the window as it is now, and clear of the cards that stand over it. A result
        keeps the right of the window clear for its colour bar, and the top for its title. With
        ``again``, a camera that a fit left looking from there stays, if it still shows it all
        well (viz.fit_clear)."""
        scene = self.scene
        if scene is None:
            return
        width, height = self.plotter.render_window.GetSize()
        result = self.sequence is not None
        # The solids stand out from their lines by their sections' reach.
        reach = float(self._solid.reach.max(initial=0.0)) if self._solid is not None else 0.0
        extent, cards = self._extent(), self._card_shares(width, height)
        fits = ((elevation, azimuth), (width, height))
        now = self._camera if again and self._fitted == fits else None
        fitted = viz.fit_clear(extent, self._drawn(extent) if cards else (), elevation, azimuth,
                               width / max(height, 1), cards, now, pad=PAD * scene.size + reach,
                               reserve_right=BAR_ROOM if result else 0.0,
                               reserve_top=self._title_room(height) if result else 0.0)
        if fitted is now:
            return
        camera = self.plotter.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        camera.SetFocalPoint(*fitted.focal_point)
        camera.SetPosition(*fitted.position)
        camera.SetViewUp(*fitted.view_up)
        camera.SetParallelScale(fitted.parallel_scale)
        # Or pyvista would put its own camera in place of this one at the first render.
        self.plotter.renderer.camera_set = True
        self.plotter.renderer.ResetCameraClippingRange()
        self._fitted, self._camera = fits, fitted
        self._fit_scale = fitted.parallel_scale

    def _card_shares(self, width, height):
        """Where the cards stand over the view, with a gap round each, in shares of a window
        ``width`` by ``height`` pixels: [(left, top, right, bottom)]."""
        if self.cards is None:
            return []
        across, down = (self.pixel_ratio / max(pixels, 1) for pixels in (width, height))
        return [((left - CARD_GAP) * across, (top - CARD_GAP) * down,
                 (right + CARD_GAP) * across, (bottom + CARD_GAP) * down)
                for left, top, right, bottom in self.cards()]

    def _drawn(self, extent):
        """Points all over what is drawn, from the origin: ``extent``, which is most of a result
        or a diagram, and points along each member and at the foot of each support. LOOKED_AT of
        each or so, taken evenly from those of a large model."""
        lines, scene = self._lines, self.scene
        ends = np.asarray(lines.points, dtype=float)[lines.segments]
        count = int(np.clip(LOOKED_AT // max(len(ends), 1), 2, ALONG_MEMBER))
        along = np.linspace(0.0, 1.0, count)[None, :, None]
        members = (ends[:, :1] * (1.0 - along) + ends[:, 1:] * along).reshape(-1, 3)
        feet = [scene.nodes[at] - (0.0, 0.0, SUPPORT_SIZE * scene.size)
                for at in scene.supports.values()]
        found = [extent, *(points - self.origin for points in (members, *feet))]
        return np.concatenate([points[::max(1, len(points) // LOOKED_AT)] for points in found])

    def _title_room(self, height):
        """The share of a window ``height`` pixels high that the result's title takes at its
        top, with a gap under it: a line for each line of the title, at the font's size,
        which the render window's DPI turns into pixels."""
        lines = self._title.GetInput().count("\n") + 1
        pixels = (1.0 - TITLE_AT[1]) * height + (lines * 1.3 + 0.5) * TITLE_FONT * (
            self.plotter.render_window.GetDPI() / 72)
        return min(0.4, pixels / max(height, 1))

    def zoom_percent(self):
        """How large the model is drawn, in percent of the size a fit gives it: 100 as fitted,
        more once zoomed in. A camera that has not been fitted yet counts as fitted."""
        scale = self.plotter.renderer.GetActiveCamera().GetParallelScale()
        if self._fit_scale is None or scale <= 0:
            return 100
        return round(100 * self._fit_scale / scale)

    def camera_moved(self):
        """Say that the camera was turned, panned or zoomed by hand: the view stops being
        fitted to the window as the window changes size, and to the model as it changes."""
        self._fitted = None

    def _keep_fitted(self, _renderer, _event):
        """Before each render: fit a view that nobody has moved to the window again, if the
        window has changed size since. A view is first fitted before its window has its
        size, which only comes when it is laid out, or for a hidden one, first drawn."""
        if self._fitted is not None and self.scene is not None:
            pose, size = self._fitted
            if tuple(self.plotter.render_window.GetSize()) != size:
                self._look(*pose)

    def _extent(self):
        """What a fitted view must show, from the origin: the model's nodes and load arrows, or
        with a force diagram or buckling lengths, which draw no loads, their curves, or the
        result's lines as drawn, and where they stood before they moved."""
        room = self._dimension_points()
        if self.sequence is not None:
            drawn = np.asarray(self._poly.points, dtype=float)
            if self._moves is not None:
                drawn = np.concatenate([drawn, self._base])
            return np.concatenate([drawn, room - self.origin])
        scene = self.scene
        parts = [scene.nodes, room]
        if self.diagram is not None:
            parts.append(self.diagram.points[self.diagram.feet:])
        elif self.design is not None:
            parts += [wave.curve for wave in self.design.waves]
        else:
            for arrows in scene.loads:
                parts += [arrows.tails, arrows.tails + arrows.vectors]
        return np.concatenate(parts) - self.origin

    def _dimension_points(self):
        """The points the dimensions draw, in the project's coordinates, which a fitted view
        shows with the model: the ends of the lines, of the extension lines and the arrows,
        and where the words stand (none without dimensions)."""
        found = self.dimensions
        if not found or self.scene is None:
            return np.zeros((0, 3))
        parts = [np.array([[*d.a, *d.b, *d.at] for d in found.dimensions]).reshape(-1, 3),
                 found.extensions.reshape(-1, 3), found.arrows.reshape(-1, 3)]
        return np.concatenate(parts)

    def camera_matrix(self):
        """The camera's transform from the drawing's points to normalised device
        coordinates, as a 4 x 4 array, which viz.to_screen takes."""
        renderer = self.plotter.renderer
        matrix = renderer.GetActiveCamera().GetCompositeProjectionTransformMatrix(
            renderer.GetTiledAspectRatio(), -1, 1)
        return pv.array_from_vtkmatrix(matrix)

    def to_display(self, points):
        """Where ``points`` (P, 3), in the project's coordinates, are drawn: (xy, depth) as
        viz.to_screen gives them, in display pixels from the bottom left. Worked out in
        float64, so it says where points are drawn independently of what VTK was given."""
        width, height = self.plotter.render_window.GetSize()
        local = np.asarray(points, dtype=float).reshape(-1, 3) - self.origin
        return viz.to_screen(local, self.camera_matrix(), width, height)

    def draw_as(self, other):
        """Draw what the SceneRenderer ``other`` draws, as it draws it, from where its camera
        looks: in its colours, its model or result, labels and selection, but not what is
        under the pointer. For a picture of a view, drawn again off screen."""
        self.pixel_ratio = other.pixel_ratio
        self.set_colors(**other.colors)  # the look's, not the Tk app's this one started with
        if other.scene is None:
            return
        self.deformed, self.ghost, self.hidden = other.deformed, other.ghost, other.hidden
        self.peaks = other.peaks
        self.dimensions = other.dimensions
        self.dimensions_hidden = other.dimensions_hidden
        if other.diagram is not None:
            self.show_diagram(other.scene, other.diagram, other.labels)
        elif other.design is not None:
            self.show_design(other.scene, other.design, other.labels)
        elif other.sequence is None:
            self.show_model(other.scene, other.labels)
        else:
            self.show_result(other.scene, other.sequence, other.scale)
            self.set_phase(other.phase)  # a picture of a mode shows the frame playing
            if other.labels:
                self.show_labels(True)
        if other.selection is not None:
            self.highlight(*other.selection)
        self.plotter.renderer.GetActiveCamera().DeepCopy(
            other.plotter.renderer.GetActiveCamera())
        self.plotter.renderer.camera_set = True
        self.plotter.renderer.ResetCameraClippingRange()

    # ---- picking and highlights -----------------------------------------------------------
    def pick(self, x, y):
        """What is drawn at display pixel (x, y), counted from the bottom left as VTK counts
        them: ("node", id), ("member", id) or None. See viz.pick. Over a result, nodes and
        members are picked where the result draws them."""
        if self._lines is None or not len(self._lines.points):
            return None
        return viz.pick(self._screen(), (x, y), radii=self._solid_radii())

    def _screen(self):
        """The drawn points as the camera sees them, worked out again only once the camera,
        the window's size or the points have changed."""
        matrix = self.camera_matrix()
        width, height = self.plotter.render_window.GetSize()
        key = (matrix.tobytes(), width, height, self._points_version)
        if key != self._cache_key:
            # Picks go by the points as VTK draws them, float32 and from the origin.
            self._cache = viz.screen_cache(self._lines, matrix, width, height,
                                           points=np.asarray(self._poly.points))
            self._cache_key = key
        return self._cache

    def highlight(self, kind, key):
        """Mark what is selected: ("node", id), ("member", id) or ("members", ids), or
        nothing when ``kind`` is None. Ids that aren't drawn are passed over, as a table may
        name a member the view hasn't been given yet, or a node no member uses, which a
        result doesn't draw."""
        if kind not in (None, "node", "member", "members"):
            raise ValueError(f"a selection is of a node, member or members, not {kind!r}")
        self._remove("selection")
        self.selection = None if kind is None else (kind, key)
        self._paint_solid()
        if kind is None or self._lines is None:
            return
        # As the mockups draw it: the look's accent, outlined in its ink so that it reads
        # over any colour scale or force diagram. The outline first, the accent over it. A
        # solid is coloured in the accent (_paint_solid) and outlined, or keeps a result's
        # colours, outlined in the accent.
        ink, accent = self.colors["ink"], self.colors["accent"]
        if kind == "node":
            actors = (self._node_overlay(key, ink, SELECTED_NODE + 3),
                      self._node_overlay(key, accent, SELECTED_NODE))
        elif self._solid is not None:
            outline = (ink, SILHOUETTE_WIDTH) if self._solid_plain else (accent, MARK_WIDTH)
            actors = (self._silhouette(self._marked_members(self.selection), *outline),)
        else:
            ids = [key] if kind == "member" else list(key)
            actors = (self._member_overlay(ids, ink, MEMBER_WIDTH + 5),
                      self._member_overlay(ids, accent, MEMBER_WIDTH + 3))
        for actor in actors:
            if actor is not None:
                self._add("selection", actor)

    def hover(self, hit):
        """Mark ``hit``, what pick() found under the pointer, or nothing for None, in the
        loads' orange; a solid is tinted with the selection's colour, or in a result's colours
        outlined in it. Returns whether that changed anything, and so needs a render."""
        if hit == self.hovered:
            return False
        self._remove("hover")
        self.hovered = hit
        self._paint_solid()
        if hit is not None and self._lines is not None:
            kind, key = hit
            if kind == "node":
                actor = self._node_overlay(key, palette.LOAD, HOVERED_NODE)
            elif self._solid is None:
                actor = self._member_overlay([key], palette.LOAD, MEMBER_WIDTH + 2)
            elif self._solid_plain:
                actor = None  # tinted, by _paint_solid
            else:
                actor = self._silhouette(self._marked_members(hit), self.colors["accent"],
                                         SILHOUETTE_WIDTH)
            if actor is not None:
                self._add("hover", actor)
        return True

    def _member_overlay(self, ids, colour, width):
        actor = self._lines_of(ids, colour, width)
        if actor is not None:
            self.overlay.AddActor(actor)
        return actor

    def _lines_of(self, ids, colour, width):
        """An actor that draws the lines of the members ``ids``, in ``colour`` and ``width`` px
        wide, or None if none of them is drawn."""
        wanted = [self._member_index[mid] for mid in ids if mid in self._member_index]
        if not wanted:
            return None
        lines = self._lines
        poly = pv.PolyData()
        poly.SetPoints(self._poly.GetPoints())  # shared: they follow the lines
        poly.lines = pv.CellArray.from_regular_cells(lines.segments[np.isin(lines.owner, wanted)])
        actor = pv.Actor(mapper=pv.DataSetMapper(poly))
        actor.prop.color = colour
        actor.prop.line_width = self._px(width)
        actor.prop.lighting = False
        actor.SetPickable(False)
        return actor

    def _node_overlay(self, nid, colour, size):
        if nid not in self._node_index:
            return None
        poly = pv.PolyData()
        poly.SetPoints(self._poly.GetPoints())  # the first points are the nodes
        poly.verts = pv.CellArray.from_regular_cells(np.array([[self._node_index[nid]]]))
        actor = pv.Actor(mapper=pv.DataSetMapper(poly))
        actor.prop.color = colour
        actor.prop.point_size = self._px(size)
        actor.prop.render_points_as_spheres = True
        self.overlay.AddActor(actor)
        return actor

    # ---- layers ---------------------------------------------------------------------------
    def actors(self, layer):
        """The actors drawing ``layer``, one of LAYERS."""
        return list(self._actors.get(layer, ()))

    def _add(self, layer, actor):
        self._actors.setdefault(layer, []).append(actor)

    def _remove(self, *layers):
        for layer in layers:
            for actor in self._actors.pop(layer, ()):
                self.plotter.remove_actor(actor, render=False)
                self.overlay.RemoveViewProp(actor)
                self.label_renderer.RemoveViewProp(actor)

    def _local(self, points):
        """``points`` in the project's coordinates as VTK is given them: from the origin, in
        float32."""
        return (np.asarray(points, dtype=float).reshape(-1, 3) - self.origin).astype(np.float32)

    def _px(self, size):
        return size * self.pixel_ratio

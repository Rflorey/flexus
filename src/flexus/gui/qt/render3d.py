"""Draws flexus.app.viz scenes with VTK, through PyVista, on any PyVista plotter.

A SceneRenderer draws on the plotter it is given: in the window, pyvistaqt's QtInteractor,
which the interactive 3D view is, and elsewhere an off-screen pyvista.Plotter, for the
picture view and for tests. It imports no Qt, so it is tested without a window.

Each layer of a drawing is one VTK object, however big the model: the members are one set
of lines, the nodes one set of points, each kind of support one set of glyphs, and each kind
of load one set of shafts and one of heads, which the graphics card draws as copies of one
cone. A second VTK renderer draws the selection and what is under the pointer over
everything else, on the members' own points, so they need nothing rebuilt to follow them,
and a third the labels over those, so that the number of what is selected still shows.

VTK draws points fastest in float32, which carries about seven digits: a frame 500 km from
its origin, in a surveyor's coordinates, would be drawn and picked pixels off. So points go
to VTK measured from an origin in the middle of the model, and the camera, picks and labels
all work from that origin too.
"""

from __future__ import annotations

import functools
import math

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkGlyph3DMapper, vtkRenderer

from ...app import viz
from .. import palette

#: Support glyphs are this share of the scene's reference size across, as the Tk app's
#: markers are.
SUPPORT_SIZE = 0.07
#: A load arrow's head is this share of the scene's reference size long.
HEAD_SIZE = 0.045
#: Room left around the model in a fitted view, as a share of the scene's reference size,
#: for the support glyphs.
PAD = 0.08
#: Sizes in pixels at a device pixel ratio of 1: line widths, point sizes and font sizes.
MEMBER_WIDTH = 2.0
LOAD_WIDTH = 1.6
NODE_SIZE = 7.0
#: Above this many nodes, node dots are drawn smaller, so they don't cover the members.
MANY_NODES = 2000
NODE_SIZE_MANY = 3.0
SELECTED_NODE = 16.0
HOVERED_NODE = 13.0
LABEL_FONT = 12
LOAD_FONT = 11
#: The layers of a drawing, each a list of actors.
LAYERS = ("members", "nodes", "supports", "loads", "labels", "selection", "hover")


def lines_poly(points, segments):
    """A PolyData of the lines ``segments`` (S, 2), pairs of indices into ``points`` (P, 3),
    stored in float32, with no other cells, so that cell i is segment i.
    pyvista.PolyData(points) would add a vertex cell for each point ahead of the lines."""
    poly = pv.PolyData()
    poly.points = np.ascontiguousarray(points, dtype=np.float32)
    poly.lines = pv.CellArray.from_regular_cells(
        np.ascontiguousarray(segments, dtype=np.int64).reshape(-1, 2))
    return poly


def middle(points):
    """The middle of the box around ``points`` (P, 3), or the origin if there are none."""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    if not len(points):
        return np.zeros(3)
    return (points.min(axis=0) + points.max(axis=0)) / 2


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


class SceneRenderer:
    """A 3D view's drawing on a PyVista ``plotter``: the model of a viz.Scene, what is
    selected in it, and what is under the pointer.

    Line widths and point sizes are multiplied by ``pixel_ratio``, the screen's device
    pixel ratio, since VTK draws in the screen's own pixels, which Qt counts as more than
    one on a screen scaled beyond 100%. Fonts follow the render window's DPI instead, which
    pyvistaqt sets from the same ratio. Nothing here renders: the view calls the plotter's
    render() once it has made its changes.
    """

    def __init__(self, plotter, pixel_ratio=1.0):
        self.plotter = plotter
        self.pixel_ratio = pixel_ratio
        self.scene = None
        #: Where the drawing's points are measured from, in the project's coordinates.
        self.origin = np.zeros(3)
        #: What highlight() last marked: ("node" | "member" | "members", key), or None.
        self.selection = None
        #: What hover() last marked: ("node" | "member", id), or None.
        self.hovered = None
        #: Whether the nodes, members and loads are labelled.
        self.labels = False
        self._actors = {}
        self._members = None        # the members' PolyData, whose points the overlays share
        self._node_index = {}       # node id -> its point
        self._member_index = {}     # member id -> its index in the scene's member ids
        self._points_version = 0    # counts changes to the drawn points, for the pick cache
        self._cache = self._cache_key = None
        # ((elevation, azimuth), window size) while the camera is as a fit left it.
        self._fitted = None
        plotter.set_background(palette.SURFACE)
        # FXAA smooths the lines' edges for a fraction of what multisampling costs on
        # integrated graphics. MSAA is left to pictures saved to files. It is turned on in
        # VTK itself: pyvista's enable_anti_aliasing("fxaa") first makes a render window of
        # VTK's own, to ask whether VTK draws with EGL, and that leaves Qt believing an
        # OpenGL context is current when none is, which crashed Qt's compositor (see
        # gl.forget_current_context).
        plotter.render_window.SetMultiSamples(0)
        plotter.renderer.UseFXAAOn()
        plotter.add_axes(interactive=False, line_width=3, color=palette.INK,
                         viewport=(0.0, 0.0, 0.12, 0.18))
        # The selection and the pointer's highlight: a renderer of their own on a layer of
        # its own, sharing the camera, so they are drawn over everything else. Then the
        # labels on the layer above, so the number of what is selected shows over the line
        # that marks it, as the Tk app draws them. FreeType smooths their text already, and
        # FXAA there would smooth all that is under them again.
        window = plotter.render_window
        layer = window.GetNumberOfLayers()
        window.SetNumberOfLayers(layer + 2)
        self.overlay = vtkRenderer()
        self.overlay.UseFXAAOn()
        self.label_renderer = vtkRenderer()
        for above, layered in enumerate((self.overlay, self.label_renderer)):
            layered.SetLayer(layer + above)
            layered.InteractiveOff()
            layered.SetActiveCamera(plotter.renderer.GetActiveCamera())
            window.AddRenderer(layered)
        plotter.renderer.AddObserver("StartEvent", self._keep_fitted)

    # ---- the model ------------------------------------------------------------------------
    def show_model(self, scene, labels=None):
        """Draw ``scene``, a viz.Scene, in place of whatever was drawn. ``labels`` says
        whether to label it, and by default it is labelled if it is small enough
        (viz.LABEL_LIMIT). The selection stays if this is the scene drawn already, and is
        dropped for another one: in another project, member 2 is another member. A view
        that nobody has moved since it was fitted is fitted to the new drawing; one that
        was turned, panned or zoomed by hand stays as it is."""
        if scene is not self.scene:
            self.selection = None
        self._remove(*LAYERS)
        self.hovered = None
        self.scene = scene
        self.origin = middle(scene.nodes)
        lines = scene.members
        self._members = lines_poly(lines.points - self.origin, lines.segments)
        self._node_index = {nid: i for i, nid in enumerate(lines.node_ids)}
        self._member_index = {mid: k for k, mid in enumerate(lines.ids)}
        self._points_version += 1
        # pyvista refuses a mesh with nothing to draw, as a project without members has.
        if len(lines.segments):
            self._add("members", self.plotter.add_mesh(
                self._members, color=palette.MEMBER, line_width=self._px(MEMBER_WIDTH),
                lighting=False, pickable=False, reset_camera=False, render=False))
        self._draw_nodes(scene)
        self._draw_supports(scene)
        self._draw_loads(scene)
        self.show_labels(scene.label_count <= viz.LABEL_LIMIT if labels is None else labels)
        if self.selection is not None:
            self.highlight(*self.selection)
        if self._fitted is not None:
            self._look(*self._fitted[0])

    def _draw_nodes(self, scene):
        if not len(scene.nodes):
            return
        size = NODE_SIZE if len(scene.nodes) <= MANY_NODES else NODE_SIZE_MANY
        self._add("nodes", self.plotter.add_mesh(
            pv.PolyData(self._local(scene.nodes)), color=palette.INK,
            point_size=self._px(size), render_points_as_spheres=True, pickable=False,
            reset_camera=False, render=False))

    def _draw_supports(self, scene):
        shapes = support_shapes()
        for kind, at in scene.supports.items():
            glyphs = pv.PolyData(self._local(scene.nodes[at])).glyph(
                geom=shapes[kind], orient=False, scale=False, factor=SUPPORT_SIZE * scene.size)
            # Lit, to show their shape, but with light enough all round that every face
            # stays near the supports' colour.
            self._add("supports", self.plotter.add_mesh(
                glyphs, color=palette.SUPPORT, smooth_shading=False, ambient=0.35, diffuse=0.75,
                pickable=False, reset_camera=False, render=False))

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
        """Label the nodes and members with their numbers, and the loads with their values,
        or take the labels away."""
        self._remove("labels")
        self.labels = bool(on)
        scene = self.scene
        if not on or scene is None:
            return
        node_labels = [(point, f"  {text}") for point, text in scene.node_labels]
        load_labels = [label for arrows in scene.loads for label in arrows.labels]
        for labels, font, options in (
                (node_labels, LABEL_FONT, {"justification_horizontal": "left"}),
                (scene.member_labels, LABEL_FONT, {"shape": "rounded_rect",
                                                   "shape_color": palette.SURFACE,
                                                   "shape_opacity": 0.9}),
                (load_labels, LOAD_FONT, {})):
            if labels:
                options = {"shape": None, **options}
                actor = self.plotter.add_point_labels(
                    self._local([point for point, _ in labels]), [text for _, text in labels],
                    font_size=font, text_color=palette.INK, bold=False,
                    show_points=False, always_visible=True, reset_camera=False, render=False,
                    **options)
                self.plotter.remove_actor(actor, render=False)
                self.label_renderer.AddViewProp(actor)  # over the selection
                self._add("labels", actor)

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

    def _look(self, elevation, azimuth):
        """Look at the model from (elevation, azimuth), in degrees, as viz.VIEWS has them,
        fitted to the window as it is now."""
        scene = self.scene
        if scene is None:
            return
        width, height = self.plotter.render_window.GetSize()
        fitted = viz.fit_view(self._extent(), elevation, azimuth, width / max(height, 1),
                              pad=PAD * scene.size)
        camera = self.plotter.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        camera.SetFocalPoint(*fitted.focal_point)
        camera.SetPosition(*fitted.position)
        camera.SetViewUp(*fitted.view_up)
        camera.SetParallelScale(fitted.parallel_scale)
        # Or pyvista would put its own camera in place of this one at the first render.
        self.plotter.renderer.camera_set = True
        self.plotter.renderer.ResetCameraClippingRange()
        self._fitted = ((elevation, azimuth), (width, height))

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
        """What a fitted view must show, from the origin: the nodes and the load arrows."""
        scene = self.scene
        parts = [scene.nodes]
        for arrows in scene.loads:
            parts += [arrows.tails, arrows.tails + arrows.vectors]
        return np.concatenate(parts) - self.origin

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

    # ---- picking and highlights -----------------------------------------------------------
    def pick(self, x, y):
        """What is drawn at display pixel (x, y), counted from the bottom left as VTK counts
        them: ("node", id), ("member", id) or None. See viz.pick."""
        if self.scene is None or not len(self.scene.nodes):
            return None
        return viz.pick(self._screen(), (x, y))

    def _screen(self):
        """The drawn points as the camera sees them, worked out again only once the camera,
        the window's size or the points have changed."""
        matrix = self.camera_matrix()
        width, height = self.plotter.render_window.GetSize()
        key = (matrix.tobytes(), width, height, self._points_version)
        if key != self._cache_key:
            # Picks go by the points as VTK draws them, float32 and from the origin.
            self._cache = viz.screen_cache(self.scene.members, matrix, width, height,
                                           points=np.asarray(self._members.points))
            self._cache_key = key
        return self._cache

    def highlight(self, kind, key):
        """Mark what is selected: ("node", id), ("member", id) or ("members", ids), or
        nothing when ``kind`` is None. Ids that aren't in the scene are passed over, as a
        table may name a member the view hasn't been given yet."""
        if kind not in (None, "node", "member", "members"):
            raise ValueError(f"a selection is of a node, member or members, not {kind!r}")
        self._remove("selection")
        self.selection = None if kind is None else (kind, key)
        if kind is None or self.scene is None:
            return
        if kind == "node":
            actor = self._node_overlay(key, palette.INK, SELECTED_NODE)
        else:
            actor = self._member_overlay([key] if kind == "member" else list(key), palette.INK,
                                         MEMBER_WIDTH + 3)
        if actor is not None:
            self._add("selection", actor)

    def hover(self, hit):
        """Mark ``hit``, what pick() found under the pointer, or nothing for None, in the
        loads' orange. Returns whether that changed anything, and so needs a render."""
        if hit == self.hovered:
            return False
        self._remove("hover")
        self.hovered = hit
        if hit is not None and self.scene is not None:
            kind, key = hit
            actor = (self._node_overlay(key, palette.LOAD, HOVERED_NODE) if kind == "node"
                     else self._member_overlay([key], palette.LOAD, MEMBER_WIDTH + 2))
            if actor is not None:
                self._add("hover", actor)
        return True

    def _member_overlay(self, ids, colour, width):
        wanted = [self._member_index[mid] for mid in ids if mid in self._member_index]
        if not wanted:
            return None
        lines = self.scene.members
        poly = pv.PolyData()
        poly.SetPoints(self._members.GetPoints())  # shared: the overlay follows the members
        poly.lines = pv.CellArray.from_regular_cells(lines.segments[np.isin(lines.owner, wanted)])
        actor = pv.Actor(mapper=pv.DataSetMapper(poly))
        actor.prop.color = colour
        actor.prop.line_width = self._px(width)
        actor.prop.lighting = False
        self.overlay.AddActor(actor)
        return actor

    def _node_overlay(self, nid, colour, size):
        if nid not in self._node_index:
            return None
        poly = pv.PolyData()
        poly.SetPoints(self._members.GetPoints())  # the first points are the nodes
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

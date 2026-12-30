"""The 3D view, of one of three kinds, chosen by what the display can draw.

InteractiveViewport  the view the app turns and zooms: pyvistaqt's QtInteractor, which
                     needs OpenGL 3.2 from Qt's own platform.
ImageViewport        a picture of the same drawing, made by VTK off screen, so it needs
                     OpenGL from VTK only. It works under Qt's offscreen platform, where the
                     tests run, and where Qt has no OpenGL but VTK has. It can't be turned, but
                     clicks and the view keys work as in the interactive view.
NoViewport           says why there is no 3D view, in its place. The rest of the window works
                     without one.

make_viewport() chooses, unless FLEXUS_VIEWPORT=interactive, image or none does. A picture
is made only where VTK has drawn a test picture in a process of its own (gl.vtk_problem),
even where FLEXUS_VIEWPORT asks for one: a picture VTK can't draw can crash the app. Each kind
has what Viewport lists, and the two that draw do it with a render3d.SceneRenderer, so the
window works with any of them, and its tests give it one of their own. Either saves what it
draws as a picture, drawn again off screen with smoother lines than the view's. pyvistaqt is
used here and nowhere else in Flexus: to replace it, with VTK's own Qt widget say, change
only this.
"""

from __future__ import annotations

import io
import logging
import math
import os
from pathlib import Path
from typing import Protocol

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import palette
from . import gl
from .render3d import SceneRenderer

#: What FLEXUS_VIEWPORT may ask for: one kind of view, whatever Qt's OpenGL can do. A
#: picture still needs VTK to draw one.
KINDS = ("interactive", "image", "none")
#: A press and release of the left button that never go more than this many pixels apart
#: make a click, which picks. Anything longer is a drag, which turns the view.
CLICK_SLOP = 4
#: The keys that choose a view, as the view bar's buttons do. F fits the model to the window
#: again, from where the view looks now.
VIEW_KEYS = {Qt.Key.Key_1: "3D", Qt.Key.Key_2: "Front", Qt.Key.Key_3: "Top",
             Qt.Key.Key_4: "Side"}
#: With any of these held, those keys are left to the menus' shortcuts.
MENU_MODIFIERS = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                  | Qt.KeyboardModifier.MetaModifier)
LOG = logging.getLogger("flexus.gui")


class Viewport(Protocol):
    """What the window asks of a 3D view."""

    #: "interactive", "image" or "none".
    kind: str
    #: What the window shows.
    widget: QWidget
    #: On a click: ("node", id) or ("member", id), or None off the model.
    picked: Signal
    #: As the pointer moves onto something else: what is under it, as picked gives it.
    hovered: Signal
    #: The view chosen with keys 1 to 4: "3D", "Front", "Top" or "Side".
    viewChanged: Signal
    #: The view was drawn: the camera may have moved.
    rendered: Signal
    #: Delete was pressed in the view: delete what is selected (optional: a view without it
    #: can't delete).
    deleteRequested: Signal

    def show_model(self, scene, view=None, labels=None):
        """Draw a viz.Scene: from ``view``, a view's name, fitted to the window, or with
        None, from where the view looks now, fitted to the model again unless it was
        turned, panned or zoomed by hand. Labelled if ``labels`` says so, by default if the
        model is small enough."""

    def show_loads(self, scene):
        """Draw the loads of ``scene``, the model that is drawn with other loads
        (viz.with_loads), in place of those drawn, from where the view looks now."""

    def show_result(self, scene, sequence, scale, view=None, labels=False):
        """Draw a result of the project that ``scene`` draws: ``sequence``, a
        viz.FrameSequence, with its movements drawn ``scale`` times their size. ``view`` as
        for show_model; labelled where the model stands if ``labels``."""

    def show_diagram(self, scene, diagram, view=None, labels=False):
        """Draw a force diagram (flexus.app.diagrams.Diagram) of the project that ``scene``
        draws, on every member. ``view`` and ``labels`` as for show_result."""

    def show_design(self, scene, design, view=None, labels=False, selection=None):
        """Draw the buckling lengths ``design`` (flexus.app.designview.DesignView) of the project
        that ``scene`` draws, on its model, and mark what is selected, ``selection``, as (kind,
        key) for highlight, or None for nothing. ``view`` and ``labels`` as for show_result."""

    def set_peaks(self, peaks):
        """Say which peaks of the force diagram the window labels, as flexus.app.diagrams.Peak
        in the order it placed them, for a picture saved to a file to label the same."""

    def project(self, points):
        """Where ``points`` (P, 3), in the project's coordinates, are drawn: (x, y) in the
        view's Qt pixels from its top left, and each one's depth. ``rendered`` is signalled
        after each time the view is drawn, which is when they may have moved."""

    def set_scale(self, scale):
        """Draw the result's movements ``scale`` times their size."""

    def set_sequence(self, sequence):
        """Take ``sequence`` for that of the result drawn: the same frames, with their values in
        the units now in use. The view says none of them, so nothing is drawn again; the colour
        bar of a picture saved of it does."""

    def set_display(self, deformed=True, ghost=True, hidden=()):
        """Draw a shape deformed or not, with its original position faint behind it or
        not, and leave out the layers named in ``hidden``: "supports", "loads" or
        "labels". It holds for the drawings that follow."""

    def set_phase(self, index):
        """Draw frame ``index`` of the result drawn, as a mode's cycle plays."""

    def keep_clear(self, cards):
        """Fit the model clear of the cards that stand over the view from now on: ``cards()``,
        called at each fit, says where they are, (left, top, right, bottom) each, in the view's Qt
        pixels from its top left."""

    def set_view(self, name):
        """Look from view ``name`` again, fitted to the window."""

    def fit(self):
        """Fit the model to the window again, from where the view looks now."""

    def zoom_percent(self):
        """How large the model is drawn, in percent of the size that fits the window."""

    def set_labels(self, on):
        """Label the nodes, members and loads, or not."""

    def highlight(self, kind, key):
        """Mark ("node", id), ("member", id) or ("members", ids), or nothing for None."""

    def set_colors(self, **colors):
        """Draw with a look's colours, by render3d.DEFAULT_COLORS's names, from the next
        drawing, which the tab makes at once. Nothing is drawn here, so nothing can fail
        outside the tab's care (see views.ViewTab._draw)."""

    def save_image(self, path):
        """Save what the view draws, as it draws it, as a PNG picture at ``path``."""

    def pixel_size(self):
        """How large the view is drawn, (width, height) in the screen's own pixels."""

    def frame_source(self, size, legend=True, card=False):
        """A FrameSource drawing the frames of the result shown at ``size`` pixels, without
        disturbing the view (see FrameSource)."""

    def close(self):
        """Let VTK go of the OpenGL it holds, before the window goes."""


class _DrawingViewport(QWidget):
    """What the two kinds of view that draw share: a SceneRenderer, which ``plotter`` and
    ``renderer`` are set to by each kind, the keys that choose a view, and the click that
    picks."""

    picked = Signal(object)
    hovered = Signal(object)
    viewChanged = Signal(str)
    #: Delete was pressed in the view.
    deleteRequested = Signal()
    #: The camera was zoomed, or fitted again: how large the model is now, in percent.
    zoomChanged = Signal(int)
    #: The view was drawn: the camera may have moved.
    rendered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget = self
        #: The view chosen last, which the first drawing looks from.
        self.view = "3D"
        self._pressed_at = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _window_renderer(self, pixel_ratio):
        """The SceneRenderer of ``self.plotter``, for a view the window shows: the window
        draws the colour bar (overlays.Legend) and says what the result is (the study card)
        over it, so the picture has neither. A picture saved to a file keeps both."""
        renderer = SceneRenderer(self.plotter, pixel_ratio)
        renderer.colour_bar = False
        renderer.title_text = False
        renderer.dimension_words = False
        renderer.on_render = self.rendered.emit
        return renderer

    def show_model(self, scene, view=None, labels=None):
        self._show(lambda: self.renderer.show_model(scene, labels), view)

    def show_loads(self, scene):
        self.renderer.show_loads(scene)
        self._render()

    def show_result(self, scene, sequence, scale, view=None, labels=False):
        def draw():
            self.renderer.show_result(scene, sequence, scale)
            if labels:
                self.renderer.show_labels(True)

        self._show(draw, view)

    def _show(self, draw, view):
        """``draw()`` a new drawing, then look from ``view``, or from where the view looks
        now (see show_model)."""
        # The screen's scale now: the window may have moved to another screen since.
        self.renderer.pixel_ratio = self.devicePixelRatioF()
        first = self.renderer.scene is None  # the camera is still PyVista's own
        draw()
        if view is not None or first:
            self.set_view(view or self.view)
        else:
            self._render()

    def show_diagram(self, scene, diagram, view=None, labels=False):
        self._show(lambda: self.renderer.show_diagram(scene, diagram, labels), view)

    def show_design(self, scene, design, view=None, labels=False, selection=None):
        self._show(lambda: self.renderer.show_design(scene, design, labels, selection), view)

    def set_peaks(self, peaks):
        self.renderer.peaks = None if peaks is None else list(peaks)

    def set_dimensions(self, dimensions):
        self.renderer.set_dimensions(dimensions)
        if self.renderer.scene is not None:
            self._render()

    def set_hidden_dimensions(self, axes):
        self.renderer.set_hidden_dimensions(axes)
        if self.renderer.scene is not None:
            self._render()

    def px_per_metre(self):
        """How many of the view's Qt px a metre of the model is drawn with."""
        return self.renderer.pixels_per_metre() / self.devicePixelRatioF()

    def project(self, points):
        """Where ``points`` (P, 3), in the project's coordinates, are drawn, as (x, y) in the
        view's Qt pixels from its top left, and their depth (nearer the eye is less)."""
        xy, depth = self.renderer.to_display(points)
        ratio = self.devicePixelRatioF()
        height = self.renderer.plotter.render_window.GetSize()[1]
        return np.column_stack([xy[:, 0] / ratio, (height - xy[:, 1]) / ratio]), depth

    def set_scale(self, scale):
        self.renderer.set_scale(scale)
        self._render()

    def set_sequence(self, sequence):
        if self.renderer.sequence is not None:
            self.renderer.sequence = sequence

    def set_display(self, deformed=True, ghost=True, hidden=()):
        self.renderer.set_display(deformed, ghost, hidden)
        if self.renderer.scene is not None:
            self._render()

    def set_phase(self, index):
        self.renderer.set_phase(index)
        self._render()

    def set_colors(self, **colors):
        self.renderer.set_colors(**colors)  # drawn with the next drawing, not here

    def keep_clear(self, cards):
        self.renderer.cards = cards  # for the next fit

    def set_view(self, name):
        self.renderer.set_view(name)
        self.view = name
        self._render()
        self.zoomChanged.emit(self.zoom_percent())

    def fit(self):
        """Fit the model to the window again, from where the view looks now."""
        self.renderer.fit()
        self._render()
        self.zoomChanged.emit(self.zoom_percent())

    def zoom_percent(self):
        """How large the model is drawn, in percent of the size that fits the window."""
        return self.renderer.zoom_percent()

    def set_labels(self, on):
        self.renderer.show_labels(on)
        self._render()

    def highlight(self, kind, key):
        self.renderer.highlight(kind, key)
        self._render()

    def save_image(self, path):
        """Save the drawing as a PNG picture at ``path``, as large as the view draws it and
        from where it looks, but drawn again off screen with 4 samples a pixel (MSAA), for
        lines smoother than the view's. What is under the pointer isn't marked in it.

        It is a PNG whatever ``path`` ends in: pyvista would choose the format by the
        suffix, and refuse "Frame.PNG" or "Bridge v1.5". A file that can't be written raises
        the OSError that says why, such as PermissionError."""
        width, height = self.plotter.render_window.GetSize()
        picture = pv.Plotter(off_screen=True, window_size=(width, height))
        png = io.BytesIO()
        try:
            picture.render_window.SetDPI(self.plotter.render_window.GetDPI())  # as the fonts
            copy = SceneRenderer(picture, self.renderer.pixel_ratio, smoothing="msaa")
            copy.draw_as(self.renderer)
            picture.render()
            picture.screenshot(png)  # into memory, where pyvista always writes a PNG
        finally:
            picture.close()
            # The picture's render window made its OpenGL context current behind Qt's back.
            gl.forget_current_context()
        Path(path).write_bytes(png.getvalue())

    def pixel_size(self):
        width, height = self.plotter.render_window.GetSize()
        return int(width), int(height)

    def frame_source(self, size, legend=True, card=False):
        return FrameSource(self, size, legend, card)

    def _key(self, event):
        """Keys 1 to 4 choose a view, as the view bar's buttons do, F fits the model to
        the window again, from where the view looks now, and Delete asks the window to delete
        what is selected (deleteRequested). Returns whether the key was one of them. With Ctrl, Alt
        or Meta held, none is: those are for the menus."""
        if event.modifiers() & MENU_MODIFIERS:
            return False
        if event.key() in VIEW_KEYS:
            self.set_view(VIEW_KEYS[event.key()])
            self.viewChanged.emit(self.view)
        elif event.key() == Qt.Key.Key_F:
            self.fit()
        elif event.key() == Qt.Key.Key_Delete:
            self.deleteRequested.emit()
        else:
            return False
        return True

    def _pressed(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.position()

    def _dragged(self, event):
        """The pointer moved with a button held: once it has gone more than CLICK_SLOP
        pixels from where the left button was pressed, the press is a drag, which picks
        nothing when it is let go, even back where it started."""
        if (self._pressed_at is not None
                and (event.position() - self._pressed_at).manhattanLength() > CLICK_SLOP):
            self._pressed_at = None

    def _released(self, event, widget):
        """A left button let go where it was pressed, give or take CLICK_SLOP pixels, and
        never moved further meanwhile, is a click: pick what is drawn there."""
        at, self._pressed_at = self._pressed_at, None
        if (event.button() == Qt.MouseButton.LeftButton and at is not None
                and (event.position() - at).manhattanLength() <= CLICK_SLOP):
            self.picked.emit(self.renderer.pick(*display_pixel(widget, event.position())))


class FrameSource:
    """The frames of the mode shape a view shows, drawn off screen at ``size`` (width, height)
    pixels, as save_image draws a picture: from where the view looks, in its colours, with
    4 samples a pixel. Frame ``index`` of the shape's sequence comes from ``frame(index)``, a
    height by width by 3 array of bytes. ``legend`` and ``card`` say whether the colour bar
    and the result's title are drawn in them (the window draws these over its own view, so
    they are the picture's to keep or leave out). Its own drawing and plotter are used, so the
    view's camera, frame and playing are as they were; ``legend_colours`` is the colour bar's,
    as RGB rows, or None where there is none. ``close()`` lets its OpenGL go."""

    def __init__(self, viewport, size, legend=True, card=False):
        width, height = size
        self.size = (int(width), int(height))
        self.legend_colours = None
        source = viewport.renderer
        self._plotter = pv.Plotter(off_screen=True, window_size=self.size)
        try:
            self._plotter.render_window.SetDPI(viewport.plotter.render_window.GetDPI())
            self._renderer = SceneRenderer(self._plotter, source.pixel_ratio, smoothing="msaa")
            self._renderer.colour_bar = bool(legend)
            self._renderer.title_text = bool(card)
            self._renderer.draw_as(source)
            self._keep_in_frame(viewport.pixel_size())
            self.legend_colours = self._renderer.legend_colours
        except BaseException:
            self.close()
            raise

    def _keep_in_frame(self, drawn):
        """Where the view is narrower than the view it was drawn from, let the camera see as
        much across as it did, rather than cut the model off at its sides."""
        before, now = drawn[0] / drawn[1], self.size[0] / self.size[1]
        if now >= before:
            return
        camera = self._plotter.renderer.GetActiveCamera()
        if camera.GetParallelProjection():
            camera.SetParallelScale(camera.GetParallelScale() * before / now)
        else:
            half = math.tan(math.radians(camera.GetViewAngle()) / 2) * before / now
            camera.SetViewAngle(math.degrees(2 * math.atan(half)))
        self._plotter.renderer.ResetCameraClippingRange()

    def frame(self, index):
        """Frame ``index`` of the sequence, drawn."""
        self._renderer.set_phase(index)
        self._plotter.render()
        picture = np.ascontiguousarray(self._plotter.screenshot(return_img=True)[..., :3])
        # The window's own view may draw before the next frame: its OpenGL isn't this one's.
        gl.forget_current_context()
        return picture

    def close(self):
        plotter, self._plotter = self._plotter, None
        if plotter is not None:
            plotter.close()
            # The plotter's render window made its OpenGL context current behind Qt's back.
            gl.forget_current_context()


def display_pixel(widget, position):
    """``position`` on ``widget``, in Qt's pixels from the top left, as a display pixel of
    VTK's: from the bottom left, and in the screen's own pixels, as many more as Qt's device
    pixel ratio says. pyvistaqt passes VTK the pointer the same way."""
    ratio = widget.devicePixelRatioF()
    return position.x() * ratio, (widget.height() - position.y() - 1) * ratio


def whole_pixels(size):
    """``size``, a widget's in the screen's own pixels, as Qt rounds it: half of one is one more."""
    return math.floor(size + 0.5)


class InteractiveViewport(_DrawingViewport):
    """The 3D view the app turns and zooms: dragging turns the model about Z and tilts it,
    keeping Z up, the wheel zooms and a shift-drag pans. A click picks a node or member, and
    what is under the pointer is marked as it moves. No key reaches VTK: pyvista and VTK
    take some for their own, w to draw the model as wireframe among them."""

    kind = "interactive"

    def __init__(self, parent=None):
        super().__init__(parent)
        # Here, not with the module: the picture view, which the tests use, has no need of
        # pyvistaqt, nor of the qtpy that it reaches Qt through.
        import pyvistaqt.rwi
        from pyvistaqt import QtInteractor

        # It draws at a size that it rounds itself, as Python does, half a pixel to the even
        # number. At a scaling of 125 or 150 %, that left the last column or row of the widget
        # undrawn, a black line at its edge, at one size of the window in eight or four.
        pyvistaqt.rwi.round = whole_pixels
        # No redrawing five times a second for nothing, no multisampling, which is slow on
        # integrated graphics (the renderer smooths with FXAA instead), and on screen
        # whatever PYVISTA_OFF_SCREEN says.
        self.plotter = QtInteractor(self, auto_update=False, multi_samples=0, off_screen=False)
        self.plotter.enable_terrain_style(mouse_wheel_zooms=True, shift_pans=True)
        self.renderer = self._window_renderer(self.plotter.devicePixelRatioF())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plotter)
        self.setFocusProxy(self.plotter)
        self.plotter.installEventFilter(self)
        # Moves are worked through once the event loop has caught up: at most one pick for
        # each pass of it, however fast the pointer moves.
        self._hover_at = None
        self._hover_timer = QTimer(self, singleShot=True, interval=0)
        self._hover_timer.timeout.connect(self._hover)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if watched is not self.plotter:
            return False
        kind = event.type()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                return False  # for Qt, to move on to the next widget
            if kind == QEvent.Type.KeyPress:
                self._key(event)
            return True  # kept from VTK, whatever the key
        if kind == QEvent.Type.MouseButtonPress:
            self._pressed(event)
        elif kind == QEvent.Type.MouseButtonRelease:
            self._released(event, self.plotter)
            # A drag may have dollied the camera (a right-drag): say how large the model is
            # drawn now, once VTK has taken the release.
            QTimer.singleShot(0, lambda: self.zoomChanged.emit(self.zoom_percent()))
        elif kind == QEvent.Type.MouseMove:
            if event.buttons() == Qt.MouseButton.NoButton:
                self._hover_at = event.position()
                self._hover_timer.start()
            else:  # turning or panning, which renders: nothing is marked meanwhile
                self._dragged(event)
                self.renderer.camera_moved()
                self._hover_at = None
                if self.renderer.hover(None):
                    self.hovered.emit(None)
        elif kind == QEvent.Type.Wheel:
            self.renderer.camera_moved()
            # Once VTK has taken the wheel turn, which this filter passes on.
            QTimer.singleShot(0, lambda: self.zoomChanged.emit(self.zoom_percent()))
        elif kind == QEvent.Type.Leave:
            self._hover_at = None
            if self.renderer.hover(None):
                self._render()
                self.hovered.emit(None)
        return False  # the mouse still reaches VTK, to turn the view

    def _hover(self):
        if self._hover_at is None:
            return
        hit = self.renderer.pick(*display_pixel(self.plotter, self._hover_at))
        if self.renderer.hover(hit):
            self._render()
            self.hovered.emit(hit)

    def _render(self):
        self.plotter.render()

    def close(self):
        # Nothing more reaches the view: a move would pick on a closed render window.
        self.plotter.removeEventFilter(self)
        self._hover_timer.stop()
        self._hover_at = None
        self.plotter.close()
        return super().close()


class ImageViewport(_DrawingViewport):
    """A picture of the 3D view, drawn by VTK off screen at the widget's size, so it needs
    no OpenGL from Qt. A click picks, and the view keys choose views, as in the interactive
    view, but it can't be turned."""

    kind = "image"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 150)
        self.plotter = pv.Plotter(off_screen=True, window_size=self._pixels())
        self.plotter.render_window.SetMultiSamples(0)  # FXAA instead, as on screen
        self.renderer = self._window_renderer(self.devicePixelRatioF())
        #: The picture shown, as VTK last drew it.
        self.image = None
        self._closed = False

    def _pixels(self):
        """The widget's size in the screen's own pixels, which the picture is drawn at."""
        ratio = self.devicePixelRatioF()
        return max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio))

    def _render(self):
        """Draw the picture again, at the widget's size, and show it."""
        self.plotter.window_size = self._pixels()
        # Fonts scaled for the screen, as pyvistaqt scales them in the interactive view.
        self.plotter.render_window.SetDPI(round(72 * self.devicePixelRatioF()))
        # Each picture is rendered first: off screen, pyvista would repeat the last one.
        self.plotter.render()
        pixels = np.ascontiguousarray(self.plotter.screenshot(return_img=True)[..., :3])
        height, width, _ = pixels.shape
        image = QImage(pixels.data, width, height, 3 * width, QImage.Format.Format_RGB888).copy()
        image.setDevicePixelRatio(self.devicePixelRatioF())
        self.image = image
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(palette.SURFACE))
        if self.image is not None:
            painter.drawImage(QPointF(0, 0), self.image)
        painter.end()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.renderer.scene is not None and not self._closed:
            self._render()

    def mousePressEvent(self, event):  # noqa: N802
        self._pressed(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        self._dragged(event)  # with mouse tracking off, Qt sends moves only with a button held

    def mouseReleaseEvent(self, event):  # noqa: N802
        if not self._closed:
            self._released(event, self)

    def keyPressEvent(self, event):  # noqa: N802
        if self._closed or not self._key(event):
            super().keyPressEvent(event)

    def close(self):
        self._closed = True  # nothing more is drawn: the picture's render window is gone
        self.plotter.close()
        return super().close()


class NoViewport(QLabel):
    """In place of the 3D view where there can be none: it says why, on the view's card, in
    the card's colour for messages once the tab gives it (color_text), and passes over what
    it is asked to draw, in whatever colours."""

    kind = "none"
    picked = Signal(object)
    hovered = Signal(object)
    viewChanged = Signal(str)
    zoomChanged = Signal(int)

    def __init__(self, reason, parent=None):
        super().__init__(f"The 3D view can't be shown here: {reason}.\n\nThe rest of the "
                         "window works without it.", parent)
        self.widget = self
        self.reason = reason
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.color_text(palette.HINT)  # the Tk app's grey, until a look's is given

    def show_model(self, scene, view=None, labels=None):
        pass

    def set_colors(self, **colors):
        pass  # for the 3D drawing, which it hasn't; its words are on the card (color_text)

    def color_text(self, color):
        """Write in ``color``, a QColor or "#rrggbb", by the label's palette, as the window
        colours its other messages."""
        pal = self.palette()
        pal.setColor(self.foregroundRole(), QColor(color))
        self.setPalette(pal)

    def show_loads(self, scene):
        pass

    def show_result(self, scene, sequence, scale, view=None, labels=False):
        pass

    def show_diagram(self, scene, diagram, view=None, labels=False):
        pass

    def show_design(self, scene, design, view=None, labels=False, selection=None):
        pass

    def set_peaks(self, peaks):
        pass

    def set_dimensions(self, dimensions):
        pass

    def set_hidden_dimensions(self, axes):
        pass

    def px_per_metre(self):
        return 0.0

    def project(self, points):
        return np.zeros((len(points), 2)), np.zeros(len(points))

    def set_scale(self, scale):
        pass

    def set_sequence(self, sequence):
        pass

    def set_display(self, deformed=True, ghost=True, hidden=()):
        pass

    def set_phase(self, index):
        pass

    def keep_clear(self, cards):
        pass

    def set_view(self, name):
        pass

    def fit(self):
        pass

    def zoom_percent(self):
        return 100

    def set_labels(self, on):
        pass

    def highlight(self, kind, key):
        pass

    def save_image(self, path):
        raise RuntimeError(f"there is no 3D view to save: {self.reason}")

    def pixel_size(self):
        return max(self.width(), 1), max(self.height(), 1)

    def frame_source(self, size, legend=True, card=False):
        raise RuntimeError(f"there is no 3D view to draw: {self.reason}")


def make_viewport(parent=None):
    """The best 3D view the display allows: the interactive one where Qt has OpenGL 3.2,
    else a picture where VTK can draw one off screen, else a NoViewport that says why.
    FLEXUS_VIEWPORT=interactive, image or none asks for one kind instead, as the tests do
    under Qt's offscreen platform, which has no OpenGL, though a picture still only where
    VTK can draw one. Needs the QApplication.

    Whatever it makes, or if it fails, it leaves no OpenGL context current: the views may
    have made VTK's own current behind Qt's back, and the window has yet to be composed
    with the view in it (see gl.forget_current_context)."""
    try:
        return _choose_viewport(parent)
    finally:
        gl.forget_current_context()


def _choose_viewport(parent):
    asked = os.environ.get("FLEXUS_VIEWPORT", "").strip().lower()
    if asked == "none":
        return NoViewport("FLEXUS_VIEWPORT turns it off", parent)
    if asked == "image":
        return picture_viewport("FLEXUS_VIEWPORT asks for a picture", parent)
    if asked == "interactive":
        return InteractiveViewport(parent)
    if asked:
        raise ValueError(f"FLEXUS_VIEWPORT is {asked!r}, but can only be "
                         f"{', '.join(KINDS)}, or not set")
    problem = gl.qt_problem()
    if problem is None:
        return InteractiveViewport(parent)
    LOG.info("No interactive 3D view: %s", problem)
    return picture_viewport(problem, parent)


def picture_viewport(why, parent=None):
    """The picture view, where VTK can draw it, else a NoViewport that says ``why`` there is
    no other view, and why there is no picture either. The picture view draws its first
    picture, of nothing yet, here: where that fails in a way Python sees, a NoViewport takes
    its place, rather than each drawing after it failing too. A crash Python can't catch is
    kept out by gl.vtk_problem(), which draws in a process of its own."""
    problem = gl.vtk_problem()
    if problem is None:
        view = ImageViewport(parent)
        try:
            view._render()
        except Exception as exc:  # whatever it is, the rest of the window works without
            LOG.exception("The picture view couldn't draw")
            view.close()
            view.deleteLater()
            problem = f"VTK couldn't draw a picture: {exc}"
        else:
            return view
    LOG.info("No picture for the 3D view: %s", problem)
    return NoViewport(f"{why}, and {problem}", parent)

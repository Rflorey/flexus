"""A 3D view for tests of the window: it draws nothing, and records what it is asked to do."""

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class NullFrames:
    """Stands in for viewport.FrameSource: each frame is a flat grey with a bar of the colour
    scale's 64 colours at its right edge if there is a legend and a block that moves with the
    frame's index. ``drawn`` lists the indexes asked for, ``closed`` says it was let go;
    ``on_frame``, if a test sets it, is called with each index before it is drawn."""

    def __init__(self, size, legend, card):
        self.size, self.legend, self.card = tuple(size), legend, card
        ramp = np.linspace(0.0, 1.0, 64)[:, None]
        self.colours = np.round(ramp * [[250, 190, 40]] + (1 - ramp) * [[30, 40, 140]]
                                ).astype(np.uint8)
        self.legend_colours = self.colours if legend else None
        self.drawn = []
        self.closed = False
        self.on_frame = None

    def frame(self, index):
        if self.on_frame is not None:
            self.on_frame(index)
        self.drawn.append(index)
        width, height = self.size
        picture = np.full((height, width, 3), 235, dtype=np.uint8)
        left = 10 + (index * 7) % max(width // 2, 1)
        picture[height // 3: height // 3 + 20, left: left + 40] = self.colours[index % 64]
        if self.legend:
            bar = np.linspace(0, 63, min(height - 20, 128)).round().astype(int)
            picture[10: 10 + len(bar), width - 30: width - 10] = self.colours[bar][:, None, :]
        return picture

    def close(self):
        self.closed = True


class NullViewport(QWidget):
    """Stands in for the 3D view (flexus.gui.qt.viewport.Viewport) in tests of the window:
    a window with one opens in milliseconds, against about a second with a picture.
    ``calls`` holds each call made of it, as (name, arguments...). A test emits its signals
    as a click or a key in a real view would."""

    kind = "null"
    picked = Signal(object)
    hovered = Signal(object)
    viewChanged = Signal(str)
    deleteRequested = Signal()
    zoomChanged = Signal(int)
    rendered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget = self
        self.calls = []
        self.closed = False
        self.colors = {}  # what set_colors gave it, kept apart from calls
        self.result_labels = False  # whether the last result was drawn labelled
        self.cards = None     # what keep_clear gave it
        self.clear_of = None  # where those cards stood when it last drew something

    def _fit(self):
        """Ask for the cards, as a real view does when it is fitted, at each drawing."""
        self.clear_of = None if self.cards is None else self.cards()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.clear_of is not None:  # a real view that has something to draw is drawn again
            self._fit()

    def set_colors(self, **colors):
        self.dimension_colors = {k: colors.pop(k) for k in list(colors)
                                 if k.startswith("dimension")} or getattr(
                                     self, "dimension_colors", {})
        self.colors.update(colors)

    def show_model(self, scene, view=None, labels=None):
        self.calls.append(("show_model", scene, view, labels))
        self._fit()

    def show_loads(self, scene):
        self.calls.append(("show_loads", scene))
        self._fit()

    def show_result(self, scene, sequence, scale, view=None, labels=False):
        self.calls.append(("show_result", scene, sequence, scale, view))
        self._fit()
        self.result_labels = labels  # kept apart, as the colours are

    def show_diagram(self, scene, diagram, view=None, labels=False):
        self.calls.append(("show_diagram", scene, diagram, view, labels))
        self._fit()
        self.result_labels = labels

    def show_design(self, scene, design, view=None, labels=False, selection=None):
        self.calls.append(("show_design", scene, design, view, labels, selection))
        self._fit()
        self.result_labels = labels

    def set_peaks(self, peaks):
        self.peaks = list(peaks)

    def set_dimensions(self, dimensions):
        self.dimensions = dimensions
        self.calls.append(("set_dimensions", dimensions))

    def set_hidden_dimensions(self, axes):
        self.hidden_dimensions = frozenset(axes)
        self.calls.append(("set_hidden_dimensions", self.hidden_dimensions))

    def px_per_metre(self):
        return 40.0

    def project(self, points):
        """As a front view of the model, 40 px to the metre from (100, 300): x to the right
        and z up, so a test knows where a point is."""
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        xy = np.column_stack([100.0 + 40.0 * points[:, 0], 300.0 - 40.0 * points[:, 2]])
        return xy, points[:, 1]

    def set_scale(self, scale):
        self.calls.append(("set_scale", scale))

    def set_sequence(self, sequence):
        self.calls.append(("set_sequence", sequence))

    def set_display(self, deformed=True, ghost=True, hidden=()):
        self.calls.append(("set_display", deformed, ghost, tuple(hidden)))

    def set_phase(self, index):
        self.calls.append(("set_phase", index))

    def keep_clear(self, cards):
        self.cards = cards

    def set_view(self, name):
        self.calls.append(("set_view", name))

    def fit(self):
        self.calls.append(("fit",))

    def zoom_percent(self):
        return 100

    def set_labels(self, on):
        self.calls.append(("set_labels", on))

    def highlight(self, kind, key):
        self.calls.append(("highlight", kind, key))

    def save_image(self, path):
        self.calls.append(("save_image", str(path)))

    #: The size the view reports, in px (as the mockup's Main screen's 3D view, 1180 by 596).
    size_in_px = (1180, 596)

    def pixel_size(self):
        return self.size_in_px

    def frame_source(self, size, legend=True, card=False):
        self.calls.append(("frame_source", tuple(size), legend, card))
        source = NullFrames(size, legend, card)
        self.sources = [*getattr(self, "sources", []), source]
        return source

    def close(self):
        self.closed = True
        return super().close()

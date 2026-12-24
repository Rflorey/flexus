"""A 3D view for tests of the window: it draws nothing, and records what it is asked to do."""

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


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

    def set_colors(self, **colors):
        self.dimension_colors = {k: colors.pop(k) for k in list(colors)
                                 if k.startswith("dimension")} or getattr(
                                     self, "dimension_colors", {})
        self.colors.update(colors)

    def show_model(self, scene, view=None, labels=None):
        self.calls.append(("show_model", scene, view, labels))

    def show_result(self, scene, sequence, scale, view=None, labels=False):
        self.calls.append(("show_result", scene, sequence, scale, view))
        self.result_labels = labels  # kept apart, as the colours are

    def show_diagram(self, scene, diagram, view=None, labels=False):
        self.calls.append(("show_diagram", scene, diagram, view, labels))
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

    def set_display(self, deformed=True, ghost=True, hidden=()):
        self.calls.append(("set_display", deformed, ghost, tuple(hidden)))

    def set_phase(self, index):
        self.calls.append(("set_phase", index))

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

    def close(self):
        self.closed = True
        return super().close()

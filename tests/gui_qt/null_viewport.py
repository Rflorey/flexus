"""A 3D view for tests of the window: it draws nothing, and records what it is asked to do."""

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget = self
        self.calls = []
        self.closed = False
        self.colors = {}  # what set_colors gave it, kept apart from calls

    def set_colors(self, **colors):
        self.colors.update(colors)

    def show_model(self, scene, view=None, labels=None):
        self.calls.append(("show_model", scene, view, labels))

    def show_result(self, scene, sequence, scale, view=None):
        self.calls.append(("show_result", scene, sequence, scale, view))

    def set_scale(self, scale):
        self.calls.append(("set_scale", scale))

    def set_view(self, name):
        self.calls.append(("set_view", name))

    def set_labels(self, on):
        self.calls.append(("set_labels", on))

    def highlight(self, kind, key):
        self.calls.append(("highlight", kind, key))

    def save_image(self, path):
        self.calls.append(("save_image", str(path)))

    def close(self):
        self.closed = True
        return super().close()

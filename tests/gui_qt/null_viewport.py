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

    def show_model(self, scene, view=None, labels=None):
        self.calls.append(("show_model", scene, view, labels))

    def set_view(self, name):
        self.calls.append(("set_view", name))

    def set_labels(self, on):
        self.calls.append(("set_labels", on))

    def highlight(self, kind, key):
        self.calls.append(("highlight", kind, key))

    def close(self):
        self.closed = True
        return super().close()

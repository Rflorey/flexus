"""Windows' light and dark mode, as a test switches it: a stand-in for Qt's style hints, which
an Appearance is given to read the mode from (flexus.gui.qt.appearance)."""

from PySide6.QtCore import QObject, Qt, Signal

LIGHT, DARK, UNKNOWN = Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Unknown


class Hints(QObject):
    """Stands in for Qt's style hints: Windows' mode, which a test switches."""

    colorSchemeChanged = Signal(Qt.ColorScheme)

    def __init__(self, scheme=LIGHT):
        super().__init__()
        self.scheme = scheme

    def colorScheme(self):  # noqa: N802 (Qt's name)
        return self.scheme

    def switch(self, scheme):
        self.scheme = scheme
        self.colorSchemeChanged.emit(scheme)

"""The new desktop app's main window.

So far it has File ▸ Exit, Help ▸ About and a status bar: messages on the left, and the
units and axes on the right, as in the Tk window.
"""

from __future__ import annotations

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QWidget

from ... import __version__
from ...app.help import about_text
from .. import palette

#: What the right end of the status bar always says, as in the Tk window.
UNITS = "m · kN · kN·m · MPa   |   Z is up"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Flexus")
        self.exit_action = self._action("E&xit", self.close, QKeySequence.StandardKey.Quit)
        self.about_action = self._action("&About Flexus", self.show_about)
        self.menuBar().addMenu("&File").addAction(self.exit_action)
        self.menuBar().addMenu("&Help").addAction(self.about_action)
        # Labels, not showMessage: Qt replaces a status bar message with the status tip of
        # any menu item the pointer crosses, so "Saved …" would vanish.
        self.message = QLabel()
        self.units = QLabel(UNITS)
        for label in (self.message, self.units):
            label.setStyleSheet(f"color: {palette.HINT}")
        self.statusBar().addWidget(self.message, 1)
        self.statusBar().addPermanentWidget(self.units)
        self.setCentralWidget(QWidget())
        self._place()

    def _action(self, text, slot, shortcut=None):
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(shortcut)
        action.triggered.connect(slot)
        return action

    def _place(self):
        """The Tk window's first size and place: 92 % by 88 % of the screen, at most 1560
        by 980, centred, a third of the way down. Never smaller than 980 by 620, or 90 % by
        85 % of a smaller screen. Qt's sizes are already scaled for the screen's DPI."""
        screen = self.screen().availableGeometry()
        width, height = screen.width(), screen.height()
        self.setMinimumSize(min(980, int(0.9 * width)), min(620, int(0.85 * height)))
        w, h = min(int(0.92 * width), 1560), min(int(0.88 * height), 980)
        self.resize(w, h)
        self.move(screen.x() + max(0, (width - w) // 2), screen.y() + max(0, (height - h) // 3))

    def status(self, text):
        """Show ``text`` on the left of the status bar, until the next message."""
        self.message.setText(text)

    def show_about(self):
        QMessageBox.about(self, "About Flexus", about_text(__version__))

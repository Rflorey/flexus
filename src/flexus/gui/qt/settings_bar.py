"""The toolbar: Run analysis, and the analysis settings that the Tk window's toolbar holds,
Planar frame, Include self-weight, Elements per member and Modes.

The bar shows a project's settings, and says when the person changes one, with every
setting it shows. It changes no project itself: the window makes each change an edit.
A number typed into a box counts once it is entered, with Return or by leaving the box,
not as each digit is typed, so typing 12 is one change, not two. Run takes a number typed
but not entered too (commit). The boxes refuse what isn't a whole number in their range
as it is typed, and the mouse wheel turns a box only once it has been clicked into, so
that scrolling past one can't change the model.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSpinBox, QToolBar, QWidget

from ...core.model.project import MAX_ELEMENTS, MAX_MODES

#: The settings the bar shows, by their names in flexus.core.model.project.Settings.
NAMES = ("planar", "self_weight", "elements_per_member", "modes")


class WheelGuard(QObject):
    """An event filter that lets the mouse wheel turn a box only while the box has the
    keyboard focus, as the Tk window's boxes do: a box takes the focus when clicked into
    (Qt.StrongFocus), but not from the wheel. Elsewhere the wheel goes on to what is behind
    the box, which may scroll."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()  # not taken: for what is behind the box
            return True
        return False


class SettingsBar(QToolBar):
    """The window's toolbar, with ``actions`` first, such as Run analysis, then the
    settings. It stays at the top of the window, where it can't be moved or hidden.

    ``changed`` comes with the settings shown, a dict by NAMES, when the person changes one
    of them."""

    changed = Signal(dict)

    def __init__(self, actions, parent=None):
        super().__init__("Analysis", parent)
        self.setObjectName("analysis")  # how saveState and restoreState know it
        self.setMovable(False)
        self.setFloatable(False)
        self.toggleViewAction().setVisible(False)  # not in the menu that would hide it
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for action in actions:
            self.addAction(action)
            button = self.widgetForAction(action)
            font = button.font()
            font.setBold(True)  # Run analysis stands out, as in the Tk window
            button.setFont(font)
        self.addSeparator()
        self.planar = QCheckBox("Planar frame (X–Z)")
        self.self_weight = QCheckBox("Include self-weight")
        self.guard = WheelGuard(self)
        self.elements = self._number_box(MAX_ELEMENTS)
        self.modes = self._number_box(MAX_MODES)
        # All the settings in one widget, which the window turns off while an analysis runs.
        self.settings = QWidget()
        gap = 2 * self.fontMetrics().averageCharWidth()  # about the Tk window's gaps
        row = QHBoxLayout(self.settings)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.planar)
        row.addSpacing(gap)
        row.addWidget(self.self_weight)
        for text, box in (("Elements per member", self.elements), ("Modes", self.modes)):
            row.addSpacing(gap)
            label = QLabel(text)
            label.setBuddy(box)
            row.addWidget(label)
            row.addWidget(box)
        self.addWidget(self.settings)
        # clicked, not toggled: a box ticked by show_settings is no change of the person's.
        self.planar.clicked.connect(self._changed)
        self.self_weight.clicked.connect(self._changed)
        self.elements.valueChanged.connect(self._changed)
        self.modes.valueChanged.connect(self._changed)

    def _number_box(self, high):
        box = QSpinBox()
        box.setRange(1, high)
        box.setKeyboardTracking(False)  # a number counts once entered, not digit by digit
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not from the wheel
        box.installEventFilter(self.guard)
        return box

    def values(self):
        """The settings shown, by NAMES."""
        return {"planar": self.planar.isChecked(), "self_weight": self.self_weight.isChecked(),
                "elements_per_member": self.elements.value(), "modes": self.modes.value()}

    def show_settings(self, settings):
        """Show ``settings``, a project's, which is no change of the person's."""
        widgets = (self.planar, self.self_weight, self.elements, self.modes)
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.planar.setChecked(settings.planar)
            self.self_weight.setChecked(settings.self_weight)
            self.elements.setValue(settings.elements_per_member)
            self.modes.setValue(settings.modes)
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def commit(self):
        """Take in a number typed into a box but not yet entered, as Run analysis does
        first, so that it counts: ``changed`` comes if that changes the settings shown. A
        box left empty shows its number again."""
        for box in (self.elements, self.modes):
            box.interpretText()

    def _changed(self, *_):
        self.changed.emit(self.values())

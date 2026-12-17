"""The study's settings, as the Properties panel lists them and the dialog that edits them:
Planar frame, Include self-weight, Elements per member and Modes, the settings the Tk
window's toolbar holds. Studies ▸ Settings opens the dialog, and so does Edit in the panel.

The dialog changes no project itself: it gives back the settings it shows when the person
presses OK, and the window makes them one edit. Its boxes refuse what isn't a whole number in
their range as it is typed, and the mouse wheel turns a box only once it has been clicked
into, so that scrolling past one can't change the model.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QLabel, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ...core.model.project import MAX_ELEMENTS, MAX_MODES
from .chrome import DialogFooter, Themed, restyle_all
from .look import color_title_bar, current

#: The settings, by their names in flexus.core.model.project.Settings, with what the panel
#: and the dialog call them.
NAMES = ("planar", "self_weight", "elements_per_member", "modes")
TITLES = {"planar": "Planar frame (X–Z)", "self_weight": "Include self-weight",
          "elements_per_member": "Elements per member", "modes": "Modes"}


def described(settings):
    """``settings`` (a project's) as the Properties panel lists them: (title, value) pairs."""
    return [(TITLES["planar"], "Yes" if settings.planar else "No"),
            ("Self-weight", "Included" if settings.self_weight else "Not included"),
            (TITLES["elements_per_member"], str(settings.elements_per_member)),
            (TITLES["modes"], str(settings.modes))]


def values_of(settings):
    """``settings`` (a project's) as a dict by NAMES."""
    return {name: getattr(settings, name) for name in NAMES}


class WheelGuard(QObject):
    """An event filter that lets the mouse wheel turn a box only while the box has the
    keyboard focus, as the Tk window's boxes do: a box takes the focus when clicked into
    (Qt.StrongFocus), but not from the wheel. Elsewhere the wheel goes on to what is behind
    the box, which may scroll."""

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()  # not taken: for what is behind the box
            return True
        return False


class StudySettingsDialog(Themed, QDialog):
    """The dialog for a study's settings, showing ``values`` (a dict by NAMES) at first."""

    def __init__(self, values, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Study settings")
        self.setObjectName("studySettings")
        self.planar = QCheckBox(TITLES["planar"])
        self.self_weight = QCheckBox(TITLES["self_weight"])
        self.guard = WheelGuard(self)
        self.elements = self._number_box(MAX_ELEMENTS)
        self.modes = self._number_box(MAX_MODES)
        self.intro = QLabel("What the analyses of this study solve, and how finely.")
        self.intro.setWordWrap(True)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.addRow(self.planar)
        form.addRow(self.self_weight)
        self.labels = []
        for name, box in (("elements_per_member", self.elements), ("modes", self.modes)):
            label = QLabel(TITLES[name])
            label.setBuddy(box)
            self.labels.append(label)
            form.addRow(label, box)
        body = QVBoxLayout()
        body.setContentsMargins(28, 24, 28, 24)
        body.setSpacing(16)
        body.addWidget(self.intro)
        body.addLayout(form)
        body.addStretch(1)
        self.ok = QPushButton("OK")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        self.footer = DialogFooter()
        self.footer.add_right(self.ok)
        self.footer.add_right(self.cancel)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(body, 1)
        column.addWidget(self.footer)
        self.show_values(values)
        self.setMinimumWidth(420)

    def _number_box(self, high):
        box = QSpinBox()
        box.setRange(1, high)
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not from the wheel
        box.installEventFilter(self.guard)
        box.setMinimumWidth(96)
        return box

    def show_values(self, values):
        self.planar.setChecked(values["planar"])
        self.self_weight.setChecked(values["self_weight"])
        self.elements.setValue(values["elements_per_member"])
        self.modes.setValue(values["modes"])

    def values(self):
        """The settings shown, by NAMES: a number typed but not yet entered counts."""
        for box in (self.elements, self.modes):
            box.interpretText()
        return {"planar": self.planar.isChecked(), "self_weight": self.self_weight.isChecked(),
                "elements_per_member": self.elements.value(), "modes": self.modes.value()}

    def restyle(self):
        look = self.look
        pal = self.intro.palette()
        pal.setColor(self.intro.foregroundRole(), look.color("muted"))
        self.intro.setPalette(pal)
        for label in self.labels:
            label.setPalette(pal)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        # Its title bar in the look's, as the Settings mockup's dialog has it.
        look = self.look
        color_title_bar(self, look.solid("titleBg"), look.color("text"), look.color("border"),
                        look.dark)


class SettingsRows(Themed, QWidget):
    """The Properties panel's list of a study's settings: each title, muted, in the first
    third, and its value."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setHorizontalSpacing(9)
        self.form.setVerticalSpacing(8)
        self.rows = []

    def show_settings(self, settings):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.rows = []
        for title, value in described(settings):
            label, shown = QLabel(title), QLabel(value)
            label.setMinimumWidth(96)
            self.form.addRow(label, shown)
            self.rows.append((label, shown))
        self.restyle()

    def values(self):
        """What the rows say: (title, value) pairs."""
        return [(label.text(), shown.text()) for label, shown in self.rows]

    def restyle(self):
        look = self.look
        for label, shown in self.rows:
            pal = label.palette()
            pal.setColor(label.foregroundRole(), look.color("muted"))
            label.setPalette(pal)
            pal = shown.palette()
            pal.setColor(shown.foregroundRole(), look.color("text"))
            shown.setPalette(pal)


def edit(values, parent):
    """Show the dialog over ``parent`` with ``values`` and return the settings it shows once
    the person presses OK, or None if they cancel. The dialog is deleted once answered."""
    dialog = StudySettingsDialog(values, parent)
    restyle_all(dialog, current())
    answer = dialog.values() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return answer


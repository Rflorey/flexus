"""The current study's settings, as the dialog that edits them shows them (the Properties panel
lists them, flexus.app.inspector). Two kinds are grouped apart: the study's own, its elements
per member and its modes (a modal study) or buckling modes (a buckling one), and the model's,
Planar frame and Include self-weight, which every study solves with. Studies ▸ Settings
opens the dialog, and so does Edit in the panel.

The dialog changes no project itself: it gives back the settings it shows when the person
presses OK, and the window makes them one edit. Its boxes refuse what isn't a whole number in
their range as it is typed, and the mouse wheel turns a box only once it has been clicked
into, so that scrolling past one can't change the model.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QLabel, QPushButton,
                               QSpinBox, QVBoxLayout)

from ...core.model.project import MAX_BUCKLING_MODES, MAX_ELEMENTS, MAX_MODES
from .chrome import DialogFooter, Themed, restyle_all
from .look import current

#: The settings, by their names in flexus.core.model.project (Settings, StudyDef and, for the
#: own weight, Project), with what the panel and the dialog call them.
NAMES = ("planar", "self_weight", "elements_per_member", "modes", "buckling_modes")
#: The model's settings, which every study solves with; the others are the study's.
MODEL_NAMES = ("planar", "self_weight")
TITLES = {"planar": "Planar frame (X–Z)", "self_weight": "Include self-weight",
          "elements_per_member": "Elements per member", "modes": "Modes",
          "buckling_modes": "Buckling modes"}
#: The study's own settings that a study of each kind has, besides its elements per member.
OWN = {"static": (), "modal": ("modes",), "buckling": ("buckling_modes",)}
HEADINGS = ("This study", "The model, for every study")


def values_of(project, sid):
    """The settings of the study ``sid`` of ``project`` as a dict by NAMES: the model's
    planar and self-weight, the study's own the rest."""
    study = project.studies[sid]
    return {"planar": project.settings.planar, "self_weight": project.self_weight,
            **{name: getattr(study, name) for name in NAMES if name not in MODEL_NAMES}}


def set_value(project, sid, name, value):
    """Set the setting ``name`` of the study ``sid`` of ``project``, or of the model."""
    owner = {"planar": project.settings, "self_weight": project}.get(name, project.studies[sid])
    setattr(owner, name, value)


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
    """The dialog for a study's settings, showing ``values`` (a dict by NAMES) at first, of a
    study of ``kind``: the boxes of the settings its kind has."""

    def __init__(self, values, parent=None, kind="static"):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle("Study settings")
        self.setObjectName("studySettings")
        self.planar = QCheckBox(TITLES["planar"])
        self.self_weight = QCheckBox(TITLES["self_weight"])
        self.guard = WheelGuard(self)
        self.elements = self._number_box(MAX_ELEMENTS)
        self.modes = self._number_box(MAX_MODES)
        self.buckling_modes = self._number_box(MAX_BUCKLING_MODES)
        self.boxes = {"elements_per_member": self.elements, "modes": self.modes,
                      "buckling_modes": self.buckling_modes}
        self.intro = QLabel("What this study solves, and how finely.")
        self.intro.setWordWrap(True)
        own = QFormLayout()
        own.setHorizontalSpacing(16)
        own.setVerticalSpacing(10)
        self.labels = []
        for name in ("elements_per_member", *OWN[kind]):
            label = QLabel(TITLES[name])
            label.setBuddy(self.boxes[name])
            self.labels.append(label)
            own.addRow(label, self.boxes[name])
        model = QFormLayout()
        model.setVerticalSpacing(10)
        model.addRow(self.planar)
        model.addRow(self.self_weight)
        self.headings = [QLabel(HEADINGS[0]), QLabel(HEADINGS[1])]
        self.note = QLabel("These belong to the model: changing them makes every study's "
                           "results out of date.")
        self.note.setWordWrap(True)
        body = QVBoxLayout()
        body.setContentsMargins(28, 24, 28, 24)
        body.setSpacing(10)
        body.addWidget(self.intro)
        body.addSpacing(6)
        body.addWidget(self.headings[0])
        body.addLayout(own)
        body.addSpacing(10)
        body.addWidget(self.headings[1])
        body.addLayout(model)
        body.addWidget(self.note)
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
        for name, box in self.boxes.items():
            if name in values:
                box.setValue(values[name])

    def values(self):
        """The settings shown, by NAMES: a number typed but not yet entered counts."""
        names = ("elements_per_member", *OWN[self.kind])
        for name in names:
            self.boxes[name].interpretText()
        return {"planar": self.planar.isChecked(), "self_weight": self.self_weight.isChecked(),
                **{name: self.boxes[name].value() for name in names}}

    def restyle(self):
        look = self.look
        pal = self.intro.palette()
        pal.setColor(self.intro.foregroundRole(), look.color("muted"))
        self.intro.setPalette(pal)
        for label in (*self.labels, self.note):
            label.setPalette(pal)
        for heading, text in zip(self.headings, HEADINGS, strict=True):
            heading.setFont(look.label_font(600))
            heading.setText(look.label_text(text))
            heading.setPalette(pal)


def is_number(text):
    """Whether ``text`` is a number, which the Properties panel writes in the mono font."""
    try:
        float(text)
    except ValueError:
        return False
    return True


def wrapped(font, text, width):
    """``text`` broken into lines no wider than ``width`` px in ``font``, as a browser wraps a
    table's cell: at its spaces, or after a hyphen or dash, as "Self-" and "weight". What
    can't be broken and is wider than that has a line of its own."""
    metrics = QFontMetricsF(font)
    lines = []
    for word in text.split(" "):
        for index, piece in enumerate(re.findall(r"[^-–]*[-–]|[^-–]+", word)):
            joined = (lines[-1] + (" " if index == 0 else "") + piece) if lines else piece
            if lines and metrics.horizontalAdvance(joined) <= width:
                lines[-1] = joined
            else:
                lines.append(piece)
    return lines or [""]


def edit(values, kind, parent):
    """Show the dialog over ``parent`` with ``values``, for a study of ``kind``, and return the
    settings it shows once the person presses OK, or None if they cancel. The dialog is
    deleted once answered."""
    dialog = StudySettingsDialog(values, parent, kind)
    restyle_all(dialog, current())
    answer = dialog.values() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return answer


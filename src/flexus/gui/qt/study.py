"""The study's settings, as the Properties panel lists them and the dialog that edits them:
Planar frame, Include self-weight, Elements per member and Modes, the settings the Tk
window's toolbar holds. Studies ▸ Settings opens the dialog, and so does Edit in the panel.

The dialog changes no project itself: it gives back the settings it shows when the person
presses OK, and the window makes them one edit. Its boxes refuse what isn't a whole number in
their range as it is typed, and the mouse wheel turns a box only once it has been clicked
into, so that scrolling past one can't change the model.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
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
#: The share of its width that a table in the Properties panel gives its first column, as
#: the mockups' tables there do.
FIRST_COLUMN = 0.32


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


class SettingsRows(Themed, QWidget):
    """The Properties panel's table of a study's settings, as the mockups draw it: each
    title muted, wrapped to the first 32 % of the width less 8 px, and its value 9 px past
    that, a number in the mono font; every line 18 px high, and 4 px more above and below
    each row. It paints them itself, so they are there as soon as they change."""

    #: A line's height, and the room above and below a row's lines, in px.
    LINE, PADDING = 18, 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []  # (title, value) pairs shown

    def show_settings(self, settings):
        self.rows = described(settings)
        self.setAccessibleDescription("; ".join(f"{title}: {value}"
                                                for title, value in self.rows))
        self.updateGeometry()
        self.update()

    def values(self):
        """What the rows say: (title, value) pairs."""
        return list(self.rows)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return sum(height for _titles, _values, height in self._lines(width))

    def sizeHint(self):  # noqa: N802
        return QSize(266, self.heightForWidth(266))

    def _value_font(self, value):
        return self.look.font("fs", 400, "mono" if is_number(value) else "ui")

    def _lines(self, width):
        """Each row's title and value as the lines they wrap to at ``width``, and the row's
        height: [(title lines, value lines, height)]."""
        first = FIRST_COLUMN * width
        out = []
        for title, value in self.rows:
            titles = wrapped(self.look.font("fs"), title, first - 8)
            values = wrapped(self._value_font(value), value, width - first - 9)
            out.append((titles, values,
                        2 * self.PADDING + self.LINE * max(len(titles), len(values))))
        return out

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        width = self.width()
        first = FIRST_COLUMN * width
        # What can't be wrapped runs on rather than being cut off, as in a browser.
        align = (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                 | Qt.TextFlag.TextDontClip)
        top = 0
        for (_title, value), (titles, values, height) in zip(self.rows, self._lines(width),
                                                              strict=True):
            for lines, font, color, left, right in (
                    (titles, look.font("fs"), "muted", 0, first - 8),
                    (values, self._value_font(value), "text", first + 9, width)):
                painter.setFont(font)
                painter.setPen(look.color(color))
                for index, line in enumerate(lines):
                    box = QRectF(left, top + self.PADDING + index * self.LINE,
                                 max(0.0, right - left), self.LINE)
                    painter.drawText(box, align, line)
            top += height


def edit(values, parent):
    """Show the dialog over ``parent`` with ``values`` and return the settings it shows once
    the person presses OK, or None if they cancel. The dialog is deleted once answered."""
    dialog = StudySettingsDialog(values, parent)
    restyle_all(dialog, current())
    answer = dialog.values() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return answer


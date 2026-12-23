"""The bottom panel's Problems tab: what is wrong with the model, one row each, as
flexus.app.problems finds them: a severity icon, the message, and the part it names as a link
that selects it in the Browser, the 3D view and Properties."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from ...app.problems import ERROR, INFO
from . import icons
from .chrome import DialogButton, Themed

#: What the tab says when the model has no problems.
NONE = "No problems found."
#: A row's least height, in px, and the icon's size.
ROW, ICON = 32, 14
#: Each severity's icon and the colour it is drawn in, and the word a screen reader says.
ICONS = {ERROR: ("error", "text"), "warning": ("warn", "warning"), INFO: ("about", "muted")}
NAMES = {ERROR: "Error", "warning": "Warning", INFO: "Note"}


class Mark(Themed, QWidget):
    """A row's severity icon, 14 px: the warning triangle in the warning colour, or the
    circled cross of an error, which no look has a colour for, in the text's, or the circled
    "i" of a note in the muted colour."""

    def __init__(self, severity, parent=None):
        super().__init__(parent)
        self.severity = severity
        self.setFixedSize(ICON, ICON)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icon, tone = ICONS[self.severity]
        icons.paint(painter, QRectF(self.rect()), icon, self.look.color(tone))


class ProblemRow(Themed, QWidget):
    """One problem: the mark, the message and the link."""

    def __init__(self, problem, on_link, parent=None):
        super().__init__(parent)
        self.problem = problem
        self.mark = Mark(problem.severity)
        self.mark.setAccessibleName(NAMES[problem.severity])
        self.message = QLabel(problem.message)
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.link = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        row.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.message, 1)
        if problem.entity is not None:
            self.link = DialogButton(problem.link, "link")
            self.link.setToolTip(f"Select {problem.link.lower()}")
            self.link.setAccessibleName(f"Select {problem.link.lower()}")
            self.link.clicked.connect(lambda: on_link(problem.entity))
            row.addWidget(self.link, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setMinimumHeight(ROW)

    def restyle(self):
        look = self.look
        self.message.setFont(look.font("fs", 400))
        pal = self.message.palette()
        pal.setColor(self.message.foregroundRole(), look.color("text"))
        self.message.setPalette(pal)


class ProblemsView(Themed, QScrollArea):
    """The problems, listed. ``linked`` is the entity of a link that was pressed, ("member",
    3), for the window to select."""

    linked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setAccessibleName("Problems")
        self.body = QWidget()
        self.rows = []
        self.problems = []
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(16, 6, 16, 6)
        self.column.setSpacing(0)
        self.empty = QLabel(NONE)
        self.column.addWidget(self.empty)
        self.column.addStretch(1)
        self.setWidget(self.body)
        self.body.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)

    def show_problems(self, problems):
        """List ``problems``, errors first, or say there are none. The same ones again leave
        the rows as they are: an edit lists them for each of the two things it changes, and a
        model of thousands of members has a hundred rows."""
        if list(problems) == self.problems and (self.rows or not self.problems):
            return
        self.problems = list(problems)
        for row in self.rows:
            self.column.removeWidget(row)
            row.deleteLater()
        self.rows = []
        self.empty.setVisible(not self.problems)
        for i, problem in enumerate(self.problems):
            row = ProblemRow(problem, self.linked.emit)
            row.set_look(self.look)
            self.column.insertWidget(i, row)
            self.rows.append(row)

    def restyle(self):
        look = self.look
        self.empty.setFont(look.font("fs", 400))
        pal = self.empty.palette()
        pal.setColor(self.empty.foregroundRole(), look.color("muted"))
        self.empty.setPalette(pal)
        for row in self.rows:
            row.set_look(look)

    def sizeHint(self):  # noqa: N802
        return QSize(300, 100)

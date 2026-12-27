"""The menu of the status bar's agent item, drawn to the AgentOn mockup
(docs/design/mockups/AgentOn.dc.html): the agent's name, when it connected and how many
changes it has made, a rule, Disconnect and AI agent settings…. It opens 4 px above the
status bar, from the item's left edge, and closes on a choice, Escape or a press outside it.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from .chrome import Themed
from .look import paint_bordered, rounded, rule, snapped
from .studycard import baseline, draw_text

#: The menu's width, its padding, its border, and how far above the status bar it ends.
WIDTH, PAD, BORDER, ABOVE = 220, 4, 1, 4
#: The header's padding and its two lines; the rule's margins; and the rows' padding.
HEAD_PAD, NAME_LINE, SINCE_LINE = (4, 12), 18, 16
RULE_ABOVE, RULE_SIDE, ROW_PAD = 4, 6, 12
DISCONNECT, SETTINGS = "Disconnect", "AI agent settings…"


class AgentMenu(Themed, QWidget):
    """The agent's menu. ``client`` and ``said`` are its header; ``disconnectRequested`` and
    ``settingsRequested`` say which row was chosen."""

    disconnectRequested = Signal()
    settingsRequested = Signal()
    closed = Signal()
    ROWS = (DISCONNECT, SETTINGS)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.client, self.said = "", ""
        self.row = -1  # the row the keyboard or pointer is on

    def set_agent(self, client, said):
        self.client, self.said = client, said
        self.setAccessibleName(f"{client}. {said}")
        self.update()

    def _head(self):
        return 2 * HEAD_PAD[0] + NAME_LINE + SINCE_LINE

    def sizeHint(self):  # noqa: N802 (Qt's name)
        high = (2 * (BORDER + PAD) + self._head() + 2 * RULE_ABOVE + 1
                + len(self.ROWS) * round(self.look.px("rowH")))
        return QSize(WIDTH, high)

    def rule_rect(self):
        top = BORDER + PAD + self._head() + RULE_ABOVE
        return QRectF(BORDER + PAD + RULE_SIDE, top, WIDTH - 2 * (BORDER + PAD + RULE_SIDE), 1)

    def row_rect(self, index):
        high = round(self.look.px("rowH"))
        top = self.rule_rect().bottom() + RULE_ABOVE + index * high
        return QRectF(BORDER + PAD, top, WIDTH - 2 * (BORDER + PAD), high)

    def open_above(self, item):
        """Open above ``item``, an item of the status bar."""
        self.row = -1
        self.resize(self.sizeHint())
        bar = item.parentWidget()
        x = item.mapToGlobal(QPoint(0, 0)).x()
        y = bar.mapToGlobal(QPoint(0, 0)).y()
        self.move(x, y - ABOVE - self.height())
        self.show()
        self.setFocus()

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.closed.emit()

    def _row_at(self, point):
        return next((index for index in range(len(self.ROWS))
                     if self.row_rect(index).contains(QPointF(point))), -1)

    def _pick(self, index):
        self.hide()
        (self.disconnectRequested if index == 0 else self.settingsRequested).emit()

    def mousePressEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index >= 0:
            self._pick(index)
        else:
            super().mousePressEvent(event)  # closes the popup, if outside it

    def mouseMoveEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index != self.row:
            self.row = index
            self.update()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if key == Qt.Key.Key_Down else -1
            self.row = 0 if self.row < 0 and step > 0 else (self.row + step) % len(self.ROWS)
            self.update()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.row >= 0:
            self._pick(self.row)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("panel"),
                       look.color("border"), BORDER)

        def text(x, top, high, words, size, weight, color):
            size = look.px(size)
            draw_text(painter, look, words, x, baseline(look, top, high, size), size, weight,
                      "ui", color)

        left = BORDER + PAD + HEAD_PAD[1]
        top = BORDER + PAD + HEAD_PAD[0]
        text(left, top, NAME_LINE, self.client, 12.5, 600, "text")
        text(left, top + NAME_LINE, SINCE_LINE, self.said, "fsSm", 400, "muted")
        rule(painter, self.rule_rect(), look.color("border"))
        for index, name in enumerate(self.ROWS):
            box = self.row_rect(index)
            if index == self.row:
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 look.color("accentSoft"))
            text(box.left() + ROW_PAD, box.top(), box.height(), name, 12.5, 500, "text")

"""The menu of the status bar's units item, drawn to the Dimensions mockup
(docs/design/mockups/Dimensions.dc.html): the four unit systems, the project's with a check
and each with its shorthand at the right, a rule, and Units settings…. It opens above the
item, 4 px to its left, and closes on a choice, Escape or a press outside it.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from ...core import units
from . import icons
from .chrome import Themed
from .look import paint_bordered, rounded, rule, snapped
from .studycard import advance, baseline, draw_text

#: The menu's width, its padding, its border, the gap between it and its item, and how far it
#: stands left of the item; its rows' inside padding, gaps and line; and the rule's margins.
WIDTH, PAD, BORDER, ABOVE, LEFT = 232, 4, 1, 6, -4
ROW_LEFT, ROW_RIGHT, GAP, LINE, CHECK, SHORT_GAP = 8, 10, 8, 16, 16, 16
RULE_HEIGHT, RULE_MARGIN = 1, (4, 6)
SETTINGS = "Units settings…"


class UnitsMenu(Themed, QWidget):
    """The units menu. ``current`` is the system the project is in (a name, or None for
    Custom): its row has the check. ``chosen`` says the name of the system picked,
    ``settingsRequested`` that Units settings… was."""

    chosen = Signal(str)
    settingsRequested = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setAccessibleName("Units")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.current = None
        self.row = 0  # the row the keyboard is on
        self.rows = [*units.SYSTEMS, SETTINGS]

    def row_height(self):
        return round(self.look.px("rowH"))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        high = (2 * BORDER + 2 * PAD + len(self.rows) * self.row_height()
                + RULE_HEIGHT + sum(RULE_MARGIN))
        return QSize(WIDTH, high)

    def row_rect(self, index):
        """Row ``index``'s box in the menu (the separator stands before the last)."""
        high = self.row_height()
        top = BORDER + PAD + index * high
        if index == len(self.rows) - 1:
            top += RULE_HEIGHT + sum(RULE_MARGIN)
        return QRectF(BORDER + PAD, top, WIDTH - 2 * (BORDER + PAD), high)

    def rule_rect(self):
        top = BORDER + PAD + (len(self.rows) - 1) * self.row_height() + RULE_MARGIN[0]
        return QRectF(BORDER + PAD + RULE_MARGIN[1], top,
                      WIDTH - 2 * (BORDER + PAD + RULE_MARGIN[1]), RULE_HEIGHT)

    def open_above(self, item, current):
        """Open above ``item`` (a widget), its project in ``current`` (Units or None)."""
        self.current = current.system if current is not None else None
        self.row = 0
        self.resize(self.sizeHint())
        at = item.mapToGlobal(QPoint(LEFT, 0))
        self.move(at.x(), at.y() - ABOVE - self.height())
        self.show()
        self.setFocus()

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.closed.emit()

    def _row_at(self, point):
        for index in range(len(self.rows)):
            if self.row_rect(index).contains(QPointF(point)):
                return index
        return None

    def _pick(self, index):
        self.hide()
        if index == len(self.rows) - 1:
            self.settingsRequested.emit()
        else:
            self.chosen.emit(self.rows[index])

    def mousePressEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index is not None:
            self._pick(index)

    def mouseMoveEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index is not None and index != self.row:
            self.row = index
            self.update()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.row = (self.row + (1 if key == Qt.Key.Key_Down else -1)) % len(self.rows)
            self.update()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._pick(self.row)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("panel"),
                       look.color("border"), BORDER)
        high = self.row_height()
        for index, name in enumerate(self.rows):
            box = self.row_rect(index)
            on = name == self.current
            if on:
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 look.color("accentSoft"))
            elif index == self.row and self.hasFocus():
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 look.color("accentSoft").lighter(105))
            if on:
                icons.paint(painter, QRectF(box.left() + ROW_LEFT, box.top() + (high - CHECK) / 2,
                                            CHECK, CHECK), "check", look.color("accent"))
            text_at = box.left() + ROW_LEFT + CHECK + GAP
            base = baseline(look, box.top() + (high - LINE) / 2, LINE, 12.5)
            draw_text(painter, look, name, text_at, base, 12.5, 600 if on else 500, "ui", "text")
            if name in units.SYSTEMS:
                short = units.SYSTEMS[name].shorthand
                size = look.px("fsSm")
                width = advance(look, short, size, 400)
                draw_text(painter, look, short, box.right() - ROW_RIGHT - width,
                          baseline(look, box.top() + (high - LINE) / 2, LINE, size), size, 400,
                          "ui", "muted")
        rule(painter, self.rule_rect(), look.color("border"))

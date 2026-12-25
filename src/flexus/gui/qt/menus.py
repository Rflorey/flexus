"""The menus and chips U11 draws as the mockups do (docs/design/mockups/TableExport.dc.html,
Search.dc.html): a key's chip, and the menu of a table of the bottom panel, which opens at
the pointer on a right click: Copy (with its key), Copy whole table, a rule and Export table
to CSV…. It closes on a choice, Escape or a press outside it.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from .chrome import Themed
from .studycard import advance, draw_text
from .look import current, layout_units, paint_bordered, rounded, rule, snapped

#: The menu's width, padding and border; its rows' padding at the left and the right and the
#: gap inside them; the rule's margins, height and the room it takes.
WIDTH, PAD, BORDER = 240, 4, 1
ROW_LEFT, ROW_RIGHT, GAP = 12, 8, 8
RULE_SIDE, RULE_ABOVE, RULE_HEIGHT = 6, 4, 1
#: A key's chip: the padding at each side of its words, its line and its border.
CHIP_PAD, CHIP_LINE, CHIP_BORDER = 6, 18, 1
#: The menu's items: (name, the key's chip or "").
COPY, COPY_ALL, EXPORT = "Copy", "Copy whole table", "Export table to CSV…"
ITEMS = ((COPY, "Ctrl+C"), (COPY_ALL, ""), None, (EXPORT, ""))


def chip_width(look, text):
    """How wide a key's chip with ``text`` is: its words in the mono font at 11 px, 6 px of
    room each side, and its border."""
    return advance(look, text, 11, 400, "mono") + 2 * (CHIP_PAD + CHIP_BORDER)


def paint_chip(painter, look, text, right, top, height=CHIP_LINE + 2 * CHIP_BORDER):
    """Draw a key's chip, ``text`` on the alternate panel colour in a 1 px border, its right
    edge at ``right`` and its top at ``top``. Returns its box."""
    width = chip_width(look, text)
    box = QRectF(right - width, top, width, height)
    paint_bordered(painter, box, look.px("rSm"), look.color("panelAlt"), look.color("border"))
    draw_text(painter, look, text, box.left() + CHIP_BORDER + CHIP_PAD,
              look.baseline(top + CHIP_BORDER, CHIP_LINE, 11, "mono"), 11, 400, "mono", "muted")
    return box


class TableMenu(Themed, QWidget):
    """The menu of a table. ``copyRequested``, ``copyAllRequested`` and ``exportRequested``
    say which item was chosen; ``row`` is the item the pointer or the keyboard is on, or
    None."""

    copyRequested = Signal()
    copyAllRequested = Signal()
    exportRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setAccessibleName("Table")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.items = [item for item in ITEMS if item is not None]
        self.row = None
        #: Why Export table to CSV… is off now ("" while it is on): its tip, the item greyed.
        self.export_off = ""

    def row_height(self):
        return round(self.look.px("rowH"))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(WIDTH, 2 * (BORDER + PAD) + len(self.items) * self.row_height()
                     + 2 * RULE_ABOVE + RULE_HEIGHT)

    def row_rect(self, index):
        """Item ``index``'s box (the rule stands before the last)."""
        high = self.row_height()
        top = BORDER + PAD + index * high
        if index == len(self.items) - 1:
            top += 2 * RULE_ABOVE + RULE_HEIGHT
        return QRectF(BORDER + PAD, top, WIDTH - 2 * (BORDER + PAD), high)

    def rule_rect(self):
        top = BORDER + PAD + (len(self.items) - 1) * self.row_height() + RULE_ABOVE
        return QRectF(BORDER + PAD + RULE_SIDE, top, WIDTH - 2 * (BORDER + PAD + RULE_SIDE),
                      RULE_HEIGHT)

    def open_at(self, point):
        """Open with its top left at ``point``, in screen px, kept on the screen."""
        self.row = None
        self.resize(self.sizeHint())
        screen = self.screen().availableGeometry() if self.screen() else None
        x, y = point.x(), point.y()
        if screen is not None:
            x = max(screen.left(), min(x, screen.right() - self.width() + 1))
            y = max(screen.top(), min(y, screen.bottom() - self.height() + 1))
        self.move(QPoint(x, y))
        self.show()
        self.setFocus()

    def _row_at(self, point):
        for index in range(len(self.items)):
            if self.row_rect(index).contains(QPointF(point)):
                return index
        return None

    def _pick(self, index):
        if index == len(self.items) - 1 and self.export_off:
            return  # off: the menu stays, with its reason in the tip
        self.hide()
        (self.copyRequested, self.copyAllRequested, self.exportRequested)[index].emit()

    def mouseMoveEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index != self.row:
            self.row = index
            self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            index = self._row_at(event.pos())
            if index == len(self.items) - 1 and self.export_off:
                QToolTip.showText(event.globalPos(), self.export_off, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def leaveEvent(self, event):  # noqa: N802
        self.row = None
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        index = self._row_at(event.position().toPoint())
        if index is not None:
            self._pick(index)

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if key == Qt.Key.Key_Down else -1
            self.row = (0 if step > 0 else len(self.items) - 1) if self.row is None else (
                (self.row + step) % len(self.items))
            self.update()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self.row is not None:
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
        line = look.line(12.5)
        for index, (name, key) in enumerate(self.items):
            box = self.row_rect(index)
            off = bool(self.export_off) and index == len(self.items) - 1
            if index == self.row and not off:
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 look.color("accentSoft"))
            draw_text(painter, look, name, box.left() + ROW_LEFT,
                      look.baseline(box.top() + layout_units((high - line) / 2), line, 12.5),
                      12.5, 500, "ui", "faint" if off else "text")
            if key:
                paint_chip(painter, look, key, box.right() - ROW_RIGHT,
                           box.top() + (high - CHIP_LINE - 2 * CHIP_BORDER) / 2)
        rule(painter, self.rule_rect(), look.color("border"))


def show_table_menu(view, event):
    """Open the table menu of ``view`` (a table of the bottom panel) at the pointer of
    ``event``, a right click: first selecting the row under the pointer if it isn't selected,
    as tables usually do. The view has ``copy()``, ``copy_all()``, ``exportRequested``
    (a signal) and ``menu``, where the menu is kept."""
    index = view.indexAt(event.pos())
    if index.isValid() and not view.selectionModel().isRowSelected(index.row(),
                                                                   view.rootIndex()):
        view.selectRow(index.row())
    # One menu for the view, opened again each time: a new one for every right click would
    # leave the old ones, and their connections, as children of the view.
    menu = getattr(view, "menu", None)
    if menu is None:
        menu = TableMenu(view)
        menu.copyRequested.connect(view.copy)
        menu.copyAllRequested.connect(view.copy_all)
        menu.exportRequested.connect(view.exportRequested)
        view.menu = menu
    menu.export_off = getattr(view, "export_off", "")
    menu.set_look(view.look if isinstance(view, Themed) else current())
    menu.open_at(event.globalPos())
    return menu

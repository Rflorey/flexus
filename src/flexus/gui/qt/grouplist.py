"""A long list of choices in groups, as the DesignPanels mockup opens a material's Grade box
(docs/design/mockups/DesignPanels.dc.html): each group is headed by its title, small and heavy,
with the unit of its notes at the right, and each choice has its note at the right, "355 / 490".
The one that is chosen stands on the soft accent.

It opens 4 px under the box it is for, as wide as the row that the box is in, or over it where the
screen has more room there, and scrolls where there isn't room for all of it. A click or Return
takes a choice; the arrows go to the next, and letters to the next one that starts with them;
Escape or a press outside closes it.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QAbstractItemView, QListWidget, QListWidgetItem, QStyle,
                               QStyledItemDelegate, QWidget)

from .chrome import Themed, text_width
from .look import paint_bordered, rounded, rounded_region, snapped

#: The list's border and the room inside it, a head's and a choice's height, the room at each end
#: of both, that under a head's words, and the gap to the box it opens under, in px.
BORDER, PAD, HEAD, ROW, INSET, UNDER, GAP = 1, 4, 26, 24, 10, 3, 4
#: With no room for all of it, how high it is at least under its box, before it goes over it.
LEAST = 240
#: What an item holds: the Choices whose head it is, or its choice, (shown, read, note).
HOLDS = Qt.ItemDataRole.UserRole


class _Rows(QStyledItemDelegate):
    """Draws the heads and the choices of a GroupList."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner

    def sizeHint(self, _option, index):  # noqa: N802 (Qt's name)
        return QSize(0, ROW if index.flags() & Qt.ItemFlag.ItemIsEnabled else HEAD)

    def paint(self, painter, option, index):
        look, box, held = self.owner.look, QRectF(option.rect), index.data(HOLDS)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        def draw(text, x, baseline, color, *font):
            font = look.font(*font)
            painter.setFont(font)
            painter.setPen(look.color(color))
            painter.drawText(QPointF(x if x >= 0 else box.right() + x - text_width(font, text),
                                     baseline), text)

        if not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            line = look.line("fsSm")
            base = look.baseline(box.bottom() - UNDER - line, line, "fsSm")
            draw(held.title, INSET, base, "muted", "fsSm", 600)
            draw(held.unit, -INSET, base, "muted", "fsSm")
        else:
            shown, read, note = held
            chosen = bool(read) and read == self.owner.current
            if chosen or option.state & QStyle.StateFlag.State_Selected:
                ground = look.color("accentSoft")
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 ground if chosen else ground.lighter(105))
            # The two stand on one line, midway between where each font alone would.
            base = (look.baseline(box.top(), ROW)
                    + look.baseline(box.top(), ROW, "fs", "mono")) / 2
            draw(shown, INSET, base, "text", "fs", 600 if chosen else 400)
            draw(note, -INSET, base, "text", "fs", 400, "mono")
        painter.restore()


class GroupList(Themed, QWidget):
    """The list of ``groups`` (flexus.app.editing.Choices), of which ``current`` is the choice
    made, as it reads, or "" for none. ``chosen`` says how the one that is taken reads; ``closed``
    that the list went from the screen, by that or without: it is spent."""

    chosen = Signal(str)
    closed = Signal()

    def __init__(self, groups, current, name, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.current = current
        self.list = QListWidget(self)
        self.list.setAccessibleName(name)
        self.list.setFrameShape(QListWidget.Shape.NoFrame)
        self.list.setItemDelegate(_Rows(self))
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setMouseTracking(True)
        for group in groups:
            if group.title:
                self._add(group.title, group, Qt.ItemFlag.NoItemFlags)
            for shown, read, note in group.items:
                item = self._add(shown, (shown, read, note), Qt.ItemFlag.ItemIsEnabled
                                 | Qt.ItemFlag.ItemIsSelectable)
                item.setData(Qt.ItemDataRole.AccessibleDescriptionRole,
                             f"{note} {group.unit}".strip())
                if read and read == current:
                    self.list.setCurrentItem(item)
        self.list.itemEntered.connect(self._over)
        self.list.itemClicked.connect(self._take)
        self.list.installEventFilter(self)
        self.setFocusProxy(self.list)

    def _add(self, text, held, flags):
        item = QListWidgetItem(text, self.list)
        item.setData(HOLDS, held)
        item.setFlags(flags)
        return item

    def choices(self):
        """The items that can be taken, top to bottom."""
        items = map(self.list.item, range(self.list.count()))
        return [item for item in items if item.flags() & Qt.ItemFlag.ItemIsEnabled]

    def _over(self, item):
        if item.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.list.setCurrentItem(item)

    def _take(self, item):
        if item is not None and item.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.hide()
            self.chosen.emit(item.data(HOLDS)[1])

    def sizeHint(self):  # noqa: N802
        heads = self.list.count() - len(self.choices())
        return QSize(0, 2 * (BORDER + PAD) + HEAD * heads + ROW * len(self.choices()))

    def open_under(self, box, row):
        """Open under ``box``, the widget it is for, as wide as ``row``, the one it is in."""
        high, screen = self.sizeHint().height(), box.screen().availableGeometry()
        top = box.mapToGlobal(QPoint(0, 0)).y()
        below = screen.bottom() + 1 - (top + box.height() + GAP)
        above = top - GAP - screen.top()
        under = below >= min(high, LEAST) or below >= above
        high = min(high, below if under else above)
        self.resize(row.width(), high)
        self.move(row.mapToGlobal(QPoint(0, 0)).x(),
                  top + box.height() + GAP if under else top - GAP - high)
        self.show()
        self.list.setFocus(Qt.FocusReason.PopupFocusReason)
        self.list.scrollToItem(self.list.currentItem() or self.choices()[0],
                               QAbstractItemView.ScrollHint.PositionAtCenter)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.setMask(rounded_region(self.rect(), self.look.px("r")))
        edge = BORDER + PAD
        self.list.setGeometry(self.rect().adjusted(edge, edge, -edge, -edge))

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.hide()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self._take(self.list.currentItem())
                return True
        return super().eventFilter(watched, event)

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.closed.emit()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("panel"),
                       look.color("border"), BORDER)
        painter.end()

"""What Settings ▸ AI agents and the dialog that asks about an agent are drawn with: the
checkbox with its words, as the mockups draw it, and their paragraphs, wrapped as Chrome
wraps them."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QCheckBox

from . import icons
from .chrome import Themed, paint_ring, shows_ring
from .look import half_up, paint_bordered, snapped
from .studycard import draw_text

#: The box's side, the space between it and its words, and how far the widget stands out
#: round its row, for its ring.
BOX, GAP, MARGIN = 14, 8, 4
#: How strongly a box that is off for now shows.
FADED = 0.55


def wrap(text, width, advance):
    """``text`` in lines no wider than ``width``, broken between words, as a browser breaks
    them; ``advance(text)`` is how wide a text is."""
    lines = []
    for word in text.split():
        longer = f"{lines[-1]} {word}" if lines else word
        if lines and advance(longer) <= width:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


class CheckRow(Themed, QCheckBox):
    """A checkbox and its words, 8 px apart, the whole row taking a click. It stands MARGIN
    px out round its row, for its ring. ``box`` and ``base`` are where the box and the words'
    baseline are, in its own px, as place() sets them."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.box = QRectF()
        self.base = QPointF()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text)

    def place(self, row, box, base):
        """Stand at ``row``, a QRectF in the parent's px, with the box at ``box`` and the
        words' baseline starting at ``base``, both in those px."""
        left, top = half_up(row.left()) - MARGIN, half_up(row.top()) - MARGIN
        width = half_up(row.right()) + MARGIN - left
        self.setGeometry(left, top, width, half_up(row.bottom()) + MARGIN - top)
        origin = QPointF(left, top)
        self.box, self.base = box.translated(-origin), base - origin
        self.update()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(self.width(), self.height())

    def hitButton(self, pos):  # noqa: N802
        return self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN).contains(pos)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(FADED)
        on = self.isChecked()
        radius = min(look.px("rSm"), 3.0)
        paint_bordered(painter, self.box, radius, look.color("accent" if on else "field"),
                       look.color("accent" if on else "faint"))
        if on:
            tick = snapped(painter, self.box.adjusted(1, 1, -1, -1))
            icons.paint(painter, tick, "check", look.color("onAccent"), stroke=2.2 * 12 / 20)
        draw_text(painter, look, self.text(), self.base.x(), self.base.y(), look.px("fs"), 400,
                  "ui", "text")
        if shows_ring(self):
            ring = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            paint_ring(painter, ring, (radius + 2,) * 4, look.color("accent"))

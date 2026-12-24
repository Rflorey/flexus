"""What View ▸ Show puts over the 3D view, drawn to the Dimensions mockup
(docs/design/mockups/Dimensions.dc.html): the chip that says an overall dimension's value, in
the mono face on the look's chip colour in a 1 px border of the dimension colour, and the scale
bar at the view's bottom left, five segments alternately filled, "0" under its left end and its
length under its right. Like the peak labels they are painted on the view's own colour
(overlays.Backdrop), since Qt can't blend a widget over the interactive view.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from .chrome import Themed
from .look import paint_bordered, snapped
from .overlays import Backdrop
from .studycard import advance, baseline, draw_text

#: The chip: its height, its padding across, its border, its text's size and weight and the
#: line it stands in; and how far a chip beside a line stands from its point.
CHIP_HEIGHT, CHIP_PAD, CHIP_BORDER = 20, 6, 1
CHIP_SIZE, CHIP_WEIGHT, CHIP_LINE, CHIP_BESIDE = 11.5, 600, 16, 6
#: The scale bar: where it stands in the view, its bar's height, the gap under it to the words
#: and their line and size, and the segments it is divided in.
BAR_LEFT, BAR_BOTTOM, BAR_HEIGHT, BAR_BOX = 108, 12, 7, 24
WORDS_TOP, WORDS_LINE, WORDS_SIZE, SEGMENTS = 10, 14, 11, 5
#: The room the widget keeps each side of the bar, for the words that stand out past its ends.
MARGIN = 40


class DimensionChip(Backdrop, Themed, QWidget):
    """The chip of one overall dimension, "36.00 m". ``put`` stands it at a point of the view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_text(self, text):
        self.text = text
        self.setAccessibleName(f"Dimension: {text}")

    def chip_width(self):
        look = self.look
        return (math.ceil(advance(look, self.text, CHIP_SIZE, CHIP_WEIGHT, "mono") * 100) / 100
                + 2 * (CHIP_PAD + CHIP_BORDER))

    def put(self, anchor, side="centre"):
        """Stand with the point ``anchor`` (x, y, in the tab's px) at its middle, or with
        ``side`` "left", its right edge CHIP_BESIDE px left of it. Returns its box (x, y, w, h)."""
        width = self.chip_width()
        x = anchor[0] - width / 2 if side == "centre" else anchor[0] - CHIP_BESIDE - width
        y = anchor[1] - CHIP_HEIGHT / 2
        box = QRect(math.floor(x), math.floor(y), math.ceil(width) + 1, CHIP_HEIGHT + 1)
        self.setGeometry(box)
        self._chip = QRectF(x - box.x(), y - box.y(), width, CHIP_HEIGHT)
        self.update()
        return (x, y, width, CHIP_HEIGHT)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_backdrop(painter)
        paint_bordered(painter, self._chip, look.px("rSm"), look.color("dimChipBg"),
                       look.color("dimInk"), CHIP_BORDER)
        draw_text(painter, look, self.text, self._chip.x() + CHIP_BORDER + CHIP_PAD,
                  baseline(look, self._chip.y() + CHIP_BORDER + (CHIP_HEIGHT - 2 * CHIP_BORDER
                                                               - CHIP_LINE) / 2,
                           CHIP_LINE, CHIP_SIZE, "mono"),
                  CHIP_SIZE, CHIP_WEIGHT, "mono", "text")


#: What the scale bar says when the pointer rests on it: in a view turned from straight on, a
#: length along an axis that is not across the screen is drawn shorter.
BAR_TIP = "True for lengths parallel to the screen"


class ScaleBar(Backdrop, Themed, QWidget):
    """The scale bar: a bar ``length`` px long, its end labelled ``label``. ``put`` stands it
    at the view's bottom left, the bar's left end BAR_LEFT px in and its foot BAR_BOTTOM up."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.length = 0.0
        self.label = ""
        self.setToolTip(BAR_TIP)  # so the pointer must not pass through it
        self.hide()

    def show_bar(self, length, label):
        self.length, self.label = length, label
        self.setAccessibleName(f"Scale bar: {label}")

    def put(self, view_height):
        """Stand in a view ``view_height`` px high; returns the bar's box (x, y, w, h)."""
        width = math.ceil(self.length) + 2 * MARGIN
        top = view_height - BAR_BOTTOM - BAR_BOX
        self.setGeometry(BAR_LEFT - MARGIN, top, width, BAR_BOX)
        self.update()
        return (BAR_LEFT, top, self.length, BAR_BOX)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_backdrop(painter)
        ink = look.color("text")
        bar = QRectF(MARGIN, 0, self.length, BAR_HEIGHT)
        paint_bordered(painter, bar, 0.0, None, ink, 1.0)
        inside = bar.adjusted(1, 1, -1, -1)
        share = inside.width() / SEGMENTS
        for k in range(0, SEGMENTS, 2):
            painter.fillRect(snapped(painter, QRectF(inside.left() + k * share, inside.top(),
                                                     share, inside.height())), ink)
        size = WORDS_SIZE
        base = baseline(look, WORDS_TOP, WORDS_LINE, size, "mono")
        zero = advance(look, "0", size, 400, "mono")
        draw_text(painter, look, "0", MARGIN - zero / 2, base, size, 400, "mono", "muted")
        end = advance(look, self.label, size, 600, "mono")
        draw_text(painter, look, self.label, MARGIN + self.length - end / 2, base, size, 600,
                  "mono", "text")

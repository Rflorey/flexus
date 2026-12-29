"""The controls and words that the Generate combinations and Study settings dialogs are made
of, as their boards draw them (docs/design/mockups/Generate and StudyLoads .dc.html): a
drop-down, a check box whose words may take two lines, a radio button, and a label on the
boards' baselines. Each is placed by the dialog that holds it, in its px."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QLabel, QRadioButton

from . import icons
from .agentwidgets import MARGIN, CheckRow, wrap
from .appearance_page import SettingsList
from .chrome import Themed, paint_ring, shows_ring
from .look import half_up, layout_units, paint_bordered, paint_layer, rounded, snapped
from .studycard import draw_text, font_of

#: The line of a check box's or a radio button's words, its side, and the space beside it.
CHOICE_LINE, BOX, BOX_GAP = 18, 14, 8
#: How strongly a list that is off shows.
OFF = 0.6


def advance(look, text, px, weight=400, role="ui"):
    """How wide ``text`` is in the look's ``role`` font of ``px``."""
    font, k = font_of(look, px, weight, role)
    return QFontMetricsF(font).horizontalAdvance(text) / k


def elided(look, text, width, px, weight=400, role="ui"):
    """``text``, cut short with "…" if it is wider than ``width``."""
    font, k = font_of(look, px, weight, role)
    return QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, width * k)


class BoardList(SettingsList):
    """A drop-down as these boards draw one: its value 9 px in, the line centred, and while
    off, faint in a faded field."""

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        if self.box.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled():
            self._paint_field(painter)
            self._paint_chevron(painter)
            return
        paint_layer(painter, self.box, OFF, self._paint_field)
        painter.setOpacity(OFF)
        self._paint_chevron(painter)

    def _paint_field(self, painter):
        look, box = self.look, self.box
        paint_bordered(painter, box, look.px("rBtn"), look.color("field"),
                       look.color("accent" if self.hasFocus() else "border"))
        line = look.line("fs")
        baseline = look.baseline(box.top() + 1 + layout_units((box.height() - 2 - line) / 2),
                                 line)
        text = elided(look, self.currentText(), box.width() - 9 - 28, look.px("fs"))
        draw_text(painter, look, text, box.left() + 9, baseline, look.px("fs"), 400, "ui",
                  "text" if self.isEnabled() else "faint")

    def place(self, box):
        """Stand with its box at ``box``, a QRectF in the parent's px."""
        outer = box.toAlignedRect().adjusted(-self.MARGIN, -self.MARGIN, self.MARGIN,
                                             self.MARGIN)
        self.setGeometry(outer)
        self.box = box.translated(-QPointF(outer.topLeft()))
        self.update()


class Choice(CheckRow):
    """A check box of the boards whose words are ``lines``, CHOICE_LINE px apart, the box by
    the first."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.lines = [text]

    def arrange(self, x, top, width):
        """Stand at (x, top) in the parent's px, ``width`` wide; returns how high its row
        is."""
        look = self.look
        self.lines = wrap(self.text(), width - BOX - BOX_GAP,
                          lambda text: advance(look, text, look.px("fs")))
        height = CHOICE_LINE * len(self.lines)
        base = QPointF(x + BOX + BOX_GAP,
                       look.baseline(top, CHOICE_LINE))
        self.place(QRectF(x, top, width, height), QRectF(x, top + 2, BOX, BOX), base)
        return height

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        first, rest = self.lines[0], self.lines[1:]
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _box(painter, look, self.box, self.isChecked(), min(look.px("rSm"), 3.0))
        for index, line in enumerate((first, *rest)):
            draw_text(painter, look, line, self.base.x(), self.base.y() + index * CHOICE_LINE,
                      look.px("fs"), 400, "ui", "text")
        if shows_ring(self):
            ring = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            paint_ring(painter, ring, (5.0,) * 4, look.color("accent"))


def _box(painter, look, box, on, radius):
    """A check box or, round, a radio button's ground and edge; a check box's tick too."""
    paint_bordered(painter, box, radius, look.color("accent" if on else "field"),
                   look.color("accent" if on else "faint"))
    if on and radius < box.width() / 2:
        tick = snapped(painter, box.adjusted(1, 1, -1, -1))
        icons.paint(painter, tick, "check", look.color("onAccent"), stroke=2.2 * 12 / 20)


class RadioRow(Themed, QRadioButton):
    """A radio button of the boards and its words: a 14 px circle, filled with the accent
    round a dot while chosen. Placed as a CheckRow is."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.box = QRectF()
        self.base = QPointF()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def place(self, row, box, base):
        left, top = half_up(row.left()) - MARGIN, half_up(row.top()) - MARGIN
        width = half_up(row.right()) + MARGIN - left
        self.setGeometry(left, top, width, half_up(row.bottom()) + MARGIN - top)
        origin = QPointF(left, top)
        self.box, self.base = box.translated(-origin), base - origin
        self.update()

    def hitButton(self, pos):  # noqa: N802 (Qt's name)
        return self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN).contains(pos)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        _box(painter, look, self.box, on, self.box.width() / 2)
        if on:
            dot = self.box.adjusted(4, 4, -4, -4)
            painter.fillPath(rounded(snapped(painter, dot), (3.0,) * 4), look.color("onAccent"))
        draw_text(painter, look, self.text(), self.base.x(), self.base.y(), look.px("fs"), 400,
                  "ui", "text")
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()).adjusted(1, 1, -1, -1), (5.0,) * 4,
                       look.color("accent"))


class Words(Themed, QLabel):
    """Words of a dialog, muted, wrapped to its width in lines ``line`` px high, the first
    line's baseline where Chrome puts it, at the label's top. ``size`` is the font's token.
    With ``heading`` it is a section label, "THIS STUDY"."""

    def __init__(self, text, parent=None, *, size="fs", line=None, heading=False):
        super().__init__(text, parent)
        self.words = text
        self.size_token, self.line_height, self.heading = size, line, heading
        self.color = "muted"

    def line(self):
        return 14 if self.heading else self.line_height or self.look.line(self.size_token)

    def lines(self, width):
        """Its words as they wrap in ``width``."""
        if self.heading:
            return [self.words]
        look = self.look
        return wrap(self.words, width,
                    lambda text: advance(look, text, look.px(self.size_token)))

    def restyle(self):
        look = self.look
        if self.heading:
            self.setFont(look.label_font(600))
            self.setText(look.label_text(self.words))
        else:
            self.setFont(look.font(self.size_token))
        pal = self.palette()
        pal.setColor(self.foregroundRole(), look.color(self.color))
        self.setPalette(pal)

    def say(self, words, color="muted"):
        self.words, self.color = words, color
        self.setText(words)
        self.restyle()
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        line = self.line()
        color = self.palette().color(self.foregroundRole())
        if self.heading:
            font, text = look.painted_label(self.words)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(QPointF(0, look.baseline(0, line, "lblSize")), text)
            return
        for index, text in enumerate(self.lines(self.width())):
            baseline = look.baseline(index * line, line, self.size_token)
            font, k = font_of(look, look.px(self.size_token), 400, "ui")
            painter.save()
            painter.scale(1 / k, 1 / k)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(QPointF(0, baseline * k), text)
            painter.restore()

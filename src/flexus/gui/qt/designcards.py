"""The cards that the design data has over the 3D view, drawn to the S2 boards
(docs/design/mockups/DesignCode.dc.html, MemberDesign.dc.html and MemberDesignAisc.dc.html): the
card at the top left, in the place that a result's study card and the model's loads have there,
which says what the colours and the lines mean, and the chip on each half wave, with its length.

What they say is worked out in flexus.app.designview. Like the other cards over the view they are
painted opaque (overlays.Frosted), and a chip is made as the selected member's tag is
(diagramcards.SelectionTag), with a thicker stem, in the colour of its wave.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QPen

from ...app.designview import CHOSEN, LOOK
from .diagramcards import SelectionTag
from .look import rounded, snapped
from .overlays import Frosted
from .studycard import (CARD_LEFT, LINE_GAP, PAD_X, PAD_Y, TITLE_LINE, advance, baseline,
                        draw_text, font_of)

#: A line of the card: how high it is, and the gap to the next.
ROW_LINE, ROW_GAP = 16, 4
#: What a line begins with, and the gap after it: a bar for members drawn in a colour, (width,
#: height, radius), and for a half wave a piece of its line, (width, height), which runs from
#: WAVE_ENDS to WAVE_ENDS of it, WAVE_WIDTH thick, with the dashes of a dashed one.
BAR, WAVE, SWATCH_GAP = (22, 5, 2), (26, 8), 8
WAVE_ENDS, WAVE_WIDTH, WAVE_DASHES = (1, 25), 2.5, (6, 3.5)
#: The gap before a count, at the right of the card, and its weight and font.
COUNT_GAP, COUNT_FONT = 28, (500, "mono")
#: The font of the title: its size, weight and role.
TITLE_FONT = 13, 600, "head"
#: The look's colours for the lines' tones, and what is written on them.
TONES = {CHOSEN: ("accent", "onAccent"), LOOK: ("warning", "onWarning")}


class DesignCard(Frosted):
    """The card over the view while it shows the design data: its title, and a line for each
    flexus.app.designview.Key. ``say`` gives it what to say, ``fit`` lays it out to the view's
    width, and it shows once the view is drawn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.title, self.keys = "", ()
        self.members = None  # the QColor that members are drawn in when nothing is to say of them
        self.lines = []      # each line's text, as there is room for it
        self.limit = 10_000
        self.hide()

    def say(self, design, members):
        """Say ``design``, a flexus.app.designview.DesignView, of a model whose members are drawn in
        ``members``, a QColor, where they aren't in another colour for what is said of them."""
        self.title, self.keys, self.members = design.title, design.keys, members
        self.setAccessibleName(self.title)
        self.setAccessibleDescription(". ".join(
            key.text if key.count is None else f"{key.text}: {key.count}" for key in self.keys))
        self.fit(self.limit)

    # ---- laying it out --------------------------------------------------------------------
    @staticmethod
    def _text_left(key):
        """How far into the card's lines the text of ``key`` starts, after its swatch."""
        return (WAVE if key.count is None else BAR)[0] + SWATCH_GAP

    def _count_width(self, key):
        """How wide the count of ``key`` is, with the gap before it: 0 if it has none."""
        if key.count is None:
            return 0.0
        return COUNT_GAP + advance(self.look, str(key.count), self.look.px("fsSm"), *COUNT_FONT)

    def fit(self, limit):
        """Lay the card out within ``limit`` px of width, and give it its size. A line there is no
        room for is cut short with an ellipsis, and the card's tip then says them all."""
        self.limit = limit
        look, size = self.look, self.look.px("fsSm")
        room = max(limit - 2 - 2 * PAD_X, 0)
        widths, self.lines = [min(advance(look, self.title, *TITLE_FONT), room)], []
        for key in self.keys:
            beside = self._text_left(key) + self._count_width(key)
            words = advance(look, key.text, size, 400)
            text = key.text
            if beside + words > room:
                font, k = font_of(look, size, 400)
                text = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight,
                                                      max(room - beside, 0) * k)
                words = max(room - beside, 0)
            self.lines.append(text)
            widths.append(beside + words)
        cut = self.lines != [key.text for key in self.keys]
        self.setToolTip("\n".join(key.text for key in self.keys) if cut else "")
        # Its right edge falls on the device px Chrome puts it on: halves up, from the left.
        right = math.floor(CARD_LEFT + max(widths) + 2 * PAD_X + 2 + 0.5)
        self.resize(right - CARD_LEFT, self._line_top(len(self.keys)) - ROW_GAP + PAD_Y + 1)
        self.update()

    @staticmethod
    def _line_top(place):
        """Where the line numbered ``place`` from 0 starts, in px from the card's top."""
        return 1 + PAD_Y + TITLE_LINE + LINE_GAP + place * (ROW_LINE + ROW_GAP)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.size()

    def restyle(self):
        self.fit(self.limit)

    # ---- painting it ----------------------------------------------------------------------
    def tone(self, key):
        """The QColor of the swatch of ``key``."""
        if key.tone in TONES:
            return self.look.color(TONES[key.tone][0])
        return self.look.color("faint") if self.members is None else self.members

    def paintEvent(self, _event):  # noqa: N802
        look, small = self.look, self.look.px("fsSm")
        painter = QPainter(self)
        self.paint_card(painter)
        size, _, role = TITLE_FONT
        left, right = 1 + PAD_X, self.width() - 1 - PAD_X
        draw_text(painter, look, self.title, left,
                  baseline(look, 1 + PAD_Y, TITLE_LINE, size, role), *TITLE_FONT, "text")
        for place, (key, text) in enumerate(zip(self.keys, self.lines, strict=True)):
            top = self._line_top(place)
            if key.count is None:
                self._wave(painter, left, top + (ROW_LINE - WAVE[1]) / 2, key)
            else:
                width, height, radius = BAR
                box = QRectF(left, top + (ROW_LINE - height) / 2, width, height)
                painter.fillPath(rounded(snapped(painter, box), (radius,) * 4), self.tone(key))
                count = str(key.count)
                draw_text(painter, look, count,
                          right - advance(look, count, small, *COUNT_FONT),
                          baseline(look, top, ROW_LINE, small, "mono"), small, *COUNT_FONT, "text")
            draw_text(painter, look, text, left + self._text_left(key),
                      baseline(look, top, ROW_LINE, small), small, 400, "ui", "text")

    def _wave(self, painter, x, y, key):
        """Draw a piece of a half wave's line, whole or dashed, in the swatch at ``x``, ``y``."""
        pen = QPen(self.tone(key), WAVE_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        if key.dashed:
            pen.setDashPattern([length / WAVE_WIDTH for length in WAVE_DASHES])
        painter.save()
        painter.setPen(pen)
        middle = y + WAVE[1] / 2
        painter.drawLine(QPointF(x + WAVE_ENDS[0], middle), QPointF(x + WAVE_ENDS[1], middle))
        painter.restore()


class LengthChip(SelectionTag):
    """The chip on a half wave: how long it is, "Member 30 · 3.00 m" or "33.00 m sideways", on a
    stem from the wave's crest, in the wave's colour. ``show_length`` says what to write, and
    ``put`` where."""

    STEM_WIDTH = 2

    def show_length(self, text, tone):
        """Say ``text`` on a wave of ``tone``, one of flexus.app.designview's."""
        self.text, self.colours = text, TONES[tone]
        self.setAccessibleName(text)
        self.update()

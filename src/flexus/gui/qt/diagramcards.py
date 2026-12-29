"""The cards a force diagram has over the 3D view, drawn to the Diagrams mockup
(docs/design/mockups/Diagrams.dc.html): the diagram key, which stands where the colour legend
does for a result, and the labels of the largest peaks.

Like the legend, both are painted opaque (overlays.Frosted), the overlay colour laid over the
view's background, since Qt can't blend a widget over the interactive view. A peak's label is
its dot on the diagram's tip, a 1 px stem 26 px long and the chip at the stem's end with the
member, the value and the unit; the widget is clipped to just those (a mask), so what is
round them is the 3D view's.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget

from ...app import diagrams
from .agentwidgets import wrap
from .chrome import Themed
from .look import paint_bordered, rounded, rounded_region, rule, snapped
from .overlays import Backdrop, Frosted
from .studycard import advance, baseline, draw_text

#: The key's width and padding, its lines (the title, the unit, a sign's row, "Scale"), the gaps
#: (under the unit, between rows, above and below the rule, above the scale), and its
#: swatches and scale glyph: 22 by 12 and 14 by 26 px, as the mockup lays it out.
KEY_WIDTH, KEY_PAD = 156, 10
TITLE_LINE, UNIT_LINE, ROW_LINE, LABEL_LINE = 16, 14, 14, 14
UNIT_GAP, ROW_GAP, RULE_GAP, SCALE_GAP = 10, 8, 10, 6
SWATCH, GLYPH, ICON_GAP = (22, 12), (14, 26), 8
#: The swatch's fill and hatching as opaque as the diagram draws them, its stems' x, and its
#: outline's width.
SWATCH_FILL, SWATCH_HATCH, OUTLINE = 0.34, 0.55, 1.5
HATCHES = (5.0, 8.5, 12.0, 15.5, 19.0)
#: How far the title's subscript sits below its baseline, as a share of the title's size,
#: as Chrome sets one in these fonts.
SUBSCRIPT_DROP = 0.29
#: The labels' chip: its padding across, the line it holds, its border, the gap between its
#: three texts; the dot, with its ring; and the text sizes (member, value and unit).
CHIP_PAD, CHIP_LINE, CHIP_BORDER, CHIP_GAP = 8, 16, 1, 6
CHIP_PAD_Y, DOT, RING = 2, 10, 1.5
CHIP_SIZE = 11.5
#: The selected member's tag: its padding across and down (the chip's line is CHIP_LINE), its
#: text's weight, and how it is written, "B7 · Bottom chord".
TAG_PAD, TAG_PAD_Y, TAG_WEIGHT, TAG_SEPARATOR = 8, 2, 600, " · "


def stem_rect(anchor, chip, side, width=1):
    """The stem of a label whose point is ``anchor`` (a QPointF) and chip ``chip`` (a QRectF),
    which stands ``side`` of the point: a rectangle ``width`` px across, centred on the point as
    the mockups' are (left: -0.5px, or -1px for one 2 px across), reaching the chip."""
    ax, ay, half = anchor.x(), anchor.y(), width / 2
    if side == "up":
        return QRectF(ax - half, chip.bottom(), width, ay - chip.bottom())
    if side == "down":
        return QRectF(ax - half, ay, width, chip.top() - ay)
    if side == "left":
        return QRectF(chip.right(), ay - half, ax - chip.right(), width)
    return QRectF(ax, ay - half, chip.left() - ax, width)


def stem_mask(stem, scale=1.0):
    """The px a stem is shown in, in a widget on a display of ``scale`` device pixels to the px:
    for the length it has, the columns (or rows) that ``rule`` draws it on, which at a whole
    scale are the px that hold its device pixels. At any other scale a px holds a device pixel
    only to within a px, so the mask is wide enough to be sure of them; the rest of it is painted
    in the view's own colour."""
    whole = stem.toAlignedRect()
    across = stem.width() <= stem.height()
    low = stem.left() if across else stem.top()
    if scale == int(scale):
        start = math.floor(low * scale + 0.5)  # the first device pixel, then the last
        end = start + max(1, math.floor(stem_width(stem) * scale + 1e-6)) - 1
        first = start // int(scale)
        count = end // int(scale) - first + 1
    else:
        first = math.floor(low - 0.5)
        count = math.floor(low + stem_width(stem) + 0.5) - first + 1
    if across:
        return QRect(first, whole.top(), count, whole.height())
    return QRect(whole.left(), first, whole.width(), count)


def stem_width(stem):
    """How wide a stem is: its short side."""
    return min(stem.width(), stem.height())


class DiagramKey(Frosted):
    """The key of the force diagram shown: its name, unit, what positive and negative are,
    and the scale. ``show_diagram`` gives it what to say; pressing the scale asks for another
    (``scaleRequested``), which the tab answers with its menu."""

    scaleRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texts = None
        self.zero = False
        #: Whether the diagram is of results that are out of date: drawn greyed.
        self.stale = False
        self.hide()

    def set_stale(self, stale):
        """Draw the key greyed, for a diagram of results that are out of date, or as it was."""
        if stale != self.stale:
            self.stale = stale
            self.update()

    def show_diagram(self, diagram):
        """Say what ``diagram``, a flexus.app.diagrams.Diagram, shows, and show the key."""
        #: Whether the force is 0 on every member: the key then has nothing to scale.
        self.zero = not diagram.peak > 0
        self.texts = diagrams.key_texts(diagram.force, diagram.per_metre, self.zero,
                                        diagram.envelope)
        self.setAccessibleName(self.texts[6])
        self.setToolTip("Press the scale to change it")
        self.resize(self.sizeHint())
        self.show()
        self.update()

    def hide_key(self):
        self.hide()
        self.texts = None

    # ---- sizes ---------------------------------------------------------------------------
    def tops(self):
        """Where each part stands from the key's top, in px: the title, the unit, the two
        rows, the rule, "Scale" and the scale's row."""
        title = 1 + KEY_PAD
        unit = title + TITLE_LINE
        first = unit + UNIT_LINE + UNIT_GAP
        second = first + ROW_LINE + ROW_GAP
        line = second + ROW_LINE + RULE_GAP
        label = line + 1 + RULE_GAP
        scale = label + LABEL_LINE + SCALE_GAP
        return title, unit, first, second, line, label, scale

    def sizeHint(self):  # noqa: N802
        return QSize(KEY_WIDTH, self.tops()[-1] + GLYPH[1] + KEY_PAD + 1)

    def scale_rect(self):
        """The scale's row, which pressing asks for another scale."""
        top = self.tops()[-1]
        if self.zero:
            return QRect()  # nothing to press: the scale isn't shown
        return QRect(1 + KEY_PAD, top, KEY_WIDTH - 2 - 2 * KEY_PAD, GLYPH[1])

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.scale_rect().contains(
                event.position().toPoint()):
            self.scaleRequested.emit()
            event.accept()
        else:
            super().mousePressEvent(event)

    # ---- painting ------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        if self.texts is None:
            return
        look = self.look
        title, sub, unit, positive, negative, scale, _ = self.texts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_card(painter)
        left = 1 + KEY_PAD
        top_title, top_unit, first, second, line, label, top_scale = self.tops()
        base = baseline(look, top_title, TITLE_LINE, 12, "head")
        ink = "muted" if self.stale else "text"  # greyed, as the mockup's key is
        draw_text(painter, look, title, left, base, 12, 600, "head", ink)
        if sub:
            draw_text(painter, look, sub, left + advance(look, title, 12, 600, "head"),
                      base + SUBSCRIPT_DROP * 12, 9, 600, "head", ink)
        draw_text(painter, look, unit, left, baseline(look, top_unit, UNIT_LINE, 11), 11, 400,
                  "ui", "muted")
        if self.zero:  # that it is, muted, where the signs go, and no scale
            lines = wrap(positive, KEY_WIDTH - 2 - 2 * KEY_PAD,
                         lambda words: advance(look, words, 11, 400))
            for index, words in enumerate(lines):
                draw_text(painter, look, words, left,
                          baseline(look, first + index * ROW_LINE, ROW_LINE, 11), 11, 400, "ui",
                          "muted")
            return
        tail = "Stale" if self.stale else ""
        for top, word, token in ((first, positive, "diagPos" + tail),
                                 (second, negative, "diagNeg" + tail)):
            self._swatch(painter, QPointF(left, top + (ROW_LINE - SWATCH[1]) / 2),
                         look.color(token))
            draw_text(painter, look, word, left + SWATCH[0] + ICON_GAP,
                      baseline(look, top, ROW_LINE, 12), 12, 400, "ui", ink)
        rule(painter, QRectF(left, line, KEY_WIDTH - 2 - 2 * KEY_PAD, 1), look.color("border"))
        draw_text(painter, look, "Scale", left, baseline(look, label, LABEL_LINE, 11), 11, 400,
                  "ui", "muted")
        self._glyph(painter, QPointF(left, top_scale), look.color(ink))
        middle = top_scale + (GLYPH[1] - 14) / 2
        draw_text(painter, look, scale, left + GLYPH[0] + ICON_GAP,
                  baseline(look, middle, 14, 11.5, "mono"), 11.5, 400, "mono", ink)

    @staticmethod
    def _swatch(painter, at, color):
        """The swatch of a sign: a box 22 by 12, filled 34% in the colour, its outline 1.5 px,
        and five hatches across it at 55%."""
        painter.save()
        painter.translate(at)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = type(color)(color)
        fill.setAlphaF(SWATCH_FILL)
        painter.setBrush(fill)
        painter.setPen(QPen(color, OUTLINE))
        painter.drawRoundedRect(QRectF(0.75, 0.75, 20.5, 10.5), 1.0, 1.0)
        hatch = type(color)(color)
        hatch.setAlphaF(SWATCH_HATCH)
        painter.setPen(QPen(hatch, 1.0))
        for x in HATCHES:
            painter.drawLine(QPointF(x, 1.5), QPointF(x, 10.5))
        painter.restore()

    @staticmethod
    def _glyph(painter, at, color):
        """The scale's glyph: a bar 22 px long between two ticks, as a metre's length."""
        painter.save()
        painter.translate(at)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color, 1.25)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(3, 2), QPointF(11, 2))
        painter.drawLine(QPointF(3, 24), QPointF(11, 24))
        painter.drawLine(QPointF(7, 2), QPointF(7, 24))
        painter.restore()


class PeakLabel(Frosted):
    """The label of one peak, as the mockup draws it: a dot on the diagram's tip, a stem, and
    at its end a chip holding the member (muted), the value (mono, signed) and the unit
    (muted). Under an envelope the combination that gives the value is in the unit's place, as
    the Envelope mockup draws it, "· ULS-3", and the selected member's has no member. ``show_peak``
    gives it what to say, and ``put`` where, as ``diagrams.place`` chose."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texts = ("", "", "")  # the member, or "", the value, and the unit or combination
        self.by = ""  # the combination, if the last is that
        self.positive = True
        #: Whether the peak is of results that are out of date: its dot greyed, its value muted.
        self.stale = False
        self.side = "up"
        self._chip = QRectF()
        self._anchor = QPointF()
        self.hide()

    def set_stale(self, stale):
        """Draw the label greyed, for a peak of results that are out of date, or as it was."""
        if stale != self.stale:
            self.stale = stale
            self.update()

    def show_peak(self, member, value, unit, by="", named=True):
        """Say that member ``member``'s largest value is ``value``, in ``unit``, a diagram's: that
        the combination ``by`` gives, if it is an envelope's. The member's number is left out
        unless ``named``, as it is while that member's tag says it."""
        self.texts = (str(member) if named else "", diagrams.signed(value),
                      f"· {by}" if by else unit)
        self.by = by
        self.positive = value >= 0
        self.setAccessibleName(f"Peak: member {member}, {self.texts[1]} {unit}"
                               + (f", {by}" if by else ""))

    def _pieces(self):
        """The chip's texts, less the member's where it isn't named, each with its size, weight,
        font and colour."""
        member, value, tail = self.texts
        pieces = [(member, CHIP_SIZE, 500, "ui", "muted"),
                  (value, CHIP_SIZE, 600, "mono", "muted" if self.stale else "text"),
                  (tail, CHIP_SIZE if self.by else self.look.px("fsSm"), 500, "ui", "muted")]
        return pieces if member else pieces[1:]

    def chip_size(self):
        """The chip's (width, height), in px: its texts, their gaps, padding and border."""
        widths = [advance(self.look, text, size, weight, font)
                  for text, size, weight, font, _ in self._pieces()]
        width = sum(widths) + (len(widths) - 1) * CHIP_GAP + 2 * (CHIP_PAD + CHIP_BORDER)
        return math.ceil(width * 100 - 1e-6) / 100, CHIP_LINE + 2 * (CHIP_PAD_Y + CHIP_BORDER)

    def put(self, anchor, side, chip):
        """Stand on the view at ``anchor``, (x, y) of the dot's middle in the tab's px, with the
        stem running ``side`` ("up", "down", "left" or "right") to the chip, ``chip`` being its
        (x, y, w, h)."""
        self.side = side
        x, y, w, h = chip
        ax, ay = anchor
        left, top = min(x, ax - DOT / 2), min(y, ay - DOT / 2)
        right, bottom = max(x + w, ax + DOT / 2), max(y + h, ay + DOT / 2)
        box = QRect(math.floor(left), math.floor(top), math.ceil(right) - math.floor(left),
                    math.ceil(bottom) - math.floor(top))
        self.setGeometry(box)
        self._chip = QRectF(x - box.x(), y - box.y(), w, h)
        self._anchor = QPointF(ax - box.x(), ay - box.y())
        self.setMask(self._mask())
        self.update()

    def _stem(self):
        """The stem's rectangle in the widget, which the mockup puts at -0.5 px about the dot's
        middle: 1 px wide, from the dot's middle to the chip."""
        return stem_rect(self._anchor, self._chip, self.side)

    def _mask(self):
        """What is the label's: the chip, rounded as the look rounds a small thing, the stem
        and the dot."""
        radius = self.look.px("rSm")
        region = rounded_region(self._chip.toAlignedRect(), radius)
        region += QRegion(stem_mask(self._stem(), self.devicePixelRatioF()))
        dot = QRect(round(self._anchor.x() - DOT / 2), round(self._anchor.y() - DOT / 2),
                    DOT, DOT)
        return region + rounded_region(dot, DOT / 2)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The view's own colour first: the mask leaves a stem a whole px of the view's, which at
        # a display scale of 125 or 150 % is more than the one device pixel the stem is.
        self.paint_backdrop(painter)
        # The chip: the card's own border and corners, then its texts.
        box = self._chip
        radius = look.px("rSm")
        paint_bordered(painter, box, radius, self.fill_color(), look.color("ovBorder"), 1.0)
        x, top = box.x() + CHIP_BORDER + CHIP_PAD, box.y() + CHIP_BORDER + CHIP_PAD_Y
        for text, size, weight, font, colour in self._pieces():
            draw_text(painter, look, text, x, baseline(look, top, CHIP_LINE, size, font), size,
                      weight, font, colour)
            x += advance(look, text, size, weight, font) + CHIP_GAP
        rule(painter, self._stem(), look.color("faint"))
        # The dot: its ring in the panel's colour, 1.5 px, round the diagram's colour.
        dot = QRectF(self._anchor.x() - DOT / 2, self._anchor.y() - DOT / 2, DOT, DOT)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.color("panel"))
        painter.drawEllipse(dot)
        painter.setBrush(look.color(("diagPos" if self.positive else "diagNeg")
                                    + ("Stale" if self.stale else "")))
        painter.drawEllipse(dot.adjusted(RING, RING, -RING, -RING))

    def fill_color(self):
        """The chip's colour, opaque: the overlay's over the view's background where it is."""
        from .overlays import blend

        top, bottom, height, at = self.backdrop or (self.look.solid("vpBg"),) * 2 + (1, 0)
        share = min(max((at + self.height() / 2) / max(height, 1), 0.0), 1.0)
        under = type(top).fromRgbF(*[(1 - share) * a + share * b for a, b in zip(
            top.getRgbF()[:3], bottom.getRgbF()[:3], strict=True)])
        return blend(self.look.color("ovBg"), under)


class SelectionTag(Backdrop, Themed, QWidget):
    """The tag of the selected member, as the Main and Diagrams mockups draw it over the member's
    middle: a chip in the accent colour, "B7 · Bottom chord" in the colour on it, standing at the
    end of an accent stem STEM px up from the middle (down where there is no room above).
    ``show_member`` says what to write; ``put`` where."""

    #: How wide its stem is, in px.
    STEM_WIDTH = 1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        #: The look's colours that the tag is, and is written in.
        self.colours = "accent", "onAccent"
        self.side = "up"
        self._chip = QRectF()
        self._anchor = QPointF()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    @staticmethod
    def words(member, description=""):
        """What the tag says of ``member``: its number, then its description if it has one."""
        return f"{member}{TAG_SEPARATOR}{description}" if description else str(member)

    def show_member(self, member, description=""):
        """Say that the member selected is ``member``, which ``description`` describes."""
        self.text = self.words(member, description)
        self.setAccessibleName(f"Selected member {self.text}")

    def tag_size(self):
        """The chip's (width, height) in px: its text and its padding."""
        width = advance(self.look, self.text, CHIP_SIZE, TAG_WEIGHT) + 2 * TAG_PAD
        return math.ceil(width * 100 - 1e-6) / 100, CHIP_LINE + 2 * TAG_PAD_Y

    def put(self, anchor, side, chip):
        """Stand on the view with the member's middle at ``anchor`` (x, y, in the tab's px),
        the chip ``chip`` (x, y, w, h) and the stem running ``side`` ("up" or "down") to it."""
        self.side = side
        x, y, w, h = chip
        ax, ay = anchor
        left, top = min(x, ax - 1), min(y, ay)
        right, bottom = max(x + w, ax + 1), max(y + h, ay)
        box = QRect(math.floor(left), math.floor(top), math.ceil(right) - math.floor(left),
                    math.ceil(bottom) - math.floor(top))
        self.setGeometry(box)
        self._chip = QRectF(x - box.x(), y - box.y(), w, h)
        self._anchor = QPointF(ax - box.x(), ay - box.y())
        edges = [math.floor(v + 0.5) for v in (self._chip.left(), self._chip.top(),
                                               self._chip.right(), self._chip.bottom())]
        chip = QRect(QPoint(edges[0], edges[1]), QPoint(edges[2] - 1, edges[3] - 1))  # Chrome's
        self.setMask(rounded_region(chip, self.look.px("rSm")) + QRegion(
            stem_mask(self._stem(), self.devicePixelRatioF())))
        self.update()

    def _stem(self):
        return stem_rect(self._anchor, self._chip, self.side, self.STEM_WIDTH)

    def paintEvent(self, _event):  # noqa: N802
        look, (ground, ink) = self.look, self.colours
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The view's own colour first, as the peak labels' (the mask leaves a stem a whole px of
        # it), then the chip, as Chrome snaps it, and its text, and the stem.
        self.paint_backdrop(painter)
        path = rounded(snapped(painter, self._chip), (look.px("rSm"),) * 4)
        painter.fillPath(path, look.color(ground))
        base = baseline(look, self._chip.y() + TAG_PAD_Y, CHIP_LINE, CHIP_SIZE)
        draw_text(painter, look, self.text, self._chip.x() + TAG_PAD, base, CHIP_SIZE, TAG_WEIGHT,
                  "ui", ink)
        rule(painter, self._stem(), look.color(ground))

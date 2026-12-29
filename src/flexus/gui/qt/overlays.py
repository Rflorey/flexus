"""The cards over the 3D view, drawn to the mockups: the colour legend of a result (with the
Normal stress's Tension and Compression at its ends, as the SolidStress mockup draws it) and the
viewport's tools (Front, Top, Right, Isometric, Zoom to fit, the Lines | Solid control of the
Solid mockup, Show or hide items, Capture viewport image), and what the study card
(studycard.py) and the view cube (viewcube.py) stand on and are painted over: Backdrop and
Frosted.

The mockups draw them frosted: the look's overlay colour, translucent (ovBg), over a blurred
copy of what lies under them. Qt can't blend a widget over the interactive view, which VTK
draws in a window of its own, so each card is painted opaque: the overlay colour laid over
the view's background where the card stands, which is what the frosting shows over the plain
background that the mockups' cards mostly stand on. A card has no shadow for the same
reason. The card's own widgets are the tab's to place (views.ViewTab); the interactive view
is the one case that needs them as windows of their own (WA_NativeWindow), to stand over
VTK's.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...app import stale
from ...app import views as rules
from .. import palette
from .chrome import (GhostButton, Segmented, Themed, draw_text, laid_out_width, paint_ring,
                     shows_ring)
from .look import layout_units, paint_bordered, rounded, rule, snapped, unhinted

#: Where the legend stands in the view, in px from its top and from its right, as the
#: mockups' (top: 96px; right: 12px), and the tools' from the view's foot (bottom: 12px).
LEGEND_TOP, EDGE, TOOLS_BOTTOM = 96, 12, 12
#: The legend's inside, as the mockups lay it out: the room round it and its least width,
#: the bar's width and height, the gap after the bar, the tick marks' length and the gap
#: after each, and the lines of the title, the unit and the marks, all in px.
LEGEND_PAD, LEGEND_MIN_WIDTH = 10, 100
BAR_WIDTH, BAR_HEIGHT, BAR_GAP = 12, 150, 6
TICK, TICK_GAP = 4, 4
TITLE_LINE, UNIT_LINE, UNIT_GAP, MARK_LINE = 16, 14, 10, 12
#: The tools' buttons: 28 px, the room round them 4 px, 2 px apart, ruled off by a 1 px rule
#: 18 px high with 4 px beside it, and their icons 18 px.
TOOL, TOOL_PAD, TOOL_GAP, TOOL_RULE, TOOL_ICON = 28, 4, 2, 18, 18
#: The legend of a result with words at the ends of its bar, as the SolidStress mockup's
#: Normal stress: 112 px wide, 8 px under the unit, each word's line 14 px with 8 px between it
#: and the bar, and 7 px after each tick mark.
ENDS_WIDTH, ENDS_GAP, END_LINE, ENDS_TICK_GAP = 112, 8, 14, 7
#: The colour scale's stops, as many as the mockups' gradients have.
STOPS = 9
#: What the tools are called, for the pointer and for a screen reader, with the icon of each.
TOOLS = (("fit", "Zoom to fit", "fit"), ("iso", "Isometric view", "cube"),
         ("Front", "Front view", "viewFront"), ("Top", "Top view", "viewTop"),
         ("Side", "Right view", "viewSide"))
ITEMS_TIP, CAPTURE_TIP = "Show or hide items", "Capture viewport image"
#: The Lines | Solid control, as the Solid mockup draws it: its choices, its name for a screen
#: reader, its tip and its height.
LINES, SOLID = "Lines", "Solid"
MEMBERS_AS, SOLID_TIP = "Draw members as", "Draw members as solids (Ctrl+L)"
CHOICE_HEIGHT = 30
#: A control like it on any card: its text 12.5 px on 16 px lines, with 10 px of room either
#: side of the words, each choice at least 44 px wide, 2 px apart and 3 px in from the edge.
CHOICE_TEXT, CHOICE_LINE, CHOICE_PAD, CHOICE_MIN, CHOICE_GAP, CHOICE_EDGE = 12.5, 16, 10, 44, 2, 3


def blend(over, under):
    """The colour of ``over``, a translucent QColor, laid on ``under``, an opaque one."""
    alpha = over.alphaF()
    pairs = zip(over.getRgbF()[:3], under.getRgbF()[:3], strict=True)
    mix = [alpha * a + (1 - alpha) * b for a, b in pairs]
    return QColor.fromRgbF(*mix)


def scale_colors(scale, count=STOPS):
    """``count`` colours of ``scale``, (colour map, low, high), the 3D view's colour scale,
    from its low end to its high end, as QColors: what the legend's bar is painted in. A
    fourth part, a colour "#rrggbb", greys the colours on it, as for results that are out of
    date (flexus.app.stale)."""
    cmap, low, high, *ground = scale
    try:
        import matplotlib  # here, as loading it takes a moment the window needn't wait for

        rgb = matplotlib.colormaps[cmap](np.linspace(low, high, count))[:, :3]
    except ImportError:  # installed but won't load: the 3D view draws the Tk app's ramp too
        stops = np.array([QColor(step).getRgbF()[:3] for step in palette.RAMP])
        along, knots = np.linspace(0.0, 1.0, count), np.linspace(0.0, 1.0, len(stops))
        rgb = np.column_stack([np.interp(along, knots, stops[:, j]) for j in range(3)])
    if ground:
        rgb = stale.grey_scale(tuple(tuple(float(c) for c in colour) for colour in rgb),
                               ground[0])
    return [QColor.fromRgbF(*map(float, colour)) for colour in rgb]


def legend_parts(sequence):
    """What a result's legend says, from its viz.FrameSequence: (heading, unit), the
    quantity's name and what it is in, such as ("Stress", "MPa") of "Stress (MPa)", or
    ("Relative", "movement") of "Relative movement": the last word under the rest, as the
    colour bar's heading in VTK says it."""
    quantity = sequence.quantity
    if quantity.endswith(")") and " (" in quantity:
        head, _, unit = quantity[:-1].rpartition(" (")
        return head, unit
    head, _, tail = quantity.rpartition(" ")
    return (head, tail) if head else (tail, "")


def legend_name(sequence):
    """The legend as a screen reader names it: "Colour legend: Stress (MPa), 0 to 120", or
    with words at its ends, as the SolidStress mockup names its own, "Colour legend: normal
    stress, −150 to +150 MPa; tension positive, compression negative"."""
    low, high = sequence.value_range
    if not sequence.ends:
        return f"Colour legend: {sequence.quantity}, {low:g} to {high:g}"
    heading, unit = legend_parts(sequence)
    low_text, high_text = mark_texts([low, high], signed=True)
    top, foot = (end.lower() for end in sequence.ends)
    return (f"Colour legend: {heading.lower()}, {low_text} to {high_text} {unit}; "
            f"{top} positive, {foot} negative")


def mark_texts(values, signed=False):
    """The marks on the bar, ``values``, written alike: with as many decimals as the one
    that needs most, so 0, 0.25 and 1 read 0.00, 0.25 and 1.00, as the mockups' do. Values
    too large or small for decimals are written as %g does. ``signed`` writes a + before a
    value above 0 and a minus sign before one below, as the SolidStress mockup's ±150 does."""
    texts = [f"{value:g}" for value in values]
    if not any("e" in text for text in texts):
        decimals = max((len(text.partition(".")[2]) for text in texts), default=0)
        texts = [f"{value:.{decimals}f}" for value in values]
    if signed:
        texts = [("+" + text if value > 0 else text) for value, text in zip(values, texts,
                                                                             strict=True)]
    return [text.replace("-", "\u2212") if signed else text for text in texts]


def diverging_marks(limit):
    """The values marked on a bar symmetric about 0 from -``limit`` to ``limit``: its ends,
    their halves and 0, top first, as the SolidStress mockup's +150, +75, 0, -75, -150."""
    return [limit, limit / 2, 0.0, -limit / 2, -limit]


class Backdrop:
    """What a widget over the view is painted on: the view's background, which Qt can't show
    through a card that stands over VTK's own window. ``backdrop`` says what lies under it,
    (the background's colour at the view's top, at its foot, the view's height, and the
    widget's own top in it), which the tab gives as it places the widget."""

    backdrop = None

    def set_backdrop(self, top, bottom, height, at):
        """Say what the widget stands on: the view's colours at its top and foot, the view's
        height, and where the widget's top is in the view, in px."""
        self.backdrop = (top, bottom, height, at)
        self.update()

    def backdrop_gradient(self, over=None):
        """The view's background where the widget stands, as a QLinearGradient from the
        widget's top to its foot, with ``over``, a translucent QColor, laid over it if given."""
        top, bottom, height, at = self.backdrop or (self.look.solid("vpBg"),) * 2 + (1, 0)
        height = max(height, 1)

        def under(y):
            share = min(max(y / height, 0.0), 1.0)
            colour = QColor.fromRgbF(*[(1 - share) * a + share * b
                                       for a, b in zip(top.getRgbF()[:3], bottom.getRgbF()[:3],
                                                       strict=True)])
            return colour if over is None else blend(over, colour)

        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, under(at))
        gradient.setColorAt(1.0, under(at + self.height()))
        return gradient

    def paint_backdrop(self, painter):
        """Fill every pixel of the widget with what it stands on, the view's background,
        unsmoothed and a px past its edges, so that none is left part painted. A window of
        the widget's own over VTK's, as over the interactive view, shows black wherever it
        leaves a pixel unpainted or part painted: outside a card's rounded corners, and at its
        edges at a display scale of 125 or 150 %, where its window of whole device pixels
        starts or ends inside one of the widget's."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.fillRect(self.rect().adjusted(-1, -1, 1, 1), self.backdrop_gradient())
        painter.restore()


class Frosted(Backdrop, Themed, QWidget):
    """A card over the view: the overlay colour laid over the view's background, ruled 1 px
    in the overlay's border colour, its corners the look's."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def fill(self):
        """The card's colour: the overlay's over a gradient from the view's colour at the
        card's top to its colour at the card's foot, as a QLinearGradient."""
        return self.backdrop_gradient(self.look.color("ovBg"))

    def paint_card(self, painter):
        """Paint the card's fill, border and corners over the whole widget; the box inside
        its border is returned."""
        look = self.look
        if self.testAttribute(Qt.WidgetAttribute.WA_NativeWindow):
            # Over the interactive view, the corners outside the card's curve are the
            # card's window's too: the view's background, or they would be black.
            self.paint_backdrop(painter)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = look.px("r")
        # The fill first, then the border over it: paint_bordered takes a QColor for a fill,
        # not the gradient.
        path = QPainterPath()
        path.addRoundedRect(snapped(painter, QRectF(self.rect())), radius, radius)
        painter.fillPath(path, self.fill())
        return paint_bordered(painter, QRectF(self.rect()), radius, None, look.color("ovBorder"),
                              1.0)


class Legend(Frosted):
    """The colour legend over a result: its name and unit, and a bar of the colour scale
    with its marks, as the mockups' legend is laid out. ``say`` gives it what to say and
    ``show_sequence`` shows it too; it has nothing to say, and so hides, where no value has a
    colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scale = ("viridis", 0.0, 1.0)
        self.heading = self.unit = ""
        self.marks = []     # (share from the top, text) for each mark on the bar
        self.range = (0.0, 1.0)
        self.ends = ()      # (top, foot): what it says at the ends of the bar, if anything
        self.own_scale = None  # the result's own colour scale, as the normal stress's
        self.hide()

    def set_scale(self, scale):
        """Paint the bar in the colour scale ``scale``, (colour map, low, high), and for results
        that are out of date a fourth part, the ground to grey it on."""
        self.scale = tuple(scale)
        self.update()

    def scale_shown(self):
        """The colour scale the bar is painted in: the result's own where it has one, greyed
        as the look's is while the results are out of date, else the look's."""
        if self.own_scale is None:
            return self.scale
        return (*self.own_scale, *self.scale[3:])

    def show_sequence(self, sequence):
        """Show the legend, saying what ``sequence`` colours the members by, or hide it where
        there is nothing to say."""
        self.say(sequence)
        self.setVisible(bool(self.heading))

    def say(self, sequence):
        """Say what ``sequence``, a viz.FrameSequence, colours the members by, whether the legend
        shows yet or not: it has its size from then on. It hides where there is nothing to say:
        no value of it has a colour. A result with words for the ends of its bar (its ``ends``),
        as the normal stress has, says them over and under it, its marks signed, at its ends,
        their halves and 0 where it is symmetric about 0, as the SolidStress mockup's legend
        does."""
        values = sequence.values
        if values is None or not np.isfinite(values).any():
            self.hide_legend()
            return
        low, high = sequence.value_range
        self.heading, self.unit = legend_parts(sequence)
        self.range = (low, high)
        self.ends = tuple(sequence.ends)
        self.own_scale = None if sequence.scale is None else tuple(sequence.scale)
        span = high - low
        if self.ends:
            values = diverging_marks(high) if low == -high else rules.ticks(low, high, 5)
            texts = mark_texts(values, signed=True)
        else:
            values = rules.ticks(low, high, 5)
            texts = mark_texts(values)
        self.marks = [((high - value) / span if span > 0 else 0.0, text)
                      for value, text in zip(values, texts, strict=True)]
        self.setAccessibleName(legend_name(sequence))
        self.setAccessibleDescription("")
        self.adjustSize()
        self.update()

    def hide_legend(self):
        self.hide()
        self.heading = self.unit = ""
        self.ends, self.own_scale = (), None

    # ---- sizes ---------------------------------------------------------------------------
    def _fonts(self):
        look = self.look
        # Unhinted, whose advances are Chrome's: hinted at 12 px, Midnight's Space Grotesk
        # comes out 7 % wider than the mockup's.
        return (unhinted(look.font(12, 600, "head")), unhinted(look.font(11, 400)),
                unhinted(look.font(11, 400, "mono")))

    def _mark_width(self):
        """The widest mark's text, in px."""
        _, _, mono = self._fonts()
        from .chrome import text_width

        return max((text_width(mono, text) for _, text in self.marks), default=0.0)

    def _tick_gap(self):
        return ENDS_TICK_GAP if self.ends else TICK_GAP

    def content_width(self):
        """Width of what is inside the border and padding: the bar and the marks beside it,
        or the heading if that is wider, or a word at an end of the bar; the card is 100 px at
        the least, or 112 with words at its ends."""
        from .chrome import text_width

        head, unit, _ = self._fonts()
        bar = BAR_WIDTH + BAR_GAP + TICK + self._tick_gap() + self._mark_width()
        return max(bar, text_width(head, self.heading), text_width(unit, self.unit),
                   *(text_width(unit, end) for end in self.ends))

    def _bar_top(self):
        """Where the bar starts, from the card's inside top: under the unit, and the word at its
        top if it has one."""
        if self.ends:
            return TITLE_LINE + UNIT_LINE + ENDS_GAP + END_LINE + ENDS_GAP
        return TITLE_LINE + UNIT_LINE + UNIT_GAP

    def sizeHint(self):  # noqa: N802 (Qt's name)
        least = ENDS_WIDTH if self.ends else LEGEND_MIN_WIDTH
        width = max(least, math.ceil(self.content_width()) + 2 * LEGEND_PAD + 2)
        height = 2 + 2 * LEGEND_PAD + self._bar_top() + BAR_HEIGHT + (
            ENDS_GAP + END_LINE if self.ends else 0)
        return QSize(width, height)

    # ---- painting ------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_card(painter)
        head, small, mono = self._fonts()
        left, top = 1 + LEGEND_PAD, 1 + LEGEND_PAD
        painter.setFont(head)
        painter.setPen(look.color("muted" if len(self.scale) > 3 else "text"))  # greyed if stale
        painter.drawText(QPointF(left, look.baseline(top, TITLE_LINE, 12, "head")), self.heading)
        painter.setFont(small)
        painter.setPen(look.color("muted"))
        painter.drawText(QPointF(left, look.baseline(top + TITLE_LINE, UNIT_LINE, 11)), self.unit)
        bar_top = top + self._bar_top()
        if self.ends:  # the words at the bar's ends, in the text's colour, greyed if stale
            painter.setPen(look.color("muted" if len(self.scale) > 3 else "text"))
            for at, word in ((bar_top - ENDS_GAP - END_LINE, self.ends[0]),
                             (bar_top + BAR_HEIGHT + ENDS_GAP, self.ends[1])):
                painter.drawText(QPointF(left, look.baseline(at, END_LINE, 11)), word)
        bar = QRectF(left, bar_top, BAR_WIDTH, BAR_HEIGHT)
        self._paint_bar(painter, bar)
        painter.setFont(mono)
        gap = self._tick_gap()
        for share, text in self.marks:
            y = bar_top + share * BAR_HEIGHT
            x = left + BAR_WIDTH + BAR_GAP
            rule(painter, QRectF(x, math.floor(y), TICK, 1), look.color("faint"))
            painter.setPen(look.color("muted"))
            painter.drawText(QPointF(x + TICK + gap, look.baseline(y - MARK_LINE / 2,
                                                                   MARK_LINE, 11, "mono")),
                             text)
        # Where the bar's colours load matplotlib, exceptions that it leaves behind hold this call
        # until they are collected, when the card may be gone: its painter must have ended by then.
        painter.end()

    def _paint_bar(self, painter, bar):
        """The colour scale, low at the foot, in a box rounded as the look rounds small
        things."""
        gradient = QLinearGradient(bar.bottomLeft(), bar.topLeft())
        for index, colour in enumerate(scale_colors(self.scale_shown())):
            gradient.setColorAt(index / (STOPS - 1), colour)
        path = QPainterPath()
        radius = self.look.px("rSm")
        path.addRoundedRect(bar, radius, radius)
        painter.fillPath(path, gradient)


class CardChoice(Segmented):
    """A segmented control on a card over the view, called ``name``, as the mockups draw one: its
    words 12.5 px, 500 or 600 for the choice, which stands on the soft accent, and each choice as
    wide as its words. A click or Left and Right choose (``chosen`` says which)."""

    def __init__(self, name, choices, parent=None):
        super().__init__(choices, parent)
        self.setAccessibleName(name)
        self.set_value(self.value)

    def _font(self, weight):
        return unhinted(self.look.font(CHOICE_TEXT, weight))

    def set_value(self, value):
        super().set_value(value)
        self.restyle()

    def _widths(self):
        """How wide Chrome makes each choice: its words with their room."""
        return [max(CHOICE_MIN, laid_out_width(self._font(600 if choice == self.value else 500),
                                               choice, CHOICE_TEXT) + 2 * CHOICE_PAD)
                for choice in self.choices]

    def natural(self):
        """How wide the control is, in px, to the fraction: what Chrome lays its row out with."""
        return sum(self._widths()) + CHOICE_GAP * (len(self.choices) - 1) + 2 * CHOICE_EDGE

    def restyle(self):
        self.setFixedWidth(round(self.natural()))

    def segment(self, index):
        widths = self._widths()
        return QRectF(CHOICE_EDGE + sum(widths[:index]) + CHOICE_GAP * index, CHOICE_EDGE,
                      widths[index], self.height() - 2 * CHOICE_EDGE)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = look.px("rBtn")
        paint_bordered(painter, QRectF(self.rect()), radius, look.color("field"),
                       look.color("border"))
        painter.setPen(look.color("text"))
        for index, choice in enumerate(self.choices):
            box = self.segment(index)
            on = choice == self.value
            if on:
                painter.fillPath(rounded(snapped(painter, box), (radius,) * 4),
                                 look.color("accentSoft"))
            font = self._font(600 if on else 500)
            width = laid_out_width(font, choice, CHOICE_TEXT)
            top = box.top() + layout_units((box.height() - CHOICE_LINE) / 2)
            painter.setPen(look.color("text"))
            draw_text(painter, QPointF(box.center().x() - width / 2,
                                       look.baseline(top, CHOICE_LINE, CHOICE_TEXT)),
                      choice, font, CHOICE_TEXT)
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (radius,) * 4, look.color("accent"))


class MembersAs(CardChoice):
    """Lines | Solid, as the Solid mockup draws it among the viewport's tools: how the members
    are drawn. Each choice is as wide as the other, as Chrome lays the board's out, the two
    together as wide as their words with their room. Its tip says Ctrl+L, which the window's
    command has."""

    def __init__(self, parent=None):
        super().__init__(MEMBERS_AS, (LINES, SOLID), parent)
        self.setToolTip(SOLID_TIP)
        self.setFixedHeight(CHOICE_HEIGHT)

    def segment(self, index):
        return Segmented.segment(self, index)


class Tools(Frosted):
    """The viewport's tools, a bar of buttons at the foot of the view: Zoom to fit, the
    Isometric, Front, Top and Right views, a rule, Lines | Solid (MembersAs), a rule, Show or
    hide items and Capture viewport image. It says what is chosen (viewChosen with a view's
    name, or "fit"; membersChosen with Lines or Solid; itemsRequested; captureRequested); the
    tab acts on it."""

    viewChosen = Signal(str)
    membersChosen = Signal(str)
    itemsRequested = Signal()
    captureRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Viewport tools")
        row = QHBoxLayout(self)
        row.setContentsMargins(1 + TOOL_PAD, 1 + TOOL_PAD, 1 + TOOL_PAD, 1 + TOOL_PAD)
        row.setSpacing(TOOL_GAP)
        self.buttons = {}
        for key, tip, icon in TOOLS:
            self.buttons[key] = self._button(row, icon, tip)
            self.buttons[key].clicked.connect(lambda _checked=False, key=key:
                                              self.viewChosen.emit(key))
        self.divider = _Rule(self)
        row.addWidget(self.divider, 0, Qt.AlignmentFlag.AlignVCenter)
        self.members_as = MembersAs(self)
        self.members_as.chosen.connect(self.membersChosen)
        row.addWidget(self.members_as, 0, Qt.AlignmentFlag.AlignVCenter)
        self.divider2 = _Rule(self)
        row.addWidget(self.divider2, 0, Qt.AlignmentFlag.AlignVCenter)
        self.items = self._button(row, "eye", ITEMS_TIP)
        self.items.clicked.connect(lambda _checked=False: self.itemsRequested.emit())
        self.capture = self._button(row, "camera", CAPTURE_TIP)
        self.capture.clicked.connect(lambda _checked=False: self.captureRequested.emit())

    def _button(self, row, icon, tip):
        button = GhostButton(icon, tip, TOOL, TOOL_ICON, parent=self)
        row.addWidget(button)
        return button

    def sizeHint(self):  # noqa: N802
        return self.layout().sizeHint()

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        self.paint_card(painter)


class _Rule(Themed, QWidget):
    """The rule between the tools: 1 px wide, 18 px high, 4 px of room each side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(1 + 2 * 4, TOOL_RULE)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        rule(painter, QRectF(4, 0, 1, self.height()), self.look.color("border"))

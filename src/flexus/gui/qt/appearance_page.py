"""Settings ▸ Appearance, drawn to its mockup (docs/design/mockups/Settings.dc.html) in every
look: a card for each look, a small window of it with a picture of its 3D view; Match
Windows, with the looks it shows in light and dark mode; and the 3D view's colour scale for
results and its background. Each change shows at once, everywhere, as the page asks its
Appearance for it (flexus.gui.qt.appearance), and shows what that then holds (sync).

The mockup is a fixed board, so the page is laid out as Chrome lays the board out
(page_layout), to a 64th of a px: each part stands where Chrome paints it, the edges of its
box rounded to the whole px, and paints what it holds from where Chrome lays that out,
words on Chrome's baselines. The page paints its words and its rule; its controls paint
themselves: ThemeCard, Switch and SettingsList.

Each control is reached with Tab, the cards as one stop; the arrow keys, Home and End go
round the cards and Space checks one, Space turns the switch, and Up and Down change a
closed list. What has the focus shows the keyboard's ring while the keyboard is in use
(chrome.KeyboardUse); the lists show it with the accent round them, as the app's do.
"""

from __future__ import annotations

import functools
import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QBrush, QFontMetricsF, QImage, QPainter, QPainterPath, QPen,
                           QPolygonF, QTransform)
from PySide6.QtWidgets import QCheckBox, QComboBox, QRadioButton, QWidget

from .. import themes
from ..themes import Color, css
from . import icons
from .chrome import Themed, paint_ring, shows_ring
from .look import (fill_background, half_up, layout_units, paint_bordered, paint_layer, qcolor,
                   rounded, rule, snapped)
from .study import WheelGuard

# The page's words, as the mockup has them.
TITLE = "Appearance"
INTRO = "Choose how Flexus looks. Changes show straight away, and Cancel puts the old look back."
THEME = "Theme"
ALSO = "Also on the View tab"
MATCH = "Match Windows light and dark mode"
MATCH_NOTE = ("When this is on, Flexus changes look whenever Windows switches between light "
              "and dark.")
LIGHT, DARK = "Light", "Dark"
VIEW = "3D view"
SCALE, BACKGROUND = "Result colour scale", "Background"

#: Where the page's content is, in the dialog's client px: beside the nav, NAV px wide,
#: from LEFT to RIGHT and from TOP down, inside the main column's padding.
NAV, LEFT, RIGHT, TOP = 208, 236, 930, 24
#: The cards' columns and the gaps between them; the Light and Dark lists' width.
CARDS, CARD_GAP, PICKER = 4, 12, 150
#: How strongly the Light and Dark row shows while Match Windows is off, and a list in it
#: within that, as Chromium fades a disabled list: 0.385 in all.
ROW_FADED, LIST_FADED = 0.55, 0.7
#: The miniature's plot line, as the mockup draws it on a 100 by 20 grid.
CURVE = ((2, 18), (28, 13), (52, 8), (74, 5), (98, 3.5))


def page_layout(look, advance):
    """Where the mockup's CSS puts each part of the page in ``look``, as Chrome lays it out,
    in the dialog's client px: the boxes, QRectF, and where each of the page's words starts
    on its baseline, QPointF, by name; and "bottom", where its content ends, its padding
    below it. ``advance(text, size, weight)`` is how wide ``text`` is in the look's font
    of ``size`` (px or token) and ``weight``: Qt's, or a test's Chrome's."""
    line, small, ctrl = look.line("fs"), look.line("fsSm"), look.px("ctrlH")
    width = RIGHT - LEFT
    parts = {"heading": QPointF(LEFT, look.baseline(TOP, 26, 20, "head")),
             "intro": QPointF(LEFT, look.baseline(TOP + 32, 18))}
    # The Theme row: its label and note share a baseline, the note at the right.
    row = TOP + 32 + 18 + 20
    label, note = look.baseline(0, 14, "lblSize"), look.baseline(0, small, "fsSm")
    base = row + max(label, note)
    parts["theme"] = QPointF(LEFT, base)
    parts["note"] = QPointF(RIGHT - advance(ALSO, "fsSm", 400), base)
    high = max(base - label + 14, base - note + small) - row
    top = row + high + 10
    parts.update(_cards(look, top))
    # Match Windows, and its row of Light and Dark.
    match = top + parts["cards"].height() + 18
    parts["switch"] = QRectF(LEFT, match, 36, 20)
    parts["match"] = QPointF(LEFT + 48, look.baseline(match, 18))
    parts["match.note"] = QPointF(LEFT + 48, look.baseline(match + 20, 16, "fsSm"))
    pickers = match + 46
    words = look.baseline(pickers + layout_units((ctrl - line) / 2), line)
    x = LEFT + 48
    for name, text in (("light", LIGHT), ("dark", DARK)):
        parts[f"{name}.label"] = QPointF(x, words)
        parts[name] = QRectF(x + advance(text, "fs", 400) + 8, pickers, PICKER, ctrl)
        x = parts[name].right() + 20
    # The rule, and the 3D view's two lists, each under its caption.
    ruled = pickers + ctrl + 20
    parts["rule"] = QRectF(LEFT, ruled, width, 1)
    parts["view"] = QPointF(LEFT, look.baseline(ruled + 21, 14, "lblSize"))
    grid, column = ruled + 21 + 14 + 10, (width - 20) / 2
    for name, x in (("scale", LEFT), ("background", LEFT + column + 20)):
        parts[f"{name}.caption"] = QPointF(x, look.baseline(grid, 18))
        parts[name] = QRectF(x, grid + 24, column, ctrl)
    parts["bottom"] = grid + 24 + ctrl + TOP
    return parts


def _cards(look, top):
    """The cards' parts, from ``top``: each card's box, its thumbnail, its radio, and its name
    and description on their baselines; and "cards", round them all."""
    line, small = look.line("fs"), look.line("fsSm")
    column = (RIGHT - LEFT - (CARDS - 1) * CARD_GAP) / CARDS
    thumb = layout_units(column * 10 / 16)
    row = max(14, line)  # the radio and the name, centred on each other
    high = thumb + 8 + row + 2 + small
    parts = {"cards": QRectF(LEFT, top, RIGHT - LEFT, high)}
    for index, name in enumerate(themes.NAMES):
        x = LEFT + index * (column + CARD_GAP)
        radio = top + thumb + 8
        parts[f"card.{name}"] = QRectF(x, top, column, high)
        parts[f"card.{name}.thumb"] = QRectF(x, top, column, thumb)
        parts[f"card.{name}.radio"] = QRectF(x, radio + layout_units((row - 14) / 2), 14, 14)
        parts[f"card.{name}.name"] = QPointF(
            x + 22, look.baseline(radio + layout_units((row - line) / 2), line))
        parts[f"card.{name}.desc"] = QPointF(x + 22, look.baseline(radio + row + 2, small,
                                                                   "fsSm"))
    return parts


def painted(rect):
    """``rect`` as Chrome paints a box laid out there at 100 %: its edges to the whole px,
    halves up. A QRect."""
    left, top = half_up(rect.left()), half_up(rect.top())
    return QRect(left, top, half_up(rect.right()) - left, half_up(rect.bottom()) - top)


# ---- the theme cards' miniature windows --------------------------------------------------------

@functools.cache
def preview_image(name):
    """The picture of the look ``name``'s 3D view that its card shows (themes.preview_file),
    360 by 220 px."""
    return QImage.fromData(themes.preview_file(name).read_bytes(), "PNG")


@functools.lru_cache(maxsize=32)
def _covering(name, width, height):
    """``name``'s picture made ``width`` by ``height`` device px as CSS's object-fit: cover
    makes it: scaled, smoothly, to cover the box, and cut to it about its middle."""
    image = preview_image(name)
    scale = max(width / image.width(), height / image.height())
    scaled = image.scaled(math.ceil(image.width() * scale), math.ceil(image.height() * scale),
                          Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    return scaled.copy((scaled.width() - width) // 2, (scaled.height() - height) // 2, width,
                       height)


def paint_preview(painter, rect, theme, radius, exact=None):
    """``theme``'s look in small, as its card shows it in ``rect``, cut to its corners,
    ``radius`` px round, smoothly: a window of its title strip, ribbon, browser, 3D view over
    a plot, and properties, in its own colours, gaps and corners (Theme.preview), with the
    picture of its 3D view. Its parts are laid out from ``exact``, the box before it was
    snapped to the device's pixels (``rect`` if not given), as Chrome lays out what is in a
    box, and each part's box is then snapped as Chrome snaps one."""
    layout = rect if exact is None else exact
    paint_layer(painter, rect, 1.0, lambda layer: _paint_window(layer, layout, theme, rect),
                mask=rounded(rect, (radius,) * 4))


def _paint_window(painter, rect, theme, bounds):
    preview = theme.preview
    gap, corner = preview["gap"], preview["rad"]
    panel, line, accent, selected = (qcolor(Color.parse(preview[k]))
                                     for k in ("panel", "line", "accent", "sel"))
    x0, y0, width, height = rect.x(), rect.y(), rect.width(), rect.height()

    def part(x, y, w, h, color, radius=corner):
        box = snapped(painter, QRectF(x0 + x, y0 + y, w, h))
        painter.fillPath(rounded(box, (radius,) * 4), color)
        return box

    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill_background(painter, bounds, css.background(preview["bg"]), rect)
    title = Color.parse(preview["title"])
    if title.a:
        part(0, 0, width, 8, qcolor(title), 0)
    part(4, 2, 4, 4, accent, 1)
    part(gap, 8, width - 2 * gap, 9, panel)
    body = height - 17 - 2 * gap
    for x, w, widths in ((gap, 28, (0.8, 0.6, None, 0.7, 0.5, 0.65)),
                         (width - gap - 30, 30, (0.55, 0.85, 0.7, 0.85, 0.6))):
        part(x, 17 + gap, w, body, panel)
        top = 17 + gap + 4
        for share in widths:  # its rows, 3 px apart: lines, and the selected row (None)
            high = 5 if share is None else 2
            part(x + 3, top, w - 6 if share is None else layout_units(share * (w - 6)), high,
                 selected if share is None else line, 1)
            top += high + 3
    left, centre = gap + 28 + gap, width - 2 * gap - 28 - 30 - 2 * gap
    view = snapped(painter, QRectF(x0 + left, y0 + 17 + gap, centre, body - gap - 16))
    _picture(painter, view, theme.name, corner)
    part(left, 17 + gap + body - 16, centre, 16, panel)
    # The plot's line, its box centred in the strip's padding, set on the device's pixels
    # where Chrome sets a picture, and stretched to it whatever its size.
    inner = QRectF(x0 + left + 4, y0 + 17 + gap + body - 16 + 2.5, centre - 8, 11)
    inner = QRectF(snapped(painter, inner).topLeft(), inner.size())
    pen = QPen(accent, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.drawPolyline(QPolygonF([QPointF(inner.left() + x / 100 * inner.width(),
                                            inner.top() + y / 20 * inner.height())
                                    for x, y in CURVE]))


def _picture(painter, box, name, corner):
    """The picture of the look ``name``'s 3D view covering ``box``, its corners ``corner``
    px round, smoothly, at the device's own pixels."""
    t = painter.deviceTransform()
    width, height = round(box.width() * t.m11()), round(box.height() * t.m22())
    if width <= 0 or height <= 0:
        return
    brush = QBrush(_covering(name, width, height))
    brush.setTransform(QTransform.fromScale(1 / t.m11(), 1 / t.m22())
                       * QTransform.fromTranslate(box.left(), box.top()))
    painter.fillPath(rounded(box, (corner,) * 4), brush)


# ---- the controls -------------------------------------------------------------------------------

class _OverBox:
    """For a control that stands out round the box that takes a click (hitButton), for its
    rings: the pointing hand only over the box, and the keyboard only from Tab or from a
    press in the box, not from one in the margin round it (review)."""

    def over_box(self):
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        over = self.hitButton(event.position().toPoint())
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if self.hitButton(event.position().toPoint()):
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)


class ThemeCard(_OverBox, Themed, QRadioButton):
    """A look's card: a small window of the look (paint_preview), and under it a radio button
    with the look's name, then its description. Checked, it is the look shown. Its window is
    in its own look; its ring, radio and words in the dialog's, the ring 2 px of the accent
    round the window when checked, else 1 px of the border. It stands MARGIN px out round its
    box, for its rings, and only its box takes a click. ``parts`` are its box and what is in
    it, in its own px, as page_layout lays them out."""

    MARGIN = 6

    def __init__(self, theme, parent=None):
        super().__init__(theme.label, parent)
        self.theme = theme
        self.name = theme.name
        self.parts = {}
        self.setAccessibleName(theme.label)
        self.setAccessibleDescription(theme.description)
        self.over_box()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        box = self.parts.get("card", QRectF(0, 0, 165, 147))
        return QSize(half_up(box.width()) + 2 * self.MARGIN,
                     half_up(box.height()) + 2 * self.MARGIN)

    def hitButton(self, pos):  # noqa: N802
        return "card" in self.parts and self.parts["card"].contains(QPointF(pos))

    def focusInEvent(self, event):  # noqa: N802 (Qt's name)
        super().focusInEvent(event)
        group = self.parentWidget()
        if isinstance(group, ThemeCards):
            group.tab_stop()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in ThemeCards.KEYS:
            event.ignore()  # for the cards, which go round
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        thumb = snapped(painter, parts["thumb"])
        radius = look.px("thumbR")
        on = self.isChecked()
        # The ring is a box-shadow's spread: the window grown by it, under the window.
        spread = 2 if on else 1
        painter.fillPath(rounded(thumb.adjusted(-spread, -spread, spread, spread),
                                 (radius + spread if radius else 0.0,) * 4),
                         look.color("accent" if on else "border"))
        paint_preview(painter, thumb, self.theme, radius, exact=parts["thumb"])
        self._paint_radio(painter, on)
        for key, font, color, text in (
                ("name", look.font("fs", 600), "text", self.theme.label),
                ("desc", look.font("fsSm", 400), "muted", self.theme.description)):
            painter.setFont(font)
            painter.setPen(look.color(color))
            painter.drawText(parts[key], text)
        if shows_ring(self):
            far = self.MARGIN
            paint_ring(painter, thumb.adjusted(-far, -far, far, far),
                       (radius + far if radius else 0.0,) * 4, look.color("accent"))

    def _paint_radio(self, painter, on):
        """The radio: a 14 px circle's edge, 4.5 px of the accent if checked, else 1.5 px of
        the faint colour, each taken down to whole device pixels, as Chrome takes a border's
        width."""
        look = self.look
        box = snapped(painter, self.parts["radio"])
        scale = painter.deviceTransform().m11()
        width = max(1, math.floor((4.5 if on else 1.5) * scale + 1e-6)) / scale
        edge = QPainterPath()
        edge.addEllipse(box)
        edge.addEllipse(box.adjusted(width, width, -width, -width))
        edge.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(edge, look.color("accent" if on else "faint"))


class ThemeCards(QWidget):
    """The looks' cards, one choice: checked, the look shown. A click on a card, an arrow
    key, Home, End or Space checks one, and says so (chosen); the arrow keys go round, from
    the last card to the first and back, which Qt's own radio buttons don't, nor take Up,
    Down, Home or End in a row. Tab stops at the checked card alone.

    A key held down repeats faster than a look is drawn: a repeat that waited while the last
    look was being drawn is passed over, so the cards keep up with the key, and stop with it."""

    chosen = Signal(str)
    #: The keys that move along the cards: how far, or to the first (Home) or last (End).
    KEYS = {Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1,
            Qt.Key.Key_Home: "first", Qt.Key.Key_End: "last"}
    #: How soon after the last move a repeat counts as one that waited for it, in s: sooner
    #: than a key repeats, 30 times a second at most; and the clock it is told by.
    WAITED = 0.02
    clock = staticmethod(time.monotonic)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(THEME)
        self.cards = {theme.name: ThemeCard(theme, self) for theme in themes.themes()}
        self._quiet = False
        self._moved = -math.inf  # when the last move ended, by the clock
        for name, card in self.cards.items():
            card.toggled.connect(lambda on, name=name: self._toggled(name, on))
        self.tab_stop()

    def _toggled(self, name, on):
        if on:
            self.tab_stop()
        if on and not self._quiet:
            self.chosen.emit(name)

    def tab_stop(self):
        """Make the checked card the cards' one stop for Tab, as a radio group's is, however
        it came to be checked: Qt moves the stop only as a card takes the keyboard, so after
        the switch, Reset, a list or Windows' mode checked another, Tab came back to the card
        that last had it (review). The others take the keyboard only from the arrows or a
        press on them (_OverBox)."""
        checked = self.checked()
        for name, card in self.cards.items():
            stop = checked is None or name == checked  # with none checked, each is one
            card.setFocusPolicy(Qt.FocusPolicy.TabFocus if stop else Qt.FocusPolicy.NoFocus)

    def checked(self):
        """The name of the look whose card is checked, or None."""
        return next((name for name, card in self.cards.items() if card.isChecked()), None)

    def check(self, name):
        """Check the card of the look ``name``, without saying so. If a card has the
        keyboard, it goes to the checked one, as a radio group's does: when Windows' mode
        checked another, it stayed on the old card, where Space then picked that look and
        turned Match Windows off (review)."""
        self._quiet = True
        try:
            self.cards[name].setChecked(True)
        finally:
            self._quiet = False
        keyboard = self.window().focusWidget()  # its window's, active or not
        card = self.cards[name]
        if keyboard is not card and any(keyboard is other for other in self.cards.values()):
            card.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        step = self.KEYS.get(event.key())
        names = list(self.cards)
        here = next((name for name, card in self.cards.items() if card.hasFocus()),
                    self.checked())
        if step is None or here is None or event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat() and self.clock() - self._moved < self.WAITED:
            return  # it waited for the last look: passed over
        if step == "first":
            target = names[0]
        elif step == "last":
            target = names[-1]
        else:
            target = names[(names.index(here) + step) % len(names)]
        card = self.cards[target]
        card.setFocus(Qt.FocusReason.OtherFocusReason)
        card.setChecked(True)
        self._moved = self.clock()


class Switch(_OverBox, Themed, QCheckBox):
    """Match Windows' switch, as the mockup draws it: 36 by 20 px, its knob at the left on a
    clear track in the muted colour while off, at the right on the accent while on. It
    stands MARGIN px out round its box, for its ring, and only its box takes a click; the
    words beside it are the page's, which a click doesn't reach, as in the mockup.
    ``box`` is where it is, in its own px."""

    MARGIN = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.box = QRectF(self.MARGIN, self.MARGIN, 36, 20)
        self.setAccessibleName(MATCH)
        self.setAccessibleDescription(MATCH_NOTE)
        self.over_box()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(36 + 2 * self.MARGIN, 20 + 2 * self.MARGIN)

    def hitButton(self, pos):  # noqa: N802
        return self.box.contains(QPointF(pos))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        edge = look.color("accent" if on else "muted")
        paint_bordered(painter, self.box, 10, edge if on else None, edge)
        knob = QRectF(self.box.left() + (20 if on else 4), self.box.top() + 4, 12, 12)
        painter.fillPath(rounded(snapped(painter, knob), (6.0,) * 4),
                         look.color("onAccent") if on else edge)
        if shows_ring(self):
            paint_ring(painter, self.box.adjusted(-4, -4, 4, 4), (14.0,) * 4,
                       look.color("accent"))


class SettingsList(Themed, QComboBox):
    """A list of the page, drawn as the mockup draws its lists: the field's colour in a 1 px
    border, the accent while it has the focus, with its value 11 px in, cut short with "…"
    where it is too long, and its chevron, muted, 9 px in from its right. Off, as Light and
    Dark are while Match Windows is, it is drawn faded, as Chromium fades a disabled list in
    a faded row: all but its chevron as one, ROW_FADED * LIST_FADED; the chevron ROW_FADED.
    The wheel changes it only once it has the focus, so scrolling the page changes nothing.
    ``box`` is where it is, in its own px, as page_layout lays it out; it stands MARGIN px
    out round it, so that its border is drawn whole on the device pixels Chrome draws it on,
    which at 125 % may lie above where it stands; only its box takes a click."""

    MARGIN = 1

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.box = QRectF()
        #: Whether its border is drawn in the accent though it has no focus: a row of the
        #: Units page that makes the set Custom.
        self.marked = False
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not from the wheel
        self.guard = WheelGuard(self)
        self.installEventFilter(self.guard)

    def restyle(self):
        self.setFont(self.look.font("fs"))  # for its open list

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        if not self.box.contains(event.position()):
            event.ignore()  # beside it: for the page
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        if self.box.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled():
            self._paint_field(painter)
            self._paint_chevron(painter)
            return
        paint_layer(painter, self.box, ROW_FADED * LIST_FADED, self._paint_field)
        painter.setOpacity(ROW_FADED)
        self._paint_chevron(painter)

    def _paint_field(self, painter):
        """Its field in its border, and its value on Chrome's baseline."""
        look = self.look
        box = self.box
        paint_bordered(painter, box, look.px("rBtn"), look.color("field"),
                       look.color("accent" if self.hasFocus() or self.marked else "border"))
        line = look.line("fs")
        baseline = look.baseline(box.top() + 1 + layout_units((box.height() - 2 - line) / 2),
                                 line)
        font = look.font("fs")
        room = box.width() - 1 - 10 - 28 - 1
        text = QFontMetricsF(font).elidedText(self.currentText(), Qt.TextElideMode.ElideRight,
                                              room)
        painter.setFont(font)
        painter.setPen(look.color("text"))
        painter.drawText(QPointF(box.left() + 11, baseline), text)

    def _paint_chevron(self, painter):
        """Its chevron, 14 px, 9 px in from its right, stroked as the mockup scales it."""
        box = self.box
        chevron = snapped(painter, QRectF(box.right() - 23, box.top() + (box.height() - 14) / 2,
                                          14, 14))
        icons.paint(painter, chevron, "chevD", self.look.color("muted"), stroke=1.05)


# ---- the page -----------------------------------------------------------------------------------

class AppearancePage(Themed, QWidget):
    """Settings ▸ Appearance's page, showing ``appearance`` (an Appearance) and changing it as
    the person does: it never shows a look or a colour of its own accord, but asks
    ``appearance`` for it, and then shows what that holds (sync), as View ▸ Theme does.

    It stands at ORIGIN in the dialog's client area, and is laid out in the dialog's client
    px (page_layout): ``parts``, in the look it shows."""

    ORIGIN = QPointF(NAV, 0)

    def __init__(self, appearance, parent=None):
        super().__init__(parent)
        self.appearance = appearance
        self.parts = {}
        self.setAccessibleName(TITLE)
        self.setAccessibleDescription(INTRO)
        self.cards = ThemeCards(self)
        self.match = Switch(self)
        self.light, self.dark = SettingsList(LIGHT, self), SettingsList(DARK, self)
        self.scale = SettingsList(SCALE, self)
        self.background = SettingsList(BACKGROUND, self)
        for theme in themes.themes():
            (self.dark if theme.dark else self.light).addItem(theme.label, theme.name)
        self.scale.addItem(themes.scale_label(themes.theme(appearance.name)),
                           themes.THEME_DEFAULT)
        for name, (label, _) in themes.SCALES.items():
            self.scale.addItem(label, name)
        self.background.addItem(themes.BACKGROUND_DEFAULT, themes.THEME_DEFAULT)
        for name, (label, _) in themes.BACKGROUNDS.items():
            self.background.addItem(label, name)
        self.cards.chosen.connect(appearance.choose)  # D3: as View ▸ Theme, Match goes off
        self.match.toggled.connect(lambda on: appearance.set_match(on))
        self.light.currentIndexChanged.connect(
            lambda i: appearance.set_match(True, light=self.light.itemData(i)))
        self.dark.currentIndexChanged.connect(
            lambda i: appearance.set_match(True, dark=self.dark.itemData(i)))
        self.scale.currentIndexChanged.connect(
            lambda i: appearance.set_scale(self.scale.itemData(i)))
        self.background.currentIndexChanged.connect(
            lambda i: appearance.set_background(self.background.itemData(i)))
        appearance.choiceChanged.connect(self.sync)
        self.sync()

    def reset(self):
        """Reset to defaults: a new install's choice."""
        self.appearance.reset()

    def controls(self):
        """Its controls in the order Tab takes them."""
        return [*self.cards.cards.values(), self.match, self.light, self.dark, self.scale,
                self.background]

    def sync(self):
        """Show what ``appearance`` holds: the look shown checked, Match Windows, the looks
        it shows, on only while it is on, and the 3D view's choices, the first scale named
        after the look shown's own. None of it says it changed, so none asks again."""
        appearance = self.appearance
        lists = (self.light, self.dark, self.scale, self.background)
        for widget in (self.match, *lists):
            widget.blockSignals(True)
        try:
            self.cards.check(appearance.name)
            self.match.setChecked(appearance.match)
            self.scale.setItemText(0, themes.scale_label(themes.theme(appearance.name)))
            for box, value in zip(lists, (appearance.light, appearance.dark, appearance.scale,
                                          appearance.background), strict=True):
                box.setCurrentIndex(box.findData(value))
            for box in (self.light, self.dark):
                box.setEnabled(appearance.match)
        finally:
            for widget in (self.match, *lists):
                widget.blockSignals(False)
        for widget in (self, self.match, *lists):
            widget.update()

    def _advance(self, text, size, weight):
        return QFontMetricsF(self.look.font(size, weight)).horizontalAdvance(text)

    def restyle(self):
        """Lay the page out in its look, which sizes it all: its controls where Chrome paints
        them, each given where Chrome lays out what it paints."""
        self.parts = parts = page_layout(self.look, self._advance)
        self._place(self.cards, parts["cards"], ThemeCard.MARGIN)
        for name, card in self.cards.cards.items():
            at = painted(parts[f"card.{name}"]).adjusted(-card.MARGIN, -card.MARGIN, card.MARGIN,
                                                         card.MARGIN)
            card.setGeometry(at.translated(-NAV - self.cards.x(), -self.cards.y()))
            origin = QPointF(at.topLeft())
            card.parts = {key.removeprefix(f"card.{name}").lstrip(".") or "card":
                          _moved(value, origin) for key, value in parts.items()
                          if key == f"card.{name}" or key.startswith(f"card.{name}.")}
        self._place(self.match, parts["switch"], Switch.MARGIN, "box")
        for name in ("light", "dark", "scale", "background"):
            self._place(getattr(self, name), parts[name], SettingsList.MARGIN, "box")
        self.setMinimumHeight(math.ceil(parts["bottom"]))
        self.update()

    def _place(self, widget, exact, margin, attribute=None):
        """Stand ``widget`` where Chrome paints ``exact`` (client px), ``margin`` px out round
        it, and give it ``exact`` in its own px as ``attribute``."""
        at = painted(exact).adjusted(-margin, -margin, margin, margin)
        widget.setGeometry(at.translated(-NAV, 0))
        if attribute is not None:
            setattr(widget, attribute, _moved(exact, QPointF(at.topLeft())))

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-self.ORIGIN)  # in the dialog's client px, as page_layout
        theme_font, theme_text = look.painted_label(THEME)
        view_font, view_text = look.painted_label(VIEW)
        for key, font, color, text in (
                ("heading", look.font(20, 600, "head"), "text", TITLE),
                ("intro", look.font("fs"), "muted", INTRO),
                ("theme", theme_font, "muted", theme_text),
                ("note", look.font("fsSm"), "muted", ALSO),
                ("match", look.font("fs", 600), "text", MATCH),
                ("match.note", look.font("fsSm"), "muted", MATCH_NOTE),
                ("view", view_font, "muted", view_text),
                ("scale.caption", look.font("fs"), "text", SCALE),
                ("background.caption", look.font("fs"), "text", BACKGROUND)):
            self._text(painter, parts[key], text, font, look.color(color))
        painter.save()
        if not self.appearance.match:
            painter.setOpacity(ROW_FADED)
        for key, text in (("light.label", LIGHT), ("dark.label", DARK)):
            self._text(painter, parts[key], text, look.font("fs"), look.color("muted"))
        painter.restore()
        rule(painter, parts["rule"], look.color("border"))

    @staticmethod
    def _text(painter, at, text, font, color):
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(at, text)


def _moved(value, origin):
    """A box or point of page_layout's, in the px of a widget standing at ``origin``."""
    return value.translated(-origin) if isinstance(value, QRectF) else value - origin

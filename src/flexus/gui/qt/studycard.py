"""The study card at the top left of the 3D view, drawn to the mockups (Main.dc.html): which
study and step the view shows, and under it the Result quantity and Deformation choices; and
for a study of an envelope (Envelope.dc.html), the combination shown, or the envelope.

The card holds no state of its own. The tab (views.ViewTab) says what to draw (show), and
what the person chooses is signalled (quantityChosen, scaleRequested, combinationChosen) and
acted on by the tab, which owns the quantity, the mode and the scale, and the window, which
keeps the combination; the ribbon's Result group and Scale menu are the tab's commands too, so
the card and the ribbon can't disagree. Like the legend, the card is painted opaque
(overlays.Frosted), the overlay colour laid over the view's background.

The menus are drawn as the mockups' selects: a box on the field colour, ruled in the
border colour, the quantity's icon in the accent on its left, a chevron on its right. As a
select is as wide as its widest option, each is as wide as the widest it offers, so the
card doesn't change its width as the person chooses.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QMenu, QSizePolicy

from . import icons
from .chrome import FADED, _Button, text_width
from .chrome import ICON as ICON_KEY
from .look import paint_bordered, paint_box, unhinted
from .overlays import Frosted

#: Where the card stands in the view, px from its top and left, and how much room the view
#: keeps free of it on the right (the view cube and the room beside it), as the mockups do.
CARD_TOP, CARD_LEFT, CARD_ROOM = 12, 12, 128
#: The card's padding (down, across), the gap between its lines, and its lines' height.
PAD_Y, PAD_X, LINE_GAP, TITLE_LINE = 10, 12, 8, 18
#: The gap between the pieces of the first line, and between the controls of the second.
PIECE_GAP, CONTROL_GAP, LABEL_GAP = 6, 8, 6
#: What each select is like, by what it chooses: its text's size, weight and font, the padding
#: to the left of the text and to the right of it, where the chevron stands from the right, and
#: its least and its most width, all in px. A name too long for the most is cut short in the box.
#: LOADS is the select of the card that stands here over the model (loadscard.py).
QUANTITY, SCALE, COMBINATION, LOADS = "quantity", "scale", "combination", "loads"
STYLES = {QUANTITY: (12.5, 500, "ui", 30, 28, 9, 0, math.inf),
          SCALE: (12.0, 500, "mono", 8, 26, 8, 0, math.inf),
          COMBINATION: (12.5, 500, "ui", 8, 28, 9, 112, 240),
          LOADS: (12.5, 500, "ui", 8, 28, 9, 148, 240)}
ICON_AT, ICON, CHEVRON = 9, 16, 14
#: What the combinations' select calls the envelope itself, its first option.
ENVELOPE = "Envelope"
#: What the label of the scale says for a shape, and for a force diagram.
SCALE_LABEL, DIAGRAM_SCALE_LABEL = "Deformation", "Scale"
LABEL_SIZE = 12.0
#: The row that says the results are out of date (the Undo mockup's): its chip's height, padding
#: (left, right), icon and gap; the note's size; the buttons' height, padding and icon, and the gap
#: between the row's items (across, down) and between the buttons.
STALE_CHIP_H, STALE_CHIP_PAD, STALE_ICON, STALE_CHIP_GAP = 20, (5, 7), 12, 4
STALE_NOTE_SIZE = 12.5
STALE_BUTTON_H, STALE_BUTTON_PAD, STALE_BUTTON_ICON = 24, 8, 14
STALE_GAP, STALE_ROW_GAP, STALE_BUTTONS_GAP = 8, 6, 6
STALE_CHIP_TEXT, STALE_NOTE_TEXT = "Out of date", "The model changed after this run."


def font_of(look, size, weight, role="ui"):
    """(font, k) of ``size`` px: unhinted, whose advances are Chrome's, drawn at k times the
    size, 2 where the size has a half px, which Qt would set a whole px larger, and then at
    half: the way the stepper draws Drafting's 12.5."""
    k = 1 if size == int(size) else 2
    return unhinted(look.font(size * k, weight, role)), k


def baseline(look, top, line, size, role="ui"):
    """Where Chrome puts the baseline of text of ``size`` in a line ``line`` high from ``top``:
    its metrics are those of the size rounded to a whole px, which at 12.5 are 13's."""
    return look.baseline(top, line, math.floor(size + 0.5), role)


def advance(look, text, size, weight, role="ui"):
    """How wide ``text`` is set, in px."""
    font, k = font_of(look, size, weight, role)
    return text_width(font, text) / k


def draw_text(painter, look, text, at, baseline, size, weight, role, color):
    """Draw ``text`` from x ``at``, on ``baseline``, in the look's colour ``color``."""
    font, k = font_of(look, size, weight, role)
    painter.save()
    painter.scale(1 / k, 1 / k)
    painter.setFont(font)
    painter.setPen(look.color(color))
    painter.drawText(QPointF(at * k, baseline * k), text)
    painter.restore()


class Select(_Button):
    """A drop-down of the card, drawn as the mockups draw a select: its text (``shown``) in
    the box, an icon at its left if it has one, a chevron at its right. Pressing it, with
    the pointer or Enter or Space, signals ``opened``; the card shows the menu. It is as
    wide as the widest of its ``options``, within what its ``kind`` (STYLES) allows."""

    opened = Signal()

    def __init__(self, name, kind=QUANTITY, parent=None):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.kind = kind
        self.shown, self.options, self.icon = "", [], None
        self.clicked.connect(self.opened)

    def show_choice(self, shown, options, icon=None):
        """Show ``shown`` as chosen among ``options``, with ``icon`` (a name) at its left."""
        self.shown, self.options, self.icon = shown, list(options), icon
        self.setAccessibleDescription(shown)
        self.setToolTip("" if self._fitted(self.sizeHint().width()) == shown else shown)
        self.updateGeometry()
        self.update()

    def _fitted(self, width):
        """The text shown, cut short with an ellipsis where a box ``width`` px wide has no room
        for all of it."""
        size, weight, role, left, right, *_ = STYLES[self.kind]
        font, k = font_of(self.look, size, weight, role)
        return QFontMetricsF(font).elidedText(self.shown, Qt.TextElideMode.ElideRight,
                                              (width - left - right - 1) * k)

    def sizeHint(self):  # noqa: N802
        size, weight, role, left, right, _, least, most = STYLES[self.kind]
        font, k = font_of(self.look, size, weight, role)
        metrics = QFontMetricsF(font)  # once: a project can have a thousand combinations
        widest = max(map(metrics.horizontalAdvance, (*self.options, self.shown))) / k
        width = math.ceil(widest - 1e-6) + left + right + 2
        return QSize(min(max(width, least), most), round(self.look.px("btn")))

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("r"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(FADED)
        rect = QRectF(self.rect())
        size, weight, role, left, _, chevron_at, _, _ = STYLES[self.kind]
        paint_bordered(painter, rect, look.px("r"), look.color("field"), look.color("border"))
        # A select's text is laid out by the metrics of its own size, not of a whole px (baseline).
        draw_text(painter, look, self._fitted(rect.width()), 1 + left,
                  look.baseline(1, rect.height() - 2, size, role), size, weight, role, "text")
        if self.icon is not None:
            box = QRectF(ICON_AT, rect.height() / 2 - ICON / 2, ICON, ICON)
            icons.paint(painter, box, self.icon, look.color("accent"))
        box = QRectF(rect.width() - chevron_at - CHEVRON, rect.height() / 2 - CHEVRON / 2,
                     CHEVRON, CHEVRON)
        icons.paint(painter, box, "chevD", look.color("muted"))


class LongMenu(QMenu):
    """A menu that may be longer than the screen, as one of combinations, of which a project can
    have hundreds: one column that scrolls, where Qt would lay out several."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ensurePolished()  # Qt gives a menu its scrolling only as its style changes
        self.setStyleSheet("QMenu { menu-scrollable: 1; }")

    def wheelEvent(self, event):  # noqa: N802
        """Three rows to a notch, as lists scroll: Qt's menu goes one."""
        for _ in range(3):
            super().wheelEvent(event)


class CardButton(_Button):
    """A small button of the card, as the mockups' ghost buttons (Properties' Edit): a 1 px
    border in the border colour, an icon, 14 px, and its words, small and medium."""

    def __init__(self, text, icon, icon_color, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setProperty(ICON_KEY, icon)
        self.setAccessibleName(text)
        self.icon_color = icon_color
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_words(self, text):
        self.setText(text)
        self.setAccessibleName(text)
        self.updateGeometry()

    def sizeHint(self):  # noqa: N802
        look = self.look
        words = advance(look, self.text(), look.px("fsSm"), 500)
        return QSize(math.ceil(2 + 2 * STALE_BUTTON_PAD + STALE_BUTTON_ICON + STALE_BUTTONS_GAP
                               + words - 1e-6), STALE_BUTTON_H)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("rBtn"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_bordered(painter, rect, look.px("rBtn"),
                       look.color("panelAlt") if self._hovered() else None,
                       look.color("border"))
        x = 1 + STALE_BUTTON_PAD
        box = QRectF(x, rect.height() / 2 - STALE_BUTTON_ICON / 2, STALE_BUTTON_ICON,
                     STALE_BUTTON_ICON)
        icons.paint(painter, box, self.property(ICON_KEY), look.color(self.icon_color))
        size = look.px("fsSm")
        draw_text(painter, look, self.text(), x + STALE_BUTTON_ICON + STALE_BUTTONS_GAP,
                  baseline(look, 1, rect.height() - 2, size), size, 500, "ui", "text")


class StudyCard(Frosted):
    """The card: ``pieces`` on its first line, and under it the Result quantity, for a shape the
    Deformation scale, and for an envelope the combination shown. ``show`` gives it what to
    say; ``fit`` lays it out to the view's width."""

    #: The person chose the quantity whose view (flexus.app.views' name) this is.
    quantityChosen = Signal(str)
    #: The person chose the combination at this place of the envelope, from 0, or None, the
    #: envelope itself.
    combinationChosen = Signal(object)
    #: The person opened the scale's menu: the tab shows its own, which the ribbon has too.
    scaleRequested = Signal()
    #: Run (F5), on the row that says the results are out of date, was pressed.
    runRequested = Signal()
    #: Undo, on that row, was pressed: how many edits to take back.
    undoRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Study and result")
        #: None, or while the results shown are out of date, (how many undos reach the state
        #: they were solved for, 0 if none does; the Undo button's tip).
        self.stale = None
        self._stale_laid = []
        self.run_button = CardButton("Run (F5)", "play", "accent", self)
        self.run_button.setToolTip("Run the study again (F5)")
        self.undo_button = CardButton("Undo", "undo", "muted", self)
        self.run_button.clicked.connect(self.runRequested)
        self.undo_button.clicked.connect(lambda _checked=False: self.undoRequested.emit(
            self.stale[0]))
        for button in (self.run_button, self.undo_button):
            button.hide()
        #: (text, kind) of each piece of the first line, kind "head", "step", "dot" or "mono".
        self.pieces = []
        self.quantity = Select("Result quantity", QUANTITY, self)
        self.scale = Select(SCALE_LABEL, SCALE, self)
        self.scale_label = SCALE_LABEL
        self.scale.setAccessibleDescription("")
        self.combination = Select("Combination shown", COMBINATION, self)
        self.place = None  # the combination chosen in it, from 0, or None: the envelope
        self.menu = QMenu(self)
        self.combinations = LongMenu(self)
        self.items = []  # (view, name) of the quantity menu's entries
        self.quantity.opened.connect(self._open_quantities)
        self.scale.opened.connect(self.scaleRequested)
        self.combination.opened.connect(self._open_combinations)
        self.limit = 10_000
        self.hide()

    # ---- what it says ---------------------------------------------------------------------
    def show_card(self, pieces, quantities, current, scale=None, scale_label=SCALE_LABEL,
                  scale_on=True, stale=None, combinations=(), place=None):
        """Say ``pieces`` on the first line, offer ``quantities``, [(view, name, icon)], with
        ``current`` (a view) chosen, and with ``scale``, (what it says, such as "×50", and the
        texts of the menu it chooses from), the scale named ``scale_label``, Deformation for a
        shape and Scale for a force diagram, or with None, no scale, as a result that is
        neither has none. With ``scale_on`` false the scale is shown but can't be chosen from:
        a diagram of nothing has none to change. With ``stale``, (n, tip), the results are out
        of date: a row says so, with Run (F5) and, if n is more than 0, Undo, which takes back
        n edits (its tip says which). With ``combinations``, the names of an envelope's, offer
        the envelope and each of them, the one at ``place`` chosen, or with None the envelope."""
        self.pieces = list(pieces)
        self.stale = stale
        if stale is not None and stale[0] > 0:
            self.undo_button.set_words("Undo" if stale[0] == 1 else f"Undo {stale[0]} edits")
            self.undo_button.setToolTip(stale[1])
        self.scale_label = scale_label
        self.scale.setAccessibleName(scale_label)
        self.items = [(view, name) for view, name, _ in quantities]
        names = [name for _, name, _ in quantities]
        name, icon = next(((n, i) for v, n, i in quantities if v == current), ("", None))
        self.quantity.setVisible(bool(quantities))
        self.quantity.show_choice(name, names, icon)
        self.place = place
        self.combination.setVisible(bool(combinations))
        self.combination.show_choice(ENVELOPE if place is None else combinations[place],
                                     [ENVELOPE, *combinations])
        self.scale.setVisible(scale is not None)
        self.scale.setEnabled(scale_on)
        if scale is not None:
            self.scale.show_choice(*scale)
        self.setAccessibleDescription(self.text())
        self.fit(self.limit)

    def show_now(self):
        """Show the card, which says what ``show_card`` gave it."""
        self.show()

    def hide_card(self):
        """Hide the card, and say nothing: there is no result for it to say anything of."""
        self.hide()
        self.pieces = []

    def text(self):
        """What the card's first line says, as one line of words: "Modal · Mode 1 of 6 ·
        13.55 Hz"."""
        return " ".join(text for text, _ in self.pieces)

    def _open_quantities(self):
        """Offer the quantities, the current one ticked, below the Result quantity select."""
        self.menu.clear()
        for view, name in self.items:
            action = self.menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == self.quantity.shown)
            action.triggered.connect(lambda _checked=False, view=view:
                                     self.quantityChosen.emit(view))
        self.menu.popup(self.quantity.mapToGlobal(self.quantity.rect().bottomLeft()))

    def _open_combinations(self):
        """Offer the envelope and its combinations, the one shown ticked and in sight, below
        their select."""
        select, menu = self.combination, self.combinations
        menu.clear()
        for place, name in zip((None, *range(len(select.options) - 1)), select.options,
                               strict=True):
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(place == self.place)
            action.triggered.connect(lambda _checked=False, place=place:
                                     self.combinationChosen.emit(place))
        menu.popup(select.mapToGlobal(select.rect().bottomLeft()))
        menu.setActiveAction(menu.actions()[0 if self.place is None else self.place + 1])

    # ---- laying it out --------------------------------------------------------------------
    def _first_line(self, room):
        """The first line's rows, wrapped where they pass ``room`` px: a list of rows, each
        (width, height, baseline, [(x, text, kind)]). Pieces stand on one baseline, and the
        row is as high as a line of the tallest above the baseline and the lowest below."""
        look = self.look
        rows, row, x = [], [], 0.0
        for text, kind in self.pieces:
            size, weight, role = self._piece_font(kind)
            width = advance(look, text, size, weight, role)
            if row and x + width > room:
                rows.append(row)
                row, x = [], 0.0
            row.append((x, text, kind, width))
            x += width + PIECE_GAP
        if row:
            rows.append(row)
        out = []
        for row in rows:
            bases = [baseline(look, 0, TITLE_LINE, self._piece_font(kind)[0],
                             self._piece_font(kind)[2]) for _, _, kind, _ in row]
            top = max(bases)
            out.append((row[-1][0] + row[-1][3], TITLE_LINE + top - min(bases), top,
                        [(x, text, kind) for x, text, kind, _ in row]))
        return out

    @staticmethod
    def _piece_font(kind):
        """(size, weight, role) of a piece of the first line."""
        return {"head": (13, 600, "head"), "dot": (13, 600, "head"),
                "step": (13, 500, "head"), "mono": (12.5, 500, "mono")}[kind]

    def _controls(self, room):
        """The second line's rows: [[(x, y offset in the row, widget or "label", width)]]
        and their heights, wrapped where they pass ``room`` px."""
        look = self.look
        label = advance(look, self.scale_label, LABEL_SIZE, 400)
        parts = []
        if self.quantity.isVisibleTo(self):
            parts.append((self.quantity, self.quantity.sizeHint().width()))
        if self.scale.isVisibleTo(self):
            parts.append(("label", label + LABEL_GAP + self.scale.sizeHint().width()))
        if self.combination.isVisibleTo(self):
            parts.append((self.combination, self.combination.sizeHint().width()))
        rows, row, x = [], [], 0.0
        for part, width in parts:
            if row and x + width > room:
                rows.append(row)
                row, x = [], 0.0
            row.append((x, part, width))
            x += width + CONTROL_GAP
        rows.append(row)
        return rows

    # The row that says the results are out of date.
    def _stale_parts(self):
        """The widths of the row's parts: (chip, note, Run, Undo or None)."""
        look = self.look
        size = look.px("fsSm")
        chip = (sum(STALE_CHIP_PAD) + STALE_ICON + STALE_CHIP_GAP
                + advance(look, STALE_CHIP_TEXT, size, 600))
        note = advance(look, STALE_NOTE_TEXT, STALE_NOTE_SIZE, 400)
        run = self.run_button.sizeHint().width()
        undo = self.undo_button.sizeHint().width() if self.stale[0] > 0 else None
        return chip, note, run, undo

    def _stale_rows(self, room):
        """The row's parts wrapped where they pass ``room`` px: [[(part, x, width)]], the last
        part of each row the buttons, which stand at the right (margin-left: auto), their x
        for now the row's own end."""
        chip, note, run, undo = self._stale_parts()
        buttons = run + (STALE_BUTTONS_GAP + undo if undo is not None else 0)
        rows, row, x = [], [], 0.0
        for part, width in (("chip", chip), ("note", note), ("buttons", buttons)):
            if row and x + width > room:
                rows.append(row)
                row, x = [], 0.0
            row.append((part, x, width))
            x += width + STALE_GAP
        rows.append(row)
        return rows

    def fit(self, limit):
        """Lay the card out within ``limit`` px of width, as the mockups' flex does, and
        give it its size; its controls are put in place."""
        self.limit = limit
        look = self.look
        room = max(limit - 2 - 2 * PAD_X, 0)
        lines = self._first_line(room)
        controls = self._controls(room)
        control_width = max((row[-1][0] + row[-1][2] for row in controls), default=0.0)
        stale_rows = self._stale_rows(room) if self.stale is not None else []
        stale_width = max((row[-1][1] + row[-1][2] for row in stale_rows), default=0.0)
        width = max([line[0] for line in lines] + [control_width, stale_width, 0.0])
        self._lines, self._rows = lines, controls
        self._stale_laid = []
        self._room = width
        button = round(look.px("btn"))
        for select in (self.quantity, self.scale, self.combination):
            select.resize(select.sizeHint())
        y = 1 + PAD_Y
        self._line_tops = []
        for line in lines:
            self._line_tops.append(y)
            y += line[1]
        if lines:
            y += LINE_GAP
        self.run_button.setVisible(self.stale is not None)
        self.undo_button.setVisible(self.stale is not None and self.stale[0] > 0)
        for index, row in enumerate(stale_rows):
            for part, x, part_width in row:
                if part == "buttons":
                    x = width - part_width  # at the right, as margin-left: auto puts them
                    self.run_button.move(round(1 + PAD_X + x), round(y))
                    if self.stale[0] > 0:
                        self.undo_button.move(
                            round(1 + PAD_X + x + self.run_button.sizeHint().width()
                                  + STALE_BUTTONS_GAP), round(y))
                else:
                    self._stale_laid.append((part, 1 + PAD_X + x, y))
            for small in (self.run_button, self.undo_button):
                small.resize(small.sizeHint())
            y += STALE_BUTTON_H + (STALE_ROW_GAP if index < len(stale_rows) - 1 else 0)
        if stale_rows:
            y += LINE_GAP
        label = advance(look, self.scale_label, LABEL_SIZE, 400)
        self._label_at = None
        for row in controls:
            for x, part, _ in row:
                if part == "label":
                    self._label_at = (1 + PAD_X + x, y)
                    self.scale.move(round(1 + PAD_X + x + label + LABEL_GAP), y)
                else:
                    part.move(round(1 + PAD_X + x), y)
            y += button + (CONTROL_GAP if row is not controls[-1] else 0)
        # Its right edge falls on the device px Chrome puts it on: halves up, from the left.
        right = math.floor(CARD_LEFT + width + 2 * PAD_X + 2 + 0.5)
        self.resize(right - CARD_LEFT, y + PAD_Y + 1)
        self.update()

    def piece_boxes(self):
        """(text, x) of each piece of the first line and of the scale's label, in the card's
        own px: where each is drawn from."""
        out = [(text, 1 + PAD_X + x) for _, _, _, pieces in self._lines
               for x, text, _ in pieces]
        if self._label_at is not None:
            out.append((self.scale_label, self._label_at[0]))
        return out

    def sizeHint(self):  # noqa: N802
        return self.size()

    def restyle(self):
        self.fit(self.limit)

    # ---- painting -------------------------------------------------------------------------
    def _paint_stale(self, painter, part, x, y):
        """The chip that says "Out of date", or the note beside it, on the row from ``y``."""
        look = self.look
        if part == "chip":
            size = look.px("fsSm")
            width = self._stale_parts()[0]
            top = y + (STALE_BUTTON_H - STALE_CHIP_H) / 2
            paint_box(painter, QRectF(x, top, width, STALE_CHIP_H), look,
                      fill=look.color("warning"), corners=look.px("rChip"))
            icons.paint(painter, QRectF(x + STALE_CHIP_PAD[0], top + (STALE_CHIP_H - STALE_ICON)
                                        / 2, STALE_ICON, STALE_ICON), "loop",
                        look.color("onWarning"))
            draw_text(painter, look, STALE_CHIP_TEXT,
                      x + STALE_CHIP_PAD[0] + STALE_ICON + STALE_CHIP_GAP,
                      baseline(look, top, STALE_CHIP_H, size), size, 600, "ui", "onWarning")
        else:
            draw_text(painter, look, STALE_NOTE_TEXT, x,
                      baseline(look, y, STALE_BUTTON_H, STALE_NOTE_SIZE), STALE_NOTE_SIZE, 400,
                      "ui", "muted")

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_card(painter)
        for line, top in zip(self._lines, self._line_tops, strict=True):
            _, _, base, pieces = line
            for x, text, kind in pieces:
                size, weight, role = self._piece_font(kind)
                color = "faint" if kind == "dot" else "text"
                draw_text(painter, look, text, 1 + PAD_X + x, top + base, size, weight, role,
                          color)
        for part, x, y in self._stale_laid:
            self._paint_stale(painter, part, x, y)
        if self._label_at is not None:
            x, y = self._label_at
            size = LABEL_SIZE
            height = round(look.px("btn"))
            draw_text(painter, look, self.scale_label, x, baseline(look, y, height, size), size,
                      400, "ui", "muted")


"""The study card at the top left of the 3D view, drawn to the mockups (Main.dc.html): which
study and step the view shows, and under it the Result quantity and Deformation choices.

The card holds no state of its own. The tab (views.ViewTab) says what to draw (show), and
what the person chooses is signalled (quantityChosen, scaleRequested) and acted on by the
tab, which owns the quantity, the mode and the scale; the ribbon's Result group and Scale
menu are the tab's commands too, so the card and the ribbon can't disagree. Like the
legend, the card is painted opaque (overlays.Frosted), the overlay colour laid over the
view's background.

The two menus are drawn as the mockups' selects: a box on the field colour, ruled in the
border colour, the quantity's icon in the accent on its left, a chevron on its right. As a
select is as wide as its widest option, each is as wide as the widest it offers, so the
card doesn't change its width as the person chooses.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QMenu, QSizePolicy

from . import icons
from .chrome import FADED, _Button, text_width
from .look import paint_bordered, unhinted
from .overlays import Frosted

#: Where the card stands in the view, px from its top and left, and how much room the view
#: keeps free of it on the right (the view cube and the room beside it), as the mockups do.
CARD_TOP, CARD_LEFT, CARD_ROOM = 12, 12, 128
#: The card's padding (down, across), the gap between its lines, and its lines' height.
PAD_Y, PAD_X, LINE_GAP, TITLE_LINE = 10, 12, 8, 18
#: The gap between the pieces of the first line, and between the controls of the second.
PIECE_GAP, CONTROL_GAP, LABEL_GAP = 6, 8, 6
#: A select's text: its size and weight in the quantity's, and the scale's (in mono).
QUANTITY_FONT, SCALE_FONT = (12.5, 500), (12.0, 500)
#: A select's padding to the left of its text and to the right of it, with and without an
#: icon at the left; its icon, chevron and where the chevron stands from the right, in px.
QUANTITY_PAD, SCALE_PAD = (30, 28), (8, 26)
ICON_AT, ICON, CHEVRON = 9, 16, 14
QUANTITY_CHEVRON_AT, SCALE_CHEVRON_AT = 9, 8
#: What the label of the scale says for a shape, and for a force diagram.
SCALE_LABEL, DIAGRAM_SCALE_LABEL = "Deformation", "Scale"
LABEL_SIZE = 12.0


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
    wide as the widest of its ``options``."""

    opened = Signal()

    def __init__(self, name, mono=False, parent=None):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.mono = mono
        self.shown, self.options, self.icon = "", [], None
        self.clicked.connect(self.opened)

    def show_choice(self, shown, options, icon=None):
        """Show ``shown`` as chosen among ``options``, with ``icon`` (a name) at its left."""
        self.shown, self.options, self.icon = shown, list(options), icon
        self.setAccessibleDescription(shown)
        self.updateGeometry()
        self.update()

    def _style(self):
        """(size, weight, role, pad left, pad right, chevron from the right)."""
        if self.mono:
            return (*SCALE_FONT, "mono", *SCALE_PAD, SCALE_CHEVRON_AT)
        return (*QUANTITY_FONT, "ui", *QUANTITY_PAD, QUANTITY_CHEVRON_AT)

    def sizeHint(self):  # noqa: N802
        size, weight, role, left, right, _ = self._style()
        look = self.look
        widest = max((advance(look, text, size, weight, role)
                      for text in (*self.options, self.shown)), default=0.0)
        return QSize(math.ceil(widest - 1e-6) + left + right + 2, round(look.px("btn")))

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
        size, weight, role, left, _, chevron_at = self._style()
        paint_bordered(painter, rect, look.px("r"), look.color("field"), look.color("border"))
        baseline_at = baseline(look, 1, rect.height() - 2, size, role)
        draw_text(painter, look, self.shown, 1 + left, baseline_at, size, weight, role, "text")
        if self.icon is not None:
            box = QRectF(ICON_AT, rect.height() / 2 - ICON / 2, ICON, ICON)
            icons.paint(painter, box, self.icon, look.color("accent"))
        box = QRectF(rect.width() - chevron_at - CHEVRON, rect.height() / 2 - CHEVRON / 2,
                     CHEVRON, CHEVRON)
        icons.paint(painter, box, "chevD", look.color("muted"))


class StudyCard(Frosted):
    """The card: ``pieces`` on its first line, and under it the Result quantity and, for a
    shape, the Deformation scale. ``show`` gives it what to say; ``fit`` lays it out to the
    view's width."""

    #: The person chose the quantity whose view (flexus.app.views' name) this is.
    quantityChosen = Signal(str)
    #: The person opened the scale's menu: the tab shows its own, which the ribbon has too.
    scaleRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Study and result")
        #: (text, kind) of each piece of the first line, kind "head", "step", "dot" or "mono".
        self.pieces = []
        self.quantity = Select("Result quantity", parent=self)
        self.scale = Select(SCALE_LABEL, mono=True, parent=self)
        self.scale_label = SCALE_LABEL
        self.scale.setAccessibleDescription("")
        self.menu = QMenu(self)
        self.items = []  # (view, name) of the quantity menu's entries
        self.quantity.opened.connect(self._open_quantities)
        self.scale.opened.connect(self.scaleRequested)
        self.limit = 10_000
        self.hide()

    # ---- what it says ---------------------------------------------------------------------
    def show_card(self, pieces, quantities, current, scale=None, scale_label=SCALE_LABEL,
                  scale_on=True):
        """Say ``pieces`` on the first line, offer ``quantities``, [(view, name, icon)], with
        ``current`` (a view) chosen, and with ``scale``, (what it says, such as "×50", and the
        texts of the menu it chooses from), the scale named ``scale_label``, Deformation for a
        shape and Scale for a force diagram, or with None, no scale, as a result that is
        neither has none. With ``scale_on`` false the scale is shown but can't be chosen from:
        a diagram of nothing has none to change."""
        self.pieces = list(pieces)
        self.scale_label = scale_label
        self.scale.setAccessibleName(scale_label)
        self.items = [(view, name) for view, name, _ in quantities]
        names = [name for _, name, _ in quantities]
        name, icon = next(((n, i) for v, n, i in quantities if v == current), ("", None))
        self.quantity.show_choice(name, names, icon)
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
        parts = [(self.quantity, self.quantity.sizeHint().width())]
        if self.scale.isVisibleTo(self):
            parts.append(("label", label + LABEL_GAP + self.scale.sizeHint().width()))
        rows, row, x = [], [], 0.0
        for part, width in parts:
            if row and x + width > room:
                rows.append(row)
                row, x = [], 0.0
            row.append((x, part, width))
            x += width + CONTROL_GAP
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
        width = max([line[0] for line in lines] + [control_width, 0.0])
        self._lines, self._rows = lines, controls
        self._room = width
        button = round(look.px("btn"))
        for select in (self.quantity, self.scale):
            select.resize(select.sizeHint())
        y = 1 + PAD_Y
        self._line_tops = []
        for line in lines:
            self._line_tops.append(y)
            y += line[1]
        if lines:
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
        if self._label_at is not None:
            x, y = self._label_at
            size = LABEL_SIZE
            height = round(look.px("btn"))
            draw_text(painter, look, self.scale_label, x, baseline(look, y, height, size), size,
                      400, "ui", "muted")


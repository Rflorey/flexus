"""Settings ▸ Units, drawn to its mockup (docs/design/mockups/Units.dc.html) in every look: a
card for each of the four unit systems with sample lines, the twelve quantities each with a
list of units, and the note that says what the open project uses, with Use for this project.

It works on the draft of UnitsChoice (flexus.gui.qt.unitschoice): a card sets all twelve rows,
a row changed makes the set Custom, based on the system it was, and OK keeps the draft for
new projects. Like the Appearance page it is laid out as Chrome lays the mockup out
(page_layout), the parts at the box Chrome paints them in, the words on Chrome's baselines.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractButton, QWidget

from ...core import units
from . import icons
from .appearance_page import NAV, RIGHT, TOP, SettingsList, _moved, _OverBox, painted
from .chrome import Themed, paint_ring, shows_ring
from .look import layout_units, paint_bordered, rounded, rule, snapped

LEFT = 236
TITLE = "Units"
INTRO = "Units change only what Flexus shows and what you type. Projects are always saved in SI."
SYSTEM, ALSO, QUANTITIES = "Unit system", "Also in the status bar", "Quantities"
HEAD = "These are the units for new projects."
DEFAULT = "Default"
USE, USED = "Use for this project", "Used for this project"
#: The cards' columns and gap, the quantity grid's gap between columns, a select's width.
CARDS, CARD_GAP, COLUMN_GAP, SELECT = 4, 12, 28, 148
#: A card's inside: padding, its first row, the gap, and a sample's line (mono 11.5).
CARD_PAD, CARD_ROW, CARD_INNER_GAP, SAMPLE_LINE = (7, 12, 8), 18, 4, 14
#: The sample lines of each system: what 36 m, 412.6 kN, 18.4 kN·m and 355 MPa say.
SAMPLES = {
    "SI · kN, m": ("36.00 m", "412.6 kN", "18.4 kN·m", "355 MPa"),
    "SI · N, mm": ("36 000 mm", "412 600 N", "18.4×10⁶ N·mm", "355 N/mm²"),
    "US · kip, ft": ("118.1 ft", "92.76 kip", "13.57 kip·ft", "51.5 ksi"),
    "US · kip, in": ("1417 in", "92.76 kip", "162.9 kip·in", "51.5 ksi"),
}
#: The quantities in the mockup's keys, column by column, each with its units' quantity.
ROWS = (("len", "length"), ("sec", "dim"), ("area", "area"), ("inertia", "inertia"),
        ("disp", "disp"), ("rot", "rotation"), ("force", "force"), ("moment", "moment"),
        ("line", "line_load"), ("stress", "stress"), ("modulus", "modulus"),
        ("density", "density"))
INFO = "info"


def page_layout(look, advance, custom=False, based="", applied=False, note=""):
    """Where the mockup's CSS puts each part of the page in ``look``, in the dialog's client
    px: boxes (QRectF) and where each word starts on its baseline (QPointF), by name, and
    "bottom", where its content ends with its padding under it. ``advance(text, size,
    weight, role)`` is how wide a text is."""
    line, small, ctrl = look.line("fs"), look.line("fsSm"), look.px("ctrlH")
    gap = look.px("qGap")
    parts = {"heading": QPointF(LEFT, look.baseline(TOP, 26, 20, "head")),
             "intro": QPointF(LEFT, look.baseline(TOP + 32, 18))}
    row = TOP + 32 + 18 + 14
    parts["system"] = QPointF(LEFT, look.baseline(row + 2, 14, "lblSize"))
    right = RIGHT
    if custom:
        based_text = f"based on {based}"
        width = advance(based_text, "fsSm", 400)
        parts["based"] = QPointF(right - width, look.baseline(row + (18 - small) / 2, small,
                                                              "fsSm"))
        right -= width + 8
        chip_text = advance("Custom", "fsSm", 600)
        chip_width = 8 + 6 + 6 + chip_text + 8
        chip = QRectF(right - chip_width, row, chip_width, 18)
        parts["chip"] = chip
        parts["chip.dot"] = QRectF(chip.left() + 8, row + 6, 6, 6)
        parts["chip.text"] = QPointF(chip.left() + 20, look.baseline(row + (18 - small) / 2,
                                                                     small, "fsSm"))
    else:
        width = advance(ALSO, "fsSm", 400)
        parts["also"] = QPointF(right - width, look.baseline(row + (18 - small) / 2, small,
                                                             "fsSm"))
    top = row + 18 + 10
    column = (RIGHT - LEFT - (CARDS - 1) * CARD_GAP) / CARDS
    high = CARD_PAD[0] + CARD_ROW + CARD_INNER_GAP + 4 * SAMPLE_LINE + CARD_PAD[2]
    parts["cards"] = QRectF(LEFT, top, RIGHT - LEFT, high)
    for index in range(CARDS):
        x = LEFT + index * (column + CARD_GAP)
        parts[f"card.{index}"] = QRectF(x, top, column, high)
        parts[f"card.{index}.radio"] = QRectF(x + 12, top + 7 + 2, 14, 14)
        parts[f"card.{index}.name"] = QPointF(
            x + 34, look.baseline(top + 7 + layout_units((CARD_ROW - line) / 2), line))
        for k in range(4):
            parts[f"card.{index}.s{k + 1}"] = QPointF(
                x + 34, look.baseline(top + 7 + CARD_ROW + 4 + k * SAMPLE_LINE, SAMPLE_LINE,
                                      11.5, "mono"))
        if index == 0:
            width = advance(DEFAULT, "fsSm", 400)
            parts["card.0.default"] = QPointF(
                x + column - 12 - width,
                look.baseline(top + 7 + layout_units((CARD_ROW - small) / 2), small, "fsSm"))
    caption = top + high + 14
    parts["quantities"] = QPointF(LEFT, look.baseline(caption, 14, "lblSize"))
    grid = caption + 14 + 10
    cell = (RIGHT - LEFT - COLUMN_GAP) / 2
    for number, (key, _quantity) in enumerate(ROWS):
        column_x = LEFT + (number // 6) * (cell + COLUMN_GAP)
        y = grid + (number % 6) * (ctrl + gap)
        parts[f"row.{key}"] = QRectF(column_x, y, cell, ctrl)
        parts[f"select.{key}"] = QRectF(column_x + cell - SELECT, y, SELECT, ctrl)
        parts[f"label.{key}"] = QPointF(
            column_x, look.baseline(y + layout_units((ctrl - line) / 2), line))
    foot = grid + 6 * ctrl + 5 * gap
    parts["rule"] = QRectF(LEFT, foot + 12, RIGHT - LEFT, 1)
    inner = foot + 12 + 1 + 12
    parts["info"] = QRectF(LEFT, inner + 8, 18, 18)
    parts["title"] = QPointF(LEFT + 30, look.baseline(inner, 18))
    parts["note"] = QPointF(LEFT + 30, look.baseline(inner + 18, 16, "fsSm"))
    label = USED if applied else USE
    width = 2 + 24 + advance(label, "fs", 500) + (20 if applied else 0)
    parts["use"] = QRectF(RIGHT - width, inner + (34 - ctrl) / 2, width, ctrl)
    text_x = parts["use"].left() + 13 + (20 if applied else 0)
    parts["use.text"] = QPointF(text_x, look.baseline(
        parts["use"].top() + 1 + layout_units((ctrl - 2 - line) / 2), line))
    parts["bottom"] = inner + 34 + TOP
    return parts


class SystemCard(_OverBox, Themed, QAbstractButton):
    """A unit system's card: a ring (2 px of the accent when it is the draft, else 1 px of the
    border) round a box on the field colour, a radio, the system's name, Default on the first,
    and four sample lines in the mono face. It stands MARGIN px out round its box."""

    MARGIN = 6

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name = name
        self.parts = {}
        self.index = 0
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setAccessibleDescription(", ".join(SAMPLES[name]))
        self.over_box()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        box = self.parts.get("card", QRectF(0, 0, 165, 93))
        return QSize(math.floor(box.width() + 0.5) + 2 * self.MARGIN,
                     math.floor(box.height() + 0.5) + 2 * self.MARGIN)

    def hitButton(self, pos):  # noqa: N802
        return "card" in self.parts and self.parts["card"].contains(QPointF(pos))

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = snapped(painter, parts["card"])
        radius = look.px("thumbR")
        on = self.isChecked()
        spread = 2 if on else 1
        # The ring alone, outside the box, so a field colour that isn't opaque (Midnight's)
        # blends over the dialog and not over the ring.
        ring = rounded(box.adjusted(-spread, -spread, spread, spread),
                       (radius + spread if radius else 0.0,) * 4)
        ring.addPath(rounded(box, (radius,) * 4))
        ring.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(ring, look.color("accent" if on else "border"))
        painter.fillPath(rounded(box, (radius,) * 4), look.color("field"))
        edge = QPainterPath()
        dot = snapped(painter, parts["radio"])
        scale = painter.deviceTransform().m11()
        width = max(1, math.floor((4.5 if on else 1.5) * scale + 1e-6)) / scale
        edge.addEllipse(dot)
        edge.addEllipse(dot.adjusted(width, width, -width, -width))
        edge.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(edge, look.color("accent" if on else "faint"))
        painter.setFont(look.font("fs", 600))
        painter.setPen(look.color("text"))
        painter.drawText(parts["name"], self.name)
        if "default" in parts:
            painter.setFont(look.font("fsSm", 400))
            painter.setPen(look.color("muted"))
            painter.drawText(parts["default"], DEFAULT)
        painter.setFont(look.font(11.5, 400, "mono"))
        painter.setPen(look.color("muted"))
        for k, text in enumerate(SAMPLES[self.name], 1):
            painter.drawText(parts[f"s{k}"], text)
        if shows_ring(self):
            far = self.MARGIN
            paint_ring(painter, box.adjusted(-far, -far, far, far),
                       (radius + far if radius else 0.0,) * 4, look.color("accent"))


class UnitList(SettingsList):
    """A quantity's list of units: SettingsList, its border in the accent while the row is
    what makes the set Custom (``marked``)."""

    def __init__(self, key, quantity, parent=None):
        super().__init__(units.QUANTITIES[quantity], parent)
        self.key, self.quantity = key, quantity
        self.marked = False
        for label in units.OPTIONS[quantity]:
            self.addItem(label)


class UseButton(_OverBox, Themed, QAbstractButton):
    """Use for this project: the draft's units for the open project. Applied, it says Used for
    this project with a check, a little faded, and does nothing."""

    MARGIN = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.box = QRectF()
        self.applied = False
        self.text_at = QPointF()
        self.setText(USE)
        self.over_box()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.box.size().toSize() + QSize(2 * self.MARGIN, 2 * self.MARGIN)

    def hitButton(self, pos):  # noqa: N802
        return not self.applied and self.box.contains(QPointF(pos))

    def paintEvent(self, _event):  # noqa: N802
        if self.box.isEmpty():
            return
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.applied:
            painter.setOpacity(0.75)
        paint_bordered(painter, self.box, look.px("rBtn"), None, look.color("border"), 1.0)
        if self.applied:
            tick = QRectF(self.box.left() + 13, self.box.top() + (self.box.height() - 14) / 2,
                          14, 14)
            icons.paint(painter, snapped(painter, tick), "check", look.color("accentText"))
        painter.setFont(look.font("fs", 500))
        painter.setPen(look.color("text"))
        painter.drawText(self.text_at, self.text())
        if shows_ring(self):
            m = self.MARGIN
            paint_ring(painter, self.box.adjusted(-m, -m, m, m),
                       (look.px("rBtn") + m,) * 4, look.color("accent"))


class UnitsPage(Themed, QWidget):
    """Settings ▸ Units' page, showing and changing ``choice`` (a UnitsChoice)."""

    ORIGIN = QPointF(NAV, 0)

    def __init__(self, choice, parent=None):
        super().__init__(parent)
        self.choice = choice
        self.parts = {}
        self.setAccessibleName(TITLE)
        self.setAccessibleDescription(INTRO)
        self.cards = {}
        for index, name in enumerate(units.SYSTEMS):
            card = SystemCard(name, self)
            card.index = index
            card.clicked.connect(lambda _c=False, name=name: choice.pick(name))
            self.cards[name] = card
        self.lists = {}
        for key, quantity in ROWS:
            box = UnitList(key, quantity, self)
            box.activated.connect(lambda _i, box=box: choice.set_unit(box.quantity,
                                                                      box.currentText()))
            self.lists[key] = box
        self.use = UseButton(self)
        self.use.clicked.connect(choice.apply_to_project)
        choice.changed.connect(self.sync)
        self.sync()

    def controls(self):
        """Its controls in the order Tab takes them."""
        return [*self.cards.values(), *self.lists.values(), self.use]

    def reset(self):
        self.choice.reset()

    def state(self):
        """(custom, based on, applied, the note) as the page shows them."""
        choice = self.choice
        words = choice.project_words()
        title, name = words if words else ("", "")
        applied = choice.applied and choice.project_is_draft
        verb = "now uses" if choice.applied else "uses"
        note = f"The open project, {title}, {verb} {name}." if words else ""
        return choice.draft.system is None, choice.base, applied, note

    def sync(self):
        """Show what the draft is: the card it is checked, the lists' values, which rows make
        it Custom, and the note and button."""
        choice = self.choice
        draft = choice.draft
        for name, card in self.cards.items():
            card.setChecked(name == draft.system)
        base = units.SYSTEMS[choice.base] if choice.base in units.SYSTEMS else units.DEFAULT
        for key, quantity in ROWS:
            box = self.lists[key]
            box.blockSignals(True)
            box.setCurrentIndex(box.findText(draft.label(quantity)))
            box.blockSignals(False)
            box.marked = draft.system is None and draft.label(quantity) != base.label(quantity)
        self.use.setEnabled(not self.state()[2])
        self.use.applied = self.state()[2]
        self.use.setText(USED if self.use.applied else USE)
        self.restyle()
        for widget in (self, *self.lists.values(), *self.cards.values(), self.use):
            widget.update()

    def _advance(self, text, size, weight, role="ui"):
        return QFontMetricsF(self.look.font(size, weight, role)).horizontalAdvance(text)

    def restyle(self):
        look = self.look
        custom, based, applied, note = self.state()
        self.note = note
        self.parts = parts = page_layout(look, self._advance, custom, based, applied, note)
        for card in self.cards.values():
            card_box = parts[f"card.{card.index}"]
            at = painted(card_box).adjusted(-card.MARGIN, -card.MARGIN, card.MARGIN, card.MARGIN)
            card.setGeometry(at.translated(-NAV, 0))
            origin = QPointF(at.topLeft())
            prefix = f"card.{card.index}"
            card.parts = {"card": _moved(card_box, origin), "radio": _moved(
                parts[f"{prefix}.radio"], origin), "name": _moved(parts[f"{prefix}.name"], origin)}
            for k in range(1, 5):
                card.parts[f"s{k}"] = _moved(parts[f"{prefix}.s{k}"], origin)
            if index_default := parts.get(f"{prefix}.default"):
                card.parts["default"] = _moved(index_default, origin)
        for key, _quantity in ROWS:
            box = self.lists[key]
            exact = parts[f"select.{key}"]
            at = painted(exact).adjusted(-box.MARGIN, -box.MARGIN, box.MARGIN, box.MARGIN)
            box.setGeometry(at.translated(-NAV, 0))
            box.box = _moved(exact, QPointF(at.topLeft()))
        use = parts["use"]
        at = painted(use).adjusted(-UseButton.MARGIN, -UseButton.MARGIN, UseButton.MARGIN,
                                   UseButton.MARGIN)
        self.use.setGeometry(at.translated(-NAV, 0))
        self.use.box = _moved(use, QPointF(at.topLeft()))
        self.use.text_at = _moved(parts["use.text"], QPointF(at.topLeft()))
        self.setMinimumHeight(math.ceil(parts["bottom"]))
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-self.ORIGIN)
        system_font, system_text = look.painted_label(SYSTEM)
        quant_font, quant_text = look.painted_label(QUANTITIES)
        custom, based, applied, note = self.state()
        words = [("heading", look.font(20, 600, "head"), "text", TITLE),
                 ("intro", look.font("fs"), "muted", INTRO),
                 ("system", system_font, "muted", system_text),
                 ("quantities", quant_font, "muted", quant_text),
                 ("title", look.font("fs", 600), "text", HEAD),
                 ("note", look.font("fsSm"), "muted", note)]
        if custom:
            words.append(("based", look.font("fsSm"), "muted", f"based on {based}"))
        else:
            words.append(("also", look.font("fsSm"), "muted", ALSO))
        for key, quantity in ROWS:
            words.append((f"label.{key}", look.font("fs"), "text", units.QUANTITIES[quantity]))
        for key, font, color, text in words:
            painter.setFont(font)
            painter.setPen(look.color(color))
            painter.drawText(parts[key], text)
        if custom:
            chip = snapped(painter, parts["chip"])
            painter.fillPath(rounded(chip, (look.px("rChip"),) * 4), look.color("accentSoft"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(look.color("accent"))
            painter.drawEllipse(parts["chip.dot"])
            painter.setFont(look.font("fsSm", 600))
            painter.setPen(look.color("text"))
            painter.drawText(parts["chip.text"], "Custom")
        rule(painter, parts["rule"], look.color("border"))
        icons.paint(painter, snapped(painter, parts["info"]), "about", look.color("muted"))

"""The command search of the title bar (Ctrl+K), drawn to its mockup
(docs/design/mockups/Search.dc.html): a button, "Search commands and model" with the Ctrl K
chip, which becomes the field in place, in the accent with its ring and the Esc chip, with the
results popup under it: Commands, then Model, a rule, and the keys' footer.

What it finds is flexus.app.search's. The window gives ``provider``, which says what there is
to search when the search opens: (the commands, as app.search.Command records, the Browser's
model rows, its study rows). A choice is signalled, ``commandChosen`` with the Command,
``partChosen`` with the Browser's row, ``moreChosen`` with the query, for the window to act on
as a click does; the search closes first and gives the button back. Up and Down move, Enter
chooses, Escape or a press outside closes.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from ...app import search as finding
from . import icons
from .chrome import Themed, paint_ring, shows_ring
from .look import layout_units, paint_bordered, rounded, rule, snapped
from .menus import CHIP_BORDER, CHIP_LINE, chip_width, paint_chip
from .studycard import advance, draw_text

#: The field's width, the room its ring takes round it, and the popup's width and its gap
#: under the field.
WIDTH, RING = 300, 2
POPUP_WIDTH, POPUP_GAP = 460, 4
#: The popup's padding and border; its rows' padding at each side and the gap inside them, and
#: its icons; a heading's height; the rule's margins; the footer's padding and its gaps.
PAD, BORDER = 4, 1
ROW_SIDE, ROW_GAP, ICON = 8, 8, 16
HEADING, RULE_SIDE, RULE_ABOVE = 24, 6, 4
FOOT_TOP, FOOT_BOTTOM, FOOT_LINE, FOOT_GAP, FOOT_WORDS = 4, 3, 18, 14, 4
#: The footer's content is as high as its chips: their line and borders.
#: A key's arrow chip: padding at each side, its arrow's size.
ARROW_PAD, ARROW_W, ARROW_H = 5, 10, 12
IDLE = "Search commands and model"
HINT = "Type a command, or a part of the model."
COMMANDS, MODEL = "Commands", "Model"


def more_text(count):
    """"3 more in the Browser"."""
    return f"{count} more in the Browser"


class SearchEdit(QLineEdit):
    """The field's text: it passes Up, Down, Enter and Escape on, as ``moved`` (+1 or -1),
    ``entered`` and ``escaped``."""

    moved = Signal(int)
    entered = Signal()
    escaped = Signal()
    #: The field lost the keyboard, as Tab, Backtab or an Alt+letter tab shortcut moves it on
    #: (QWidget::event takes those before keyPressEvent), or a click or a window elsewhere.
    focusLost = Signal()

    def focusOutEvent(self, event):  # noqa: N802 (Qt's name)
        super().focusOutEvent(event)
        self.focusLost.emit()

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.escaped.emit()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.moved.emit(1 if key == Qt.Key.Key_Down else -1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit()
        else:
            super().keyPressEvent(event)


class SearchPopup(Themed, QWidget):
    """The results popup. ``show_results(results, selected)`` draws them; ``items`` are the
    rows that can be chosen, in order (the hits, then the "more" row), ``selected`` the one
    the keyboard or pointer is on. ``hovered(i)`` and ``chosen(i)`` say what the pointer did."""

    hovered = Signal(int)
    chosen = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName("Results")
        self.results = finding.Results("")
        self.items = []
        self.selected = 0
        self.lines = []
        self.hide()

    # ---- what it shows --------------------------------------------------------------------
    def show_results(self, results, selected=0):
        """Show ``results`` (app.search.Results), row ``selected`` selected."""
        self.results = results
        self.items = [*results.hits, *(["more"] if results.more else [])]
        self.selected = min(max(selected, 0), max(len(self.items) - 1, 0))
        self._lay_out()

    def _lay_out(self):
        """Where each line of the popup is, from the top: ("heading", text), ("hit", i, hit),
        ("more", i), ("note", text), ("rule",) and ("foot",), each with its top and height."""
        look = self.look
        row = round(look.px("rowH"))
        lines, y = [], BORDER + PAD
        results = self.results

        def add(kind, high, *info):
            nonlocal y
            lines.append((kind, y, high, *info))
            y += high

        index = 0
        for heading, hits in ((COMMANDS, results.commands), (MODEL, results.parts)):
            if not hits:
                continue
            add("heading", HEADING, heading)
            for hit in hits:
                add("hit", row, index, hit)
                index += 1
        if results.more:
            add("more", row, index)
        if not results:
            note = HINT if not finding.words(results.query) else (
                f"Nothing matches “{results.query.strip()}”.")
            add("note", row, note)
        y += RULE_ABOVE
        lines.append(("rule", y, 1))
        y += 1 + RULE_ABOVE
        add("foot", FOOT_TOP + FOOT_LINE + 2 * CHIP_BORDER + FOOT_BOTTOM)
        self.lines = lines
        self.setFixedSize(POPUP_WIDTH, y + PAD + BORDER)
        self.update()

    def line_rect(self, line):
        return QRectF(BORDER + PAD, line[1], POPUP_WIDTH - 2 * (BORDER + PAD), line[2])

    def row_rect(self, index):
        """The box of the choosable row ``index``, or None."""
        for line in self.lines:
            if line[0] in ("hit", "more") and line[3] == index:
                return self.line_rect(line)
        return None

    def _index_at(self, point):
        for line in self.lines:
            if line[0] in ("hit", "more") and self.line_rect(line).contains(QPointF(point)):
                return line[3]
        return None

    # ---- the pointer ----------------------------------------------------------------------
    def mouseMoveEvent(self, event):  # noqa: N802
        index = self._index_at(event.position().toPoint())
        if index is not None and index != self.selected:
            self.hovered.emit(index)

    def mousePressEvent(self, event):  # noqa: N802
        index = self._index_at(event.position().toPoint())
        if index is not None:
            self.chosen.emit(index)

    # ---- painting -------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("panel"),
                       look.color("border"), BORDER)
        for line in self.lines:
            kind = line[0]
            if kind == "heading":
                self._paint_heading(painter, line)
            elif kind == "hit":
                self._paint_hit(painter, line, line[3] == self.selected)
            elif kind == "more":
                self._paint_more(painter, line, line[3] == self.selected)
            elif kind == "note":
                self._paint_note(painter, line)
            elif kind == "rule":
                rule(painter, QRectF(BORDER + PAD + RULE_SIDE, line[1],
                                     POPUP_WIDTH - 2 * (BORDER + PAD + RULE_SIDE), 1),
                     look.color("border"))
            else:
                self._paint_foot(painter, line)

    def _paint_heading(self, painter, line):
        look = self.look
        font, text = look.painted_label(line[3])
        box = self.line_rect(line)
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        size = look.px("lblSize")
        painter.drawText(QPointF(box.left() + ROW_SIDE, look.baseline(
            box.top() + layout_units((HEADING - 14) / 2), 14, size)), text)

    def _fill(self, painter, box, on):
        look = self.look
        if on:
            painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                             look.color("accentSoft"))

    def _paint_hit(self, painter, line, on):
        look = self.look
        hit = line[4]
        box = self.line_rect(line)
        self._fill(painter, box, on)
        faded = not hit.enabled
        ink = "faint" if faded else "text"
        icon_at = QRectF(box.left() + ROW_SIDE, box.top() + (box.height() - ICON) / 2, ICON,
                         ICON)
        if hit.icon:
            icons.paint(painter, snapped(painter, icon_at), hit.icon,
                        look.color("faint" if faded else "accent" if on else "muted"))
        x = icon_at.right() + ROW_GAP
        right = box.right() - ROW_SIDE
        high = box.height()
        chip_left = right
        if hit.shortcut:
            chip = paint_chip(painter, look, hit.shortcut, right,
                              box.top() + (high - CHIP_LINE - 2 * CHIP_BORDER) / 2)
            chip_left = chip.left() - ROW_GAP
        line_px = look.line(12.5)
        small = look.px("fsSm")
        small_line = look.line("fsSm")
        side = hit.right
        side_width = 0.0
        # The muted text at the right keeps what it needs, up to 55 % of the row, and the name
        # the rest, cut short with an ellipsis.
        limit = 0.55 * (chip_left - x)
        if side:
            side_width = min(advance(look, side, small, 400), limit)
            shown = self._elide(side, side_width, small, 400)
            draw_text(painter, look, shown, chip_left - side_width, look.baseline(
                box.top() + layout_units((high - small_line) / 2), small_line, small),
                small, 400, "ui", "muted")
            chip_left -= side_width + ROW_GAP
        top = look.baseline(box.top() + layout_units((high - line_px) / 2), line_px, 12.5)
        base_weight = 500 if on else 400
        match_weight = 700 if on else 600
        room = chip_left - x
        self._paint_name(painter, hit, x, top, room, base_weight, match_weight, ink)

    def _elide(self, text, width, size, weight):
        look = self.look
        if advance(look, text, size, weight) <= width:
            return text
        while text and advance(look, text + "…", size, weight) > width:
            text = text[:-1]
        return text + "…"

    def _paint_name(self, painter, hit, x, base, room, weight, match_weight, ink):
        """The name, its matched letters heavier, cut short where it passes ``room``."""
        look = self.look
        label = hit.label
        if advance(look, label, 12.5, match_weight if hit.spans else weight) > room:
            label = self._elide(label, room, 12.5, match_weight if hit.spans else weight)
        cuts, last = [], 0
        for start, end in hit.spans:
            cuts += [(label[last:start], weight), (label[start:end], match_weight)]
            last = end
        cuts.append((label[last:], weight))
        for text, heavy in cuts:
            if text:
                draw_text(painter, look, text, x, base, 12.5, heavy, "ui", ink)
                x += advance(look, text, 12.5, heavy)

    def _paint_more(self, painter, line, on):
        look = self.look
        box = self.line_rect(line)
        self._fill(painter, box, on)
        line_px = look.line(12.5)
        draw_text(painter, look, more_text(self.results.more),
                  box.left() + ROW_SIDE + ICON + ROW_GAP,
                  look.baseline(box.top() + layout_units((box.height() - line_px) / 2),
                           line_px, 12.5), 12.5, 500 if on else 400, "ui", "muted")

    def _paint_note(self, painter, line):
        look = self.look
        box = self.line_rect(line)
        line_px = look.line(12.5)
        draw_text(painter, look, line[3], box.left() + ROW_SIDE, look.baseline(
            box.top() + layout_units((box.height() - line_px) / 2), line_px, 12.5),
            12.5, 400, "ui", "muted")

    def _paint_foot(self, painter, line):
        look = self.look
        box = self.line_rect(line)
        top = box.top() + FOOT_TOP
        x = box.left() + ROW_SIDE
        chip_high = CHIP_LINE + 2 * CHIP_BORDER
        for name in ("keyUp", "keyDown"):
            width = ARROW_W + 2 * (ARROW_PAD + CHIP_BORDER)
            chip = QRectF(x, top, width, chip_high)
            paint_bordered(painter, chip, look.px("rSm"), look.color("panelAlt"),
                           look.color("border"))
            arrow = QRectF(chip.left() + CHIP_BORDER + ARROW_PAD,
                           chip.top() + (chip_high - ARROW_H) / 2, ARROW_W, ARROW_H)
            # Stroked 2 on the 20 grid, scaled with it to 10 by 12: as the mockup's arrow.
            icons.paint(painter, arrow, name, look.color("muted"), stroke=2 * ARROW_W / 20)
            x = chip.right() + (FOOT_WORDS if name == "keyUp" else 0)
        for word, key in (("to move", None), ("to run or select", "Enter"),
                          ("to close", "Esc")):
            if key:
                x += FOOT_GAP
                chip = paint_chip(painter, look, key, x + chip_width(look, key), top)
                x = chip.right()
            x += FOOT_WORDS
            draw_text(painter, look, word, x, look.baseline(top + CHIP_BORDER, FOOT_LINE, 11),
                      11, 400, "ui", "muted")
            x += advance(look, word, 11, 400)


class SearchBox(Themed, QWidget):
    """The title bar's search: the button, and in its place the field it opens as, with its
    popup (``popup``) over the window under it. It is 300 px wide and as high as the look's
    controls, standing RING px out on every side, for the ring of the field's focus.

    ``provider()`` gives what to search (see the module). ``active`` says whether the field
    is open; ``results`` and ``selected`` are what the popup shows."""

    commandChosen = Signal(object)
    partChosen = Signal(object)
    moreChosen = Signal(str)
    closed = Signal()

    def __init__(self, provider=None, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.active = False
        self.results = finding.Results("")
        self.selected = 0
        self._data = ((), (), ())
        # Ctrl+K and a click open it; Tab goes along the tabs, Run and the ribbon as before.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setAccessibleName(f"{IDLE} (Ctrl+K)")
        self.edit = SearchEdit(self)
        self.edit.setFrame(False)
        self.edit.setStyleSheet("QLineEdit { background: transparent; border: none; "
                                "padding: 0; min-height: 0; }")
        self.edit.setAccessibleName(IDLE)
        self.edit.hide()
        self.edit.textChanged.connect(self._typed)
        self.edit.moved.connect(self.move_selection)
        self.edit.entered.connect(self.choose)
        self.edit.escaped.connect(self.close_search)
        # The popup can't take the keyboard (NoFocus), so losing it is leaving the search.
        self.edit.focusLost.connect(lambda: self.close_search(focus=False))
        self.popup = SearchPopup(None)
        self.popup.hovered.connect(self._hover)
        self.popup.chosen.connect(self._choose_at)

    # ---- size and parts -------------------------------------------------------------------
    def box(self):
        """Where the field is in the widget."""
        return QRectF(RING, RING, WIDTH, self.look.px("ctrlH"))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(WIDTH + 2 * RING, round(self.look.px("ctrlH")) + 2 * RING)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def restyle(self):
        self.setFixedSize(self.sizeHint())
        look = self.look
        self.edit.setFont(look.font("fs"))
        box = self.box()
        left = box.left() + 10 + ICON + ROW_GAP
        chip = chip_width(look, "Esc")
        right = box.right() - 1 - 5 - chip - ROW_GAP
        high = look.line("fs")
        self.edit.setGeometry(round(left), round(box.top() + (box.height() - high) / 2),
                              round(right - left), round(high))
        self.popup.set_look(look)
        if self.active:
            self._place_popup()

    def set_look(self, look):
        super().set_look(look)
        self.popup.set_look(look)

    # ---- opening and closing --------------------------------------------------------------
    def activate(self):
        """Turn the button into the field, with the keyboard, and list nothing until there is
        something typed. Takes what there is to search from ``provider`` now."""
        if self.active:
            self.edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return
        self._data = self.provider() if self.provider is not None else ((), (), ())
        self.active = True
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAccessibleName("")
        self.edit.clear()
        self.edit.show()
        self.edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.selected = 0
        self.results = finding.Results("")
        self._show_popup()
        QApplication.instance().installEventFilter(self)
        self.update()

    def close_search(self, focus=True):
        """Close the popup and give the button back, the keyboard to where it was before if
        ``focus``."""
        if not self.active:
            return
        self.active = False
        QApplication.instance().removeEventFilter(self)
        self.popup.hide()
        self.edit.hide()
        self.edit.blockSignals(True)
        self.edit.clear()
        self.edit.blockSignals(False)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setAccessibleName(f"{IDLE} (Ctrl+K)")
        if focus:
            self.clearFocus()
            window = self.window()
            if window is not None:
                window.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update()
        self.closed.emit()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            point = event.globalPosition().toPoint()
            inside = self.rect().contains(self.mapFromGlobal(point)) or (
                self.popup.isVisible() and self.popup.rect().contains(
                    self.popup.mapFromGlobal(point)))
            if not inside:
                self.close_search(focus=False)
        elif event.type() == QEvent.Type.WindowDeactivate and watched is self.window():
            self.close_search(focus=False)
        return False

    # ---- the pointer on the button --------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        if not self.active and event.button() == Qt.MouseButton.LeftButton:
            self.activate()
        else:
            super().mousePressEvent(event)

    # ---- what is searched, and shown ------------------------------------------------------
    def _typed(self, text):
        commands, rows, studies = self._data
        self.results = finding.search(text, commands, rows, studies)
        self.selected = 0
        self._show_popup()

    def _show_popup(self):
        self.popup.show_results(self.results, self.selected)
        self._place_popup()
        self.popup.show()
        self.popup.raise_()

    def _place_popup(self):
        """4 px under the field, its right edge on the field's, over the window."""
        window = self.window()
        if self.popup.parent() is not window:
            self.popup.setParent(window)
        box = self.box()
        right = self.mapTo(window, box.toRect().bottomRight())
        self.popup.move(right.x() + 1 - POPUP_WIDTH,
                        right.y() + 1 + POPUP_GAP)

    def move_selection(self, step):
        """Select the next row (+1) or the one before (-1), round the end to the start."""
        count = len(self.popup.items)
        if count:
            self.selected = (self.selected + step) % count
            self.popup.selected = self.selected
            self.popup.update()

    def _hover(self, index):
        self.selected = index
        self.popup.selected = index
        self.popup.update()

    def _choose_at(self, index):
        self.selected = index
        self.choose()

    def choose(self):
        """Choose the selected row: the search closes, then the choice is signalled."""
        items = self.popup.items
        if not items:
            return
        item = items[min(self.selected, len(items) - 1)]
        query = self.edit.text().strip()
        self.close_search()
        if item == "more":
            self.moreChosen.emit(query)
        elif item.kind == "command":
            # Whether it is on is the window's to say, as it is when it is chosen.
            self.commandChosen.emit(item.ref)
        else:
            self.partChosen.emit(item.ref)

    # ---- painting -------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = self.box()
        radius = look.px("r")
        if self.active:
            paint_bordered(painter, box.adjusted(-RING, -RING, RING, RING), radius + RING,
                           None, look.color("accentRing"), RING)
        paint_bordered(painter, box, radius, look.color("field"),
                       look.color("accent" if self.active else "border"))
        icon = QRectF(box.left() + 10, box.top() + (box.height() - ICON) / 2, ICON, ICON)
        icons.paint(painter, snapped(painter, icon), "search", look.color("muted"))
        chip_text = "Esc" if self.active else "Ctrl K"
        chip_top = box.top() + (box.height() - CHIP_LINE - 2 * CHIP_BORDER) / 2
        paint_chip(painter, look, chip_text, box.right() - 1 - 5, chip_top)
        if not self.active:
            line = look.line("fs")
            draw_text(painter, look, IDLE, box.left() + 10 + ICON + ROW_GAP, look.baseline(
                box.top() + layout_units((box.height() - line) / 2), line, look.px("fs")),
                look.px("fs"), 400, "ui", "muted")
        if shows_ring(self) and not self.active:
            paint_ring(painter, box, (radius,) * 4, look.color("accent"))


__all__ = ["SearchBox", "SearchEdit", "SearchPopup", "more_text"]

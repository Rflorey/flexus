"""The Properties panel, read-only, as the mockups draw it (docs/design/mockups/Main.dc.html,
Dynamics.dc.html, Multibody.dc.html): the head, then the sections of rows that
flexus.app.inspector lists for whatever is selected, then Study settings with Edit.

The panel scrolls when it is taller than the window, under the card's own "Properties" header,
which stays put. Every section folds, by its heading: Study settings by its chevron, as the
mockups draw it, the others by their headings, which show a chevron at their right while the
pointer or the keyboard is on them, or while they are folded; which sections are folded is
kept for each kind of thing selected, for the session. Every cell's text can be selected with
the mouse, Ctrl+C copies the selection, or with none, the panel's rows as tab-separated text
(flexus.app.inspector.copy_text), and each row is named for a screen reader, "N: −412.6 kN".
"""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QGuiApplication, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

from ...app import inspector
from . import icons
from .chrome import GhostButton, Themed, text_width
from .look import paint_box
from .study import is_number, wrapped

#: The share of a table's width that the mockups give its first column, and where its values'
#: column ends: after the next 25 %.
FIRST_COLUMN, VALUES_END = 0.32, 0.57
#: A line's height in the mockups' tables, and in a label's second line, in px.
LINE = 18
#: The height of a row of the Results table, in px.
RESULT_ROW = 26
#: What a part of a row indents by, as the mockups' Multibody Results does.
INDENT = 12
#: A chip's height, and the room around its dot and text.
CHIP = 20
#: The labels' subscripts, as the mockups write M<sub>y</sub>: M, V, F, u and r with an axis.
SUBSCRIPT = re.compile(r"^([MVFur])([xyz])\b(.*)$")


def mixed_line(look):
    """How high a line of 18 px holds a mono value among text in the look's UI font, which
    browsers lay out as: each font's baseline sits in its own 18 px box (the half left over
    taken down to the px above), and the line is as high as both boxes stacked on their
    baselines. Daylight, Graphite and Midnight's JetBrains Mono, which reaches a px lower
    than Inter, makes it 19; Drafting's Plex Mono, 18."""
    tops = []
    for role in ("ui", "mono"):
        above, below = look.reach("fs", role)
        tops.append(math.floor((LINE - above - below) / 2) + above)
    return max(tops) + max(LINE - top for top in tops)


def _tint(widget, key, look):
    pal = widget.palette()
    pal.setColor(widget.foregroundRole(), look.color(key))
    widget.setPalette(pal)


class Text(QLabel):
    """One line of a row's text, its text selectable with the mouse. ``fitted`` shortens
    what is too wide for its place to end in an ellipsis, with the whole of it in its tip."""

    def __init__(self, parent, text, font, color, look, align=Qt.AlignmentFlag.AlignLeft,
                 sub=False):
        super().__init__(parent)
        self.full, self.look = text, look
        self.setFont(font)
        _tint(self, color, look)
        self.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        self.setContentsMargins(0, 0, 0, 0)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        match = SUBSCRIPT.match(text) if sub else None
        if match:
            size = round(0.75 * look.px("fs"), 2)
            self.setTextFormat(Qt.TextFormat.RichText)
            rest = match[3].replace(" ", "&nbsp;")
            self.setText(f'{match[1]}<sub style="font-size:{size}px">{match[2]}</sub>{rest}')
        else:
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setText(text)
        self.setAccessibleName(text)

    def fitted(self, width):
        """Shorten the text to ``width`` px, and give it its place's room."""
        if self.textFormat() == Qt.TextFormat.PlainText and width > 0:
            shown = QFontMetricsF(self.font()).elidedText(
                self.full, Qt.TextElideMode.ElideRight, width)
            if shown != self.text():
                self.setText(shown)
            self.setToolTip(self.full if shown != self.full else "")
        return self


class FieldBox(Text):
    """A box as the mockups' selects and inputs are, read-only here and without the chevron:
    the look's field colour, a 1 px border, the look's corners, its text in 8 px."""

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        paint_box(painter, QRectF(self.rect()), look, fill=look.color("field"),
                  border="border", widths=1, corners=look.px("r"))
        painter.end()
        super().paintEvent(event)


class Chip(QWidget):
    """A chip as the mockups' Status is: 20 px high, the soft accent, a dot in the accent and
    the text, small and heavy."""

    def __init__(self, parent, text, look):
        super().__init__(parent)
        self.look, self.text = look, text
        self.font_ = look.font("fsSm", 600)
        self.setAccessibleName(text)
        self.setFixedSize(round(6 + 6 + 4 + text_width(self.font_, text) + 6 + 0.49), CHIP)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill=look.color("accentSoft"), corners=look.px("rChip"))
        painter.setBrush(look.color("accent"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(6, rect.center().y() - 3, 6, 6))
        painter.setFont(self.font_)
        painter.setPen(look.color("text"))
        painter.drawText(rect.adjusted(16, 0, -6, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text)


class IconTile(Themed, QWidget):
    """The tile that heads the Properties panel: 32 px, the soft accent, its icon in the
    accent."""

    icon = "member"

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill=look.color("accentSoft"), corners=look.px("r"))
        box = QRectF(0, 0, 18, 18)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon, look.color("accent"))


class Rule(Themed, QWidget):
    """A 1 px rule across a panel, in the look's border colour."""

    def paintEvent(self, _event):  # noqa: N802
        QPainter(self).fillRect(self.rect(), self.look.color("border"))


class Heading(GhostButton):
    """A section's title, which folds the section: checked while it shows. As the mockups
    draw Study settings (``toggle``), a chevron, 14 px, pointing down while the section shows
    and right while it is folded, then 6 px on, the title in the look's label font, all
    muted. Any other section's title is drawn as the mockups draw it, without a chevron,
    its ``qualifier`` after it ("Results at" λ = 0.90), and shows its chevron at its right
    while the pointer or the keyboard is on it, or while it is folded. As the chrome's
    buttons, Tab reaches it, Space or Enter folds and unfolds, and it shows the keyboard's
    ring while the keyboard put it there."""

    def __init__(self, section, toggle, parent=None):
        title = section.title
        super().__init__("chevD", f"Show or hide {title.lower()}", 30, 14, "rBtn", parent)
        self.section, self.toggle_style = section, toggle
        self.title = title
        self.setMinimumSize(0, 0)  # as wide as its title (sizeHint), not GhostButton's square
        self.setMaximumSize(16777215, 16777215)
        self.setCheckable(True)
        self.setChecked(True)
        self.setAccessibleName(f"{title} {section.qualifier}".strip())
        self.setAccessibleDescription("expanded")
        self.toggled.connect(lambda on: self.setAccessibleDescription(
            "expanded" if on else "folded"))

    def _title(self):
        return self.look.label_text(self.title)

    def sizeHint(self):  # noqa: N802
        look = self.look
        width = text_width(look.label_font(600), self._title())
        return QSize(round((14 + 6 + width if self.toggle_style else width) + 0.49),
                     30 if self.toggle_style else 14)

    def ring(self):
        box, corners, color = super().ring()
        return box.adjusted(-2, -2, 2, 2) if not self.toggle_style else box, corners, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        muted = look.color("muted")
        if self.toggle_style:
            icons.paint(painter, QRectF(0, rect.center().y() - 7, 14, 14),
                        "chevD" if self.isChecked() else "chevR", muted)
            painter.setFont(look.label_font(600))
            painter.setPen(muted)
            painter.drawText(rect.adjusted(20, 0, 0, 0),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             self._title())
            return
        left = round(look.px("padX"))
        font = look.label_font(600)
        painter.setFont(font)
        painter.setPen(muted)
        line = QRectF(left, 0, rect.width() - left, rect.height())
        painter.drawText(line, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         self._title())
        x = left + text_width(font, self._title()) + 6
        if self.section.qualifier:
            if not self.section.at:
                painter.setPen(look.color("faint"))
                painter.drawText(QRectF(x, 0, 20, rect.height()),
                                 Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                 "·")
                x += text_width(font, "·") + 6
            painter.setFont(look.font(11.5, 500, "mono"))
            painter.setPen(muted)
            painter.drawText(QRectF(x, 0, rect.width() - x, rect.height()),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             self.section.qualifier)
        if self._hovered() or self.hasFocus() or not self.isChecked():
            icons.paint(painter, QRectF(rect.width() - left - 14, rect.center().y() - 7, 14, 14),
                        "chevD" if self.isChecked() else "chevR", muted)


class EditButton(GhostButton):
    """Edit, at the right of Study settings: a small bordered button, the sliders icon and
    "Edit", 24 px high."""

    def __init__(self, parent=None):
        super().__init__("sliders", "Edit the study's settings", 24, 14, "rBtn", parent)
        self.setText("Edit")
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)

    def sizeHint(self):  # noqa: N802
        width = 8 + 14 + 6 + text_width(self.look.font("fsSm", 500), "Edit") + 8 + 2
        return QSize(round(width + 0.49), 24)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        fill = look.color("panelAlt") if self._hovered() else None
        paint_box(painter, rect, look, fill=fill, border="border", widths=1,
                  corners=look.px("rBtn"))
        icons.paint(painter, QRectF(9, rect.center().y() - 7, 14, 14), "sliders",
                    look.color("muted"))
        painter.setFont(look.font("fsSm", 500))
        painter.setPen(look.color("text" if self.isEnabled() else "faint"))
        painter.drawText(rect.adjusted(29, 0, -8, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Edit")


# ---- the rows --------------------------------------------------------------------------------

class Row:
    """One line (flexus.app.inspector.Line) of a section, as a container widget holding its
    cells, which place() lays out in ``width`` px from ``y`` and gives its height."""

    def __init__(self, body, line):
        self.body, self.line = body, line
        self.look = body.look
        self.box = QWidget(body)
        self.box.setAccessibleName(self.name())
        self.cells = []
        self._placed = None  # (inner, look) the cells are laid out for

    def name(self):
        """What a screen reader says of the row: "N: −412.6 kN", "Position: 0, 0, 3 m"."""
        line = self.line
        value = ", ".join(line.values)
        unit = f" {line.unit}" if line.unit else ""
        note = f", {line.note}" if line.note else ""
        return (f"{line.label}: " if line.label else "") + f"{value}{unit}{note}"

    def clear(self):
        for cell in self.cells:
            cell.setParent(None)
            cell.deleteLater()
        self.cells = []

    def _cell(self, text, font, color, rect, align=Qt.AlignmentFlag.AlignLeft, *, box=False,
              sub=False):
        cls = FieldBox if box else Text
        cell = cls(self.box, text, font, color, self.look, align, sub)
        x, y, w, h = rect
        cell.setGeometry(round(x), round(y), max(0, round(x + w) - round(x)), round(h))
        if box:
            cell.setContentsMargins(9, 0, 9, 0)
        else:
            cell.fitted(w)
        cell.show()
        self.cells.append(cell)
        return cell

    def place(self, x, y, inner):
        """Lay the row out at (x, y) in ``inner`` px: its height."""
        if self._placed is None or self._placed[:2] != (inner, self.look):
            self.clear()
            height = getattr(self, f"_{self.line.kind}")(inner)
            self._placed = (inner, self.look, height)
        height = self._placed[2]
        self.box.setGeometry(x, y, inner, height)
        self.box.show()
        return height

    # -- the stack of the DEFINITION: a label, then what it holds, a control's height high --
    def _label_cell(self, inner, height, line_height=None):
        look = self.look
        first = FIRST_COLUMN * inner - 8
        return self._cell(self.line.label, look.font("fs"), "muted",
                          (0, 0, first, line_height or height))

    def _value_x(self, inner):
        return FIRST_COLUMN * inner

    def _box(self, inner):
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        self._label_cell(inner, height)
        x = self._value_x(inner)
        self._cell(line.values[0], look.font("fs"), "text", (x, 0, inner - x, height),
                   box=True)
        return height

    def _boxes(self, inner):
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        self._label_cell(inner, height)
        x = self._value_x(inner)
        right, tail = inner, None
        if line.unit:
            font = look.font("fsSm")
            width = text_width(font, line.unit)
            tail = (line.unit, font, (inner - width, 0, width + 1, height))
            right = inner - width - (4 if len(line.values) > 1 else 8)  # the mockups' gaps
        count = len(line.values)
        gap = 4
        each = (right - x - gap * (count - 1)) / count
        font = look.font("fs", 400, "mono")
        for index, value in enumerate(line.values):
            self._cell(value, font, "text", (x + index * (each + gap), 0, each, height),
                       Qt.AlignmentFlag.AlignRight, box=True)
        if tail:  # last, as a screen reader reads it: the label, the boxes, then the unit
            self._cell(tail[0], tail[1], "muted", tail[2])
        return height

    def _chip(self, inner):
        look = self.look
        height = round(look.px("ctrlH"))
        self._label_cell(inner, height)
        chip = Chip(self.box, self.line.values[0], look)
        chip.move(round(self._value_x(inner)), (height - CHIP) // 2)
        chip.show()
        self.cells.append(chip)
        return height

    def _plain(self, inner):
        look, line = self.look, self.line
        control = round(look.px("ctrlH"))
        x = self._value_x(inner) + 9
        font = look.font("fs", 400, "mono" if line.mono else "ui")
        value = f"{line.values[0]} {line.unit}" if line.unit else line.values[0]
        lines = wrapped(font, value, inner - x)
        if len(lines) == 1 and not line.note:
            self._label_cell(inner, control)
            self._cell(lines[0], font, "text", (x, 0, inner - x, control))
            return control
        self._label_cell(inner, control, LINE)
        for index, text in enumerate(lines):
            self._cell(text, font, "text", (x, index * LINE, inner - x, LINE))
        top = len(lines) * LINE
        if line.note:
            self._cell(line.note, look.font("fsSm"), "muted", (x, top, inner - x, 16))
            top += 16
        return max(control, top)

    # -- the tables: results, settings, notes --
    def _result(self, inner):
        """A row of the Results table: 26 px high, its name muted in the first 32 % of the
        width, its value in the mono font right-aligned in the next 25 %, and its unit, small
        and muted, 8 px past that. What is too long for its column wraps to lines of 18 px,
        and the row grows to hold them (the mockups' tables wrap too)."""
        look, line = self.look, self.line
        indent = INDENT if line.indent else 0
        first, end = FIRST_COLUMN * inner, VALUES_END * inner
        name_font, unit_font = look.font("fs"), look.font("fsSm")
        unit = " · ".join(part for part in (line.unit, line.note) if part)
        names = wrapped(name_font, line.label, first - indent)
        units_ = wrapped(unit_font, unit, max(1.0, inner - end - 8)) if unit else []
        lines = max(len(names), len(units_), 1)
        if lines == 1:
            height, top, each = RESULT_ROW, 0, RESULT_ROW
        else:
            height, top, each = 8 + LINE * lines, 4, LINE
        if len(names) == 1:
            self._cell(line.label, name_font, "muted", (indent, 0, first - indent, each),
                       sub=True)
        else:
            for index, text in enumerate(names):
                self._cell(text, name_font, "muted",
                           (indent, top + index * LINE, first - indent, LINE))
        self._cell(line.values[0], look.font("fs", 600 if line.strong else 400, "mono"), "text",
                   (first, top, end - first, each), Qt.AlignmentFlag.AlignRight)
        for index, text in enumerate(units_):
            self._cell(text, unit_font, "muted",
                       (end + 8, top + index * LINE, max(0.0, inner - end - 8), each))
        return height

    def _setting(self, inner):
        look, line = self.look, self.line
        first = FIRST_COLUMN * inner
        value = line.values[0]
        value_font = look.font("fs", 400, "mono" if is_number(value) else "ui")
        titles = wrapped(look.font("fs"), line.label, first - 8)
        values = wrapped(value_font, value, inner - first - 9)
        for index, text in enumerate(titles):
            self._cell(text, look.font("fs"), "muted", (0, 4 + index * LINE, first - 8, LINE))
        for index, text in enumerate(values):
            self._cell(text, value_font, "text",
                       (first + 9, 4 + index * LINE, inner - first - 9, LINE))
        height = 8 + LINE * max(len(titles), len(values))
        if is_number(value) and len(values) >= len(titles):
            height += mixed_line(look) - LINE  # a mono value makes its line a px taller
        return height

    def _text(self, inner):
        look = self.look
        font = look.font("fsSm")
        lines = wrapped(font, self.line.values[0], inner)
        for index, text in enumerate(lines):
            self._cell(text, font, "muted", (0, index * LINE, inner, LINE))
        return LINE * len(lines)


class SectionView:
    """A section of the panel: its rule above, its heading, and its rows."""

    def __init__(self, body, section):
        self.section, self.key = section, section.key
        look = body.look
        self.rule = Rule(body)
        self.rule.set_look(look)
        self.heading = Heading(section, section.edit, body)
        self.heading.set_look(look)
        self.rule.show()
        self.heading.show()
        self.rows = [Row(body, line) for line in section.lines]
        # What a folded section says in a line, as the mockups' folded Study settings does.
        self.summary = (Row(body, inspector.Line("text", "", (section.summary,)))
                        if section.summary else None)

    def drop(self):
        for row in self.rows + ([self.summary] if self.summary else []):
            row.clear()
            row.box.setParent(None)
            row.box.deleteLater()
        for widget in (self.rule, self.heading):
            widget.setParent(None)
            widget.deleteLater()


class DocBody(Themed, QWidget):
    """What the panel scrolls: the head and the sections of the Doc it shows, laid out as the
    mockups lay them out (Main.dc.html's Properties), from the top: the head 6 px down and
    12 px over a rule; each section 16 px in from its rules, its title 14 px high; Study
    settings 8 px under its rule, a header row 30 px high with Edit at its right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.folded = {}  # kind of thing selected -> the keys of the sections folded
        self.tile = IconTile(self)
        self.title = Text(self, "", self.look.font(16), "text", self.look)
        self.subtitle = Text(self, "", self.look.font("fsSm"), "muted", self.look)
        self.hint = QLabel("Click a node or member in the 3D view to see it here.", self)
        self.hint.setWordWrap(True)
        self.edit = EditButton(self)
        self.sections = []
        self.setMinimumWidth(0)

    # -- what it shows --
    def show_doc(self, doc):
        """Show ``doc`` (flexus.app.inspector.Doc)."""
        self.doc = doc
        self._rebuild()

    def _rebuild(self):
        for view in self.sections:
            view.drop()
        self.sections = []
        doc = self.doc
        if doc is None:
            return
        self.tile.icon = doc.icon or "member"
        self.tile.update()
        self._style_head(doc)
        for section in doc.sections:
            view = SectionView(self, section)
            view.heading.setChecked(section.key not in self.folded.get(doc.kind, ()))
            view.heading.toggled.connect(lambda on, key=section.key: self._fold(key, not on))
            self.sections.append(view)
        self.edit.raise_()
        self._lay_out()

    def _style_head(self, doc):
        look = self.look
        self.title.full = doc.title
        self.title.setText(doc.title)
        self.title.setAccessibleName(doc.title)
        self.subtitle.full = doc.subtitle
        self.subtitle.setText(doc.subtitle)
        self.subtitle.setAccessibleName(doc.subtitle)
        self.hint.setFont(look.font("fsSm", 400))
        _tint(self.hint, "muted", look)
        self.title.setFont(look.font(16, 600, "head"))
        _tint(self.title, "text", look)
        self.subtitle.setFont(look.font("fsSm", 400))
        _tint(self.subtitle, "muted", look)

    def _fold(self, key, folded):
        keys = self.folded.setdefault(self.doc.kind, set())
        (keys.add if folded else keys.discard)(key)
        self._lay_out()

    def is_folded(self, key):
        return key in self.folded.get(self.doc.kind if self.doc else None, ())

    def view(self, key):
        """The section with ``key``, or None."""
        return next((v for v in self.sections if v.key == key), None)

    # -- laying out --
    def restyle(self):
        self._rebuild()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._lay_out()

    def event(self, event):
        # A part's size changed (its updateGeometry), as when it takes a new look after the
        # panel has: the body has no layout of its own to place it again.
        if event.type() == QEvent.Type.LayoutRequest:
            self._lay_out()
        return super().event(event)

    def _lay_out(self):
        doc = self.doc
        if doc is None:
            return
        look = self.look
        pad = round(look.px("padX"))
        width = self.width()
        inner = max(0, width - 2 * pad)
        shown = not doc.hint
        for widget in (self.tile, self.title, self.subtitle):
            widget.setVisible(shown)
        self.hint.setVisible(doc.hint)
        y = 6 + (self._lay_out_head(pad, width) if shown else self._lay_out_hint(pad, inner))
        y += 12
        self.edit.hide()
        for view in self.sections:
            y = self._lay_out_section(view, y, pad, width, inner)
        self.resize(width, y)

    def _lay_out_head(self, pad, width):
        """Place the tile, title and subtitle 6 px down: the title in a line of 20 px over the
        subtitle's of 16, the tile centred on them, 10 px to their left. Their height."""
        text_left = pad + 32 + 10
        room = max(0, width - text_left - pad)
        self.subtitle.setWordWrap(True)
        subtitle = max(16, self.subtitle.heightForWidth(room)) if room else 16
        height = max(32, 20 + subtitle)
        top = 6 + (height - 20 - subtitle) // 2
        self.title.setGeometry(text_left, top, room, 20)
        self.title.fitted(room)
        self.subtitle.setGeometry(text_left, top + 20, room, subtitle)
        self.tile.setGeometry(pad, 6 + (height - 32) // 2, 32, 32)
        return height

    def _lay_out_hint(self, pad, inner):
        height = self.hint.heightForWidth(inner)
        self.hint.setGeometry(pad, 6, inner, height)
        return height

    def _lay_out_section(self, view, y, pad, width, inner):
        look, section = self.look, view.section
        view.rule.setGeometry(0, y, width, 1)
        y += 1
        folded = self.is_folded(view.key)
        heading = view.heading
        if section.edit:  # Study settings: its toggle and Edit, in a row 30 px high
            y += 8
            edit = self.edit.sizeHint()
            self.edit.setGeometry(width - pad - edit.width(), y + 3, edit.width(), edit.height())
            self.edit.show()
            self.edit.raise_()
            toggle = min(heading.sizeHint().width(), max(0, inner - edit.width()))
            heading.setGeometry(pad, y, toggle, 30)
            y += 30
        else:
            y += 16
            # 14 px, a px more where baseline-aligned text of two sizes make a line a px
            # taller: Drafting's 12.5 px title and its 11.5 px qualifier.
            line = 14 + (1 if section.qualifier and look.px("lblSize") > 12 else 0)
            heading.setGeometry(0, y, width, line)
            y += line
        for row in view.rows + ([view.summary] if view.summary else []):
            row.box.setVisible(False)
        if folded:
            if view.summary:
                y += view.summary.place(pad, y, inner)
            return y + 16
        gap = 8 if section.layout == "stack" else 0
        y += 8 if section.layout == "stack" else (6 if not section.edit else 0)
        for index, row in enumerate(view.rows):
            height = row.place(pad, y, inner)
            y += height + (gap if index < len(view.rows) - 1 else 0)
        return y + 16

    def sizeHint(self):  # noqa: N802
        return QSize(266, 400)


class PropertiesPanel(Themed, QScrollArea):
    """The Properties panel: what is selected, if anything, headed by its icon, title and
    subtitle, with the sections of flexus.app.inspector's Doc for it, and the study's
    settings, which Edit changes (``editRequested``). It scrolls when it is taller than its
    room."""

    editRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setWidgetResizable(False)
        self.body = DocBody()
        self.setWidget(self.body)
        self.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        self.picked = None  # the selection shown, or None
        self.body.edit.clicked.connect(self.editRequested)
        self.setAccessibleName("Properties")
        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Copy), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.copy)
        QApplication.instance().focusChanged.connect(self._focus_moved)

    # -- the parts the window and the tests name --
    @property
    def doc(self):
        return self.body.doc

    @property
    def edit(self):
        return self.body.edit

    @property
    def tile(self):
        return self.body.tile

    @property
    def title(self):
        return self.body.title

    @property
    def subtitle(self):
        return self.body.subtitle

    @property
    def empty(self):
        """The line that says how to pick something, shown while nothing is."""
        return self.body.hint

    @property
    def settings_toggle(self):
        """Study settings' heading, which folds it away."""
        view = self.body.view("settings")
        return None if view is None else view.heading

    def section(self, key):
        """The section with ``key`` in what is shown (SectionView), or None."""
        return self.body.view(key)

    def show_doc(self, doc, picked=None):
        """Show ``doc`` (flexus.app.inspector.Doc) for ``picked``, the window's selection."""
        self.picked = picked
        if doc != self.body.doc:
            self.body.show_doc(doc)

    # -- the keyboard --
    def _focus_moved(self, _old, now):
        if isinstance(now, QWidget) and self.body.isAncestorOf(now) and now.isVisible():
            self.ensureWidgetVisible(now, 0, 16)

    def copy(self):
        """Ctrl+C: the text selected in a cell, or with none, the rows of the panel, a row's
        cells tab-separated, as text for the clipboard."""
        focus = QApplication.focusWidget()
        if isinstance(focus, QLabel) and focus.hasSelectedText():
            text = focus.selectedText()
        else:
            doc = self.body.doc
            folded = self.body.folded.get(doc.kind, ()) if doc else ()
            text = inspector.copy_text(doc, folded) if doc else ""
        QGuiApplication.clipboard().setText(text)

    # -- the look --
    def restyle(self):
        self.body.set_look(self.look)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.body.resize(self.viewport().width(), self.body.height())
        self.body._lay_out()

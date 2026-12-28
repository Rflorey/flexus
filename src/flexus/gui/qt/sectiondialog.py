"""The Section dialog, the section calculator, drawn to its boards (docs/design/mockups/
Section.dc.html and SectionShape.dc.html) in every look: the catalogue and the shapes in a
list at the left; the catalogue's sizes, or a shape's dimensions, in the middle, with the
section's name; and at the right the section drawn to scale, with its properties.

What it shows is flexus.app.sectioncalc's and flexus.app.sectiondrawing's; it changes nothing
itself. Its primary button gives the name and the SectionDef to ``commit``, the window's edit,
and closes unless that says why it was refused. A dimension that can't make a section shows
why under the fields, the drawing and properties keeping the last good section, greyed, and
the button off.

Like the Settings dialog it is laid out as Chrome lays the boards out, to the boxes and
baselines measured there. Its title bar is Windows' own, so it is the board under its header
and inside its border: 998 by 658 px.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QPlainTextEdit, QWidget

from ...app import sectioncalc as calc
from ...app import sectiondrawing
from ...core import units
from ...core.model.project import ProjectError, SectionDef
from ...core.sections import catalogues
from . import icons, sectiondraw
from .appearance_page import SettingsList
from .chrome import (DialogButton, DialogFooter, KeyboardUse, Themed, paint_ring, restyle_all,
                     shows_ring)
from .look import (current, fill_background, layout_units, paint_bordered, rounded, rule,
                   snapped)
from .settings import NavItem

#: The dialog's client area: the board inside its border and under its header.
CLIENT = QSize(998, 658)
HEADER = 40
#: The columns: the list's and the middle one's widths, and the main one's sides.
NAV, MIDDLE, MAIN_PAD, MAIN_TOP, MAIN_BOTTOM = 196, 300, 20, 4, 10
#: The list's padding, and its rows' gap and rule's margins.
NAV_PAD, NAV_GAP, NAV_RULE = (12, 10), 2, 6
#: The middle column's content: its left, its width, its top and the gap between its rows;
#: a field's label and its gap, and a dimension's label and field.
LEFT, WIDTH, TOP, GAP = NAV + 16, MIDDLE - 33, 16, 12
LABEL, LABEL_GAP, SIZE_LABEL, SIZE_FIELD = 64, 8, 116, 88
#: How many catalogue sizes show, and how many of them above the one chosen.
ROWS, ABOVE = 6, 2
#: A property's row, label and value widths (an angle's labels are longer), and the columns'
#: gap; and how much taller Chrome makes a note's line that has a subscript in it.
ROW, LABEL_WIDE, VALUE, COLUMN_GAP = 21, (70, 84), 60, 16
NOTE_LINE, SUB_EXTRA = 16, {"drafting": 4.3}
#: How long after a keystroke a custom outline, which takes longer, is worked out, in ms.
DEBOUNCE = 300
#: How strongly the last good section shows while what is typed makes none.
STALE = 0.4
DRAWING_IN = "Drawing in {}"
NO_DRAWING = "Typed-in properties"
DXF_FILES = "DXF drawings (*.dxf)"


class ShapeItem(NavItem):
    """A row of the list, its icon stroked 1.5 px as the boards draw it."""

    stroke = 1.5


class Segmented(Themed, QWidget):
    """EN | AISC: a field with a button to each choice, the chosen one on the soft accent.
    Left and Right move it."""

    chosen = Signal(str)

    def __init__(self, choices, parent=None):
        super().__init__(parent)
        self.choices = tuple(choices)
        self.value = self.choices[0]
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Catalogue")

    def set_value(self, value):
        self.value = value
        self.setAccessibleDescription(value)
        self.update()

    def choose(self, value):
        if value != self.value:
            self.set_value(value)
            self.chosen.emit(value)

    def segment(self, index):
        """The button of the ``index``th choice, in its own px."""
        width = (self.width() - 6 - 2 * (len(self.choices) - 1)) / len(self.choices)
        return QRectF(3 + index * (width + 2), 3, width, self.height() - 6)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        for index, choice in enumerate(self.choices):
            if self.segment(index).contains(event.position()):
                self.choose(choice)

    def keyPressEvent(self, event):  # noqa: N802
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        index = self.choices.index(self.value) + step
        self.choose(self.choices[max(0, min(index, len(self.choices) - 1))])

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = look.px("rBtn")
        paint_bordered(painter, QRectF(self.rect()), radius, look.color("field"),
                       look.color("border"))
        line = look.line("fs")
        for index, choice in enumerate(self.choices):
            box = self.segment(index)
            on = choice == self.value
            if on:
                painter.fillPath(rounded(snapped(painter, box), (radius,) * 4),
                                 look.color("accentSoft"))
            weight = 600 if on else 500
            width = sectiondraw.text_width(look, choice, "fs", weight)
            sectiondraw.draw_text(
                painter, look, box.center().x() - width / 2,
                look.baseline(box.top() + layout_units((box.height() - line) / 2), line),
                choice, "fs", weight)
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (radius,) * 4, look.color("accent"))


class Field(Themed, QLineEdit):
    """A field of the boards: the field's colour in a 1 px border, the accent while it has
    the keyboard and the warning colour where what it holds is refused. ``role`` is its
    font's, ``lead`` how far its text stands from its left, ``icon`` one drawn there."""

    def __init__(self, name, parent=None, *, role="ui", right=False, icon=None):
        super().__init__(parent)
        self.role, self.icon = role, icon
        self.error = False
        self.setAccessibleName(name)
        align = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
        self.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        lead = 31 if icon else 9  # QLineEdit keeps 2 px of its own beside the padding
        self.setStyleSheet("QLineEdit { background: transparent; border: none; "
                           f"min-height: 0; padding: 0 9px 0 {lead}px; }}")

    def restyle(self):
        self.setFont(self.look.font("fs", 400, self.role))

    def set_error(self, on):
        self.error = on
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = "warning" if self.error else "accent" if self.hasFocus() else "border"
        paint_bordered(painter, QRectF(self.rect()), look.px("rBtn"), look.color("field"),
                       look.color(color))
        if self.icon:
            box = snapped(painter, QRectF(10, (self.height() - 14) / 2, 14, 14))
            icons.paint(painter, box, self.icon, look.color("muted"), stroke=1.5)
        painter.end()
        super().paintEvent(event)


class SizeList(Themed, QWidget):
    """The catalogue's sizes, six showing, the chosen one on the soft accent: a click or the
    arrow keys choose one, and the wheel scrolls."""

    chosen = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []  # (designation, the rest of the row)
        self.current = -1
        self.first = 0
        self._wheel = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Sizes")

    def set_rows(self, rows, current=-1):
        self.rows = list(rows)
        self.first = 0
        self.set_current(current)

    def set_current(self, index):
        """Choose the row ``index`` (or none, -1), scrolled to show third where it can."""
        self.current = index
        if index >= 0:
            self.first = max(0, min(index - ABOVE, len(self.rows) - ROWS))
            row = self.rows[index]
            self.setAccessibleDescription(f"{row[0]} {row[1]}")
        self.update()

    def pick(self, index):
        index = max(0, min(index, len(self.rows) - 1))
        if not self.rows:
            return
        self.current = index
        self.first = min(max(self.first, index - ROWS + 1), index)
        self.update()
        self.chosen.emit(index)

    def row_box(self, index):
        """Where the row ``index`` is, in its own px."""
        high = self.look.px("navH")
        return QRectF(5, 5 + (index - self.first) * (high + 2), self.width() - 10, high)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        for index in range(self.first, min(self.first + ROWS, len(self.rows))):
            if self.row_box(index).contains(event.position()):
                self.pick(index)

    def wheelEvent(self, event):  # noqa: N802
        self._wheel += event.angleDelta().y()
        steps = int(self._wheel / 40)
        self._wheel -= steps * 40
        self.first = max(0, min(self.first - steps, len(self.rows) - ROWS))
        self.update()

    def keyPressEvent(self, event):  # noqa: N802
        to = {Qt.Key.Key_Up: self.current - 1, Qt.Key.Key_Down: self.current + 1,
              Qt.Key.Key_PageUp: self.current - ROWS, Qt.Key.Key_PageDown: self.current + ROWS,
              Qt.Key.Key_Home: 0, Qt.Key.Key_End: len(self.rows) - 1}.get(event.key())
        if to is None:
            super().keyPressEvent(event)
            return
        self.pick(to)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("rBtn"), look.color("field"),
                       look.color("accent" if shows_ring(self) else "border"))
        line = look.line("fs")
        for index in range(self.first, min(self.first + ROWS, len(self.rows))):
            box = self.row_box(index)
            on = index == self.current
            if on:
                painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                                 look.color("accentSoft"))
            name, rest = self.rows[index]
            base = look.baseline(box.top() + layout_units((box.height() - line) / 2), line)
            end = sectiondraw.draw_text(painter, look, box.left() + 10, base, name, "fs",
                                        600 if on else 500)
            sectiondraw.draw_text(painter, look, end + 6, base, f"· {rest}", color="muted")


class OutlineText(Themed, QPlainTextEdit):
    """A custom outline's corners, one "y, z" pair to a line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.error = False
        self.setAccessibleName("Outline corners")
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

    def restyle(self):
        look = self.look
        self.setFont(look.font("fs", 400, "mono"))
        color = look.color("warning" if self.error else "border").name()
        self.setStyleSheet(
            f"QPlainTextEdit {{ background: {look.color('field').name()}; "
            f"border: 1px solid {color}; border-radius: {look.px('rBtn'):.0f}px; "
            "padding: 2px 6px; }")

    def set_error(self, on):
        if on != self.error:
            self.error = on
            self.restyle()


class Preview(Themed, QWidget):
    """The dialog's right column: the section drawn to scale, then PROPERTIES in two columns
    and the notes under them. ``stale`` greys them, the last good section's."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.definition = None
        self.drawing = None
        self.columns = ([], [])
        self.notes = []
        self.stale = False
        self.setAccessibleName("Drawing and properties")

    def show_section(self, definition):
        """Draw ``definition``, a checked SectionDef, or nothing."""
        self.definition = definition
        self.drawing = None if definition is None else sectiondrawing.drawing(definition)
        self.refresh()

    def refresh(self):
        definition = self.definition
        if definition is None:
            self.columns, self.notes = ([], []), []
        else:
            self.columns = calc.property_rows(definition)
            self.notes = calc.notes(definition)
        self.setAccessibleDescription("; ".join(
            f"{calc.plain(label)} {value} {unit}" for column in self.columns
            for label, value, unit in column))
        self.update()

    def parts(self):
        """Where each part stands, in its own px, laid out from the bottom up as the board's
        flex column is: the drawing's canvas, the rule, the columns and the notes."""
        look = self.look
        width = self.width() - 2 * MAIN_PAD
        notes = []  # (text, top, height)
        for note in self.notes:
            for line in sectiondraw.wrapped(look, note, width):
                extra = SUB_EXTRA.get(look.name, 3.39) if "_{" in line else 0.0
                notes.append([line, 0.0, NOTE_LINE + extra])
        rows = max(len(column) for column in self.columns) or 7
        notes_top = self.height() - MAIN_BOTTOM - sum(n[2] for n in notes)
        top = notes_top
        for note in notes:
            note[1], top = top, top + note[2]
        columns_top = notes_top - 8 - rows * ROW
        head = 11 + layout_units(look.line("fsSm"))
        head_top = columns_top - 6 - head
        area = head_top - 4 - MAIN_TOP
        canvas = QRectF()
        if self.drawing is not None:
            scale = min(1.0, area / self.drawing.height)
            w, h = self.drawing.width * scale, self.drawing.height * scale
            canvas = QRectF(MAIN_PAD + (width - w) / 2, MAIN_TOP + (area - h) / 2, w, h)
        return {"canvas": canvas, "rule": QRectF(MAIN_PAD, head_top, width, 1),
                "head": head_top + 23, "columns": columns_top, "notes": notes,
                "area": QRectF(MAIN_PAD, MAIN_TOP, width, area)}

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        parts = self.parts()
        if self.stale:
            painter.setOpacity(STALE)
        canvas = parts["canvas"]
        if self.drawing is not None:
            painter.save()
            painter.translate(canvas.topLeft())
            painter.scale(canvas.width() / self.drawing.width,
                          canvas.width() / self.drawing.width)
            sectiondraw.paint_drawing(painter, look, self.drawing)
            painter.restore()
        elif self.definition is not None:
            area = parts["area"]
            text = NO_DRAWING
            width = sectiondraw.text_width(look, text)
            sectiondraw.draw_text(painter, look, area.center().x() - width / 2,
                                  area.center().y(), text, color="muted")
        painter.setOpacity(1.0)
        box = parts["rule"]
        rule(painter, box, look.color("border"))
        font, text = look.painted_label("Properties")
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        painter.drawText(QPointF(box.left(), parts["head"]), text)
        said = DRAWING_IN.format(units.unit("dim"))
        width = sectiondraw.text_width(look, said, "fsSm")
        sectiondraw.draw_text(painter, look, box.right() - width, parts["head"], said, "fsSm",
                              color="muted")
        if self.stale:
            painter.setOpacity(STALE)
        column_width = (box.width() - COLUMN_GAP) / 2
        angle = self.definition is not None and self.definition.principal_angle != 0
        label_width = LABEL_WIDE[angle]
        for index, column in enumerate(self.columns):
            x = MAIN_PAD + index * (column_width + COLUMN_GAP)
            for row, (label, value, unit) in enumerate(column):
                base = parts["columns"] + row * ROW + 14
                sectiondraw.draw_text(painter, look, x, base, label, color="muted")
                width = sectiondraw.text_width(look, value, "fs", 400, "mono")
                sectiondraw.draw_text(painter, look, x + label_width + VALUE - width, base,
                                      value, role="mono")
                sectiondraw.draw_text(painter, look, x + label_width + VALUE + 8, base, unit,
                                      "fsSm", color="muted")
        for text, top, _height in parts["notes"]:
            sectiondraw.draw_text(painter, look, MAIN_PAD, top + 12, text, "fsSm",
                                  color="muted")


class SectionDialog(Themed, QDialog):
    """The dialog over ``parent``. With ``old``, the name of a section and ``definition`` its
    SectionDef, it edits that section (Update section); else it makes a new one (Add
    section). ``commit(name, definition)`` makes the edit and returns why it was refused, or
    None."""

    def __init__(self, parent=None, old=None, definition=None, commit=None):
        super().__init__(parent)
        self.old = old
        self.commit = commit
        title, verb = calc.ADD if old is None else calc.UPDATE
        self.setWindowTitle(title)
        self.setObjectName("section")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.keyboard = KeyboardUse(self)
        self.page = calc.CATALOGUE
        self.standard, self.family = "EN", "IPE"
        self.entry = None  # the catalogue size chosen
        self.definition = None  # what the fields make, or None
        self.error = ""  # why they make none
        self.refused = ""  # why the edit was refused
        self.texts = {shape: self._texts(sizes) for shape, sizes in calc.STARTS.items()}
        self.originals = {shape: dict(sizes) for shape, sizes in calc.STARTS.items()}
        self.name_typed = False  # the person's name is kept, not filled from the sizes
        self._opened = False

        self.items = {}
        for key, name, icon in calc.SHAPES:
            item = self.items[key] = ShapeItem(name, icon, self)
            item.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            item.clicked.connect(lambda _c=False, key=key: self.show_page(key))
        self.standards = Segmented(calc.STANDARDS, self)
        self.families = SettingsList("Family", self)
        self.search = Field("Find a size", self, icon="search")
        self.sizes = SizeList(self)
        self.fields = {}  # (shape, key) -> Field
        for shape, sizes in calc.FIELDS.items():
            for key, label in sizes:
                field = Field(calc.plain(label), self, role="mono", right=True)
                field.textEdited.connect(lambda text, s=shape, k=key: self._typed(s, k, text))
                self.fields[shape, key] = field
        self.outline = OutlineText(self)
        self.dxf = DialogButton("Read DXF…", "secondary", self)
        self.dxf_refusal = calc.dxf_refusal()
        self.dxf.setEnabled(self.dxf_refusal is None)
        self.dxf.setToolTip(self.dxf_refusal or "Take the outline from the closed polylines "
                                                "of a DXF drawing")
        self.name_field = Field("Name", self)
        self.preview = Preview(self)
        self.footer = DialogFooter(self)
        self.add_button = self.footer.add_right(DialogButton(verb, "primary"))
        self.cancel_button = self.footer.add_right(DialogButton("Cancel", "secondary"))
        self.add_button.setDefault(True)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(DEBOUNCE)
        #: Asks for the DXF to read: its path, or "".
        self.choose_dxf = lambda: QFileDialog.getOpenFileName(self, "Read DXF", "",
                                                              DXF_FILES)[0]

        self.outline.setPlainText(calc.outline_text(calc.STARTS["outline"]["rings"]))
        self.standards.chosen.connect(self._standard_chosen)
        self.families.activated.connect(lambda _i: self._family_chosen())
        self.families.currentIndexChanged.connect(lambda _i: self._family_chosen())
        self.search.textEdited.connect(self._searched)
        self.sizes.chosen.connect(self._size_chosen)
        self.outline.textChanged.connect(self.debounce.start)
        self.debounce.timeout.connect(self._work_out)
        self.dxf.clicked.connect(lambda _c=False: self.read_dxf())
        self.name_field.textEdited.connect(self._named)
        self.add_button.clicked.connect(lambda _c=False: self.apply())
        self.cancel_button.clicked.connect(self.reject)

        self._open_on(old, definition)
        self.setFixedSize(CLIENT)
        self._place()

    # ---- how it starts ----------------------------------------------------------------------
    def _open_on(self, old, definition):
        """The page and sizes it opens on: the section's to edit, or the catalogue's IPE
        300."""
        if old is None:
            self._set_catalogue("EN", "IPE", "IPE 300")
            self.show_page(calc.CATALOGUE)
            return
        self.name_field.setText(old)
        self.name_typed = True
        entry = calc.catalogue_entry(definition) if definition.size else None
        if entry is not None:
            self.name_typed = old != entry.designation
            self._set_catalogue(entry.standard, entry.family, entry.designation)
            self.show_page(calc.CATALOGUE)
        elif definition.shape == "general":
            self._set_catalogue("EN", "IPE", None)
            self.show_page(calc.CATALOGUE)
        else:
            self._load(definition)
            self.name_typed = old != calc.name_for(definition)
            self._set_catalogue("EN", "IPE", None)
            self.show_page(definition.shape)

    @staticmethod
    def _texts(sizes):
        """A shape's sizes (SI) as its fields write them."""
        return {key: units.field_text(value if key == "slope"
                                      else units.to_display("dim", value))
                for key, value in sizes.items() if key != "rings"}

    def _load(self, definition):
        """Fill ``definition``'s shape's fields with its sizes."""
        shape = definition.shape
        if shape == "outline":
            self.outline.setPlainText(calc.outline_text(definition.params["rings"]))
            self.originals[shape] = dict(definition.params)
            self.originals["outline.text"] = self.outline.toPlainText()
            return
        self.originals[shape] = dict(definition.params)
        self.texts[shape] = self._texts(definition.params)
        for (owner, key), field in self.fields.items():
            if owner == shape:
                field.setText(self.texts[shape].get(key, ""))

    def _set_catalogue(self, standard, family, designation):
        self.standard, self.family = standard, family
        self.standards.set_value(standard)
        self.families.blockSignals(True)
        self.families.clear()
        self.families.addItems(list(calc.families(standard)))
        self.families.setCurrentText(family)
        self.families.blockSignals(False)
        entries = calc.catalogue_entries(standard, family)
        names = [e.designation for e in entries]
        chosen = names.index(designation) if designation in names else -1
        self.sizes.set_rows([calc.row_text(e) for e in entries], chosen)
        self.entry = entries[chosen] if chosen >= 0 else None

    # ---- the pages ----------------------------------------------------------------------------
    def show_page(self, page):
        """Show the catalogue, or the dimensions of the shape ``page``."""
        was, self.page = self.page, page
        for key, item in self.items.items():
            item.current = key == page
            item.update()
        if (was == calc.CATALOGUE and page != calc.CATALOGUE and self.definition is not None
                and self.definition.shape == page):
            self._load(self.definition)  # the size chosen, to change
        catalogue = page == calc.CATALOGUE
        for widget in (self.standards, self.families, self.search, self.sizes):
            widget.setVisible(catalogue)
        for (shape, key), field in self.fields.items():
            field.setVisible(shape == page)
            if shape == page:
                field.setText(self.texts[shape].get(key, ""))
        self.outline.setVisible(page == "outline")
        self.dxf.setVisible(page == "outline")
        self.refused = ""
        self._work_out()
        self._place()
        self._order_tabs()

    def _order_tabs(self):
        shown = [field for (shape, _k), field in self.fields.items() if shape == self.page]
        if self.page == calc.CATALOGUE:
            shown = [self.standards, self.families, self.search, self.sizes]
        elif self.page == "outline":
            shown = [self.outline, self.dxf]
        chain = [*self.items.values(), *shown, self.name_field, self.add_button,
                 self.cancel_button]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)

    # ---- the catalogue --------------------------------------------------------------------------
    def _standard_chosen(self, standard):
        family = calc.families(standard)[0]
        self._set_catalogue(standard, family,
                            calc.catalogue_entries(standard, family)[0].designation)
        self.search.clear()
        self._work_out()

    def _family_chosen(self):
        family = self.families.currentText()
        if family and family != self.family:
            self._set_catalogue(self.standard, family,
                                calc.catalogue_entries(self.standard, family)[0].designation)
            self._work_out()

    def _searched(self, text):
        entry = calc.search(self.standard, self.family, text)
        if entry is None:
            return
        self._set_catalogue(self.standard, entry.family, entry.designation)
        self._work_out()

    def _size_chosen(self, index):
        self.entry = calc.catalogue_entries(self.standard, self.family)[index]
        self._work_out()

    # ---- what the fields make -----------------------------------------------------------------
    def _typed(self, shape, key, text):
        self.texts[shape][key] = text
        self.refused = ""
        self._work_out()

    def _named(self, _text):
        self.name_typed = bool(self.name_field.text().strip())
        self.refused = ""
        self.update()

    def _made(self):
        """The checked SectionDef the page's choices make, or None where nothing is chosen.
        Raises ValueError, which says why, where they can't make one."""
        if self.page == calc.CATALOGUE:
            if self.entry is None:
                return None
            return catalogues.lookup(self.entry.designation)
        if self.page == "outline":
            text = self.outline.toPlainText()
            if text == self.originals.get("outline.text"):
                params = dict(self.originals["outline"])
            else:
                params = {"rings": calc.parse_outline(text)}
        else:
            params = {}
            for key, label in calc.FIELDS[self.page]:
                text = self.texts[self.page].get(key, "").strip()
                kept = self.originals[self.page].get(key)
                if not text:
                    if calc.required(self.page, key):
                        raise ProjectError(f"{calc.plain(label)} is required.")
                    continue
                if kept is not None and text == self._texts({key: kept})[key]:
                    params[key] = kept  # as it is kept, to every figure
                    continue
                value = units.parse(text, calc.plain(label))
                params[key] = value if key == "slope" else units.to_si("dim", value)
        definition = SectionDef(self.page, params)
        definition.check()
        return definition

    def _work_out(self):
        """Make the section from what is chosen and typed, and show it or why not."""
        self.debounce.stop()
        self.refused = ""  # a change since the refusal
        try:
            self.definition = self._made()
            self.error = ""
        except ValueError as exc:
            self.definition, self.error = None, str(exc)
        if self.definition is not None:
            self.preview.show_section(self.definition)
        elif not self.error:
            self.preview.show_section(None)
        self.preview.stale = bool(self.error)
        self.preview.update()
        if self.definition is not None and not self.name_typed:
            self.name_field.setText(calc.name_for(self.definition))
        about = self._about()
        for (shape, key), field in self.fields.items():
            field.set_error(shape == self.page and key == about)
        self.outline.set_error(self.page == "outline" and bool(self.error))
        self.add_button.setEnabled(self.definition is not None)
        self.update()

    def _about(self):
        """The field the error is about, the one whose label it names first, or None."""
        if not self.error or self.page not in calc.FIELDS:
            return None
        said, found = self.error.lower(), []
        for key, label in calc.FIELDS[self.page]:
            words = calc.plain(label).lower()
            symbol = words.rsplit(" ", 1)
            for name in (words, symbol[0]) if len(symbol) > 1 and len(symbol[0]) > 4 else (
                    words,):
                at = said.find(name)
                if at >= 0:
                    found.append((at, -len(name), key))
                    break
        return min(found)[2] if found else None

    def read_dxf(self):
        """Fill the outline from a DXF the person chooses."""
        path = self.choose_dxf()
        if not path:
            return
        try:
            rings = calc.read_outline(path)
        except (ValueError, OSError) as exc:
            self.definition, self.error = None, str(exc)
            self.preview.stale = True
            self.preview.update()
            self.add_button.setEnabled(False)
            self.update()
            return
        self.outline.setPlainText(calc.outline_text(rings))
        self._work_out()

    # ---- the end --------------------------------------------------------------------------------
    def apply(self):
        """Add or update the section: close if it is done, else say why not."""
        if self.debounce.isActive():
            self._work_out()
        if self.definition is None:
            return
        refusal = None
        if self.commit is not None:
            refusal = self.commit(self.name_field.text(), self.definition)
        if refusal:
            self.refused = refusal
            self.update()
            return
        self.accept()

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and self.focusWidget() is self.search):
            return  # Enter in the search finds; it adds nothing
        super().keyPressEvent(event)

    # ---- where each part is ---------------------------------------------------------------------
    def layout_parts(self):
        """Where each part of the list and middle column stands, in the dialog's px."""
        look = self.look
        ctrl, nav = look.px("ctrlH"), look.px("navH")
        parts = {}
        y = float(NAV_PAD[0])
        for key, _name, _icon in calc.SHAPES:
            parts[f"item.{key}"] = QRectF(NAV_PAD[1], y, NAV - 1 - 2 * NAV_PAD[1], nav)
            y += nav + NAV_GAP
            if key == calc.CATALOGUE:
                parts["navrule"] = QRectF(NAV_PAD[1] + 4, y + NAV_RULE,
                                          NAV - 1 - 2 * NAV_PAD[1] - 8, 1)
                y += 2 * NAV_RULE + 1 + NAV_GAP
        bottom = self.height() - DialogFooter.HEIGHT - TOP
        parts["name"] = QRectF(LEFT + LABEL + LABEL_GAP, bottom - ctrl,
                               WIDTH - LABEL - LABEL_GAP, ctrl)
        if self.page == calc.CATALOGUE:
            y = float(TOP)
            parts["standards"] = QRectF(LEFT, y, WIDTH, ctrl)
            y += ctrl + GAP
            parts["families"] = QRectF(LEFT + LABEL + LABEL_GAP, y, WIDTH - LABEL - LABEL_GAP,
                                       ctrl)
            y += ctrl + GAP
            parts["search"] = QRectF(LEFT, y, WIDTH, ctrl)
            y += ctrl + GAP
            room = parts["name"].top() - GAP - y
            parts["sizes"] = QRectF(LEFT, y, WIDTH, min(ROWS * nav + 2 * ROWS + 8, room))
            return parts
        parts["heading"] = QRectF(LEFT, TOP, WIDTH, 14)
        y = TOP + 14 + GAP
        if self.page == "outline":
            high = parts["name"].top() - GAP - y - ctrl - GAP - 3 * NOTE_LINE - 2 * GAP
            parts["outline"] = QRectF(LEFT, y, WIDTH, high)
            y += high + GAP
            parts["dxf"] = QRectF(LEFT, y, self.dxf.sizeHint().width(), ctrl)
            parts["note"] = QRectF(LEFT, y + ctrl + GAP, WIDTH, 0)
            return parts
        for key, _label in calc.FIELDS[self.page]:
            parts[f"field.{key}"] = QRectF(LEFT + SIZE_LABEL + LABEL_GAP, y, SIZE_FIELD, ctrl)
            y += ctrl + GAP
        parts["note"] = QRectF(LEFT, y + 4, WIDTH, 0)
        return parts

    def _place(self):
        low = self.height() - DialogFooter.HEIGHT
        parts = self.layout_parts()
        for key, item in self.items.items():
            item.setGeometry(parts[f"item.{key}"].toRect())
        self.name_field.setGeometry(parts["name"].toRect())
        for name, widget in (("standards", self.standards), ("search", self.search),
                             ("sizes", self.sizes), ("outline", self.outline),
                             ("dxf", self.dxf)):
            if name in parts:
                widget.setGeometry(parts[name].toRect())
        if "families" in parts:
            margin = SettingsList.MARGIN
            box = parts["families"]
            self.families.setGeometry(box.toRect().adjusted(-margin, -margin, margin, margin))
            self.families.box = QRectF(margin, margin, box.width(), box.height())
        for (shape, key), field in self.fields.items():
            if shape == self.page:
                field.setGeometry(parts[f"field.{key}"].toRect())
        self.preview.setGeometry(NAV + MIDDLE, 0, self.width() - NAV - MIDDLE, low)
        self.footer.setGeometry(0, low, self.width(), DialogFooter.HEIGHT)
        self.update()

    def restyle(self):
        self._place()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._place()

    # ---- what it paints -------------------------------------------------------------------------
    def messages(self):
        """(the note under the fields, why they make no section, why the edit was refused)."""
        note = ""
        if self.page == "outline":
            note = ("One corner to a line, y, z in " + units.unit("dim")
                    + ". A blank line starts a hole.")
            if self.dxf_refusal:
                note = self.dxf_refusal
        elif self.page != calc.CATALOGUE and self.definition is not None:
            note = calc.shape_note(self.definition) or ""
        return note, self.error, self.refused

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        client = QRectF(self.rect())
        fill_background(painter, client, look.background("dlgBg"),
                        client.adjusted(0, -HEADER, 0, 0))
        low = self.height() - DialogFooter.HEIGHT
        fill_background(painter, snapped(painter, QRectF(0, 0, NAV, low)),
                        look.background("navBg"))
        rule(painter, QRectF(NAV - 1, 0, 1, low), look.color("border"))
        rule(painter, QRectF(NAV + MIDDLE - 1, 0, 1, low), look.color("border"))
        parts = self.layout_parts()
        rule(painter, parts["navrule"], look.color("border"))
        line, small = look.line("fs"), look.line("fsSm")

        def label(text, box, x=LEFT, size="fs", color="muted"):
            high = line if size == "fs" else small
            base = look.baseline(box.top() + layout_units((box.height() - high) / 2), high,
                                 size)
            sectiondraw.draw_text(painter, look, x, base, text, size, color=color)

        label("Name", parts["name"])
        if self.page == calc.CATALOGUE:
            label("Family", parts["families"])
        else:
            font, text = look.painted_label("Outline" if self.page == "outline"
                                            else "Dimensions")
            painter.setFont(font)
            painter.setPen(look.color("muted"))
            painter.drawText(QPointF(LEFT, TOP + 11), text)
        if self.page not in (calc.CATALOGUE, "outline"):
            for key, text in calc.FIELDS[self.page]:
                box = parts[f"field.{key}"]
                label(text, box)
                label(calc.unit_label(self.page, key), box, box.right() + LABEL_GAP, "fsSm")
        note, error, refused = self.messages()
        y = parts["note"].top() if "note" in parts else 0.0
        for text, color in ((note, "muted"), (error, "warning")):
            if not text:
                continue
            for piece in sectiondraw.wrapped(look, text, WIDTH):
                sectiondraw.draw_text(painter, look, LEFT, y + 12, piece, "fsSm", color=color)
                y += NOTE_LINE
            y += 4
        if refused:
            pieces = sectiondraw.wrapped(look, refused, WIDTH)
            y = parts["name"].top() - 6 - NOTE_LINE * len(pieces)
            for piece in pieces:
                sectiondraw.draw_text(painter, look, LEFT, y + 12, piece, "fsSm",
                                      color="warning")
                y += NOTE_LINE

    def showEvent(self, event):  # noqa: N802
        first = not self._opened
        if first:
            available = self.screen().availableGeometry()
            handle = self.windowHandle()
            frame = handle.frameMargins() if handle is not None else None
            room = available.height() - (frame.top() + frame.bottom() if frame else 0)
            self.setFixedSize(CLIENT.width(), max(400, min(CLIENT.height(), room)))
        super().showEvent(event)
        if first:
            self._opened = True
            self.keyboard.start()
            focus = self.search if self.page == calc.CATALOGUE else next(
                (f for (s, _k), f in self.fields.items() if s == self.page), self.outline)
            focus.setFocus(Qt.FocusReason.OtherFocusReason)


def edit(parent, old=None, definition=None, commit=None):
    """Open the dialog over ``parent`` (SectionDialog), until it is closed. Returns whether
    the section was added or updated; the dialog is deleted once answered."""
    dialog = SectionDialog(parent, old, definition, commit)
    restyle_all(dialog, current())
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()


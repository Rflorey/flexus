"""The model's tables in the bottom panel, drawn to the Tables mockup
(docs/design/mockups/Tables.dc.html): for each of flexus.app.tables's specs, a TablePage with
its strip (the count of rows, a hint, a filter, Add and Delete, and before them, for the
combinations, Generate…), the grid, and the last line that adds a row.

The grid is a QTableView over a SpecTableModel. Its rows are the keys of the spec's rows, in
the project's order, those that match the filter. Their values are read only as Qt asks for
them, a screenful at a time, so a table of 20,000 members opens and scrolls as fast as one of
four. Each cell is painted to the mockup (GridDelegate): numbers and ids right-aligned in
the mono font, text left-aligned, the cells worked out from the rest of the row muted, tick
boxes, the selected rows tinted with a small chevron in each choice cell. A value that Flexus
works out until one is typed (tables.Auto) is faint, or in the warning colour if a person
should look at it; its editor starts blank, with it as the placeholder. Columns that say which
they are under (Column.over) have that in a line of headings over their own.

Text typed into a cell, or a tick box clicked, is read by flexus.app.tables.set_cell with the
Tk forms' messages and made one edit of the project by the function the page is given (the
window's), which may refuse it. A refused value keeps its editor open with what was typed,
the cell in the danger ring and the message under it in a chip. Enter writes the cell, Tab
writes it and opens the next editable one, Escape gives up. Ctrl+V pastes tab-separated cells
at the current cell as one edit (tables.plan_paste), Ctrl+C copies the selected rows.

After any edit, the page catches up with the project (refresh): with the same rows it
repaints them; with rows added, deleted or renamed it starts again, and puts back the rows
that were selected, found by key, renamed ones by their new keys. A table of loads holds those
of every load case, or of one, as the window tells it, whose name the count then says.
"""

from __future__ import annotations

import re

from PySide6.QtCore import (QAbstractTableModel, QEvent, QItemSelection, QItemSelectionModel,
                            QPersistentModelIndex, QPoint, QPointF, QRect, QRectF,
                            QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QAction, QFontMetricsF, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QHeaderView,
                               QLineEdit, QListWidget, QSizePolicy, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem, QTableView,
                               QVBoxLayout, QWidget)

from ...app import generating, tables
from ...core import units
from ..themes import css
from . import icons
from .chrome import (GhostButton, HistoryKeys, Themed, _Button, draw_text, laid_out_width,
                     paint_ring, rule)
from .menus import show_table_menu
from .look import (UNIT_SIZE, device_width, paint_bordered, paint_box, paint_shadows, rounded,
                   snapped, unhinted)

DISPLAY, EDIT, CHECK = (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole,
                        Qt.ItemDataRole.CheckStateRole)
ALIGNMENT, TIP = Qt.ItemDataRole.TextAlignmentRole, Qt.ItemDataRole.ToolTipRole
#: The roles the model answers: Qt asks a dozen for each cell it paints.
SERVED = frozenset((DISPLAY, EDIT, CHECK, ALIGNMENT, TIP))
ALIGN = {"left": Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
         "center": Qt.AlignmentFlag.AlignCenter,
         "right": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter}
#: The most rows whose values the model keeps at once.
KEPT_ROWS = 4096
#: What an edit function returns when it was not made because an analysis runs.
BLOCKED = object()

#: What each table is called in the strip's count, its filter and its last line: (one, many).
WORDS = {"nodes": ("node", "nodes"), "members": ("member", "members"),
         "sections": ("section", "sections"), "materials": ("material", "materials"),
         "supports": ("support", "supports"), "node_loads": ("point load", "point loads"),
         "member_loads": ("member load", "member loads"),
         "load_cases": ("load case", "load cases"),
         "combinations": ("combination", "combinations"),
         "member_design": ("member", "members")}
#: The part each table's Add makes, as the ribbon's Add buttons name it (editing.FORM_KINDS).
FORM_OF = {"nodes": "node", "members": "member", "sections": "section",
           "materials": "material", "supports": "support", "node_loads": "node_load",
           "member_loads": "member_load", "load_cases": "load_case",
           "combinations": "combination"}
#: The share of the grid's width each column has in the mockups, in %, of the Members table, of
#: Member loads with its Case column, and of Member design to EN 1993-1-1, to AISC 360-22, and
#: with no design code, which no mockup draws. A table with other columns shares it out as their
#: widths (Column.width) do.
SHARES = {"members": ((9.1, 8.8, 8.4, 13.4, 16.2, 11.1, 13.6, 9.6, 9.8),),
          "member_loads": ((16, 14, 16, 16, 16, 22),),
          "member_design": ((9, 15, 11, 6, 7, 12, 6, 7, 11, 6, 10),
                            (10, 15, 13, 7, 8, 13, 7, 8, 12, 7),
                            (11, 17, 13, 7, 9, 13, 7, 9, 14))}
#: The grid is never narrower than this, in px: it scrolls across instead. With more columns
#: than FEW, as Combinations has with more than the mockup's three load cases, it is never
#: narrower than their widths together (Column.width) either.
MIN_WIDTH, FEW = 660, 6
#: The room right of a choice cell's text for the chevron, and the cell's padding otherwise.
CHOICE_PAD, CELL_PAD = 24, 8
#: How far in from the ends of its columns the line under a heading over them is, and how much
#: higher than its row's foot it ends.
OVER_PAD, OVER_FOOT = 6, 2
#: How far the strip's filter stands from the end of the count: past the (i) of the hint.
BESIDE_COUNT = 8 - 4 + 20 + 8 + 4
#: How far the chevron stands from a cell's right edge, and the size of that and the fx mark.
CHEVRON_AT, SMALL_ICON = 6, 12
#: The room between the warning mark and the value to look at, and how far below the value's
#: baseline the mark ends.
AFTER_MARK, MARK_DROP = 5, 1.5
#: The unit in a heading, "LENGTH (m)", in its brackets; and in one that a load case names,
#: which ends in its letter, "CROWD 5 kN/m² (Q)", after a number.
UNIT = re.compile(r"\([^()]*\)$")
NAMED_UNIT = re.compile(r"(?<=\d )(?:[kM]?N|[kM]?Pa|kip|lb|[ckm]?m|ft)(?:/(?:[cm]?m|ft|s|h)[²³]?)?"
                        r"(?![\w/])")


def count_words(spec, shown, total, where=""):
    """The strip's count: "131 members", "1 node", or while filtering "12 of 131 members", with
    ``where`` the rows are after it, as in "23 member loads in Wind"."""
    one, many = WORDS[spec.name]
    word = (one if total == 1 else many) + where
    return f"{total} {word}" if shown == total else f"{shown} of {total} {word}"


def _ticked(value):
    """Whether ``value``, the check state a tick box's click gives, is ticked: a Qt.CheckState,
    or its number, as PySide6 may pass it."""
    return getattr(value, "value", value) == Qt.CheckState.Checked.value


def _runs(numbers):
    """Sorted numbers as (first, last) runs of consecutive ones."""
    runs = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return [tuple(run) for run in runs]


def worked_out(column):
    """Whether the cells of ``column`` are worked out from the rest of the row, which are
    muted, with a fx mark at the heading: not one that only says something of the row."""
    return not column.editable and not column.words


def right_pad(column):
    """How much room a cell of ``column`` leaves at its right: the chevron's, in a choice
    cell, and in a worked-out one, as the mockup's Length column does, so that the numbers
    of both line up row to row; but not under a heading over several columns, which stand closer,
    as the MemberDesign mockup's do."""
    wide = column.kind == "choice" or (worked_out(column) and not column.over)
    return CHOICE_PAD if wide else CELL_PAD


def mono(column):
    """Whether a column's cells are set in the mono font: its numbers and ids, which are
    right-aligned."""
    return column.align == "right" and column.kind != "check"


# ---- the model ------------------------------------------------------------------------------

class SpecTableModel(QAbstractTableModel):
    """The rows of ``spec``'s table (a flexus.app.tables.TableSpec) in the project that
    ``project_of()`` gives, those whose cells' text holds the filter's. ``write(edit)`` makes
    ``edit``, a tables.Edit typed into a cell, and returns what it made, or BLOCKED if it may
    not be made now; it raises the ValueError of an edit the project refuses."""

    def __init__(self, spec, project_of, write, parent=None):
        super().__init__(parent)
        self.spec, self.project_of, self._write = spec, project_of, write
        #: The id of the load case whose loads alone a table of loads holds, or None.
        self.case = None
        self._all = spec.keys(self.project)
        self._keys = self._all
        self._row_of = None  # key -> row, worked out when first asked for
        self._values = {}  # key -> the row's values, as read
        self._texts = {}  # key -> the lower-cased text of the row's cells, for the filter
        self._signs = {}  # key -> the values those texts were made from
        self._stale = False  # whether an edit may have changed the values since
        self.text = ""  # the filter
        #: Whether it shows only the rows with a value to look at (TableSpec.to_look_at).
        self.looking = False
        #: The keys that edits since the last refresh changed: old -> new.
        self.renamed = {}
        #: Whether the view puts back its selection as the model starts again.
        self.keeping = True
        #: Why the last setData was refused, or "" if it wasn't (a blocked one isn't).
        self.refusal = ""
        #: The key of the row the last setData wrote, as it is now.
        self.written = None
        self._editable = True
        self._show(spec.shown_columns(self.project))

    @property
    def project(self):
        return self.project_of()

    def _show(self, columns):
        #: The table's columns while it shows the project (TableSpec.shown_columns), in order.
        self.columns = columns
        self._flags = {on: tuple(self._column_flags(c, on) for c in columns)
                       for on in (True, False)}

    # ---- reading -------------------------------------------------------------------------
    def rowCount(self, parent=None):  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self._keys)

    def columnCount(self, parent=None):  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self.columns)

    @property
    def total(self):
        """How many rows the table has, whatever the filter shows."""
        return len(self._all)

    @property
    def where(self):
        """Which rows it holds, after what they are: " in Wind", or "" for all there are."""
        return "" if self.case is None else self.spec.in_case(self.project, self.case)

    def holds(self, key):
        """Whether the table has the row ``key``, whatever the filter shows."""
        return key in self._all

    @property
    def keys(self):
        """The keys of the rows shown, in order."""
        return self._keys

    def key_at(self, row):
        return self._keys[row]

    def row_of(self, key):
        """The row that shows the row ``key``, or None if none does."""
        if self._row_of is None:
            self._row_of = {key: row for row, key in enumerate(self._keys)}
        return self._row_of.get(key)

    def values(self, row):
        """The values of the row ``row`` shows, by column key, or None if the project no longer
        has it, as for a row deleted or renamed by an edit that the model hasn't caught up
        with yet."""
        return self.values_of(self._keys[row])

    def values_of(self, key):
        values = self._values.get(key)
        if values is None:
            try:
                values = self.spec.row(self.project, key)
            except KeyError:
                return None
            if len(self._values) >= KEPT_ROWS:
                self._values.clear()
            self._values[key] = values
        return values

    def headerData(self, section, orientation, role=DISPLAY):  # noqa: N802
        if orientation != Qt.Orientation.Horizontal:
            return None
        column = self.columns[section]
        if role == DISPLAY:
            return column.heading
        if role == ALIGNMENT:
            return ALIGN[column.align]
        return None

    def auto(self, index):
        """The tables.Auto that the cell at ``index`` holds, a value that Flexus works out, or
        None if it holds one of its own."""
        column = self.columns[index.column()]
        if not column.automatic and column.kind != "computed":
            return None
        values = self.values(index.row())
        value = None if values is None else values[column.key]
        return value if isinstance(value, tables.Auto) else None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        flags = self._flags[self._editable][index.column()]
        if self.columns[index.column()].automatic and flags & Qt.ItemFlag.ItemIsEditable:
            auto = self.auto(index)
            if auto is not None and auto.refuses:
                return flags & ~Qt.ItemFlag.ItemIsEditable
        return flags

    @staticmethod
    def _column_flags(column, editable):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if editable and column.kind == "check":
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        elif editable and column.editable:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def data(self, index, role=DISPLAY):
        if role not in SERVED or not index.isValid():
            return None
        column = self.columns[index.column()]
        if role == ALIGNMENT:
            return ALIGN[column.align]
        if role == TIP:
            auto = self.auto(index)
            return auto.refuses or None if auto is not None else None
        values = self.values(index.row())
        if values is None:
            return None
        value = values[column.key]
        if column.kind == "check":
            if role == CHECK:
                return Qt.CheckState.Checked if value else Qt.CheckState.Unchecked
            return None
        if role == DISPLAY:
            return column.show(value)
        if role == EDIT:
            return column.edit_text(value)
        return None

    # ---- filtering -----------------------------------------------------------------------
    def _read_texts(self, keys, columns, verify=False):
        """Work out the lower-cased text of every cell of each row of ``keys`` that has not
        been (one string a row, for the filter to look in), ``columns`` across. Read straight
        from the spec, not through the rows the model keeps for the screenful shown: a whole
        table of them would keep throwing those out. With ``verify``, those read already are
        read again, and their text made again only if their values changed: after an edit,
        which may have changed any."""
        texts, signs = self._texts, self._signs
        todo = list(keys) if verify else [key for key in keys if key not in texts]
        if not todo:
            return
        rows = self.spec.rows(self.project, todo)
        first = next((row for row in rows if row is not None), None)
        # Values that are numbers, text or ticks are compared as they are; anything else
        # (a list may be changed in place) is made into text again every time.
        plain = first is None or all(
            type(value) in (str, int, float, bool, type(None), tables.Auto)
            for value in first.values())
        found = []
        for key, row in zip(todo, rows, strict=True):
            if row is None:
                texts[key] = ""
                signs.pop(key, None)
                continue
            sign = tuple(row.values())
            if plain and key in texts and signs.get(key) == sign:
                continue
            signs[key] = sign
            found.append((key, row))
        # column by column, each distinct value shown once: far fewer calls than a cell at a time
        across = []
        for column in columns:
            values = [row[column.key] for _, row in found]
            if not column.automatic and (
                    column.kind in ("id", "text")
                    or (column.kind == "choice" and column.labels is None)):
                across.append(["" if value is None else str(value) for value in values])
                continue
            try:
                table = {value: column.show(value) for value in set(values)}
            except TypeError:  # a value that can't be a key
                across.append([column.show(value) for value in values])
                continue
            across.append([table[value] for value in values])
        for (key, _row), cells in zip(found, zip(*across, strict=True), strict=True):
            texts[key] = "\t".join(cells).lower()

    def set_filter(self, text):
        """Show only the rows with a cell whose text holds ``text``, in any case."""
        text = text.strip().lower()
        if text == self.text:
            return
        self.text = text
        self._start_again()

    def set_looking(self, on):
        """Show only the rows with a value to look at, of those the filter shows, or with False,
        all of those."""
        if bool(on) != self.looking:
            self.looking = bool(on)
            self._start_again()

    def _filtered(self, keys, columns):
        if self.looking:
            marked = set(self.spec.to_look_at(self.project))
            keys = [key for key in keys if key in marked]
        if not self.text:
            return keys
        self._read_texts(keys, columns, verify=self._stale)
        self._stale = False
        texts, text = self._texts, self.text
        return [key for key in keys if text in texts[key]]

    # ---- writing -------------------------------------------------------------------------
    @property
    def editable(self):
        return self._editable

    def set_editable(self, on):
        """Let cells be typed into and ticked, or with False, not. Rows can still be
        selected."""
        self._editable = bool(on)

    def setData(self, index, value, role=EDIT):  # noqa: N802
        """Type ``value`` into the cell at ``index``, or for a tick box, tick it or not
        (CheckStateRole). Returns whether the cell now holds it: True too if it held it
        already, which is no edit; False if it was refused, which ``refusal`` says why, or
        may not be made now, which the window says."""
        self.refusal, self.written = "", None
        if not index.isValid() or role not in (EDIT, CHECK):
            return False
        column = self.columns[index.column()]
        if (role == CHECK) != (column.kind == "check"):
            return False
        key = self._keys[index.row()]
        if role == CHECK:
            value = _ticked(value)
        renamed = False
        try:
            edit = tables.set_cell(self.spec, self.project, key, column, value)
            if edit is None:
                return True
            # The edit makes the page catch up before it returns, so the key it gives the row,
            # a node's number typed or a load's load case chosen, is noted first, for the view
            # to select it as it starts again.
            new = tables.key_after(self.spec, self.project, key, column, value)
            if new != key:
                self.follow(key, new)
                renamed = True
            result = self._write(edit)
        except ValueError as exc:  # ProjectError is one
            self.refusal = str(exc)
            if renamed:
                self.renamed.pop(key, None)
            return False
        if result is BLOCKED:
            if renamed:
                self.renamed.pop(key, None)
            return False
        self.written = new
        return True

    # ---- following the project -----------------------------------------------------------
    def follow(self, old, new):
        """Note that an edit gave the row ``old`` the key ``new``, so that the view keeps it
        selected when the model next starts again."""
        for first, last in self.renamed.items():  # one renamed again since
            if last == old:
                self.renamed[first] = new
        self.renamed[old] = new

    def _start_again(self):
        self.beginResetModel()
        self._keys = self._filtered(self._all, self.columns)
        self._row_of = None
        self.endResetModel()

    def refresh(self, fresh=False, case=None):
        """Catch up with the project: repaint the rows, if they and the columns are the same,
        or start again with its rows, the view putting back its selection. ``fresh`` starts
        again with nothing selected, as for another project. A table of loads holds those of
        the load case with id ``case``, or with None, of every one. Returns whether it started
        again."""
        self._values.clear()
        self._stale = True  # the texts are checked when a filter next needs them
        self.case = case if isinstance(self.spec, tables.LoadsSpec) else None
        keys = (self.spec.keys(self.project) if self.case is None
                else self.spec.keys(self.project, self.case))
        columns = self.spec.shown_columns(self.project)
        if columns != self.columns:
            self._texts.clear()  # they are of the columns there were
        shown = self._filtered(keys, columns)
        reset = (fresh or shown != self._keys or keys != self._all
                 or columns != self.columns)
        if reset:
            self.keeping = not fresh
            self.beginResetModel()
            self._all, self._keys, self._row_of = keys, shown, None
            self._show(columns)
            self.endResetModel()
        elif shown:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(shown) - 1, len(columns) - 1))
        self.renamed, self.keeping = {}, True
        return reset


# ---- the editor of a cell ---------------------------------------------------------------------

class ChoiceList(Themed, QListWidget):
    """The list a choice cell offers: its choices, one of which a click or Enter takes."""

    chosen = Signal(str)
    #: The list went from the screen, by a pick, Escape or a click away: it is spent.
    closed = Signal()

    def __init__(self, choices, current, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.addItems(choices)
        self.setFrameShape(QListWidget.Shape.StyledPanel)
        row = self.findItems(current, Qt.MatchFlag.MatchExactly)
        if row:
            self.setCurrentItem(row[0])
        self.itemClicked.connect(lambda item: self._take(item.text()))

    def _take(self, text):
        self.hide()
        self.chosen.emit(text)

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.closed.emit()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem():
            self._take(self.currentItem().text())
            return
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)


class CellEditor(Themed, QWidget):
    """The editor of a cell, as the mockup draws one: an input with the field's colour, the
    accent's border and corners rSm, its text in the cell's font and place, and for a choice
    cell, a chevron at its right, which opens the list of its choices. Refused (set_error)
    its border is the danger colour with a 2 px ring round it. The widget is 2 px larger
    each side than the input, for the ring."""

    RING = 2
    #: Enter, Tab or Shift+Tab was pressed, or the keyboard left: write the cell. The hint is
    #: a QAbstractItemDelegate.EndEditHint; ``leaving`` for the keyboard leaving.
    commitRequested = Signal(object, bool)
    cancelRequested = Signal()
    textEdited = Signal()

    def __init__(self, column, choices, parent=None):
        super().__init__(parent)
        self.column, self.choices = column, choices
        self.error = ""
        self._list = None
        self._popup_open = False
        self.line = QLineEdit(self)
        self.line.setFrame(False)
        self.line.setStyleSheet("QLineEdit { background: transparent; border: 0; padding: 0; "
                                "min-height: 0; }")
        self.line.setAlignment(ALIGN[column.align] if column.kind != "check"
                               else ALIGN["left"])
        self.line.installEventFilter(self)
        self.line.textEdited.connect(lambda _text: self._typed())
        self.setFocusProxy(self.line)
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.restyle()

    def text(self):
        return self.line.text()

    def setText(self, text):  # noqa: N802
        self.line.setText(text)

    def selectAll(self):  # noqa: N802
        self.line.selectAll()

    def _typed(self):
        if self.error:
            self.set_error("")  # correcting it clears the refusal
        self.textEdited.emit()

    def set_error(self, message):
        """Show the cell refused, with ``message``, or with "", not."""
        self.error = message
        self.update()

    def restyle(self):
        look = self.look
        mono_font = mono(self.column)
        self.line.setFont(unhinted(look.font("fs", 400, "mono" if mono_font else "ui")))
        pal = self.line.palette()
        pal.setColor(self.line.foregroundRole(), look.color("text"))
        pal.setColor(pal.ColorRole.PlaceholderText, look.color("faint"))
        self.line.setPalette(pal)
        self._place()

    def input_rect(self):
        return QRectF(self.RING, self.RING, self.width() - 2 * self.RING,
                      self.height() - 2 * self.RING)

    def _place(self):
        box = self.input_rect()
        right = 21 if self.choices is not None else 6
        self.line.setGeometry(QRect(round(box.left()) + 1 + 6, round(box.top()) + 1,
                                    round(box.width()) - 2 - 6 - right,
                                    round(box.height()) - 2))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def chevron_rect(self):
        box = self.input_rect()
        return QRectF(box.right() - 8 - SMALL_ICON, box.center().y() - SMALL_ICON / 2,
                      SMALL_ICON, SMALL_ICON)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = self.input_rect()
        radius = look.px("rSm")
        if self.error:
            # The ring: two CSS px of the translucent danger colour round the input, on
            # whole device px, as a border is.
            inner = snapped(painter, box)
            grow = device_width(painter, float(self.RING))
            outer = inner.adjusted(-grow, -grow, grow, grow)
            ring = rounded(outer, (radius + grow,) * 4)
            ring.addPath(rounded(inner, (radius,) * 4))
            ring.setFillRule(Qt.FillRule.OddEvenFill)
            painter.fillPath(ring, look.color("dangerRing"))
        paint_bordered(painter, box, radius, look.color("field"),
                       look.color("danger" if self.error else "accent"), 1.0)
        if self.choices is not None:
            icons.paint(painter, self.chevron_rect(), "chevD", look.color("muted"))

    # ---- the keyboard
    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.line:
            kind = event.type()
            if kind == QEvent.Type.KeyPress:
                return self._key(event)
            if kind == QEvent.Type.FocusOut and not self._popup_open and event.reason() not in (
                    Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
                self.commitRequested.emit(QAbstractItemDelegate.EndEditHint.NoHint, True)
        return False

    def _key(self, event):
        key, mods = event.key(), event.modifiers()
        hints = QAbstractItemDelegate.EndEditHint
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commitRequested.emit(hints.NoHint, False)
            return True
        if key == Qt.Key.Key_Tab:
            self.commitRequested.emit(hints.EditNextItem, False)
            return True
        if key == Qt.Key.Key_Backtab:
            self.commitRequested.emit(hints.EditPreviousItem, False)
            return True
        if key == Qt.Key.Key_Escape:
            self.cancelRequested.emit()
            return True
        if self.choices is not None and (key in (Qt.Key.Key_F4, Qt.Key.Key_Down) or (
                key == Qt.Key.Key_Up and mods & Qt.KeyboardModifier.AltModifier)):
            self.open_list()
            return True
        return False

    def mousePressEvent(self, event):  # noqa: N802
        if self.choices is not None and self.chevron_rect().adjusted(-4, -4, 4, 4).contains(
                event.position()):
            self.open_list()
            return
        super().mousePressEvent(event)

    def open_list(self):
        """Show the list of the cell's choices under it, if it has any."""
        if self.choices is None or self._list is not None:
            return
        shown = self.choices()
        box = ChoiceList(shown, self.text(), self)
        box.set_look(self.look)
        box.chosen.connect(self._chosen)
        box.closed.connect(self._list_closed)
        self._list = box
        self._popup_open = True
        width = max(self.width(), 120)
        box.resize(width, min(len(shown), 8) * 22 + 6)
        box.move(self.mapToGlobal(QPoint(0, self.height() - 1)))
        box.show()

    def _list_closed(self):
        box, self._list = self._list, None
        if box is not None:
            box.deleteLater()
        QTimer.singleShot(0, self._popup_done)

    def _popup_done(self):
        self._popup_open = False
        self.line.setFocus(Qt.FocusReason.OtherFocusReason)

    def _chosen(self, text):
        self.line.setText(text)
        self.line.selectAll()
        self.commitRequested.emit(QAbstractItemDelegate.EndEditHint.NoHint, False)


class ErrorChip(Themed, QWidget):
    """The message under a refused cell, in the mockup's danger chip: the danger colour,
    corners rSm, padding 2 8 2 6, an error icon, 5 px, then the words, 11.5 px heavy, on a
    16 px line, with a small shadow. It is a child of the page, above the grid, and as
    large as its shadow needs."""

    PAD = 4  # room for the shadow, each side
    SHADOW = "0 1px 3px rgba(0,0,0,0.2)"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.message = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def font(self):  # noqa: D102
        return unhinted(self.look.font(11.5, 600))

    def chip_size(self):
        width = 6 + SMALL_ICON + 5 + laid_out_width(self.font(), self.message, 11.5) + 8
        return QSize(round(width + 0.49), 20)

    def show_message(self, message, cell):
        """Say ``message`` under ``cell``, the rectangle of the cell in the page's px."""
        self.message = message
        chip = self.chip_size()
        self.setAccessibleName(message)
        self.setGeometry(cell.left() + 2 - self.PAD, cell.bottom() + 1 + 3 - self.PAD,
                         chip.width() + 2 * self.PAD, chip.height() + 2 * self.PAD)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self.chip_size()
        box = QRectF(self.PAD, self.PAD, size.width(), size.height())
        paint_shadows(painter, box, (look.px("rSm"),) * 4, css.shadows(self.SHADOW))
        paint_box(painter, box, look, fill=look.color("danger"), corners=look.px("rSm"))
        ink = look.color("onDanger")
        icons.paint(painter, QRectF(box.left() + 6, box.center().y() - SMALL_ICON / 2,
                                    SMALL_ICON, SMALL_ICON), "error", ink)
        painter.setPen(ink)
        draw_text(painter, QPointF(box.left() + 6 + SMALL_ICON + 5,
                                   look.baseline(box.top() + 2, 16, 11.5)),
                  self.message, self.font(), 11.5)


# ---- painting the grid ------------------------------------------------------------------------

def cell_font(look, column, weight=400):
    return unhinted(look.font("fs", weight, "mono" if mono(column) else "ui"))


def text_start(look, column, rect, width, first):
    """Where a cell's text starts, in ``rect``: by the column's alignment, inside its padding."""
    left = look.px("padX") if first else CELL_PAD
    right = right_pad(column)
    if column.align == "right":
        return rect.right() - right - width
    if column.align == "center":
        return rect.center().x() - width / 2
    return rect.left() + left


class GridDelegate(QStyledItemDelegate):
    """Paints the grid's cells and gives it its editors. A cell is its row's height, ruled
    underneath, tinted while its row is selected, with a chevron in each choice cell of a
    selected row; a tick box is drawn where its column aligns its cells."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.editor = None
        self.cell = None  # a QPersistentModelIndex
        self._shown = None  # what the editor was given to show

    # ---- painting
    def paint(self, painter, option, index):
        view, look = self.view, self.view.look
        column = view.columns[index.column()]
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected:
            painter.fillRect(snapped(painter, rect), look.color("accentSoft"))
        rule(painter, QRectF(rect.left(), rect.bottom() - 1, rect.width(), 1),
             look.color("border"))
        if column.kind == "check":
            self._paint_tick(painter, look, rect, index)
        else:
            self._paint_text(painter, look, column, rect, index, selected)
        painter.restore()

    def _paint_text(self, painter, look, column, rect, index, selected):
        if self.cell is not None and self.cell.isValid() and (
                self.cell.row() == index.row() and self.cell.column() == index.column()):
            return  # its editor is on it
        text = index.data(DISPLAY) or ""
        auto = index.model().auto(index)
        marked = auto is not None and auto.look
        font = cell_font(look, column, 600 if marked else 400)
        painter.setFont(font)
        # A dash, for what isn't there to work out, is muted, as those of any table are.
        blank = auto is not None and text == tables.NOTHING_THERE
        faded = blank or worked_out(column) or text == column.zero
        ink = look.color("warning" if marked else "faint" if auto is not None and not blank
                         else "muted" if faded else "text")
        painter.setPen(ink)
        first = index.column() == 0
        # Words may take the chevron's room while it isn't drawn; numbers stay in their line.
        words = column.align == "left" and column.kind == "choice" and not selected
        right = CELL_PAD if words else right_pad(column)
        mark = SMALL_ICON + AFTER_MARK if marked else 0
        room = rect.width() - (look.px("padX") if first else CELL_PAD) - right - mark
        width = laid_out_width(font, text, look.px("fs"))
        if width > room:
            text = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight,
                                                  max(0.0, room))
            width = laid_out_width(font, text, look.px("fs"))
        x = text_start(look, column, rect, mark + width, first)
        base = look.baseline(rect.top(), rect.height() - 1, "fs", "mono" if mono(column)
                             else "ui")
        if marked:
            icons.paint(painter, QRectF(x, base + MARK_DROP - SMALL_ICON, SMALL_ICON,
                                        SMALL_ICON), "warn", ink)
            painter.setPen(ink)
        draw_text(painter, QPointF(x + mark, base), text, font, look.px("fs"))
        if selected and column.kind == "choice" and not tables.refuses(auto):
            icons.paint(painter, QRectF(rect.right() - CHEVRON_AT - SMALL_ICON,
                                        rect.center().y() - SMALL_ICON / 2 - 0.5,
                                        SMALL_ICON, SMALL_ICON), "chevD", look.color("muted"))

    def box(self, rect):
        """Where the tick box of a cell whose rectangle is ``rect`` is: 14 px, centred."""
        rect = QRectF(rect)
        return QRectF(rect.center().x() - 7, rect.center().y() - 7 - 0.5, 14, 14)

    def _paint_tick(self, painter, look, rect, index):
        ticked = _ticked(index.data(CHECK))
        box = self.box(rect)
        radius = min(look.px("rSm"), 3)
        if ticked:
            paint_bordered(painter, box, radius, look.color("accent"), look.color("accent"),
                           1.0)
            icons.paint(painter, QRectF(box.left() + 1, box.top() + 1, 12, 12), "check",
                        look.color("onAccent"))
        else:
            paint_bordered(painter, box, radius, look.color("field"), look.color("faint"), 1.0)

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(1, round(self.view.look.px("tbRowH")))

    # ---- editors
    def createEditor(self, parent, option, index):  # noqa: N802
        column = self.view.columns[index.column()]
        if column.kind == "check":
            return None
        model, row = self.view.model(), QPersistentModelIndex(index)
        choices = (lambda: model.spec.choices(model.project, column, model.values(row.row()))) \
            if column.kind == "choice" else None
        editor = CellEditor(column, choices, parent)
        editor.set_look(self.view.look)
        editor.commitRequested.connect(lambda hint, leaving, e=editor:
                                       self.view.commit_editor(e, hint, leaving))
        editor.cancelRequested.connect(lambda e=editor: self.view.cancel_editor(e))
        editor.textEdited.connect(self.view.editorChanged)
        self.editor, self.cell, self._shown = editor, QPersistentModelIndex(index), None
        return editor

    def destroyEditor(self, editor, index):  # noqa: N802
        if editor is self.editor:
            self.editor = self.cell = self._shown = None
        self.view.editor_gone(editor)
        super().destroyEditor(editor, index)

    def setEditorData(self, editor, index):  # noqa: N802
        text = index.data(EDIT) or ""  # nothing for a row the project no longer has
        # What a cell left blank has, if Flexus works that out.
        blank = index.model().auto(index) is not None
        editor.line.setPlaceholderText(index.data(DISPLAY) or "" if blank else "")
        if editor is self.editor and self._shown is not None and (
                editor.text() != self._shown or text == self._shown):
            return  # typed into, or showing the value already
        editor.setText(text)
        editor.selectAll()
        if editor is self.editor:
            self._shown = editor.text()

    def setModelData(self, editor, model, index):  # noqa: N802
        """Writing is the view's (commit_editor): a refusal keeps the editor open."""

    def updateEditorGeometry(self, editor, option, index):  # noqa: N802
        rect = QRect(option.rect)
        pad = CellEditor.RING
        # The input is the row's height less its rule and a px each side (the mockup's
        # tbEditH), 2 px in at each side; the editor is larger, for its ring.
        height = round(self.view.look.px("tbRowH")) - 3
        editor.setGeometry(rect.x() + 2 - pad, rect.y() + 1 - pad, rect.width() - 4 + 2 * pad,
                           height + 2 * pad)
        self.view.editor_moved(editor, rect)

    def editorEvent(self, event, model, option, index):  # noqa: N802
        # A click on a tick box, or Space, ticks it, if it can be ticked now.
        if self.view.columns[index.column()].kind != "check":
            return False
        flags = model.flags(index)
        if not flags & Qt.ItemFlag.ItemIsUserCheckable or not flags & Qt.ItemFlag.ItemIsEnabled:
            return False
        kind = event.type()
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                    QEvent.Type.MouseButtonDblClick):
            if (event.button() != Qt.MouseButton.LeftButton
                    or not self.box(option.rect).adjusted(-3, -3, 3, 3).contains(
                        event.position())):
                return False
            if kind != QEvent.Type.MouseButtonRelease:
                return True
        elif kind != QEvent.Type.KeyPress or event.key() not in (Qt.Key.Key_Space,
                                                                Qt.Key.Key_Select):
            return False
        ticked = _ticked(index.data(CHECK))
        done = model.setData(index, Qt.CheckState.Unchecked if ticked
                             else Qt.CheckState.Checked, CHECK)
        if not done and model.refusal:
            self.view.refused.emit(model.refusal)  # there is no editor to hold a chip
        return done

    def eventFilter(self, watched, event):  # noqa: N802
        return False  # the editor takes its own keys (CellEditor)


class GridHeader(Themed, QHeaderView):
    """The grid's headings, as Properties' are: in the look's label font, upper-case, with
    the unit in its own case, and a fx mark after a column worked out from the rest of the
    row. Each stands over its column's alignment and padding, ruled underneath. What several
    columns are under (Column.over) stands in a line above theirs, a row high, small and heavy,
    in the middle over a line across them, as the MemberDesign mockup draws it."""

    def __init__(self, view):
        super().__init__(Qt.Orientation.Horizontal, view)
        self.setSectionsClickable(False)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setHighlightSections(False)
        self.setSectionsMovable(False)
        self.setStretchLastSection(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    @property
    def columns(self):
        return self.parentWidget().columns

    def over(self):
        """The headings over several columns: (what it says, its first column, its last), from
        the left."""
        found = []
        for index, column in enumerate(self.columns):
            if found and column.over == found[-1][0]:
                found[-1][2] = index
            else:
                found.append([column.over, index, index])
        return [tuple(group) for group in found if group[0]]

    def over_height(self):
        """How high the line of those is: 0 with none."""
        return round(self.look.px("tbRowH")) if any(c.over for c in self.columns) else 0

    def lines_height(self):
        """How high the headings are, with the line over them."""
        return self.over_height() + round(self.look.px("tbHeadH"))

    def sizeHint(self):  # noqa: N802
        return QSize(super().sizeHint().width(), self.lines_height())

    def heading_parts(self, column):
        """The heading in parts, as (text, whether it is a unit): the name, which the look
        writes as its labels, and the unit in it."""
        heading = column.short_heading
        found = (UNIT if column.field_unit else NAMED_UNIT).search(heading)
        if found is None:
            return [(heading, False)]
        parts = ((heading[:found.start()], False), (found.group(), True),
                 (heading[found.end():], False))
        return [part for part in parts if part[0]]

    def pieces(self, column):
        """The heading as it is drawn, in pieces one after another: (text, font, how many px
        under the baseline) of each. A unit keeps its case, at the small capitals' height where
        the look sets its headings in them, and so does a symbol in what a column has as its
        ``short`` heading (Look.label_runs). A name that a person gave, as a load case's, has
        none."""
        look, pieces = self.look, []
        small = css.label_case(look.theme) == "small-caps"
        unit_font = look.font(look.px("lblSize") * (UNIT_SIZE if small else 1.0), 600)
        # (the space before the unit is the name's, spaced as its letters are)
        for part, unit in self.heading_parts(column):
            if unit:
                pieces.append((part, unit_font, 0.0))
            elif column.short:
                pieces += look.label_runs(part)
            else:
                font, text = look.painted_label(part)
                pieces.append((text, font, 0.0))
        return pieces

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self.over_height():
            self._paint_over()

    def _paint_over(self):
        look, px = self.look, self.look.px("fsSm")
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = unhinted(look.font("fsSm", 600))
        foot = self.over_height() - OVER_FOOT - 1  # where the line is, under the words
        for words, first, last in self.over():
            left = self.sectionViewportPosition(first) + OVER_PAD
            width = (self.sectionViewportPosition(last) + self.sectionSize(last) - OVER_PAD) - left
            words = QFontMetricsF(font).elidedText(words, Qt.TextElideMode.ElideRight, width)
            start = left + max(0.0, (width - laid_out_width(font, words, px)) / 2)
            painter.setPen(look.color("muted"))
            draw_text(painter, QPointF(start, look.baseline(0, foot, "fsSm")), words, font, px)
            rule(painter, QRectF(left, foot, width, 1), look.color("faint"))
        painter.end()

    def paintSection(self, painter, rect, index):  # noqa: N802
        if not rect.isValid():
            return
        look = self.look
        column = self.columns[index]
        rect = QRectF(rect).adjusted(0, self.over_height(), 0, 0)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rule(painter, QRectF(rect.left(), rect.bottom() - 1, rect.width(), 1),
             look.color("border"))
        pieces = self.pieces(column)
        width = sum(laid_out_width(f, t, QFontInfoPx(f)) for t, f, _ in pieces)
        calc = worked_out(column)
        if calc:
            width += 4 + SMALL_ICON
        first = index == 0
        left = look.px("padX") if first else CELL_PAD
        right = right_pad(column)
        if column.align == "right":
            x = rect.right() - right - width
        elif column.align == "center":
            x = rect.center().x() - width / 2
        else:
            x = rect.left() + left
        # What is too wide for its heading's room starts at the left, as it does in a browser.
        x = max(x, rect.left() + left)
        base = look.baseline(rect.top(), rect.height() - 1, "lblSize")
        painter.setPen(look.color("muted"))
        for piece, face, drop in pieces:
            painter.setFont(face)
            painter.drawText(QPointF(x, base + drop), piece)
            x += laid_out_width(face, piece, QFontInfoPx(face))
        if calc:
            icons.paint(painter, QRectF(x + 4, base + 1 - SMALL_ICON, SMALL_ICON, SMALL_ICON),
                        "calc", look.color("faint"))
        painter.restore()


def QFontInfoPx(font):  # noqa: N802 (a function named as what it reads)
    """The size, in px, that ``font`` is drawn at."""
    from PySide6.QtGui import QFontInfo
    return QFontInfo(font).pixelSize() or 1


# ---- the grid ---------------------------------------------------------------------------------

class SpecTableView(Themed, QTableView):
    """The grid of a SpecTableModel. ``rowsSelected`` says the keys of the rows that the
    person selected; ``deleteRequested`` and ``addRequested`` the Delete and Insert keys;
    ``refused`` the message of a paste that was refused. ``editTried`` says that a cell was
    double-clicked, typed into or ticked while the cells can't be edited (the window says
    why)."""

    rowsSelected = Signal(list)
    deleteRequested = Signal()
    addRequested = Signal()
    refused = Signal(str)
    pasted = Signal(list)
    editTried = Signal()
    #: A cell's editor opened, was refused or closed: the page moves its chip.
    editorChanged = Signal()
    #: Export table to CSV… was chosen in the table's menu (the window asks where).
    exportRequested = Signal()

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.setModel(model)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        triggers = QAbstractItemView.EditTrigger
        self.setEditTriggers(triggers.DoubleClicked | triggers.EditKeyPressed
                             | triggers.AnyKeyPressed)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setFrameShape(QTableView.Shape.NoFrame)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.verticalHeader().hide()
        self.setHorizontalHeader(GridHeader(self))
        self.horizontalHeader().show()
        rows = self.verticalHeader()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        rows.setMinimumSectionSize(1)
        self.delegate = GridDelegate(self)
        self.setItemDelegate(self.delegate)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().installEventFilter(self)  # to keep it under the headings
        self._trimming = False
        self._kept = None
        self._syncing = False
        self._committing = False
        self.error_cell = None  # the QPersistentModelIndex of the refused cell
        model.modelAboutToBeReset.connect(self._remember)
        model.modelReset.connect(self._restore)
        self.selectionModel().selectionChanged.connect(self._selection_changed)
        self.delete_action = QAction("Delete", self)
        self.delete_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Delete))
        self.delete_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.delete_action.triggered.connect(lambda _c=False: self.deleteRequested.emit())
        self.addAction(self.delete_action)
        self.restyle()

    @property
    def spec(self):
        return self.model().spec

    @property
    def columns(self):
        return self.model().columns

    def restyle(self):
        look = self.look
        row = round(look.px("tbRowH"))
        self.verticalHeader().setDefaultSectionSize(row)
        self.horizontalHeader().setFixedHeight(self.horizontalHeader().lines_height())
        self.setFont(look.font("fs", 400))
        self.fit_columns()
        self.viewport().update()
        self.horizontalHeader().viewport().update()

    # ---- the columns
    def shares(self):
        for shares in SHARES.get(self.spec.name, ()):
            if len(shares) == len(self.columns):
                return shares
        widths = [c.width for c in self.columns]
        return tuple(100 * w / sum(widths) for w in widths)

    def fit_columns(self):
        """Give each column its share of the grid's width: the viewport's, but not less than
        MIN_WIDTH, or for more than FEW columns than theirs, when the grid scrolls across."""
        own = sum(c.width for c in self.columns) if len(self.columns) > FEW else 0
        total = max(MIN_WIDTH, own, self.viewport().width())
        shares = self.shares()
        header = self.horizontalHeader()
        header.blockSignals(True)
        edge = 0
        for i in range(len(shares)):
            nxt = round(total * sum(shares[:i + 1]) / 100)
            self.setColumnWidth(i, nxt - edge)
            edge = nxt
        header.blockSignals(False)
        header.viewport().update()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.fit_columns()
        self.editorChanged.emit()

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.verticalScrollBar() and event.type() in (
                QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self._trim_bar()
        return super().eventFilter(watched, event)

    def _trim_bar(self):
        """Start the vertical scroll bar under the heading row, as the mockup draws it, which
        Qt starts at the grid's top, beside the headings, and ends where it does."""
        bar, top = self.verticalScrollBar(), self.horizontalHeader().geometry().bottom() + 1
        if self._trimming or not bar.isVisible() or bar.y() >= top:
            return
        self._trimming = True
        try:
            bar.setGeometry(bar.x(), top, bar.width(), bar.geometry().bottom() + 1 - top)
        finally:
            self._trimming = False

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        super().scrollContentsBy(dx, dy)
        self.editorChanged.emit()

    # ---- selecting
    def selected_rows(self):
        """The rows with a cell selected, in order, read from the selection's ranges."""
        return sorted({row for part in self.selectionModel().selection()
                       for row in range(part.top(), part.bottom() + 1)})

    def selected_keys(self):
        model = self.model()
        return [model.key_at(row) for row in self.selected_rows()]

    def _selected_cells(self):
        cells = {}
        for part in self.selectionModel().selection():
            columns = set(range(part.left(), part.right() + 1))
            for row in range(part.top(), part.bottom() + 1):
                cells.setdefault(row, set()).update(columns)
        return cells

    def _selection_changed(self, *_args):
        if not self._syncing and not self.model().resetting:
            self.rowsSelected.emit(self.selected_keys())

    def select_keys(self, keys, scroll=True):
        """Select the rows with these keys that the table shows, and nothing else, and show
        the first, without saying so: for a selection made elsewhere."""
        model = self.model()
        rows = sorted(r for r in (model.row_of(k) for k in keys) if r is not None)
        self._syncing = True
        try:
            selection = QItemSelection()
            last = model.columnCount() - 1
            for first, end in _runs(rows):
                selection.select(model.index(first, 0), model.index(end, last))
            flags = QItemSelectionModel.SelectionFlag
            self.selectionModel().select(selection, flags.ClearAndSelect)
            current = self.currentIndex()
            if rows and not (len(rows) > 1 and current.isValid() and current.row() in set(rows)):
                # (with several rows selected, a current cell among them stays, and the grid
                # where it is scrolled: an edit selects them again)
                column = current.column() if current.isValid() else 0
                self.selectionModel().setCurrentIndex(model.index(rows[0], column),
                                                      flags.NoUpdate)
                if scroll:
                    first, bar = model.index(rows[0], 0), self.verticalScrollBar()
                    was = bar.value()
                    self.scrollTo(first, QAbstractItemView.ScrollHint.EnsureVisible)
                    if len(rows) > 1 and bar.value() != was:  # as many of them as fit
                        self.scrollTo(first, QAbstractItemView.ScrollHint.PositionAtTop)
        finally:
            self._syncing = False

    # ---- editing
    @property
    def has_editor(self):
        return self.delegate.editor is not None and self._open()

    def _open(self):
        cell = self.delegate.cell
        return (cell is not None and cell.isValid() and self.indexWidget(
            self.model().index(cell.row(), cell.column())) is self.delegate.editor)

    def edit(self, index, trigger=None, event=None):
        """Open the editor of the cell at ``index``, as edit(index) does from code, or as Qt
        asks with ``trigger`` and ``event``, a key or a click, unless the cells can't be
        edited now: then a double-click, F2, a key typed or a click on a tick box says so
        (editTried), and is taken."""
        if trigger is None:
            return super().edit(index)
        if not self.model().editable and self._tried(index, trigger, event):
            self.editTried.emit()
            return True
        opened = super().edit(index, trigger, event)
        return opened

    def _tried(self, index, trigger, event):
        if not index.isValid():
            return False
        column = self.columns[index.column()]
        triggers = QAbstractItemView.EditTrigger
        if column.kind == "check":
            if trigger == triggers.AnyKeyPressed:
                return event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Select)
            if event is None or event.type() != QEvent.Type.MouseButtonRelease:
                return False
            option = QStyleOptionViewItem()
            self.initViewItemOption(option)
            option.rect = self.visualRect(index)
            return (event.button() == Qt.MouseButton.LeftButton and self.delegate.box(
                option.rect).adjusted(-3, -3, 3, 3).contains(event.position()))
        return column.editable and trigger in (triggers.DoubleClicked, triggers.EditKeyPressed,
                                               triggers.AnyKeyPressed)

    def commit_editor(self, editor, hint, leaving=False):
        """Write what ``editor`` holds, as Enter does (``hint`` NoHint), or Tab (EditNextItem)
        or Shift+Tab (EditPreviousItem), or the keyboard leaving. A refusal keeps the editor
        open with the typed text and the message; a write that can't be made now closes it."""
        delegate = self.delegate
        if editor is not delegate.editor or not self._open():
            return False
        cell = delegate.cell
        index = self.model().index(cell.row(), cell.column())
        key_row, column_no = cell.row(), cell.column()
        self._committing = True
        try:
            written = self.model().setData(index, editor.text(), EDIT)
        finally:
            self._committing = False
        if not written and self.model().refusal:
            editor.set_error(self.model().refusal)
            self.error_cell = QPersistentModelIndex(index)
            self.editorChanged.emit()
            return False
        key = self.model().written if written else None
        if key is not None and not self.model().holds(key):
            # A load given another load case left the table, which holds one's: it is still what
            # is selected, and so the others show it, and the table, in the case it is in now.
            self.rowsSelected.emit([key])
        # The edit made the page catch up, which closes the editor if the rows started again.
        if editor is delegate.editor and self._open():
            self.close_editor(editor)
        if written and hint != QAbstractItemDelegate.EndEditHint.NoHint and not leaving:
            self._move(key_row, column_no, hint)
        return written

    def cancel_editor(self, editor):
        """Give up the editor: nothing is written, and its refusal, if any, is forgotten."""
        if editor is self.delegate.editor and self._open():
            self.close_editor(editor)

    def close_editor(self, editor):
        self.error_cell = None
        self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.RevertModelCache)
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.editorChanged.emit()

    def editor_gone(self, _editor):
        self.error_cell = None
        QTimer.singleShot(0, self, self.editorChanged.emit)

    def editor_moved(self, _editor, _rect):
        self.editorChanged.emit()

    def commit(self, again_ok=False):
        """Write what the cell being typed into holds, if one is, as Return would, so that it
        counts, as for Run analysis. Returns whether it holds it now, or none was being typed
        into. With ``again_ok``, a value refused already is let go instead (the person moved
        on)."""
        if not self.has_editor:
            return True
        editor = self.delegate.editor
        if again_ok and editor.error:
            self.cancel_editor(editor)
            return True
        return self.commit_editor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def restate_typed(self, was, now):
        """The units shown changed from ``was`` to ``now`` (flexus.core.units.Units): a number
        typed into the cell being edited, not yet written, is re-stated in ``now`` so that it
        still means what was typed."""
        if not self.has_editor:
            return
        editor, cell = self.delegate.editor, self.delegate.cell
        column = self.columns[cell.column()]
        if not column.quantity or editor.text() == self.delegate._shown:
            return  # no number of a quantity, or not typed into: it follows the units
        try:
            value = units.parse(editor.text(), column.header)
        except ValueError:
            return
        quantity = column.quantity
        editor.setText(units.field_text(units.convert(quantity, value, was.label(quantity),
                                                      now.label(quantity))))

    def _move(self, row, column, hint):
        """Go on from the cell at (``row``, ``column``), just written, to the next (or the
        previous) editable one, and open its editor with its value selected. The row is
        found by its key if the edit renamed it."""
        model = self.model()
        found = model.row_of(model.written) if model.written is not None else None
        row = row if found is None else found
        step = 1 if hint == QAbstractItemDelegate.EndEditHint.EditNextItem else -1
        columns = model.columnCount()
        position = row * columns + column
        count = model.rowCount() * columns
        position += step
        while 0 <= position < count:
            row, column = divmod(position, columns)
            target = model.index(row, column)
            if model.flags(target) & Qt.ItemFlag.ItemIsEditable:
                self.setCurrentIndex(target)
                self.edit(target)
                return
            position += step

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if self.state() != QAbstractItemView.State.EditingState:
            if key == Qt.Key.Key_Delete:
                self.deleteRequested.emit()
                return
            if key == Qt.Key.Key_Insert:
                self.addRequested.emit()
                return
            if event.matches(QKeySequence.StandardKey.Copy):
                self.copy()
                return
            if event.matches(QKeySequence.StandardKey.Paste):
                self.paste(QGuiApplication.clipboard().text())
                return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802 (Qt's name)
        show_table_menu(self, event)

    # ---- copying and pasting
    def copy(self):
        """Copy the selected rows to the clipboard, a line for each and a tab between cells,
        which a spreadsheet pastes as cells: numbers to 10 significant figures, as an editor
        starts with them, so that what is pasted back reads as the same."""
        self._copy_rows(self.selected_rows())

    def copy_all(self):
        """Copy every row the table shows, as copy copies a selection (Copy whole table)."""
        self._copy_rows(range(self.model().rowCount()))

    def _copy_rows(self, rows):
        model = self.model()
        lines = []
        for row in rows:
            values = model.values(row)
            if values is None:
                continue
            lines.append("\t".join(tables.copy_text(c, values[c.key]) for c in self.columns))
        if lines:
            QGuiApplication.clipboard().setText("\n".join(lines))

    def paste(self, text):
        """Paste tab-separated cells at the current cell: one edit of all of them (rows past
        the last become new rows). Said refused, changing nothing, through ``refused``, if a
        cell can't be read or the project refuses a row. Returns whether it was made."""
        model = self.model()
        if not model.editable:
            self.editTried.emit()
            return False
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if lines and lines[-1] == "":
            lines.pop()  # a spreadsheet ends its last line too
        if not lines:
            return False
        current = self.currentIndex()
        top, left = (current.row(), current.column()) if current.isValid() else (0, 0)
        cells = [(top + r, left + c, cell) for r, line in enumerate(lines)
                 for c, cell in enumerate(line.split("\t"))]
        try:
            edit = tables.plan_paste(self.spec, model.project, list(model.keys), cells)
            if edit is None:
                return True
            result = model._write(edit)
        except ValueError as exc:  # CellError is one
            self.refused.emit(str(exc))
            return False
        if result is BLOCKED:
            return False
        self.pasted.emit([key for _row, key in (result or ())])
        return True

    # ---- keeping the selection as the model starts again
    def _remember(self):
        # An editor still open, as one Tab opened after a cell's edit renamed its row, closes
        # now, while its cell is there.
        if self.has_editor:
            self.closeEditor(self.delegate.editor, QAbstractItemDelegate.EndEditHint.NoHint)
        model = self.model()
        model.resetting = True
        current = self.currentIndex()
        self._kept = ([(model.key_at(row), frozenset(columns))
                       for row, columns in self._selected_cells().items()],
                      (model.key_at(current.row()), self.columns[current.column()].key)
                      if current.isValid() else None)

    def _restore(self):
        """Select the same rows, found by key, renamed ones by their new keys, and make the
        same cell current. The table stays scrolled as it was."""
        self.fit_columns()  # there may be others now
        kept, self._kept = self._kept, None
        model = self.model()
        model.resetting = False
        if kept is None or not model.keeping:
            if not model.keeping:
                self.rowsSelected.emit([])
            return
        cells, current = kept
        rows = sorted(r for r in (model.row_of(model.renamed.get(key, key))
                                  for key, _columns in cells) if r is not None)
        self._syncing = True
        try:
            selection = QItemSelection()
            for first, end in _runs(rows):
                selection.select(model.index(first, 0), model.index(end, model.columnCount() - 1))
            flags = QItemSelectionModel.SelectionFlag
            self.selectionModel().select(selection, flags.ClearAndSelect)
            if current is not None:
                row = model.row_of(model.renamed.get(current[0], current[0]))
                if row is not None:
                    column = next((i for i, c in enumerate(self.columns)
                                   if c.key == current[1]), 0)
                    self.selectionModel().setCurrentIndex(model.index(row, column),
                                                          flags.NoUpdate)
        finally:
            self._syncing = False
        if model.renamed:
            # A row selected was renamed by an edit: the others are told its new key. (Rows
            # that left the table, as an edit or the filter drops them, are not the table's
            # to say: the window's selection stays what it is.)
            self.rowsSelected.emit(self.selected_keys())


SpecTableModel.resetting = False


# ---- the strip and the page ---------------------------------------------------------------------

class GhostLabelButton(_Button):
    """A ghost button of the strip, Add or Delete: 24 px high, padded 8 px, a 1 px border,
    a muted icon, 14 px, then 6 px, and its name, small and heavy."""

    def __init__(self, icon, text, tip, parent=None):
        super().__init__(parent)
        self.setProperty("icon", icon)
        self.setText(text)
        self.setToolTip(tip)
        self.setAccessibleName(text)
        self.icon_key = icon
        #: Whether it shows its name beside its icon, or for want of room, the icon alone.
        self.named = True

    def icon_name(self):
        return self.icon_key

    def _font(self):
        return unhinted(self.look.font("fsSm", 500))

    def sizeHint(self):  # noqa: N802
        width = 6 + laid_out_width(self._font(), self.text(), self.look.px("fsSm"))
        return QSize(round(1 + 8 + 14 + (width if self.named else 0) + 8 + 1 + 0.49), 24)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isEnabled()
        self.paint_with(painter, look.color("muted" if on else "faint"),
                        look.color("text" if on else "faint"))

    def paint_with(self, painter, icon_ink, ink):
        """Draw it with its icon in ``icon_ink`` and its name in ``ink``."""
        look, rect = self.look, QRectF(self.rect())
        paint_bordered(painter, rect, look.px("rBtn"),
                       look.color("panelAlt") if self._hovered() else None,
                       look.color("border"), 1.0)
        icons.paint(painter, QRectF(rect.left() + 1 + 8, rect.center().y() - 7, 14, 14),
                    self.icon_key, icon_ink)
        if not self.named:
            return
        painter.setPen(ink)
        draw_text(painter, QPointF(rect.left() + 1 + 8 + 14 + 6,
                                   look.baseline(rect.top() + 1, 22, "fsSm")),
                  self.text(), self._font(), look.px("fsSm"))


class FilterBox(HistoryKeys, Themed, QLineEdit):
    """The strip's filter: 200 px wide (``width``), 24 high, a search icon at its left, its
    placeholder after it, in the small text."""

    def __init__(self, placeholder, parent=None, width=200):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(False)
        self.setAccessibleName(placeholder.rstrip("…"))
        self.setFixedSize(width, 24)
        self.restyle()

    def restyle(self):
        look = self.look
        self.setFont(look.font("fsSm", 400))
        # The box itself is painted in paintEvent, on whole device px; Qt's text goes on it.
        self.setStyleSheet(
            f"QLineEdit {{ background: transparent; color: {look.color('text').name()}; "
            "border: 0; padding: 0 8px 0 28px; min-height: 0; "
            "placeholder-text-color: transparent; }")
        pal = self.palette()
        # Qt's own placeholder stands a px low: it is drawn in paintEvent, on the mockup's
        # baseline.
        pal.setColor(pal.ColorRole.PlaceholderText, Qt.GlobalColor.transparent)
        self.setPalette(pal)

    def paintEvent(self, event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("field"),
                       look.color("accent" if self.hasFocus() else "border"), 1.0)
        painter.end()
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.paint(painter, QRectF(8, self.height() / 2 - 7, 14, 14), "search",
                    look.color("faint"))
        if not self.text():
            painter.setPen(look.color("faint"))
            draw_text(painter, QPointF(29, look.baseline(1, self.height() - 2, "fsSm")),
                      self.placeholderText(), unhinted(look.font("fsSm", 400)),
                      look.px("fsSm"))


class Strip(Themed, QWidget):
    """The strip above the grid: the count of rows, an (i) whose tooltip is the table's hint,
    the filter, and at the right Add and Delete, with Generate… (``generate``, else None)
    before them over the combinations."""

    #: The filter's width, in px.
    FILTER = 200

    def __init__(self, spec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.shown, self.total, self.where = 0, 0, ""
        one, many = WORDS[spec.name]
        self.info = GhostButton("about", "", 20, 14, "rSm", self)
        self.tell(spec.hint)
        self.filter = FilterBox(f"Filter {many}…", self, self.FILTER)
        #: Its buttons at the right, from the left.
        self.buttons = self.make_buttons(one, many)
        self.setFixedHeight(round(self.look.px("tbStripH")))

    def tell(self, hint):
        """Have the (i) say ``hint``, what the table holds."""
        self.info.setToolTip(hint)
        self.info.setAccessibleName(f"About this table: {hint}")

    def make_buttons(self, one, many):
        """Make what stands at the right, for a table whose rows are called ``one`` and
        ``many``: the buttons, from the left."""
        self.generate = (GhostLabelButton("generate", "Generate…", generating.TIP, self)
                         if self.spec.name == "combinations" else None)
        self.add = GhostLabelButton("plus", "Add", f"Add a {one} (Insert)", self)
        self.delete = GhostLabelButton("trash", "Delete",
                                       f"Delete the selected {many} (Del)", self)
        return [b for b in (self.generate, self.add, self.delete) if b is not None]

    def set_counts(self, shown, total, where=""):
        self.shown, self.total, self.where = shown, total, where
        self.setAccessibleName(self.count_text())
        self._place()
        self.update()

    def count_text(self):
        return count_words(self.spec, self.shown, self.total, self.where)

    def _parts(self):
        """The count as drawn: (the numbers' text, the words after them). A load case's name in
        them is cut short where the filter would stand under the buttons."""
        text = self.count_text()
        found = re.match(r"^((?:\d+ of )?\d+)( .*)$", text)
        numbers, words = found.group(1), found.group(2)
        if self.where:
            bold, plain = self._fonts()
            px = self.look.px("fsSm")
            room = (self.width() - 2 * self.look.px("padX") - laid_out_width(bold, numbers, px)
                    - BESIDE_COUNT - self.filter.width()
                    - sum(button.sizeHint().width() + 6 for button in (self.add, self.delete)))
            words = QFontMetricsF(plain).elidedText(
                words, Qt.TextElideMode.ElideRight, room * QFontInfoPx(plain) / px)
        return numbers, words

    def restyle(self):
        self.setFixedHeight(round(self.look.px("tbStripH")))
        self._place()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def _fonts(self):
        look = self.look
        return (unhinted(look.font("fsSm", 500, "mono")), unhinted(look.font("fsSm", 400)))

    def count_width(self):
        numbers, words = self._parts()
        bold, plain = self._fonts()
        px = self.look.px("fsSm")
        return laid_out_width(bold, numbers, px) + laid_out_width(plain, words, px)

    def _place(self):
        look = self.look
        pad = look.px("padX")
        middle = self.height() / 2
        width = self.count_width()
        self.setToolTip("" if self._parts()[1] in self.count_text() else self.count_text())
        x = pad + width + 8 - 4  # 8 px on, less the (i)'s 4 px
        self.info.move(round(x), round(middle - 10))
        self.filter.move(round(pad + width + BESIDE_COUNT), round(middle - 12))
        right = self.width() - pad
        for button in reversed(self.buttons):
            size = button.sizeHint()
            right -= size.width()
            button.setGeometry(round(right), round(middle - 12), size.width(), 24)
            right -= 6

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        numbers, words = self._parts()
        bold, plain = self._fonts()
        px = look.px("fsSm")
        # The line is 1.35 times the size, centred in the strip.
        base = look.baseline(self.height() / 2 - look.line("fsSm") / 2, look.line("fsSm"), "fsSm")
        x = look.px("padX")
        painter.setPen(look.color("text"))
        draw_text(painter, QPointF(x, look.baseline(
            self.height() / 2 - look.line("fsSm") / 2, look.line("fsSm"), "fsSm", "mono")),
            numbers, bold, px)
        x += laid_out_width(bold, numbers, px)
        painter.setPen(look.color("muted"))
        draw_text(painter, QPointF(x, base), words, plain, px)


class Foot(_Button):
    """The last line, pinned under the grid: a plus and "Add a member, or paste rows from a
    spreadsheet (Ctrl+V)", faint; pressing it is Add."""

    def __init__(self, spec, parent=None):
        super().__init__(parent)
        one, _many = WORDS[spec.name]
        self.words = f"Add a {one}, or paste rows from a spreadsheet (Ctrl+V)"
        self.setText(self.words)
        self.setToolTip(f"Add a {one} (Insert)")
        self.setAccessibleName(self.words)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(self.look.px("tbFootH")))

    def restyle(self):
        self.setFixedHeight(round(self.look.px("tbFootH")))

    def sizeHint(self):  # noqa: N802
        return QSize(100, round(self.look.px("tbFootH")))

    def icon_name(self):
        return "plus"

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        if self._hovered():
            painter.fillRect(rect, look.color("panelAlt"))
        ink = look.color("faint") if not self._hovered() else look.color("muted")
        x = look.px("padX")
        icons.paint(painter, QRectF(x, rect.center().y() - 6, 12, 12), "plus", ink)
        painter.setPen(ink)
        font = unhinted(look.font("fsSm", 400))
        draw_text(painter, QPointF(x + 12 + 6, look.baseline(
            rect.center().y() - look.line("fsSm") / 2, look.line("fsSm"), "fsSm")),
            self.words, font, look.px("fsSm"))

    def paint_ring(self, painter):
        paint_ring(painter, QRectF(self.rect()), (0.0,) * 4, self.look.color("accent"))


class TablePage(Themed, QWidget):
    """One table of the model, as a tab of the bottom panel: its strip, grid and last line.
    The window gives it ``project_of()`` and ``write(edit)`` (SpecTableModel's) and listens
    to ``rowsSelected`` (the keys of the rows the person selected), ``addRequested``,
    ``deleteRequested``, ``generateRequested`` (for the combinations), ``refused`` (a paste
    that was refused, or a message to say) and ``editTried``."""

    rowsSelected = Signal(list)
    addRequested = Signal()
    deleteRequested = Signal()
    generateRequested = Signal()
    refused = Signal(str)
    editTried = Signal()
    pasted = Signal(list)
    countChanged = Signal()
    #: The filter changed which rows are shown.
    filterChanged = Signal()
    #: Export table to CSV… was chosen in the table's menu.
    exportRequested = Signal()

    #: What its strip and its last line are.
    STRIP, FOOT = Strip, Foot

    def __init__(self, spec, project_of, write, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.model = SpecTableModel(spec, project_of, write, self)
        self.strip = self.STRIP(spec, self)
        self.view = SpecTableView(self.model, self)
        self.foot = self.FOOT(spec, self)
        self.chip = ErrorChip(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.strip)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.foot)
        self.setAccessibleName(spec.title)
        self.setFocusProxy(self.view)
        self._update_counts()
        self.strip.tell(spec.hint_for(self.model.project))
        self.strip.filter.textChanged.connect(self._filtered)
        for button, requested in ((self.strip.add, self.addRequested),
                                  (self.strip.delete, self.deleteRequested),
                                  (self.strip.generate, self.generateRequested)):
            if button is not None:
                button.clicked.connect(requested)
        if isinstance(self.foot, Foot):
            self.foot.clicked.connect(self.addRequested)
        view = self.view
        view.rowsSelected.connect(self.rowsSelected)
        view.addRequested.connect(self.addRequested)
        view.deleteRequested.connect(self.deleteRequested)
        view.refused.connect(self.refused)
        view.pasted.connect(self.pasted)
        view.editTried.connect(self.editTried)
        view.editorChanged.connect(self._place_chip)
        view.exportRequested.connect(self.exportRequested)
        self.model.modelReset.connect(self._update_counts)

    # ---- what it shows
    def _filtered(self, text):
        if self.view.has_editor:
            self.view.commit(again_ok=True)
        self.model.set_filter(text)
        self._update_counts()
        self.filterChanged.emit()

    def _update_counts(self):
        self.strip.set_counts(self.model.rowCount(), self.model.total, self.model.where)
        self.countChanged.emit()

    @property
    def rows(self):
        """How many rows the table has, whatever the filter shows."""
        return self.model.total

    def refresh(self, fresh=False, case=None):
        """Catch up with the project, after any edit or another project, or with the load case
        whose loads alone a table of loads holds (``case``, SpecTableModel.refresh): repaint, or
        start again with its rows, the selection kept by key. The headings and values follow the
        units. Returns whether it started again."""
        started = self.model.refresh(fresh, case)
        self.strip.tell(self.spec.hint_for(self.model.project))
        self.view.horizontalHeader().viewport().update()
        self._update_counts()
        return started

    def set_editable(self, on):
        """Let cells be edited and rows added and deleted, or with False, not."""
        self.model.set_editable(on)
        for button in (*self.strip.buttons, self.foot):
            button.setEnabled(bool(on))

    def select_keys(self, keys, scroll=True):
        self.view.select_keys(keys, scroll)

    def restate_typed(self, was, now):
        """The units changed: a number typed into a cell, not written, says the same."""
        if was is not None:
            self.view.restate_typed(was, now)

    def selected_keys(self):
        return self.view.selected_keys()

    @property
    def typing(self):
        """Whether a cell is being typed into."""
        return self.view.has_editor

    def commit(self, again_ok=False):
        """Write the cell being typed into, if one is: whether it holds it now."""
        return self.view.commit(again_ok)

    def say(self, message):
        self.refused.emit(message)

    def restyle(self):
        self.view.restyle()
        self.chip.hide()

    def _place_chip(self):
        """Put the chip under the refused cell, or hide it."""
        view = self.view
        cell = view.error_cell
        editor = view.delegate.editor
        if cell is None or not cell.isValid() or editor is None or not editor.error:
            self.chip.hide()
            return
        rect = view.visualRect(view.model().index(cell.row(), cell.column()))
        if not rect.isValid() or rect.isEmpty():
            self.chip.hide()
            return
        top_left = view.viewport().mapTo(self, rect.topLeft())
        self.chip.show_message(editor.error, QRect(top_left, rect.size()))

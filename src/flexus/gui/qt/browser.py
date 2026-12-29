"""The Browser panel, drawn to the mockups (docs/design/mockups/Main.dc.html): the MODEL
header with Filter the browser and Collapse all, then one list that scrolls, the model tree,
the STUDIES heading and the studies, the RESULTS heading and the results of the current
study. What it lists is flexus.app.browser's; here it is drawn and answers the mouse and the
keyboard.

The list is a QTreeView over a model of its own (BrowserModel), every row painted by
BrowserDelegate to the mockups' rules (row_layout): Qt's view lays out and paints only the
rows on screen, and asks for no others, so a model of 20,000 members opens quickly; it gives
the keyboard, type-ahead and screen readers' tree for nothing. Qt's own drawing of branches,
selection and the focus frame is off: the delegate draws everything, and the selection and
the current study are the window's own, not Qt's, since the mockups keep the two apart.

The mockups don't draw Filter's field, a row under the pointer, the marks of the states a
study can be in but finished, or the keyboard's ring: they are designed here (D3, D7, D8),
each in one place, marked with its decision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import (QAbstractItemModel, QElapsedTimer, QEvent, QItemSelectionModel,
                            QModelIndex, QObject, QPersistentModelIndex, QPointF, QRectF, QSize,
                            Qt, QTimer, Signal)
from PySide6.QtGui import QAction, QContextMenuEvent, QFontMetricsF, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QLineEdit, QMenu, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem, QToolButton, QTreeView,
                               QVBoxLayout, QWidget)

from ...app import browser as listing
from . import icons
from .chrome import (KEYBOARD, MODIFIERS, RETURNING, GhostButton, HistoryKeys, PanelHeader, Themed,
                     _Button, draw_text, laid_out_width, paint_ring)
from .look import layout_units, paint_box, rounded, snapped, unhinted

#: The roles the model gives besides Qt's: the Row, how deep it is, whether it stands for
#: the selection, and how many lines it has (0 for a heading).
RowRole, DepthRole, SelectedRole, LinesRole = (Qt.ItemDataRole.UserRole + n for n in range(1, 5))
#: A heading row's height; a two-line row's lines, 17 px over 15; the indent of each level,
#: a chevron, 16 px, and its gap, 6 px.
HEADING, FIRST_LINE, SECOND_LINE, STEP = 24, 17, 15, 22
#: The size of a combination's sum, in the font of the numbers, at the right of its row.
SUM = 11
#: D3: the mark of a study that isn't current, by its state, (icon, colour token), at the
#: mockups' check's place: Finished their check, muted; Running Run's play, filled, in the
#: accent; Skipped a warning, muted; Didn't run and Failed a warning in the warning colour;
#: Out of date the loop, muted; Not run none.
MARKS = {"done": ("check", "muted"), "running": ("play", "accent"),
         "skipped": ("warn", "muted"), "didnt_run": ("warn", "warning"),
         "failed": ("warn", "warning"), "stale": ("loop", "muted")}
#: D7: the fill of a row that acts under the pointer, which the mockups don't draw: the
#: alternate panel colour, as the chrome's buttons light up; None for no hover.
HOVER = "panelAlt"
#: D6: whether the selection follows the keyboard's row onto a row of the model.
KEYS_SELECT = True
#: D5: whether a pick in the 3D view opens the groups that hide its rows. The FEA mockup
#: draws a member picked in 3D under a closed Geometry, so it doesn't.
PICK_OPENS = False
#: D8: how long after the last key the filter is applied, in ms.
FILTER_DELAY = 150


# ---- where a row's parts go ----------------------------------------------------------------

@dataclass(frozen=True)
class Layout:
    """Where a row's parts go, in px from the row's top-left, exact (Chrome's layout): the
    chevron's, icon's, mark's and dot's boxes, (x, y, size), or None; where its name starts
    and its baseline, and how much room it has before the right padding, a mark or the dot;
    the count's right edge and baseline; the second line's baseline."""

    chevron: tuple | None
    icon: tuple | None
    name: tuple
    room: float
    count: tuple
    subtitle: float | None
    mark: tuple | None
    dot: tuple | None


def row_height(look, row):
    """A row's height: a heading 24 px, a two-line row or the current study the look's
    rowH + 10 (the mockups' rowH2), any other rowH."""
    if row.kind == "heading":
        return HEADING
    return round(look.px("rowH")) + (10 if row.tall else 0)


def _centred(look, height, size):
    """The baseline of a line of text of ``size`` centred in ``height``, as CSS centres it."""
    line = look.line(size)
    return look.baseline(layout_units((height - line) / 2), line, size)


def _sum_baseline(look, height):
    """The baseline of a sum centred in ``height``: SUM px in the font of the numbers, on one
    baseline with the small text it is set in, whose line the two together make."""
    above = below = 0
    for size, role in (("fsSm", "ui"), (SUM, "mono")):
        line = look.line(size)
        base = look.baseline(0, line, size, role)
        above, below = max(above, base), max(below, line - base)
    return layout_units((height - above - below) / 2) + above


def row_layout(look, row, depth, w, h):
    """Every box and baseline of ``row``, ``depth`` levels down, in a row ``w`` by ``h`` px,
    by the mockups' rules (L3, L5). A name stands where the icon would, or the chevron, that
    its row doesn't have. The current load case's dot stands 3 px clear either side, with its
    count before it; the current study's has none."""
    if row.kind == "heading":
        # The title in the label font on a line of 14 px, 5 px down; the right text, small,
        # on its own line centred, ending 8 px in.
        return Layout(None, None, (8, look.baseline(5, 14, "lblSize")), w - 16,
                      (w - 8, _centred(look, h, "fsSm")), None, None, None)
    indent = STEP * depth
    dotted = row.current and row.kind != "result"
    right = w - (8 if dotted else 6)
    chevron = (2 + indent, (h - 16) / 2, 16) if row.kind == "group" else None
    icon = (24 + indent, (h - 16) / 2, 16) if row.icon else None
    mark = dot = None
    beside = 0
    if row.current and row.kind == "study":
        dot, beside = (right - 8, (h - 8) / 2, 8), 8 + 4
    elif dotted:
        dot, right = (right - 11, (h - 8) / 2, 8), right - 20
    elif row.mark in MARKS:
        mark, beside = (right - 12, (h - 12) / 2, 12), 12 + 4
    x = (46 if row.icon else 24 if row.kind in ("group", "note") else 2) + indent
    room = right - x - beside
    if row.subtitle:
        top = layout_units((h - FIRST_LINE - SECOND_LINE) / 2)
        name = look.baseline(top, FIRST_LINE, "fs")
        count = (look.baseline(top, FIRST_LINE, "fsSm") if row.count_on_first_line
                 else _centred(look, h, "fsSm"))
        return Layout(chevron, icon, (x, name), room, (right, count),
                      look.baseline(top + FIRST_LINE, SECOND_LINE, "fsSm"), mark, dot)
    name = _centred(look, h, "fsSm" if row.kind == "note" else "fs")
    count = _sum_baseline(look, h) if row.mono else _centred(look, h, "fsSm")
    return Layout(chevron, icon, (x, name), room, (right, count), None, mark, dot)


def card_inset(border, scale):
    """How far, in px, Chrome's card has its content wider at each side than the whole px of
    margin it is given here: Chrome floors the card's border to whole device px, 1 of 1.25 at
    125 %, so a row's fill reaches the device px that is past the card's margin."""
    return border - math.floor(border * scale + 1e-6) / scale


def painted(painter, y):
    """A baseline ``y`` px down as Chrome paints it: on the nearest device pixel, halves
    down the page (half_up at 100 %)."""
    t = painter.deviceTransform()
    return (math.floor(y * t.m22() + t.dy() + 0.5) - t.dy()) / t.m22()


# ---- the model --------------------------------------------------------------------------------

class _Rows:
    """The rows of the top of the list or of a group in it: where it is, (the id of the
    rows it is in, its row there), how deep its rows are, and whether they are LazyRows,
    whose rows have none under them and are all one line."""

    __slots__ = ("depth", "lazy", "parent", "rows")

    def __init__(self, rows, parent, depth):
        self.rows, self.parent, self.depth = rows, parent, depth
        self.lazy = isinstance(rows, listing.LazyRows)


def _same_shape(a, b):
    """Whether two rows have the same key and the same rows under them, by key."""
    if a.key != b.key or a.kind != b.kind:
        return False
    if a.children is b.children:
        return True
    if isinstance(a.children, listing.LazyRows) or isinstance(b.children, listing.LazyRows):
        return False
    return len(a.children) == len(b.children) and all(
        _same_shape(x, y) for x, y in zip(a.children, b.children, strict=True))


class BrowserModel(QAbstractItemModel):
    """The Browser's list for Qt's view: the model's parts, the STUDIES heading, the
    studies, the RESULTS heading, and the results or a note, given by set_model,
    set_studies and set_results, and only the rows that match the filter (set_filter).

    One column. A row at the top has the internal id 0; the rows of a group get an id of
    their own the first time they are asked for, so parent() is a lookup. Rows of LazyRows
    are made only when their data is asked for. A new model or filter resets the list;
    new studies or results change only what changed, and say so (``updated``) when done, so
    that the view can open again the groups that were put in anew."""

    updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model_rows, self.study_rows, self.result_rows = (), (), ()
        self.results_title, self.text = "", ""
        self.selection = None
        #: The key of the row whose table is shown below, drawn as selected is (set_source).
        self.source = None
        self.opened = set()  # the groups the filter opens
        self._filtered_model = None  # (rows, text, what the filter keeps of them, opened)
        self.top = ()
        self._lists = {0: _Rows(self.top, None, 0)}
        self._ids = {}  # (id of the rows, row) -> id of that row's rows
        self._next = 1

    # ---- what it lists
    def set_model(self, rows):
        self.model_rows = tuple(rows)
        self._reset()

    def change_model(self, rows):
        """The model's rows as they now are, of which only what they say changed."""
        self.model_rows = tuple(rows)
        self._update()

    def set_studies(self, rows):
        self.study_rows = tuple(rows)
        self._update()

    def set_results(self, title, rows):
        self.results_title, self.result_rows = title, tuple(rows)
        self._update()

    def set_filter(self, text):
        if text != self.text:
            self.text = text
            self._reset()

    def set_source(self, key):
        """Draw the row with ``key`` (or none) as the source of the table shown in the bottom
        panel: highlighted as a selected row is."""
        before, self.source = self.source, key
        for each in (before, key):
            if each is not None:
                index = self.index_of(each)
                if index.isValid():
                    self.dataChanged.emit(index, index, [SelectedRole])

    def set_selection(self, selection):
        """Draw the rows that stand for ``selection`` selected, and those that stood for the
        last one no longer."""
        before = self.selection
        self.selection = selection
        for path in listing.find(self.top, before) + listing.find(self.top, selection):
            index = self.index_at(path)
            self.dataChanged.emit(index, index, [SelectedRole])

    def _listed(self):
        """The rows listed: the model's, the studies and the results under their headings,
        or while the filter stands, those it keeps, the model's worked out once for each
        model and text, as a run's every message lists the studies again."""
        studies = (listing.heading("Studies"), self.study_rows)
        results = (listing.heading("Results", self.results_title), self.result_rows)
        if not self.text:
            self.opened = set()
            return (*self.model_rows, studies[0], *studies[1], results[0], *results[1])
        cached = self._filtered_model
        if cached is None or cached[0] is not self.model_rows or cached[1] != self.text:
            cached = self._filtered_model = (
                self.model_rows, self.text, *listing.filter_section(self.model_rows, self.text))
        rows, self.opened = list(cached[2]), set(cached[3])
        for head, section in (studies, results):
            found, opened = listing.filter_section(section, self.text)
            if found:
                rows += [head, *found]
                self.opened |= opened
        return tuple(rows) if rows else (listing.nothing_matches(self.text),)

    def _reset(self):
        self.beginResetModel()
        self.top = self._listed()
        self._lists = {0: _Rows(self.top, None, 0)}
        self._ids = {}
        self.endResetModel()

    def _update(self):
        """List what is now given: rows whose shape is unchanged changed in place, and the
        rest, from the first that differs, taken out and put in."""
        old, new = self.top, self._listed()
        same = 0
        while same < min(len(old), len(new)) and _same_shape(old[same], new[same]):
            same += 1
        if same < len(old):
            self.beginRemoveRows(QModelIndex(), same, len(old) - 1)
            self.top = old[:same]
            self._lists[0].rows = self.top
            self._drop(0, same)
            self.endRemoveRows()
        if same < len(new):
            self.beginInsertRows(QModelIndex(), same, len(new) - 1)
            self.top = old[:same] + new[same:]
            self._lists[0].rows = self.top
            self.endInsertRows()
        self.top = new
        self._lists[0].rows = new  # whole, before the view is told of what changed in place
        self._swap(0, old[:same], new[:same], QModelIndex())
        self.updated.emit()

    def _swap(self, rows_id, old, new, parent):
        """Put ``new`` in place of ``old``, rows of the same shape, telling the view of each
        that changed. The top's rows are the caller's, whole."""
        if rows_id:
            self._lists[rows_id].rows = new
        for row, (a, b) in enumerate(zip(old, new, strict=True)):
            if a is b:
                continue
            index = self.index(row, 0, parent)
            if a != b:
                self.dataChanged.emit(index, index, [])
            under = self._ids.get((rows_id, row))
            if under is not None and not isinstance(b.children, listing.LazyRows):
                self._swap(under, a.children, b.children, index)

    def _drop(self, rows_id, first):
        """Forget the ids of the rows under rows ``first`` on of ``rows_id``."""
        for (holder, row), under in list(self._ids.items()):
            if holder == rows_id and row >= first and (holder, row) in self._ids:
                del self._ids[(holder, row)]
                self._drop(under, 0)
                self._lists.pop(under, None)

    # ---- finding rows
    def row_at(self, index):
        return self._lists[index.internalId()].rows[index.row()]

    def index_at(self, path):
        index = QModelIndex()
        for row in path:
            index = self.index(row, 0, index)
        return index

    def index_of(self, key):
        """The index of the row with ``key``, or an invalid one."""
        path = listing.path_of(self.top, key)
        return QModelIndex() if path is None else self.index_at(path)

    def indexes_for(self, selection):
        """The indexes of every row that stands for ``selection``."""
        return [self.index_at(path) for path in listing.find(self.top, selection)]

    def name_of(self, index):
        """The name of the row at ``index``; of a LazyRows', without making the row."""
        holder = self._lists[index.internalId()]
        if holder.lazy:
            return holder.rows.name(holder.rows.keys[index.row()])
        return holder.rows[index.row()].label

    def is_group(self, index):
        """Whether the row at ``index`` is a group, which a LazyRows' never is."""
        holder = self._lists[index.internalId()]
        return not holder.lazy and holder.rows[index.row()].kind == "group"

    def group_children(self, index):
        """The indexes of the groups directly under ``index``: none under a LazyRows'."""
        if not self.is_group(index) or isinstance(self.row_at(index).children,
                                                  listing.LazyRows):
            return []
        children = (self.index(r, 0, index) for r in range(self.rowCount(index)))
        return [child for child in children if self.is_group(child)]

    # ---- Qt's model: asked a few times of every row a group opens, 20,000 of them for a
    # large model's members, so each answers as directly as it can.
    def index(self, row, column, parent=QModelIndex()):  # noqa: B008 (Qt's default)
        if column != 0 or row < 0:
            return QModelIndex()
        rows_id = 0
        if parent.isValid():
            rows_id = self._ids.get((parent.internalId(), parent.row()))
            if rows_id is None:
                rows_id = self._rows_of(parent)
        if row >= len(self._lists[rows_id].rows):
            return QModelIndex()
        return self.createIndex(row, 0, rows_id)

    def _rows_of(self, index):
        """The id of the rows under ``index``, given the first time they are asked for."""
        key = (index.internalId(), index.row())
        rows_id = self._ids.get(key)
        if rows_id is None:
            rows_id = self._ids[key] = self._next
            self._next += 1
            holder = self._lists[key[0]]
            self._lists[rows_id] = _Rows(holder.rows[key[1]].children, key, holder.depth + 1)
        return rows_id

    def parent(self, index=None):
        if index is None:  # QObject's parent
            return QObject.parent(self)
        rows_id = index.internalId()
        if not rows_id or not index.isValid():
            return QModelIndex()
        holder, row = self._lists[rows_id].parent
        return self.createIndex(row, 0, holder)

    def rowCount(self, parent=QModelIndex()):  # noqa: N802, B008 (Qt's)
        if not parent.isValid():
            return len(self.top)
        holder = self._lists[parent.internalId()]
        if holder.lazy:
            return 0  # their rows have none under them: none made to say so
        row = holder.rows[parent.row()]
        return len(row.children) if row.kind == "group" else 0

    def hasChildren(self, parent=QModelIndex()):  # noqa: N802, B008
        if parent.isValid() and self._lists[parent.internalId()].lazy:
            return False
        return self.rowCount(parent) > 0

    def columnCount(self, parent=QModelIndex()):  # noqa: N802, B008
        return 1

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        holder = self._lists[index.internalId()]
        if holder.lazy:
            return Qt.ItemFlag.ItemIsEnabled
        # Headings and notes aren't enabled, so the keyboard and type-ahead pass them by.
        if holder.rows[index.row()].kind in ("heading", "note"):
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        holder = self._lists[index.internalId()]
        if role == LinesRole and holder.lazy:
            return 1  # every such row is one line: none made to say so
        if role == DepthRole:
            return holder.depth
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return self.name_of(index)
        row = holder.rows[index.row()]
        if role == RowRole:
            return row
        if role == SelectedRole:
            return row.selects is not None and row.selects == self.selection
        if role == LinesRole:
            return 0 if row.kind == "heading" else 2 if row.tall else 1
        if role == Qt.ItemDataRole.ToolTipRole:
            return row.tip or None
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            selected = row.selects is not None and row.selects == self.selection
            return listing.description(row, selected)
        return None


# ---- painting ---------------------------------------------------------------------------------

class BrowserDelegate(QStyledItemDelegate):
    """Paints the Browser's rows to the mockups, from row_layout: the fill, the chevron,
    the icon, the texts on their baselines, the study's mark or the current study's dot.
    It draws in its view's look."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self._heights = {}  # by look: the sizes of a heading, a one-line and a two-line row

    def sizeHint(self, option, index):  # noqa: N802 (Qt's name)
        # Asked of every row a group opens, 20,000 of them for a large model's members: the
        # look's sizes worked out once.
        look = self.view.look
        sizes = self._heights.get(look.name)
        if sizes is None:
            row = round(look.px("rowH"))
            sizes = self._heights[look.name] = (QSize(1, HEADING), QSize(1, row),
                                                QSize(1, row + 10))
        return sizes[index.data(LinesRole)]

    def paint(self, painter, option, index):
        row = index.data(RowRole)
        look = self.view.look
        rect = QRectF(option.rect)
        source = self.view.model().source
        on = (bool(index.data(SelectedRole)) or row.lit
              or (source is not None and row.key == source))
        painter.save()
        painter.translate(rect.topLeft())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = rect.width() - self.view.bleed, rect.height()
        hovered = (HOVER is not None and option.state & QStyle.StateFlag.State_MouseOver
                   and row.acts and row.kind != "heading")
        if on or hovered:
            grow = card_inset(look.px("cardBw"), painter.deviceTransform().m11())
            box = snapped(painter, QRectF(-grow + 1e-6, 0, w + 2 * grow, h))
            painter.fillPath(rounded(box, (look.px("selR"),) * 4),
                             look.color("accentSoft" if on else HOVER))
        layout = row_layout(look, row, index.data(DepthRole), w, h)
        if row.kind == "heading":
            self._paint_heading(painter, look, row, layout, w)
        else:
            self._paint_row(painter, look, row, layout, on,
                            bool(option.state & QStyle.StateFlag.State_Open))
        painter.restore()

    def _paint_row(self, painter, look, row, layout, on, expanded):
        if layout.chevron is not None:
            x, y, size = layout.chevron
            icons.paint(painter, QRectF(x, y, size, size), "chevD" if expanded else "chevR",
                        look.color("faint"))
        if layout.icon is not None:
            x, y, size = layout.icon
            icons.paint(painter, QRectF(x, y, size, size), row.icon, look.color(
                ("muted" if on else "faint") if row.muted else "accent" if on else "muted"))
        self._paint_texts(painter, look, row, layout, on)
        if layout.mark is not None:
            x, y, size = layout.mark
            name, color = MARKS[row.mark]
            icons.paint(painter, QRectF(x, y, size, size), name, look.color(color))
        if layout.dot is not None:
            x, y, size = layout.dot
            painter.setPen(Qt.PenStyle.NoPen)
            # the warning colour while the study's results are out of date
            painter.setBrush(look.color("warning" if row.mark == "stale" else "accent"))
            painter.drawEllipse(snapped(painter, QRectF(x, y, size, size)))

    def _paint_texts(self, painter, look, row, layout, on):
        """The name, the count and the second line, cut short with "…" where they don't
        fit. A count gives way to the name, which keeps at least half the room if it needs
        it; a count on a two-line row takes room from both lines unless it is the first
        line's. A sum is a count in the font of the numbers."""
        note = row.kind == "note"
        name_font = look.font("fsSm" if note else "fs", 600 if on else 400)
        small = look.font("fsSm", 400)
        counted = unhinted(look.font(SUM, 400, "mono")) if row.mono else small
        names, smalls, counts = (QFontMetricsF(f) for f in (name_font, small, counted))
        room = max(0.0, layout.room)
        count = ""
        if row.count:
            kept = min(names.horizontalAdvance(row.label), room / 2)
            count = counts.elidedText(row.count, Qt.TextElideMode.ElideRight,
                                      max(0.0, room - kept - 6))
        beside = counts.horizontalAdvance(count) + 6 if count else 0.0
        x, baseline = layout.name
        painter.setFont(name_font)
        painter.setPen(look.color("muted" if note or row.muted else "text"))
        painter.drawText(QPointF(x, painted(painter, baseline)), names.elidedText(
            row.label, Qt.TextElideMode.ElideRight, max(0.0, room - beside)))
        painter.setPen(look.color("muted"))
        if count:
            right, base = layout.count
            painter.setFont(counted)
            painter.drawText(QPointF(right - counts.horizontalAdvance(count),
                                     painted(painter, base)), count)
        if layout.subtitle is not None:
            painter.setFont(small)
            width = room - (0.0 if row.count_on_first_line else beside)
            painter.drawText(QPointF(x, painted(painter, layout.subtitle)), smalls.elidedText(
                row.subtitle, Qt.TextElideMode.ElideRight, max(0.0, width)))

    def _paint_heading(self, painter, look, row, layout, w):
        """STUDIES or RESULTS in the label font, at the left; RESULTS' study name at the
        right, small and muted, cut short before the title if it must be."""
        font, text = look.painted_label(row.label)
        x, baseline = layout.name
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        painter.drawText(QPointF(x, painted(painter, baseline)), text)
        if row.count:
            small = look.font("fsSm", 400)
            metrics = QFontMetricsF(small)
            room = w - 8 - x - QFontMetricsF(font).horizontalAdvance(text) - 6
            count = metrics.elidedText(row.count, Qt.TextElideMode.ElideRight, max(0.0, room))
            right, base = layout.count
            painter.setFont(small)
            painter.drawText(QPointF(right - metrics.horizontalAdvance(count),
                                     painted(painter, base)), count)


# ---- the list ---------------------------------------------------------------------------------

class AddStudyButton(_Button):
    """+ Add study, over the right of the STUDIES heading: a plus, 12 px, and 4 px on its name,
    small and heavy, both in the accent, padded 6 px. It stands for ``action``, whose ``menu``
    it opens."""

    NAME = "Add study"

    def __init__(self, action, menu, parent):
        super().__init__(parent)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        # The menu first: setMenu after setDefaultAction drops the action again.
        self.setMenu(menu)
        self.setDefaultAction(action)
        self.setAccessibleName(self.NAME)

    def icon_name(self):
        return "plus"

    def _font(self):
        return unhinted(self.look.font("fsSm", 600))

    def sizeHint(self):  # noqa: N802
        width = laid_out_width(self._font(), self.NAME, self.look.px("fsSm"))
        return QSize(round(6 + 12 + 4 + width + 6 + 0.49), HEADING)

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("rSm"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isDown() or self._hovered():
            paint_box(painter, QRectF(self.rect()), look, corners=look.px("rSm"),
                      fill=look.color("accentSoft" if self.isDown() else "panelAlt"))
        ink = look.color("accent" if self.isEnabled() else "faint")
        icons.paint(painter, QRectF(6, (HEADING - 12) / 2, 12, 12), self.icon_name(), ink)
        painter.setPen(ink)
        draw_text(painter, QPointF(6 + 12 + 4, look.baseline(0, HEADING, "fsSm")), self.NAME,
                  self._font(), look.px("fsSm"))


class BrowserView(Themed, QTreeView):
    """The Browser's list: every row the delegate's, nothing of Qt's own drawing.

    A click acts on release, on the row pressed: a group opens or closes, a row of the model
    selects what it stands for, a study becomes current, a result shows (``acted``, with the
    Row); a click below the rows clears the selection (``acted`` with None), and the second
    press of a double-click does nothing. A load case with loads under it does both: its
    chevron opens it, the rest of its row selects it. Space, Enter and Return act on the
    keyboard's row; Escape clears the selection; the rest is Qt's: the arrows, Home, End, the
    pages and type-ahead, which pass by the headings. On a row of the model, the selection
    follows the keyboard (D6). While the keyboard is in use in it, the keyboard's row shows the
    ring.

    It keeps the keys of the groups open, and puts them back, with the keyboard's row and
    where it was scrolled to, when the list is made afresh."""

    acted = Signal(object)
    #: A command of a study's row, from its keys or its menu: ("rename" or "delete", or one
    #: the window's menu has, such as "run"), and the study's id.
    studyCommand = Signal(str, int)
    #: Delete pressed on a row of the model that stands for something: the Row, or None where
    #: the keyboard is on none, for what is selected.
    deleteRequested = Signal(object)
    #: A study's name edited in its row: its id and the text typed.
    renamed = Signal(int, str)
    #: A row that stands for a table of the model was double-clicked: its table's name.
    tableRequested = Signal(str)
    #: A section was double-clicked: its name.
    sectionRequested = Signal(str)

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.editable = True  # whether the studies may be renamed and asked for in the menu
        self.menu_source = None  # sid -> [(command, label, enabled, tip)] of the context menu
        self.row_source = None  # Row -> [(label, what it does)] of a row of the model's
        self.menu = None  # the context menu while it is open
        self.editor = None  # the field a study's name is edited in, and the id it renames
        self.editing = None
        self.add_study = None  # + Add study, once the window has said what it stands for
        self.setModel(model)
        self.setItemDelegate(BrowserDelegate(self))
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setExpandsOnDoubleClick(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.viewport().setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QTreeView.Shape.NoFrame)
        # D11: no menu for the results' rows, or for most of the model's (window.row_menu says
        # which have one); a study's row has Run, Rename, Duplicate, Delete and Settings… (D13).
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.setAccessibleName("Browser")
        self.open_keys = set()  # the groups the person has open
        self._restoring = False
        self._ring = False
        self._hover = QPersistentModelIndex()
        self._pressed = None  # the row pressed, or "below" the rows
        self._kept = None  # what a reset puts back
        self.fresh = False  # the next reset is of a new project: nothing to put back
        self.bleed = 0  # how many px of the list's right the rows' content leaves bare
        self._shut = set()  # the groups the person closed since the filter last changed
        self._typed = ""  # type-ahead: what has been typed, and when the last key came
        self._typed_at = QElapsedTimer()
        self.expanded.connect(lambda index: self._toggled(index, True))
        self.collapsed.connect(lambda index: self._toggled(index, False))
        model.modelAboutToBeReset.connect(self._keep)
        model.modelReset.connect(self._put_back)
        model.updated.connect(self._updated)
        model.updated.connect(self.place_editor)

    # ---- the groups open
    def _toggled(self, index, on):
        if self._restoring or not self.model().is_group(index):
            return  # put back, or not a group
        key = index.data(RowRole).key
        if self.model().text:  # opened by the filter; closed by the person, it stays closed
            (self._shut.discard if on else self._shut.add)(key)
            return
        (self.open_keys.add if on else self.open_keys.discard)(key)

    def set_open(self, keys):
        """Open the groups with ``keys``, and close the rest."""
        self.open_keys = set(keys)
        self._restoring = True
        try:
            self.collapseAll()
            self._open_all(self.open_keys | self.model().opened)
        finally:
            self._restoring = False

    def _open_all(self, keys):
        model = self.model()
        paths = [path for path in (listing.path_of(model.top, key) for key in keys) if path]
        for path in sorted(paths, key=len):
            self.expand(model.index_at(path))

    def collapse_all(self):
        """R7: close every group and forget which were open; the keyboard's row moves to the
        row at the top it was under."""
        current = self.currentIndex()
        while current.isValid() and current.parent().isValid():
            current = current.parent()
        self.open_keys = set()
        self._restoring = True
        try:
            self.collapseAll()
        finally:
            self._restoring = False
        if current.isValid():
            self._set_current(current)

    def _keep(self):
        current = self.currentIndex()
        fresh, self.fresh = self.fresh, False
        self._kept = (None, 0) if fresh else (
            current.data(RowRole).key if current.isValid() else None,
            self.verticalScrollBar().value())

    def _put_back(self):
        """After the list is made afresh: the groups open, the keyboard's row and the scroll
        as they were."""
        key, scrolled = self._kept or (None, 0)
        self._kept = None
        self._shut = set()
        self._restoring = True
        try:
            self._open_all(self.open_keys | self.model().opened)
        finally:
            self._restoring = False
        if key is not None:
            index = self.model().index_of(key)
            if index.isValid():
                self._set_current(self._shown_part(index))
        self.doItemsLayout()
        self.verticalScrollBar().setValue(scrolled)

    def _updated(self):
        """After rows are replaced in place: the groups that were put in anew are opened
        again, and the keyboard's row, if it is one that can't have it, moves to the nearest
        row that can, above it first."""
        self._restoring = True
        try:
            self._open_all((self.open_keys | self.model().opened) - self._shut)
        finally:
            self._restoring = False
        current = self.currentIndex()
        if current.isValid() and not current.flags() & Qt.ItemFlag.ItemIsEnabled:
            self._set_current(self._nearest_enabled(current))

    def _nearest_enabled(self, index):
        """The nearest row to ``index`` the keyboard can be on: above it, else below."""
        for step in (self.indexAbove, self.indexBelow):
            found = step(index)
            while found.isValid() and not found.flags() & Qt.ItemFlag.ItemIsEnabled:
                found = step(found)
            if found.isValid():
                return found
        return index

    def _shown_part(self, index):
        """``index``, or if a closed group hides it, the outermost such group: the nearest
        row shown above it."""
        chain, up = [], index.parent()
        while up.isValid():
            chain.append(up)
            up = up.parent()
        return next((group for group in reversed(chain) if not self.isExpanded(group)), index)

    def _set_current(self, index):
        """Make ``index`` the keyboard's row, without scrolling to it: Qt's scrollTo would
        open the groups that hide it."""
        scrolls = self.hasAutoScroll()
        self.setAutoScroll(False)
        try:
            self.selectionModel().setCurrentIndex(
                index, QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            self.setAutoScroll(scrolls)

    # ---- + Add study
    def show_add_study(self, action, menu):
        """Have + Add study at the right of the STUDIES heading, as every mockup draws it: it
        stands for ``action`` and opens ``menu``."""
        self.add_study = AddStudyButton(action, menu, self.viewport())
        self.place_add_study()

    def place_add_study(self):
        """Put + Add study where the STUDIES heading now is, 2 px clear of the rows' right end;
        while the filter hides the heading, it is hidden too."""
        button = self.add_study
        if button is None:
            return
        index = self.model().index_of(("heading", "studies"))
        rect = self.visualRect(index)
        if rect.isValid():
            width = button.sizeHint().width()
            button.setGeometry(rect.left() + rect.width() - self.bleed - 2 - width, rect.top(),
                               width, rect.height())
        button.setVisible(rect.isValid())

    def updateGeometries(self):  # noqa: N802
        super().updateGeometries()
        self.place_add_study()

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        super().scrollContentsBy(dx, dy)
        self.place_add_study()

    # ---- the look
    def restyle(self):
        # The view keeps its rows' heights until it lays them out again: a new look's at once.
        self.doItemsLayout()
        self.viewport().update()

    # ---- painting
    def drawRow(self, painter, option, index):  # noqa: N802 (Qt's name)
        """The delegate's row, alone: no row panel, branches or focus frame of Qt's. The
        row under the pointer is told so, and the keyboard's row has the ring while the
        keyboard is in use here."""
        opt = QStyleOptionViewItem(option)
        if self._hover == index:
            opt.state |= QStyle.StateFlag.State_MouseOver
        else:
            opt.state &= ~QStyle.StateFlag.State_MouseOver
        if self.isExpanded(index):
            opt.state |= QStyle.StateFlag.State_Open
        self.itemDelegate().paint(painter, opt, index)
        if self.shows_ring() and index == self.currentIndex():
            look = self.look
            box = QRectF(opt.rect).adjusted(0, 0, -self.bleed, 0)
            paint_ring(painter, box, (look.px("selR"),) * 4, look.color("accent"))

    def drawBranches(self, painter, rect, index):  # noqa: N802
        """Nothing: the delegate draws the chevrons."""

    # ---- the ring
    def shows_ring(self):
        return self._ring and self.hasFocus()

    def set_ring(self, on):
        if on != self._ring:
            self._ring = on
            self.viewport().update()

    def focusInEvent(self, event):  # noqa: N802
        if event.reason() in KEYBOARD:
            self._ring = True
        elif event.reason() not in RETURNING:
            self._ring = False
        super().focusInEvent(event)
        self.viewport().update()

    def focusOutEvent(self, event):  # noqa: N802
        if event.reason() not in RETURNING:
            self._ring = False
        super().focusOutEvent(event)
        self.viewport().update()

    # ---- the pointer
    def _set_hover(self, index):
        if self._hover != index:
            for old in (QModelIndex(self._hover), index):
                if old.isValid():
                    self.viewport().update(self.visualRect(old))
            self._hover = QPersistentModelIndex(index)

    def mouseMoveEvent(self, event):  # noqa: N802
        self._set_hover(self.indexAt(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._set_hover(QModelIndex())
        super().leaveEvent(event)

    def viewportEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.Leave:
            self._set_hover(QModelIndex())
        return super().viewportEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        self.set_ring(False)  # the pointer is in use
        index = self.indexAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = QPersistentModelIndex(index) if index.isValid() else "below"
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        """The second press of a double-click does nothing: the first acted. Not Qt's,
        which would open or close a group, and say it was activated. A row that stands for a
        table of the model opens it (U9), and a section its dialog."""
        self._pressed = None
        index = self.indexAt(event.position().toPoint())
        if index.isValid() and event.button() == Qt.MouseButton.LeftButton:
            row = index.data(RowRole)
            if row is not None and row.key in listing.TABLE_OF:
                if row.kind == "group":
                    self.setExpanded(index, not self.isExpanded(index))  # the first click's
                self.tableRequested.emit(listing.TABLE_OF[row.key])
            elif row is not None and row.key[0] == "section" and self.editable:
                self.sectionRequested.emit(row.key[1])

    def mouseReleaseEvent(self, event):  # noqa: N802
        pressed, self._pressed = self._pressed, None
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or pressed is None:
            return
        index = self.indexAt(event.position().toPoint())
        if isinstance(pressed, str):  # "below" the rows
            if not index.isValid():
                self.acted.emit(None)  # a click below the rows clears the selection
        elif index.isValid() and pressed == index:
            x = event.position().x() - self.visualRect(index).left()
            self.act(index, chevron=x < 24 + STEP * index.data(DepthRole))

    # ---- a study's menu, and its name edited in place
    def _study_id(self, index):
        """The id of the study the row at ``index`` is, or None."""
        row = index.data(RowRole) if index.isValid() else None
        return row.key[1] if row is not None and row.kind == "study" else None

    def contextMenuEvent(self, event):  # noqa: N802
        """D13: on a study's row, its menu, at the pointer or, from the keyboard's Menu key,
        at the keyboard's row; so too on the rows of the model that have one. Anywhere else,
        nothing."""
        if event.reason() == QContextMenuEvent.Reason.Keyboard:
            index = self.currentIndex()
            spot = self.viewport().mapToGlobal(self.visualRect(index).center()) \
                if index.isValid() else event.globalPos()
        else:
            index, spot = self.indexAt(event.pos()), event.globalPos()
        sid = self._study_id(index)
        row = index.data(RowRole) if index.isValid() else None
        if (sid is not None and self.open_menu(sid, spot)) or (
                row is not None and self.open_row_menu(row, spot)):
            event.accept()
        else:
            event.ignore()

    def open_menu(self, sid, spot):
        """Pop up the menu of study ``sid``'s row at ``spot`` (global), if the window has said
        what it holds. Returns whether it did. It stays until a command is chosen or it is
        dismissed; its actions are ``menu.actions()``."""
        if self.menu_source is None:
            return False
        self.close_menu()
        menu = self.menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for command, label, enabled, tip in self.menu_source(sid):
            action = menu.addAction(label)
            action.setData(command)
            action.setEnabled(enabled)
            if tip:
                action.setToolTip(tip)
            action.triggered.connect(lambda _checked=False, c=command: self.ask(c, sid))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(spot)
        return True

    def open_row_menu(self, row, spot):
        """Pop up the menu of ``row``, one of the model's, at ``spot``, off while nothing may be
        edited, if the window has said what it holds. Returns whether it did."""
        commands = self.row_source(row) if self.row_source is not None else ()
        if not commands:
            return False
        self.close_menu()
        menu = self.menu = QMenu(self)
        self._fill_menu(menu, commands)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(spot)
        return True

    def _fill_menu(self, menu, commands):
        """Put ``commands`` in ``menu``: (label, what it does) for each, or for one that opens a
        menu of its own, (label, that menu's commands)."""
        for label, does in commands:
            label = label.replace("&", "&&")  # a load case's name may have one
            if callable(does):
                action = menu.addAction(label)
                action.triggered.connect(lambda _checked=False, does=does: does())
            else:
                under = menu.addMenu(label)
                self._fill_menu(under, does)
                action = under.menuAction()
            action.setEnabled(self.editable)

    def close_menu(self):
        if self.menu is not None:
            try:
                self.menu.close()
                self.menu.deleteLater()
            except RuntimeError:  # already deleted
                pass
            self.menu = None

    def ask(self, command, sid):
        """Do ``command`` of study ``sid``'s row: Rename here, in the row; the rest the
        window's."""
        if command == "rename":
            self.edit_study(sid)
        else:
            self.studyCommand.emit(command, sid)

    def edit_study(self, sid):
        """Edit study ``sid``'s name in its row (D14): a field over the part of the row's
        title after the dash, holding the name, which Enter keeps, Escape drops and leaving
        keeps. Returns whether the field opened."""
        index = self.model().index_of(("study", sid))
        if not self.editable or not index.isValid():
            return False
        self.close_editor(keep=False)
        self.scrollTo(index)
        row = index.data(RowRole)
        look = self.look
        head, _, name = row.label.partition(" — ")
        rect = self.visualRect(index)
        w, h = rect.width() - self.bleed, rect.height()
        layout = row_layout(look, row, index.data(DepthRole), w, h)
        font = look.font("fs", 600 if row.current else 400)
        x = layout.name[0] + QFontMetricsF(font).horizontalAdvance(head + " — ")
        two = row.tall
        top = layout_units((h - FIRST_LINE - SECOND_LINE) / 2) if two else (h - 22) / 2
        editor = self.editor = QLineEdit(name, self.viewport())
        editor.setFont(look.font("fs", 400))
        editor.setMaxLength(60 + 20)
        editor.setAccessibleName(f"Name of {row.label}")
        height = (FIRST_LINE if two else 18) + 4
        # The look's field is taller than the row's line: here it is the line's.
        editor.setStyleSheet("QLineEdit { min-height: 0px; padding: 0 4px; }")
        editor.setFixedHeight(height)
        editor.setGeometry(round(rect.left() + x - 4), round(rect.top() + top - 2),
                           round(max(40.0, layout.room - (x - layout.name[0]) + 4 + 8)), height)
        self.editing = sid
        editor.selectAll()
        editor.installEventFilter(self)
        editor.editingFinished.connect(self._editor_done)
        editor.show()
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def eventFilter(self, watched, event):  # noqa: N802
        if (watched is self.editor and event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Escape):
            self.close_editor(keep=False)
            return True
        return super().eventFilter(watched, event)

    def _editor_done(self):
        self.close_editor(keep=True)

    def close_editor(self, keep):
        """Close the name's field, giving its text as the new name if ``keep``."""
        editor, sid = self.editor, self.editing
        if editor is None:
            return
        self.editor = self.editing = None
        text = editor.text()
        editor.removeEventFilter(self)
        editor.hide()
        editor.deleteLater()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if keep:
            self.renamed.emit(sid, text)

    def place_editor(self):
        """After the rows changed: the field stays where its study's name is, or goes if the
        study is no longer listed."""
        if self.editor is not None and not self.model().index_of(("study", self.editing)).isValid():
            self.close_editor(keep=False)

    # ---- the keyboard
    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key not in MODIFIERS:
            self.set_ring(True)
        sid = self._study_id(self.currentIndex())
        if sid is not None and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            if key == Qt.Key.Key_F2:
                self.ask("rename", sid)
                return
            if key == Qt.Key.Key_Delete:
                self.studyCommand.emit("delete", sid)
                return
        if (sid is None and key == Qt.Key.Key_Delete
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            # The row the keyboard is on, or none if it is on none (a click leaves it so): then
            # what is selected.
            row = self.currentIndex().data(RowRole) if self.currentIndex().isValid() else None
            if row is None or row.selects is not None:
                self.deleteRequested.emit(row)
                return
        plain = not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if plain and key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.currentIndex().isValid():
                self.act(self.currentIndex())
            return
        if plain and key == Qt.Key.Key_Escape:
            self.acted.emit(None)
            return
        if key == Qt.Key.Key_Asterisk:
            self._expand_under(self.currentIndex())
            return
        before = self.currentIndex()
        super().keyPressEvent(event)
        now = self.currentIndex()
        if KEYS_SELECT and now.isValid() and now != before:
            row = now.data(RowRole)
            if row.selects is not None:
                self.acted.emit(row)

    def _expand_under(self, index):
        """Keypad *: open the group at ``index`` and every group under it, but not a
        LazyRows' rows, which are none of them groups and 20,000 of them at times."""
        model, todo = self.model(), [index] if index.isValid() else []
        while todo:
            group = todo.pop()
            if model.is_group(group):
                self.expand(group)
                todo += model.group_children(group)

    def keyboardSearch(self, search):  # noqa: N802 (Qt's name)
        """Type-ahead, to Qt's rules of timing and of one letter typed again and again, but
        over the rows shown, from the one after the keyboard's row and round to it, passing
        by those that aren't enabled (the headings), by name and without regard to case."""
        elapsed = self._typed_at.elapsed() if self._typed_at.isValid() else None
        self._typed_at.start()
        late = elapsed is not None and elapsed > QApplication.keyboardInputInterval()
        first = not self._typed or not search or late
        self._typed = search if first else self._typed + search
        again = len(self._typed) > 1 and self._typed == self._typed[-1] * len(self._typed)
        text = (self._typed[0] if again else self._typed).casefold()
        start = self.currentIndex()
        if start.isValid() and (first or again):
            start = self.indexBelow(start)
        found = self._search_from(start if start.isValid() else self.model().index(0, 0), text)
        if found.isValid():
            self.setCurrentIndex(found)

    def _search_from(self, start, text):
        """The first row from ``start``, going down and round, a name starts with ``text``."""
        model, index = self.model(), start
        while index.isValid():
            if (index.flags() & Qt.ItemFlag.ItemIsEnabled
                    and model.name_of(index).casefold().startswith(text)):
                return index
            index = self.indexBelow(index)
            if not index.isValid():
                index = model.index(0, 0)
            if index == start:
                break
        return QModelIndex()

    def act(self, index, chevron=False):
        """Do what ``index``'s row does: open or close a group, or say it acted. A group that
        selects something opens only by its ``chevron``."""
        row = index.data(RowRole)
        if row.kind == "group" and (chevron or row.selects is None):
            self.setExpanded(index, not self.isExpanded(index))
        elif row.acts:
            self.acted.emit(row)


# ---- the filter -------------------------------------------------------------------------------

class FilterField(HistoryKeys, Themed, QLineEdit):
    """D8: the field Filter the browser opens, under the header, which the mockups don't
    draw: the look's field, with a search icon at its left, "Filter by name" until something
    is typed, and Clear the filter at its right while it holds text. It says what to filter
    by (``changed``) FILTER_DELAY ms after the last key, or at once on Enter. Escape clears
    it, and on an empty field closes it (``closed``)."""

    changed = Signal(str)
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Filter by name")
        self.setAccessibleName("Filter the browser")
        self.search = QAction(self)
        self.addAction(self.search, QLineEdit.ActionPosition.LeadingPosition)
        self.clear_action = QAction("Clear the filter", self)
        self.clear_action.setToolTip("Clear the filter")
        self.clear_action.triggered.connect(self.clear_now)
        self.addAction(self.clear_action, QLineEdit.ActionPosition.TrailingPosition)
        self.clear_action.setVisible(False)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(FILTER_DELAY)
        self._timer.timeout.connect(lambda: self.changed.emit(self.text()))
        self.textEdited.connect(lambda _text: self._timer.start())
        self.textChanged.connect(lambda text: self.clear_action.setVisible(bool(text)))
        self.returnPressed.connect(self.apply_now)

    def apply_now(self):
        self._timer.stop()
        self.changed.emit(self.text())

    def clear_now(self):
        self.clear()
        self.apply_now()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            if self.text():
                self.clear_now()
            else:
                self.closed.emit()
            return
        super().keyPressEvent(event)

    def restyle(self):
        look = self.look
        self.setFixedHeight(round(look.px("ctrlH")))
        self.search.setIcon(icons.icon("search", look.color("muted"), size=14))
        self.clear_action.setIcon(icons.icon("winClose", look.color("muted"), size=14))


# ---- the panel --------------------------------------------------------------------------------

class BrowserPanel(Themed, QWidget):
    """The Browser: the MODEL header, which stays put, with Filter the browser and Collapse
    all; the filter's field under it while it is open; and the list, which scrolls as one,
    STUDIES and RESULTS with it (D10).

    It says what the person chose: a Selection, or None to clear it (``selected``), a
    study's id (``studyChosen``), a study's new name (``studyRenamed``: its id and the text),
    a command of a study's row (``studyCommand``: "run", "duplicate", "delete" or "settings",
    and its id), or a result row's key (``resultChosen``)."""

    selected = Signal(object)
    studyChosen = Signal(int)
    studyRenamed = Signal(int, str)
    studyCommand = Signal(str, int)
    resultChosen = Signal(tuple)
    #: A row of the model that stands for a table was double-clicked: the table's name.
    tableRequested = Signal(str)
    #: A section was double-clicked: its name.
    sectionRequested = Signal(str)
    #: Delete was pressed with a row of the model chosen: the Row.
    deleteRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        #: The row last chosen, and the selection it made: Delete on a Supports row deletes the
        #: support, not the node the row stands for.
        self.chosen = None
        self.header = PanelHeader("Model", 24, (8, 0, 2))
        self.filter_button = self.header.add_button(
            GhostButton("search", "Filter the browser", 24, 14, "rSm"))
        self.filter_button.setCheckable(True)
        self._mouse_clicks = False  # whether the Filter button's press was the mouse's
        self.filter_button.clicked.connect(self._filter_clicked)
        self.collapse_button = self.header.add_button(
            GhostButton("collapse", "Collapse all", 24, 14, "rSm"))
        self.collapse_button.clicked.connect(lambda _on=False: self.collapse_all())
        self.field = FilterField()
        self.field.changed.connect(self.set_filter)
        self.field.closed.connect(lambda: self.close_filter())
        self.field_row = QWidget()
        row = QVBoxLayout(self.field_row)
        row.setContentsMargins(0, 2, 0, 4)  # 2 px under the header, the list 4 px under it
        row.addWidget(self.field)
        self.field_row.hide()
        self.model = BrowserModel(self)
        self.tree = BrowserView(self.model)
        self.tree.acted.connect(self._acted)
        self.tree.renamed.connect(self.studyRenamed)
        self.tree.studyCommand.connect(self.studyCommand)
        self.tree.deleteRequested.connect(self.deleteRequested)
        self.tree.tableRequested.connect(self.tableRequested)
        self.tree.sectionRequested.connect(self.sectionRequested)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.top = QWidget()  # the header and the filter's field, which keep clear of the bleed
        self.top_margins = QVBoxLayout(self.top)
        self.top_margins.setContentsMargins(0, 0, 0, 0)
        self.top_margins.setSpacing(0)
        self.top_margins.addWidget(self.header)
        self.top_margins.addWidget(self.field_row)
        column.addWidget(self.top)
        column.addWidget(self.tree, 1)
        # Ctrl+F opens the filter while the keyboard is anywhere in the Browser.
        self.find_action = QAction("Filter the browser", self)
        self.find_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Find))
        self.find_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.find_action.triggered.connect(lambda _on=False: self.open_filter())
        self.addAction(self.find_action)
        for watched in (self, self.header, self.header.label, self.filter_button,
                        self.collapse_button, self.field_row, self.field):
            watched.installEventFilter(self)

    @property
    def study_menu(self):
        """What the context menu of a study's row holds: a function from the study's id to
        [(command, label, enabled, tip)], which the window gives."""
        return self.tree.menu_source

    @study_menu.setter
    def study_menu(self, source):
        self.tree.menu_source = source

    @property
    def row_menu(self):
        """What the context menu of a row of the model holds: a function from the Row to
        [(label, what it does)], which the window gives; with nothing in it, there is none."""
        return self.tree.row_source

    @row_menu.setter
    def row_menu(self, source):
        self.tree.row_source = source

    def show_add_study(self, action, menu):
        """Have + Add study beside STUDIES: it stands for ``action`` and opens ``menu``."""
        self.tree.show_add_study(action, menu)

    @property
    def studies_editable(self):
        """Whether a study's name may be edited in its row: not while an analysis runs."""
        return self.tree.editable

    @studies_editable.setter
    def studies_editable(self, on):
        self.tree.editable = on

    def restyle(self):
        """At a scale where Chrome's card border is thinner than ours, the card gives the list
        a px more at its right, for the last device px of a row's fill; what is above the list
        keeps clear of it, and the rows lay out as before."""
        scale = self.devicePixelRatioF()
        bleed = 1 if card_inset(self.look.px("cardBw"), scale) > 0.01 else 0
        self.top_margins.setContentsMargins(0, 0, bleed, 0)
        self.tree.bleed = bleed
        card = self.parentWidget()
        if getattr(card, "bleed", bleed) != bleed:
            card.bleed = bleed
            card.restyle()
        self.tree.place_add_study()
        self.tree.viewport().update()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            self.tree.set_ring(False)  # a press anywhere in the Browser: the pointer is in use
            if watched is self.filter_button:
                self._mouse_clicks = True
        elif kind == QEvent.Type.KeyPress and watched is self.filter_button:
            self._mouse_clicks = False
        return False

    def _filter_clicked(self, on):
        """Filter the browser, toggled: on shows the field; off closes it, with the ring only
        if the keyboard did it."""
        mouse, self._mouse_clicks = self._mouse_clicks, False
        if on:
            self.open_filter()
        else:
            self.close_filter(mouse=mouse)

    def _acted(self, row):
        self.chosen = None
        if row is None:
            self.selected.emit(None)
        elif row.selects is not None:
            self.chosen = (row.key, listing.row_selection(row))
            self.selected.emit(self.chosen[1])
        elif row.kind == "study":
            # Chosen as the current study, and selected: Properties lists its Analysis, as the
            # Dynamics mockup's does, and the 3D view's marks and the status bar's count go.
            self.studyChosen.emit(row.key[1])
            self.selected.emit(("study", row.key[1]))
        elif row.kind == "result":
            self.resultChosen.emit(row.key)

    def choose(self, row):
        """Do what a click on ``row`` does: select what it stands for, make a study current, or
        show a result."""
        self._acted(row)

    def reveal_row(self, key):
        """Show the row with ``key``: the groups above it open, and it is scrolled into view
        and the keyboard's row; a group is opened too, unless it selects something. Nothing if
        the filter hides it."""
        index = self.model.index_of(key)
        if not index.isValid():
            return
        parent = index.parent()
        while parent.isValid():
            self.tree.expand(parent)
            parent = parent.parent()
        if self.model.is_group(index) and index.data(RowRole).selects is None:
            self.tree.expand(index)
        self.tree.scrollTo(index)
        self.tree._set_current(index)

    def show_model(self, rows, fresh):
        """List ``rows``, the model tree; ``fresh`` for a project just opened or started,
        which closes the filter and opens the groups a new project opens with (D9)."""
        rows = tuple(rows)
        if fresh:
            self.close_filter(focus=False)
            self.tree.open_keys = listing.opened_at_first(rows)
            self.tree.fresh = True
        self.model.set_model(rows)

    def show_current_case(self, project):
        """Another load case of ``project``, the one listed, is the current one: it has the
        dot."""
        self.model.change_model(listing.with_current_case(self.model.model_rows, project))

    def show_table_source(self, name, case=None):
        """Draw the row that the table ``name`` is of highlighted, or with None, none: of a table
        that holds the loads of the load case with id ``case`` alone, that load case's."""
        self.model.set_source(listing.source_of(name, case))

    def show_studies(self, rows):
        self.model.set_studies(rows)

    def show_results(self, title, rows):
        self.model.set_results(title, rows)

    def show_selection(self, selection, reveal=False):
        """Draw the rows that stand for ``selection`` selected; with ``reveal``, as for a
        pick in the 3D view, scroll the first that shows into view, opening nothing (D5)."""
        self.model.set_selection(selection)
        if not reveal:
            return
        for index in self.model.indexes_for(selection):
            if PICK_OPENS:
                parent = index.parent()
                while parent.isValid():
                    self.tree.expand(parent)
                    parent = parent.parent()
            if self._shown(index):
                self.tree.scrollTo(index)
                return

    def _shown(self, index):
        parent = index.parent()
        while parent.isValid():
            if not self.tree.isExpanded(parent):
                return False
            parent = parent.parent()
        return True

    def set_filter(self, text):
        self.model.set_filter(text)

    def open_filter(self):
        """Show the filter's field, and give it the keyboard (R6.1)."""
        self.field_row.show()
        self.filter_button.setChecked(True)
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def close_filter(self, mouse=False, focus=True):
        """Clear the filter and hide its field: the groups open before are open again, and
        the list has the keyboard (R6.4)."""
        was_open = self.field_row.isVisible() or self.filter_button.isChecked()
        # The list takes the keyboard before the field hides, which would otherwise pass it
        # on as Tab does, ring and all, even after a click.
        if (focus and was_open) or self.field.hasFocus():
            keys = focus and not mouse
            self.tree.setFocus(Qt.FocusReason.ShortcutFocusReason if keys
                               else Qt.FocusReason.MouseFocusReason if mouse
                               else Qt.FocusReason.OtherFocusReason)
            self.tree.set_ring(keys)
        self.field.blockSignals(True)
        self.field.clear()
        self.field.blockSignals(False)
        self.field.clear_action.setVisible(False)
        self.field_row.hide()
        self.filter_button.setChecked(False)
        self.model.set_filter("")

    def collapse_all(self):
        self.tree.collapse_all()

    def counts(self):
        """What the muted text at the right of each of the model's parts says, by name."""
        return {row.label: row.count for row in self.model.model_rows}

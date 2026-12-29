"""The Generate combinations dialog, drawn to its boards (docs/design/mockups/Generate and
GenerateAisc .dc.html) in every look: the codes in a list at the left; in the middle the load
cases, with the type each takes its factors from, and what to make; and at the right the
combinations that makes, each with a box to tick.

The combinations are flexus.core.combinations', and the words flexus.app.generating's. The
dialog changes no project: once accepted, edit() gives a generating.Answer, which the window
makes one edit of (generating.apply). Every change makes the list again, with every row
ticked. A study that runs a combination that would be gone stops the dialog closing, and the
footer says why.

Like the Section dialog it is laid out as Chrome lays the boards out. Its title bar is
Windows' own, so it is the board under its header and inside its border: 998 by 658 px.
"""

from __future__ import annotations

from copy import copy
from dataclasses import replace

from PySide6.QtCore import QAbstractListModel, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QListView, QScrollArea,
                               QStyle, QStyledItemDelegate, QWidget)

from ...app import generating as words
from ...core import combinations as cb
from ...core import units
from ...core.model.loads import CATEGORIES, KINDS
from ...core.model.project import ProjectError
from . import icons, sectiondraw
from .boardparts import BoardList, Choice, advance, elided
from .chrome import (DialogButton, DialogFooter, KeyboardUse, Themed, paint_ring, restyle_all,
                     shows_ring)
from .look import (current, fill_background, layout_units, paint_bordered, rounded, rule,
                   snapped)
from .sectiondialog import Field
from .settings import NavItem
from .studycard import draw_text

CLIENT = QSize(998, 658)
HEADER = 40
#: The list of codes and the middle column, each with its rule at its right.
NAV, MIDDLE = 196, 332
NAV_PAD, NAV_GAP = (12, 10), 2
#: The middle column's content: its padding and width, and the gap between its sections.
PAD, WIDTH, SECTION_GAP = 16, 299, 20
#: A load case's name and letter columns, the gaps between the columns, and where its lists
#: start.
NAME, LETTER, COLUMN_GAP = 104, 18, 8
FIELD_X = PAD + NAME + COLUMN_GAP
FIELD_WIDTH = WIDTH - NAME - LETTER - 2 * COLUMN_GAP
#: The list of combinations: where it stands, a row's height and width, and the least its
#: names' and sums' columns are.
LIST_X, LIST_TOP, ROW, ROW_WIDTH = NAV + MIDDLE + 16, 30, 28, 438
NAME_COLUMN, SUM_COLUMN = 50, 160
#: The sizes of a row's sum and of what sets it apart, in px in every look.
SUM_PX, WHY_PX = 12, 11.5
#: The note of a row of a group's heading.
GROUP = "group"


class CodeItem(NavItem):
    """A code of the list: its name alone, the chosen one on the soft accent."""

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect())
        if self.current:
            painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                             look.color("accentSoft"))
        line = look.line("fs")
        draw_text(painter, look, self.text(), 10,
                  look.baseline(layout_units((box.height() - line) / 2), line), look.px("fs"),
                  600 if self.current else 400, "ui", "text")
        if shows_ring(self):
            paint_ring(painter, box, (look.px("selR"),) * 4, look.color("accent"))


class Combinations(QAbstractListModel):
    """The list's rows, as generating.rows gives them, and which are ticked."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []
        self.ticked = set()  # indices in the combinations made

    def set_entries(self, entries):
        self.beginResetModel()
        self.entries = entries
        self.ticked = {row[0] for row in entries if row[0] != GROUP}
        self.endResetModel()

    def rowCount(self, parent=None):  # noqa: N802 (Qt's name)
        return 0 if parent is not None and parent.isValid() else len(self.entries)

    def flags(self, index):
        if self.entries[index.row()][0] == GROUP:
            return Qt.ItemFlag.NoItemFlags
        return (Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        entry = self.entries[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return entry[1] if entry[0] == GROUP else ", ".join(t for t in entry[1:] if t)
        if role == Qt.ItemDataRole.CheckStateRole and entry[0] != GROUP:
            return (Qt.CheckState.Checked if entry[0] in self.ticked
                    else Qt.CheckState.Unchecked)
        return None

    def toggle(self, index):
        entry = self.entries[index.row()]
        if entry[0] != GROUP:
            self.ticked ^= {entry[0]}
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])


class Rows(QStyledItemDelegate):
    """A row of the list: a group's heading, or a combination's box, name, sum and what sets
    it apart. ``name_width`` is the names' column."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.name_width = NAME_COLUMN

    def sizeHint(self, _option, _index):  # noqa: N802 (Qt's name)
        return QSize(ROW_WIDTH, ROW)

    def paint(self, painter, option, index):
        look = self.view.look
        entry = index.model().entries[index.row()]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(option.rect.topLeft())
        if entry[0] == GROUP:
            font, text = look.painted_label(entry[1])
            painter.setFont(font)
            painter.setPen(look.color("muted"))
            painter.drawText(QPointF(0, look.baseline(0, 34, "lblSize")), text)
        else:
            self._paint_combination(painter, look, index, entry)
            if option.state & QStyle.StateFlag.State_HasFocus and shows_ring(self.view):
                paint_ring(painter, QRectF(0, 1, ROW_WIDTH, ROW - 2), (4.0,) * 4,
                           look.color("accent"))
        painter.restore()

    def _paint_combination(self, painter, look, index, entry):
        number, name, total, apart = entry
        on = number in index.model().ticked
        box = QRectF(0, (ROW - 14) / 2, 14, 14)
        paint_bordered(painter, box, min(look.px("rSm"), 3.0),
                       look.color("accent" if on else "field"),
                       look.color("accent" if on else "faint"))
        if on:
            icons.paint(painter, snapped(painter, box.adjusted(1, 1, -1, -1)), "check",
                        look.color("onAccent"), stroke=2.2 * 12 / 20)

        def text(x, value, px, weight, role, color):
            line = layout_units(1.35 * px)
            base = look.baseline(layout_units((ROW - line) / 2), line, px, role)
            draw_text(painter, look, value, x, base, px, weight, role, color)

        x = 14 + COLUMN_GAP
        text(x, name, look.px("fs"), 500, "ui", "text")
        x += self.name_width + COLUMN_GAP
        room = ROW_WIDTH - x
        total = elided(look, total, room, SUM_PX, 400, "mono")
        text(x, total, SUM_PX, 400, "mono", "text")
        x += max(SUM_COLUMN, advance(look, total, SUM_PX, 400, "mono")) + COLUMN_GAP
        apart = elided(look, apart, max(ROW_WIDTH - x, 0), WHY_PX)
        text(ROW_WIDTH - advance(look, apart, WHY_PX), apart, WHY_PX, 400, "ui", "muted")


class CombinationList(Themed, QListView):
    """The combinations, each ticked or not: a click anywhere on a row, or Space, turns its
    box. It draws only the rows in view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Combinations")
        self.setModel(Combinations(self))
        self.setItemDelegate(Rows(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUniformItemSizes(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("QListView { background: transparent; border: none; }")
        self.clicked.connect(self.model().toggle)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.key() == Qt.Key.Key_Space and self.currentIndex().isValid():
            self.model().toggle(self.currentIndex())
            return
        super().keyPressEvent(event)


class Cases(Themed, QWidget):
    """The middle column: the load cases, each with its type and, to EN 1990, its category
    and ψ₀; what to include; and the choices and notes under it. ``dialog`` says what to
    show; arrange() lays it out."""

    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.painted = []  # what paintEvent draws: functions of a painter
        self.types, self.categories = {}, {}
        for lid, case in dialog.cases.items():
            kinds = self.types[lid] = BoardList(f"Type of {case.name}", self)
            for key, kind in KINDS.items():
                kinds.addItem(kind.name, key)
            kinds.currentIndexChanged.connect(lambda _i, lid=lid: dialog.kind_chosen(lid))
            category = self.categories[lid] = BoardList(f"Category of {case.short_name}", self)
            category.currentIndexChanged.connect(
                lambda _i, lid=lid: dialog.category_chosen(lid))
        self.choices = {}  # Options field -> Choice
        for name in ("strength", "service", "frequent", "quasi_permanent", "dead_at_one",
                     "dead_together", "leave_out", "half_live"):
            choice = self.choices[name] = Choice("", self)
            choice.toggled.connect(lambda on, name=name: dialog.option_chosen(name, on))
        self.sds = Field("S_DS", self, role="mono", right=True)
        self.sds.textEdited.connect(dialog.sds_typed)

    def restyle(self):
        self.arrange()

    def show_cases(self):
        """Put each load case's type and category in its lists."""
        for lid, case in self.dialog.cases.items():
            kinds = self.types[lid]
            kinds.blockSignals(True)
            kinds.setCurrentIndex(list(KINDS).index(case.kind))
            kinds.blockSignals(False)
            category = self.categories[lid]
            category.blockSignals(True)
            category.clear()
            for key, (text, _psi) in CATEGORIES.get(case.kind, {}).items():
                category.addItem(text, key)
            category.setCurrentIndex(category.findData(case.category))
            category.setToolTip(category.currentText())
            category.blockSignals(False)

    def order(self):
        """Its controls in reading order, those shown."""
        found = []
        for lid in self.dialog.cases:
            found += [self.types[lid], self.categories[lid]]
        found += [*self.choices.values(), self.sds]
        return [w for w in found if not w.isHidden()]

    def arrange(self):
        look, dialog = self.look, self.dialog
        code = dialog.options.code
        ctrl, line, small = look.px("ctrlH"), look.line("fs"), look.line("fsSm")
        self.painted = []

        def heading(text, top):
            def paint(painter):
                font, shown = look.painted_label(text)
                painter.setFont(font)
                painter.setPen(look.color("muted"))
                painter.drawText(QPointF(PAD, look.baseline(top, 14, "lblSize")), shown)
            self.painted.append(paint)
            return top + 14

        def put(x, base, text, size="fs", color="muted", weight=400, role="ui"):
            self.painted.append(lambda painter: sectiondraw.draw_text(
                painter, look, x, base, text, size, weight, color, role))

        def small_text(text, x, top, width):
            for piece in sectiondraw.wrapped(look, text, width):
                put(x, look.baseline(top, small, "fsSm"), piece, "fsSm")
                top += small
            return top

        y = heading(words.CASES, PAD)
        letter = words.letters(dialog.cases, code)
        european = cb.is_european(code)
        for lid, case in dialog.cases.items():
            y += 10
            middle = layout_units((ctrl - line) / 2)
            base = look.baseline(y + middle, line)
            name = elided(look, case.name, NAME, look.px("fs"))
            put(PAD, base, name, color="text")
            self.types[lid].setToolTip(case.name if name != case.name else "")
            self.types[lid].place(QRectF(FIELD_X, y, FIELD_WIDTH, ctrl))
            wide = advance(look, letter[lid], look.px("fs"), 600, "mono")
            put(PAD + WIDTH - wide, base, letter[lid], color="text", weight=600, role="mono")
            y += ctrl
            category = self.categories[lid]
            category.setVisible(european and case.kind in CATEGORIES)
            psi = words.psi_note(case) if european else None
            reason = dialog.left_out.get(lid)
            if not category.isHidden():
                y += 4
                category.place(QRectF(FIELD_X, y, WIDTH - NAME - COLUMN_GAP, ctrl))
                y += ctrl
                if psi:
                    put(FIELD_X, look.baseline(y + 4, small, "fsSm"), psi, "fsSm")
                    y += 4 + small
            elif psi:
                y += 4
                put(FIELD_X, y + 13, psi, "fsSm")
                y += line
            if reason:
                y = small_text(reason.replace("S_DS", words.SDS), FIELD_X, y + 4,
                               WIDTH - NAME - COLUMN_GAP)

        def choices(title, entries, y):
            if not entries:
                return y
            y = heading(title, y + SECTION_GAP)
            for name, text in entries:
                choice = self.choices[name]
                choice.setText(text)
                choice.setAccessibleName(text)
                choice.blockSignals(True)
                choice.setChecked(getattr(dialog.options, name))
                choice.blockSignals(False)
                choice.setVisible(True)
                y += 8
                y += choice.arrange(PAD, y, WIDTH)
            return y

        for choice in self.choices.values():
            choice.setVisible(False)
        y = choices(words.INCLUDE, words.includes(code), y)
        y = choices(words.HELP, words.helps(dialog.options, dialog.cases), y)
        if words.has_half_live(code, dialog.cases):
            y = choices(words.HALF, [("half_live", words.HALF_LIVE)], y)
        self.sds.setVisible(words.has_sds(code, dialog.cases))
        if not self.sds.isHidden():
            y += SECTION_GAP
            put(PAD, look.baseline(y + layout_units((ctrl - line) / 2), line), words.SDS)
            left = PAD + sectiondraw.text_width(look, words.SDS) + 8
            self.sds.setGeometry(round(left), round(y), 64, round(ctrl))
            y = small_text(words.SDS_NOTE, PAD, y + ctrl + 8, WIDTH)
        note = words.one_at_a_time(dialog.cases, code)
        if note:
            y = small_text(note, PAD, y + SECTION_GAP, WIDTH)
        self.setFixedSize(MIDDLE - 1, round(y) + PAD)
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for paint in self.painted:
            paint(painter)


class FootNote(Themed, QWidget):
    """The footer's words at its left, muted, or why the combinations can't be added, in the
    warning colour; in as many lines as they need, centred under the rule."""

    def __init__(self, parent):
        super().__init__(parent)
        self.say(words.FOOTNOTE)

    def say(self, text, color="muted"):
        self.text, self.color = text, color
        self.setAccessibleName(text)
        self.setToolTip(text if color != "muted" else "")
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        lines = sectiondraw.wrapped(look, self.text, self.width())
        top = 1 + layout_units((self.height() - 1 - 16 * len(lines)) / 2)
        for line in lines:
            sectiondraw.draw_text(painter, look, 0, look.baseline(top, 16, "fsSm"), line,
                                  "fsSm", color=self.color)
            top += 16


class GenerateDialog(Themed, QDialog):
    """The dialog over ``parent`` for ``project``, which it doesn't change: once accepted,
    answer() is the edit to make of it."""

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle(words.TITLE)
        self.setObjectName("generate")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.keyboard = KeyboardUse(self)
        self.options = project.generated_with or cb.Options()
        self.cases = {lid: copy(case) for lid, case in project.load_cases.items()}
        self.made = []  # the combinations the choices make
        self.left_out = {}
        self.error = ""  # why they make none
        self.error_color = "muted"
        self.sds_error = ""
        self._opened = False

        self.items = {}
        for code, name in cb.CODES.items():
            item = self.items[code] = CodeItem(name, "", self)
            item.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            item.clicked.connect(lambda _c=False, code=code: self.choose_code(code))
        self.body = Cases(self)
        self.scroll = QScrollArea(self)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.body)
        self.scroll.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list = CombinationList(self)
        self.footer = DialogFooter(self)
        self.add_button = self.footer.add_right(DialogButton("", "primary"))
        self.cancel_button = self.footer.add_right(DialogButton("Cancel", "secondary"))
        self.add_button.setDefault(True)
        self.note = FootNote(self.footer)
        self.add_button.clicked.connect(lambda _c=False: self.apply())
        self.cancel_button.clicked.connect(lambda _c=False: self.reject())
        self.list.model().dataChanged.connect(lambda *_: self._counted())

        if self.options.sds is not None:
            self.body.sds.setText(units.field_text(self.options.sds))
        self.body.show_cases()
        self.setFixedSize(CLIENT)
        self._make()

    # ---- the choices --------------------------------------------------------------------------
    def choose_code(self, code):
        self.options = replace(self.options, code=code)
        self._make()

    def kind_chosen(self, lid):
        self._case_chosen(lid, self.body.types[lid].currentData(), self.cases[lid].category)

    def category_chosen(self, lid):
        self._case_chosen(lid, self.cases[lid].kind, self.body.categories[lid].currentData())

    def _case_chosen(self, lid, kind, category):
        """Give load case ``lid`` the type and category chosen. Psi factors typed in the
        load case are for the type and category it has, and go with another."""
        old = self.project.load_cases[lid]
        case = copy(old)
        case.kind, case.category = kind, category
        case.check()
        if (case.kind, case.category) == (old.kind, old.category):
            case = copy(old)
        else:
            case.psi = None
        self.cases[lid] = case
        self.body.show_cases()
        self._make()

    def option_chosen(self, name, on):
        self.options = replace(self.options, **{name: on})
        self._make()

    def sds_typed(self, text):
        value, self.sds_error = None, ""
        if text.strip():
            try:
                value = units.parse(text, "S_DS")
                replace(self.options, sds=value).check()
            except ValueError as exc:
                value, self.sds_error = None, str(exc)
        self.body.sds.set_error(bool(self.sds_error))
        self.options = replace(self.options, sds=value)
        self._make()

    # ---- what they make -----------------------------------------------------------------------
    def _make(self):
        """Make the combinations again, every one ticked, and show them."""
        options = self.options
        self.made, self.left_out, self.error, self.error_color = [], {}, "", "muted"
        typed = [c.name for c in self.project.combinations.values() if not c.generated]
        try:
            if self.sds_error:
                raise ProjectError(self.sds_error)
            made = cb.generate(self.cases, options, typed)
            self.made, self.left_out = made.combinations, made.left_out
        except ProjectError as exc:
            self.error = str(exc)
            if self.sds_error:
                self.error_color = "warning"
        if not self.made and not self.error:
            wanted = any(getattr(options, name) for name, _ in words.includes(options.code))
            self.error = words.NONE_MADE if wanted else words.NOTHING_WANTED
        rows = words.rows(self.cases, self.made, options.code)
        look = self.look
        widest = max((advance(look, row[1], look.px("fs"), 500) for row in rows
                      if row[0] != GROUP), default=0)
        self.list.itemDelegate().name_width = max(NAME_COLUMN, widest)
        self.list.model().set_entries(rows)
        first = next((i for i, row in enumerate(rows) if row[0] != GROUP), None)
        if first is not None:
            self.list.setCurrentIndex(self.list.model().index(first))
            self.list.scrollToTop()
        self.list.setVisible(not self.error)
        for code, item in self.items.items():
            item.current = code == options.code
            item.update()
        self.body.arrange()
        self._order_tabs()
        self._counted()

    def _counted(self):
        number = len(self.list.model().ticked)
        self.add_button.setText(words.button_text(number))
        self.add_button.setEnabled(bool(number))
        self.note.say(words.FOOTNOTE)
        self.footer.layout().activate()
        self._place_note()
        self.update()

    def _order_tabs(self):
        chain = [*self.items.values(), *self.body.order(), self.list, self.add_button,
                 self.cancel_button]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)

    # ---- the end ------------------------------------------------------------------------------
    def answer(self):
        """The generating.Answer that the dialog shows."""
        ticked = self.list.model().ticked
        changed = {lid: case for lid, case in self.cases.items()
                   if (case.kind, case.category) != (self.project.load_cases[lid].kind,
                                                     self.project.load_cases[lid].category)}
        return words.Answer(changed, [c for i, c in enumerate(self.made) if i in ticked],
                            self.options)

    def apply(self):
        """Close with the answer, unless the project would refuse it: then say why."""
        if not self.add_button.isEnabled():
            return
        refusal = words.refusal(self.project, self.answer())
        if refusal:
            self.note.say(refusal, "warning")
            return
        self.accept()

    # ---- where each part is -------------------------------------------------------------------
    def _place(self):
        look = self.look
        low = self.height() - DialogFooter.HEIGHT
        y = NAV_PAD[0]
        high = round(look.px("navH"))
        for item in self.items.values():
            item.setGeometry(NAV_PAD[1], y, NAV - 1 - 2 * NAV_PAD[1], high)
            y += high + NAV_GAP
        self.scroll.setGeometry(NAV, 0, MIDDLE - 1, low)
        self.list.setGeometry(LIST_X, LIST_TOP, ROW_WIDTH + 10, low - LIST_TOP - 10)
        self.footer.setGeometry(0, low, self.width(), DialogFooter.HEIGHT)
        self.footer.layout().activate()
        self._place_note()
        self.update()

    def _place_note(self):
        right = self.add_button.x() - 16
        self.note.setGeometry(16, 0, max(right - 16, 0), DialogFooter.HEIGHT)

    def restyle(self):
        self._place()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._place()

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
        if self.error:
            y = 16.0
            for line in sectiondraw.wrapped(look, self.error, ROW_WIDTH, "fs"):
                sectiondraw.draw_text(painter, look, LIST_X, y + 13, line, "fs",
                                      color=self.error_color)
                y += 18
        else:
            font, text = look.painted_label(words.counted(len(self.made)))
            painter.setFont(font)
            painter.setPen(look.color("muted"))
            painter.drawText(QPointF(LIST_X, look.baseline(16, 14, "lblSize")), text)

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
            self.items[self.options.code].setFocus(Qt.FocusReason.OtherFocusReason)


def edit(project, parent):
    """Show the dialog over ``parent`` for ``project``, and return the generating.Answer once
    the person adds the combinations, or None if they cancel."""
    dialog = GenerateDialog(project, parent)
    restyle_all(dialog, current())
    answer = dialog.answer() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return answer


#: The window's edit of an answer.
apply = words.apply

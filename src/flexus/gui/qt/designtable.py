"""The Member design table, drawn to the MemberDesign and MemberDesignAisc mockups
(docs/design/mockups): a table of the bottom panel as the others are (tables.TablePage), whose
rows are the members, how long each is when it buckles, and which has no row to add or delete.

Its strip has, beside the filter, To look at with how many members have a length to look at,
which shows only those while it is pressed, and at the right two buttons for the members
selected: From the buckling study types the lengths that a buckling study found for them, and
Back to automatic clears what was typed for them, as the Delete key does. Where the strip is
narrow the filter gives way first, and then the buttons' names. The last line says how to type
in the table.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Signal
from PySide6.QtGui import QFontMetricsF, QPainter, Qt
from PySide6.QtWidgets import QWidget

from ...app.designdoc import GREY
from . import icons
from .chrome import Themed, _Button, draw_text, laid_out_width
from .look import paint_bordered, unhinted
from .tables import BESIDE_COUNT, GhostLabelButton, Strip, TablePage

#: The buttons for the members selected: what each is called, and what it does.
STUDY, STUDY_TIP = ("From the buckling study",
                    "Take the selected members' lengths from the buckling study")
CLEAR, CLEAR_TIP = "Back to automatic", "Clear what was typed for the selected members"
LOOK, LOOK_TIP = "To look at", "Show only the members to look at"
#: What the last line says.
TYPING = f"{GREY} Paste from a spreadsheet works too (Ctrl+V)."
#: The filter is never narrower than this, in px, and how far apart the strip's parts stand.
LEAST, APART = 104, 8


class LookToggle(_Button):
    """To look at, with how many: a chip 24 px high, a warning triangle, the words and the
    number, in the soft accent while it is pressed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setToolTip(LOOK_TIP)
        self.count = 0

    def set_count(self, count):
        self.count = count
        self.setAccessibleName(f"{LOOK}: {count}")
        self.updateGeometry()
        self.update()

    def _fonts(self):
        return [unhinted(self.look.font("fsSm", 500, role)) for role in ("ui", "mono")]

    def sizeHint(self):  # noqa: N802 (Qt's name)
        (words, number), px = self._fonts(), self.look.px("fsSm")
        width = laid_out_width(words, LOOK, px) + 6 + laid_out_width(number, str(self.count), px)
        return QSize(round(1 + 8 + 14 + 6 + width + 8 + 1 + 0.49), 24)

    def ring(self):
        box, _corners, color = super().ring()
        return box, (self.look.px("rChip"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look, px = self.look, self.look.px("fsSm")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        fill = look.color("accentSoft") if on else (
            look.color("panelAlt") if self._hovered() else None)
        paint_bordered(painter, QRectF(self.rect()), look.px("rChip"), fill,
                       look.color("accent" if on else "border"), 1.0)
        icons.paint(painter, QRectF(9, 5, 14, 14), "warn", look.color("warning"))
        words, number = self._fonts()
        x = 1 + 8 + 14 + 6
        painter.setPen(look.color("text"))
        draw_text(painter, QPointF(x, look.baseline(1, 22, "fsSm")), LOOK, words, px)
        draw_text(painter, QPointF(x + laid_out_width(words, LOOK, px) + 6,
                                   look.baseline(1, 22, "fsSm", "mono")),
                  str(self.count), number, px)


class PaleButton(GhostLabelButton):
    """A button of the strip that is half as strong while it is off, as the MemberDesignAisc
    mockup draws one."""

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.5)
        self.paint_with(painter, look.color("muted"), look.color("text"))


class DesignStrip(Strip):
    """The strip over the Member design table."""

    FILTER = 168

    def make_buttons(self, one, many):
        self.generate = self.add = None
        self.marked = LookToggle(self)
        self.marked.hide()
        self.study = PaleButton("sBuckling", STUDY, STUDY_TIP, self)
        self.delete = PaleButton("calc", CLEAR, CLEAR_TIP, self)
        return [self.study, self.delete]

    def _place(self):
        """Give the filter the room there is, up to its width; where there is less than its
        least, the buttons show their icons alone."""
        shown = self.marked.sizeHint().width() + APART if not self.marked.isHidden() else 0
        pad = self.look.px("padX")
        room = self.width() - 2 * pad - self.count_width() - BESIDE_COUNT - shown - APART
        for named in (True, False):
            for button in self.buttons:
                button.named = named
            left = room - sum(button.sizeHint().width() + 6 for button in self.buttons) + 6
            if left >= LEAST:
                break
        self.filter.setFixedWidth(round(max(LEAST, min(self.FILTER, left))))
        super()._place()
        box = self.filter.geometry()
        self.marked.setGeometry(box.right() + 1 + APART, box.top(),
                                self.marked.sizeHint().width(), 24)


class TypingNote(Themed, QWidget):
    """The last line, under the grid: how to type in it."""

    def __init__(self, _spec, parent=None):
        super().__init__(parent)
        self.setAccessibleName(TYPING)
        self.setFixedHeight(round(self.look.px("tbFootH")))

    def restyle(self):
        self.setFixedHeight(round(self.look.px("tbFootH")))

    def paintEvent(self, _event):  # noqa: N802
        look, px = self.look, self.look.px("fsSm")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font, pad = unhinted(look.font("fsSm", 400)), look.px("padX")
        words = QFontMetricsF(font).elidedText(TYPING, Qt.TextElideMode.ElideRight,
                                               max(0.0, self.width() - 2 * pad))
        painter.setPen(look.color("muted"))
        line = look.line("fsSm")
        draw_text(painter, QPointF(pad, look.baseline(self.height() / 2 - line / 2, line, "fsSm")),
                  words, font, px)


class DesignPage(TablePage):
    """The Member design table. ``studyRequested`` asks for the lengths of the members selected
    from the buckling study, and ``deleteRequested`` to clear what was typed for them."""

    studyRequested = Signal()

    STRIP, FOOT = DesignStrip, TypingNote

    def __init__(self, spec, project_of, write, parent=None):
        super().__init__(spec, project_of, write, parent)
        #: What is to be done before a buckling study has lengths to take, or "".
        self.missing = ""
        self.strip.marked.toggled.connect(self._show_marked)
        self.strip.study.clicked.connect(self.studyRequested)
        self.view.selectionModel().selectionChanged.connect(self._update_buttons)
        self.model.modelReset.connect(self._update_buttons)
        self._count_marked()
        self._update_buttons()

    def _show_marked(self, on):
        """To look at was pressed, or let go."""
        if self.view.has_editor:
            self.view.commit(again_ok=True)
        self.model.set_looking(on)
        self.filterChanged.emit()

    def _count_marked(self):
        """Say how many members have a length to look at. With none left, all are shown again."""
        count, marked = len(self.spec.to_look_at(self.model.project)), self.strip.marked
        marked.set_count(count)
        marked.setVisible(count > 0)
        if not count and marked.isChecked():
            marked.blockSignals(True)
            marked.setChecked(False)
            marked.blockSignals(False)
            self.model.looking = False  # the model starts again without
        marked.update()

    def refresh(self, fresh=False, case=None):
        self._count_marked()
        started = super().refresh(fresh, case)
        self._update_buttons()
        return started

    def show_study(self, missing):
        """A buckling study has lengths to take, or ``missing`` says what is to be done first."""
        self.missing = missing
        self._update_buttons()

    def set_editable(self, on):
        super().set_editable(on)
        self.foot.setEnabled(True)
        self._update_buttons()

    def _update_buttons(self, *_args):
        """Each button is on while the members selected have something for it to do."""
        keys, typed = self.selected_keys(), self.model.project.member_design
        editable = self.model.editable
        self.strip.study.setEnabled(editable and bool(keys) and not self.missing)
        self.strip.study.setToolTip(self.missing or STUDY_TIP)
        self.strip.delete.setEnabled(editable and any(key in typed for key in keys))

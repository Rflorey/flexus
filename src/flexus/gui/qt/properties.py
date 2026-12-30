"""The Properties panel, as the mockups draw it (docs/design/mockups/Main.dc.html,
Dynamics.dc.html, Multibody.dc.html): the head, then the sections of rows that
flexus.app.inspector lists for whatever is selected, then Study settings with Edit.

A row whose Line has controls is editable (flexus.app.editing): a choice is a select, a drop-down
in the mockups' select box with its chevron; a number or a name a line edit in the same box,
which shows its value as a read-only box does until it has the keyboard; a tick a small check
box. Return, Tab or leaving a field commits it (``fieldCommitted`` says its key and text), a
choice or a tick at once; Escape puts the value back. A refused value stays as it was typed, its
box outlined in the look's warning colour and the reason under its row (show_error), until a
good commit, Escape or another selection. A New form (a Doc whose kind starts "new:") holds its
fields without committing them: Add (Return in a field too) says ``addRequested``, Cancel
(Escape) ``cancelRequested``, and typed() what the fields hold.

The panel scrolls when it is taller than the window, under the card's own "Properties" header,
which stays put. Every section folds, by its heading: Study settings by its chevron, as the
mockups draw it, the others by their headings, which show a chevron at their right while the
pointer or the keyboard is on them, or while they are folded; which sections are folded is
kept for each kind of thing selected, for the session. Every cell's text can be selected with
the mouse, Ctrl+C copies the selection, or with none, the panel's rows as tab-separated text
(flexus.app.inspector.copy_text), and each row is named for a screen reader, "N: −412.6 kN".

The results of an envelope of load combinations are a table of two columns, the largest and the
smallest of each value, over the combination that it is from: a link, which asks to show that
combination's results (``combinationRequested``).

What Flexus works out for the design of a member stands in its box in the faint colour, or, for
one that a person should look at, in the warning colour with the box outlined in it, until another
value is typed; clearing the box goes back to it. Words in the accent do what they say, as taking a
length from a buckling study (``actionRequested``, with their flexus.app.doclines.Action).
"""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QFont, QFontMetrics, QFontMetricsF, QGuiApplication, QKeySequence,
                           QPainter, QPalette, QShortcut)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QLabel, QLineEdit, QMenu,
                               QScrollArea, QWidget)

from ...app import editing, inspector, sectioncalc, sectiondrawing
from ...app.doclines import AUTO, LOOK
from ...core import units
from . import icons, sectiondraw
from .chrome import (DialogButton, GhostButton, HistoryKeys, Themed, paint_ring, shows_ring,
                     text_width)
from .grouplist import GroupList
from .look import logical_dpi, paint_bordered, paint_box, rule
from .study import is_number, wrapped
from .studycard import advance

#: The share of a table's width that the mockups give its first column, and where its values'
#: column ends: after the next 25 %; and the SolidStress mockup's wider first column of its
#: Results, 44 %, for the names of a "wide" row, as Max compression.
FIRST_COLUMN, VALUES_END = 0.32, 0.57
WIDE_COLUMN, WIDE_END = 0.44, 0.69
#: Where the two columns of an envelope's results end, as shares of the table's width: the
#: Envelope mockup's are 33 % each, after the names' 34 %, their text against their right and
#: 4 px in from their left, so that a number with an exponent just fits.
COLUMN_ENDS, COLUMN, COLUMN_PAD = (0.67, 1.0), 0.33, 4
#: A line's height in the mockups' tables, and in a label's second line, in px.
LINE = 18
#: The line under a value of an envelope's, the room over a value and under that line, and what a
#: cell keeps over and under its own text, which a subscript's tail reaches into, in px.
UNDER, AROUND, TAIL = 14, 3, 4
#: The height of a row of the Results table, in px.
RESULT_ROW = 26
#: What a part of a row indents by, as the mockups' Multibody Results does.
INDENT = 12
#: A chip's height, and the room around its dot and text.
CHIP = 20
#: The labels' subscripts, as the mockups write M<sub>y</sub>: M, V, F, u and r with an axis,
#: and ψ with its number.
SUBSCRIPT = re.compile(r"^([MVFur](?=[xyz])|ψ)(\w)\b(.*)$")
#: A subscript's size, as the mockups' (0.75 em), and where Chrome sets it: lowered by a fifth
#: of the line's font size and 1 px.
SUBSCRIPT_SIZE = 0.75
#: The numbers of a summary, which are set in the mono font among the words of the UI font.
NUMBER = re.compile(r"(\d+(?:\.\d+)?)")
#: The room the name column keeps at least, in px, while a value takes what it needs of it.
NAME_MIN = 28
#: The S1 mockups' rows: how high a line of a note is, the gap between the pairs of a label and
#: a box and that between the two, and how wide a load case's name and its factor's box are.
NOTE_LINE, PAIRS_GAP, PAIR_GAP, CASE_NAME, FACTOR = 16, 8, 6, 150, 88
#: The room in a box at each side of its text, with the border; and in the boxes of the partial
#: factors, which are nearer to their labels too, as the DesignCode mockup has them.
BOX_PAD, FACTOR_PAD, FACTOR_GAP = 9, 7, 5
#: The MemberDesign mockup's row of a length for buckling: how wide its label, its box, its unit
#: and the box of its factor are, and the gap between them; and how wide the label is of a select
#: beside its name.
LENGTH_LABEL, LENGTH_BOX, LENGTH_UNIT, FACTOR_BOX, LENGTH_GAP, SHORT_LABEL = 46, 92, 18, 56, 6, 92
#: The other rows of the S2 mockups: the gap between two strengths on a line; how high a row that
#: has no box is, as a factor that the code fixes, and the row of a need, and how wide a need's
#: label is.
STRENGTHS_GAP, LOW_ROW, NEED_ROW, NEED_LABEL, NEED_GAP = 18, 22, 24, 112, 8
#: The rows of a material's strengths: how high one is, where its values end, as shares of the
#: width, and how high their heads are; and typed, how much of the width the thickness has, and the
#: gaps between the columns and before a unit.
BAND_ROW, BAND_ENDS, HEADS_ROW, BAND_FIRST, BAND_GAP, BAND_UNIT = 24, (0.7, 1.0), 22, 0.34, 8, 4
#: The colour of a value that Flexus worked out, and what is said of it to a screen reader.
STATE_INK = {AUTO: "faint", LOOK: "warning"}
STATE_SAYS = {AUTO: ", worked out", LOOK: ", worked out, to look at"}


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


def subscripted(font, match):
    """The runs (text, font, drop) of a label with a subscript, as the browsers set the
    mockups' M<sub>y</sub>: the subscript at 0.75 em, lowered by a fifth of the font's size and
    1 px."""
    small = QFont(font)
    small.setPointSizeF(font.pointSizeF() * SUBSCRIPT_SIZE)
    drop = font.pointSizeF() * logical_dpi() / 72 / 5 + 1
    return [(match[1], font, 0.0), (match[2], small, drop), (match[3], font, 0.0)]


def marked(look, text, size="fs", weight=400, role="ui"):
    """The runs (text, font, drop) of ``text``, whose subscripts are in braces, "f_{y}"
    (flexus.app.sectioncalc.runs), set as ``subscripted`` sets them."""
    font = look.font(size, weight, role)
    small = look.font(look.px(size) * SUBSCRIPT_SIZE, weight, role)
    drop = look.px(size) / 5 + 1
    return [(piece, small if below else font, drop if below else 0.0)
            for piece, below in sectioncalc.runs(text)]


def runs_width(runs):
    return sum(text_width(font, text) for text, font, _ in runs)


def fitting_pad(font, text, width, pad=BOX_PAD):
    """The room at each side of ``text`` in a box ``width`` px wide: ``pad``, or less, down to
    4 px, where it would not fit otherwise."""
    return max(4, min(pad, int((width - text_width(font, text)) / 2)))


class Text(QLabel):
    """One line of a row's text, its text selectable with the mouse. ``fitted`` shortens
    what is too wide for its place to end in an ellipsis, with the whole of it in its tip.
    With ``runs`` (text, font, drop), or ``sub`` for a name with a subscript, it draws its
    pieces one after another on one baseline, as browsers set text of more than one font; the
    text is then the whole of them."""

    def __init__(self, parent, text, font, color, look, align=Qt.AlignmentFlag.AlignLeft,
                 sub=False, runs=None):
        super().__init__(parent)
        self.full, self.look, self.elided = text, look, False
        self.setFont(font)
        _tint(self, color, look)
        self.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        self.setContentsMargins(0, 0, 0, 0)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        match = SUBSCRIPT.match(text) if sub else None
        self.runs = subscripted(font, match) if match else runs
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)
        self.setAccessibleName(text)

    def fitted(self, width):
        """Shorten the text to ``width`` px, and give it its place's room."""
        if not self.runs and width > 0 and self.full:
            shown = QFontMetricsF(self.font()).elidedText(
                self.full, Qt.TextElideMode.ElideRight, width) or "…"
            if shown != self.text():
                self.setText(shown)
            self.elided = shown != self.full
            self.setToolTip(self.full if self.elided else "")
        return self

    def paintEvent(self, event):  # noqa: N802
        if not self.runs:
            return super().paintEvent(event)
        painter = QPainter(self)
        rect = QRectF(self.contentsRect())
        metrics = QFontMetricsF(self.font())
        baseline = rect.top() + (rect.height() - metrics.height()) / 2 + metrics.ascent()
        x = rect.left()
        pen = self.palette().color(self.foregroundRole())
        if self.hasSelectedText():  # all of it: a name or a summary is short
            width = sum(QFontMetricsF(f).horizontalAdvance(t) for t, f, _ in self.runs)
            painter.fillRect(QRectF(x, rect.top(), width, rect.height()),
                             self.palette().highlight())
            pen = self.palette().color(self.palette().ColorRole.HighlightedText)
        painter.setPen(pen)
        for text, font, drop in self.runs:
            painter.setFont(font)
            painter.drawText(QPointF(x, baseline + drop), text)
            x += QFontMetricsF(font).horizontalAdvance(text)
        return None


class FieldBox(Text):
    """A box as the mockups' selects and inputs are, read-only here and without the chevron:
    the look's field colour, a 1 px border, the look's corners, its text in 8 px. One of a value
    that a person should look at (``state``) is outlined in the warning colour."""

    state = ""

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("field"),
                       look.color("border"))
        if self.state == LOOK:
            _ring(painter, self, "warning")
        painter.end()
        super().paintEvent(event)


#: A select's chevron, as the mockups draw it: 14 px, 9 px from its right edge.
CHEVRON, CHEVRON_AT = 14, 9
#: A check box's side and the gap to its caption, in px, and the height of a line of them.
TICK, TICK_GAP, TICK_LINE = 14, 6, 22
#: What a box says in place of the value that several things selected don't share.
MIXED = "Mixed"
#: The keys that open a select.
OPENERS = (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Down,
           Qt.Key.Key_Up, Qt.Key.Key_F4)


def _ring(painter, widget, color):
    """The 2 px ring that outlines a box: ``color`` is a token of the look."""
    look = widget.look
    paint_ring(painter, QRectF(widget.rect()), (look.px("r"),) * 4, look.color(color))


class FieldEdit(HistoryKeys, QLineEdit):
    """A number or a name to type in, in the place of a FieldBox: idle, it is painted as a
    FieldBox is, its text as the row shows it (in 4 figures, or "Mixed" in the faint colour
    where several things disagree). With the keyboard it is a line edit in the same box,
    holding the value to the figures it is kept with, selected, in the look's accent ring. In
    ``form`` (a New form) it only holds what is typed.

    Return commits what was typed, and Tab or leaving the field does too, unless it reads as
    the value as it was or as shown; Escape puts the value back. Where a commit was refused
    (``error``), it keeps what was typed, outlined in the look's warning colour.

    A value that Flexus works out (its Control's ``state``) shows in the colour of its state until
    one is typed; with the keyboard, the box is blank and says it behind the caret."""

    def __init__(self, row, control, shown, font, align, form=False, pad=BOX_PAD):
        super().__init__(row.box)
        self.body, self.control, self.shown, self.form = row.body, control, shown, form
        self.built_for = row.body.built_for  # what was selected when it was made
        self.look = row.look
        self._error = False
        self.refused = None  # the text a commit was refused for
        self.kept = False  # it holds what was typed for a change that is not complete yet
        self.pad = pad
        self._align = align | Qt.AlignmentFlag.AlignVCenter
        self.setStyleSheet("QLineEdit { background: transparent; border: none; padding: 0; "
                           "min-height: 0; }")
        self.setFrame(False)
        self.setFont(font)
        self.setAlignment(self._align)
        self.setTextMargins(pad - 2, 0, pad - 2, 0)  # the line edit keeps 2 px of its own
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Text, self.look.color("text"))
        pal.setColor(QPalette.ColorRole.PlaceholderText, self.look.color("faint"))
        self.setPalette(pal)
        self.setPlaceholderText(MIXED if control.mixed else control.auto)
        self.setText(shown)
        self._ghost = FieldBox(self, "", font, "text", self.look, align)
        self._ghost.setContentsMargins(pad, 0, pad, 0)
        self._ghost.state = control.state
        self._ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._ghost.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ghost.full = None
        self.setAccessibleName(shown + STATE_SAYS.get(control.state, ""))
        self.setAccessibleDescription(control.key)
        self.textEdited.connect(self._typed)

    # -- what it shows
    def editing(self):
        return self.hasFocus() or self.form or self._error

    @property
    def error(self):
        return self._error

    @error.setter
    def error(self, on):
        self._error = on
        self.sync()

    def sync(self):
        """Idle, what shows is the FieldBox over it (``_ghost``), U4's own box with the text as
        the row says it, so that it is U4's to the pixel; while it is edited, or has the error,
        the line edit under it shows."""
        ghost, text = self._ghost, self.text()
        mixed = not text and self.control.mixed
        shown = MIXED if mixed else text
        if ghost.full != shown:
            ghost.full = shown
            ghost.setText(shown)
            _tint(ghost, STATE_INK.get(self.control.state, "faint" if mixed else "text"),
                  self.look)
        ghost.setGeometry(self.rect())
        ghost.fitted(self.width() - 2 * self.pad)
        self.setToolTip(ghost.toolTip())
        ghost.setVisible(not self.editing())
        self.update()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.sync()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        look = self.look
        if self._ghost.isVisible():
            return  # the box over it is all there is to see
        painter = QPainter(self)
        paint_bordered(painter, QRectF(self.rect()), look.px("r"), look.color("field"),
                       look.color("border"))
        painter.end()
        super().paintEvent(event)
        if self.error or self.hasFocus():
            painter = QPainter(self)
            _ring(painter, self, "warning" if self.error else "accent")
            painter.end()

    # -- committing
    def focusInEvent(self, event):  # noqa: N802
        # Not when the keyboard only comes back, from another window or a menu: what was
        # typed is still to commit.
        back = event.reason() in (Qt.FocusReason.ActiveWindowFocusReason,
                                  Qt.FocusReason.PopupFocusReason)
        if not self.form and not self.error and not self.isReadOnly() and not back \
                and not self.kept:
            self.setText(self.control.text)  # the value to every figure it is kept with
        super().focusInEvent(event)
        if not self.form and event.reason() != Qt.FocusReason.MouseFocusReason:
            self.selectAll()
        self.sync()

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        if event.reason() in (Qt.FocusReason.PopupFocusReason,
                              Qt.FocusReason.ActiveWindowFocusReason):
            return  # the window or a menu took the keyboard for a while
        if not self.form:
            self.commit()
            if not self.error and self.isVisible() and not self.kept:
                self.setText(self.shown)
        self.sync()

    def commit(self):
        """Commit what was typed, unless it reads as the value as it was or as it is shown, or
        was refused already. The window answers by showing an error, or the edit."""
        if self.body.dropping or self.built_for != self.body.built_for:
            return  # being dropped, or for something no longer shown: nothing to commit
        text = self.text().strip()
        # The value as it was is the full-precision text it starts with: typing what the row
        # shows ("1.235" for 1.23456) is an edit. Text that was not typed is the shown text.
        same = text == self.control.text or (text == self.shown and not self.isModified())
        if self.form or same or text == self.refused:
            if same and not self.form:
                self.refused = None
                self.body.clear_error(self.control.key)
            return
        self.body.fieldCommitted.emit(self.control.key, text)

    def revert(self):
        """Escape: put the value back, and let go of any error."""
        self.refused = None
        self.setText(self.control.text if self.hasFocus() else self.shown)
        self.body.clear_error(self.control.key)
        if self.hasFocus():
            self.selectAll()
        self.sync()
        self.body.reverted.emit(self.control.key)

    def _typed(self, _text):
        if self.form and self.error:
            self.body.clear_error(self.control.key)

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        plain = not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if plain and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.form:
                self.body.addRequested.emit()
            else:
                self.commit()
            return
        if plain and key == Qt.Key.Key_Escape:
            if self.form:
                self.body.cancelRequested.emit()
            else:
                self.revert()
            return
        super().keyPressEvent(event)


class SelectBox(FieldBox):
    """A select, as the mockups draw one: a FieldBox with its chevron at the right (14 px, 9 px
    in, muted). Pressing it, or Space, Return or the arrows, opens a menu of the choices, the
    one made checked, or for choices in groups, their list (flexus.gui.qt.grouplist); choosing one
    says so at once (``chosen``). In a New form it says it too, for the form to fill the rest in
    from it."""

    def __init__(self, row, control, text, font, align=Qt.AlignmentFlag.AlignLeft):
        super().__init__(row.box, text, font, "text", row.look, align)
        self.body, self.control, self.called = row.body, control, row.line.label
        self.error = False
        self.menu = None
        # The flags first: a label with none takes no keyboard.
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        # Tab reaches it, a press does not by itself: the press (DocBody.press) commits the
        # field that holds text first, and takes the keyboard after.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleDescription(control.key)

    def open_menu(self):
        """Open the menu of choices below the box."""
        if self.menu is not None or not self.control.choices or not self.isEnabled():
            return
        if self.control.groups:
            menu = self.menu = GroupList(self.control.groups, self.control.chosen, self.called,
                                         self)
            menu.set_look(self.look)
            menu.chosen.connect(lambda read: self.body.fieldCommitted.emit(self.control.key, read))
            menu.closed.connect(self._closed)
            menu.open_under(self, self.parentWidget())
            self.update()
            return
        menu = self.menu = QMenu(self)
        menu.setMinimumWidth(self.width())
        for shown, read in self.control.choices:
            action = menu.addAction(shown)
            action.setCheckable(True)
            action.setChecked(shown == self.control.text)
            action.setData(read)
        menu.triggered.connect(lambda action: self.body.fieldCommitted.emit(
            self.control.key, action.data()))
        menu.aboutToHide.connect(self._closed)
        menu.popup(self.mapToGlobal(QPoint(0, self.height())))

    def _closed(self):
        menu, self.menu = self.menu, None
        if menu is not None:
            menu.deleteLater()
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.body.press(self, self.open_menu)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in OPENERS and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            self.open_menu()
        elif event.key() == Qt.Key.Key_Escape and self.body.form_mode:
            self.body.cancelRequested.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.body.reverted.emit(self.control.key)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):  # noqa: N802
        if self.control.mixed and not self.full:
            painter = QPainter(self)
            paint_bordered(painter, QRectF(self.rect()), self.look.px("r"),
                           self.look.color("field"), self.look.color("border"))
            painter.setPen(self.look.color("faint"))
            painter.setFont(self.font())
            painter.drawText(self.rect().adjusted(9, 0, -9, 0), int(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), MIXED)
            painter.end()
        else:
            super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.paint(painter, QRectF(self.width() - CHEVRON_AT - CHEVRON,
                                    (self.height() - CHEVRON) / 2, CHEVRON, CHEVRON), "chevD",
                    self.look.color("muted"))
        if self.menu is not None and self.control.groups:  # as the DesignPanels mockup draws it
            _ring(painter, self, "accentSoft")
            paint_bordered(painter, QRectF(self.rect()), self.look.px("r"), None,
                           self.look.color("accent"))
        elif self.error or self.hasFocus():
            _ring(painter, self, "warning" if self.error else "accent")
        painter.end()


class TickBox(QWidget):
    """A small check box with its caption, in the look's colours: its box the field colour
    ruled in the border, the accent with a check when ticked, and a dash when the several
    things selected disagree. A click or Space toggles it, and says so at once (``toggled``)."""

    toggled = Signal(bool)

    def __init__(self, row, control, caption, font):
        super().__init__(row.box)
        self.body, self.control, self.caption, self.look = row.body, control, caption, row.look
        self.checked, self.mixed = control.text == "1", control.mixed
        self.error = False
        self.setFont(font)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a press goes through DocBody.press
        self.setAccessibleName(caption)
        self.setAccessibleDescription(control.key)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def sizeHint(self):  # noqa: N802
        return QSize(round(TICK + TICK_GAP + text_width(self.font(), self.caption) + 0.49),
                     TICK_LINE)

    def toggle(self):
        self.checked, self.mixed = not (self.checked and not self.mixed), False
        self.update()
        self.toggled.emit(self.checked)
        self.body.fieldCommitted.emit(self.control.key, "1" if self.checked else "0")

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.body.press(self, self.toggle)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            self.toggle()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_box(painter, QRectF(0, (self.height() - TICK) / 2, TICK, TICK),
                        look.px("rSm"), "border")
        painter.setFont(self.font())
        painter.setPen(look.color("text" if self.isEnabled() else "faint"))
        painter.drawText(QRectF(TICK + TICK_GAP, 0, self.width() - TICK - TICK_GAP,
                                self.height()), int(Qt.AlignmentFlag.AlignLeft
                                                    | Qt.AlignmentFlag.AlignVCenter),
                         self.caption)
        painter.end()

    def _paint_box(self, painter, box, corners, border):
        """The box itself, its ``corners`` so many px round, ruled in the look's ``border``
        colour while it isn't ticked, and its ring."""
        look = self.look
        on = self.checked or self.mixed
        paint_bordered(painter, box, corners, look.color("accent" if on else "field"),
                       look.color("accent" if on else border))
        if self.mixed:
            painter.setPen(look.color("onAccent"))
            painter.drawLine(QPointF(box.left() + 4, box.center().y()),
                             QPointF(box.right() - 4, box.center().y()))
        elif self.checked:
            icons.paint(painter, box.adjusted(1, 1, -1, -1), "check", look.color("onAccent"))
        if self.error or self.hasFocus():
            paint_ring(painter, box, (corners,) * 4,
                       look.color("warning" if self.error else "accent"))


class WrappedTick(TickBox):
    """A check box whose caption wraps, as the LoadCases mockup draws Own weight: its box 2 px
    down the first line of 18 px, ruled in the faint colour, and the words 8 px after it."""

    def __init__(self, row, control, caption, font, width):
        super().__init__(row, control, caption, font)
        self.lines = wrapped(font, caption, max(1.0, width - TICK - 8))
        self.resize(max(0, round(width)), LINE * len(self.lines))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_box(painter, QRectF(0, 2, TICK, TICK), min(look.px("rSm"), 3), "faint")
        painter.setFont(self.font())
        painter.setPen(look.color("text" if self.isEnabled() else "faint"))
        for index, text in enumerate(self.lines):
            painter.drawText(QPointF(TICK + 8, look.baseline(index * LINE, LINE)), text)
        painter.end()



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


class CombinationLink(QAbstractButton):
    """The combination that a value of an envelope's is from, in the accent, underlined under the
    pointer: a click, or Space or Enter while it has the keyboard, asks for its results. A name
    with more than ``room`` px is shortened to end in an ellipsis, whole in its tip."""

    def __init__(self, parent, name, look, room):
        super().__init__(parent)
        self.look, self.full = look, name
        self.setFont(look.font("fsSm"))
        metrics = QFontMetricsF(self.font())
        self.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, room))
        if self.text() != name:
            self.setToolTip(name)
        self.setAccessibleName(name)
        self.setAccessibleDescription("Show its results")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.resize(math.ceil(text_width(self.font(), self.text())), UNDER)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        color = look.color("accent")
        painter.setFont(self.font())
        painter.setPen(color)
        rect = QRectF(self.rect())
        painter.drawText(QPointF(rect.width() - text_width(self.font(), self.text()),
                                 look.baseline(0, UNDER, "fsSm")), self.text())
        if self.underMouse():
            rule(painter, QRectF(0, rect.height() - 1, rect.width(), 1), color)
        if shows_ring(self):
            paint_ring(painter, rect, (look.px("rSm"),) * 4, color)


class WordsLink(QAbstractButton):
    """Words to click, in the accent and medium, in lines ``line`` px high that wrap in ``room``
    px: underlined under the pointer, and pressed by Space or Enter too. ``tip`` says more of what
    they do."""

    def __init__(self, parent, words, look, room, size="fsSm", line=NOTE_LINE, tip=""):
        super().__init__(parent)
        self.look, self.words, self.text_size, self.line = look, words, size, line
        self.setFont(look.font(size, 500))
        self.lines = wrapped(self.font(), words, max(1.0, room))
        self.setAccessibleName(words)
        self.setAccessibleDescription(tip)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.resize(math.ceil(max(text_width(self.font(), text) for text in self.lines)),
                    line * len(self.lines))

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        color = look.color("accent")
        painter.setFont(self.font())
        painter.setPen(color)
        for index, text in enumerate(self.lines):
            base = look.baseline(index * self.line, self.line, self.text_size)
            painter.drawText(QPointF(0, base), text)
            if self.underMouse():
                rule(painter, QRectF(0, base + 2, text_width(self.font(), text), 1), color)
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (look.px("rSm"),) * 4, color)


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


#: The loop before a note of results that are out of date: its size, and the gap after it.
NOTE_ICON, NOTE_GAP = 14, 6


class LoopMark(Themed, QWidget):
    """The loop, 14 px, in the warning colour: the mark of results that are out of date."""

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.paint(painter, QRectF(self.rect()), "loop", self.look.color("warning"))


class Mark(Themed, QWidget):
    """An icon beside a row's words, ``icon`` in the look's ``color``: a tick for what is ready, or
    the warning sign."""

    def __init__(self, parent, icon, color, look):
        super().__init__(parent)
        self.icon, self.color = icon, color
        self.set_look(look)
        self.resize(NOTE_ICON, NOTE_ICON)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.paint(painter, QRectF(self.rect()), self.icon, self.look.color(self.color))


class Rule(Themed, QWidget):
    """A 1 px rule across a panel, in the look's border colour."""

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        rule(painter, QRectF(self.rect()), self.look.color("border"))
        painter.end()


class Heading(GhostButton):
    """A section's title, which folds the section: checked while it shows. As the mockups
    draw Study settings (``toggle``), a chevron, 14 px, pointing down while the section shows
    and right while it is folded, then 6 px on, the title in the look's label font, all
    muted. Any other section's title is drawn as the mockups draw it, without a chevron,
    its ``qualifier`` after it ("Results at" λ = 0.90), and shows its chevron at its right
    while the pointer or the keyboard is on it, or while it is folded. One of a section that
    ``folds``, as the MemberDesign mockup draws them, has its chevron at its left, 3 px out, and
    its qualifier at the right, small. As the chrome's buttons, Tab reaches it, Space or Enter
    folds and unfolds, and it shows the keyboard's ring while the keyboard put it there."""

    def __init__(self, section, toggle, parent=None):
        title = sectioncalc.plain(section.title)
        called = title if title[:2].isupper() else title[:1].lower() + title[1:]
        super().__init__("chevD", f"Show or hide {called}", 30, 14, "rBtn", parent)
        self.section, self.toggle_style = section, toggle
        self.title = section.title
        self.setMinimumSize(0, 0)  # as wide as its title (sizeHint), not GhostButton's square
        self.setMaximumSize(16777215, 16777215)
        self.setCheckable(True)
        self.setChecked(True)
        self.setAccessibleName(f"{title} {section.qualifier}".strip())
        self.setAccessibleDescription("expanded")
        self.toggled.connect(lambda on: self.setAccessibleDescription(
            "expanded" if on else "folded"))

    def _label(self):
        """The font of the title and how it is written in it. Qt's small capitals would keep a
        digit at its full size, as in "EN 1990 factors": Look.painted_label doesn't."""
        look = self.look
        if re.search(r"\d", self.title):
            return look.painted_label(self.title)
        return look.label_font(600), look.label_text(self.title)

    def _title(self, painter, box):
        """Draw the title at the left of ``box``, midway down it: how wide it is. A symbol in it,
        "Resistance factors {φ}", keeps its case (Look.label_runs)."""
        if "{" not in self.title:
            font, title = self._label()
            painter.setFont(font)
            painter.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             title)
            return text_width(font, title)
        x, runs = box.left(), self.look.label_runs(self.title)
        metrics = QFontMetricsF(runs[0][1])
        base = box.center().y() - metrics.height() / 2 + metrics.ascent()
        for text, font, drop in runs:
            painter.setFont(font)
            painter.drawText(QPointF(x, base + drop), text)
            x += text_width(font, text)
        return x - box.left()

    def sizeHint(self):  # noqa: N802
        width = (runs_width(self.look.label_runs(self.title)) if "{" in self.title else
                 text_width(*self._label()))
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
        painter.setPen(muted)
        chevron = "chevD" if self.isChecked() else "chevR"
        if self.toggle_style:
            icons.paint(painter, QRectF(0, rect.center().y() - 7, 14, 14), chevron, muted)
            self._title(painter, rect.adjusted(20, 0, 0, 0))
            return
        left = round(look.px("padX"))
        if self.section.folds:
            icons.paint(painter, QRectF(left - 3, rect.center().y() - 7, 14, 14), chevron, muted)
            self._title(painter, rect.adjusted(left - 3 + 20, 0, 0, 0))
            if self.section.qualifier:
                small = look.font("fsSm")
                painter.setFont(small)
                painter.drawText(
                    QPointF(rect.width() - left - text_width(small, self.section.qualifier),
                            look.baseline(0, rect.height(), "fsSm")), self.section.qualifier)
            return
        x = left + self._title(painter, QRectF(left, 0, rect.width() - left, rect.height())) + 6
        if self.section.qualifier:
            if not self.section.at:
                painter.setPen(look.color("faint"))
                painter.drawText(QRectF(x, 0, 20, rect.height()),
                                 Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                 "·")
                x += text_width(painter.font(), "·") + 6
            painter.setFont(look.font(11.5, 500, "mono"))
            painter.setPen(muted)
            painter.drawText(QRectF(x, 0, rect.width() - x, rect.height()),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             self.section.qualifier)
        if self._hovered() or self.hasFocus() or not self.isChecked():
            icons.paint(painter, QRectF(rect.width() - left - 14, rect.center().y() - 7, 14, 14),
                        chevron, muted)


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
        paint_bordered(painter, rect, look.px("rBtn"), fill, look.color("border"))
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

    def __init__(self, body, line, layout="stack"):
        self.body, self.line, self.layout = body, line, layout
        self.look = body.look
        self.box = QWidget(body)
        self.box.setAccessibleName(self.name())
        self.cells = []
        self.error = ""  # why the edit of one of its fields was refused, under the row
        self._error_cells = []
        self._error_placed = None  # (error, inner, look, height) of the lines under the row
        self._placed = None  # (inner, look) the cells are laid out for

    def name(self):
        """What a screen reader says of the row: "N: −412.6 kN", "Position: 0, 0, 3 m"."""
        line = self.line
        if line.kind == "section":
            return f"Section {line.label}"
        if line.kind in ("pairs", "strength"):
            return ", ".join(f"{sectioncalc.plain(label)} {value} {line.unit}".rstrip()
                             for label, value in zip(line.data, line.values, strict=True))
        if line.kind in ("part", "doubt", "action", "foot", "note"):
            return sectioncalc.plain(", ".join(filter(None, (
                line.label, *line.values, line.note if line.kind == "part" else ""))))
        if line.kind == "length":
            names = (sectioncalc.plain(line.label), sectioncalc.plain(line.data or ""))
            values = (f"{line.values[0]} {line.unit}", *line.values[1:])
            return ", ".join(f"{name} {value}{STATE_SAYS.get(state, '')}" for name, value, state
                             in zip(names, values, line.states, strict=False))
        if line.kind == "need":
            return f"{line.label}: {line.values[0]}" + ("" if line.strong else ", to look at")
        if line.kind == "band" and not line.label:
            thickness, *strengths = line.values
            return f"up to {thickness} {line.data}: {', '.join(strengths)} {line.unit}"
        if line.kind == "extremes":
            words = [f"{word.lower()} " for word in inspector.COLUMNS]
            value = ", ".join(
                f"{word}{value} {line.unit}".rstrip() + (f" in {link[0]}" if link else "")
                for word, value, link in zip(words if len(line.values) > 1 else [""], line.values,
                                             line.links, strict=True) if value != inspector.NONE)
            return f"{line.label}: {value}" + (f", {line.note}" if line.note else "")
        value = ", ".join(line.values)
        unit = f" {line.unit}" if line.unit else ""
        note = f", {line.note}" if line.note else ""
        return (f"{line.label}: " if line.label else "") + f"{value}{unit}{note}"

    def clear(self):
        for cell in self.cells + self._error_cells:
            cell.setParent(None)
            cell.deleteLater()
        for key, widget in list(self.body.fields.items()):
            if widget in self.cells:
                del self.body.fields[key]
        self.cells, self._error_cells, self._error_placed = [], [], None

    def _cell(self, text, font, color, rect, align=Qt.AlignmentFlag.AlignLeft, *, box=False,
              sub=False, runs=None):
        cls = FieldBox if box else Text
        cell = cls(self.box, text, font, color, self.look, align, sub, runs)
        x, y, w, h = rect
        cell.setGeometry(round(x), round(y), max(0, round(x + w) - round(x)), round(h))
        if box:
            cell.setContentsMargins(9, 0, 9, 0)
            cell.fitted(w - 18)
        else:
            cell.fitted(w)
        cell.show()
        self.cells.append(cell)
        return cell

    def _control(self, index):
        controls = self.line.controls
        return controls[index] if index < len(controls) else None

    def _marked(self, text, color, left, height, size="fs", weight=400, top=0.0, right=False):
        """A cell for ``text``, whose subscripts are in braces, from ``left``, or if ``right``, up
        to it, midway down ``height`` px from ``top``: how wide it is."""
        runs = marked(self.look, text, size, weight)
        width = runs_width(runs)
        self._cell(sectioncalc.plain(text), runs[0][1], color,
                   (left - width if right else left, top - TAIL, width + 1, height + 2 * TAIL),
                   runs=runs if len(runs) > 1 else None)
        return width

    def _field(self, index, text, font, rect, align=Qt.AlignmentFlag.AlignLeft, pad=BOX_PAD):
        """A box of the row: an editor if its Line has a control for it, else a FieldBox."""
        control = self._control(index)
        x, y, w, h = rect
        if control is None:
            states = self.line.states
            state = states[index] if index < len(states) else ""
            cell = self._cell(text, font, STATE_INK.get(state, "text"), rect, align, box=True)
            cell.state = state
            if pad != BOX_PAD:
                cell.setContentsMargins(pad, 0, pad, 0)
                cell.fitted(w - 2 * pad)
            return cell
        if control.kind == "choice":
            cell = SelectBox(self, control, text, font, align)
            cell.setContentsMargins(9, 0, 9, 0)
            cell.fitted(w - 9 - CHEVRON_AT - CHEVRON - 5)
        else:
            cell = FieldEdit(self, control, text, font, align, self.body.form_mode, pad)
        cell.setGeometry(round(x), round(y), max(0, round(x + w) - round(x)), round(h))
        cell.show()
        self.cells.append(cell)
        self.body.fields[control.key] = cell
        return cell

    def place(self, x, y, inner):
        """Lay the row out at (x, y) in ``inner`` px: its height."""
        if self._placed is None or self._placed[:2] != (inner, self.look):
            kept = self._typed_state()
            self.clear()
            height = getattr(self, f"_{self.line.kind}")(inner)
            self._placed = (inner, self.look, height)
            self._restore(kept)
        height = self._placed[2] + self._place_error(inner, self._placed[2])
        # The tail of a strength's subscript, f_y, reaches under its line.
        tail = TAIL if self.line.kind == "strength" else 0
        self.box.setGeometry(x, y, inner, height + tail)
        self.box.show()
        return height

    def _typed_state(self):
        """What the row's number boxes hold that the project doesn't (typed text, a refused
        value's flag, the keyboard), by key, to carry over a layout of the row afresh, as when
        a scrollbar appears and the width changes."""
        focus = QApplication.focusWidget()
        return {c.control.key: (c.text(), c.error, c.refused, c.kept, c is focus)
                for c in self.cells if isinstance(c, FieldEdit) and not c.form}

    def _restore(self, kept):
        for cell in self.cells:
            state = kept.get(getattr(getattr(cell, "control", None), "key", None))
            if state is None or not isinstance(cell, FieldEdit):
                continue
            text, error, refused, hold, focused = state
            cell.kept = True  # the keyboard coming in does not reload the value
            if focused:
                cell.setFocus(Qt.FocusReason.OtherFocusReason)
            cell.kept = hold
            if text != cell.text():
                cell.setText(text)
            cell.refused = refused
            if error:
                cell.error = True

    def _place_error(self, inner, top):
        """The reason an edit was refused, if there is one, under the row, 4 px down: small
        lines in the look's warning colour, which wrap. Their height. They are laid again
        without the row's own cells, so a field keeps what was typed in it."""
        look = self.look
        if self._error_placed is not None and self._error_placed[:3] == (self.error, inner,
                                                                         look):
            return self._error_placed[3]
        for cell in self._error_cells:
            cell.setParent(None)
            cell.deleteLater()
        self._error_cells = []
        height = 0
        if self.error:
            x, font = self._value_x(inner), look.font("fsSm")
            lines = wrapped(font, self.error, max(1.0, inner - x))
            for index, text in enumerate(lines):
                cell = Text(self.box, text, font, "warning", look)
                cell.setGeometry(round(x), top + 4 + index * 16, round(inner - x), 16)
                cell.fitted(inner - x)
                cell.show()
                self._error_cells.append(cell)
            height = 4 + 16 * len(lines)
        self._error_placed = (self.error, inner, look, height)
        return height

    # -- the stack of the DEFINITION: a label, then what it holds, a control's height high --
    def _label_cell(self, inner, height, line_height=None):
        look = self.look
        first = FIRST_COLUMN * inner - 8
        return self._cell(self.line.label, look.font("fs"), "muted",
                          (0, 0, first, line_height or height))

    def _value_x(self, inner):
        """Where a value starts beside its label, and what is said of one that was refused, but
        for the rows whose boxes are all across them."""
        wide = self.line.kind in ("length", "short", "above", "band")
        return 0 if wide else FIRST_COLUMN * inner

    def _box(self, inner):
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        self._label_cell(inner, height)
        x = self._value_x(inner)
        self._field(0, line.values[0], look.font("fs"), (x, 0, inner - x, height))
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
            self._field(index, value, font, (x + index * (each + gap), 0, each, height),
                        Qt.AlignmentFlag.AlignRight)
        if tail:  # last, as a screen reader reads it: the label, the boxes, then the unit
            self._cell(tail[0], tail[1], "muted", tail[2])
        return height

    def _chip(self, inner):
        """A row of Run info: 26 px high like a Results row, its chip at the values' column (9 px
        in, as the mockups' tables pad it) and what ``note`` says, small and muted, 8 px after."""
        look, line = self.look, self.line
        self._label_cell(inner, RESULT_ROW)
        chip = Chip(self.box, line.values[0], look)
        x = round(self._value_x(inner) + 9)
        chip.move(x, (RESULT_ROW - CHIP) // 2)
        chip.show()
        self.cells.append(chip)
        if line.note:
            font = look.font("fsSm")
            at = x + chip.width() + 8
            self._cell(line.note, font, "muted", (at, 0, max(0.0, inner - at), RESULT_ROW))
        return RESULT_ROW

    def _plain(self, inner, names=None):
        look, line = self.look, self.line
        # A table's rows (Run info) are 26 px high as a Results row is, and a form's as high as a
        # control, their values in line with the text of one, but for those that the S2 mockups
        # draw lower and in line with its edge.
        control = (RESULT_ROW if self.layout == "table" else
                   LOW_ROW if line.low else round(look.px("ctrlH")))
        x = self._value_x(inner) + (0 if line.low else 9)
        font = look.font("fs", 400, "mono" if line.mono else "ui")
        value = f"{line.values[0]} {line.unit}" if line.unit else line.values[0]
        lines, names = wrapped(font, value, inner - x), names or [line.label]
        if len(lines) == len(names) == 1 and not line.note:
            self._label_cell(inner, control)
            self._cell(lines[0], font, "text", (x, 0, inner - x, control))
            return control
        for index, text in enumerate(names):
            self._cell(text, look.font("fs"), "muted",
                       (0, index * LINE, FIRST_COLUMN * inner - 8, LINE))
        for index, text in enumerate(lines):
            self._cell(text, font, "text", (x, index * LINE, inner - x, LINE))
        top = len(lines) * LINE
        if line.note:
            self._cell(line.note, look.font("fsSm"), "muted", (x, top, inner - x, 16))
            top += 16
        return max(control, top, len(names) * LINE)

    def _case(self, inner):
        """A plain row named by a load case: a name a person typed, which wraps."""
        return self._plain(inner, wrapped(self.look.font("fs"), self.line.label,
                                          FIRST_COLUMN * inner - 8))

    def _ticks(self, inner):
        """A row of tick boxes after its label, side by side, as many to a line as fit; one
        line of them as high as a box, more lines of 22 px."""
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        x = self._value_x(inner)
        font = look.font("fs")
        ticks = [TickBox(self, self._control(i) or editing.Control(f"?.{i}"), caption,
                         font) for i, caption in enumerate(line.values)]
        widths = [tick.sizeHint().width() for tick in ticks]
        gap = 12
        each = max(widths) + gap
        columns = max(1, min(len(ticks), int((inner - x + gap) // each)))
        rows = -(-len(ticks) // columns)
        lines_high = rows * TICK_LINE
        total = max(height, lines_high)
        top = (total - lines_high) // 2
        self._label_cell(inner, total if rows == 1 else TICK_LINE)
        for index, tick in enumerate(ticks):
            r, c = divmod(index, columns)
            tick.setGeometry(round(x + c * each), top + r * TICK_LINE, widths[index], TICK_LINE)
            tick.show()
            self.cells.append(tick)
            self.body.fields[tick.control.key] = tick
        return total

    def _tick(self, inner):
        """A tick box whose words wrap, 4 px down from the row above, and its label beside the
        first line."""
        look, x = self.look, self._value_x(inner)
        tick = WrappedTick(self, self._control(0), self.line.values[0], look.font("fs"), inner - x)
        tick.move(round(x), 4)
        tick.show()
        self._cell(self.line.label, look.font("fs"), "muted", (0, 4, x - 8, LINE))
        self.cells.append(tick)
        self.body.fields[tick.control.key] = tick
        return 4 + tick.height()

    def _pairs(self, inner):
        """Boxes in a row, each after its own label, as wide together as each other."""
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        names, numbers = look.font("fs"), look.font("fs", 400, "mono")
        count = len(line.values)
        each = (inner - PAIRS_GAP * (count - 1)) / count
        for index, (label, value) in enumerate(zip(line.data, line.values, strict=True)):
            x = index * (each + PAIRS_GAP)
            if "{" in label:  # a partial factor's
                left = x + self._marked(label, "muted", x, height) + FACTOR_GAP
                width = x + each - left
                self._field(index, value, numbers, (left, 0, width, height),
                            Qt.AlignmentFlag.AlignRight,
                            fitting_pad(numbers, value, width, FACTOR_PAD))
                continue
            match = SUBSCRIPT.match(label)
            width = sum(text_width(font, text) for text, font, _ in subscripted(names, match))
            self._cell(label, names, "muted", (x, 0, width, height), sub=True)
            x, width = x + width + PAIR_GAP, each - width - PAIR_GAP
            self._field(index, value, numbers, (x, 0, width, height), Qt.AlignmentFlag.AlignRight)
        return height

    def _factor(self, inner):
        """The factor of a load case: its name, which wraps, and its letter in the font of the
        numbers, then a box for the factor."""
        look, line = self.look, self.line
        names, numbers = look.font("fs"), look.font("fs", 400, "mono")
        width, box = min(CASE_NAME, inner - 8 - FACTOR), round(look.px("ctrlH"))
        *above, last = wrapped(names, line.label, width)
        if text_width(names, f"{last} ") + text_width(numbers, line.data) > width:
            above, last = [*above, last], ""  # the letter goes to a line of its own
        height = max(box, LINE * (len(above) + 1))
        top = (height - LINE * (len(above) + 1)) / 2
        for index, text in enumerate(above):
            self._cell(text, names, "muted", (0, top + index * LINE, width, LINE))
        last = f"{last} " if last else ""
        self._cell(last + line.data, names, "muted", (0, top + len(above) * LINE, width, LINE),
                   runs=[(last, names, 0.0), (line.data, numbers, 0.0)])
        self._field(0, line.values[0], numbers, (width + 8, (height - box) / 2, FACTOR, box),
                    Qt.AlignmentFlag.AlignRight)
        return height

    def _study(self, inner):
        """The button that adds a study of a combination, 12 px under the row above."""
        cid, on = self.line.data
        button = DialogButton(self.line.values[0], "secondary", self.box)
        button.set_look(self.look)
        hint = button.sizeHint()  # its border is outside its padding here
        button.setGeometry(0, 12, min(hint.width() + 2, inner), hint.height())
        button.setEnabled(on)
        button.clicked.connect(lambda _checked=False: self.body.studyRequested.emit(cid))
        button.show()
        self.cells.append(button)
        return 12 + hint.height()

    def _buttons(self, inner):
        """The New form's Add, in the accent, and Cancel, plain, side by side."""
        look = self.look
        height = round(look.px("ctrlH"))
        left = 0
        for text, role, signal in (("Add", "primary", self.body.addRequested),
                                   ("Cancel", "link", self.body.cancelRequested)):
            button = DialogButton(text, role, self.box)
            button.set_look(look)
            width = button.sizeHint().width()
            button.clicked.connect(lambda _checked=False, signal=signal: signal.emit())
            button.show()
            # After it is shown: the stylesheet's least width (64 px and padding) is cleared
            # only as it is polished, then it is the size it hints, as the Settings OK is.
            button.setGeometry(left, 0, width, height)
            self.cells.append(button)
            left += width + 8
        return height + 4

    # -- the tables: results, settings, notes --
    def _wide(self, inner):
        """A row of the Results table whose name has 44 % of the width, as the SolidStress
        mockup's Max compression."""
        return self._result(inner, WIDE_COLUMN, WIDE_END)

    def _result(self, inner, names_share=FIRST_COLUMN, values_end=VALUES_END):
        """A row of the Results table: 26 px high, its name muted in the first 32 % of the
        width, its value in the mono font right-aligned in the next 25 %, and its unit, small
        and muted, 8 px past that. What is too long for its column wraps to lines of 18 px,
        and the row grows to hold them (the mockups' tables wrap too)."""
        look, line = self.look, self.line
        indent = INDENT if line.indent else 0
        first, end = names_share * inner, values_end * inner
        value_font = look.font("fs", 600 if line.strong else 400, "mono")
        # The value keeps its whole number: the name column gives up room for it first, to
        # NAME_MIN; only when that is not enough is the number shortened (by _cell).
        need = text_width(value_font, line.values[0]) + 1
        if end - first < need:
            first = max(min(first, NAME_MIN + indent), end - need)
        name_font, unit_font = look.font("fs"), look.font("fsSm")
        unit = " · ".join(part for part in (line.unit, line.note) if part)
        names = wrapped(name_font, line.label, first - indent)
        units_ = wrapped(unit_font, unit, max(1.0, inner - end - 8)) if unit else []
        lines = max(len(names), len(units_), 1)
        if lines == 1:
            height, top, each = RESULT_ROW, 0, RESULT_ROW
        else:
            height, top, each = 8 + LINE * lines, 4, LINE
        for index, text in enumerate(names):  # a wrapped name keeps its subscript
            self._cell(text, name_font, "muted",
                       (indent, top + index * LINE, first - indent, each if lines == 1 else LINE),
                       sub=index == 0)
        self._cell(line.values[0], value_font, "muted" if line.muted else "text",
                   (first, top, end - first, each), Qt.AlignmentFlag.AlignRight)
        for index, text in enumerate(units_):
            self._cell(text, unit_font, "muted",
                       (end + 8, top + index * LINE, max(0.0, inner - end - 8), each))
        return height

    def _columns(self, inner):
        """The heads of an envelope's columns, in the label font against their right: their
        baseline 8 px over the rows, on a line that the mockup's Chrome makes 24 px high, or 22
        with Drafting's larger label."""
        look = self.look
        height = 22 if look.px("lblSize") > 12 else 24
        for name, end in zip(self.line.values, COLUMN_ENDS, strict=True):
            self._on(height - 8, look.label_text(name), look.label_font(600), "muted",
                     (end - COLUMN) * inner, COLUMN * inner, Qt.AlignmentFlag.AlignRight)
        return height

    def _on(self, baseline, text, font, color, left, width, align=Qt.AlignmentFlag.AlignLeft,
            sub=False):
        """A cell for ``text``, whose baseline is ``baseline`` px down the row."""
        metrics = QFontMetrics(font)
        high = metrics.height() + max(metrics.leading(), 0)  # which a label centres
        self._cell(text, font, color, (left, baseline - metrics.ascent() - TAIL, width,
                                       high + 2 * TAIL), align, sub=sub)

    def _extremes(self, inner):
        """A row of an envelope's results, 38 px high, as the Envelope mockup's: the name, muted,
        on a line of 18 px over its unit, small; and against the right of each column its value,
        in the mono font, over its combination, small, a link. A row of one value gives its name
        the other column's room too, and what is too long for that wraps."""
        look, line = self.look, self.line
        ends = COLUMN_ENDS[-len(line.values):]
        indent = INDENT if line.indent else 0
        first = (ends[0] - COLUMN) * inner - indent
        name_font, small = look.font("fs"), look.font("fsSm")
        unit = " · ".join(part for part in (line.unit, line.note) if part)
        top = AROUND
        for index, text in enumerate(wrapped(name_font, line.label, first)):
            self._on(look.baseline(top, LINE), text, name_font, "muted", indent, first,
                     sub=index == 0)
            top += LINE
        for text in wrapped(small, unit, first) if unit else ():
            self._on(look.baseline(top, UNDER, "fsSm"), text, small, "muted", indent, first)
            top += UNDER
        for value, link, end in zip(line.values, line.links, ends, strict=True):
            room = COLUMN * inner - COLUMN_PAD
            self._extreme(value, link, end * inner - room, room)
        return max(top, AROUND + LINE + UNDER) + AROUND

    def _extreme(self, value, link, left, room):
        """One value of the row, ``room`` px wide from ``left``, over the ``link`` to its
        combination; or what stands for a value there is none of, muted."""
        look, line = self.look, self.line
        right = Qt.AlignmentFlag.AlignRight
        if link is None:
            self._on(look.baseline(AROUND, LINE), value, look.font("fs"), "muted", left, room,
                     right)
            return
        font = look.font("fs", 600 if line.strong else 400, "mono")
        self._on(look.baseline(AROUND, LINE, "fs", "mono"), value, font,
                 "muted" if line.muted else "text", left, room, right)
        name, place = link
        word = CombinationLink(self.box, name, look, room)
        word.move(round(left + room) - word.width(), AROUND + LINE)
        word.clicked.connect(lambda _checked=False: self.body.combinationRequested.emit(place))
        word.show()
        self.cells.append(word)

    def _hint(self, inner):
        """What the links of an envelope's table do: small and muted, 6 px under it."""
        font = self.look.font("fsSm")
        lines = wrapped(font, self.line.values[0], inner)
        for index, text in enumerate(lines):
            self._cell(text, font, "muted", (0, 6 + index * 16, inner, 16))
        return 6 + 16 * len(lines)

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

    def _summary(self, inner):
        """A folded section's line, as the Multibody mockup sets Study settings': its numbers
        in the mono font, the words and units in the UI font, wrapping at its spaces."""
        look = self.look
        words, numbers = look.font("fsSm"), look.font("fsSm", 400, "mono")
        lines = lines_of_runs(self.line.values[0], words, numbers, inner)
        for index, (text, runs) in enumerate(lines):
            self._cell(text, words, "muted", (0, index * LINE, inner, LINE), runs=runs)
        return LINE * len(lines)

    def _stale(self, inner):
        """The note over out of date results: the loop, in the warning colour, 14 px, and 6 px on
        the words, muted and small, on a 16 px line with 4 px under it."""
        look = self.look
        mark = LoopMark(self.box)
        mark.set_look(look)
        mark.setGeometry(0, 1, NOTE_ICON, NOTE_ICON)
        mark.show()
        self.cells.append(mark)
        font = look.font("fsSm")
        x = NOTE_ICON + NOTE_GAP
        self._cell(self.line.values[0], font, "muted", (x, 0, max(inner - x, 0), LINE))
        return LINE + 4

    def _section(self, inner):
        """The SECTION block, as the Solid board draws it: the drawing, 90 by 120 px, with
        the name and the rows beside it, centred on it; then Edit section…, 12 px under."""
        look, line = self.look, self.line
        block = SectionBlock(self.box, line, look)
        height = block.height_for()
        block.setGeometry(0, 0, inner, height)
        block.show()
        self.cells.append(block)
        button = DialogButton("Edit section…", "secondary", self.box)
        button.setAccessibleName("Edit section…")
        button.set_look(look)
        hint = button.sizeHint()
        button.setGeometry(0, height + 12, min(hint.width(), inner), hint.height())
        button.setEnabled(line.data[1])
        button.clicked.connect(lambda _c=False: self.body.sectionRequested.emit(line.label))
        button.show()
        self.cells.append(button)
        return height + 12 + hint.height()

    # -- the design data, as the S2 mockups draw it --
    def _part(self, inner):
        """The heading of a part of DESIGN: its name, heavy, and what is said of it after a dot,
        muted."""
        look, line = self.look, self.line
        font = look.font("fs", 600)
        width = text_width(font, line.label)
        self._cell(line.label, font, "text", (0, 0, min(inner, width + 1), LINE))
        if line.note:
            self._cell(f" · {line.note}", look.font("fs"), "muted",
                       (width, 0, max(0.0, inner - width), LINE))
        return LINE

    def _length(self, inner):
        """A length for buckling in its box, and its unit; and at the right, the factor that goes
        with it."""
        look, line = self.look, self.line
        height, right = round(look.px("ctrlH")), Qt.AlignmentFlag.AlignRight
        numbers, small = look.font("fs", 400, "mono"), look.font("fsSm")
        unit = max(LENGTH_UNIT, text_width(small, line.unit) + 1)
        name = runs_width(marked(look, line.data)) if line.data else 0.0
        x = LENGTH_LABEL + LENGTH_GAP
        others = x + 2 * LENGTH_GAP + unit + (name + LENGTH_GAP + FACTOR_BOX if line.data else 0)
        box = max(LENGTH_LABEL, min(LENGTH_BOX, inner - others))
        self._marked(line.label, "muted", 0, height)
        self._field(0, line.values[0], numbers, (x, 0, box, height), right,
                    fitting_pad(numbers, line.values[0], box))
        self._cell(line.unit, small, "muted", (x + box + LENGTH_GAP, 0, unit, height))
        if line.data:
            left = inner - FACTOR_BOX
            self._marked(line.data, "muted", left - LENGTH_GAP, height, right=True)
            self._field(1, line.values[1], numbers, (left, 0, FACTOR_BOX, height), right,
                        fitting_pad(numbers, line.values[1], FACTOR_BOX))
        return height

    def _short(self, inner):
        """A label with a select beside it, nearer than in the DEFINITION."""
        look, line = self.look, self.line
        height = round(look.px("ctrlH"))
        self._cell(line.label, look.font("fs"), "muted", (0, 0, SHORT_LABEL, height))
        x = SHORT_LABEL + LENGTH_GAP
        self._field(0, line.values[0], look.font("fs"), (x, 0, inner - x, height))
        return height

    def _above(self, inner):
        """A select as wide as the section, 4 px under its label, if it has one."""
        look, line = self.look, self.line
        height, top = round(look.px("ctrlH")), 0
        if line.label:
            self._cell(line.label, look.font("fs"), "muted", (0, 0, inner, NOTE_LINE))
            top = NOTE_LINE + 4
        self._field(0, line.values[0], look.font("fs"), (0, top, inner, height))
        return top + height

    def _doubt(self, inner):
        """A paragraph after the warning sign, small, in the colour of the text."""
        self._mark("warn", "warning", 1)
        return self._paragraph(inner, "fsSm", "text", NOTE_LINE, NOTE_ICON + NOTE_GAP)

    def _mark(self, icon, color, top):
        mark = Mark(self.box, icon, color, self.look)
        mark.move(0, round(top))
        mark.show()
        self.cells.append(mark)

    def _link(self, words, does, left, top, room, *size, tip=""):
        """Words to click at (``left``, ``top``), which do what the Action ``does`` says."""
        link = WordsLink(self.box, words, self.look, room, *size, tip=tip)
        link.move(round(left), round(top))
        link.clicked.connect(lambda _checked=False: self.body.act(does))
        link.show()
        self.cells.append(link)
        return link.height()

    def _action(self, inner):
        line = self.line
        return self._link(line.values[0], line.data, 0, 0, inner, tip=line.note)

    def _strength(self, inner):
        """Values on one line, each after its label and before its unit: f_y 355 MPa. Each starts
        where a browser sets it, whose letters aren't a whole px wide each as Qt's are (advance),
        so that the last stands where the mockup has it."""
        look, line, x = self.look, self.line, 0.0
        size = look.px("fs")
        space = advance(look, " ", size, 400)
        for label, value in zip(line.data, line.values, strict=True):
            self._marked(label, "muted", x, LINE)
            x += space + sum(advance(look, piece, size * (SUBSCRIPT_SIZE if below else 1), 400)
                             for piece, below in sectioncalc.runs(label))
            for text, token, role, color in ((value, "fs", "mono", "text"),
                                             (line.unit, "fsSm", "ui", "muted")):
                font = look.font(token, 400, role)
                self._cell(text, font, color, (x, 0, text_width(font, text) + 1, LINE))
                x += advance(look, text, look.px(token), 400, role) + space
            x += STRENGTHS_GAP - space
        return LINE

    def _band_columns(self, inner):
        """Where the boxes of a typed strength's row start and how wide they are: those of the
        thickness, of fy and of fu; and how wide their units are."""
        small, rest = self.look.font("fsSm"), inner * (1 - BAND_FIRST) - 2 * BAND_GAP
        unit = text_width(small, units.unit("stress")) + 1
        dim = text_width(small, units.unit("dim")) + 1
        each = rest / 2
        boxes = [(0.0, BAND_FIRST * inner - BAND_UNIT - dim)]
        boxes += [(inner * BAND_FIRST + BAND_GAP + place * (each + BAND_GAP),
                   each - BAND_UNIT - unit) for place in (0, 1)]
        return boxes, dim, unit

    def _heads(self, inner):
        """The heads of the strengths' columns, in the label font but in their own case, 4 px over
        the rows: the thickness at the left, the others against the right of theirs, or of the
        boxes that they are typed in."""
        first, *others = self.line.values
        ends = [end * inner for end in BAND_ENDS]
        if self.line.data:  # typed
            ends = [left + width for left, width in self._band_columns(inner)[0][1:]]
        self._marked(first, "muted", 0, HEADS_ROW - 4, "lblSize", 600)
        for text, end in zip(others, ends, strict=True):
            self._marked(text, "muted", end, HEADS_ROW - 4, "lblSize", 600, right=True)
        return HEADS_ROW

    def _band(self, inner):
        """The strengths of the parts of some thickness: a row of a table, or, typed, of boxes."""
        look, line = self.look, self.line
        numbers, small = look.font("fs", 400, "mono"), look.font("fsSm")
        right = Qt.AlignmentFlag.AlignRight
        if not line.controls:
            space = text_width(look.font("fs"), " ")
            unit = text_width(small, line.unit)
            self._cell(line.label, look.font("fs"), "text",
                       (0, 0, BAND_ENDS[0] * inner / 2 + BAND_GAP, BAND_ROW))
            for value, end in zip(line.values, BAND_ENDS, strict=True):
                left = end * inner - unit
                self._cell(line.unit, small, "muted", (left, 0, unit + 1, BAND_ROW))
                width = text_width(numbers, value)
                self._cell(value, numbers, "text", (left - space - width, 0, width + 1, BAND_ROW),
                           right)
            return BAND_ROW
        height = round(look.px("ctrlH"))
        boxes, dim, unit = self._band_columns(inner)
        if line.label:  # any thickness
            self._cell(line.label, look.font("fs"), "text", (0, 0, BAND_FIRST * inner, height))
            boxes = boxes[1:]
        for index, (left, width) in enumerate(boxes):
            self._field(index, line.values[index], numbers, (left, 0, width, height), right,
                        fitting_pad(numbers, line.values[index], width))
            of, wide = (line.unit, unit) if index or line.label else (line.data, dim)
            self._cell(of, small, "muted", (left + width + BAND_UNIT, 0, wide, height))
        return height

    def _fixed(self, inner):
        """A name, and at the right its value in the mono font."""
        look, line = self.look, self.line
        numbers = look.font("fs", 400, "mono")
        width = text_width(numbers, line.values[0]) + 1
        self._cell(line.label, look.font("fs"), "muted", (0, 0, inner - width - 8, LOW_ROW))
        self._cell(line.values[0], numbers, "text", (inner - width, 0, width, LOW_ROW),
                   Qt.AlignmentFlag.AlignRight)
        return LOW_ROW

    def _need(self, inner):
        """Something that the checks need: a tick, or the warning sign, its name, and how much of
        it there is, or in place of that, words to click."""
        look, line = self.look, self.line
        left = NOTE_ICON + NEED_GAP
        at = left + NEED_LABEL + NEED_GAP
        font = look.font("fs", 500 if line.data else 400)
        lines = wrapped(font, line.values[0], inner - at)
        height = NEED_ROW + LINE * (len(lines) - 1)
        top = (height - LINE * len(lines)) / 2
        self._mark("check" if line.strong else "warn", "muted" if line.strong else "warning",
                   (height - NOTE_ICON) / 2)
        self._cell(line.label, look.font("fs"), "muted", (left, 0, NEED_LABEL, height))
        if line.data:
            self._link(line.values[0], line.data, at, top, inner - at, "fs", LINE, tip=line.note)
        else:
            for index, text in enumerate(lines):
                self._cell(text, font, "text", (at, top + index * LINE, inner - at, LINE))
        return height

    def _foot(self, inner):
        return self._note(inner)

    def _text(self, inner):
        return self._paragraph(inner, "fsSm", "muted", LINE)

    def _note(self, inner):
        return self._paragraph(inner, "fsSm", "muted", NOTE_LINE)

    def _words(self, inner):
        return self._paragraph(inner, "fs", "text", LINE)

    def _paragraph(self, inner, size, color, line_height, left=0):
        """The words of the row, from ``left``, wrapped; those with subscripts in braces, too."""
        look, words, room = self.look, self.line.values[0], inner - left
        font = look.font(size)
        lines = ([(sectioncalc.plain(line), marked(look, line, size)) for line in
                  sectiondraw.wrapped(look, words, room, size)] if "{" in words else
                 [(line, None) for line in wrapped(font, words, room)])
        for index, (text, runs) in enumerate(lines):
            self._cell(text, font, color, (left, index * line_height, room, line_height),
                       runs=runs)
        return line_height * len(lines)


class SectionBlock(Themed, QWidget):
    """A section's small drawing, its name and its rows (flexus.app.inspector's "section"
    line), painted as the Solid board draws them."""

    #: The drawing's width and height, the gap to the rows, a row's label and value widths,
    #: and the heights of the name's line and a row's.
    SIZE, HIGH, GAP, LABEL, VALUE, NAME, ROW = 90, 120, 16, 28, 56, 18, 22

    def __init__(self, parent, line, look):
        super().__init__(parent)
        self._look = look
        self.line = line
        self.drawing = sectiondrawing.thumbnail(line.data[0])
        self.setAccessibleName(line.label)
        self.setAccessibleDescription("; ".join(
            f"{sectioncalc.plain(label)} {value} {unit}" for label, value, unit in line.values)
            + (f"; {line.note}" if line.note else ""))

    @property
    def text_height(self):
        rows = len(self.line.values) + bool(self.line.note)
        return self.NAME + 4 + rows * self.ROW

    def height_for(self):
        return max(self.HIGH if self.drawing is not None else 0, self.text_height)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look, line = self.look, self.line
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 0
        if self.drawing is not None:
            painter.save()
            painter.translate(0, (self.height() - self.HIGH) / 2)
            sectiondraw.paint_drawing(painter, look, self.drawing)
            painter.restore()
            x = self.SIZE + self.GAP
        top = (self.height() - self.text_height) // 2
        font = look.font("fs", 600)
        painter.setFont(font)
        painter.setPen(look.color("text"))
        name = QFontMetricsF(font).elidedText(line.label, Qt.TextElideMode.ElideRight,
                                              self.width() - x)
        painter.drawText(QPointF(x, look.baseline(top, self.NAME)), name)
        y = top + self.NAME + 4
        for label, value, unit in line.values:
            base = look.baseline(y + 2, self.NAME)
            sectiondraw.draw_text(painter, look, x, base, label, color="muted")
            width = sectiondraw.text_width(look, value, "fs", 400, "mono")
            sectiondraw.draw_text(painter, look, x + self.LABEL + self.VALUE - width, base,
                                  value, role="mono")
            sectiondraw.draw_text(painter, look, x + self.LABEL + self.VALUE + 8, base, unit,
                                  "fsSm", color="muted")
            y += self.ROW
        if line.note:
            sectiondraw.draw_text(painter, look, x, look.baseline(y + 2, self.NAME),
                                  line.note, "fsSm", color="muted")


def number_runs(text, words, numbers):
    """``text``'s pieces as the runs (text, font, drop) of a Text: its numbers in the font
    ``numbers``, the rest in ``words``."""
    pieces = [(piece, index % 2 == 1) for index, piece in enumerate(NUMBER.split(text)) if piece]
    return [(piece, numbers if number else words, 0.0) for piece, number in pieces]


def lines_of_runs(text, words, numbers, width):
    """``text`` broken at its spaces into lines no wider than ``width`` px with its numbers
    set in the font ``numbers``: the runs of each line (number_runs) and its text."""
    def advance(line):
        return sum(QFontMetricsF(f).horizontalAdvance(t) for t, f, _ in
                   number_runs(line, words, numbers))
    lines = []
    for word in text.split(" "):
        if lines and advance(f"{lines[-1]} {word}") <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return [(line, number_runs(line, words, numbers)) for line in lines or [""]]


def gap_between(layout, above, below):
    """The room, in px, between two rows of a section (their Lines), by its ``layout``."""
    if layout == "parts":
        return 12 if below.kind in ("part", "foot") else 5
    if layout == "spaced":
        return 10
    if layout == "table":
        return 6 if below.kind == "foot" else 0
    if layout == "stack":
        if below.kind != "band":
            return 8
        return 4 if below.controls and above.kind == "band" else 0
    return 0


#: The room under a section's title, by its layout; and for one that folds, over its title and
#: under its rows, and that over and under its title while it is folded.
UNDER_TITLE = {"stack": 8, "block": 10, "spaced": 10, "parts": 12}
FOLDS_OPEN, FOLDS_CLOSED = 14, 12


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
        self.rows = [Row(body, line, section.layout) for line in section.lines]
        # What a folded section says in a line, as the mockups' folded Study settings does.
        self.summary = (Row(body, inspector.Line("summary", "", (section.summary,)))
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

    #: A field was committed: its key ("members.section") and what it says.
    fieldCommitted = Signal(str, str)
    #: The New form's Add was pressed (or Return in one of its fields), or Cancel (or Escape).
    addRequested = Signal()
    cancelRequested = Signal()
    #: Escape was pressed in a field of the key given, which put its value back.
    reverted = Signal(str)
    #: The SECTION block's Edit section… was pressed: the section's name.
    sectionRequested = Signal(str)
    #: Add a study of it was pressed: the combination's id.
    studyRequested = Signal(int)
    #: A combination of an envelope's results was clicked: its place in the envelope.
    combinationRequested = Signal(int)
    #: Words that do something were clicked: what, a flexus.app.doclines.Action.
    actionRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.picked = None  # the selection the doc is for
        self.built_for = None  # what was selected when the fields were made
        self.dropping = False  # the fields are being dropped: they commit nothing
        self.fields = {}  # the editors of the sections, by their control's key
        self.errors = {}  # key -> why an edit of the field was refused ("" for the form)
        # What the person folded and unfolded: (the kind of thing selected, the window's mode) ->
        # {a section's key: whether it is folded}
        self.folded = {}
        self.tile = IconTile(self)
        self.title = Text(self, "", self.look.font(16), "text", self.look)
        self.subtitle = Text(self, "", self.look.font("fsSm"), "muted", self.look)
        self.hint = QLabel("Click a node or member in the 3D view to see it here.", self)
        self.hint.setWordWrap(True)
        self.notice = QLabel("", self)  # what the New form's Add was refused for, over its fields
        self.notice.setWordWrap(True)
        self.notice.hide()
        self.edit = EditButton(self)
        self.sections = []
        self.anchor = None  # what Tab reaches first of the panel: the scroll area
        self._styled = None  # the look the parts were last built in
        self.setMinimumWidth(0)

    # -- what it shows --
    @property
    def form_mode(self):
        """Whether it shows a New form, whose fields commit nothing."""
        return self.doc is not None and self.doc.kind.startswith("new:")

    def show_doc(self, doc):
        """Show ``doc`` (flexus.app.inspector.Doc)."""
        self.doc = doc
        self.errors = {}
        self._rebuild()

    # -- committing what is typed
    def _focused(self):
        """The field that the keyboard is in, if it is one that commits what is typed, not a New
        form's."""
        focus = QApplication.focusWidget()
        if (not isinstance(focus, FieldEdit) or focus.form or not self.isAncestorOf(focus)
                or self.fields.get(focus.control.key) is not focus):
            return None
        return focus

    @property
    def typing(self):
        """Whether the keyboard's field holds what was typed in it, not committed yet."""
        focus = self._focused()
        return focus is not None and focus.isModified()

    def commit_focused(self, again_ok=False):
        """Commit what the keyboard's field holds, as Return does: whether that is done, or
        nothing was to do; False if it was refused, whose reason then shows in place. With
        ``again_ok``, a value that was refused already (its reason is showing) is let go."""
        focus = self._focused()
        if focus is None:
            return True
        key = focus.control.key
        before = key in self.errors
        focus.commit()
        return key not in self.errors or (again_ok and before)

    def press(self, widget, act):
        """A select or tick box was pressed: another field that holds text commits first,
        which rebuilds the fields. Then ``act`` is for the box as it was (if it is still
        there) or, after a moment, for the box of its key that took its place."""
        key = widget.control.key
        if not self.commit_focused():
            return  # refused: the field and its reason stay
        # A press takes the keyboard from a field before it gets here, which commits it
        # then: if that was refused, its reason is showing, and the field has the keyboard back.
        stale = next((k for k, why in self.errors.items() if why and k != key
                      and isinstance(self.fields.get(k), FieldEdit) and not self.form_mode), None)
        if stale is not None:
            self.fields[stale].setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if self.fields.get(key) is widget:
            widget.setFocus(Qt.FocusReason.MouseFocusReason)
            act()
        else:
            QTimer.singleShot(0, lambda: self._press_again(key, type(widget)))

    def act(self, does):
        """Words that do something (the Action ``does``) were clicked: what is typed in a field
        is committed first, and if that is refused, nothing is done."""
        if self.commit_focused():
            self.actionRequested.emit(does)

    def _press_again(self, key, kind):
        widget = self.fields.get(key)
        if isinstance(widget, kind):
            widget.setFocus(Qt.FocusReason.MouseFocusReason)
            (widget.open_menu if kind is SelectBox else widget.toggle)()

    # -- what went wrong
    def show_error(self, key, message):
        """Say ``message`` for the field ``key`` of what is shown, whose edit was refused: its
        box is outlined in the warning colour and the message shown under its row; for the
        key "" the message is shown over the form."""
        self.clear_error(key)
        self.errors[key] = message
        widget = self.fields.get(key)
        if widget is not None:
            widget.error = True
            widget.refused = widget.text().strip() if isinstance(widget, FieldEdit) else None
            widget.update()
        row = self._row_of(key)
        if row is not None:
            row.error = message
        self._lay_out()

    def clear_error(self, key=None):
        """Let go of the error of field ``key``, or of every one without it."""
        changed = False
        for gone in [key] if key is not None else list(self.errors):
            if self.errors.pop(gone, None) is None:
                continue
            changed = True
            widget = self.fields.get(gone)
            if widget is not None:
                widget.error = False
                widget.update()
            row = self._row_of(gone)
            if row is not None:
                row.error = ""
        if changed:
            self._lay_out()

    def _row_of(self, key):
        for view in self.sections:
            for row in view.rows:
                if any(control.key == key for control in row.line.controls):
                    return row
        return None

    def _rebuild(self):
        kept = self._focused_key()
        self.dropping = True  # the fields commit nothing, and the keyboard may bounce
        try:
            for view in self.sections:
                view.drop()
            self.sections = []
            self.built_for = self.picked
            self._styled = self.look
            doc = self.doc
            if doc is None:
                return
            self.tile.icon = doc.icon or "member"
            self.tile.update()
            self._style_head(doc)
            for section in doc.sections:
                view = SectionView(self, section)
                view.heading.setChecked(not self.is_folded(section.key))
                view.heading.toggled.connect(lambda on, key=section.key: self._fold(key, not on))
                self.sections.append(view)
            self.edit.raise_()
            self._lay_out()
        finally:
            self.dropping = False
        self._refocus(kept)

    def _focused_key(self):
        """What has the keyboard in the sections, if anything: the key of the heading, or ""
        for any other part of them (a cell); None when it is elsewhere."""
        focus = QApplication.focusWidget()
        if focus is None or focus is self.edit or not self.isAncestorOf(focus):
            return None
        control = getattr(focus, "control", None)
        if control is not None:  # a field: the keyboard goes to its successor of the same key
            return ("field", control.key)
        return next((v.key for v in self.sections if v.heading is focus), "")

    def _refocus(self, key):
        """Give the keyboard back, after the parts it was on were rebuilt: to the heading
        with ``key`` again, or if there is none, to the panel, rather than let it go to
        whatever Qt finds next, the ribbon."""
        if key is None:
            return
        if isinstance(key, tuple):
            widget = self.fields.get(key[1])
            if widget is not None:
                widget.setFocus(Qt.FocusReason.OtherFocusReason)
                return
            key = ""
        view = self.view(key) if key else None
        if view is not None:
            view.heading.take_keyboard()  # with its ring, as it had
        elif self.anchor is not None:
            self.anchor.setFocus(Qt.FocusReason.OtherFocusReason)

    def _order_tabs(self):
        """Tab goes through the headings top to bottom after the panel, and reaches Edit after
        Study settings' heading, where it stands."""
        previous = self.anchor
        if previous is None:
            return
        for view in self.sections:
            fields = [cell for row in view.rows for cell in row.cells
                      if hasattr(cell, "control")
                      or isinstance(cell, (DialogButton, CombinationLink, WordsLink))]
            for widget in (view.heading, *fields, self.edit if view.section.edit else None):
                if widget is not None:
                    QWidget.setTabOrder(previous, widget)
                    previous = widget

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
        self.notice.setFont(look.font("fsSm", 400))
        _tint(self.notice, "warning", look)
        self.title.setFont(look.font(16, 600, "head"))
        _tint(self.title, "text", look)
        self.subtitle.setFont(look.font("fsSm", 400))
        _tint(self.subtitle, "muted", look)

    def _fold(self, key, folded):
        self.folded.setdefault((self.doc.kind, self.doc.mode), {})[key] = folded
        self._lay_out()

    def is_folded(self, key):
        """Whether the section ``key`` is folded: as the person left it for this kind of thing, or
        else as the section starts."""
        if self.doc is None:
            return False
        starts = any(section.key == key and section.folded for section in self.doc.sections)
        return self.folded.get((self.doc.kind, self.doc.mode), {}).get(key, starts)

    def view(self, key):
        """The section with ``key``, or None."""
        return next((v for v in self.sections if v.key == key), None)

    # -- laying out --
    def restyle(self):
        if self._styled is not self.look:  # not again for a look the parts are built in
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
        message = self.errors.get("")
        self.notice.setVisible(bool(message))
        if message:
            self.notice.setText(message)
            height = self.notice.heightForWidth(inner)
            self.notice.setGeometry(pad, y, inner, height)
            y += height + 12
        self.edit.hide()
        for view in self.sections:
            y = self._lay_out_section(view, y, pad, width, inner)
        self.resize(width, y)
        self._order_tabs()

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
        heading, below = view.heading, 16
        if section.edit:  # Study settings: its toggle and Edit, in a row 30 px high
            y += 8
            edit = self.edit.sizeHint()
            self.edit.setGeometry(width - pad - edit.width(), y + 3, edit.width(), edit.height())
            self.edit.show()
            self.edit.raise_()
            toggle = min(heading.sizeHint().width(), max(0, inner - edit.width()))
            # its chevron stands under those of the sections that fold from the left
            heading.setGeometry(pad - (3 if section.folds else 0), y, toggle, 30)
            y += 30
        elif section.folds:
            below = FOLDS_CLOSED if folded else FOLDS_OPEN
            heading.setGeometry(0, y + below, width, 14)
            y += below + 14
        else:
            y += 16
            # 14 px, a px more where baseline-aligned text of two sizes make a line a px
            # taller: Drafting's 12.5 px title and its 11.5 px qualifier.
            line = 14 + (1 if section.qualifier and look.px("lblSize") > 12 else 0)
            heading.setGeometry(0, y, width, line)
            y += line
        # What is not shown is hidden; what is, is not hidden and shown again, which would take
        # the keyboard from a field it is in.
        for row in view.rows if folded else [view.summary] if view.summary else []:
            row.box.setVisible(False)
        if folded:
            if view.summary:
                y += view.summary.place(pad, y, inner)
            return y + below
        y += UNDER_TITLE.get(section.layout, 0 if section.edit else 6)
        above = None
        for row in view.rows:
            if above is not None:
                y += gap_between(section.layout, above, row.line)
            y += row.place(pad, y, inner)
            above = row.line
        return y + below

    def sizeHint(self):  # noqa: N802
        return QSize(266, 400)


class PropertiesPanel(Themed, QScrollArea):
    """The Properties panel: what is selected, if anything, headed by its icon, title and
    subtitle, with the sections of flexus.app.inspector's Doc for it, and the study's
    settings, which Edit changes (``editRequested``). It scrolls when it is taller than its
    room."""

    editRequested = Signal()
    #: A field was committed: its key ("members.section") and what it says (a tick: "1" or "0").
    fieldCommitted = Signal(str, str)
    #: A New form's Add was pressed, or Return in one of its fields; its Cancel or Escape.
    addRequested = Signal()
    cancelRequested = Signal()
    #: Escape put a field's value back: its key.
    reverted = Signal(str)
    #: The SECTION block's Edit section… was pressed: the section's name.
    sectionRequested = Signal(str)
    #: Add a study of it was pressed: the combination's id.
    studyRequested = Signal(int)
    #: A combination of an envelope's results was clicked: its place in the envelope, from 0.
    combinationRequested = Signal(int)
    #: Words that do something were clicked: what, a flexus.app.doclines.Action.
    actionRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setWidgetResizable(False)
        self.body = DocBody()
        self.body.anchor = self
        self.setWidget(self.body)
        self.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        self.picked = None  # the selection shown, or None
        self.body.edit.clicked.connect(self.editRequested)
        self.body.fieldCommitted.connect(self.fieldCommitted)
        self.body.addRequested.connect(self.addRequested)
        self.body.cancelRequested.connect(self.cancelRequested)
        self.body.reverted.connect(self.reverted)
        self.body.sectionRequested.connect(self.sectionRequested)
        self.body.studyRequested.connect(self.studyRequested)
        self.body.combinationRequested.connect(self.combinationRequested)
        self.body.actionRequested.connect(self.actionRequested)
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

    def field(self, key):
        """The editor of the field ``key`` ("members.section") of what is shown, or None."""
        return self.body.fields.get(key)

    def show_error(self, key, message):
        """Outline the field ``key`` in the warning colour and say ``message`` under its row;
        with the key "", over the form."""
        self.body.show_error(key, message)

    def clear_error(self, key=None):
        self.body.clear_error(key)

    @property
    def typing(self):
        """Whether something is typed in the field the keyboard is in, not committed yet."""
        return self.body.typing

    def commit_focused(self, again_ok=False):
        """Commit the field the keyboard is in, as Return does; False if it was refused."""
        return self.body.commit_focused(again_ok)

    def typed(self):
        """What a New form's fields hold: {column key: text}, or True or False in a tick box,
        for the fields that are typed in or ticked (a select's choice is the form's)."""
        found = {}
        for key, widget in self.body.fields.items():
            column = key.partition(".")[2]
            if isinstance(widget, FieldEdit):
                found[column] = widget.text().strip()
            elif isinstance(widget, TickBox):
                found[column] = widget.checked
        return found

    def show_doc(self, doc, picked=None):
        """Show ``doc`` (flexus.app.inspector.Doc) for ``picked``, the window's selection."""
        self.picked = self.body.picked = picked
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
            # The whole of a text that is shortened, never its ellipsis.
            text = focus.full if getattr(focus, "elided", False) else focus.selectedText()
        else:
            doc = self.body.doc
            folded = {section.key for section in (doc.sections if doc else ())
                      if self.body.is_folded(section.key)}
            text = inspector.copy_text(doc, folded) if doc else ""
        QGuiApplication.clipboard().setText(text)

    # -- the look --
    def restyle(self):
        self.body.set_look(self.look)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.body.resize(self.viewport().width(), self.body.height())
        self.body._lay_out()

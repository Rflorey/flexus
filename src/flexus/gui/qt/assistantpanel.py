"""The Assistant panel, as the mockups draw it (docs/design/mockups/Assistant.dc.html,
AssistantStart.dc.html and AssistantBudget.dc.html), in every look: the right card's tabs,
Properties | Assistant, with New conversation and More; the way in for someone not signed in;
the conversation, with the user's messages, Claude's words, the steps with their Undo, and the
cards that ask; and the composer, with the model and what the conversation has cost.

It shows what flexus.gui.qt.assistant's AssistantControl holds (sync), and asks it for what
the person does. Claude's text grows as it streams, and the conversation stays at its end
unless the person has scrolled up. It is painted, each part where Chrome lays the mockup out;
its links and buttons are widgets, and a message's words are copied from its menu.

Not on a board: while Claude is idle, Send stands where Stop does; Enter sends and
Shift+Enter is a new line; the paperclip offers files or a folder, which can be dropped on
the composer too; More offers Delete this conversation and Assistant settings.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QMenu, QPlainTextEdit,
                               QScrollArea, QScrollBar, QToolTip, QWidget)

from ...app import browser as listing
from ...app.assistant import chat
from ...app.assistant.account import NO_EXTRA
from ...app.assistant.steps import mentions
from . import icons
from .assistanttext import balanced, line_width, marked, numbered, paint, plain, wrap
from .chrome import DialogButton, GhostButton, Themed, _Button, paint_ring, shows_ring
from .look import half_up, layout_units, paint_bordered, paint_box, rounded, rule, snapped
from .panels import PanelTabBar
from .studycard import advance, draw_text

__all__ = ["AssistantPanel", "RightHeader", "START_HEADING"]

PROPERTIES, ASSISTANT = "Properties", "Assistant"
NEW_CONVERSATION, MORE = "New conversation", "More"
DELETE, SETTINGS = "Delete this conversation…", "Assistant settings…"
ATTACH_FILES, ATTACH_FOLDER = "Attach files…", "Attach a folder…"
START_HEADING = "Build and check models by describing them"
START_TEXT = ("Claude reads the model and the files you give it, makes changes you can undo, "
              "and runs studies when you allow it.")
OPEN_SETTINGS = "Open Settings ▸ Assistant"
#: The kinds of error (assistant.errors) that the settings page is the way out of.
ACCOUNT_ERRORS = ("signed_out", "bad_key", "no_credit")
SIGN_IN, CANCEL_SIGN_IN, USE_KEY = ("Sign in with Claude Console", "Cancel sign-in",
                                    "Use an API key…")
BILLING = ("Billed to your Claude Console account: tokens, plus $0.08 an hour while Claude "
           "works. What Claude reads is sent to Anthropic, which keeps each conversation until "
           "you delete\u00a0it.")
PLAN, DESKTOP = "Rather use your Claude plan?", "Use Flexus from Claude Desktop"
MESSAGE, ANSWER = "Message Claude", "Answer Claude above to go on"
RAISE, ENDED = "Raise the budget to go on", "This conversation has ended"
UNDO, UNDONE = "Undo", "Undone"
DONT_ALLOW, END_HERE = "Don't allow", "End here"
BUDGET_TITLE = "This conversation reached its {} budget"
BUDGET_TEXT = "Claude stopped before its next step. Raise the budget to let it go on."
#: The conversation's padding above and below, and the gap between its parts.
PAD, GAP = 6, 6
#: A label's line, and the gap under it.
LABEL_LINE, LABEL_GAP = 14, 2
#: A chip's height, the gap between chips, and its icon.
CHIP_H, CHIP_GAP, CHIP_ICON = 22, 4, 14
#: A step's row, its padding, its icon and the gap after it.
STEP, STEP_PAD, STEP_ICON, STEP_GAP = 28, 10, 16, 8
#: The composer: its padding above and below, its box's least height, the room under its
#: text for its buttons, a button's side, and the footer's gap and line.
COMPOSER_PAD, BOX_HEIGHT, UNDER, BUTTON, FOOT_GAP, FOOT = 12, 64, 32, 28, 8, 16
TEXT_LINE, MOST_LINES = 18, 6


def _floor(value):
    return math.floor(value + 1e-6)


def step_icon(step):
    """The icon of a step (assistant.steps.Step), as the mockup's are."""
    fixed = {"read": "folder", "look": "eye", "run": "playOutline", "file": "save",
             "refused": "warn"}
    if step.kind in fixed:
        return fixed[step.kind]
    words = step.text.lower()
    for found, icon in (("undid", "undo"), ("redid", "redo"), ("combination", "combo"),
                        ("load", "crowd"), ("section", "section"), ("material", "material"),
                        ("support", "support"), ("release", "connection"), ("stud", "sStatic")):
        if found in words:
            return icon
    return "pickMember"


def _copy_menu(widget, event, text):
    menu = QMenu(widget)
    menu.addAction("Copy").triggered.connect(
        lambda _checked=False: QGuiApplication.clipboard().setText(text))
    menu.popup(event.globalPos())


class Word(Themed, QAbstractButton):
    """A word to press, in the accent's text colour, underlined under the pointer: a node's
    or member's link, a step's Undo, or the link to Claude Desktop. ``off`` paints it muted,
    and it does nothing."""

    def __init__(self, text, parent=None, size="fsSm", weight=500, tip=""):
        super().__init__(parent)
        self.setText(text)
        self.size, self.weight = size, weight
        self.base = QPointF()
        self.off = False
        self.setAccessibleName(tip or text)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def place(self, x, top, baseline):
        """Stand with its words from x ``x`` on ``baseline``, in a line from ``top``, all in
        the parent's px."""
        look = self.look
        width = advance(look, self.text(), look.px(self.size), self.weight)
        line = look.line(self.size)
        left, high = _floor(x), _floor(top)
        self.setGeometry(left, high, math.ceil(x + width) - left + 1,
                         math.ceil(top + line) - high + 1)
        self.base = QPointF(x - left, baseline - high)
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = "muted" if self.off else "accentText"
        size = look.px(self.size)
        draw_text(painter, look, self.text(), self.base.x(), self.base.y(), size, self.weight,
                  "ui", color)
        if self.underMouse() and not self.off:
            rule(painter, QRectF(self.base.x(), self.base.y() + 2,
                                 advance(look, self.text(), size, self.weight), 1),
                 look.color(color))
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (look.px("rSm"),) * 4,
                       look.color("accent"))


# ---- the card's header --------------------------------------------------------------------------

class RightHeader(Themed, QWidget):
    """The right card's strip: its tabs, Properties | Assistant, as the bottom panel's, and
    at the right, while the Assistant's conversation shows, New conversation and More. The
    card paints the strip (chrome.Card)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tabs = PanelTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setAccessibleName("Right panel")
        for name in (PROPERTIES, ASSISTANT):
            self.tabs.addTab(name)
        self.new_button = GhostButton("plus", NEW_CONVERSATION, 26, 16, parent=self)
        self.more_button = GhostButton("more", MORE, 26, 16, parent=self, stroke=2.4)
        self.show_buttons(False)

    def show_buttons(self, on):
        self.new_button.setVisible(on)
        self.more_button.setVisible(on)

    def restyle(self):
        self.setFixedHeight(round(self.look.px("ptabH")))
        self.tabs.restyle()
        self._place()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def _place(self):
        strip = self.height() - 1
        self.tabs.setGeometry(4, 0, self.tabs.sizeHint().width() + 1, strip)
        top = (strip - 26) // 2
        self.more_button.move(self.width() - 6 - 26, top)
        self.new_button.move(self.width() - 6 - 26 - 2 - 26, top)


# ---- the conversation's parts ---------------------------------------------------------------

class Block(Themed, QWidget):
    """A part of the conversation. ``lay(width)`` lays it out that wide and returns how high
    it is, from ``dy`` px below the widget's own top, where Chrome lays it out to a fraction
    of a px. It is laid out again only when what it shows (``shown``), the width, the look or
    ``dy`` changes, so that text streaming into one part costs that part's layout alone."""

    def __init__(self, parent):
        super().__init__(parent)
        self.dy = 0.0
        self.words = ""  # what Copy takes
        self._key, self._high = None, 0.0

    def shown(self):
        """What the layout is made from, cheap to compare."""
        return ()

    def lay(self, width):
        key = (self.shown(), width, self.look.name, self.dy)
        if key != self._key:
            self._high = self.arrange(width)
            self._key = key
            self.update()
        return self._high

    def arrange(self, width):
        raise NotImplementedError

    def contextMenuEvent(self, event):  # noqa: N802
        if self.words:
            _copy_menu(self, event, self.words)

    def label(self, painter, text, x=None):
        """A section label, "YOU" or "CLAUDE", ending at ``x`` if given."""
        look = self.look
        font, shown = look.painted_label(text)
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        baseline = look.baseline(self.dy, LABEL_LINE, "lblSize")
        left = 0.0
        if x is not None:
            from PySide6.QtGui import QFontMetricsF

            left = x - QFontMetricsF(font).horizontalAdvance(shown)
        painter.drawText(QPointF(left, baseline), shown)

    def baseline(self, top, size="fs", line=None):
        look = self.look
        return look.baseline(top, look.line(size) if line is None else line, size)


class YouBlock(Block):
    """The user's message: in a box of the soft accent at the right, with its files."""

    def __init__(self, item, parent):
        super().__init__(parent)
        self.item = item
        self.words = item.text
        self.lines, self.chips, self.box = [], [], QRectF()
        self.setAccessibleName("You: " + " ".join([item.text, *item.files]))

    def shown(self):
        return (self.item.text, tuple(self.item.paths))

    def arrange(self, width):
        look = self.look
        most = layout_units(0.85 * width)
        names = self.item.files
        widths = [_chip_width(look, name, most - 20) for name in names]
        text = self.item.text
        natural = max([line_width(line) for line in wrap(look, plain(text), 1e9)] if text
                      else [0.0])
        row = sum(widths) + CHIP_GAP * max(0, len(widths) - 1)
        box = min(most, math.ceil(max(natural, row) * 64) / 64 + 20)
        self.lines = wrap(look, plain(text), box - 20 + 0.02) if text else []
        x, y = width - box, self.dy + LABEL_LINE + LABEL_GAP
        inner = y + 8 + len(self.lines) * look.line("fs")
        self.chips = []
        if names:
            at, top = 0.0, inner + (6 if self.lines else 0)
            for name, wide in zip(names, widths, strict=True):
                if at and at + wide > box - 20 + 0.02:
                    at, top = 0.0, top + CHIP_H + CHIP_GAP
                self.chips.append((name, QRectF(x + 10 + at, top, wide, CHIP_H)))
                at += wide + CHIP_GAP
            inner = top + CHIP_H
        self.box = QRectF(x, y, box, inner + 8 - y)
        return inner + 8 - self.dy

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.label(painter, "You", self.width())
        painter.fillPath(rounded(snapped(painter, self.box), (look.px("r"),) * 4),
                         look.color("accentSoft"))
        line = look.line("fs")
        for number, runs in enumerate(self.lines):
            top = self.box.top() + 8 + number * line
            paint(painter, look, runs, self.box.left() + 10, self.baseline(top))
        for name, chip in self.chips:
            _paint_chip(painter, look, name, chip)


def _chip_width(look, name, most):
    """A file's chip: its border, padding, icon, gap and name, no wider than ``most``."""
    return min(most, 2 + 12 + CHIP_ICON + 4 + advance(look, name, look.px("fsSm"), 400, "mono"))


def _paint_chip(painter, look, name, chip, extra=0):
    paint_bordered(painter, chip, look.px("rChip"), look.color("field"), look.color("border"))
    icon = snapped(painter, QRectF(chip.left() + 7, chip.top() + (CHIP_H - CHIP_ICON) / 2,
                                   CHIP_ICON, CHIP_ICON))
    icons.paint(painter, icon, "report", look.color("muted"))
    size = look.px("fsSm")
    line = look.line("fsSm")
    baseline = look.baseline(chip.top() + 1 + layout_units((CHIP_H - 2 - line) / 2), line,
                             "fsSm", "mono")
    room = chip.width() - 7 - CHIP_ICON - 4 - 7 - extra
    shown = name
    while len(shown) > 1 and advance(look, shown, size, 400, "mono") > room + 0.5:
        shown = shown[:-2] + "…"
    draw_text(painter, look, shown, chip.left() + 7 + CHIP_ICON + 4, baseline, size, 400,
              "mono", "text")


class ClaudeBlock(Block):
    """Claude's words, with the nodes and members they name as links that select them."""

    def __init__(self, item, parent, control):
        super().__init__(parent)
        self.item, self.control = item, control
        self.lines, self.links = [], []
        self._laid = None  # what the lines and links were made for

    def shown(self):
        # The project decides which names are links.
        return (self.item.text, self.control.window.session.revision)

    def arrange(self, width):
        look = self.look
        text = self.words = self.item.text
        project = self.control.window.session.project
        said = "".join(words for words, _style, _data in marked(text))
        found = [(start, end, (kind, number)) for start, end, kind, number in mentions(said)
                 if listing.exists((kind, number), project)]
        key = (text, tuple(found), width, look.name, self.dy)
        if key == self._laid:  # an edit changed none of its links
            return self._high
        self._laid = key
        self.lines = wrap(look, marked(text, found), width)
        self.setAccessibleName(f"Claude: {said}")
        line = look.line("fs")
        high = LABEL_LINE + LABEL_GAP + len(self.lines) * line
        for link in self.links:
            link.hide()
            link.deleteLater()
        self.links = []
        for number, runs in enumerate(self.lines):
            top = self.dy + LABEL_LINE + LABEL_GAP + number * line
            for run in runs:
                if run.style != "link":
                    continue
                kind, key = run.data
                link = Word(run.text, self, "fs", 500,
                            f"Select {'node' if kind == 'node' else 'member'} {run.text}")
                link.set_look(look)
                link.clicked.connect(lambda _c=False, what=run.data:
                                     self.control.window.select(what, reveal=True))
                link.place(run.x, top, self.baseline(top))
                link.show()
                self.links.append(link)
        return high

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.label(painter, "Claude")
        line = look.line("fs")
        for number, runs in enumerate(self.lines):
            top = self.dy + LABEL_LINE + LABEL_GAP + number * line
            paint(painter, look, runs, 0, self.baseline(top), links=False)


class StepsBlock(Block):
    """The box of steps: what Claude did, each edit with Undo."""

    def __init__(self, item, parent, control):
        super().__init__(parent)
        self.item, self.control = item, control
        self.undos = {}  # row -> Word
        self.rows = []  # (icon, shown runs, right runs, tip, top)

    def states(self):
        engine = self.control.engine
        return [(step.text, step.detail, engine.undo_state(step)) for step in self.item.steps]

    def shown(self):
        # What each Undo can do changes only with the session's history.
        session = self.control.window.session
        return (tuple((s.text, s.detail, s.undone) for s in self.item.steps),
                session.revision, session.undo_steps, session.redo_steps)

    def arrange(self, width):
        look = self.look
        size = look.px("fsSm")
        self.rows = []
        for number, (step, (text, detail, state)) in enumerate(
                zip(self.item.steps, self.states(), strict=True)):
            top = self.dy + 1 + number * (STEP + 1)
            end = width - 1 - STEP_PAD
            right = []
            if state:
                word = UNDO if state == "undo" else UNDONE
                link = self.undos.get(number)
                if link is None:
                    link = self.undos[number] = Word(word, self, "fsSm", 500)
                    link.clicked.connect(lambda _c=False, step=step: self.control.engine.undo(step))
                    link.show()
                link.set_look(look)
                link.setText(word)
                link.off = state != "undo"
                link.setEnabled(not link.off)
                link.setAccessibleName(f"{word}: {text}")
                wide = advance(look, word, size, 500)
                line = look.line("fsSm")
                at = top + layout_units((STEP - line) / 2)
                link.place(end - wide, at, self.baseline(at, "fsSm"))
                end -= wide + STEP_GAP
            elif number in self.undos:
                self.undos.pop(number).deleteLater()
            if detail:
                right = wrap(look, numbered(detail), 1e9, "fsSm")[0]
                end -= line_width(right) + STEP_GAP
            left = 1 + STEP_PAD + STEP_ICON + STEP_GAP
            runs = wrap(look, numbered(text), 1e9, "fsSm")[0]
            tip = ""
            if line_width(runs) > end - left + STEP_GAP + 0.5 - (STEP_GAP if (detail or state)
                                                                 else 0):
                tip, shown = text, text
                room = end - left
                while len(shown) > 1 and line_width(runs) > room:
                    shown = shown[:-1].rstrip()
                    runs = wrap(look, numbered(shown + "…"), 1e9, "fsSm")[0]
            self.rows.append((step_icon(step), runs, right, tip, top))
        self.setAccessibleName("What Claude did: " + "; ".join(
            f"{s.text}, {s.detail}" if s.detail else s.text for s in self.item.steps))
        self.words = "\n".join(f"{s.text} ({s.detail})" if s.detail else s.text
                               for s in self.item.steps)
        return 2 + STEP + (len(self.item.steps) - 1) * (STEP + 1)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            at = event.pos().y()
            tip = next((tip for *_, tip, top in self.rows if top <= at < top + STEP), "")
            QToolTip.showText(event.globalPos(), tip, self) if tip else QToolTip.hideText()
            return True
        return super().event(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        high = 2 + STEP + (len(self.rows) - 1) * (STEP + 1)
        box = QRectF(0, self.dy, self.width(), high)
        paint_bordered(painter, box, look.px("r"), None, look.color("border"))
        for number, (icon, runs, right, _tip, top) in enumerate(self.rows):
            if number:
                rule(painter, QRectF(1, top - 1, self.width() - 2, 1), look.color("border"))
            icons.paint(painter, snapped(painter, QRectF(1 + STEP_PAD,
                                                         top + (STEP - STEP_ICON) / 2,
                                                         STEP_ICON, STEP_ICON)),
                        icon, look.color("muted"))
            line = look.line("fsSm")
            baseline = self.baseline(top + layout_units((STEP - line) / 2), "fsSm")
            paint(painter, look, runs, 1 + STEP_PAD + STEP_ICON + STEP_GAP, baseline, "fsSm")
            if right:
                end = self.width() - 1 - STEP_PAD
                if number in self.undos:
                    end -= advance(look, self.undos[number].text(), look.px("fsSm"),
                                   500) + STEP_GAP
                paint(painter, look, right, end - line_width(right), baseline, "fsSm",
                      color="muted")


class CardBlock(Block):
    """A card that asks: its title, its words, and its yes and no buttons. ``budget`` cards
    are ruled in the warning colour, a triangle before the title."""

    def __init__(self, parent, title, text, yes, no, on_yes, on_no, budget=False):
        super().__init__(parent)
        self.title, self.text, self.budget = title, text, budget
        self.yes = DialogButton(yes, "primary", self)
        self.no = DialogButton(no, "secondary", self)
        self.yes.clicked.connect(lambda _checked=False: on_yes())
        self.no.clicked.connect(lambda _checked=False: on_no())
        for button in (self.yes, self.no):
            button.setAutoDefault(False)
            button.show()
        self.setAccessibleName(f"{title} {text}")
        self.words = f"{title}\n{text}"
        self.title_lines, self.text_lines, self.high = [], [], 0.0

    def arrange(self, width):
        look = self.look
        inset = STEP_ICON + 8 if self.budget else 0
        self.title_lines = wrap(look, plain(self.title), width - 26 - inset, "fs", 600)
        self.text_lines = wrap(look, plain(self.text), width - 26, "fsSm")
        y = self.dy + 1 + 12 + 18 * len(self.title_lines) + 4 + 16 * len(self.text_lines) + 8
        ctrl = look.px("ctrlH")
        right = width - 13
        for button, pad, weight in ((self.no, 16, 500), (self.yes, 20, 600)):
            button.set_look(look)
            wide = max(88.0, advance(look, button.text(), look.px("fs"), weight) + 2 * pad)
            left = right - wide
            button.setGeometry(half_up(left), half_up(y), half_up(right) - half_up(left),
                               round(ctrl))
            button.exact_top = y - half_up(y)
            right = left - 8
        self.high = y + ctrl + 12 + 1 - self.dy
        return self.high

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(0, self.dy, self.width(), self.high)
        paint_box(painter, snapped(painter, box).adjusted(0.5, 0.5, -0.5, -0.5), look,
                  fill="cardBg", corners=max(look.px("r") - 0.5, 0.0))
        paint_bordered(painter, box, look.px("r"), None,
                       look.color("warning" if self.budget else "accent"))
        x, y = 13.0, self.dy + 13
        if self.budget:
            icons.paint(painter, snapped(painter, QRectF(x, y + 1, 16, 16)), "warn",
                        look.color("warning"))
            x += STEP_ICON + 8
        for number, runs in enumerate(self.title_lines):
            paint(painter, look, runs, x, self.baseline(y + number * 18, "fs", 18), "fs", 600)
        y += 18 * len(self.title_lines) + 4
        for number, runs in enumerate(self.text_lines):
            paint(painter, look, runs, 13, self.baseline(y + number * 16, "fsSm", 16), "fsSm",
                  color="muted")


class NoticeBlock(Block):
    """A muted line: what went wrong and what to do, or that Flexus is reconnecting. With
    ``open_settings``, a link under it opens the Assistant's settings."""

    def __init__(self, text, parent, open_settings=None):
        super().__init__(parent)
        self.text, self.words = text, text
        self.lines = []
        self.setAccessibleName(text)
        self.link = None
        if open_settings is not None:
            self.link = Word(OPEN_SETTINGS, self, "fsSm", 500)
            self.link.clicked.connect(lambda _checked=False: open_settings())
            self.link.show()

    def shown(self):
        return self.text

    def arrange(self, width):
        look = self.look
        self.lines = wrap(look, plain(self.text), width, "fsSm")
        high = 16 * len(self.lines)
        if self.link is None:
            return high
        top = self.dy + high
        self.link.set_look(look)
        self.link.place(0, top + layout_units((16 - look.line("fsSm")) / 2),
                        look.baseline(top, 16, "fsSm"))
        return high + 16

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for number, runs in enumerate(self.lines):
            paint(painter, look, runs, 0,
                  self.baseline(self.dy + number * 16, "fsSm", 16), "fsSm", color="muted")


class Conversation(Themed, QScrollArea):
    """The conversation's parts one under another, scrolled; its scroll bar lies over its
    padding, so the parts are as wide whether it shows or not. It stays at its end unless
    the person has scrolled up."""

    def __init__(self, control, parent=None):
        super().__init__(parent)
        self.control = control
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.setWidget(self.body)
        self.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        self.setAccessibleName("Conversation")
        self.blocks = {}  # id(item) or a name -> (what it shows, Block)
        self.bar = QScrollBar(Qt.Orientation.Vertical, self)
        inner = self.verticalScrollBar()
        inner.rangeChanged.connect(self._range)
        inner.valueChanged.connect(self.bar.setValue)
        self.bar.valueChanged.connect(inner.setValue)
        self.bar.hide()
        self.follow = True  # whether it keeps the end in view
        inner.actionTriggered.connect(self._scrolled)
        self.bar.actionTriggered.connect(self._scrolled)

    def _range(self, low, high):
        self.bar.setRange(low, high)
        self.bar.setPageStep(self.verticalScrollBar().pageStep())
        self.bar.setVisible(high > low)
        if self.follow:
            self.verticalScrollBar().setValue(high)

    def _scrolled(self, _action):
        # After the bar has moved: at the end again, it follows again.
        QTimer.singleShot(0, self, self._note)

    def _note(self):
        bar = self.verticalScrollBar()
        self.follow = bar.value() >= bar.maximum() - 2

    def wheelEvent(self, event):  # noqa: N802
        super().wheelEvent(event)
        self._note()

    def to_end(self):
        self.follow = True
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _make(self, key, item):
        control = self.control
        if isinstance(item, chat.You):
            return YouBlock(item, self.body)
        if isinstance(item, chat.Claude):
            return ClaudeBlock(item, self.body, control)
        if isinstance(item, chat.StepList):
            return StepsBlock(item, self.body, control)
        if isinstance(item, chat.Card):
            question = item.question
            return CardBlock(self.body, question.title, question.text, question.yes,
                             DONT_ALLOW, control.engine.allow, control.engine.deny)
        if isinstance(item, chat.BudgetCard):
            return CardBlock(self.body, BUDGET_TITLE.format(chat.money(item.cap)), BUDGET_TEXT,
                             f"Raise to {chat.money(item.raise_to)}", END_HERE,
                             control.engine.raise_budget, control.engine.end_here, budget=True)
        if isinstance(item, chat.Notice):
            settings = None
            if item.kind in ACCOUNT_ERRORS:
                def settings():
                    control.window.open_settings(ASSISTANT)
            return NoticeBlock(item.text, self.body, settings)
        return NoticeBlock(item, self.body)

    def sync(self):
        """Show the engine's items, keeping the parts already made."""
        engine = self.control.engine
        items = [*engine.items, *([engine.status] if engine.status else [])]
        kept = {}
        for item in items:
            key = item if isinstance(item, str) else id(item)
            found = self.blocks.pop(key, None)
            if found is None or found[0] is not item and not isinstance(item, str):
                if found is not None:
                    self._drop(found[1])
                block = self._make(key, item)
                block.set_look(self.look)
                block.show()
                found = (item, block)
            kept[key] = found
        for _item, block in self.blocks.values():
            self._drop(block)
        self.blocks = kept
        self.relay()

    @staticmethod
    def _drop(block):
        focused = QApplication.focusWidget()
        if focused is not None and block.isAncestorOf(focused):
            focused.clearFocus()  # its card is answered
        block.hide()
        block.deleteLater()

    def block(self, item):
        return self.blocks[item if isinstance(item, str) else id(item)][1]

    def relay(self):
        pad = round(self.look.px("padX"))
        width = self.viewport().width() - 2 * pad
        if width <= 0:
            return
        y = float(PAD)
        for _item, block in self.blocks.values():
            top = _floor(y)
            block.dy = y - top
            if block.look is not self.look:
                block.set_look(self.look)
            high = block.lay(width)
            block.setGeometry(pad, top, width, math.ceil(y + high) - top)
            y += high + GAP
        total = math.ceil(y - GAP + PAD) if self.blocks else 0
        self.body.resize(self.viewport().width(), total)
        if self.follow:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def restyle(self):
        self.relay()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.bar.setGeometry(self.width() - 10, 0, 10, self.height())
        self.relay()


# ---- the composer -------------------------------------------------------------------------------

class MessageEdit(QPlainTextEdit):
    """What the person types to Claude. Enter sends, Shift+Enter is a new line; files
    dropped or pasted are attached, not written in."""

    def __init__(self, composer):
        super().__init__(composer)
        self.composer = composer
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.document().setDocumentMargin(0)
        self.setStyleSheet("QPlainTextEdit { background: transparent; border: none; "
                           "padding: 0; }")
        self.setAccessibleName("Message to Claude")

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.composer.send()
            return
        super().keyPressEvent(event)

    def canInsertFromMimeData(self, source):  # noqa: N802
        return bool(_files(source)) or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):  # noqa: N802
        found = _files(source)
        if found:
            self.composer.attach(found)
        else:
            super().insertFromMimeData(source)


def _files(mime):
    return [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]


class Chip(Themed, QAbstractButton):
    """An attached file or folder in the composer: pressing it takes it off."""

    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path
        self.name = Path(path).name or path
        self.setText(self.name)
        self.setToolTip(f"Remove {path}")
        self.setAccessibleName(f"Remove {self.name}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect())
        _paint_chip(painter, look, self.name, box, extra=16)
        cross = QRectF(box.right() - 19, box.top() + 5, 12, 12)
        icons.paint(painter, cross, "winClose", look.color("muted"))
        if shows_ring(self):
            paint_ring(painter, box, (look.px("rChip"),) * 4, look.color("accent"))


class SendButton(_Button):
    """Send, in the accent with an arrow up, while the person may send; Stop, on the field's
    colour with a square, while Claude works or waits."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(BUTTON, BUTTON)
        self.mode = ""
        self.set_mode("send")

    def set_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        name = "Send" if mode == "send" else "Stop"
        self.setToolTip(f"{name} (Enter)" if mode == "send" else name)
        self.setAccessibleName(name)
        self.update()

    def sizeHint(self):  # noqa: N802
        return QSize(BUTTON, BUTTON)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        radius = look.px("rBtn")
        if self.mode == "send":
            if not self.isEnabled():
                painter.setOpacity(0.6)
            fill = look.color("accent")
            if self._hovered():
                fill = fill.lighter(108) if look.dark else fill.darker(106)
            painter.fillPath(rounded(snapped(painter, rect), (radius,) * 4), fill)
            icons.paint(painter, QRectF(6, 6, 16, 16), "send", look.color("onAccent"),
                        stroke=1.8)
        else:
            paint_bordered(painter, rect, radius,
                           look.color("border" if self._hovered() else "field"),
                           look.color("border"))
            icons.paint(painter, QRectF(7, 7, 14, 14), "stop", look.color("text"))


class Composer(Themed, QWidget):
    """The message box with its files, Attach and Send or Stop, and under it the model and
    what the conversation has cost."""

    def __init__(self, control, parent=None):
        super().__init__(parent)
        self.control = control
        self.paths = []
        self.chips = []
        self.box = QRectF()
        self.placeholder = MESSAGE
        self.setAcceptDrops(True)
        self.edit = MessageEdit(self)
        self.attach_button = GhostButton("attach", "Attach files", BUTTON, 16, parent=self,
                                         faded=0.6)
        self.send_button = SendButton(self)
        self.again = DialogButton(NEW_CONVERSATION, "secondary", self)
        self.again.setAutoDefault(False)
        self.again.hide()
        self.edit.textChanged.connect(self._typed)
        self.attach_button.clicked.connect(self.open_attach_menu)
        self.send_button.clicked.connect(self._pressed)
        self.again.clicked.connect(lambda _checked=False: control.new_conversation())
        QWidget.setTabOrder(self.edit, self.attach_button)
        QWidget.setTabOrder(self.attach_button, self.send_button)

    # ---- what the person does ----------------------------------------------------------------
    def send(self):
        engine = self.control.engine
        text = self.edit.toPlainText()
        if not engine.can_send or not (text.strip() or self.paths):
            return
        self.parent().conversation.follow = True
        if self.control.send(text, self.paths):
            self.edit.clear()
            self.paths = []
            self._chips()
            self.sync()
            self.parent().relayout()

    def _pressed(self):
        engine = self.control.engine
        if self.send_button.mode == "send":
            self.send()
        elif engine.state == "budget":
            engine.end_here()
        else:
            engine.stop()

    def attach(self, paths):
        self.paths += [str(p) for p in paths if str(p) not in self.paths]
        self._chips()
        self.sync()
        self.parent().relayout()
        self.edit.setFocus()

    def _remove(self, path):
        self.paths.remove(path)
        self._chips()
        self.sync()
        self.parent().relayout()

    def _chips(self):
        for chip in self.chips:
            chip.hide()
            chip.deleteLater()
        self.chips = []
        for path in self.paths:
            chip = Chip(path, self)
            chip.set_look(self.look)
            chip.clicked.connect(lambda _c=False, path=path: self._remove(path))
            chip.show()
            self.chips.append(chip)

    def attach_menu(self):
        menu = QMenu(self)
        dialogs = self.control.window.dialogs

        def files():
            found = dialogs.attach_files()
            if found:
                self.attach(found)

        def folder():
            found = dialogs.attach_folder()
            if found:
                self.attach([found])

        menu.addAction(ATTACH_FILES).triggered.connect(lambda _checked=False: files())
        menu.addAction(ATTACH_FOLDER).triggered.connect(lambda _checked=False: folder())
        return menu

    def open_attach_menu(self):
        menu = self.attach_menu()
        menu.aboutToHide.connect(menu.deleteLater)
        at = self.attach_button.mapToGlobal(QPoint(0, 0))
        menu.popup(at - QPoint(0, menu.sizeHint().height() + 4))

    # ---- showing ------------------------------------------------------------------------------
    def sync(self):
        engine = self.control.engine
        state = engine.state
        self.placeholder = {"asking": ANSWER, "budget": RAISE, "ended": ENDED}.get(state, MESSAGE)
        off = state in ("asking", "budget", "ended")
        if off and self.edit.hasFocus():
            self.edit.clearFocus()  # or Qt moves it to what is next, ring and all
        self.edit.setEnabled(not off)
        self.edit.setVisible(not off)
        self.attach_button.setEnabled(not off)
        self.send_button.set_mode("send" if state == "idle" else "stop")
        self.send_button.setVisible(state != "ended")
        self.send_button.setEnabled(state != "idle" or bool(
            self.edit.toPlainText().strip() or self.paths))
        if state == "budget":
            self.send_button.setToolTip(END_HERE)
        self.again.setVisible(state == "ended")
        for chip in self.chips:
            chip.setEnabled(not off)
        self.update()

    def _typed(self):
        if self.control.engine.state == "idle":
            self.send_button.setEnabled(bool(self.edit.toPlainText().strip() or self.paths))
        self.update()
        if self.parent() is not None and self.lay(self.width()) != self.height():
            self.parent().relayout()

    def lay(self, width):
        """Lay it out ``width`` wide, and return how high it is, its rule included."""
        look = self.look
        pad = round(look.px("padX"))
        inner = width - 2 * pad
        x, top = pad, 1 + COMPOSER_PAD
        at, row = 0.0, 0
        for chip in self.chips:
            wide = math.ceil(_chip_width(look, chip.name, inner - 18 - 16) + 16)
            wide = min(wide, inner - 18)
            if at and at + wide > inner - 18:
                at, row = 0.0, row + 1
            chip.setGeometry(round(x + 9 + at), round(top + 9 + row * (CHIP_H + CHIP_GAP)),
                             wide, CHIP_H)
            at += wide + CHIP_GAP
        chips = (row + 1) * (CHIP_H + CHIP_GAP) if self.chips else 0
        self.edit.resize(inner - 22, self.edit.height())  # its lines wrap to this
        lines = max(1, int(self.edit.document().size().height()))  # counted in lines
        line = self.edit.fontMetrics().lineSpacing()
        text = min(lines, MOST_LINES) * line
        box = max(BOX_HEIGHT, 1 + 8 + chips + text + UNDER)
        self.box = QRectF(x, top, inner, box)
        self.edit.setGeometry(x + 11, top + 9 + chips, inner - 22,
                              int(box - 9 - chips - UNDER) + 4)  # a line's descent
        bottom = top + box - 4 - BUTTON
        self.attach_button.move(x + 4, round(bottom))
        self.send_button.move(x + inner - 4 - BUTTON, round(bottom))
        wide = max(88, self.again.sizeHint().width())
        self.again.setGeometry(x + inner - 4 - wide, round(bottom), wide, BUTTON)
        return math.ceil(top + box + FOOT_GAP + FOOT + COMPOSER_PAD)

    def restyle(self):
        look = self.look
        self.edit.setFont(look.font("fs"))
        pal = self.edit.palette()
        pal.setColor(QPalette.ColorRole.Text, look.color("text"))
        self.edit.setPalette(pal)
        for chip in self.chips:
            chip.set_look(look)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        engine = self.control.engine
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rule(painter, QRectF(0, 0, self.width(), 1), look.color("border"))
        box = self.box
        paint_bordered(painter, box, look.px("r"), look.color("field"), look.color(
            "accent" if self.edit.hasFocus() else "border"))
        size = look.px("fs")
        if not self.edit.toPlainText() or not self.edit.isVisible():
            draw_text(painter, look, self.placeholder, box.left() + 11,
                      look.baseline(box.top() + 9 + (CHIP_H + CHIP_GAP if self.chips else 0),
                                    TEXT_LINE), size, 400, "ui", "muted")
        # The footer: the model, and what the conversation has cost.
        small = look.px("fsSm")
        baseline = look.baseline(box.bottom() + FOOT_GAP, FOOT, "fsSm")
        left, right = box.left(), box.right()
        draw_text(painter, look, engine.model_name, left, baseline, small, 400, "ui", "muted")
        over = engine.over_budget
        parts = [(chat.money(engine.spent), 600 if over else 400, "mono",
                  "warning" if over else "muted"),
                 (" of ", 400, "ui", "muted"),
                 (chat.money(engine.cap), 400, "mono", "muted")]
        x = right - sum(advance(look, text, small, weight, role)
                        for text, weight, role, _ in parts)
        for text, weight, role, color in parts:
            draw_text(painter, look, text, x, baseline, small, weight, role, color)
            x += advance(look, text, small, weight, role)
        self.setAccessibleDescription(f"{engine.model_name}, {engine.cost_text}")

    # ---- files dropped --------------------------------------------------------------------------
    def dragEnterEvent(self, event):  # noqa: N802
        if _files(event.mimeData()) and self.control.engine.state in ("idle", "working"):
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        found = _files(event.mimeData())
        if found:
            self.attach(found)
            event.acceptProposedAction()


# ---- not signed in ------------------------------------------------------------------------------

class Start(Themed, QWidget):
    """The way in: what the Assistant does, signing in or saving a key, and what it costs; or
    that the assistant extra is missing."""

    def __init__(self, control, parent=None):
        super().__init__(parent)
        self.control = control
        self.parts = {}
        self.sign_in = DialogButton(SIGN_IN, "primary", self)
        self.use_key = DialogButton(USE_KEY, "secondary", self)
        for button in (self.sign_in, self.use_key):
            button.setAutoDefault(False)
        self.link = Word(DESKTOP, self, "fsSm", 500)
        self.sign_in.clicked.connect(lambda _checked=False: control.sign_in())
        self.use_key.clicked.connect(lambda _checked=False: control.use_api_key())
        self.link.clicked.connect(
            lambda _checked=False: control.window.open_settings("AI agents"))
        self.setAccessibleName(START_HEADING)

    def sync(self):
        ok = self.control.available()
        for button in (self.sign_in, self.use_key, self.link):
            button.setVisible(ok)
        self.sign_in.setText(CANCEL_SIGN_IN if self.control.signing_in else SIGN_IN)
        self.sign_in.setAccessibleName(self.sign_in.text())
        self.use_key.setEnabled(not self.control.signing_in)
        said = [START_TEXT, BILLING, self.control.waiting, self.control.sign_in_error]
        self.setAccessibleDescription(" ".join(filter(None, said)) if ok else NO_EXTRA)
        self.lay()

    def lay(self):
        look = self.look
        pad = look.px("padX")
        width = self.width() - 2 * pad
        if width <= 0 or not self.isVisible():
            return
        if not self.control.available():
            lines = balanced(look, NO_EXTRA, width)
            y = max(pad, (self.height() - 18 * len(lines)) / 2)
            self.parts = {"missing": (lines, y)}
            self.update()
            return
        # Half a px short: at Graphite's width the words fit Qt's line and not Chrome's.
        heading = balanced(look, START_HEADING, width - 0.5, 16, 600, "head")
        text = balanced(look, START_TEXT, width)
        billing = wrap(look, plain(BILLING), width, "fsSm")
        waiting = (wrap(look, plain(self.control.waiting), width, "fsSm")
                   if self.control.waiting else [])
        error = (wrap(look, plain(self.control.sign_in_error), width, "fsSm")
                 if self.control.sign_in_error else [])
        ctrl = look.px("ctrlH")
        high = (40 + 12 + 20 * len(heading) + 8 + 18 * len(text) + 20
                + (16 * len(waiting) + 8 if waiting else 0) + 2 * ctrl + 8
                + (8 + 16 * len(error) if error else 0) + 16 + 16 * len(billing) + 8 + 32)
        y = max(pad, (self.height() - high) / 2)
        parts = {"tile": QRectF((self.width() - 40) / 2, y, 40, 40)}
        y += 40 + 12
        parts["heading"] = (heading, y)
        y += 20 * len(heading) + 8
        parts["text"] = (text, y)
        y += 18 * len(text) + 20
        if waiting:
            parts["waiting"] = (waiting, y)
            y += 16 * len(waiting) + 8
        for button in (self.sign_in, self.use_key):
            button.set_look(look)
            button.setGeometry(half_up(pad), half_up(y), half_up(pad + width) - half_up(pad),
                               round(ctrl))
            button.exact_top = y - half_up(y)
            parts[button.role] = QRectF(pad, y, width, ctrl)
            y += ctrl + 8
        y -= 8
        if error:
            y += 8
            parts["error"] = (error, y)
            y += 16 * len(error)
        y += 16
        parts["billing"] = (billing, y)
        y += 16 * len(billing) + 8
        parts["plan"] = y
        self.link.set_look(look)
        line = look.line("fsSm")
        self.link.place(pad, y + 16 + layout_units((16 - line) / 2),
                        look.baseline(y + 16, 16, "fsSm"))
        parts["bottom"] = y + 32 + pad
        self.parts = parts
        self.setMinimumHeight(math.ceil(high + 2 * pad))
        self.update()

    def restyle(self):
        self.lay()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.lay()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.lay()

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = look.px("padX")
        width = self.width() - 2 * pad

        def lines(key, high, size, weight, color, role="ui", centred=False):
            if key not in parts:
                return
            found, top = parts[key]
            for number, runs in enumerate(found):
                x = pad + ((width - line_width(runs)) / 2 if centred else 0)
                baseline = look.baseline(top + number * high, high, size, role)
                for run in runs:
                    draw_text(painter, look, run.text, x + run.x, baseline, look.px(size),
                              weight, role, color)

        lines("missing", 18, "fs", 400, "muted", centred=True)
        if "tile" not in parts:
            return
        tile = parts["tile"]
        painter.fillPath(rounded(snapped(painter, tile), (look.px("r"),) * 4),
                         look.color("accentSoft"))
        icons.paint(painter, snapped(painter, tile.adjusted(9, 9, -9, -9)), "spark",
                    look.color("accent"))
        lines("heading", 20, 16, 600, "text", "head", centred=True)
        lines("text", 18, "fs", 400, "muted", centred=True)
        lines("waiting", 16, "fsSm", 400, "muted")
        lines("error", 16, "fsSm", 400, "warning")
        lines("billing", 16, "fsSm", 400, "muted")
        draw_text(painter, look, PLAN, pad, look.baseline(parts["plan"], 16, "fsSm"),
                  look.px("fsSm"), 400, "ui", "muted")


# ---- the panel ----------------------------------------------------------------------------------

class AssistantPanel(Themed, QWidget):
    """The Assistant's page of the right card, showing ``control``; ``header`` is the card's
    strip, whose New conversation and More are its."""

    def __init__(self, control, header, parent=None):
        super().__init__(parent)
        self.control, self.header = control, header
        self.setAccessibleName(ASSISTANT)
        self.start_area = QScrollArea(self)
        self.start_area.setFrameShape(QFrame.Shape.NoFrame)
        self.start_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.start_area.setWidgetResizable(True)
        self.start = Start(control)
        self.start_area.setWidget(self.start)
        self.start_area.viewport().setAutoFillBackground(False)
        self.start.setAutoFillBackground(False)
        self.conversation = Conversation(control, self)
        self.composer = Composer(control, self)
        header.new_button.clicked.connect(lambda _checked=False: control.new_conversation())
        header.more_button.clicked.connect(lambda _checked=False: self.open_more_menu())
        control.changed.connect(self.sync)
        control.streamed.connect(self.stream)
        self.conversation.hide()
        self.composer.hide()
        self.start_area.hide()

    @property
    def shows_start(self):
        """Whether the way in shows: not signed in, or without the assistant extra."""
        return not self.control.available() or self.control.credential is None

    def sync(self):
        """Show what the control holds, if the panel is on screen; else when next it is."""
        if not self.isVisible():
            return
        start = self.shows_start
        self.start_area.setVisible(start)
        self.conversation.setVisible(not start)
        self.composer.setVisible(not start)
        self.header.show_buttons(not start)
        if start:
            self.start.sync()
        else:
            self.composer.sync()
            self.relayout()
            self.conversation.sync()

    def stream(self):
        """Show the text that has come since."""
        if self.isVisible() and not self.shows_start:
            self.conversation.relay()

    def relayout(self):
        high = self.composer.lay(self.width()) if not self.composer.isHidden() else 0
        self.composer.setGeometry(0, self.height() - high, self.width(), high)
        self.conversation.setGeometry(0, 0, self.width(), self.height() - high)
        self.start_area.setGeometry(0, 0, self.width(), self.height())
        self.composer.update()

    def focus_message(self):
        if self.composer.isVisible():
            self.composer.edit.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def more_menu(self):
        menu = QMenu(self)
        delete = menu.addAction(DELETE)
        delete.setEnabled(self.control.engine.conversation is not None)
        delete.triggered.connect(lambda _checked=False: self.control.delete_conversation())
        menu.addAction(SETTINGS).triggered.connect(
            lambda _checked=False: self.control.window.open_settings(ASSISTANT))
        return menu

    def open_more_menu(self):
        menu = self.more_menu()
        menu.aboutToHide.connect(menu.deleteLater)
        button = self.header.more_button
        at = button.mapToGlobal(QPoint(button.width(), button.height() + 2))
        menu.popup(at - QPoint(menu.sizeHint().width(), 0))

    def restyle(self):
        if self.isVisible():
            self.relayout()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.relayout()

"""The card at the top left of the 3D view while it shows the model, drawn to the mockups
(LoadCases.dc.html and Combinations.dc.html): which loads the model is shown with, in a project
with several load cases or any combination. For a load case it offers This case | All cases,
and says where new loads go; for a combination it says its sum.

Like the study card, which stands in its place over a result, it holds no state of its own: the
window does (MainWindow.show_loads), and the stepper, the Browser and the tables of loads
follow it too. ``show_loads`` gives the card what to say, and what the person chooses is
signalled (loadsChosen). Its select offers the load cases and the combinations alike, so that
either card leads to the other.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter

from ...core.model.project import StudyLoads
from .overlays import CardChoice, Frosted
from .studycard import (CARD_LEFT, CONTROL_GAP, LINE_GAP, LOADS, PAD_X, PAD_Y, TITLE_LINE, LongMenu,
                        Select, advance, baseline, draw_text, font_of)

#: What the select is called for a load case, and for a combination.
CURRENT_CASE, COMBINATION_SHOWN = "Current load case", "Combination shown"
#: The two choices of which load cases' loads to show, and what they are called together.
THIS_CASE, ALL_CASES, WHICH = "This case", "All cases", "Loads shown"
#: The height of the last line, and the font of the first: its size, weight and role.
NOTE_LINE = 16
TITLE_FONT = 13, 600, "head"


class LoadsCard(Frosted):
    """The card: "Load case" or "Combination", under it the one shown and for a load case This
    case | All cases, and a line about it. ``say`` gives it what to say, ``show_loads`` shows
    it too, and ``fit`` lays it out to the view's width."""

    #: The person chose to have the model shown with these loads, a StudyLoads.
    loadsChosen = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loads = None  # what it says, a flexus.app.views.ModelLoads
        self.title = self.note = ""  # its first line, and its last as there is room for it
        self.choice = Select(CURRENT_CASE, LOADS, self)
        self.choice.opened.connect(self._open_menu)
        self.which = CardChoice(WHICH, (THIS_CASE, ALL_CASES), self)
        self.which.chosen.connect(self._which_chosen)
        self.menu = LongMenu(self)
        self.limit = 10_000
        self._note_top = 0
        self.hide()

    # ---- what it says ---------------------------------------------------------------------
    def show_loads(self, loads):
        """Show the card, saying ``loads``, a flexus.app.views.ModelLoads."""
        self.say(loads)
        self.show()

    def say(self, loads):
        """Say ``loads``, a flexus.app.views.ModelLoads, whether the card shows yet or not: it
        has its size from then on."""
        if loads != self.loads:
            self.menu.hide()  # what it offers may be gone
        self.loads = loads
        case = loads.shown.what != "combination"
        self.title = loads.noun.capitalize()
        self.choice.setAccessibleName(CURRENT_CASE if case else COMBINATION_SHOWN)
        self.choice.show_choice(loads.name, [name for _, name in (*loads.cases,
                                                                  *loads.combinations)])
        self.which.setVisible(case)
        self.which.set_value(ALL_CASES if loads.shown.what == "all" else THIS_CASE)
        self.setAccessibleName(self.title)
        self.setAccessibleDescription(loads.note)
        self.fit(self.limit)

    def _which_chosen(self, value):
        self.loadsChosen.emit(StudyLoads() if value == ALL_CASES else self._shown_choice())

    def _shown_choice(self):
        """The load case or combination that the select shows, a StudyLoads."""
        return self.loads.steps[self.loads.place][0]

    def _open_menu(self):
        """Offer the load cases, then the combinations, below the select, the one it shows ticked
        and in sight."""
        menu, shown = self.menu, self._shown_choice()
        menu.clear()
        for choices in (self.loads.cases, self.loads.combinations):
            if choices and menu.actions():
                menu.addSeparator()
            for choice, name in choices:
                action = menu.addAction(name.replace("&", "&&"))
                action.setCheckable(True)
                action.setChecked(choice == shown)
                action.triggered.connect(lambda _checked=False, choice=choice:
                                         self.loadsChosen.emit(choice))
        menu.popup(self.choice.mapToGlobal(self.choice.rect().bottomLeft()))
        menu.setActiveAction(next(action for action in menu.actions() if action.isChecked()))

    # ---- laying it out --------------------------------------------------------------------
    def _note_font(self):
        """(size, weight, role) of the last line."""
        return self.look.px("fsSm"), 400, "mono" if self.loads.mono else "ui"

    def fit(self, limit):
        """Lay the card out within ``limit`` px of width, as the mockups' flex does, and give it
        its size: This case | All cases goes under the select where there is no room beside it,
        and the last line is cut short with an ellipsis, all of it then in the card's tip."""
        self.limit = limit
        if self.loads is None:
            return
        look = self.look
        room = max(limit - 2 - 2 * PAD_X, 0)
        button = round(look.px("btn"))
        left, y = 1 + PAD_X, 1 + PAD_Y + TITLE_LINE + LINE_GAP
        self.choice.resize(self.choice.sizeHint())
        self.choice.move(left, y)
        width = self.choice.width()
        self.which.setFixedHeight(button)
        if self.which.isVisibleTo(self):
            beside, wide = width + CONTROL_GAP, self.which.natural()
            if beside + wide > room:
                beside, y = 0, y + button + CONTROL_GAP
            self.which.move(left + beside, y)
            width = max(width, beside + wide)
        self._note_top = y + button + LINE_GAP
        note = self.loads.note
        words = advance(look, note, *self._note_font())
        self.note = note if words <= room else self._cut(note, room)
        self.setToolTip("" if self.note == note else note)
        width = max(width, advance(look, self.title, *TITLE_FONT), min(words, room))
        # Its right edge falls on the device px Chrome puts it on: halves up, from the left.
        right = math.floor(CARD_LEFT + width + 2 * PAD_X + 2 + 0.5)
        self.resize(right - CARD_LEFT, self._note_top + NOTE_LINE + PAD_Y + 1)
        self.update()

    def _cut(self, text, room):
        """As much of the last line as there is ``room`` px for, with an ellipsis."""
        font, k = font_of(self.look, *self._note_font())
        return QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, room * k)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.size()

    def restyle(self):
        self.fit(self.limit)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        self.paint_card(painter)
        size, _, role = TITLE_FONT
        draw_text(painter, look, self.title, 1 + PAD_X,
                  baseline(look, 1 + PAD_Y, TITLE_LINE, size, role), *TITLE_FONT, "text")
        size, _, role = self._note_font()
        draw_text(painter, look, self.note, 1 + PAD_X,
                  baseline(look, self._note_top, NOTE_LINE, size, role), *self._note_font(),
                  "muted")

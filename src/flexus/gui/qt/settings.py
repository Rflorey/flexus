"""The Settings dialog, drawn to its mockup (docs/design/mockups/Settings.dc.html), in the
look the app shows: its sections in a nav at the left, the page of the one chosen beside it,
and its foot, with Reset to defaults, OK and Cancel. Home ▸ Settings and Ctrl+, open it.

Only the sections that have a page are listed (PAGES): Appearance, Units, Assistant and AI
agents, in the mockup's order. The mockup's header is Windows' own title bar here, which
TitleBars (flexus.gui.qt.window) colours, so the dialog is the mockup under its header, a
fixed 958 by 598 px: on a screen too short for that, its page scrolls.

Every change on the page shows at once, everywhere, as a preview of the appearance's
(flexus.gui.qt.appearance), which the dialog begins as it first shows: OK keeps it, writing
the choice if it changed; Cancel, Escape and closing put back the whole choice as it was,
after the dialog has gone. Reset to defaults gives a new install's choice, which OK keeps.
"""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QAbstractButton, QDialog, QFrame, QScrollArea, QStackedWidget,
                               QWidget)

from ..themes.icons import SETTINGS_SECTIONS
from . import icons
from .agents_page import AgentsPage
from .appearance_page import AppearancePage
from .assistant_page import AssistantPage
from .units_page import UnitsPage
from .chrome import DialogButton, DialogFooter, KeyboardUse, Themed, restyle_all
from .look import current, fill_background, layout_units, rounded, rule, snapped

TITLE = "Settings"
RESET, OK, CANCEL = "Reset to defaults", "OK", "Cancel"
#: The sections that have a page, by name, with the page's kind, given the Appearance: the
#: nav lists these alone, in the mockup's order (D2: the others stay hidden until built).
PAGES = {"Appearance": AppearancePage, "Units": UnitsPage, "Assistant": AssistantPage,
         "AI agents": AgentsPage}
#: The nav's icons that aren't named as their section.
ICONS = {"Assistant": "spark", "AI agents": "agent"}
#: The dialog's client area: the mockup under its header, which Windows draws.
CLIENT = QSize(958, 598)
#: The nav's width, its padding and its items' width; and how far apart its items are.
NAV, NAV_PAD, NAV_ITEM, NAV_GAP = 208, (12, 10), 187, 2
#: Where Midnight's glows are laid out, from the client area's top: across the mockup's box
#: inside its border, its header too, as CSS lays a background out.
HEADER = 40


class NavItem(Themed, QAbstractButton):
    """A section of the nav: its icon, 18 px, and its name. The ``current`` one, the page
    shown, is on the soft accent, its icon in the accent and its name at 600. While it is the
    only one, it takes no focus, and a click on it changes nothing."""

    #: The width the icon is stroked at: 1.5 on the 20 grid, scaled with it to 18 px.
    stroke = 1.5 * 18 / 20

    def __init__(self, name, icon, parent=None):
        super().__init__(parent)
        self.icon = icon
        self.current = False
        self.setText(name)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(NAV_ITEM, round(self.look.px("navH")))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect())
        current = self.current
        if current:
            painter.fillPath(rounded(snapped(painter, box), (look.px("selR"),) * 4),
                             look.color("accentSoft"))
        icon = snapped(painter, QRectF(10, (box.height() - 18) / 2, 18, 18))
        icons.paint(painter, icon, self.icon, look.color("accentText" if current else "muted"),
                    stroke=self.stroke)
        line = look.line("fs")
        painter.setFont(look.font("fs", 600 if current else 400))
        painter.setPen(look.color("text"))
        painter.drawText(QPointF(38, look.baseline(layout_units((box.height() - line) / 2),
                                                   line)), self.text())


class SectionNav(Themed, QWidget):
    """The dialog's nav: its sections, ``sections`` as themes.icons.SETTINGS_SECTIONS lists
    them, one under another, on the look's nav colour, ruled off at its right."""

    chosen = Signal(str)

    def __init__(self, sections, parent=None):
        super().__init__(parent)
        self.items = [NavItem(name, ICONS.get(name, name.lower()), self)
                      for name, _icon, _fill in sections]
        if self.items:
            self.items[0].current = True
        for item in self.items:
            item.clicked.connect(lambda _c=False, item=item: self.choose(item.text()))

    def choose(self, name):
        """Make the section ``name`` the current one, and say so."""
        for item in self.items:
            item.current = item.text() == name
            item.update()
        self.chosen.emit(name)

    def restyle(self):
        high = round(self.look.px("navH"))
        top, side = NAV_PAD
        for index, item in enumerate(self.items):
            item.setGeometry(side, top + index * (high + NAV_GAP), NAV_ITEM, high)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        fill_background(painter, snapped(painter, rect), look.background("navBg"))
        rule(painter, QRectF(rect.width() - 1, 0, 1, rect.height()), look.color("border"))


class SettingsDialog(Themed, QDialog):
    """The Settings dialog over ``parent``, showing and changing ``appearance``: its nav
    (``nav``), its page in a frameless see-through scroll area (``scroll``, ``page``), and its
    foot (``footer``: ``reset_button``, ``ok_button``, ``cancel_button``). It is drawn on the
    look's dialog colour, Midnight's glows laid out as the mockup lays them. The keyboard
    reaches every control on the page, then the foot; while it is in use, what has the
    focus shows its ring (``keyboard``)."""

    def __init__(self, appearance, parent=None, units=None, section=None, agents=None,
                 assistant=None):
        super().__init__(parent)
        self.appearance = appearance
        self.units = units
        self.agents = agents
        self.assistant = assistant
        self.setWindowTitle(TITLE)
        self.setObjectName("settings")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.keyboard = KeyboardUse(self)
        given = {"Appearance": appearance, "Units": units, "Assistant": assistant,
                 "AI agents": agents}
        sections = [found for found in SETTINGS_SECTIONS
                    if found[0] in PAGES and given[found[0]] is not None]
        self.nav = SectionNav(sections, self)
        self.pages = {name: PAGES[name](given[name]) for name, _icon, _fill in sections}
        self.stack = QStackedWidget() if len(self.pages) > 1 else None
        for page in self.pages.values():
            page.setAutoFillBackground(False)
            if self.stack is not None:
                self.stack.addWidget(page)
        self.page = self.pages["Appearance"]
        self.scroll = QScrollArea(self)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.stack or self.page)
        self.scroll.viewport().setAutoFillBackground(False)
        if self.stack is not None:  # with more than one section, the nav is for the keyboard too
            self.stack.setAutoFillBackground(False)
            for item in self.nav.items:
                item.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.footer = DialogFooter(self)
        self.reset_button = self.footer.add_left(DialogButton(RESET, "link"))
        self.ok_button = self.footer.add_right(DialogButton(OK, "primary"))
        self.cancel_button = self.footer.add_right(DialogButton(CANCEL, "secondary"))
        self.ok_button.setDefault(True)
        self.reset_button.clicked.connect(lambda _checked=False: self.page.reset())
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.nav.chosen.connect(self.show_section)
        self.show_section(section if section in self.pages else "Appearance")
        self.previewing = False  # whether its preview of the appearance runs
        self._opened = False
        self.setFixedSize(CLIENT)
        self._place()

    def show_section(self, name):
        """Show the page of the section ``name``: its nav item current, Tab going through its
        controls, then the foot."""
        self.page = self.pages[name]
        if self.stack is not None:
            self.stack.setCurrentWidget(self.page)
        for item in self.nav.items:
            item.current = item.text() == name
            item.update()
        chain = [*self.page.controls(), self.reset_button, self.ok_button, self.cancel_button]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)

    def fit(self, available):
        """Be as high as the screen whose room for windows is ``available`` (a QRect) holds,
        frame and title bar too, but never higher than CLIENT: on a shorter screen, the page
        scrolls, and the nav and the foot stay as they are."""
        handle = self.windowHandle()
        frame = handle.frameMargins() if handle is not None else QMargins()
        room = available.height() - frame.top() - frame.bottom()
        self.setFixedSize(CLIENT.width(), max(2 * DialogFooter.HEIGHT,
                                              min(CLIENT.height(), room)))
        self._place()

    def focusNextPrevChild(self, next):  # noqa: N802, A002 (Qt's names)
        """Tab and Shift+Tab, then, on a short screen, the page scrolled to what has the
        keyboard: QScrollArea follows only a Tab that starts inside it, not one from the
        foot (review: the Background list could have it out of sight)."""
        moved = super().focusNextPrevChild(next)
        focus = self.focusWidget()
        if focus is not None and self.page.isAncestorOf(focus):
            self.scroll.ensureWidgetVisible(focus, 0, 0)
        return moved

    def _place(self):
        """The nav at the left and the page beside it, over the foot."""
        low = self.height() - DialogFooter.HEIGHT
        self.nav.setGeometry(0, 0, NAV, low)
        self.scroll.setGeometry(NAV, 0, self.width() - NAV, low)
        self.footer.setGeometry(0, low, self.width(), DialogFooter.HEIGHT)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._place()

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        client = QRectF(self.rect())
        fill_background(painter, client, self.look.background("dlgBg"),
                        client.adjusted(0, -HEADER, 0, 0))

    def showEvent(self, event):  # noqa: N802
        if not self._opened:
            self.fit(self.screen().availableGeometry())  # first: QDialog centres it next
        super().showEvent(event)
        if self._opened:
            return
        self._opened = True
        if not self.appearance.previewing:
            self.appearance.begin_preview()
            self.previewing = True
        self.keyboard.start()
        # The checked card, before the dialog is active, which would give the first card in
        # Tab's order the focus, checked or not.
        self._focus_first()

    def _focus_first(self):
        """The control the keyboard starts on: the checked card, or the first of the AI
        agents page."""
        page = self.page
        if isinstance(page, AssistantPage):
            # A check box, which shows no focus until the keyboard is used; a list would.
            page.ask_run.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if isinstance(page, AgentsPage):
            page.enable.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if isinstance(page, UnitsPage):
            checked = next((card for card in page.cards.values() if card.isChecked()),
                           next(iter(page.cards.values())))
            checked.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        cards = page.cards
        cards.cards[cards.checked() or next(iter(cards.cards))].setFocus(
            Qt.FocusReason.OtherFocusReason)

    def done(self, result):
        """Close with ``result``, then keep the preview if it is Accepted, else put back what
        it changed: after the dialog has gone, so it never shows the old look. The units the
        Units page chose for new projects are kept with OK, and dropped with Cancel, which
        puts the open project's back if Use for this project changed them."""
        super().done(result)
        accepted = result == QDialog.DialogCode.Accepted
        if self.units is not None:
            (self.units.accept if accepted else self.units.cancel)()
        if self.agents is not None:
            (self.agents.access.accept if accepted else self.agents.access.cancel)()
        if self.assistant is not None:
            (self.assistant.accept if accepted else self.assistant.cancel)()
        self.end_preview(accepted)

    def end_preview(self, keep):
        """End its preview of the appearance, if it runs: keep it, or put it back."""
        if self.previewing:
            self.previewing = False
            self.appearance.end_preview(keep)


def edit(appearance, parent, units=None, section=None, agents=None, assistant=None):
    """Open Settings over ``parent``, showing ``appearance`` and changing it as the person
    does, until they close it. Returns True if they pressed OK. A preview it leaves running,
    if something went wrong, is put back; the dialog is deleted once answered."""
    dialog = SettingsDialog(appearance, parent, units, section, agents, assistant)
    restyle_all(dialog, current())
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.end_preview(False)
        dialog.deleteLater()

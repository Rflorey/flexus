"""Settings (Home ▸ Settings, Ctrl+,), and its one page, Appearance: what it opens showing,
what each control does, everywhere at once, the keyboard's way round it, OK, Cancel and
Reset, the settings each keeps or doesn't, and the 3D view's colour scale and background in
the window's pictures.

Each test drives the real dialog, shown over a real window with a NullViewport (conftest's
``opened``), as a person would: clicks, keys, and lists chosen from. What it checks is what
the app then holds or shows (the Appearance's choice, the widgets, the settings file as
written, the colours the 3D view was given, the ribbon's ticks): never a helper's answer.
The requirements they hold the app to are the U2b spec's, by their ids.
"""

import html
import sys
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import (QAccessible, QHoverEvent, QImage, QKeyEvent, QKeySequence,
                           QMouseEvent)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from flexus.gui import palette, themes
from flexus.gui.qt import appearance_page, icons, settings
from flexus.gui.qt.appearance import KEYS, Appearance, Choice
from flexus.gui.qt.chrome import RibbonButton, shows_ring
from flexus.gui.qt.dialogs import Dialogs
from flexus.gui.qt.look import Look, style_sheet
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.window import MainWindow
from flexus.gui.themes.icons import SETTINGS_SECTIONS

from .allresults import all_results
from .hints import DARK, LIGHT, Hints
from .kept import on_disk
from .null_viewport import NullViewport
from .pictures import (apart, at, look_scale, near, on_screen, pixel, pixels_of, rgb,
                       scale_colours, view_colours)
from .settings_mockup import BASELINES, BOXES
from .test_study import wheel

MOCKUP = Path(__file__).resolve().parents[2] / "docs" / "design" / "mockups" / "Settings.dc.html"
#: The gear of Home ▸ Settings, as the spec draws it (R1.4).
GEAR = ("M8.74 4.54L9.11 2.45L10.89 2.45L11.26 4.54L12.96 5.25L14.71 4.03L15.97 5.29L14.75 7.04"
        "L15.46 8.74L17.55 9.11L17.55 10.89L15.46 11.26L14.75 12.96L15.97 14.71L14.71 15.97"
        "L12.96 14.75L11.26 15.46L10.89 17.55L9.11 17.55L8.74 15.46L7.04 14.75L5.29 15.97"
        "L4.03 14.71L5.25 12.96L4.54 11.26L2.45 10.89L2.45 9.11L4.54 8.74L5.25 7.04L4.03 5.29"
        "L5.29 4.03L7.04 5.25zM10 7.6a2.4 2.4 0 1 0 0 4.8a2.4 2.4 0 1 0 0-4.8z")
#: The 3D view's colours by look and background, as the spec's table has them (§6.2):
#: (background, top, ink, muted, surface).
VIEW_COLOURS = {
    ("daylight", "theme"): ("#E4E9F0", "#FFFFFF", "#111827", "#4B5563", "#FFFFFF"),
    ("daylight", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("daylight", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("drafting", "theme"): ("#F3F1EB", None, "#1C1B18", "#4A473F", "#F7F5F0"),
    ("drafting", "white"): ("#FFFFFF", None, "#1C1B18", "#4A473F", "#FFFFFF"),
    ("drafting", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("graphite", "theme"): ("#121316", "#2C2F35", "#E8EAED", "#A9AFB8", "#1E2024"),
    ("graphite", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("graphite", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("midnight", "theme"): ("#050913", "#17223D", "#E2E8F0", "#94A3B8", "#0E1527"),
    ("midnight", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("midnight", "black"): ("#000000", None, "#E2E8F0", "#94A3B8", "#0E1527"),
}
#: Each look's own colour scale, as the spec names them, and the others' parts (§4.7, D6).
OWN_SCALES = {"daylight": ("viridis", 0.0, 1.0), "drafting": ("cividis", 0.0, 1.0),
              "graphite": ("plasma", 0.12, 1.0), "midnight": ("turbo", 0.08, 0.95)}
SCALE_ITEMS = ["Viridis", "Cividis", "Plasma", "Turbo", "Rainbow"]


# ---- doing as a person does ------------------------------------------------------------------

def cards(dialog):
    return dialog.page.cards.cards


def click(qtbot, widget, where=None):
    """A click of the left button on ``widget``, at ``where`` (a QPointF in its px), or at the
    middle of what takes the click on a card or the switch."""
    if where is None:
        box = getattr(widget, "parts", {}).get("card") or getattr(widget, "box", None)
        where = box.center() if box is not None else None
    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton,
                     pos=where.toPoint() if where is not None else QPoint())


def press(qtbot, key, modifier=Qt.KeyboardModifier.NoModifier):
    """``key`` pressed where the keyboard is, as a person would."""
    qtbot.keyClick(QApplication.focusWidget(), key, modifier)


def choose(qtbot, box, text):
    """Choose ``text`` from the list ``box``, from its open list, with the keyboard there."""
    box.showPopup()
    view = box.view()
    qtbot.waitUntil(view.isVisible, timeout=2000)
    view.setCurrentIndex(view.model().index(box.findText(text), 0))
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not view.isVisible(), timeout=2000)


def items(box):
    return [box.itemText(i) for i in range(box.count())]


def checked(dialog):
    return [name for name, card in cards(dialog).items() if card.isChecked()]


def reachable(dialog):
    """Where Tab takes the keyboard from where it is, round the dialog and back there."""
    start, seen = QApplication.focusWidget(), []
    for _ in range(20):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        seen.append(QApplication.focusWidget())
        if seen[-1] is start:
            break
    return seen


# ---- where it opens from (R1) ------------------------------------------------------------------

def test_settings_is_on_home_between_file_and_help_with_a_gear(window):
    """R1.1, R1.2, R1.4, R1.7 (D1): Home ▸ Settings, its own group between File and Help, a
    gear, Ctrl+,; on no other tab."""
    home = window.ribbon.pages.widget(0)
    assert [group.title for group in home.groups] == ["File", "Settings", "Help"]
    [button] = home.groups[1].buttons
    action = window.settings_action
    assert button.defaultAction() is action and button.icon_name() == "preferences"
    assert (action.text(), action.iconText()) == ("Se&ttings…", "Settings")
    assert action.shortcut() == QKeySequence("Ctrl+,")
    assert action.toolTip() == "Change how Flexus looks (Ctrl+,)"
    assert icons.path("preferences") == GEAR != icons.path("settings")
    others = [other.defaultAction() for index in range(1, window.ribbon.pages.count())
              for other in window.ribbon.pages.widget(index).findChildren(RibbonButton)]
    assert action not in others and action not in window.command_bar.actions()


def test_ctrl_comma_and_the_button_open_settings(window, dialogs, qtbot):
    """R1.3, R1.6: each asks the window's Dialogs, with the window's appearance."""
    given = []
    dialogs.answers = [("settings", lambda appearance: given.append(appearance) or False)] * 2
    [button] = window.ribbon.pages.widget(0).groups[1].buttons
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    with qtbot.waitActive(window):
        window.activateWindow()
    QTest.keySequence(window, QKeySequence("Ctrl+,"))
    assert dialogs.asked == [("settings",), ("settings",)]
    assert given == [window.appearance, window.appearance]


def test_edit_runs_the_dialog_and_ends_its_preview(qtbot, settings, monkeypatch):
    """R1.6, R4.3, §5.3: Dialogs.settings runs Settings over the window: OK keeps what was
    chosen, Cancel puts it back, and an error on the way puts it back and goes on up; the
    dialog is deleted once answered either way."""
    appearance = Appearance(settings, Hints(LIGHT))
    window = MainWindow(dialogs=None, settings=settings, viewports=NullViewport,
                        appearance=appearance)
    qtbot.addWidget(window)
    made = []

    def run_with(steps):
        def run(dialog):
            made.append(dialog)
            assert dialog.parent() is window and dialog.look == window.look
            dialog.show()
            steps(dialog)
            return dialog.result()
        monkeypatch.setattr(SettingsDialog, "exec", run)

    run_with(lambda dialog: (click(qtbot, cards(dialog)["midnight"]), dialog.ok_button.click()))
    assert Dialogs(window).settings(appearance) is True
    kept = on_disk(settings)
    assert kept[KEYS["look"]] == "midnight" and not appearance.previewing
    run_with(lambda dialog: (click(qtbot, cards(dialog)["drafting"]),
                             dialog.cancel_button.click()))
    assert Dialogs(window).settings(appearance) is False
    assert appearance.name == "midnight" and on_disk(settings) == kept

    def fails(dialog):
        click(qtbot, cards(dialog)["graphite"])
        assert appearance.name == "graphite"
        raise RuntimeError("drawn wrong")

    run_with(fails)
    with pytest.raises(RuntimeError, match="drawn wrong"):
        Dialogs(window).settings(appearance)
    assert appearance.name == "midnight" and not appearance.previewing
    assert on_disk(settings) == kept
    qtbot.waitUntil(lambda: not any(shiboken6.isValid(dialog) for dialog in made),
                    timeout=2000)


# ---- the nav (R2) --------------------------------------------------------------------------

def test_only_appearance_is_listed_and_takes_no_focus(opened, qtbot):
    """R2.1–R2.4, D2: one item, the mockup's current one, in the first place: Appearance's
    icon and name. It takes no focus, and a click on it changes nothing."""
    window, dialog = opened()
    [item] = dialog.nav.items
    assert item.text() == "Appearance" and item.current and item.icon == "appearance"
    appearance = dict((name, (path, fill)) for name, path, fill in SETTINGS_SECTIONS)
    assert (icons.path(item.icon), icons.FILLS[item.icon]) == appearance["Appearance"]
    assert at(dialog, item) == BOXES["daylight"]["item"][1]
    assert item.focusPolicy() == Qt.FocusPolicy.NoFocus
    before = window.appearance.choice()
    click(qtbot, item, item.rect().center().toPointF())
    assert item.current and dialog.scroll.widget() is dialog.page
    assert window.appearance.choice() == before and dialog.isVisible()
    # (a dialog given no units to work on, as here, lists Appearance alone; the window's lists
    # Units too: test_units_window.py)
    assert list(settings.PAGES) == ["Appearance", "Units", "Assistant", "AI agents"]


# ---- what it opens showing (R3.1) ----------------------------------------------------------------

@pytest.mark.parametrize("scheme, setup, shown, lists, scale, background", [
    (LIGHT, {}, "daylight", ("Daylight", "Graphite"), 0, 0),  # a new install
    (LIGHT, {"choose": "graphite", "scale": "plasma"}, "graphite", ("Daylight", "Graphite"), 3,
     0),
    (DARK, {"match": True, "light": "drafting", "dark": "midnight", "background": "black"},
     "midnight", ("Drafting", "Midnight"), 0, 2),
    (DARK, {"choose": "drafting", "scale": "rainbow", "background": "white"}, "drafting",
     ("Daylight", "Graphite"), 5, 1),
], ids=["new install", "graphite picked", "matching", "drafting picked"])
def test_the_dialog_opens_showing_the_choice(opened, scheme, setup, shown, lists, scale,
                                            background):
    """R3.1: the look shown checked, picked or matched; Match Windows as it is, its lists
    on only while it is; the 3D view's choices; the first scale named after the look shown.
    The keyboard on the checked card, with no ring."""
    window, dialog = opened(Hints(scheme), **setup)
    page = dialog.page
    match = window.appearance.match
    assert checked(dialog) == [shown] and page.match.isChecked() is match
    assert (page.light.currentText(), page.dark.currentText()) == lists
    assert page.light.isEnabled() is match and page.dark.isEnabled() is match
    assert (page.scale.currentIndex(), page.background.currentIndex()) == (scale, background)
    assert page.scale.itemText(0) == f"Theme default · {themes.theme(shown).dialog['cmapName']}"
    assert QApplication.focusWidget() is cards(dialog)[shown]
    assert not shows_ring(cards(dialog)[shown]) and not dialog.keyboard.on
    assert dialog.look == window.look == Look(shown)


# ---- the theme cards (R3.2) ------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_a_card_shows_its_look_at_once_everywhere(opened, settings, qtbot, name):
    """R3.2b: the window, the dialog and the 3D view take the look at once, as View ▸ Theme
    does; the ribbon's ticks follow; nothing is written until OK."""
    start = "midnight" if name != "midnight" else "daylight"
    window, dialog = opened(choose=start)
    before = on_disk(settings)
    click(qtbot, cards(dialog)[name])
    look = Look(name)
    assert window.appearance.name == name and checked(dialog) == [name]
    assert window.look == dialog.look == dialog.page.look == dialog.footer.look == look
    assert cards(dialog)[name].look == look and dialog.page.match.look == look
    assert QApplication.instance().styleSheet() == style_sheet(look)
    assert window.look_actions[name].isChecked()
    assert window.view.viewport.colors == view_colours(name)
    assert on_disk(settings) == before


def test_a_card_turns_match_windows_off(opened, qtbot):
    """R3.2b, D3: picked while Match Windows is on, a card's look shows, and the switch goes
    off, its lists with it, on the ribbon too."""
    window, dialog = opened()  # a new install: matching
    page = dialog.page
    click(qtbot, cards(dialog)["drafting"])
    assert window.appearance.name == "drafting" and not window.appearance.match
    assert not page.match.isChecked() and not page.light.isEnabled()
    assert not page.dark.isEnabled() and not window.match_action.isChecked()


@pytest.mark.parametrize("setup", [{}, {"choose": "graphite"}], ids=["matching", "picked"])
def test_the_checked_card_clicked_again_changes_nothing(opened, qtbot, setup):
    """R3.2c: radio buttons: a click on the look shown changes nothing, Match Windows on or
    off."""
    window, dialog = opened(**setup)
    before = window.appearance.choice()
    said = []
    window.appearance.choiceChanged.connect(lambda: said.append(True))
    click(qtbot, cards(dialog)[window.appearance.name])
    assert window.appearance.choice() == before and said == []


def test_a_click_beside_a_card_takes_no_card(opened, qtbot):
    """§3.7: a card stands out round its box, for its rings, but only its box takes a click:
    not the gap between two cards, nor the room above one."""
    window, dialog = opened()
    card = cards(dialog)["graphite"]
    box = card.parts["card"]
    for where in (box.topLeft() + QPoint(-3, 20).toPointF(), box.topLeft() + QPoint(40, -3)
                  .toPointF()):
        click(qtbot, card, where)
        assert window.appearance.name == "daylight", where
    click(qtbot, card, box.bottomRight() - QPoint(3, 3).toPointF())  # its description's line
    assert window.appearance.name == "graphite"
    switch = dialog.page.match
    for where in (switch.box.topLeft() - QPoint(2, 0).toPointF(),
                  switch.box.bottomRight() + QPoint(2, 0).toPointF()):
        click(qtbot, switch, where)  # in the margin round it, for its ring
        assert not window.appearance.match and not switch.isChecked(), where


# ---- Match Windows (R3.3, R3.4) ----------------------------------------------------------------

@pytest.mark.parametrize("scheme, shown", [(LIGHT, "daylight"), (DARK, "graphite")])
def test_turning_match_windows_on_shows_windows_modes_choice(opened, qtbot, scheme, shown):
    """R3.3a, D4: the look Windows' mode chooses shows; the lists come on, as they were."""
    window, dialog = opened(Hints(scheme), choose="midnight")
    page = dialog.page
    assert not page.light.isEnabled()
    click(qtbot, page.match)
    assert window.appearance.match and window.appearance.name == shown
    assert page.match.isChecked() and checked(dialog) == [shown]
    assert page.light.isEnabled() and page.dark.isEnabled()
    assert (page.light.currentText(), page.dark.currentText()) == ("Daylight", "Graphite")
    assert window.match_action.isChecked() and window.look == Look(shown)


def test_turning_it_off_keeps_the_look_shown(opened, qtbot):
    """R3.3b: the look matched becomes the one picked; the lists go off, keeping theirs."""
    window, dialog = opened(Hints(DARK), match=True, dark="midnight")
    page = dialog.page
    click(qtbot, page.match)
    assert not window.appearance.match and window.appearance.name == "midnight"
    assert window.appearance.choice().chosen == "midnight" and checked(dialog) == ["midnight"]
    assert not page.light.isEnabled() and page.dark.currentText() == "Midnight"


def test_the_mode_lists_are_off_and_out_of_the_tab_order_while_match_is(opened, qtbot):
    """R3.4a: off, and Tab passes them by, while Match Windows is off; on and reached once it
    is on."""
    window, dialog = opened(choose="graphite")
    page = dialog.page
    assert not page.light.isEnabled() and not page.dark.isEnabled()
    assert page.light not in reachable(dialog) and page.dark not in reachable(dialog)
    click(qtbot, page.match)
    cards(dialog)[window.appearance.name].setFocus()
    path = reachable(dialog)
    assert path.index(page.light) == path.index(page.match) + 1
    assert path.index(page.dark) == path.index(page.light) + 1


def test_a_mode_list_shows_its_look_only_in_its_mode(opened, qtbot):
    """R3.4b: Light chosen in light mode shows at once, the card checked with it; chosen in
    dark mode, it waits for the mode, and nothing changes meanwhile."""
    hints = Hints(LIGHT)
    window, dialog = opened(hints)
    page = dialog.page
    choose(qtbot, page.light, "Drafting")
    assert window.appearance.light == "drafting" and window.appearance.name == "drafting"
    assert checked(dialog) == ["drafting"] and window.look == Look("drafting")
    hints.switch(DARK)
    choose(qtbot, page.light, "Daylight")
    assert window.appearance.light == "daylight" and window.appearance.name == "graphite"
    assert checked(dialog) == ["graphite"] and window.appearance.match
    choose(qtbot, page.dark, "Midnight")
    assert window.appearance.name == "midnight" and checked(dialog) == ["midnight"]


def test_the_mode_lists_offer_only_their_modes_looks(opened):
    """R3.4: by the looks' names, in Settings' order."""
    _, dialog = opened()
    page = dialog.page
    assert items(page.light) == ["Daylight", "Drafting"]
    assert items(page.dark) == ["Graphite", "Midnight"]
    assert [page.light.itemData(i) for i in range(2)] == ["daylight", "drafting"]
    assert [page.dark.itemData(i) for i in range(2)] == ["graphite", "midnight"]


def test_windows_switching_mode_moves_the_open_dialog_with_it(opened, settings):
    """R3.5: with Match Windows on, the app, the dialog and its card follow Windows; the
    switch and lists stay as they are; nothing is written."""
    hints = Hints(LIGHT)
    window, dialog = opened(hints)
    before = on_disk(settings)
    page = dialog.page
    hints.switch(DARK)
    graphite = Look("graphite")
    assert dialog.look == page.look == dialog.footer.look == window.look == graphite
    assert checked(dialog) == ["graphite"]
    assert page.scale.itemText(0) == "Theme default · Plasma"
    assert page.match.isChecked() and page.light.isEnabled()
    assert (page.light.currentText(), page.dark.currentText()) == ("Daylight", "Graphite")
    assert on_disk(settings) == before


def test_windows_switching_mode_changes_nothing_with_match_off(opened):
    """R3.5."""
    hints = Hints(LIGHT)
    window, dialog = opened(hints, choose="drafting")
    hints.switch(DARK)
    assert window.appearance.name == "drafting" and dialog.look == Look("drafting")
    assert checked(dialog) == ["drafting"]


# ---- the 3D view (R3.6, R3.7) ------------------------------------------------------------------

def test_the_scale_list_and_its_first_item_per_look(opened, qtbot):
    """R3.6, R3.6a: the look's own first, named after the look shown, whose name follows the
    look as it changes; the choice made stays."""
    window, dialog = opened(choose="daylight")
    page = dialog.page
    assert items(page.scale) == ["Theme default · Viridis", *SCALE_ITEMS]
    choose(qtbot, page.scale, "Turbo")
    for name in themes.NAMES:
        click(qtbot, cards(dialog)[name])
        own = themes.theme(name).dialog["cmapName"]
        assert items(page.scale) == [f"Theme default · {own}", *SCALE_ITEMS]
        assert page.scale.currentText() == "Turbo" and window.appearance.scale == "turbo"
    assert items(page.background) == ["Theme default", "White, for reports", "Black"]


def test_a_scale_chosen_recolours_the_3d_view_at_once(opened, qtbot):
    """R3.6b: the 3D view takes the scale, and draws again."""
    window, dialog = opened()
    viewport = window.view.viewport
    drawn = len(viewport.calls)
    choose(qtbot, dialog.page.scale, "Plasma")
    assert window.appearance.scale == "plasma"
    assert viewport.colors["scale"] == ("plasma", 0.12, 1.0)
    assert [call[0] for call in viewport.calls[drawn:]] == ["show_model"]


def test_theme_default_follows_the_look_and_a_named_scale_stays(opened, qtbot):
    """R3.6c, D5: the look's own scale is each look's; a scale named is the same in any."""
    window, dialog = opened()
    viewport = window.view.viewport
    for name in themes.NAMES:
        click(qtbot, cards(dialog)[name])
        assert viewport.colors["scale"] == OWN_SCALES[name]
    choose(qtbot, dialog.page.scale, "Rainbow")
    for name in themes.NAMES:
        click(qtbot, cards(dialog)[name])
        assert viewport.colors["scale"] == ("jet", 0.11, 0.89)


@pytest.mark.parametrize("name", themes.NAMES)
@pytest.mark.parametrize("background, label", [("theme", "Theme default"),
                                               ("white", "White, for reports"),
                                               ("black", "Black")])
def test_the_backgrounds_give_the_tables_view_colours(opened, qtbot, name, background, label):
    """R3.7a, D7, §6.2: the 3D view's background, and what is drawn on it, as the table."""
    start = "theme" if background != "theme" else "black"
    window, dialog = opened(choose=name, background=start)
    choose(qtbot, dialog.page.background, label)
    colours = window.view.viewport.colors
    assert window.appearance.background == background
    wanted = dict(zip(("background", "top", "ink", "muted", "surface"),
                      VIEW_COLOURS[name, background], strict=True))
    # The look's own on any background: its force diagrams' colours, its accent, which what
    # is selected is drawn in, its warning colour, for members to look at, and the members'
    # plain lines, their solids and the supports.
    own = ("accent", "warning", "member", "solid", "support")
    diagram = {key: value for key, value in view_colours(name).items()
               if key.startswith("diag") or key in own}
    assert colours == {**wanted, **diagram, "scale": OWN_SCALES[name]}


def test_the_background_leaves_the_views_card_and_its_messages_be(opened, qtbot):
    """R3.7b, D7: the card's own colour and the messages on it are the look's."""
    window, dialog = opened(choose="graphite")
    message = window.view.message
    before = message.palette().color(message.foregroundRole())
    choose(qtbot, dialog.page.background, "White, for reports")
    assert message.palette().color(message.foregroundRole()) == before
    assert window.viewport_card.fill == "vpBg"


def test_where_there_is_no_3d_view_its_words_keep_the_cards_colour(open_window,
                                                                    monkeypatch):
    """R3.7b, D7: a background chosen is the 3D drawing's: the words that say there is none
    stand on the view's card, in the look's muted colour, whatever the background."""
    from flexus.gui.qt.viewport import NoViewport

    monkeypatch.setenv("FLEXUS_VIEWPORT", "none")
    window = open_window(None)
    window.look_actions["graphite"].trigger()
    label = window.view.viewport
    assert isinstance(label, NoViewport)
    for background in ("white", "black", "theme"):
        window.appearance.set_background(background)
        assert label.palette().color(label.foregroundRole()) == window.look.color("muted")


# ---- Reset, OK and Cancel (R3.8–R3.10) ---------------------------------------------------------

@pytest.mark.parametrize("scheme, shown", [(LIGHT, "daylight"), (DARK, "graphite")])
def test_reset_gives_a_new_installs_choice_live(opened, settings, qtbot, scheme, shown):
    """R3.8: at once, and nothing written until OK; the keyboard stays on Reset."""
    window, dialog = opened(Hints(scheme), choose="midnight", scale="turbo",
                            background="black")
    before = on_disk(settings)
    page = dialog.page
    choose(qtbot, page.scale, "Rainbow")
    click(qtbot, dialog.reset_button, dialog.reset_button.rect().center().toPointF())
    assert window.appearance.choice() == Choice(True, None, "daylight", "graphite", "theme",
                                                "theme")
    assert window.appearance.name == shown and checked(dialog) == [shown]
    assert page.match.isChecked() and page.scale.currentIndex() == 0
    assert page.background.currentIndex() == 0 and page.light.isEnabled()
    assert window.view.viewport.colors == view_colours(shown)
    assert on_disk(settings) == before and dialog.isVisible()
    assert QApplication.focusWidget() is dialog.reset_button


def test_ok_keeps_the_choice_for_the_next_start(opened, settings, qtbot):
    """R3.9, §5.1: all six keys, by the names a person's settings file already has them
    under (review: through KEYS, a key renamed passed); a new Appearance reads the same
    choice."""
    hints = Hints(LIGHT)
    window, dialog = opened(hints)
    page = dialog.page
    click(qtbot, cards(dialog)["midnight"])
    choose(qtbot, page.scale, "Cividis")
    choose(qtbot, page.background, "Black")
    click(qtbot, dialog.ok_button, dialog.ok_button.rect().center().toPointF())
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()
    assert on_disk(settings) == {"appearance/match": "false", "appearance/look": "midnight",
                                 "appearance/light": "daylight", "appearance/dark": "graphite",
                                 "appearance/scale": "cividis",
                                 "appearance/background": "black"}
    assert Appearance(settings, hints).choice() == window.appearance.choice()
    assert window.look == Look("midnight") and not window.appearance.previewing


@pytest.mark.parametrize("steps", ["nothing", "undone", "reset"])
def test_ok_with_nothing_changed_writes_nothing(opened, settings, qtbot, steps):
    """R3.9: a new install stays unpinned: opened and OK; a change and its undo; Reset."""
    window, dialog = opened()
    if steps == "undone":
        click(qtbot, cards(dialog)["graphite"])
        choose(qtbot, dialog.page.scale, "Turbo")
        click(qtbot, dialog.page.match)
        choose(qtbot, dialog.page.scale, "Theme default · Viridis")
    elif steps == "reset":
        dialog.reset_button.click()
    dialog.ok_button.click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert on_disk(settings) == {}


@pytest.mark.parametrize("how", ["button", "escape", "close"])
def test_cancel_puts_everything_back(opened, settings, qtbot, how):
    """R3.10: the Cancel button, Escape and closing put back the whole choice, the look, the
    3D view's colours and the ribbon's ticks with it, writing nothing; the dialog has gone
    before the look changes back."""
    window, dialog = opened(choose="graphite", scale="plasma")
    before, kept = window.appearance.choice(), on_disk(settings)
    page = dialog.page
    click(qtbot, cards(dialog)["drafting"])
    click(qtbot, page.match)
    choose(qtbot, page.background, "White, for reports")
    assert window.look == Look("daylight")  # matched, in light mode
    seen = []
    window.appearance.lookChanged.connect(lambda look: seen.append(dialog.isVisible()))
    drawn = len(window.view.viewport.calls)
    if how == "button":
        click(qtbot, dialog.cancel_button, dialog.cancel_button.rect().center().toPointF())
    elif how == "escape":
        press(qtbot, Qt.Key.Key_Escape)
    else:
        dialog.close()
    assert dialog.result() == QDialog.DialogCode.Rejected and not dialog.isVisible()
    assert window.appearance.choice() == before and window.look == Look("graphite")
    assert seen == [False]
    assert window.view.viewport.colors == {**view_colours("graphite"),
                                           "scale": ("plasma", 0.12, 1.0)}
    assert window.look_actions["graphite"].isChecked() and not window.match_action.isChecked()
    assert on_disk(settings) == kept and not window.appearance.previewing
    # The look, the scale and the background came back together: drawn again once.
    assert [call[0] for call in window.view.viewport.calls[drawn:]] == ["show_model"]


def test_cancel_after_windows_switched_gives_the_choices_look_now(opened, qtbot):
    """R3.5, R3.10: matching as it opened, in light mode; a look picked, then Windows dark:
    Cancel matches again, so shows the dark look."""
    hints = Hints(LIGHT)
    window, dialog = opened(hints)
    click(qtbot, cards(dialog)["drafting"])
    hints.switch(DARK)
    assert window.look == Look("drafting")  # picked: Windows doesn't choose now
    click(qtbot, dialog.cancel_button, dialog.cancel_button.rect().center().toPointF())
    assert window.appearance.match and window.look == Look("graphite")
    assert checked(dialog) == ["graphite"]


# ---- the keyboard (R3.11, R3.12) ---------------------------------------------------------------

def test_arrow_keys_home_and_end_move_the_theme_and_wrap(opened, qtbot):
    """R3.11: each key checks the card it goes to and shows its look; round from the last to
    the first and back, which Qt's radio buttons don't; Up and Down as Left and Right."""
    window, dialog = opened(choose="graphite")
    for key, shown in ((Qt.Key.Key_Right, "midnight"), (Qt.Key.Key_Right, "daylight"),
                       (Qt.Key.Key_Left, "midnight"), (Qt.Key.Key_Up, "graphite"),
                       (Qt.Key.Key_Down, "midnight"), (Qt.Key.Key_Down, "daylight"),
                       (Qt.Key.Key_Up, "midnight"), (Qt.Key.Key_Home, "daylight"),
                       (Qt.Key.Key_End, "midnight"), (Qt.Key.Key_Left, "graphite")):
        press(qtbot, key)
        assert window.appearance.name == shown and checked(dialog) == [shown], key
        assert QApplication.focusWidget() is cards(dialog)[shown] and dialog.isVisible()
        assert not window.appearance.match


def test_a_held_arrow_key_passes_over_repeats_that_waited_for_a_look(opened, qtbot,
                                                                      monkeypatch):
    """Risk 2: a key held down repeats faster than a look is drawn; a repeat that waited
    while the last look was drawn is passed over, so the look stops with the key. A repeat
    that comes in its own time moves on, as any key does."""
    window, dialog = opened(choose="daylight")
    clock = [100.0]
    monkeypatch.setattr(dialog.page.cards, "clock", lambda: clock[0])

    def held():  # Right, repeating as a key held down does
        QApplication.sendEvent(QApplication.focusWidget(), QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier, "", True))

    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
    assert window.appearance.name == "drafting"
    held()
    assert window.appearance.name == "drafting"  # waited: passed over
    clock[0] += 0.033  # the next repeat, in its own time
    held()
    assert window.appearance.name == "graphite"
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)  # pressed again: never
    assert window.appearance.name == "midnight"  # passed over


@pytest.mark.parametrize("match", [False, True])
def test_the_tab_order(opened, match):
    """R3.11: the cards, at the checked one, then the switch, Light and Dark while Match
    Windows is on, the scale, the background, Reset, OK, Cancel, and round again; Shift+Tab
    back. The nav and the scroll area take none."""
    window, dialog = opened(**({} if match else {"choose": "drafting"}))
    page = dialog.page
    start = cards(dialog)[window.appearance.name]
    wanted = [page.match, *([page.light, page.dark] if match else []), page.scale,
              page.background, dialog.reset_button, dialog.ok_button, dialog.cancel_button,
              start]
    assert QApplication.focusWidget() is start
    assert reachable(dialog) == wanted
    for widget in reversed(wanted[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab,
                       Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is widget
    assert dialog.scroll.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_tab_comes_back_to_the_checked_card_however_it_was_checked(opened, qtbot):
    """The cards' one stop for Tab is the checked card, also after the switch checks another
    (review: Shift+Tab went back to the card that last had the keyboard, where Space then
    picked it and turned Match Windows off)."""
    window, dialog = opened(choose="midnight")
    press(qtbot, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is dialog.page.match
    press(qtbot, Qt.Key.Key_Space)  # Match Windows on: Windows' light mode shows Daylight
    assert window.appearance.name == "daylight"
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab,
                   Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is cards(dialog)["daylight"]


def shift_tab(times=1):
    """Shift+Tab, ``times`` times, where the keyboard is."""
    for _ in range(times):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab,
                       Qt.KeyboardModifier.ShiftModifier)


@pytest.mark.parametrize("how", ["switch", "reset", "windows", "beside"])
def test_space_where_the_keyboard_comes_back_to_the_cards_keeps_the_choice(opened, qtbot,
                                                                         how):
    """R3.11: the four ways review found to leave the keyboard on a card that isn't checked,
    where Space then picked its look and turned Match Windows off: Match Windows turned on
    at the switch, then Shift+Tab back; Reset, then Shift+Tab back; Windows changing mode
    while a card has the keyboard; and a click beside a card, in the margin left for its
    rings. Each time the keyboard is on the checked card, where Space changes nothing."""
    hints = Hints(LIGHT)
    if how == "switch":
        window, dialog = opened(hints, choose="graphite")
        press(qtbot, Qt.Key.Key_Tab)
        press(qtbot, Qt.Key.Key_Space)  # Match Windows on: light mode, so Daylight
        shift_tab()
    elif how == "reset":
        window, dialog = opened(hints, choose="midnight")
        dialog.reset_button.setFocus(Qt.FocusReason.TabFocusReason)
        press(qtbot, Qt.Key.Key_Return)  # a new install's choice: Daylight, matched
        shift_tab(6)  # the background, the scale, Dark, Light, the switch, the cards
    elif how == "windows":
        window, dialog = opened(hints)  # matching: Daylight, the keyboard on its card
        hints.switch(DARK)  # Graphite now, checked as the keyboard stays on the cards
    else:
        window, dialog = opened(hints)
        box = cards(dialog)["graphite"].parts["card"]
        click(qtbot, cards(dialog)["graphite"], box.topLeft() + QPointF(-3, 20))
    shown = window.appearance.name
    assert window.appearance.match and checked(dialog) == [shown]
    assert QApplication.focusWidget() is cards(dialog)[shown]
    press(qtbot, Qt.Key.Key_Space)
    assert window.appearance.match and window.appearance.name == shown


def test_on_a_short_screen_tab_from_the_foot_scrolls_back_to_the_cards(opened):
    """R3.14: with the page scrolled to its foot, Tab from Cancel goes round to the checked
    card and scrolls the page back to all of it (review: it stayed half out of sight, as a
    QScrollArea follows only a Tab that starts inside it)."""
    window, dialog = opened(choose="graphite")
    dialog.fit(QRect(0, 0, 1200, 400))
    bar = dialog.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    assert bar.value() > 100
    dialog.cancel_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(dialog.cancel_button, Qt.Key.Key_Tab)
    focus = QApplication.focusWidget()
    assert focus is cards(dialog)["graphite"]
    view = dialog.scroll.viewport()
    top = focus.mapTo(view, QPoint(0, 0)).y()
    assert 0 <= top and top + focus.height() <= view.height()


def test_on_a_short_screen_tab_scrolls_to_what_it_reaches(opened):
    """With the page cut short, Shift+Tab from Reset reaches the Background list and scrolls
    it into view (review: it stayed out of sight while Up and Down changed it)."""
    window, dialog = opened()
    dialog.fit(QRect(0, 0, 1200, 470))
    dialog.reset_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(dialog.reset_button, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    focus = QApplication.focusWidget()
    assert focus is dialog.page.background
    view = dialog.scroll.viewport()
    top = focus.mapTo(view, QPoint(0, 0)).y()
    assert 0 <= top and top + focus.height() <= view.height()


def move(widget, pos):
    """The pointer moved to ``pos`` over ``widget``, as the platform tells a widget that
    tracks it (the offscreen platform's QTest.mouseMove doesn't always)."""
    QApplication.sendEvent(widget, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def test_beside_a_card_neither_the_pointer_nor_a_click_acts(opened, qtbot):
    """A card and the switch stand out round their boxes for their rings: in that margin the
    pointer is an arrow and a press gives no keyboard; over the box, a hand (review)."""
    window, dialog = opened(choose="daylight")
    for control in (cards(dialog)["graphite"], dialog.page.match):
        beside = QPoint(control.width() // 2, control.height() - 1)
        inside = QPoint(control.width() // 2, control.height() // 2)
        assert not control.hitButton(beside) and control.hitButton(inside)
        move(control, beside)
        assert control.cursor().shape() == Qt.CursorShape.ArrowCursor
        QTest.mousePress(control, Qt.MouseButton.LeftButton, pos=beside)
        QTest.mouseRelease(control, Qt.MouseButton.LeftButton, pos=beside)
        assert not control.hasFocus()
        move(control, inside)
        assert control.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert window.appearance.name == "daylight" and not window.appearance.match


def test_space_toggles_the_switch_and_enter_is_ok(opened, settings, qtbot):
    """R3.11: Space on the switch turns Match Windows on and off; Enter anywhere else than a
    button is OK; on Reset or Cancel, Enter is that button."""
    window, dialog = opened(choose="graphite")
    press(qtbot, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is dialog.page.match
    press(qtbot, Qt.Key.Key_Space)
    assert window.appearance.match and dialog.page.match.isChecked()
    press(qtbot, Qt.Key.Key_Space)
    assert not window.appearance.match and window.appearance.name == "daylight"  # as matched
    press(qtbot, Qt.Key.Key_Space)
    press(qtbot, Qt.Key.Key_Return)  # on the switch: OK
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()
    assert on_disk(settings)[KEYS["match"]] == "true"


def test_enter_on_reset_or_cancel_presses_it(opened, qtbot):
    """R3.11: the Windows way: Enter presses the button that has the keyboard."""
    window, dialog = opened(choose="midnight")
    dialog.reset_button.setFocus(Qt.FocusReason.TabFocusReason)
    press(qtbot, Qt.Key.Key_Return)
    assert window.appearance.match and dialog.isVisible()
    dialog.cancel_button.setFocus(Qt.FocusReason.TabFocusReason)
    press(qtbot, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert window.appearance.name == "midnight" and not window.appearance.match


def test_escape_closes_an_open_list_first_then_cancels(opened, qtbot):
    """R3.11."""
    window, dialog = opened(choose="drafting")
    box = dialog.page.scale
    box.setFocus(Qt.FocusReason.TabFocusReason)
    press(qtbot, Qt.Key.Key_Space)
    qtbot.waitUntil(box.view().isVisible, timeout=2000)
    qtbot.keyClick(box.view(), Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not box.view().isVisible(), timeout=2000)
    assert dialog.isVisible() and QApplication.focusWidget() is box
    press(qtbot, Qt.Key.Key_Escape)
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Rejected


def test_up_and_down_change_a_closed_list_at_once(opened, qtbot):
    """R3.11, §3.11: a list with the keyboard in the accent's border, as the app's; Up and
    Down change the scale, then the background, each live."""
    window, dialog = opened()
    page = dialog.page
    x, y, w, _ = at(dialog, page.scale)
    top = (x + w // 2, y + page.scale.MARGIN)  # its border's top, which shows the focus
    assert near(pixel(dialog.grab().toImage(), *top), window.look.color("border"), 0)
    page.scale.setFocus(Qt.FocusReason.TabFocusReason)
    assert near(pixel(dialog.grab().toImage(), *top), window.look.color("accent"), 0)
    for key, scale in ((Qt.Key.Key_Down, "viridis"), (Qt.Key.Key_Down, "cividis"),
                       (Qt.Key.Key_Up, "viridis")):
        press(qtbot, key)
        assert window.appearance.scale == scale and not page.scale.view().isVisible()
        assert window.view.viewport.colors["scale"] == themes.SCALES[scale][1]
    page.background.setFocus(Qt.FocusReason.TabFocusReason)
    press(qtbot, Qt.Key.Key_Down)
    assert window.appearance.background == "white"
    assert window.view.viewport.colors["background"] == "#FFFFFF"


def test_the_light_and_dark_row_shows_match_windows_as_it_turns(opened, qtbot):
    """§3.8: on the screen, the row of Light and Dark comes on as Match Windows does, and
    fades as it goes off, where the look shown stays the same, so nothing else asks the
    page to paint again (review: its words stayed as they were)."""
    window, dialog = opened(choose="daylight")
    look = window.look
    x, _, base = BASELINES["daylight"]["light.label"]
    muted = look.color("muted")
    for on in (True, False):
        click(qtbot, dialog.page.match)
        assert window.appearance.match is on and window.look == look
        shown = on_screen(dialog)
        behind = pixel(shown, x - 4, base - 6)
        ink = max((pixel(shown, i, j) for i in range(x, x + 30) for j in range(base - 12, base)),
                  key=lambda found: apart(found, behind))
        faded = tuple(round(b + 0.55 * (m - b)) for m, b in zip(
            (muted.red(), muted.green(), muted.blue()), behind, strict=True))
        assert near(ink, muted if on else faded, 12), (on, ink)


def test_the_wheel_changes_a_list_only_once_it_has_the_focus(opened, qtbot):
    """R3.12: scrolling over a list changes nothing until it has been clicked into."""
    window, dialog = opened(background="white")
    box = dialog.page.background
    assert box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    wheel(box)  # up: to the item before
    assert window.appearance.background == "white" and box.currentIndex() == 1
    box.setFocus()
    qtbot.waitUntil(box.hasFocus, timeout=1000)
    wheel(box)
    assert box.currentIndex() == 0 and window.appearance.background == "theme"


def ring_at(dialog, x, y):
    """The pixel at (x, y) as the dialog shows it, last painted: a ring that a change should
    have painted or taken away, but didn't ask to be, shows as it was (review)."""
    return pixel(on_screen(dialog), x, y)


def test_the_ring_shows_after_a_key_and_hides_after_a_click(opened, qtbot):
    """§3.11, D8: none as the dialog opens, though the checked card has the keyboard; after
    a key, round what has it, 2 px of the accent 2 px out from the switch and a card's ring;
    gone after a click, until the next key."""
    window, dialog = opened(choose="graphite")
    look = window.look
    accent = look.color("accent")
    sx, sy, _, sh = BOXES["graphite"]["switch"][1]
    tx, ty, _, th = BOXES["graphite"]["card.graphite.thumb"][1]
    switch_ring, card_ring = (sx - 3, sy + sh // 2), (tx - 5, ty + th // 2)
    assert QApplication.focusWidget() is cards(dialog)["graphite"]
    assert not near(ring_at(dialog, *card_ring), accent, 40)
    press(qtbot, Qt.Key.Key_Tab)
    assert near(ring_at(dialog, *switch_ring), accent)
    assert not near(ring_at(dialog, *card_ring), accent, 40)
    press(qtbot, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert near(ring_at(dialog, *card_ring), accent)
    click(qtbot, cards(dialog)["graphite"])  # the pointer: the ring goes
    assert QApplication.focusWidget() is cards(dialog)["graphite"]
    assert not near(ring_at(dialog, *card_ring), accent, 40)
    press(qtbot, Qt.Key.Key_Shift)  # a modifier alone isn't the keyboard in use
    assert not near(ring_at(dialog, *card_ring), accent, 40)
    press(qtbot, Qt.Key.Key_Right)  # the next card, with its ring
    mx, my, _, mh = BOXES["graphite"]["card.midnight.thumb"][1]
    assert near(ring_at(dialog, mx - 5, my + mh // 2), Look("midnight").color("accent"))


def test_the_footer_buttons_show_their_ring_inside_them(opened, qtbot):
    """D8: Reset's and Cancel's ring in the accent, just inside them; OK's in the colour on
    the accent, 2 px in. A click on the page takes it away, the keyboard staying put."""
    window, dialog = opened(choose="daylight")
    look = window.look
    for _ in range(3):  # the switch, the scale, the background
        press(qtbot, Qt.Key.Key_Tab)
    for button, inset, color in ((dialog.reset_button, 1, "accent"),
                                 (dialog.ok_button, 3, "onAccent"),
                                 (dialog.cancel_button, 1, "accent")):
        press(qtbot, Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is button
        bx, by, _, bh = at(dialog, button)
        assert near(ring_at(dialog, bx + inset, by + bh // 2), look.color(color)), button.text()
        click(qtbot, dialog.page, QPoint(300, 12).toPointF())  # bare page: no focus there
        assert QApplication.focusWidget() is button
        assert not near(ring_at(dialog, bx + inset, by + bh // 2), look.color(color), 40)


def pointer_over(button, under):
    """The pointer onto ``button`` or off it, as the platform tells a widget: it is marked
    under the pointer, or not, and sent the hover's event."""
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, under)
    middle = QPointF(button.rect().center())
    QApplication.sendEvent(button, QHoverEvent(
        QEvent.Type.HoverEnter if under else QEvent.Type.HoverLeave,
        middle if under else QPointF(-1, -1), QPointF(button.mapToGlobal(middle)),
        QPointF(-1, -1) if under else middle))


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_footer_buttons_light_up_under_the_pointer(opened, qtbot, name):
    """D8: under the pointer, visibly in every look: OK a shade darker in a light look and
    lighter in a dark one, as Run, and pressed darker still; Cancel on the border's colour,
    as the alternate panel colour is the foot's own in a light look (review: it looked
    hollow there) and the field's own in a dark one; Reset on the soft accent. The mockup
    draws none of it. Read off the screen as the pointer comes and goes, so a button that
    doesn't paint again then fails (review)."""
    window, dialog = opened(choose=name)
    look = window.look
    accent = look.color("accent")
    hover = accent.lighter(108) if look.dark else accent.darker(106)
    for button, wanted in ((dialog.reset_button, look.color("accentSoft")),
                           (dialog.cancel_button, look.color("border")),
                           (dialog.ok_button, hover)):
        x, y, _, h = at(dialog, button)
        before = pixel(on_screen(dialog), x + 4, y + h // 2)
        # Under the pointer, as Qt marks a widget the pointer enters and tells it (the
        # offscreen platform's pointer doesn't always tell).
        pointer_over(button, True)
        lit = pixel(on_screen(dialog), x + 4, y + h // 2)
        pointer_over(button, False)
        assert near(lit, wanted, 1), button.text()
        assert max(abs(a - b) for a, b in zip(lit, before, strict=True)) >= 6, button.text()
        assert pixel(on_screen(dialog), x + 4, y + h // 2) == before, button.text()
    ok = dialog.ok_button
    x, y, _, h = at(dialog, ok)
    QTest.mousePress(ok, Qt.MouseButton.LeftButton, pos=QPoint(4, h // 2))
    assert ok.isDown()
    assert near(pixel(on_screen(dialog), x + 4, y + h // 2), accent.darker(112), 1)
    QTest.mouseRelease(ok, Qt.MouseButton.LeftButton, pos=QPoint(-40, h // 2))  # let go off it
    assert dialog.isVisible()  # not pressed after all


def test_ok_stays_the_accent_button_whatever_has_the_focus(opened, qtbot):
    """§3.11: drawn by their roles: Cancel with the keyboard is still on the field, OK still
    in the accent, though Qt makes the button with the keyboard the default."""
    window, dialog = opened(choose="daylight")
    look = window.look
    dialog.cancel_button.setFocus(Qt.FocusReason.TabFocusReason)
    assert dialog.cancel_button.isDefault()  # Qt's own rule
    image = dialog.grab().toImage()
    cx, cy, cw, ch = at(dialog, dialog.cancel_button)
    ox, oy, ow, oh = at(dialog, dialog.ok_button)
    assert near(pixel(image, cx + 6, cy + ch // 2), look.color("field"), 0)
    assert near(pixel(image, ox + 6, oy + oh // 2), look.color("accent"), 0)


# ---- the size, the names (R3.13, R3.14) ---------------------------------------------------------

def test_the_dialog_is_the_mockups_size_and_scrolls_on_a_short_screen(opened):
    """R3.14: 958 by 598 px, fixed; on a screen too short for it, as high as there is room,
    the page scrolling under a nav and a foot that stay put."""
    window, dialog = opened()
    assert dialog.size() == QSize(958, 598) == dialog.minimumSize() == dialog.maximumSize()
    assert dialog.scroll.verticalScrollBar().maximum() == 0
    assert dialog.windowFlags() & Qt.WindowType.MSWindowsFixedSizeDialogHint
    dialog.fit(QRect(0, 0, 1200, 500))
    frame = dialog.windowHandle().frameMargins()
    assert dialog.height() == 500 - frame.top() - frame.bottom() < 598
    assert dialog.scroll.verticalScrollBar().maximum() > 0
    assert at(dialog, dialog.footer)[1:] == (dialog.height() - 56, 958, 56)
    assert at(dialog, dialog.nav) == (0, 0, 208, dialog.height() - 56)
    dialog.fit(QRect(0, 0, 1600, 1200))
    assert dialog.size() == QSize(958, 598)
    assert dialog.scroll.verticalScrollBar().maximum() == 0


def test_names_and_roles(opened):
    """R3.13: what a screen reader says of each control, whose words are painted."""
    window, dialog = opened()
    page = dialog.page

    def described(widget):
        found = QAccessible.queryAccessibleInterface(widget)
        return (found.role(), found.text(QAccessible.Text.Name),
                found.text(QAccessible.Text.Description))

    role = QAccessible.Role
    for theme in themes.themes():
        assert described(cards(dialog)[theme.name]) == (role.RadioButton, theme.label,
                                                        theme.description)
    assert described(page.cards)[1] == "Theme"
    assert described(page.match) == (role.CheckBox, appearance_page.MATCH,
                                     appearance_page.MATCH_NOTE)
    for box, name in ((page.light, "Light"), (page.dark, "Dark"),
                      (page.scale, "Result colour scale"), (page.background, "Background")):
        # Qt names a list by its label everywhere but Linux, where it gives the list's
        # value as its name and the label through a relation, as the platform expects.
        said = box.currentText() if sys.platform.startswith("linux") else name
        assert box.accessibleName() == name
        assert described(box)[:2] == (role.ComboBox, said)
    for button, name in ((dialog.reset_button, "Reset to defaults"), (dialog.ok_button, "OK"),
                         (dialog.cancel_button, "Cancel")):
        assert described(button)[:2] == (role.Button, name)
    assert described(page)[1:] == ("Appearance", appearance_page.INTRO)
    assert dialog.windowTitle() == "Settings"


def test_the_title_bar_is_coloured_after_each_change(opened, title_bars, qtbot):
    """L1, §3.1: as it opens, and after each change of look, in the look's title colour,
    Midnight's laid over the dialog's own, as Windows takes one colour."""
    window, dialog = opened()
    assert (dialog, "#eef1f5", "#111827", "#dce2ea", False) in title_bars
    del title_bars[:]
    click(qtbot, cards(dialog)["midnight"])
    qtbot.waitUntil(lambda: (dialog, "#090e1b", "#e2e8f0", "#1e2a45", True) in title_bars,
                    timeout=1000)
    assert (window, "#080c17", "#e2e8f0", "#1e2a45", True) in title_bars


def test_the_pages_texts_are_the_mockups():
    """§3.5: every word the dialog shows is the mockup's, as it has it."""
    page = html.unescape(MOCKUP.read_text(encoding="utf-8"))
    words = [appearance_page.TITLE, appearance_page.INTRO, appearance_page.THEME,
             appearance_page.ALSO, appearance_page.MATCH, appearance_page.MATCH_NOTE,
             appearance_page.LIGHT, appearance_page.DARK, appearance_page.VIEW,
             appearance_page.SCALE, appearance_page.BACKGROUND, settings.TITLE, settings.RESET,
             settings.OK, settings.CANCEL, themes.BACKGROUND_DEFAULT,
             *(label for label, _ in themes.BACKGROUNDS.values()),
             *(label for label, _ in themes.SCALES.values())]
    for text in words:
        assert f">{text}<" in page or f">{text}\n" in page, text
    assert "<option>Theme default · {{ t.cmapName }}</option>" in page


# ---- the 3D view's pictures (R3.6b, R3.7c) -------------------------------------------------------

def solved(window, name="Portal frame (2D)"):
    window.new_example(name)
    window.run_all()
    assert all_results(window) is not None
    return window


@pytest.mark.parametrize("background, colour", [("white", "#FFFFFF"), ("black", "#000000")])
def test_a_saved_picture_has_the_background_chosen(picture_window, dialogs, tmp_path,
                                                   background, colour):
    """R3.7c, D7: Results ▸ Image saves the view on White, for reports, or on Black."""
    window = solved(picture_window)
    window.look_actions["graphite"].trigger()
    window.appearance.set_background(background)
    path = tmp_path / f"{background}.png"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save_image()
    saved = QImage(str(path))
    corners = [(0, 0), (saved.width() - 1, 0), (saved.width() // 2, saved.height() - 1)]
    for x, y in corners:
        assert near(pixel(saved, x, y), colour, 2), (x, y)
    shown = rgb(window.view.viewport.image)
    assert near(tuple(int(c) for c in shown[0, 0]), colour, 2)


def test_results_are_drawn_in_the_scale_chosen(picture_window):
    """R3.6b: Plasma, its top end where the beam sags most, and none of the Tk app's ramp
    or of Daylight's own scale's ends."""
    window = solved(picture_window)
    window.appearance.set_scale("plasma")
    picture = rgb(window.view.viewport.image)
    drawing = picture[:, :int(0.84 * picture.shape[1])]
    plasma = scale_colours(("plasma", 0.12, 1.0))
    assert pixels_of(plasma[-1], drawing, tolerance=30) > 20
    # Plasma's yellow top passes near Viridis's: its purple foot and its teal middle don't. The
    # edge of a label over a support can blend to one of them, for a pixel or two.
    for other in (palette.RAMP[0], palette.RAMP[-1], *look_scale("daylight", 3)[:2]):
        assert pixels_of(other, drawing, tolerance=20) < 5, other
    window.appearance.set_scale(themes.THEME_DEFAULT)
    drawing = rgb(window.view.viewport.image)[:, :drawing.shape[1]]
    assert pixels_of(look_scale("daylight", 3)[1], drawing, tolerance=20) > 20

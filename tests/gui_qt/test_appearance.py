"""Which look the app shows: Match Windows, which a new install starts with, following
Windows' light and dark mode; a look picked on the View tab, which turns it off; what is
kept from one start to the next; and the window drawn in the look shown, with every window
it opens over it, title bars and all."""

import math

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFontInfo
from PySide6.QtWidgets import QApplication, QMessageBox

from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.jobs import ProgressDialog
from flexus.gui.qt.look import Look, current, style_sheet
from flexus.gui.qt.study import StudySettingsDialog, values_of
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport

LIGHT, DARK, UNKNOWN = Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Unknown
#: The title bars in each look, as the mockups have them: the caption in the window's
#: background, Midnight's under its glows, which is the Settings mockup's dialog's title
#: colour too, but for Midnight's see-through, which a title bar can't be; the title in the
#: text's colour; the border; and whether the caption buttons are dark.
TITLE_BARS = {"daylight": ("#eef1f5", "#111827", "#dce2ea", False),
              "drafting": ("#e9e6df", "#1c1b18", "#d3cec3", False),
              "graphite": ("#141518", "#e8eaed", "#33363c", True),
              "midnight": ("#080c17", "#e2e8f0", "#1e2a45", True)}


class Hints(QObject):
    """Stands in for Qt's style hints: Windows' mode, which a test switches."""

    colorSchemeChanged = Signal(Qt.ColorScheme)

    def __init__(self, scheme=LIGHT):
        super().__init__()
        self.scheme = scheme

    def colorScheme(self):  # noqa: N802 (Qt's name)
        return self.scheme

    def switch(self, scheme):
        self.scheme = scheme
        self.colorSchemeChanged.emit(scheme)


def test_a_new_install_matches_windows_with_daylight_and_graphite(settings):
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    assert appearance.match and appearance.name == "daylight"
    shown = []
    appearance.lookChanged.connect(shown.append)
    hints.switch(DARK)
    assert appearance.name == "graphite" and shown == [Look("graphite")]
    hints.switch(DARK)  # no change, no new look
    assert shown == [Look("graphite")]


def test_where_qt_cant_tell_windows_mode_it_counts_as_light(settings):
    assert Appearance(settings, Hints(UNKNOWN)).name == "daylight"


def test_picking_a_look_turns_match_windows_off_and_is_kept(settings):
    hints = Hints(DARK)
    appearance = Appearance(settings, hints)
    appearance.choose("drafting")
    assert not appearance.match and appearance.name == "drafting"
    hints.switch(LIGHT)
    assert appearance.name == "drafting"  # Windows no longer chooses
    later = Appearance(settings, Hints(DARK))
    assert later.name == "drafting" and not later.match
    with pytest.raises(ValueError):
        appearance.choose("neon")


def test_match_windows_with_looks_of_ones_own(settings):
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    appearance.set_match(True, light="drafting", dark="midnight")
    assert appearance.name == "drafting"
    hints.switch(DARK)
    assert appearance.name == "midnight"
    appearance.set_match(True, light="graphite")  # a dark look can't be the light one
    assert appearance.light == "drafting"
    appearance.set_match(False)  # what shows stays
    assert not appearance.match and appearance.name == "midnight"
    later = Appearance(settings, Hints(LIGHT))
    assert (later.match, later.chosen, later.light, later.dark) == (
        False, "midnight", "drafting", "midnight")


@pytest.mark.parametrize("scheme, shown, looks, later", [
    (LIGHT, "daylight", {"light": "drafting"}, "drafting"),
    (DARK, "graphite", {"dark": "midnight"}, "midnight")], ids=["light", "dark"])
def test_match_windows_turned_off_with_looks_for_later_keeps_the_look_shown(settings, scheme,
                                                                            shown, looks,
                                                                            later):
    """As Settings ▸ Appearance will turn it off, with the looks it is to show once on
    again."""
    appearance = Appearance(settings, Hints(scheme))
    changed = []
    appearance.lookChanged.connect(changed.append)
    appearance.set_match(False, **looks)
    assert not appearance.match and appearance.name == shown and changed == []
    appearance.set_match(True)
    assert appearance.name == later and changed == [Look(later)]


def test_reset_goes_back_to_how_a_new_install_starts(settings):
    appearance = Appearance(settings, Hints(DARK))
    appearance.set_match(True, dark="midnight")
    appearance.choose("drafting")
    appearance.reset()
    assert appearance.match and (appearance.light, appearance.dark) == ("daylight", "graphite")
    assert appearance.name == "graphite" and appearance.chosen is None


def test_settings_that_make_no_sense_give_what_a_new_install_has(settings):
    """The settings hold whatever someone edits into them."""
    for key, value in (("appearance/match", "perhaps"), ("appearance/look", "neon"),
                       ("appearance/light", "midnight"), ("appearance/dark", 7)):
        settings.setValue(key, value)
    appearance = Appearance(settings, Hints(LIGHT))
    assert appearance.match and (appearance.light, appearance.dark) == ("daylight", "graphite")
    assert appearance.name == "daylight"


def test_nothing_is_kept_without_settings():
    appearance = Appearance(None, Hints(LIGHT))
    appearance.choose("midnight")
    assert appearance.name == "midnight"


# ---- the window -----------------------------------------------------------------------------

def test_view_theme_draws_the_window_in_the_look_picked(window):
    window.look_actions["graphite"].trigger()
    assert window.look == Look("graphite") and not window.appearance.match
    assert window.look_actions["graphite"].isChecked() and not window.match_action.isChecked()
    assert QApplication.instance().styleSheet() == style_sheet(Look("graphite"))
    scene = themes.theme("graphite").scene
    assert window.view.viewport.colors["background"] == scene["bg"][0]
    assert window.view.viewport.colors["ink"] == scene["text"]
    assert window.command_bar.look == window.ribbon.look == window.status_bar.look == Look(
        "graphite")


def test_view_theme_match_windows_follows_windows_again(window):
    window.look_actions["midnight"].trigger()
    window.match_action.trigger()
    assert window.appearance.match and window.match_action.isChecked()
    assert window.look == Look(window.appearance.name)  # offscreen, light: Daylight
    assert window.look_actions[window.appearance.name].isChecked()


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_fonts_follow_the_look(window, name):
    """Drafting's are IBM Plex Sans: a change of look reaches every widget, those made
    before it too. The status bar's message is in its small size, as its items are: 12 px,
    as Qt draws Drafting's 11.5 too."""
    window.look_actions[name].trigger()
    wanted = list(themes.theme(name).families("ui"))
    assert window.font().families() == wanted
    assert window.view.bar.font().families() == wanted
    assert window.results_panel.summary.font().families() == wanted
    assert window.message.font().families() == wanted
    small = math.floor(themes.theme(name).token("fsSm") + 0.5)  # drawn at whole px
    assert QFontInfo(window.message.font()).pixelSize() == small == 12
    assert QFontInfo(window.units.label.font()).pixelSize() == small


def near(found, wanted):
    """Whether two colours are the same but for the smoothing of what is drawn."""
    return all(abs(a - b) <= 2 for a, b in zip(found.getRgb()[:3], wanted.getRgb()[:3],
                                               strict=True))


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_window_and_the_app_have_the_mark_in_the_looks_colours(window, name):
    """As the title bar and the taskbar show it: the mockups' mark in the look's accent, with
    the F in the colour on the accent."""
    window.look_actions[name].trigger()
    theme = themes.theme(name)
    for icon in (window.windowIcon(), QApplication.windowIcon()):
        image = icon.pixmap(40, 40).toImage()
        assert near(image.pixelColor(36, 36), QColor(theme.token("accent")))
        assert near(image.pixelColor(13, 20), QColor(theme.token("onAccent")))  # the F's stem


def test_the_window_opens_in_the_look_it_closed_in(qtbot, dialogs, settings):
    first = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport)
    qtbot.addWidget(first)
    first.look_actions["graphite"].trigger()
    assert first.close()
    later = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport)
    qtbot.addWidget(later)
    assert later.look == Look("graphite") and later.look_actions["graphite"].isChecked()
    assert not later.appearance.match and not later.match_action.isChecked()


def gutters(window):
    """The window's gutters as drawn: beside the Browser, and under the 3D view."""
    return (window.middle.x() - window.browser.geometry().right() - 1,
            window.bottom.y() - window.viewport_card.geometry().bottom() - 1)


def test_a_window_opened_in_another_look_than_it_closed_in_has_that_looks_gutters(
        qtbot, dialogs, settings):
    """Match Windows on, as on a new install: closed while Windows was dark, in Graphite,
    whose gutters are 4 px, and opened again while it is light, in Daylight, whose are 8."""
    for scheme, name in ((DARK, "graphite"), (LIGHT, "daylight")):
        window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                            appearance=Appearance(settings, Hints(scheme)))
        qtbot.addWidget(window)
        with qtbot.waitExposed(window):
            window.show()
        assert window.look == Look(name)
        wanted = (themes.theme(name).token("gutter"),) * 2
        qtbot.waitUntil(lambda window=window, wanted=wanted: gutters(window) == wanted,
                        timeout=1000)
        assert window.close()


def test_every_window_the_app_opens_has_its_title_bar_in_the_look(open_window, title_bars,
                                                                   qtbot):
    """As it opens, and again as the look changes while it is open: the main window's, and
    those of the help, a box, the study's settings and the progress window over it."""
    window = open_window(NullViewport)
    assert (window, *TITLE_BARS["daylight"]) in title_bars
    del title_bars[:]
    window.show_help("Quick start")
    help_window = window.help_windows["Quick start"]
    assert title_bars == [(help_window, *TITLE_BARS["daylight"])]
    box = QMessageBox(QMessageBox.Icon.Information, "About Flexus", "",
                      QMessageBox.StandardButton.Ok, window)
    study = StudySettingsDialog(values_of(window.session.project.settings), window)
    progress = ProgressDialog(window)
    for shown in (box, study, progress):
        del title_bars[:]
        shown.show()
        assert title_bars == [(shown, *TITLE_BARS["daylight"])]
    opened = {window, help_window, box, study, progress}
    del title_bars[:]
    window.look_actions["midnight"].trigger()
    # Once Qt has dealt with the new palette, as it puts its own rule back first.
    qtbot.waitUntil(lambda: {given[0] for given in title_bars} == opened, timeout=1000)
    assert {given[1:] for given in title_bars} == {TITLE_BARS["midnight"]}
    progress.end()


def test_a_dialog_open_when_windows_changes_mode_takes_the_new_look(qtbot, dialogs, settings,
                                                                   title_bars):
    """With Match Windows on, the study's settings open as study.edit opens them: its foot
    and its words take Graphite's colours with the window, and its title bar."""
    hints = Hints(LIGHT)
    window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                        appearance=Appearance(settings, hints))
    qtbot.addWidget(window)
    with qtbot.waitExposed(window):
        window.show()
    dialog = StudySettingsDialog(values_of(window.session.project.settings), window)
    restyle_all(dialog, current())
    with qtbot.waitExposed(dialog):
        dialog.show()
    hints.switch(DARK)
    graphite = themes.theme("graphite")
    assert window.look == dialog.look == dialog.footer.look == Look("graphite")
    image = dialog.grab().toImage()
    assert image.pixelColor(10, 10).name() == graphite.token("dlgBg").lower()
    assert image.pixelColor(10, dialog.height() - 28).name() == graphite.token("footBg").lower()
    for label in (dialog.intro, *dialog.labels):
        assert label.palette().color(label.foregroundRole()).name() == graphite.token(
            "muted").lower()
    qtbot.waitUntil(lambda: (dialog, *TITLE_BARS["graphite"]) in title_bars, timeout=1000)
    dialog.hide()

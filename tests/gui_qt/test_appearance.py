"""Which look the app shows: Match Windows, which a new install starts with, following
Windows' light and dark mode; a look picked on the View tab, which turns it off; what is
kept from one start to the next; and the window drawn in the look shown."""

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look, style_sheet

LIGHT, DARK, UNKNOWN = Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Unknown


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
    before it too."""
    window.look_actions[name].trigger()
    wanted = list(themes.theme(name).families("ui"))
    assert window.font().families() == wanted
    assert window.view.bar.font().families() == wanted
    assert window.results_panel.summary.font().families() == wanted

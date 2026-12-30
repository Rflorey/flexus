"""Which look the app shows: Match Windows, which a new install starts with, following
Windows' light and dark mode; a look picked on the View tab, which turns it off; the 3D
view's colour scale and background; what is kept from one start to the next, and the
preview that Settings shows its changes in, which keeps nothing until it is kept, and puts
back what it changed if it isn't; and the window drawn in the look shown, with every window
it opens over it, title bars and all."""

import math

import pytest
from PySide6.QtGui import QColor, QFontInfo
from PySide6.QtWidgets import QApplication, QMessageBox

from flexus.gui import themes
from flexus.gui.qt.appearance import KEYS, Appearance, Choice
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.jobs import ProgressDialog
from flexus.gui.qt.look import Look, current, style_sheet
from flexus.gui.qt.study import StudySettingsDialog, values_of
from flexus.gui.qt.window import MainWindow

from .hints import DARK, LIGHT, UNKNOWN, Hints
from .kept import on_disk
from .null_viewport import NullViewport

#: The title bars in each look, as the mockups have them: the caption in the window's
#: background, Midnight's under its glows; the title in the text's colour; the border; and
#: whether the caption buttons are dark.
TITLE_BARS = {"daylight": ("#eef1f5", "#111827", "#dce2ea", False),
              "drafting": ("#e9e6df", "#1c1b18", "#d3cec3", False),
              "graphite": ("#141518", "#e8eaed", "#33363c", True),
              "midnight": ("#080c17", "#e2e8f0", "#1e2a45", True)}
#: A dialog's caption, the Settings mockup's title colour: the window's background, but in
#: Midnight, whose title colour, rgba(8,12,23,.6), lies over the dialog's own, #0B1122, as
#: a title bar can't be see-through.
CAPTIONS = {"daylight": "#eef1f5", "drafting": "#e9e6df", "graphite": "#141518",
            "midnight": "#090e1b"}


def dialog_bar(name):
    """A dialog's title bar in the look ``name``: (caption, title, border, dark buttons)."""
    return (CAPTIONS[name], *TITLE_BARS[name][1:])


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


def test_windows_changing_mode_writes_nothing(settings):
    """§5.1: Windows' mode changes what shows, never the choice, so nothing is kept for it: a
    new install stays unpinned, matching whatever a later version's defaults are (review:
    nothing held this)."""
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    for scheme in (DARK, LIGHT):
        hints.switch(scheme)
    assert appearance.name == "daylight" and on_disk(settings) == {}
    appearance.choose("drafting")  # a choice kept stays as it was kept
    appearance.set_match(True)
    kept = on_disk(settings)
    hints.switch(DARK)
    assert appearance.name == "graphite" and on_disk(settings) == kept


def test_the_choice_is_kept_under_its_names():
    """§5.1: a person's settings file holds the choice under these names, so none may change
    (review: every other test reads them through KEYS, so a rename passed)."""
    assert KEYS == {"match": "appearance/match", "look": "appearance/look",
                    "light": "appearance/light", "dark": "appearance/dark",
                    "scale": "appearance/scale", "background": "appearance/background"}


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
    appearance.set_scale("turbo")
    assert appearance.name == "midnight" and appearance.scale == "turbo"


def test_an_absent_or_bad_look_reads_as_none_picked(settings):
    """§5.1: what shows is as before, Daylight with Match Windows off; but no look is
    pinned, so a choice read back is a new install's."""
    for value in (None, "neon", "Midnight", 3):
        if value is not None:
            settings.setValue(KEYS["look"], value)
        settings.setValue(KEYS["match"], False)
        appearance = Appearance(settings, Hints(DARK))
        assert appearance.chosen is None and appearance.name == "daylight", value


# ---- the 3D view's colour scale and background ---------------------------------------------

def test_the_3d_view_choices_are_kept_and_read_back(settings):
    """§5.1, R3.6, R3.7: kept by their names, appearance/scale and appearance/background, and
    said as they change (viewChanged), but not as the look does."""
    appearance = Appearance(settings, Hints(LIGHT))
    assert (appearance.scale, appearance.background) == ("theme", "theme")  # a new install
    said = []
    appearance.viewChanged.connect(lambda: said.append((appearance.scale,
                                                        appearance.background)))
    appearance.set_scale("plasma")
    appearance.set_background("white")
    appearance.choose("graphite")
    appearance.set_scale("plasma")  # as it was: nothing to say
    assert said == [("plasma", "theme"), ("plasma", "white")]
    disk = on_disk(settings)  # by the names, not through KEYS, which a rename would change
    assert (disk["appearance/scale"], disk["appearance/background"]) == ("plasma", "white")
    later = Appearance(settings, Hints(DARK))
    assert (later.scale, later.background) == ("plasma", "white")
    for scale in ("Plasma", "jet", "", None):
        with pytest.raises(ValueError):
            appearance.set_scale(scale)
    for background in ("White", "grey", None):
        with pytest.raises(ValueError):
            appearance.set_background(background)
    assert (appearance.scale, appearance.background) == ("plasma", "white")
    for name in ("theme", *themes.SCALES):
        appearance.set_scale(name)
        assert Appearance(settings, Hints(LIGHT)).scale == name


@pytest.mark.parametrize("value", ["Viridis", 7, "", "white "])
def test_bad_scale_and_background_values_give_theme_default(settings, value):
    """§5.1: the settings hold whatever someone edits into them. What makes no sense is the
    look's own, and stays in the file until a change writes the key again."""
    settings.setValue(KEYS["scale"], value)
    settings.setValue(KEYS["background"], value)
    settings.sync()
    appearance = Appearance(settings, Hints(LIGHT))
    assert appearance.scale == appearance.background == "theme"
    assert appearance.view_colors()["scale"] == ("viridis", 0.0, 1.0)  # Daylight's own
    assert appearance.view_colors()["background"] == "#E4E9F0"
    assert {KEYS["scale"], KEYS["background"]} <= set(on_disk(settings))


def test_reset_covers_the_3d_view(settings):
    """R3.8: the look's own scale and background, as a new install has them."""
    appearance = Appearance(settings, Hints(DARK))
    appearance.set_scale("rainbow")
    appearance.set_background("black")
    said = []
    appearance.viewChanged.connect(lambda: said.append("view"))
    appearance.reset()
    assert appearance.choice() == Choice(True, None, "daylight", "graphite", "theme", "theme")
    assert said == ["view"] and appearance.name == "graphite"


def test_view_colors_follow_the_look_and_the_overrides():
    """§6.2: the look's own colours, or the scale and background chosen, from the look shown
    now, as it changes."""
    hints = Hints(LIGHT)
    appearance = Appearance(None, hints)
    assert appearance.view_colors() == {"background": "#E4E9F0", "top": "#FFFFFF",
                                        "ink": "#111827", "accent": "#2563EB",
                                        "muted": "#4B5563",
                                        "surface": "#FFFFFF", "scale": ("viridis", 0.0, 1.0),
                                        "diag_pos": "#0F766E", "diag_neg": "#EA580C",
                                        "solid": "#8E98A5", "warning": "#B45309"}
    hints.switch(DARK)  # Graphite, Windows' choice: its own scale
    assert appearance.view_colors()["scale"] == ("plasma", 0.12, 1.0)
    appearance.set_background("white")  # a light background in a dark look: Daylight's ink
    appearance.set_scale("rainbow")
    assert appearance.view_colors() == {"background": "#FFFFFF", "top": None, "ink": "#111827",
                                        "accent": "#F59E0B",  # Graphite's, on white
                                        "muted": "#4B5563", "surface": "#FFFFFF",
                                        "scale": ("jet", 0.11, 0.89),
                                        "diag_pos": "#7DD3FC", "diag_neg": "#FB7185",
                                        # Graphite's, on any ground
                                        "solid": "#A5ABB4", "warning": "#FBBF24"}
    appearance.choose("midnight")
    appearance.set_background("black")
    assert appearance.view_colors() == {"background": "#000000", "top": None, "ink": "#E2E8F0",
                                        "accent": "#22D3EE",
                                        "muted": "#94A3B8", "surface": "#0E1527",
                                        "scale": ("jet", 0.11, 0.89),
                                        "diag_pos": "#818CF8", "diag_neg": "#FBBF24",
                                        "solid": "#A4B0C3", "warning": "#FBBF24"}


# ---- the choice, and Settings' preview of it ------------------------------------------------

def test_choice_reports_no_picked_look_while_matching(settings):
    """§5.2: while Match Windows is on, the look picked shows nothing, so it is no part of
    the choice, nor of what is kept."""
    hints = Hints(DARK)
    appearance = Appearance(settings, hints)
    appearance.choose("midnight")
    assert appearance.choice() == Choice(False, "midnight", "daylight", "graphite", "theme",
                                         "theme")
    assert on_disk(settings)[KEYS["look"]] == "midnight"
    appearance.set_match(True, dark="midnight")
    assert appearance.choice() == Choice(True, None, "daylight", "midnight", "theme", "theme")
    assert KEYS["look"] not in on_disk(settings)
    assert Appearance(settings, hints).choice() == appearance.choice()


def test_a_preview_shows_its_changes_but_writes_nothing(settings):
    """R4.3: each change shows at once, as ever, and is said, but the settings keep what
    they held as it began."""
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    appearance.choose("drafting")
    before = on_disk(settings)
    shown = []
    appearance.lookChanged.connect(lambda look: shown.append(look.name))
    appearance.begin_preview()
    assert appearance.previewing
    appearance.choose("midnight")
    appearance.set_scale("turbo")
    appearance.set_background("black")
    appearance.set_match(True, light="drafting")
    hints.switch(DARK)
    appearance.reset()
    assert shown == ["midnight", "drafting", "graphite"]
    assert appearance.name == "graphite" and on_disk(settings) == before


def test_ending_a_preview_without_keeping_it_restores_and_signals_in_order(settings):
    """R3.10: the choice as it began, showing what it gives now, said in order, the look
    first, then the 3D view's colours, then the choice, and only what changed back; written
    nowhere."""
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    appearance.begin_preview()  # a new install's: its settings hold nothing
    appearance.choose("midnight")
    appearance.end_preview(keep=False)
    assert on_disk(settings) == {} and appearance.name == "daylight"
    appearance.choose("graphite")
    appearance.set_scale("viridis")
    before, kept = appearance.choice(), on_disk(settings)
    said = []
    appearance.lookChanged.connect(lambda look: said.append(("look", look.name)))
    appearance.viewChanged.connect(lambda: said.append(("view", appearance.scale,
                                                        appearance.background)))
    appearance.choiceChanged.connect(lambda: said.append(("choice", appearance.match)))
    appearance.begin_preview()
    appearance.set_match(True, dark="midnight")
    appearance.set_background("white")
    del said[:]
    appearance.end_preview(keep=False)
    assert said == [("look", "graphite"), ("view", "viridis", "theme"), ("choice", False)]
    assert appearance.choice() == before and not appearance.previewing
    assert on_disk(settings) == kept
    appearance.begin_preview()
    appearance.set_scale("turbo")  # the view alone this time
    del said[:]
    appearance.end_preview(keep=False)
    assert said == [("view", "viridis", "theme"), ("choice", False)]
    assert on_disk(settings) == kept


def test_cancel_after_windows_switched_shows_the_choices_look_now(settings):
    """R3.5, R3.10: Match Windows on as the preview began, and Windows dark by its end: the
    choice put back gives the dark look."""
    hints = Hints(LIGHT)
    appearance = Appearance(settings, hints)
    appearance.begin_preview()
    appearance.choose("drafting")
    hints.switch(DARK)
    assert appearance.name == "drafting"
    appearance.end_preview(keep=False)
    assert appearance.match and appearance.name == "graphite"


def test_keeping_a_preview_writes_only_a_changed_choice(settings):
    """R3.9: all six keys together, once the choice differs from the one it began with; and
    nothing otherwise, so a new install that opens Settings, presses Reset and OK, or makes a
    change and undoes it, stays unpinned."""
    appearance = Appearance(settings, Hints(LIGHT))
    for change in (appearance.reset, lambda: (appearance.choose("midnight"),
                                              appearance.set_scale("plasma"),
                                              appearance.reset())):
        appearance.begin_preview()
        change()
        appearance.end_preview(keep=True)
        assert on_disk(settings) == {} and not appearance.previewing
    appearance.begin_preview()
    appearance.set_scale("rainbow")
    appearance.end_preview(keep=True)
    assert on_disk(settings) == {KEYS["match"]: "true", KEYS["light"]: "daylight",
                                 KEYS["dark"]: "graphite", KEYS["scale"]: "rainbow",
                                 KEYS["background"]: "theme"}
    appearance.begin_preview()
    appearance.choose("drafting")
    appearance.end_preview(keep=True)
    assert on_disk(settings)[KEYS["look"]] == "drafting"
    assert Appearance(settings, Hints(DARK)).choice() == appearance.choice()


def test_a_preview_cant_start_twice_or_end_unstarted(settings):
    appearance = Appearance(settings, Hints(LIGHT))
    with pytest.raises(RuntimeError):
        appearance.end_preview(keep=True)
    appearance.begin_preview()
    with pytest.raises(RuntimeError):
        appearance.begin_preview()
    appearance.end_preview(keep=False)
    with pytest.raises(RuntimeError):
        appearance.end_preview(keep=False)
    appearance.choose("midnight")  # kept at once again
    assert on_disk(settings)[KEYS["look"]] == "midnight"


def test_restore_refuses_names_that_arent_looks_scales_or_backgrounds(settings):
    """§5.2: and changes nothing then."""
    from dataclasses import replace

    appearance = Appearance(settings, Hints(LIGHT))
    good = appearance.choice()
    for bad in (replace(good, chosen="neon"), replace(good, light="graphite"),
                replace(good, dark="daylight"), replace(good, light="Daylight"),
                replace(good, scale="jet"), replace(good, scale=None),
                replace(good, background="grey")):
        with pytest.raises(ValueError):
            appearance.restore(bad)
        assert appearance.choice() == good, bad
    appearance.restore(Choice(False, "drafting", "drafting", "midnight", "turbo", "black"))
    assert (appearance.name, appearance.light, appearance.dark, appearance.scale,
            appearance.background) == ("drafting", "drafting", "midnight", "turbo", "black")
    assert Appearance(settings, Hints(LIGHT)).choice() == appearance.choice()  # kept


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
    assert window.view.message.font().families() == wanted
    assert window.results_panel.log.font().families() == wanted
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
    study = StudySettingsDialog(values_of(window.session.project, window.current_study), window)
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
    for given in title_bars:  # the dialogs' captions over the dialog's own colour
        assert given[1:] == (TITLE_BARS["midnight"] if given[0] is window
                             else dialog_bar("midnight")), given[0]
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
    dialog = StudySettingsDialog(values_of(window.session.project, window.current_study), window)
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

"""What the review of U5 found and fixed in the results on the 3D view: the Scale menu's ticks,
the stepper of one mode and of none, Play with Deformed off, the Scale list and what Other…
takes, the ghost, the camera's name, the one rule for a remembered mode, the zoom after a
drag, the status bar's Zoom button, and the Tab order over the view.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import views as rules
from flexus.gui.qt import views

from .test_results3d import calls, solved, type_scale
from . import allresults as ids

SRC = Path(__file__).resolve().parents[2] / "src"


def ticked(tab):
    return [text for text, action in tab.scale_actions.items() if action.isChecked()]


def test_exactly_one_scale_entry_is_ticked_whatever_is_chosen(window):
    solved(window)
    tab = window.view
    assert ticked(tab) == ["Auto"]
    tab.scale_actions["10"].trigger()
    assert ticked(tab) == ["10"]
    type_scale(window, "75")
    assert ticked(tab) == [views.OTHER_SCALE]
    tab.scale_actions["100"].trigger()
    assert ticked(tab) == ["100"]
    tab.scale_actions["Auto"].trigger()
    assert ticked(tab) == ["Auto"]
    tab.set_scale_text("50")
    assert ticked(tab) == ["50"]


def test_the_scale_menus_entries_are_the_mockups(window):
    solved(window)
    tab = window.view
    assert list(tab.scale_actions) == ["Auto", "1", "10", "50", "100", views.OTHER_SCALE]
    assert [a.text() for a in tab.scale_menu.actions()] == [
        "Auto", "×1", "×10", "×50", "×100", "Other…"]
    assert tab.card.scale.options == ["Auto", "×1", "×10", "×50", "×100"]
    type_scale(window, "1000")  # a number typed in is still drawn
    assert tab.scale_text == "1000" and calls(window, "set_scale")[-1] == (1000.0,)


@pytest.mark.parametrize("typed", ["×50", "x50", " X 50 ", "50"])
def test_other_takes_the_x_the_menu_shows(window, typed):
    solved(window)
    type_scale(window, typed)
    assert window.view.scale_text == "50" and window.view.card.scale.shown == "×50"


def one_mode(window, setting="modes"):
    window.new_example("Portal frame (2D)")
    window.choose_study({"modes": 2, "buckling_modes": 3}[setting])  # the study that has them
    window._settings_changed({setting: 1})
    window.run_all()
    return window


def test_a_study_of_one_mode_can_play_but_has_nothing_to_step_to(window):
    one_mode(window)
    window.choose_study(2)
    stepper = window.stepper
    assert stepper.play.isEnabled()
    assert not (stepper.previous.isEnabled() or stepper.next.isEnabled()
                or stepper.track.isEnabled())
    assert "controls off" not in stepper.accessibleName()
    QTest.mouseClick(stepper.play, Qt.MouseButton.LeftButton)
    assert window.view.playing and stepper.play.accessibleName() == "Pause"
    window.view.pause()


def test_a_load_case_says_its_controls_are_off(window):
    solved(window)
    window.choose_study(1)
    stepper = window.stepper
    assert stepper.accessibleName() == "Load case stepper (one load case, controls off)"
    assert not stepper.play.isEnabled()


@pytest.mark.parametrize("study, name, noun", [(ids.MODAL, "Modal", "modes"),
                                               (ids.BUCKLING, "Buckling", "buckling modes")])
def test_a_mode_study_without_results_says_so(window, study, name, noun):
    window.new_example("Cantilever beam")
    window.choose_study(study)  # not run
    stepper = window.stepper
    assert stepper.words.count_text == f"No {noun}" and stepper.words.noun == ""
    assert stepper.accessibleName().endswith("(no results, controls off)")
    assert stepper.track.accessibleDescription() == f"No {noun}"
    assert "1 / 0" not in (stepper.words.noun + stepper.words.count_text)
    assert not any(b.isEnabled() for b in (stepper.previous, stepper.play, stepper.next))
    window.run_all()  # a cantilever is in no compression: its buckling is skipped
    window.choose_study(study)
    if study == ids.BUCKLING:
        assert stepper.words.count_text == "No buckling modes"
        assert stepper.accessibleName().endswith("(no results, controls off)")


def test_turning_deformed_off_stops_playing_and_the_stepper_shows_play(window):
    solved(window)
    window.choose_study(2)
    tab, stepper = window.view, window.stepper
    QTest.mouseClick(stepper.play, Qt.MouseButton.LeftButton)
    assert tab.playing and stepper.play.accessibleName() == "Pause"
    tab.deformed_action.trigger()
    assert not tab.playing and not tab._timer.isActive()
    assert stepper.play.accessibleName().startswith("Play")
    assert tab.play() is False  # nothing moves to play where nothing is drawn deformed


def test_the_ghost_is_off_where_nothing_is_deformed(window):
    solved(window)
    tab = window.view
    assert tab.ghost_action.isEnabled() and tab.item_actions["undeformed"].isEnabled()
    tab.deformed_action.trigger()
    assert not tab.ghost_action.isEnabled()
    assert not tab.item_actions["undeformed"].isEnabled()
    tab.deformed_action.trigger()
    assert tab.ghost_action.isEnabled() and tab.item_actions["undeformed"].isEnabled()


def test_playing_draws_nothing_for_a_view_that_is_not_seen(window):
    solved(window)
    window.choose_study(2)
    tab = window.view
    now = [0.0]
    tab.clock = lambda: now[0]
    tab.play()
    now[0] = 0.6
    tab._tick()
    seen = len(calls(window, "set_phase"))
    assert seen >= 1
    tab.hide()
    now[0] = 1.2
    tab._tick()
    assert len(calls(window, "set_phase")) == seen
    tab.setVisible(True)
    tab.pause()


def test_the_camera_the_mockups_call_right_is_called_so(window):
    tab = window.view
    assert [a.text() for a in tab.camera_actions.values()] == ["3D", "Front", "Top", "Right"]
    assert tab.camera_actions["Side"].iconText() == "Right"


def test_a_remembered_mode_past_the_last_after_a_re_solve_is_the_last(window):
    window.new_example("Portal frame (2D)")
    window.choose_study(2)
    window._settings_changed({"modes": 6})
    window.run_analysis()
    window.view.choose(rules.MODES, 5)
    window._settings_changed({"modes": 3})
    window.run_analysis()
    assert window.view.modes[rules.MODES] == 2
    assert window.stepper.index == 2 and window.stepper.count == 3


# ---- the status bar's zoom, the Tab order -----------------------------------------------------

def test_the_zoom_item_is_a_button_the_keyboard_reaches(window):
    zoom, fits = window.zoom, []
    window.view.fit = lambda: fits.append(1)
    zoom.clicked.disconnect()
    zoom.clicked.connect(window.view.fit)
    assert zoom.focusPolicy() == Qt.FocusPolicy.TabFocus
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
        QTest.keyClick(zoom, key)
    assert len(fits) == 2
    # a release that was not pressed on it is no click
    QTest.keyClick(zoom, Qt.Key.Key_A)
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(5, 5), QPointF(5, 5),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(zoom, event)
    assert len(fits) == 2
    QTest.mouseClick(zoom, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    assert len(fits) == 3


def test_the_tab_goes_through_the_card_and_the_cube_before_the_tools(window):
    solved(window)
    tab = window.view
    assert tab.card.quantity.nextInFocusChain() is tab.card.scale
    assert tab.card.scale.nextInFocusChain() is tab.card.combination  # shown for an envelope only
    assert tab.card.combination.nextInFocusChain() is tab.cube
    assert tab.cube.nextInFocusChain() is tab.tools  # then its buttons


# ---- the zoom after a drag, the loading of matplotlib, the icc rule -----------------------------

def run_child(code):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("QT_LOGGING_RULES", None)
    code = f"import sys\nsys.path.insert(0, {str(SRC)!r})\n" + code
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_booting_the_application_switches_the_icc_warnings_off():
    out = run_child(
        "import os, sys\n"
        "from PySide6.QtCore import QLoggingCategory\n"
        "from flexus.gui.qt import boot\n"
        "app = boot.application()\n"
        "print(QLoggingCategory('qt.gui.icc').isWarningEnabled(),"
        " QLoggingCategory('qt.gui.icc').isDebugEnabled())\n")
    assert out.splitlines()[-1] == "False False"


def test_the_window_does_not_load_matplotlib_before_it_shows():
    out = run_child("import sys\n"
                    "import flexus.gui.qt.window\n"
                    "print('matplotlib' in sys.modules)\n")
    assert out.splitlines()[-1] == "False"

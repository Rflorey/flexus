"""The toolbar: Run analysis, and the analysis settings, each change of which is an edit
with the Tk window's message. The window runs each analysis at once here (conftest.py's
InlineJobRunner)."""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QKeySequence, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import templates
from flexus.gui.qt.bridge import CLEARED
from flexus.gui.qt.results import NO_RESULTS

CHANGED = "Analysis settings changed."


def shown(settings):
    """A project's settings, as the toolbar shows them."""
    return {"planar": settings.planar, "self_weight": settings.self_weight,
            "elements_per_member": settings.elements_per_member, "modes": settings.modes}


def listen(window):
    """The events the window's session sends from now on."""
    heard = []
    window.session.subscribe(heard.append)
    return heard


def type_into(qtbot, box, text):
    """Type ``text`` over what ``box`` shows, as the person would after selecting it."""
    box.lineEdit().selectAll()
    qtbot.keyClicks(box, text)


def wheel(box, notches=1):
    """Turn the mouse wheel over ``box``, ``notches`` up."""
    middle = QPointF(box.width() / 2, box.height() / 2)
    QApplication.sendEvent(box, QWheelEvent(
        middle, QPointF(box.mapToGlobal(middle.toPoint())), QPoint(), QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
        False))


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_the_toolbar_shows_the_projects_settings(window, name):
    window.new_example(name)
    assert window.settings_bar.values() == shown(window.session.project.settings)


def test_each_change_of_a_setting_is_one_edit_with_the_tk_windows_message(window, qtbot):
    window.new_example("Portal frame (2D)")
    bar, heard = window.settings_bar, listen(window)
    bar.planar.click()
    assert not window.session.project.settings.planar and window.session.dirty
    assert window.message.text() == CHANGED and window.isWindowModified()
    window.run_analysis()
    bar.self_weight.click()
    assert not window.session.project.settings.self_weight
    assert window.message.text() == f"{CHANGED} {CLEARED}" and window.session.results is None
    assert window.results_panel.summary.toPlainText() == NO_RESULTS
    assert not window.export_action.isEnabled()
    type_into(qtbot, bar.modes, "12")
    qtbot.keyClick(bar.modes, Qt.Key.Key_Return)  # 12 is one change, not 1 then 12
    bar.elements.stepBy(-1)  # its down arrow
    settings = window.session.project.settings
    assert (settings.modes, settings.elements_per_member) == (12, 7)
    edits = [event for event in heard if event.kind == "edited"]
    assert [event.label for event in edits] == ["Change the analysis settings"] * 4
    assert [event.dropped_results for event in edits] == [False, True, False, False]


def test_toolbar_numbers_count_without_pressing_enter(window, qtbot):
    """The Tk window's test of the name. Its boxes refused letters as they were entered;
    these refuse them as they are typed, as they do a number out of range."""
    window.new_example("Cantilever beam")
    box = window.settings_bar.elements
    type_into(qtbot, box, "3")  # typed, then straight to Run analysis
    window.run_action.trigger()
    assert window.session.project.settings.elements_per_member == 3
    assert window.session.results.mesh.element_count == 3
    type_into(qtbot, box, "lots99")  # no letters, and no more than 50
    assert box.text() == "9"
    box.lineEdit().selectAll()
    qtbot.keyClick(box, Qt.Key.Key_Backspace)  # an empty box goes back to its number
    window.run_action.trigger()
    assert box.text() == "3" and window.session.results.mesh.element_count == 3
    assert window.message.text().startswith("Analysis finished")


def test_scrolling_past_a_box_does_not_change_it(window, qtbot):
    box = window.settings_bar.elements
    wheel(box)
    assert box.value() == 8 and not window.session.dirty
    with qtbot.waitActive(window):  # a widget of a window that isn't active has no focus
        window.activateWindow()
    box.setFocus()  # as a click into the box gives it
    assert box.hasFocus()
    wheel(box)
    assert box.value() == 9 and window.session.project.settings.elements_per_member == 9


def test_f5_runs_the_analysis(window, qtbot):
    window.new_example("Cantilever beam")
    assert window.run_action.shortcut() == QKeySequence("F5")  # and the menu shows it
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    with qtbot.waitSignal(window.run_action.triggered, timeout=1000):
        QTest.keySequence(window, QKeySequence("F5"))
    assert window.session.results is not None


def test_the_toolbar_stays_at_the_top_of_the_window(window):
    bar = window.settings_bar
    assert window.toolBarArea(bar) == Qt.ToolBarArea.TopToolBarArea
    assert not bar.isMovable() and not bar.isFloatable()
    assert not bar.toggleViewAction().isVisible()  # not offered by the menu that hides bars
    run = bar.widgetForAction(window.run_action)
    assert run.text() == "Run analysis" and run.font().bold()  # as the Tk window's stands out

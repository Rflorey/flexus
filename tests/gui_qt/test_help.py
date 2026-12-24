"""The new desktop app's help windows, Home ▸ Help ▸ Quick start and Units and axes, and the
keys that its commands answer to: the Tk window's, and Ctrl+E for Export and Alt+Enter for
the study's settings, Windows' key for an item's properties."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox

from flexus.app.help import QT_CONVENTIONS, QT_QUICK_START, is_heading


def item(window, text):
    """The item ``text`` of the menu of the ribbon's Help button, Home ▸ Help."""
    home = window.ribbon.pages.widget(0)
    [button] = [button for group in home.groups for button in group.buttons
                if button.defaultAction().iconText() == "Help"]
    [found] = [a for a in button.menu().actions() if a.text() == text]
    return found


def bold_lines(browser):
    """The lines of ``browser``'s text that are set in bold."""
    bold, block = [], browser.document().begin()
    while block.isValid():
        fragments = block.begin()
        weight = None if fragments.atEnd() else fragments.fragment().charFormat().fontWeight()
        if weight is not None and weight >= QFont.Weight.Bold:
            bold.append(block.text())
        block = block.next()
    return bold


@pytest.mark.parametrize("text_of_item, title, text", [
    ("&Quick start", "Quick start", QT_QUICK_START),
    ("&Units and axes", "Units and axes", QT_CONVENTIONS)])
def test_the_help_opens_in_a_window_of_its_own_with_bold_headings(window, qtbot, text_of_item,
                                                                  title, text):
    item(window, text_of_item).trigger()
    shown = window.help_windows[title]
    assert QTest.qWaitForWindowExposed(shown)
    assert shown.windowTitle() == title and not shown.isModal()
    assert shown.text.toPlainText() == text and shown.text.isReadOnly()
    headings = [line for line in text.splitlines() if is_heading(line)]
    assert bold_lines(shown.text) == headings and headings
    assert (shown.width(), shown.height()) == (680, 520)  # the Tk window's size
    # It opens at the top of the text.
    assert shown.text.textCursor().position() == 0
    assert shown.text.verticalScrollBar().value() == 0


def test_a_help_window_closes_with_close_or_escape_and_comes_back(window, qtbot):
    window.show_help("Quick start")
    shown = window.help_windows["Quick start"]
    qtbot.keyClick(shown, Qt.Key.Key_Escape)
    assert not shown.isVisible()
    window.show_help("Quick start")
    assert window.help_windows == {"Quick start": shown} and shown.isVisible()  # not another
    close = shown.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Close)
    qtbot.mouseClick(close, Qt.MouseButton.LeftButton)
    assert not shown.isVisible()


def press(window, qtbot, keys):
    """Press ``keys`` in ``window``, as the person would: a window's shortcuts work while it
    is active. "Alt+Enter" is the number pad's Enter, as Qt names it."""
    with qtbot.waitActive(window):
        window.activateWindow()
    if keys == "Alt+Enter":
        QTest.keyClick(window, Qt.Key.Key_Enter,
                       Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.KeypadModifier)
    else:
        QTest.keySequence(window, QKeySequence(keys))


@pytest.mark.parametrize("keys, name, answers", [
    ("Ctrl+N", "new", []),
    ("Ctrl+O", "open", [("open_path", None)]),
    ("Ctrl+S", "save", [("save_path", None)]),  # a new project: Save asks where
    ("Ctrl+Shift+S", "save_as", [("save_path", None)]),
    ("F1", "quick_start", []),
    ("Alt+Return", "study_settings", [("study_settings", None)]),
    ("Alt+Enter", "study_settings", [("study_settings", None)])],
    ids=["Ctrl+N", "Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "F1", "Alt+Enter",
         "Alt+Enter on the number pad"])
def test_the_keys_trigger_the_menu_items(window, dialogs, qtbot, keys, name, answers):
    action = getattr(window, f"{name}_action")
    assert QKeySequence(keys) in action.shortcuts()  # and the menu or the tip shows it
    dialogs.answers += answers
    with qtbot.waitSignal(action.triggered, timeout=1000):
        press(window, qtbot, keys)
    assert [asked[0] for asked in dialogs.asked] == [answer[0] for answer in answers]


def test_ctrl_e_exports_the_results(window, dialogs, qtbot, tmp_path):
    window.new_example("Portal frame (2D)")
    window.run_all()  # solved before it returns, here
    path = tmp_path / "Portal frame results.csv"
    dialogs.answers.append(("save_path", str(path)))
    press(window, qtbot, "Ctrl+E")
    assert path.read_text(encoding="utf-8-sig").splitlines()[0].endswith(",Portal frame")
    assert window.message.text() == f"Results saved to {path}"


def test_the_tips_name_the_keys_of_commands_without_a_menu(window):
    """Stop (test_jobs.py), Export and the study's settings, which have no menu to show their
    keys, as Run's tip names F5."""
    for action, keys in ((window.run_action, "F5"), (window.stop_action, "Shift+F5"),
                         (window.export_action, "Ctrl+E"),
                         (window.study_settings_action, "Alt+Enter")):
        assert action.toolTip().endswith(f"({keys})")
        assert action.shortcuts()[0].toString() == keys.replace("Enter", "Return")


def test_no_two_commands_share_a_key_but_run_all_and_stop_that_are_never_on_together(window):
    keys = [key.toString() for action in window.actions() for key in action.shortcuts()]
    assert {"F5", "Shift+F5", "Ctrl+E", "Alt+Return"} <= set(keys)
    assert sorted(key for key in set(keys) if keys.count(key) > 1) == ["Shift+F5"]
    both = [action for action in window.actions()
            if "Shift+F5" in [k.toString() for k in action.shortcuts()]]
    assert set(both) == {window.run_all_action, window.stop_action}
    assert window.run_all_action.isEnabled() and not window.stop_action.isEnabled()  # idle

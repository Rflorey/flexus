"""The new desktop app's help windows, Home ▸ Help ▸ Quick start and Units and axes, and the
keys that its commands answer to, as the Tk window's do."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox

from flexus.app.help import CONVENTIONS, QUICK_START, is_heading


def item(window, menu_title, text):
    """The item ``text`` of the ribbon's menu ``menu_title``, as Home ▸ Help has them."""
    [menu] = [a.menu() for a in window.actions() + [window.help_action]
              if a.menu() is not None and a.text() == menu_title]
    [found] = [a for a in menu.actions() if a.text() == text]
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
    ("&Quick start", "Quick start", QUICK_START),
    ("&Units and axes", "Units and axes", CONVENTIONS)])
def test_the_help_opens_in_a_window_of_its_own_with_bold_headings(window, qtbot, text_of_item,
                                                                  title, text):
    item(window, "&Help", text_of_item).trigger()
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


@pytest.mark.parametrize("keys, name, answers", [
    ("Ctrl+N", "new", []),
    ("Ctrl+O", "open", [("open_path", None)]),
    ("Ctrl+S", "save", [("save_path", None)]),  # a new project: Save asks where
    ("Ctrl+Shift+S", "save_as", [("save_path", None)]),
    ("F1", "quick_start", [])])
def test_the_tk_windows_keys_trigger_the_menu_items(window, dialogs, qtbot, keys, name,
                                                    answers):
    action = getattr(window, f"{name}_action")
    assert action.shortcut() == QKeySequence(keys)  # and the menu shows it
    dialogs.answers += answers
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    with qtbot.waitSignal(action.triggered, timeout=1000):
        QTest.keySequence(window, QKeySequence(keys))
    assert [asked[0] for asked in dialogs.asked] == [answer[0] for answer in answers]

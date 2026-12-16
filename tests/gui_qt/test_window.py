"""The new desktop app's run from start to end, its window and icon, and what it does with
an error that nothing caught and with Ctrl+C in the terminal."""

import os
import signal
import subprocess
import sys

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from flexus import __version__
from flexus.app.help import about_text
from flexus.gui import palette
from flexus.gui.qt import boot
from flexus.gui.qt.window import UNITS


def menu(window, title):
    """The menu bar's menu called ``title``."""
    return next(a.menu() for a in window.menuBar().actions() if a.text() == title)


def test_the_app_runs_until_its_window_closes(tmp_path):
    """flexus.gui.qt.main, as python -m flexus.gui.qt runs it, in a child process on this
    process's offscreen platform, with its window closed for it once the app is running."""
    code = ("import sys\nfrom PySide6.QtCore import QTimer\n"
            "from PySide6.QtWidgets import QApplication\nimport flexus.gui.qt\n"
            "app = QApplication(['flexus'])\n"
            "QTimer.singleShot(0, QApplication.closeAllWindows)\n"
            "QTimer.singleShot(10000, lambda: app.exit(2))  # if closing ended nothing\n"
            "sys.exit(flexus.gui.qt.main([]))\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, FLEXUS_LOG_DIR=str(tmp_path)),
                         timeout=120)
    assert out.returncode == 0, out.stderr
    log = (tmp_path / boot.LOG_NAME).read_text(encoding="utf-8")
    assert "The window is open, on Qt's offscreen platform" in log


def test_file_exit_closes_the_window(window, qtbot):
    [exit_action] = menu(window, "&File").actions()
    assert exit_action.text() == "E&xit"
    exit_action.trigger()
    qtbot.waitUntil(lambda: not window.isVisible())


def test_help_about_says_which_flexus_this_is(window, modal_boxes):
    [about] = menu(window, "&Help").actions()
    modal_boxes.answers.append(None)
    about.trigger()
    assert modal_boxes.shown == [("about", "About Flexus", about_text(__version__))]


def test_the_status_bar_has_messages_on_the_left_and_the_units_on_the_right(window):
    window.status("Saved frame.json")
    assert window.message.text() == "Saved frame.json"
    assert window.units.text() == UNITS
    assert window.message.geometry().right() < window.units.geometry().left()


def test_the_icon_is_the_palettes_portal_frame(qapp):
    image = boot.icon().pixmap(32, 32).toImage()
    for x1, y1, x2, y2, colour in palette.ICON:
        assert image.pixelColor((x1 + x2) // 2, (y1 + y2) // 2).name() == colour
    assert image.pixelColor(0, 0).alpha() == 0  # outside the frame
    assert image.pixelColor(16, 16).alpha() == 0  # inside it


@pytest.mark.qt_no_exception_capture  # what run() installs replaces pytest-qt's capture
def test_an_unexpected_error_opens_a_box_and_is_logged(qtbot, modal_boxes, monkeypatch,
                                                      caplog, tmp_path):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # put back after the test
    log = tmp_path / boot.LOG_NAME
    boot.show_unexpected_errors(log)
    modal_boxes.answers.append(QMessageBox.StandardButton.Ok)

    def fail():
        raise ValueError("a bad value")

    QTimer.singleShot(0, fail)  # an error in a Qt callback, which PySide6 hands on
    qtbot.waitUntil(lambda: len(modal_boxes.shown) > 0)
    assert modal_boxes.shown == [("QMessageBox", "Unexpected error",
                                  "Something went wrong:\n\nValueError: a bad value")]
    [box] = modal_boxes.dialogs
    assert box.informativeText() == f"The details are in {log}"
    assert 'raise ValueError("a bad value")' in box.detailedText()  # the traceback
    assert "ValueError: a bad value" in caplog.text


def test_ctrl_c_closes_the_window(window, qtbot):
    before = signal.getsignal(signal.SIGINT)
    try:
        boot.close_on_ctrl_c(window)
        signal.raise_signal(signal.SIGINT)
        qtbot.waitUntil(lambda: not window.isVisible())
    finally:
        signal.signal(signal.SIGINT, before)

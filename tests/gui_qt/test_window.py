"""The new desktop app's run from start to end, its window and icon, what it does with an
error that nothing caught and with Ctrl+C in the terminal, and the size, place and layout
that its window keeps from one start to the next."""

import json
import os
import subprocess
import sys
import textwrap

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from flexus import __version__
from flexus.app import templates
from flexus.app.help import about_text
from flexus.gui import palette
from flexus.gui.qt import boot
from flexus.gui.qt.window import MainWindow
from flexus.io import native_json

#: A child process that runs the app with flexus.gui.qt.main, as python -m flexus.gui.qt
#: does, on this process's offscreen platform. Nothing in it imports Qt before main() does.
#: It notes which Qt bindings were loaded when prepare() first ran. Once the app's event loop
#: runs, it calls started(app, window), which each test defines to do what a user would, and
#: at the end it prints ``facts`` as JSON, with main()'s exit status and the time it ended.
#: main() gets the command line ARGV, which run_the_app sets.
APP = """\
import json, signal, sys, threading, time
import flexus.gui.qt
from flexus.gui.qt import boot

facts = {}
prepare, application = boot.prepare, boot.application


def preparing():
    facts.setdefault("loaded before prepare()", sorted(
        {name.split(".")[0] for name in sys.modules} & {"PySide6", "shiboken6", "qtpy"}))
    return prepare()


def making_the_application():
    from PySide6.QtCore import QTimer
    from flexus.gui.qt.window import MainWindow

    app = application()
    QTimer.singleShot(0, lambda: started(app, next(
        w for w in app.topLevelWidgets() if isinstance(w, MainWindow))))
    # Ends the app with 2 if the test's steps don't. Every 5 s, not once: with no Ctrl+C
    # handler of the app's, a pending Ctrl+C turns a call of it into a KeyboardInterrupt.
    stop = QTimer(app)
    stop.timeout.connect(lambda: app.exit(2))
    stop.start(5000)
    return app


boot.prepare, boot.application = preparing, making_the_application
"""
END = """
facts["exit"] = flexus.gui.qt.main(ARGV)
facts["ended"] = time.monotonic()
print(json.dumps(facts))
"""


def run_the_app(tmp_path, started, argv=()):
    """Run the app in a child process (see APP) with ``started``, the source of
    started(app, window), the command line ``argv``, and its log in ``tmp_path``. Returns
    its facts and its log."""
    code = APP + f"ARGV = {list(argv)!r}\n" + textwrap.dedent(started) + END
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, FLEXUS_LOG_DIR=str(tmp_path)),
                         timeout=60)
    lines = out.stdout.splitlines()
    assert out.returncode == 0 and lines, out.stdout + out.stderr
    return json.loads(lines[-1]), (tmp_path / boot.LOG_NAME).read_text(encoding="utf-8")


def menu(window, title):
    """The menu bar's menu called ``title``."""
    return next(a.menu() for a in window.menuBar().actions() if a.text() == title)


def item(window, menu_title, text):
    """The item ``text`` of the menu bar's menu ``menu_title``."""
    [found] = [a for a in menu(window, menu_title).actions() if a.text() == text]
    return found


def test_the_app_runs_until_file_exit(tmp_path):
    """The whole run, as python -m flexus.gui.qt makes it. prepare() runs before Qt loads,
    so that QT_API is set and the crash file open by then. The QApplication asks for the
    OpenGL the 3D view needs before any window exists, and has the app's icon. The window
    keeps its size and place where FLEXUS_SETTINGS says, as here, not in the user's
    settings."""
    facts, log = run_the_app(tmp_path, """
        def started(app, window):
            from PySide6.QtGui import QSurfaceFormat

            wanted = QSurfaceFormat.defaultFormat()
            facts["default format"] = [wanted.majorVersion(), wanted.minorVersion(),
                                       wanted.profile().name, wanted.renderableType().name]
            facts["icon"] = [size.width() for size in app.windowIcon().availableSizes()]
            [file] = [a.menu() for a in window.menuBar().actions() if a.text() == "&File"]
            [exit_action] = [a for a in file.actions() if a.text() == "E&xit"]
            exit_action.trigger()
        """)
    assert facts["exit"] == 0
    assert facts["loaded before prepare()"] == []
    assert facts["default format"] == [3, 2, "CoreProfile", "OpenGL"]
    assert facts["icon"] == [16, 24, 32, 48, 64, 256]
    assert "The window is open, on Qt's offscreen platform" in log
    assert "geometry=" in (tmp_path / "settings.ini").read_text(encoding="utf-8")


def test_ctrl_c_in_the_terminal_closes_the_running_app(tmp_path):
    """Python runs a signal handler only when it next runs some Python, and while Qt's event
    loop waits it runs none: without the app's timer, Ctrl+C would wait for the next event
    that does. As from a console, the signal comes from another thread, once the loop waits."""
    facts, _ = run_the_app(tmp_path, """
        def started(app, window):
            def ctrl_c():
                facts["pressed"] = time.monotonic()
                signal.raise_signal(signal.SIGINT)

            threading.Timer(0.5, ctrl_c).start()
        """)
    assert facts["exit"] == 0
    assert facts["ended"] - facts["pressed"] < 2, "the app ended only on the test's own timer"


def test_unexpected_errors_are_logged_and_shown_one_box_at_a_time(tmp_path):
    """run() shows an error that nothing caught in a box, as there may be no console, and
    logs it. A second error while the box is open is only logged: an error in every repaint
    would stack boxes up otherwise."""
    facts, log = run_the_app(tmp_path, """
        def started(app, window):
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QMessageBox

            def fail():
                raise ValueError("a bad value")

            def close_the_boxes():
                boxes = [w for w in app.topLevelWidgets()
                         if isinstance(w, QMessageBox) and w.isVisible()]
                facts["boxes"] = [[box.windowTitle(), box.text(), box.informativeText()]
                                  for box in boxes]
                for box in boxes:
                    box.done(0)
                window.close()

            QTimer.singleShot(0, fail)
            QTimer.singleShot(0, fail)  # while the first one's box is open
            QTimer.singleShot(1000, close_the_boxes)
        """)
    assert facts["exit"] == 0
    assert facts["boxes"] == [["Unexpected error",
                               "Something went wrong:\n\nValueError: a bad value",
                               f"The details are in {tmp_path / boot.LOG_NAME}"]]
    assert log.count("CRITICAL flexus.gui: Unexpected error") == 2
    assert log.count("ValueError: a bad value") == 2


def test_the_app_opens_the_file_named_on_its_command_line(tmp_path):
    path = tmp_path / "portal.json"
    native_json.save(templates.portal_frame(), path)
    facts, _ = run_the_app(tmp_path, """
        def started(app, window):
            facts["title"] = window.windowTitle()
            facts["status"] = window.message.text()
            window.close()
        """, argv=[str(path)])
    assert facts["exit"] == 0
    assert facts["title"] == "portal.json[*] — Flexus" and facts["status"] == f"Opened {path}"


def test_file_exit_closes_the_window(window, qtbot):
    item(window, "&File", "E&xit").trigger()
    qtbot.waitUntil(lambda: not window.isVisible())


def test_help_about_says_which_flexus_this_is(window, dialogs):
    item(window, "&Help", "&About Flexus").trigger()
    assert dialogs.asked == [("about", "About Flexus", about_text(__version__))]


def test_the_status_bar_has_messages_on_the_left_and_the_units_on_the_right(window):
    window.status("Saved frame.json")
    assert window.message.text() == "Saved frame.json"
    assert window.units.text() == "m · kN · kN·m · MPa   |   Z is up"  # the Tk window's words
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


@pytest.mark.qt_no_exception_capture
def test_ctrl_c_before_the_app_takes_it_over_is_no_unexpected_error(modal_boxes, monkeypatch,
                                                                     caplog, capsys):
    """Until close_on_ctrl_c() runs, Ctrl+C raises KeyboardInterrupt, as in any Python
    program. It ends the app with Python's own message: no box, which modal_boxes would fail,
    and nothing logged as an error."""
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    boot.show_unexpected_errors(None)
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt:
        sys.excepthook(*sys.exc_info())
    assert "KeyboardInterrupt" in capsys.readouterr().err
    assert "Unexpected error" not in caplog.text


def test_the_window_opens_as_it_was_last_closed(qtbot, dialogs, settings):
    first = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(first)
    with qtbot.waitExposed(first):
        first.show()
    first.resize(first.width() + 20, first.height() - 30)
    item(first, "&View", "&Model").trigger()  # hides the Model panel
    assert first.close()
    later = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(later)
    with qtbot.waitExposed(later):
        later.show()
    assert later.size() == first.size() and later.pos() == first.pos()
    assert later.minimumSize() == first.minimumSize()  # as small as the Tk window may be
    assert not later.model_dock.isVisible()
    item(later, "&View", "&Reset layout").trigger()
    assert later.model_dock.isVisible() and not later.model_dock.isFloating()
    assert later.dockWidgetArea(later.model_dock) == Qt.DockWidgetArea.LeftDockWidgetArea
    assert abs(later.model_dock.width() - later.width() // 3) < 10


def test_settings_that_make_no_sense_are_passed_over(qtbot, dialogs, settings):
    """As the window first opens, as the Tk window does: the settings hold anything their
    file says."""
    settings.setValue("window/geometry", "a size")
    settings.setValue("window/state", b"not a layout")
    shown = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(shown)
    with qtbot.waitExposed(shown):
        shown.show()
    screen = shown.screen().availableGeometry()
    assert shown.width() == min(int(0.92 * screen.width()), 1560)
    assert shown.model_dock.isVisible() and abs(shown.model_dock.width() - shown.width() // 3) < 10

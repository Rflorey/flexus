"""The new desktop app's run from start to end, its window and icon, its ribbon and status
bar, what it does with an error that nothing caught and with Ctrl+C in the terminal, and the
size, place and layout that its window keeps from one start to the next."""

import itertools
import json
import os
import subprocess
import sys
import textwrap

import pytest
from PySide6.QtCore import QRect, QSize, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from flexus import __version__
from flexus.app import templates
from flexus.app.help import about_text
from flexus.gui import themes
from flexus.gui.qt import boot
from flexus.gui.qt.boot import SMOKE_SIZE
from flexus.gui.qt.look import Look
from flexus.gui.qt.viewport import NoViewport
from flexus.gui.qt.window import (BOTTOM_SHARE, BROWSER_WIDTH, PROPERTIES_WIDTH, MainWindow,
                                  side_widths, tk_geometry)
from flexus.io import native_json

from .null_viewport import NullViewport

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
    its facts and its log. The child has no 3D view (FLEXUS_VIEWPORT=none): these tests are
    of the app's start and end, which loading VTK, for seconds once the window is up, would
    only slow."""
    code = APP + f"ARGV = {list(argv)!r}\n" + textwrap.dedent(started) + END
    env = dict(os.environ, FLEXUS_LOG_DIR=str(tmp_path), FLEXUS_VIEWPORT="none")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         errors="replace", env=env, timeout=60)
    lines = out.stdout.splitlines()
    assert out.returncode == 0 and lines, out.stdout + out.stderr
    return json.loads(lines[-1]), (tmp_path / boot.LOG_NAME).read_text(encoding="utf-8")


def command(window, text):
    """The window's command named ``text``, as its ribbon and keys reach it."""
    [found] = [a for a in window.actions() if a.text() == text]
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
            window.exit_action.trigger()
        """)
    assert facts["exit"] == 0
    assert facts["loaded before prepare()"] == []
    assert facts["default format"] == [3, 2, "CoreProfile", "OpenGL"]
    assert facts["icon"] == [16, 20, 24, 32, 48, 64, 256]  # 20 for the title bar, as drawn
    assert "The window is open, on Qt's offscreen platform" in log
    assert "geometry=" in (tmp_path / "settings.ini").read_text(encoding="utf-8")


@pytest.mark.parametrize("key", ["SIGINT", pytest.param("SIGBREAK", marks=pytest.mark.skipif(
    sys.platform != "win32", reason="Ctrl+Break is Windows' own"))], ids=["Ctrl+C", "Ctrl+Break"])
def test_ctrl_c_in_the_terminal_closes_the_running_app(tmp_path, key):
    """Python runs a signal handler only when it next runs some Python, and while Qt's event
    loop waits it runs none: without the app's timer, Ctrl+C would wait for the next event
    that does. As from a console, the signal comes from another thread, once the loop waits.
    Ctrl+Break, which the flexus command, here flexus gui --qt, takes as Ctrl+C, closes it
    too. Either ends the app with the command's status for both."""
    facts, _ = run_the_app(tmp_path, f"""
        if hasattr(signal, "SIGBREAK"):  # as flexus.__main__ has it
            signal.signal(signal.SIGBREAK, signal.default_int_handler)

        def started(app, window):
            def ctrl_c():
                facts["pressed"] = time.monotonic()
                signal.raise_signal(signal.{key})

            threading.Timer(0.5, ctrl_c).start()
        """)
    assert facts["exit"] == boot.STOPPED == 130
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
    """python -m flexus.gui.qt frame.json starts on that project, as the Tk app does."""
    path = tmp_path / "portal.json"
    native_json.save(templates.portal_frame(), path)
    facts, _ = run_the_app(tmp_path, """
        def started(app, window):
            facts["title"] = window.windowTitle()
            facts["status"] = window.message.text()
            facts["shown"] = sorted(window.view.project.nodes)
            window.close()
        """, argv=[str(path)])
    assert facts["exit"] == 0
    assert facts["title"] == "portal.json[*] — Flexus" and facts["status"] == f"Opened {path}"
    assert facts["shown"] == [1, 2, 3, 4]


def test_exit_closes_the_window(window, qtbot):
    command(window, "E&xit").trigger()
    qtbot.waitUntil(lambda: not window.isVisible())


def test_help_about_says_which_flexus_this_is(window, dialogs):
    command(window, "&About Flexus").trigger()
    assert dialogs.asked == [("about", "About Flexus", about_text(__version__))]


def test_the_status_bar_has_the_units_then_what_is_selected_and_solved_then_messages(window,
                                                                                    qtbot):
    """As the mockups' status bar: the units first, with the rest of them in their tip, then
    what is selected and how long the analysis took, once there is either, each 16 px after
    the one before, and the latest message after them."""
    window.status("Saved frame.json")
    assert window.message.text() == "Saved frame.json"
    assert window.units.text() == "m · kN · s" and "Z is up" in window.units.toolTip()
    assert window.units.geometry().right() < window.message.geometry().left()
    assert not window.selected.isVisible() and not window.solved_item.isVisible()
    window.new_example("Portal frame (2D)")
    window.run_all()  # solved before it returns, here
    window.view.picked.emit(("member", 2))  # as a click on the beam
    window.status("Saved frame.json")
    items = [window.units, window.selected, window.solved_item, window.message]

    def gaps():
        edges = [item.geometry() for item in items]
        return [after.left() - before.right() - 1 for before, after in itertools.pairwise(edges)]

    qtbot.waitUntil(lambda: all(item.isVisible() for item in items) and gaps() == [16] * 3,
                    timeout=1000)
    assert window.selected.text() == "1 member selected"
    assert window.solved_item.text().startswith("Solved in ")


def test_the_icon_is_the_flexus_mark(qapp):
    """The mockups' mark, in the accent of the look a new install starts in: a rounded square,
    clear at its corners, with the F in the colour on the accent."""
    look = Look(themes.LIGHT)
    image = boot.icon().pixmap(40, 40).toImage()
    def near(found, wanted):
        return all(abs(a - b) <= 2 for a, b in zip(found.getRgb()[:3], wanted.getRgb()[:3],
                                                   strict=True))

    assert image.pixelColor(0, 0).alpha() == 0  # outside its rounded corner
    assert near(image.pixelColor(36, 36), look.color("accent"))
    assert near(image.pixelColor(13, 20), look.color("onAccent"))  # the F's stem


def ribbon(window):
    """The ribbon's commands as it shows them: by tab, its groups, each with the names of its
    buttons; and the buttons that open a menu, by name, with their menus."""
    pages = [window.ribbon.pages.widget(index) for index in range(window.ribbon.pages.count())]
    shown = {tab.text(): [(group.title, [button.defaultAction().iconText()
                                         for button in group.buttons])
                          for group in page.groups]
             for tab, page in zip(window.command_bar.tabs, pages, strict=True)}
    menus = {button.defaultAction().iconText(): button.menu() for page in pages
             for group in page.groups for button in group.buttons if button.menu() is not None}
    return shown, menus


def buttons(window, tab, group):
    """The ribbon's buttons on ``tab`` in ``group``."""
    page = window.ribbon.pages.widget([t.text() for t in window.command_bar.tabs].index(tab))
    [found] = [each for each in page.groups if each.title == group]
    return found.buttons


def test_each_tab_has_its_commands_on_the_ribbon(window):
    shown, menus = ribbon(window)
    assert shown == {
        "Home": [("File", ["New", "Examples", "Open", "Save", "Save as"]),
                 ("Settings", ["Settings"]), ("Help", ["Help"])],
        "Geometry": [("Add", ["Node", "Member"]), ("Edit", ["Delete"])],
        "Model": [("Properties", ["Section", "Material"]), ("Supports", ["Support"]),
                  ("Tables", ["Tables"])],
        "Loads": [("Load cases", ["New case"]), ("Loads", ["Point load", "Member load"]),
                  ("Gravity", ["Self-weight"]),
                  ("Combinations", ["New combination", "Generate", "Table"])],
        "Design": [("Code", ["Design code"]), ("Members", ["Buckling lengths", "Table"]),
                   ("Materials", ["Steel grades"])],
        "Studies": [("Study", ["New study", "Duplicate", "Settings"]),
                    ("Run", ["Run", "Run all"])],
        "Results": [("Result", ["Displacement", "Stress", "Forces", "Mode shape",
                                "Buckling shape"]),
                    ("Display", ["Deformed", "Undeformed ghost", "Labels", "Scale"]),
                    ("Export", ["Image", "Animation", "CSV"])],
        "View": [("Camera", ["3D", "Front", "Top", "Right"]),
                 ("Show", ["Dimensions", "Scale bar"]),
                 ("Panels", ["Browser", "Properties", "Bottom panel", "Reset"]),
                 ("Theme", ["Daylight", "Drafting", "Graphite", "Midnight", "Match Windows"])]}
    assert menus == {"Examples": window.examples, "Help": window.help_menu,
                     "Scale": window.view.scale_menu, "Forces": window.view.forces_menu,
                     "New study": window.new_study_menu, "Tables": window.tables_menu}
    assert [item.text() for item in window.help_menu.actions()] == [
        "&Quick start", "&Units and axes", "", "&About Flexus"]  # About after a rule
    assert [item.text() for item in window.examples.actions()] == list(templates.EXAMPLES)


def test_the_3d_view_has_no_bar_under_it(window):
    """Its cameras and Capture viewport image are on the ribbon, so there is no bar under
    the view, and the view reaches the foot of its card."""
    assert window.view.isVisible() and not hasattr(window.view, "presets")
    assert window.view.pages.geometry().bottom() == window.view.rect().bottom()


def test_the_cameras_are_on_only_while_there_is_a_3d_view_to_turn(qtbot, dialogs,
                                                                    open_window):
    """View ▸ 3D, Front, Top and Side are off while the view loads, and where there is none,
    as with FLEXUS_VIEWPORT=none, rather than do nothing."""
    window = MainWindow(dialogs=dialogs, viewports=lambda parent: NoViewport("none", parent))
    qtbot.addWidget(window)
    cameras = buttons(window, "View", "Camera")
    assert not any(button.isEnabled() for button in cameras)  # loading
    with qtbot.waitExposed(window):
        window.show()
    qtbot.waitUntil(lambda: window.view.viewport is not None)
    assert not any(button.isEnabled() for button in cameras)
    seen_from = window.view.view
    window.view.camera_actions["Top"].trigger()
    assert window.view.view == seen_from != "Top"  # nothing turned
    shown = open_window(NullViewport)
    assert all(button.isEnabled() for button in buttons(shown, "View", "Camera"))


def test_export_says_its_keys_where_it_is_offered(window):
    """On the ribbon, the tip of Results ▸ CSV names Ctrl+E. The bottom panel's button is
    Export plot, with a tip of its own."""
    [csv] = [button for button in buttons(window, "Results", "Export")
             if button.defaultAction() is window.export_action]
    tip = window.export_action.toolTip()
    assert tip.endswith("(Ctrl+E)") and window.export_action.shortcut().toString() == "Ctrl+E"
    assert csv.toolTip() == tip
    assert window.results_panel.export_button.toolTip() == "Export plot"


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
def test_an_unexpected_error_with_no_window_in_use_opens_over_the_main_window(window, qtbot,
                                                                            modal_boxes,
                                                                            monkeypatch):
    """As when Flexus is in the background as a callback fails: the box still opens over
    the window, so it is coloured with it (review: it had no parent, and Windows' white
    title bar over the look's dark body)."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(QApplication, "activeWindow", staticmethod(lambda: None))
    boot.show_unexpected_errors(None)
    modal_boxes.answers.append(QMessageBox.StandardButton.Ok)

    def fail():
        raise ValueError("a bad value")

    QTimer.singleShot(0, fail)
    qtbot.waitUntil(lambda: len(modal_boxes.shown) > 0)
    [box] = modal_boxes.dialogs
    assert box.parentWidget() is window


@pytest.mark.qt_no_exception_capture
def test_an_unexpected_error_opens_a_box_over_the_window_in_use(window, qtbot, modal_boxes,
                                                               monkeypatch):
    """As the window's own boxes do: over it, rather than where Windows puts a window of its
    own, and with its title bar in the look's colours (TitleBars)."""
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    boot.show_unexpected_errors(None)
    modal_boxes.answers.append(QMessageBox.StandardButton.Ok)
    with qtbot.waitActive(window):
        window.activateWindow()

    def fail():
        raise ValueError("a bad value")

    QTimer.singleShot(0, fail)
    qtbot.waitUntil(lambda: len(modal_boxes.shown) > 0)
    [box] = modal_boxes.dialogs
    assert box.parentWidget() is window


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


@pytest.mark.parametrize("screen, least, first", [
    # Full HD, less the taskbar: the least size, 980 by 620, and the widest first, 1560
    (QRect(0, 0, 1920, 1040), QSize(980, 620), QRect(180, 41, 1560, 915)),
    # A laptop's: the least height 85 % of the screen's, under 620
    (QRect(0, 0, 1366, 728), QSize(980, 618), QRect(55, 29, 1256, 640)),
    # A screen to the right of another: on it, and at most 980 high
    (QRect(1920, 0, 2560, 1400), QSize(980, 620), QRect(2420, 140, 1560, 980)),
    # A small one: the least width 90 % of the screen's, under 980
    (QRect(0, 0, 800, 600), QSize(720, 510), QRect(32, 24, 736, 528))],
    ids=["full HD", "laptop", "second screen", "small screen"])
def test_the_window_takes_the_tk_windows_sizes(screen, least, first):
    assert tk_geometry(screen) == (least, first)


#: The bottom panel's height in the mockups, in each look: its card's borders, its strip of
#: tabs and its plot (2·cardBw + tlH + ptabH + plotH).
MOCKUP_BOTTOM = {"daylight": 270, "drafting": 254, "graphite": 262, "midnight": 274}


def laid_out_as_reset(window):
    """Whether the panels are as reset_layout puts them: all shown, the Browser and
    Properties as wide as the mockups', or narrower in a window too narrow for that
    (side_widths), the bottom panel as high as the mockups have it in the window's look, or
    40 % of the middle in a window lower than theirs, as the tests' are, and the ribbon
    unfolded."""
    browser, properties = side_widths(sum(window.main.sizes()))
    bottom = min(MOCKUP_BOTTOM[window.look.name],
                 round(BOTTOM_SHARE * (sum(window.middle.sizes()) + window.middle.handleWidth())))
    return (all(card.isVisible() for card in window.cards.values())
            and all(action.isChecked() for action in window.panel_actions.values())
            and abs(window.browser.width() - browser) <= 1
            and abs(window.properties.width() - properties) <= 1
            and abs(window.bottom.height() - bottom) <= 1 and window.ribbon.isVisible())


def test_the_side_panels_start_as_wide_as_the_mockups_have_them_where_there_is_room():
    assert side_widths(1408 - 16) == (BROWSER_WIDTH, PROPERTIES_WIDTH) == (272, 300)
    assert side_widths(980 - 32) == (272, 300)  # the Tk window's least
    browser, properties = side_widths(704)  # a small screen's window, as the tests'
    assert browser + properties == round(0.65 * 704) and browser < 272 and properties < 300


@pytest.mark.parametrize("name", themes.NAMES)
def test_at_the_mockups_size_the_panels_start_as_the_mockups_have_them(window, qtbot, name):
    """The window under the mockups' title bar: room for the bottom panel as high as the
    mockups have it in each look, which the tests' smaller screen hasn't."""
    window.look_actions[name].trigger()
    window.setMinimumSize(0, 0)
    window.resize(*SMOKE_SIZE)
    window.reset_layout()
    qtbot.waitUntil(lambda: laid_out_as_reset(window), timeout=1000)
    assert (window.browser.width(), window.properties.width(), window.bottom.height()) == (
        BROWSER_WIDTH, PROPERTIES_WIDTH, MOCKUP_BOTTOM[name])


@pytest.mark.parametrize("kept", [{}, {"window/geometry": "a size", "window/layout": 2,
                                       "window/main": b"not a layout", "window/hidden": 7}],
                         ids=["nothing kept", "settings that make no sense"])
def test_the_window_first_opens_as_the_tk_window_does(qtbot, dialogs, settings, kept):
    """Whether nothing was kept from a start before, or what was kept makes no sense, as the
    settings hold whatever someone edits into them: the Tk window's size and place, and the
    panels as the mockups have them."""
    for key, value in kept.items():
        settings.setValue(key, value)
    shown = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(shown)
    with qtbot.waitExposed(shown):
        shown.show()
    least, first = tk_geometry(shown.screen().availableGeometry())
    assert shown.minimumSize() == least
    assert shown.size() == first.size() and shown.pos() == first.topLeft()
    qtbot.waitUntil(lambda: laid_out_as_reset(shown), timeout=1000)


def test_the_window_opens_as_it_was_last_closed(qtbot, dialogs, settings):
    """Its size and place, the panels shown and hidden and how far they were dragged, and
    whether the ribbon was folded away."""
    first = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(first)
    with qtbot.waitExposed(first):
        first.show()
    first.resize(first.width() + 20, first.height() - 30)
    command(first, "Properties").trigger()  # hides Properties
    sizes = first.main.sizes()
    first.main.setSizes([sizes[0] + 40, sizes[1] - 40, sizes[2]])  # the Browser dragged wider
    first.ribbon.collapse.click()
    QApplication.processEvents()  # laid out again without the ribbon
    view, bottom = first.middle.sizes()
    first.middle.setSizes([view - 60, bottom + 60])  # the bottom panel dragged taller
    kept = first.main.sizes(), first.middle.sizes()
    assert first.close()
    later = MainWindow(dialogs=dialogs, settings=settings)
    qtbot.addWidget(later)
    with qtbot.waitExposed(later):
        later.show()
    assert later.size() == first.size() and later.pos() == first.pos()
    assert later.minimumSize() == first.minimumSize()  # as small as the Tk window may be
    assert not later.properties.isVisible() and not later.panel_actions["properties"].isChecked()
    assert later.ribbon.collapsed
    qtbot.waitUntil(lambda: (later.main.sizes()[0], later.middle.sizes()) == (kept[0][0],
                                                                              kept[1]),
                    timeout=1000)


@pytest.mark.parametrize("change", ["hidden", "dragged", "ribbon folded"])
def test_reset_layout_puts_the_panels_back(window, qtbot, change):
    if change == "hidden":
        for name in ("browser", "bottom"):
            window.panel_actions[name].trigger()
        assert not window.browser.isVisible() and not window.bottom.isVisible()
    elif change == "dragged":
        sizes = window.main.sizes()
        window.main.setSizes([sizes[0] + 50, sizes[1] - 100, sizes[2] + 50])
    else:
        window.ribbon.collapse.click()
        assert not window.ribbon.isVisible()
    command(window, "&Reset layout").trigger()
    # Once the window lays its panels out again, as it does when events next run.
    qtbot.waitUntil(lambda: laid_out_as_reset(window), timeout=1000)


def test_choosing_a_tab_unfolds_a_folded_ribbon(window):
    window.ribbon.collapse.click()
    assert window.ribbon.collapsed and not window.ribbon.isVisible()
    window.command_bar.tabs[2].click()
    assert not window.ribbon.collapsed and window.ribbon.isVisible()
    assert window.ribbon.pages.currentIndex() == 2

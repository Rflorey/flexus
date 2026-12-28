"""Starting the new desktop app, from ``python -m flexus.gui.qt`` to its event loop.

Importing this module imports no Qt. prepare() sets the process up before Qt loads:

- QT_API, so that pyvistaqt, which reaches Qt through qtpy, takes PySide6 and not another
  binding a user may have installed: two in one process can crash it;
- a log, flexus-gui.log in %LOCALAPPDATA%\\Flexus\\logs on Windows and in
  ~/.local/state/flexus elsewhere (FLEXUS_LOG_DIR moves it), keeping the previous run's as
  flexus-gui.1.log;
- faulthandler, writing to flexus-gui-crash.log beside it, so that a crash in VTK or a
  graphics driver leaves Python's stack behind;
- on Windows, a taskbar button and icon of the app's own (AppUserModelID flexus.desktop, the
  Tk app's too). And no DPI call: Qt makes the process per-monitor DPI aware by itself, and a
  SetProcessDpiAwareness before it, as the Tk app makes, would lock in a lesser mode.

Under pythonw, which the flexus-gui launcher uses, Python has no console: sys.stdout and
sys.stderr are None. So messages go to the log, explain() says what stops Qt from loading in
a message box, and run() shows any error that nothing caught in a dialog that names the log.

run() gives the window a job runner of its own for its analyses, as the Tk app's launcher
does. If the window closes while an analysis it stopped is still running, the process ends
at once rather than wait for it: only that runner's jobs count, not a script's.
"""

from __future__ import annotations

import argparse
import contextlib
import faulthandler
import json
import logging
import os
import signal
import sys
import time
import traceback
from pathlib import Path

from ... import __version__
from ...app.redact import Redact, quiet_the_sdk
from .. import themes

#: The Windows AppUserModelID, the Tk app's too: a taskbar button pinned while one of the
#: two apps ran starts and groups the other.
APP_ID = "flexus.desktop"
LOG_NAME = "flexus-gui.log"
CRASH_NAME = "flexus-gui-crash.log"
#: The smoke test's exit status when this display has no OpenGL 3.2 for the 3D view.
NO_3D_VIEW = 3
#: The exit status once Ctrl+C or Ctrl+Break in the terminal has closed the window: the
#: flexus command's for either, which shells give a program that Ctrl+C stops.
STOPPED = 130
LOG = logging.getLogger("flexus.gui")
_prepared = False
_log_path = None
_crash_file = None  # stays open for faulthandler for the life of the process


def log_dir():
    """The log's folder: FLEXUS_LOG_DIR if it is set, as in the tests, else one per user."""
    if os.environ.get("FLEXUS_LOG_DIR"):
        return Path(os.environ["FLEXUS_LOG_DIR"])
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(base) / "Flexus" / "logs"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "flexus"


def prepare():
    """Set the process up for the app, before Qt loads, and return the log's path, or None
    if no log file can be written. Only the first call does anything."""
    global _prepared, _log_path
    if not _prepared:
        _prepared = True
        # Told PySide6, and not forced past a binding already loaded, qtpy takes PySide6.
        os.environ["QT_API"] = "pyside6"
        os.environ.pop("FORCE_QT_API", None)
        _log_path = start_logging(log_dir())
        if sys.platform == "win32":
            set_app_id()
    return _log_path


def start_logging(folder):
    """Log to flexus-gui.log in ``folder``, and warnings and errors to stderr too when there
    is one, and turn faulthandler on, writing to flexus-gui-crash.log there. The previous
    run's log is kept as flexus-gui.1.log, and the last crash as flexus-gui-crash.1.log.
    Returns the log's path, or None if the folder can't be written, leaving only stderr."""
    global _crash_file
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)
        console.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        console.addFilter(Redact())
        root.addHandler(console)
    logging.captureWarnings(True)  # with no console, a printed warning would be lost
    quiet_the_sdk()
    path = folder / LOG_NAME
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _keep_previous(path)
        handler = logging.FileHandler(path, encoding="utf-8")
        # Only a crash file that holds a crash is kept, so a crash survives the restarts
        # after it, until the next one.
        _keep_previous(folder / CRASH_NAME, only_if_written=True)
        _crash_file = open(folder / CRASH_NAME, "a", encoding="utf-8")
    except OSError as exc:
        LOG.warning("No log file: %s", exc)
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(Redact())
    root.addHandler(handler)
    faulthandler.enable(file=_crash_file)
    LOG.info("Flexus %s on Python %s (%s), %s", __version__, sys.version.split()[0],
             sys.executable, "with no console" if sys.stderr is None else "with a console")
    return path


def _keep_previous(path, only_if_written=False):
    """Rename the previous run's file at ``path`` to its .1 name, replacing the one there."""
    # Windows won't rename a file that another copy of the app still has open: the two then
    # write to the same one.
    with contextlib.suppress(OSError):  # FileNotFoundError on the first run
        if path.stat().st_size or not only_if_written:
            path.replace(path.with_name(f"{path.stem}.1{path.suffix}"))


def set_app_id():
    """Group the app's windows under a taskbar button and icon of their own, not Python's."""
    import ctypes

    try:
        failed = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError) as exc:
        failed = exc
    if failed:
        LOG.warning("Couldn't set the AppUserModelID: %s", failed)


def current_app_id():
    """The process's AppUserModelID as Windows reports it, or None."""
    import ctypes
    from ctypes import wintypes

    found = wintypes.LPWSTR()
    if ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(found)):
        return None
    value = found.value
    ctypes.windll.ole32.CoTaskMemFree(found)
    return value


def dpi_awareness():
    """The DPI awareness Windows reports for this thread: "per-monitor v2" once Qt has
    started, unless something made a DPI call before it."""
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    current = user32.GetThreadDpiAwarenessContext()
    names = {-1: "unaware", -2: "system", -3: "per-monitor", -4: "per-monitor v2",
             -5: "unaware, GDI scaled"}
    for value, name in names.items():
        if user32.AreDpiAwarenessContextsEqual(current, ctypes.c_void_p(value)):
            return name
    return "unknown"


def explain(text, title="Flexus"):
    """Say ``text`` without any GUI toolkit, so it works when Qt itself won't load: on
    stderr, or with no console to print to, in a Windows message box."""
    if sys.stderr is not None:
        print(text, file=sys.stderr)
    elif sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)  # MB_ICONERROR


#: The Qt log messages the app leaves out, as Qt's logging rules say it: Windows' colour
#: profile of a screen is one Qt can't always read, which is harmless and says so every start.
QUIET_QT = "qt.gui.icc=false"


def logging_rules(environ=None):
    """What QT_LOGGING_RULES should say: QUIET_QT first and the person's own rules after,
    since a later rule wins over an earlier one, so that they can switch it back on."""
    mine = (os.environ if environ is None else environ).get("QT_LOGGING_RULES", "").strip()
    return f"{QUIET_QT};{mine}" if mine else QUIET_QT


def application():
    """The QApplication, made once. Qt's harmless colour-profile warning is turned off, and
    OpenGL 3.2 becomes the default format, which the 3D view needs before the first window
    is made; then the app gets its name and icon."""
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    from . import gl

    app = QApplication.instance()
    if app is None:
        os.environ["QT_LOGGING_RULES"] = logging_rules()
        QSurfaceFormat.setDefaultFormat(gl.surface_format())
        app = QApplication(["flexus"])
    app.setApplicationName("Flexus")
    app.setOrganizationName("Flexus")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(icon())
    return app


def settings():
    """Where the app keeps its window's size, place and layout, and the folder last used,
    from one run to the next: Qt's settings for Flexus, in the registry on Windows and in
    ~/.config/Flexus on Linux, or the ini file that FLEXUS_SETTINGS names, as in the tests.
    application() names them, so it comes first."""
    from PySide6.QtCore import QSettings

    if os.environ.get("FLEXUS_SETTINGS"):
        return QSettings(os.environ["FLEXUS_SETTINGS"], QSettings.Format.IniFormat)
    return QSettings()


def icon():
    """The Flexus mark, as the mockups draw it, in the colours of the look a new install
    starts in, drawn at the sizes Windows asks for, so there is no image file to ship. The
    window draws it in its own look once it opens."""
    from . import icons
    from .look import Look

    look = Look(themes.LIGHT)
    return icons.mark_icon(look.color("accent"), look.color("onAccent"), look.px("markR"))


def show_unexpected_errors(log_path):
    """From now on, log every error that nothing caught, and show it in a dialog that names
    the log, as the Tk app does, rather than lose it: there may be no console, and PySide6
    hands an error in a Qt callback to sys.excepthook and carries on. The dialog opens over
    the window in use, else over the main window, as when Flexus is in the background as
    the error comes, as the window's own boxes do, title bar and all in its look. Only run()
    calls this: under pytest-qt, such an error fails the test instead."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

    def over():
        """The window the box opens over: the one in use, else a main window shown."""
        return QApplication.activeWindow() or next(
            (shown for shown in QApplication.topLevelWidgets()
             if isinstance(shown, QMainWindow) and shown.isVisible()), None)

    showing = False

    def report(kind, error, tb):
        nonlocal showing
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, tb)
            return
        LOG.critical("Unexpected error", exc_info=(kind, error, tb))
        # One dialog at a time: an error in every repaint would stack them up otherwise.
        if showing or QApplication.instance() is None:
            return
        showing = True
        try:
            box = QMessageBox(QMessageBox.Icon.Critical, "Unexpected error",
                              f"Something went wrong:\n\n{kind.__name__}: {error}",
                              QMessageBox.StandardButton.Ok, over())
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)  # not left with the window
            if log_path is not None:
                box.setInformativeText(f"The details are in {log_path}")
            box.setDetailedText("".join(traceback.format_exception(kind, error, tb)))
            box.exec()
        finally:
            showing = False

    sys.excepthook = report


def close_on_ctrl_c(window):
    """Make Ctrl+C in the terminal close ``window``, as its close button does, and on
    Windows Ctrl+Break too, which the flexus command takes as Ctrl+C. Python runs a signal
    handler only between its own instructions, never while Qt's event loop waits, so a
    timer runs a little Python five times a second. Returns a list, which stays empty until
    one of the keys has closed the window."""
    from PySide6.QtCore import QTimer

    closed = []

    def close(number, _frame):
        if window.close():  # False if it stays open, the person keeping unsaved changes
            closed.append(number)

    signal.signal(signal.SIGINT, close)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, close)
    timer = QTimer(window)
    timer.timeout.connect(lambda: None)
    timer.start(200)
    return closed


def forget_closed_streams():
    """Take a closed stdout or stderr for none at all, as pythonw gives the app: nothing
    can be written to either, and parts of Python ask them questions that raise ValueError
    once they are closed. Python 3.14's argparse asks stdout whether it shows colours as
    it makes a parser, so the app would fail before it starts."""
    for name in ("stdout", "stderr"):
        if getattr(getattr(sys, name), "closed", False) is True:
            setattr(sys, name, None)


def arguments(argv):
    """The command line's options, from ``argv``: a project file to open, --smoke-test and
    --no-solve."""
    parser = argparse.ArgumentParser(prog="python -m flexus.gui.qt",
                                     description="Open the new Flexus desktop app.")
    parser.add_argument("file", nargs="?", type=Path, help="a project file to open")
    parser.add_argument("--smoke-test", metavar="PNG", type=Path,
                        help="start the app hidden, show FILE in its interactive 3D view, or "
                             "else the portal frame example, click a member and press keys "
                             "that VTK would take, then solve it and show its deflected "
                             "shape, saving a picture of it as Save image does, save the view "
                             "as PNG, print a line of JSON about it and exit: 0 when it drew, "
                             f"{NO_3D_VIEW} when the display has no OpenGL 3.2, 1 after an error")
    parser.add_argument("--no-solve", action="store_true",
                        help="with --smoke-test, show the model only, without solving it")
    return parser.parse_args(argv)


def run(argv=None):
    """Run the app with ``argv``, the command line by default, opening the project file
    it names, if any, and return its exit status once the window closes: STOPPED if Ctrl+C
    or Ctrl+Break closed it. ``--smoke-test PNG`` runs smoke_test() instead, solving the
    project unless ``--no-solve`` is given too.

    If an analysis that the window stopped is still running then, the process ends at
    once, with that status (leave_at_once)."""
    forget_closed_streams()
    args = arguments(sys.argv[1:] if argv is None else list(argv))
    if args.smoke_test is not None:
        return smoke_test(args.smoke_test, args.file, solve=not args.no_solve)
    log_path = prepare()
    from ...app.jobs import ThreadJobRunner
    from .window import MainWindow

    app = application()
    show_unexpected_errors(log_path)
    runner = ThreadJobRunner()  # the window's, and only its jobs count at the end
    window = MainWindow(settings=settings(), runner=runner)
    window.show()
    window.agent_link.start()  # for ``flexus mcp --window``, if Settings lets agents in
    stopped = close_on_ctrl_c(window)
    LOG.info("The window is open, on Qt's %s platform", app.platformName())
    if args.file is not None:
        window.open(args.file)  # says why if it can't
    status = app.exec()
    if stopped:
        status = STOPPED
    if runner.busy():
        leave_at_once(status)
    return status


def leave_at_once(status):
    """End the process now, with exit status ``status``: the window has closed while an
    analysis it stopped is still running, as it hasn't reached a point where it can stop.
    A thread can't be killed, and one inside a solver can fail as Python shuts down, so
    the process ends without shutting Python down. What is waiting in stdout and stderr is
    written first; the log has written each line as it came."""
    LOG.info("The window closed while its analysis was stopping: leaving at once")
    for stream in (sys.stdout, sys.stderr):  # None under pythonw, which flexus-gui uses
        if stream is not None:
            try:
                stream.flush()
            except (OSError, ValueError):  # a stream closed, or gone with its console
                pass
    os._exit(status)


def smoke_test(path, project_file=None, solve=True):
    """Start the app as run() does, but hidden, and check that its interactive 3D view
    works, with ``project_file`` or else the portal frame example, and unless ``solve`` is
    False, with its results (see try_the_view). Saves the picture as ``path`` and prints
    one line of JSON about the run. Returns 0; NO_3D_VIEW when Qt has no OpenGL 3.2 here,
    with the reason in the JSON; or 1 after an unexpected error, which the JSON names when
    it came in a Qt callback or in the check. Nothing shows on screen and no dialog opens,
    so CI runs it, in a child process, which a graphics driver that crashes takes down
    alone."""
    started = time.perf_counter()
    prepare()
    from . import gl

    app = application()
    errors = []

    def record(kind, error, tb):
        LOG.critical("Unexpected error", exc_info=(kind, error, tb))
        errors.append(f"{kind.__name__}: {error}")

    sys.excepthook = record  # for errors in Qt's callbacks
    facts = {"platform": app.platformName()}
    problem = gl.qt_problem()
    if problem is None:
        try:
            facts.update(try_the_view(path, project_file, solve))
        except Exception:  # in the JSON too, which is all that a script running this reads
            record(*sys.exc_info())
    else:
        facts["skipped"] = problem
    if sys.platform == "win32":
        facts.update(app_id=current_app_id(), dpi_awareness=dpi_awareness())
    facts.update(errors=errors, seconds=round(time.perf_counter() - started, 2))
    LOG.info("Smoke test: %s", facts)
    if sys.stdout is not None:
        print(json.dumps(facts), flush=True)
    if errors:
        return 1
    return 0 if problem is None else NO_3D_VIEW


class NoDialogs:
    """The window's Dialogs in the smoke test, which nobody watches: each box the window
    would open, to ask or to tell, raises instead, naming it, as no one would answer it."""

    def __getattr__(self, name):
        def asked(*args, **_kwargs):
            raise RuntimeError(f"the window would open a box that nobody can answer: "
                               f"{name}{args}")
        return asked


#: The size of the smoke test's window, in Qt's pixels: the mockups' window under its title.
SMOKE_SIZE = (1440, 868)


def try_the_view(path, project_file=None, solve=True):
    """Open ``project_file``, or the portal frame example, in a hidden window with the 3D
    view that the app chooses, as it makes it once the window is up: on a display with
    OpenGL 3.2, the interactive one. Click the middle of the member drawn longest, and press
    w and r, which VTK would take to draw the model as wireframe and to move the camera.

    Then, unless ``solve`` is False, solve the project, as Run analysis does but at once,
    which turns the view to its deflected shape, with a colour bar. Save a picture of that
    as Save image does, drawn again in a render window of its own beside the view's, in
    the folder of ``path`` and named as Save image suggests; the view then draws with its
    own OpenGL again.

    Save the view's picture as ``path``, and return what the smoke test reports: the view's
    kind, what the click picked and what the keys did, the look the window is in, which
    Windows' mode chooses, and whether Windows coloured the title bar, and with ``solve``,
    the result shown, whether it has a colour bar, and where Save image saved it."""
    import numpy as np
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent
    from PySide6.QtWidgets import QApplication

    from ...app import templates
    from ...app.jobs import InlineJobRunner
    from ...io import native_json
    from .window import MainWindow, file_stem

    # An analysis ends before Run analysis returns, and a box that would wait for an answer,
    # such as one saying why an analysis failed, raises instead.
    window = MainWindow(dialogs=NoDialogs(), runner=InlineJobRunner())
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    # The mockups' size, whatever the screen, so the view is drawn the same size on each:
    # a small screen at a large scale would leave it small beside the side panels.
    window.setMinimumSize(0, 0)
    window.resize(*SMOKE_SIZE)
    window.reset_layout()
    window.show()
    try:
        if project_file is None:
            window.session.load(templates.portal_frame())
        else:
            window.session.load(native_json.load(project_file), project_file)
        tab = window.view
        deadline = time.monotonic() + 60
        while tab.viewport is None and tab.failure is None and time.monotonic() < deadline:
            QApplication.processEvents()
        if tab.viewport is None:
            raise RuntimeError(f"the 3D view didn't start: {tab.failure or 'not in a minute'}")
        if tab.viewport.kind != "interactive":
            raise RuntimeError(f"the app made the {tab.viewport.kind} 3D view, not the "
                               "interactive one: is FLEXUS_VIEWPORT set?")
        QApplication.processEvents()  # the view laid out at the window's size
        plotter, renderer = tab.viewport.plotter, tab.viewport.renderer
        # A window on screen draws its view as it shows, and a hidden one may not have yet:
        # drawn once here, the view is surely fitted to the size VTK draws at, which the
        # click is aimed by.
        plotter.grabFramebuffer()
        lines = renderer.scene.members
        if not len(lines.segments):
            raise ValueError("the project has no members to click")
        # Where the middle of each member is drawn, in Qt's pixels from the widget's top
        # left: worked out from the sizes of the widget and of what VTK draws, not from the
        # device pixel ratio that the view goes by, so that a click lands where it should
        # whatever that ratio is, or the view has it wrong.
        width, height = plotter.render_window.GetSize()
        drawn, _ = renderer.to_display(lines.points)
        ends = drawn[lines.segments]
        longest = int(np.argmax(np.linalg.norm(ends[:, 1] - ends[:, 0], axis=1)))
        x, y = ends[longest].mean(axis=0)
        at = QPointF(x * plotter.width() / width,
                     plotter.height() - 1 - y * plotter.height() / height)
        picked = []
        tab.picked.connect(picked.append)
        for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                              (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            QApplication.sendEvent(plotter, QMouseEvent(
                kind, at, plotter.mapToGlobal(at), Qt.MouseButton.LeftButton, buttons,
                Qt.KeyboardModifier.NoModifier))
        camera = plotter.renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetParallelScale())
        for key, text in ((Qt.Key.Key_W, "w"), (Qt.Key.Key_R, "r")):
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                event = QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, text)
                QApplication.sendEvent(plotter, event)
        QApplication.processEvents()
        members = renderer.actors("members")[0].GetProperty()
        facts = {"view": tab.viewport.kind, "pixel_ratio": plotter.devicePixelRatioF(),
                 "members": len(lines.ids),
                 "aimed_at": ["member", lines.ids[lines.owner[longest]]],
                 "picked": picked[0] if picked else None,
                 "members_drawn_as": members.GetRepresentationAsString(),
                 "camera_moved": (camera.GetPosition(), camera.GetParallelScale()) != before,
                 "look": window.look.name,
                 # Whether Windows took the look's colours for the title bar: on Windows 11.
                 "title_bar": window.title_bars.color(window)}
        if solve:
            window.run_analysis()
            sequence = renderer.sequence
            facts.update(result=None if sequence is None else sequence.kind,
                         colour_bar=tab.legend.isVisible())
            saved = Path(path).parent / (f"{file_stem(window.session.project.title)} "
                                         f"{tab.picture_name()}.png")
            tab.save_image(saved)
            facts["saved"] = str(saved)
        # Drawn again by the view, with its own OpenGL, and read back.
        image = plotter.screenshot(str(path), return_img=True)
        return {**facts, "image": list(image.shape), "opengl": opengl(plotter)}
    finally:
        window.close()


def opengl(plotter):
    """The OpenGL that a plotter draws with, from VTK's report: its version and renderer,
    such as llvmpipe, Mesa's software renderer, where there is no GPU. VTK reports nothing
    until the plotter has drawn, which an off-screen one does for its first picture."""
    report = dict(line.split(":", 1) for line in plotter.render_window.ReportCapabilities()
                  .splitlines() if line.startswith("OpenGL") and ":" in line)
    return {name: report.get(f"OpenGL {name} string", "").strip()
            for name in ("version", "renderer")}

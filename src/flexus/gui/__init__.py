"""The desktop apps, for building and solving frames without writing any Python.

There are two: the classic one, built with Tk, which opens by default, and a new one, built
with Qt (flexus.gui.qt), which is to replace it once it does all that the classic one does.
Start one with ``flexus-gui``, ``flexus gui``, ``python -m flexus.gui``, or ``python
main.py`` in the repository folder, optionally followed by a project file to open. ``--qt``
opens the new app and ``--tk`` the classic one, and without either, the FLEXUS_GUI
environment variable chooses, set to qt or tk. main() makes the choice for all four.

The classic app needs matplotlib, which ``pip install -e ".[gui]"`` installs along with the
package, and the Tkinter that comes with most Python installations. The new one needs the
qt extra (see flexus.gui.qt).

flexus.app (the session, reports and templates), the project model
(flexus.core.model.project) and its file (flexus.io.native_json) don't import tkinter,
matplotlib or Qt, so projects can also be built, saved and solved from plain Python.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: The apps, as --qt and --tk and FLEXUS_GUI name them: the new one, built with Qt, and the
#: classic one, built with Tk.
APPS = ("qt", "tk")
#: The app that opens when none is asked for: the classic one, until the new one does all
#: that it does.
DEFAULT_APP = "tk"
NO_TKINTER = ("The Flexus desktop app needs Tkinter, which this Python doesn't include. "
              "On Debian or Ubuntu, install it with: sudo apt install python3-tk")


def install_command(packages):
    """The pip command that installs packages for the Python running now."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":  # the windowless Python shows no pip output
        exe = exe.with_name("python.exe")
    return f'"{exe}" -m pip install {packages}'


def _windows_setup():
    """On Windows, draw sharply on high-DPI screens and show the app's own taskbar icon.
    Only the classic app calls this: the new one, built with Qt, makes no DPI call."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("flexus.desktop")
    except (AttributeError, OSError):
        pass


def which_app(argv, environ=os.environ):
    """The app to open, "qt" or "tk", and what to open it with: ``argv`` without --qt and
    --tk. Either flag beats the FLEXUS_GUI environment variable, qt or tk in any case; with
    neither, DEFAULT_APP opens. Raises ValueError, saying why, for both flags, or for
    FLEXUS_GUI set to anything else."""
    flags = {arg for arg in argv if arg in ("--qt", "--tk")}
    if len(flags) > 1:
        raise ValueError("Give --qt or --tk, not both.")
    args = [arg for arg in argv if arg not in flags]
    if flags:
        return flags.pop().removeprefix("--"), args
    asked = environ.get("FLEXUS_GUI", "").strip().lower()
    if asked and asked not in APPS:
        raise ValueError("FLEXUS_GUI must be qt, for the new desktop app, or tk, for the "
                         f"classic one, not {environ['FLEXUS_GUI']!r}.")
    return asked or DEFAULT_APP, args


def main(argv=None):
    """Open a desktop app, and the project file named on the command line if there is one,
    and return the exit status once its window closes. which_app chooses the app. If it
    can't start, it says why, on stderr, or with no console, as under pythonw, in a box,
    and main returns 1; for a choice that isn't one, 2."""
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        app, args = which_app(argv)
    except ValueError as exc:
        from .qt import boot  # imports no Qt: its explain() needs no GUI toolkit at all

        boot.explain(str(exc))
        return 2
    if app == "qt":
        # Not _windows_setup(): Qt makes the process per-monitor DPI aware by itself, and a
        # DPI call before it would leave it system aware, blurred on a monitor with another
        # scale. flexus.gui.qt.main looks for the app's packages before it imports any, and
        # says what is missing, or what won't load, without opening a window.
        from . import qt

        return qt.main(args)
    return _start_tk(args)


def _start_tk(argv):
    """Open the classic app with ``argv``, a project file to open or nothing, and return its
    exit status once its window closes."""
    if sys.stderr is not None:
        # Said on the console, with no window, as flexus gui must. With no console, as under
        # pythonw, the window says it in a box instead, when App won't import.
        problem = _matplotlib_problem()
        if problem is not None:
            print(problem, file=sys.stderr)
            return 1
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        print(NO_TKINTER, file=sys.stderr)
        return 1
    _windows_setup()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"The Flexus desktop app couldn't open a window: {exc}", file=sys.stderr)
        return 1
    root.title("Flexus")
    try:
        from .app import App
    except ImportError as exc:
        root.withdraw()
        detail = "" if "matplotlib" in str(exc) else f"\n\n({exc})"
        messagebox.showerror("Flexus", "The Flexus desktop app needs matplotlib, which isn't "
                             "installed.\n\nInstall it by running:\n\n"
                             + install_command("matplotlib") + detail, parent=root)
        root.destroy()
        return 1
    from ..app.jobs import ThreadJobRunner

    runner = ThreadJobRunner()
    App(root, argv[0] if argv else None, runner=runner)
    root.mainloop()
    if runner.busy():
        # The window is closed but an analysis it stopped hasn't reached a point where it
        # can stop. A thread can't be killed, and one inside a solver can fail as Python
        # shuts down, so leave at once.
        for stream in (sys.stdout, sys.stderr):  # None under pythonw, which flexus-gui uses
            if stream is not None:
                try:
                    stream.flush()
                except (OSError, ValueError):
                    pass
        os._exit(0)
    return 0


def _matplotlib_problem():
    """Why the classic app can't load matplotlib, or None if it can."""
    try:
        import matplotlib  # noqa: F401  (the window needs it: checked before opening one)
    except ImportError as exc:
        if exc.name != "matplotlib":  # it is there, but something it needs is broken
            return f"The Flexus desktop app couldn't load matplotlib: {exc}"
        return ("The Flexus desktop app needs matplotlib, which isn't installed. In the "
                "Flexus folder, run: uv sync --extra gui\n"
                f"    or, with pip: {install_command('matplotlib')}")
    return None

"""The desktop apps, for building and solving frames without writing any Python.

There are two: the new one, built with Qt (flexus.gui.qt), which opens by default, and the
classic one, built with Tk, which stays for this release (0.4) and goes in the next. Start
one with ``flexus-gui``, ``flexus gui``, ``python -m flexus.gui``, or ``python main.py`` in
the repository folder, optionally followed by a project file to open. ``--tk`` opens the
classic app and ``--qt`` the new one, and without either, the FLEXUS_GUI environment
variable chooses, set to qt or tk. main() makes the choice for all four.

The new app needs the gui extra (see flexus.gui.qt), which ``pip install -e ".[gui]"``
installs along with the package. The classic app needs matplotlib, which the gui extra
includes, and the Tkinter that comes with most Python installations.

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
#: The app that opens when none is asked for: the new one. The classic one opens with --tk
#: or FLEXUS_GUI=tk for this release (0.4), and goes in the next.
DEFAULT_APP = "qt"
#: Added to what stops the new app from starting when FLEXUS_GUI asked for it, rather than
#: --qt: the variable may have been set long before, and forgotten.
ASKED_BY_FLEXUS_GUI = ("The FLEXUS_GUI environment variable asked for the new app: --tk opens "
                       "the classic one.")
#: Added to what stops the new app from starting when the default chose it, rather than
#: --qt or FLEXUS_GUI: the classic app doesn't open by itself in its place.
OPENS_BY_DEFAULT = "The new app opens by default: --tk opens the classic one, for this release."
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
    """The app asked for, "qt" or "tk", or None if none is, and what to open it with:
    ``argv`` without --qt and --tk. Either flag beats the FLEXUS_GUI environment variable,
    which isn't read then; without one, the variable asks, set to qt or tk in any case.
    Raises ValueError, saying why, for both flags, or for FLEXUS_GUI set to anything
    else."""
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
    return asked or None, args


def main(argv=None, *, explain=None):
    """Open a desktop app, and the project file named on the command line if there is one,
    and return the exit status once its window closes. which_app chooses the app, and with
    none asked for, DEFAULT_APP, the new one, opens.

    If the app can't start, main returns 1, or 2 for a choice of app that isn't one, and
    ``explain(text)``, when given, says why before the app's window opens: flexus gui passes
    one that prints on stderr, and main.py one that shows a dialog as well, as the console
    of a double-clicked script closes when it ends. Without it, each app says why as it
    always has: the new one on stderr, or in a message box when there is no console, as
    under pythonw; the classic one in a box when matplotlib won't load, and on stderr when
    there is no Tkinter or no display."""
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        asked, args = which_app(argv)
    except ValueError as exc:
        from .qt import boot  # imports no Qt: its explain() needs no GUI toolkit at all

        (explain or boot.explain)(str(exc))
        return 2
    if (asked or DEFAULT_APP) == "qt":
        # Not _windows_setup(): Qt makes the process per-monitor DPI aware by itself, and a
        # DPI call before it would leave it system aware, blurred on a monitor with another
        # scale. flexus.gui.qt.main looks for the app's packages before it imports any, and
        # says what is missing, or what won't load, without opening a window.
        from . import qt
        from .qt import boot

        if "--qt" not in argv:  # the variable or the default chose it, not --qt
            note = ASKED_BY_FLEXUS_GUI if asked == "qt" else OPENS_BY_DEFAULT
            explain = _with_note(explain or boot.explain, note)
        return qt.main(args, explain=explain)
    return _start_tk(args, explain)


def _with_note(explain, note):
    """``explain``, made to add ``note`` to each text it says."""

    def say(text):
        explain(f"{text}\n\n{note}")

    return say


def _start_tk(argv, explain=None):
    """Open the classic app with ``argv``, a project file to open or nothing, and return its
    exit status once its window closes. With ``explain``, what stops it from starting is
    said with that, before its window opens, a matplotlib that won't load included. Without
    it, a matplotlib that won't load is said in a box over the window, and a missing Tkinter
    or display on stderr."""
    if explain is not None:
        # Before any window, which flexus gui must not open. Without explain, App's import
        # below finds it, and the window says it in a box: flexus-gui runs under pythonw,
        # where nothing printed is seen.
        problem = _matplotlib_problem()
        if problem is not None:
            explain(problem)
            return 1
    say = explain or _print_problem
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        say(NO_TKINTER)
        return 1
    _windows_setup()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        say(f"The Flexus desktop app couldn't open a window: {exc}")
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


def _print_problem(text):
    """Say ``text``, which stops the classic app from starting, on stderr."""
    print(text, file=sys.stderr)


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

"""A desktop app for building and solving frames without writing any Python.

Start it with ``flexus-gui``, ``python -m flexus.gui``, or ``python main.py``
in the repository folder, optionally followed by a project file to open. It
needs matplotlib, which ``pip install -e ".[gui]"`` installs along with the
package, and the Tkinter that comes with most Python installations.

flexus.app (the session, reports and templates), the project model
(flexus.core.model.project)
and its file (flexus.io.native_json) don't import tkinter or matplotlib, so projects can
also be built, saved and solved from plain Python.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

NO_TKINTER = ("The Flexus desktop app needs Tkinter, which this Python doesn't include. "
              "On Debian or Ubuntu, install it with: sudo apt install python3-tk")


def install_command(packages):
    """The pip command that installs packages for the Python running now."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":  # the windowless Python shows no pip output
        exe = exe.with_name("python.exe")
    return f'"{exe}" -m pip install {packages}'


def _windows_setup():
    """On Windows, draw sharply on high-DPI screens and show the app's own taskbar icon."""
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


def main(argv=None):
    """Open the app, and the project file named on the command line if there is one."""
    argv = sys.argv[1:] if argv is None else list(argv)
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

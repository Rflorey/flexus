"""Start the Flexus desktop app.

    python main.py               open the app
    python main.py frame.json    open the app with a saved project
    python main.py --tk          open the classic app, built with Tk, instead

The new app, built with Qt, opens by default. The classic app stays for this release (0.4)
and goes in the next. This runs the code in the src folder next to this file, so nothing
needs installing except what the app needs: NumPy and SciPy, and the gui extra's packages
for the new app, or matplotlib for the classic one. The FLEXUS_GUI environment variable, set
to qt or tk, asks as --qt and --tk do, for a double-click say. If the Python running this
file is too old or can't run the app asked for, or the default, it looks for a Python that
can (this folder's .venv first, then the newest Python 3) and starts the app with that. Only
if there is none does it say what to install. Double-clicking the file works too, and once
the package is installed, the flexus-gui command does the same.
"""

import json
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
SWITCHED = "FLEXUS_MAIN_SWITCHED"  # set when this file restarts itself, so it does so once
#: What both apps need, and what each needs besides: the new app (qt) what
#: flexus.gui.qt.PACKAGES names, and the classic app (tk) matplotlib and Tkinter.
BASE = ("numpy", "scipy")
APPS = {"qt": ("PySide6", "shiboken6", "vtkmodules", "pyvista", "pyvistaqt", "qtpy"),
        "tk": ("matplotlib", "_tkinter")}
#: The app that opens when none is asked for, as in flexus.gui: the new one.
DEFAULT_APP = "qt"
#: Added to what stops the new app when FLEXUS_GUI asked for it, as in flexus.gui.
ASKED_BY_FLEXUS_GUI = ("The FLEXUS_GUI environment variable asked for the new app: --tk opens "
                       "the classic one.")
#: Added to what stops the new app when the default chose it, as in flexus.gui.
OPENS_BY_DEFAULT = "The new app opens by default: --tk opens the classic one, for this release."
# Run by another Python, which may be as old as Python 3.8, so written for it: prints, as
# JSON, that Python's path and the apps it can run.
PROBE = ("import json, sys\n"
         "from importlib.util import find_spec\n"
         "def have(name):\n"
         "    try:\n"
         "        return find_spec(name) is not None\n"
         "    except (ImportError, ValueError):\n"
         "        return False\n"
         f"base = sys.version_info >= (3, 12) and all(have(name) for name in {BASE!r})\n"
         f"apps = [app for app, names in {sorted(APPS.items())!r}\n"
         "        if base and all(have(name) for name in names)]\n"
         "print(json.dumps([sys.executable, apps]))\n")


def install_command(packages):
    """The pip command that installs packages for the Python running this file."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":  # the windowless Python shows no pip output
        exe = exe.with_name("python.exe")
    return f'"{exe}" -m pip install {packages}'


def explain(text):
    """Report a problem, in a dialog too: a double-clicked script has no terminal to read.
    flexus.gui.main is given this too, for what it finds once Flexus is loaded."""
    print(text, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Flexus", text, parent=root)
        root.destroy()
    except Exception:  # no Tk or no display, so the printed message has to do
        pass


def wanted(argv, environ=os.environ):
    """The app asked for, "qt" or "tk", read as flexus.gui.which_app reads it: --qt or
    --tk, else the FLEXUS_GUI environment variable. None if neither asks. Raises
    ValueError, saying why, for both flags, or for FLEXUS_GUI set to anything else."""
    flags = set(arg[2:] for arg in argv if arg in ("--qt", "--tk"))
    if len(flags) > 1:
        raise ValueError("Give --qt or --tk, not both.")
    if flags:
        return flags.pop()
    asked = environ.get("FLEXUS_GUI", "").strip().lower()
    if asked and asked not in APPS:
        raise ValueError("FLEXUS_GUI must be qt, for the new desktop app, or tk, for the "
                         f"classic one, not {environ['FLEXUS_GUI']!r}.")
    return asked or None


def have(name):
    """Whether this Python has the package ``name``, found without importing it."""
    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):  # a package left half-installed
        return False


def missing_packages(app):
    """The packages ``app`` needs that this Python doesn't have. Tkinter isn't counted:
    pip can't install it, and the classic app says where it comes from."""
    return [name for name in BASE + APPS[app] if name != "_tkinter" and not have(name)]


def other_pythons():
    """Commands that start other Pythons worth trying, best first."""
    if os.name == "nt":
        return [[str(HERE / ".venv" / "Scripts" / "python.exe")], ["py", "-3"]]
    return [[str(HERE / ".venv" / "bin" / "python")], ["python3"]]


def probe(command):
    """The path of the Python that ``command`` starts, and the apps it can run, "qt" and
    "tk", or None if it doesn't start or doesn't say."""
    try:
        out = subprocess.run(command + ["-c", PROBE], capture_output=True, text=True,
                             timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode != 0:
            return None
        python, apps = json.loads(out.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, IndexError):
        return None
    return python, apps


def better_python(app):
    """The path of another Python that can run ``app``, the first that other_pythons
    lists, or None."""
    if os.environ.get(SWITCHED):
        return None
    # abspath, not realpath: a venv's python links to a base Python without its packages.
    this = os.path.normcase(os.path.abspath(sys.executable))
    for command in other_pythons():
        found = probe(command)
        if found and app in found[1] and os.path.normcase(os.path.abspath(found[0])) != this:
            return found[0]
    return None


def switch_to(python, argv, reason):
    """Run this file again with another Python, and pass on its exit code."""
    if Path(sys.executable).name.lower() == "pythonw.exe":  # stay without a console window
        windowless = Path(python).with_name("pythonw.exe")
        python = str(windowless) if windowless.exists() else python
    print(f"{reason} Starting the app with {python} instead.", file=sys.stderr)
    env = dict(os.environ, **{SWITCHED: "1"})
    return subprocess.call([python, str(Path(__file__).resolve()), *argv], env=env)


def run(argv=None):
    """Start the app and return its exit code. ``argv`` defaults to the command line."""
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        asked = wanted(argv)
    except ValueError as exc:
        explain(str(exc))
        return 2
    app = asked or DEFAULT_APP
    version = ".".join(str(n) for n in sys.version_info[:3])
    problem = fix = None
    if sys.version_info < (3, 12):
        problem = f"Flexus needs Python 3.12 or newer, but this is Python {version}."
        again = f"main.py --{asked}" if asked else "main.py"  # for the same app
        fix = (f"Run it with a newer Python. On Windows:  py -3 {again}\n"
               f"On macOS or Linux:  python3 {again}")
    else:
        missing = missing_packages(app)
        if missing:
            names = " and ".join([", ".join(missing[:-1]), missing[-1]] if len(missing) > 1
                                 else missing)
            if app == "qt":
                pip = install_command('-e ".[gui]"')
                problem = (f"The new Flexus app needs {names}, which this Python ({version}) "
                           "doesn't have.")
                fix = (f"They come with Flexus's gui extra. In {HERE}, run:\n\n"
                       f"uv sync --extra gui\n\nor, with pip:\n\n{pip}")
                if "--qt" not in argv:  # the variable or the default chose it, not --qt
                    fix += f"\n\n{ASKED_BY_FLEXUS_GUI if asked == 'qt' else OPENS_BY_DEFAULT}"
            else:
                problem = (f"The Flexus app needs {names}, which this Python ({version}) "
                           "doesn't have.")
                fix = f"Install them by running:\n\n{install_command(' '.join(missing))}"
    if problem:
        python = better_python(app)
        if python:
            return switch_to(python, argv, problem)
        explain(f"{problem}\n\n{fix}")
        return 1
    sys.path.insert(0, str(SRC))
    try:
        from flexus.gui import main
    except ImportError as exc:  # installed but broken, such as a NumPy that won't load
        explain(f"The Flexus app couldn't start:\n\n{exc}")
        return 1
    return main(argv, explain=explain)


if __name__ == "__main__":
    sys.exit(run())

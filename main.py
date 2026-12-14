"""Start the frame3d desktop app.

    python main.py               open the app
    python main.py frame.json    open the app with a saved project

This runs the code in the src folder next to this file, so nothing needs
installing except NumPy, SciPy and matplotlib. If the Python running this file
is too old or lacks one of those, it looks for a Python that has them (this
folder's .venv first, then the newest Python 3) and starts the app with that.
Only if there is none does it say what to install. Double-clicking the file
works too, and once the package is installed, the frame3d-gui command does the
same.
"""

import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
PACKAGES = ("numpy", "scipy", "matplotlib")
SWITCHED = "FRAME3D_MAIN_SWITCHED"  # set when this file restarts itself, so it does so once
# Run by another Python: prints that Python's path if it can run the app, else nothing.
PROBE = ("import sys; from importlib.util import find_spec as f; "
         "ok = sys.version_info >= (3, 9) and all(f(m) for m in "
         "('numpy', 'scipy', 'matplotlib', '_tkinter')); print(sys.executable if ok else '')")


def install_command(packages):
    """The pip command that installs packages for the Python running this file."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":  # the windowless Python shows no pip output
        exe = exe.with_name("python.exe")
    return f'"{exe}" -m pip install {packages}'


def explain(text):
    """Report a problem, in a dialog too: a double-clicked script has no terminal to read."""
    print(text, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("frame3d", text, parent=root)
        root.destroy()
    except Exception:  # no Tk or no display, so the printed message has to do
        pass


def missing_packages():
    """The packages the app needs that this Python doesn't have."""
    return [name for name in PACKAGES if find_spec(name) is None]


def other_pythons():
    """Commands that start other Pythons worth trying, best first."""
    if os.name == "nt":
        return [[str(HERE / ".venv" / "Scripts" / "python.exe")], ["py", "-3"]]
    return [[str(HERE / ".venv" / "bin" / "python")], ["python3"]]


def better_python():
    """The path of another Python that can run the app, or None."""
    if os.environ.get(SWITCHED):
        return None
    # abspath, not realpath: a venv's python links to a base Python without its packages.
    this = os.path.normcase(os.path.abspath(sys.executable))
    for command in other_pythons():
        try:
            probe = subprocess.run(command + ["-c", PROBE], capture_output=True, text=True,
                                   timeout=20,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            continue
        found = probe.stdout.strip()
        if probe.returncode == 0 and found and os.path.normcase(os.path.abspath(found)) != this:
            return found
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
    version = ".".join(str(n) for n in sys.version_info[:3])
    problem = fix = None
    # Explaining an old Python is the point of this check, so keep it despite ruff.
    if sys.version_info < (3, 9):  # noqa: UP036
        problem = f"frame3d needs Python 3.9 or newer, but this is Python {version}."
        fix = ("Run it with a newer Python. On Windows:  py -3 main.py\n"
               "On macOS or Linux:  python3 main.py")
    else:
        missing = missing_packages()
        if missing:
            names = " and ".join([", ".join(missing[:-1]), missing[-1]] if len(missing) > 1
                                 else missing)
            problem = f"The frame3d app needs {names}, which this Python ({version}) doesn't have."
            fix = f"Install them by running:\n\n{install_command(' '.join(missing))}"
    if problem:
        python = better_python()
        if python:
            return switch_to(python, argv, problem)
        explain(f"{problem}\n\n{fix}")
        return 1
    sys.path.insert(0, str(SRC))
    try:
        from frame3d.gui import main
    except ImportError as exc:  # installed but broken, such as a NumPy that won't load
        explain(f"The frame3d app couldn't start:\n\n{exc}")
        return 1
    return main(argv)


if __name__ == "__main__":
    sys.exit(run())

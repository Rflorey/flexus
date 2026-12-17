"""The new desktop app, built with Qt (PySide6), which draws its 3D view with VTK.

It is to replace the Tk app in flexus.gui. So far it starts, opens and saves projects, from
files and from the examples, shows them in 3D, to turn and zoom, solves them in the
background and shows and exports their results, and shows the help. Start it with
``flexus gui --qt``, ``flexus-gui --qt`` or ``python main.py --qt``, or without --qt with
the FLEXUS_GUI environment variable set to qt (flexus.gui.main chooses the app for all
three), or with ``python -m flexus.gui.qt``, each followed by a project file to open, if
you like. It needs the qt extra: ``uv sync --extra gui --extra qt``, or ``pip install -e
".[qt]"`` in the Flexus folder.

Importing this package imports no Qt: only its modules do. So the launcher, flexus.gui.main,
and the tests that run without Qt, can ask whether the app can start without loading
anything. missing() looks for the packages the app needs, and load() imports them.
"""

from __future__ import annotations

from importlib.util import find_spec

#: What the app imports: Qt through PySide6 (and its shiboken6), VTK, PyVista, and
#: pyvistaqt, which reaches Qt through qtpy.
PACKAGES = ("PySide6", "shiboken6", "vtkmodules", "pyvista", "pyvistaqt", "qtpy")


def missing():
    """The packages the app needs that aren't installed, found without importing any."""
    lacking = []
    for name in PACKAGES:
        try:
            found = find_spec(name) is not None
        except (ImportError, ValueError):  # a package left half-installed
            found = False
        if not found:
            lacking.append(name)
    return lacking


def available():
    """Whether the app's packages are installed. They may still fail to load: see load()."""
    return not missing()


def load():
    """Set the process up for the app, import it, Qt included, and return the function that
    runs it: ``run(argv) -> exit status``. A missing or broken install raises ImportError
    here, or OSError for a Qt library that won't load, before any window opens."""
    from . import boot

    # Before Qt loads: qtpy then finds QT_API set whenever it loads, and the log and the
    # crash file are open while Qt's libraries load, as a broken install may crash there.
    boot.prepare()
    from . import window  # noqa: F401  (imports PySide6, so a broken install fails here)

    return boot.run


def main(argv=None, *, explain=None):
    """Run the app with ``argv``, the command line by default, and return its exit status.
    When it can't start, say why with ``explain(text)``, by default boot.explain: on stderr,
    or in a message box when there is no console. Then return 1, without opening a window."""
    from . import boot  # imports no Qt

    explain = explain or boot.explain
    lacking = missing()
    if lacking:
        names = " and ".join([", ".join(lacking[:-1]), lacking[-1]] if len(lacking) > 1
                             else lacking)
        explain(f"The new Flexus desktop app needs {names}, which this Python doesn't "
                "have. They come with Flexus's qt extra: in the Flexus folder, run\n"
                "    uv sync --extra gui --extra qt\nor\n    pip install -e \".[qt]\"")
        return 1
    try:
        run = load()
    except (ImportError, OSError) as exc:  # such as "DLL load failed"
        boot.LOG.error("The app couldn't load", exc_info=True)  # the traceback, for the log
        explain(f"The new Flexus desktop app couldn't start: {exc}")
        return 1
    return run(argv)  # outside the try: an ImportError from here on is a real error

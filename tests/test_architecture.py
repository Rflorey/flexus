"""What importing each part of Flexus loads, checked in a fresh Python every time.

The solver, the project model and its file, and flexus.app's reports and templates
must work without a display, so importing them must not load tkinter, matplotlib, Qt or
VTK. The solver must not load the desktop app either, core and fea must not load the
layers above them, and Flexus's own code must not load the old module paths kept
for old scripts. The two desktop apps keep apart: importing the new one, built with Qt,
loads no Tk, and importing the Tk window loads no Qt or VTK. Every module is found
automatically, so a new one is checked as soon as it exists, and the old frame3d names
are checked alongside.

import-linter checks the import statements themselves (see pyproject.toml). These
checks see what an import really loads, which also covers imports made through
importlib, and imports inside functions that run on import. The last ones read the
source: the contracts in pyproject.toml must still cover every module and engine, and
must not be loosened, reordered or replaced; core and the engines must touch no files;
and nothing below the window (core, io, the engines and app) may import by name, through
importlib, __import__ or the like. No import statement shows those calls.
"""

import ast
import configparser
import functools
import json
import os
import pkgutil
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import flexus
from flexus.gui import qt as qt_app

SRC = Path(flexus.__file__).resolve().parents[1]
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
#: Tk and the standard library's Tk programs, matplotlib, Qt (PySide6, shiboken6 and qtpy,
#: which loads a Qt binding) and VTK, with PyVista.
UI_TOOLKITS = ("tkinter", "_tkinter", "matplotlib", "mpl_toolkits", "pylab", "turtle",
               "turtledemo", "idlelib", "PySide6", "shiboken6", "qtpy", "vtk", "vtkmodules",
               "pyvista", "pyvistaqt")
#: Qt and VTK, which the Qt app uses and the Tk window may not.
QT_TOOLKITS = ("PySide6", "shiboken6", "qtpy", "vtk", "vtkmodules", "pyvista", "pyvistaqt")
#: Tk and the standard library's Tk programs, which the Qt app may not use.
TK = ("tkinter", "_tkinter", "turtle", "turtledemo", "idlelib")
#: The Tk window's own modules.
TK_WINDOW = ("flexus.gui.app", "flexus.gui.editors", "flexus.gui.plots")
#: The new desktop app, built with Qt. Its package imports no Qt, since a launcher imports it
#: to ask whether the app can start, but each of its modules may.
QT_APP = "flexus.gui.qt"
#: What starts the Qt app: its package, and boot, which main() imports to say what is missing
#: before it knows whether Qt is installed. So they import Qt only inside functions, and
#: importing them must load no UI toolkit.
QT_LAUNCHER = (QT_APP, f"{QT_APP}.boot")
#: The Qt app's 3D renderer, which draws on any PyVista plotter, off screen too, and the Qt
#: it may not use: Qt itself, and the widgets that draw with it.
RENDERER = f"{QT_APP}.render3d"
NOT_FOR_THE_RENDERER = ("PySide6", "shiboken6", "qtpy", "pyvistaqt", f"{QT_APP}.viewport",
                        f"{QT_APP}.views", f"{QT_APP}.window")
#: The 3D view, the one module that may use pyvistaqt, so that a swap to another Qt widget
#: for VTK changes it alone.
VIEWPORT = f"{QT_APP}.viewport"
#: The old names, kept while scripts move to flexus. They must load no more than flexus does.
SHIMS = ["frame3d", "frame3d.model", "frame3d.elements", "frame3d.properties"]
#: The old module paths inside flexus, kept for old scripts: their names live in core and fea.
OLD_PATHS = ("flexus.model", "flexus.elements", "flexus.properties")
#: What the layers contract leaves out (its exhaustive_ignores): the deprecation warning and
#: the old module paths. Every other subpackage of flexus must be in one of its layers.
OUTSIDE_THE_LAYERS = {"_compat", "model", "elements", "properties"}
GUI = ("flexus.gui", "frame3d.gui")
#: The layers above the engine. Importing any part of Flexus loads core and fea, through
#: flexus/__init__.py, so loaded_by can check only this direction. Core and io are checked
#: without flexus/__init__.py, by loaded_without_flexus_init.
ABOVE_THE_ENGINE = ("flexus.io", "flexus.app")
#: The engines: the packages beside io in the layers contract.
ENGINES = ("flexus.fea",)
#: The flexus command, and the module that starts it and the desktop app.
COMMAND = ("flexus.cli", "flexus.__main__", "flexus.mcp.server", "flexus.mcp.window")
#: What reads and writes no files, since flexus.io does that: core and the engines.
NO_FILES = ("flexus.core", *ENGINES)
#: numpy's functions that read or write files. Names such as load and save are common, so
#: they count only where they resolve to numpy (or scipy).
NUMPY_FILE_FUNCTIONS = {"load", "loadtxt", "genfromtxt", "fromfile", "fromregex", "memmap",
                        "save", "savez", "savez_compressed", "savetxt"}
#: Names that only ever read or write a file, so they count wherever they come from, called
#: or not: an array's tofile, os.fdopen, a Path's read_text and the like, scipy.sparse's
#: save_npz and load_npz, numpy's open_memmap, and logging's file handlers and fileConfig.
FILE_FUNCTIONS = {"tofile", "fdopen", "read_text", "write_text", "read_bytes", "write_bytes",
                  "save_npz", "load_npz", "open_memmap", "FileHandler", "RotatingFileHandler",
                  "TimedRotatingFileHandler", "WatchedFileHandler", "fileConfig"}
#: Methods that read or write a file but whose names are too common to count unless called:
#: a Path's open and an array's dump. (pkgutil.get_data is caught with pkgutil, by the
#: check for imports by name.)
FILE_METHODS = {"open", "dump"}
#: All that core and the engines may take from os. Anything else, such as os.remove, os.write
#: or os.path, counts as touching the file system.
OS_ALLOWED = {"environ", "getenv", "cpu_count", "name", "sep", "linesep", "pathsep"}
#: What the file contract forbids core and the engines to import. It is listed here too, so
#: that a name dropped from pyproject.toml fails a test.
FILE_MODULES = ("io", "json", "csv", "pathlib", "pickle", "shelve", "sqlite3", "tempfile",
                "shutil", "glob", "builtins", "codecs", "fileinput", "linecache", "tomllib",
                "configparser", "plistlib", "xml", "marshal", "dbm", "mmap", "gzip", "bz2",
                "lzma", "zipfile", "tarfile")
#: What imports nothing else from Flexus but core: core, io and the engines.
ONLY_CORE = ("flexus.core", "flexus.io", *ENGINES)
#: What must import nothing by name, which no import statement shows: everything below
#: the window, so app can't load the window or a UI toolkit that way either.
BELOW_THE_WINDOW = (*ONLY_CORE, "flexus.app")
MODULES = ["flexus"] + sorted(
    m.name for m in pkgutil.walk_packages(flexus.__path__, "flexus.")
    if not m.name.endswith(".__main__")) + SHIMS  # running __main__ would start the app
#: For the checks that only read the source: every module of flexus, __main__ ones too.
SOURCES = ["flexus"] + sorted(m.name for m in pkgutil.walk_packages(flexus.__path__, "flexus."))
#: The Qt app's modules but those that start it: the ones that may load Qt and VTK.
QT_MODULES = [m for m in MODULES if m.startswith(QT_APP + ".") and m not in QT_LAUNCHER]
#: The only modules allowed to load a UI toolkit: the Tk window, its plots and its member
#: diagrams, and the Qt app's modules but its launcher.
UI_MODULES = {*TK_WINDOW, "flexus.gui.diagrams", *QT_MODULES}


def within(module, packages):
    return any(module == p or module.startswith(p + ".") for p in packages)


def skip_unless_installed(module):
    """Skip unless what ``module`` needs is installed: the Qt app's packages for its
    modules, and matplotlib and tkinter for the Tk window's."""
    if module in QT_MODULES:
        lacking = qt_app.missing()
        if lacking:
            pytest.skip(f"the Qt app needs {', '.join(lacking)}")
    elif module in UI_MODULES:
        pytest.importorskip("matplotlib")
        pytest.importorskip("tkinter")


@functools.cache
def loaded_by(module):
    """The modules a fresh Python loads to import ``module`` (not those it starts with)."""
    if module == "flexus.mcp.server":  # it needs the SDK, which only the mcp extra installs
        pytest.importorskip("mcp")
    code = ("import json, sys\n"
            "before = set(sys.modules)\n"
            f"import {module}\n"
            "print(json.dumps([sys.modules['flexus'].__file__,"
            " sorted(set(sys.modules) - before)]))")
    path = [str(SRC)] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(path))
    # The old frame3d names warn on import, as they should; that warning isn't checked here.
    out = subprocess.run([sys.executable, "-W", "ignore::DeprecationWarning", "-c", code],
                         capture_output=True, text=True, env=env, cwd=SRC, timeout=120)
    assert out.returncode == 0, out.stderr
    where, modules = json.loads(out.stdout)
    assert Path(where).resolve() == Path(flexus.__file__).resolve()  # the flexus under test
    return frozenset(modules)


@functools.cache
def loaded_without_flexus_init(module):
    """Like loaded_by, but flexus/__init__.py doesn't run, so fea and _compat stay unloaded
    unless ``module`` loads them itself."""
    code = ("import json, sys, types\n"
            "package = types.ModuleType('flexus')\n"
            f"package.__path__ = [{str(SRC / 'flexus')!r}]\n"
            "sys.modules['flexus'] = package\n"
            "before = set(sys.modules)\n"
            f"import {module}\n"
            "print(json.dumps(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=SRC, timeout=120)
    assert out.returncode == 0, out.stderr
    return frozenset(json.loads(out.stdout))


def linter():
    """The [tool.importlinter] table of pyproject.toml: its session options and contracts."""
    if not PYPROJECT.exists():
        pytest.skip("no pyproject.toml next to the tests")
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["importlinter"]


def contracts():
    return linter()["contracts"]


def test_lint_imports_reads_these_contracts():
    """lint-imports takes its contracts from setup.cfg or .importlinter before pyproject.toml,
    so an [importlinter] section in either would replace every contract checked here."""
    for name in ("setup.cfg", ".importlinter"):
        path = PYPROJECT.parent / name
        if path.exists():
            config = configparser.ConfigParser()
            config.read(path, encoding="utf-8")
            assert "importlinter" not in config, f"{name} replaces the contracts in pyproject.toml"


def the_layers(every):
    """The layers contract, and the set of names in each of its layers."""
    layers = [c for c in every if c["type"] == "layers"]
    assert len(layers) == 1, "can't find the layers contract in pyproject.toml"
    return layers[0], [{n.strip() for n in re.split("[|:]", layer)}
                       for layer in layers[0]["layers"]]


def test_the_module_list_finds_every_part():
    for name in (*OLD_PATHS, "flexus.core", "flexus.core.linalg", "flexus.core.model.project",
                 "flexus.fea", "flexus.fea.model", "flexus.fea.mesh", "flexus.fea.checks",
                 "flexus.fea.analyses.buckling", "flexus.io", "flexus.io.native_json",
                 "flexus.app", "flexus.app.help", "flexus.app.jobs", "flexus.app.reports",
                 "flexus.app.session", "flexus.app.templates", "flexus.cli", "flexus.core.jobs",
                 "flexus.gui", "flexus.gui.diagrams", "flexus.gui.palette",
                 "flexus.gui.themes", "flexus.gui.themes.tokens", QT_APP,
                 "flexus.gui.qt.boot", "flexus.gui.qt.bridge", "flexus.gui.qt.dialogs",
                 "flexus.gui.qt.gl", "flexus.gui.qt.texts", "flexus.gui.qt.window", RENDERER,
                 "flexus.gui.qt.viewport", "flexus.gui.qt.views"):
        assert name in MODULES
    assert UI_MODULES <= set(MODULES), "UI_MODULES names a module that no longer exists"


def test_every_file_of_flexus_is_in_the_module_list():
    """A folder without an __init__.py still imports, and ships, as a namespace package,
    but pkgutil (so every check here) and lint-imports pass over it."""
    files = {".".join(f.relative_to(SRC).with_suffix("").parts).removesuffix(".__init__")
             for f in (SRC / "flexus").rglob("*.py") if f.stem != "__main__"}  # as MODULES
    assert files == set(MODULES) - set(SHIMS)


@pytest.mark.parametrize("module", [m for m in MODULES if m not in UI_MODULES])
def test_importing_loads_no_ui_toolkit(module):
    toolkits = sorted({m.split(".")[0] for m in loaded_by(module)} & set(UI_TOOLKITS))
    assert not toolkits, f"importing {module} loads {toolkits}"


def test_the_toolkit_contract_covers_every_module_but_the_window():
    """The import-linter contract lists its modules by hand. A new module that it misses
    could import a UI toolkit inside a function, which only the contract would see."""
    every = contracts()
    contract = [c for c in every if "UI toolkit" in c["name"]]
    assert len(contract) == 1, "can't find the UI toolkit contract in pyproject.toml"
    assert set(UI_TOOLKITS) <= set(contract[0]["forbidden_modules"])
    # Every source module stands for its package (test_no_contract_is_loosened checks the rest).
    assert contract[0]["type"] == "forbidden"
    assert contract[0].get("as_packages", True) is True
    # flexus itself can't be listed there without everything under it, so it has its own.
    # The Qt binding contract has flexus for its source too, but forbids no UI toolkit.
    root = [c for c in every if c.get("source_modules") == ["flexus"]
            and set(UI_TOOLKITS) & set(c.get("forbidden_modules", ()))]
    assert len(root) == 1, "can't find the contract for flexus/__init__.py"
    assert root[0]["type"] == "forbidden" and root[0].get("as_packages") is False
    assert set(UI_TOOLKITS) <= set(root[0]["forbidden_modules"])
    # flexus.gui imports tkinter only to start the Tk app, and the Qt app's launcher imports
    # Qt only once it is known to be installed.
    launcher = {"flexus", "flexus.gui", *QT_LAUNCHER}
    missed = [m for m in MODULES if m.startswith("flexus") and m not in UI_MODULES | launcher
              and not within(m, contract[0]["source_modules"])]
    assert not missed, (f"add {missed} to the UI toolkit contract's source_modules, or to "
                        "UI_MODULES here if they are part of the window")


def test_the_qt_binding_contract_keeps_its_reach():
    """Flexus supports one Qt binding, PySide6, so no part of it may import another."""
    every = contracts()
    found = [c for c in every if "PyQt5" in c.get("forbidden_modules", ())]
    assert len(found) == 1, "can't find the contract that keeps other Qt bindings out"
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True
    assert found[0]["source_modules"] == ["flexus"], "the Qt binding contract must cover flexus"
    assert {"PyQt5", "PyQt6", "PySide2"} <= set(found[0]["forbidden_modules"])


def test_the_member_diagrams_contract_keeps_them_to_2d_matplotlib():
    """A window of any toolkit draws the member diagrams on its own canvas, so gui.diagrams
    may use matplotlib, in 2D, and nothing else a window uses. It is a UI module, which no
    run-time check here covers, and importing matplotlib.figure loads mplot3d anyway, so
    only the contract sees what it imports. import-linter can't name pyplot, a part of
    matplotlib, so the source is read for that."""
    every = contracts()
    found = [c for c in every if "flexus.gui.diagrams" in c.get("source_modules", ())
             and "flexus.gui.plots" in c.get("forbidden_modules", ())]
    assert len(found) == 1, "can't find the member diagrams' contract in pyproject.toml"
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True
    tk_window = {"flexus.gui.app", "flexus.gui.editors", "flexus.gui.plots"}
    wanted = (set(UI_TOOLKITS) - {"matplotlib"}) | tk_window
    dropped = sorted(wanted - set(found[0]["forbidden_modules"]))
    assert not dropped, f"the member diagrams' contract no longer forbids {dropped}"
    tree = ast.parse(source_of("flexus.gui.diagrams").read_text(encoding="utf-8"))
    pyplot = sorted(name for node in ast.walk(tree) for name in imported_names(node)
                    if within(name, ("matplotlib.pyplot",)))
    assert not pyplot, f"flexus.gui.diagrams imports {pyplot}"


def test_the_qt_app_contract_keeps_tk_and_the_tk_window_out():
    """The Qt app may use neither Tk, nor mplot3d, nor the Tk window. import-linter can't
    name pyplot, part of matplotlib, so the source is read for that: pyplot keeps figures
    of its own and picks a backend for them, and the app draws on canvases of its own."""
    every = contracts()
    found = [c for c in every if c.get("source_modules") == [QT_APP]]
    assert len(found) == 1, "can't find the Qt app's contract in pyproject.toml"
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True
    dropped = sorted({*TK, "mpl_toolkits", "pylab", *TK_WINDOW}
                     - set(found[0]["forbidden_modules"]))
    assert not dropped, f"the Qt app's contract no longer forbids {dropped}"
    pyplot = sorted(f"{module} imports {name}" for module in SOURCES if within(module, (QT_APP,))
                    for node in ast.walk(ast.parse(source_of(module).read_text(encoding="utf-8")))
                    for name in imported_names(node) if within(name, ("matplotlib.pyplot",)))
    assert not pyplot, pyplot


def test_the_renderer_contract_keeps_qt_out():
    """The 3D renderer draws on any PyVista plotter, so that it draws pictures off screen and
    the widget it draws in can be swapped, so it may import no Qt, nor those widgets."""
    every = contracts()
    found = [c for c in every if c.get("source_modules") == [RENDERER]]
    assert len(found) == 1, "can't find the 3D renderer's contract in pyproject.toml"
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True
    dropped = sorted(set(NOT_FOR_THE_RENDERER) - set(found[0]["forbidden_modules"]))
    assert not dropped, f"the 3D renderer's contract no longer forbids {dropped}"


def test_the_renderer_loads_no_qt():
    """The contract sees import statements. This sees what importing the renderer really
    loads, so it would also catch PyVista or VTK loading Qt for it."""
    skip_unless_installed(RENDERER)
    qt = sorted(m for m in loaded_by(RENDERER) if within(m, NOT_FOR_THE_RENDERER))
    assert not qt, f"importing {RENDERER} loads {qt}"


def test_only_the_3d_view_imports_pyvistaqt():
    """pyvistaqt is new code that changes often, so only the 3D view imports it. No contract
    can say so: whatever shows the 3D view imports pyvistaqt through it, which a forbidden
    contract would catch unless it ignored that import, and test_no_contract_is_loosened
    rules that out. So the source is read, function-level imports included."""
    found = sorted(f"{module} imports {name}" for module in SOURCES if module != VIEWPORT
                   for node in ast.walk(ast.parse(source_of(module).read_text(encoding="utf-8")))
                   for name in imported_names(node) if within(name, ("pyvistaqt",)))
    assert not found, found


def test_the_tk_window_contract_covers_every_module_beside_it():
    """The modules of flexus.gui, but the launcher, which is to start either app, and the
    Qt app, are the Tk window and what it shares with the Qt app, so none may import Qt, VTK
    or the Qt app. The contract lists them by hand, so a new one must be added there."""
    every = contracts()
    found = [c for c in every if QT_APP in c.get("forbidden_modules", ())]
    assert len(found) == 1, "can't find the Tk window's contract in pyproject.toml"
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True
    dropped = sorted({*QT_TOOLKITS, QT_APP} - set(found[0]["forbidden_modules"]))
    assert not dropped, f"the Tk window's contract no longer forbids {dropped}"
    beside = [m for m in MODULES if within(m, ("flexus.gui",)) and m != "flexus.gui"
              and not within(m, (QT_APP,))]
    missed = sorted(m for m in beside if not within(m, found[0]["source_modules"]))
    assert not missed, f"add {missed} to the Tk window's contract's source_modules"


def test_no_contract_is_loosened():
    """A contract that ignores imports or allows indirect ones, a layers contract that leaves
    a subpackage out or changes the order, or a session option that skips imports or swaps
    in a contract type of its own, passes over what it should catch, and nothing else
    notices."""
    session = linter()
    assert session.get("include_external_packages") is True, "the forbidden contracts need it"
    assert not session.get("exclude_type_checking_imports"), "check TYPE_CHECKING imports too"
    assert not session.get("contract_types"), "custom contract types can replace built-in ones"
    every = session["contracts"]
    for c in every:
        assert not c.get("ignore_imports"), f"{c['name']!r} ignores imports"
        assert not c.get("allow_indirect_imports"), f"{c['name']!r} allows indirect imports"
    contract, layers = the_layers(every)
    assert contract["containers"] == ["flexus"]
    assert contract.get("exhaustive") is True, "the layers contract must be exhaustive"
    assert set(contract.get("exhaustive_ignores", [])) == OUTSIDE_THE_LAYERS
    subpackages = {m.split(".")[1] for m in MODULES if m.startswith("flexus.")}
    missed = sorted(subpackages - set().union(*layers) - OUTSIDE_THE_LAYERS)
    assert not missed, f"put {missed} in a layer of the layers contract"
    # "fea : io" would let fea and io import each other; "fea | io" keeps them apart.
    assert not any(":" in layer for layer in contract["layers"]), "use '|' between siblings"
    # The order is the rule: each layer imports only the layers below it.
    engines = {e.removeprefix("flexus.") for e in ENGINES}
    assert layers == [{"__main__"}, {"gui", "cli", "mcp"}, {"app"}, {"io", *engines}, {"core"}], (
        "the layers must stay __main__ > (gui | cli | mcp) > app > (io | each engine) > core")


def test_the_no_threads_contract_keeps_its_reach():
    every = contracts()
    found = [c for c in every if "threading" in c.get("forbidden_modules", ())]
    assert len(found) == 1, "can't find the contract that keeps threads out of the engines"
    missed = sorted(set(ONLY_CORE) - set(found[0]["source_modules"]))
    assert not missed, f"add {missed} to the no-threads contract's source_modules"
    assert {"threading", "_thread", "multiprocessing", "concurrent", "asyncio",
            "subprocess"} <= set(found[0]["forbidden_modules"])
    assert found[0]["type"] == "forbidden" and found[0].get("as_packages", True) is True


def test_the_compat_and_old_path_contracts_keep_their_reach():
    every = contracts()
    compat = [c for c in every if "flexus._compat" in c.get("forbidden_modules", ())]
    assert len(compat) == 1, "can't find the flexus._compat contract in pyproject.toml"
    missed = sorted(set(ONLY_CORE) - set(compat[0]["source_modules"]))
    assert not missed, f"add {missed} to the flexus._compat contract's source_modules"
    old = [c for c in every if "flexus.model" in c.get("forbidden_modules", ())]
    assert len(old) == 1, "can't find the old module paths contract in pyproject.toml"
    assert "flexus.*" in old[0]["source_modules"], "the old paths contract must cover flexus.*"
    assert {*OLD_PATHS, "frame3d"} <= set(old[0]["forbidden_modules"])
    for c in compat + old:
        assert c["type"] == "forbidden" and c.get("as_packages", True) is True


def test_the_file_contract_covers_core_and_every_engine():
    every = contracts()
    _, layers = the_layers(every)
    beside_io = [names for names in layers if "io" in names][0]
    assert {f"flexus.{n}" for n in beside_io - {"io"}} == set(ENGINES), "update ENGINES"
    files = [c for c in every if "read or write files" in c["name"]]
    assert len(files) == 1, "can't find the file contract in pyproject.toml"
    missed = sorted(set(NO_FILES) - set(files[0]["source_modules"]))
    assert not missed, f"add {missed} to the file contract's source_modules"
    assert files[0]["type"] == "forbidden" and files[0].get("as_packages", True) is True
    dropped = sorted(set(FILE_MODULES) - set(files[0]["forbidden_modules"]))
    assert not dropped, f"the file contract no longer forbids {dropped}"


def source_of(module):
    base = SRC.joinpath(*module.split("."))
    return base / "__init__.py" if base.is_dir() else base.with_suffix(".py")


def imported_names(node):
    """The dotted names an import statement brings in (relative imports give none)."""
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and not node.level:
        return [f"{node.module}.{a.name}" for a in node.names]
    return []


def dotted_name(node):
    """``a.b.c`` for a chain of attributes that starts at a name, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else None


def touches_files(name):
    """Whether a dotted name, such as numpy.save or os.remove, reads or writes files."""
    parts = name.split(".")
    return ((parts[0] == "os" and len(parts) > 1 and parts[1] not in OS_ALLOWED)
            or within(name, ("scipy.io",))
            or (within(name, ("numpy", "scipy")) and parts[-1] in NUMPY_FILE_FUNCTIONS)
            or parts[-1] in FILE_FUNCTIONS)


def file_calls(path):
    """What in a source file touches the file system. Each name is resolved through the
    module's imports first (np, numpy, scipy and os stand for themselves even without one),
    so an alias or a submodule hides nothing. Found, called or not: numpy's file functions,
    scipy.io, anything from os but OS_ALLOWED, open and FILE_FUNCTIONS; calls to
    FILE_METHODS; and imports of any of these by name. The file contract forbids the file
    modules themselves."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bound = {"np": "numpy", "numpy": "numpy", "scipy": "scipy", "os": "os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:  # "import a.b" binds a, and "import a.b as c" binds c to a.b
                top = a.name.split(".")[0]
                bound[a.asname or top] = a.name if a.asname else top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for a in node.names:
                bound[a.asname or a.name] = f"{node.module}.{a.name}"
    found = set()
    for node in ast.walk(tree):
        found |= {name for name in imported_names(node)
                  if touches_files(name) or name.rsplit(".", 1)[-1] in FILE_METHODS}
        if isinstance(node, ast.Attribute):
            name = dotted_name(node)
            if name:
                head, _, rest = name.partition(".")
                name = f"{bound.get(head, head)}.{rest}"
            else:  # reached through a call or the like: only its own name tells
                name = node.attr
            if touches_files(name):
                parts = name.split(".")
                found.add(f"os.{parts[1]}" if parts[0] == "os" else
                          "scipy.io" if within(name, ("scipy.io",)) else node.attr)
        # A name an import binds is found at the import.
        if isinstance(node, ast.Name) and node.id not in bound and (
                node.id == "open" or node.id in FILE_FUNCTIONS):
            found.add(node.id)
        f = node.func if isinstance(node, ast.Call) else None
        if isinstance(f, ast.Attribute) and f.attr in FILE_METHODS:
            found.add(f.attr)
    return found


def test_file_calls_finds_open_and_numpy_files(tmp_path):
    source = tmp_path / "probe.py"
    source.write_text("def f(a):\n    with open('x') as h:\n        h.read()\n"
                      "    np.loadtxt('y')\n    a.tofile('z')\n    np.zeros(3)\n",
                      encoding="utf-8")
    assert file_calls(source) == {"open", "loadtxt", "tofile"}
    source.write_text("import numpy as _np\nfrom numpy import save\nfrom scipy import io\n"
                      "def f(a, path):\n    _np.savez('x', a)\n    a.dump('y')\n"
                      "    os.open('z', 1)\n    path.write_text('t')\n    path.read_bytes()\n",
                      encoding="utf-8")
    assert file_calls(source) == {"numpy.save", "scipy.io", "savez", "dump", "open", "os.open",
                                  "write_text", "read_bytes"}
    source.write_text("import os as _os\nfrom os import open as file_open, getenv\n"
                      "def f(fd, path):\n    _os.remove(path)\n    os.write(fd, b'x')\n"
                      "    file_open(path, 0)\n    delete = os.unlink\n"
                      "    return os.environ.get('X'), os.cpu_count(), getenv('Y'), delete\n",
                      encoding="utf-8")
    assert file_calls(source) == {"os.remove", "os.write", "os.open", "os.unlink"}
    source.write_text("import scipy as _sc\nimport scipy.sparse as sp\nimport logging\n"
                      "from numpy.lib.format import open_memmap\n"
                      "def f(path, K):\n    sp.save_npz(path, K)\n    _sc.io.savemat(path, {})\n"
                      "    save, opener = np.save, open\n"
                      "    return logging.FileHandler(path), open_memmap\n", encoding="utf-8")
    assert file_calls(source) == {"save_npz", "scipy.io", "save", "open", "FileHandler",
                                  "numpy.lib.format.open_memmap"}
    # Submodule aliases, nested paths, and file functions imported by name or never called.
    source.write_text("import numpy.lib.npyio as nio\nimport scipy.sparse as sp\n"
                      "import logging.handlers\nfrom numpy import lib\n"
                      "from logging import FileHandler as Handler\n"
                      "from logging.handlers import RotatingFileHandler\n"
                      "def f(path, K):\n    writer = sp.save_npz\n    writer(path, K)\n"
                      "    np.lib.npyio.savetxt(path, K)\n    nio.savez(path, K)\n"
                      "    reader = lib.npyio.load\n"
                      "    return (Handler(path), RotatingFileHandler(path), reader,\n"
                      "            logging.handlers.WatchedFileHandler(path))\n",
                      encoding="utf-8")
    assert file_calls(source) == {"save_npz", "savetxt", "savez", "load", "WatchedFileHandler",
                                  "logging.FileHandler", "logging.handlers.RotatingFileHandler"}
    # Loads and saves that aren't numpy's are no files; nor is an attribute named open.
    source.write_text("def f(model, case, section):\n    model.save(case.load)\n"
                      "    return case.load_vector(), section.open, model.dump\n",
                      encoding="utf-8")
    assert file_calls(source) == set()


@pytest.mark.parametrize("module", [m for m in SOURCES if within(m, NO_FILES)])
def test_core_and_the_engines_open_no_files(module):
    """The file contract sees imports only; this sees open(), numpy's load and save, os and
    the like."""
    calls = sorted(file_calls(source_of(module)))
    assert not calls, f"{module} calls {calls}"


#: Modules that import other modules by name: importlib, pkgutil.resolve_name, runpy and
#: pydoc.locate.
BY_NAME_MODULES = ("importlib", "pkgutil", "runpy", "pydoc")
#: Names that can import a module by name, or reach something that does.
BY_NAME = {"__import__", "import_module", "resolve_name", "run_module", "run_path",
           "__builtins__", "exec", "eval"}


def imports_by_name(path):
    """What in a source file can import a module by name: BY_NAME_MODULES, imported in any
    form, and BY_NAME wherever it appears, called or not, or as a string for getattr. Only
    a name put together at run time gets through."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        found |= {name for name in imported_names(node) if within(name, BY_NAME_MODULES)}
        name = (node.id if isinstance(node, ast.Name) else
                node.attr if isinstance(node, ast.Attribute) else
                node.value if isinstance(node, ast.Constant) else None)
        if isinstance(name, str) and name in BY_NAME:
            found.add(name)
    return found


def test_imports_by_name_finds_every_form(tmp_path):
    source = tmp_path / "probe.py"
    source.write_text("import sys, pkgutil, runpy\nfrom pydoc import locate\n"
                      "def f(name='import_module'):\n"
                      "    getattr(sys.modules['importlib'], name)('flexus.io')\n"
                      "    load = __import__\n    exec('import flexus.io')\n"
                      "    __builtins__['__import__']('flexus.io')\n"
                      "    pkgutil.resolve_name('flexus.io')\n    runpy.run_module('flexus.io')\n"
                      "    return load, locate('flexus.io')\n", encoding="utf-8")
    assert imports_by_name(source) == {"pkgutil", "runpy", "pydoc.locate", "import_module",
                                       "__import__", "exec", "__builtins__", "resolve_name",
                                       "run_module"}


@pytest.mark.parametrize("module", [m for m in SOURCES if within(m, BELOW_THE_WINDOW)])
def test_nothing_below_the_window_imports_by_name(module):
    """import-linter sees import statements only, and loaded_by only what runs on import, so
    an importlib call inside a function would pass both."""
    calls = sorted(imports_by_name(source_of(module)))
    assert not calls, f"{module} calls {calls}"


@pytest.mark.parametrize("module", COMMAND)
def test_the_command_imports_nothing_by_name(module):
    """So it can't load the window, or a UI toolkit, without an import statement either."""
    calls = sorted(imports_by_name(source_of(module)))
    assert not calls, f"{module} calls {calls}"


def test_running_the_command_loads_no_window_or_ui_toolkit():
    """flexus.__main__ imports the window only to start it. MODULES leaves __main__ modules
    out, since importing some of them starts a program, so this runs the command instead."""
    project = Path(__file__).parent / "data" / "projects" / "v1" / "portal_frame.json"
    code = ("import sys\n"
            "from flexus.__main__ import main\n"
            f"codes = [main(['check', {str(project)!r}]), main(['run', {str(project)!r}])]\n"
            "ui = sorted(m for m in sys.modules\n"
            f"           if m.split('.')[0] in {UI_TOOLKITS!r} or m.split('.')[:2] == "
            "['flexus', 'gui'])\n"
            "print(codes, ui)\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         check=True)
    assert out.stdout.splitlines()[-1] == "[0, 0] []", out.stdout + out.stderr


@pytest.mark.parametrize("module", [m for m in MODULES if not within(m, GUI)])
def test_the_solver_does_not_load_the_gui(module):
    gui = sorted(m for m in loaded_by(module) if within(m, GUI))
    assert not gui, f"importing {module} loads {gui}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if not within(m, ABOVE_THE_ENGINE + GUI + COMMAND)])
def test_core_and_fea_do_not_load_io_or_app(module):
    above = sorted(m for m in loaded_by(module) if within(m, ABOVE_THE_ENGINE))
    assert not above, f"importing {module} loads {above}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if m not in OLD_PATHS and not m.startswith("frame3d")])
def test_flexus_does_not_load_its_old_module_paths(module):
    skip_unless_installed(module)
    old = sorted(set(OLD_PATHS) & loaded_by(module))
    assert not old, f"importing {module} loads {old}"


@pytest.mark.parametrize("module", [*QT_LAUNCHER, *QT_MODULES])
def test_the_qt_app_loads_no_tk(module):
    """import-linter can't forbid matplotlib's Tk backend, matplotlib.backends.backend_tkagg,
    which loads Tk: it is part of a package that isn't Flexus's. So this checks what
    importing each part of the Qt app loads."""
    skip_unless_installed(module)
    tk = sorted(m for m in loaded_by(module) if m.split(".")[0] in TK or within(m, TK_WINDOW))
    assert not tk, f"importing {module} loads {tk}"


@pytest.mark.parametrize("module", sorted(UI_MODULES - set(QT_MODULES)))
def test_the_tk_window_loads_no_qt_or_vtk(module):
    """The contract sees import statements. This sees what importing really loads, so it
    would also catch matplotlib loading Qt for a backend of its own choosing."""
    skip_unless_installed(module)
    qt = sorted(m for m in loaded_by(module)
                if m.split(".")[0] in QT_TOOLKITS or within(m, (QT_APP,)))
    assert not qt, f"importing {module} loads {qt}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if within(m, ("flexus.core", "flexus.io"))])
def test_core_and_io_load_nothing_else_from_flexus(module):
    """At run time too, through importlib: core loads only core, and io only core and io."""
    allowed = ("flexus.core",) + (("flexus.io",) if within(module, ("flexus.io",)) else ())
    other = sorted(m for m in loaded_without_flexus_init(module)
                   if within(m, ("flexus", "frame3d")) and not within(m, allowed))
    assert not other, f"importing {module} loads {other}"


def old_paths_through_the_root(path):
    """Old module paths a source file takes from the root package, such as flexus.model, or
    getattr(flexus, "model") or hasattr, after ``import flexus``: the root's __getattr__
    imports them, and no import statement shows it. Only a name put together at run time
    gets through."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots = set()  # the names bound to the root package
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:  # import flexus.x binds flexus; import flexus as f binds f
                if a.name.split(".")[0] == "flexus" and (not a.asname or a.name == "flexus"):
                    roots.add(a.asname or "flexus")
    old = {p.rsplit(".", 1)[1] for p in OLD_PATHS}
    found = set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id in roots and n.attr in old):
            found.add(f"{n.value.id}.{n.attr}")
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
              and n.func.id in ("getattr", "hasattr") and len(n.args) >= 2
              and isinstance(n.args[0], ast.Name) and n.args[0].id in roots
              and isinstance(n.args[1], ast.Constant) and n.args[1].value in old):
            found.add(f"{n.args[0].id}.{n.args[1].value}")
    return found


def test_old_paths_through_the_root_finds_every_form(tmp_path):
    source = tmp_path / "probe.py"
    source.write_text("import flexus\nimport flexus as f\nimport flexus.app as fa\n"
                      "def g(name):\n    getattr(flexus, 'elements')\n"
                      "    hasattr(f, 'properties')\n    getattr(flexus, name)\n"
                      "    return flexus.model, f.__version__, fa.model\n", encoding="utf-8")
    assert old_paths_through_the_root(source) == {"flexus.model", "flexus.elements",
                                                  "f.properties"}


@pytest.mark.parametrize("module", [m for m in SOURCES if m not in OLD_PATHS])
def test_flexus_takes_no_old_path_from_the_root(module):
    """The old-path contract sees import statements, and loaded_by only what runs on
    import, so flexus.model inside a function would pass both."""
    found = sorted(old_paths_through_the_root(source_of(module)))
    assert not found, f"{module} uses {found}"

"""What importing each part of Flexus loads, checked in a fresh Python every time.

The solver, and the app's project, analysis and templates modules, must work
without a display, so importing them must not load tkinter or matplotlib. The
solver must not load the desktop app either, core and fea must not load the
layers above them, and Flexus's own code must not load the old module paths kept
for old scripts. Every module is found automatically, so a new one is checked as
soon as it exists, and the old frame3d names are checked alongside.

import-linter checks the import statements themselves (see pyproject.toml). These
checks see what an import really loads, which also covers imports made through
importlib, and imports inside functions that run on import.
"""

import functools
import json
import os
import pkgutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import flexus

SRC = Path(flexus.__file__).resolve().parents[1]
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
UI_TOOLKITS = ("tkinter", "_tkinter", "matplotlib", "mpl_toolkits")
#: The only modules allowed to load a UI toolkit: the desktop window and its plots.
UI_MODULES = {"flexus.gui.app", "flexus.gui.editors", "flexus.gui.plots"}
#: The old names, kept while scripts move to flexus. They must load no more than flexus does.
SHIMS = ["frame3d", "frame3d.model", "frame3d.elements", "frame3d.properties"]
#: The old module paths inside flexus, kept for old scripts: their names live in core and fea.
OLD_PATHS = ("flexus.model", "flexus.elements", "flexus.properties")
GUI = ("flexus.gui", "frame3d.gui")
#: The layers above the engine. Importing any part of Flexus loads core and fea, through
#: flexus/__init__.py, so at run time only this direction can be checked.
ABOVE_THE_ENGINE = ("flexus.io", "flexus.app")
MODULES = ["flexus"] + sorted(
    m.name for m in pkgutil.walk_packages(flexus.__path__, "flexus.")
    if not m.name.endswith(".__main__")) + SHIMS  # running __main__ would start the app


def within(module, packages):
    return any(module == p or module.startswith(p + ".") for p in packages)


@functools.cache
def loaded_by(module):
    """The modules a fresh Python loads to import ``module`` (not those it starts with)."""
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


def test_the_module_list_finds_every_part():
    for name in (*OLD_PATHS, "flexus.core", "flexus.core.linalg", "flexus.fea",
                 "flexus.fea.model", "flexus.fea.analyses.buckling", "flexus.io", "flexus.app",
                 "flexus.gui", "flexus.gui.project", "flexus.gui.analysis", "flexus.gui.templates"):
        assert name in MODULES
    assert UI_MODULES <= set(MODULES), "UI_MODULES names a module that no longer exists"


def test_every_file_of_flexus_is_in_the_module_list():
    """A folder without an __init__.py still imports, and ships, as a namespace package,
    but pkgutil (so every check here) and lint-imports pass over it."""
    files = {".".join(f.relative_to(SRC).with_suffix("").parts).removesuffix(".__init__")
             for f in (SRC / "flexus").rglob("*.py")}
    assert files - {"flexus.gui.__main__"} == set(MODULES) - set(SHIMS)


@pytest.mark.parametrize("module", [m for m in MODULES if m not in UI_MODULES])
def test_importing_loads_no_ui_toolkit(module):
    toolkits = sorted({m.split(".")[0] for m in loaded_by(module)} & set(UI_TOOLKITS))
    assert not toolkits, f"importing {module} loads {toolkits}"


def test_the_toolkit_contract_covers_every_module_but_the_window():
    """The import-linter contract lists its modules by hand. A new module that it misses
    could import a UI toolkit inside a function, which only the contract would see."""
    if not PYPROJECT.exists():
        pytest.skip("no pyproject.toml next to the tests")
    contracts = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["importlinter"]
    contract = [c for c in contracts["contracts"] if "UI toolkit" in c["name"]]
    assert len(contract) == 1, "can't find the UI toolkit contract in pyproject.toml"
    assert set(UI_TOOLKITS) <= set(contract[0]["forbidden_modules"])
    launcher = {"flexus", "flexus.gui"}  # flexus.gui imports tkinter only to start the app
    missed = [m for m in MODULES if m.startswith("flexus") and m not in UI_MODULES | launcher
              and not within(m, contract[0]["source_modules"])]
    assert not missed, f"add {missed} to the UI toolkit contract's source_modules"


@pytest.mark.parametrize("module", [m for m in MODULES if not within(m, GUI)])
def test_the_solver_does_not_load_the_gui(module):
    gui = sorted(m for m in loaded_by(module) if within(m, GUI))
    assert not gui, f"importing {module} loads {gui}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if not within(m, ABOVE_THE_ENGINE + GUI)])
def test_core_and_fea_do_not_load_io_or_app(module):
    above = sorted(m for m in loaded_by(module) if within(m, ABOVE_THE_ENGINE))
    assert not above, f"importing {module} loads {above}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if m not in OLD_PATHS and not m.startswith("frame3d")])
def test_flexus_does_not_load_its_old_module_paths(module):
    if module in UI_MODULES:  # the window imports only where the gui extra is installed
        pytest.importorskip("matplotlib")
        pytest.importorskip("tkinter")
    old = sorted(set(OLD_PATHS) & loaded_by(module))
    assert not old, f"importing {module} loads {old}"

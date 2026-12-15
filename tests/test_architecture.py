"""What importing each part of Flexus loads, checked in a fresh Python every time.

The solver, and the app's project, analysis and templates modules, must work
without a display, so importing them must not load tkinter or matplotlib. The
solver must not load the app either, and Flexus's own code must not load the old
module paths kept for old scripts. Every module is found automatically, so a new
one is checked as soon as it exists, and the old frame3d names are checked
alongside. import-linter checks the layers statically (see pyproject.toml); these
checks see what a real import loads, including imports inside functions.
"""

import functools
import json
import os
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import flexus

SRC = Path(flexus.__file__).resolve().parents[1]
UI_TOOLKITS = ("tkinter", "_tkinter", "matplotlib", "mpl_toolkits")
#: The only modules allowed to load a UI toolkit: the desktop window and its plots.
UI_MODULES = {"flexus.gui.app", "flexus.gui.editors", "flexus.gui.plots"}
#: The old names, kept while scripts move to flexus. They must load no more than flexus does.
SHIMS = ["frame3d", "frame3d.model", "frame3d.elements", "frame3d.properties"]
#: The old module paths inside flexus, kept for old scripts: their names live in core and fea.
OLD_PATHS = ("flexus.model", "flexus.elements", "flexus.properties")
APP = ("flexus.gui", "frame3d.gui")
MODULES = ["flexus"] + sorted(
    m.name for m in pkgutil.walk_packages(flexus.__path__, "flexus.")
    if not m.name.endswith(".__main__")) + SHIMS  # running __main__ would start the app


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


@pytest.mark.parametrize("module", [m for m in MODULES if m not in UI_MODULES])
def test_importing_loads_no_ui_toolkit(module):
    toolkits = sorted({m.split(".")[0] for m in loaded_by(module)} & set(UI_TOOLKITS))
    assert not toolkits, f"importing {module} loads {toolkits}"


@pytest.mark.parametrize("module", [m for m in MODULES if not m.startswith(APP)])
def test_the_solver_does_not_load_the_app(module):
    app = sorted(m for m in loaded_by(module) if m.startswith(APP))
    assert not app, f"importing {module} loads {app}"


@pytest.mark.parametrize("module", [m for m in MODULES
                                    if m not in OLD_PATHS and not m.startswith("frame3d")])
def test_flexus_does_not_load_its_old_module_paths(module):
    old = sorted(set(OLD_PATHS) & loaded_by(module))
    assert not old, f"importing {module} loads {old}"

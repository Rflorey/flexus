"""What importing each part of frame3d loads, checked in a fresh Python every time.

The solver, and the app's project, analysis and templates modules, must work
without a display, so importing them must not load tkinter or matplotlib. The
solver must not load the app either. Every module is found automatically, so a
new one is checked as soon as it exists. Phase 0 adds layers, and these checks
grow with it.
"""

import functools
import json
import os
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import frame3d

SRC = Path(frame3d.__file__).resolve().parents[1]
UI_TOOLKITS = ("tkinter", "_tkinter", "matplotlib", "mpl_toolkits")
#: The only modules allowed to load a UI toolkit: the desktop window and its plots.
UI_MODULES = {"frame3d.gui.app", "frame3d.gui.editors", "frame3d.gui.plots"}
MODULES = ["frame3d"] + sorted(
    m.name for m in pkgutil.walk_packages(frame3d.__path__, "frame3d.")
    if not m.name.endswith(".__main__"))  # running __main__ would start the app


@functools.cache
def loaded_by(module):
    """The modules a fresh Python loads to import ``module`` (not those it starts with)."""
    code = ("import json, sys\n"
            "before = set(sys.modules)\n"
            f"import {module}\n"
            "print(json.dumps([sys.modules['frame3d'].__file__,"
            " sorted(set(sys.modules) - before)]))")
    path = [str(SRC)] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(path))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                         cwd=SRC, timeout=120)
    assert out.returncode == 0, out.stderr
    where, modules = json.loads(out.stdout)
    assert Path(where).resolve() == Path(frame3d.__file__).resolve()  # the frame3d under test
    return frozenset(modules)


def test_the_module_list_finds_every_part():
    for name in ("frame3d.model", "frame3d.elements", "frame3d.properties", "frame3d.gui",
                 "frame3d.gui.project", "frame3d.gui.analysis", "frame3d.gui.templates"):
        assert name in MODULES
    assert UI_MODULES <= set(MODULES), "UI_MODULES names a module that no longer exists"


@pytest.mark.parametrize("module", [m for m in MODULES if m not in UI_MODULES])
def test_importing_loads_no_ui_toolkit(module):
    toolkits = sorted({m.split(".")[0] for m in loaded_by(module)} & set(UI_TOOLKITS))
    assert not toolkits, f"importing {module} loads {toolkits}"


@pytest.mark.parametrize("module", [m for m in MODULES if not m.startswith("frame3d.gui")])
def test_the_solver_does_not_load_the_app(module):
    app = sorted(m for m in loaded_by(module) if m.startswith("frame3d.gui"))
    assert not app, f"importing {module} loads {app}"

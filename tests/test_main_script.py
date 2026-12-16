"""main.py starts a desktop app from a copy of the repository, finding a Python that can."""

import builtins
import json
import os
import runpy
import subprocess
import sys
import types
from pathlib import Path

import pytest

import flexus.gui
from flexus.gui import qt as qt_app

MAIN = Path(__file__).resolve().parents[1] / "main.py"


@pytest.fixture
def script(monkeypatch):
    """main.py loaded but not run, with dialogs collected and no other Python to switch to."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    namespace = runpy.run_path(str(MAIN))  # not run as __main__, so nothing starts
    script_globals = namespace["run"].__globals__
    namespace["real_better_python"] = script_globals["better_python"]
    namespace["globals"] = script_globals
    namespace["messages"] = []
    monkeypatch.setitem(script_globals, "explain", namespace["messages"].append)
    monkeypatch.setitem(script_globals, "better_python", lambda app: None)
    # As if this Python could run either app, so these tests also run where only the core
    # dependencies are. The tests for missing packages replace this.
    monkeypatch.setitem(script_globals, "missing_packages", lambda app: [])
    return namespace


def runner(apps):
    """Stands in for subprocess.run when main.py asks other Pythons what they can run:
    ``apps`` gives the apps each one runs, by the first word of its command. Any other
    Python doesn't start."""
    def run(command, **kwargs):
        if command[0] not in apps:
            raise OSError("no such Python")
        report = json.dumps([command[0], apps[command[0]]])
        return types.SimpleNamespace(returncode=0, stdout=report + "\n")
    return run


def test_it_runs_the_app_from_the_src_folder(script, monkeypatch):
    calls = []
    monkeypatch.setattr(flexus.gui, "main", lambda argv=None: calls.append(argv) or 0)
    assert script["run"](["frame.json"]) == 0
    assert calls == [["frame.json"]]
    assert sys.path[0] == str(MAIN.parent / "src")


def test_it_explains_an_old_python(script, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 11, 9, "final", 0))
    assert script["run"]([]) == 1
    assert "needs Python 3.12 or newer, but this is Python 3.11.9" in script["messages"][0]


def test_it_names_missing_packages_and_how_to_install_them(script, monkeypatch):
    monkeypatch.setitem(script["globals"], "missing_packages",
                        lambda app: ["numpy", "matplotlib"])
    assert script["run"]([]) == 1
    assert "needs numpy and matplotlib" in script["messages"][0]
    assert "-m pip install numpy matplotlib" in script["messages"][0]


def test_with_no_python_for_the_new_app_it_says_how_to_get_it(script, monkeypatch):
    monkeypatch.setitem(script["globals"], "missing_packages",
                        lambda app: ["PySide6", "pyvista"] if app == "qt" else [])
    monkeypatch.setattr(flexus.gui, "main", lambda argv=None: pytest.fail("an app started"))
    assert script["run"](["--qt"]) == 1
    [message] = script["messages"]
    assert "The new Flexus app needs PySide6 and pyvista" in message
    assert "uv sync --extra gui --extra qt" in message and '-m pip install -e ".[qt]"' in message


def test_it_switches_to_a_python_that_can_run_the_app(script, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))
    monkeypatch.setitem(script["globals"], "better_python", lambda app: "/other/python")
    calls = []
    monkeypatch.setattr(subprocess, "call", lambda command, env: calls.append((command, env)) or 7)
    assert script["run"](["frame.json"]) == 7  # the other Python's exit code
    [(command, env)] = calls
    assert command == ["/other/python", str(MAIN), "frame.json"]
    assert env["FLEXUS_MAIN_SWITCHED"] == "1"
    assert script["messages"] == []


def test_asking_for_the_new_app_switches_to_a_python_that_has_it(script, monkeypatch, capsys):
    """py -3 main.py --qt, on a machine where the global Python runs only the classic app
    and the repository's .venv, given the qt extra, runs both."""
    monkeypatch.setitem(script["globals"], "missing_packages",
                        lambda app: ["PySide6", "pyvista"] if app == "qt" else [])
    monkeypatch.setitem(script["globals"], "better_python", script["real_better_python"])
    monkeypatch.setitem(script["globals"], "other_pythons", lambda: [["venv"], ["py", "-3"]])
    monkeypatch.setattr(subprocess, "run", runner({"venv": ["qt", "tk"], "py": ["tk"]}))
    calls = []
    monkeypatch.setattr(subprocess, "call", lambda command, env: calls.append(command) or 0)
    assert script["run"](["--qt", "frame.json"]) == 0
    assert calls == [["venv", str(MAIN), "--qt", "frame.json"]]
    said = capsys.readouterr().err
    assert "needs PySide6 and pyvista" in said and "Starting the app with venv instead" in said


def test_a_python_that_runs_the_app_asked_for_asks_no_other(script, monkeypatch):
    monkeypatch.setitem(script["globals"], "better_python", script["real_better_python"])
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("it asked"))
    calls = []
    monkeypatch.setattr(flexus.gui, "main", lambda argv=None: calls.append(argv) or 0)
    assert script["run"](["--qt", "frame.json"]) == 0
    assert calls == [["--qt", "frame.json"]]


def test_the_classic_app_needs_no_python_with_the_new_one(script, monkeypatch):
    """Asked for with --tk or FLEXUS_GUI=tk, or by asking for neither app."""
    monkeypatch.setitem(script["globals"], "missing_packages",
                        lambda app: ["PySide6"] if app == "qt" else [])
    monkeypatch.setitem(script["globals"], "better_python",
                        lambda app: pytest.fail("it looked for another Python"))
    calls = []
    monkeypatch.setattr(flexus.gui, "main", lambda argv=None: calls.append(argv) or 0)
    monkeypatch.setenv("FLEXUS_GUI", "qt")
    assert script["run"](["--tk"]) == 0
    monkeypatch.setenv("FLEXUS_GUI", "tk")
    assert script["run"]([]) == 0
    monkeypatch.delenv("FLEXUS_GUI")
    assert script["run"]([]) == 0
    assert calls == [["--tk"], [], []]


def test_the_search_takes_the_first_python_that_runs_the_app(script, monkeypatch):
    """Not one that runs only the other app: neither app opens in place of the other."""
    find = script["real_better_python"]
    pythons = [["no-such-python"], ["old"], ["venv"]]
    monkeypatch.setitem(script["globals"], "other_pythons", lambda: pythons)
    monkeypatch.setattr(subprocess, "run", runner({"old": ["tk"], "venv": ["qt", "tk"]}))
    assert find("tk") == "old" and find("qt") == "venv"
    pythons.remove(["venv"])
    assert find("qt") is None


def test_the_search_skips_this_python_and_happens_only_once(script, monkeypatch):
    find = script["real_better_python"]
    monkeypatch.setitem(script["globals"], "other_pythons",
                        lambda: [[sys.executable], [str(MAIN.parent / "no-such-python")]])
    assert find("tk") is None  # this same Python doesn't count, and a missing one is skipped
    monkeypatch.setenv("FLEXUS_MAIN_SWITCHED", "1")
    monkeypatch.setitem(script["globals"], "other_pythons", lambda: pytest.fail("searched again"))
    assert find("tk") is None


def test_the_probe_says_what_a_real_python_can_run(script):
    have = script["have"]
    base = all(have(name) for name in script["BASE"])
    apps = [app for app, names in sorted(script["APPS"].items())
            if base and all(have(name) for name in names)]
    python, found = script["probe"]([sys.executable])
    assert found == apps
    assert (os.path.normcase(os.path.abspath(python))
            == os.path.normcase(os.path.abspath(sys.executable)))


@pytest.mark.parametrize("argv, environ, app", [
    (["--tk", "a.json"], {}, "tk"),
    (["a.json", "--qt"], {"FLEXUS_GUI": "tk"}, "qt"),
    (["a.json"], {"FLEXUS_GUI": " QT "}, "qt"),
    (["a.json"], {"FLEXUS_GUI": ""}, None),
    (["a.json"], {}, None),
    (["--qt", "a.json", "--tk"], {}, ValueError),
    (["a.json"], {"FLEXUS_GUI": "pyqt"}, ValueError),
])
def test_it_reads_the_choice_of_app_as_the_launcher_does(script, argv, environ, app):
    """main.py reads --qt, --tk and FLEXUS_GUI itself, to know which app's packages to look
    for before it can import Flexus, so it must read them as flexus.gui.which_app does."""
    assert script["DEFAULT_APP"] == flexus.gui.DEFAULT_APP
    assert script["APPS"]["qt"] == qt_app.PACKAGES
    if app is ValueError:
        with pytest.raises(ValueError) as here:
            script["wanted"](argv, environ)
        with pytest.raises(ValueError) as there:
            flexus.gui.which_app(argv, environ)
        assert str(here.value) == str(there.value)
    else:
        assert script["wanted"](argv, environ) == app
        assert flexus.gui.which_app(argv, environ)[0] == (app or flexus.gui.DEFAULT_APP)


def test_a_choice_that_isnt_one_is_explained_before_anything_else(script, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))  # even this
    monkeypatch.setitem(script["globals"], "better_python",
                        lambda app: pytest.fail("it looked for another Python"))
    monkeypatch.setenv("FLEXUS_GUI", "pyqt")
    assert script["run"]([]) == 2
    assert script["messages"] == ["FLEXUS_GUI must be qt, for the new desktop app, or tk, for "
                                  "the classic one, not 'pyqt'."]


def test_a_broken_install_is_reported(script, monkeypatch):
    real_import = builtins.__import__

    def broken(name, *args, **kwargs):
        if name == "flexus.gui":
            raise ImportError("DLL load failed while importing _multiarray_umath")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", broken)
    assert script["run"]([]) == 1
    assert "couldn't start" in script["messages"][0]

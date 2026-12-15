"""main.py starts the desktop app from a copy of the repository, finding a Python that can."""

import builtins
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

import flexus.gui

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
    monkeypatch.setitem(script_globals, "better_python", lambda: None)
    # As if NumPy, SciPy and matplotlib were all installed, so these tests also run where
    # only the core dependencies are. The test for missing ones replaces this.
    monkeypatch.setitem(script_globals, "missing_packages", lambda: [])
    return namespace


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
    monkeypatch.setitem(script["globals"], "missing_packages", lambda: ["numpy", "matplotlib"])
    assert script["run"]([]) == 1
    assert "needs numpy and matplotlib" in script["messages"][0]
    assert "-m pip install numpy matplotlib" in script["messages"][0]


def test_it_switches_to_a_python_that_can_run_the_app(script, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))
    monkeypatch.setitem(script["globals"], "better_python", lambda: "/other/python")
    calls = []
    monkeypatch.setattr(subprocess, "call", lambda command, env: calls.append((command, env)) or 7)
    assert script["run"](["frame.json"]) == 7  # the other Python's exit code
    [(command, env)] = calls
    assert command == ["/other/python", str(MAIN), "frame.json"]
    assert env["FLEXUS_MAIN_SWITCHED"] == "1"
    assert script["messages"] == []


def test_the_search_skips_this_python_and_happens_only_once(script, monkeypatch):
    find = script["real_better_python"]
    monkeypatch.setitem(script["globals"], "other_pythons",
                        lambda: [[sys.executable], [str(MAIN.parent / "no-such-python")]])
    assert find() is None  # this same Python doesn't count, and a missing one is skipped
    monkeypatch.setenv("FLEXUS_MAIN_SWITCHED", "1")
    monkeypatch.setitem(script["globals"], "other_pythons", lambda: pytest.fail("searched again"))
    assert find() is None


def test_a_broken_install_is_reported(script, monkeypatch):
    real_import = builtins.__import__

    def broken(name, *args, **kwargs):
        if name == "flexus.gui":
            raise ImportError("DLL load failed while importing _multiarray_umath")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", broken)
    assert script["run"]([]) == 1
    assert "couldn't start" in script["messages"][0]

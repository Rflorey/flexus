"""flexus.gui.main opening the classic desktop app, built with Tk, run without opening a
window. tests/test_gui_launch.py has its choice between the two apps."""

import sys
import threading
import types

import pytest

tk = pytest.importorskip("tkinter")

from tkinter import messagebox  # noqa: E402

import flexus.gui as gui  # noqa: E402
from flexus.app.jobs import ThreadJobRunner  # noqa: E402

release = threading.Event()


def stay_in_the_solver():
    """A job still inside a solver when the window closes."""
    release.wait(30)


class Window:
    """Stands in for tk.Tk: closed as soon as its main loop starts."""

    def __init__(self, *args, **kwargs):
        pass

    def title(self, *args):
        pass

    def withdraw(self):
        pass

    def destroy(self):
        pass

    def mainloop(self):
        pass


started = []  # the jobs these tests start, to let go of and join afterwards


class App:
    """Stands in for the window. With ``analyse`` set, it starts an analysis on the runner
    gui.main gives it, one that is still inside its solver when the window closes."""

    analyse = False

    def __init__(self, root, path=None, runner=None):
        if App.analyse:
            started.append(runner.submit(stay_in_the_solver))


class Exited(Exception):
    pass


@pytest.fixture
def exits(monkeypatch):
    """Run gui.main with no window, and note the os._exit calls."""
    monkeypatch.setattr(tk, "Tk", Window)
    monkeypatch.setattr(gui, "_windows_setup", lambda: None)
    # The stand-in window needs no matplotlib, which CI's core-only job doesn't install.
    monkeypatch.setattr(gui, "_matplotlib_problem", lambda: None)
    module = types.ModuleType("flexus.gui.app")
    module.App = App
    monkeypatch.setitem(sys.modules, "flexus.gui.app", module)
    monkeypatch.setattr(App, "analyse", False)
    calls = []

    def _exit(code):
        calls.append(code)
        raise Exited

    monkeypatch.setattr(gui.os, "_exit", _exit)
    release.clear()
    yield calls
    release.set()
    for handle in started:
        handle._thread.join(30)
    started.clear()


def test_main_returns_once_the_window_closes(exits):
    assert gui.main([]) == 0 and exits == []


def test_main_ignores_jobs_that_are_not_the_windows(exits):
    started.append(ThreadJobRunner().submit(stay_in_the_solver))  # a script's own, say
    assert gui.main([]) == 0 and exits == []


@pytest.mark.parametrize("streams", ["console", "none", "closed"])
def test_main_leaves_at_once_while_its_analysis_is_running(exits, monkeypatch, tmp_path,
                                                           streams):
    if streams == "none":  # pythonw, which the flexus-gui launcher runs, has neither
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
    elif streams == "closed":  # flushing them raises ValueError
        closed = open(tmp_path / "output.txt", "w")
        closed.close()
        monkeypatch.setattr(sys, "stdout", closed)
        monkeypatch.setattr(sys, "stderr", closed)
    monkeypatch.setattr(App, "analyse", True)
    with pytest.raises(Exited):
        gui.main([])
    assert exits == [0]


def test_the_windows_dpi_call_comes_before_the_window(exits, monkeypatch):
    """Tk takes the DPI awareness it finds when its window opens. (The new app makes no DPI
    call: see tests/test_gui_launch.py.)"""
    calls = []
    monkeypatch.setattr(gui, "_windows_setup", lambda: calls.append("DPI call"))
    monkeypatch.setattr(tk, "Tk", lambda: calls.append("window") or Window())
    assert gui.main([]) == 0
    assert calls == ["DPI call", "window"]


def test_with_no_console_a_missing_matplotlib_is_said_in_a_box(exits, monkeypatch):
    """Under pythonw, which the flexus-gui launcher runs, nothing printed would be seen."""
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(gui, "_matplotlib_problem", lambda: pytest.fail("checked to print"))
    monkeypatch.setitem(sys.modules, "flexus.gui.app", None)  # App won't import
    said = []
    monkeypatch.setattr(messagebox, "showerror", lambda title, text, parent: said.append(text))
    assert gui.main([]) == 1
    [text] = said
    assert "needs matplotlib" in text and "-m pip install matplotlib" in text

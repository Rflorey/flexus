"""flexus.gui.main, the desktop app's entry point, run without opening a window."""

import sys
import threading
import types

import pytest

tk = pytest.importorskip("tkinter")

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

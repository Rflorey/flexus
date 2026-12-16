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


class Exited(Exception):
    pass


@pytest.fixture
def exits(monkeypatch):
    """Run gui.main with no window and no app in it, and note the os._exit calls."""
    monkeypatch.setattr(tk, "Tk", Window)
    monkeypatch.setattr(gui, "_windows_setup", lambda: None)
    app = types.ModuleType("flexus.gui.app")
    app.App = lambda root, path=None: None
    monkeypatch.setitem(sys.modules, "flexus.gui.app", app)
    calls = []

    def _exit(code):
        calls.append(code)
        raise Exited

    monkeypatch.setattr(gui.os, "_exit", _exit)
    return calls


def test_main_returns_once_the_window_closes(exits):
    assert gui.main([]) == 0 and exits == []


@pytest.mark.parametrize("streams", ["console", "none"])
def test_main_leaves_at_once_when_a_job_is_still_running(exits, monkeypatch, streams):
    if streams == "none":  # pythonw, which the flexus-gui launcher runs, has neither
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
    release.clear()
    handle = ThreadJobRunner().submit(stay_in_the_solver)
    try:
        with pytest.raises(Exited):
            gui.main([])
        assert exits == [0]
    finally:
        release.set()
        for _ in range(3000):
            if handle.poll():
                break
            threading.Event().wait(0.01)

"""flexus.gui.main, which flexus-gui, flexus gui, python -m flexus.gui and main.py all start
the desktop app with: which app it opens, and what it does when the one asked for can't
start. Stand-ins start the apps, so these tests open no window, and run where neither app's
packages are installed."""

import pytest

import flexus.gui as gui
from flexus.gui import qt as qt_app


@pytest.fixture
def started(monkeypatch):
    """The apps that gui.main starts, as ("qt" or "tk", the arguments), and the classic
    app's Windows set-up, as ("windows setup",), each recorded in place of the real one.
    The new app's packages count as installed."""
    calls = []
    monkeypatch.setattr(gui, "_start_tk", lambda argv: calls.append(("tk", argv)) or 0)
    monkeypatch.setattr(gui, "_windows_setup", lambda: calls.append(("windows setup",)))
    monkeypatch.setattr(qt_app, "missing", list)
    monkeypatch.setattr(qt_app, "load", lambda: lambda argv: calls.append(("qt", argv)) or 0)
    return calls


def test_the_classic_app_opens_unless_the_new_one_is_asked_for(started, monkeypatch):
    monkeypatch.setattr(qt_app, "missing", lambda: pytest.fail("it looked for the new app"))
    assert gui.main(["frame.json"]) == 0
    monkeypatch.setenv("FLEXUS_GUI", "")  # set, but to nothing
    assert gui.main([]) == 0
    assert started == [("tk", ["frame.json"]), ("tk", [])]


def test_the_new_app_opens_when_asked_for(started, monkeypatch):
    assert gui.main(["--qt", "frame.json"]) == 0
    monkeypatch.setenv("FLEXUS_GUI", "qt")
    assert gui.main(["frame.json"]) == 0
    assert started == [("qt", ["frame.json"]), ("qt", ["frame.json"])]


def test_a_flag_beats_the_variable_wherever_it_is(started, monkeypatch):
    monkeypatch.setenv("FLEXUS_GUI", "tk")
    gui.main(["frame.json", "--qt"])
    monkeypatch.setenv("FLEXUS_GUI", " QT ")  # in any case, with spaces around it
    gui.main(["--tk", "frame.json", "--tk"])
    gui.main(["frame.json"])
    assert started == [("qt", ["frame.json"]), ("tk", ["frame.json"]), ("qt", ["frame.json"])]


@pytest.mark.parametrize("argv, variable, said", [
    (["--qt", "frame.json", "--tk"], "", "Give --qt or --tk, not both."),
    (["frame.json"], "pyqt", "FLEXUS_GUI must be qt, for the new desktop app, or tk, for "
                             "the classic one, not 'pyqt'."),
])
def test_a_choice_that_isnt_one_starts_neither_app(started, monkeypatch, capsys, argv,
                                                    variable, said):
    monkeypatch.setenv("FLEXUS_GUI", variable)
    assert gui.main(argv) == 2
    assert started == [] and said in capsys.readouterr().err


def test_the_new_app_asked_for_but_not_installed_says_so_without_a_window(started, monkeypatch,
                                                                          capsys):
    monkeypatch.setattr(qt_app, "missing", lambda: ["PySide6", "pyvista"])
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the app"))
    assert gui.main(["--qt", "frame.json"]) == 1
    err = capsys.readouterr().err
    assert started == []  # and not the classic app instead
    assert "needs PySide6 and pyvista" in err and "uv sync --extra gui --extra qt" in err


def test_a_new_app_that_wont_load_says_so_without_a_window(started, monkeypatch, capsys):
    def load():
        raise ImportError("DLL load failed while importing QtCore")

    monkeypatch.setattr(qt_app, "load", load)
    assert gui.main(["--qt"]) == 1
    assert started == []  # and not the classic app instead
    assert "couldn't start: DLL load failed while importing QtCore" in capsys.readouterr().err


def test_an_import_error_once_the_new_app_runs_is_a_real_error(started, monkeypatch):
    """Only loading the app is in the try: an error after that is the app's own."""
    def run(argv):
        raise ImportError("a lazy import inside the running app")

    monkeypatch.setattr(qt_app, "load", lambda: run)
    with pytest.raises(ImportError, match="lazy import"):
        gui.main(["--qt"])
    assert started == []


def test_the_new_app_makes_no_windows_dpi_call(started):
    """Qt makes the process per-monitor DPI aware by itself. The classic app's DPI call,
    made first, would leave it system aware, blurred on a monitor with another scale.
    tests/gui_qt/test_platform.py checks the awareness Windows reports, in a child."""
    assert gui.main(["--qt"]) == 0
    assert started == [("qt", [])]

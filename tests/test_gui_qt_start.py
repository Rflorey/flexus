"""Starting the new desktop app, checked without Qt, so these run where it isn't installed
too: what it says when it can't start, and its log, which has to work with no console."""

import os
import subprocess
import sys

import pytest

from flexus.gui import qt as qt_app
from flexus.gui.qt import boot


def test_missing_names_what_isnt_installed(monkeypatch):
    def find_spec(name):
        if name == "qtpy":
            raise ValueError("qtpy.__spec__ is None")  # left half-installed
        return None if name == "pyvista" else object()

    monkeypatch.setattr(qt_app, "find_spec", find_spec)
    assert qt_app.missing() == ["pyvista", "qtpy"]
    assert not qt_app.available()


def test_without_its_packages_the_app_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setattr(qt_app, "missing", lambda: ["PySide6", "vtkmodules", "pyvista"])
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the app"))
    assert qt_app.main([]) == 1
    said = capsys.readouterr().err
    assert "needs PySide6, vtkmodules and pyvista, which this Python doesn't have" in said
    assert "uv sync --extra gui --extra qt" in said and 'pip install -e ".[qt]"' in said


@pytest.mark.parametrize("error", [ImportError("DLL load failed while importing QtCore"),
                                   OSError("[WinError 126] The module could not be found")])
def test_a_qt_that_wont_load_is_reported_before_any_window(monkeypatch, capsys, caplog,
                                                           error):
    def load():
        raise error

    monkeypatch.setattr(qt_app, "missing", list)
    monkeypatch.setattr(qt_app, "load", load)
    assert qt_app.main([]) == 1
    assert f"couldn't start: {error}" in capsys.readouterr().err
    [logged] = caplog.records  # with its traceback, for the log file
    assert logged.levelname == "ERROR" and logged.exc_info[1] is error


def test_the_log_is_in_a_folder_of_the_users_own(monkeypatch, tmp_path):
    """Unless FLEXUS_LOG_DIR moves it: in %LOCALAPPDATA%\\Flexus\\logs on Windows, and in
    the XDG state folder elsewhere, ~/.local/state when XDG_STATE_HOME isn't set."""
    monkeypatch.delenv("FLEXUS_LOG_DIR", raising=False)
    for name in ("LOCALAPPDATA", "XDG_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HOME", "USERPROFILE"):  # what Path.home() reads, elsewhere and on Windows
        monkeypatch.setenv(name, str(tmp_path / "home"))
    if sys.platform == "win32":
        assert boot.log_dir() == tmp_path / "home" / "AppData" / "Local" / "Flexus" / "logs"
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        assert boot.log_dir() == tmp_path / "local" / "Flexus" / "logs"
    else:
        assert boot.log_dir() == tmp_path / "home" / ".local" / "state" / "flexus"
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        assert boot.log_dir() == tmp_path / "state" / "flexus"


def test_with_a_console_warnings_and_errors_show_there_too(tmp_path):
    code = ("from flexus.gui.qt import boot\nboot.prepare()\nboot.LOG.info('news')\n"
            "boot.LOG.warning('a warning')\nboot.LOG.error('an error')\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, FLEXUS_LOG_DIR=str(tmp_path)),
                         timeout=120)
    assert out.returncode == 0, out.stderr
    assert "WARNING flexus.gui: a warning" in out.stderr
    assert "ERROR flexus.gui: an error" in out.stderr and "news" not in out.stderr
    log = (tmp_path / boot.LOG_NAME).read_text(encoding="utf-8")
    assert "with a console" in log and "news" in log and "an error" in log


def without_a_console(code, log_dir):
    """Run ``code`` in a new Python with sys.stdout and sys.stderr None, as pythonw has
    them, once it has imported flexus.gui.qt.boot as ``boot``, and with its log in
    ``log_dir``. (Importing first: NumPy 2.0.0, the oldest Flexus allows, can't be imported
    without a stderr, a bug of its own, fixed in later releases.)"""
    start = "import sys\nfrom flexus.gui.qt import boot\nsys.stdout = sys.stderr = None\n"
    env = dict(os.environ, FLEXUS_LOG_DIR=str(log_dir), QT_API="pyqt5", FORCE_QT_API="1")
    return subprocess.run([sys.executable, "-c", start + code], env=env, capture_output=True,
                          timeout=120)


def test_the_log_works_without_a_console_and_keeps_the_previous_run(tmp_path):
    for run in (1, 2):
        out = without_a_console(
            "import os, warnings\nassert boot.prepare() is not None\n"
            "assert os.environ['QT_API'] == 'pyside6' and 'FORCE_QT_API' not in os.environ\n"
            f"boot.LOG.warning('run {run}')\nwarnings.warn('a warning')\n", tmp_path)
        assert out.returncode == 0
    log = (tmp_path / boot.LOG_NAME).read_text(encoding="utf-8")
    previous = (tmp_path / "flexus-gui.1.log").read_text(encoding="utf-8")
    assert "run 2" in log and "run 1" not in log and "run 1" in previous
    assert "with no console" in log and "UserWarning: a warning" in log


def test_a_crash_leaves_its_stack_in_a_file_that_outlives_the_next_runs(tmp_path):
    crash = ("import faulthandler\n"
             "if sys.platform == 'win32':  # no Windows error report box for the crash\n"
             "    import ctypes\n    ctypes.windll.kernel32.SetErrorMode(0x0003)\n"
             "boot.prepare()\ndef deep_inside_the_app():\n    faulthandler._sigsegv()\n"
             "deep_inside_the_app()\n")
    assert without_a_console(crash, tmp_path).returncode != 0
    stack = (tmp_path / boot.CRASH_NAME).read_text(encoding="utf-8")
    assert "deep_inside_the_app" in stack
    for _ in range(2):  # the crash file is kept as the .1 one, until the next crash
        assert without_a_console("boot.prepare()\n", tmp_path).returncode == 0
    assert (tmp_path / boot.CRASH_NAME).read_text(encoding="utf-8") == ""
    assert (tmp_path / "flexus-gui-crash.1.log").read_text(encoding="utf-8") == stack

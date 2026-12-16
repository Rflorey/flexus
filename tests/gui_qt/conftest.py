"""The new desktop app's tests, on Qt's offscreen platform (see ../conftest.py).

Where the app's packages or pytest-qt aren't installed, as in CI's core-only job, the
whole folder skips, with one reason. (Named on pytest's command line there, the folder
stops pytest with that reason instead, as pytest then loads this file before it collects
anything.) Where they are installed but won't load, the tests fail: a skip would hide a
broken install.
"""

import sys
from importlib.util import find_spec

import pytest

from flexus.gui import qt as qt_app

_lacking = qt_app.missing() + ([] if find_spec("pytestqt") else ["pytest-qt"])
if _lacking:
    pytest.skip(f"the new desktop app's tests need {', '.join(_lacking)}",
                allow_module_level=True)

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def app_font(qapp):
    """Segoe UI 9, the font the windows platform uses, under the offscreen platform on
    Windows, where the default is the first font in the Fonts folder: AcadEref, an
    AutoCAD font without most letters."""
    if qapp.platformName() == "offscreen" and sys.platform == "win32":
        qapp.setFont(QFont("Segoe UI", 9))


@pytest.fixture(autouse=True)
def log_dir(tmp_path, monkeypatch):
    """The app's log goes to the test's own folder, never to the user's."""
    folder = tmp_path / "logs"
    monkeypatch.setenv("FLEXUS_LOG_DIR", str(folder))
    return folder


class ModalBoxes:
    """The message boxes and file dialogs a test opens. None may open unasked: nobody would
    click it, and the test would wait forever (on CI, until the job's time runs out). A
    test that expects one gives its answer first, in ``answers``."""

    def __init__(self):
        self.shown = []  # (kind, title, text) of each one opened, in order
        self.answers = []  # what the next ones return, in order
        self.dialogs = []  # those run with exec(), to look into

    def open(self, kind, title, text):
        self.shown.append((kind, title, text))
        if not self.answers:
            pytest.fail(f"a box opened that the test didn't expect ({kind}): {title!r}, "
                        f"{text!r}", pytrace=False)
        return self.answers.pop(0)


@pytest.fixture(autouse=True)
def modal_boxes(monkeypatch):
    boxes = ModalBoxes()

    def static(kind):
        def opened(parent=None, title="", text="", *args, **kwargs):
            return boxes.open(kind, title, text)
        return opened

    for name in ("information", "question", "warning", "critical", "about", "aboutQt"):
        monkeypatch.setattr(QMessageBox, name, static(name))
    for name in ("getOpenFileName", "getOpenFileNames", "getSaveFileName",
                 "getExistingDirectory", "getOpenFileUrl", "getOpenFileUrls",
                 "getSaveFileUrl", "getExistingDirectoryUrl"):
        monkeypatch.setattr(QFileDialog, name, static(name))

    def run(dialog):
        boxes.dialogs.append(dialog)
        text = dialog.text() if isinstance(dialog, QMessageBox) else ""
        return boxes.open(type(dialog).__name__, dialog.windowTitle(), text)

    # Any dialog run modally, a QMessageBox or QFileDialog made by hand among them.
    monkeypatch.setattr(QDialog, "exec", run)
    return boxes


@pytest.fixture
def window(qtbot):
    """The main window, shown, and closed after the test."""
    from flexus.gui.qt.window import MainWindow

    shown = MainWindow()
    qtbot.addWidget(shown)
    shown.show()
    qtbot.waitExposed(shown)
    return shown

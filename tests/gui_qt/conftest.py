"""The new desktop app's tests, on Qt's offscreen platform (see ../conftest.py).

Where the app's packages or pytest-qt aren't installed, as in CI's core-only job, each test
module here skips, unimported, saying what is missing, whether the whole suite runs or only
this folder or one file of it. Where they are installed but won't load, the tests fail: a
skip would hide a broken install. CI's pytest job sets FLEXUS_REQUIRE_QT, so that a missing
package fails these tests there too.
"""

import os
import sys
from importlib.util import find_spec

import pytest

from flexus.gui import qt as qt_app

#: What these tests need that isn't installed.
LACKING = qt_app.missing() + ([] if find_spec("pytestqt") else ["pytest-qt"])


class NotInstalled(pytest.Module):
    """A test module here, where what it needs isn't installed: it skips, or fails where the
    tests must run, without being imported, since importing it would import Qt."""

    def collect(self):
        reason = f"the new desktop app's tests need {', '.join(LACKING)}"
        if os.environ.get("FLEXUS_REQUIRE_QT"):
            pytest.fail(f"{reason} (FLEXUS_REQUIRE_QT is set)", pytrace=False)
        pytest.skip(reason)


def pytest_pycollect_makemodule(module_path, parent):
    # A skip raised as this file loads would stop pytest with a traceback when this folder
    # or a file in it is named on the command line, as pytest loads it before collecting.
    if LACKING:
        return NotInstalled.from_parent(parent, path=module_path)
    return None  # pytest's own Module


@pytest.fixture(scope="session", autouse=True)
def app_font(qapp):
    """Segoe UI 9, the font the windows platform uses, under the offscreen platform on
    Windows, where the default is the first font family Qt finds there: where AutoCAD is
    installed, its AcadEref, a font without most letters."""
    from PySide6.QtGui import QFont

    if qapp.platformName() == "offscreen" and sys.platform == "win32":
        qapp.setFont(QFont("Segoe UI", 9))


@pytest.fixture(autouse=True)
def log_dir(tmp_path, monkeypatch):
    """The app's log goes to the test's own folder, never to the user's."""
    folder = tmp_path / "logs"
    monkeypatch.setenv("FLEXUS_LOG_DIR", str(folder))
    return folder


class ModalBoxes:
    """The message boxes and other dialogs a test opens. None may open unasked: nobody would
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
    from PySide6.QtWidgets import (QColorDialog, QDialog, QFileDialog, QFontDialog,
                                   QInputDialog, QMessageBox)

    boxes = ModalBoxes()

    def static(kind):
        def opened(*args, **kwargs):
            # The title, then the text: the first words given, whatever comes before them
            # (a parent, or the colour or font to start from).
            words = [value for value in (*args, *kwargs.values()) if isinstance(value, str)]
            title, text = (words + ["", ""])[:2]
            return boxes.open(kind, title, text)
        return opened

    # Qt's static functions run their dialogs in C++, past the patch on exec below.
    for dialog, names in (
            (QMessageBox, ("information", "question", "warning", "critical", "about",
                           "aboutQt")),
            (QFileDialog, ("getOpenFileName", "getOpenFileNames", "getSaveFileName",
                           "getExistingDirectory", "getOpenFileUrl", "getOpenFileUrls",
                           "getSaveFileUrl", "getExistingDirectoryUrl")),
            (QInputDialog, ("getText", "getMultiLineText", "getInt", "getDouble", "getItem")),
            (QColorDialog, ("getColor",)),
            (QFontDialog, ("getFont",))):
        for name in names:
            monkeypatch.setattr(dialog, name, static(name))

    def run(dialog):
        boxes.dialogs.append(dialog)
        text = dialog.text() if isinstance(dialog, QMessageBox) else ""
        return boxes.open(type(dialog).__name__, dialog.windowTitle(), text)

    # Any dialog run modally, a QMessageBox or QFileDialog made by hand among them, with
    # exec or with exec_, which PySide6 still binds on its own.
    monkeypatch.setattr(QDialog, "exec", run)
    monkeypatch.setattr(QDialog, "exec_", run)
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

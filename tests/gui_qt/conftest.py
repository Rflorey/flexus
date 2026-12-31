"""The new desktop app's tests, on Qt's offscreen platform (see ../conftest.py).

Where the app's packages or pytest-qt aren't installed, as in CI's core-only job, each test
module here skips, unimported, saying what is missing, whether the whole suite runs or only
this folder or one file of it. Where they are installed but won't load, the tests fail: a
skip would hide a broken install. CI's pytest job sets FLEXUS_REQUIRE_QT, so that a missing
package fails these tests there too.

PyVista warns before it changes what one of its functions does by default, and here that
warning fails the test, so a change in a new release is met before it lands.
"""

import gc
import os
import shutil
import sys
import tempfile
import warnings
from importlib.util import find_spec
from pathlib import Path
from uuid import uuid4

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
            # As a test that fails: an error in collecting would stop the whole run before
            # any test, hiding the results of all the others.
            return [Required.from_parent(self, name="qt_packages",
                                         reason=f"{reason} (FLEXUS_REQUIRE_QT is set)")]
        pytest.skip(reason)


class Required(pytest.Item):
    """The one test of a module here whose packages must be installed but aren't: it fails,
    saying which they are."""

    def __init__(self, *, reason, **kwargs):
        super().__init__(**kwargs)
        self.reason = reason

    def runtest(self):
        pytest.fail(self.reason, pytrace=False)


def pytest_pycollect_makemodule(module_path, parent):
    # A skip raised as this file loads would stop pytest with a traceback when this folder
    # or a file in it is named on the command line, as pytest loads it before collecting.
    if LACKING:
        return NotInstalled.from_parent(parent, path=module_path)
    return None  # pytest's own Module


#: The top-level widgets there were before a test, by their C++ addresses.
BEFORE = pytest.StashKey[set]()


def top_level_widgets():
    """The application's top-level widgets now, by their C++ addresses: a widget made in C++
    may come back as a new Python object each time it is asked for."""
    import shiboken6
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return {}
    return {shiboken6.getCppPointer(widget)[0]: widget for widget in app.topLevelWidgets()}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    if not LACKING:
        item.stash[BEFORE] = set(top_level_widgets())
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item):
    """Delete the top-level widgets each test leaves, and free what it leaves once they are
    gone.

    pytest-qt closes the windows a test gave it and asks Qt to delete them later, but Qt
    does that only when its event loop runs, which it doesn't between tests; and a window's
    menus and pop-ups, which have no parent, aren't given to it at all. Left alone, they
    stayed for the rest of the run, and each test after them took longer: in CI, the third
    of the suite that ran after test_app_screenshots.py, whose windows are closed but never
    deleted, took three times as long as the rest. Widgets there were before the test, such
    as a fixture for a whole module would make, stay.

    A closed window's Python objects hold each other, so only the garbage collector frees
    them; left to it, it may run in the middle of the next test, while Qt paints, and
    freeing a whole window there crashes the process now and then (1 run in 2 of
    test_properties.py when it runs often). Here, between tests, nothing is being painted."""
    yield
    if not LACKING and BEFORE in item.stash:
        from PySide6.QtCore import QCoreApplication, QEvent

        before = item.stash[BEFORE]
        for address, widget in top_level_widgets().items():
            if address not in before:
                widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


@pytest.fixture(scope="session", autouse=True)
def app_font(qapp):
    """Segoe UI 9, the font the windows platform uses, under the offscreen platform on
    Windows, where the default is the first font family Qt finds there: where AutoCAD is
    installed, its AcadEref, a font without most letters."""
    from PySide6.QtGui import QFont

    if qapp.platformName() == "offscreen" and sys.platform == "win32":
        qapp.setFont(QFont("Segoe UI", 9))


@pytest.fixture(autouse=True)
def pointer_at_its_start(qapp):
    """The pointer is where the offscreen platform starts it, wherever the test before left it.
    A window opened under it draws the button there as pointed at, so that a test of its colours
    passed alone and failed after one that had pressed the same button. On a real screen the
    pointer is the user's, and stays where it is."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor

    start = QPoint(10, 10)
    if qapp.platformName() == "offscreen" and QCursor.pos() != start:
        QCursor.setPos(start)


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    """The app's log and settings go to the test's own folder, never to the user's: in this
    process, and in the app run as a child of it."""
    monkeypatch.setenv("FLEXUS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("FLEXUS_SETTINGS", str(tmp_path / "settings.ini"))
    # And the agent link's pipe is the test's own, never the one the user's Flexus serves.
    monkeypatch.setenv("FLEXUS_AGENT_PIPE", f"flexus-test-{os.getpid()}-{uuid4().hex[:12]}")
    # Elsewhere than on Windows its socket is in the state folder, whose path must be short.
    state = (tmp_path / "state" if sys.platform == "win32"
             else Path(tempfile.mkdtemp(prefix="fx-")))
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(state))
    yield
    if sys.platform != "win32":
        shutil.rmtree(state, ignore_errors=True)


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
def no_account(tmp_path, monkeypatch):
    """The Assistant never sees the user's account: an empty fake of Windows Credential
    Manager, an ant profile folder of the test's own, and no key in the environment."""
    from flexus.app.assistant import account

    from assistant_fakes import FakeKeyring  # tests/ is on the path (pyproject)

    keyring = FakeKeyring()
    monkeypatch.setattr(account, "_keyring", lambda: keyring)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "anthropic"))
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    return keyring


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


class FakeDialogs:
    """Stands in for the window's Dialogs (flexus.gui.qt.dialogs): it records each box the
    window shows and each question it asks, in ``asked``, and answers each question with
    the next of ``answers``, (question, answer) pairs that the test gives first. A
    question the test gave no answer for, or another answer, fails the test."""

    def __init__(self):
        self.asked = []
        self.answers = []

    def _answer(self, *question):
        self.asked.append(question)
        if not self.answers:
            pytest.fail(f"the window asked {question}, and the test gave no answer",
                        pytrace=False)
        if self.answers[0][0] != question[0]:
            pytest.fail(f"the window asked {question}, but the test's next answer is for "
                        f"{self.answers[0][0]}", pytrace=False)
        return self.answers.pop(0)[1]

    def ask_save(self):
        return self._answer("ask_save")

    def confirm(self, title, text):
        return self._answer("confirm", title, text)

    def open_path(self, title, folder=""):
        return self._answer("open_path", title, folder)

    def save_path(self, title, suggested, files=None, suffix="json"):
        return self._answer("save_path", title, str(suggested))

    def info(self, title, text):
        self.asked.append(("info", title, text))

    def error(self, title, text, details=""):
        # The details, such as a traceback, only where there are some.
        self.asked.append(("error", title, text, details) if details else ("error", title, text))

    def about(self, title, text):
        self.asked.append(("about", title, text))

    def scale(self, current):
        return self._answer("scale", current)

    def section(self, old=None, definition=None, commit=None):
        """The Section dialog: the test answers with None, as Cancel, or (name, SectionDef),
        as its primary button, whose refusal is kept in ``refusals``."""
        answer = self._answer("section", old, definition)
        if answer is None:
            return False
        refusal = commit(*answer)
        if refusal:
            self.refusals = [*getattr(self, "refusals", []), refusal]
        return refusal is None

    def animation(self, options, info):
        self.infos = [*getattr(self, "infos", []), info]
        return self._answer("animation", options)

    def study_settings(self, values, kind="static"):
        self.kinds = [*getattr(self, "kinds", []), kind]
        return self._answer("study_settings", values)

    def generate(self, project):
        """The next answer, or if that is a function, what it returns, given the project."""
        answer = self._answer("generate")
        return answer(project) if callable(answer) else answer

    def ask_agent(self, client, project):
        """The next answer, (allow, always), or if that is a function, what it returns,
        given the client and the project."""
        answer = self._answer("ask_agent", client, project)
        return answer(client, project) if callable(answer) else answer

    def api_key(self, control):
        """The next answer, or if that is a function, what it returns, given the control."""
        answer = self._answer("api_key")
        return answer(control) if callable(answer) else answer

    def no_ant(self, why, size=None):
        self.asked.append(("no_ant_said", why, size))
        return self._answer("no_ant")

    def attach_files(self):
        return self._answer("attach_files")

    def attach_folder(self):
        return self._answer("attach_folder")

    def settings(self, appearance, units=None, section=None, agents=None, assistant=None):
        """Settings, as the window opens it: the next answer, or if that is a function, what
        it returns, given ``appearance`` first (and the units' choice, and the section, if it
        takes them), to change it as the dialog would."""
        self.sections = [*getattr(self, "sections", []), section]
        answer = self._answer("settings")
        if not callable(answer):
            return answer
        try:
            return answer(appearance, units)
        except TypeError:
            return answer(appearance)


@pytest.fixture
def dialogs():
    return FakeDialogs()


@pytest.fixture
def title_bars(monkeypatch):
    """The colours each window's title bar is given (flexus.gui.qt.window.TitleBars), in
    order: (window, caption, title, border, dark), the colours as "#rrggbb". Under the
    offscreen platform Windows draws no title bar to give them to."""
    from flexus.gui.qt import window

    given = []

    def note(shown, caption, text, border, dark):
        given.append((shown, caption.name(), text.name(), border.name(), dark))
        return False

    monkeypatch.setattr(window, "color_title_bar", note)
    return given


@pytest.fixture
def settings():
    """The settings the app keeps, here in the ini file of the test's own that
    FLEXUS_SETTINGS names."""
    from flexus.gui.qt import boot

    return boot.settings()


@pytest.fixture
def runner():
    """What the window runs its analyses on: an InlineJobRunner, which runs each at once,
    so that its outcome is shown before Run analysis returns. A test module may give a
    runner of its own."""
    from flexus.app.jobs import InlineJobRunner

    return InlineJobRunner()


@pytest.fixture(autouse=True)
def pyvista_future_warnings_fail():
    from pyvista import PyVistaFutureWarning

    with warnings.catch_warnings():
        warnings.simplefilter("error", PyVistaFutureWarning)
        yield


@pytest.fixture
def open_window(qtbot, dialogs, settings, runner):
    """open_window(viewports): the main window with the 3D view that ``viewports`` makes,
    FakeDialogs, the test's own settings and ``runner``, shown, with its 3D view made, as it
    is once the window is up. It is closed after the test, stopping any analysis that still
    runs and discarding any unsaved changes then. The test fails if it gave answers that
    the window never asked for."""
    from flexus.gui.qt.window import MainWindow

    unused = []

    def before_closing(window):
        unused.extend(dialogs.answers)
        dialogs.answers[:] = []
        if window.jobs.running and not window.jobs.stopping:
            dialogs.answers.append(("confirm", True))  # stop it and close
        if window.session.dirty:
            dialogs.answers.append(("ask_save", "discard"))

    def opened(viewports):
        shown = MainWindow(dialogs=dialogs, settings=settings, runner=runner,
                           viewports=viewports)
        qtbot.addWidget(shown, before_close_func=before_closing)
        with qtbot.waitExposed(shown):
            shown.show()
        qtbot.waitUntil(lambda: shown.view.viewport is not None)
        return shown

    yield opened
    assert not unused, f"the window never asked for these answers: {unused}"


@pytest.fixture
def window(open_window):
    """The main window with a NullViewport, which draws nothing and records what it is
    asked to draw."""
    from .null_viewport import NullViewport

    return open_window(NullViewport)


@pytest.fixture
def opened(qtbot, dialogs, settings):
    """opened(hints=None, **setup) -> (window, dialog): the main window with a NullViewport,
    the test's settings, and an Appearance of them that Windows' mode is read from
    ``hints`` (hints.Hints(), light, by default), set up as ``setup`` says first, as a
    person would have: choose=a look, then match=, light=, dark= (set_match), scale=,
    background=. Over it, Settings, in the window's look, as settings.edit makes it, shown
    rather than run, so the test goes on while it is open, and active. Before the window
    closes, the dialog is cancelled if it is still open, so its preview ends."""
    from PySide6.QtWidgets import QApplication

    from flexus.gui.qt.appearance import Appearance
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.settings import SettingsDialog
    from flexus.gui.qt.window import MainWindow

    from .hints import Hints
    from .null_viewport import NullViewport

    def open_(hints=None, **setup):
        appearance = Appearance(settings, Hints() if hints is None else hints)
        if "choose" in setup:
            appearance.choose(setup["choose"])
        if {"match", "light", "dark"} & set(setup):
            appearance.set_match(setup.get("match", appearance.match), setup.get("light"),
                                 setup.get("dark"))
        if "scale" in setup:
            appearance.set_scale(setup["scale"])
        if "background" in setup:
            appearance.set_background(setup["background"])
        window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                            appearance=appearance)
        dialog = SettingsDialog(appearance, window)

        def before_closing(_window):
            if dialog.isVisible():
                dialog.reject()

        qtbot.addWidget(window, before_close_func=before_closing)
        with qtbot.waitExposed(window):
            window.show()
        qtbot.waitUntil(lambda: window.view.viewport is not None)
        restyle_all(dialog, window.look)
        with qtbot.waitExposed(dialog):
            dialog.show()
        dialog.activateWindow()
        qtbot.waitUntil(lambda: QApplication.activeWindow() is dialog, timeout=2000)
        return window, dialog

    return open_


@pytest.fixture
def picture_window(open_window):
    """The main window with the picture view, which VTK draws off screen, as under Qt's
    offscreen platform. It shows the 3D view as a picture, and takes clicks and keys."""
    from flexus.gui.qt.boot import SMOKE_SIZE
    from flexus.gui.qt.viewport import ImageViewport

    shown = open_window(ImageViewport)
    # The mockups' size, as the smoke test's, so the view is drawn as large on any screen:
    # the offscreen platform's is 800 by 800, which would leave it small beside the panels.
    shown.setMinimumSize(0, 0)
    shown.resize(*SMOKE_SIZE)
    shown.reset_layout()
    return shown

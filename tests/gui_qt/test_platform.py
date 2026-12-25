"""Canaries for what the new desktop app stands on. When one fails, Qt, VTK or the
machine's OpenGL is broken, not Flexus's code:

- the window draws offscreen, with its text in a real font;
- VTK draws a picture off screen in this process (on CI's Windows runners, with Mesa's
  software OpenGL, which tests/conftest.py loads there), and the test picture that the app
  asks VTK for, which a child process draws, says so, drawn with the same OpenGL;
- the interactive 3D view, which the app chooses, draws in a hidden window, in a child
  process, and a click on a member picks it there, at the screen's scale and at 1.5 times
  it, while a key that VTK would take reaches it no more; solved, it draws the deflected
  shape, and draws on after Save image has drawn it in an OpenGL render window of its
  own. It must on Linux CI, which sets FLEXUS_REQUIRE_3D; elsewhere the test skips where
  the display has no OpenGL 3.2, as on CI's Windows runners;
- Windows draws the title bars in the look's colours, as it is told to: with the dark
  buttons of a dark look whatever Qt does on a change of look or of Windows' mode.
"""

import ctypes
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtGui import QColor, QFontDatabase, QFontInfo, QImage, QRawFont
from PySide6.QtWidgets import QWidget

import flexus
from flexus.gui import palette, themes
from flexus.gui.qt import boot, gl
from flexus.gui.qt import look as look_module
from flexus.gui.qt.look import color_title_bar
from flexus.gui.qt.window import UNITS
from flexus.io import native_json

from .allresults import all_results
from .pictures import look_scale, pixels_of, rgb, view_colours

#: A 3D frame of eight members, as a project file.
SPACE_FRAME = Path(__file__).parents[1] / "data" / "projects" / "v1" / "space_frame.json"

#: The first Windows build that colours a window's title bar as it is asked to.
WINDOWS_11 = 22000

def test_the_window_draws_text_in_a_real_font(window):
    """Without fonts, Qt draws text as boxes, and in a symbol font as symbols: a font that
    has every letter of the text, and some dark pixels, rule both out."""
    font = window.units.font()
    family = QFontInfo(font).family()
    assert family in QFontDatabase.families(), f"no font to draw text with: {family!r}"
    raw = QRawFont.fromFont(font)
    # By code point: PySide6 passes a str of a character beyond ASCII on wrongly.
    lacking = sorted({c for c in UNITS if not c.isspace() and not raw.supportsCharacter(ord(c))})
    assert not lacking, f"{family} has no {lacking}"
    text = rgb(window.units.grab().toImage())
    assert (text.max(axis=-1) < 160).sum() > 50, "the units label drew no text"


def draw_frame(plotter):
    """Draw a portal frame, three members in the member colour on white, seen from the
    front, with PyVista alone, so that a failure here is VTK's or OpenGL's, not Flexus's."""
    import pyvista

    points = np.array([(0, 0, 0), (0, 0, 4), (6, 0, 4), (6, 0, 0)], dtype=float)
    members = pyvista.PolyData(points, lines=np.array([2, 0, 1, 2, 1, 2, 2, 2, 3]))
    plotter.set_background(palette.SURFACE)
    plotter.add_mesh(members, color=palette.MEMBER, line_width=3)
    plotter.view_xz()
    plotter.render()


def test_vtk_draws_a_picture_in_this_process(caplog):
    """VTK's test picture, which gl.vtk_problem() draws in a child process, must be drawn
    with the OpenGL this process draws with: on CI's Windows runners, the Mesa that
    tests/conftest.py puts ahead of the system's here, which a child finds only if told."""
    gl.vtk_problem.cache_clear()  # asked afresh, so that what it drew with is logged here
    with caplog.at_level(logging.INFO, logger="flexus.gui"):
        problem = gl.vtk_problem()
    assert problem is None, problem
    import pyvista

    plotter = pyvista.Plotter(off_screen=True, window_size=(400, 300))
    try:
        draw_frame(plotter)
        picture = plotter.screenshot(return_img=True)
        drawn_with = boot.opengl(plotter)
    finally:
        plotter.close()
    assert pixels_of(palette.MEMBER, picture) > 500, f"drawn with {drawn_with}"
    assert f"drawn by {drawn_with['renderer']}" in caplog.text, caplog.text


#: The folder the flexus under test is imported from, for the child processes.
SRC = str(Path(flexus.__file__).resolve().parents[1])


def run_smoke_test(tmp_path, picture, start=("-m", "flexus.gui.qt"), scale=None, project=None,
                   options=()):
    """Run ``python -m flexus.gui.qt --smoke-test picture [options] [project]``, or the app
    as the arguments ``start`` start it, in a child process, so that a graphics driver that
    crashes takes only the child down, and on Qt's native platform, windows or xcb: the
    child mustn't inherit what tests/conftest.py set for this process's offscreen one, its
    picture view among it, so the app chooses its view itself. ``scale``, if given, is the
    child's QT_SCALE_FACTOR. Returns the finished process and the facts it printed, as
    JSON."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR", "FLEXUS_VIEWPORT")}
    env["FLEXUS_LOG_DIR"] = str(tmp_path / "logs")
    # The child runs the code this process tests. It starts in tmp_path, where a relative
    # PYTHONPATH (src) finds nothing and an editable install of another checkout would
    # answer instead, with another app perhaps as the default.
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (SRC, env.get("PYTHONPATH"))))
    if scale is not None:
        env["QT_SCALE_FACTOR"] = scale
    project = [] if project is None else [str(project)]
    out = subprocess.run([sys.executable, *start, "--smoke-test", str(picture), *options,
                          *project],
                         capture_output=True, encoding="utf-8", errors="replace", env=env,
                         cwd=tmp_path, timeout=180)
    lines = out.stdout.splitlines()
    assert lines, f"the smoke test printed nothing, exit status {out.returncode}:\n{out.stderr}"
    return out, json.loads(lines[-1])


def skip_without_a_3d_view(out, facts):
    """Skip where the display has no OpenGL 3.2, as on CI's Windows runners, unless the
    test must draw here, as on Linux CI, which sets FLEXUS_REQUIRE_3D."""
    if out.returncode == boot.NO_3D_VIEW and not os.environ.get("FLEXUS_REQUIRE_3D"):
        pytest.skip(f"no interactive 3D view here: {facts.get('skipped')}")


@pytest.mark.parametrize("scale", [None, "1.5"])
def test_the_interactive_view_draws_in_a_hidden_window(tmp_path, scale):
    """It draws the portal frame example. A click aimed at the middle of member 2, the beam,
    picks it, at the screen's scale and at 1.5 times it, as Qt's pixels become VTK's by the
    device pixel ratio. w and r, which VTK would take to draw the model as wireframe and to
    move the camera, change nothing. Then the frame is solved, and the view draws its
    deflected shape, with the beam still selected and a colour bar. Save image draws that
    again in an OpenGL render window of its own, and after it, the view draws with its own
    again."""
    picture = tmp_path / "smoke.png"
    out, facts = run_smoke_test(tmp_path, picture, scale=scale)
    # Checked first, as they hold wherever the app starts, with a 3D view or without one.
    if sys.platform == "win32":
        # The app's own taskbar button, the Tk app's too, and no DPI call before Qt's: the
        # Tk app's would have left the process "system" aware, blurred on a second monitor.
        assert facts["app_id"] == "flexus.desktop"
        assert facts["dpi_awareness"] == "per-monitor v2"
    assert "Smoke test" in (tmp_path / "logs" / boot.LOG_NAME).read_text(encoding="utf-8")
    skip_without_a_3d_view(out, facts)
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts["view"] == "interactive" and not facts["errors"], facts
    assert facts["aimed_at"] == facts["picked"] == ["member", 2], facts
    assert facts["members_drawn_as"] == "Surface" and not facts["camera_moved"], facts
    if sys.platform == "win32" and sys.getwindowsversion().build >= WINDOWS_11:
        assert facts["title_bar"] is True, facts  # in the look's colours
    if scale is not None:
        assert facts["pixel_ratio"] >= float(scale), facts
    assert facts["result"] == "static" and facts["colour_bar"], facts
    assert facts["saved"] == str(tmp_path / "Portal frame deflected shape.png"), facts
    shown, saved = rgb(QImage(str(picture))), rgb(QImage(facts["saved"]))
    assert saved.shape == shown.shape == tuple(facts["image"]), facts
    # In the look's colours, which Windows' mode chooses, as on a new install.
    colours = view_colours(facts["look"])
    scale, accent = look_scale(facts["look"]), colours["accent"]
    for drawn in (shown, saved):
        edge = int(0.84 * drawn.shape[1])  # where the colour bar stands
        frame, bar = drawn[:, :edge], drawn[:, edge:]
        if drawn is saved:  # the view's own picture has none: the window draws it over
            assert all(pixels_of(step, bar, tolerance=30) > 50
                       for step in (scale[0], scale[-1])), facts
        # The columns coloured by how far they move, and the beam selected over it in the
        # look's accent (outlined in its ink).
        assert sum(pixels_of(step, frame, tolerance=30) for step in scale) > 200, facts
        assert pixels_of(accent, frame) > 500, facts


def test_the_smoke_test_draws_the_project_file_it_is_given(tmp_path):
    """python -m flexus.gui.qt --smoke-test PNG --no-solve FILE: a 3D frame here, whose
    member drawn longest is picked where it is aimed at. With --no-solve, the view shows the
    model only, and no picture is saved as Save image saves one."""
    picture = tmp_path / "smoke.png"
    out, facts = run_smoke_test(tmp_path, picture, project=SPACE_FRAME, options=["--no-solve"])
    skip_without_a_3d_view(out, facts)
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts["members"] == len(native_json.load(SPACE_FRAME).members), facts
    assert facts["aimed_at"][0] == "member" and facts["picked"] == facts["aimed_at"], facts
    assert "result" not in facts and "saved" not in facts, facts
    assert [path.name for path in tmp_path.glob("*.png")] == ["smoke.png"]
    assert pixels_of(palette.MEMBER, rgb(QImage(str(picture)))) > 500, facts


def test_a_box_that_would_stop_the_smoke_test_raises_instead(qtbot):
    """Nobody watches the smoke test, so a box, such as the one that says why an analysis
    couldn't run, would wait for an answer until CI gave up on it."""
    from flexus.app.jobs import InlineJobRunner
    from flexus.gui.qt.window import MainWindow

    from .null_viewport import NullViewport

    window = MainWindow(dialogs=boot.NoDialogs(), runner=InlineJobRunner(),
                        viewports=NullViewport)
    qtbot.addWidget(window)
    with qtbot.capture_exceptions() as raised:
        window.run_all()  # an empty project, which can't be solved
    [(kind, error, _)] = raised
    assert kind is RuntimeError and str(error).startswith(
        "the window would open a box that nobody can answer: error(\"Can't run the analysis\"")
    assert all_results(window) is None


#: Run in a child on Qt's native platform by the next test: it makes a context of Qt's
#: current, then the interactive 3D view as the app does, never shown, and prints whether
#: Qt and the platform still agree on what is current. Exit status 3 when it can't tell.
CURRENT_CONTEXT_CHECK = r'''
import ctypes, json, sys
from PySide6.QtGui import QOffscreenSurface, QOpenGLContext
from PySide6.QtWidgets import QWidget
from flexus.gui.qt import boot, gl, viewport


def platform_current():
    """The context the platform has current, by its own call, or None."""
    if sys.platform == "win32":
        library = ctypes.WinDLL("opengl32")
        library.wglGetCurrentContext.restype = ctypes.c_void_p
        return library.wglGetCurrentContext()
    library = ctypes.CDLL("libGL.so.1")
    library.glXGetCurrentContext.restype = ctypes.c_void_p
    return library.glXGetCurrentContext()


app = boot.application()
problem = gl.qt_problem()
if problem is not None:
    print(json.dumps({"skipped": problem}))
    sys.exit(3)
context = QOpenGLContext()
context.setFormat(gl.surface_format())
surface = QOffscreenSurface()
surface.setFormat(gl.surface_format())
surface.create()
if not context.create() or not context.makeCurrent(surface):
    print(json.dumps({"skipped": "no context of Qt's could be made current"}))
    sys.exit(3)
before = platform_current()
if not before:
    print(json.dumps({"skipped": "Qt's OpenGL isn't the platform's own (software, or EGL)"}))
    sys.exit(3)
holder = QWidget()
view = viewport.InteractiveViewport(holder)
facts = {"qt_believes_current": QOpenGLContext.currentContext() is context,
         "platform_current_is_qts": platform_current() == before}
view.close()
print(json.dumps(facts))
'''


def test_making_the_3d_view_leaves_qt_right_about_the_current_context(tmp_path):
    """Making the interactive view, never shown here, mustn't make an OpenGL context
    current behind Qt's back, as pyvista's enable_anti_aliasing("fxaa") did by making a VTK
    render window: Qt then believed its context was current when none was, and its
    compositor crashed the first time it composed the window with the view in it. In a
    child, on Qt's native platform, where Qt's OpenGL is the platform's own: on Windows and
    on Linux with GLX; it skips elsewhere, as on CI's Windows runners."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR", "FLEXUS_VIEWPORT")}
    env["FLEXUS_LOG_DIR"] = str(tmp_path / "logs")
    out = subprocess.run([sys.executable, "-c", CURRENT_CONTEXT_CHECK], capture_output=True,
                         encoding="utf-8", errors="replace", env=env, cwd=tmp_path,
                         timeout=180)
    lines = out.stdout.splitlines()
    assert lines, f"the check printed nothing, exit status {out.returncode}:\n{out.stderr}"
    facts = json.loads(lines[-1])
    if out.returncode == 3 and not os.environ.get("FLEXUS_REQUIRE_3D"):
        pytest.skip(f"can't tell here: {facts['skipped']}")
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts == {"qt_believes_current": True, "platform_current_is_qts": True}, facts


def test_the_smoke_test_checks_the_interactive_view_and_no_other(qtbot, monkeypatch, tmp_path):
    """Where FLEXUS_VIEWPORT asks for another kind, it says so, rather than check that."""
    monkeypatch.setenv("FLEXUS_VIEWPORT", "none")
    with pytest.raises(RuntimeError, match="the app made the none 3D view, not the "
                                           "interactive one: is FLEXUS_VIEWPORT set"):
        boot.try_the_view(tmp_path / "smoke.png")


def test_a_smoke_test_that_fails_still_says_what_happened(tmp_path):
    """Whatever runs the smoke test, CI or a frozen build's check, reads its JSON, so the
    JSON comes after an error too, naming it, with exit status 1."""
    out, facts = run_smoke_test(tmp_path, tmp_path / "no such folder" / "smoke.png")
    skip_without_a_3d_view(out, facts)
    assert out.returncode == 1, out.stdout + out.stderr
    [error] = facts["errors"]
    assert error.startswith("FileNotFoundError") and "no such folder" in error, error


# ---- the title bars --------------------------------------------------------------------------
class Dwm:
    """Stands in for Windows' dwmapi: notes the value each attribute of a title bar is set to,
    by its number."""

    def __init__(self):
        self.attributes = {}

    def DwmSetWindowAttribute(self, hwnd, attribute, value, size):  # noqa: N802 (Windows')
        self.attributes[attribute.value] = value._obj.value  # given by reference
        return 0  # S_OK


class WindowsPlatform:
    """Stands in for QGuiApplication on Qt's own Windows platform."""

    @staticmethod
    def platformName():  # noqa: N802 (Qt's name)
        return "windows"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows colours a title bar")
@pytest.mark.parametrize("colors, dark, told", [
    # Daylight's background, text and border, each as Windows takes a colour, 0x00BBGGRR,
    # and light buttons (20) for a light look...
    (("#EEF1F5", "#111827", "#DCE2EA"), False,
     {20: 0, 35: 0x00F5F1EE, 36: 0x00271811, 34: 0x00EAE2DC}),
    # ...and dark ones for a dark look, Midnight.
    (("#080C17", "#E2E8F0", "#1E2A45"), True,
     {20: 1, 35: 0x00170C08, 36: 0x00F0E8E2, 34: 0x00452A1E})], ids=["light", "dark"])
def test_windows_is_told_the_title_bars_colours(qapp, monkeypatch, colors, dark, told):
    """The caption's colour (35), the title's (36) and the border's (34), and whether the
    caption buttons are dark (20). Windows takes a colour with its red, green and blue the
    other way round, which it would take just as well, to draw the wrong colour."""
    dwm = Dwm()
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(dwmapi=dwm))
    monkeypatch.setattr(look_module, "QGuiApplication", WindowsPlatform)
    caption, text, border = (QColor(color) for color in colors)
    assert color_title_bar(QWidget(), caption, text, border, dark)
    assert dwm.attributes == told


def test_nothing_is_asked_of_windows_where_it_cant_colour_a_title_bar(qapp, monkeypatch):
    """As under Qt's offscreen platform, as here: its windows aren't Windows' own."""
    asked = []

    class Refuses:
        def __getattr__(self, name):
            asked.append(name)
            raise AssertionError(f"asked Windows' {name} about a window it doesn't have")

    monkeypatch.setattr(ctypes, "windll", Refuses(), raising=False)
    assert color_title_bar(QWidget(), QColor("#EEF1F5"), QColor("#111827"), QColor("#DCE2EA"),
                           False) is False
    assert asked == []


#: Run in a child on Qt's own Windows platform by the next test: the main window, with a help
#: window, the study's dialog, Settings (its preview of the look under way), the progress
#: window and a plain dialog over it, all hidden, as the look changes, and Windows' mode as Qt
#: sees it, which QStyleHints.setColorScheme
#: changes for this process alone. After each change it notes the look and whether Windows
#: draws each window's caption buttons dark, attribute 20, the one of the title bar's that
#: Windows reads back; and the same of a dialog opened last. Exit status 3 when it can't tell.
TITLE_BAR_CHECK = r'''
import ctypes, json, sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
from flexus.app.jobs import InlineJobRunner
from flexus.gui.qt import boot
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.jobs import ProgressDialog
from flexus.gui.qt.look import current
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.study import StudySettingsDialog, values_of
from flexus.gui.qt.texts import TOPICS, HelpWindow
from flexus.gui.qt.window import MainWindow

app = boot.application()
dwm, user32 = ctypes.windll.dwmapi, ctypes.windll.user32


def dark(window):
    value = ctypes.c_uint(0)
    failed = dwm.DwmGetWindowAttribute(ctypes.c_void_p(int(window.winId())), ctypes.c_uint(20),
                                       ctypes.byref(value), ctypes.sizeof(value))
    return None if failed else value.value


def hidden(window):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    return window


def settle():
    for _ in range(10):
        app.processEvents()


if app.platformName() != "windows":
    print(json.dumps({"skipped": f"Qt's {app.platformName()} platform, not Windows' own"}))
    sys.exit(3)
window = hidden(MainWindow(dialogs=boot.NoDialogs(), runner=InlineJobRunner()))
window.show()
window.appearance.choose("daylight")
# Made hidden here, as show_help shows one it has already.
window.help_windows["Quick start"] = hidden(HelpWindow("Quick start", TOPICS["Quick start"],
                                                       window))
window.show_help("Quick start")
study = hidden(StudySettingsDialog(values_of(window.session.project, window.current_study), window))
restyle_all(study, current())  # as study.edit makes it
settings = hidden(SettingsDialog(window.appearance, window))
restyle_all(settings, current())  # as settings.edit makes it
windows = {"main": window, "help": window.help_windows["Quick start"], "study": study,
           "settings": settings, "progress": hidden(ProgressDialog(window)),
           "dialog": hidden(QDialog(window))}
for shown in windows.values():
    shown.show()
settle()
if dark(window) is None:
    print(json.dumps({"skipped": "Windows can't say whether a title bar's buttons are dark"}))
    sys.exit(3)
steps = []
hints = app.styleHints()
for kind, value in (("look", "daylight"), ("look", "graphite"), ("mode", "Dark"),
                    ("mode", "Light"), ("look", "midnight"), ("look", "drafting"),
                    ("mode", "Dark"), ("look", "graphite"), ("mode", "Unknown")):
    if kind == "look":
        window.appearance.choose(value)
    else:
        hints.setColorScheme(getattr(Qt.ColorScheme, value))
    settle()
    steps.append([f"{kind} {value}", window.look.name,
                  {name: dark(shown) for name, shown in windows.items()}])
last = hidden(QDialog(window))
last.show()
settle()
on_screen = [name for name, shown in {**windows, "last": last}.items()
             if user32.IsWindowVisible(ctypes.c_void_p(int(shown.winId())))]
print(json.dumps({"steps": steps, "last": [window.look.name, dark(last)],
                  "on_screen": on_screen}))
window.close()
'''


@pytest.mark.skipif(sys.platform != "win32", reason="Windows draws the title bars")
def test_the_title_bars_follow_the_look_through_every_change(tmp_path):
    """Qt puts its own rule for the caption buttons back whenever the app's palette changes,
    with the look or with Windows' mode: dark only while Windows' mode and the palette both
    are. Yet each window's are dark whenever the look is, and only then, whatever the mode,
    and so are those of a window opened later. In a child, on Qt's own platform, its windows
    hidden: nothing shows on screen."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR")}
    env.update(FLEXUS_LOG_DIR=str(tmp_path / "logs"), FLEXUS_VIEWPORT="none")
    out = subprocess.run([sys.executable, "-c", TITLE_BAR_CHECK], capture_output=True,
                         encoding="utf-8", errors="replace", env=env, cwd=tmp_path, timeout=180)
    lines = out.stdout.splitlines()
    assert lines, f"the check printed nothing, exit status {out.returncode}:\n{out.stderr}"
    facts = json.loads(lines[-1])
    if out.returncode == 3:
        pytest.skip(f"can't tell here: {facts['skipped']}")
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts["on_screen"] == [], facts
    seen = [(step, look, dark) for step, look, dark in facts["steps"]]
    wanted = [(step, look, dict.fromkeys(dark, int(themes.theme(look).dark)))
              for step, look, dark in facts["steps"]]
    assert seen == wanted
    assert [look for _, look, _ in seen] == ["daylight", "graphite", "graphite", "graphite",
                                             "midnight", "drafting", "drafting", "graphite",
                                             "graphite"]
    assert facts["last"] == ["graphite", 1]

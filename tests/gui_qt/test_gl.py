"""How the app asks whether VTK can draw off screen, with a fake VTK in place of the real
one. gl.vtk_problem() runs VTK's test picture, gl.VTK_TEST, in a child process, as the app
does, but the fake's vtkmodules come first on that child's path, and its window does as each
test says: it draws, as VTK's does with a GPU; it can't make a context; or, as on a Windows
desktop without OpenGL for VTK's window, it says that it supports OpenGL and then crashes as
it draws, after VTK has said what went wrong. So these run quickly, wherever the app's tests
do. VTK's own test picture is checked in test_platform.py.
"""

import logging
import os
import sys
import time

import pytest

from flexus.gui.qt import gl

#: The fake VTK's vtkCommonCore: what VTK_TEST takes from it. say() says a message as VTK's
#: error and warning macros do, to the output window, with two blank lines after it.
COMMON_CORE = '''
class reference:
    def __init__(self, value):
        self.value = value

    def __int__(self):
        return int(self.value)


class vtkStringOutputWindow:
    def __init__(self):
        self.text = ""

    def GetOutput(self):
        return self.text


class vtkOutputWindow:
    instance = vtkStringOutputWindow()

    @staticmethod
    def SetInstance(window):
        vtkOutputWindow.instance = window


def say(text):
    vtkOutputWindow.instance.text += text + "\\n\\n\\n"


class vtkUnsignedCharArray:
    def __init__(self):
        self.values = ()

    def GetTuple(self, index):
        return self.values
'''
#: The fake's vtkRenderingCore, whose window does as WINDOW, in fake_window.py, says.
RENDERING_CORE = '''
import ctypes
import time

from fake_window import WINDOW
from vtkmodules.vtkCommonCore import say


class vtkRenderer:
    def SetBackground(self, *colour):
        self.colour = colour


class vtkRenderWindow:
    def __init__(self):
        if "count" in WINDOW:
            with open(WINDOW["count"], "a") as runs:
                runs.write("made\\n")
        for message in WINDOW.get("says", ()):
            say(message)
        if "raises" in WINDOW:
            raise RuntimeError(WINDOW["raises"])

    def GetClassName(self):
        return WINDOW.get("window", "vtkWin32OpenGLRenderWindow")

    def SetOffScreenRendering(self, on):
        pass

    def SetSize(self, width, height):
        pass

    def SupportsOpenGL(self):
        return WINDOW.get("supports", 1)

    def AddRenderer(self, renderer):
        self.renderer = renderer

    def Render(self):
        time.sleep(WINDOW.get("sleeps", 0))
        if WINDOW.get("crashes"):
            ctypes.c_char.from_address(16).value  # an access violation, as VTK's own

    def GetOpenGLVersion(self, major, minor):
        major.value, minor.value = WINDOW.get("version", (4, 5))

    def GetPixelData(self, x, y, x2, y2, front, data, right):
        cleared = [round(255 * part) for part in self.renderer.colour]
        data.values = WINDOW.get("pixel", cleared)

    def ReportCapabilities(self):
        major, minor = WINDOW.get("version", (4, 5))
        return ("OpenGL vendor string: Fake\\nOpenGL renderer string: Fake renderer\\n"
                f"OpenGL version string: {major}.{minor} Fake\\n")
'''
#: What VTK says where its window gets no OpenGL, as on a hidden Windows desktop, and then
#: where it makes a window that draws with OSMesa instead, and finds none.
NO_PIXEL_FORMAT = ("ERROR: In vtkWin32OpenGLRenderWindow.cxx, line 731\n"
                   "vtkWin32OpenGLRenderWindow (0000020A): failed to get valid pixel format.")
NO_OSMESA = ("Generic Warning: In vtkOSOpenGLRenderWindow.cxx, line 135\n"
             "osmesa.dll not found. It appears that OSMesa is not installed in your system.")


@pytest.fixture
def fake_vtk(tmp_path, monkeypatch, caplog):
    """fake_vtk(**window): the fake VTK's window does as ``window`` says (see
    RENDERING_CORE), and gl.vtk_problem, which keeps its answer for the process, asks
    afresh. What it logs is captured."""
    folder = tmp_path / "fake"
    package = folder / "vtkmodules"
    package.mkdir(parents=True)
    for name, source in (("__init__", ""), ("vtkRenderingOpenGL2", ""),
                         ("vtkCommonCore", COMMON_CORE), ("vtkRenderingCore", RENDERING_CORE)):
        (package / f"{name}.py").write_text(source, encoding="utf-8")
    # Ahead of the real VTK on the child's path. The child loads no OpenGL library of this
    # process's: the fake draws without one.
    path = [str(folder), *filter(None, [os.environ.get("PYTHONPATH")])]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path))
    monkeypatch.setattr(gl, "opengl_library", lambda: "")
    caplog.set_level(logging.INFO, logger="flexus.gui")
    gl.vtk_problem.cache_clear()

    def made(**window):
        (folder / "fake_window.py").write_text(f"WINDOW = {window!r}\n", encoding="utf-8")
        return gl.vtk_problem

    yield made
    gl.vtk_problem.cache_clear()  # no other test may be given the fake's answer


def test_a_vtk_that_draws_its_test_picture_has_no_problem(fake_vtk, caplog):
    assert fake_vtk()() is None
    assert "OpenGL from VTK, off screen: 4.5 Fake, drawn by Fake renderer" in caplog.text


def test_a_window_that_says_yes_and_crashes_as_it_draws_is_a_problem(fake_vtk, caplog):
    """As on a Windows desktop without OpenGL for VTK's window: VTK says why, makes a window
    that draws with OSMesa instead, whose SupportsOpenGL() says yes untried, and with no
    OSMesa installed, crashes as it draws. Only the child goes down, and the log keeps what
    VTK said, without its blank lines, and the window it made."""
    problem = fake_vtk(window="vtkOSOpenGLRenderWindow", supports=1, crashes=True,
                       says=[NO_PIXEL_FORMAT, NO_OSMESA])()
    assert problem == "VTK crashed when it tried to draw off screen"
    [failed] = [record.getMessage() for record in caplog.records
                if "test picture off screen failed" in record.getMessage()]
    assert "'window': 'vtkOSOpenGLRenderWindow', 'supported': True" in failed
    assert f"VTK said: {NO_PIXEL_FORMAT}\n{NO_OSMESA}" in failed and "\n\n" not in failed
    # An access violation, as Windows reports it, or a segmentation fault elsewhere.
    assert ("0xC0000005" if sys.platform == "win32" else "exit status -11") in failed


def test_a_window_vtk_cant_make_is_a_problem(fake_vtk, caplog):
    problem = fake_vtk(supports=0, says=[NO_PIXEL_FORMAT])()
    assert problem == "VTK can't make an OpenGL 3.2 context off screen"
    assert "failed to get valid pixel format." in caplog.text


@pytest.mark.parametrize("window, problem", [
    ({"pixel": [0, 0, 0]}, "VTK's test picture off screen came back wrong"),
    ({"version": (2, 1)}, "VTK's OpenGL off screen is 2.1, and the 3D view needs 3.2")])
def test_a_test_picture_wrong_or_in_old_opengl_is_a_problem(fake_vtk, window, problem):
    """A picture that doesn't come back as drawn, or OpenGL older than VTK's shaders need,
    which clearing a picture to one colour doesn't, is no proof that VTK can draw a model."""
    assert fake_vtk(**window)() == problem


def test_a_test_picture_that_fails_in_python_says_how(fake_vtk):
    problem = fake_vtk(raises="no window to be had")()
    assert problem == "VTK couldn't try to draw off screen: RuntimeError: no window to be had"


def test_a_test_picture_that_hangs_is_given_up(fake_vtk, monkeypatch):
    """The child is ended, not waited for, and the app goes on without a picture."""
    monkeypatch.setattr(gl, "TEST_SECONDS", 2)
    started = time.monotonic()
    assert fake_vtk(sleeps=60)() == "VTK took over 2 s to draw a test picture off screen"
    assert time.monotonic() - started < 30


def test_a_test_picture_with_no_python_to_draw_it_is_a_problem(fake_vtk, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "no python here"))
    assert fake_vtk()().startswith("VTK couldn't try to draw off screen: ")


def test_the_answer_is_kept_for_the_process(fake_vtk, tmp_path):
    """The test takes about a second, so it is drawn once, however many windows ask."""
    runs = tmp_path / "runs.txt"
    vtk_problem = fake_vtk(count=str(runs))
    assert vtk_problem() is None and vtk_problem() is None
    assert runs.read_text().splitlines() == ["made"]

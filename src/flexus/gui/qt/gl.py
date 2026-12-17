"""Whether this display can draw the 3D view, which VTK draws with OpenGL 3.2.

The interactive view draws in an OpenGL context that Qt makes, so it needs desktop OpenGL
3.2, core profile, from Qt's platform. A picture drawn off screen needs it from VTK's own
window only. Asking first keeps the rest of the app usable where there is none: Qt's
offscreen platform, which the tests use, has no OpenGL at all, a virtual machine or an old
remote desktop may offer only OpenGL 1.1, and CI's Windows runners have no GPU. Qt is asked
in this process. VTK is asked by drawing a picture in a process of its own, since where it
has no OpenGL, the first picture it draws can crash the process that draws it.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import subprocess
import sys

from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat

#: The OpenGL version that VTK's shaders need.
VERSION = (3, 2)
GL_RENDERER = 0x1F01
GL_VERSION = 0x1F02
#: VTK's test picture, one pixel, as it must come back: magenta, the colour it is cleared
#: to, which no blank picture is.
TEST_PIXEL = [255, 0, 255]
#: How long VTK may take over its test picture, in seconds. It takes about one.
TEST_SECONDS = 30
#: What vtk_problem() runs with ``python -c``, in a process of its own: VTK draws its test
#: picture off screen, in a window it never shows, and reads it back. After each step a
#: line of JSON says what it has found and what VTK has said, so that a crash leaves what
#: came before it. Its one argument is the OpenGL library to load first, or "".
VTK_TEST = r"""
import json
import sys

if sys.platform == "win32":
    import ctypes

    # A crash ends this process quietly, with no Windows Error Reporting and no box.
    ctypes.windll.kernel32.SetErrorMode(0x8003)
    if sys.argv[1]:
        # Loaded first, it is the opengl32.dll that VTK gets when it asks for one by name.
        ctypes.WinDLL(sys.argv[1])
else:
    import resource

    # A crash leaves no core file behind, in the folder the app was started in.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

from vtkmodules.vtkCommonCore import (reference, vtkOutputWindow, vtkStringOutputWindow,
                                      vtkUnsignedCharArray)

# What VTK says goes into a string, not into a window of its own, which would show.
said = vtkStringOutputWindow()
vtkOutputWindow.SetInstance(said)

import vtkmodules.vtkRenderingOpenGL2  # makes VTK's windows OpenGL ones
from vtkmodules.vtkRenderingCore import vtkRenderer, vtkRenderWindow

found = {}


def tell(**facts):
    found.update(facts, said=said.GetOutput())
    print(json.dumps(found), flush=True)


window = vtkRenderWindow()
tell(window=window.GetClassName())
window.SetOffScreenRendering(1)
window.SetSize(1, 1)
tell(supported=bool(window.SupportsOpenGL()))
if found["supported"]:
    renderer = vtkRenderer()
    renderer.SetBackground(1, 0, 1)
    window.AddRenderer(renderer)
    window.Render()
    major, minor = reference(0), reference(0)
    window.GetOpenGLVersion(major, minor)
    pixel = vtkUnsignedCharArray()
    window.GetPixelData(0, 0, 0, 0, 0, pixel, 0)
    report = dict(line.split(":", 1) for line in window.ReportCapabilities().splitlines()
                  if line.startswith("OpenGL") and ":" in line)
    tell(version=[int(major), int(minor)], pixel=[int(v) for v in pixel.GetTuple(0)],
         opengl=report.get("OpenGL version string", "").strip(),
         renderer=report.get("OpenGL renderer string", "").strip())
"""
LOG = logging.getLogger("flexus.gui")


def surface_format():
    """Desktop OpenGL 3.2, core profile, which VTK draws with. It has to be the default
    format before the first window is made: on Wayland, a 3D view whose context doesn't
    share the window's format draws black."""
    fmt = QSurfaceFormat()
    # Desktop OpenGL by name: on Wayland Qt may otherwise give OpenGL ES, which VTK's
    # shaders aren't written for.
    fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setVersion(*VERSION)
    return fmt


def forget_current_context():
    """Leave no OpenGL context current, as far as both Qt and the platform know.

    VTK makes OpenGL contexts of its own current with the platform's own calls, such as
    wglMakeCurrent on Windows, which Qt never hears of: making any vtkRenderWindow does, as
    VTK tries one out, the picture view's among them, and so does pyvista's
    enable_anti_aliasing("fxaa"), which makes one to ask whether VTK draws with EGL (the
    probe here draws in a process of its own). Qt goes on believing its own context
    is current, and its compositor doesn't make current a context it believes is: once, the
    first time it composed the window with the 3D view in it, it compiled its shaders with
    no context current, failed, and crashed. With none current, Qt makes its own current
    before it next draws.
    """
    context = QOpenGLContext.currentContext()
    if context is not None:
        context.doneCurrent()


def qt_problem():
    """None if Qt can make a current OpenGL 3.2 context here, else what stops it. Needs
    the QApplication. What it gets, the OpenGL version and what draws it, goes to the log."""
    context = QOpenGLContext()
    context.setFormat(surface_format())
    if not context.create():
        return f"Qt's {QGuiApplication.platformName()} platform offers no OpenGL"
    got = context.format()
    version = (got.majorVersion(), got.minorVersion())
    surface = QOffscreenSurface()
    surface.setFormat(got)
    surface.create()
    try:
        if not context.makeCurrent(surface):
            return "Qt's OpenGL context can't be made current"
        functions = context.functions()
        LOG.info("OpenGL from Qt: %s, drawn by %s", functions.glGetString(GL_VERSION),
                 functions.glGetString(GL_RENDERER))
        context.doneCurrent()
    finally:
        surface.destroy()
    if version < VERSION:
        return (f"the display offers OpenGL {version[0]}.{version[1]}, and the 3D view needs "
                f"{VERSION[0]}.{VERSION[1]}")
    return None


@functools.cache
def vtk_problem():
    """None if VTK can draw off screen in OpenGL 3.2 of its own, with no Qt involved, else
    what stops it. What VTK drew with, or what went wrong and what VTK said, goes to the log.

    VTK's own answer, SupportsOpenGL(), can't be taken for it. Where VTK's window gets no
    OpenGL, as on a Windows desktop without hardware OpenGL, VTK makes one that draws with
    OSMesa instead, whose SupportsOpenGL() says yes without trying; where OSMesa isn't
    installed, the first picture drawn in it then crashes the process. So VTK draws a test
    picture, VTK_TEST, in a process of its own, which a crash takes down alone, and the
    picture must come back as it was drawn, in OpenGL 3.2 or later. That takes about a
    second, so it is asked once a process, and only where a picture is wanted: where Qt has
    no OpenGL 3.2, or FLEXUS_VIEWPORT asks for pictures."""
    # -P: nothing is imported from the folder the app was started in, a project's say.
    command = [sys.executable, "-P", "-c", VTK_TEST, opengl_library()]
    try:
        done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                              encoding="utf-8", errors="replace", timeout=TEST_SECONDS,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return f"VTK took over {TEST_SECONDS} s to draw a test picture off screen"
    except OSError as exc:
        return f"VTK couldn't try to draw off screen: {exc}"
    found = {}
    for line in done.stdout.splitlines():  # each says more; a crash may cut the last short
        if line.startswith("{"):
            with contextlib.suppress(ValueError):
                found = json.loads(line)
    return judge(found, done.returncode, done.stderr)


def judge(found, status, stderr=""):
    """What stops VTK drawing off screen, from what VTK_TEST ``found`` before it ended with
    exit status ``status``, and what it wrote to ``stderr``, or None if it drew."""
    # VTK puts two blank lines after each message.
    said = "\n".join(line for line in (found.get("said") or stderr).splitlines() if line.strip())
    if found.get("pixel") == TEST_PIXEL and tuple(found.get("version", ())) >= VERSION:
        LOG.info("OpenGL from VTK, off screen: %s, drawn by %s", found.get("opengl"),
                 found.get("renderer"))
        if said:
            LOG.info("VTK said, drawing its test picture: %s", said)
        return None
    LOG.info("VTK's test picture off screen failed, with exit status %s, having found %s. "
             "VTK said: %s", f"0x{status:08X}" if status > 255 else status,
             {name: value for name, value in found.items() if name != "said"},
             said or "nothing")
    if "pixel" in found:
        major, minor = found.get("version") or (0, 0)
        if (major, minor) < VERSION:
            return (f"VTK's OpenGL off screen is {major}.{minor}, and the 3D view needs "
                    f"{VERSION[0]}.{VERSION[1]}")
        return "VTK's test picture off screen came back wrong"
    if found.get("supported") is False:
        return f"VTK can't make an OpenGL {VERSION[0]}.{VERSION[1]} context off screen"
    if status < 0 or status > 255:  # a signal, or a Windows exception: 0xC0000005, say
        return "VTK crashed when it tried to draw off screen"
    last = stderr.strip().splitlines()[-1:] or [f"exit status {status}"]
    return f"VTK couldn't try to draw off screen: {last[0]}"


def opengl_library():
    """The OpenGL library that VTK has loaded in this process, for its test picture to draw
    with, so that it draws as this process would. On Windows that is opengl32.dll: the
    system's, or one put ahead of it with os.add_dll_directory, as the tests do on CI,
    which another process wouldn't find. "" elsewhere, or if it can't be found."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    import vtkmodules.vtkRenderingOpenGL2  # noqa: F401  (VTK's OpenGL, which loads the library)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    module = kernel32.GetModuleHandleW("opengl32.dll")
    path = ctypes.create_unicode_buffer(32768)
    if not module or not kernel32.GetModuleFileNameW(module, path, len(path)):
        return ""
    return path.value

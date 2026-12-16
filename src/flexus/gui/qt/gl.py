"""Whether this display can draw the 3D view, which VTK draws with OpenGL 3.2.

The interactive view draws in an OpenGL context that Qt makes, so it needs desktop OpenGL
3.2, core profile, from Qt's platform. A picture drawn off screen needs it from VTK's own
window only. Asking first keeps the rest of the app usable where there is none: Qt's
offscreen platform, which the tests use, has no OpenGL at all, a virtual machine or an old
remote desktop may offer only OpenGL 1.1, and CI's Windows runners have no GPU.
"""

from __future__ import annotations

import logging

from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat

#: The OpenGL version that VTK's shaders need.
VERSION = (3, 2)
GL_RENDERER = 0x1F01
GL_VERSION = 0x1F02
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
    VTK tries one out, and so do the probe here and pyvista's enable_anti_aliasing("fxaa"),
    which makes one to ask whether VTK draws with EGL. Qt goes on believing its own context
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


def vtk_problem():
    """None if VTK can draw off screen in OpenGL of its own, with no Qt involved, else what
    stops it. On Windows this loads the OpenGL library, opengl32.dll: the system's, or one
    put ahead of it with os.add_dll_directory, as the tests do on CI."""
    import pyvista  # noqa: F401  (sends VTK's messages to logging, not to a window of their own)
    import vtkmodules.vtkRenderingOpenGL2  # noqa: F401  (makes VTK's windows OpenGL ones)
    from vtkmodules.vtkRenderingCore import vtkRenderWindow

    window = vtkRenderWindow()
    window.SetOffScreenRendering(1)
    try:
        if not window.SupportsOpenGL():
            return "VTK can't make an OpenGL 3.2 context off screen"
    finally:
        window.Finalize()
    return None

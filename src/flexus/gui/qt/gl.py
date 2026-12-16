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

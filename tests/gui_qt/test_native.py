"""The interactive 3D view itself, pyvistaqt's QtInteractor in Flexus's viewport, driven
with the mouse and keys in this process: the pointer marks what is under it, a drag turns
the model about Z and keeps Z up, no key reaches VTK, and Qt's pixels become VTK's by the
screen's device pixel ratio, whatever it is.

They need Qt's own platform, as the offscreen one has no OpenGL, so they skip under it,
and are marked native, to run alone:

    QT_QPA_PLATFORM=windows pytest -m native tests/gui_qt       (xcb on Linux)

and at other scales with QT_SCALE_FACTOR set, to 1.25 or 1.5 say. Their windows are hidden
(WA_DontShowOnScreen), so nothing shows, and the mouse events are sent to the view, not
moved on the screen, where a real pointer could follow them.
"""

import os

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from flexus.app import templates, viz
from flexus.gui.qt import gl
from flexus.gui.qt.viewport import InteractiveViewport

pytestmark = [pytest.mark.native,
              pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen",
                                 reason="the interactive 3D view needs Qt's own platform, "
                                        "not offscreen")]


@pytest.fixture
def view(qtbot):
    """The interactive view of the portal frame, from the front, in a hidden window:
    (viewport, project)."""
    problem = gl.qt_problem()
    if problem is not None:
        pytest.skip(f"no interactive 3D view here: {problem}")
    holder = QWidget()
    holder.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    holder.resize(700, 500)
    viewport = InteractiveViewport(holder)
    QVBoxLayout(holder).addWidget(viewport)
    qtbot.addWidget(holder)
    holder.show()
    project = templates.portal_frame()
    viewport.show_model(viz.model_scene(project), "Front")
    # A hidden window draws its view only when made to (see boot.try_the_view).
    viewport.plotter.grabFramebuffer()
    yield viewport, project
    viewport.close()


def at(viewport, point):
    """Where ``point``, in the project's coordinates, is on the view, in Qt's pixels from
    its top left: worked out from the sizes of the widget and of what VTK draws, not from
    the device pixel ratio that the view goes by."""
    plotter = viewport.plotter
    xy, _ = viewport.renderer.to_display(np.asarray(point, dtype=float)[None])
    width, height = plotter.render_window.GetSize()
    return QPointF(xy[0][0] * plotter.width() / width,
                   plotter.height() - 1 - xy[0][1] * plotter.height() / height)


def send(widget, kind, where, button=Qt.MouseButton.NoButton, held=Qt.MouseButton.NoButton):
    QApplication.sendEvent(widget, QMouseEvent(kind, where, widget.mapToGlobal(where), button,
                                               held, Qt.KeyboardModifier.NoModifier))


def middle(project, a, b):
    return (np.asarray(project.nodes[a]) + np.asarray(project.nodes[b])) / 2


def test_the_pointer_marks_what_is_under_it(view, qtbot):
    viewport, project = view
    with qtbot.waitSignal(viewport.hovered) as hovered:
        send(viewport.plotter, QEvent.Type.MouseMove, at(viewport, middle(project, 2, 3)))
    assert hovered.args == [("member", 2)] and viewport.renderer.actors("hover")
    assert viz.readout(*hovered.args, project).startswith("Member 2: node 2 to 3, 6 m")
    with qtbot.waitSignal(viewport.hovered) as hovered:
        send(viewport.plotter, QEvent.Type.MouseMove,
             at(viewport, project.nodes[3]) + QPointF(2, 1))
    assert hovered.args == [("node", 3)]
    with qtbot.waitSignal(viewport.hovered) as hovered:
        QApplication.sendEvent(viewport.plotter, QEvent(QEvent.Type.Leave))
    assert hovered.args == [None] and not viewport.renderer.actors("hover")


def test_a_drag_turns_the_model_about_z_and_keeps_z_up(view):
    viewport, _ = view
    viewport.set_view("3D")
    camera = viewport.plotter.renderer.GetActiveCamera()
    before = np.array(camera.GetPosition())
    picked = []
    viewport.picked.connect(picked.append)
    start = QPointF(300, 250)
    left = Qt.MouseButton.LeftButton
    send(viewport.plotter, QEvent.Type.MouseButtonPress, start, left, left)
    for step in range(1, 16):
        send(viewport.plotter, QEvent.Type.MouseMove, start + QPointF(8 * step, 3 * step),
             held=left)
    send(viewport.plotter, QEvent.Type.MouseButtonRelease, start + QPointF(120, 45), left)
    assert not picked  # a drag, not a click
    assert not np.allclose(camera.GetPosition(), before)
    assert np.allclose(camera.GetViewUp(), (0, 0, 1), atol=1e-9)


def test_no_key_reaches_vtk(view, qtbot):
    """pyvista and VTK take keys of their own: w and s draw the model as wireframe or
    surface, r resets the camera, v looks from a corner, + and - change line widths, and
    e and q would end the app. Keys 1 to 4 choose views instead, as the view bar does."""
    viewport, _ = view
    members = viewport.renderer.actors("members")[0].GetProperty()
    camera = viewport.plotter.renderer.GetActiveCamera()
    before = (camera.GetPosition(), camera.GetParallelScale(), members.GetLineWidth())
    for key in "wrvseq+-":
        qtbot.keyClick(viewport.plotter, key)
    assert members.GetRepresentationAsString() == "Surface"
    assert (camera.GetPosition(), camera.GetParallelScale(), members.GetLineWidth()) == before
    with qtbot.waitSignal(viewport.viewChanged) as changed:
        qtbot.keyClick(viewport.plotter, Qt.Key.Key_3)
    assert changed.args == ["Top"] and np.allclose(camera.GetViewUp(), (0, 1, 0))


def test_a_click_picks_at_the_screens_device_pixel_ratio(view, qtbot):
    viewport, project = view
    plotter = viewport.plotter
    ratio = plotter.devicePixelRatioF()
    assert plotter.render_window.GetSize() == (round(plotter.width() * ratio),
                                               round(plotter.height() * ratio))
    if os.environ.get("QT_SCALE_FACTOR"):
        assert ratio >= float(os.environ["QT_SCALE_FACTOR"]) - 1e-9
    where = at(viewport, middle(project, 2, 3))
    with qtbot.waitSignal(viewport.picked) as picked:
        send(plotter, QEvent.Type.MouseButtonPress, where, Qt.MouseButton.LeftButton,
             Qt.MouseButton.LeftButton)
        send(plotter, QEvent.Type.MouseButtonRelease, where, Qt.MouseButton.LeftButton)
    assert picked.args == [("member", 2)]

"""The interactive 3D view itself, pyvistaqt's QtInteractor in Flexus's viewport, driven
with the mouse and keys in this process: the pointer marks what is under it, a drag turns
the model about Z and keeps Z up, a view turned or zoomed by hand stays so as the window
changes size, no key reaches VTK, and Qt's pixels become VTK's by the screen's device pixel
ratio, whatever it is. A result is drawn, and saved as a picture by a render window of its
own, after which the view still draws.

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
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from flexus.app import reports, templates, views, viz
from flexus.gui import palette
from flexus.gui.qt import gl
from flexus.gui.qt.viewport import InteractiveViewport, whole_pixels

from .pictures import pixels_of, rgb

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
    # Drawn once, so the view is surely fitted to the size VTK draws at (see
    # boot.try_the_view).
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


def orange(viewport):
    """How many pixels of the view are in the loads' orange, which marks what is under the
    pointer, as the view draws it now."""
    return pixels_of(palette.LOAD, rgb(viewport.plotter.grabFramebuffer()))


def test_the_pointer_marks_what_is_under_it(view, qtbot, monkeypatch):
    """The view is drawn again each time what is under the pointer changes, and only then,
    and says what it is then, for the readout."""
    viewport, project = view
    renders = []
    draw = viewport.plotter.render
    monkeypatch.setattr(viewport.plotter, "render", lambda: renders.append(1) or draw())
    plain = orange(viewport)
    on_member = at(viewport, middle(project, 2, 3))
    with qtbot.waitSignal(viewport.hovered) as hovered:
        send(viewport.plotter, QEvent.Type.MouseMove, on_member)
    assert hovered.args == [("member", 2)] and viewport.renderer.actors("hover")
    assert viz.readout(*hovered.args, project).startswith("Member 2: node 2 to 3, 6 m")
    assert len(renders) == 1 and orange(viewport) > plain + 200  # the beam, in orange
    with qtbot.assertNotEmitted(viewport.hovered, wait=100):
        send(viewport.plotter, QEvent.Type.MouseMove, on_member + QPointF(10, 0))  # the same
    assert len(renders) == 1
    with qtbot.waitSignal(viewport.hovered) as hovered:
        send(viewport.plotter, QEvent.Type.MouseMove,
             at(viewport, project.nodes[3]) + QPointF(2, 1))
    assert hovered.args == [("node", 3)] and len(renders) == 2
    with qtbot.waitSignal(viewport.hovered) as hovered:
        QApplication.sendEvent(viewport.plotter, QEvent(QEvent.Type.Leave))
    assert hovered.args == [None] and not viewport.renderer.actors("hover")
    assert len(renders) == 3 and orange(viewport) == plain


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


def test_a_drag_let_go_where_it_started_picks_nothing(view):
    viewport, project = view
    picked = []
    viewport.picked.connect(picked.append)
    start = at(viewport, middle(project, 2, 3))
    left = Qt.MouseButton.LeftButton
    send(viewport.plotter, QEvent.Type.MouseButtonPress, start, left, left)
    for step in (*range(1, 16), *range(14, -1, -1)):  # 120 px out and back
        send(viewport.plotter, QEvent.Type.MouseMove, start + QPointF(8 * step, 0), held=left)
    send(viewport.plotter, QEvent.Type.MouseButtonRelease, start, left)
    assert not picked


def turn(viewport):
    """Drag the view 72 pixels to the right with the left button."""
    left, start = Qt.MouseButton.LeftButton, QPointF(300, 250)
    send(viewport.plotter, QEvent.Type.MouseButtonPress, start, left, left)
    for step in range(1, 10):
        send(viewport.plotter, QEvent.Type.MouseMove, start + QPointF(8 * step, 0), held=left)
    send(viewport.plotter, QEvent.Type.MouseButtonRelease, start + QPointF(72, 0), left)


def zoom(viewport):
    """Turn the mouse wheel two notches over the view."""
    plotter, where = viewport.plotter, QPointF(300, 250)
    QApplication.sendEvent(plotter, QWheelEvent(
        where, plotter.mapToGlobal(where), QPoint(0, 0), QPoint(0, 240),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
        False))


def test_a_drag_says_how_large_the_model_is_drawn_when_it_ends(view, qtbot):
    """A right-drag dollies the camera (a wheel turn says so itself), so the zoom in the
    status bar follows it at the button's release."""
    viewport, _ = view
    seen = []
    viewport.zoomChanged.connect(seen.append)
    right, start = Qt.MouseButton.RightButton, QPointF(300, 250)
    send(viewport.plotter, QEvent.Type.MouseButtonPress, start, right, right)
    for step in range(1, 10):
        send(viewport.plotter, QEvent.Type.MouseMove, start + QPointF(0, 8 * step), held=right)
    assert not seen  # not while it is dragged
    send(viewport.plotter, QEvent.Type.MouseButtonRelease, start + QPointF(0, 72), right)
    qtbot.waitUntil(lambda: bool(seen), timeout=2000)
    assert seen[-1] == viewport.zoom_percent()


@pytest.mark.parametrize("moved_by", [None, turn, zoom], ids=["unmoved", "turned", "zoomed"])
def test_a_view_moved_by_hand_stays_as_it_is_as_the_window_changes_size(view, moved_by):
    """A view nobody has moved is fitted to the window again as it changes size, so the
    model stays in sight. One turned or zoomed by hand is left as it was."""
    viewport, _ = view
    if moved_by is not None:
        moved_by(viewport)
    camera = viewport.plotter.renderer.GetActiveCamera()
    viewport.plotter.grabFramebuffer()
    before = (camera.GetPosition(), camera.GetParallelScale())
    viewport.parentWidget().resize(260, 520)  # narrower: a fit would zoom out
    QApplication.processEvents()
    viewport.plotter.grabFramebuffer()
    kept = (np.allclose(camera.GetPosition(), before[0])
            and camera.GetParallelScale() == pytest.approx(before[1]))
    assert kept is (moved_by is not None)


def test_a_closed_view_takes_no_more_events(view):
    """A move over it would pick on a render window that is gone."""
    viewport, project = view
    on_member = at(viewport, middle(project, 2, 3))
    viewport.close()
    send(viewport.plotter, QEvent.Type.MouseMove, on_member)
    QApplication.processEvents()  # any error here, in Qt's callbacks, fails the test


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
    assert plotter.render_window.GetSize() == (whole_pixels(plotter.width() * ratio),
                                               whole_pixels(plotter.height() * ratio))
    if os.environ.get("QT_SCALE_FACTOR"):
        assert ratio >= float(os.environ["QT_SCALE_FACTOR"]) - 1e-9
    where = at(viewport, middle(project, 2, 3))
    with qtbot.waitSignal(viewport.picked) as picked:
        send(plotter, QEvent.Type.MouseButtonPress, where, Qt.MouseButton.LeftButton,
             Qt.MouseButton.LeftButton)
        send(plotter, QEvent.Type.MouseButtonRelease, where, Qt.MouseButton.LeftButton)
    assert picked.args == [("member", 2)]


def test_the_view_is_drawn_to_its_edges_at_any_size_and_scaling(view):
    """At 125 %, 834 px are 1042.5 of the screen's, which Qt rounds to 1043 and pyvistaqt rounded
    to 1042: the last column was left black."""
    import pyvistaqt.rwi

    assert [pyvistaqt.rwi.round(size) for size in (1042.4, 1042.5, 1043.5)] == [1042, 1043, 1044]
    viewport, _project = view
    holder, plotter = viewport.parentWidget(), viewport.plotter
    for step in range(4):  # one of any four has the half that was rounded down, at 125 and 150 %
        holder.resize(700 + step, 500 + step)
        QApplication.processEvents()
        picture = plotter.grabFramebuffer()
        assert plotter.render_window.GetSize() == (picture.width(), picture.height())
        drawn = rgb(picture)
        for edge in (drawn[:, -1], drawn[:, 0], drawn[-1], drawn[0]):
            assert edge.min() > 100, (picture.width(), picture.height())  # the background's


def test_a_result_is_drawn_and_saved_as_a_picture_and_the_view_draws_on(view, tmp_path):
    """The picture is drawn again by a render window of its own, off screen, with OpenGL of
    its own: the view's must be the one drawn with again afterwards."""
    viewport, project = view
    results = reports.analyze(project)
    geometry = viz.result_geometry(results.mesh, planar=True)
    shape = views.sequence(results, geometry, views.DEFLECTED)
    viewport.show_result(viz.model_scene(project), shape, 80.0, "Front")
    shown = rgb(viewport.plotter.grabFramebuffer())
    width = shown.shape[1]
    for ink in (palette.AXIS, palette.RAMP[-1]):  # where the members stood, and the sag
        assert pixels_of(ink, shown[:, :int(0.84 * width)], tolerance=30) > 20, ink
    path = tmp_path / "shape.png"
    viewport.save_image(path)
    saved = QImage(str(path))
    assert (saved.width(), saved.height()) == viewport.plotter.render_window.GetSize()
    assert pixels_of(palette.RAMP[-1], rgb(saved), tolerance=30) > 20
    viewport.set_scale(300.0)  # drawn by the view's own OpenGL again
    again = rgb(viewport.plotter.grabFramebuffer())
    assert pixels_of(palette.RAMP[-1], again[:, :int(0.84 * width)], tolerance=30) > 20
    assert (np.abs(again.astype(int) - shown.astype(int)).sum(axis=-1) > 60).sum() > 200

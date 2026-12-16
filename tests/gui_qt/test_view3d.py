"""The 3D view tab in the window: when the 3D view is made, what it is asked to draw, its
buttons, keys and clicks, and what the window does when the view can't start or draw.

Most of these use a NullViewport, which records what it is asked. Those that look at the
picture use the picture view, which VTK draws off screen, as the app does under Qt's
offscreen platform.
"""

import logging

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtWidgets import QWidget

from flexus.app import templates
from flexus.gui import palette
from flexus.gui.qt import viewport, views
from flexus.gui.qt.viewport import ImageViewport, NoViewport
from flexus.gui.qt.window import MainWindow
from flexus.io import native_json

from .null_viewport import NullViewport
from .pictures import pixels_of


def drawn(window):
    """What the view was last asked to draw: (scene, view, labels)."""
    return [call[1:] for call in window.view.viewport.calls if call[0] == "show_model"][-1]


class Paints(QObject):
    """Notes in ``events`` each time the widget it watches paints."""

    def __init__(self, events):
        super().__init__()
        self.events = events

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.Paint:
            self.events.append("painted")
        return False


def test_the_3d_view_is_made_once_the_window_says_it_is_loading(qtbot):
    """Making it loads VTK and PyVista, which takes seconds, so the window first shows,
    saying that the view is loading. A window that never shows never makes one."""
    events = []

    def viewports(parent):
        events.append("made")
        return NullViewport(parent)

    window = MainWindow(viewports)
    qtbot.addWidget(window)
    paints = Paints(events)
    window.view.message.installEventFilter(paints)
    qtbot.wait(10)
    assert not events and window.view.message.text() == views.LOADING
    window.show()
    qtbot.waitUntil(lambda: window.view.viewport is not None)
    assert events[0] == "painted" and events.count("made") == 1


def test_a_new_project_shows_the_hint_to_add_nodes(window):
    scene, view, labels = drawn(window)
    assert not scene.node_ids
    assert window.view.pages.currentWidget() is window.view.message
    assert window.view.message.text() == views.EMPTY


def test_a_planar_frame_opens_from_the_front_and_a_3d_one_in_3d(window):
    window.load(templates.portal_frame())
    scene, view, labels = drawn(window)
    assert scene.node_ids == [1, 2, 3, 4] and view == "Front" and labels
    assert window.view.pages.currentWidget() is window.view.viewport.widget
    window.load(templates.space_frame())
    assert drawn(window)[1] == "3D"


def test_the_view_buttons_and_labels_box_reach_the_view(window):
    window.load(templates.portal_frame())
    bar, calls = window.view.bar, window.view.viewport.calls
    assert bar.isEnabled() and bar.labels.isChecked()
    bar.view_actions["Top"].trigger()
    assert calls[-1] == ("set_view", "Top") and window.view.view == "Top"
    bar.labels.click()
    assert calls[-1] == ("set_labels", False)
    window.view.viewport.viewChanged.emit("Side")  # as the key 4 does
    assert window.view.view == "Side"


def test_a_click_selects_what_it_picked_and_a_click_off_the_model_clears_it(window, qtbot):
    window.load(templates.portal_frame())
    viewport = window.view.viewport
    with qtbot.waitSignal(window.view.picked) as clicked:
        viewport.picked.emit(("member", 2))
    assert clicked.args == [("member", 2)]
    assert viewport.calls[-1] == ("highlight", "member", 2)
    assert window.view.selection == ("member", 2)
    viewport.picked.emit(None)
    assert viewport.calls[-1] == ("highlight", None, None) and window.view.selection is None


def test_another_project_starts_with_nothing_selected(window):
    window.load(templates.portal_frame())
    window.view.highlight("node", 2)
    window.load(templates.space_frame())
    assert window.view.selection is None
    assert window.view.viewport.calls[-1][0] == "show_model"  # and no highlight after it


class BrokenViewport(NullViewport):
    def show_model(self, scene, view=None, labels=None):
        raise RuntimeError("the graphics card said no")


def test_a_drawing_error_says_why_in_place_of_the_view(open_window, caplog):
    window = open_window(BrokenViewport)
    window.load(templates.portal_frame())
    assert window.view.pages.currentWidget() is window.view.message
    assert window.view.message.text() == ("This view couldn't be drawn:\n"
                                          "the graphics card said no")
    assert "RuntimeError: the graphics card said no" in caplog.text  # the traceback, logged
    window.status("Still here")  # the window carries on
    assert window.message.text() == "Still here"


def test_a_3d_view_that_cant_start_leaves_the_rest_of_the_window_working(qtbot, caplog):
    def viewports(parent):
        raise ImportError("DLL load failed while importing vtkRenderingOpenGL2")

    window = MainWindow(viewports)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.view.failure is not None)
    assert window.view.message.text() == ("The 3D view couldn't start: DLL load failed while "
                                          "importing vtkRenderingOpenGL2")
    assert not window.view.bar.isEnabled() and window.view.viewport is None
    assert [record.levelno for record in caplog.records
            if record.getMessage() == "The 3D view couldn't start"] == [logging.ERROR]
    window.load(templates.portal_frame())  # nothing to draw it in, and no harm done
    assert window.view.message.text().startswith("The 3D view couldn't start")


@pytest.mark.parametrize("asked", ["image", "none", "sideways"])
def test_the_window_makes_the_3d_view_flexus_viewport_asks_for(qtbot, monkeypatch, asked):
    """Under Qt's offscreen platform tests/conftest.py asks for pictures."""
    monkeypatch.setenv("FLEXUS_VIEWPORT", asked)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.view.viewport is not None or window.view.failure is not None)
    tab = window.view
    if asked == "image":
        assert isinstance(tab.viewport, ImageViewport)
    elif asked == "none":
        assert isinstance(tab.viewport, NoViewport) and not tab.bar.isEnabled()
        window.load(templates.portal_frame())
        assert tab.pages.currentWidget() is tab.viewport
        assert "FLEXUS_VIEWPORT turns it off" in tab.viewport.text()
    else:
        assert "FLEXUS_VIEWPORT is 'sideways'" in tab.message.text()


@pytest.mark.parametrize("qt_problem, vtk_problem, kind", [
    ("the display offers OpenGL 1.1, and the 3D view needs 3.2", None, "image"),
    ("Qt's offscreen platform offers no OpenGL",
     "VTK can't make an OpenGL 3.2 context off screen", "none")])
def test_without_opengl_from_qt_the_view_is_a_picture_or_says_why(qtbot, monkeypatch,
                                                                  qt_problem, vtk_problem,
                                                                  kind):
    """With FLEXUS_VIEWPORT not set, what the display can do chooses: the interactive view
    where Qt has OpenGL 3.2, else a picture where VTK can draw one, else neither."""
    monkeypatch.delenv("FLEXUS_VIEWPORT")
    monkeypatch.setattr(viewport.gl, "qt_problem", lambda: qt_problem)
    monkeypatch.setattr(viewport.gl, "vtk_problem", lambda: vtk_problem)
    holder = QWidget()
    qtbot.addWidget(holder)
    made = viewport.make_viewport(holder)
    assert made.kind == kind
    if kind == "none":
        assert made.reason == f"{qt_problem}, and {vtk_problem}"
    made.close()


def test_opening_a_file_shows_it_and_one_that_cant_be_read_says_why(window, tmp_path,
                                                                     modal_boxes):
    path = tmp_path / "frame.json"
    native_json.save(templates.portal_frame(), path)
    assert window.open(path)
    assert drawn(window)[0].node_ids == [1, 2, 3, 4]
    assert window.message.text() == f"Opened {path}" and window.session.path == path
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    modal_boxes.answers.append(None)
    assert not window.open(tmp_path / "broken.json")
    [(kind, title, _)] = modal_boxes.shown
    assert (kind, title) == ("critical", "Couldn't open the project")
    assert window.session.path == path  # the project shown stays


def test_closing_the_window_lets_the_3d_view_go(window):
    viewport = window.view.viewport
    window.close()
    assert viewport.closed and window.view.viewport is None


# ---- the picture view ---------------------------------------------------------------------

def picture_of(window):
    """The 3D view's picture, as an array of rows of red, green and blue."""
    viewport = window.view.viewport
    viewport.plotter.render()
    return viewport.plotter.screenshot(return_img=True)


def where(window, point):
    """Where ``point``, in the project's coordinates, is on the picture view's widget, in
    Qt's pixels from its top left: worked out from the sizes of the widget and of the
    picture, not from the device pixel ratio that the view goes by."""
    viewport = window.view.viewport
    xy, _ = viewport.renderer.to_display(np.asarray(point, dtype=float)[None])
    x, y = xy[0]
    width, height = viewport.plotter.window_size
    return QPoint(round(x * viewport.width() / width),
                  round(viewport.height() - 1 - y * viewport.height() / height))


def test_the_picture_view_draws_the_model_and_a_click_picks_what_is_there(picture_window,
                                                                         qtbot):
    window = picture_window
    project = templates.portal_frame()
    window.load(project)
    viewport = window.view.viewport
    assert pixels_of(palette.MEMBER, picture_of(window)) > 500
    nodes = {nid: np.asarray(project.nodes[nid]) for nid in project.nodes}
    for aim, hit in (((nodes[2] + nodes[3]) / 2, ("member", 2)), (nodes[2], ("node", 2))):
        with qtbot.waitSignal(window.view.picked) as clicked:
            qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=where(window, aim))
        assert clicked.args == [hit] and window.view.selection == hit
    with qtbot.waitSignal(window.view.picked) as clicked:
        qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))  # a corner
    assert clicked.args == [None] and window.view.selection is None


def test_the_empty_project_hint_and_highlights_in_the_picture(picture_window):
    """The Tk app's test_empty_project_and_highlights, in the new window: the hint for an
    empty project, then a node and members of the portal frame highlighted, as the tables
    will highlight them, and a member that isn't there passed over."""
    window = picture_window
    assert window.view.message.text() == views.EMPTY
    window.load(templates.portal_frame())
    plain = pixels_of(palette.INK, picture_of(window))
    window.view.highlight("node", 2)
    node = pixels_of(palette.INK, picture_of(window)) - plain
    window.view.highlight("members", (1, 3))
    members = pixels_of(palette.INK, picture_of(window)) - plain
    assert 50 < node < members
    window.view.highlight("member", 99)
    assert pixels_of(palette.INK, picture_of(window)) == plain


def test_keys_1_to_4_choose_a_view_and_f_fits_it_again(picture_window, qtbot):
    window = picture_window
    window.load(templates.portal_frame())
    viewport = window.view.viewport
    camera = viewport.plotter.renderer.GetActiveCamera()
    with qtbot.waitSignal(viewport.viewChanged) as changed:
        qtbot.keyClick(viewport, Qt.Key.Key_3)
    assert changed.args == ["Top"] and window.view.view == "Top"
    assert np.allclose(camera.GetViewUp(), (0, 1, 0))
    fitted = camera.GetParallelScale()
    camera.SetParallelScale(3 * fitted)
    qtbot.keyClick(viewport, Qt.Key.Key_F)
    assert camera.GetParallelScale() == pytest.approx(fitted) and window.view.view == "Top"

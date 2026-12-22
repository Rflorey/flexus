"""The 3D view tab in the window: when the 3D view is made, what it is asked to draw, its
buttons, keys and clicks, what the window does when the view can't start or draw, and the
view in the window's look: its colours, and its corners, rounded as its card's.

Most of these use a NullViewport, which records what it is asked. Those that look at the
picture use the picture view, which VTK draws off screen, as the app does under Qt's
offscreen platform.
"""

import logging

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from flexus.app import templates, viz
from flexus.gui import palette, themes
from flexus.gui.qt import viewport, views
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.boot import SMOKE_SIZE
from flexus.gui.qt.look import Look
from flexus.gui.qt.viewport import ImageViewport, NoViewport
from flexus.gui.qt.window import MainWindow
from flexus.io import native_json

from .edits import edit

from .null_viewport import NullViewport
from .pictures import colour_mask, pixels_of, rgb, view_colours


def drawn(window):
    """What the view was last asked to draw: (scene, view, labels)."""
    return [call[1:] for call in window.view.viewport.calls if call[0] == "show_model"][-1]


def nodes_in_a_row(count):
    """A project of ``count`` nodes along X, and nothing else."""
    project = templates.blank()
    project.add_nodes((i, (float(i), 0.0, 0.0)) for i in range(1, count + 1))
    return project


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

    window = MainWindow(viewports=viewports)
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
    window.session.load(templates.portal_frame())
    scene, view, labels = drawn(window)
    assert scene.node_ids == [1, 2, 3, 4] and view == "Front" and labels
    assert window.view.pages.currentWidget() is window.view.viewport.widget
    window.session.load(templates.space_frame())
    assert drawn(window)[1] == "3D"


@pytest.mark.parametrize("count, labelled", [(viz.LABEL_LIMIT, True),
                                             (viz.LABEL_LIMIT + 1, False)])
def test_a_project_is_labelled_while_it_has_150_nodes_and_members_at_most(window, count,
                                                                          labelled):
    window.session.load(nodes_in_a_row(count))
    assert drawn(window)[2] is labelled and window.view.bar.labels.isChecked() is labelled


def test_the_view_buttons_and_labels_box_reach_the_view(window):
    window.session.load(templates.portal_frame())
    bar, calls = window.view.bar, window.view.viewport.calls
    assert bar.isEnabled() and window.view.presets.isEnabled() and bar.labels.isChecked()
    window.view.presets.view_actions["Top"].trigger()
    assert calls[-1] == ("set_view", "Top") and window.view.view == "Top"
    bar.labels.click()
    assert calls[-1] == ("set_labels", False)
    window.view.viewport.viewChanged.emit("Side")  # as the key 4 does
    assert window.view.view == "Side"


def test_a_click_selects_what_it_picked_and_a_click_off_the_model_clears_it(window, qtbot):
    window.session.load(templates.portal_frame())
    viewport = window.view.viewport
    with qtbot.waitSignal(window.view.picked) as clicked:
        viewport.picked.emit(("member", 2))
    assert clicked.args == [("member", 2)]
    assert viewport.calls[-1] == ("highlight", "member", 2)
    assert window.view.selection == ("member", 2)
    viewport.picked.emit(None)
    assert viewport.calls[-1] == ("highlight", None, None) and window.view.selection is None


def test_another_project_starts_with_nothing_selected(window):
    window.session.load(templates.portal_frame())
    window.view.highlight("node", 2)
    window.session.load(templates.space_frame())
    assert window.view.selection is None
    assert window.view.viewport.calls[-1][0] == "show_model"  # and no highlight after it


def test_a_project_drawn_again_after_a_change_keeps_the_view_labels_and_selection(window):
    """As the Tk app's view after an edit. Opened again, it starts afresh."""
    project = templates.portal_frame()
    window.session.load(project)
    tab = window.view
    tab.set_view("Top")
    tab.bar.labels.click()  # no labels
    tab.highlight("member", 2)
    project.update_node(3, 3, (6.0, 0.0, 5.0))  # an edit
    tab.refresh(project)
    scene, view, labels = drawn(window)
    assert scene.nodes[2][2] == 5.0
    assert view is None and labels is False  # from where the view looks now
    assert tab.viewport.calls[-1] == ("highlight", "member", 2)
    assert tab.view == "Top" and not tab.bar.labels.isChecked()
    tab.show_project(project)
    assert tab.selection is None and drawn(window)[1:] == ("Front", True)


def test_an_edit_in_the_window_keeps_the_view_labels_and_selection(window):
    """The window draws its project again after an edit, here one more mode in the toolbar,
    as the person left the view, and afresh once another project is loaded. The selection
    kept is the window's (U3), picked here as a click in the view picks it."""
    window.session.load(templates.portal_frame())
    tab = window.view
    tab.set_view("Top")
    tab.bar.labels.click()  # no labels
    tab.viewport.picked.emit(("member", 2))
    edit(window)  # an edit, as the box's up arrow makes it
    assert window.session.dirty and tab.project is window.session.project  # the edit's copy
    scene, view, labels = drawn(window)
    assert scene.node_ids == [1, 2, 3, 4] and view is None and labels is False
    assert tab.viewport.calls[-1] == ("highlight", "member", 2)
    window.session.load(templates.portal_frame())
    assert tab.selection is None and drawn(window)[1:] == ("Front", True)


def test_a_view_turned_by_hand_stays_turned_when_the_project_is_drawn_again(picture_window):
    window = picture_window
    project = templates.space_frame()
    window.session.load(project)
    camera = window.view.viewport.plotter.renderer.GetActiveCamera()
    camera.Azimuth(40)
    window.view.viewport.renderer.camera_moved()  # as a drag in the interactive view says
    turned = (camera.GetPosition(), camera.GetParallelScale())
    window.view.refresh(project)
    assert (camera.GetPosition(), camera.GetParallelScale()) == turned
    window.view.show_project(project)  # opened again: from the 3D view
    assert not np.allclose(camera.GetPosition(), turned[0])


class BrokenViewport(NullViewport):
    def show_model(self, scene, view=None, labels=None):
        raise RuntimeError("the graphics card said no")


def test_a_drawing_error_says_why_in_place_of_the_view(open_window, caplog):
    window = open_window(BrokenViewport)
    window.session.load(templates.portal_frame())
    assert window.view.pages.currentWidget() is window.view.message
    assert window.view.message.text() == ("This view couldn't be drawn:\n"
                                          "the graphics card said no")
    assert "RuntimeError: the graphics card said no" in caplog.text  # the traceback, logged
    window.status("Still here")  # the window carries on
    assert window.message.text() == "Still here"


class FailsOnce(NullViewport):
    """Draws nothing, as NullViewport, but fails to draw the first model with nodes."""

    failed = False

    def show_model(self, scene, view=None, labels=None):
        if scene.node_ids and not self.failed:
            self.failed = True
            raise RuntimeError("the graphics card said no, once")
        super().show_model(scene, view, labels)


@pytest.mark.parametrize("change", ["a view", "the labels", "a selection"])
def test_after_a_drawing_error_the_next_change_draws_the_view_again(open_window, change):
    """The Tk app tries again at each change too."""
    window = open_window(FailsOnce)
    window.session.load(templates.portal_frame())
    tab = window.view
    assert tab.pages.currentWidget() is tab.message
    if change == "a view":
        tab.presets.view_actions["Top"].trigger()
    elif change == "the labels":
        tab.bar.labels.click()
    else:
        tab.highlight("member", 2)
    assert tab.pages.currentWidget() is tab.viewport.widget
    scene, view, labels = drawn(window)
    assert scene.node_ids == [1, 2, 3, 4]
    assert (view, labels) == {"a view": ("Top", True), "the labels": (None, False),
                              "a selection": (None, True)}[change]
    if change == "a selection":
        assert tab.viewport.calls[-1] == ("highlight", "member", 2)


def test_a_3d_view_that_cant_start_leaves_the_rest_of_the_window_working(qtbot, caplog):
    def viewports(parent):
        raise ImportError("DLL load failed while importing vtkRenderingOpenGL2")

    window = MainWindow(viewports=viewports)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.view.failure is not None)
    assert window.view.message.text() == ("The 3D view couldn't start: DLL load failed while "
                                          "importing vtkRenderingOpenGL2")
    assert window.view.viewport is None
    assert not window.view.bar.isEnabled() and not window.view.presets.isEnabled()
    assert [record.levelno for record in caplog.records
            if record.getMessage() == "The 3D view couldn't start"] == [logging.ERROR]
    window.session.load(templates.portal_frame())  # nothing to draw it in, and no harm done
    assert window.view.message.text().startswith("The 3D view couldn't start")


def test_a_view_that_cant_draw_from_the_start_says_why_and_shows_once_it_can(open_window):
    """The picture view, made where it can't draw at first, as where the graphics card gives
    no OpenGL context: the tab says why in place of the view, as for any drawing that
    fails, with its bars working, and a new look is taken all the same. Once a drawing
    works, the view shows, in that look's colours."""
    failing = [True]

    class Picture(ImageViewport):
        def _render(self):
            if failing[0]:
                raise RuntimeError("no OpenGL context")
            super()._render()

    window = open_window(Picture)
    tab = window.view
    assert tab.pages.currentWidget() is tab.message
    assert tab.message.text() == "This view couldn't be drawn:\nno OpenGL context"
    assert tab.bar.isEnabled() and tab.presets.isEnabled()
    icon = window.windowIcon().pixmap(32, 32).toImage()
    window.look_actions["graphite"].trigger()
    assert window.windowIcon().pixmap(32, 32).toImage() != icon  # the look taken in full
    failing[0] = False
    window.session.load(templates.portal_frame())
    assert tab.pages.currentWidget() is tab.viewport.widget
    graphite = view_colours("graphite")
    assert colour_mask(graphite["top"], rgb(tab.viewport.image)[:1], tolerance=6).all()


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
        assert isinstance(tab.viewport, NoViewport)
        assert not tab.bar.isEnabled() and not tab.presets.isEnabled()
        window.session.load(templates.portal_frame())
        assert tab.pages.currentWidget() is tab.viewport
        assert "FLEXUS_VIEWPORT turns it off" in tab.viewport.text()
    else:
        assert "FLEXUS_VIEWPORT is 'sideways'" in tab.message.text()


@pytest.mark.parametrize("name", themes.NAMES)
def test_where_there_is_no_3d_view_it_says_why_in_the_looks_muted_colour(open_window,
                                                                         monkeypatch, name):
    """As the window's other messages: the Tk app's grey would be hard to read on the dark
    looks' cards."""
    monkeypatch.setenv("FLEXUS_VIEWPORT", "none")
    window = open_window(None)  # the window's own choice, which FLEXUS_VIEWPORT makes
    window.look_actions[name].trigger()
    label = window.view.viewport
    assert isinstance(label, NoViewport) and window.view.pages.currentWidget() is label
    shown = rgb(window.grab(QRect(label.mapTo(window, QPoint(0, 0)), label.size())).toImage())
    # The middles of the letters' strokes, as nothing else there is near the colour: none
    # of the Tk grey's blends with the card comes within 12 of a look's muted. Windows inks
    # over 100 such pixels, Linux's lighter antialiasing 50 to 70.
    assert pixels_of(view_colours(name)["muted"], shown, tolerance=12) > 30


@pytest.mark.parametrize("qt_problem, vtk_problem, kind", [
    ("the display offers OpenGL 1.1, and the 3D view needs 3.2", None, "image"),
    ("Qt's offscreen platform offers no OpenGL",
     "VTK can't make an OpenGL 3.2 context off screen", "none")])
def test_without_opengl_from_qt_the_view_is_a_picture_or_says_why(qtbot, monkeypatch,
                                                                  qt_problem, vtk_problem,
                                                                  kind):
    """With FLEXUS_VIEWPORT not set, what the display can do chooses: the interactive view
    where Qt has OpenGL 3.2, else a picture where VTK can draw one, else neither."""
    monkeypatch.delenv("FLEXUS_VIEWPORT", raising=False)
    monkeypatch.setattr(viewport.gl, "qt_problem", lambda: qt_problem)
    monkeypatch.setattr(viewport.gl, "vtk_problem", lambda: vtk_problem)
    holder = QWidget()
    qtbot.addWidget(holder)
    made = viewport.make_viewport(holder)
    assert made.kind == kind
    if kind == "none":
        assert made.reason == f"{qt_problem}, and {vtk_problem}"
    made.close()


def test_a_picture_asked_for_is_still_made_only_where_vtk_can_draw_one(qtbot, monkeypatch):
    """FLEXUS_VIEWPORT=image asks for the picture view whatever Qt's OpenGL, but a picture
    that VTK can't draw would crash the app, so a NoViewport says why instead."""
    monkeypatch.setenv("FLEXUS_VIEWPORT", "image")
    monkeypatch.setattr(viewport.gl, "qt_problem", lambda: pytest.fail("Qt was asked"))
    monkeypatch.setattr(viewport.gl, "vtk_problem",
                        lambda: "VTK crashed when it tried to draw off screen")
    holder = QWidget()
    qtbot.addWidget(holder)
    made = viewport.make_viewport(holder)
    assert made.kind == "none"
    assert made.reason == ("FLEXUS_VIEWPORT asks for a picture, and VTK crashed when it "
                           "tried to draw off screen")


@pytest.mark.parametrize("asked", [None, "image"])
def test_a_picture_view_whose_first_picture_fails_gives_way_to_a_message(qtbot, monkeypatch,
                                                                        caplog, asked):
    """Where VTK drew its test picture, but the picture view's own first picture, of nothing
    yet, fails in a way Python sees, a NoViewport says why, rather than each drawing after
    it failing too, and the picture view lets go of its OpenGL."""
    if asked is None:
        monkeypatch.delenv("FLEXUS_VIEWPORT", raising=False)
    else:
        monkeypatch.setenv("FLEXUS_VIEWPORT", asked)
    monkeypatch.setattr(viewport.gl, "qt_problem",
                        lambda: "Qt's offscreen platform offers no OpenGL")
    monkeypatch.setattr(viewport.gl, "vtk_problem", lambda: None)
    made_views = []
    real_init = ImageViewport.__init__

    def init(self, parent=None):
        real_init(self, parent)
        made_views.append(self)

    def fails(self):
        raise RuntimeError("no pixels came back")

    monkeypatch.setattr(ImageViewport, "__init__", init)
    monkeypatch.setattr(ImageViewport, "_render", fails)
    holder = QWidget()
    qtbot.addWidget(holder)
    made = viewport.make_viewport(holder)
    why = {None: "Qt's offscreen platform offers no OpenGL",
           "image": "FLEXUS_VIEWPORT asks for a picture"}[asked]
    assert made.kind == "none"
    assert made.reason == f"{why}, and VTK couldn't draw a picture: no pixels came back"
    [picture] = made_views
    assert picture.plotter.render_window is None  # closed, its OpenGL let go
    assert "RuntimeError: no pixels came back" in caplog.text  # the traceback, logged


@pytest.mark.parametrize("asked", [None, "interactive"])
def test_where_qt_has_opengl_or_where_asked_the_view_is_the_interactive_one(monkeypatch,
                                                                            asked):
    """The app's own choice on a display with OpenGL 3.2, and FLEXUS_VIEWPORT's. The
    interactive view can't be made under the offscreen platform, so a stand-in is."""
    made = []
    monkeypatch.setattr(viewport, "InteractiveViewport", lambda parent: made.append(parent))
    monkeypatch.setattr(viewport.gl, "qt_problem", lambda: None)
    monkeypatch.setattr(viewport.gl, "vtk_problem", lambda: pytest.fail("VTK was asked"))
    if asked is None:
        monkeypatch.delenv("FLEXUS_VIEWPORT", raising=False)
    else:
        monkeypatch.setenv("FLEXUS_VIEWPORT", asked)
    viewport.make_viewport("the tab")
    assert made == ["the tab"]


@pytest.mark.parametrize("made", ["the view", None])
def test_making_the_view_leaves_no_opengl_context_current(monkeypatch, made):
    """Whatever make_viewport makes, or if making it fails, it leaves no OpenGL context
    current, so that Qt makes its own current again before it next draws the window."""
    forgotten = []
    monkeypatch.setattr(viewport.gl, "forget_current_context", lambda: forgotten.append(1))
    monkeypatch.setattr(viewport.gl, "qt_problem", lambda: None)

    def interactive(parent):
        if made is None:
            raise RuntimeError("no 3D view")
        return made

    monkeypatch.setattr(viewport, "InteractiveViewport", interactive)
    monkeypatch.delenv("FLEXUS_VIEWPORT", raising=False)
    if made is None:
        with pytest.raises(RuntimeError, match="no 3D view"):
            viewport.make_viewport("the tab")
    else:
        assert viewport.make_viewport("the tab") == made
    assert forgotten == [1]


def test_forgetting_the_current_context_tells_qt_and_needs_none_to_be_current(monkeypatch):
    """It has Qt's current context done with, through Qt, so that Qt knows; and with none
    current, it does nothing."""
    current, done = [], []

    class Context:
        def doneCurrent(self):  # noqa: N802 (Qt's name)
            done.append(self)

    class Contexts:
        @staticmethod
        def currentContext():  # noqa: N802
            return current[0] if current else None

    monkeypatch.setattr(viewport.gl, "QOpenGLContext", Contexts)
    viewport.gl.forget_current_context()
    assert done == []
    current.append(Context())
    viewport.gl.forget_current_context()
    assert done == current


def test_opening_a_file_shows_it_and_one_that_cant_be_read_says_why(window, tmp_path,
                                                                     dialogs):
    path = tmp_path / "frame.json"
    native_json.save(templates.portal_frame(), path)
    assert window.open(path)
    assert drawn(window)[0].node_ids == [1, 2, 3, 4]
    assert window.message.text() == f"Opened {path}" and window.session.path == path
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    assert not window.open(tmp_path / "broken.json")
    [(kind, title, _)] = dialogs.asked
    assert (kind, title) == ("error", "Couldn't open the project")
    assert window.session.path == path  # the project shown stays


def test_closing_the_window_lets_the_3d_view_go(window):
    viewport = window.view.viewport
    window.close()
    assert viewport.closed and window.view.viewport is None


def test_a_close_that_is_called_off_keeps_the_3d_view(window, dialogs):
    """As when the question about unsaved changes is cancelled: the window and its 3D view
    stay as they were."""
    window.session.mark_changed()
    dialogs.answers.append(("ask_save", "cancel"))
    viewport = window.view.viewport
    assert not window.close()
    assert window.isVisible() and window.view.viewport is viewport and not viewport.closed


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
    window.session.load(project)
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
    window.session.load(templates.portal_frame())
    plain = pixels_of(palette.INK, picture_of(window))
    window.view.highlight("node", 2)
    node = pixels_of(palette.INK, picture_of(window)) - plain
    window.view.highlight("members", (1, 3))
    members = pixels_of(palette.INK, picture_of(window)) - plain
    assert 50 < node < members
    window.view.highlight("member", 99)
    assert pixels_of(palette.INK, picture_of(window)) == plain


def looking_from(camera):
    """The way to the eye from what the camera looks at, as a unit vector."""
    eye = np.subtract(camera.GetPosition(), camera.GetFocalPoint())
    return eye / np.linalg.norm(eye)


def test_keys_1_to_4_choose_a_view_and_f_fits_the_model_again_from_the_same_direction(
        picture_window, qtbot):
    window = picture_window
    window.session.load(templates.portal_frame())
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
    qtbot.keyClick(viewport, Qt.Key.Key_1)
    camera.Azimuth(35)  # turned and zoomed out by hand
    camera.SetParallelScale(3 * camera.GetParallelScale())
    eye, zoomed = looking_from(camera), camera.GetParallelScale()
    qtbot.keyClick(viewport, Qt.Key.Key_F)
    assert np.allclose(looking_from(camera), eye) and camera.GetParallelScale() < zoomed / 2


def test_keys_with_ctrl_or_alt_choose_no_view(picture_window, qtbot):
    """They are left for the menus' shortcuts."""
    window = picture_window
    window.session.load(templates.portal_frame())
    viewport = window.view.viewport
    with qtbot.assertNotEmitted(viewport.viewChanged):
        for modifier in (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier):
            qtbot.keyClick(viewport, Qt.Key.Key_3, modifier)
    assert window.view.view == "Front"


def test_a_press_that_moves_off_is_a_drag_even_let_go_where_it_started(picture_window, qtbot):
    window = picture_window
    project = templates.portal_frame()
    window.session.load(project)
    viewport = window.view.viewport
    start = QPointF(where(window, (np.asarray(project.nodes[2]) + project.nodes[3]) / 2))
    left = Qt.MouseButton.LeftButton

    def send(kind, at, button, held):
        QApplication.sendEvent(viewport, QMouseEvent(kind, at, viewport.mapToGlobal(at),
                                                     button, held,
                                                     Qt.KeyboardModifier.NoModifier))

    with qtbot.assertNotEmitted(viewport.picked):
        send(QEvent.Type.MouseButtonPress, start, left, left)
        for step in (*range(1, 11), *range(9, -1, -1)):  # 40 px out and back
            send(QEvent.Type.MouseMove, start + QPointF(4 * step, 0), Qt.MouseButton.NoButton,
                 left)
        send(QEvent.Type.MouseButtonRelease, start, left, Qt.MouseButton.NoButton)
    with qtbot.waitSignal(viewport.picked) as clicked:  # but a click there picks
        qtbot.mouseClick(viewport, left, pos=start.toPoint())
    assert clicked.args == [("member", 2)]


# ---- the look -----------------------------------------------------------------------------

def picture_window_in(open_window, settings, name):
    """The main window with the picture view, at the mockups' size, opened in the look
    ``name``, as at a start after it was chosen: the window has its look before the 3D view
    is made, as when Windows is dark at the first start."""
    Appearance(settings).choose(name)
    window = open_window(ImageViewport)
    window.setMinimumSize(0, 0)
    window.resize(*SMOKE_SIZE)
    window.reset_layout()
    return window


def in_colours(picture, colours, name=""):
    """Check that ``picture``, of the portal frame with its beam selected, is drawn in
    ``colours`` (pictures.view_colours): its background, shaded from the top down where the
    look shades it, and the selection in its ink, a line 5 px wide, as the nodes and labels
    are in it too. The axes' corner, bottom left, is left out of the background."""
    width = picture.shape[1]
    assert colour_mask(colours["top"] or colours["background"], picture[:1],
                       tolerance=6).all(), name
    assert colour_mask(colours["background"], picture[-1:, width // 8:], tolerance=6).all(), name
    assert pixels_of(colours["ink"], picture, tolerance=40) > 1000, name


def test_the_3d_view_starts_in_the_looks_colours(open_window, settings):
    """Graphite's, whose ink is near the Tk app's white background, and whose background is
    near the Tk app's ink: not the Tk app's colours, which a new renderer starts with."""
    window = picture_window_in(open_window, settings, "graphite")
    window.session.load(templates.portal_frame())
    window.view.highlight("member", 2)
    in_colours(rgb(window.view.viewport.image), view_colours("graphite"))


def test_a_new_look_draws_the_3d_view_again_in_its_colours(picture_window):
    """From Daylight, which the window opens in here, to Graphite, then to Drafting, which
    has no shade: the background, and what is drawn in the ink, drawn again in the new
    one."""
    window = picture_window
    window.session.load(templates.portal_frame())
    window.view.highlight("member", 2)
    for name in ("graphite", "drafting"):
        window.look_actions[name].trigger()
        in_colours(rgb(window.view.viewport.image), view_colours(name), name)


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_3d_view_is_given_every_colour_of_the_look(window, name):
    """All five, as the look's tokens have them, two of which no picture here can check:
    the colour bar's numbers in the muted colour, not the text's, as they are too thin for
    any pixel of theirs to reach it, and the panels' colour, which the members' labels
    stand on."""
    window.look_actions[name].trigger()
    assert window.view.viewport.colors == view_colours(name)


def corners_drawn(window, radius, size=16):
    """The ``size`` px squares at the bottom corners of the 3D view's tab, which are its
    card's inside the border, side by side: as the window draws them with the view shown
    ("shown") and with the message shown instead, which the card shows through ("card");
    the view's own picture of them ("view"); and which pixels have their middles outside
    the corners' curves of ``radius`` px ("outside")."""
    tab, view = window.view, window.view.viewport.widget
    tab.pages.setCurrentWidget(tab.message)
    card = rgb(window.grab().toImage())
    tab.pages.setCurrentWidget(view)
    shown, picture = rgb(window.grab().toImage()), rgb(window.view.viewport.image)
    corner, at = tab.mapTo(window, QPoint(0, 0)), view.mapTo(tab, QPoint(0, 0))
    width, height = tab.width(), tab.height()
    ys = np.arange(height - size, height)[:, None]  # in the tab's pixels
    xs = np.concatenate([np.arange(size), np.arange(width - size, width)])[None]
    # How far each pixel's middle is past the straight parts of the sides, into a curve.
    dx = np.maximum(np.abs(xs + 0.5 - width / 2) - (width / 2 - radius), 0.0)
    dy = np.maximum(ys + 0.5 - (height - radius), 0.0)
    return {"shown": shown[corner.y() + ys, corner.x() + xs],
            "card": card[corner.y() + ys, corner.x() + xs],
            "view": picture[ys - at.y(), xs - at.x()],
            "outside": dx * dx + dy * dy > radius * radius}


def check_corners(window, name):
    """Check that the window shows its 3D view only inside the card's corners, curved as
    the look ``name`` curves them inside the card's border, by its tokens: each pixel whose
    middle is outside a curve shows the card as the card paints itself, and each inside,
    the view's own picture. Returns what corners_drawn found."""
    look = Look(name)
    corners = corners_drawn(window, look.px("cardR") - look.px("cardBw"))
    outside = corners["outside"]
    assert (corners["shown"][outside] == corners["card"][outside]).all(), name
    assert (corners["shown"][~outside] == corners["view"][~outside]).all(), name
    return corners


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_3d_view_leaves_its_cards_rounded_corners_to_the_card(open_window, settings,
                                                                   name):
    """As the mockups' card clips what it holds to its corners' curves inside its border
    (CSS's overflow: hidden): square, the view's corners would cover the border where it
    curves, in Daylight and Midnight, or stand out of the card, in Graphite. Drafting's
    cards are square, so its view is clipped nowhere."""
    window = picture_window_in(open_window, settings, name)
    window.session.load(templates.portal_frame())
    corners = check_corners(window, name)
    outside = corners["outside"]
    if outside.any():  # where a square view would have covered the card
        assert (corners["view"][outside] != corners["card"][outside]).any()
    else:
        assert name == "drafting" and window.view.viewport.widget.mask().isEmpty()


def test_the_3d_views_corners_follow_its_card_as_the_window_changes_size_and_look(
        open_window, settings):
    """The view is clipped again as it changes size, and as the look's corners change:
    Midnight's are 11 px inside the card's border, Daylight's 7, and Drafting's square."""
    window = picture_window_in(open_window, settings, "midnight")
    window.session.load(templates.portal_frame())
    view = window.view.viewport.widget
    size = view.size()
    window.resize(1200, 760)
    assert view.size() != size
    check_corners(window, "midnight")
    for name in ("daylight", "drafting"):
        window.look_actions[name].trigger()
        check_corners(window, name)


@pytest.mark.parametrize("name", ["daylight", "drafting", "graphite", "midnight"])
def test_the_bar_over_the_view_fits_its_card_at_the_mockups_size(picture_window, qtbot, name):
    """Its boxes and Labels all show, none behind », with room to spare: so Qt has nothing
    to choose, and the bar is laid out the same at every start (it wasn't, at 834 px)."""
    window = picture_window
    window.look_actions[name].trigger()
    window.reset_layout()
    bar = window.view.bar
    qtbot.waitUntil(lambda: bar.labels.isVisible(), timeout=2000)
    assert bar.sizeHint().width() + 24 <= bar.width()
    extension = bar.findChild(QToolButton, "qt_toolbar_ext_button")
    assert extension is None or not extension.isVisible()
    assert all(widget.isVisible() for widget in (bar.show_box, bar.mode_box, bar.exaggeration))

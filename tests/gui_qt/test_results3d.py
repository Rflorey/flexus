"""Results in the 3D view tab: what Show and Mode offer once a project is solved, the turn to
the deflected shape after a run, the exaggeration typed in, every view of every example
drawn, and Save image. The window runs each analysis at once here (conftest.py's
InlineJobRunner).

Most of these use a NullViewport, which records what it is asked to draw. Those that look
at the picture use the picture view, which VTK draws off screen.
"""

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QKeySequence
from PySide6.QtTest import QTest

from flexus.app import reports, templates, viz
from flexus.app import views as rules
from flexus.gui import palette
from flexus.gui.qt import views
from flexus.gui.qt.dialogs import PNG_FILES

from .null_viewport import NullViewport
from .pictures import pixels_of, rgb

MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (rules.MODEL, rules.DEFLECTED, rules.STRESS,
                                             rules.MODES, rules.BUCKLING)


def calls(window, name):
    """The calls of ``name`` that the window's NullViewport recorded, each without its name."""
    return [call[1:] for call in window.view.viewport.calls if call[0] == name]


def drawn_result(window):
    """What the view was last asked to draw of a result: (scene, sequence, scale, view)."""
    return calls(window, "show_result")[-1]


def items(box):
    return [box.itemText(i) for i in range(box.count())]


def solved(window, name="Portal frame (2D)"):
    """The window with the example ``name``, solved."""
    window.new_example(name)
    window.run_analysis()
    assert window.session.results is not None
    return window


def type_into(box, text):
    """Type ``text`` into an editable drop-down box over what it says, then press Return."""
    edit = box.lineEdit()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key.Key_Return)


def pick_from(box, index):
    """Choose item ``index`` of a drop-down box as the person does, with the keyboard, which
    says so as a click in its list does (activated)."""
    while box.currentIndex() != index:
        QTest.keyClick(box, Qt.Key.Key_Down if box.currentIndex() < index else Qt.Key.Key_Up)


def test_a_project_not_solved_offers_only_its_model(window):
    window.new_example("Portal frame (2D)")
    bar = window.view.bar
    assert items(bar.show_box) == [MODEL] and bar.show_box.currentText() == MODEL
    assert not bar.mode_box.isEnabled() and items(bar.mode_box) == []
    assert not bar.exaggeration.isEnabled() and bar.labels.isEnabled()
    assert calls(window, "show_result") == []


def test_after_a_run_the_view_turns_to_the_deflected_shape_and_offers_every_result(window):
    solved(window)
    tab, bar = window.view, window.view.bar
    assert items(bar.show_box) == [MODEL, DEFLECTED, STRESS, MODES, BUCKLING]
    assert tab.show == DEFLECTED and bar.show_box.currentText() == DEFLECTED
    scene, sequence, scale, view = drawn_result(window)
    assert sequence.kind == "static" and scene.node_ids == [1, 2, 3, 4]
    assert view is None  # from where the view looked at the model
    assert scale == viz.auto_scale(sequence.peak, tab.geometry.size) == 89.0
    assert bar.exaggeration.isEnabled() and bar.exaggeration.currentText() == "Auto"
    assert not bar.mode_box.isEnabled() and not bar.labels.isEnabled()
    # The analysis laid out the lines the results are drawn on, off the window's thread.
    assert tab.geometry is window._solved.geometry and sequence.lines is tab.geometry.lines


def test_the_deflected_shape_is_drawn_after_f5(picture_window, qtbot):
    window = picture_window
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    QTest.keySequence(window, QKeySequence("F5"))
    assert items(window.view.bar.show_box) == [MODEL, DEFLECTED, STRESS, MODES, BUCKLING]
    assert window.view.pages.currentWidget() is window.view.viewport.widget
    picture = rgb(window.view.viewport.image)
    drawing = picture[:, :int(0.84 * picture.shape[1])]  # left of the colour bar
    assert pixels_of(palette.AXIS, drawing, tolerance=30) > 100  # where the members stood
    assert pixels_of(palette.RAMP[-1], drawing, tolerance=30) > 20  # the beam sags most
    assert window.view.viewport.renderer.sequence.kind == "static"


def test_a_run_turns_only_the_model_to_the_deflected_shape(window):
    """As in the Tk app: run again with Stress showing, and Stress shows the new results."""
    solved(window)
    tab = window.view
    tab.choose(STRESS)
    before = drawn_result(window)[1]
    window.run_analysis()
    assert tab.show == STRESS
    after = drawn_result(window)[1]
    assert after.kind == "stress" and after is not before
    assert after.lines is tab.geometry.lines


def test_an_edit_drops_the_results_and_the_view_shows_the_model(window):
    solved(window)
    window.view.choose(STRESS)
    window.settings_bar.modes.stepBy(1)  # an edit
    tab, bar = window.view, window.view.bar
    assert tab.show == MODEL and items(bar.show_box) == [MODEL]
    assert window.view.viewport.calls[-1][0] == "show_model"
    assert tab.results is None and tab.geometry is None
    window.run_analysis()
    assert tab.show == DEFLECTED


def test_a_project_loaded_starts_on_its_model_with_no_results(window):
    solved(window)
    window.new_example("3D frame")
    tab = window.view
    assert tab.show == MODEL and items(tab.bar.show_box) == [MODEL]
    assert window.view.viewport.calls[-1][0] == "show_model"


def test_show_offers_only_what_the_analyses_found(window):
    """The cantilever carries no compression, so it has no buckling shapes."""
    solved(window, "Cantilever beam")
    assert items(window.view.bar.show_box) == [MODEL, DEFLECTED, STRESS, MODES]
    with pytest.raises(ValueError, match="there is no 'Buckling shapes' to show"):
        window.view.choose(BUCKLING)


def test_each_view_chosen_in_show_is_drawn(window):
    solved(window)
    bar = window.view.bar
    for index, kind in ((2, "stress"), (3, "mode"), (4, "buckling"), (1, "static")):
        pick_from(bar.show_box, index)
        assert drawn_result(window)[1].kind == kind
    pick_from(bar.show_box, 0)
    assert window.view.viewport.calls[-1][0] == "show_model" and window.view.show == MODEL
    assert bar.labels.isEnabled()


def test_the_mode_box_picks_the_mode_and_remembers_it_for_each_kind_of_shape(window):
    results = solved(window).session.results
    tab, bar = window.view, window.view.bar
    tab.choose(MODES)
    assert items(bar.mode_box) == rules.mode_labels(results, MODES) and bar.mode_box.isEnabled()
    assert drawn_result(window)[1].title.startswith("Mode 1: ")
    pick_from(bar.mode_box, 2)
    assert drawn_result(window)[1].title == f"Mode 3: {rules.mode_labels(results, MODES)[2][3:]}"
    tab.choose(BUCKLING)
    assert items(bar.mode_box) == rules.mode_labels(results, BUCKLING)
    assert bar.mode_box.currentIndex() == 0
    assert drawn_result(window)[1].title == "Buckling mode 1: load factor 108.5"
    tab.choose(MODES)
    assert bar.mode_box.currentIndex() == 2 and drawn_result(window)[1].title.startswith(
        "Mode 3: ")
    tab.choose(STRESS)
    assert items(bar.mode_box) == [] and not bar.mode_box.isEnabled()


def test_each_result_is_worked_out_once_for_the_results_it_is_of(window):
    solved(window)
    tab = window.view
    shape = drawn_result(window)[1]
    tab.choose(STRESS)
    tab.choose(DEFLECTED)
    assert drawn_result(window)[1] is shape
    tab.choose(MODES)
    first = drawn_result(window)[1]
    tab.choose_mode(1)
    tab.choose_mode(0)
    assert drawn_result(window)[1] is first
    assert set(tab._sequences) == {(window.session.revision, view, mode) for view, mode in (
        (DEFLECTED, 0), (STRESS, 0), (MODES, 0), (MODES, 1))}
    window.run_analysis()  # new results, worked out afresh
    assert drawn_result(window)[1] is not first and len(tab._sequences) == 1


def test_a_typed_exaggeration_counts_once_entered_and_anything_else_goes_back_to_auto(window):
    solved(window)
    box = window.view.bar.exaggeration
    type_into(box, "10")
    assert calls(window, "set_scale")[-1] == (10.0,) and box.currentText() == "10"
    type_into(box, "-5")  # nothing sensible to draw: Auto, as the Tk app does
    assert calls(window, "set_scale")[-1] == (89.0,) and box.currentText() == "Auto"
    type_into(box, "lots")
    assert box.currentText() == "Auto" and calls(window, "set_scale")[-1] == (89.0,)
    pick_from(box, rules.EXAGGERATIONS.index("100"))
    assert calls(window, "set_scale")[-1] == (100.0,) and box.currentText() == "100"
    count = len(calls(window, "set_scale"))
    type_into(box, "100")  # the same again: nothing to draw again
    assert len(calls(window, "set_scale")) == count
    # It holds for the mode shapes too, whose largest movement is 1 m.
    window.view.choose(MODES)
    assert drawn_result(window)[2] == 100.0


def test_auto_draws_a_shapes_largest_movement_at_12_percent_of_its_size(window):
    tab = solved(window).view
    tab.choose(MODES)
    sequence, scale = drawn_result(window)[1:3]
    assert sequence.peak == 1.0 and scale == float(f"{0.12 * tab.geometry.size:.2g}")


def test_exaggeration_counts_only_for_a_shape_and_labels_only_for_the_model(window):
    solved(window)
    bar = window.view.bar
    for show, exaggerated, labelled in ((STRESS, False, False), (MODES, True, False),
                                        (BUCKLING, True, False), (DEFLECTED, True, False),
                                        (MODEL, False, True)):
        window.view.choose(show)
        assert bar.exaggeration.isEnabled() is exaggerated, show
        assert bar.labels.isEnabled() is labelled, show
    count = len(calls(window, "set_scale"))
    window.view.bar.exaggerationChanged.emit()  # on the model: nothing to exaggerate
    assert len(calls(window, "set_scale")) == count


def test_a_selection_is_marked_on_a_result_too(window):
    solved(window)
    window.view.viewport.picked.emit(("member", 2))  # a click on the deflected beam
    assert window.view.selection == ("member", 2)
    window.view.choose(STRESS)
    assert window.view.viewport.calls[-2][0] == "show_result"
    assert window.view.viewport.calls[-1] == ("highlight", "member", 2)


class BrokenResults(NullViewport):
    def show_result(self, scene, sequence, scale, view=None):
        raise RuntimeError("the graphics card said no to results")


def test_a_result_that_cant_be_drawn_says_why_and_the_model_still_draws(open_window):
    window = open_window(BrokenResults)
    solved(window)
    tab = window.view
    assert tab.pages.currentWidget() is tab.message
    assert tab.message.text() == ("This view couldn't be drawn:\nthe graphics card said no "
                                  "to results")
    assert not tab.presets.save_action.isEnabled()
    tab.choose(MODEL)
    assert tab.pages.currentWidget() is tab.viewport.widget
    assert tab.presets.save_action.isEnabled()


def test_results_that_come_another_way_are_drawn_too(window):
    """The lines they are drawn on are laid out once a result is first shown."""
    window.new_example("3D frame")
    project = window.session.project
    window.session.set_results(reports.analyze(project))
    tab = window.view
    assert items(tab.bar.show_box) == [MODEL, DEFLECTED, STRESS, MODES, BUCKLING]
    assert tab.show == MODEL and tab.geometry is None
    tab.choose(DEFLECTED)
    sequence = drawn_result(window)[1]
    assert tab.geometry is not None and sequence.lines is tab.geometry.lines
    assert np.array_equal(sequence.lines.points, viz.result_geometry(
        window.session.results.mesh, planar=False).lines.points)


@pytest.mark.parametrize("planar", [True, False])
def test_a_project_turns_to_the_front_as_it_becomes_a_planar_frame_and_back(window, planar):
    """As Planar frame in the Tk app's toolbar turns its view."""
    window.new_example("Portal frame (2D)" if not planar else "3D frame")
    window.view.set_view("Top")
    window.settings_bar.planar.click()
    assert window.session.project.settings.planar is planar
    assert calls(window, "show_model")[-1][1] == ("Front" if planar else "3D")
    assert window.view.view == ("Front" if planar else "3D")
    window.settings_bar.self_weight.click()  # an edit that leaves it planar or not
    assert calls(window, "show_model")[-1][1] is None


# ---- every drawing ----------------------------------------------------------------------

@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_every_drawing_renders(picture_window, name):
    """The Tk app's test of its drawings: every view of every example, the first two modes
    of each kind, each from every side, in the picture view. Seen along a member, as the
    cantilever is from the side, a model may be no more than its supports."""
    window = solved(picture_window, name)
    tab = window.view
    renderer = tab.viewport.renderer
    for show in rules.available(window.session.results):
        tab.choose(show)
        for mode in range(len(rules.mode_labels(window.session.results, show)) or 1)[:2]:
            tab.choose_mode(mode)
            for view in viz.VIEWS:
                tab.set_view(view)
                where = (show, mode, view)
                assert tab.pages.currentWidget() is tab.viewport.widget, where
                picture = rgb(tab.viewport.image)
                height, width, _ = picture.shape
                edge = int(0.84 * width)  # where a result's colour bar stands
                drawing, bar = picture[:, :edge].copy(), picture[:, edge:]
                drawing[int(0.82 * height):, :int(0.12 * width)] = 255  # not the axes' corner
                if show == MODEL:
                    assert renderer.sequence is None, where
                    inks = (palette.SUPPORT, palette.MEMBER, palette.INK)
                else:
                    assert renderer.sequence is tab._sequence(), where
                    inks = (palette.SUPPORT, palette.AXIS, *palette.RAMP)
                    for step in (palette.RAMP[0], palette.RAMP[-1]):
                        assert pixels_of(step, bar, tolerance=20) > 50, where
                assert sum(pixels_of(ink, drawing, tolerance=30) for ink in inks) > 100, where


# ---- Save image -------------------------------------------------------------------------

def test_save_image_saves_the_view_as_a_png_picture(picture_window, dialogs, tmp_path,
                                                    monkeypatch):
    """Drawn again off screen, with 4 samples a pixel, smoother than the view's FXAA."""
    from flexus.gui.qt import viewport

    smoothed = []

    class Renderer(viewport.SceneRenderer):
        def __init__(self, plotter, pixel_ratio=1.0, smoothing="fxaa"):
            super().__init__(plotter, pixel_ratio, smoothing)
            smoothed.append(plotter.render_window.GetMultiSamples())

    monkeypatch.setattr(viewport, "SceneRenderer", Renderer)
    window = solved(picture_window)
    path = tmp_path / "portal deflected.png"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save_image()
    assert smoothed == [4]
    [(_, title, suggested)] = [asked for asked in dialogs.asked if asked[0] == "save_path"]
    assert title == "Save image" and suggested.endswith("Portal frame deflected shape.png")
    assert window.message.text() == f"Picture saved to {path}"
    image = QImage(str(path))
    width, height = window.view.viewport.plotter.window_size
    assert (image.width(), image.height()) == (width, height)
    saved = rgb(image)
    drawing = saved[:, :int(0.84 * width)]
    assert pixels_of(palette.AXIS, drawing, tolerance=30) > 100
    assert pixels_of(palette.RAMP[-1], drawing, tolerance=30) > 20
    assert pixels_of(palette.SUPPORT, saved, tolerance=30) > 100


@pytest.mark.parametrize("show, mode, name", [(MODEL, 0, "model"),
                                              (DEFLECTED, 0, "deflected shape"),
                                              (STRESS, 0, "stress"), (MODES, 1, "mode 2"),
                                              (BUCKLING, 2, "buckling mode 3")])
def test_a_picture_is_named_after_what_it_shows(window, dialogs, show, mode, name):
    solved(window)
    window.view.choose(show)
    window.view.choose_mode(mode)
    dialogs.answers.append(("save_path", "C:/pictures/frame.png"))
    assert window.save_image()
    assert dialogs.asked[-1][2].endswith(f"Portal frame {name}.png")
    assert window.view.viewport.calls[-1] == ("save_image", "C:/pictures/frame.png")


def test_save_image_offers_png_pictures(window, monkeypatch):
    solved(window)
    offered = []
    monkeypatch.setattr(window.dialogs, "save_path",
                        lambda title, suggested, files, suffix: offered.append((files, suffix)))
    assert not window.save_image()
    assert offered == [(PNG_FILES, "png")] and PNG_FILES == "PNG picture (*.png)"


def test_a_cancelled_save_image_saves_nothing(window, dialogs):
    solved(window)
    dialogs.answers.append(("save_path", None))
    assert not window.save_image()
    assert calls(window, "save_image") == []


class CantSave(NullViewport):
    def save_image(self, path):
        raise OSError(f"[Errno 13] Permission denied: '{path}'")


def test_a_picture_that_cant_be_saved_says_why(open_window, dialogs, caplog):
    window = solved(open_window(CantSave))
    dialogs.answers.append(("save_path", "C:/locked/frame.png"))
    assert not window.save_image()
    assert dialogs.asked[-1] == ("error", "Couldn't save the picture",
                                 "The picture couldn't be saved:\n\n[Errno 13] Permission "
                                 "denied: 'C:/locked/frame.png'")
    assert "PermissionError" in caplog.text or "Permission denied" in caplog.text
    assert window.message.text() != "Picture saved to C:/locked/frame.png"


def test_there_is_nothing_to_save_until_there_is_a_drawing(window, dialogs):
    """A new project has no nodes, so the view shows the hint to add some."""
    tab = window.view
    assert not tab.presets.save_action.isEnabled()
    assert not window.save_image() and dialogs.asked == []
    window.new_example("Cantilever beam")
    assert tab.presets.save_action.isEnabled()


def test_save_image_under_the_view_asks_the_window(window, dialogs):
    solved(window)
    dialogs.answers.append(("save_path", None))
    window.view.presets.save_action.trigger()
    assert dialogs.asked[-1][:2] == ("save_path", "Save image")


def test_the_bars_are_over_and_under_the_view(window):
    """As the Tk app's: what to show over the view, and the views under it."""
    tab = window.view
    layout = tab.layout()
    assert [layout.itemAt(i).widget() for i in range(layout.count())] == [
        tab.bar, tab.pages, tab.presets]
    assert list(tab.presets.view_actions) == list(viz.VIEWS)
    assert isinstance(tab.bar, views.ViewBar) and isinstance(tab.presets, views.PresetBar)

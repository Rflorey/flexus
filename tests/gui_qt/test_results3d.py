"""Results in the 3D view tab: what Show and Mode offer once a project is solved, the turn to
the deflected shape after a run, the exaggeration typed in, every view of every example
drawn, and Save image. The window runs each analysis at once here (conftest.py's
InlineJobRunner).

Most of these use a NullViewport, which records what it is asked to draw. Those that look
at the picture use the picture view, which VTK draws off screen.
"""

import numpy as np
import pytest
import pyvista as pv
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import reports, templates, viz
from flexus.app import views as rules
from flexus.gui import palette
from flexus.gui.qt import views
from flexus.gui.qt.dialogs import PNG_FILES

from . import allresults as ids
from .allresults import all_results, give_results
from .edits import edit

from .null_viewport import NullViewport
from .pictures import colour_mask, look_scale, pixels_of, rgb, view_colours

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


def solved(window, name="Portal frame (2D)", everything=True):
    """The window with the example ``name``, solved by every study; with ``everything``, its 3D
    view given the results of all three together (as the tab was before a project kept
    studies of its own: the window gives it the current study's), so that a test of the tab
    may choose any of its views."""
    window.new_example(name)
    window.run_all()
    assert all_results(window) is not None
    if everything:
        window.view.show_results(all_results(window), None, ("all", window.session.revision))
    return window


def offered(tab):
    """The views the Results ribbon lets the person show: the model, which choosing a
    quantity again goes back to, and each quantity whose results there are (those of a study
    that isn't current are left off the ribbon, though they are there to show)."""
    return [MODEL] + [show for show in tab.quantity_actions if show in rules.available(
        tab.results)]


def type_scale(window, text):
    """Give the Scale a number of one's own, as the person does: Scale ▸ Other…, and the box
    it opens answered with ``text``."""
    window.dialogs.answers.append(("scale", text))
    window.view.scale_actions[views.OTHER_SCALE].trigger()


def pick_scale(window, text):
    """Choose ``text``, "Auto" or a factor, in the Scale menu."""
    window.view.scale_actions[text].trigger()


def choose_quantity(window, show):
    """Press the ribbon's button for ``show``, a result of the 3D view, or for the model,
    press the one that is ticked again, which turns it off. One already shown stays."""
    tab = window.view
    if show == tab.show:
        return  # it is ticked, and pressing it again would turn it off
    (tab.quantity_actions[show] if show != MODEL else tab.quantity_actions[tab.show]).trigger()


def steps(window):
    """What the stepper says it steps through: (noun, count, index)."""
    stepper = window.stepper
    return stepper.noun, stepper.count, stepper.index


def under_the_title(window, picture):
    """The part of ``picture``, of the window's 3D view, left of the colour bar and under
    the title, whose letters are grey at their edges, as the original position is."""
    height, width, _ = picture.shape
    top = int(window.view.viewport.renderer._title_room(height) * height)
    return picture[top:, :int(0.84 * width)]


def test_a_project_not_solved_offers_only_its_model(window):
    window.new_example("Portal frame (2D)")
    tab = window.view
    assert offered(tab) == [MODEL] and tab.show == MODEL
    assert steps(window) == ("load case", 1, 0) and not window.stepper.play.isEnabled()
    assert not tab.scale_action.isEnabled() and tab.labels_action.isEnabled()
    assert calls(window, "show_result") == []


def test_after_a_run_the_view_turns_to_the_deflected_shape_and_offers_the_studys_results(window):
    solved(window, everything=False)  # the current study's, Static's
    tab = window.view
    assert offered(tab) == [MODEL, DEFLECTED, STRESS]
    assert tab.show == DEFLECTED and tab.quantity_actions[DEFLECTED].isChecked()
    scene, sequence, scale, view = drawn_result(window)
    assert sequence.kind == "static" and scene.node_ids == [1, 2, 3, 4]
    assert view is None  # from where the view looked at the model
    assert scale == viz.auto_scale(sequence.peak, tab.geometry.size) == 89.0
    assert tab.scale_action.isEnabled() and tab.scale_text == "Auto"
    assert tab.scale_actions["Auto"].isChecked() and not window.stepper.play.isEnabled()
    # The analysis laid out the lines the results are drawn on, off the window's thread.
    assert tab.geometry is window._solved[1].geometry and sequence.lines is tab.geometry.lines


def test_the_deflected_shape_is_drawn_after_f5(picture_window, qtbot):
    window = picture_window
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):  # a window's shortcuts work while it is active
        window.activateWindow()
    QTest.keySequence(window, QKeySequence("F5"))
    assert offered(window.view) == [MODEL, DEFLECTED, STRESS]  # the current study's
    assert window.view.pages.currentWidget() is window.view.viewport.widget
    drawing = under_the_title(window, rgb(window.view.viewport.image))
    assert pixels_of(palette.AXIS, drawing) > 300  # where the members stood
    # The beam sags most: in the top of the look's colour scale.
    assert pixels_of(look_scale(window.look.name)[-1], drawing, tolerance=30) > 20
    assert window.view.viewport.renderer.sequence.kind == "static"


def test_with_a_matplotlib_that_wont_load_results_are_drawn_in_the_ramp(picture_window,
                                                                         broken_matplotlib):
    """A look's colour scale is matplotlib's: where it is installed but won't load, which
    the app doesn't check as it starts, a result is still drawn, in the Tk app's ramp, as
    before the scales (review: the view said it couldn't be drawn)."""
    from flexus.gui.qt.render3d import scale_table

    scale_table.cache_clear()  # the scales an earlier test loaded
    window = picture_window
    window.new_example("Portal frame (2D)")
    window.run_all()
    assert window.view.pages.currentWidget() is window.view.viewport.widget
    drawing = under_the_title(window, rgb(window.view.viewport.image))
    assert pixels_of(palette.RAMP[-1], drawing, tolerance=30) > 20  # the beam sags most


def test_a_run_turns_only_the_model_to_the_deflected_shape(window):
    """As in the Tk app: run again with Stress showing, and Stress shows the new results."""
    solved(window)
    tab = window.view
    tab.choose(STRESS)
    before = drawn_result(window)[1]
    window.run_all()
    assert tab.show == STRESS
    after = drawn_result(window)[1]
    assert after.kind == "stress" and after is not before
    assert after.lines is tab.geometry.lines


def test_an_edit_makes_the_results_out_of_date_and_the_view_keeps_them_greyed(window):
    solved(window)
    window.view.choose(STRESS)
    edit(window)  # an edit
    tab = window.view
    assert tab.show == STRESS and tab.results is not None and tab.stale is not None
    assert window.session.results_of(window.current_study) is None
    assert window.view.viewport.calls[-1][0] == "show_result"
    window.run_all()
    assert tab.stale is None and tab.show == STRESS


def test_a_project_loaded_starts_on_its_model_with_no_results(window):
    solved(window)
    window.new_example("3D frame")
    tab = window.view
    assert tab.show == MODEL and offered(tab) == [MODEL]
    assert window.view.viewport.calls[-1][0] == "show_model"


def test_show_offers_only_what_the_analyses_found(window):
    """The cantilever carries no compression, so it has no buckling shapes."""
    solved(window, "Cantilever beam")
    assert offered(window.view) == [MODEL, DEFLECTED, STRESS, MODES]
    with pytest.raises(ValueError, match="there is no 'Buckling shapes' to show"):
        window.view.choose(BUCKLING)


def test_each_quantity_chosen_on_the_ribbon_is_drawn(window):
    """Through the ribbon's buttons: each study's quantities, which the Browser's study
    chosen makes current, and the one ticked, chosen again, shows the model."""
    solved(window)
    for study, show, kind in ((ids.STATIC, STRESS, "stress"), (ids.MODAL, MODES, "mode"),
                              (ids.BUCKLING, BUCKLING, "buckling"),
                              (ids.STATIC, DEFLECTED, "static")):
        window.choose_study(study)
        choose_quantity(window, show)
        assert drawn_result(window)[1].kind == kind and window.view.show == show
        assert window.view.quantity_actions[show].isChecked()
    choose_quantity(window, MODEL)
    assert window.view.viewport.calls[-1][0] == "show_model" and window.view.show == MODEL
    assert window.view.labels_action.isEnabled()
    assert not any(action.isChecked() for action in window.view.quantity_actions.values())


def test_the_stepper_picks_the_mode_and_remembers_it_for_each_kind_of_shape(window):
    results = all_results(solved(window))
    tab, stepper = window.view, window.stepper
    window.choose_study(2)
    assert tab.show == MODES and steps(window) == ("mode", len(results.modal.frequencies), 0)
    assert stepper.play.isEnabled() and drawn_result(window)[1].title.startswith("Mode 1: ")
    stepper.track.setValue(2)  # as a drag on the track does
    assert drawn_result(window)[1].title == f"Mode 3: {rules.mode_labels(results, MODES)[2][3:]}"
    window.choose_study(3)
    assert steps(window) == ("buckling mode", len(results.buckling.factors), 0)
    assert drawn_result(window)[1].title == "Buckling mode 1: load factor 108.5"
    window.choose_study(2)
    assert steps(window)[2] == 2 and drawn_result(window)[1].title.startswith("Mode 3: ")
    window.choose_study(1)
    assert steps(window) == ("load case", 1, 0) and not stepper.play.isEnabled()


def test_a_mode_past_the_last_of_new_results_goes_to_the_last(window):
    """Mode 6 was shown, then the project was changed to find 3 modes and solved again."""
    solved(window)
    tab = window.view
    tab.choose(MODES)
    tab.choose(tab.show, 5)
    # An edit of the modal study's modes, which drops its results.
    window.choose_study(2)
    edit(window, modes=3)
    window.run_analysis()
    tab.choose(MODES)
    labels = rules.mode_labels(window.session.results_of(2), MODES)
    assert len(labels) == 3 and steps(window) == ("mode", 3, 2)
    assert tab.modes[MODES] == 2
    assert drawn_result(window)[1].title.startswith("Mode 3: ")


def test_new_results_without_the_view_shown_turn_it_to_the_model(window):
    """As results that come another way may: here with no buckling analysis."""
    solved(window)
    tab = window.view
    tab.choose(BUCKLING)
    give_results(window, reports.analyze(window.session.project, buckling=False))
    assert tab.show == MODEL and offered(tab) == [MODEL, DEFLECTED, STRESS, MODES]
    assert window.view.viewport.calls[-1][0] == "show_model"


def test_another_project_starts_each_kind_of_shape_at_its_first_mode(window):
    solved(window)
    tab = window.view
    for show, mode in ((MODES, 2), (BUCKLING, 1)):
        tab.choose(show)
        tab.choose(tab.show, mode)
    solved(window, "3D frame")
    for show, title in ((MODES, "Mode 1: "), (BUCKLING, "Buckling mode 1: ")):
        tab.choose(show)
        assert window.stepper.index == 0, show
        assert drawn_result(window)[1].title.startswith(title), show


def test_the_stepper_has_room_for_its_longest_words(window):
    """"Buckling mode 30 / 30 · factor 8.888e+88" fits the strip beside its buttons at the
    window's least width, with room left for the track."""
    stepper = window.stepper
    stepper.show_steps("buckling mode", 30, 29, "factor 8.888e+88")
    window.setMinimumSize(0, 0)
    window.resize(980, 620)
    room = stepper.width() - stepper.previous.width() * 3 - stepper.words.sizeHint().width()
    assert stepper.track.width() >= 160 and room > 0


def test_each_result_is_worked_out_once_for_the_results_it_is_of(window):
    solved(window)
    tab = window.view
    shape = drawn_result(window)[1]
    tab.choose(STRESS)
    tab.choose(DEFLECTED)
    assert drawn_result(window)[1] is shape
    tab.choose(MODES)
    first = drawn_result(window)[1]
    tab.choose(tab.show, 1)
    tab.choose(tab.show, 0)
    assert drawn_result(window)[1] is first
    assert set(tab._sequences) == {(tab.revision, view, mode) for view, mode in (
        (DEFLECTED, 0), (STRESS, 0), (MODES, 0), (MODES, 1))}
    window.run_all()  # new results, worked out afresh
    assert drawn_result(window)[1] is not first and len(tab._sequences) == 1


def test_the_tab_keeps_only_the_results_it_showed_most_lately(window):
    """A mode of a large model holds megabytes: stepping through every mode and buckling
    shape keeps views.KEPT of them, the latest, and one of those is drawn again from what
    was kept."""
    results = all_results(solved(window))
    tab, revision = window.view, window.view.revision
    modes, buckling = len(results.modal.frequencies), len(results.buckling.factors)
    for show, count in ((MODES, modes), (BUCKLING, buckling)):
        tab.choose(show)
        for mode in range(count):
            tab.choose(tab.show, mode)
    assert 1 + modes + buckling > views.KEPT and len(tab._sequences) == views.KEPT
    assert (revision, DEFLECTED, 0) not in tab._sequences  # the first shown
    last_mode = tab._sequences[(revision, MODES, modes - 1)]
    tab.choose(MODES)
    assert drawn_result(window)[1] is last_mode


def test_a_typed_scale_counts_once_entered_and_anything_else_goes_back_to_auto(window):
    solved(window)
    tab = window.view
    type_scale(window, "10")
    assert calls(window, "set_scale")[-1] == (10.0,) and tab.scale_text == "10"
    assert tab.scale_actions["10"].isChecked()
    type_scale(window, "-5")  # nothing sensible to draw: Auto, as the Tk app does
    assert calls(window, "set_scale")[-1] == (89.0,) and tab.scale_text == "Auto"
    type_scale(window, "lots")
    assert tab.scale_text == "Auto" and calls(window, "set_scale")[-1] == (89.0,)
    pick_scale(window, "100")
    assert calls(window, "set_scale")[-1] == (100.0,) and tab.scale_text == "100"
    count = len(calls(window, "set_scale"))
    pick_scale(window, "100")  # the same again: nothing to draw again
    assert len(calls(window, "set_scale")) == count
    window.dialogs.answers.append(("scale", None))  # cancelled: as it was
    tab.scale_actions[views.OTHER_SCALE].trigger()
    assert tab.scale_text == "100" and tab.scale_actions["100"].isChecked()
    # It holds for the mode shapes too, whose largest movement is 1 m.
    window.view.choose(MODES)
    assert drawn_result(window)[2] == 100.0


def test_a_typed_exaggeration_redraws_the_picture(picture_window):
    window = solved(picture_window)
    viewport = window.view.viewport
    before = rgb(viewport.image)
    type_scale(window, "1000")
    assert viewport.renderer.scale == 1000.0
    after = rgb(viewport.image)
    assert (np.abs(after.astype(int) - before.astype(int)).sum(axis=-1) > 60).sum() > 1000


def test_an_exaggeration_over_a_million_times_auto_goes_back_to_auto(window):
    """It would draw the model as a dot beside its movements, and past what VTK's float32
    points hold, nothing at all (flexus.app.views.exaggeration)."""
    solved(window)
    tab = window.view
    type_scale(window, "8.9e7")  # a million times Auto, 89
    assert calls(window, "set_scale")[-1] == (8.9e7,) and tab.scale_text == "8.9e7"
    assert tab.scale_actions[views.OTHER_SCALE].isChecked()
    type_scale(window, "1e39")
    assert calls(window, "set_scale")[-1] == (89.0,) and tab.scale_text == "Auto"


def test_auto_draws_a_shapes_largest_movement_at_12_percent_of_its_size(window):
    tab = solved(window).view
    tab.choose(MODES)
    sequence, scale = drawn_result(window)[1:3]
    assert sequence.peak == 1.0 and scale == float(f"{0.12 * tab.geometry.size:.2g}")


def test_the_scale_and_deformed_count_only_for_a_shape_and_labels_for_every_view(window):
    solved(window)
    tab = window.view
    for show, shape in ((STRESS, False), (MODES, True), (BUCKLING, True), (DEFLECTED, True),
                        (MODEL, False)):
        tab.choose(show)
        assert tab.scale_action.isEnabled() is shape, show
        assert tab.deformed_action.isEnabled() is shape, show
        assert tab.ghost_action.isEnabled() is shape, show
        assert tab.labels_action.isEnabled(), show
    count = len(tab.viewport.calls)
    tab.set_scale_text("10")  # on the model: nothing to exaggerate or draw
    assert len(tab.viewport.calls) == count


def test_a_selection_is_marked_on_a_result_too(window):
    solved(window)
    window.view.viewport.picked.emit(("member", 2))  # a click on the deflected beam
    assert window.view.selection == ("member", 2)
    window.view.choose(STRESS)
    assert window.view.viewport.calls[-2][0] == "show_result"
    assert window.view.viewport.calls[-1] == ("highlight", "member", 2)


class BrokenResults(NullViewport):
    def show_result(self, scene, sequence, scale, view=None, labels=False):
        raise RuntimeError("the graphics card said no to results")


def test_a_result_that_cant_be_drawn_says_why_and_the_model_still_draws(open_window):
    window = open_window(BrokenResults)
    solved(window)
    tab = window.view
    assert tab.pages.currentWidget() is tab.message
    assert tab.message.text() == ("This view couldn't be drawn:\nthe graphics card said no "
                                  "to results")
    assert not tab.capture_action.isEnabled()
    tab.choose(MODEL)
    assert tab.pages.currentWidget() is tab.viewport.widget
    assert tab.capture_action.isEnabled()


def test_results_that_come_another_way_are_drawn_too(window):
    """The lines they are drawn on are laid out once a result is first shown."""
    window.new_example("3D frame")
    project = window.session.project
    give_results(window, reports.analyze(project))
    tab = window.view
    assert offered(tab) == [MODEL, DEFLECTED, STRESS, MODES, BUCKLING]
    assert tab.show == MODEL and tab.geometry is None
    tab.choose(DEFLECTED)
    sequence = drawn_result(window)[1]
    assert tab.geometry is not None and sequence.lines is tab.geometry.lines
    assert np.array_equal(sequence.lines.points, viz.result_geometry(
        all_results(window).mesh, planar=False).lines.points)


@pytest.mark.parametrize("planar", [True, False])
def test_a_project_turns_to_the_front_as_it_becomes_a_planar_frame_and_back(window, planar):
    """As Planar frame in the Tk app's toolbar turns its view, so does the study's."""
    window.new_example("Portal frame (2D)" if not planar else "3D frame")
    window.view.set_view("Top")
    edit(window, planar=planar)
    assert window.session.project.settings.planar is planar
    assert calls(window, "show_model")[-1][1] == ("Front" if planar else "3D")
    assert window.view.view == ("Front" if planar else "3D")
    # An edit that leaves it planar or not.
    edit(window, self_weight=not window.session.project.settings.self_weight)
    assert calls(window, "show_model")[-1][1] is None


def test_a_project_made_planar_in_place_turns_to_the_front_too(window):
    """A project changed in place, and marked so (ProjectSession.mark_changed), is the same
    object: whether it was planar is what the view last drew."""
    window.new_example("3D frame")
    window.session.project.settings.planar = True
    window.session.mark_changed()
    assert window.view.view == "Front" and calls(window, "show_model")[-1][1] == "Front"


def test_results_whose_lines_couldnt_be_laid_out_are_kept_and_the_view_says_why(
        window, monkeypatch):
    """The analysis keeps its results and leaves the lines to the view, which tries again
    and says in its place what went wrong (flexus.app.analysis.solve)."""
    def result_geometry(mesh, **options):
        raise ValueError("the lines couldn't be laid out")

    monkeypatch.setattr(viz, "result_geometry", result_geometry)
    solved(window)
    tab = window.view
    assert window._solved[1].geometry is None and window.export_action.isEnabled()
    assert tab.show == DEFLECTED and tab.pages.currentWidget() is tab.message
    assert tab.message.text() == "This view couldn't be drawn:\nthe lines couldn't be laid out"
    tab.choose(MODEL)
    assert tab.pages.currentWidget() is tab.viewport.widget


# ---- every drawing ----------------------------------------------------------------------

@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_every_drawing_renders(picture_window, name):
    """The Tk app's test of its drawings: every view of every example, the first two modes
    of each kind, each from every side, in the picture view. Seen along a member, as the
    cantilever is from the side, a model may be no more than its supports."""
    window = solved(picture_window, name)
    tab = window.view
    renderer = tab.viewport.renderer
    for show in rules.available(all_results(window)):
        tab.choose(show)
        for mode in range(len(rules.mode_labels(all_results(window), show)) or 1)[:2]:
            tab.choose(tab.show, mode)
            for view in viz.VIEWS:
                tab.set_view(view)
                where = (show, mode, view)
                assert tab.pages.currentWidget() is tab.viewport.widget, where
                picture = rgb(tab.viewport.image)
                height, width, _ = picture.shape
                edge = int(0.84 * width)  # where a result's colour bar stands
                drawing = picture[:, :edge].copy()
                drawing[int(0.82 * height):, :int(0.12 * width)] = 255  # not the axes' corner
                if show == MODEL:
                    assert renderer.sequence is None, where
                    inks = (palette.SUPPORT, palette.MEMBER, palette.INK)
                elif show in rules.FORCES:  # a force diagram, in the look's two colours
                    assert renderer.diagram is tab._diagram is not None, where
                    assert renderer.sequence is None and tab.key.isVisible(), where
                    theme = window.look.theme
                    inks = (palette.SUPPORT, palette.MEMBER, theme.color("diagPos").hex,
                            theme.color("diagNeg").hex)
                else:  # in the look's colour scale
                    assert renderer.sequence is tab._sequence(), where
                    scale = look_scale(window.look.name)
                    inks = (palette.SUPPORT, palette.AXIS, *scale)
                    if show != STRESS:  # some members have no stress to colour
                        assert tab.legend.isVisible(), where
                assert sum(pixels_of(ink, drawing, tolerance=30) for ink in inks) > 100, where


# ---- Save image -------------------------------------------------------------------------

def test_save_image_saves_the_view_as_a_png_picture(picture_window, dialogs, tmp_path,
                                                    monkeypatch):
    """Drawn again off screen, with 4 samples a pixel, smoother than the view's FXAA, and at
    the view's DPI, so that its text is as large as the view's: here 108, as pyvistaqt sets
    it on a screen at 150%."""
    from flexus.gui.qt import viewport

    made = []

    class Renderer(viewport.SceneRenderer):
        def __init__(self, plotter, pixel_ratio=1.0, smoothing="fxaa"):
            super().__init__(plotter, pixel_ratio, smoothing)
            window = plotter.render_window
            made.append((window.GetMultiSamples(), window.GetDPI()))

    monkeypatch.setattr(viewport, "SceneRenderer", Renderer)
    window = solved(picture_window)
    window.view.viewport.plotter.render_window.SetDPI(108)
    path = tmp_path / "portal deflected.png"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save_image()
    assert made == [(4, 108)]
    assert QApplication.overrideCursor() is None  # the wait cursor while it drew, gone
    [(_, title, suggested)] = [asked for asked in dialogs.asked if asked[0] == "save_path"]
    assert title == "Save image" and suggested.endswith("Portal frame deflected shape.png")
    assert window.message.text() == f"Picture saved to {path}"
    image = QImage(str(path))
    width, height = window.view.viewport.plotter.window_size
    assert (image.width(), image.height()) == (width, height)
    saved = rgb(image)
    drawing = under_the_title(window, saved)
    assert pixels_of(palette.AXIS, drawing) > 300
    assert pixels_of(look_scale(window.look.name)[-1], drawing, tolerance=30) > 20
    assert pixels_of(palette.SUPPORT, saved, tolerance=30) > 100


def test_save_image_saves_the_view_in_the_looks_colours(picture_window, dialogs, tmp_path):
    """Graphite's here: its shaded background, and in a saved picture the result's title in
    its ink, as the view shows them, not the Tk app's colours, which the picture's renderer
    starts with."""
    window = solved(picture_window)
    window.look_actions["graphite"].trigger()
    path = tmp_path / "graphite.png"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save_image()
    graphite = view_colours("graphite")
    on_view = rgb(window.view.viewport.image)
    for picture in (on_view, rgb(QImage(str(path)))):
        height, width, _ = picture.shape
        assert colour_mask(graphite["top"], picture[:1], tolerance=6).all()
        assert colour_mask(graphite["background"], picture[-1:, width // 8:],
                           tolerance=6).all()  # right of the axes' corner
        title = pixels_of(graphite["ink"], picture[:int(0.12 * height), :int(0.6 * width)],
                          tolerance=40)
        # The view says what it shows in the study card over it, so draws no title; a picture
        # saved to a file has no card, so it keeps the title.
        assert (title < 5) == (picture is on_view)
        assert picture is on_view or title > 50


def test_a_picture_is_a_png_whatever_its_name_ends_in(picture_window, dialogs, tmp_path):
    """pyvista would choose the format by the name's suffix, and refuse "Frame.PNG", which
    Save image keeps as it is (flexus.gui.qt.window.png_name). A folder that isn't there
    says so."""
    window = solved(picture_window)
    for name in ("Frame.PNG", "Frame.jpg", "Bridge v1.5"):
        window.view.save_image(tmp_path / name)
        assert (tmp_path / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
    missing = tmp_path / "no such folder" / "frame.png"
    dialogs.answers.append(("save_path", str(missing)))
    assert not window.save_image()
    kind, title, text = dialogs.asked[-1]
    assert (kind, title) == ("error", "Couldn't save the picture")
    assert "No such file or directory" in text and "no such folder" in text


@pytest.mark.parametrize("typed, saved", [
    ("C:/pictures/frame.png", "C:/pictures/frame.png"),
    ("C:/pictures/Frame.PNG", "C:/pictures/Frame.PNG"),
    ("C:/pictures/Bridge v1.5", "C:/pictures/Bridge v1.5.png"),
    ("C:/pictures/frame.jpg", "C:/pictures/frame.jpg.png")])
def test_a_picture_is_saved_with_a_png_name(window, dialogs, typed, saved):
    """A name ending in .png, in any case, stays as it is, and any other gets .png, which
    the file dialog adds only to a name with no dot in it: not to "Bridge v1.5"."""
    solved(window)
    dialogs.answers.append(("save_path", typed))
    assert window.save_image()
    assert calls(window, "save_image")[-1] == (saved,)
    assert window.message.text() == f"Picture saved to {saved}"


def test_save_image_lets_go_of_its_render_window_whether_or_not_it_saves(
        picture_window, tmp_path, monkeypatch):
    """Each picture is drawn in an OpenGL render window of its own: one kept after each save
    would hold its OpenGL for as long as the app runs. And as that window made its context
    current behind Qt's back, none is left current (see gl.forget_current_context)."""
    from flexus.gui.qt import viewport

    made, forgotten = [], []
    monkeypatch.setattr(viewport.gl, "forget_current_context", lambda: forgotten.append(1))

    class Plotter(pv.Plotter):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

    def draw_as(renderer, other):
        raise RuntimeError("the graphics card said no to pictures")

    window = solved(picture_window)
    monkeypatch.setattr(pv, "Plotter", Plotter)
    window.view.save_image(tmp_path / "frame.png")
    monkeypatch.setattr(viewport.SceneRenderer, "draw_as", draw_as)
    with pytest.raises(RuntimeError, match="said no to pictures"):
        window.view.save_image(tmp_path / "again.png")
    assert len(made) == 2 and all(plotter._closed for plotter in made)
    assert len(forgotten) == 2
    assert (tmp_path / "frame.png").exists() and not (tmp_path / "again.png").exists()


@pytest.mark.parametrize("show, mode, name", [(MODEL, 0, "model"),
                                              (DEFLECTED, 0, "deflected shape"),
                                              (STRESS, 0, "stress"), (MODES, 1, "mode 2"),
                                              (BUCKLING, 2, "buckling mode 3")])
def test_a_picture_is_named_after_what_it_shows(window, dialogs, show, mode, name):
    solved(window)
    window.view.choose(show)
    window.view.choose(window.view.show, mode)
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
        cursor = QApplication.overrideCursor()
        self.cursor = None if cursor is None else cursor.shape()
        raise OSError(f"[Errno 13] Permission denied: '{path}'")


def test_a_picture_that_cant_be_saved_says_why(open_window, dialogs, caplog):
    """With the wait cursor while it tried, and the cursor as it was once it failed."""
    window = solved(open_window(CantSave))
    dialogs.answers.append(("save_path", "C:/locked/frame.png"))
    assert not window.save_image()
    assert dialogs.asked[-1] == ("error", "Couldn't save the picture",
                                 "The picture couldn't be saved:\n\n[Errno 13] Permission "
                                 "denied: 'C:/locked/frame.png'")
    assert "PermissionError" in caplog.text or "Permission denied" in caplog.text
    assert window.message.text() != "Picture saved to C:/locked/frame.png"
    assert window.view.viewport.cursor == Qt.CursorShape.WaitCursor
    assert QApplication.overrideCursor() is None


def test_there_is_nothing_to_save_until_there_is_a_drawing(window, dialogs):
    """A new project has no nodes, so the view shows the hint to add some."""
    tab = window.view
    assert not tab.capture_action.isEnabled()
    assert not window.save_image() and dialogs.asked == []
    window.new_example("Cantilever beam")
    assert tab.capture_action.isEnabled()


def test_capture_viewport_image_asks_the_window_from_the_ribbon_and_from_the_tools(window,
                                                                                  dialogs):
    solved(window)
    for press in (window.view.capture_action.trigger, window.view.tools.capture.click):
        dialogs.answers.append(("save_path", None))
        press()
        assert dialogs.asked[-1][:2] == ("save_path", "Save image")


def test_the_view_has_only_its_cards_over_it_and_no_bars(window):
    """What the bars held is on the Results ribbon, and the views are the tools over it."""
    tab = window.view
    layout = tab.layout()
    assert [layout.itemAt(i).widget() for i in range(layout.count())] == [tab.pages]
    assert list(tab.camera_actions) == list(views.CAMERAS)  # the cube has Left as well
    assert not hasattr(tab, "bar") and not hasattr(tab, "presets")
    assert not hasattr(views, "ViewBar") and not hasattr(views, "PresetBar")

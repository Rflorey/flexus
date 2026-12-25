"""The study card and the view cube over the 3D view, through the real widgets: what the card
says for each study and step and how it follows the stepper, the Browser's rows and a new
solve; its Result quantity and Deformation menus kept in step with the ribbon's commands in
both directions; its hiding where there are no results; the cube's faces setting the camera,
with the pointer and the keyboard; the title VTK drew over the view now only in saved
pictures; and that choosing from the card works nothing out again on a large model. The window
runs each analysis at once here (conftest.py's InlineJobRunner).
"""

import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from flexus.app import views as rules
from flexus.app import viz
from flexus.core import units
from flexus.gui.qt import views
from flexus.gui.qt.viewcube import FACES

from . import allresults as ids
from .allresults import all_results
from .pictures import colour_mask, view_colours
from .test_browser_fixes import big
from .test_results3d import calls, solved, type_scale
from .test_results_view import stub_sequence

MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (rules.MODEL, rules.DEFLECTED, rules.STRESS,
                                             rules.MODES, rules.BUCKLING)


def choose_in_card(card, name):
    """Open the card's Result quantity menu with a click and choose ``name`` in it."""
    QTest.mouseClick(card.quantity, Qt.MouseButton.LeftButton)
    assert card.menu.isVisible()
    [action] = [a for a in card.menu.actions() if a.text() == name]
    action.trigger()
    card.menu.hide()


def choose_scale_in_card(window, text):
    """Open the Deformation menu with a click and choose ``text`` ("Auto", "×10"...) in it."""
    card, tab = window.view.card, window.view
    QTest.mouseClick(card.scale, Qt.MouseButton.LeftButton)
    assert tab.scale_menu.isVisible()
    [action] = [a for a in tab.scale_menu.actions() if a.text() == text]
    action.trigger()
    tab.scale_menu.hide()


def frequency(window, mode):
    return units.fmt(all_results(window).modal.frequencies[mode])


def factor(window, mode):
    return units.fmt(all_results(window).buckling.factors[mode])


# ---- what the card says -----------------------------------------------------------------

def test_the_card_is_hidden_with_no_results_and_the_cube_is_there_all_the_same(window):
    window.new_example("Portal frame (2D)")
    tab = window.view
    assert not tab.card.isVisible() and tab.card.text() == ""
    assert tab.cube.isVisible() and tab.tools.isVisible()


def test_a_static_study_says_static_all_loads_with_its_quantities_and_scale(window):
    solved(window)
    tab, card = window.view, window.view.card
    assert card.isVisible() and card.text() == "Static — All loads"
    assert card.quantity.shown == "Displacement" and card.quantity.icon == "disp"
    # The six member forces are quantities of the static study too, as one choice with them.
    assert card.quantity.options == ["Displacement", "Stress", *rules.FORCES]
    assert card.scale.isVisibleTo(card) and card.scale.shown == "Auto"
    assert card.scale.options == ["Auto", "×1", "×10", "×50", "×100"]
    assert card.quantity.accessibleName() == "Result quantity"
    tab.choose(STRESS)
    assert card.text() == "Static — All loads" and card.quantity.shown == "Stress"
    assert card.quantity.icon == "stress" and not card.scale.isVisibleTo(card)  # no shape to scale


def test_a_modal_study_says_its_mode_and_frequency_and_follows_the_stepper_and_the_browser(window):
    solved(window)
    window.choose_study(2)
    card, count = window.view.card, len(all_results(window).modal.frequencies)
    assert card.isVisible() and window.view.show == MODES
    assert card.text() == f"Modal · Mode 1 of {count} · {frequency(window, 0)} Hz"
    assert card.quantity.shown == "Mode shape" and card.quantity.options == ["Mode shape"]
    window.stepper.next.click()
    assert card.text() == f"Modal · Mode 2 of {count} · {frequency(window, 1)} Hz"
    window.show_result(("mode", ids.MODAL, 4))  # a row of the Browser
    assert card.text() == f"Modal · Mode 4 of {count} · {frequency(window, 3)} Hz"
    window.stepper.track.setValue(0)
    assert card.text().startswith(f"Modal · Mode 1 of {count} · ")
    # The mono piece is the one with the frequency, as the mockup's λ = 0.90.
    assert [kind for _, kind in card.pieces] == ["head", "dot", "step", "dot", "mono"]


def test_a_buckling_study_says_its_mode_and_load_factor(window):
    solved(window)
    window.choose_study(3)
    card, count = window.view.card, len(all_results(window).buckling.factors)
    assert card.text() == f"Buckling · Mode 1 of {count} · factor {factor(window, 0)}"
    window.stepper.next.click()
    assert card.text() == f"Buckling · Mode 2 of {count} · factor {factor(window, 1)}"
    assert card.quantity.shown == "Buckling shape"


def test_the_card_follows_a_new_solve_and_goes_with_the_results(window):
    solved(window)
    window.choose_study(2)
    window.stepper.next.click()
    card = window.view.card
    before = card.text()
    window.run_all()  # solved again: the same project, results of a new run
    assert card.isVisible() and card.text().startswith("Modal · Mode")
    assert before.startswith("Modal · Mode 2 of ")
    window.new_example("Cantilever beam")  # a new project: no results
    assert not card.isVisible()
    window.run_all()
    assert card.isVisible() and card.text() == "Static — All loads"


def test_with_the_model_shown_the_card_is_hidden_and_comes_back_with_a_quantity(window):
    solved(window)
    tab = window.view
    tab.quantity_actions[tab.show].trigger()  # turned off, as the ribbon does: the model
    assert tab.show == MODEL and not tab.card.isVisible()
    tab.quantity_actions[STRESS].trigger()
    assert tab.card.isVisible() and tab.card.quantity.shown == "Stress"


def test_a_view_that_could_not_be_drawn_has_no_card_over_its_message(window, monkeypatch):
    solved(window)
    tab = window.view
    monkeypatch.setattr(tab.viewport, "show_result", lambda *a, **k: 1 / 0)
    tab.choose(STRESS)
    assert not tab.card.isVisible() and not tab.cube.isVisible()


# ---- the card and the ribbon are one --------------------------------------------------------

def test_a_quantity_chosen_in_the_card_is_the_ribbons_and_the_views(window):
    solved(window)
    tab, card = window.view, window.view.card
    choose_in_card(card, "Stress")
    assert tab.show == STRESS and tab.quantity_actions[STRESS].isChecked()
    assert not tab.quantity_actions[DEFLECTED].isChecked()
    assert calls(window, "show_result")[-1][1].kind == "stress"
    assert card.quantity.shown == "Stress" and tab.legend.heading == "Stress"
    choose_in_card(card, "Displacement")
    assert tab.show == DEFLECTED and tab.quantity_actions[DEFLECTED].isChecked()
    assert card.quantity.shown == "Displacement"
    assert calls(window, "show_result")[-1][1].kind == "static"
    # Choosing the one that is shown again changes nothing (a menu can't have none of them).
    shown = len(calls(window, "show_result"))
    choose_in_card(card, "Displacement")
    assert tab.show == DEFLECTED and len(calls(window, "show_result")) == shown


def test_the_quantity_menu_ticks_the_quantity_shown(window):
    solved(window)
    tab, card = window.view, window.view.card
    for show, name in ((DEFLECTED, "Displacement"), (STRESS, "Stress")):
        tab.choose(show)
        QTest.mouseClick(card.quantity, Qt.MouseButton.LeftButton)
        assert [(a.text(), a.isChecked()) for a in card.menu.actions()] == [
            (n, n == name) for n in ("Displacement", "Stress", *rules.FORCES)]
        card.menu.hide()


def test_a_quantity_chosen_on_the_ribbon_is_the_cards(window):
    solved(window)
    tab, card = window.view, window.view.card
    tab.quantity_actions[STRESS].trigger()
    assert card.quantity.shown == "Stress" and card.quantity.icon == "stress"
    tab.quantity_actions[DEFLECTED].trigger()
    assert card.quantity.shown == "Displacement" and card.quantity.icon == "disp"
    assert card.menu.actions() == [] or all(a.text() in ("Displacement", "Stress")
                                           for a in card.menu.actions())


def test_a_scale_chosen_in_the_card_is_the_ribbons_and_the_views(window):
    solved(window)
    tab, card = window.view, window.view.card
    for text, typed in (("×10", "10"), ("×100", "100"), ("×1", "1"), ("Auto", "Auto")):
        choose_scale_in_card(window, text)
        assert tab.scale_text == typed and card.scale.shown == text
        assert tab.scale_actions[typed].isChecked()
    choose_scale_in_card(window, "×10")
    assert calls(window, "set_scale")[-1] == (10.0,)


def test_a_scale_set_on_the_ribbon_or_typed_in_is_the_cards(window):
    solved(window)
    tab, card = window.view, window.view.card
    tab.scale_actions["100"].trigger()
    assert card.scale.shown == "×100"
    type_scale(window, "75")
    assert tab.scale_text == "75" and card.scale.shown == "×75"
    assert tab.scale_actions[views.OTHER_SCALE].isChecked()
    tab.scale_actions["Auto"].trigger()
    assert card.scale.shown == "Auto"
    # Other… from the card's menu is the ribbon's: it asks for a number.
    window.dialogs.answers.append(("scale", "7"))
    choose_scale_in_card(window, views.OTHER_SCALE)
    assert tab.scale_text == "7" and card.scale.shown == "×7"


def test_the_scale_is_only_the_cards_for_a_shape(window):
    solved(window)
    tab, card = window.view, window.view.card
    assert card.scale.isVisibleTo(card) and tab.scale_action.isEnabled()
    tab.choose(STRESS)
    assert not card.scale.isVisibleTo(card) and not tab.scale_action.isEnabled()


def test_the_cards_selects_open_with_the_keyboard(window):
    solved(window)
    card = window.view.card
    for select, menu in ((card.quantity, card.menu), (card.scale, window.view.scale_menu)):
        assert select.focusPolicy() & Qt.FocusPolicy.TabFocus
        select.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(select, Qt.Key.Key_Return)
        assert menu.isVisible()
        menu.hide()
        QTest.keyClick(select, Qt.Key.Key_Space)
        assert menu.isVisible()
        menu.hide()


def test_the_card_stays_clear_of_the_cube_in_a_narrow_view_and_wraps(window):
    solved(window)
    window.choose_study(3)
    tab, card = window.view, window.view.card
    window.setMinimumSize(0, 0)
    tab.setFixedWidth(340)  # a narrow view: the card may be 212 px wide
    card.fit(10_000)
    one_row, one_line = card.width(), card.height()
    tab.place_overlays()  # as wide as the view allows
    assert card.x() + card.width() <= tab.cube.x() - 8 and card.width() <= tab.width() - 128
    assert card.width() < one_row and card.height() > one_line  # the controls wrap
    assert card.quantity.geometry().right() < card.width()
    assert card.scale.geometry().right() < card.width()


# ---- the cube ------------------------------------------------------------------------------

def face_point(view):
    return QPoint(*{"Left": (16, 30), "Front": (55, 56), "Top": (45, 14)}[view])


def test_the_cubes_faces_set_the_camera_and_a_press_off_every_face_does_nothing(window):
    window.new_example("Portal frame (2D)")
    tab, cube = window.view, window.view.cube
    for view in ("Front", "Top", "Left"):
        before = len(calls(window, "set_view"))
        QTest.mouseClick(cube, Qt.MouseButton.LeftButton, pos=face_point(view))
        assert calls(window, "set_view")[-1] == (view,) and tab.view == view
        assert len(calls(window, "set_view")) == before + 1
    before = len(calls(window, "set_view"))
    for corner in (QPoint(2, 2), QPoint(73, 2), QPoint(2, 73), QPoint(73, 73)):
        QTest.mouseClick(cube, Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseClick(cube, Qt.MouseButton.RightButton, pos=face_point("Front"))
    assert len(calls(window, "set_view")) == before
    assert [view for view, *_ in FACES] == ["Left", "Front", "Top"]


def test_enter_and_space_on_the_cube_give_the_isometric_view(window):
    window.new_example("Portal frame (2D)")
    tab, cube = window.view, window.view.cube
    assert cube.focusPolicy() & Qt.FocusPolicy.TabFocus
    tab.set_view("Top")
    cube.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(cube, Qt.Key.Key_Return)
    assert calls(window, "set_view")[-1] == ("3D",) and tab.view == "3D"
    tab.set_view("Top")
    QTest.keyClick(cube, Qt.Key.Key_Space)
    assert calls(window, "set_view")[-1] == ("3D",)
    assert cube.accessibleName().startswith("View cube: front, left and top faces visible")


def test_the_cube_does_not_turn_with_the_camera_and_stays_clear_of_the_legend(window):
    solved(window)
    tab, cube = window.view, window.view.cube
    drawn = cube.grab().toImage()
    tab.set_view("Top")
    tab.set_view("Side")
    again = cube.grab().toImage()
    assert drawn == again
    assert cube.geometry().bottom() < tab.legend.geometry().top()


def test_a_left_view_looks_along_x_from_the_minus_side(picture_window):
    window = picture_window
    window.new_example("Portal frame (2D)")
    tab = window.view
    tab.set_view("Left")
    camera = tab.viewport.plotter.renderer.GetActiveCamera()
    eye = np.array(camera.GetPosition()) - np.array(camera.GetFocalPoint())
    assert eye[0] < 0 and abs(eye[1]) < 1e-6 * abs(eye[0]) and abs(eye[2]) < 1e-6 * abs(eye[0])
    assert np.allclose(camera.GetViewUp(), (0, 0, 1), atol=1e-9)
    assert viz.VIEWS["Left"] == (0.0, 180.0) and "Left" not in views.CAMERAS


def test_the_ribbon_has_the_four_cameras_it_had_and_the_cube_the_fifth_view(window):
    assert list(window.view.camera_actions) == list(views.CAMERAS) == ["3D", "Front", "Top", "Side"]
    assert list(viz.VIEWS) == ["3D", "Front", "Top", "Side", "Left"]


# ---- VTK's own title ------------------------------------------------------------------------

def test_the_view_draws_no_title_of_its_own_but_a_saved_picture_keeps_it(
        picture_window, tmp_path):
    from PIL import Image

    window = solved(picture_window)
    tab = window.view
    tab.choose(MODES)
    renderer = tab.viewport.renderer
    assert renderer.title_text is False and not renderer._title.GetVisibility()
    ink = view_colours(window.look.name)["ink"]
    shot = tab.viewport.image
    from .pictures import rgb

    on_screen = rgb(shot)
    height, width, _ = on_screen.shape
    corner = (slice(0, int(0.12 * height)), slice(0, int(0.5 * width)))
    assert colour_mask(ink, on_screen[corner], 40).sum() < 5
    tab.save_image(tmp_path / "mode.png")
    saved = np.asarray(Image.open(tmp_path / "mode.png").convert("RGB"))
    assert saved.shape[:2] == on_screen.shape[:2]
    assert colour_mask(ink, saved[corner], 40).sum() > 25  # "Mode 1: ... Hz" and its note


# ---- a large model --------------------------------------------------------------------------

def test_on_20000_members_choosing_from_the_card_works_the_scene_out_no_more_than_the_ribbon(
        window, monkeypatch):
    """Quantities and scales chosen in the card work out no scene from the project again."""
    window.session.load(big(20_000))
    tab, card = window.view, window.view.card
    built = []
    real = viz.model_scene
    monkeypatch.setattr(viz, "model_scene", lambda project: built.append(1) or real(project))
    results = type("R", (), {"static": 1, "buckling": None, "notes": (),
                             "mesh": type("Mesh", (), {"element_count": 20_000})(),
                             "modal": type("M", (), {"frequencies": list(range(1, 31))})()})()
    made = []

    def sequence(results_, geometry, view, mode=0):
        made.append((view, mode))
        return stub_sequence("mode" if view == MODES else "static", 48, f"{view} {mode}")

    monkeypatch.setattr(rules, "sequence", sequence)
    geometry = type("G", (), {"size": 20_000.0})()
    started = time.perf_counter()
    tab.show_results(results, geometry, revision=1)
    tab.choose(DEFLECTED)
    assert card.isVisible() and card.text() == "Static — All loads"
    for name in ("Stress", "Displacement", "Stress", "Displacement"):
        choose_in_card(card, name)
    for text in ("×10", "×100", "Auto", "×1"):
        choose_scale_in_card(window, text)
    tab.choose(MODES)
    # as the session keeps them; the fake has no reports
    window.session._solved = dict.fromkeys((1, 2, 3), (results, window.session.revision))
    window.current_study = ids.MODAL
    window._show_studies()
    for mode in range(30):
        if mode:
            window.stepper.next.click()  # the stepper's own button, the whole path of a step
        assert card.text().startswith(f"Modal · Mode {mode + 1} of 30 · ")
    assert built == []
    assert len(made) == 2 + 30  # each result once, going back to a kept one makes none
    assert time.perf_counter() - started < 20


@pytest.mark.parametrize("show", [DEFLECTED, STRESS, MODES])
def test_the_cards_text_is_in_its_accessible_description(window, show):
    solved(window)
    window.view.choose(show)
    assert window.view.card.accessibleDescription() == window.view.card.text()

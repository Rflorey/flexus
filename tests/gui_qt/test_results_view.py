"""U5's behaviour, through the real widgets: the Results ribbon's quantities for each study,
the display (deformed, the ghost, labels, the scale, the items hidden), the viewport's tools,
the stepper in the bottom panel and playing a mode, with the keyboard, and what happens to
it when the project is replaced or solved again; and on a model of 20,000 members, that
choosing a quantity or stepping a mode doesn't work the scene out from the project again.
The window runs each analysis at once here (conftest.py's InlineJobRunner)."""

import time

import numpy as np
import pytest
from flexus.gui.qt.window import TABS
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import views as rules
from flexus.app import viz
from flexus.gui.qt import boot, views
from flexus.gui.qt.chrome import RibbonButton

from .test_browser_fixes import big
from . import allresults as ids
from .test_results3d import calls, drawn_result, solved

MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (rules.MODEL, rules.DEFLECTED, rules.STRESS,
                                             rules.MODES, rules.BUCKLING)


def names(window, study):
    """The quantities the ribbon offers while ``study`` is current: those not left off it."""
    window.choose_study(study)
    return [action.iconText() for action in window.view.quantity_actions.values()
            if action.isVisible()]


def test_each_study_offers_its_own_quantities_on_the_ribbon(window):
    solved(window)
    assert names(window, ids.STATIC) == ["Displacement", "Stress"]
    assert names(window, ids.MODAL) == ["Mode shape"]
    assert names(window, ids.BUCKLING) == ["Buckling shape"]
    page = window.ribbon.pages.widget(TABS.index("Results"))
    group = next(g for g in page.groups if g.title == "Result")
    shown = [b.defaultAction().iconText() for b in group.buttons if not b.isHidden()]
    assert shown == ["Buckling shape"]
    assert all(isinstance(b, RibbonButton) for b in group.buttons)


def test_a_quantity_is_off_where_its_study_has_no_results(window):
    window.new_example("Portal frame (2D)")
    for action in window.view.quantity_actions.values():
        assert not action.isEnabled()
    solved(window, "Cantilever beam")  # no compression, so no buckling shapes
    window.choose_study(3)
    assert not window.view.quantity_actions[BUCKLING].isEnabled()


def test_the_unfinished_commands_are_not_on_the_ribbon(window):
    page = window.ribbon.pages.widget(TABS.index("Results"))
    titles = [g.title for g in page.groups]
    assert titles == ["Result", "Display", "Export"]
    texts = {b.defaultAction().iconText() for g in page.groups for b in g.buttons}
    assert texts.isdisjoint({"Utilisation", "Reactions", "Contours", "Pick node", "Report"})
    assert {"Deformed", "Undeformed ghost", "Labels", "Scale", "Image", "CSV"} <= texts


def test_the_display_commands_reach_the_view(window):
    solved(window)
    tab = window.view
    tab.ghost_action.trigger()
    assert calls(window, "set_display")[-1] == (True, False, ())
    tab.deformed_action.trigger()
    assert calls(window, "set_display")[-1] == (False, False, ())
    tab.deformed_action.trigger()
    tab.ghost_action.trigger()
    tab.item_actions["supports"].trigger()
    tab.item_actions["loads"].trigger()
    assert calls(window, "set_display")[-1] == (True, True, ("loads", "supports"))
    tab.item_actions["supports"].trigger()
    assert calls(window, "set_display")[-1] == (True, True, ("loads",))
    was = tab.labels  # a small model starts labelled
    tab.labels_action.trigger()
    assert tab.labels is not was and calls(window, "set_labels")[-1] == (not was,)
    assert tab.item_actions["labels"].isChecked() is (not was)
    tab.item_actions["labels"].trigger()
    assert tab.labels is was and tab.labels_action.isChecked() is was
    tab.item_actions["undeformed"].trigger()
    assert not tab.ghost and not tab.ghost_action.isChecked()


def test_a_drawing_after_a_labels_choice_labels_the_result_too(window):
    solved(window)
    tab = window.view
    tab.set_labels(True)
    tab.choose(STRESS)
    assert window.view.viewport.calls[-1][0] == "show_result"
    assert window.view.viewport.result_labels is True
    tab.set_labels(False)
    tab.choose(DEFLECTED)
    assert window.view.viewport.result_labels is False


def test_the_tools_names_and_the_items_menu(window):
    tab = window.view
    window.session.load(__import__("flexus.app.templates", fromlist=["x"]).portal_frame())
    assert [a.text() for a in tab.items_menu.actions()] == [
        "Supports", "Loads", "Labels", "Undeformed model"]
    assert [a.isCheckable() for a in tab.items_menu.actions()] == [True] * 4
    assert tab.tools.items.accessibleName() == "Show or hide items"
    tab.tools.items.click()
    assert tab.items_menu.isVisible()
    tab.items_menu.hide()
    assert tab.tools.capture.accessibleName() == "Capture viewport image"


def test_the_legend_shows_for_a_result_with_colours_and_not_for_the_model(window):
    solved(window)
    tab = window.view
    assert tab.legend.isVisible() and tab.legend.heading == "Movement"
    tab.choose(STRESS)
    assert tab.legend.heading == "Stress" and tab.legend.unit == "MPa"
    assert tab.legend.accessibleName().startswith("Colour legend: Stress (MPa), ")
    tab.choose(MODEL)
    assert not tab.legend.isVisible() and tab.tools.isVisible()


def test_the_legend_takes_the_chosen_colour_scale(window):
    solved(window)
    before = window.view.legend.scale
    window.appearance.set_scale("plasma")
    assert window.view.legend.scale[0] == "plasma" != before[0]
    assert window.view.legend.scale == window.view.colors["scale"]


# ---- the stepper -------------------------------------------------------------------------

def test_the_stepper_steps_the_modes_and_agrees_with_the_browser_and_properties(window):
    solved(window)
    window.choose_study(2)
    stepper, tab = window.stepper, window.view
    assert tab.show == MODES and stepper.index == 0 and stepper.count > 3
    stepper.next.click()
    assert tab.modes[MODES] == 1 and stepper.index == 1
    assert stepper.words.detail.endswith("Hz")
    assert stepper.words.count_text == f"2 / {stepper.count}"
    stepper.track.setFocus()
    QTest.keyClick(stepper.track, Qt.Key.Key_Left)
    assert tab.modes[MODES] == 0
    stepper.next.setFocus()
    QTest.keyClick(stepper.next, Qt.Key.Key_Right)
    assert tab.modes[MODES] == 1
    stepper.previous.click()
    assert not stepper.previous.isEnabled()
    assert drawn_result(window)[1].title.startswith("Mode 1: ")
    # The Browser's result row and Properties follow the same mode.
    window.show_result(("mode", 2, 3))
    assert stepper.index == 2
    assert window.view.modes[MODES] == 2


def test_the_stepper_of_a_static_study_has_its_one_load_case_with_its_controls_off(window):
    solved(window)
    stepper = window.stepper
    assert stepper.words.noun == "Load case" and stepper.words.count_text == "1 / 1"
    assert stepper.words.detail == rules.LOAD_CASE
    assert not any(c.isEnabled() for c in (stepper.previous, stepper.play, stepper.next,
                                           stepper.track))
    assert stepper.accessibleName() == "Load case stepper (one load case, controls off)"
    assert stepper.previous.accessibleName() == "Previous load case"
    assert stepper.play.accessibleName() == "Play through load cases"


def test_the_steppers_controls_are_named_as_the_mockups_name_them(window):
    solved(window)
    window.choose_study(2)
    stepper = window.stepper
    assert stepper.previous.accessibleName() == "Previous mode"
    assert stepper.next.accessibleName() == "Next mode"
    assert stepper.play.accessibleName() == "Play through modes"
    assert stepper.track.accessibleName() == "Mode"
    assert stepper.track.accessibleDescription().startswith("Mode 1 of ")


def test_the_tab_order_runs_through_the_stepper_and_the_view_tools(window):
    stepper = window.stepper
    order = []
    widget = stepper.previous
    for _ in range(4):
        order.append(widget)
        widget = widget.nextInFocusChain()
    assert order == [stepper.previous, stepper.play, stepper.next, stepper.track]
    for control in (stepper.previous, stepper.play, stepper.next, stepper.track,
                    window.view.tools.capture, window.view.tools.buttons["fit"]):
        assert control.focusPolicy() in (Qt.FocusPolicy.TabFocus, Qt.FocusPolicy.StrongFocus)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def playing(window):
    solved(window)
    window.choose_study(2)
    clock = Clock()
    window.view.clock = clock
    return clock


def test_play_animates_the_mode_back_and_forth_and_pause_stops_it(window):
    clock = playing(window)
    tab, stepper = window.view, window.stepper
    stepper.play.click()
    assert tab.playing and stepper.playing and stepper.play.accessibleName() == "Pause"
    seen = []
    for step in range(1, 49):
        clock.now = step * views.PERIOD / 48
        tab._tick()
        seen.append(calls(window, "set_phase")[-1][0])
    assert seen[:3] == [1, 2, 3] and seen[-1] == 0
    amplitudes = tab._exaggerated[0].amplitudes
    assert amplitudes[24] < 0 < amplitudes[0]  # back and forth
    stepper.play.click()
    assert not tab.playing and stepper.play.accessibleName() == "Play through modes"
    count = len(calls(window, "set_phase"))
    clock.now += 1
    tab._tick()
    assert len(calls(window, "set_phase")) == count


def test_space_plays_and_pauses_from_any_control_of_the_stepper(window):
    playing(window)
    stepper, tab = window.stepper, window.view
    for control in (stepper.track, stepper.next):
        control.setFocus()
        QTest.keyClick(control, Qt.Key.Key_Space)
        assert tab.playing
        QTest.keyClick(control, Qt.Key.Key_Space)
        assert not tab.playing


def test_play_from_another_view_shows_the_mode_first_and_a_stepped_mode_keeps_playing(window):
    playing(window)
    tab, stepper = window.view, window.stepper
    tab.choose(MODEL)
    stepper.play.click()
    assert tab.show == MODES and tab.playing
    stepper.next.click()
    assert tab.playing and tab.modes[MODES] == 1
    window.choose_study(ids.STATIC)  # a shape of the load case: nothing to play
    tab.choose(STRESS)
    assert not tab.playing and not stepper.playing


@pytest.mark.parametrize("change", ["a new project", "a run", "an edit", "closing"])
def test_a_mode_playing_stops_cleanly_when_the_project_changes(window, change):
    playing(window)
    stepper, tab = window.stepper, window.view
    stepper.play.click()
    assert tab.playing
    if change == "a new project":
        window.new()
    elif change == "a run":
        window.run_all()
    elif change == "an edit":
        from .edits import edit
        edit(window)
    else:
        tab.close_viewport()
    assert not tab.playing and not tab._timer.isActive() and not stepper.playing
    tab._tick()  # a tick that was already on its way does nothing


def test_animation_draws_the_frame_the_clock_says_and_skips_frames_a_slow_draw_missed(window):
    """A draw that takes 0.5 s of a 2.4 s cycle is followed by the frame of that time, not by
    each frame it missed: the calls are for as many frames as there were looks, not ticks."""
    clock = playing(window)
    tab = window.view
    tab.play()
    drawn = []

    def slow(index):
        drawn.append(index)
        clock.now += 0.5

    tab.viewport.set_phase = slow
    for _ in range(6):
        clock.now += 0.1
        tab._tick()
    assert len(drawn) == 6 and clock.now == pytest.approx(6 * 0.6)
    assert max(np.diff(drawn)) > 10  # each jumped ahead by what the draw cost
    tab._tick()
    tab._tick()  # at once again, the same frame: not drawn twice
    assert len(drawn) <= 8


# ---- a large model -----------------------------------------------------------------------

def stub_sequence(kind, frames, title):
    return viz.FrameSequence(kind, title, None, "Stress (MPa)", (0.0, 1.0),
                             displacement=np.zeros((2, 3)), segment_values=np.array([0.5]),
                             amplitudes=np.cos(2 * np.pi * np.arange(frames) / frames),
                             periodic=kind == "mode", peak=1.0)


def test_on_20000_members_choosing_and_stepping_dont_work_the_scene_out_again(
        window, monkeypatch):
    """The scene is made once for the project, not for each quantity, mode or display."""
    window.session.load(big(20_000))
    tab = window.view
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
    for show in (DEFLECTED, STRESS, MODES):
        tab.choose(show)
    # The stepper's own button, which asks the window, which has the view show the mode and the
    # Browser and Properties list it: the whole path of a step, not the tab's alone.
    # as the session keeps them; the fake has no reports
    window.session._solved = dict.fromkeys((1, 2, 3), (results, window.session.revision))
    window.current_study = ids.MODAL
    window._show_studies()
    for mode in range(1, 30):
        assert window.stepper.next.isEnabled()
        window.stepper.next.click()
        assert tab.modes[MODES] == mode
    assert not window.stepper.next.isEnabled()
    for action in (tab.deformed_action, tab.ghost_action, tab.labels_action):
        action.trigger()
    tab.item_actions["supports"].trigger()
    tab.set_scale_text("10")
    assert built == []
    assert len(made) == 2 + 30  # each result once; going back to a kept one makes none
    assert time.perf_counter() - started < 20


# ---- the Qt warning ----------------------------------------------------------------------

def test_the_harmless_icc_warning_is_switched_off_and_the_persons_rules_kept():
    assert boot.logging_rules({}) == "qt.gui.icc=false"
    assert boot.logging_rules({"QT_LOGGING_RULES": "qt.qpa.*=true"}) == (
        "qt.gui.icc=false;qt.qpa.*=true")
    # Theirs come last, so a rule of theirs for the same category wins.
    assert boot.logging_rules({"QT_LOGGING_RULES": "qt.gui.icc=true"}).endswith(
        ";qt.gui.icc=true")


def test_the_stepping_rule_names_modes_and_the_one_load_case():
    assert rules.stepping(None, DEFLECTED) == ("load case", 1, 0, "All loads")
    assert rules.stepping(None, MODES) == ("mode", 0, 0, "")


def test_a_saved_picture_keeps_the_colour_bar_that_the_window_draws_over_the_view(
        picture_window, tmp_path, dialogs):
    """The view's own picture has none (the legend is over it), a picture saved to a file
    has the bar, there being no window to draw one over it."""
    from PIL import Image

    from .pictures import look_scale, pixels_of

    window = solved(picture_window)
    viewport = window.view.viewport
    assert viewport.renderer.colour_bar is False
    path = tmp_path / "shape.png"
    window.view.save_image(path)
    saved = np.asarray(Image.open(path).convert("RGB"))
    right = saved[:, int(0.84 * saved.shape[1]):]
    scale = look_scale(window.look.name)
    assert pixels_of(scale[0], right, tolerance=20) > 50
    assert pixels_of(scale[-1], right, tolerance=20) > 50


def test_a_frame_already_drawn_is_not_drawn_again_by_the_next_look_at_the_clock(window):
    clock = playing(window)
    tab = window.view
    tab.play()
    clock.now = 0.5
    tab._tick()
    tab._tick()
    tab._tick()
    assert len(calls(window, "set_phase")) == 1
    clock.now = 0.6
    tab._tick()
    assert len(calls(window, "set_phase")) == 2


def test_play_goes_on_from_the_frame_it_was_paused_at(window):
    clock = playing(window)
    tab = window.view
    tab.play()
    clock.now = 0.5
    tab._tick()
    paused = tab.phase
    assert paused > 0
    tab.pause()
    clock.now = 9.0  # a long while later
    tab.play()
    count = len(calls(window, "set_phase"))
    tab._tick()  # still the frame it stopped at: nothing to draw
    assert len(calls(window, "set_phase")) == count and tab.phase == paused

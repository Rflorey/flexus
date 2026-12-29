"""Force diagrams on the 3D view, through the real widgets (U5b): choosing each of the six
forces from the Results ribbon's Forces menu and from the study card, the one choice they and
Displacement and Stress make, the diagram key and its scale, the peak labels, switching study,
solving again and a new project, the stepper with a static case, selecting a study in the
Browser by mouse and by keyboard, Capture image with a diagram, and choosing a force on a
model of 20,000 members. The window runs each analysis at once here (conftest.py's
InlineJobRunner); the 3D view is a NullViewport unless a test says it is the picture view.
"""

import time
from types import SimpleNamespace

import numpy as np
import pytest
from flexus.gui.qt.window import TABS
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from flexus.app import diagrams
from flexus.app import views as rules
from flexus.app.results import Results

from . import allresults as ids
from .allresults import all_results
from .pictures import colour_mask, rgb
from .test_browser import LEFT, click, current_key, key as press
from .test_browser_fixes import big
from .test_results3d import calls, solved
from .test_study_card import choose_in_card

FORCES = rules.FORCES
MY = "Bending moment My"


def shown_diagram(window):
    """The diagram the view was last asked to draw: its force's key, scale and the Diagram."""
    [scene, diagram, view, labels] = calls(window, "show_diagram")[-1]
    return diagram


def roomy(window):
    """The window at the mockups' size, so the 3D view has the room its labels need."""
    window.setMinimumSize(0, 0)
    window.resize(1440, 900)
    window.reset_layout()
    QTest.qWait(20)
    return window


def choose_from_ribbon(window, name):
    """Open the Forces menu of the Results ribbon and click ``name`` in it, as a person does."""
    tab = window.view
    page = window.ribbon.pages.widget(TABS.index("Results"))
    buttons = {b.defaultAction().iconText(): b for group in page.groups
               for b in group.buttons if not b.isHidden()}
    menu = buttons["Forces"].menu()
    assert menu is tab.forces_menu
    menu.popup(QPoint(20, 20))
    [action] = [a for a in menu.actions() if a.text() == name]
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
    menu.hide()


# ---- choosing a force --------------------------------------------------------------------

def test_the_ribbon_offers_forces_as_one_button_with_the_mockups_menu_of_six(window):
    solved(window)
    tab = window.view
    assert tab.forces_action.isVisible() and tab.forces_action.isEnabled()
    assert tab.forces_action.iconText() == "Forces" and tab.forces_menu.menuAction() is (
        tab.forces_action)
    entries = [(a.text() if not a.isSeparator() else "-") for a in tab.forces_menu.actions()]
    assert entries == ["Axial force N", "Shear Vy", "Shear Vz", "-", "Torsion T", "-",
                       "Bending moment My", "Bending moment Mz"]
    assert not tab.forces_action.isChecked()
    assert all(not a.isChecked() for a in tab.force_actions.values())


@pytest.mark.parametrize("name", FORCES)
def test_choosing_each_force_in_the_ribbon_draws_its_diagram_and_says_so(window, name):
    solved(window)
    tab = window.view
    choose_from_ribbon(window, name)
    assert tab.show == name
    diagram = shown_diagram(window)
    assert diagram.force.name == name and tab._diagram is diagram
    assert tab.forces_action.isChecked() and tab.force_actions[name].isChecked()
    assert [n for n, a in tab.force_actions.items() if a.isChecked()] == [name]
    assert not any(a.isChecked() for a in tab.quantity_actions.values())
    # The study card says what is shown, in the mockup's words, and the key replaces the legend.
    card = tab.card
    assert card.isVisible() and card.text() == "Static — All loads"
    assert card.quantity.shown == name and card.quantity.icon == "forces"
    assert card.scale.isVisible() and card.scale_label == "Scale"
    assert card.scale.shown == diagrams.per_metre_text(diagram.force, diagram.per_metre)
    assert tab.key.isVisible() and not tab.legend.isVisible()
    assert tab.key.accessibleName() == diagrams.key_texts(
        diagram.force, diagram.per_metre, diagram.peak == 0)[6]
    # Choosing it again, in the menu, shows the model again.
    tab.force_actions[name].trigger()
    assert tab.show == rules.MODEL and not tab.key.isVisible() and not tab.card.isVisible()


@pytest.mark.parametrize("name", FORCES)
def test_choosing_each_force_in_the_card_does_the_same_as_the_ribbon(window, name):
    solved(window)
    tab = window.view
    tab.choose(rules.DEFLECTED)
    assert tab.card.quantity.options == ["Displacement", "Stress", *FORCES]
    choose_in_card(tab.card, name)
    assert tab.show == name and shown_diagram(window).force.name == name
    assert tab.forces_action.isChecked() and tab.force_actions[name].isChecked()
    assert tab.card.quantity.shown == name


def test_forces_and_the_other_quantities_are_one_choice(window):
    solved(window)
    tab = window.view
    everything = [*tab.quantity_actions.values(), *tab.force_actions.values()]
    for show in (rules.DEFLECTED, MY, rules.STRESS, "Axial force N", rules.DEFLECTED):
        tab.choose(show)
        assert [a for a in everything if a.isChecked()] == [
            tab.quantity_actions[show] if show in tab.quantity_actions
            else tab.force_actions[show]], show
        assert tab.forces_action.isChecked() == (show in FORCES), show
    # A force is a result of the static study: another study's view has none to show.
    window.choose_study(2)
    with pytest.raises(ValueError, match="no 'Bending moment My' to show"):
        tab.choose(MY)


def test_the_forces_are_not_offered_where_there_are_no_static_results(window):
    window.new_example("Portal frame (2D)")
    tab = window.view
    assert not tab.forces_action.isEnabled()
    with pytest.raises(ValueError):
        tab.choose(MY)
    solved(window)
    assert tab.forces_action.isEnabled() and tab.forces_action.isVisible()
    window.choose_study(2)  # the modal study's quantities are its mode shapes
    assert not tab.forces_action.isVisible()
    assert "Axial force N" not in tab.card.quantity.options


# ---- the key and its scale ---------------------------------------------------------------

def test_the_key_says_the_forces_name_unit_and_signs_as_the_mockup_does(window):
    solved(roomy(window))
    tab = window.view
    tab.choose(MY)
    key = tab.key
    assert key.texts[:5] == ("Bending moment M", "y", "kN·m", "Sagging +", "Hogging −")
    assert key.accessibleName().startswith(
        "Diagram key: Bending moment My in kN·m. Sagging is positive, hogging is negative. "
        "Scale: 1 m = ")
    tab.choose("Axial force N")
    assert key.texts[2:5] == ("kN", "Tension +", "Compression −")
    assert key.accessibleName().startswith(
        "Diagram key: Axial force N in kN. Tension is positive, compression is negative.")
    # Its place: 12 px from the view's right and foot, as the mockup has it.
    assert key.width() == 156
    assert key.x() == tab.width() - 156 - 12 and key.y() == tab.height() - key.height() - 12


def test_the_scale_is_changed_from_the_card_and_from_the_key(window):
    solved(window)
    tab = window.view
    tab.choose(MY)
    auto = shown_diagram(window).per_metre
    assert tab.diagram_scale == "Auto"
    # From the card's Scale: Auto, then the round scales around the one Auto chose.
    QTest.mouseClick(tab.card.scale, LEFT)
    menu = tab._diagram_menu
    assert menu.isVisible()
    texts = [a.text() for a in menu.actions()]
    assert texts[0] == "Auto" and texts[1:] == [
        diagrams.per_metre_text(diagrams.force_named("My"), v) for v in diagrams.presets(auto)]
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Auto"]
    [bigger] = [a for a in menu.actions() if a.text() == texts[-1]]
    bigger.trigger()
    menu.hide()
    diagram = shown_diagram(window)
    assert diagram.per_metre == diagrams.presets(auto)[-1] > auto
    assert tab.card.scale.shown == texts[-1] == tab.key.texts[5]
    assert tab.key.accessibleName().endswith(f"Scale: {texts[-1]}")
    assert tab._diagram is diagram and tab.diagram_scale == f"{diagram.per_metre:g}"
    # The smaller scale draws a smaller diagram: the same values at the same points, a quarter
    # the ordinates (to the nearest round scale).
    n = len(diagram.points) // 2
    drawn = np.linalg.norm(diagram.points[n:] - diagram.points[:n], axis=1).max()
    assert drawn == pytest.approx(diagram.peak / diagram.per_metre)
    # From the key: pressing its scale opens the same menu, and Auto goes back to Auto's.
    QTest.mouseClick(tab.key, LEFT, pos=tab.key.scale_rect().center())
    assert tab._diagram_menu.isVisible()
    assert [a.text() for a in tab._diagram_menu.actions() if a.isChecked()] == [texts[-1]]
    [automatic] = [a for a in tab._diagram_menu.actions() if a.text() == "Auto"]
    automatic.trigger()
    tab._diagram_menu.hide()
    assert shown_diagram(window).per_metre == auto and tab.diagram_scale == "Auto"
    # Pressing the key anywhere else does nothing.
    QTest.mouseClick(tab.key, LEFT, pos=QPoint(20, 20))
    assert not tab._diagram_menu.isVisible()


def test_a_scale_is_kept_for_the_force_it_was_chosen_for_and_anything_odd_is_auto(window):
    solved(window)
    tab = window.view
    tab.choose(MY)
    tab.set_diagram_scale("5")
    assert shown_diagram(window).per_metre == 5.0
    tab.choose("Shear Vz")  # another force has its own sizes, so Auto sizes it
    assert tab.diagram_scale == "Auto"
    for odd in ("0", "-3", "abc", "", "nan", "inf"):
        tab.set_diagram_scale("5")
        tab.set_diagram_scale(odd)
        assert tab.diagram_scale == "Auto", odd
    tab.set_diagram_scale(" 2.5 ")
    assert shown_diagram(window).per_metre == 2.5 and tab.diagram_scale == "2.5"
    assert tab.card.scale.shown == "1 m = 2.5 kN"


def test_a_diagram_is_worked_out_once_for_its_force_and_scale(window, monkeypatch):
    solved(window)
    tab = window.view
    built = []
    real = diagrams.build
    monkeypatch.setattr(diagrams, "build", lambda *a: built.append(a[1].key) or real(*a))
    stacks = []
    real_stack = diagrams.stack
    monkeypatch.setattr(diagrams, "stack", lambda *a: stacks.append(1) or real_stack(*a))
    for show in (MY, "Axial force N", MY, "Axial force N", MY):
        tab.choose(show)
    tab.set_diagram_scale("5")
    tab.set_diagram_scale("Auto")
    assert built == ["My", "N", "My"] or built == ["My", "N", "My", "My"][:len(built)]
    assert built.count("N") == 1 and len(stacks) == 1
    tab.item_actions["supports"].trigger()  # a display change doesn't work anything out again
    tab.set_labels(True)
    assert len(built) == 3 and len(stacks) == 1


# ---- the peak labels ---------------------------------------------------------------------

def label_rects(tab):
    return [label.geometry() for label in tab.peaks if not label.isHidden()]


def test_the_largest_peaks_are_labelled_with_their_values_and_none_lies_over_another(window):
    solved(roomy(window))
    tab = window.view
    tab.choose(MY)
    shown = [label for label in tab.peaks if not label.isHidden()]
    assert 2 <= len(shown) <= diagrams.LABELS
    texts = [label.texts for label in shown]
    assert texts[0] == ("2", "−39.53", "kN·m")         # the beam's hogging at its joint
    assert ("2", "+38.64", "kN·m") in texts            # and its sag between its ends
    rects = label_rects(tab)
    for i, a in enumerate(rects):
        assert tab.rect().contains(a)
        for b in rects[i + 1:]:
            assert not a.intersects(b), (a, b)
        for card in (tab.card, tab.key, tab.cube, tab.tools):
            assert not a.intersects(card.geometry()), (a, card)
    # Each label's dot is on the tip of the diagram it labels, in the view's own pixels.
    diagram = shown_diagram(window)
    origin = tab.viewport.widget.mapTo(tab, QPoint(0, 0))
    for label in shown:
        peak = next(p for p in diagram.peaks if str(p.member) == label.texts[0]
                    and diagrams.signed(p.value) == label.texts[1])
        at, _ = tab.viewport.project(peak.point.reshape(1, 3))
        dot = label.geometry().topLeft() + label._anchor.toPoint()
        assert abs(dot.x() - (at[0][0] + origin.x())) <= 1 and abs(
            dot.y() - (at[0][1] + origin.y())) <= 1, label.texts


def test_the_labels_follow_the_camera_and_only_move_when_it_moves(window):
    solved(roomy(window))
    tab = window.view
    tab.choose(MY)
    before = label_rects(tab)
    puts = []
    real = type(tab.peaks[0]).put
    type(tab.peaks[0]).put = lambda self, *args: puts.append(args) or real(self, *args)
    try:
        tab.viewport.rendered.emit()
        assert label_rects(tab) == before and puts == []  # nothing moved: nothing repainted
    finally:
        type(tab.peaks[0]).put = real
    tab.viewport.project = lambda points: (  # the model seen from further away
        np.column_stack([300 + 10 * np.asarray(points)[:, 0], 200 - 10 * np.asarray(points)[:, 2]]),
        np.zeros(len(points)))
    tab.viewport.rendered.emit()
    assert label_rects(tab) != before


def test_the_labels_go_with_the_diagram(window):
    solved(roomy(window))
    tab = window.view
    tab.choose(MY)
    assert label_rects(tab)
    tab.choose(rules.STRESS)
    assert label_rects(tab) == []
    tab.choose("Shear Vy")  # a planar frame has no out-of-plane shear: nothing to label
    assert label_rects(tab) == [] and shown_diagram(window).peaks == []
    window.new_example("Cantilever beam")
    assert label_rects(tab) == []


# ---- switching study, solving again, a new project ---------------------------------------

def test_switching_study_solving_again_and_a_new_project(window):
    solved(window)
    tab = window.view
    tab.choose(MY)
    first = shown_diagram(window)
    window.choose_study(2)
    assert tab.show == rules.MODES and not tab.key.isVisible() and tab.legend.isVisible()
    assert label_rects(tab) == []
    window.choose_study(1)
    assert tab.show == rules.DEFLECTED and not tab.key.isVisible()
    tab.choose(MY)
    assert tab.key.isVisible() and not tab.legend.isVisible()
    window.run_all()                     # solved again: the same numbers, new arrays
    again = shown_diagram(window)
    assert again is not first and tab.show == MY and tab._diagram is again
    assert again.peak == first.peak
    window.new_example("Cantilever beam")     # another project: the model, with no diagram
    assert tab.show == rules.MODEL and not tab.key.isVisible() and not tab.card.isVisible()
    assert tab._diagram is None and not tab.forces_action.isEnabled()
    solved(window, "Cantilever beam")
    tab.choose(MY)
    assert shown_diagram(window).peak == pytest.approx(30.0)  # P L, the root's moment
    assert shown_diagram(window).peaks[0].value == pytest.approx(-30.0)  # hogging, negative


def test_an_edit_gives_way_to_the_model(window):
    solved(window)
    tab = window.view
    tab.choose(MY)
    window.session.mark_changed()
    window.view.refresh(window.session.project)
    assert tab.show == rules.MODEL and not tab.key.isVisible() and label_rects(tab) == []


def test_the_stepper_with_a_static_case_has_one_load_case_and_nothing_to_step_to(window):
    solved(window)
    tab = window.view
    tab.choose(MY)
    stepper = window.stepper
    assert not stepper.previous.isEnabled() and not stepper.next.isEnabled()
    assert not stepper.play.isEnabled()
    assert stepper.words.detail == "All loads"
    steps = rules.stepping(all_results(window), MY)
    assert steps == ("load case", 1, 0, "All loads")
    window._play_toggled(True)          # as if Play were pressed: it has nothing to play
    assert tab.show == MY and not tab.playing


# ---- the Browser's studies -----------------------------------------------------------------

def study_key(sid):
    return ("study", sid)


def test_clicking_a_study_row_selects_it_and_properties_lists_its_analysis(qtbot, window):
    solved(window)
    window.select(("member", 2))
    assert window.view.selection == ("member", 2)
    assert window.selected.isVisible() and window.selected.text() == "1 member selected"
    click(qtbot, window, study_key(ids.MODAL))
    assert window.selection == ("study", 2) and window.current_study == 2
    # It joins the shared selection: the 3D view's mark and the status bar's count go.
    assert window.view.selection is None
    assert not window.selected.isVisible() and window.selected.text() == ""
    doc = window.properties_panel.doc
    assert doc.kind == "study" and doc.title.startswith("Modal")
    assert [s.title for s in doc.sections][:3] == ["Analysis", "Run info", "Results"]
    assert {line.label: line.values for line in doc.sections[0].lines}["Type"][0] == "Modal"
    run = {line.label: line for line in doc.sections[1].lines}
    assert run["Status"].values == ("Finished",) and run["Status"].note.startswith("in ")
    assert "Ran" in run
    # Another study, and then something in the model again.
    click(qtbot, window, study_key(ids.STATIC))
    assert window.selection == ("study", 1)
    assert window.properties_panel.doc.title.startswith("Static")
    window.select(("member", 1))
    assert window.properties_panel.doc.kind == "member"


def test_a_study_row_is_selected_from_the_keyboard_too(qtbot, window):
    solved(window)
    tree = window.browser_panel.tree
    tree.setFocus()
    tree.setCurrentIndex(window.browser_panel.model.index_of(study_key(ids.BUCKLING)))
    press(window, Qt.Key.Key_Return)
    assert window.selection == ("study", 3) and window.current_study == (
        ids.BUCKLING)
    assert window.properties_panel.doc.kind == "study"
    tree.setCurrentIndex(window.browser_panel.model.index_of(study_key(ids.MODAL)))
    press(window, Qt.Key.Key_Space)
    assert window.selection == ("study", 2)
    assert current_key(window) == study_key(ids.MODAL)
    # Selecting in the 3D view and then a study again: one selection at a time.
    window.view.picked.emit(("member", 3))
    assert window.selection == ("member", 3)
    press(window, Qt.Key.Key_Return)
    assert window.selection == ("study", 2) and window.view.selection is None


def test_selecting_a_study_before_it_has_results_lists_what_it_says_instead(qtbot, window):
    window.new_example("Portal frame (2D)")
    click(qtbot, window, study_key(ids.STATIC))
    doc = window.properties_panel.doc
    assert doc.kind == "study" and doc.sections
    assert window.view.selection is None


# ---- Capture image -------------------------------------------------------------------------

class Words:
    """What a saved picture's renderer wrote on it: its caption, and the labels of its peaks."""

    def __init__(self, monkeypatch):
        from flexus.gui.qt import render3d

        self.caption, self.labels, self.inside = [], [], False
        draw = render3d.SceneRenderer._draw_diagram_words
        words = self

        def drawing(renderer, diagram):
            words.inside = True
            try:
                draw(renderer, diagram)
            finally:
                words.inside = False
            words.caption += [a.GetInput() for a in renderer.actors("legend")
                              if hasattr(a, "GetInput") and a.GetInput()]

        monkeypatch.setattr(render3d.SceneRenderer, "_draw_diagram_words", drawing)
        add = render3d.pv.Plotter.add_point_labels

        def adding(plotter, points, labels, *args, **kwargs):
            if words.inside:  # the diagram's peaks, not the nodes' and members' numbers
                words.labels.append(list(labels))
            return add(plotter, points, labels, *args, **kwargs)

        monkeypatch.setattr(render3d.pv.Plotter, "add_point_labels", adding)


def test_capture_image_saves_the_diagram_with_its_caption_and_peaks(
        picture_window, dialogs, tmp_path, monkeypatch):
    window = solved(picture_window)
    tab = window.view
    tab.choose(MY)
    words = Words(monkeypatch)
    target = tmp_path / "diagram.PNG"
    dialogs.answers.append(("save_path", str(target)))
    window.save_image()
    image = QImage(str(target))
    assert not image.isNull() and image.width() > 300
    pixels = rgb(image).astype(int)
    colours = window.look.theme
    for token in ("diagPos", "diagNeg"):
        # The outline is drawn opaque in the look's colour, and both signs are on the portal.
        assert colour_mask(colours.color(token).hex, pixels, 24).sum() > 50, token
    assert window.view.picture_name() == "bending moment my"
    # The renderer that drew the saved picture said what the diagram is, as the window does with
    # its key.
    assert tab.viewport.renderer.diagram is tab._diagram
    # and wrote its caption and its peaks' values on the picture: with those left out, it
    # would still have the diagram.
    assert words.caption == [diagrams.caption(tab._diagram).replace(". ", ".\n", 1)]
    assert len(words.labels) == 1 and words.labels[0] and all(
        ": " in label for label in words.labels[0])


def test_capture_image_writes_the_caption_and_the_peaks_the_screen_labels(
        picture_window, dialogs, tmp_path, monkeypatch):
    window = solved(picture_window)
    window.setMinimumSize(0, 0)
    window.resize(1440, 900)
    window.reset_layout()
    tab = window.view
    place = diagrams.place

    def no_room_for_the_first(*args, **kwargs):  # as where a card is in the largest peak's way
        placed = place(*args, **kwargs)
        return [None, *placed[1:]]

    monkeypatch.setattr(diagrams, "place", no_room_for_the_first)
    tab.choose(MY)
    on_screen = [(label.texts[0], label.texts[1]) for label in tab.peaks if not label.isHidden()]
    largest = [(str(p.member), diagrams.signed(p.value))
               for p in tab._diagram.peaks[:diagrams.LABELS]]
    assert on_screen and on_screen != largest
    words = Words(monkeypatch)
    dialogs.answers.append(("save_path", str(tmp_path / "diagram.png")))
    window.save_image()
    assert words.caption == [diagrams.caption(tab._diagram).replace(". ", ".\n", 1)]
    [labels] = words.labels
    assert labels == [f"{member}: {value}" for member, value in on_screen]


# ---- 20,000 members ----------------------------------------------------------------------

def bare_mesh(members):
    """What the window asks of the mesh that results of ``big(members)`` come with, one element to
    a member. The real one takes seconds to build."""
    project = big(members)
    return SimpleNamespace(
        element_count=members, nodes=[], supports=[],
        model=SimpleNamespace(nodes=project.nodes, beams={
            ("e", mid, 0): SimpleNamespace(roll=0.0) for mid in project.members}),
        chains={mid: [member.start, member.end] for mid, member in project.members.items()},
        elements={mid: [("e", mid, 0)] for mid in project.members})


def fake_results(members, stations=33):
    """Results of ``big(members)`` for the tab to show: only the diagrams."""
    rng = np.random.default_rng(5)
    x = np.linspace(0.0, 1.0, stations)
    diagram = {key: rng.normal(size=stations) * 1e3 for key in ("N", "Vy", "Vz", "T", "My", "Mz")}
    static = SimpleNamespace(diagrams={mid: {"x": x, **diagram} for mid in range(1, members + 1)},
                             peak_stress={}, displacements={}, reactions={})
    return Results(bare_mesh(members), static)


def test_on_20000_members_choosing_a_force_takes_well_under_a_second(window):
    window.session.load(big(20_000))
    tab = window.view
    tab.show_results(fake_results(20_000), SimpleNamespace(size=20_000.0), revision=1)
    started = time.perf_counter()
    tab.choose(MY)
    first = time.perf_counter() - started
    assert first < 1.0, first   # including stacking every member's diagrams, once
    diagram = shown_diagram(window)
    assert len(diagram.points) <= 2 * (diagrams.STATION_BUDGET + 2 * 20_000)
    for name in FORCES:
        started = time.perf_counter()
        tab.choose(name)
        assert time.perf_counter() - started < 0.7, name
    started = time.perf_counter()
    tab.set_diagram_scale("50")           # a new scale builds the arrays again, nothing else
    assert time.perf_counter() - started < 0.7
    started = time.perf_counter()
    tab.set_diagram_scale("50")           # the same one again is kept
    tab.choose(MY)
    assert time.perf_counter() - started < 0.7


def test_the_renderer_builds_a_20000_member_diagram_once_as_four_objects(window):
    import pyvista as pv

    from flexus.app import viz
    from flexus.gui.qt.render3d import SceneRenderer

    window.session.load(big(20_000))
    project = window.session.project
    scene = viz.model_scene(project)
    results = fake_results(20_000)
    stacked = diagrams.stack(results.mesh, results.static)
    plotter = pv.Plotter(off_screen=True, window_size=(300, 200))
    try:
        renderer = SceneRenderer(plotter)
        started = time.perf_counter()
        diagram = diagrams.build(stacked, diagrams.force_named("My"))
        built = time.perf_counter() - started
        started = time.perf_counter()
        renderer.show_diagram(scene, diagram)
        drawn = time.perf_counter() - started
        assert built < 0.7 and drawn < 0.7, (built, drawn)
        assert len(renderer.actors("diagram")) == 3  # fill, hatching, outline: not one per member
    finally:
        plotter.close()


# ---- the review's fixes (U5b) ------------------------------------------------------------

def test_opening_the_scale_menu_again_and_again_makes_no_new_menus(window):
    from PySide6.QtWidgets import QMenu

    solved(window)
    tab = window.view
    tab.choose(MY)
    QTest.mouseClick(tab.card.scale, LEFT)
    tab._diagram_menu.hide()
    before = len(tab.findChildren(QMenu))
    for _ in range(10):
        QTest.mouseClick(tab.card.scale, LEFT)
        tab._diagram_menu.hide()
        QTest.mouseClick(tab.key, LEFT, pos=tab.key.scale_rect().center())
        tab._diagram_menu.hide()
    assert len(tab.findChildren(QMenu)) == before


def test_a_force_that_is_zero_everywhere_has_a_key_and_card_with_no_scale(window):
    solved(roomy(window))
    tab = window.view
    tab.choose(MY)
    size, at = tab.key.size(), tab.key.pos()
    assert tab.card.scale.isEnabled() and not tab.key.zero
    tab.choose("Torsion T")  # a planar frame has no torsion
    diagram = shown_diagram(window)
    assert diagram.peak == 0 and diagram.peaks == []
    key = tab.key
    assert key.isVisible() and key.zero
    assert key.texts[:3] == ("Torsion T", "", "kN·m") and key.texts[3] == diagrams.ZERO_TEXT
    assert key.accessibleName() == "Diagram key: Torsion T in kN·m. Zero everywhere in this case."
    assert key.size() == size and key.pos() == at  # the key as the mockup lays it out
    assert key.scale_rect().isEmpty()
    # Nothing in the key but the title, the unit and the muted line: no sign's swatch, no scale.
    pixels = rgb(key.grab().toImage()).astype(int)
    for token in ("diagPos", "diagNeg"):
        assert colour_mask(window.look.theme.color(token).hex, pixels, 24).sum() == 0, token
    lower = pixels[key.tops()[4]:-4, 4:-4]  # from where the rule stood, inside the border
    assert np.abs(lower - lower[0, 0]).max() <= 6  # one flat colour: no rule, label or glyph
    # The card shows its Scale, which can't be chosen from; pressing the key opens no menu.
    assert tab.card.scale.isVisibleTo(tab.card) and not tab.card.scale.isEnabled()
    QTest.mouseClick(tab.key, LEFT, pos=QPoint(40, key.height() - 30))
    QTest.mouseClick(tab.card.scale, LEFT)
    assert not tab._diagram_menu.isVisible()
    tab.choose(MY)  # and the next force has them again
    assert tab.card.scale.isEnabled() and not tab.key.zero and tab.key.scale_rect().isValid()


def test_loads_cant_be_shown_or_hidden_while_a_force_is_shown_and_leave_no_room(window):
    from flexus.app import viz
    from flexus.gui.qt.render3d import SceneRenderer
    import pyvista as pv

    solved(window)
    tab = window.view
    loads = tab.item_actions["loads"]
    assert loads.isEnabled()
    tab.choose(MY)
    assert not loads.isEnabled()
    tab.choose(rules.DEFLECTED)
    assert loads.isEnabled()
    tab.choose("Axial force N")
    assert not loads.isEnabled()
    tab.choose(rules.MODEL)
    assert loads.isEnabled()
    # Zoom to fit leaves no room for arrows that aren't drawn.
    scene = viz.model_scene(window.session.project)
    assert scene.loads
    results = all_results(window)
    stacked = diagrams.stack(results.mesh, results.static)
    diagram = diagrams.build(stacked, diagrams.force_named("My"))
    plotter = pv.Plotter(off_screen=True, window_size=(300, 200))
    try:
        renderer = SceneRenderer(plotter)
        renderer.show_diagram(scene, diagram)
        curves = len(diagram.points) - diagram.feet
        assert curves and len(renderer._extent()) == len(scene.nodes) + curves
        renderer.show_model(scene)
        ends = 2 * sum(len(arrows.tails) for arrows in scene.loads)
        assert ends and len(renderer._extent()) == len(scene.nodes) + ends
    finally:
        plotter.close()


def test_the_peak_chips_are_measured_once_for_a_diagram_not_at_every_frame(window, monkeypatch):
    from flexus.gui.qt.diagramcards import PeakLabel

    solved(roomy(window))
    tab = window.view
    measured = []
    real = PeakLabel.chip_size
    monkeypatch.setattr(PeakLabel, "chip_size", lambda self: measured.append(self.texts) or
                        real(self))
    tab.choose(MY)
    first = len(measured)
    assert first >= 1
    tab.viewport.project = lambda points: (  # the camera moves: the labels are placed again
        np.column_stack([300 + 10 * np.asarray(points)[:, 0], 200 - 10 * np.asarray(points)[:, 2]]),
        np.zeros(len(points)))
    for _ in range(3):
        tab.viewport.rendered.emit()
    assert len(measured) == first
    tab.choose("Axial force N")  # another diagram is measured
    assert len(measured) > first


def select(tab, kind, key):
    """Select as the tables or a click do, and let the view be drawn, which labels it."""
    tab.highlight(kind, key)
    tab.viewport.rendered.emit()


def test_the_selected_member_is_tagged_over_its_middle_with_or_without_a_diagram(window):
    solved(roomy(window))
    tab = window.view
    tag = tab.tag
    assert tag.isHidden()
    project = window.session.project
    m = project.members[2]
    middle = (np.asarray(project.nodes[m.start]) + np.asarray(project.nodes[m.end])) / 2
    for show in (rules.MODEL, MY):
        tab.choose(show)
        select(tab, "member", 2)
        assert tag.isVisible() and tag.text == "2"
        assert tag.accessibleName() == "Selected member 2"
        # Over the middle: the member's middle, a stem 26 px up it, and the chip, 20 high and
        # centred, on the stem's end.
        origin = tab.viewport.widget.mapTo(tab, QPoint(0, 0))
        at, _ = tab.viewport.project(middle.reshape(1, 3))
        ax, ay = at[0][0] + origin.x(), at[0][1] + origin.y()
        chip, stem = tag._chip.translated(tag.pos().x(), tag.pos().y()), tag._stem().translated(
            tag.pos().x(), tag.pos().y())
        assert tag.side == "up" and chip.height() == 20 and stem.height() == diagrams.STEM
        assert abs(chip.center().x() - ax) < 0.01 and abs(chip.bottom() - (ay - 26)) < 0.01
        assert abs(stem.center().x() - ax) < 0.01 and abs(stem.bottom() - ay) < 0.01
        # Peak labels keep clear of it.
        for label in tab.peaks:
            if not label.isHidden():
                assert not label.geometry().intersects(tag.geometry()), label.texts
    # Nothing, or two members, or a node, is not one member.
    for kind, key in ((None, None), ("members", (1, 2)), ("node", 1)):
        select(tab, kind, key)
        assert tag.isHidden(), (kind, key)
    select(tab, "members", (2,))
    assert tag.isVisible() and tag.text == "2"
    # It follows the camera, and goes below the member where there is no room above it.
    tab.viewport.project = lambda points: (
        np.column_stack([300 + 0 * np.asarray(points)[:, 0], 10 + 0 * np.asarray(points)[:, 2]]),
        np.zeros(len(points)))
    tab.viewport.rendered.emit()
    assert tag.side == "down" and tag.geometry().top() >= 0
    window.new_example("Cantilever beam")  # another project has none of it selected
    assert tag.isHidden()

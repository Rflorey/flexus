"""A fitted 3D view keeps the model clear of the cards that stand over it: the load cases', the
study's, the force diagram's key, the colour legend, the tools and the view cube. The tab tells
the view where they are at each fit, as they will stand once what is asked for is drawn, and the
view does the rest (flexus.app.viz.fit_clear). A NullViewport stands in for the view in the tests
of the first, and the second is checked in pictures that VTK draws off screen."""

from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QPoint

from flexus.app import templates
from flexus.app import views as rules
from flexus.core.model.project import Combination, StudyDef, StudyLoads
from flexus.gui.qt.render3d import SUPPORT_SIZE

from test_envelopes import STRENGTH, bridge, column

from .test_diagrams_view import roomy
from .test_envelope_view import enveloped, opened

MY = "Bending moment My"


def standing(tab):
    """Where the cards that show stand, in the 3D view's px from its top left, sorted."""
    corner = tab.viewport.widget.mapTo(tab, QPoint(0, 0))
    found = []
    for card in (tab.card, tab.loads_card, tab.design_card, tab.key, tab.legend, tab.tools,
                 tab.cube):
        if card.isVisible():
            left, top = card.x() - corner.x(), card.y() - corner.y()
            found.append((left, top, left + card.width(), top + card.height()))
    return sorted(found)


def fitted_to(tab):
    """Where the cards were said to stand when the view last drew something."""
    return sorted(tab.viewport.clear_of)


def test_each_drawing_is_fitted_to_the_cards_that_then_stand_over_it(window):
    """From the first drawing of each kind on, when its cards haven't shown yet."""
    tab = roomy(window).view
    enveloped(window)
    seen = {}
    for show in (rules.DEFLECTED, rules.MODEL, MY, rules.DESIGN, "Axial force N", rules.STRESS,
                 rules.MODEL, MY, rules.DESIGN, rules.DEFLECTED):
        tab.choose(show)
        assert fitted_to(tab) == standing(tab), show
        seen[show] = len(standing(tab))
    assert seen == {rules.MODEL: 3, MY: 4, "Axial force N": 4, rules.STRESS: 4,
                    rules.DEFLECTED: 4, rules.DESIGN: 3}
    for place in range(3):  # one combination after another, whose names and numbers differ
        window._step_to(place + 1)
        assert fitted_to(tab) == standing(tab), place
    tab.choose(rules.MODEL)
    wide = set()
    for name in ("G", "A crowd of people crossing the bridge", "Own weight"):  # and load cases
        window.session.edit("Rename the load case", lambda project, name=name: project.
                            update_load_case(1, replace(project.load_cases[1], name=name)))
        for shown in (StudyLoads("case", 1), StudyLoads("case", 2), StudyLoads()):
            window.show_loads(shown)
            assert fitted_to(tab) == standing(tab), (name, shown)
            wide.add(tab.loads_card.width())
    assert len(wide) > 1


def test_a_model_with_one_load_case_has_no_card_of_its_loads_to_keep_clear_of(window):
    tab = roomy(window).view
    window.new_example("Portal frame (2D)")
    assert fitted_to(tab) == standing(tab) and len(standing(tab)) == 2  # the tools and the cube
    window.session.load(templates.EXAMPLES["Footbridge 36 m"]())
    assert fitted_to(tab) == standing(tab) and len(standing(tab)) == 3


def test_a_combination_with_no_shape_keeps_its_study_card_over_the_model(window):
    """Nothing is in compression under a load that pulls, so there is no buckling shape: the
    model shows, with the study card, which says so."""
    project = column()
    project.add_combination(Combination("ULS-0", "strength", {}))
    tab = roomy(window).view
    enveloped(window, project, "buckling")
    names = [loads.name for loads in window._solved_for()[0].loads]
    window._step_to(1 + names.index("ULS-0"))
    assert tab._has_none() and tab.card.isVisible() and not tab.loads_card.isVisible()
    assert fitted_to(tab) == standing(tab)


@pytest.mark.parametrize("show", [rules.MODEL, MY, rules.DEFLECTED])
def test_a_tab_that_changes_size_has_the_view_fitted_to_the_cards_as_they_then_are(window, show):
    """The view hears of its new size before the cards are put in place for it, and in a narrow
    tab they are laid out anew."""
    tab = roomy(window).view
    enveloped(window)
    tab.choose(show)
    before = standing(tab)
    window.setMinimumSize(0, 0)
    for size in ((900, 640), (760, 560), (1500, 950)):
        window.resize(*size)
        assert fitted_to(tab) == standing(tab) != before, size
        before = standing(tab)


def test_results_out_of_date_make_the_study_card_taller_and_the_view_is_told(window):
    tab = roomy(window).view
    enveloped(window)
    tab.choose(MY)
    low = max(box[3] for box in standing(tab) if box[:2] == (12, 12))
    window.session.edit("Move node 1", lambda project: project.update_node(
        1, 1, tuple(np.add(project.nodes[1], (0.1, 0.0, 0.0)))))
    assert tab.stale is not None
    assert max(box[3] for box in standing(tab) if box[:2] == (12, 12)) > low
    assert fitted_to(tab) == standing(tab)


# ---- in pictures -------------------------------------------------------------------------------

def hidden(tab):
    """How many of the points drawn - the nodes, where the members run, the supports' feet, the
    arrows and the curves - stand under a card, and whether all of them are in sight."""
    renderer = tab.viewport.renderer
    xy, _ = renderer.to_display(renderer._drawn(renderer._extent()) + renderer.origin)
    width, height = renderer.plotter.window_size
    x, y = xy[:, 0], height - xy[:, 1]
    under = np.any([(x > left) & (x < right) & (y > top) & (y < foot)
                    for left, top, right, foot in standing(tab)], axis=0)
    return int(under.sum()), bool(((x >= 0) & (x <= width) & (y >= 0) & (y <= height)).all())


def test_nothing_of_the_footbridge_is_hidden_as_it_opens_nor_in_its_results(picture_window):
    window = picture_window
    window.new_example("Footbridge 36 m")
    tab = window.view
    assert tab.loads_card.isVisible() and hidden(tab) == (0, True)
    renderer = tab.viewport.renderer
    scene = renderer.scene
    assert len(renderer._drawn(scene.nodes)) > 2000 and SUPPORT_SIZE * scene.size > 0.1
    for lid in window.session.project.load_cases:
        window.show_loads(StudyLoads("case", lid))
        assert hidden(tab) == (0, True), lid
    opened(window, bridge(), StudyDef("Strength envelope", "static", 8, 12, 3, STRENGTH))
    for show in (rules.DEFLECTED, rules.STRESS, MY):
        tab.choose(show)
        assert tab.card.isVisible() and hidden(tab) == (0, True), show


def test_the_view_holds_still_from_one_combination_to_the_next(picture_window):
    window = enveloped(picture_window)
    tab = window.view
    camera = tab.viewport.renderer.plotter.renderer.GetActiveCamera()

    def looks():
        return (*camera.GetPosition(), *camera.GetFocalPoint(), camera.GetParallelScale())

    for show in (rules.DEFLECTED, MY):
        tab.choose(show)
        held = looks()
        for place in range(4):
            window._step_to(place + 1)
            assert looks() == held, (show, place)
        window._step_to(0)
        assert looks() == held


def test_the_towers_feet_stand_above_the_tools(picture_window):
    window = picture_window
    window.new_example("Transmission tower 34 m")
    tab = window.view
    assert hidden(tab) == (0, True)
    renderer = tab.viewport.renderer
    xy, _ = renderer.to_display(renderer.scene.nodes)
    middle = (xy[:, 0].min() + xy[:, 0].max()) / 2 / renderer.plotter.window_size[0]
    assert middle == pytest.approx(0.5, abs=0.02)

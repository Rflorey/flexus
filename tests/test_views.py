"""The rules of a 3D view of results (flexus.app.views): which views there are, the Mode
box's labels, the exaggeration typed in, what each view says, and which loads the model is shown
with.

They need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import numpy as np
import pytest

from flexus.app import reports, templates, views, viz
from flexus.core.model.project import Combination, StudyLoads

from test_envelopes import bridge

MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (views.MODEL, views.DEFLECTED, views.STRESS,
                                             views.MODES, views.BUCKLING)


@pytest.fixture(scope="module")
def portal():
    """The portal frame example, solved: (results, geometry)."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    return results, viz.result_geometry(results.mesh, planar=project.settings.planar)


def test_a_project_not_solved_has_only_its_model_to_show():
    assert views.available(None) == [MODEL]
    assert views.mode_labels(None, MODES) == [] and views.mode_labels(None, BUCKLING) == []


def test_each_analysis_that_ran_adds_its_views_in_the_tk_apps_order(portal):
    results, _ = portal
    forces = list(views.FORCES)  # the six member forces, drawn as diagrams: of the static study
    assert forces == ["Axial force N", "Shear Vy", "Shear Vz", "Torsion T",
                      "Bending moment My", "Bending moment Mz"]
    assert views.available(results) == [MODEL, DEFLECTED, STRESS, *forces, MODES, BUCKLING]
    # The cantilever carries no compression, so its buckling analysis is skipped.
    cantilever = reports.analyze(templates.cantilever())
    assert views.available(cantilever) == [MODEL, DEFLECTED, STRESS, *forces, MODES]
    static_only = reports.analyze(templates.portal_frame(), modal=False, buckling=False)
    assert views.available(static_only) == [MODEL, DEFLECTED, STRESS, *forces]
    modes_only = reports.analyze(templates.portal_frame(), static=False, buckling=False)
    assert views.available(modes_only) == [MODEL, MODES]


def test_the_mode_box_names_each_mode_by_its_frequency_or_load_factor(portal):
    results, _ = portal
    labels = views.mode_labels(results, MODES)
    assert len(labels) == len(results.modal.frequencies)
    assert labels[:2] == ["1: 13.55 Hz", "2: 38.4 Hz"]
    assert views.mode_labels(results, BUCKLING)[:2] == ["1: factor 108.5", "2: factor 295"]
    for view in (MODEL, DEFLECTED, STRESS):
        assert views.mode_labels(results, view) == []
    cantilever = reports.analyze(templates.cantilever())
    assert views.mode_labels(cantilever, BUCKLING) == []


@pytest.mark.parametrize("view, kind", [(DEFLECTED, "static"), (STRESS, "stress"),
                                        (MODES, "mode"), (BUCKLING, "buckling")])
def test_each_result_view_draws_its_own_sequence(portal, view, kind):
    results, geometry = portal
    shown = views.sequence(results, geometry, view)
    assert shown.kind == kind and shown.lines is geometry.lines


def test_a_mode_view_draws_the_mode_chosen(portal):
    results, geometry = portal
    assert views.sequence(results, geometry, MODES, 1).title == "Mode 2: 38.4 Hz"
    assert views.sequence(results, geometry, BUCKLING, 2).title == (
        "Buckling mode 3: load factor 436.2")


def test_the_model_and_a_view_the_results_lack_have_no_sequence(portal):
    results, geometry = portal
    with pytest.raises(ValueError, match="'Model' shows no result"):
        views.sequence(results, geometry, MODEL)
    static_only = reports.analyze(templates.portal_frame(), modal=False, buckling=False)
    with pytest.raises(ValueError, match="no modal analysis"):
        views.sequence(static_only, geometry, MODES)


@pytest.mark.parametrize("text, scale, shown", [
    ("Auto", 42.0, "Auto"), ("auto", 42.0, "Auto"), ("", 42.0, "Auto"), ("  ", 42.0, "Auto"),
    ("10", 10.0, "10"), (" 250 ", 250.0, "250"), ("0.5", 0.5, "0.5"), ("1e3", 1000.0, "1e3"),
    ("0", 42.0, "Auto"), ("-10", 42.0, "Auto"), ("ten", 42.0, "Auto"), ("10x", 42.0, "Auto"),
    ("inf", 42.0, "Auto"), ("nan", 42.0, "Auto")])
def test_a_typed_exaggeration_counts_if_it_is_a_number_above_0_or_goes_back_to_auto(
        text, scale, shown):
    assert views.exaggeration(text, 42.0) == (scale, shown)


def test_an_exaggeration_over_a_million_times_auto_goes_back_to_auto_too():
    """It would draw the model as a dot beside its movements, and past 3.4e38, the most a
    float32 holds, VTK would draw nothing at all."""
    assert views.MOST_TIMES_AUTO == 1e6
    assert views.exaggeration("4.2e7", 42.0) == (4.2e7, "4.2e7")
    for text in ("4.3e7", "1e39", "1e300"):
        assert views.exaggeration(text, 42.0) == (42.0, "Auto"), text


def test_the_box_offers_auto_then_the_tk_apps_factors():
    assert views.EXAGGERATIONS == ("Auto", "1", "10", "100", "1000")
    for text in views.EXAGGERATIONS[1:]:
        assert views.exaggeration(text, 42.0) == (float(text), text)


def test_the_deflected_shape_says_how_much_its_movements_are_exaggerated(portal):
    results, geometry = portal
    shape = views.sequence(results, geometry, DEFLECTED)
    assert views.title(shape, 89.0) == ("Deflected shape, movements drawn 89× actual size\n"
                                        "Grey lines: original position")
    assert views.title(shape, 12345.6).startswith("Deflected shape, movements drawn 12346×")
    assert views.title(shape, 1.2e8).startswith("Deflected shape, movements drawn 1.200e+08×")


def test_a_mode_and_a_buckling_shape_are_named_with_their_frequency_and_load_factor(portal):
    results, geometry = portal
    assert views.title(views.sequence(results, geometry, MODES), 30.0) == (
        "Mode 1: 13.55 Hz\nGrey lines: original position")
    assert views.title(views.sequence(results, geometry, BUCKLING)) == (
        "Buckling mode 1: load factor 108.5\nGrey lines: original position")


def test_stress_says_why_members_are_grey_and_has_no_original_position(portal):
    results, geometry = portal
    stress = views.sequence(results, geometry, STRESS)
    assert views.title(stress) == "Peak normal stress along each member"
    stress.note = "Grey members have no cy and cz on their section, so no stress."
    assert views.title(stress) == ("Peak normal stress along each member\n"
                                   "Grey members have no cy and cz on their section, so no "
                                   "stress.")


def test_a_shape_whose_nodes_dont_move_says_what_its_sequence_notes_and_nothing_of_grey_lines():
    """The column's fifth mode only twists it. Whether a shape only twists is the sequence's
    to say (viz.mode_sequence): the title takes its note as it is."""
    project = templates.column()
    results = reports.analyze(project)
    geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    twist = views.sequence(results, geometry, MODES, 4)
    assert twist.note == "The members twist; the nodes don't move." and twist.peak == 0
    assert views.title(twist) == "Mode 5: 156.8 Hz\nThe members twist; the nodes don't move."
    twist.note = "Some other note."
    assert views.title(twist) == "Mode 5: 156.8 Hz\nSome other note."


def test_a_shape_that_doesnt_move_says_nothing_of_grey_lines(portal):
    """As a frame with no load on it: its shape lies on the grey lines, hidden."""
    results, geometry = portal
    still = views.sequence(results, geometry, DEFLECTED)
    still.displacement = np.zeros_like(still.displacement)
    still.peak = 0.0
    assert views.title(still, 1.0) == "Deflected shape, movements drawn 1× actual size"


@pytest.mark.parametrize("low, high, marks", [
    (0.0, 12.3, [0.0, 2.5, 5.0, 7.5, 10.0]),
    (0.0, 1.0, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]),
    (0.0, 74.04, [0.0, 20.0, 40.0, 60.0]),
    (0.0, 0.0123, [0.0, 0.0025, 0.005, 0.0075, 0.01]),
    (0.0, 1e6, [0.0, 2e5, 4e5, 6e5, 8e5, 1e6]),
    (0.3, 0.7, [0.3, 0.4, 0.5, 0.6, 0.7]),
    (-5.0, 5.0, [-4.0, -2.0, 0.0, 2.0, 4.0]),
])
def test_a_colour_bar_is_marked_at_round_values(low, high, marks):
    assert views.ticks(low, high) == marks


def test_a_colour_bar_with_no_range_is_marked_once():
    assert views.ticks(3.0, 3.0) == [3.0]


def test_a_colour_bar_has_no_more_marks_than_asked_and_as_many_as_that_allows():
    for high in np.geomspace(1e-6, 1e6, 61):
        marks = views.ticks(0.0, float(high))
        # The last mark may pass the top by rounding's slack, which ticks allows: on some
        # platforms geomspace gives 9.999999999999999e-06 for 1e-05, still marked 1e-05.
        assert 3 <= len(marks) <= 6 and marks[0] == 0.0 and marks[-1] <= high * (1 + 1e-9)
        steps = np.diff(marks)
        assert np.allclose(steps, steps[0], rtol=1e-9)
    # Steps of 0.25 mark 6 values from 0 to 1.26, where steps of 0.5 would mark only 3.
    assert views.ticks(0.0, 1.26) == [0.0, 0.25, 0.5, 0.75, 1.0, 1.25]
    assert views.ticks(0.0, 1.26, most=5) == [0.0, 0.5, 1.0]


def test_the_model_is_shown_with_the_loads_of_all_the_cases_of_one_or_of_a_combination():
    project = bridge()
    project.current_case = 3
    every = views.model_loads(project, StudyLoads())
    assert (every.noun, every.place, every.name) == ("load case", 2, "Wind")
    assert every.note == "New loads go into Wind." and every.steps == every.cases
    assert every.cases[1] == (StudyLoads("case", 2), "Crowd 5 kN/m²")
    assert [name for _, name in every.combinations][9:11] == ["ULS-10", "SLS-1"]
    one = views.model_loads(project, StudyLoads("case", 3))
    assert (one.name, one.note, one.steps) == (every.name, every.note, every.steps)
    combined = views.model_loads(project, StudyLoads("combination", 12))
    assert (combined.noun, combined.place, combined.name) == ("combination", 11, "SLS-2")
    assert combined.steps == combined.combinations == every.combinations
    assert (combined.note, combined.mono) == ("1 G + 0.7 Q + 1 W", True)
    empty = project.add_combination(Combination("Empty", "service", {}))
    empty = views.model_loads(project, StudyLoads("combination", empty))
    assert (empty.note, empty.mono) == ("No loads.", False)


def test_a_model_with_one_load_case_and_no_combination_has_no_loads_to_choose_from():
    project = templates.footbridge()
    assert not views.several_loads(project)
    assert views.model_loads(project, StudyLoads()) is None
    assert views.still_shown(project, StudyLoads("case", 1)) == StudyLoads()
    project.add_combination(Combination("Twice", "strength", {1: 2.0}))
    assert views.several_loads(project)
    assert views.still_shown(project, StudyLoads("case", 1)) == StudyLoads("case", 1)


def test_the_loads_shown_last_until_they_are_gone():
    project = bridge()
    project.current_case = 2
    for shown in (StudyLoads(), StudyLoads("case", 2), StudyLoads("combination", 15)):
        assert views.still_shown(project, shown) == shown
    project.current_case = 3  # as an undo may make another the current one, which is shown then
    assert views.still_shown(project, StudyLoads("case", 2)) == StudyLoads("case", 3)
    project.delete_combination(15)
    assert views.still_shown(project, StudyLoads("combination", 15)) == StudyLoads()
    project.delete_load_case(3)
    assert views.still_shown(project, StudyLoads("case", 3)) == StudyLoads()

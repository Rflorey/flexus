"""What shows an envelope's results, without a window: which loads they are of and which
combination a shape is of (flexus.app.views), the force diagrams and their labels (diagrams), the
plot (plots), Properties (inspector) and the Browser. Member 7 of the footbridge is the one that
the S1 mockups' Envelope board shows, whose numbers are its own."""

from dataclasses import replace
from functools import cache

import numpy as np
import pytest

from flexus.app import browser as listing
from flexus.app import diagrams, envelopes, inspector, plots, reports, solids, viz
from flexus.app import studies as runs
from flexus.app import views as rules
from flexus.core.model.project import Combination, StudyLoads
from test_envelopes import STRENGTH, bridge, column

NAMES = tuple(f"ULS-{k}" for k in range(1, 11))


def studied(project, **loads):
    """The ``project``, its studies applying the ``loads`` given by their kind, and the ids of its
    studies by kind."""
    project.ensure_studies()
    ids = {study.kind: sid for sid, study in project.studies.items()}
    for kind, applied in loads.items():
        project.studies[ids[kind]] = replace(project.studies[ids[kind]], loads=applied,
                                             name=project.loads_name(applied))
    return project, ids


def solve(project, sid):
    study = project.studies[sid]
    return reports.analyze(replace(project, settings=project.study_settings(study)),
                           static=study.kind == "static", modal=False,
                           buckling=study.kind == "buckling", loads=study.loads)


@cache
def strength():
    """The mockups' footbridge with its static study on the strength envelope, and its results.
    The tests that share them only read them."""
    project, ids = studied(bridge(), static=STRENGTH)
    return project, solve(project, ids["static"]), ids["static"]


@cache
def pushed():
    """The column of the engine's tests, whose second combination leaves nothing in compression
    and whose third governs, with its buckling study on the strength envelope, and its results."""
    project, ids = studied(column(), buckling=STRENGTH)
    return project, solve(project, ids["buckling"]), ids["buckling"]


def pushed_statically():
    project, ids = studied(column(), static=STRENGTH)
    return project, solve(project, ids["static"]), ids["static"]


def loads_of(project, sid, results, place=None):
    return rules.loads_of(project, project.studies[sid], results, place)


def doc_of(selection, project, sid, results, place=None):
    """What Properties lists of ``selection`` while the envelope that the study ``sid`` gave,
    ``results``, is shown, or the combination at ``place``."""
    track = runs.StudyRuns()
    track.started(sid)
    track.finished(sid, results)
    shown = results if place is None else envelopes.results_of(results, place)
    return inspector.build(selection, project, {sid: shown},
                           track.studies(project, {sid: results}), sid)


def results_section(doc):
    return next(section for section in doc.sections if section.key == "results")


def rows(section):
    """The rows of an envelope's table: {name: (its values, the combinations they are from)}."""
    return {line.label: (line.values, tuple(link and link[0] for link in line.links))
            for line in section.lines if line.kind == "extremes"}


# ---- which loads -------------------------------------------------------------------------------

def test_the_loads_of_a_study_are_named_as_its_results_were_solved():
    project, results, sid = strength()
    whole = loads_of(project, sid, results)
    assert (whole.name, whole.shown, whole.noun) == ("Strength envelope", "Strength envelope",
                                                     "combination")
    assert whole.combinations == NAMES and whole.place is None
    third = loads_of(project, sid, results, 2)
    assert third.name == "Strength envelope" and third.shown == "ULS-3"
    # Before it has run, they are those of the project now, and after, those that were solved.
    study = project.studies[sid]
    assert rules.loads_of(project, study).combinations == NAMES
    renamed = replace(project, combinations={**project.combinations, 1: Combination(
        "Wind alone", "strength", {3: 1.5})})
    assert rules.loads_of(renamed, study).combinations[0] == "Wind alone"
    assert rules.loads_of(renamed, study, results).combinations[0] == "ULS-1"
    for loads, name, noun in ((StudyLoads(), "All loads", "load case"),
                              (StudyLoads("case", 3), "Wind", "load case"),
                              (StudyLoads("combination", 2), "ULS-2", "combination")):
        found = rules.loads_of(project, replace(study, loads=loads))
        assert (found.name, found.shown, found.noun, found.combinations) == (name, name, noun, ())


def test_a_shape_is_that_of_the_combination_that_governs():
    project, results, _ = strength()
    geometry = viz.result_geometry(results.mesh, planar=False)
    shape = rules.sequence(results, geometry, rules.DEFLECTED)
    one = envelopes.results_of(results, 0)
    alone = rules.sequence(one, viz.result_geometry(one.mesh, planar=False), rules.DEFLECTED)
    # ULS-1 moves the most: its own shape, with the members bent by its own loads.
    assert np.array_equal(shape.displacement, alone.displacement)
    furthest = [moved for _, moved in results.envelope.movements]
    assert int(np.argmax(furthest)) == 0
    assert shape.peak == pytest.approx(max(furthest), rel=0.01)
    assert shape.note == "Of 10 combinations, ULS-1 moves the most."
    assert alone.note == "Loads: ULS-1."
    # On the lines the stress is the largest that each piece has in any combination.
    stress = rules.sequence(results, geometry, rules.STRESS)
    each = [rules.sequence(envelopes.results_of(results, k), geometry, rules.STRESS).values
            for k in range(10)]
    np.testing.assert_allclose(stress.values, np.max(each, axis=0), rtol=1e-6)
    assert stress.note == "The largest over 10 combinations."
    # A solid has a tension and a compression side, so there it is one combination's.
    shapes = solids.solved_shapes(results)
    solid = rules.sequence(results, geometry, rules.STRESS, shapes=shapes)
    assert solid.note.splitlines()[-1] == "Of 10 combinations, ULS-1 has the largest stress."
    np.testing.assert_array_equal(solid.solid.values, rules.sequence(
        one, viz.result_geometry(one.mesh, planar=False), rules.STRESS,
        shapes=solids.solved_shapes(one)).solid.values)


def test_the_buckling_shapes_are_those_of_the_combination_that_governs():
    project, results, sid = pushed()
    turned = envelopes.results_of(results, 2)
    assert rules.governing(results, rules.BUCKLING) == (2, "Turned governs")
    assert rules.mode_labels(results, rules.BUCKLING) == rules.mode_labels(turned,
                                                                           rules.BUCKLING)
    geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    shape = rules.sequence(results, geometry, rules.BUCKLING, 1)
    np.testing.assert_array_equal(shape.displacement, rules.sequence(
        turned, geometry, rules.BUCKLING, 1).displacement)
    assert shape.note.splitlines()[-1] == "Of 3 combinations, Turned governs."
    plot = plots.mode_plot(results, rules.BUCKLING, 0, loads_of(project, sid, results))
    assert plot.subtitle.endswith("modes · Turned governs")
    # The one that leaves nothing in compression has no shape to show, and the Browser and the
    # plot say why.
    both = envelopes.results_of(results, 1)
    assert rules.available(both) == [rules.MODEL]
    study = next(s for s in runs.StudyRuns().studies(project, {sid: results}) if s.id == sid)
    note = listing.note_row(study, both)
    assert note.label.startswith("Skipped: no member is in compression")
    said = plots.plot_for(project, both, None, rules.MODEL, runs.BUCKLING, {})
    assert said.text.startswith("Buckling was skipped: no member is in compression")


# ---- the force diagrams ------------------------------------------------------------------------

def stacked(project, results):
    return diagrams.stack(project, results.envelope, combinations=NAMES)


def positive_part(values, x):
    """The area between a curve through ``values`` at ``x`` and 0, where it is above 0."""
    a, b, step = values[:-1], values[1:], np.diff(x)
    crosses = a * b < 0
    apart = np.where(crosses, np.abs(a - b), 1.0)
    return float(np.where(crosses, np.maximum(a, b) ** 2 / (2 * apart),
                          (np.maximum(a, 0) + np.maximum(b, 0)) / 2).dot(step))


def filled(built, sign):
    """The area that a diagram's fill covers in the colour of ``sign``."""
    corners = built.points[built.fill]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]),
                          axis=1) / 2
    middle = built.value[built.fill].sum(axis=1)
    return float(area[sign * middle > 0].sum())


def test_a_members_labels_are_the_boards():
    project, results, _ = strength()
    force, stack = diagrams.force_named("My"), stacked(project, results)
    built = diagrams.build(stack, force)
    assert built.envelope
    high, low = diagrams.member_extremes(stack, force, built.per_metre, 7)
    assert [(diagrams.signed(p.value), p.by, round(p.x, 6)) for p in (high, low)] == [
        ("+5.994", "ULS-3", 1.5), ("−7.282", "ULS-1", 3.0)]
    # Sagging is drawn below the member and hogging above it, as today, from where it is.
    assert high.outward[2] < 0 < low.outward[2]
    for peak in (high, low):
        assert np.linalg.norm(peak.point - peak.base) == pytest.approx(
            abs(peak.value) / built.per_metre)
    # The model's largest are labelled with theirs, and the scale goes by the largest of both.
    whole = diagrams.cleaned(stack, force)
    assert built.peak == max(whole.high.max(), -whole.low.min())
    assert abs(built.peaks[0].value) == built.peak
    assert {peak.by for peak in built.peaks} <= set(NAMES)
    assert built.per_metre == diagrams.auto_per_metre(built.peak, stack.size)


@pytest.mark.parametrize("key", [force.key for force in diagrams.FORCES])
def test_the_diagram_is_filled_to_the_largest_above_and_to_the_smallest_below(key):
    project, results, _ = strength()
    force, stack = diagrams.force_named(key), stacked(project, results)
    built = diagrams.build(stack, force)
    shown = diagrams.cleaned(stack, force)
    x = stack.x.reshape(shown.high.shape)
    for sign, curves in ((1, shown.high), (-1, -shown.low)):
        wanted = sum(positive_part(curve, along) for curve, along in zip(curves, x, strict=True))
        assert filled(built, sign) == pytest.approx(wanted / built.per_metre, rel=1e-9, abs=1e-12)


def test_where_both_are_of_one_sign_the_nearer_curve_is_inside_the_farthers_fill():
    project, results, _ = strength()
    force, stack = diagrams.force_named("N"), stacked(project, results)
    built = diagrams.build(stack, force)
    row, shown = stack.ids.index(7), diagrams.cleaned(stack, force)
    assert shown.low[row].min() > 0  # member 7 is in tension in every combination
    count = len(stack.x)
    high, low = (built.feet + k * count + np.arange(count)[stack.member(row)] for k in (0, 1))
    assert np.isin(high, built.fill).all() and not np.isin(low, built.fill).any()
    assert np.isin(high, built.outline).all() and np.isin(low, built.outline).all()


def test_a_members_two_labels_both_stand_where_one_would_leave_the_other_no_room():
    """Member 7's shears in the real view: the largest, whose label has no room over it for the
    member's tag, would go under it, over the point of the smallest."""
    points, away = np.array([[457.0, 258.0], [398.0, 279.0]]), np.array([[0, -1.0], [0, 1.0]])
    tag, stem = (416, 223, 24, 20), (428, 243, 0, 26)
    placed = diagrams.place(points, away, [(105, 22)] * 2, (834, 444), [tag], lines=[stem])
    (side, a), (other, b) = placed
    assert (side, other) == ("right", "down")
    assert a[0] >= b[0] + b[2] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]


# ---- the plot ----------------------------------------------------------------------------------

def test_the_plot_has_the_boards_curves_marks_and_axes():
    project, results, sid = strength()
    plot = plots.plot_for(project, results, ("member", 7), "Bending moment My", runs.STATIC, {},
                          loads=loads_of(project, sid, results))
    assert plot.combinations == NAMES
    assert [(word, x, diagrams.signed(value), name) for word, x, value, name in plot.marks] == [
        ("largest", 1.5, "+5.994", "ULS-3"), ("smallest", 3.0, "−7.282", "ULS-1")]
    assert (plot.top.limit, plot.strip.limit) == (8, 20)
    assert (plot.top.force.key, plot.strip.force.key) == ("My", "Vz")
    assert plot.subtitle == "x = 0–3.00 m, drawn on the tension side"
    assert plot.caption.endswith("Strength envelope: largest solid, smallest dashed")
    # At a place, both values with the combination that gives each there.
    (panel, (high, low)), _ = plot.both_readings(1.5)
    assert panel is plot.top
    middle = int(np.flatnonzero(plot.x == 1.5)[0])
    assert high == (pytest.approx(5.994, abs=5e-4), "ULS-3")
    assert low == (plot.top.extremes.low[middle], NAMES[plot.top.extremes.low_by[middle]])
    head, first, *others = plots.csv_text(plot).splitlines()
    assert head.split(",") == [
        "x (m)", *(f"{name} {word}" for name, unit in (("Bending moment My", "kN·m"),
                                                       ("Shear Vz", "kN"))
                   for word in (f"largest ({unit})", "largest from", f"smallest ({unit})",
                                "smallest from"))]
    assert len(others) == len(plot.x) - 1 and first.split(",")[2] in NAMES


def test_the_plot_of_one_combination_says_which():
    project, results, sid = strength()
    one = envelopes.results_of(results, 2)
    plot = plots.plot_for(project, one, ("member", 7), "Bending moment My", runs.STATIC, {},
                          loads=loads_of(project, sid, results, 2))
    assert plot.subtitle == "x = 0–3.00 m, drawn on the tension side · ULS-3"
    assert plot.combinations == () and plot.marks == []
    assert plot.top.values.max() == pytest.approx(5.994, abs=5e-4)


# ---- Properties --------------------------------------------------------------------------------

def test_properties_lists_the_boards_largest_and_smallest_of_a_member():
    project, results, sid = strength()
    section = results_section(doc_of(("member", 7), project, sid, results))
    assert (section.title, section.qualifier) == ("Results", "Strength envelope")
    assert [line.values for line in section.lines if line.kind == "columns"] == [
        ("Largest", "Smallest")]
    found = rows(section)
    assert {name: found[name] for name in ("N", "Vz", "My", "Peak stress")} == {
        "N": (("+614.6", "+23.41"), ("ULS-3", "ULS-9")),
        "Vz": (("+17.58", "−17.43"), ("ULS-1", "ULS-3")),
        "My": (("+5.994", "−7.282"), ("ULS-3", "ULS-1")),
        "Peak stress": (("199.6", "–"), ("ULS-3", None))}
    assert list(found) == ["N", "Vy", "Vz", "T", "My", "Mz", "Peak stress"]  # today's order
    [moment] = [line for line in section.lines if line.label == "My"]
    assert moment.unit == "kN·m" and moment.links == (("ULS-3", 2), ("ULS-1", 0))
    assert section.lines[-1] == inspector.Line(
        "hint", "", ("Click a combination to see its results.",))


def test_what_is_nothing_in_every_combination_is_left_out():
    project, results, sid = pushed_statically()
    found = rows(results_section(doc_of(("member", 1), project, sid, results)))
    assert list(found) == ["N", "Peak stress"]  # a column that is only pushed and pulled
    assert found["N"][1] == ("Both", "Turned")
    for case in project.load_cases.values():
        case.node_loads = {}
    section = results_section(doc_of(("member", 1), project, sid, solve(project, sid)))
    assert [line.values for line in section.lines] == [("Zero in every combination.",)]


@pytest.mark.parametrize("node", [5, 1])
def test_a_nodes_largest_sizes_are_those_of_any_combination(node):
    """A size, as how far the node moves, is worked out in each combination: the largest is not
    that of the largest of its three parts, which may be of different combinations."""
    project, results, sid = strength()
    found = rows(results_section(doc_of(("node", node), project, sid, results)))
    statics = [envelopes.results_of(results, k).static for k in range(10)]
    for name, part, tables in (
            ("Movement", slice(0, 3), [s.displacements for s in statics]),
            ("Reaction", slice(0, 3), [s.reactions for s in statics])):
        sizes = [np.linalg.norm(table[node][part]) if node in table else 0.0 for table in tables]
        if max(sizes) < 1e-9:
            assert name not in found
            continue
        values, names = found[name]
        convert = 1e3 if name == "Movement" else 1e-3
        assert float(values[0]) == pytest.approx(convert * max(sizes), rel=1e-3)
        assert (values[1], names) == ("–", (NAMES[int(np.argmax(sizes))], None))
    movement = {name: found[name] for name in ("ux", "uy", "uz") if name in found}
    for k, (values, names) in enumerate(movement.values()):
        each = [s.displacements[node][k] * 1e3 for s in statics]
        assert names == (NAMES[int(np.argmax(each))], NAMES[int(np.argmin(each))])
        assert float(values[0].replace("−", "-")) == pytest.approx(max(each), rel=1e-3, abs=1e-6)


def test_several_have_the_extremes_over_them_all():
    project, results, sid = strength()
    several = ("many", (("member", 7), ("member", 2), ("node", 5)))
    found = rows(results_section(doc_of(several, project, sid, results)))
    each = [rows(results_section(doc_of(("member", mid), project, sid, results)))
            for mid in (7, 2)]
    for name in ("N", "Vz", "My"):
        for k, pick in enumerate((max, min)):  # the value, and whose it is
            most = pick(each, key=lambda one: _number(one[name][0][k]))
            assert (found[name][0][k], found[name][1][k]) == (most[name][0][k], most[name][1][k])
    assert found["Movement"] == rows(results_section(doc_of(
        ("node", 5), project, sid, results)))["Movement"]


def _number(text):
    return float(text.replace("−", "-"))


def test_the_study_and_nothing_selected_say_what_governs():
    project, results, sid = strength()
    for selection in (None, ("study", sid)):
        section = results_section(doc_of(selection, project, sid, results))
        assert rows(section) == {"Largest movement": (("87.31",), ("ULS-1",)),
                                 "Highest stress": (("206.1",), ("ULS-1",))}
        assert [line.note for line in section.lines[:2]] == [
            "at member 19, 1.125 m from node 20", "member 19"]
    project, results, sid = pushed()
    section = results_section(doc_of(("study", sid), project, sid, results))
    turned = envelopes.results_of(results, 2).buckling.factors[0]
    assert rows(section) == {"Lowest load factor": ((inspector.number(turned),), ("Turned",))}
    # And the one with nothing in compression says so, in place of a factor.
    both = results_section(doc_of(("study", sid), project, sid, results, 1))
    assert both.lines[0].values[0].startswith("No member is in compression")


def test_the_rows_copied_have_each_values_combination():
    project, results, sid = strength()
    text = inspector.copy_text(doc_of(("member", 7), project, sid, results))
    lines = text.splitlines()
    at = lines.index("Results Strength envelope")
    assert lines[at + 1] == "\tLargest\tCombination\tSmallest\tCombination"
    assert "My\t+5.994\tULS-3\t−7.282\tULS-1\tkN·m" in lines
    assert "Peak stress\t199.6\tULS-3\t–\t\tMPa" in lines
    assert "Click a combination" not in text


@pytest.mark.parametrize(("loads", "said"), [
    (StudyLoads(), "All load cases"),
    (StudyLoads("case", 3), "Wind"),
    (StudyLoads("combination", 1), "ULS-1"),
    (STRENGTH, "Envelope of Strength (ULS), 10 combinations"),
    (StudyLoads("envelope", "every"), "Envelope of all 15 combinations")])
def test_the_settings_say_which_loads_a_study_applies(loads, said):
    project, ids = studied(bridge(2), static=loads)
    assert _settings(project, ids["static"])["Loads"] == said
    assert "Loads" not in _settings(project, ids["modal"])


def _settings(project, sid):
    doc = inspector.build(("study", sid), project, {}, runs.StudyRuns().studies(project, {}), sid)
    [section] = [section for section in doc.sections if section.key == "settings"]
    return {line.label: line.values[0] for line in section.lines}


def test_a_project_with_one_load_case_has_no_choice_of_loads_to_say():
    from flexus.app import templates

    project, ids = studied(templates.footbridge())
    assert "Loads" not in _settings(project, ids["static"])

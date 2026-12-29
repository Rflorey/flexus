"""Envelopes of load combinations (flexus.app.envelopes): the largest and the smallest of every
result over the combinations and the one each comes from, checked against an analysis of each
combination by itself and against the numbers that the S1 mockups were drawn with; and their
tables, summary and CSV file."""

import csv
import io
from functools import cache

import numpy as np
import pytest

import golden
from flexus.app import envelopes, reports, templates, viz
from flexus.app.analysis import solve
from flexus.app.results import Extremes
from flexus.app.session import results_size
from flexus.app.studies import StudyRun
from flexus.core import jobs, linalg, units
from flexus.core.combinations import Options, generate
from flexus.core.model.project import (Combination, LoadCase, MemberLoad, NodeLoad, ProjectError,
                                       SectionDef, StudyLoads)
from flexus.io import native_json

STRENGTH = StudyLoads("envelope", "strength")
FORCES = ("N", "Vy", "Vz", "T", "My", "Mz")


def bridge(elements=None):
    """The footbridge example with its own weight, its crowd and a wind on its near side in a load
    case each, as the S1 mockups have it, and the combinations of EN 1990."""
    project = templates.footbridge()
    crowd = project.member_loads
    project.update_load_case(1, LoadCase("Self-weight", "dead", self_weight=True))
    project.member_loads = {}
    project.add_load_case(LoadCase("Crowd 5 kN/m²", "live", category="C", member_loads=crowd))
    top = max(z for _, _, z in project.nodes.values())
    wind = {}
    for mid, m in project.members.items():
        ends = [project.nodes[n] for n in (m.start, m.end)]
        for z, w in ((0.0, 600.0), (top, 200.0)):
            if all(abs(p[1] + 1.5) < 1e-6 and abs(p[2] - z) < 1e-6 for p in ends):
                wind[mid] = MemberLoad(wy=w)
    project.add_load_case(LoadCase("Wind", "wind", member_loads=wind))
    project.replace_generated(generate(project.load_cases, Options()).combinations, Options())
    if elements:
        project.settings.elements_per_member = elements
    return project


def small(name):
    """A v1 project with its loads in one load case and others in a second, and combinations that
    take each more or less, or not at all, and one that turns the second round."""
    project = native_json.load(golden.V1_PROJECTS / f"{name}.json")
    rng = np.random.default_rng(3)
    node = next(n for n in project.nodes if n not in project.supports)
    project.add_load_case(LoadCase(
        "Other", "wind", node_loads={node: NodeLoad(*rng.uniform(-4e3, 4e3, 6))},
        member_loads={m: MemberLoad(*rng.uniform(-1e3, 1e3, 3), axes="local")
                      for m in project.members}))
    for label, factors in (("A", {1: 1.35}), ("B", {1: 1.35, 2: 1.5}), ("C", {1: 1.0, 2: -1.5}),
                           ("D", {2: 1.0}), ("E", {})):
        project.add_combination(Combination(label, "strength", factors))
    return project


PROJECTS = {"portal_frame": small, "releases_and_moments": small, "shear_roll_inclined": small,
            "space_frame": small, "bridge": lambda _: bridge(2)}


def analyzed(project, loads, **wanted):
    wanted = {"static": True, "modal": False, "buckling": False, **wanted}
    return reports.analyze(project, loads=loads, strict=True, **wanted)


@cache
def solved(name):
    """The project called ``name`` (PROJECTS), the Results of its strength envelope, and those of
    each strength combination analysed by itself. The tests that share them only read them."""
    project = PROJECTS[name](name)
    return project, analyzed(project, STRENGTH), [
        analyzed(project, StudyLoads("combination", cid))
        for cid in project.envelope_combinations("strength")]


def most(each, slack):
    """The largest of ``each`` over its last axis, the combinations, and the first that gives it."""
    high = each.max(axis=-1)
    return high, (each >= high[..., None] - slack).argmax(axis=-1)


def check(extremes, highs, lows=None):
    """``extremes`` are the largest of ``highs`` and the smallest of ``lows`` (or of ``highs``
    too): arrays with the combinations, each solved by itself, along the last axis."""
    slack = extremes.slack
    for value, by, each, sign in ((extremes.high, extremes.high_by, highs, 1),
                                  (extremes.low, extremes.low_by,
                                   highs if lows is None else lows, -1)):
        wanted, first = most(sign * each, slack)
        np.testing.assert_allclose(sign * value, wanted, rtol=0, atol=1.01 * slack)
        assert np.array_equal(by, first)


@pytest.mark.parametrize("name", PROJECTS)
def test_an_envelope_has_the_extremes_of_the_combinations_solved_alone(name):
    _, results, singles = solved(name)
    envelope, statics = results.envelope, [one.static for one in singles]
    assert results.static is None and results.has("static") and not results.has("buckling")
    assert [s.name for s in results.loads] == [one.loads[0].name for one in singles]
    assert list(envelope.members) == list(statics[0].diagrams)
    for mid, row in envelope.members.items():
        diagrams = [static.diagrams[mid] for static in statics]

        def each(key, of=diagrams):
            return np.stack([d[key] for d in of], axis=-1)

        assert envelope.x[row] == pytest.approx(diagrams[0]["x"])
        for key in FORCES:
            check(envelope.forces[key].at(row), each(key))
        if "sigma_max" not in diagrams[0]:
            assert np.isnan(envelope.stress.at(row).high).all()
            assert np.isnan(envelope.peak_stress[row]).all()
            continue
        check(envelope.stress.at(row), each("sigma_max"), each("sigma_min"))
        peak, by = most(np.stack([static.peak_stress[mid] for static in statics], axis=-1),
                        envelope.stress.slack)
        assert envelope.peak_stress[row] == pytest.approx(peak, abs=1.01 * envelope.stress.slack)
        assert np.array_equal(envelope.peak_stress_by[row], by)

    nodes, supports = results.mesh.nodes, results.mesh.supports
    for found, rows, dicts in ((envelope.displacements, nodes, [s.displacements for s in statics]),
                               (envelope.reactions, supports, [s.reactions for s in statics])):
        for part in (slice(0, 3), slice(3, 6)):  # forces, then moments, as each has its rounding
            some = Extremes(found.high[:, part], found.low[:, part], found.high_by[:, part],
                            found.low_by[:, part], float(found.slack[part][0]))
            check(some, np.array([[d[n][part] for d in dicts] for n in rows]).swapaxes(1, 2))
    np.testing.assert_allclose(envelope.applied, np.stack([s.applied for s in statics], axis=1),
                               atol=1e-6)
    np.testing.assert_allclose(envelope.reaction_total, -envelope.applied, atol=1e-3)
    for (node, moved), static in zip(envelope.movements, statics, strict=True):
        assert moved == pytest.approx(static.peak_movement()[1])
        assert np.linalg.norm(static.displacements[node][:3]) == pytest.approx(moved)
    furthest = max(moved for _, moved in envelope.movements)
    assert envelope.peak_movement()[1] == pytest.approx(furthest)
    stresses = [static.peak_stress_member() for static in statics]
    if any(stresses):
        mid, stress, k = envelope.peak_stress_member()
        assert stress == pytest.approx(max(s for _, s in stresses))
        assert stresses[k][1] == pytest.approx(stress)
        assert statics[k].peak_stress[mid].max() == pytest.approx(stress)


@pytest.mark.parametrize("name", ["portal_frame", "shear_roll_inclined", "bridge"])
def test_the_results_of_one_combination_are_those_of_analysing_it_alone(name):
    project, results, singles = solved(name)
    planar = project.settings.planar
    for k, single in enumerate(singles):
        one = envelopes.results_of(results, k)
        assert one.loads == single.loads == [results.loads[k]]
        assert set(single.notes) <= set(one.notes)
        assert one.mesh.factors == single.mesh.factors
        assert one.mesh.solved_with is results.mesh.solved_with
        ours, theirs = one.static, single.static
        for mine, wanted in ((ours.displacements, theirs.displacements),
                             (ours.reactions, theirs.reactions)):
            assert list(mine) == list(wanted)
            for part in (slice(0, 3), slice(3, 6)):
                a, b = (np.array(list(d.values()))[:, part] for d in (mine, wanted))
                assert a == pytest.approx(b, abs=1e-8 * max(np.abs(b).max(), 1e-3))
        for mid, wanted in theirs.diagrams.items():
            assert list(ours.diagrams[mid]) == list(wanted)
            for key, values in wanted.items():
                assert ours.diagrams[mid][key] == pytest.approx(
                    values, abs=1e-7 * max(np.abs(values).max(), 1e3))
            if theirs.peak_stress[mid] is None:
                assert ours.peak_stress[mid] is None
            else:
                assert ours.peak_stress[mid] == pytest.approx(theirs.peak_stress[mid], abs=1.0)
        assert ours.applied == pytest.approx(theirs.applied, abs=1e-6)
        assert ours.reaction_total == pytest.approx(theirs.reaction_total, abs=1e-3)
        # The loads along its members and at its nodes are there too: the deflected shape bends
        # each element under its own load.
        drawn, wanted = (viz.result_geometry(r.mesh, planar=planar).table for r in (one, single))
        assert drawn.load == pytest.approx(wanted.load, abs=1e-9)
        mine, wanted = one.mesh.model._nodal_loads, single.mesh.model._nodal_loads
        assert mine.keys() == wanted.keys()
        for node, load in wanted.items():
            assert mine[node] == pytest.approx(load)


def test_the_latest_combinations_looked_at_are_kept():
    results = analyzed(small("portal_frame"), STRENGTH)
    first = envelopes.results_of(results, 0)
    assert envelopes.results_of(results, 0) is first
    for k in (1, 0, 2, 3):  # 0 is looked at again before 2 and 3, so it is 1 that goes
        envelopes.results_of(results, k)
    assert list(results.each) == [0, 2, 3] and envelopes.results_of(results, 0) is first


def test_the_footbridge_matches_the_mockups():
    """Member 7 (their B7), the supports and the largest stress in the ten strength combinations
    of EN 1990, as the S1 mockups show them."""
    project = bridge()
    assert [c.name for c in project.envelope_combinations("strength").values()] == [
        f"ULS-{k}" for k in range(1, 11)]
    results = analyzed(project, STRENGTH)
    envelope, names = results.envelope, [loads.name for loads in results.loads]
    row = envelope.members[7]

    def ends(key):
        of = envelope.forces[key].at(row).overall()
        return [(round(float(value) / 1e3, 2), names[by])
                for value, by in ((of.high, of.high_by), (of.low, of.low_by))]

    assert ends("N") == [(614.63, "ULS-3"), (23.41, "ULS-9")]
    assert ends("Vz") == [(17.58, "ULS-1"), (-17.43, "ULS-3")]
    # My is drawn with the other sign, sagging up: their +5.99 is the smallest here
    assert ends("My") == [(7.28, "ULS-1"), (-5.99, "ULS-3")]
    of = envelope.forces["My"].at(row)
    assert envelope.x[row][of.low.argmin()] == 1.5 and envelope.x[row][of.high.argmax()] == 3.0
    assert envelope.peak_stress[row].max() == pytest.approx(199.6e6, abs=5e4)
    member, stress, k = envelope.peak_stress_member()
    assert (member, round(stress / 1e6, 1), names[k]) == (19, 206.1, "ULS-1")
    up = {n: (round(envelope.reactions.high[i, 2] / 1e3, 1),
              round(envelope.reactions.low[i, 2] / 1e3, 1))
          for i, n in enumerate(results.mesh.supports)}
    assert up == {1: (236.3, 20.1), 13: (236.3, 20.1), 14: (239.3, 25.1), 26: (239.3, 25.1)}


def test_a_few_members_at_a_time_give_the_same_as_all_at_once(monkeypatch):
    project = small("space_frame")
    whole = analyzed(project, STRENGTH).envelope
    monkeypatch.setattr(envelopes, "AT_ONCE", 1)
    parts = analyzed(project, STRENGTH).envelope
    for key in FORCES:
        for name in ("high", "low", "high_by", "low_by"):
            assert np.array_equal(getattr(whole.forces[key], name),
                                  getattr(parts.forces[key], name))
    assert np.array_equal(whole.stress.high, parts.stress.high, equal_nan=True)
    assert np.array_equal(whole.peak_stress_by, parts.peak_stress_by)


def test_combinations_that_give_the_same_but_for_rounding_name_the_first():
    project = small("portal_frame")
    project.combinations = {}
    for name, factor in (("First", 1.5), ("Same", 1.5 * (1 + 1e-13)), ("Less", 1.4)):
        project.add_combination(Combination(name, "strength", {1: factor, 2: factor}))
    envelope = analyzed(project, STRENGTH).envelope
    for of in (*envelope.forces.values(), envelope.stress, envelope.displacements,
               envelope.reactions):
        assert not (of.high_by == 1).any() and not (of.low_by == 1).any()
    assert not (envelope.peak_stress_by == 1).any()
    assert envelope.peak_movement()[2] == 0 and envelope.peak_stress_member()[2] == 0


def test_the_extremes_along_a_member_and_the_largest_size():
    values = np.array([[[1.0, 4.0], [-9.0, 2.0], [3.0, 4.0 + 1e-12]]])  # 1 member, 3 points, 2 sets
    of = Extremes.over(values, 1e-9)
    assert of.high.tolist() == [[4.0, 2.0, 4.0 + 1e-12]] and of.high_by.tolist() == [[1, 1, 1]]
    assert of.low.tolist() == [[1.0, -9.0, 3.0]] and of.low_by.tolist() == [[0, 0, 0]]
    along = of.overall()
    assert (along.high[0], along.high_by[0], along.low[0], along.low_by[0]) == (
        4.0 + 1e-12, 1, -9.0, 0)
    size, by = along.furthest()
    assert (size[0], by[0]) == (9.0, 0) and not along.idle[0]
    assert Extremes.over(np.full((1, 2), 1e-12), 1e-9).idle.all()


# ---- tables, the summary and the CSV file ------------------------------------------------------

def test_the_tables_name_the_combination_beside_each_value():
    project, results, _ = solved("bridge")
    displacements, reactions, forces = reports.tables(results, project)
    assert [t.title for t in (displacements, reactions, forces)] == [
        "Displacements", "Reactions", "Member forces"]
    assert displacements.columns[:6] == ["Node", "Value", "ux (mm)", "ux from", "uy (mm)",
                                         "uy from"]
    assert [row[:2] for row in displacements.rows[:4]] == [
        [1, "Largest"], [1, "Smallest"], [2, "Largest"], [2, "Smallest"]]
    fz = reactions.columns.index("Fz (kN)")
    assert reactions.rows[0][fz:fz + 2] == [pytest.approx(236.3, abs=0.05), "ULS-3"]
    assert reactions.rows[1][fz:fz + 2] == [pytest.approx(20.1, abs=0.05), "ULS-9"]
    # these supports take no moment in any combination, so none is named
    assert reactions.rows[0][8:] == [0.0, None] * 3 and len(reactions.rows) == 2 * 4
    assert forces.columns[:8] == ["Member", "Length (m)", "N max (kN)", "N max from",
                                  "N min (kN)", "N min from", "|Vy| max (kN)", "|Vy| max from"]
    row = next(row for row in forces.rows if row[0] == 7)
    assert row[1:6] == [3.0, pytest.approx(614.63, abs=0.01), "ULS-3",
                        pytest.approx(23.41, abs=0.01), "ULS-9"]
    my = forces.columns.index("|My| max (kN·m)")
    assert row[my:my + 2] == [pytest.approx(7.28, abs=0.01), "ULS-1"]
    for table in (displacements, reactions, forces):
        assert "over 10 combinations" in table.note
        for cells in table.rows:
            assert len(cells) == len(table.columns)
            for k, cell in enumerate(cells[1:], 1):
                assert cell is None or isinstance(cell, str) == (k in table.texts)
    assert reports.cell_text("ULS-1") == "ULS-1" and reports.cell_text(None) == "—"
    assert reports.table_texts(forces)[0][:4] == [
        str(forces.rows[0][0]), "3", reports.number_text(forces.rows[0][2]), forces.rows[0][3]]


def test_a_section_without_extreme_fibres_has_no_stress():
    project = small("portal_frame")
    for name in project.sections:
        project.sections[name] = SectionDef(
            "general", {"A": 1e-2, "Iy": 1e-4, "Iz": 1e-4, "J": 1e-4})
    results = analyzed(project, STRENGTH)
    assert results.envelope.peak_stress_member() is None
    assert all(row[-4:] == [None] * 4 for row in reports.tables(results, project)[-1].rows)
    assert not any("stress" in line for line in reports.summary(results, project))
    assert "sigma_max" not in envelopes.results_of(results, 1).static.diagrams[1]


def test_the_summary_says_which_loads_were_applied():
    project, results, _ = solved("bridge")
    lines = reports.summary(results, project)
    assert "Loads: an envelope of 10 combinations: ULS-1, ULS-2, ULS-3 and 7 more." in lines
    assert any(line.startswith("Highest normal stress: 206") and line.endswith("ULS-1.")
               for line in lines)
    assert any(line.startswith("Largest movement: ") and line.endswith(", in ULS-1.")
               for line in lines)
    assert "The reactions balance the applied loads in every combination." in lines
    assert "Self-weight is included as a downward (−Z) load." in lines

    project = bridge(1)

    def loads(applied):
        results = analyzed(project, applied)
        return [line for line in reports.summary(results, project)
                if line.startswith(("Loads: ", "Self-weight"))]

    assert loads(StudyLoads("combination", 1)) == [
        "Self-weight is included as a downward (−Z) load.",
        "Loads: ULS-1, which is 1.35 Self-weight + 1.5 Crowd + 0.9 Wind."]
    assert loads(StudyLoads("case", 3)) == ["Loads: Wind only."]
    assert loads(None)[1:] == ["Loads: all 3 load cases together, each times 1."]
    project.combinations[1].factors = {}
    assert loads(StudyLoads("combination", 1)) == ["Loads: ULS-1, which is no loads."]
    # a project with its loads in one load case says no more than it did
    one = templates.portal_frame()
    assert not any(line.startswith("Loads:") for line in reports.summary(
        reports.analyze(one), one))


def test_the_csv_file_has_the_names(tmp_path):
    project, results, _ = solved("bridge")
    reports.write_csv(results, project, tmp_path / "bridge.csv")
    text = (tmp_path / "bridge.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    at = rows.index(["Reactions"])
    assert rows[at + 1][:4] == ["Node", "Value", "Fx (kN)", "Fx from"]
    assert rows[at + 2][:2] == ["1", "Largest"] and "ULS-3" in rows[at + 2]


# ---- buckling ----------------------------------------------------------------------------------

def test_the_buckling_of_an_envelope_is_that_of_each_combination_alone():
    project = bridge(1)
    results = analyzed(project, STRENGTH, static=False, buckling=True)
    assert results.envelope is None and results.buckling is None and results.has("buckling")
    lowest = {}
    for k, cid in enumerate(project.envelope_combinations("strength")):
        single = analyzed(project, StudyLoads("combination", cid), static=False, buckling=True)
        one = envelopes.results_of(results, k)
        assert one.buckling.factors == pytest.approx(single.buckling.factors, rel=1e-6)
        assert len(one.buckling.shapes) == len(single.buckling.shapes)
        assert list(one.buckling.shapes[0]) == list(single.buckling.shapes[0])
        assert one.mesh is results.mesh and one.static is None
        lowest[results.loads[k].name] = single.buckling.factors[0]
    name = results.loads[results.buckling_envelope.governing].name
    assert lowest[name] == pytest.approx(min(lowest.values()))
    (table,) = reports.tables(results, project)
    assert table.title == "Buckling" and table.columns == ["Combination", "Mode 1", "Mode 2",
                                                           "Mode 3"]
    assert [row[0] for row in table.rows] == list(lowest)
    assert [row[1] for row in table.rows] == pytest.approx(list(lowest.values()), rel=1e-6)
    lines = reports.summary(results, project)
    assert any(line.startswith(f"Lowest load factor: {units.fmt(lowest[name])}, in {name}. ")
               for line in lines)


def column():
    """A column that a load case pushes and another pulls, and combinations of them: its own,
    one that pulls more than it pushes, and the pull turned round."""
    project = native_json.load(golden.V1_PROJECTS / "column.json")
    top = next(iter(project.node_loads))
    push = project.node_loads[top].fz
    project.add_load_case(LoadCase("Pull", "other", node_loads={top: NodeLoad(fz=-2 * push)}))
    for name, factors in (("Push", {1: 1.0}), ("Both", {1: 1.0, 2: 1.0}), ("Turned", {2: -2.0})):
        project.add_combination(Combination(name, "strength", factors))
    return project


def test_a_combination_with_nothing_in_compression_has_no_load_factor():
    project = column()
    results = analyzed(project, STRENGTH, buckling=True)
    found = results.buckling_envelope
    assert [r is None for r in found.found] == [False, True, False]
    assert results.loads[found.governing].name == "Turned"
    table = reports.tables(results, project)[-1]
    push, both, turned = table.rows
    assert both == ["Both", None, None, None]
    assert push[1] == pytest.approx(4 * turned[1], rel=1e-6)  # four times the load
    one = envelopes.results_of(results, 1)
    assert one.buckling is None and one.static is not None
    assert one.notes[-1].startswith("Buckling skipped: no member is in compression")
    assert envelopes.results_of(results, 0).buckling.factors[0] == pytest.approx(push[1])
    # a load factor below 1 is a warning, in the summary
    project.combinations[3].factors = {2: -2.0 * turned[1] * 1.25}
    lines = reports.summary(analyzed(project, STRENGTH, buckling=True), project)
    assert any(line.startswith("Lowest load factor: 0.8, in Turned.") for line in lines)
    assert any(line.startswith("Warning: this is below 1") for line in lines)


def test_an_envelope_with_nothing_in_compression_or_with_end_releases_has_no_buckling():
    project = column()
    project.combinations = {2: project.combinations[2]}
    with pytest.raises(ProjectError, match="No member is in compression"):
        analyzed(project, STRENGTH, buckling=True)
    results = reports.analyze(project, modal=False, loads=STRENGTH)
    assert results.envelope is not None and results.buckling_envelope is None
    assert results.notes == ["Buckling skipped: no member is in compression under these loads, so "
                             "nothing can buckle."]
    released = small("releases_and_moments")
    with pytest.raises(ProjectError, match="doesn't handle member end releases"):
        analyzed(released, STRENGTH, buckling=True)


def test_a_combination_that_cannot_be_worked_out_leaves_the_others_their_load_factors(
        monkeypatch):
    project, real, calls = column(), linalg.largest_eigenpairs, []

    def first_fails(*args):
        calls.append(args)
        if len(calls) == 1:
            raise np.linalg.LinAlgError("the eigenvalues didn't converge")
        return real(*args)

    monkeypatch.setattr(linalg, "largest_eigenpairs", first_fails)
    results = analyzed(project, STRENGTH, buckling=True)
    found = results.buckling_envelope
    assert [r is None for r in found.found] == [True, True, False]
    assert found.failed == {0: "the eigenvalues didn't converge"}
    assert results.loads[found.governing].name == "Turned"
    note = ("The buckling analysis of Push failed: the eigenvalues didn't converge. The lowest "
            "load factor leaves it out.")
    assert results.notes == [note] and f"• {note}" in reports.summary(results, project)
    table = reports.tables(results, project)[-1]
    assert table.rows[0] == ["Push", None, None, None]
    assert table.note.endswith("nothing in compression, or couldn't be worked out.")
    push, both = envelopes.results_of(results, 0), envelopes.results_of(results, 1)
    assert push.buckling is None and push.notes == [
        note, "Buckling skipped: its analysis failed: the eigenvalues didn't converge."]
    assert both.notes[0] == note and both.notes[1].startswith("Buckling skipped: no member is in")

    def fails(*_):
        raise RuntimeError("out of luck")

    monkeypatch.setattr(linalg, "largest_eigenpairs", fails)
    with pytest.raises(ProjectError, match="The buckling analysis of Push failed: out of luck."):
        analyzed(project, STRENGTH, buckling=True)


# ---- studies and jobs --------------------------------------------------------------------------

def test_a_study_solves_the_loads_it_applies():
    project = bridge(2)
    sid = project.add_study("static", loads=STRENGTH)
    study = project.studies[sid]
    study.elements_per_member = 2
    solved = solve(project, study)
    assert solved.results.envelope is not None and solved.geometry is not None
    assert [t.title for t in solved.tables] == ["Displacements", "Reactions", "Member forces"]
    shown = StudyRun().study(sid, study, solved.results)
    assert (shown.title, shown.state, shown.line) == (
        "Static — Strength envelope", "done", "Finished · 10 combinations")
    one = project.studies[project.add_study("static", loads=StudyLoads("combination", 2))]
    assert one.name == "ULS-2"
    one.elements_per_member = 2
    results = solve(project, one).results
    assert results.envelope is None and results.mesh.factors == project.combinations[2].factors
    assert StudyRun().study(9, one, results).line == "Finished · 262 elements"
    buckling = project.studies[project.add_study("buckling", loads=STRENGTH)]
    buckling.elements_per_member = 1
    results = solve(project, buckling).results
    assert StudyRun().study(9, buckling, results).line == "Finished · 10 combinations"


def test_an_envelope_needs_combinations():
    project = templates.portal_frame()
    with pytest.raises(ProjectError, match="There are no strength combinations"):
        reports.analyze(project, loads=STRENGTH)
    project.add_combination(Combination("Nothing", "strength", {}))
    results = analyzed(project, STRENGTH)
    assert results.envelope.peak_movement()[1:] == (0.0, 0)
    assert not results.envelope.applied.any()


def test_an_envelope_is_refused_as_an_analysis_is():
    project = bridge(1)
    project.supports = {}
    with pytest.raises(ProjectError, match="Add a support"):
        reports.analyze(project, loads=STRENGTH)
    project = bridge(1)
    node = project.add_node(900, (0.0, 90.0, 0.0))
    project.add_node_load(node, NodeLoad(fz=1.0), case=3)
    with pytest.raises(ProjectError, match="no member is connected"):
        reports.analyze(project, loads=STRENGTH)
    # a load case that none of its combinations applies isn't asked for
    for combination in project.combinations.values():
        combination.factors.pop(3, None)
    assert reports.analyze(project, buckling=False, modal=False, loads=STRENGTH).envelope


class CancelAt(jobs.Progress):
    """A job's progress that cancels at its n-th check, noting the stages."""

    def __init__(self, n=None):
        self.n, self.checks, self.stages = n, 0, []

    def update(self, fraction=None, message=""):
        self.stages.append(message)

    def check(self):
        self.checks += 1
        if self.checks == self.n:
            raise jobs.JobCancelled


def test_an_envelope_can_be_cancelled_at_any_of_its_checks():
    project = column()
    counting = CancelAt()
    with jobs.running(counting):
        reports.analyze(project, modal=False, loads=STRENGTH)
    assert counting.stages == [
        "Checking the model", "Solving each load case",
        "Static analysis: member forces and stresses", "Buckling: solving",
        "Buckling: solving Push, 1 of 2", "Buckling: solving Turned, 2 of 2"]
    total = counting.checks
    for n in sorted({1, 2, total, *range(1, total, max(1, total // 20))}):
        with jobs.running(CancelAt(n)), pytest.raises(jobs.JobCancelled):
            reports.analyze(project, modal=False, loads=STRENGTH)


def test_the_size_of_an_envelope_counts_its_arrays():
    results = analyzed(small("space_frame"), STRENGTH)
    envelope = results.envelope
    arrays = [envelope.x, envelope.peak_stress, envelope.cases.u, envelope.cases.ends,
              *(getattr(of, name) for of in (*envelope.forces.values(), envelope.stress)
                for name in ("high", "low", "high_by", "low_by"))]
    size = results_size(results)
    assert size >= sum(a.nbytes for a in arrays)
    envelopes.results_of(results, 1)
    assert results_size(results) > size  # those of a combination that was looked at count too

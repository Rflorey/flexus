"""Load cases and combinations in the project model (flexus.core.model.loads, .project): their
checks, what a study applies, deleting and replacing them, the file (version 5), copies and
undo, and that a project's loads in one load case or several give the same results; and what
they come to, for any front end (flexus.app.loads)."""

import json
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import problems, reports, templates
from flexus.app.loads import OUTDATED, _case_total, case_total, source_of, total_load, used_in
from flexus.app.session import ProjectSession, copy_project
from flexus.core.combinations import Options, generate
from flexus.core.model.loads import CATEGORIES, KINDS
from flexus.core.model.project import (Combination, LoadCase, LoadSet, MemberLoad, NodeLoad,
                                       Project, ProjectError, SectionDef, StudyLoads)
from flexus.fea.mesh import build_mesh, case_load
from flexus.io import native_json
from old_files import as_version
from test_envelopes import bridge, small

ALL = StudyLoads()
#: The examples with their loads in one load case: the footbridge as it is before its loads are
#: split into three, and not the office frame, which never was in one.
ONE_CASE = {**templates.EXAMPLES, "Footbridge 36 m": templates.footbridge}
del ONE_CASE["Office frame"]


def frame():
    """The portal frame with its loads in three load cases: 1 its own weight, 2 its member loads
    as live load, 3 its point loads as wind."""
    project = templates.portal_frame()
    points, along = project.node_loads, project.member_loads
    project.update_load_case(1, LoadCase("Self-weight", "dead", self_weight=True))
    project.node_loads, project.member_loads = {}, {}
    project.add_load_case(LoadCase("Floor 5 kN/m²", "live", category="C", member_loads=along))
    project.add_load_case(LoadCase("Wind", "wind", node_loads=points))
    project.ensure_studies()
    return project


def with_combinations(project=None, **options):
    project = project or frame()
    options = Options(**options)
    project.replace_generated(generate(project.load_cases, options).combinations, options)
    return project


def refused(words):
    return pytest.raises(ProjectError, match=words)


# ---- load cases ----------------------------------------------------------------------------------

def test_a_new_project_has_one_load_case_that_loads_go_into():
    project = Project()
    assert [(k, c.name, c.kind, c.empty) for k, c in project.load_cases.items()] == [
        (1, "Load case 1", "other", True)]
    assert project.load_case() is project.load_cases[1] and not project.self_weight
    project = templates.cantilever()
    assert project.load_case().count == 1 and not project.load_case().empty
    assert project.node_loads is project.load_cases[1].node_loads


def test_new_loads_go_into_the_current_load_case_or_the_one_that_is_named():
    project = frame()
    project.current_case = 3
    node = next(iter(project.nodes))
    project.add_node_load(node, NodeLoad(fx=1.0))
    project.add_node_load(node, NodeLoad(fx=2.0), case=2)
    assert project.load_cases[3].node_loads[node].fx == 1.0
    assert project.loads_on("node", node) == {2: NodeLoad(fx=2.0), 3: NodeLoad(fx=1.0)}
    with refused(f"Node {node} already has a load in Wind"):
        project.add_node_load(node, NodeLoad(fx=1.0))
    project.update_node_load(node, node, NodeLoad(fx=5.0), case=2, to=1)
    assert project.loads_on("node", node) == {1: NodeLoad(fx=5.0), 3: NodeLoad(fx=1.0)}
    with refused("already has a load in Self-weight"):  # moving it onto another
        project.update_node_load(node, node, NodeLoad(fx=1.0), case=3, to=1)
    project.delete_node_load(node, case=1)
    assert project.loads_on("node", node) == {3: NodeLoad(fx=1.0)}
    with refused("Load case 9 doesn't exist"):
        project.add_member_load(1, MemberLoad(wz=1.0), case=9)


def test_a_message_names_the_load_case_only_if_there_are_several():
    project = templates.cantilever()
    with pytest.raises(ProjectError) as caught:
        project.add_node_load(next(iter(project.node_loads)), NodeLoad(fx=1.0))
    assert "Load case" not in str(caught.value)


def test_renumbering_and_deleting_reach_the_loads_of_every_load_case():
    project = frame()
    for lid in project.load_cases:
        project.load_cases[lid].node_loads = {2: NodeLoad(fx=float(lid))}
        project.load_cases[lid].member_loads = {1: MemberLoad(wz=float(lid))}
    project.update_node(2, 90, project.nodes[2])
    project.update_member(1, 80, project.members[1])
    assert all(list(c.node_loads) == [90] and list(c.member_loads) == [80]
               for c in project.load_cases.values())
    assert "its loads" in project.node_dependents(90)
    project.delete_member(80)
    assert not any(c.member_loads for c in project.load_cases.values())
    project.delete_node(90)
    assert not any(c.node_loads for c in project.load_cases.values())


@pytest.mark.parametrize("change, words", [
    ({"name": " "}, "Give the load case a name"),
    ({"name": "n" * 41}, "40 characters"),
    ({"kind": "crane"}, "must be one of dead, live"),
    ({"psi": (0.5, 0.2)}, "all three ψ factors"),
    ({"psi": (0.5, 0.2, 1.2)}, "from 0 to 1"),
    ({"psi": (0.5, "x", 0.2)}, "must be a number"),
    ({"psi": 0.5}, "all three ψ factors"),
])
def test_a_load_case_that_is_wrong_is_refused(change, words):
    with refused(words):
        frame().add_load_case(replace(LoadCase("Crane", "live"), **change))


def test_two_load_cases_cant_have_the_same_name():
    project = frame()
    with refused("already a load case called 'wind'"):
        project.add_load_case(LoadCase("wind", "wind"))
    project.update_load_case(3, LoadCase("WIND", "wind"))  # its own name, in other letters
    assert project.unique_load_case_name("Wind") == "Wind (2)"


def test_changing_a_load_case_keeps_its_loads():
    project = frame()
    loads = dict(project.load_cases[3].node_loads)
    project.update_load_case(3, LoadCase("Wind from the west", "wind", psi=(0.6, 0.2, 0.0)))
    case = project.load_cases[3]
    assert case.node_loads == loads and case.name == "Wind from the west"
    assert case.psi is None  # typed the same as recommended


def test_the_psi_factors_are_en_1990s_unless_they_are_typed():
    case = LoadCase("Crowd", "live", category="C")
    case.check()
    assert case.psi_factors == (0.7, 0.7, 0.6)
    case = LoadCase("Roof", "live", category="no such")
    case.check()
    assert case.category == "A" and case.psi_factors == (0.7, 0.5, 0.3)
    case = LoadCase("Snow", "snow", psi=[0.7, 0.5, 0.2])
    case.check()
    assert case.category == "low" and case.psi_factors == (0.7, 0.5, 0.2)
    assert case.recommended_psi == (0.5, 0.2, 0.0)
    assert LoadCase("Rain", "rain").psi_factors is None
    for kind, categories in CATEGORIES.items():
        assert kind in KINDS
        for words, psi in categories.values():
            assert words and all(0 <= v <= 1 for v in psi) and psi[0] >= psi[1] >= psi[2]


@pytest.mark.parametrize("name, short", [
    ("Crowd 5 kN/m²", "Crowd"), ("Wind", "Wind"), ("Load case 1", "Load case 1"),
    ("Live 4.79 kPa roof", "Live 4.79 kPa roof"), ("Snow 30 psf", "Snow"),
    ("Machine 12.5 kN", "Machine"), ("5 kN/m²", "5 kN/m²"), ("Phase 2", "Phase 2"),
])
def test_the_short_name_drops_only_a_size_at_the_end(name, short):
    assert LoadCase(name).short_name == short


def test_self_weight_goes_in_the_only_case_or_a_dead_one_and_comes_out_of_all():
    project = templates.cantilever()
    project.self_weight = True
    assert project.load_cases[1].self_weight and len(project.load_cases) == 1
    project = frame()
    project.self_weight = False
    assert not project.self_weight
    project.self_weight = True
    assert project.load_cases[1].self_weight
    project.self_weight = False
    project.update_load_case(1, LoadCase("Self-weight", "other"))
    project.self_weight = True  # no dead case is left, so it makes one
    assert project.load_cases[4].name == "Self-weight (2)" and project.load_cases[4].self_weight


def test_deleting_a_load_case_takes_it_out_of_the_combinations():
    project = with_combinations()
    typed = project.add_combination(Combination("Mine", "strength", {1: 1.2, 2: 1.0, 3: 0.5}))
    project.current_case = 3
    project.delete_load_case(3)
    assert list(project.load_cases) == [1, 2] and project.current_case == 2
    assert project.combinations[typed].factors == {1: 1.2, 2: 1.0}
    left = [c for c in project.combinations.values() if c.generated]
    assert left and all(3 not in (*c.factors, *c.leads, *c.without) for c in left)


def test_a_load_case_that_a_study_runs_or_the_last_one_isnt_deleted():
    project = with_combinations()
    project.add_study("static", loads=StudyLoads("case", 3))
    with refused("Study 'Wind' runs this load case"):
        project.delete_load_case(3)
    cid = next(k for k, c in project.combinations.items() if 2 in c.factors)
    project.add_study("static", loads=StudyLoads("combination", cid))
    with refused("runs a combination that includes it"):
        project.delete_load_case(2)
    assert list(project.load_cases) == [1, 2, 3]
    with refused("keeps at least one load case"):
        templates.cantilever().delete_load_case(1)


# ---- combinations --------------------------------------------------------------------------------

def test_a_typed_combination_is_checked_and_drops_factors_of_0():
    project = frame()
    cid = project.add_combination(Combination(" Mine ", "service", {1: 1, 2: 0.0, 3: "0.6"}))
    combination = project.combinations[cid]
    assert (combination.name, combination.factors) == ("Mine", {1: 1.0, 3: 0.6})
    assert not combination.generated
    for change, words in (({"factors": {9: 1.0}}, "Load case 9 doesn't exist"),
                          ({"factors": {1: "x"}}, "Each factor must be a number"),
                          ({"factors": {1: float("inf")}}, "finite"),
                          ({"purpose": "fire"}, "for strength or service"),
                          ({"name": "mine"}, "already a combination called"),
                          ({"name": ""}, "Give the combination a name")):
        with refused(words):
            project.add_combination(replace(Combination("Next"), **change))


def test_changing_a_generated_combination_makes_it_a_typed_one_but_renaming_doesnt():
    project = with_combinations()
    cid, c = next(iter(project.combinations.items()))
    project.update_combination(cid, replace(c, name="Main"))
    assert project.combinations[cid].generated and project.combinations[cid].rule == "6.10"
    project.update_combination(cid, replace(project.combinations[cid], factors={1: 1.4}))
    changed = project.combinations[cid]
    assert not changed.generated and changed.rule == "" and changed.leads == ()


def test_generating_again_keeps_the_typed_ones_and_the_ids_that_studies_use():
    project = frame()
    first = project.add_combination(Combination("Mine", "strength", {1: 1.0}))
    with_combinations(project)
    last = project.add_combination(Combination("Other", "strength", {1: 2.0}))
    ids = {c.name: cid for cid, c in project.combinations.items()}
    project.add_study("static", loads=StudyLoads("combination", ids["ULS-2"]))
    with_combinations(project, dead_at_one=False)
    again = {c.name: cid for cid, c in project.combinations.items()}
    assert again["ULS-2"] == ids["ULS-2"] and "ULS-9" in ids and "ULS-9" not in again
    assert list(project.combinations)[0] == first and list(project.combinations)[-1] == last
    assert project.generated_with == Options(dead_at_one=False)
    before = project.combinations
    with refused("runs a combination that would be gone"):
        with_combinations(project, strength=False)
    assert project.combinations == before


def test_a_combination_that_a_study_runs_isnt_deleted():
    project = with_combinations()
    cid = next(iter(project.combinations))
    project.add_study("static", loads=StudyLoads("combination", cid))
    with refused("Study 'ULS-1' runs this combination"):
        project.delete_combination(cid)
    project.studies[max(project.studies)].loads = ALL
    project.delete_combination(cid)
    assert cid not in project.combinations


# ---- what a study applies ------------------------------------------------------------------------

def test_a_study_applies_all_the_loads_one_case_one_combination_or_an_envelope():
    project = with_combinations()
    assert project.load_sets(ALL) == [LoadSet("All loads", {1: 1.0, 2: 1.0, 3: 1.0})]
    assert project.load_sets(StudyLoads("case", 3)) == [LoadSet("Wind", {3: 1.0})]
    cid, c = next(iter(project.combinations.items()))
    assert project.load_sets(StudyLoads("combination", cid)) == [LoadSet(c.name, c.factors, cid)]
    names = [s.name for s in project.load_sets(StudyLoads("envelope", "strength"))]
    assert names == [f"ULS-{n}" for n in range(1, 11)]
    assert len(project.load_sets(StudyLoads("envelope", "service"))) == 5
    assert len(project.load_sets(StudyLoads("envelope", "every"))) == 15


def test_a_study_is_named_by_its_loads():
    project = with_combinations()
    names = [project.studies[project.add_study("static", loads=loads)].name for loads in (
        StudyLoads("case", 2), StudyLoads("combination", 1), StudyLoads("envelope", "strength"),
        StudyLoads("envelope", "service"), StudyLoads("envelope", "every"), ALL)]
    assert names == ["Floor 5 kN/m²", "ULS-1", "Strength envelope", "Service envelope",
                     "Envelope", "All loads (2)"]
    copy = project.add_study("static", source=project.studies[4])
    assert project.studies[copy].loads == StudyLoads("case", 2)


def test_a_study_still_named_by_its_loads_goes_by_the_new_ones():
    project = with_combinations()
    strength = StudyLoads("envelope", "strength")
    project.set_study_loads(1, strength)
    assert project.studies[1].name == "Strength envelope" and project.studies[1].loads == strength
    second = project.add_study("static", loads=StudyLoads("case", 3))
    project.set_study_loads(second, strength)
    assert project.studies[second].name == "Strength envelope (2)"
    project.set_study_loads(second, StudyLoads("combination", 2))  # with a number after it too
    assert project.studies[second].name == "ULS-2"
    project.rename_study(second, "Gale")
    project.set_study_loads(second, ALL)
    assert project.studies[second].name == "Gale" and project.studies[second].loads == ALL
    with refused("Load case 9 doesn't exist"):
        project.set_study_loads(second, StudyLoads("case", 9))
    modal = next(sid for sid, study in project.studies.items() if study.kind == "modal")
    project.set_study_loads(modal, strength)  # it applies none
    assert (project.studies[modal].name, project.studies[modal].loads) == ("6 modes", ALL)


@pytest.mark.parametrize("loads, words", [
    (StudyLoads("some"), "applies all, case, combination or envelope loads"),
    (StudyLoads("case", 9), "Load case 9 doesn't exist"),
    (StudyLoads("case"), "Say which case"),
    (StudyLoads("combination", True), "Say which combination"),
    (StudyLoads("envelope", "fire"), "of strength, service or every combinations"),
    (StudyLoads("all", 1), "names none"),
])
def test_loads_a_study_cant_apply_are_refused(loads, words):
    with refused(words):
        with_combinations().add_study("static", loads=loads)


def test_an_envelope_may_wait_for_its_combinations_but_not_run():
    project = frame()
    project.add_study("static", loads=StudyLoads("envelope", "strength"))
    with refused("There are no strength combinations for the envelope yet"):
        project.load_sets(StudyLoads("envelope", "strength"))


def test_a_modal_study_applies_no_loads():
    project = with_combinations()
    sid = project.add_study("modal", loads=StudyLoads("combination", 1))
    assert project.studies[sid].loads == ALL and project.studies[sid].name == "6 modes (2)"


# ---- the file ------------------------------------------------------------------------------------

def test_the_file_keeps_load_cases_combinations_and_study_loads(tmp_path):
    project = with_combinations(frequent=True)
    project.update_load_case(2, LoadCase("Floor", "live", category="C", psi=(0.6, 0.5, 0.4)))
    project.add_combination(Combination("Mine", "service", {1: 1.0, 3: -0.5}))
    for loads in (StudyLoads("case", 3), StudyLoads("combination", 2),
                  StudyLoads("envelope", "strength")):
        project.add_study("static", loads=loads)
    path = tmp_path / "p.json"
    native_json.save(project, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == native_json.FILE_VERSION
    assert "node_loads" not in data and "self_weight" not in data["settings"]
    assert data["load_cases"][1]["psi"] == [0.6, 0.5, 0.4]
    assert data["load_cases"][1]["category"] == "C" and "psi" not in data["load_cases"][2]
    assert data["combinations"][-1] == {
        "id": 20, "name": "Mine", "purpose": "service",
        "factors": [{"case": 1, "factor": 1.0}, {"case": 3, "factor": -0.5}]}
    assert [s.get("loads") for s in data["studies"]] == [
        "all", None, "all", {"case": 3}, {"combination": 2}, {"envelope": "strength"}]
    assert native_json.load(path) == project


@pytest.mark.parametrize("name", sorted(ONE_CASE))
@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_an_older_file_opens_as_one_load_case_with_the_same_loads(name, version):
    project = ONE_CASE[name]()
    project.ensure_studies()
    if version < 4 and any(s.shape not in ("rectangle", "circle", "pipe", "general")
                           for s in project.sections.values()):
        pytest.skip("its sections came with version 4")
    opened = native_json.from_dict(as_version(native_json.to_dict(project), version))
    assert opened == project
    case, = opened.load_cases.values()
    assert case.name == "Load case 1" and case.self_weight == project.self_weight


@pytest.mark.parametrize("change, words", [
    (lambda d: d.update(load_cases=[]), "has no load cases"),
    (lambda d: d.pop("load_cases"), "damaged or incomplete"),
    (lambda d: d["load_cases"][1].update(id=1), "Two load cases have the id 1"),
    (lambda d: d["load_cases"][1].update(id=0), "load case's id must be a whole number"),
    (lambda d: d["load_cases"][1].update(id=2**31), "under 2,147,483,647"),
    (lambda d: d["load_cases"][1].update(name="Wind"), "already a load case called 'Wind'"),
    (lambda d: d["load_cases"][1].update(kind="x"), "type must be one of"),
    (lambda d: d["load_cases"][1].update(psi=[1, 2]), "all three ψ factors"),
    (lambda d: d["load_cases"][2]["node_loads"][0].update(node=99), "Node 99 doesn't exist"),
    (lambda d: d["load_cases"][0].update(self_weight="false"),
     "self_weight of load case 'Self-weight' must be true or false, not 'false'"),
    (lambda d: d["load_cases"][0].update(self_wieght=True),
     "Load case 'Self-weight' has 'self_wieght', which Flexus doesn't know"),
    (lambda d: d["load_cases"][1].update(category="H"),
     "Load case 'Floor 5 kN/m²' can't have the category 'H'"),
    (lambda d: d["load_cases"][2].update(category="A"),
     "Load case 'Wind' can't have the category 'A'"),
    (lambda d: d["combinations"][1].update(id=1), "Two combinations have the id 1"),
    (lambda d: d["combinations"][0]["factors"].append({"case": 1, "factor": 1}),
     "two factors for one load case"),
    (lambda d: d["combinations"][0]["factors"].append({"case": 9, "factor": 1}),
     "Load case 9 doesn't exist"),
    (lambda d: d["combinations"][0].pop("purpose"), "damaged or incomplete"),
    (lambda d: d["combinations"][0].update(factor=1.0, use=1),
     "Combination 'ULS-1' has 'factor' and 'use', which Flexus doesn't know"),
    (lambda d: d["combinations"][0].update(code="en-7"),
     "code of combination 'ULS-1' must be one of en-6.10, "),
    (lambda d: d["studies"][0].update(loads="some"), "A study's loads must be"),
    (lambda d: d["studies"][0].update(loads={"case": 9}), "Load case 9 doesn't exist"),
    (lambda d: d["studies"][0].update(loads={"case": 1, "all": 1}), "A study's loads must be"),
    (lambda d: d["studies"][0].update(loads={"envelope": "x"}), "An envelope is of"),
    (lambda d: d["studies"][0].update(load={"envelope": "strength"}),
     "Study 'All loads' has 'load', which Flexus doesn't know"),
    (lambda d: d.update(generated_with={"code": "en-6.10", "colour": 1}), "damaged"),
    (lambda d: d.update(generated_with={"code": "x"}), "The code must be one of"),
    (lambda d: d.update(generated_with={"code": "lrfd-22", "sds": "0.5"}),
     "S_DS must be a number"),
])
def test_a_file_whose_loads_are_wrong_is_refused_with_a_clear_message(change, words):
    data = json.loads(json.dumps(native_json.to_dict(with_combinations())))
    change(data)
    with refused(words):
        native_json.from_dict(data)


def test_a_combination_without_a_code_in_the_file_is_a_typed_one():
    data = json.loads(json.dumps(native_json.to_dict(with_combinations())))
    data["combinations"][0]["code"] = None
    combination = native_json.from_dict(data).combinations[1]
    assert not combination.generated
    assert (combination.rule, combination.leads, combination.note) == ("", (), "")


def test_an_older_file_may_say_more_of_a_study_than_flexus_knows():
    data = as_version(native_json.to_dict(templates.cantilever()), 4)
    data["studies"][0]["colour"] = "red"
    assert native_json.from_dict(data) == native_json.from_dict(
        as_version(native_json.to_dict(templates.cantilever()), 4))


def test_what_a_file_says_of_load_cases_that_are_gone_is_dropped():
    data = json.loads(json.dumps(native_json.to_dict(with_combinations())))
    data["combinations"][0]["leads"], data["combinations"][0]["without"] = [2, 9], [8]
    combination = native_json.from_dict(data).combinations[1]
    assert (combination.leads, combination.without) == ((2,), ())


# ---- copies and undo -----------------------------------------------------------------------------

def test_a_copy_shares_nothing_that_an_edit_changes():
    project = with_combinations()
    copy = copy_project(project)
    assert copy == project and copy.current_case == project.current_case
    copy.load_cases[3].node_loads.clear()
    copy.load_cases[2].name = "Changed"
    copy.combinations[1].factors[1] = 9.0
    copy.delete_combination(2)
    assert project == with_combinations()


def test_undo_brings_back_the_load_cases_and_the_combinations():
    session = ProjectSession(frame())
    before = copy_project(session.project)
    session.edit("Generate combinations", with_combinations)
    assert len(session.project.combinations) == 15
    session.edit("Delete load case Wind", lambda project: project.delete_load_case(3))
    session.undo()
    session.undo()
    assert session.project == before
    session.redo()
    assert len(session.project.combinations) == 15


# ---- which results an edit makes out of date, and the current load case --------------------------

@pytest.fixture
def solved():
    """A session of the portal frame with its combinations (generated) and results of a study of
    each kind of loads: 1 all loads, 2 modal, 3 buckling, 4 the wind, 5 the combination ULS-1,
    6 the strength envelope and 7 the service one."""
    project = with_combinations()
    for loads in (StudyLoads("case", 3), StudyLoads("combination", 1),
                  StudyLoads("envelope", "strength"), StudyLoads("envelope", "service")):
        project.add_study("static", loads=loads)
    session = ProjectSession(project)
    for sid in project.studies:
        session.set_study_results(sid, f"results of {sid}")
    return session


def factors_of(cid, **changes):
    """An edit that gives combination ``cid`` other values."""
    return lambda p: p.update_combination(cid, replace(p.combinations[cid], **changes))


def settings_of(lid, **changes):
    return lambda p: p.update_load_case(lid, replace(p.load_cases[lid], **changes))


@pytest.mark.parametrize("change, outdated", [
    (factors_of(2, factors={1: 1.2}), [6]),  # one of strength, which only its envelope runs
    (factors_of(1, name="Main"), [5, 6]),  # its results are named by it
    (factors_of(2, purpose="service"), [6, 7]),
    (lambda p: p.delete_combination(15), [7]),
    (lambda p: p.add_combination(Combination("Mine", "strength", {1: 1.0})), [6]),
    (lambda p: with_combinations(p, quasi_permanent=True), [7]),
    (settings_of(3, name="West wind"), [4]),  # the combinations have factors, not names
    (settings_of(3, kind="snow", psi=(0.7, 0.5, 0.2)), []),  # until they are generated again
    (lambda p: with_combinations(p, dead_at_one=True), None),  # which changes nothing
    (settings_of(3, name="Wind", self_weight=True), None),
    (settings_of(3, name="West wind", self_weight=True), None),
    (lambda p: p.add_load_case(LoadCase("Snow", "snow")), None),
    (lambda p: p.delete_load_case(1), "refused"),
    (lambda p: (p.delete_combination(15), p.delete_member_load(2, case=2)), None),
    (lambda p: (p.delete_combination(15), p.rename_study(1, "Everything")), None),
])
def test_an_edit_of_the_combinations_leaves_the_results_of_the_same_loads(solved, change,
                                                                         outdated):
    heard, before = [], solved.study_results
    solved.subscribe(heard.append)
    if outdated == "refused":  # a study runs a combination that includes it
        with refused("runs a combination that includes it"):
            solved.edit("Change", change)
        assert solved.study_results == before and heard == []
        return
    solved.edit("Change", change)
    gone = list(before) if outdated is None else outdated
    assert list(solved.study_results) == [sid for sid in before if sid not in gone]
    assert list(solved.stale_study_results) == gone
    event, = heard
    assert event.all_studies == (outdated is None) and event.dropped_studies == tuple(gone)
    assert event.edited_studies == tuple(outdated or ()) and event.model
    solved.undo()
    assert solved.study_results == before and heard[-1].restored_studies == tuple(gone)


def test_an_envelope_of_its_first_combination_has_other_loads():
    project = frame()
    project.add_study("static", loads=StudyLoads("envelope", "service"))
    session = ProjectSession(project)
    for sid in (1, 4):
        session.set_study_results(sid, "results")
    session.edit("Add", lambda p: p.add_combination(Combination("Mine", "strength", {1: 1.0})))
    assert list(session.study_results) == [1, 4]
    session.edit("Add", lambda p: p.add_combination(Combination("Other", "service", {1: 1.0})))
    assert list(session.study_results) == [1]


def test_choosing_a_load_case_is_no_edit_and_undo_keeps_it(solved, tmp_path):
    solved.save_as(tmp_path / "p.json")
    heard, before = [], solved.study_results
    solved.subscribe(heard.append)
    solved.choose_case(3)
    assert [event.kind for event in heard] == ["case"] and solved.project.current_case == 3
    solved.choose_case(3)  # it is already
    assert len(heard) == 1
    assert not solved.dirty and not solved.can_undo and solved.study_results == before
    with refused("Load case 9 doesn't exist"):
        solved.choose_case(9)
    solved.edit("Add a load", lambda p: p.add_node_load(1, NodeLoad(fx=1.0)))
    assert 1 in solved.project.load_cases[3].node_loads and solved.project.current_case == 3
    solved.choose_case(2)
    solved.undo()
    assert solved.project.current_case == 2
    solved.choose_case(1)
    solved.redo()
    assert solved.project.current_case == 1
    added = solved.edit("Add a load case", lambda p: p.add_load_case(LoadCase("Snow", "snow")))
    solved.choose_case(added)
    solved.undo()  # it is gone
    assert solved.project.current_case in solved.project.load_cases


# ---- results -------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(ONE_CASE))
def test_an_examples_loads_split_into_cases_give_the_same_results(name):
    """The order in which the loads are added up is the one difference, so to round-off."""
    whole = ONE_CASE[name]()
    split = ONE_CASE[name]()
    points, along, weight = split.node_loads, split.member_loads, split.self_weight
    split.node_loads, split.member_loads, split.self_weight = {}, {}, False
    split.add_load_case(LoadCase("Points", "wind", node_loads=points))
    split.add_load_case(LoadCase("Weight", "dead", self_weight=weight))
    split.add_load_case(LoadCase("Along", "live", member_loads=along))
    for project in (whole, split):
        project.settings.elements_per_member = 2
    results = [reports.analyze(p, modal=False, buckling=False).static for p in (whole, split)]
    scale = max(abs(v) for d in results[0].displacements.values() for v in d)
    for node, moved in results[0].displacements.items():
        assert np.allclose(results[1].displacements[node], moved, rtol=0, atol=1e-10 * scale)
    assert np.allclose(results[0].applied, results[1].applied, rtol=1e-12)


def test_the_mesh_carries_the_loads_of_the_cases_it_is_given_times_their_factors():
    project = frame()
    factors = {1: 1.35, 3: -1.5, 2: 0.0}
    mesh = build_mesh(project, factors)
    assert mesh.factors == {1: 1.35, 3: -1.5}
    wind = project.load_cases[3].node_loads
    model = mesh.model
    assert {n: tuple(np.atleast_1d(f)[:3]) for n, f in model._nodal_loads.items()} == {
        n: (-1.5 * w.fx, -1.5 * w.fy, -1.5 * w.fz) for n, w in wind.items()}
    applied = reports.applied_load(project, mesh)
    each = [reports.case_load(project, mesh, project.load_cases[k]) for k in (1, 3)]
    assert np.allclose(applied, 1.35 * each[0] - 1.5 * each[1])
    static = reports.solve_static(project, mesh)
    assert np.allclose(static.reaction_total, -applied, atol=1e-6 * np.abs(applied).max())


def test_sections_that_count_for_less_weigh_what_they_are():
    """``taken`` gives the section that a design code takes a member's for: the model is as stiff as
    that one, and carries the weight of the project's own."""
    project, other = frame(), frame()
    slim = SectionDef("box", dict(h=0.2, b=0.1, t=0.004))
    for name, section in other.sections.items():
        other.update_section(name, name, slim)
        assert section != slim
    mesh = build_mesh(project, {1: 1.0, 3: 1.0}, taken=lambda section: slim)
    whole, slender = (build_mesh(each, {1: 1.0, 3: 1.0}) for each in (project, other))
    weights = [reports.case_load(project, each, project.load_cases[1])[2]
               for each in (mesh, whole)]
    assert weights[0] == weights[1] < 0
    assert reports.case_load(other, slender, other.load_cases[1])[2] > 0.9 * weights[1]
    # Without the weight, it moves as the frame of the slim ones does.
    moved = [reports.solve_static(each, build_mesh(each, {3: 1.0}, taken=taken)).displacements
             for each, taken in ((project, lambda section: slim), (other, None))]
    assert all(np.allclose(moved[0][node], moved[1][node], rtol=1e-9) for node in moved[0])
    assert all(mesh.sections[mid] == whole.sections[mid] for mid in project.members)


def test_loads_in_a_case_that_isnt_applied_dont_stop_it():
    """A load at a node with no member is a problem only where it would be applied."""
    project = frame()
    project.add_node(50, (0.0, 0.0, 99.0))
    project.add_node_load(50, NodeLoad(fx=1.0), case=3)
    build_mesh(project, {1: 1.0, 2: 1.5})
    with refused("Node 50 has a load"):
        build_mesh(project)


# ---- what they come to (flexus.app.loads) --------------------------------------------------------

@pytest.mark.parametrize("name", ["portal_frame", "releases_and_moments", "shear_roll_inclined",
                                  "space_frame", "bridge"])
def test_the_total_of_a_load_case_is_what_an_analysis_applies(name):
    """Point loads, loads along members in global and in member axes, and own weight, worked out
    without a mesh."""
    project = bridge() if name == "bridge" else small(name)
    mesh = build_mesh(project)
    for lid, case in project.load_cases.items():
        wanted = case_load(project, mesh, case)
        assert np.allclose(case_total(project, lid), wanted, rtol=0,
                           atol=1e-9 * np.abs(wanted).max())


def test_the_footbridges_totals_are_the_mockups():
    project = bridge()
    kn = [case_total(project, lid) / 1e3 for lid in project.load_cases]
    assert np.allclose(kn, [(0, 0, -100.3), (0, 0, -540), (0, 28.2, 0)], rtol=0, atol=0.05)
    strength = total_load(project, project.combinations[1].factors)
    assert np.allclose(strength / 1e3, (0, 25.4, -945.4), rtol=0, atol=0.1)


def test_loads_that_balance_come_to_0_not_to_round_off():
    project = frame()
    project.load_cases[3].node_loads = {n: NodeLoad(fx=fx) for n, fx in
                                        ((1, 0.1), (2, 0.2), (3, -0.3))}
    assert 0.1 + 0.2 - 0.3 != 0
    assert list(case_total(project, 3)) == [0, 0, 0]
    assert list(total_load(project, {3: 1.5})) == [0, 0, 0]
    assert list(total_load(project, {})) == [0, 0, 0]


def test_a_total_is_worked_out_once_until_the_project_is_edited(monkeypatch):
    session, asked = ProjectSession(frame()), []
    monkeypatch.setattr("flexus.app.loads._case_total",
                        lambda *a, real=_case_total: asked.append(a) or real(*a))
    before = case_total(session.project, 3)
    assert list(total_load(session.project, {3: 2.0})) == list(2 * before)
    assert len(asked) == 1
    node = next(iter(session.project.load_cases[3].node_loads))
    session.edit("Edit load", lambda p: p.update_node_load(node, node, NodeLoad(fx=7e3), case=3))
    assert case_total(session.project, 3)[0] != before[0]
    session.undo()
    assert list(case_total(session.project, 3)) == list(before)


def test_a_load_case_says_which_combinations_it_is_in():
    project = bridge()
    assert used_in(project, 1) == "10 of 10 strength and 5 of 5 service combinations"
    assert used_in(project, 3) == "6 of 10 strength and 3 of 5 service combinations"
    project = frame()
    assert used_in(project, 1) == "No combination"
    project.add_combination(Combination("Uplift", "strength", {1: 0.9, 3: 1.5}))
    assert used_in(project, 1) == "1 of 1 strength combination"
    assert used_in(project, 2) == "No combination"


def sources(project):
    """Where the factors of each combination come from, by its name."""
    return {c.name: source_of(c, project.load_cases) for c in project.combinations.values()}


def test_a_generated_combination_says_where_its_factors_come_from():
    """ULS-1's note is as the Combinations board has it."""
    european = sources(bridge())
    assert european["ULS-1"] == "EN 1990, 6.10. Crowd leads, so Wind is × ψ₀: 1.5 × 0.6 = 0.9."
    assert european["ULS-3"] == "EN 1990, 6.10. Crowd, no wind."
    assert european["ULS-6"] == ("EN 1990, 6.10. Crowd leads, so Wind is × ψ₀: 1.5 × 0.6 = 0.9. "
                                 "Dead load at 1.0.")
    american = sources(with_combinations(code="lrfd-22"))
    assert american["LRFD-2"] == "ASCE 7-22, 2.3.1 (2a)."
    assert american["LRFD-4"] == "ASCE 7-22, 2.3.1 (4a). Without live load."
    typed = frame()
    typed.add_combination(Combination("Mine", "strength", {1: 1.0}))
    assert sources(typed) == {"Mine": ""}


@pytest.mark.parametrize("note", [
    "6.10. Crowd leads, so Wind and Snow are × ψ₀: 1.5 × 0.6 = 0.9 and 1.5 × 0.5 = 0.75.",
    "6.10. Crowd leads, so Gusts and Snow are × ψ₀: 1.5 × 0.6 = 0.9 and 1.5 × 0.5 = 0.75.",
    "6.10. Gusts leads, so Crowd is × ψ₀: 1.5 × 0.7 = 1.05. No snow, dead load at 1.0.",
    "6.10a. Crowd, Wind and Snow are × ψ₀: 1.5 × 0.7 = 1.05, 1.5 × 0.6 = 0.9 and "
    "1.5 × 0.5 = 0.75.",
    "6.10b. Snow leads, so Crowd and Wind are × ψ₀: 1.5 × 0.7 = 1.05 and 1.5 × 0.6 = 0.9.",
    # Where the partial factor is 1 there is no product. A ψ of 0 says why a load isn't in it.
    "6.12b. Quake leads, so Crowd, Wind, Gusts and Snow are × ψ₂ = 0.6, 0, 0 and 0. Reversed.",
    "6.14b. Wind leads, so Crowd and Snow are × ψ₀ = 0.7 and 0.5.",
    "6.15b. Wind leads, so it is × ψ₁ = 0.2, and Crowd and Snow are × ψ₂ = 0.6 and 0.",
    "6.15b. Crowd leads, so it is × ψ₁ = 0.7, and Wind, Gusts and Snow are × ψ₂ = 0.",
    "6.15b. Snow leads, so it is × ψ₁ = 0.2, and Wind and Gusts are × ψ₂ = 0. No crowd.",
    "6.16b. Crowd, Wind, Gusts and Snow are × ψ₂ = 0.6, 0, 0 and 0.",
])
def test_the_note_of_en_1990_works_out_the_loads_that_are_times_psi(note):
    project = bridge()
    for name, kind in (("Gusts", "wind"), ("Snow", "snow"), ("Quake", "earthquake")):
        project.add_load_case(LoadCase(name, kind))
    code = "en-6.10ab" if note.startswith(("6.10a", "6.10b")) else "en-6.10"
    with_combinations(project, code=code, frequent=True, quasi_permanent=True)
    assert f"EN 1990, {note}" in sources(project).values()


def test_a_note_works_out_nothing_that_isnt_so_any_more():
    project = bridge()
    project.update_load_case(3, LoadCase("Wind", "wind", psi=(0.5, 0.2, 0.0)))
    changed = sources(project)
    assert changed["ULS-1"] == "EN 1990, 6.10. Crowd leads."
    assert changed["ULS-2"] == "EN 1990, 6.10. Wind leads, so Crowd is × ψ₀: 1.5 × 0.7 = 1.05."
    project.update_load_case(3, LoadCase("Wind", "other"))  # which has no ψ factors
    assert sources(project)["ULS-1"] == "EN 1990, 6.10. Crowd leads."


@pytest.mark.parametrize("loads, generated", [
    (StudyLoads("envelope", "strength"), True), (StudyLoads("combination", 1), True),
    (StudyLoads("combination", 99), False), (StudyLoads("case", 1), False), (ALL, False)])
def test_results_of_combinations_that_the_load_cases_have_changed_under_say_so(loads, generated):
    """And the problems say it once, whether an analysis has said it or not."""
    def solved():
        return reports.analyze(project, modal=False, buckling=False, loads=loads)

    project = with_combinations()
    project.add_combination(Combination("Mine", "service", {1: 1.0, 3: 0.5}), 99)
    assert solved().notes == [] == problems.collect(project)
    project.update_load_case(3, replace(project.load_cases[3], kind="snow"))
    results = solved()
    assert results.notes == ([OUTDATED] if generated else [])
    assert (f"• {OUTDATED}" in reports.summary(results, project)) == generated
    assert [p.message for p in problems.collect(project, results)] == [OUTDATED]
    options = project.generated_with
    project.replace_generated(generate(project.load_cases, options).combinations, options)
    assert problems.collect(project, results) == []  # what an older analysis said is past

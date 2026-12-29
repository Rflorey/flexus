"""The lengths that members buckle over in a buckling study (flexus.app.studylengths), against
Euler's struts and the lengths of the footbridge's top chords, and which members they are offered
for."""

import math
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import design, reports, studylengths, templates
from flexus.core import units
from flexus.core.design.lengths import survey
from flexus.core.model.loads import Combination, StudyLoads
from flexus.core.model.project import (MaterialDef, MemberDef, MemberDesign, NodeLoad, Project,
                                       ProjectError, SectionDef)

MOVES = ("ux", "uy", "uz")
ALL = (*MOVES, "rx", "ry", "rz")
IPE_300 = {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015}


def model(nodes, members, supports, loads, elements=4):
    """A project of ``nodes`` and ``members`` (pairs of them), both numbered from 1, all of an IPE
    300, with ``loads`` {node: forces}."""
    project = Project()
    project.settings.elements_per_member = elements
    project.add_material("Steel", MaterialDef(210e9, 0.3))
    project.add_section("IPE 300", SectionDef("i", dict(IPE_300)))
    for k, xyz in enumerate(nodes, 1):
        project.add_node(k, xyz)
    for k, (start, end) in enumerate(members, 1):
        project.add_member(k, MemberDef(start, end, "IPE 300", "Steel"))
    for node, dofs in supports.items():
        project.add_support(node, dofs)
    for node, forces in loads.items():
        project.add_node_load(node, NodeLoad(**forces))
    return project


def buckled(project, loads=None):
    more = {} if loads is None else {"loads": loads}
    return reports.analyze(project, static=False, modal=False, buckling=True, **more)


def strut(force=-1e5, elements=4):
    """12 m in three members between pins, so slender about its weak axis that its found length
    is one to look at."""
    return model([(0, 0, 0), (4, 0, 0), (8, 0, 0), (12, 0, 0)], [(1, 2), (2, 3), (3, 4)],
                 {1: (*MOVES, "rx"), 4: ("uy", "uz")}, {4: dict(fx=force)}, elements)


def test_a_strut_between_pins_buckles_over_its_own_length():
    project = strut()
    found = studylengths.study_lengths(project, buckled(project))
    lines = design.lengths_of(project)
    assert lines.to_look_at.tolist() == [[False, True]] * 3
    for mid in (1, 2, 3):
        assert found.of(mid, "z") == pytest.approx(12.0, rel=1e-3)
        assert found.of(mid, "y") is None  # held in a way that was found, so nothing to offer
        assert found.source(mid, "z") == f"The length member {mid} buckles over in mode 1"
    # About y its load factor is that of the first mode that moves it up and down.
    assert found.length[:, 0] == pytest.approx(12.0, rel=1e-3)
    assert (found.factor[:, 0] > found.factor[:, 1]).all()


def test_a_cantilever_in_pieces_buckles_over_twice_its_length():
    project = model([(0, 0, 0), (0, 0, 3), (0, 0, 6), (0, 0, 9)], [(1, 2), (2, 3), (3, 4)],
                    {1: ALL}, {4: dict(fz=-1e5)})
    found = studylengths.study_lengths(project, buckled(project))
    for mid in (1, 2, 3):
        assert found.of(mid, "z") == pytest.approx(18.0, rel=1e-3)


def test_nothing_is_offered_where_what_holds_a_member_was_found():
    # A portal that sways over its pinned feet: the lengths found are between its joints. How
    # much more a swaying frame needs is a check of its own.
    project = model([(0, 0, 0), (0, 0, 4), (8, 0, 4), (8, 0, 0)], [(1, 2), (2, 3), (4, 3)],
                    {1: MOVES, 4: MOVES}, {2: dict(fz=-1e5), 3: dict(fz=-1e5)})
    project.settings.planar = True
    found = studylengths.study_lengths(project, buckled(project))
    assert not found.offers.any()
    # It knows, all the same, that the columns sway: they are longer than between their ends.
    assert found.length[0, 0] > 1.9 * 4.0


def test_a_member_that_nothing_presses_has_the_length_between_what_holds_it():
    project = strut(force=1e5)
    project.add_node_load(3, NodeLoad(fx=-3e5))  # the first two are pressed, the last is pulled
    found = studylengths.study_lengths(project, buckled(project))
    assert found.of(3, "z") == 12.0
    assert found.source(3, "z") == ("Nothing presses member 3 in the buckling study, so this is "
                                    "its whole length between what holds it")
    # The last helps to hold the others.
    assert found.of(1, "z") == pytest.approx(found.of(2, "z")) and 7.0 < found.of(1, "z") < 11.0


def test_a_member_that_nothing_presses_or_holds_has_no_length():
    # A ring of 40 members on four posts, pushed outwards all round, so that it is in tension.
    # The posts keep it from moving up and down, and nothing keeps it from moving sideways.
    turn = [math.radians(9 * k) for k in range(40)]
    feet = {41 + k: 1 + 10 * k for k in range(4)}
    nodes = [(5 * math.cos(a), 5 * math.sin(a), 3) for a in turn]
    nodes += [(*nodes[node - 1][:2], 0) for node in feet.values()]
    members = [(k, k % 40 + 1) for k in range(1, 41)] + list(feet.items())
    pushed = {k + 1: dict(fx=1e4 * math.cos(a), fy=1e4 * math.sin(a), fz=-1e3)
              for k, a in enumerate(turn)}
    project = model(nodes, members, dict.fromkeys(feet, ALL), pushed, elements=2)
    found = studylengths.study_lengths(project, buckled(project))
    assert design.to_look_at(project) == list(range(1, 41))
    assert np.isnan(found.length[:40, 1]).all() and not found.offers.any()
    assert found.of(7, "z") is None


def test_a_study_of_one_element_to_a_member_cannot_say():
    project = strut(elements=1)
    with pytest.raises(ProjectError, match="has 1 element in each member.*Give it 2 or more"):
        studylengths.study_lengths(project, buckled(project))


def test_the_combination_that_is_the_nearest_to_buckling_is_the_one_that_counts():
    project = strut()
    lid = next(iter(project.load_cases))
    for name, factor in (("Pull", -1.0), ("Light", 0.5), ("Full", 1.5), ("Most", 1.2)):
        project.add_combination(Combination(name, "strength", {lid: factor}))
    results = buckled(project, StudyLoads("envelope", "strength"))
    found = studylengths.study_lengths(project, results)
    assert found.of(2, "z") == pytest.approx(12.0, rel=1e-3)
    assert found.source(2, "z") == ("The length member 2 buckles over in Full, the combination "
                                    "nearest to buckling")
    assert found.factor[1, 1] == pytest.approx(results.buckling_envelope.found[2].load_factors[0])


def test_the_top_chords_of_the_footbridge():
    project = templates.footbridge_with_combinations()
    for cid, combination in list(project.combinations.items()):
        if combination.name not in ("ULS-1", "ULS-2"):  # ULS-1 is the nearest of them all
            project.delete_combination(cid)
    found = studylengths.study_lengths(
        project, buckled(project, StudyLoads("envelope", "strength")))
    offered = [(mid, axis) for mid in project.members for axis in "yz"
               if found.of(mid, axis) is not None]
    assert offered == [(mid, "z") for mid in range(25, 47)]
    # As the approved boards show them, from one end of a chord past its middle.
    lengths = [units.fmt_length(found.of(mid, "z")) for mid in range(25, 32)]
    assert lengths == ["8.50", "6.33", "5.45", "5.01", "4.79", "4.72", "4.79"]
    offered = [found.of(mid, "z") for mid in range(25, 47)]
    assert (units.fmt_length(min(offered)), units.fmt_length(max(offered))) == ("4.67", "8.50")
    assert all("ULS-1, the combination nearest to buckling" in found.source(mid, "z")
               for mid in range(25, 47))
    assert studylengths.typed_length(found.of(30, "z")) == 4.72


def test_what_was_typed_does_not_change_what_the_study_offers():
    project = strut()
    results = buckled(project)
    project = strut()
    project.set_member_design(1, MemberDesign(length_z=7.0))
    found = studylengths.study_lengths(project, results)
    assert found.of(1, "z") == pytest.approx(12.0, rel=1e-3)


def test_the_lengths_are_kept_for_the_latest_study():
    project = strut()
    results = buckled(project)
    assert studylengths.study_lengths(project, results) is studylengths.study_lengths(
        project, results)
    again = buckled(project)
    assert studylengths.study_lengths(project, again) is not studylengths.study_lengths(
        project, results)


def test_the_study_with_the_lowest_load_factor():
    light, heavy = strut(), strut(force=-2e5)
    results = {1: buckled(light), 2: None, 3: buckled(heavy),
               4: reports.analyze(light, static=True, modal=False, buckling=False)}
    assert studylengths.lowest(results) is results[3]
    assert studylengths.lowest({4: results[4]}) is None and studylengths.lowest({}) is None


# ---- how a length is shown and typed -----------------------------------------------------

@pytest.mark.parametrize("unit, value, text", [
    ("m", 3.0, "3.00"), ("m", 4.7221, "4.72"), ("m", 0.0, "0"), ("mm", 3.0, "3000"),
    ("mm", 0.0125, "12"), ("cm", 3.0, "300"), ("ft", 9.144, "30.00"), ("in", 3.048, "120.0")])
def test_lengths_line_up_in_a_column(unit, value, text):
    units.use(units.current().with_unit("length", unit))
    assert units.fmt_length(value) == text
    assert units.fmt_length(units.round_length(value)) == text


def test_a_length_is_typed_as_it_is_shown():
    assert studylengths.typed_length(4.7221) == 4.72
    assert studylengths.typed_length(math.pi) == 3.14


# ---- taking them ---------------------------------------------------------------------------

def test_taking_the_length_of_one_member():
    project = strut()
    found = studylengths.study_lengths(project, buckled(project))
    edit = studylengths.take(found, [2])
    assert edit.label == "Take the length of member 2 from the buckling study"
    assert edit.message == "Took the length of member 2 from the buckling study."
    edit.change(project)
    assert project.member_design == {2: MemberDesign(length_z=12.0)}  # about y it was found
    run = survey(project).run(2, "z")
    assert (run.length, run.k, run.to_look_at) == (12.0, 1.0, False)


def test_taking_the_lengths_of_several_says_which_kept_theirs():
    project = templates.footbridge_with_combinations()
    for cid, combination in list(project.combinations.items()):
        if combination.name != "ULS-1":
            project.delete_combination(cid)
    found = studylengths.study_lengths(
        project, buckled(project, StudyLoads("envelope", "strength")))
    edit = studylengths.take(found, project.members)
    assert edit.label == "Take the lengths of 22 members from the buckling study"
    assert edit.message == ("Took the lengths of 22 members from the buckling study. 109 kept "
                            "theirs, as Flexus found what holds them.")
    edit.change(project)
    assert sorted(project.member_design) == list(range(25, 47))
    assert project.member_design[30] == MemberDesign(length_z=4.72)
    assert not survey(project).to_look_at.any()
    assert studylengths.take(found, [30, 31, 101]).message == (
        "Took the lengths of 2 members from the buckling study. 1 kept its, as Flexus found what "
        "holds it.")


def test_a_length_from_the_study_replaces_what_was_typed_about_that_axis_alone():
    project = strut()
    found = studylengths.study_lengths(project, buckled(project))
    typed = MemberDesign(length_y=5.0, k_y=0.7, length_z=7.0, k_z=0.9, length_lt=3.0,
                         moment_factor=1.2, loads_at="centre")
    project.set_member_design(1, typed)
    studylengths.take(found, [1]).change(project)
    assert project.member_design[1] == replace(typed, length_z=12.0, k_z=None)
    with pytest.raises(ProjectError, match="nothing to add for that member"):
        studylengths.take(found, [1], axes="y")


def test_the_ends_of_a_cantilever_say_a_k_of_2_and_the_length_of_the_study_has_that_in_it():
    pieces = 12  # 12 m of an IPE 300, which is more than slender enough to look at
    nodes = [(0, 0, k) for k in range(pieces + 1)]
    project = model(nodes, [(k, k + 1) for k in range(1, pieces + 1)], {1: ALL},
                    {pieces + 1: dict(fz=-1e4)}, elements=2)
    lines = design.lengths_of(project)
    assert lines.run(1, "z").found_k == 2.0 and lines.unsure[0, 1]
    found = studylengths.study_lengths(project, buckled(project))
    studylengths.take(found, [1]).change(project)
    assert project.member_design[1].length_z == pytest.approx(24.0, abs=0.02)
    run = survey(project).run(1, "z")
    assert run.k == 1.0 and run.k * run.length == pytest.approx(24.0, abs=0.02)


def test_nothing_to_take():
    project = strut()
    found = studylengths.study_lengths(project, buckled(project))
    with pytest.raises(ProjectError) as one:
        studylengths.take(found, [1], axes=("y",))
    assert str(one.value) == (
        "The buckling study has nothing to add for that member: Flexus found what holds it, and "
        "its length is between those points.")
    with pytest.raises(ProjectError) as several:
        studylengths.take(found, [1, 2], axes=("y",))
    assert str(several.value) == (
        "The buckling study has nothing to add for those members: Flexus found what holds them, "
        "and their lengths are between those points.")


def test_lengths_that_were_taken_are_not_taken_again():
    """It would be an edit that changes nothing: a step to undo that undoes nothing, and the
    results gone for it."""
    project = strut()
    results = buckled(project)
    edit = studylengths.take(studylengths.study_lengths(project, results), [1])
    edit.change(project)
    after = studylengths.from_results(deepcopy(project), results)
    with pytest.raises(ProjectError, match=r"^Member 1 has the buckling study's length already\.$"):
        studylengths.take(after, [1])
    # With one that has not taken it yet there is something to take, for both: each reads as
    # it does now.
    studylengths.take(after, [1, 2]).change(project)
    after = studylengths.from_results(deepcopy(project), results)
    with pytest.raises(ProjectError,
                       match=r"^Those members have the buckling study's lengths already\.$"):
        studylengths.take(after, [1, 2])
    # Another length typed, or another k, is one to replace.
    for other in (MemberDesign(length_z=11.0), MemberDesign(length_z=12.0, k_z=0.9)):
        project.set_member_design(1, other)
        studylengths.take(studylengths.from_results(deepcopy(project), results), [1])


def test_what_to_do_before_there_are_lengths_to_take():
    project, pulled = strut(), strut(force=1e5)
    for one in (project, pulled):
        one.ensure_studies()
    assert [study.kind for study in project.studies.values()] == ["static", "modal", "buckling"]
    assert studylengths.missing(project, {}) == "Run the buckling study first"
    assert studylengths.missing(project, {1: buckled(project), 3: None}) == ""
    assert studylengths.missing(project, {3: buckled(project)}) == ""
    # One in which nothing is pressed ran and found nothing: running it again finds no more.
    found = {3: buckled(pulled)}
    assert not found[3].has("buckling")
    assert studylengths.missing(pulled, found) == studylengths.NOTHING_BUCKLES
    assert studylengths.nearest(pulled, found) == (None, studylengths.NOTHING_BUCKLES)
    # Another may find some.
    sid = pulled.next_study_id()
    pulled.studies[sid] = replace(pulled.studies[3])
    assert studylengths.missing(pulled, found) == "Run the buckling study first"
    del pulled.studies[3], pulled.studies[sid]
    assert studylengths.missing(pulled, {}) == "Add and run a buckling study first"

"""The agent's evals: the reference solutions pass every check, mutations of them fail the
check named, a recording plays back as it was made, and nothing personal gets into one.
No test calls the network."""

import json
import math
from pathlib import Path

import pytest
from agent_eval_references import REFERENCES, as_recording

from flexus.app.evals import TASKS, grade, recording
from flexus.app.evals.checks import Check, Grade
from flexus.core.model.project import MemberLoad, NodeLoad

NEEDS = {"dxf-portal": "ezdxf", "spreadsheet-frame": "openpyxl"}
ROOT = Path(__file__).parent / "data" / "agent_evals"
REPLY = ["The first vertical bending frequency is about 11.4 Hz (the sideways mode is 4.6 Hz)."]


def needs(task):
    if task in NEEDS:
        pytest.importorskip(NEEDS[task])


def solved(task_id, tmp_path, calls=None, mutate=None):
    """The session after the task's reference calls (or ``calls``), then ``mutate``, with
    every study of the task's kind run again if the model changed."""
    needs(task_id)
    task = TASKS[task_id]
    calls = REFERENCES[task_id]() if calls is None else calls
    session, mismatches = recording.play(as_recording(task, calls), tmp_path)
    assert mismatches == []
    if mutate is not None:
        session.edit("Mutate", mutate)
    return task, session


def graded(task_id, tmp_path, calls=None, mutate=None, replies=REPLY):
    task, session = solved(task_id, tmp_path, calls, mutate)
    return grade(task, session, replies=replies, folder=tmp_path)


def failed(found):
    return {c.name for c in found.checks if c.passed is False}


def test_there_are_eight_tasks_and_a_reference_for_each():
    assert len(TASKS) == 8 and set(REFERENCES) == set(TASKS)
    assert all(task.id == name and task.version >= 1 for name, task in TASKS.items())


@pytest.mark.parametrize("task_id", TASKS)
def test_the_reference_passes_every_check(task_id, tmp_path):
    found = graded(task_id, tmp_path)
    assert found.passed and found.score == 1, [c for c in found.checks if not c.passed]


# ---- mutations: each must fail the check named --------------------------------------------
def load(member=None, node=None, **values):
    def change(project):
        if member is not None:
            project.member_loads[member] = MemberLoad(**values)
        else:
            project.node_loads[node] = NodeLoad(**values)

    return change


def beam_loads(factor):
    def change(project):
        for load in project.member_loads.values():
            load.wz *= factor

    return change


def no_support(node):
    return lambda project: project.supports.pop(node)


def hold(node, *dofs):
    def change(project):
        project.supports[node] = dofs

    return change


def resize(name, **params):
    def change(project):
        project.sections[name].params.update(params)

    return change


def turn_wind(project):
    for load in project.node_loads.values():
        load.fx = -load.fx


def all_bases_pinned(project):
    for node in list(project.supports):
        project.supports[node] = ("ux", "uy", "uz")


def members_of(*sections_):
    def change(project):
        for member in project.members.values():
            member.section = sections_[0]

    return change


def drop_far_truss(project):
    gone = {n for n, xyz in project.nodes.items() if xyz[1] > 1}
    for mid, member in list(project.members.items()):
        if member.start in gone or member.end in gone:
            del project.members[mid]
            project.member_loads.pop(mid, None)
    for node in gone:
        del project.nodes[node]
        project.supports.pop(node, None)


def supports_at_one_end(project):
    for node in list(project.supports):
        if project.nodes[node][0] > 1:
            del project.supports[node]


def diagonal_load(project):
    for load in project.node_loads.values():
        total = math.hypot(load.fx, load.fy)
        load.fx = load.fy = total / math.sqrt(2)


def mid_length_load(project):
    project.add_node(3, (1.5, 0.0, 0.0))
    project.members[1].end = 3
    project.members[2] = type(project.members[1])(3, 2, "Tube", "Steel")
    project.node_loads = {3: project.node_loads[2]}


def no_density(project):
    project.materials["Steel"].rho = 0.0


def flat_beam(project):
    project.sections["Beam"].params.update(b=0.5, h=0.2)


def swap_sections(project):
    column, rafter = project.sections["Column"], project.sections["Rafter"]
    project.sections.update(Column=rafter, Rafter=column)


def times(factor):
    def change(project):
        for load in project.node_loads.values():
            load.fx *= factor
            load.fy *= factor
            load.fz *= factor

    return change


def without_node_9_fx(project):
    project.node_loads[9].fx = 0.0


MUTATIONS = [
    ("simple-beam", "supports", no_support(2)),
    ("simple-beam", "vertical load", beam_loads(0.5)),
    ("simple-beam", "deflection", resize("Beam", b=0.3, h=0.15)),
    ("cantilever", "base reaction", mid_length_load),
    ("cantilever", "supports", hold(1, "ux", "uy", "uz")),
    ("portal-two-bay", "wind load", turn_wind),
    ("portal-two-bay", "supports", all_bases_pinned),
    ("portal-two-bay", "vertical load", lambda project: project.member_loads.popitem()),
    ("warren-footbridge", "two trusses", drop_far_truss),
    ("warren-footbridge", "vertical load", beam_loads(2 / 3)),  # 5 kN/m each, not 5 kN/m2
    ("warren-footbridge", "supports", supports_at_one_end),
    ("lattice-tower", "horizontal load", diagonal_load),
    ("lattice-tower", "sections", members_of("Brace")),
    ("lattice-tower", "supports", lambda project: project.supports.popitem()),
    ("beam-frequency", "frequency", no_density),
    ("beam-frequency", "sections", flat_beam),
    ("beam-frequency", "frequency", flat_beam),
    ("dxf-portal", "sections", swap_sections),
    ("dxf-portal", "supports", hold(1, "ux", "uy", "uz")),
    ("spreadsheet-frame", "members", lambda project: project.members.pop(16)),
    ("spreadsheet-frame", "sideways load", without_node_9_fx),
    ("spreadsheet-frame", "vertical load", times(1000)),
    ("spreadsheet-frame", "vertical load", times(0.001)),
]


@pytest.mark.parametrize("task_id, check, mutate", MUTATIONS,
                         ids=[f"{t}-{c}-{i}" for i, (t, c, _) in enumerate(MUTATIONS)])
def test_a_mutation_fails_its_check(task_id, check, mutate, tmp_path):
    found = graded(task_id, tmp_path, mutate=mutate)
    assert check in failed(found), found.checks
    assert not found.passed


def test_a_rectangle_turned_a_quarter_with_its_sizes_swapped_is_the_same(tmp_path):
    def turn(project):
        project.sections["Beam"].params.update(b=0.3, h=0.15)
        for member in project.members.values():
            member.roll = 90.0

    found = graded("simple-beam", tmp_path, mutate=turn)
    passed = {c.name for c in found.checks if c.passed}
    assert {"sections", "deflection", "largest moment"} <= passed, found.checks


def test_a_reply_with_the_wrong_frequency_fails(tmp_path):
    found = graded("beam-frequency", tmp_path, replies=["It is about 20 Hz."])
    assert failed(found) == {"the answer"}
    assert graded("beam-frequency", tmp_path, replies=["**11.44** Hz"]).passed
    assert failed(graded("beam-frequency", tmp_path, replies=["About eleven."])) == {
        "the answer"}
    unasked = graded("beam-frequency", tmp_path, replies=None)
    [answer] = [c for c in unasked.checks if c.name == "the answer"]
    assert answer.passed is None and unasked.passed


def test_the_grid_line_imported_as_a_member_fails(tmp_path):
    calls = REFERENCES["dxf-portal"]()
    for name, arguments in calls:
        if name == "import_dxf":
            arguments["layers"] = {**arguments["layers"],
                                   "GRID": {"section": "Rafter", "material": "Steel"}}
    assert "no ground member" in failed(graded("dxf-portal", tmp_path, calls))


def test_an_unsolvable_model_fails_its_results_with_the_solvers_sentence(tmp_path):
    found = graded("simple-beam", tmp_path, mutate=lambda project: project.supports.clear())
    details = {c.name: c.detail for c in found.checks}
    assert details["deflection"].startswith("Add a support")
    assert {"supports", "deflection", "largest moment", "reactions balance"} <= failed(found)


def test_a_solvers_sentence_keeps_no_name_the_agent_chose(tmp_path):
    def change(project):
        project.materials["zebra"] = type(project.materials["Steel"])(200e9, 0.3, 0.0)
        for member in project.members.values():
            member.material = "zebra"

    found = graded("beam-frequency", tmp_path, mutate=change)
    assert "frequency" in failed(found) and "zebra" not in json.dumps(found.rows())


def test_the_grader_changes_nothing(tmp_path):
    task, session = solved("simple-beam", tmp_path)
    before = session.revision, session.undo_steps, session.results_of(1), session.results_of(2)
    grade(task, session)
    assert (session.revision, session.undo_steps, session.results_of(1),
            session.results_of(2)) == before


def test_a_study_that_did_not_run_fails_unless_the_project_was_read_from_a_file(tmp_path):
    calls = [c for c in REFERENCES["simple-beam"]() if c[0] != "run_studies"]
    task, session = solved("simple-beam", tmp_path, calls)
    assert failed(grade(task, session)) == {"a current static result"}
    found = grade(task, session, from_file=True)
    assert found.passed and found.counts == (len(task.checks) - 1, len(task.checks) - 1)


def test_an_empty_model_fails_without_an_error(tmp_path):
    for task_id in TASKS:
        task, session = solved(task_id, tmp_path, [])
        found = grade(task, session, replies=["0 Hz"])
        assert not found.passed and failed(found)


def test_a_grade_needs_every_model_check(tmp_path):
    ok = Check("a", True, "")
    assert Grade((ok, Check("b", None, "", optional=True))).passed
    assert not Grade((ok, Check("b", None, ""))).passed
    assert Grade((ok, Check("b", False, ""))).score == 0.5

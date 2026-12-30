"""The tool an agent checks the members with (flexus.app.agent.checking)."""

import pytest
from test_agent_tools import default_units, nothing_changes, ok, one_step  # noqa: F401
from test_checks import beam
from test_checktext import several

from flexus.app import checks, checktext, templates
from flexus.app.agent import Toolbox
from flexus.app.agent.common import page, size
from flexus.app.agent.instructions import INSTRUCTIONS, WINDOW_INSTRUCTIONS
from flexus.app.assistant import asking, steps
from flexus.app.session import ProjectSession
from flexus.core.model.design import Design


@pytest.fixture(scope="module")
def example():
    return templates.EXAMPLES["Footbridge 36 m"]()


@pytest.fixture
def bridge(example, tmp_path):
    return Toolbox(ProjectSession(example), workdir=tmp_path)


def boxed(project, tmp_path, **ways):
    return Toolbox(ProjectSession(project), workdir=tmp_path, **ways)


def test_the_members_come_with_the_highest_utilisation_first(bridge, example):
    checked = checks.check(example)
    before = bridge.session.revision, bridge.session.undo_steps
    first = ok(bridge, "check_members")
    assert first["summary"] == checktext.summary(checked, example)
    assert (first["checked"], first["failing"]) == (109, 0)
    assert first["not_checked"] == [
        {"why": "Buckling length to look at", "count": 22, "members": list(range(25, 47))}]
    assert first["headings"] == checktext.table(checked, example).columns[:9]
    assert first["headings"][4] == "Utilisation" and first["headings"][8] == "Along it (m)"
    assert len(first["rows"]) == first["next_offset"] == 20
    assert first["rows"][0] == [71, "CHS 114.3x6", "S355", 1, pytest.approx(0.6693, abs=1e-4),
                                "Bending and compression about y", "6.3.3", "ULS-1", None]
    # The pages together are every member that was checked, once, in order.
    rows, offset = list(first["rows"]), first["next_offset"]
    while offset is not None:
        more = ok(bridge, "check_members", offset=offset, limit=50)
        assert "summary" not in more and "not_checked" not in more
        rows += more["rows"]
        offset = more.get("next_offset")
    assert [row[0] for row in rows] == checked.worst()
    ratios = [row[4] for row in rows]
    assert ratios == sorted(ratios, reverse=True)
    assert (bridge.session.revision, bridge.session.undo_steps) == before


def test_the_numbers_behind_a_check_of_one_member(bridge, example):
    checked = checks.check(example)
    for args, key in (({}, None), ({"check": "Buckling about y"}, "buckling_y"),
                      ({"check": " BUCKLING ABOUT Y "}, "buckling_y"),
                      ({"check": "shear_z"}, "shear_z")):
        got = ok(bridge, "check_members", member=71, **args)
        assert got == {"member": 71,
                       "calculation": checktext.calculation(checked, example, 71, key)}
    assert ok(bridge, "check_members", member="71")["member"] == 71


def test_what_cannot_be_checked_is_refused_in_words(bridge, tmp_path):
    refusals = {
        (25, None): "Member 25 wasn't checked, as its buckling lengths need a look first.",
        (999, None): "Member 999 doesn't exist.", ("Top", None): "Member Top doesn't exist.",
        (71, "Bending"): "There is no check 'Bending'. The checks are: Tension; Compression; "}
    for (member, check), text in refusals.items():
        args = {"member": member, **({} if check is None else {"check": check})}
        assert nothing_changes(bridge, "check_members", **args).startswith(text)
    assert "Give the member" in nothing_changes(bridge, "check_members", check="Tension")
    box = boxed(beam(), tmp_path)
    box.session.project.set_design(Design())
    assert nothing_changes(box, "check_members") == (
        "Choose a design code first: it says what the members are checked to.")


def test_the_members_are_checked_to_the_code_that_is_chosen(tmp_path):
    box = boxed(beam(), tmp_path)
    assert ok(box, "check_members")["summary"][0].endswith("checked to EN 1993-1-1:2005.")
    for code, name in (("aisc-lrfd", "AISC 360-22, LRFD"), ("aisc-asd", "AISC 360-22, ASD")):
        one_step(box, "set_design_code", code=code)
        checked = ok(box, "check_members")
        assert checked["summary"][0] == f"Untitled: 1 member checked to {name}."
        assert checked["rows"][0][5:8] == ["Bending with axial force", "H1", "Both"]
        bent = ok(box, "check_members", member=1, check="Bending, strong axis")["calculation"]
        assert f"CHECKS TO {name}" in bent
        assert "BENDING, STRONG AXIS (F2) in Both, 3.00 m along it" in bent


def test_the_members_are_checked_once_until_the_project_changes(tmp_path):
    made = []

    def check():
        made.append(box.session.project)
        return checks.check(box.session.project)

    busy = [""]
    box = boxed(beam(), tmp_path, check=check, busy=lambda: busy[0])
    first = ok(box, "check_members")
    ok(box, "check_members", member=1)
    busy[0] = "An analysis is running."
    assert ok(box, "check_members") == first  # those that are there need no wait
    assert len(made) == 1
    busy[0] = ""
    one_step(box, "update_rows", table="member_loads", load_case="Live",
             changes=[{"key": 1, "values": {"wz": -90}}])
    busy[0] = "An analysis is running."
    assert nothing_changes(box, "check_members") == busy[0]
    busy[0] = ""
    after = ok(box, "check_members")
    assert len(made) == 2 and (first["failing"], after["failing"]) == (0, 1)
    assert after["summary"][4] == "Member 1 fails."


def test_the_checks_are_in_the_projects_units(tmp_path):
    box = boxed(beam(), tmp_path)
    one_step(box, "set_units", system="US · kip, ft")
    lines = ok(box, "check_members", member=1, check="Bending about y")["calculation"]
    assert any(line.startswith("M_y,Ed") and line.endswith("kip·ft") for line in lines)
    assert ok(box, "check_members")["headings"][8] == "Along it (ft)"


def test_a_page_leaves_room_for_the_rest_of_the_result(tmp_path):
    """Else fit() would cut the rows, and next_offset would skip those it left out."""
    box = boxed(several(400, 0), tmp_path)
    result = ok(box, "check_members", limit=500)
    assert "cut" not in result
    assert 100 < len(result["rows"]) == result["next_offset"] < 400
    assert 17_000 < size(result) <= 20_000
    after = ok(box, "check_members", offset=result["next_offset"], limit=500)
    assert len(after["rows"]) + result["next_offset"] <= 400 and after["rows"]
    rows = [["x" * 90]] * 10
    assert len(page(rows, 0, 10, 300)) == 3 and len(page(rows, 0, 10, 1)) == 1


def test_the_assistants_step_says_how_it_came_out(bridge, tmp_path):
    listed = []

    def called(box, **arguments):
        steps.add_step(listed, "check_members", arguments, box.call("check_members", arguments),
                       kind="read")

    called(bridge)
    called(bridge, offset=20)  # looking further is no step of its own...
    called(bridge, member=71)
    failing = boxed(several(4, 1), tmp_path)
    called(failing)
    called(failing, member=9)
    assert [(step.kind, step.text, step.detail) for step in listed] == [
        ("run", "Checked the members", "109 pass"), ("look", "Looked at the project", ""),
        ("run", "Checked the members", "1 of 4 fail"), ("refused", "Member 9 doesn't exist.", "")]
    # ...and it asks nothing: it takes a moment, and changes nothing.
    assert asking.question("check_members", {}, session=bridge.session,
                           tools=bridge.tools) is None


def test_what_the_agent_is_told_of_the_checks(bridge):
    told = {tool.name: tool.description for tool in bridge.tools}
    assert "a qualified engineer has to look at the results" in told["check_members"]
    assert "EN 1993-1-1 or AISC 360-22" in told["check_members"]
    for text in (*told.values(), INSTRUCTIONS, WINDOW_INSTRUCTIONS):
        assert "doesn't check" not in text and "so far" not in text
    assert "check_members" in INSTRUCTIONS and "qualified engineer" in INSTRUCTIONS

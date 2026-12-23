"""The bottom panel's Problems tab, its count badge and the status bar's first problem: what
flexus.app.problems finds wrong with a model (before it is solved, from the checks of flexus.fea,
and after it, from what a run noted or why it didn't run), the rows with their links, which
select the part they name in the Browser, the 3D view and Properties, and how they update after an
edit and after each run."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import problems, templates
from flexus.app.jobs import JobEvent
from flexus.core.model.project import MemberDef, ProjectError
from flexus.gui.qt.problemsview import NONE

from .runners import ManualRunner
from .test_jobs import solved as solved_by

PROBLEMS = 1  # the tab's place


def collect(name, **kwargs):
    project = templates.EXAMPLES[name]()
    return project, problems.collect(project, **kwargs)


def add_short_member(window, mid=9):
    """A member 5 cm long on the portal frame's 6 m, which is short."""
    def edit(project):
        project.add_node(9, (0.0, 0.0, 4.05))
        project.add_member(mid, MemberDef(2, 9, "IPE 300", "Steel"))

    window.session.edit("Add a short member", edit)


def add_loose_member(window):
    def edit(project):
        project.add_node(10, (9.0, 0.0, 0.0))
        project.add_node(11, (9.0, 0.0, 2.0))
        project.add_member(10, MemberDef(10, 11, "IPE 300", "Steel"))

    window.session.edit("Add a loose member", edit)


def rows(window):
    return window.results_panel.problems.problems


# ---- what is found ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_the_examples_have_no_problems_and_a_blank_project_none_either(name):
    assert collect(name)[1] == []
    assert problems.collect(templates.blank()) == []


def test_a_model_without_a_support_or_with_a_part_not_held_is_an_error_naming_it():
    project = templates.portal_frame()
    project.supports.clear()
    [only] = problems.collect(project)
    assert only.severity == problems.ERROR and only.entity is None
    assert only.message == "Add a support (Supports tab) so the structure is held in place."
    project = templates.portal_frame()
    project.add_node(10, (9.0, 0.0, 0.0))
    project.add_node(11, (9.0, 0.0, 2.0))
    project.add_member(10, MemberDef(10, 11, "IPE 300", "Steel"))
    [loose] = problems.collect(project)
    assert loose.severity == problems.ERROR and loose.entity == ("member", 10)
    assert loose.message == ("Member 10 is not connected to any support. Join it to the rest of "
                             "the frame, or add a support.") and loose.link == "Member 10"


def test_short_members_are_warnings_in_the_mockups_words_with_their_length():
    project = templates.portal_frame()
    project.add_node(9, (0.0, 0.0, 4.05))
    project.add_member(9, MemberDef(2, 9, "IPE 300", "Steel"))
    [short] = problems.collect(project)
    assert (short.severity, short.entity) == (problems.WARNING, ("member", 9))
    assert short.message == "Member 9 is short (0.05 m)"


def test_a_planar_model_with_a_node_off_its_plane_and_a_load_on_a_free_node_are_errors():
    project = templates.portal_frame()
    project.nodes[3] = (6.0, 1.5, 4.0)
    [off] = problems.collect(project)
    assert off.entity == ("node", 3) and "node 3 has Y = 1.5 m" in off.message
    project = templates.portal_frame()
    project.add_node(12, (3.0, 0.0, 7.0))
    from flexus.core.model.project import NodeLoad

    project.node_loads[12] = NodeLoad(fx=1e3)
    [free] = problems.collect(project)
    assert free.message == "Node 12 has a load, but no member is connected to it."
    assert free.entity == ("node", 12)


def test_errors_come_before_warnings_and_what_a_run_says_follows_the_checks():
    project = templates.portal_frame()
    project.add_node(9, (0.0, 0.0, 4.05))
    project.add_member(9, MemberDef(2, 9, "IPE 300", "Steel"))
    results = type("R", (), {"notes": ["Left out node 9, which is not connected."]})()
    found = problems.collect(project, results, "Member 2 is mentioned in an error.")
    assert [p.severity for p in found] == ["error", "warning", "warning"]
    assert found[0].entity == ("member", 2)  # an error names the first part it can find
    assert found[2].entity == ("node", 9)
    assert problems.entity_in("node 99 and member 2", project) == ("member", 2)  # 99 isn't there
    assert problems.entity_in("nothing here", project) is None


def test_a_great_many_short_members_are_listed_to_a_limit_and_then_summed_up():
    project = templates.portal_frame()
    for k in range(problems.MOST + 25):
        project.add_node(100 + k, (0.0, 0.0, 4.0 + 0.0004 * (k + 1)))
        project.add_member(100 + k, MemberDef(2, 100 + k, "IPE 300", "Steel"))
    found = problems.collect(project)
    assert len(found) == problems.MOST + 1
    assert found[-1].message == "25 more members are short" and found[-1].entity is None


# ---- the tab, its badge and the status bar ---------------------------------------------------

def test_a_model_without_problems_says_so_and_has_no_badge_or_status_item(window):
    window.new_example("Portal frame (2D)")
    panel = window.results_panel
    bar = panel.tabs.tabBar()
    assert bar.badge(PROBLEMS) == 0 and not window.problem_item.isVisible()
    assert panel.problems.empty.text() == NONE and not panel.problems.empty.isHidden()
    assert window.problems == [] and panel.problems.rows == []


def test_an_edit_that_makes_a_problem_puts_its_count_on_the_tab_and_the_first_in_the_status_bar(
        window):
    window.new_example("Portal frame (2D)")
    add_short_member(window)
    panel = window.results_panel
    bar = panel.tabs.tabBar()
    assert bar.badge(PROBLEMS) == 1
    item = window.problem_item
    assert item.isVisible() and item.text() == "Member 9 is short (0.05 m)"
    assert (item.icon, item.tone) == ("warn", "warning")
    assert item.toolTip() == "Member 9 is short (0.05 m)"
    assert panel.tabs.tabToolTip(PROBLEMS) == "Member 9 is short (0.05 m)"
    assert bar.accessibleTabName(PROBLEMS) == "Problems, 1 warning: Member 9 is short (0.05 m)"
    assert panel.problems.empty.isHidden()
    [row] = panel.problems.rows
    assert row.message.text() == "Member 9 is short (0.05 m)" and row.link.text() == "Member 9"
    # More: an error too, which comes first in the list and in the status bar.
    add_loose_member(window)
    assert bar.badge(PROBLEMS) == 2
    assert [r.problem.severity for r in panel.problems.rows] == ["error", "warning"]
    assert item.text() == "Member 10 is not connected to any support"
    assert (item.icon, item.tone) == ("error", "text")
    assert bar.accessibleTabName(PROBLEMS).startswith("Problems, 1 error, 1 warning: Member 10")
    # Taken away again by another edit: the badge, the rows and the item go.
    window.session.edit("Remove them", lambda p: (p.members.pop(10), p.members.pop(9)))
    assert bar.badge(PROBLEMS) == 0 and not item.isVisible() and panel.problems.rows == []


def test_pressing_the_status_bars_problem_opens_problems_even_from_a_hidden_panel(window, qtbot):
    window.new_example("Portal frame (2D)")
    add_short_member(window)
    window.panel_actions["bottom"].trigger()
    assert not window.bottom.isVisible()
    QTest.mouseClick(window.problem_item, Qt.MouseButton.LeftButton)
    assert window.bottom.isVisible()
    tabs = window.results_panel.tabs
    assert tabs.tabText(tabs.currentIndex()) == "Problems"
    window.results_panel.tabs.setCurrentIndex(0)
    window.problem_item.setFocus()
    QTest.keyClick(window.problem_item, Qt.Key.Key_Return)
    assert tabs.tabText(tabs.currentIndex()) == "Problems"


def test_a_rows_link_selects_what_it_names_in_the_browser_the_3d_view_and_properties(window):
    window.new_example("Portal frame (2D)")
    add_short_member(window)
    window.select(None)
    [row] = window.results_panel.problems.rows
    row.link.click()
    assert window.selection == ("member", 9)
    assert window.view.selection == ("member", 9)
    assert window.selected.text() == "1 member selected"
    assert window.properties_panel.section is not None
    from flexus.gui.qt.browser import SelectedRole

    model = window.browser_panel.model
    assert [index.data(SelectedRole) for index in model.indexes_for(("member", 9))] == [True]
    assert row.link.accessibleName() == "Select member 9"


def test_a_row_without_a_part_has_no_link(window):
    window.new_example("Portal frame (2D)")
    window.session.edit("Remove the supports", lambda p: p.supports.clear())
    [row] = window.results_panel.problems.rows
    assert row.link is None and row.problem.entity is None
    assert row.problem.severity == "error"


# ---- after a run -------------------------------------------------------------------------------

def test_problems_update_after_each_run_with_its_notes_and_a_refusal_is_an_error(window, qtbot):
    window.new_example("Portal frame (2D)")
    window.jobs.runner = runner = ManualRunner()
    window.run_analysis()
    assert window.results_panel.problems.rows == []
    results = solved_by(runner)
    results.results.notes.append("Left out node 3, which is not connected to any member.")
    runner.jobs[-1][0].ended.append(JobEvent("done", results))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    [row] = window.results_panel.problems.rows
    assert row.problem.severity == "warning" and row.problem.entity == ("node", 3)
    assert window.results_panel.tabs.tabBar().badge(PROBLEMS) == 1
    assert window.message.text().endswith(" See Problems for 1 note.")
    # Running it again that is refused: its message is an error, naming the member.
    window.run_analysis()
    why = ProjectError("Member 2 is not connected to any support. Join it to the rest.")
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=why))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    window.dialogs.asked.clear()
    errors = [r.problem for r in window.results_panel.problems.rows]
    # The error first; the note of the results the project still has, after it.
    assert [p.severity for p in errors] == ["error", "warning"]
    assert errors[0].entity == ("member", 2) and errors[0].message == str(why)
    # An edit clears what the refusal said; the run that follows, its notes.
    window.session.edit("Move a node", lambda p: p.nodes.__setitem__(3, (6.0, 0.0, 4.5)))
    assert window.results_panel.problems.rows == []


def test_an_error_inside_the_solver_is_a_problem_too(window, qtbot):
    window.new_example("Portal frame (2D)")
    window.jobs.runner = runner = ManualRunner()
    window.run_analysis()
    runner.jobs[-1][0].ended.append(JobEvent("failed", error=ValueError("singular matrix"),
                                             details="trace"))
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=3000)
    [row] = window.results_panel.problems.rows
    assert row.problem.message == ("The analysis failed inside the solver: ValueError: "
                                   "singular matrix")
    assert window.problem_item.isVisible() and window.problem_item.text().startswith(
        "The analysis failed inside the solver")


def test_a_new_project_clears_the_problems(window, dialogs):
    window.new_example("Portal frame (2D)")
    add_short_member(window)
    dialogs.answers.append(("ask_save", "discard"))
    window.new()
    assert window.results_panel.problems.rows == [] and not window.problem_item.isVisible()
    assert window.results_panel.tabs.tabBar().badge(PROBLEMS) == 0


def test_a_part_is_named_by_its_own_kind_of_number():
    project = templates.portal_frame()  # nodes 1 to 4, members 1 to 3
    assert problems.entity_in("Node 4 is not held.", project) == ("node", 4)
    assert problems.entity_in("Member 3 is short", project) == ("member", 3)
    assert problems.entity_in("Member 4 is short", project) is None  # a node, not a member
    assert problems.entity_in("nodes 3 and 4", project) == ("node", 3)


def test_a_tab_without_problems_has_no_badge_and_its_plain_width(window):
    window.new_example("Portal frame (2D)")
    bar = window.results_panel.tabs.tabBar()
    plain = bar.tabRect(PROBLEMS).width()
    add_short_member(window)
    assert bar.tabRect(PROBLEMS).width() > plain + 20  # the badge, 6 px off and 18 wide
    window.session.edit("Remove it", lambda p: p.members.pop(9))
    assert bar.badge(PROBLEMS) == 0 and bar.tabRect(PROBLEMS).width() == plain
    assert PROBLEMS not in bar._badges

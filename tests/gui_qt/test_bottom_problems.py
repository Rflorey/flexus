"""The bottom panel's Problems tab, its count badge and the status bar's first problem: what
flexus.app.problems finds wrong with a model (before it is solved, from the checks of flexus.fea,
and after it, from what a run noted or why it didn't run), the rows with their links, which
select the part they name in the Browser, the 3D view and Properties, and how they update after an
edit and after each run."""

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import problems, templates
from flexus.app.jobs import JobEvent
from flexus.core import combinations
from flexus.core.combinations import Options, generate
from flexus.core.model.project import (Combination, Design, LoadCase, MemberDef, NodeLoad,
                                       ProjectError)
from flexus.gui.qt.problemsview import NONE
from test_load_cases import frame, with_combinations

from .runners import ManualRunner
from .test_jobs import solved as solved_by

PROBLEMS = 1  # the tab's place
BRIDGE = "Footbridge 36 m"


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
    """But for the footbridge, which is there to show one, as the DesignCode board does: nothing
    holds its top chords sideways."""
    found = collect(name)[1]
    if name == BRIDGE:
        assert found.pop().short == "22 members have a buckling length to look at"
    assert found == []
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
    project.node_loads[12] = NodeLoad(fx=1e3)
    [free] = problems.collect(project)
    assert free.message == "Node 12 has a load, but no member is connected to it."
    assert free.entity == ("node", 12)
    # In any load case, and once however many load it.
    project.add_load_case(LoadCase("Wind", "wind", node_loads={12: NodeLoad(fx=1.0)}))
    project.add_load_case(LoadCase("Snow", "snow", node_loads={2: NodeLoad(fz=-1.0)}))
    assert problems.collect(project) == [free]
    del project.load_cases[1].node_loads[12]
    assert problems.collect(project) == [free]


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


# ---- load cases and combinations -------------------------------------------------------------

CHANGED = ("The combinations were generated before the load cases changed, so one that matters may "
           "be missing. Generate them again.")


def said(project):
    """The problems of ``project``, which are warnings, as (message, what its link is)."""
    found = problems.collect(project)
    assert all(p.severity == "warning" for p in found)
    return [(p.message, p.link) for p in found]


def test_own_weight_in_several_load_cases_is_counted_again_by_a_study_of_all_the_loads():
    project = with_combinations()
    assert problems.collect(project) == []
    project.load_cases[3].self_weight = True
    [found] = problems.collect(project)
    assert found.message == ("The members' own weight is in Self-weight and Wind, so a study of "
                             "all the loads counts it twice. Keep it in one load case.")
    assert (found.entity, found.link, found.tip) == (("load_case", 3), "Wind", "Select Wind")
    project.load_cases[2].self_weight = True
    assert "in Self-weight, Floor 5 kN/m² and Wind" in said(project)[0][0]
    assert "counts it 3 times" in said(project)[0][0]


def test_a_combination_without_loads_is_a_warning_once_something_is_loaded():
    project = frame()
    project.add_load_case(LoadCase("Snow", "snow"))
    project.add_combination(Combination("Mine", "strength", {}))
    project.add_combination(Combination("Snow", "service", {4: 1.0}))
    project.add_combination(Combination("Both", "service", {3: 1.0, 4: 1.0}))
    assert said(project) == [
        ("Combination Mine has no loads in it. Type a factor for a load case.", "Mine"),
        ("Combination Snow has no loads in it: Snow has none.", "Snow")]
    assert problems.collect(project)[1].entity == ("combination", 2)
    for case in project.load_cases.values():  # the loads are still to come
        case.node_loads, case.member_loads, case.self_weight = {}, {}, False
    assert problems.collect(project) == []


@pytest.mark.parametrize("change, link", [
    (lambda p: p.update_load_case(3, LoadCase("Wind", "snow")), "ULS-1"),
    (lambda p: p.update_load_case(2, replace(p.load_cases[2], category="E")), "ULS-2"),
    (lambda p: p.update_load_case(3, replace(p.load_cases[3], psi=(0.5, 0.2, 0.0))), "ULS-1"),
    (lambda p: p.add_load_case(LoadCase("Snow", "snow", node_loads={2: NodeLoad(1.0)})), "Snow"),
])
def test_generated_combinations_whose_load_cases_changed_are_a_warning(change, link):
    project = with_combinations()
    change(project)
    assert said(project) == [(CHANGED, link)]
    options = project.generated_with
    project.replace_generated(generate(project.load_cases, options).combinations, options)
    assert problems.collect(project) == []


def test_what_doesnt_change_the_combinations_is_no_warning():
    """Frequent and quasi-permanent combinations of the dead load alone are the same, too."""
    project = with_combinations(frequent=True, quasi_permanent=True)
    project.update_load_case(3, replace(project.load_cases[3], name="Gale"))
    project.add_node_load(3, NodeLoad(fx=1e3), case=3)
    project.delete_combination(4)  # one that isn't needed
    project.update_combination(1, Combination("Mine", "strength", {1: 1.1}))  # typed over
    assert problems.collect(project) == []
    project.delete_load_case(3)  # which takes the combinations it was in with it
    assert problems.collect(project) == []
    project = frame()  # a typed one that no code would give
    project.add_combination(Combination("Uplift", "strength", {1: 0.9, 3: 1.5}))
    assert problems.collect(project) == []


def test_generating_again_is_tried_only_when_a_type_or_a_factor_changed(monkeypatch):
    """It takes half a second for the largest sets, and an edit asks for the problems."""
    asked = []
    monkeypatch.setattr(combinations, "generate", lambda *a: asked.append(a) or generate(*a))
    project = with_combinations(leave_out=False)
    for fx in (1.0, 2.0, 3.0):
        project.load_cases[3].node_loads[2] = NodeLoad(fx=fx)
        problems.collect(project)
    assert len(asked) == 1
    project.update_load_case(3, LoadCase("Wind", "snow"))
    assert said(project) == [(CHANGED, "ULS-1")] and len(asked) == 2


def test_more_combinations_than_a_code_may_give_now_are_a_warning_too():
    project = with_combinations()
    for k in range(10):
        project.add_load_case(LoadCase(f"Store {k}", "live"))
    with pytest.raises(ProjectError, match="more than 1,000"):
        generate(project.load_cases, Options())
    assert (CHANGED, "ULS-1") in said(project)


def test_a_load_cases_row_selects_it_and_makes_it_the_current_one(window):
    project = with_combinations()
    project.load_cases[3].self_weight = True
    window.session.load(project)
    [row] = window.results_panel.problems.rows
    assert row.link.text() == "Wind" and row.link.accessibleName() == "Select Wind"
    row.link.click()
    assert window.selection == ("load_case", 3)
    assert window.session.project.current_case == 3
    assert window.properties_panel.title.text() == "Wind"
    window.session.edit("x", lambda p: p.update_load_case(3, LoadCase("Wind", "snow")))
    [row] = window.results_panel.problems.rows
    row.link.click()
    assert window.selection == ("combination", 1)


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


# ---- the review's findings ---------------------------------------------------------------------

def no_support(project):
    project.supports.clear()


def a_loose_member(project):
    project.add_node(10, (9.0, 0.0, 0.0))
    project.add_node(11, (9.0, 0.0, 2.0))
    project.add_member(10, MemberDef(10, 11, "IPE 300", "Steel"))


def off_its_plane(project):
    project.nodes[3] = (6.0, 1.5, 4.0)


@pytest.mark.parametrize("break_it", [no_support, a_loose_member, off_its_plane])
def test_a_refused_run_lists_its_problem_once_not_as_the_check_and_again_as_the_refusal(
        window, break_it):
    window.new_example("Portal frame (2D)")
    window.session.edit("Break it", break_it)
    [before] = rows(window)
    window.run_analysis()
    assert window.dialogs.asked[-1][0] == "error"  # it was refused
    assert [p.message for p in rows(window)] == [before.message]
    assert window.results_panel.tabs.tabBar().badge(PROBLEMS) == 1
    # And as the pure function: the refusal's text is the check's.
    found = problems.collect(window.session.project, None, before.message)
    assert [p.message for p in found] == [before.message]
    # A refusal the checks didn't give is still listed.
    assert len(problems.collect(window.session.project, None, "Something else.")) == 2


def test_loose_members_are_listed_to_a_limit_and_then_summed_up_like_short_ones():
    project = templates.portal_frame()
    for k in range(300):
        project.add_node(100 + 2 * k, (9.0 + 0.02 * k, 0.0, 0.0))
        project.add_node(101 + 2 * k, (9.0 + 0.02 * k, 0.0, 2.0))
        project.add_member(100 + k, MemberDef(100 + 2 * k, 101 + 2 * k, "IPE 300", "Steel"))
    found = problems.collect(project)
    assert len(found) == problems.MOST + 1
    assert found[-1].message == "200 more members are not connected to any support"
    assert found[-1].entity is None and found[-1].severity == problems.ERROR
    assert problems.count(found) == 300 and problems.count(found, problems.ERROR) == 300


# The tower's own tests solve it and check it has no problems: a run here would add ten seconds.
@pytest.mark.parametrize("name", [*templates.FIRST_EXAMPLES, BRIDGE])
def test_a_study_a_run_passed_over_is_a_note_not_a_warning_on_every_example(window, name):
    window.new_example(name)
    if name == BRIDGE:  # with no design code there is no buckling length to look at
        window.session.project.set_design(Design())
    window.run_analysis()
    panel = window.results_panel
    assert problems.count(rows(window)) == 0
    assert all(p.severity == problems.INFO for p in rows(window))
    assert panel.tabs.tabBar().badge(PROBLEMS) == 0
    assert not window.problem_item.isVisible()
    for row in panel.problems.rows:
        assert row.mark.accessibleName() == "Note"


def test_the_skipped_buckling_of_a_cantilever_is_an_info_row_with_the_about_icon_in_muted():
    from flexus.app import reports
    from flexus.gui.qt.problemsview import ICONS

    project = templates.EXAMPLES["Cantilever beam"]()
    results = reports.analyze(project)
    found = problems.collect(project, results)
    assert [p.severity for p in found] == [problems.INFO] * len(found) and found
    assert found[0].message.startswith("Buckling skipped: ")
    assert ICONS[problems.INFO] == ("about", "muted")
    assert problems.count(found) == 0
    # Last: after the warnings and errors, which a note never hides.
    portal = templates.portal_frame()
    portal.add_node(9, (0.0, 0.0, 4.05))
    portal.add_member(9, MemberDef(2, 9, "IPE 300", "Steel"))
    notes = ["Buckling skipped: no member is in compression.",
             "Left out node 9, which is not connected."]
    mixed = problems.collect(portal, type("R", (), {"notes": notes})(),
                             "Member 2 is mentioned in an error.")
    assert [p.severity for p in mixed] == ["error", "warning", "warning", "info"]
    assert mixed[-1].message == notes[0]


def test_a_note_never_drives_the_status_bar_but_a_warning_after_it_in_the_list_does(window):
    window.new_example("Cantilever beam")
    window.run_all()  # the buckling study is skipped, which is a note
    assert rows(window) and not window.problem_item.isVisible()
    window.session.results_of(1).notes.append(
        "Left out node 2, which is not connected to any member.")
    window._show_problems()
    kinds = [p.severity for p in rows(window)]
    assert kinds[0] == problems.WARNING and kinds[-1] == problems.INFO
    assert window.problem_item.isVisible() and window.problem_item.text().startswith("Left out")
    assert window.results_panel.tabs.tabBar().badge(PROBLEMS) == 1
    assert window.results_panel.tabs.tabToolTip(PROBLEMS).startswith("Left out")
    assert window.results_panel.tabs.tabBar().accessibleTabName(PROBLEMS).startswith(
        "Problems, 1 warning, 1 note: Left out")


def test_the_badge_counts_problems_not_rows_and_writes_99_plus_above_99(window):
    from flexus.gui.qt.panels import badge_text

    window.new_example("Portal frame (2D)")
    panel, bar = window.results_panel, window.results_panel.tabs.tabBar()
    # What 20,000 short members come to: 100 rows and one that sums up 19,900.
    found = [problems.Problem(problems.WARNING, f"Member {k} is short (0.00 m)", ("member", 1))
             for k in range(problems.MOST)]
    found.append(problems.Problem(problems.WARNING, "19900 more members are short", many=19900))
    panel.show_problems(found)
    assert len(found) == 101 and bar.badge(PROBLEMS) == 20000
    assert badge_text(20000) == "99+" and badge_text(99) == "99" and badge_text(1) == "1"
    assert bar.accessibleTabName(PROBLEMS).startswith("Problems, 20000 warnings: Member 0")
    wide = bar.tabRect(PROBLEMS).width()
    panel.show_problems(found[:99])
    assert bar.badge(PROBLEMS) == 99 and bar.tabRect(PROBLEMS).width() <= wide
    panel.show_problems(found[:1])
    assert bar.badge(PROBLEMS) == 1
    assert panel.tabs.tabToolTip(PROBLEMS) == "Member 0 is short (0.00 m)"

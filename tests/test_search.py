"""What the command search finds (flexus.app.search): matching by words in any case, the rank
of a whole word, a word's start and the inside of a word, the marked letters, the commands'
and the parts' caps, the "N more" count, a group that matches with the rows under it, and
the speed over a long list. They need only NumPy and SciPy, so they run in the core-only CI
job too.
"""

import time

from flexus.app import browser, search, studies, templates
from flexus.app.search import COMMAND_ROWS, MODEL_ROWS, Command, search as find
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from test_envelopes import bridge


def cmd(name, tip="", **kw):
    return Command(name, name, tip, **kw)


def names(hits):
    return [hit.label for hit in hits]


def footbridge_rows():
    return browser.model_rows(templates.footbridge())


LOADS = (
    cmd("Point load", "Add a load at a node", where="Loads ▸ Loads", icon="load"),
    cmd("Member load", "Add a load along a member", where="Loads ▸ Loads", icon="crowd"),
)


def test_nothing_is_found_for_an_empty_query():
    assert not find("", LOADS, footbridge_rows())
    assert not find("   ", LOADS, footbridge_rows())
    assert find("   ").hits == ()


def test_matching_is_by_words_in_any_case():
    assert names(find("POINT", LOADS).commands) == ["Point load"]
    assert names(find("load point", LOADS).commands) == ["Point load"]
    assert names(find("nothing like it", LOADS).commands) == []


def test_a_whole_word_ranks_before_a_words_start_before_the_inside_of_a_word():
    commands = (cmd("Reloading"), cmd("Point loads"), cmd("Point load"), cmd("Unload"))
    assert names(find("load", commands).commands) == ["Point load", "Point loads", "Reloading",
                                                      "Unload"]


def test_in_a_rank_the_order_given_stays():
    commands = (cmd("Tables Loads"), cmd("Loads Tables"), cmd("Loads A"))
    assert names(find("loads", commands).commands) == ["Tables Loads", "Loads Tables", "Loads A"]


def test_a_tip_that_matches_ranks_after_every_name_that_does_and_marks_nothing():
    commands = (cmd("Self-weight", "Include the weight, a load acting down"),
                cmd("Point load"))
    hits = find("load", commands).commands
    assert names(hits) == ["Point load", "Self-weight"]
    assert hits[0].spans == ((6, 10),) and hits[1].spans == ()


def test_a_word_of_the_name_and_one_of_the_tip_together_find_a_command():
    hits = find("delete selected", (cmd("Delete", "Delete what is selected"),)).commands
    assert names(hits) == ["Delete"]


def test_the_letters_that_matched_are_marked():
    hit = find("load", LOADS).commands[0]
    assert hit.label[slice(*hit.spans[0])] == "load"
    two = find("po lo", LOADS).commands[0]
    assert [two.label[a:b] for a, b in two.spans] == ["Po", "lo"]
    assert find("oi", (cmd("Point"),)).commands[0].spans == ((1, 3),)
    joined = find("lo oa", (cmd("Load"),)).commands[0]
    assert joined.spans == ((0, 3),)


def test_a_whole_word_is_the_one_marked_when_the_word_occurs_twice():
    hit = find("load", (cmd("Unload load"),)).commands[0]
    assert hit.spans == ((7, 11),)


def test_the_commands_are_five_at_most():
    commands = [cmd(f"Load {n}") for n in range(12)]
    results = find("load", commands)
    assert len(results.commands) == COMMAND_ROWS == 5
    assert names(results.commands) == [f"Load {n}" for n in range(5)]


def test_a_command_row_says_where_it_lives_and_its_key():
    command = cmd("Export", where="Results ▸ Export", shortcut="Ctrl+E", icon="csv")
    hit = find("export", (command,)).commands[0]
    assert (hit.kind, hit.right, hit.shortcut, hit.icon, hit.enabled, hit.ref) == (
        "command", "Results ▸ Export", "Ctrl+E", "csv", True, command)


def test_a_command_that_is_off_is_listed_with_why_in_place_of_where():
    command = cmd("Run", where="Studies ▸ Run", enabled=False, why="Wait for the analysis")
    hit = find("run", (command,)).commands[0]
    assert (hit.enabled, hit.right, hit.ref) == (False, "Wait for the analysis", command)


def test_a_group_that_matches_is_listed_with_its_count_and_its_rows_follow():
    rows = footbridge_rows()
    loads = {row.label: row for row in rows}["Loads"]
    results = find("load", (), rows)
    first, *rest = results.parts
    assert (first.label, first.right, first.icon, first.ref) == (
        "Loads", loads.count, "load", loads)
    assert all(hit.follower and hit.right == "in Loads" and hit.spans == () for hit in rest)
    assert names(rest) == [child.label for child in loads.children[:MODEL_ROWS - 1]]


def test_the_model_lists_four_rows_and_says_how_many_more_there_are():
    rows = footbridge_rows()
    loads = {row.label: row for row in rows}["Loads"]
    results = find("load", (), rows)
    assert len(results.parts) == MODEL_ROWS == 4
    assert results.more == 1 + len(loads.children) - 4
    assert find("steel", (), rows).more == 0


def test_a_groups_heading_and_note_rows_are_not_counted_in_the_more():
    def part(i):
        return browser.Row(("member", i), f"Load {i}", selects=("member", i))

    group = browser.Row(("part", "Loads"), "Loads", kind="group", children=(
        browser.Row(("heading", "a"), "Heading", kind="heading"), part(1), part(2),
        browser.Row(("note", "n"), "Nothing else", kind="note"), part(3), part(4), part(5)))
    results = find("loads", (), [group])
    # the group and five rows listed; four are shown, and one more is not
    assert names(results.parts) == ["Loads", "Load 1", "Load 2", "Load 3"]
    assert results.more == 2


def test_load_cases_and_combinations_are_found_by_name():
    """A load case with the first of its loads, as a group is; a combination under what it is
    for; and a load in the load case it is in."""
    rows = browser.model_rows(bridge())
    first, *loads = find("wind", (), rows).parts
    assert (first.label, first.right, first.icon, first.ref.selects) == (
        "Wind", "23 loads", "wind", ("load_case", 3))
    assert [(hit.label, hit.right) for hit in loads] == [(f"Member {n}", "in Wind")
                                                         for n in (1, 2, 3)]
    assert [(hit.label, hit.right, hit.ref.selects) for hit in find("uls-1", (), rows).parts] == [
        ("ULS-1", "in Strength (ULS)", ("combination", 1)),
        ("ULS-10", "in Strength (ULS)", ("combination", 10))]
    assert [hit.right for hit in find("member 12", (), rows).parts[:3]] == [
        "in Members", "in Crowd 5 kN/m²", "in Wind"]


def test_a_part_is_in_the_group_it_is_listed_under():
    rows = footbridge_rows()
    hits = find("ipe", (), rows).parts
    assert hits and all(hit.right == "in Sections" and hit.kind == "part" for hit in hits)
    node = find("node 3", (), rows).parts[0]
    assert node.right.startswith("in ") and node.ref.selects is not None


def test_a_row_that_stands_for_nothing_is_not_listed():
    rows = footbridge_rows()
    assert find("connections", (), [r for r in rows if r.label == "Connections"]).parts == () \
        or all(hit.ref.acts for hit in find("connections", (), rows).parts)


def test_studies_are_found_by_name_and_are_in_studies():
    listed = [studies.Study("modal", "12 modes", studies.NOT_RUN, "", id=1),
              studies.Study("static", "SLS-1", studies.NOT_RUN, "", id=2)]
    rows = browser.study_rows(listed, 1)
    hit = find("modal", (), (), rows).parts[0]
    assert (hit.label, hit.right, hit.icon, hit.ref.key) == (
        "Modal — 12 modes", "in Studies", studies.ICONS["modal"], ("study", 1))
    assert find("sls", (), (), rows).parts[0].ref.key == ("study", 2)


def test_a_long_list_is_searched_by_name_without_making_its_rows():
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    count = 20000
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    rows = browser.model_rows(project)
    results = find("member 1999", (), rows)
    # 1999 whole, 19990-19999 start the word, 11999 has it inside; four shown
    assert names(results.parts) == ["Member 1999", "Member 19990", "Member 19991",
                                    "Member 19992"]
    assert results.more == 1 + 10 + 1 - 4
    members = [row for row in rows[0].children if row.label == "Members"][0]
    assert members.children._make.cache_info().currsize <= 16
    best = 9.0
    for _ in range(3):
        start = time.perf_counter()
        find("member 1", (), rows)
        best = min(best, time.perf_counter() - start)
    assert best < 0.1, best


def test_search_module_names():
    assert search.COMMAND_ROWS == 5 and search.MODEL_ROWS == 4


def test_a_tip_that_has_the_word_at_its_start_ranks_before_one_that_has_it_inside():
    commands = (cmd("Reset", "Preloaded again"), cmd("Fit", "Make a load fit"),
                cmd("Name load"))
    assert names(find("load", commands).commands) == ["Name load", "Fit", "Reset"]


def test_runs_of_letters_that_touch_are_one_run():
    hit = find("po int", (cmd("Point"),)).commands[0]
    assert hit.spans == ((0, 5),)
    assert find("po nt", (cmd("Point"),)).commands[0].spans == ((0, 2), (3, 5))


def test_the_rows_under_a_group_that_matches_say_what_they_are_in_even_if_groups_themselves():
    rows = footbridge_rows()
    geometry = find("geometry", (), rows).parts
    assert geometry[0].label == "Geometry" and geometry[0].right == "131 members · 50 nodes"
    inner = [hit for hit in geometry[1:] if hit.ref.kind == "group"]
    assert inner and all(hit.right == "in Geometry" and hit.follower for hit in inner)


def test_only_as_many_followers_as_there_is_room_for_are_made():
    group = browser.Row(("part", "G"), "Group", kind="group", count="9", children=tuple(
        browser.Row(("x", n), f"Row {n}", selects=("node", n)) for n in range(9)))
    results = find("group", (), [group])
    assert names(results.parts) == ["Group", "Row 0", "Row 1", "Row 2"]
    assert results.more == 10 - 4

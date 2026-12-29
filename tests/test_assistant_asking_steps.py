"""What Flexus asks before a tool runs, the steps the panel lists, and Undo of one."""

import pytest

pytest.importorskip("anthropic")

from test_envelopes import bridge  # noqa: E402

from flexus.app import templates  # noqa: E402
from flexus.app.agent import Toolbox  # noqa: E402
from flexus.app.assistant import asking, steps  # noqa: E402
from flexus.app.session import ProjectSession  # noqa: E402


@pytest.fixture
def box(tmp_path):
    session = ProjectSession(templates.EXAMPLES["Cantilever beam"]())
    return Toolbox(session, workdir=tmp_path, label=lambda t: f"Claude: {t[:1].lower()}{t[1:]}")


def ask(box, name, arguments, **kwargs):
    return asking.question(name, arguments, session=box.session, tools=box.tools, **kwargs)


def study_name(box):
    return next(iter(box.session.project.studies.values())).name


@pytest.mark.parametrize("name, arguments, title, yes", [
    ("delete_rows", {"table": "members", "keys": [21]}, "Delete member B21?", "Delete"),
    ("delete_rows", {"table": "nodes", "keys": [5]}, "Delete node N5?", "Delete"),
    ("delete_rows", {"table": "members", "keys": [1, 2, 3]}, "Delete 3 members?", "Delete"),
    ("delete_rows", {"table": "supports", "keys": [3]}, "Delete the support at N3?", "Delete"),
    ("delete_rows", {"table": "sections", "keys": ["IPE 200"]}, "Delete section IPE 200?",
     "Delete"),
    ("new_project", {}, "Start a new project?", "Start"),
    ("open_project", {"path": "C:/w/frame.flexus"}, "Open frame.flexus?", "Open"),
    ("save_project", {"path": "job.flexus"}, "Save the project as job.flexus?", "Save"),
    ("save_project", {"path": "job"}, "Save the project as job.json?", "Save"),
    ("export_csv", {"path": "forces.csv"}, "Export results to forces.csv?", "Export"),
])
def test_questions_in_plain_words(box, name, arguments, title, yes):
    found = ask(box, name, arguments)
    assert (found.title, found.yes) == (title, yes)
    assert found.text.startswith("Claude wants to ")
    assert ask(box, name, arguments, ask_delete=False) is None


def test_deleting_a_study_and_running_name_the_studies(box):
    name = study_name(box)
    sid = next(iter(box.session.project.studies))
    assert ask(box, "delete_study", {"study": sid}).title == f"Delete study {name}?"
    assert ask(box, "run_studies", {"studies": [sid]}).title == f"Run {name}?"
    assert ask(box, "run_studies", {"studies": [sid]}).yes == "Run"
    assert ask(box, "run_studies", {"studies": [sid]}, ask_run=False) is None
    every = ask(box, "run_studies", {"studies": "all"}).title
    assert every.startswith("Run ") and every.endswith("?")


def test_deleting_load_cases_and_combinations_says_what_goes_with_them(tmp_path):
    box = Toolbox(ProjectSession(bridge()), workdir=tmp_path)

    def asked(table, *keys, **more):
        found = ask(box, "delete_rows", {"table": table, "keys": list(keys), **more})
        return found and (found.title, found.text)

    assert asked("load_cases", "wind") == (
        "Delete load case Wind?",
        "Claude wants to delete load case Wind, its 23 loads and the 9 generated combinations "
        "that include it. You can undo it.")
    assert asked("load_cases", "Wind", 2)[0] == "Delete 2 load cases?"
    assert asked("combinations", "ULS-3") == (
        "Delete combination ULS-3?", "Claude wants to delete combination ULS-3. You can undo it.")
    assert asked("combinations", 1, 2, 3) == (
        "Delete 3 combinations?",
        "Claude wants to delete combinations ULS-1, ULS-2 and ULS-3. You can undo it.")
    assert asked("member_loads", 1, load_case="Wind")[0] == "Delete member load 1 in Wind?"
    assert asked("member_loads", 1, 2, load_case="Wind") == (
        "Delete 2 member loads in Wind?",
        "Claude wants to delete 2 member loads in Wind. You can undo it.")
    # refused, so not asked: no such load case, none named, and one that a study runs
    assert asked("load_cases", "Snow") is None and asked("member_loads", 1) is None
    box.call("add_study", {"kind": "static", "loads": {"apply": "case", "of": "Wind"}})
    assert asked("load_cases", "Wind") is None


def test_nothing_is_asked_when_nothing_would_happen(box):
    assert ask(box, "describe_project", {}) is None
    assert ask(box, "add_rows", {"table": "nodes", "rows": [{"x": 1}]}) is None
    assert ask(box, "delete_rows", {"table": "nodes", "keys": [1], "dry_run": True}) is None
    assert ask(box, "delete_rows", {"table": "nodes"}) is None  # the tool refuses it
    assert ask(box, "delete_study", {"study": 99}) is None
    assert ask(box, "save_project", {}) is None  # it has no file
    assert ask(box, "nothing", {}) is None


def run(box, listed, name, arguments, allowed=False):
    """Call the tool and add its step."""
    session = box.session
    before, events = session.revision, []
    stop = session.subscribe(events.append)
    result = box.call(name, arguments)
    stop()
    kind = next(t.kind for t in box.tools if t.name == name)
    steps.add_step(listed, name, arguments, result, kind=kind, before=before,
                   after=session.revision, allowed=allowed,
                   labels=[e.label for e in events if e.kind == "edited"])
    return result


def test_consecutive_reads_are_one_step_and_edits_are_past_tense(box, tmp_path):
    (tmp_path / "sections.csv").write_text("a,b\n1,2\n")
    (tmp_path / "nodes.csv").write_text("x\n1\n")
    listed = []
    run(box, listed, "list_folder", {})
    run(box, listed, "read_file", {"path": "sections.csv"})
    run(box, listed, "read_file", {"path": "nodes.csv"})
    run(box, listed, "describe_project", {})
    run(box, listed, "check_project", {})
    run(box, listed, "add_rows", {"table": "nodes", "rows": [{"x": 7}, {"x": 8}]})
    run(box, listed, "add_study", {"kind": "modal", "name": "Modes"})
    run(box, listed, "delete_rows", {"table": "nodes", "keys": [99]})
    assert [(s.kind, s.text) for s in listed] == [
        ("read", "Read sections.csv and nodes.csv"),
        ("look", "Looked at the project"),
        ("edit", "Added 2 nodes"),
        ("edit", "Added study Modes"),
        ("refused", listed[-1].text),
    ]
    assert listed[-1].text.endswith(".") and "99" in listed[-1].text


def test_a_generated_structure_says_how_much(box):
    listed = []
    result = run(box, listed, "generate_structure", {
        "pattern": "portal_frame", "params": {"bays": [6], "storeys": [4]},
        "origin": [10, 0, 0]})
    assert "error" not in result, result
    assert listed[0].text.startswith("Added ") and "node" in listed[0].text
    assert "member" in listed[0].text


def test_generated_combinations_are_counted_and_a_dry_run_is_a_look(tmp_path):
    box, listed = Toolbox(ProjectSession(bridge()), workdir=tmp_path), []
    run(box, listed, "generate_combinations", {"code": "lrfd-22", "dry_run": True})
    run(box, listed, "generate_combinations", {"code": "lrfd-22"})
    assert [(s.kind, s.text) for s in listed] == [
        ("look", "Looked at the project"), ("edit", "Generated 6 combinations")]


def test_a_run_says_its_time_and_that_it_was_allowed(box):
    sid = next(iter(box.session.project.studies))
    listed = []
    run(box, listed, "run_studies", {"studies": [sid]}, allowed=True)
    assert listed[0].text == f"Ran {study_name(box)}"
    assert listed[0].detail.startswith("you allowed · ") and listed[0].detail.endswith(" s")
    listed = []
    run(box, listed, "run_studies", {"studies": [sid]})
    assert not listed[0].detail.startswith("you")


def test_undo_takes_back_the_step_and_what_came_after(box):
    session, listed = box.session, []
    start = len(session.project.nodes)
    for x in (7, 8, 9):
        run(box, listed, "add_rows", {"table": "nodes", "rows": [{"x": x}]})
    assert [steps.undo_state(s, session) for s in listed] == ["undo"] * 3
    assert steps.undo(listed[1], session)
    assert len(session.project.nodes) == start + 1
    assert [steps.undo_state(s, session) for s in listed] == ["undo", "undone", "undone"]
    assert not steps.undo(listed[2], session)
    session.redo(2)  # as Ctrl+Y does
    assert [steps.undo_state(s, session) for s in listed] == ["undo"] * 3
    session.undo()  # and Ctrl+Z
    assert steps.undo_state(listed[2], session) == "undone"


def test_undo_isnt_offered_once_the_history_is_gone(box):
    session, listed = box.session, []
    run(box, listed, "add_rows", {"table": "nodes", "rows": [{"x": 7}]})
    session.load(templates.blank())
    assert steps.undo_state(listed[0], session) == ""
    assert not steps.undo(listed[0], session)


def test_nodes_and_members_named_in_text_are_found():
    text = "B7 yields first; N13 moves. Not AB7, B7x or B0."
    assert [(text[a:b], kind, n) for a, b, kind, n in steps.mentions(text)] == [
        ("B7", "member", 7), ("N13", "node", 13)]

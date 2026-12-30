"""The tools an agent works the open project with (flexus.app.agent). No window."""

import json
from pathlib import Path

import pytest
from test_envelopes import bridge, small

from flexus.app import templates
from flexus.app.agent import RunOutcome, Toolbox, docs
from flexus.app.agent.generate import building_frame, lattice_tower, portal_frame, truss
from flexus.app.agent.schema import SchemaError, validate
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import Project
from flexus.io import native_json


@pytest.fixture(autouse=True)
def default_units():
    yield
    units.use(None)


@pytest.fixture
def session():
    return ProjectSession(templates.blank())


@pytest.fixture
def box(session, tmp_path):
    return Toolbox(session, workdir=tmp_path)


#: The section and material a blank project has, which a member must name.
BLANK_PARTS = {"section": "Rect 100x200", "material": "Steel"}
#: A support that holds all six, as a support must say.
FIXED = dict.fromkeys(("ux", "uy", "uz", "rx", "ry", "rz"), True)


def ok(box, name, /, **arguments):
    result = box.call(name, arguments)
    assert "error" not in result, result["error"]
    assert len(json.dumps(result)) <= 20_000
    return result


def refused(box, name, /, **arguments):
    result = box.call(name, arguments)
    assert list(result) == ["error"], result
    return result["error"]


def one_step(box, name, /, **arguments):
    """Call an edit tool: it must add exactly one Undo step."""
    before = box.session.undo_steps
    result = ok(box, name, **arguments)
    assert box.session.undo_steps == before + 1
    return result


def nothing_changes(box, name, /, **arguments):
    before = box.session.revision, box.session.undo_steps
    message = refused(box, name, **arguments)
    assert (box.session.revision, box.session.undo_steps) == before
    return message


def cantilever(box):
    """A 3 m cantilever with 10 kN down at its tip, built with the tools."""
    one_step(box, "add_rows", table="nodes", rows=[{"x": 0}, {"x": "3"}])
    one_step(box, "add_rows", table="members", rows=[{"start": 1, "end": 2, **BLANK_PARTS}])
    one_step(box, "add_rows", table="supports", rows=[{"node": 1, **FIXED}])
    one_step(box, "add_rows", table="node_loads", rows=[{"node": 2, "fz": -10}])


def test_the_tools_and_their_kinds(box):
    kinds = {tool.name: tool.kind for tool in box.tools}
    assert kinds == {
        "describe_project": "read", "describe_table": "read", "list_rows": "read",
        "find_sections": "read", "check_project": "read", "add_rows": "edit",
        "update_rows": "edit",
        "delete_rows": "edit", "generate_structure": "edit", "set_units": "edit",
        "set_analysis_settings": "edit", "add_study": "edit", "change_study": "edit",
        "delete_study": "edit", "undo": "edit", "redo": "edit",
        "generate_combinations": "edit", "set_design_code": "edit",
        "take_study_lengths": "edit", "check_members": "read", "run_studies": "run",
        "get_results": "read", "new_project": "file", "open_project": "file",
        "save_project": "file", "export_csv": "file", "list_folder": "read",
        "read_file": "read", "import_tables": "edit", "import_dxf": "edit"}
    assert all(tool.input_schema["type"] == "object" and tool.description for tool in box.tools)


def test_the_reference_matches_the_tools():
    path = Path(__file__).parents[1] / "docs" / "agent-tools.md"
    assert path.read_text(encoding="utf-8") == docs.render()


def test_a_cantilever_from_nothing(box):
    cantilever(box)
    assert ok(box, "check_project")["errors"] == 0
    ran = ok(box, "run_studies", studies=[1])["studies"]
    assert ran[0]["state"] == "Finished" and ran[0]["summary"]
    got = ok(box, "get_results", study=1, table="Displacements", keys=[2])
    assert got["headings"][3] == "uz (mm)" and not got["out_of_date"]
    inertia = 0.1 * 0.2 ** 3 / 12
    expected = -10e3 * 3 ** 3 / (3 * 200e9 * inertia) * 1000
    assert got["rows"][0][3] == pytest.approx(expected, rel=1e-6)
    largest = ok(box, "get_results", study=1, table="Displacements", largest="uz", count=1)
    assert [row[0] for row in largest["rows"]] == [2]
    summary = ok(box, "get_results", study=1)
    assert summary["tables"][0]["table"] == "Displacements"
    assert "no table" in refused(box, "get_results", study=1, table="Buckling")
    assert "no column" in refused(box, "get_results", study=1, table="Reactions",
                                  largest="uz")


def test_results_out_of_date_and_missing(box):
    assert "no results" in refused(box, "get_results", study=1)
    cantilever(box)
    assert [s["study"] for s in ok(box, "run_studies")["studies"]] == [1, 2, 3]
    assert ok(box, "run_studies")["studies"] == []
    one_step(box, "update_rows", table="node_loads",
             changes=[{"key": 2, "values": {"fz": -20}}])
    stale = ok(box, "get_results", study=1, table="Reactions")
    assert stale["out_of_date"] and "edited" in stale["warning"]
    described = ok(box, "describe_project")["studies"][0]
    assert (described["state"], described["results"]) == ("Out of date", "out of date")
    ok(box, "undo")
    assert ok(box, "describe_project")["studies"][0]["results"] == "current"


def test_a_study_that_is_refused_or_skipped(box):
    one_step(box, "add_rows", table="nodes", rows=[{"x": 0}, {"x": 3}])
    one_step(box, "add_rows", table="members", rows=[{"start": 1, "end": 2, **BLANK_PARTS}])
    ran = ok(box, "run_studies", studies=[1])["studies"][0]
    assert ran["state"] == "Didn't run" and "support" in ran["note"]
    assert ok(box, "describe_project")["studies"][0]["state"] == "Didn't run"
    one_step(box, "add_rows", table="supports", rows=[{"node": 1, **FIXED}])
    buckling = ok(box, "run_studies", studies=[3])["studies"][0]
    assert buckling["state"] == "Skipped" and "compression" in buckling["note"]


def test_a_front_end_runs_studies_its_own_way(session):
    asked = []

    def run(ids):
        asked.append(ids)
        return {sid: RunOutcome("done", 1.234) for sid in ids}

    ran = ok(Toolbox(session, run=run), "run_studies", studies="all")["studies"]
    assert asked == [[1, 2, 3]] and ran[0]["seconds"] == 1.23


def test_a_busy_window_is_refused(session, tmp_path):
    box = Toolbox(session, busy=lambda: "An analysis is running.", workdir=tmp_path)
    calls = [("add_rows", {"table": "nodes", "rows": [{"x": 1}]}), ("run_studies", {}),
             ("undo", {}), ("redo", {}), ("new_project", {}),
             ("save_project", {"path": "a"}), ("set_units", {"system": "SI · N, mm"}),
             ("set_analysis_settings", {"planar": True}), ("add_study", {"kind": "static"}),
             ("delete_study", {"study": 1}), ("generate_combinations", {"code": "en-6.10"}),
             ("set_design_code", {"code": "en-1993"}), ("take_study_lengths", {}),
             ("generate_structure", {"pattern": "continuous_beam", "params": {"spans": [1]}})]
    for name, arguments in calls:
        assert nothing_changes(box, name, **arguments) == "An analysis is running."
    ok(box, "describe_project")


def test_a_refused_row_changes_nothing_and_says_the_tables_message(box):
    message = nothing_changes(box, "add_rows", table="nodes",
                              rows=[{"x": 1}, {"x": "abc"}])
    assert message == "rows[1]: X must be a number, not 'abc'."
    message = nothing_changes(box, "add_rows", table="nodes", rows=[{"x": 1}, {"x": 1}])
    assert message == "rows[1]: Node 1 is already at that position."
    assert "no column 'xx'" in nothing_changes(box, "add_rows", table="nodes",
                                               rows=[{"xx": 1}])
    one_step(box, "add_rows", table="nodes", rows=[{"x": 0}, {"x": 1}])
    one_step(box, "add_rows", table="members", rows=[{"start": 1, "end": 2, **BLANK_PARTS}])
    assert "worked out" in nothing_changes(
        box, "update_rows", table="members", changes=[{"key": 1, "values": {"length": 2}}])
    message = nothing_changes(box, "update_rows", table="nodes", changes=[
        {"key": 1, "values": {"y": 1}}, {"key": 9, "values": {"y": 1}}])
    assert message == "changes[1]: Node 9 doesn't exist."
    assert "use" in nothing_changes(box, "delete_rows", table="sections",
                                    keys=["Rect 100x200"])


def test_labels_update_and_rename(box):
    one_step(box, "add_rows", table="nodes", rows=[{"x": 0}])
    assert box.session.undo_label == "Add a node"
    one_step(box, "add_rows", table="nodes", rows=[{"x": 1}, {"x": 2}])
    assert box.session.undo_label == "Add 2 nodes"
    changed = one_step(box, "update_rows", table="nodes",
                       changes=[{"key": 3, "values": {"id": 7}}])
    assert changed["keys"] == [7]
    same = ok(box, "update_rows", table="nodes", changes=[{"key": 7, "values": {"x": 2}}])
    assert same["changed"] == 0 and box.session.undo_steps == 3
    one_step(box, "add_rows", table="sections",
             rows=[{"name": "Rod", "shape": "circle", "d": 50}])
    one_step(box, "update_rows", table="sections",
             changes=[{"key": "Rod", "values": {"shape": "pipe", "d": 60, "t": 3}}])
    assert box.session.project.sections["Rod"].params == {"d": 0.06, "t": 0.003}


def test_delete_with_its_cascade_and_dry_run(box):
    cantilever(box)
    before = box.session.revision
    would = ok(box, "delete_rows", table="nodes", keys=[2], dry_run=True)["would_delete"]
    assert would == {"nodes": [2], "members": [1], "node_loads": [2]}
    assert box.session.revision == before
    gone = one_step(box, "delete_rows", table="nodes", keys=[2])["deleted"]
    assert gone == would and not box.session.project.members
    assert box.session.undo_label == "Delete node 2"


def test_units_are_the_projects(box):
    one_step(box, "set_units", system="SI · N, mm", quantities={"force": "kN"})
    one_step(box, "add_rows", table="nodes", rows=[{"x": 0}, {"x": 3000}])
    assert box.session.project.nodes[2] == pytest.approx((3.0, 0.0, 0.0))
    one_step(box, "add_rows", table="node_loads", rows=[{"node": 2, "fz": -10}])
    assert box.session.project.node_loads[2].fz == -10e3
    listed = ok(box, "list_rows", table="nodes")
    assert listed["headings"] == ["Node", "X (mm)", "Y (mm)", "Z (mm)"]
    assert listed["rows"][1] == ["2", "3000", "0", "0"]
    described = ok(box, "describe_project")
    assert described["units"]["length"] == "mm" and described["bounding_box"]["max"][0] == 3000
    assert "unit" in nothing_changes(box, "set_units", quantities={"force": "stone"})
    again = ok(box, "set_units", quantities={"force": "kN"})
    assert not again["changed"]


def test_describe_table(box):
    columns = {c["column"]: c for c in ok(box, "describe_table", table="members")["columns"]}
    assert columns["section"]["choices"] == ["Rect 100x200"]
    assert columns["releases"]["choices"] == ["none", "start", "end", "both"]
    assert columns["length"] == {"column": "length", "heading": "Length (m)",
                                 "worked_out": True}
    assert columns["start"]["required"] and columns["start"]["default"] is None
    materials = ok(box, "describe_table", table="materials")["columns"]
    assert [c["column"] for c in materials if c["required"]] == ["name", "E"]
    assert [c["column"] for c in materials if "takes" in c] == ["E", "grade", "fy", "fu"]
    grade = next(c for c in materials if c["column"] == "grade")
    assert grade["choices"][:3] == ["S235", "S275", "S355"] and grade["default"] == ""
    sections = ok(box, "describe_table", table="sections")
    assert [c["column"] for c in sections["shapes"]["pipe"]] == ["d", "t"]


def test_paging_and_the_size_cap(box):
    one_step(box, "add_rows", table="nodes", rows=[{"x": i} for i in range(1200)])
    first = ok(box, "list_rows", table="nodes", limit=500)
    assert first["total"] == 1200 and 0 < len(first["rows"]) <= 500
    assert first["next_offset"] == len(first["rows"])
    second = ok(box, "list_rows", table="nodes", offset=first["next_offset"], limit=10)
    assert second["keys"][0] == first["keys"][-1] + 1
    added = one_step(box, "add_rows", table="nodes",
                     rows=[{"y": i + 1} for i in range(600)])
    assert added["keys"] == {"count": 600, "ranges": [[1201, 1800]]}
    message = nothing_changes(box, "add_rows", table="nodes",
                              rows=[{"x": "a" * 100_000}])
    assert len(message) < 20_000


def test_schema_errors_name_their_path(box):
    assert refused(box, "nope") == "There is no tool called 'nope'."
    assert refused(box, "add_rows", table="nodes").startswith("rows: is required")
    assert "table: must be one of" in refused(box, "list_rows", table="x")
    assert refused(box, "add_rows", table="nodes", rows=[{}, {"x": []}]).startswith(
        "rows[1].x: must be a number or text")
    assert refused(box, "list_rows", table="nodes", limit=501) == "limit: must be 500 or less"
    assert "isn't an argument" in refused(box, "undo", step=1)
    assert refused(box, "run_studies", studies=["1"]).startswith("studies[0]: must be")
    assert "arguments: must be an object" in box.call("undo", [1])["error"]
    with pytest.raises(SchemaError, match="rows\\[0\\]: must be a finite number"):
        validate({"rows": [float("nan")]},
                 {"properties": {"rows": {"items": {"type": "number"}}}})


def test_the_generators():
    frame = portal_frame([6, 4], [3, 3], frames=2, frame_spacing=5)
    # 2 frames of 3 columns x 2 storeys and 2 bays x 2 levels, and 6 beams between them
    assert (len(frame.nodes), len(frame.members), len(frame.supports)) == (18, 26, 6)
    for kind in ("pratt", "howe"):
        made = truss(kind, 12, 2, 4)
        assert (len(made.nodes), len(made.members), len(made.supports)) == (8, 13, 2)
    warren = truss("warren", 12, 2, 4)
    assert (len(warren.nodes), len(warren.members)) == (9, 15)
    building = building_frame([5, 5], [4], [3, 3])
    assert (len(building.nodes), len(building.members), len(building.supports)) == (18, 26, 6)
    x = lattice_tower(10, 4, 2, 2)
    assert (len(x.nodes), len(x.members), len(x.supports)) == (20, 48, 4)
    k = lattice_tower(10, 4, 2, 2, bracing="k")
    assert (len(k.nodes), len(k.members)) == (20, 40)


@pytest.mark.parametrize("planar", [False, True])
@pytest.mark.parametrize(("pattern", "params"), [
    ("continuous_beam", {"spans": [4, 5]}),
    ("portal_frame", {"bays": [6], "storeys": [4], "base": "pinned"}),
    ("portal_frame", {"bays": [6], "storeys": [4], "frames": 2, "frame_spacing": 5}),
    ("truss", {"type": "pratt", "span": 12, "depth": 2, "panels": 5}),
    ("truss", {"type": "warren", "span": 12, "depth": 2, "panels": 4}),
    ("building_frame", {"bays_x": [5], "bays_y": [4], "storeys": [3], "base": "pinned"}),
    ("lattice_tower", {"height": 10, "base_width": 4, "top_width": 2, "panels": 3}),
    ("lattice_tower", {"height": 10, "base_width": 4, "top_width": 2, "panels": 2,
                       "bracing": "k"}),
])
def test_what_is_generated_stands_up(box, planar, pattern, params):
    flat = pattern in ("continuous_beam", "truss") or (
        pattern == "portal_frame" and "frames" not in params)
    if planar:
        if not flat:
            pytest.skip("not a structure in the X-Z plane")
        one_step(box, "set_analysis_settings", planar=True)
    made = one_step(box, "generate_structure", pattern=pattern, params=params)
    assert made["added"]["members"] and "warning" not in made
    top = max(box.session.project.nodes, key=lambda n: box.session.project.nodes[n][2])
    one_step(box, "add_rows", table="node_loads", rows=[{"node": top, "fz": -1}])
    one_step(box, "set_analysis_settings", self_weight=True)
    ran = ok(box, "run_studies", studies=[1])["studies"][0]
    assert ran["state"] == "Finished", ran["note"]


def test_generate_in_the_projects_units_reusing_nodes(box):
    one_step(box, "set_units", system="SI · N, mm")
    first = one_step(box, "generate_structure", pattern="continuous_beam",
                     params={"spans": [3000, 2000]})
    assert first["added"]["nodes"] == [1, 2, 3]
    assert box.session.project.member_length(1) == pytest.approx(3.0)
    again = one_step(box, "generate_structure", pattern="continuous_beam",
                     params={"spans": [3000, 1000]}, origin=[2000, 0, 0])
    # nodes at 2000, 5000 (there already) and 6000
    assert again["already_there"]["nodes"] == 1
    assert len(box.session.project.nodes) == 5
    assert "already" in nothing_changes(box, "generate_structure", pattern="continuous_beam",
                                        params={"spans": [3000, 2000]})


def test_generate_refusals(tmp_path):
    bare = Toolbox(ProjectSession(Project()))
    beam = {"pattern": "continuous_beam", "params": {"spans": [1]}}
    assert "no section" in nothing_changes(bare, "generate_structure", **beam)
    box = Toolbox(ProjectSession(templates.blank()))
    assert "'Rect 100x200'" in nothing_changes(box, "generate_structure", section="x", **beam)
    for pattern, params, words in [
            ("continuous_beam", {"spans": [0]}, "params.spans"),
            ("continuous_beam", {}, "params.spans: is required"),
            ("continuous_beam", {"spans": [1e308, 1e308]}, "finite"),
            ("continuous_beam", {"spans": [10 ** 400]}, "params.spans[0]"),
            ("portal_frame", {"bays": [1], "storeys": [1], "frames": 2}, "frame_spacing"),
            ("truss", {"type": "pratt", "span": 1, "depth": 1, "panels": 1}, "2 panels"),
            ("building_frame", {"bays_x": [1] * 50, "bays_y": [1] * 50, "storeys": [1]},
             "more than 5000")]:
        assert words in nothing_changes(box, "generate_structure", pattern=pattern,
                                        params=params)


def test_studies_and_settings(box):
    added = one_step(box, "add_study", kind="modal", name="Low", settings={"modes": 2})
    assert added["study"] == 4 and added["modes"] == 2
    one_step(box, "change_study", study=4, name="Lowest", settings={"elements_per_member": 4})
    assert box.session.project.studies[4].name == "Lowest"
    assert not ok(box, "change_study", study=4, name="Lowest")["changed"]
    assert "no setting" in nothing_changes(box, "change_study", study=1, settings={"modes": 3})
    assert "from 1 to 30" in nothing_changes(box, "change_study", study=4,
                                             settings={"modes": 99})
    assert "called" in nothing_changes(box, "change_study", study=2, name="Lowest")
    assert "doesn't exist" in nothing_changes(box, "delete_study", study=9)
    for sid in (1, 2, 3):
        one_step(box, "delete_study", study=sid)
    assert nothing_changes(box, "delete_study", study=4) == (
        "A project keeps at least one study.")
    one_step(box, "set_analysis_settings", planar=True)
    assert not ok(box, "set_analysis_settings", planar=True)["changed"]


def test_undo_and_redo(box):
    assert refused(box, "undo") == "There is nothing to undo."
    cantilever(box)
    assert "4 edits" in refused(box, "undo", steps=5)
    assert ok(box, "undo", steps=2)["steps"] == 2
    assert not box.session.project.supports
    assert ok(box, "redo")["redone"] == "Add a support"


def test_files(box, tmp_path):
    cantilever(box)
    assert "no file" in refused(box, "save_project")
    assert "unsaved" in refused(box, "new_project")
    saved = ok(box, "save_project", path="beam")["saved"]
    assert saved == str(tmp_path / "beam.json")
    assert native_json.load(saved).title == "beam"
    ok(box, "save_project")
    (tmp_path / "other.json").write_text("x", encoding="utf-8")
    assert "already exists" in refused(box, "save_project", path="other.json")
    ok(box, "save_project", path="other.json", overwrite=True)
    assert "no current results" in refused(box, "export_csv", path="r")
    ok(box, "run_studies", studies=[1])
    exported = ok(box, "export_csv", path="r")
    assert exported == {"exported": str(tmp_path / "r.csv"), "study": 1}
    assert "Displacements" in (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
    assert "already exists" in refused(box, "export_csv", path="beam.json")
    ok(box, "new_project", example="Cantilever beam")
    assert box.session.project.title == "Cantilever beam"
    ok(box, "open_project", path="beam.json")
    assert box.session.project.title == "beam"
    assert "Couldn't open" in refused(box, "open_project", path=str(tmp_path / "r.csv"))
    assert "missing.json" in refused(box, "open_project", path="missing")
    ok(box, "add_rows", table="nodes", rows=[{"y": 5}])
    assert "unsaved" in refused(box, "open_project", path="beam")
    ok(box, "open_project", path="beam", discard_changes=True)
    assert "file name" in refused(box, "open_project", path=" ")
    assert refused(box, "save_project", path=str(tmp_path / "no" / "x.json"))


def test_a_new_row_must_say_what_a_form_would_fill_in(box):
    """A New form fills in a member's ends, section and material, a support's node and what it
    holds, and a load's node, from what is selected, which a person sees before adding. An
    agent must give them: nothing is added without them."""
    ok(box, "add_rows", table="nodes", rows=[{"x": 0, "y": 0, "z": 0}, {"x": 3, "y": 0, "z": 0}])
    message = nothing_changes(box, "add_rows", table="members", rows=[{"start": 1, "end": 2}])
    assert message == "rows[0]: give section, material: they aren't filled in for you."
    message = nothing_changes(box, "add_rows", table="supports",
                              rows=[{"node": 1, "ux": True, "uy": True, "uz": True}])
    assert message == "rows[0]: give rx, ry, rz: they aren't filled in for you."
    assert nothing_changes(box, "add_rows", table="node_loads", rows=[{"fz": -10}]) == (
        "rows[0]: give node: they aren't filled in for you.")
    assert nothing_changes(box, "add_rows", table="members",
                           rows=[{"start": 1, "end": 2, **BLANK_PARTS}, {}]).startswith(
        "rows[1]: give start, end, section, material")


def test_a_solver_that_fails_is_a_failed_study_not_an_error(box, monkeypatch):
    """Something going wrong in the solver, which a window's job shows as Failed, is that
    study's outcome: the call still returns, and the next study runs."""
    from flexus.app import analysis

    ok(box, "new_project", example="Cantilever beam")
    real = analysis.solve

    def solve(project, study=None):
        if study is not None and study.kind == "static":
            raise FloatingPointError("the stiffness matrix is singular")
        return real(project, study)

    monkeypatch.setattr(analysis, "solve", solve)
    ran = {s["type"]: s for s in ok(box, "run_studies", studies="all")["studies"]}
    assert ran["static"]["state"] == "Failed"
    assert ran["static"]["note"] == ("Something went wrong in the solver: the stiffness matrix "
                                     "is singular")
    assert ran["modal"]["state"] == "Finished"


# ---- load cases and combinations -----------------------------------------------------------

@pytest.fixture
def footbridge(tmp_path):
    """The tools on the footbridge with its own weight, a crowd and a wind in a load case each,
    and their combinations."""
    return Toolbox(ProjectSession(bridge()), workdir=tmp_path)


def test_load_cases_go_by_their_names(box):
    one_step(box, "update_rows", table="load_cases", changes=[
        {"key": 1, "values": {"name": "Dead", "type": "dead", "self_weight": True}}])
    added = one_step(box, "add_rows", table="load_cases", rows=[
        {"name": "Crowd", "type": "live", "category": "C"},
        {"name": "Wind", "type": "wind", "psi0": 0.5}])
    assert added["keys"] == ["Crowd", "Wind"] and box.session.undo_label == "Add 2 load cases"
    listed = ok(box, "list_rows", table="load_cases")
    assert listed["keys"] == ["Dead", "Crowd", "Wind"]
    assert listed["rows"][1][:4] == ["Crowd", "Live", "no", "C: where people gather"]
    assert listed["rows"][2][4:7] == ["0.5", "0.2", "0"]
    renamed = one_step(box, "update_rows", table="load_cases",
                       changes=[{"key": "wind", "values": {"name": "Wind on the side"}}])
    assert renamed["keys"] == ["Wind on the side"]
    assert nothing_changes(box, "add_rows", table="load_cases", rows=[{"name": "Snow"}]) == (
        "rows[0]: give type: they aren't filled in for you.")
    assert "'crowd'" in nothing_changes(box, "add_rows", table="load_cases",
                                        rows=[{"name": "crowd", "type": "live"}])
    assert nothing_changes(box, "delete_rows", table="load_cases", keys=["Rain"]) == (
        "There is no load case called 'Rain': the project has Dead, Crowd and Wind on the side.")
    assert "name or number" in nothing_changes(box, "delete_rows", table="load_cases", keys=[" "])


def test_loads_are_in_the_load_case_a_tool_names(box):
    cantilever(box)
    assert ok(box, "list_rows", table="node_loads")["headings"][0] == "Node"
    one_step(box, "add_rows", table="load_cases", rows=[{"name": "Wind", "type": "wind"}])

    assert nothing_changes(box, "add_rows", table="node_loads", rows=[{"node": 2, "fy": 1}]) == (
        "rows[0]: Say which load case: the project has Load case 1 and Wind.")
    one_step(box, "add_rows", table="node_loads", load_case="wind", rows=[
        {"node": 2, "fy": 1}, {"node": 1, "fy": 2}, {"case": "Load case 1", "node": 1, "fz": -3}])
    listed = ok(box, "list_rows", table="node_loads")
    assert listed["headings"][:2] == ["Case", "Node"]
    assert [row[:2] for row in listed["rows"]] == [
        ["Load case 1", "2"], ["Load case 1", "1"], ["Wind", "2"], ["Wind", "1"]]
    assert listed["keys"] == [2, 1, 2, 1]
    assert ok(box, "list_rows", table="node_loads", load_case=2)["keys"] == [2, 1]
    assert ok(box, "list_rows", table="node_loads", keys=[1])["total"] == 2

    assert "Say which load case" in nothing_changes(
        box, "update_rows", table="node_loads", changes=[{"key": 2, "values": {"fy": 5}}])
    changed = one_step(box, "update_rows", table="node_loads", changes=[
        {"key": 2, "load_case": "Wind", "values": {"fy": 5}},
        {"key": 1, "load_case": "Load case 1", "values": {"fz": -4}}])
    assert changed["keys"] == {"Wind": [2], "Load case 1": [1]}
    one_step(box, "delete_rows", table="node_loads", load_case="Wind", keys=[1])
    moved = one_step(box, "update_rows", table="node_loads", load_case="Load case 1",
                     changes=[{"key": 1, "values": {"case": "Wind"}}])
    assert moved["keys"] == {"Wind": [1]}
    assert "load_case is for" in nothing_changes(box, "delete_rows", table="nodes",
                                                 load_case="Wind", keys=[1])


def test_a_combination_takes_its_factors_by_load_case(footbridge):
    box = footbridge
    added = one_step(box, "add_rows", table="combinations", rows=[
        {"name": "Mine", "purpose": "service", "factors": {"self-weight": 1, "3": "0.5"}}])
    assert added["keys"] == ["Mine"]
    listed = ok(box, "list_rows", table="combinations", keys=["mine", "ULS-1"])
    assert listed["headings"] == ["Name", "For", "Self-weight (G)", "Crowd 5 kN/m² (Q)",
                                  "Wind (W)", "From"]
    assert listed["keys"] == ["Mine", "ULS-1"]
    assert listed["rows"] == [["Mine", "Service (SLS)", "1", "0", "0.5", "Typed"],
                              ["ULS-1", "Strength (ULS)", "1.35", "1.5", "0.9",
                               "6.10 · Crowd leads"]]
    one_step(box, "update_rows", table="combinations", changes=[
        {"key": "Mine", "values": {"factors": {"Wind": 0, "Crowd 5 kN/m²": 0.3}}}])
    assert ok(box, "list_rows", table="combinations", keys=["Mine"])["rows"][0][2:5] == [
        "1", "0.3", "0"]
    assert "There is no load case called 'Snow'" in nothing_changes(
        box, "add_rows", table="combinations",
        rows=[{"name": "A", "purpose": "strength", "factors": {"Snow": 1}}])
    assert nothing_changes(box, "add_rows", table="combinations", rows=[
        {"name": "A", "purpose": "strength", "factors": {}, "Wind": 1}]) == (
        "rows[0]: combinations has no column 'Wind' here. Its columns are name, purpose, "
        "factors.")


def test_the_tables_of_load_cases_and_combinations_are_described(footbridge):
    cases = ok(footbridge, "describe_table", table="load_cases")
    columns = {c["column"]: c for c in cases["columns"]}
    assert cases["key"] == "name" and columns["loads"]["worked_out"]
    assert columns["type"]["required"] and "roof_live" in columns["type"]["choices"]
    assert "C: where people gather" in columns["category"]["choices"]["live"]
    combinations = ok(footbridge, "describe_table", table="combinations")["columns"]
    assert [c["column"] for c in combinations] == ["name", "purpose", "factors", "origin"]
    assert combinations[2]["load_cases"] == ["Self-weight", "Crowd 5 kN/m²", "Wind"]
    loads = ok(footbridge, "describe_table", table="member_loads")["columns"]
    assert loads[0]["column"] == "case" and loads[0]["required"]


def test_what_goes_with_a_load_case(footbridge):
    box = footbridge
    one_step(box, "add_rows", table="combinations", rows=[
        {"name": "Mine", "purpose": "service", "factors": {"Self-weight": 1, "Wind": 1}}])
    before = box.session.revision
    would = ok(box, "delete_rows", table="load_cases", keys=["Wind"], dry_run=True)
    assert len(would["would_delete"]["member_loads"]["Wind"]) == 23
    assert would["would_delete"]["combinations"] == [
        "ULS-1", "ULS-2", "ULS-4", "ULS-6", "ULS-7", "ULS-9", "SLS-1", "SLS-2", "SLS-4"]
    assert would["would_change"] == {"combinations": ["Mine"]}
    assert box.session.revision == before
    gone = one_step(box, "delete_rows", table="load_cases", keys=["Wind"])
    assert (gone["deleted"], gone["changed"]) == (would["would_delete"], would["would_change"])
    assert box.session.undo_label == "Delete load case Wind"


def test_combinations_are_generated_in_one_step_and_the_typed_ones_stay(box):
    one_step(box, "update_rows", table="load_cases",
             changes=[{"key": 1, "values": {"name": "Dead", "type": "dead"}}])
    one_step(box, "add_rows", table="load_cases", rows=[
        {"name": "Crowd", "type": "live", "category": "C"}, {"name": "Rest", "type": "other"}])
    one_step(box, "add_rows", table="combinations",
             rows=[{"name": "ULS-1", "purpose": "strength", "factors": {"Rest": 1}}])
    before = box.session.revision
    shown = ok(box, "generate_combinations", code="en-6.10", dry_run=True)
    assert box.session.revision == before
    made = one_step(box, "generate_combinations", code="en-6.10")
    assert made["changed"] and made["combinations"] == shown["combinations"]
    assert made["combinations"][0] == {"name": "ULS-2", "purpose": "strength",
                                       "sum": "1.35 G + 1.5 Q", "reason": "6.10 · Crowd leads"}
    assert made["letters"]["Dead"] == "G" and made["count"] == len(made["combinations"]) == 6
    assert made["left_out"] == {"Rest": "Choose its type, which says what factors it takes."}
    assert ok(box, "describe_project")["combinations"] == {
        "strength": 5, "service": 2, "code": "EN 1990, 6.10"}
    steps = box.session.undo_steps
    assert not ok(box, "generate_combinations", code="en-6.10")["changed"]
    assert box.session.undo_steps == steps

    american = one_step(box, "generate_combinations", code="lrfd-22", service=False)
    assert american["letters"]["Dead"] == "D"
    assert [c["sum"] for c in american["combinations"]] == ["1.4 D", "1.2 D + 1.6 L"]
    names = [c.name for c in box.session.project.combinations.values()]
    assert names == ["ULS-1", "LRFD-1", "LRFD-2"]


def test_dead_load_cases_take_the_same_factor_only_if_asked(box):
    one_step(box, "update_rows", table="load_cases",
             changes=[{"key": 1, "values": {"type": "dead"}}])
    one_step(box, "add_rows", table="load_cases", rows=[{"name": "Finishes", "type": "dead"}])

    def sums(**options):
        made = ok(box, "generate_combinations", code="en-6.10", service=False, dry_run=True,
                  **options)
        return [c["sum"] for c in made["combinations"]]

    assert sums() == ["1.35 G1 + 1.35 G2", "1.35 G1 + 1 G2", "1 G1 + 1.35 G2", "1 G1 + 1 G2"]
    assert sums(dead_together=True) == ["1.35 G1 + 1.35 G2", "1 G1 + 1 G2"]
    assert nothing_changes(box, "generate_combinations", code="lrfd-22", dead_together=True) == (
        "dead_together is an option of EN 1990 alone.")


def test_combinations_that_cant_be_generated_say_why(box, footbridge):
    assert nothing_changes(box, "generate_combinations", code="en-6.10") == (
        "That gives no combinations. Load case 1: Choose its type, which says what factors it "
        "takes.")
    assert nothing_changes(footbridge, "generate_combinations", code="asd-22",
                           half_live=True) == "half_live is an option of LRFD alone."
    one_step(footbridge, "add_study", kind="static", loads={"apply": "combination",
                                                            "of": "ULS-10"})
    for dry_run in (True, False):
        assert "'ULS-10' runs a combination that would be gone" in nothing_changes(
            footbridge, "generate_combinations", code="lrfd-22", dry_run=dry_run)


def test_a_thousand_combinations_are_counted_and_the_first_listed(box):
    one_step(box, "add_rows", table="load_cases", rows=[
        *({"name": f"Crowd {k}", "type": "live"} for k in range(4)),
        *({"name": f"Wind {k}", "type": "wind"} for k in range(8))])
    made = one_step(box, "generate_combinations", code="en-6.10")
    assert made["count"] == len(box.session.project.combinations) > 300
    assert made["more"] == made["count"] - len(made["combinations"]) > 0


def test_a_study_applies_the_loads_a_tool_names(footbridge):
    box = footbridge
    added = one_step(box, "add_study", kind="static", loads={"apply": "envelope",
                                                             "of": "strength"})
    assert (added["name"], added["loads"]) == ("Strength envelope",
                                               {"apply": "envelope", "of": "strength"})
    assert one_step(box, "add_study", kind="buckling")["loads"] == {"apply": "all"}
    changed = one_step(box, "change_study", study=added["study"],
                       loads={"apply": "combination", "of": 3})
    assert changed["changed"] and changed["loads"] == {"apply": "combination", "of": "ULS-3"}
    assert changed["name"] == "ULS-3"  # it was named by its loads
    kept = one_step(box, "change_study", study=added["study"], name="ULS-3", loads={
        "apply": "case", "of": "Wind"})
    assert kept["name"] == "ULS-3" and kept["loads"] == {"apply": "case", "of": "Wind"}
    ok(box, "undo")
    assert not ok(box, "change_study", study=added["study"],
                  loads={"apply": "combination", "of": "uls-3"})["changed"]
    for loads, words in [({"apply": "case"}, "Say which load case: the project has Self-weight"),
                         ({"apply": "case", "of": "Snow"}, "no load case called 'Snow'"),
                         ({"apply": "envelope", "of": "ULS"}, "strength, service, every"),
                         ({"apply": "all", "of": "Wind"}, "leave of out")]:
        assert words in nothing_changes(box, "change_study", study=1, loads=loads)
    assert "A modal study applies no loads" in nothing_changes(
        box, "change_study", study=2, loads={"apply": "all"})
    listed = {s["study"]: s.get("loads") for s in ok(box, "describe_project")["studies"]}
    assert listed == {1: {"apply": "all"}, 2: None, 3: {"apply": "all"},
                      4: {"apply": "combination", "of": "ULS-3"}, 5: {"apply": "all"}}


def test_changing_a_studys_loads_puts_its_results_out_of_date(box):
    cantilever(box)
    ok(box, "run_studies")
    one_step(box, "change_study", study=1, loads={"apply": "case", "of": "Load case 1"})
    states = {s["study"]: s["results"] for s in ok(box, "describe_project")["studies"]}
    assert states == {1: "out of date", 2: "current", 3: "current"}


def test_the_results_of_an_envelope_and_of_one_of_its_combinations(tmp_path):
    box = Toolbox(ProjectSession(small("portal_frame")), workdir=tmp_path)
    sid = one_step(box, "add_study", kind="static",
                   loads={"apply": "envelope", "of": "every"})["study"]
    alone = one_step(box, "add_study", kind="static",
                     loads={"apply": "combination", "of": "B"})["study"]
    assert all(s["state"] == "Finished"
               for s in ok(box, "run_studies", studies=[sid, alone])["studies"])
    largest = ok(box, "get_results", study=sid, table="Displacements", largest="ux", count=1)
    assert largest["headings"][:4] == ["Node", "Value", "ux (mm)", "ux from"]
    assert largest["rows"][0][3] in "ABCD"
    assert nothing_changes(box, "get_results", study=sid, table="Displacements",
                           largest="ux from") == (
        "'ux from' holds names, not numbers. The columns of numbers are ux (mm), uy (mm), "
        "uz (mm), rx (rad), ry (rad), rz (rad).")

    one = ok(box, "get_results", study=sid, combination="b", table="Reactions")
    assert one["combination"] == "B"
    for got, expected in zip(one["rows"], ok(box, "get_results", study=alone,
                                             table="Reactions")["rows"], strict=True):
        assert got == pytest.approx(expected)
    assert any("Loads: B, which is 1.35" in line for line in
               ok(box, "get_results", study=sid, combination="B")["summary"])
    assert nothing_changes(box, "get_results", study=sid, combination="Z") == (
        "The envelope has no combination 'Z'. It is of A, B, C, D, E.")
    assert "Only an envelope's results" in nothing_changes(box, "get_results", study=alone,
                                                           combination="B")


def test_own_weight_says_which_load_case_has_it(box):
    assert ok(box, "set_analysis_settings", self_weight=False)["self_weight_in"] == []
    one_step(box, "add_rows", table="load_cases", rows=[{"name": "Dead", "type": "dead"}])
    assert one_step(box, "set_analysis_settings", self_weight=True)["self_weight_in"] == ["Dead"]


def test_a_problem_names_the_load_case_the_combination_or_the_members_it_is_of(footbridge):
    one_step(footbridge, "update_rows", table="load_cases", changes=[
        {"key": "Wind", "values": {"self_weight": True}}])
    one_step(footbridge, "add_rows", table="combinations", rows=[
        {"name": "Nothing", "purpose": "service", "factors": {}}])
    about = [p["about"] for p in ok(footbridge, "check_project")["problems"]]
    assert about == [{"kind": "load_case", "key": "Wind"},
                     {"kind": "combination", "key": "Nothing"},
                     # its top chords, which nothing holds sideways
                     {"kind": "member", "keys": list(range(25, 47))}]

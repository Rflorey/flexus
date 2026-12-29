"""The agent's import tools (flexus.app.agent.importing) and the planning behind them
(flexus.app.importing). The drawings' tests skip without ezdxf."""

import os

import pytest
from made_files import write_frame_dxf, write_xlsx

from flexus.app import templates
from flexus.app.agent import Toolbox
from flexus.app.importing import column_letter, unit_label
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import MaterialDef


@pytest.fixture(autouse=True)
def default_units():
    yield
    units.use(None)


@pytest.fixture
def box(tmp_path):
    return Toolbox(ProjectSession(templates.blank()), workdir=tmp_path)


SECTION = "Rect 100x200"
PARTS = {"section": SECTION, "material": "Steel"}


def ok(box, name, /, **arguments):
    result = box.call(name, arguments)
    assert "error" not in result, result["error"]
    return result


def refused(box, name, /, **arguments):
    before = box.session.revision, box.session.undo_steps
    result = box.call(name, arguments)
    assert list(result) == ["error"], result
    assert (box.session.revision, box.session.undo_steps) == before
    return result["error"]


def preview(box, name, /, **arguments):
    before = box.session.revision, box.session.undo_steps
    result = ok(box, name, **arguments)
    assert result["applied"] is False
    assert (box.session.revision, box.session.undo_steps) == before
    return result


def apply(box, name, /, **arguments):
    """Preview, then apply: it must add exactly one Undo step."""
    token = preview(box, name, **arguments)["preview"]
    before = box.session.undo_steps
    result = ok(box, name, **arguments, apply=True, preview=token)
    assert result["applied"] and box.session.undo_steps == before + 1
    assert box.session.undo_label == result["label"]
    return result


def write(tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")
    return name


def nodes(box):
    return box.session.project.nodes


def test_unit_labels_and_column_letters():
    assert unit_label("area", "mm2") == unit_label("area", "mm^2") == "mm²"
    assert unit_label("moment", "kNm") == unit_label("moment", "kN.m") == "kN·m"
    assert unit_label("inertia", "10^6 mm^4") == "×10⁶ mm⁴"
    assert unit_label("density", "kg/m3") == "kg/m³" and unit_label("modulus", "gpa") == "GPa"
    assert unit_label("rotation", "deg") == "°" and unit_label("length", "yd") is None
    assert [column_letter(i) for i in (0, 25, 26, 27)] == ["A", "Z", "AA", "AB"]


def test_headers_are_matched_with_their_units(box, tmp_path):
    write(tmp_path, "n.csv", "Frame nodes,\nNode, X (mm) ,y,Z (M),Remark\n5,6000,1,2,end\n")
    part = preview(box, "import_tables", path="n.csv", parts=[{"table": "nodes"}])["parts"][0]
    assert part["header_row"] == 2 and part["ignored"] == ["Remark"]
    assert part["columns"] == [{"file": "Node", "column": "id"},
                               {"file": "X (mm)", "column": "x", "unit": "mm"},
                               {"file": "y", "column": "y", "unit": "m"},
                               {"file": "Z (M)", "column": "z", "unit": "m"}]
    assert part["add"] == 1 and part["rows"] == [["5", "6", "1", "2"]]
    assert part["headings"] == ["Node", "X (m)", "Y (m)", "Z (m)"]
    apply(box, "import_tables", path="n.csv", parts=[{"table": "nodes"}])
    assert nodes(box) == {5: (6.0, 1.0, 2.0)}
    assert box.session.undo_label == "Import a node from n.csv"


def test_columns_by_header_and_letter_fill_and_units(box, tmp_path):
    write(tmp_path, "n.csv", "Joint,East,Up,Skip me\n1,0,0,a\n2,10,0,b\n")
    part = {"table": "nodes", "columns": {"Joint": "id", "East": "X", "C": "z", "D": None},
            "fill": {"y": 2}}
    apply(box, "import_tables", path="n.csv", parts=[part], units={"length": "ft"})
    assert nodes(box)[2] == pytest.approx((3.048, 2.0, 0.0))
    write(tmp_path, "m.csv", "Member,Start node,End node\n1,1,2\n")
    assert "they aren't filled in" in refused(box, "import_tables", path="m.csv",
                                              parts=[{"table": "members"}], apply=True,
                                              preview=preview(
                                                  box, "import_tables", path="m.csv",
                                                  parts=[{"table": "members"}])["preview"])
    apply(box, "import_tables", path="m.csv", parts=[{"table": "members", "fill": PARTS}])
    assert box.session.project.members[1].section == SECTION


def test_a_file_with_no_header_is_read_by_letter(box, tmp_path):
    write(tmp_path, "n.csv", "1,0,0\n2,4,0\n")
    part = {"table": "nodes", "columns": {"A": "id", "B": "x", "C": "z"}}
    apply(box, "import_tables", path="n.csv", parts=[part])
    assert len(nodes(box)) == 2


@pytest.mark.parametrize("part, said", [
    ({"table": "nodes", "columns": {"Nope": "x"}}, "no column 'Nope'"),
    ({"table": "nodes", "columns": {"A": "colour"}}, "no column 'colour'"),
    ({"table": "nodes", "columns": {"A": "x", "B": "x"}}, "both give the column x"),
    ({"table": "nodes", "fill": {"colour": 1}}, "fill: nodes has no column"),
    ({"table": "nodes", "header_row": 9}, "past the sheet"),
    ({"table": "nodes", "rows": [3, 2]}, "[first, last]"),
    ({"table": "nodes", "sheet": "x"}, "no sheet"),
    ({"table": "materials"}, "No header"),
])
def test_an_import_that_cant_be_planned_says_why(box, tmp_path, part, said):
    write(tmp_path, "n.csv", "X,Z\n0,0\n")
    assert said in refused(box, "import_tables", path="n.csv", parts=[part])


def test_a_unit_in_a_header_that_flexus_doesnt_know(box, tmp_path):
    write(tmp_path, "n.csv", "X (yd),Z\n1,0\n")
    assert "doesn't know" in refused(box, "import_tables", path="n.csv",
                                     parts=[{"table": "nodes"}])
    apply(box, "import_tables", path="n.csv", parts=[{"table": "nodes"}],
          units={"length": "mm"})
    assert nodes(box)[1] == (0.001, 0.0, 0.0)
    assert "isn't a unit of length" in refused(
        box, "import_tables", path="n.csv", parts=[{"table": "nodes"}], units={"length": "yd"})


def test_existing_rows_are_refused_updated_or_skipped(box, tmp_path):
    ok(box, "add_rows", table="nodes", rows=[{"x": 1}])
    write(tmp_path, "n.csv", "Node,X\n1,5\n2,7\n")
    parts = [{"table": "nodes"}]
    found = preview(box, "import_tables", path="n.csv", parts=parts)["parts"][0]
    assert found["problems"] == [{"row": 2, "problem": 'Node 1 is in the project already. '
                                  'Pass existing "update" or "skip".'}]
    result = apply(box, "import_tables", path="n.csv", parts=parts, existing="skip")
    assert result["parts"][0]["skipped"] == 1 and nodes(box)[1] == (1.0, 0.0, 0.0)
    ok(box, "undo")
    result = apply(box, "import_tables", path="n.csv", parts=parts, existing="update")
    assert (result["parts"][0]["added"], result["parts"][0]["updated"]) == (1, 1)
    assert nodes(box) == {1: (5.0, 0.0, 0.0), 2: (7.0, 0.0, 0.0)}
    assert result["label"] == "Import 2 nodes from n.csv"
    again = preview(box, "import_tables", path="n.csv", parts=parts, existing="update")
    assert again["parts"][0]["unchanged"] == 2
    steps = box.session.undo_steps
    done = ok(box, "import_tables", path="n.csv", parts=parts, existing="update", apply=True,
              preview=again["preview"])
    assert not done["applied"] and box.session.undo_steps == steps


def test_problems_name_file_rows_and_nothing_is_imported(box, tmp_path):
    write(tmp_path, "n.csv", "Node,X,Z\n1,0,0\n2,abc,0\n\n3,0,0\n"
          + "".join(f"{i},q,0\n" for i in range(4, 30)))
    parts = [{"table": "nodes"}]
    found = preview(box, "import_tables", path="n.csv", parts=parts)
    part = found["parts"][0]
    assert part["add"] == 1 and part["problem_count"] == 28 and len(part["problems"]) == 20
    assert part["problems"][0] == {"row": 3, "problem": "X must be a number, not 'abc'."}
    assert part["problems"][1]["row"] == 5  # where node 1 is already
    message = refused(box, "import_tables", path="n.csv", parts=parts, apply=True,
                      preview=found["preview"])
    assert message.startswith("Nothing was imported. row 3: X must be")
    apply(box, "import_tables", path="n.csv", parts=[{"table": "nodes", "rows": [2, 2]}])


def test_parts_are_imported_in_dependency_order_as_one_undo_step(box, tmp_path):
    pytest.importorskip("openpyxl")
    write_xlsx(tmp_path / "frame.xlsx", {
        "Loads": [["Node", "Fz"], [2, -10]],
        "Members": [["Member", "Start", "End", "Section", "Material"],
                    [1, 1, 2, "Box", "Timber"]],
        "Supports": [["Node", "ux", "uy", "uz", "rx", "ry", "rz"],
                     [1, True, True, True, True, True, True]],
        "Nodes": [["Node", "X (mm)"], [1, 0], [2, 3000]],
        "Sections": [["Name", "Shape", "b (mm)", "h (mm)"], ["Box", "rectangle", 100, 200]],
        "Materials": [["Name", "E (MPa)", "Poisson ν", "Density"], ["Timber", 11000, 0.3, 500]]})
    parts = [{"table": table, "sheet": sheet} for table, sheet in
             [("node_loads", "Loads"), ("members", "Members"), ("supports", "Supports"),
              ("nodes", "Nodes"), ("sections", "Sections"), ("materials", "Materials")]]
    result = apply(box, "import_tables", path="frame.xlsx", parts=parts)
    assert [p["table"] for p in result["parts"]] == [
        "materials", "sections", "nodes", "members", "supports", "node_loads"]
    assert result["label"] == "Import 6 tables from frame.xlsx"
    project = box.session.project
    assert project.materials["Timber"].E == pytest.approx(11e9)
    assert project.sections["Box"].params == pytest.approx({"b": 0.1, "h": 0.2})
    assert project.node_loads[2].fz == -10e3 and project.member_length(1) == 3.0
    ok(box, "undo")
    project = box.session.project
    assert not project.nodes and "Box" not in project.sections


def imported(box, tmp_path, text, **part):
    """The materials of the CSV file ``text`` once it is imported."""
    write(tmp_path, "m.csv", text)
    apply(box, "import_tables", path="m.csv", parts=[{"table": "materials", **part}])
    return box.session.project.materials


def test_a_steel_grade_fills_in_the_rest_of_a_material(box, tmp_path):
    materials = imported(box, tmp_path, "Name,Grade\nBeams,s275\nTubes,S355H\n")
    assert materials["Beams"] == MaterialDef(210e9, 0.3, 7850.0, "S275")
    assert materials["Tubes"] == MaterialDef(210e9, 0.3, 7850.0, "S355H")


def test_strengths_beside_a_grade_are_typed_only_if_they_are_not_its_own(box, tmp_path):
    """Its own go down as the parts get thicker, which one typed for all of them wouldn't."""
    materials = imported(box, tmp_path, "Name,Grade,E,Density,fy,fu\n"
                                        "Frame,S355,210,7850,355,490\n"
                                        "Thick plate,S355,210,7850,335,470\n"
                                        "Old,S355,210,7850,355,510\n")
    assert [m.strengths for name, m in materials.items() if name != "Steel"] == [
        (), ((None, 335e6, 470e6),), ((None, 355e6, 510e6),)]
    # The same row again takes back what was typed.
    ok(box, "update_rows", table="materials", changes=[{"key": "Old", "values": {
        "grade": "S355", "fy": 355, "fu": 490}}])
    assert box.session.project.materials["Old"].strengths == ()


def test_strengths_without_a_grade_and_in_ksi(box, tmp_path):
    materials = imported(box, tmp_path, "Name,E (ksi),Density,Fy (ksi),Fu (ksi)\n"
                                        "Plate,29000,7850,50,65\n")
    ((thickness, fy, fu),) = materials["Plate"].strengths
    assert thickness is None and (fy, fu) == pytest.approx((344.738e6, 448.159e6), rel=1e-5)


def test_a_grade_that_flexus_doesnt_know_is_refused_unless_its_column_is_left_out(box, tmp_path):
    text = "Name,Grade,E,Density\nColumns,C30/37,33,2500\n"
    write(tmp_path, "m.csv", text)
    found = preview(box, "import_tables", path="m.csv", parts=[{"table": "materials"}])
    ((problem),) = found["parts"][0]["problems"]
    assert problem["problem"].startswith("There is no steel grade called 'C30/37' here.")
    materials = imported(box, tmp_path, text, columns={"Name": "name", "Grade": None, "E": "E",
                                                       "Density": "rho"})
    assert (materials["Columns"].E, materials["Columns"].grade) == (33e9, "")


def test_loads_go_in_the_load_case_that_the_file_or_the_call_names(box, tmp_path):
    ok(box, "add_rows", table="nodes", rows=[{"x": 0}, {"x": 1}])
    asked = {"path": "l.csv", "parts": [{"table": "node_loads"}]}
    write(tmp_path, "l.csv", "Case,Node,Fz\nLoad case 1,1,-5\nWind,1,-2\n")
    problems = preview(box, "import_tables", **asked)["parts"][0]["problems"]
    assert problems == [{"row": 3, "problem": "There is no load case called 'Wind': the project "
                                              "has Load case 1."}]
    ok(box, "add_rows", table="load_cases", rows=[{"name": "Wind", "type": "wind"}])
    write(tmp_path, "l.csv", "Load case,Node,Fz\nLoad case 1,1,-5\nwind,1,-2\n2,2,-3\n")
    result = apply(box, "import_tables", **asked)["parts"][0]
    assert result["keys"] == {"Load case 1": [1], "Wind": [1, 2]}  # 2: its number
    again = preview(box, "import_tables", **asked)["parts"][0]["problems"][1]["problem"]
    assert again.startswith("Point load at node 1 in Wind is in the project already.")

    write(tmp_path, "l.csv", "Node,Fz\n2,-7\n")
    problems = preview(box, "import_tables", **asked)["parts"][0]["problems"]
    assert "Say which load case" in problems[0]["problem"]
    apply(box, "import_tables", path="l.csv",
          parts=[{"table": "node_loads", "load_case": "Load case 1"}])
    assert box.session.project.load_cases[1].node_loads[2].fz == -7e3
    assert "no load case called 'Snow'" in refused(
        box, "import_tables", path="l.csv", parts=[{"table": "node_loads", "load_case": "Snow"}])


def test_applying_needs_a_preview_of_the_same_file_and_project(box, tmp_path):
    write(tmp_path, "n.csv", "Node,X\n1,5\n")
    asked = {"path": "n.csv", "parts": [{"table": "nodes"}]}
    assert "Preview the import first" in refused(box, "import_tables", **asked, apply=True)
    assert "Preview the import first" in refused(box, "import_tables", **asked, apply=True,
                                                 preview="0123456789abcdef")
    token = preview(box, "import_tables", **asked)["preview"]
    assert "changed since the preview" in refused(
        box, "import_tables", **asked, existing="skip", apply=True, preview=token)
    ok(box, "add_rows", table="nodes", rows=[{"x": 100}])
    assert "changed since the preview" in refused(box, "import_tables", **asked, apply=True,
                                                  preview=token)
    token = preview(box, "import_tables", **asked, existing="skip")["preview"]
    write(tmp_path, "n.csv", "Node,X\n1,6\n2,7\n")
    assert "changed since the preview" in refused(
        box, "import_tables", **asked, existing="skip", apply=True, preview=token)
    token = preview(box, "import_tables", **asked, existing="skip")["preview"]
    os.utime(tmp_path / "n.csv", (1, 1))
    assert "changed since the preview" in refused(
        box, "import_tables", **asked, existing="skip", apply=True, preview=token)


def test_a_busy_window_waits(tmp_path):
    session = ProjectSession(templates.blank())
    busy = []
    box = Toolbox(session, workdir=tmp_path, busy=lambda: "Wait." if busy else "")
    write(tmp_path, "n.csv", "X\n5\n")
    asked = {"path": "n.csv", "parts": [{"table": "nodes"}]}
    token = preview(box, "import_tables", **asked)["preview"]
    busy.append(True)
    assert refused(box, "import_tables", **asked, apply=True, preview=token) == "Wait."


LAYERS = {"COLS": PARTS, "BEAM": {**PARTS, "releases": "both"}}


def test_a_drawing_s_layers_become_members(box, tmp_path):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "f.dxf")
    found = preview(box, "import_dxf", path="f.dxf", layers=LAYERS, plane="xz")
    assert found["drawing_unit"] == "mm" and found["nodes"] == {"new": 5, "reused": 0}
    assert found["members"] == {"total": 4, "by_layer": {"COLS": 2, "BEAM": 2}}
    assert found["extents"] == {"min": [0, 0, 0], "max": [6, 0, 4]}
    assert len(found["rows"]) == 4 and found["problem_count"] == 0
    result = apply(box, "import_dxf", path="f.dxf", layers=LAYERS, plane="xz")
    assert result["label"] == "Import 4 members from f.dxf"
    assert sorted(nodes(box).values()) == [(0, 0, 0), (0, 0, 4), (3, 0, 4), (6, 0, 0),
                                           (6, 0, 4)]
    assert [m.releases for m in box.session.project.members.values()] == [
        "none", "none", "both", "both"]
    ok(box, "undo")
    assert not nodes(box) and not box.session.project.members


def test_only_the_layers_chosen_and_where_they_go(box, tmp_path):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "f.dxf")
    apply(box, "import_dxf", path="f.dxf", layers={"COLS": PARTS}, plane="yz", at=[1, 2, 3])
    assert sorted(nodes(box).values()) == [(1, 2, 3), (1, 2, 7), (1, 8, 3), (1, 8, 7)]


def test_ends_within_the_tolerance_share_nodes(box, tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 6
    space = drawing.modelspace()
    space.add_line((0, 0), (1, 0))
    space.add_line((1.0005, 0), (2, 0))  # half a millimetre from the first's end
    space.add_line((2.02, 0), (3, 0))  # 20 mm from the second's
    space.add_line((1, 0), (0, 0))  # the first again
    space.add_line((3, 0), (3.0001, 0))  # too short
    space.add_circle((0, 0), 1)
    space.add_lwpolyline([(0, 0, 1), (0, 5, 0)], format="xyb")
    drawing.saveas(tmp_path / "t.dxf")
    ok(box, "add_rows", table="nodes", rows=[{"x": 3.0003}])
    asked = {"path": "t.dxf", "layers": {"0": PARTS}}
    found = preview(box, "import_dxf", **asked)
    assert found["nodes"] == {"new": 4, "reused": 1}
    assert found["skipped"] == {"a second member between the same two nodes": 1,
                                "a line no longer than the tolerance": 1, "CIRCLE entities": 1,
                                "arc in a polyline": 1}
    assert preview(box, "import_dxf", **asked, tolerance=0.05)["nodes"]["new"] == 3
    alone = preview(box, "import_dxf", **asked, existing_nodes=False)
    assert alone["nodes"] == {"new": 5, "reused": 0}
    apply(box, "import_dxf", **asked)
    assert len(box.session.project.members) == 3 and len(nodes(box)) == 5
    again = preview(box, "import_dxf", **asked)
    assert again["members"]["total"] == 0 and again["nodes"]["new"] == 0
    assert "no new members" in refused(box, "import_dxf", **asked, apply=True,
                                       preview=again["preview"])


def test_a_node_on_one_already_there_is_refused_without_existing_nodes(box, tmp_path):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "f.dxf")
    ok(box, "add_rows", table="nodes", rows=[{"x": 0}])
    asked = {"path": "f.dxf", "layers": {"COLS": PARTS}, "plane": "xz", "existing_nodes": False}
    found = preview(box, "import_dxf", **asked)
    assert found["problem_count"] == 1 and "already" in found["problems"][0]["problem"]
    assert "Nothing was imported" in refused(box, "import_dxf", **asked, apply=True,
                                             preview=found["preview"])


def test_a_drawing_with_no_unit_needs_one(box, tmp_path):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "u.dxf", units=0)
    asked = {"path": "u.dxf", "layers": {"COLS": PARTS}}
    assert "doesn't say its unit" in refused(box, "import_dxf", **asked)
    found = preview(box, "import_dxf", **asked, units="mm")
    assert found["extents"]["max"] == [6, 4, 0]
    write_frame_dxf(tmp_path / "y.dxf", units=10)
    assert "yards" in refused(box, "import_dxf", path="y.dxf", layers={"COLS": PARTS})
    write_frame_dxf(tmp_path / "m.dxf")
    assert "says it is in mm" in preview(box, "import_dxf", path="m.dxf",
                                         layers={"COLS": PARTS}, units="m")["unit_warning"]
    ok(box, "set_analysis_settings", planar=True)
    asked = {"path": "m.dxf", "layers": {"COLS": PARTS}}
    assert "planar" in preview(box, "import_dxf", **asked, plane="yz")["warning"]
    assert "warning" not in preview(box, "import_dxf", **asked, plane="xz")


@pytest.mark.parametrize("layers, said", [
    ({"NONE": PARTS}, "no layer 'NONE'"),
    ({"COLS": {"section": "X", "material": "Steel"}}, "no section called 'X'"),
    ({"COLS": {"section": SECTION, "material": "X"}}, "no material called 'X'"),
])
def test_a_drawing_s_layer_or_parts_that_arent_there(box, tmp_path, layers, said):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "f.dxf")
    assert said in refused(box, "import_dxf", path="f.dxf", layers=layers)

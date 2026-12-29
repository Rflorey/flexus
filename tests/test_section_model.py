"""The new section shapes in a project: their checks and size text, the catalogue size a
section keeps, the solver on their principal axes, the project file, the Sections table,
Properties and the agent's tools."""

import json
import math

import numpy as np
import pytest

from flexus.app import reports, tables, templates
from flexus.app.agent import Toolbox
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import (MaterialDef, MemberDef, NodeLoad, Project, ProjectError,
                                       SectionDef)
from flexus.core.sections import catalogues, outline, properties
from flexus.fea.mesh import build_section
from flexus.io import native_json
from old_files import as_version
from together import Together, build

SECTIONS = next(spec for spec in tables.SPECS if spec.name == "sections")
E = 210e9

ANGLE = {"h": 0.1, "b": 0.065, "t": 0.008, "r1": 0.01, "r2": 0.005}
SHAPES = {
    "I": SectionDef("i", {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015}),
    "U": SectionDef("channel", {"h": 0.2, "b": 0.075, "tw": 0.0085, "tf": 0.0115,
                                "r": 0.0115, "r2": 0.006, "slope": 8.0}),
    "T": SectionDef("tee", {"h": 0.15, "b": 0.15, "tw": 0.01, "tf": 0.015, "r": 0.015}),
    "L": SectionDef("angle", dict(ANGLE)),
    "Box": SectionDef("box", {"h": 0.2, "b": 0.1, "t": 0.008}),
    "Poly": SectionDef("outline", {"rings": [[[0, 0], [0.12, 0], [0.12, 0.02], [0.02, 0.02],
                                              [0.02, 0.08], [0, 0.08]]]}),
}


def cantilever(section, length=2.0):
    project = Project()
    project.add_material("Steel", MaterialDef(E=E, nu=0.3, rho=0.0))
    project.add_section("S", section)
    project.add_node(1, (0.0, 0.0, 0.0))
    project.add_node(2, (length, 0.0, 0.0))
    project.add_member(1, MemberDef(1, 2, "S", "Steel", roll=20.0))
    project.add_support(1, ("ux", "uy", "uz", "rx", "ry", "rz"))
    project.settings.elements_per_member = 2
    return project


def tip(project, force):
    project.node_loads.clear()
    project.add_node_load(2, NodeLoad(*force))
    results = reports.analyze(project, modal=False, buckling=False)
    return np.asarray(results.static.displacements[2][:3])


# ---- the section in a project ------------------------------------------------------------

def test_a_project_checks_the_new_shapes_in_its_own_words():
    project = Project()
    with pytest.raises(ProjectError, match="^The flange thickness tf must be less than half"):
        project.add_section("Bad", SectionDef("i", {"h": 0.1, "b": 0.1, "tw": 0.005,
                                                    "tf": 0.06}))
    with pytest.raises(ProjectError, match="crosses its outer boundary"):
        project.add_section("Bad", SectionDef("outline", {"rings": [
            [[0, 0], [1, 0], [1, 1], [0, 1]], [[0.5, 0.5], [2, 0.5], [2, 0.7]]]}))
    for name, section in SHAPES.items():
        project.add_section(name, section)
    assert project.sections["Poly"].params["rings"][0][1] == (0.12, 0.0)


def test_a_sections_size_in_words():
    units.use(None)
    texts = {name: s.size_text() for name, s in SHAPES.items()}
    for s in SHAPES.values():
        s.check()
    assert {name: s.size_text() for name, s in SHAPES.items()} == {
        "I": "I 300 × 150 × 7.1 × 10.7 mm", "U": "U 200 × 75 × 8.5 × 11.5 mm",
        "T": "T 150 × 150 × 10 × 15 mm", "L": "L 100 × 65 × 8 mm", "Box": "Box 200 × 100 × 8 mm",
        "Poly": "custom outline (6 corners)"}
    assert texts["I"] == "I 300 × 150 × 7.1 × 10.7 mm"
    welded = SectionDef("i", {"h": 0.5, "b": 0.2, "tw": 0.01, "tf": 0.02, "b2": 0.3})
    welded.check()
    assert welded.size_text() == "I 500 × 200 × 10 × 20 mm, bottom flange 300 × 20 mm"
    assert catalogues.lookup("W14x22").size_text() == "W14x22"
    units.use("US · kip, in")
    assert SHAPES["I"].size_text().endswith(" in")
    units.use(None)


def test_a_section_keeps_its_catalogue_size_until_a_dimension_changes():
    section = catalogues.lookup("IPE 300")
    section.check()
    assert section.size == "IPE 300"
    section.params["tf"] = 0.011
    section.check()
    assert section.size is None and section.size_text() == "I 300 × 150 × 7.1 × 11 mm"
    renamed = SectionDef("i", dict(catalogues.lookup("HEB 200").params), size="heb200")
    renamed.check()
    assert renamed.size == "HEB 200"  # as the standard writes it
    wrong = SectionDef("pipe", {"d": 0.2, "t": 0.01}, size="IPE 300")
    wrong.check()
    assert wrong.size is None


def test_every_new_shape_has_shear_areas_and_only_an_angle_turns():
    for name, section in SHAPES.items():
        section.check()
        assert section.has_shear_areas
        assert (section.principal_angle != 0) == (name in ("L", "Poly"))
    assert SectionDef("rectangle", {"b": 0.3, "h": 0.1}).principal_angle == 0.0


# ---- the solver -------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(SHAPES))
def test_a_cantilever_deflects_as_pl3_over_3ei_about_each_principal_axis(name):
    section = SHAPES[name]
    project = cantilever(SectionDef(section.shape, dict(section.params)))
    p = properties(project.sections["S"])
    axes = project.member_axes(1)  # the analysis's: y and z along u and v
    load = 1e3
    for direction, inertia in ((axes[2], p.Iu), (axes[1], p.Iv)):
        moved = tip(project, tuple(load * direction) + (0.0, 0.0, 0.0))
        expected = load * 2.0 ** 3 / (3 * E * inertia)
        assert moved @ direction == pytest.approx(expected, rel=1e-6)
        assert np.linalg.norm(moved - (moved @ direction) * direction) < 1e-9 * expected
    built = build_section(project.sections["S"])
    assert (built.Iy, built.Iz, built.J, built.A) == (p.Iu, p.Iv, p.It, p.A)


def test_an_angle_loaded_along_its_leg_moves_out_of_the_loads_plane():
    """The principal-axes solution: a load along the section's z splits into its parts along
    v and u, which bend about u and v, so the tip moves partly sideways."""
    project = cantilever(SectionDef("angle", dict(ANGLE)))
    p = properties(project.sections["S"])
    own = project.section_axes(1)       # the section's y and z
    principal = project.member_axes(1)  # u and v
    load = 1e3 * own[2]
    moved = tip(project, tuple(load) + (0.0, 0.0, 0.0))
    scale = 2.0 ** 3 / (3 * E)
    expected = scale * ((load @ principal[2]) / p.Iu * principal[2]
                        + (load @ principal[1]) / p.Iv * principal[1])
    assert moved == pytest.approx(expected, rel=1e-6)
    sideways = moved @ own[1]
    assert abs(sideways) > 0.2 * abs(moved @ own[2])  # well out of the x-z plane of the load
    # the section's own y is turned from u by the principal angle
    assert math.degrees(math.atan2(own[1] @ principal[2], own[1] @ principal[1])) == \
        pytest.approx(-p.alpha)


def test_a_rectangle_keeps_its_roll_and_results():
    """roll means what it always did for the shapes there were: no principal angle."""
    project = cantilever(SectionDef("rectangle", {"b": 0.3, "h": 0.1}))
    assert np.allclose(project.member_axes(1), project.section_axes(1))


# ---- the file ------------------------------------------------------------------------------------

def test_the_new_shapes_their_sizes_and_an_outline_round_trip_through_the_file(tmp_path):
    project = templates.blank()
    for name, section in SHAPES.items():
        project.add_section(name, SectionDef(section.shape, dict(section.params)))
    project.add_section("IPE 300", catalogues.lookup("IPE 300"))
    path = tmp_path / "shapes.json"
    native_json.save(project, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == native_json.FILE_VERSION
    saved = {item["name"]: item for item in data["sections"]}
    assert saved["IPE 300"]["size"] == "IPE 300" and "size" not in saved["I"]
    assert saved["Poly"]["rings"][0][1] == [0.12, 0.0]
    again = native_json.load(path)
    assert native_json.to_dict(again) == native_json.to_dict(project)
    assert again.sections["IPE 300"].size == "IPE 300"
    assert properties(again.sections["Poly"]).A == pytest.approx(properties(
        project.sections["Poly"]).A)


def test_a_version_3_file_opens_as_it_did():
    project = native_json.from_dict(as_version(native_json.to_dict(templates.cantilever()), 3))
    assert project.sections["Rect 100x200"] == SectionDef("rectangle", {"b": 0.1, "h": 0.2})


def test_old_custom_units_take_the_new_quantities_of_their_closest_system():
    old = {"length": "ft", "dim": "in", "area": "in²", "inertia": "in⁴", "disp": "in",
           "rotation": "rad", "force": "kip", "moment": "kip·ft", "line_load": "kip/ft",
           "stress": "psi", "modulus": "ksi", "density": "lb/ft³"}
    chosen = units.Units.from_json(old)
    assert (chosen.label("section_modulus"), chosen.label("warping"),
            chosen.label("mass_length")) == ("in³", "in⁶", "lb/ft")
    assert units.DEFAULT.label("warping") == "×10³ cm⁶"
    assert units.factor("section_modulus", "cm³") == 1e-6
    assert units.factor("mass_length", "lb/ft") == pytest.approx(1.48816394, rel=1e-8)


# ---- the Sections table and Properties -----------------------------------------------------

def test_the_sections_table_shows_the_new_shapes():
    project = templates.transmission_tower()
    row = SECTIONS.row(project, "L60x6")
    assert [SECTIONS.column(k).show(row[k]) for k in ("shape", "size")] == ["Angle",
                                                                            "L 60x60x6"]
    p = properties(project.sections["L60x6"])
    assert row["inertia_y"] == p.Iy  # about the section's own axes, as the tables list them
    project.add_section("Poly", SectionDef("outline", dict(SHAPES["Poly"].params)))
    rings = SECTIONS.params["outline"][0]
    assert rings.show(SECTIONS.row(project, "Poly")["rings"]) == "custom outline (6 corners)"
    assert SECTIONS.column("size").show(SECTIONS.row(project, "Poly")["size"]) == \
        "custom outline (6 corners)"


def test_a_catalogue_size_given_fills_in_the_shape_and_sizes():
    project = templates.blank()
    edit = tables.add_row(SECTIONS, project, {"name": "Beam", "size": "IPE 300"})
    edit.change(project)
    assert (project.sections["Beam"].shape, project.sections["Beam"].size) == ("i", "IPE 300")
    edit = tables.update_row(SECTIONS, project, "Beam", {"size": "hea 300"})
    edit.change(project)
    assert project.sections["Beam"].size == "HEA 300"
    assert project.sections["Beam"].params["h"] == pytest.approx(0.29)
    # a size typed over it: it is no longer HEA 300
    tables.update_row(SECTIONS, project, "Beam", {"tf": "15"}).change(project)
    assert project.sections["Beam"].size is None
    with pytest.raises(ValueError, match="no catalogue size called 'IPE 301'"):
        tables.add_row(SECTIONS, project, {"name": "X", "size": "IPE 301"})


def test_properties_name_an_angles_principal_axes():
    project = templates.transmission_tower()
    results = reports.analyze(project, modal=False, buckling=False)
    ticks = iter((10.0, 12.5))
    runner = Together(clock=lambda: next(ticks), wall=lambda: 100.0)
    runner.started()
    runner.finished(results)
    finished = runner.studies(project, results)
    doc = build(("section", "L60x6"), project, results, finished, "static")
    labels = [line.label for s in doc.sections for line in s.lines]
    assert {"Iy", "Iz", "Axis u"} <= set(labels)
    (block,) = next(s for s in doc.sections if s.key == "section").lines
    assert [row[0] for row in block.values] == ["A", "I_{u}", "I_{v}"]
    doc = build(("member", 1), project, results, finished, "static")
    names = {line.label.split(" ")[0] for s in doc.sections for line in s.lines}
    assert "Mu" in names or "Mv" in names
    assert not {"My", "Mz"} & names
    member_forces = next(t for t in reports.tables(results, project)
                         if t.title == "Member forces")
    assert "Vy is Vu" in member_forces.note


# ---- the agent's tools ------------------------------------------------------------------------

def test_the_agent_finds_sizes_and_adds_one_by_its_designation():
    box = Toolbox(ProjectSession(templates.blank()))
    found = box.call("find_sections", {"text": "IPE 3"})
    assert [s["designation"] for s in found["sizes"]] == ["IPE 300", "IPE 330", "IPE 360"]
    ipe = found["sizes"][0]
    assert ipe["dimensions"]["h"] == 300 and ipe["A"] == pytest.approx(5381.2, rel=1e-3)
    assert ipe["mass"] == pytest.approx(42.24, rel=1e-3) and found["units"]["mass"] == "kg/m"
    assert box.call("find_sections", {"text": "w14x22", "standard": "AISC"})["found"] == 1
    added = box.call("add_rows", {"table": "sections",
                                  "rows": [{"name": "IPE 300", "size": "IPE 300"}]})
    assert added["keys"] == ["IPE 300"]
    section = box.session.project.sections["IPE 300"]
    assert (section.shape, section.size) == ("i", "IPE 300")
    changed = box.call("update_rows", {"table": "sections", "changes": [
        {"key": "IPE 300", "values": {"size": "IPE 330"}}]})
    assert changed["changed"] == 1 and box.session.project.sections["IPE 300"].size == "IPE 330"
    refused = box.call("add_rows", {"table": "sections",
                                    "rows": [{"name": "X", "size": "IPE 301"}]})
    assert "no catalogue size called 'IPE 301'" in refused["error"]
    listed = box.call("list_rows", {"table": "sections", "keys": ["IPE 300"]})
    assert listed["rows"][0][:3] == ["IPE 300", "I or H", "IPE 330"]


def test_the_agent_draws_a_custom_outline_in_the_dimension_unit():
    box = Toolbox(ProjectSession(templates.blank()))
    rings = json.dumps([[[0, 0], [200, 0], [200, 100], [0, 100]],
                        [[50, 25], [50, 75], [150, 75], [150, 25]]])
    added = box.call("add_rows", {"table": "sections", "rows": [
        {"name": "Plate", "shape": "outline", "rings": rings}]})
    assert added["keys"] == ["Plate"], added
    section = box.session.project.sections["Plate"]
    assert section.params["rings"][0][2] == (0.2, 0.1)
    assert properties(section).A == pytest.approx(0.2 * 0.1 - 0.1 * 0.05)
    described = box.call("describe_table", {"table": "sections"})
    assert next(c for c in described["columns"] if c["column"] == "size")["required"] is False
    bad = box.call("add_rows", {"table": "sections", "rows": [
        {"name": "Bad", "shape": "outline", "rings": "[[1, 2]"}]})
    assert "must be JSON" in bad["error"]
    assert outline(section)[1].shape[1] == 2

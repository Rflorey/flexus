"""The project model (editing and checking), its file, and the display units."""

import json

import pytest

from flexus.core import units
from flexus.core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad,
                                       ProjectError, SectionDef, numbered, support_type)
from flexus.gui import templates
from flexus.io import native_json


def two_spans():
    """Nodes 1-2-3 along X, two members, a support, and a load of each kind."""
    p = templates.blank()
    for nid, xyz in ((1, (0, 0, 0)), (2, (3, 0, 0)), (3, (6, 0, 0))):
        p.add_node(nid, xyz)
    p.add_member(1, MemberDef(1, 2, "Rect 100x200", "Steel"))
    p.add_member(2, MemberDef(2, 3, "Rect 100x200", "Steel"))
    p.add_support(1, ("ux", "uy", "uz"))
    p.add_node_load(2, NodeLoad(fz=-1e3))
    p.add_member_load(2, MemberLoad(wz=-2e3))
    return p


def test_node_checks():
    p = templates.blank()
    assert p.add_node("1", (0, 0, 0)) == 1  # text typed into a form is accepted
    with pytest.raises(ProjectError, match="already exists"):
        p.add_node(1, (1, 0, 0))
    with pytest.raises(ProjectError, match="already at that position"):
        p.add_node(2, (0, 0, 0))
    with pytest.raises(ProjectError, match="whole number"):
        p.add_node(1.5, (1, 0, 0))
    with pytest.raises(ProjectError, match="1 or more"):
        p.add_node(0, (1, 0, 0))
    with pytest.raises(ProjectError, match="finite"):
        p.add_node(2, (float("nan"), 0, 0))
    with pytest.raises(ProjectError, match="X, Y and Z"):
        p.add_node(2, (1, 0))
    assert p.next_node_id() == 2


def test_renumbering_a_node_updates_everything_that_refers_to_it():
    p = two_spans()
    assert p.update_node(2, 7, (3, 0, 0)) == 7
    assert p.members[1].end == 7 and p.members[2].start == 7
    assert list(p.node_loads) == [7]
    assert list(p.nodes) == [1, 7, 3]  # order kept, so the table doesn't jump about


def test_deleting_a_node_deletes_what_hangs_off_it():
    p = two_spans()
    assert p.node_dependents(2) == ["members 1 and 2", "its load"]
    p.delete_node(2)
    assert list(p.nodes) == [1, 3]
    assert p.members == {} and p.member_loads == {} and p.node_loads == {}
    assert p.supports == {1: ("ux", "uy", "uz")}


def test_member_checks():
    p = two_spans()
    with pytest.raises(ProjectError, match="already joins"):
        p.add_member(3, MemberDef(2, 1, "Rect 100x200", "Steel"))
    with pytest.raises(ProjectError, match="two different nodes"):
        p.add_member(3, MemberDef(1, 1, "Rect 100x200", "Steel"))
    with pytest.raises(ProjectError, match="Node 9 doesn't exist"):
        p.add_member(3, MemberDef(1, 9, "Rect 100x200", "Steel"))
    with pytest.raises(ProjectError, match="no section called 'Nope'"):
        p.add_member(3, MemberDef(1, 3, "Nope", "Steel"))
    with pytest.raises(ProjectError, match="Choose a material"):
        p.add_member(3, MemberDef(1, 3, "Rect 100x200", ""))
    p.add_section("Typed", SectionDef("general", {"A": 1e-3, "Iy": 1e-6, "Iz": 1e-6, "J": 1e-6}))
    with pytest.raises(ProjectError, match="shear areas"):
        p.add_member(3, MemberDef(1, 3, "Typed", "Steel", shear=True))


def test_materials_and_sections_in_use_are_kept_and_renamed_safely():
    p = two_spans()
    with pytest.raises(ProjectError, match="Members 1 and 2 use 'Steel'"):
        p.delete_material("Steel")
    with pytest.raises(ProjectError, match="Members 1 and 2 use 'Rect 100x200'"):
        p.delete_section("Rect 100x200")
    p.update_material("Steel", "S355", MaterialDef(210e9, 0.3, 7850.0))
    p.update_section("Rect 100x200", "Tube", SectionDef("pipe", {"d": 0.2, "t": 0.01}))
    assert {m.material for m in p.members.values()} == {"S355"}
    assert {m.section for m in p.members.values()} == {"Tube"}


def test_property_checks():
    with pytest.raises(ProjectError, match="between -1 and 0.5"):
        MaterialDef(200e9, 0.5).check()
    with pytest.raises(ProjectError, match="greater than zero"):
        MaterialDef(0.0, 0.3).check()
    with pytest.raises(ProjectError, match="less than half"):
        SectionDef("pipe", {"d": 0.1, "t": 0.05}).check()
    with pytest.raises(ProjectError, match="Depth h is required"):
        SectionDef("rectangle", {"b": 0.1}).check()
    with pytest.raises(ProjectError, match="both cy and cz"):
        SectionDef("general", {"A": 1, "Iy": 1, "Iz": 1, "J": 1, "cy": 0.1}).check()
    with pytest.raises(ProjectError, match="Unknown section shape"):
        SectionDef("hexagon", {}).check()


def test_load_and_support_checks():
    p = two_spans()
    with pytest.raises(ProjectError, match="isn't zero"):
        p.add_node_load(3, NodeLoad())
    with pytest.raises(ProjectError, match="already has a load"):
        p.add_node_load(2, NodeLoad(fx=1.0))
    with pytest.raises(ProjectError, match="'global' or 'local'"):
        p.add_member_load(1, MemberLoad(wz=1.0, axes="sideways"))
    with pytest.raises(ProjectError, match="Tick at least one"):
        p.add_support(3, ())
    with pytest.raises(ProjectError, match="already has a support"):
        p.add_support(1, ("uz",))


def test_support_names():
    assert support_type(("ux", "uy", "uz", "rx", "ry", "rz")) == "Fixed"
    assert support_type(("ux", "uy", "uz")) == "Pinned"
    assert support_type(("uz",)) == "Roller"
    assert support_type(("rx",)) == "Custom"
    # In planar mode uy, rx and rz are held everywhere anyway.
    assert support_type(("ux", "uz"), planar=True) == "Pinned"
    assert support_type(("ux", "uz", "ry"), planar=True) == "Fixed"


def test_numbered():
    assert numbered("node", [3]) == "node 3"
    assert numbered("node", [3, 4, 7]) == "nodes 3, 4 and 7"


def test_units():
    assert units.to_si("force", units.to_display("force", 1234.5)) == pytest.approx(1234.5)
    assert units.to_display("inertia", 8356e-8) == pytest.approx(83.56)  # 8356 cm⁴
    assert units.fmt(12.34567) == "12.35"
    assert units.fmt(0.000123) == "1.230e-04"
    assert units.fmt(2.5e7) == "2.500e+07"
    assert units.fmt(-0.0) == "0"
    assert units.fmt(None) == units.fmt(float("inf")) == "—"
    assert units.parse("", "X", default=0.0) == 0.0
    with pytest.raises(ValueError, match="X must be a number"):
        units.parse("abc", "X")


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_examples_survive_saving_and_opening(tmp_path, name):
    project = templates.EXAMPLES[name]()
    path = tmp_path / "project.json"
    native_json.save(project, path)
    assert native_json.to_dict(native_json.load(path)) == native_json.to_dict(project)


def test_files_saved_by_frame3d_still_open_and_save_as_flexus(tmp_path):
    project = two_spans()
    old = {**native_json.to_dict(project), "format": "frame3d-project"}  # as frame3d 0.2 saved it
    path = tmp_path / "old.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    reopened = native_json.to_dict(native_json.load(path))
    assert reopened == native_json.to_dict(project)
    assert reopened["format"] == "flexus-project"


def test_bad_files_are_refused_with_a_reason(tmp_path):
    path = tmp_path / "bad.json"

    def refused(content, reason):
        path.write_text(content if isinstance(content, str) else json.dumps(content),
                        encoding="utf-8")
        with pytest.raises(ProjectError, match=reason):
            native_json.load(path)

    refused("not json", "isn't a Flexus project")
    refused({"format": "something-else"}, "isn't a Flexus project")
    data = native_json.to_dict(templates.cantilever())
    refused({**data, "version": 99}, "newer version")
    data["members"][0]["end"] = 42
    refused(data, "has a problem: Node 42 doesn't exist")
    data = native_json.to_dict(templates.cantilever())
    del data["nodes"][0]["x"]
    refused(data, "damaged or incomplete")

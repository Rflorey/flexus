"""The project model (editing and checking), its file, and the display units."""

import copy
import json
import os
import random
import stat
from dataclasses import asdict

import numpy as np
import pytest

from flexus.core import units
from flexus.core.model import project as project_module
from flexus.core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad, Project,
                                       ProjectError, SectionDef, numbered, support_type)
from flexus.app import templates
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


# ---- adding many nodes and members at once ----------------------------------------------
# add_nodes and add_members must refuse what add_node and add_member refuse, with the same
# message, and accept the same: only faster, and adding nothing if one is refused.

def added(project, add, items):
    """What adding items does to a project: the numbers returned and the nodes and members
    afterwards, or the error refusing one."""
    try:
        numbers = add(project, items)
    except Exception as exc:  # a ProjectError, or what a project changed directly raises
        return f"{type(exc).__name__}: {exc}"
    return (numbers, list(project.nodes.items()),
            [(k, asdict(m)) for k, m in project.members.items()])


def nodes_one_at_a_time(project, items):
    return [project.add_node(nid, xyz) for nid, xyz in items]


def nodes_together(project, items):
    before = dict(project.nodes)
    try:
        return project.add_nodes(iter(items))
    except Exception:
        assert project.nodes == before  # none is added
        raise


def members_one_at_a_time(project, items):
    return [project.add_member(mid, member) for mid, member in items]


def members_together(project, items):
    before = dict(project.members)
    try:
        return project.add_members(iter(items))
    except Exception:
        assert project.members == before  # none is added
        raise


def same_either_way(make, together, one_at_a_time, items):
    """Add items to two copies of a project, together and one at a time; the outcome."""
    outcome = added(make(), together, copy.deepcopy(items))
    assert outcome == added(make(), one_at_a_time, copy.deepcopy(items))
    return outcome


EDGE = 3 * 2.0**-29  # an edge between cells of the index that add_nodes files nodes in
NODES = {
    "a grid": [(i + 1, (i % 4, i // 4, 0.5)) for i in range(12)],
    "numbers typed as text": [("7", ("0", "1", "2")), (8.0, (1, 2, 3))],
    "the same number twice": [(7, (8, 8, 8)), (7, (9, 9, 9))],
    "a number already used": [(2, (9, 9, 9))],
    "a position already used": [(7, (3, 1e-10, 0))],
    "across a cell edge": [(7, (EDGE - 4e-10, 5, 5)), (8, (EDGE + 4e-10, 5, 5))],
    "across a cell corner": [(7, (EDGE - 3e-10, -EDGE - 3e-10, EDGE)),
                             (8, (EDGE + 3e-10, -EDGE + 3e-10, EDGE + 9e-10))],
    "across zero": [(7, (-4e-10, 5, 5)), (8, (4e-10, 5, 5))],
    "just apart": [(7, (EDGE, 5, 5)), (8, (EDGE + 1.5e-9, 5, 5))],
    "near two, naming the first": [(7, (1.5e-9, 7, 7)), (8, (0, 7, 7)), (9, (7.5e-10, 7, 7))],
    "near two, the other way": [(7, (0, 7, 7)), (8, (1.5e-9, 7, 7)), (9, (7.5e-10, 7, 7))],
    "near two in two cells": [(7, (EDGE + 7e-10, 7, 7)), (8, (EDGE - 7e-10, 7, 7)),
                              (9, (EDGE, 7, 7))],
    "far out": [(7, (1e6, 2**52, -1e300)), (8, (1e6 + 1e-10, 2**52, -1e300))],
    "beyond float scaling": [(7, (1.7e308, -1.7e308, 0)), (8, (1.7e308, -1.7e308, 1e-10))],
    "not a number": [(7, ("a", 0, 0))],
    "not finite": [(7, (float("inf"), 0, 0))],
    "two coordinates": [(7, (1, 2))],
    "no coordinates": [(7, None)],
    "a bad number": [(7, (8, 8, 8)), (0, (9, 9, 9))],
    "refused after some are added": [(7, (8, 8, 8)), (8, (9, 9, 9)), (9, (8, 8, 8 + 1e-10))],
}


@pytest.mark.parametrize("items", NODES.values(), ids=NODES)
def test_adding_nodes_together_checks_each_as_adding_one_does(items):
    same_either_way(two_spans, nodes_together, nodes_one_at_a_time, items)


def test_adding_nodes_together_returns_their_numbers():
    numbers, *_ = same_either_way(two_spans, nodes_together, nodes_one_at_a_time,
                                  NODES["numbers typed as text"])
    assert numbers == [7, 8]


SET_DIRECTLY = {  # positions only a project changed directly can hold, and a node to add
    "whole numbers": ((1, 2, 3), (1.0, 2.0, 3.0 + 1e-10)),
    "a float32": ((np.float32(1e6), 0.0, 0.0), (1e6 + 0.03, 0.0, 0.0)),
    "not a number in the middle": ((0.0, float("nan"), 0.0), (0.0, 5.0, 0.0)),
    "not finite": ((float("inf"), 0.0, 0.0), (9.0, 9.0, 9.0)),
    "two coordinates": ((5.0, 5.0), (9.0, 9.0, 9.0)),
}


@pytest.mark.parametrize("stored, xyz", SET_DIRECTLY.values(), ids=SET_DIRECTLY)
def test_adding_nodes_together_copes_with_positions_set_directly(stored, xyz):
    def make():
        p = two_spans()
        p.nodes[9] = stored
        return p

    same_either_way(make, nodes_together, nodes_one_at_a_time, [(10, xyz)])


def test_adding_nodes_together_matches_one_at_a_time_at_random():
    # Nodes close to cell edges and to each other, so many share a position.
    rng = random.Random(6)
    near = [k * 2.0**-20 for k in (-1, 0, 1, 5)] + [2.5, -1e7]

    def coordinate():
        return rng.choice(near) + rng.choice((0, 1, -1)) * rng.uniform(0, 1.6e-9)

    refused = 0
    for _ in range(400):
        count = rng.randint(1, 25)
        numbers = rng.sample(range(1, 40), count) + [rng.randint(1, 40)]
        items = [(numbers[i], (coordinate(), coordinate(), coordinate()))
                 for i in range(count + rng.randint(0, 1))]
        if isinstance(same_either_way(templates.blank, nodes_together, nodes_one_at_a_time, items),
                      str):
            refused += 1
    assert 40 <= refused <= 400 - 40  # both outcomes are tried


def section_and_two_spans():
    """two_spans, plus a typed-in section, which has no shear areas."""
    p = two_spans()
    p.add_section("Typed", SectionDef("general", {"A": 1e-3, "Iy": 1e-6, "Iz": 1e-6, "J": 1e-6}))
    return p


def member(start, end, **kw):
    return MemberDef(start, end, kw.pop("section", "Rect 100x200"), kw.pop("material", "Steel"),
                     **kw)


MEMBERS = {
    "new members": [(3, member(1, 3)), (4, member(3, 2, roll=15, releases="both"))],
    "numbers typed as text": [("3", member("1", "3", roll="15"))],
    "the same number twice": [(3, member(1, 3)), (3, member(3, 2))],
    "a number already used": [(2, member(1, 3))],
    "two nodes already joined": [(3, member(2, 1))],
    "joined twice among the new": [(3, member(1, 3)), (4, member(3, 1))],
    "the same node at both ends": [(3, member(1, 1))],
    "a missing node": [(3, member(1, 9))],
    "a bad node number": [(3, member(1, 0))],
    "no such section": [(3, member(1, 3, section="Nope"))],
    "no material": [(3, member(1, 3, material=""))],
    "an unknown release": [(3, member(1, 3, releases="middle"))],
    "a bad roll": [(3, member(1, 3, roll="abc"))],
    "shear without shear areas": [(3, member(1, 3, section="Typed", shear=True))],
    "a bad number": [(3, member(1, 3)), (-1, member(3, 2))],
    "refused after some are added": [(3, member(1, 3)), (4, member(3, 1))],
}


@pytest.mark.parametrize("items", MEMBERS.values(), ids=MEMBERS)
def test_adding_members_together_checks_each_as_adding_one_does(items):
    same_either_way(section_and_two_spans, members_together, members_one_at_a_time, items)


def test_adding_members_together_names_the_first_member_on_the_pair():
    # Two members on one pair can't be added, but a project changed directly can have them.
    def make():
        p = two_spans()
        p.members[3] = member(2, 1)
        return p

    message = same_either_way(make, members_together, members_one_at_a_time, [(4, member(1, 2))])
    assert message == "ProjectError: Member 1 already joins nodes 1 and 2."


def test_adding_members_together_returns_their_numbers():
    numbers, *_ = same_either_way(section_and_two_spans, members_together,
                                  members_one_at_a_time, MEMBERS["numbers typed as text"])
    assert numbers == [3]


def eight_nodes():
    p = templates.blank()
    p.add_nodes((n, (n, n % 3, 0)) for n in range(1, 9))
    return p


def test_adding_members_together_matches_one_at_a_time_at_random():
    rng = random.Random(6)
    refused = 0
    for _ in range(400):
        count = rng.randint(1, 6)
        numbers = rng.sample(range(1, 30), count) + [rng.randint(1, 30)]
        items = [(numbers[i], member(rng.randint(1, 8), rng.randint(1, 9)))  # no node 9
                 for i in range(count + rng.randint(0, 1))]
        if isinstance(same_either_way(eight_nodes, members_together, members_one_at_a_time, items),
                      str):
            refused += 1
    assert 40 <= refused <= 400 - 40  # both outcomes are tried


class CountedScans(dict):
    """A dict that counts how often all its items are read, as a scan of them does."""

    scans = 0

    def items(self):
        self.scans += 1
        return super().items()


def test_nodes_packed_close_together_are_compared_only_with_a_few(monkeypatch):
    # Thousands of nodes 1.1e-9 m apart, none at the same position as another: one at a
    # time, each is compared with every node before it.
    compared = []

    def counted(p, q):
        compared.append(1)
        return max(abs(a - b) for a, b in zip(p, q, strict=True)) < 1e-9

    monkeypatch.setattr(project_module, "_same_position", counted)
    p = templates.blank()
    p.add_nodes((1 + i, (1.1e-9 * (i % 20), 1.1e-9 * (i // 20 % 20), 1.1e-9 * (i // 400)))
                for i in range(4000))
    assert len(p.nodes) == 4000 and len(compared) <= 216 * 4000


def test_adding_many_reads_the_existing_ones_once():
    p = two_spans()
    p.nodes = CountedScans(p.nodes)
    p.add_nodes((10 + i, (i, 1, 0)) for i in range(200))
    assert p.nodes.scans == 1
    p.members = CountedScans(p.members)
    p.add_members((10 + i, member(10 + i, 11 + i)) for i in range(199))
    assert p.members.scans == 1
    p.add_node(300, (0, 5, 0))  # one at a time, as the app's forms add them, scans them all
    assert p.nodes.scans == 2


def test_a_file_adds_its_nodes_and_members_together(monkeypatch):
    def one_at_a_time(*args):
        raise AssertionError("one at a time, each is compared with all before it")

    data = native_json.to_dict(two_spans())
    monkeypatch.setattr(Project, "add_node", one_at_a_time)
    monkeypatch.setattr(Project, "add_member", one_at_a_time)
    assert native_json.to_dict(native_json.from_dict(data)) == data


def two_spans_and_a_loop():
    p = two_spans()
    p.members[9] = member(3, 3)  # only a project changed directly can have one
    return p


@pytest.mark.parametrize("make", [two_spans, two_spans_and_a_loop, *templates.EXAMPLES.values()])
def test_members_by_node_lists_what_members_at_does(make):
    p = make()
    at = p.members_by_node()
    assert set(at) <= set(p.nodes)
    assert {n: at.get(n, []) for n in p.nodes} == {n: p.members_at(n) for n in p.nodes}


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
    # What the panels show a negative number as (U+2212), and the spaces of typesetting.
    assert units.parse("\u221215.5", "X") == -15.5
    assert units.parse("\u00a0\u22123\u2009", "X") == -3.0
    assert units.parse("1\u202f", "X") == 1.0


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_examples_survive_saving_and_opening(tmp_path, name):
    project = templates.EXAMPLES[name]()
    path = tmp_path / "project.json"
    native_json.save(project, path)
    assert native_json.to_dict(native_json.load(path)) == native_json.to_dict(project)


def test_a_value_too_deep_to_turn_into_text_is_refused():
    # Python 3.15's json reads nesting deeper than str() can turn into text on a small stack.
    class TooDeep:
        def __str__(self):
            raise RecursionError("maximum recursion depth exceeded")

    data = {**native_json.to_dict(two_spans()), "title": TooDeep()}
    with pytest.raises(ProjectError, match="damaged or incomplete"):
        native_json.from_dict(data)


def test_saving_replaces_the_file_in_one_step(tmp_path, monkeypatch):
    path = tmp_path / "frame.json"
    native_json.save(two_spans(), path)
    saved = path.read_bytes()
    text = json.dumps(native_json.to_dict(two_spans()), indent=2)
    assert saved == text.replace("\n", os.linesep).encode("utf-8")  # as it has always been

    def fail(*args):
        raise OSError("the disk is full")

    changed = two_spans()
    changed.title = "Changed"
    monkeypatch.setattr("flexus.io.files.os.replace", fail)
    with pytest.raises(OSError, match="full"):
        native_json.save(changed, path)
    assert path.read_bytes() == saved and list(tmp_path.iterdir()) == [path]  # no leftovers


def test_a_read_only_file_is_not_replaced(tmp_path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can write to a read-only file")
    path = tmp_path / "frame.json"
    native_json.save(two_spans(), path)
    saved = path.read_bytes()
    path.chmod(stat.S_IREAD)
    try:
        with pytest.raises(PermissionError):
            native_json.save(templates.cantilever(), path)
        assert path.read_bytes() == saved
    finally:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_file_with_a_byte_order_mark_opens(tmp_path):
    path = tmp_path / "bom.json"
    native_json.save(two_spans(), path)
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())  # as PowerShell writes UTF-8
    assert native_json.to_dict(native_json.load(path)) == native_json.to_dict(two_spans())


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
    refused("[" * 100_000 + "]" * 100_000, "isn't a Flexus project")  # too deep to read
    refused('{"version": ' + "9" * 5000 + "}", "isn't a Flexus project")  # too long a number
    data = native_json.to_dict(two_spans())
    data["nodes"][0]["x"] = 10**400  # too big for a float
    refused(data, "damaged or incomplete")
    data = native_json.to_dict(two_spans())
    data["nodes"].append({"id": 9, "x": 3, "y": 1e-10, "z": 0})
    refused(data, "has a problem: Node 2 is already at that position")
    data = native_json.to_dict(two_spans())
    data["members"].append({**data["members"][1], "id": 9, "start": 3, "end": 2})
    refused(data, "has a problem: Member 2 already joins nodes 3 and 2")

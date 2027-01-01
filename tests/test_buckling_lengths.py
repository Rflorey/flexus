"""How long each member is when it buckles, between what holds it (flexus.core.design.lengths):
what a joint holds, members in line that buckle as one, free ends and branches that lead to them,
planar frames, what was typed instead, and the whole rule followed member by member on random
models."""

import math

import numpy as np
import pytest

from flexus.app import templates
from flexus.core.design import lengths
from flexus.core.design.lengths import FREE, HELD, JOINED, RING, survey
from flexus.core.geometry import many_axes
from flexus.core.model.project import (MaterialDef, MemberDef, MemberDesign, Project, SectionDef)

MOVES = ("ux", "uy", "uz")
ALL = (*MOVES, "rx", "ry", "rz")
I_BEAM = SectionDef("i", {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015})


def model(nodes, members, supports, planar=False, **rolls):
    """A project of ``nodes`` (points, numbered from 1), ``members`` (pairs of them, numbered
    from 1) and ``supports`` {node: dofs}, all of an IPE 300. ``rolls``: m2=90.0 turns
    member 2."""
    project = Project()
    project.settings.planar = planar
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3))
    project.add_section("IPE 300", SectionDef("i", dict(I_BEAM.params)))
    for k, xyz in enumerate(nodes, 1):
        project.add_node(k, xyz)
    for k, (start, end) in enumerate(members, 1):
        project.add_member(k, MemberDef(start, end, "IPE 300", "Steel",
                                        roll=rolls.get(f"m{k}", 0.0)))
    for node, dofs in supports.items():
        project.add_support(node, dofs)
    return project


def found(project, mid, axis):
    """(length, k, the nodes at its ends, what is at each, the members in it)."""
    survey_ = survey(project)
    run = survey_.run(mid, axis)
    assert run.count == len(survey_.members(mid, axis))
    assert (run.length, run.k) == (run.found, run.found_k)
    return (pytest.approx(run.found), run.found_k, run.ends, run.held,
            survey_.members(mid, axis))


# ---- one member, and members in line -----------------------------------------------------

def test_a_column_in_pieces_is_as_long_as_all_of_them():
    column = [(0, 0, z) for z in (0, 2, 4, 7)]
    project = model(column, [(1, 2), (3, 2), (3, 4)], {1: MOVES, 4: ("ux", "uy")})
    for mid in (1, 2, 3):
        for axis in "yz":
            assert found(project, mid, axis) == (7.0, 1.0, (1, 4) if mid != 2 else (4, 1),
                                                 (HELD, HELD), [1, 2, 3] if mid != 2 else [3, 2, 1])
    lines = survey(project)
    assert lines.nodes(1, "y") == [1, 2, 3, 4] and lines.nodes(2, "y") == [4, 3, 2, 1]
    # h / i: 7 m over the radius of gyration about each axis
    run = lines.run(1, "z")
    assert run.radius == pytest.approx(0.0335, abs=1e-4)
    assert run.slenderness == pytest.approx(7.0 / run.radius)


def test_a_member_across_holds_only_the_movement_along_it():
    # A column of two pieces with a beam along X at mid height. IPE 300, unturned: its z, which
    # it moves along when it buckles about y, points along -X.
    nodes = [(0, 0, 0), (0, 0, 3), (0, 0, 6), (5, 0, 3)]
    project = model(nodes, [(1, 2), (2, 3), (2, 4)], {1: MOVES, 3: MOVES, 4: MOVES})
    assert found(project, 1, "y") == (3.0, 1.0, (1, 2), (HELD, HELD), [1])
    assert found(project, 1, "z") == (6.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    turned = model(nodes, [(1, 2), (2, 3), (2, 4)], {1: MOVES, 3: MOVES, 4: MOVES},
                   m1=90.0, m2=90.0)
    assert found(turned, 1, "y")[0] == 6.0 and found(turned, 1, "z")[0] == 3.0


def test_a_run_goes_on_about_the_other_axis_of_a_member_that_is_turned():
    nodes = [(0, 0, 0), (0, 0, 3), (0, 0, 6), (5, 0, 3)]
    project = model(nodes, [(1, 2), (2, 3), (2, 4)], {1: MOVES, 3: MOVES, 4: MOVES}, m2=90.0)
    assert found(project, 1, "z") == (6.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    assert found(project, 2, "y") == (6.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    assert found(project, 2, "z") == (3.0, 1.0, (2, 3), (HELD, HELD), [2])


@pytest.mark.parametrize("degrees, holds", [(14.0, False), (16.0, True), (90.0, True)])
def test_a_member_holds_what_moves_along_it_at_least_in_part(degrees, holds):
    # A beam along X in two pieces, and at its middle a member out of the X-Z plane by degrees.
    a = math.radians(degrees)
    nodes = [(0, 0, 0), (4, 0, 0), (8, 0, 0), (4, 3 * math.sin(a), -3 * math.cos(a))]
    project = model(nodes, [(1, 2), (2, 3), (4, 2)], {1: MOVES, 3: MOVES, 4: MOVES})
    assert found(project, 1, "z")[0] == (4.0 if holds else 8.0)
    assert found(project, 1, "y")[0] == (8.0 if degrees == 90.0 else 4.0)


def test_a_support_holds_only_the_movements_it_fixes():
    beam = [(0, 0, 0), (4, 0, 0), (8, 0, 0)]
    project = model(beam, [(1, 2), (2, 3)], {1: ALL, 2: ("uz",), 3: ("uy", "uz")})
    assert found(project, 1, "y") == (4.0, 1.0, (1, 2), (HELD, HELD), [1])
    assert found(project, 1, "z") == (8.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    only_turning = model(beam, [(1, 2), (2, 3)], {1: ALL, 2: ("rx", "ry"), 3: ("ux", "ry")})
    assert found(only_turning, 1, "y") == (8.0, 2.0, (1, 3), (HELD, FREE), [1, 2])


@pytest.mark.parametrize("kink, runs", [(9.0, 1), (11.0, 2)])
def test_members_in_line_within_ten_degrees_buckle_as_one(kink, runs):
    a = math.radians(kink)
    nodes = [(0, 0, 0), (3, 0, 0), (3 + 3 * math.cos(a), 0, 3 * math.sin(a))]
    project = model(nodes, [(1, 2), (2, 3)], {1: MOVES, 3: MOVES})
    run = found(project, 1, "z")
    assert run[4] == ([1, 2] if runs == 1 else [1])
    # A joint at which nothing goes on in line is taken to hold what it joins.
    assert run[1] == 1.0 and run[3] == ((HELD, HELD) if runs == 1 else (HELD, JOINED))


def test_a_curved_line_of_pieces_is_one_run():
    # A quarter of a circle in 18 pieces, 5 degrees each: end to end it turns by 85.
    turn = np.radians(np.arange(0, 91, 5))
    nodes = [(10 * math.cos(a), 0, 10 * math.sin(a)) for a in turn]
    project = model(nodes, [(k, k + 1) for k in range(1, 19)], {1: MOVES, 19: MOVES})
    for axis in "yz":
        length, k, ends, held, members = found(project, 9, axis)
        assert length == 18 * 20 * math.sin(math.radians(2.5)) and k == 1.0
        assert ends == (1, 19) and held == (HELD, HELD) and members == list(range(1, 19))


def test_the_straightest_of_several_goes_on():
    nodes = [(0, 0, 0), (3, 0, 0), (6, 0.4, 0), (6, -0.1, 0), (6, 0, 0.45)]
    project = model(nodes, [(1, 2), (2, 3), (2, 4), (2, 5)], {n: MOVES for n in (1, 3, 4, 5)})
    assert found(project, 1, "z")[4] == [1, 3]


# ---- free ends ---------------------------------------------------------------------------

def test_a_cantilever_is_free_at_its_tip():
    beam = [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)]
    project = model(beam, [(1, 2), (2, 3), (3, 4)], {1: ALL})
    for mid in (1, 2, 3):
        assert found(project, mid, "z") == (3.0, 2.0, (1, 4), (HELD, FREE), [1, 2, 3])


def test_a_branch_that_leads_only_to_free_tips_holds_nothing():
    # A column of two pieces that carries a bracket of two members at mid height: they hold
    # neither it, nor each other.
    nodes = [(0, 0, 0), (0, 0, 3), (0, 0, 6), (1, 0, 3), (1, 1, 3)]
    joined = [(1, 2), (2, 3), (2, 4), (4, 5)]
    project = model(nodes, joined, {1: ALL, 3: MOVES})
    assert found(project, 1, "y") == (6.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    # The column is taken to hold the bracket sideways, and holds it up and down.
    assert found(project, 3, "z") == (1.0, 2.0, (2, 4), (JOINED, FREE), [3])
    assert found(project, 3, "y") == (1.0, 2.0, (2, 4), (HELD, FREE), [3])
    # Seen from its tip, the bracket leads to the column, which holds it.
    assert found(project, 4, "z") == (1.0, 2.0, (4, 5), (HELD, FREE), [4])
    # With a support at its end it holds the column.
    project.add_support(5, ("ux", "uy", "uz"))
    assert found(project, 1, "y") == (3.0, 1.0, (1, 2), (HELD, HELD), [1])


def test_a_post_with_only_loose_members_on_top_is_free_there():
    nodes = [(0, 0, 0), (0, 0, 3), (2, 0, 3), (0, 2, 3)]
    project = model(nodes, [(1, 2), (2, 3), (2, 4)], {1: ALL})
    assert found(project, 1, "y")[1:4] == (2.0, (1, 2), (HELD, FREE))


def test_nothing_holds_a_member_on_its_own():
    project = model([(0, 0, 0), (3, 0, 0)], [(1, 2)], {})
    assert found(project, 1, "z") == (3.0, None, (1, 2), (FREE, FREE), [1])
    run = survey(project).run(1, "z")
    assert run.slenderness is None and run.to_look_at


def test_nothing_holds_a_branch_that_has_no_support():
    nodes = [(0, 0, 0), (3, 0, 0), (3, 3, 0), (3, 3, 4)]
    project = model(nodes, [(1, 2), (2, 3), (3, 4)], {})
    for mid in (1, 2, 3):
        assert found(project, mid, "z")[1:4:2] == (None, (FREE, FREE))


def test_a_ring_that_nothing_holds():
    n = 40
    nodes = [(5 * math.cos(2 * math.pi * k / n), 5 * math.sin(2 * math.pi * k / n), 0)
             for k in range(n)]
    pieces = [(k + 1, (k + 1) % n + 1) for k in range(n)]
    round_ = n * 10 * math.sin(math.pi / n)
    ring = model(nodes, pieces, {})
    lines = survey(ring)
    run = lines.run(5, "z")
    assert (run.found, run.count) == (pytest.approx(round_), n)
    assert run.found_k is None and run.held == (RING, RING) and run.to_look_at
    assert sorted(lines.members(5, "z")) == list(range(1, n + 1))
    assert len(set(lines.together[:, 1])) == 1 and lines.unsure[:, 1].all()
    assert len(lines.nodes(5, "z")) == n + 1 and lines.nodes(5, "z")[0] == lines.nodes(5, "z")[-1]
    # Held at two points, it is two runs of half of it each.
    held = model(nodes, pieces, {1: MOVES, 21: MOVES})
    assert found(held, 5, "z") == (round_ / 2, 1.0, (1, 21), (HELD, HELD), list(range(1, 21)))


def test_a_line_that_runs_into_a_ring():
    # A straight member that joins the ring in line with one of its pieces.
    n = 40
    nodes = [(5 * math.cos(2 * math.pi * k / n), 5 * math.sin(2 * math.pi * k / n), 0)
             for k in range(n)]
    pieces = [(k + 1, (k + 1) % n + 1) for k in range(n)]
    along = np.subtract(nodes[1], nodes[0])
    nodes.append(tuple(np.subtract(nodes[0], 4 * along / np.linalg.norm(along))))
    project = model(nodes, [*pieces, (n + 1, 1)], {n + 1: MOVES})
    lines = survey(project)
    run = lines.run(n + 1, "y")
    assert run.found_k is None and run.held == (HELD, RING) and run.to_look_at
    assert run.found == pytest.approx(4 + n * 10 * math.sin(math.pi / n))
    assert lines.members(n + 1, "y") == [n + 1, *range(1, n + 1)]


# ---- planar frames -----------------------------------------------------------------------

def test_what_is_joined_or_supported_holds_a_planar_frame_out_of_its_plane():
    # A portal of two columns in two pieces each, with a rail between them at mid height.
    nodes = [(0, 0, 0), (0, 0, 3), (0, 0, 6), (8, 0, 6), (8, 0, 3), (8, 0, 0)]
    members = [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (2, 5)]
    supports = {1: ("ux", "uz", "ry"), 6: ("ux", "uz", "ry")}
    flat = model(nodes, members, supports, planar=True)
    # Out of the plane, along Y, is about z here.
    assert found(flat, 1, "z") == (3.0, 1.0, (1, 2), (HELD, HELD), [1])
    assert found(flat, 3, "z") == (8.0, 1.0, (3, 4), (HELD, HELD), [3])
    assert found(flat, 1, "y") == (3.0, 1.0, (1, 2), (HELD, HELD), [1])
    # A piece that nothing is joined to is held no more than it says.
    alone = model(nodes, members[:5], supports, planar=True)
    assert found(alone, 1, "z") == (6.0, 1.0, (1, 3), (HELD, HELD), [1, 2])
    # In three dimensions the same members don't hold each other along Y.
    space = model(nodes, members, {1: MOVES, 6: MOVES})
    assert found(space, 1, "z") == (6.0, 1.0, (1, 3), (HELD, JOINED), [1, 2])


# ---- what was typed ----------------------------------------------------------------------

def slender_strut():
    """A strut of 12 m in two pieces: about z its slenderness is 358."""
    return model([(0, 0, 0), (6, 0, 0), (12, 0, 0)], [(1, 2), (2, 3)], {1: MOVES, 3: MOVES})


def test_a_very_slender_run_of_several_members_is_to_look_at_until_something_is_typed():
    project = slender_strut()
    lines = survey(project)
    assert lines.run(1, "z").to_look_at and not lines.run(1, "y").to_look_at
    assert lines.to_look_at.tolist() == [[False, True], [False, True]]
    # One member as slender as that is what was drawn, not something to look at.
    single = model([(0, 0, 0), (12, 0, 0)], [(1, 2)], {1: MOVES, 2: MOVES})
    assert survey(single).run(1, "z").slenderness > 300
    assert not survey(single).to_look_at.any()
    for typed in (MemberDesign(length_z=12.0), MemberDesign(k_z=1.0)):
        project.set_member_design(1, typed)
        assert survey(project).to_look_at.tolist() == [[False, False], [False, True]]


def test_what_was_typed_takes_the_place_of_what_was_found():
    project = slender_strut()
    project.set_member_design(1, MemberDesign(length_y=5.0, k_z=0.7, length_lt=2.5))
    lines = survey(project)
    y, z = lines.run(1, "y"), lines.run(1, "z")
    assert (y.found, y.length, y.k, y.length_typed, y.k_typed) == (12.0, 5.0, 1.0, True, False)
    assert (z.found, z.length, z.k, z.length_typed, z.k_typed) == (12.0, 12.0, 0.7, False, True)
    assert z.slenderness == pytest.approx(0.7 * 12.0 / z.radius) and z.found_k == 1.0
    assert lines.lateral.tolist() == [2.5, 12.0]
    assert lines.lateral_typed.tolist() == [True, False]
    # With no other, a beam turns over between what it is said to be held by sideways.
    project.set_member_design(1, MemberDesign(length_z=4.0, k_z=0.7))
    assert survey(project).lateral.tolist() == [4.0, 12.0]
    # A length typed where nothing holds the member says that something does.
    free = model([(0, 0, 0), (3, 0, 0)], [(1, 2)], {})
    free.set_member_design(1, MemberDesign(length_y=3.0, length_z=0.0))
    y, z = (survey(free).run(1, axis) for axis in "yz")
    assert (y.k, y.found_k, y.to_look_at) == (1.0, None, False)
    assert (z.length, z.slenderness) == (0.0, 0.0)


@pytest.mark.parametrize("typed, lateral", [
    ({}, 3.0), (dict(length_z=2.9), 2.9), (dict(length_z=2.9, k_z=2.0), 2.9),
    # As a buckling study gives it: how long a strut with pinned ends is that buckles as it does.
    (dict(length_z=5.9, k_z=1.0), 3.0), (dict(length_z=2.9, k_z=0.7), 3.0),
    (dict(k_z=1.0), 3.0), (dict(length_y=2.9, k_y=1.0), 3.0), (dict(length_z=0.0, k_z=1.0), 0.0),
    (dict(length_lt=2.5), 2.5), (dict(length_z=5.9, k_z=1.0, length_lt=2.5), 2.5)])
def test_a_cantilever_turns_over_as_one_whatever_is_typed(typed, lateral):
    project = model([(0, 0, 0), (1.5, 0, 0), (3, 0, 0)], [(1, 2), (2, 3)], {1: ALL})
    project.set_member_design(2, MemberDesign(**typed))
    lines = survey(project)
    assert lines.free.tolist() == [True, True]
    assert lines.lateral == pytest.approx([3.0, lateral])
    # What holds its tip is a support there: then a length typed is one between such points.
    project.add_support(3, ("uy",))
    lines = survey(project)
    assert not lines.free.any()
    assert lines.lateral[1] == pytest.approx(typed.get("length_lt", typed.get("length_z", 3.0)))


def test_a_beam_with_two_free_ends_turns_over_along_the_length_that_is_typed():
    project = model([(0, 0, 0), (3, 0, 0)], [(1, 2)], {})
    assert survey(project).free.all() and survey(project).lateral.tolist() == [3.0]
    project.set_member_design(1, MemberDesign(length_z=2.5))  # as a buckling study types it
    assert survey(project).free.all() and survey(project).lateral.tolist() == [2.5]


@pytest.mark.parametrize("section, weak", [
    (I_BEAM, 1), (SectionDef("i", {"h": 0.1, "b": 0.3, "tw": 0.01, "tf": 0.01}), 0),
    (SectionDef("pipe", {"d": 0.1, "t": 0.005}), -1), (SectionDef("circle", {"d": 0.1}), -1),
    (SectionDef("box", {"h": 0.1, "b": 0.1, "t": 0.005}), -1),
    (SectionDef("box", {"h": 0.2, "b": 0.1, "t": 0.005}), 1),
    (SectionDef("box", {"h": 0.1, "b": 0.2, "t": 0.005}), 0),
    (SectionDef("rectangle", {"b": 0.1, "h": 0.1}), -1),
    (SectionDef("general", {"A": 1e-3, "Iy": 1e-6, "Iz": 2e-6, "J": 1e-7}), 0),
    (SectionDef("angle", {"h": 0.1, "b": 0.1, "t": 0.01}), 1),
])
def test_a_beam_turns_over_about_its_weaker_axis_unless_both_are_as_strong(section, weak):
    # Held along Y at its middle: about z, for an unturned section, it is half as long.
    project = model([(0, 0, 0), (4, 0, 0), (8, 0, 0), (4, 3, 0)], [(1, 2), (2, 3), (2, 4)],
                    {1: MOVES, 3: MOVES, 4: MOVES})
    section.check()
    project.update_section("IPE 300", "IPE 300", section)
    lines = survey(project)
    assert lines.weak.tolist() == [weak] * 3
    if weak < 0:
        assert np.isnan(lines.lateral).all()
        project.set_member_design(1, MemberDesign(length_lt=1.0))  # says nothing about a tube
        assert np.isnan(survey(project).lateral).all()
    elif section.shape != "angle":
        assert lines.lateral[0] == pytest.approx(4.0 if weak else 8.0)


# ---- the examples ------------------------------------------------------------------------

@pytest.mark.parametrize("name, flagged", [
    ("Cantilever beam", 0), ("Simply supported beam", 2), ("Portal frame (2D)", 0),
    ("Column buckling", 0), ("3D frame", 0), ("Footbridge 36 m", 22),
    ("Transmission tower 34 m", 0),
])
def test_the_members_to_look_at_of_each_example(name, flagged):
    lines = survey(templates.EXAMPLES[name]())
    assert int(lines.to_look_at.any(axis=1).sum()) == flagged


def test_nothing_holds_the_top_chords_of_the_footbridge_sideways():
    lines = survey(templates.footbridge_with_combinations())
    assert [mid for mid, look in zip(lines.ids, lines.to_look_at[:, 1], strict=True)
            if look] == list(range(25, 47))
    assert not lines.to_look_at[:, 0].any()
    up, sideways = lines.run(30, "y"), lines.run(30, "z")
    assert (up.found, up.ends, up.held) == (pytest.approx(3.0), (32, 33), (HELD, HELD))
    assert round(up.slenderness) == 53
    assert (sideways.found, sideways.ends) == (pytest.approx(33.0), (27, 38))
    assert (sideways.count, sideways.held, round(sideways.slenderness)) == (11, (JOINED,) * 2, 582)
    assert lines.members(30, "z") == list(range(25, 36))
    assert lines.nodes(30, "z") == list(range(27, 39))


# ---- the whole rule, followed member by member -------------------------------------------

def plain_runs(project):
    """What survey finds, by the rule's own words: {(member, axis): (length, k, ends, what is at
    each, members)}, or None in place of the ends for a ring."""
    joined = {}
    for mid, m in project.members.items():
        joined.setdefault(m.start, []).append(mid)
        joined.setdefault(m.end, []).append(mid)
    axes = {mid: project.member_axes(mid) for mid in project.members}
    flat = project.settings.planar

    def far(node, mid):
        m = project.members[mid]
        return m.end if m.start == node else m.start

    def leaving(node, mid):
        return axes[mid][0] if project.members[mid].start == node else -axes[mid][0]

    def loose(node, mid, seen):
        there = far(node, mid)
        if there in seen or set(MOVES) & set(project.supports.get(there, ())):
            return False
        return all(loose(there, other, seen | {there}) for other in joined[there]
                   if other != mid)

    def end_of(node, mid, column):
        """Follows the run from ``mid`` past ``node``: the members, the node and what is there."""
        passed = []
        while True:
            way, onward = axes[mid][column], -leaving(node, mid)
            fixed = {MOVES.index(dof) for dof in project.supports.get(node, ()) if dof in MOVES}
            if flat and node in project.supports:
                fixed.add(1)
            others = [o for o in joined[node] if o != mid]
            line = [(leaving(node, o) @ onward, o) for o in others
                    if leaving(node, o) @ onward >= math.cos(math.radians(10))]
            across = [o for o in others if o not in [n for _, n in line]
                      and not loose(node, o, {node})]
            stops = math.sin(math.radians(15))
            if math.sqrt(sum(way[i] ** 2 for i in fixed)) > stops or any(
                    abs(axes[o][0] @ way) > stops or flat and abs(way[1]) > stops
                    for o in across):
                return passed, node, HELD
            if not line:
                return passed, node, JOINED if across else FREE
            mid = max(line)[1]
            passed.append(mid)
            other = 3 - column
            if abs(axes[mid][other] @ way) > abs(axes[mid][column] @ way) + 1e-9:
                column = other
            node = far(node, mid)

    out = {}
    for mid, m in project.members.items():
        for axis, column in (("y", 2), ("z", 1)):
            before, start, at_start = end_of(m.start, mid, column)
            after, end, at_end = end_of(m.end, mid, column)
            run = [*reversed(before), mid, *after]
            free = (at_start, at_end).count(FREE)
            out[mid, axis] = (sum(project.member_length(k) for k in run),
                              None if free == 2 else 1.0 + free, (start, end),
                              (at_start, at_end), run)
    return out


def scattered(seed):
    """A model of members at random between the points of a grid, some a little out of place."""
    rng = np.random.default_rng(seed)
    planar = seed % 3 == 0
    size = rng.integers(2, 5, 3)
    size[1] = 1 if planar else size[1]
    at, nodes = {}, []
    for place in np.ndindex(*size):
        at[place] = len(nodes) + 1
        shift = rng.choice([0, 0, 0, 0.1, 0.35], 3)
        shift[1] = 0 if planar else shift[1]
        nodes.append(tuple(map(float, np.multiply(place, (3.0, 4.0, 2.5)) + shift)))
    members = []
    for a in at:
        for b in at:
            step = np.abs(np.subtract(a, b))
            if a < b and step.max() == 1 and rng.random() < (0, 0.75, 0.12, 0.05)[step.sum()]:
                members.append((at[a], at[b]) if rng.random() < 0.5 else (at[b], at[a]))
    supports = {n: tuple(rng.choice(ALL, rng.integers(1, 6), replace=False).tolist())
                for place, n in at.items() if rng.random() < (0.6 if place[2] == 0 else 0.05)}
    rolls = {f"m{k}": float(rng.choice([0, 0, 90, 30, 180])) for k in range(1, len(members) + 1)}
    return model(nodes, members, supports, planar, **rolls)


def test_the_same_runs_as_the_rule_followed_member_by_member():
    kinds, several, parted = set(), 0, 0
    for seed in range(60):
        project = scattered(seed)
        if not project.members:
            continue
        lines = survey(project)
        for (mid, axis), (length, k, ends, held, run) in plain_runs(project).items():
            got = lines.run(mid, axis)
            assert (got.found_k, got.ends, got.held, got.count) == (k, ends, held, len(run)), \
                (seed, mid, axis)
            assert got.found == pytest.approx(length)
            assert lines.members(mid, axis) == run
            kinds.update(held)
            several += len(run) > 1
            # The members of its run, if that is theirs too, have its number, and no others.
            a = "yz".index(axis)
            its = lines.together[lines.row[mid], a]
            sharing = {lines.ids[r] for r in np.nonzero(lines.together == its)[0]}
            if all(set(run) in (set(lines.members(m, "y")), set(lines.members(m, "z")))
                   for m in run):
                assert sharing == set(run)
            else:  # members that part at a joint, nearly in line with a third
                parted += 1
                assert sharing <= set(run)
    assert kinds == {HELD, JOINED, FREE} and several > 100 and parted < several / 5


def test_many_members_at_one_joint_are_compared_in_parts(monkeypatch):
    project = scattered(4)
    whole = survey(project)
    monkeypatch.setattr(lengths, "PAIRS", 3)
    parts = survey(project)
    for name in ("found", "found_k", "count", "held", "slenderness"):
        np.testing.assert_array_equal(getattr(parts, name), getattr(whole, name))


def test_a_project_with_no_members():
    lines = survey(Project())
    assert lines.ids == [] and lines.found.shape == (0, 2) and not lines.to_look_at.any()
    assert survey(model([(0, 0, 0)], [], {1: ALL})).ids == []


def test_the_axes_of_many_members_are_those_of_each():
    project = scattered(5)
    ids = list(project.members)
    ends = [[project.nodes[getattr(project.members[mid], side)] for mid in ids]
            for side in ("start", "end")]
    axes, own = many_axes(*ends, np.radians([project.member_turn(mid) for mid in ids]))
    np.testing.assert_allclose(axes, [project.member_axes(mid) for mid in ids], atol=1e-14)
    np.testing.assert_allclose(own, [project.member_length(mid) for mid in ids])


def test_the_way_a_member_moves_about_each_axis():
    project = scattered(6)
    lines = survey(project)
    for row, mid in enumerate(lines.ids):
        x, y, z = project.member_axes(mid)
        np.testing.assert_allclose(lines.along[row], x, atol=1e-14)
        np.testing.assert_allclose(lines.ways[row], [z, y], atol=1e-14)
    # An angle moves along its own principal axes: 45 degrees from its legs.
    project = model([(0, 0, 0), (5, 0, 0)], [(1, 2)], {1: MOVES, 2: MOVES})
    project.sections["IPE 300"] = SectionDef("angle", {"h": 0.1, "b": 0.1, "t": 0.01})
    project.sections["IPE 300"].check()
    about_u, about_v = survey(project).ways[0]
    half = math.sqrt(0.5)
    np.testing.assert_allclose(np.abs(about_u), [0, half, half], atol=1e-9)
    np.testing.assert_allclose(np.abs(about_v), [0, half, half], atol=1e-9)
    assert about_u @ about_v == pytest.approx(0, abs=1e-12)

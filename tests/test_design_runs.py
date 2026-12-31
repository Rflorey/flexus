"""The forces along the lengths that members buckle over (flexus.core.design.runs): against those of
the solver, read point by point, and in frames drawn in one way and in another."""

import numpy as np
import pytest

from flexus.app import templates
from flexus.core.design import en1993, runs
from flexus.core.design.lengths import survey
from flexus.core.design.runs import (ALONG, CLASSES, POINTS, Forces, Runs, acting,
                                      spans)
from flexus.core.design.steel import KINDS
from flexus.core.model.design import Design
from flexus.core.model.loads import LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import (MaterialDef, MemberDef, MemberDesign, Project, SectionDef)
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.mesh import build_mesh, with_loads

MOVES = ("ux", "uy", "uz")
ALL = (*MOVES, "rx", "ry", "rz")
SECTIONS = {
    "IPE 300": SectionDef("i", {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015}),
    "RHS": SectionDef("box", {"h": 0.2, "b": 0.1, "t": 0.008}, made="hot"),
    "Lying": SectionDef("box", {"h": 0.1, "b": 0.2, "t": 0.008}, made="hot"),
    "CHS": SectionDef("pipe", {"d": 0.2, "t": 0.008}, made="hot"),
}


def new_project(cases=1):
    project = Project()
    project.settings.elements_per_member = 1
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3))
    for name, section in SECTIONS.items():
        project.add_section(name, SectionDef(section.shape, dict(section.params),
                                             made=section.made))
    while len(project.load_cases) < cases:
        project.add_load_case(LoadCase(f"Case {len(project.load_cases) + 1}"))
    return project


def solve(project, factors=None):
    """The Forces in a project's members under each of its load cases, or in the combinations of
    them that the columns of ``factors`` are; and the StaticResults of the cases."""
    project.settings.elements_per_member = 1
    mesh = build_mesh(project, loaded=False)
    models = [with_loads(project, mesh, {lid: 1.0}).model for lid in project.load_cases]
    cases = solve_cases(models)
    factors = np.eye(len(models)) if factors is None else np.asarray(factors, dtype=float)
    return (Forces(cases.ends[:, :6] @ factors, cases.w @ factors, cases.lengths),
            [model.solve_static() for model in models], mesh)


# ---- the forces along members ------------------------------------------------------------------

def test_the_forces_are_those_of_the_static_analysis():
    project = templates.EXAMPLES["Footbridge 36 m"]()
    forces, results, mesh = solve(project)
    rows = np.arange(0, len(project.members), 7)
    x = np.linspace(0, 1, 5)[None, :, None] * forces.lengths[rows][:, None, None]
    found = forces.at(rows, np.repeat(x, len(results), axis=2))
    ids = list(project.members)
    for case, result in enumerate(results):
        for place, row in enumerate(rows):
            theirs = result.internal_forces(mesh.elements[ids[row]][0], 5)
            for name in ("N", "Vy", "Vz", "T", "My", "Mz"):
                assert found[name][place, :, case] == pytest.approx(theirs[name], abs=1.0), name


def random_forces(rng, members=30, combinations=4):
    lengths = rng.uniform(1, 9, members)
    loads = rng.normal(size=(members, 3, combinations)) * rng.choice([0, 1e3, 1e4], (members, 1, 1))
    starts = rng.normal(size=(members, 6, combinations)) * 1e4
    return Forces(starts, loads, lengths)


def test_the_largest_forces_are_found_between_the_ends_too():
    forces = random_forces(np.random.default_rng(1))
    rows = np.arange(len(forces.lengths))
    dense = np.linspace(0, 1, 2001)[None, :, None] * forces.lengths[:, None, None]
    along = forces.at(rows, np.broadcast_to(dense, (len(rows), 2001, 4)))
    pressed, pulled, bent = forces.largest()
    assert pressed == pytest.approx(np.maximum(-along["N"], 0).max(axis=1))
    assert pulled == pytest.approx(np.maximum(along["N"], 0).max(axis=1))
    for axis, name in enumerate(("My", "Mz")):
        most = np.abs(along[name]).max(axis=1)
        assert (bent[:, axis] >= most - 1e-6).all()
        assert bent[:, axis] == pytest.approx(most, rel=1e-5)
        # The places where sections are checked have it among them.
        places = forces.at(rows, forces.places(rows))[name]
        assert np.abs(places).max(axis=1) == pytest.approx(bent[:, axis])


def test_the_forces_at_one_place_of_each_member_in_one_combination():
    rng = np.random.default_rng(2)
    forces = random_forces(rng)
    rows, k = rng.integers(30, size=50), rng.integers(4, size=50)
    x = rng.uniform(size=50) * forces.lengths[rows]
    every = forces.at(rows, np.broadcast_to(x[:, None, None], (50, 1, 4)))
    for name, values in forces.at(rows, x, k).items():
        assert values.tolist() == every[name][np.arange(50), 0, k].tolist(), name


def test_a_member_that_bows_has_more_shear_than_goes_with_its_moments():
    """By what ``shears`` has, whichever way its shear goes, and the rest stays as it is."""
    rng = np.random.default_rng(8)
    plain, more = random_forces(rng), rng.uniform(0, 2e3, (30, 2, 4))
    bowed, rows = Forces(plain.starts, plain.loads, plain.lengths, more), np.arange(30)
    x = plain.places(rows)
    before, after = plain.at(rows, x), bowed.at(rows, x)
    for axis, name in enumerate(("Vy", "Vz")):
        assert np.abs(after[name]) == pytest.approx(np.abs(before[name]) + more[:, None, axis])
        assert (after[name] * before[name] >= 0).all()
        one = bowed.only([1, 3]).at(rows, x[..., [1, 3]])[name]
        assert (one == after[name][..., [1, 3]]).all()
        k = rows % 4
        assert (bowed.at(rows, x[rows, 7, k], k)[name] == after[name][rows, 7, k]).all()
    for name in ("N", "T", "My", "Mz"):
        assert (after[name] == before[name]).all()


def test_where_the_moments_cross_over():
    """Against every 2,000th of the lengths: once, twice or never about each axis."""
    forces = random_forces(np.random.default_rng(3), 200)
    rows = np.arange(200)
    dense = np.linspace(0, 1, 2001)[None, :, None] * forces.lengths[:, None, None]
    along = forces.at(rows, np.broadcast_to(dense, (200, 2001, 4)))
    crossings = forces.crossings(rows)
    assert crossings.shape == (200, 4, 4)
    left = forces.at(rows, crossings)
    for axis, name in enumerate(("My", "Mz")):
        its, inside = slice(2 * axis, 2 * axis + 2), crossings[:, 2 * axis:2 * axis + 2] > 0
        changes = (np.sign(along[name][:, 1:]) != np.sign(along[name][:, :-1])).sum(axis=1)
        assert inside.sum(axis=1).tolist() == changes.tolist()
        assert set(np.unique(changes)) == {0, 1, 2}
        most, size = np.abs(along[name]).max(axis=1, keepdims=True), np.abs(left[name][:, its])
        assert (size < 1e-5 * most)[inside].all()


def test_a_moment_is_nowhere_quite_nothing_in_a_member_that_it_bends():
    """One member is on a pin at its start, a moment goes through 0 in the next, 2 m on, and nothing
    bends the last. In a second combination nothing bends any of them."""
    starts, rows = np.zeros((3, 6, 2)), np.arange(3)
    starts[0, 2, 0], starts[1, 2, 0], starts[1, 4, 0] = 1e3, 1e3, -2e3
    forces, x = Forces(starts, np.zeros((3, 3, 2)), np.full(3, 5.0)), np.array([0.0, 2.0, 2.0])
    found = forces.at(rows, np.broadcast_to(x[:, None, None], (3, 1, 2)))
    assert (found["My"][:2, 0, 0] > 0).all() and found["My"].max() < 1e-3
    assert not found["My"][2].any() and not found["My"][:, :, 1].any() and not found["Mz"].any()
    for k in range(2):
        first = np.full(3, k)
        assert forces.at(rows, x, first)["My"].tolist() == found["My"][:, 0, k].tolist()
        alone = forces.only(k).at(rows, x[:, None, None])["My"]
        assert alone.ravel().tolist() == found["My"][:, 0, k].tolist()


def test_what_is_only_rounding_counts_as_nothing():
    starts, loads = np.zeros((2, 6, 1)), np.zeros((2, 3, 1))
    starts[0, 0], starts[1, 0], starts[1, 4] = 1e6, 1e-6, 1e-7
    forces = Forces(starts, loads, np.array([5.0, 5.0]))
    pressed, pulled, bent = forces.largest()
    assert pressed.ravel().tolist() == [1e6, 0.0] and not pulled.any() and not bent.any()
    found = forces.at(np.array([1]), np.zeros((1, 1, 1)))
    assert not any(values.any() for values in found.values())


# ---- the moments along runs --------------------------------------------------------------------

def beam_in_pieces(rng, quarter_turns, section="IPE 300", tidy=False, cantilever=None):
    """A level beam in several pieces, some of whose joints are held sideways, up and down, both
    ways or not at all, under two cases of loads. Each piece is drawn either way round, and rolled
    by some of the ``quarter_turns``; or if ``tidy``, all from one end to the other and upright."""
    project = new_project(2)
    pieces = int(rng.integers(1, 7))
    x = np.concatenate([[0.0], np.cumsum(rng.uniform(0.8, 3.0, pieces))])
    direction = rng.uniform(0, 2 * np.pi)
    way = np.array([np.cos(direction), np.sin(direction), 0.0])
    for k, at in enumerate(x, 1):
        project.add_node(k, tuple(at * way))
    if cantilever is None:
        cantilever = rng.random() < 0.3
    project.add_support(1, ALL)
    if not cantilever:
        project.add_support(pieces + 1, MOVES)
    if abs(way[0]) > 0.3 and abs(way[1]) > 0.3:  # a support along X or Y holds it sideways too
        for k in range(2, pieces + 1):
            held = [("uz",), ("ux", "uy"), MOVES, ()][int(rng.integers(4))]
            if held:
                project.add_support(k, held)
    for k in range(1, pieces + 1):
        turn, back = float(rng.choice(quarter_turns)), rng.random() < 0.5
        start, end = (k + 1, k) if back and not tidy else (k, k + 1)
        project.add_member(k, MemberDef(start, end, section, "Steel", roll=0.0 if tidy else turn))
    for case in (1, 2):
        for k in range(1, pieces + 1):
            wx, wy, wz = (float(v) for v in rng.normal(size=3) * 5e3)
            project.add_member_load(k, MemberLoad(wx, wy, wz), case)
        for k in range(1, pieces + 2):
            fx, fy, fz, mx, my, mz = (float(v) for v in rng.normal(size=6) * 1e4)
            project.add_node_load(k, NodeLoad(fx, fy, fz, mx, my, mz), case)
    return project


def pushed(project, mesh, results, case, way, at):
    """The moment (a vector) that the part of the beam beyond the point ``at`` along ``way`` puts on
    the part before it."""
    for mid, member in project.members.items():
        start, end = (float(np.dot(project.nodes[n], way)) for n in (member.start, member.end))
        if min(start, end) - 1e-9 <= at <= max(start, end) + 1e-9:
            element = mesh.elements[mid][0]
            axes, _ = mesh.model.beam_axes(element)
            result = results[case]
            f, w = result.end_forces(element), result._model._beam_loads.get(element, np.zeros(3))
            x = abs(at - start)
            my = -(f[4] + x * f[2] + w[2] * x**2 / 2)
            mz = -(f[5] - x * f[1] - w[1] * x**2 / 2)
            return np.sign(end - start) * (my * axes[1] + mz * axes[2])
    raise AssertionError("not on the beam")


@pytest.mark.parametrize("seed", range(12))
def test_the_moments_along_a_run_are_those_of_one_long_member(seed):
    """Whichever way round its pieces are, and rolled by any quarter turns: against the moment
    vector at each point, about the member's own axis and as it has it itself."""
    rng = np.random.default_rng(seed)
    project = beam_in_pieces(rng, (0, 90, 180, 270), "RHS")
    forces, results, mesh = solve(project)
    lengths = survey(project)
    along = Runs(lengths)
    rows = np.arange(len(project.members))
    way = np.array(project.nodes[2]) - np.array(project.nodes[1])
    way /= np.linalg.norm(way)
    for which in range(3):
        letter = "yz"[which] if which < 2 else None
        for axis in range(2):
            found = along.moments(forces, rows, np.full(len(rows), which), axis)
            assert found.shape == (len(rows), POINTS, 2)
            forward = along.forward(rows, np.full(len(rows), which))
            for row, mid in enumerate(lengths.ids):
                member = project.members[mid]
                run = lengths.run(mid, letter) if letter else None
                ends = run.ends if run else (member.start, member.end)
                assert along.length[along.of[row, which]] == pytest.approx(
                    run.found if run else lengths.own[row])
                axes, _ = mesh.model.beam_axes(mesh.elements[mid][0])
                own = float(np.sign(axes[0] @ way))
                on = own if forward[row] else -own  # which way the run goes along the beam
                at = sorted((float(np.dot(project.nodes[n], way)) for n in ends),
                            reverse=on < 0)
                size = np.abs(found[row]).max()
                for point in range(0, POINTS, 8):
                    place = at[0] + (at[1] - at[0]) * ALONG[point]
                    for case in range(2):
                        wanted = own * (pushed(project, mesh, results, case, way, place)
                                        @ axes[1 + axis])
                        got = found[row, point, case]
                        # At a joint, a moment may act on it, and either side is right.
                        joint = min(abs(place - np.dot(xyz, way)) for xyz in project.nodes.values())
                        if joint > 1e-6:
                            assert got == pytest.approx(wanted, abs=1e-6 * size + 1e-3)


def checked(project, **design):
    """The checks of every member of a project against buckling in each of its load cases, by key,
    with a row to each."""
    forces, _, _ = solve(project)
    lengths = survey(project)
    along = Runs(lengths)
    held = spans(project, lengths, along)
    sections = [project.sections[member.section] for member in project.members.values()]
    material = project.materials["Steel"]
    steel = en1993.Steel.of(KINDS[sections[0].shape], [
        (section, 355e6, 355e6, material.E, material.nu) for section in sections])
    rows, design = np.arange(len(project.members)), Design("en-1993", **design)
    places = en1993.places(steel, forces, rows, held.strong, design)
    here = en1993.sections(steel, forces.at(rows, places), held.strong, design)
    used = [np.where(here.cls > better, here.used, 0.0).max(axis=1) for better in range(CLASSES)]
    acts = acting(forces, forces.largest(), along, held, rows, np.array(used))
    found = en1993.members(steel, acts, design)
    return {check.key: getattr(found, check.key) for check in en1993.CHECKS if check.whole}, held


@pytest.mark.parametrize("seed", range(16))
def test_a_beam_is_checked_the_same_however_its_pieces_are_drawn(seed):
    for section, turns in (("IPE 300", (0, 180)), ("RHS", (0, 180)), ("CHS", (0, 90, 180, 270))):
        drawn = beam_in_pieces(np.random.default_rng(seed), turns, section)
        tidy = beam_in_pieces(np.random.default_rng(seed), turns, section, tidy=True)
        for design in (dict(), dict(lateral="rolled", interaction="A")):
            (one, held), (other, plain) = checked(drawn, **design), checked(tidy, **design)
            if section == "CHS":  # a quarter turn makes its y what was its z
                quarter = [member.roll % 180 != 0 for member in drawn.members.values()]
                one, held.length[quarter] = turned(one, quarter), held.length[quarter][:, ::-1]
            # Where along it the class of an IPE changes is found by halving, from one end.
            near = 1e-4 if section == "IPE 300" else 1e-6
            for key, wanted in other.items():
                assert one[key] == pytest.approx(wanted, rel=near, abs=1e-9), (section, key)
            assert held.free.tolist() == plain.free.tolist()
            assert held.length == pytest.approx(plain.length)


def turned(found, rows):
    """The checks ``found``, with those about y and about z changed for each other in ``rows``."""
    others = {check.key: check.other or check.key for check in en1993.CHECKS}
    return {key: np.where(np.array(rows)[:, None], found[others[key]], values)
            for key, values in found.items()}


def test_a_box_on_its_side_is_checked_as_one_turned_a_quarter():
    for seed in range(8):
        upright = beam_in_pieces(np.random.default_rng(seed), (90,), "RHS")
        lying = beam_in_pieces(np.random.default_rng(seed), (0,), "Lying")
        (one, _), (other, held) = checked(upright), checked(lying)
        assert (held.strong == 1).all()
        for key, wanted in other.items():
            assert one[key] == pytest.approx(wanted, rel=1e-6, abs=1e-9), key


@pytest.mark.parametrize("seed", range(6))
def test_the_moments_along_a_part_of_a_run_are_those_of_that_part(seed):
    project = beam_in_pieces(np.random.default_rng(seed), (0, 90, 180))
    forces, _, _ = solve(project)
    along = Runs(survey(project))
    rows = np.arange(len(project.members))
    for which in range(2):
        column = np.full(len(rows), which)
        whole = along.length[along.of[rows, column]]
        for axis in range(2):
            all_of_it = along.moments(forces, rows, column, axis)
            half = along.moments(forces, rows, column, axis, whole / 4, whole / 2)
            quarter = (POINTS - 1) // 4
            close = 1e-6 * np.abs(all_of_it).max() + 1e-3
            assert half[:, ::2] == pytest.approx(all_of_it[:, quarter:3 * quarter + 1], abs=close)


@pytest.mark.parametrize("seed", range(6))
def test_the_largest_moment_along_a_part_of_a_run_is_exact(seed):
    """A load at a joint makes a peak there, which can be between two points of the diagram."""
    rng = np.random.default_rng(seed)
    project = beam_in_pieces(rng, (0, 90, 180))
    forces, _, _ = solve(project)
    along, rows = Runs(survey(project)), np.arange(len(project.members))
    for which in range(2):
        column = np.full(len(rows), which)
        whole = along.length[along.of[rows, column]]
        start = whole * rng.uniform(0, 0.6, len(rows))
        over = (whole - start) * rng.uniform(0.1, 1.0, len(rows))
        for axis in range(2):
            most = along.most(forces, rows, column, axis, start, over)
            close = 1e-6 * most.max() + 1e-3
            # The points of the whole part, and those of 80 pieces of it.
            for pieces in (1, 80):
                seen = np.max([np.abs(along.moments(
                    forces, rows, column, axis, start + over * k / pieces, over / pieces)).max(
                        axis=1) for k in range(pieces)], axis=0)
                assert (most >= seen - close).all()
            assert most == pytest.approx(seen, rel=5e-3, abs=close)


def cantilever(pieces, away=True, section="IPE 500", **typed):
    """A beam that sticks out 3 m from what holds it, in so many pieces drawn away from there or
    towards it, with a load at its tip and one all along it, and ``typed`` of each piece."""
    project = new_project()
    project.add_section("IPE 500", SectionDef("i", {
        "h": 0.5, "b": 0.2, "tw": 0.0102, "tf": 0.016, "r": 0.021}))
    for k in range(pieces + 1):
        project.add_node(k + 1, (3.0 * k / pieces, 0, 0))
        if k:
            ends = (k, k + 1) if away else (k + 1, k)
            project.add_member(k, MemberDef(*ends, section, "Steel"))
            project.add_member_load(k, MemberLoad(wz=-1e4), 1)
            if typed:
                project.set_member_design(k, MemberDesign(**typed))
    project.add_support(1, ALL)
    project.add_node_load(pieces + 1, NodeLoad(fz=-6e4), 1)
    return project


@pytest.mark.parametrize("typed", [
    {}, dict(length_lt=3.0), dict(length_z=6.0, k_z=1.0), dict(length_z=3.0, k_z=2.0),
    dict(length_z=4.4, k_z=1.0)])
def test_a_cantilever_turns_over_the_same_whatever_is_typed_and_however_it_is_drawn(typed):
    plain, _ = checked(cantilever(1))
    for pieces in (1, 2, 3):
        for away in (True, False):
            found, held = checked(cantilever(pieces, away, **typed))
            assert held.free.all() and held.known[:, 2].all() and not held.beyond.any()
            assert found["lateral"][:, 0] == pytest.approx(plain["lateral"][0, 0], rel=1e-6)
    # A tip that a support holds is another matter.
    project = cantilever(2, **typed)
    project.add_support(3, ("uy",))
    found, held = checked(project)
    assert not held.free.any() and found["lateral"][0, 0] < 0.9 * plain["lateral"][0, 0]


@pytest.mark.parametrize("typed", [dict(length_z=2.95), dict(length_lt=2.95), dict(length_z=3.1)])
def test_a_cantilevers_length_that_is_typed_a_little_off_is_still_a_cantilevers(typed):
    """Its moments are then those along as much of it, around each piece, as the length has."""
    plain, _ = checked(cantilever(2))
    found, held = checked(cantilever(2, **typed))
    assert held.free.all() and held.known[:, 2].all()
    assert found["lateral"][:, 0] == pytest.approx(plain["lateral"][:, 0], rel=0.025)
    assert found["lateral"].max() > 0.99 * plain["lateral"].max()


@pytest.mark.parametrize("away", [True, False])
def test_the_peak_at_a_joint_counts_along_a_typed_length_of_a_cantilever(away):
    """40 kN at its tip and twice that the other way at half of its 3 m: there is no moment at its
    root then, and 60 kN m at the joint, which is no point of the diagram along 2.1 m."""
    project = cantilever(2, away, length_lt=2.1)
    for k in (1, 2):
        project.delete_member_load(k, 1)
    project.update_node_load(3, 3, NodeLoad(fz=-4e4), 1)
    project.add_node_load(2, NodeLoad(fz=8e4), 1)
    forces, _, _ = solve(project)
    lengths = survey(project)
    along = Runs(lengths)
    held, largest = spans(project, lengths, along), forces.largest()
    acts = acting(forces, largest, along, held, np.arange(2))
    assert held.free.all() and held.over == pytest.approx(2.1)
    assert np.abs(acts.along_lateral).max() < 59.9e3
    assert acts.My[:, 2] == pytest.approx(60e3)


# ---- which lengths are known -------------------------------------------------------------------

def line_of_three(**typed):
    """A beam of three 3 m pieces along X, held at its ends alone, with ``typed`` of member 2."""
    project = new_project()
    for k in range(4):
        project.add_node(k + 1, (3.0 * k, 0, 0))
        if k:
            project.add_member(k, MemberDef(k, k + 1, "IPE 300", "Steel"))
    project.add_support(1, (*MOVES, "rx"))
    project.add_support(4, MOVES)
    project.add_member_load(2, MemberLoad(wz=-1e4), 1)
    if typed:
        project.set_member_design(2, MemberDesign(**typed))
    lengths = survey(project)
    return project, lengths, Runs(lengths)


def test_a_length_that_was_found_goes_with_its_run():
    project, lengths, along = line_of_three()
    held = spans(project, lengths, along)
    assert held.known.all() and held.which.tolist() == [[0, 1, 1]] * 3
    assert held.length == pytest.approx(np.full((3, 2), 9.0)) and not held.sways.any()
    assert held.lateral.tolist() == [9.0] * 3 and held.turns.all() and not held.free.any()
    assert len({*along.of[:, 0]}) == 1 and along.length[along.of[0, 0]] == pytest.approx(9.0)


@pytest.mark.parametrize("typed, which, known", [
    (dict(length_z=3.0), [0, 2, 2], [True, True, True]),       # the member's own
    (dict(length_z=9.05), [0, 1, 1], [True, True, True]),      # the run's, near enough
    (dict(length_z=4.5), [0, 2, 2], [True, False, False]),     # neither
    (dict(length_lt=3.0), [0, 1, 2], [True, True, True]),
    (dict(length_lt=0.0), [0, 1, 2], [True, True, False]),
    (dict(length_y=4.0), [2, 1, 1], [False, True, True]),
    (dict(k_z=0.7), [0, 1, 1], [True, True, True])])
def test_a_typed_length_is_the_runs_the_members_own_or_unknown(typed, which, known):
    project, lengths, along = line_of_three(**typed)
    held = spans(project, lengths, along)
    assert held.which[1].tolist() == which and held.known[1].tolist() == known
    assert held.which[0].tolist() == [0, 1, 1] and held.known[0].all()


@pytest.mark.parametrize("typed, start, over, beyond", [
    ({}, 0.0, 9.0, False), (dict(length_z=9.05), 0.0, 9.0, False),
    (dict(length_z=3.0), 3.0, 3.0, False), (dict(length_lt=2.0), 3.0, 3.0, False),
    (dict(length_z=4.5), 2.25, 4.5, True), (dict(length_lt=8.0), 0.5, 8.0, True),
    (dict(length_lt=20.0), 0.0, 9.0, True)])
def test_the_part_of_the_run_that_a_typed_length_goes_by(typed, start, over, beyond):
    """As much of it around the member as the length has, and at least the member itself."""
    project, lengths, along = line_of_three(**typed)
    held = spans(project, lengths, along)
    assert (held.start[1], held.over[1]) == pytest.approx((start, over))
    assert held.run.tolist() == [1, 1, 1] and held.beyond.tolist() == [False, beyond, False]


@pytest.mark.parametrize("typed", [dict(length_lt=8.86), dict(length_z=8.86), dict(length_lt=9.1)])
def test_a_load_at_a_joint_counts_at_its_height_along_a_typed_length_too(typed):
    """On the top flange of a beam in three pieces, whose lengths are typed a little off."""
    ratios = []
    for its in ({}, typed):
        project, _, _ = line_of_three()
        project.load_cases[1].member_loads.clear()
        for node in (2, 3):
            project.add_node_load(node, NodeLoad(fz=-3e4), 1)
        for mid in project.members if its else ():
            project.set_member_design(mid, MemberDesign(**its))
        found, held = checked(project)
        assert held.beyond.all() == bool(its)
        ratios.append(found["lateral"][:, 0].max())
    assert ratios[1] >= 0.98 * ratios[0]


def test_k_counts_in_the_lengths_but_not_in_that_for_turning_over():
    project, lengths, along = line_of_three(k_z=1.2, k_y=0.5)
    held = spans(project, lengths, along)
    assert held.length[1] == pytest.approx([4.5, 10.8]) and held.lateral[1] == pytest.approx(9.0)
    assert held.sways[1].tolist() == [False, True]


def test_where_the_loads_act():
    project, lengths, along = line_of_three()
    assert spans(project, lengths, along).sides.tolist() == [[1.0, 0.0]] * 3
    for place, side in (("top", 1.0), ("centre", 0.0), ("bottom", -1.0)):
        project, lengths, along = line_of_three(loads_at=place)
        assert spans(project, lengths, along).sides[1].tolist() == [side, side]
    # Upside down, its top flange is the one that its own z points away from.
    project.members[2].roll = 180.0
    assert spans(project, survey(project), along).sides[1].tolist() == [1.0, 1.0]
    project.members[1].roll = 90.0  # flat, neither flange is on top: whichever is the worse
    assert spans(project, survey(project), along).sides[0].tolist() == [1.0, -1.0]


def test_a_load_that_lifts_a_beam_counts_at_its_shear_centre():
    """Unless someone says otherwise, the load is taken where it is the worse of the top flange and
    the shear centre."""
    project, _, _ = line_of_three()
    down, _ = checked(project)
    project.load_cases[1].member_loads[2] = MemberLoad(wz=1e4)
    up, _ = checked(project)
    project.set_member_design(2, MemberDesign(loads_at="centre"))
    centre, _ = checked(project)
    assert down["lateral"][1, 0] > 1.1 * up["lateral"][1, 0]
    assert up["lateral"][1, 0] == pytest.approx(centre["lateral"][1, 0])


def test_a_ring_is_checked_member_by_member():
    """A ring that nothing holds has no ends that its moments could be read between: each of its
    members is looked at alone, and the length that it is said to have is none that is known."""
    project = new_project()
    many = 40
    for k in range(many):
        angle = 2 * np.pi * k / many
        project.add_node(k + 1, (3 * np.cos(angle), 3 * np.sin(angle), 0.0))
    for k in range(many):
        project.add_member(k + 1, MemberDef(k + 1, (k + 1) % many + 1, "IPE 300", "Steel"))
    lengths = survey(project)
    assert (lengths.held[:, 1] == runs.RING).all()
    along = Runs(lengths)
    held = spans(project, lengths, along)
    assert (held.which[:, 1:] == 2).all() and not held.known[:, 1:].any()
    assert along.of[:, 1].tolist() == list(range(many))
    # One that lies alone, between two points that hold it, is what it is.
    project.set_member_design(1, MemberDesign(length_y=lengths.own[0], length_z=lengths.own[0]))
    lengths = survey(project)
    held = spans(project, lengths, Runs(lengths))
    assert held.known[0, :2].all() and not held.known[1:, 1].any()


def test_the_example_frames_have_runs_that_agree_with_their_lengths():
    for name in ("Footbridge 36 m", "Office frame", "Transmission tower 34 m"):
        project = templates.EXAMPLES[name]()
        lengths = survey(project)
        along = Runs(lengths)
        for axis in range(2):
            ring = (lengths.held[:, axis] == runs.RING).any(axis=1)
            assert along.length[along.of[~ring, axis]] == pytest.approx(lengths.found[~ring, axis])
        assert along.length[along.of[:, 2]] == pytest.approx(lengths.own)


def test_the_worst_class_where_a_section_is_used_the_most_counts():
    """Of all the places along a length that a member buckles over, those used within a thousandth
    of the most say which class it is of there."""
    rng, found = np.random.default_rng(5), set()
    for project in (templates.EXAMPLES["Office frame"](), beam_in_pieces(rng, (0, 90), "RHS")):
        forces, _, _ = solve(project)
        lengths = survey(project)
        along = Runs(lengths)
        held, rows = spans(project, lengths, along), np.arange(len(lengths.ids))
        # Three places in each member, how much each is used, and the class it is of there.
        size = (3, len(rows), forces.starts.shape[2])
        use = rng.choice([0.0, 0.5, 0.998, 0.9995, 1.0], size, p=[0.5, 0.2, 0.1, 0.1, 0.1])
        classes = rng.integers(1, CLASSES + 1, size)
        used = np.array([np.where(classes > better, use, 0.0).max(axis=0)
                         for better in range(CLASSES)])
        cls = acting(forces, forces.largest(), along, held, rows, used).cls
        for row, mid in enumerate(lengths.ids):
            for column, axis in enumerate((held.strong[row], 1 - held.strong[row])):
                those = sorted({member for member, _, _ in lengths.steps(mid, "yz"[axis])})
                for k in range(size[2]):
                    its, its_class = use[:, those, k], classes[:, those, k]
                    near = its_class[(its >= 0.999 * its.max()) & (its > 0)]
                    # It is 1 where nothing acts.
                    assert cls[row, column, k] == near.max(initial=1)
                    found.add(int(cls[row, column, k]))
        assert acting(forces, forces.largest(), along, held, rows).cls is None
    assert found == {1, 2, 3, 4}


def test_the_largest_along_a_run_is_that_of_its_members():
    project = templates.EXAMPLES["Office frame"]()
    forces, _, _ = solve(project)
    lengths = survey(project)
    along = Runs(lengths)
    pressed, _, bent = forces.largest()
    rows = np.arange(len(lengths.ids))
    for which, letter in enumerate("yz"):
        for axis in range(2):
            most = along.largest(bent, rows, np.full(len(rows), which), axis)
            squeezed = along.largest(pressed, rows, np.full(len(rows), which), axis)
            for row, mid in enumerate(lengths.ids):
                steps = lengths.steps(mid, letter)
                own = next(about for member, _, about in steps if member == row)
                wanted = np.max([bent[member, about if own == axis else 1 - about]
                                 for member, _, about in steps], axis=0)
                assert most[row] == pytest.approx(wanted)
                assert squeezed[row] == pytest.approx(
                    np.max([pressed[member] for member, _, _ in steps], axis=0))

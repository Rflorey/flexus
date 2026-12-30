"""Deflected shapes between the nodes, from the element's own shape functions
(flexus.fea.shapes).

A member split into many elements gives its true deflected shape at their nodes, since the
element is exact under end loads and uniform member loads. One element per member, sampled
with its shape functions, must land on them. A planar frame holds every node of a split
member in its plane, so it is drawn as one. Closed-form beams check the parts one at a
time. These need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import pickle
from pathlib import Path

import numpy as np
import pytest

from flexus import Model, Section
from flexus.core import geometry, jobs
from flexus.core.geometry import local_axes
from flexus.core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad, Project,
                                       SectionDef)
from flexus.fea.mesh import build_mesh
from flexus.fea.shapes import BeamTable, local_axes_many, sample_table
from flexus.io import native_json

from conftest import E, G, MAT, SEC

V1 = Path(__file__).parent / "data" / "projects" / "v1"
#: The desktop app's five examples, then the files with end releases, shear beams, rolled
#: sections, and loads in local axes (tests/data/README.md).
V1_FILES = ["cantilever", "simply_supported", "portal_frame", "column", "space_frame",
            "releases_and_moments", "shear_roll_inclined"]
FINE = 40  # elements per member in the true shape
L = 3.0    # the length of the beams built here
#: A deep I section on a short beam: it shears a lot, and differently in each plane (the web
#: takes shear along z, the flanges along y), so mixing the planes up shows.
I_SECTION = Section(A=0.0116, Iy=1.6e-4, Iz=1.2e-5, J=2e-7, Asy=0.007, Asz=0.0035)


def released_shear_frame():
    """Shear beams with released ends, rolled and inclined, under member loads in local and
    global axes, self-weight and a node load: what no v1 file has together."""
    p = Project(title="Released shear frame")
    p.add_material("steel", MaterialDef(E=200e9, nu=0.3, rho=7850.0))
    p.add_section("deep", SectionDef("rectangle", {"b": 0.12, "h": 0.4}))
    p.add_section("tube", SectionDef("pipe", {"d": 0.25, "t": 0.012}))
    for nid, xyz in {1: (0.0, 0.0, 0.0), 2: (0.0, 0.0, 3.0), 3: (4.0, 1.0, 3.5),
                     4: (4.5, 1.0, 0.0), 5: (8.0, -0.5, 3.0)}.items():
        p.add_node(nid, xyz)
    p.add_member(1, MemberDef(1, 2, "tube", "steel", shear=True))
    p.add_member(2, MemberDef(2, 3, "deep", "steel", roll=20.0, releases="start", shear=True))
    p.add_member(3, MemberDef(4, 3, "deep", "steel", roll=-10.0, releases="end", shear=True))
    p.add_member(4, MemberDef(3, 5, "deep", "steel", roll=35.0, releases="both", shear=True))
    for nid in (1, 4, 5):
        p.add_support(nid, ("ux", "uy", "uz", "rx", "ry", "rz"))
    p.add_member_load(2, MemberLoad(wx=800.0, wy=-1500.0, wz=-6000.0, axes="local"))
    p.add_member_load(3, MemberLoad(wx=300.0, wy=900.0, axes="local"))
    p.add_member_load(4, MemberLoad(wx=500.0, wy=2000.0, wz=-9000.0, axes="global"))
    p.add_node_load(2, NodeLoad(fx=4000.0, fy=-2500.0, mz=1500.0))
    p.self_weight = True
    return p


def held_planar_frame():
    """A planar frame with sections at an angle to the plane, released ends, a shear column
    and loads out of the plane, which planar frame mode ignores: with one element per
    member, only the nodes hold the members in the plane."""
    p = Project(title="Held planar frame")
    p.settings.planar = True
    p.add_material("steel", MaterialDef(E=200e9, nu=0.3, rho=7850.0))
    p.add_section("deep", SectionDef("rectangle", {"b": 0.12, "h": 0.4}))
    for nid, xyz in {1: (0.0, 0.0, 0.0), 2: (0.0, 0.0, 3.0), 3: (4.0, 0.0, 3.5),
                     4: (6.5, 0.0, 0.0)}.items():
        p.add_node(nid, xyz)
    p.add_member(1, MemberDef(1, 2, "deep", "steel", shear=True))
    p.add_member(2, MemberDef(2, 3, "deep", "steel", roll=30.0, releases="start"))
    p.add_member(3, MemberDef(4, 3, "deep", "steel", roll=-65.0, releases="end"))
    for nid in (1, 4):
        p.add_support(nid, ("ux", "uy", "uz", "rx", "ry", "rz"))
    p.add_member_load(1, MemberLoad(wx=1500.0, wy=800.0, axes="global"))
    p.add_member_load(2, MemberLoad(wx=500.0, wy=2000.0, wz=-8000.0, axes="global"))
    p.add_member_load(3, MemberLoad(wx=-300.0, wy=-1200.0, wz=900.0, axes="local"))
    p.add_node_load(2, NodeLoad(fx=3000.0, fy=-2000.0, my=1500.0))
    p.self_weight = True
    return p


PROJECTS = {stem: (lambda stem=stem: native_json.load(V1 / f"{stem}.json"))
            for stem in V1_FILES}
PROJECTS["released_shear_frame"] = released_shear_frame
PROJECTS["held_planar_frame"] = held_planar_frame


def solved(project, elements_per_member):
    """A project's analysis mesh and static result, with its members split this finely."""
    project.settings.elements_per_member = elements_per_member
    mesh = build_mesh(project)
    return mesh, mesh.model.solve_static()


@pytest.mark.parametrize("name", list(PROJECTS))
def test_one_element_lands_on_the_nodes_of_forty(name):
    """Hermite or shear-beam functions, the load term and the end rotations recovered at
    releases are exact for this element, so they land on the fine nodes to 1e-8 of the
    largest movement. (Under 1e-9 when this was written: what is left is rounding in the
    fine solve, which grows with the number of elements.) A planar frame is drawn as one,
    held in its plane as its split members are, so nothing leaves the plane."""
    fine_mesh, fine = solved(PROJECTS[name](), FINE)
    project = PROJECTS[name]()
    mesh, coarse = solved(project, 1)
    table = BeamTable.from_model(mesh.model, [mesh.elements[mid][0] for mid in mesh.elements],
                                 planar=project.settings.planar)
    base, move = sample_table(table, table.movements(coarse.displacements), FINE + 1)
    peak = max(np.linalg.norm(v[:3]) for v in fine.displacements.values())
    for k, mid in enumerate(mesh.elements):
        chain = fine_mesh.chains[mid]
        truth = np.array([fine.displacements[n][:3] for n in chain])
        assert np.abs(move[k] - truth).max() < 1e-8 * peak, f"member {mid}"
        where = np.array([fine_mesh.model.nodes[n] for n in chain])
        assert np.allclose(base[k], where, rtol=0, atol=1e-12), f"member {mid}"
    if project.settings.planar:
        assert np.abs(move[:, :, 1]).max() <= 1e-15 * peak


def straight_beam(count, section=SEC, releases=((), ()), **options):
    """A beam of length L along global X, from node 0 to node ``count``, split into
    ``count`` elements. ``releases`` are the start's and the end's."""
    model = Model()
    for i in range(count + 1):
        model.add_node(i, (L * i / count, 0.0, 0.0))
    for i in range(count):
        ends = (releases[0] if i == 0 else ()) + (releases[1] if i == count - 1 else ())
        model.add_beam(i, i, i + 1, MAT, section, releases=ends, **options)
    return model


def sampled(model, loads=True):
    """x along a model's first beam, and how far each of its FINE + 1 sample points moves
    in the model's static result."""
    table = BeamTable.from_model(model)
    moves = table.movements(model.solve_static().displacements)
    base, move = sample_table(table, moves, FINE + 1, loads)
    return base[0, :, 0], move[0]


def test_a_held_beam_moves_by_its_own_load_alone():
    """With both nodes held, the load term is all of it, across the beam (shear included)
    and along it, and it lands on a held beam of forty elements. A mode shape is drawn
    without it, so as a mode shape the same beam doesn't move at all."""
    fine = straight_beam(FINE, I_SECTION, shear=True)
    one = straight_beam(1, I_SECTION, shear=True)
    for model in (fine, one):
        model.fix(0)
        model.fix(len(model.nodes) - 1)
        for bid in model.beams:
            model.add_uniform_load(bid, wx=2e3, wy=-3e3, wz=5e3)
    result = fine.solve_static()
    truth = np.array([result.displacements[n][:3] for n in fine.nodes])
    _, move = sampled(one)
    assert np.abs(move - truth).max() < 1e-8 * np.abs(truth).max()
    assert not sampled(one, loads=False)[1].any()


def test_a_propped_cantilever_bends_by_its_load_and_released_end_alone():
    """Fixed at node 0 and pinned at node 1 by a release, so neither node moves: the curve
    comes from the load term and the end rotation recovered at the release, and is the
    textbook w x^2 (3 L^2 - 5 L x + 2 x^2) / (48 E I). Drawn as a mode shape, without its
    load, the beam doesn't move at all, since neither node does: its released end doesn't
    turn either."""
    w = 4e3
    model = straight_beam(1, releases=((), ("rz2",)))
    model.fix(0)
    model.fix(1)
    model.add_uniform_load(0, wy=w)
    x, move = sampled(model)
    expected = w * x**2 * (3 * L**2 - 5 * L * x + 2 * x**2) / (48 * E * SEC.Iz)
    assert np.abs(move[:, 1] - expected).max() < 1e-12 * expected.max()
    assert np.abs(move[:, [0, 2]]).max() < 1e-12 * expected.max()
    assert not sampled(model, loads=False)[1].any()


def test_a_bar_released_along_its_axis_stretches_under_its_own_load():
    """An end released along the beam (ux2) slides apart from its node, which is held, so
    the bar stretches as one fixed at node 0 alone: wx (2 L x - x^2) / (2 E A)."""
    wx = 7e3
    model = straight_beam(1, releases=((), ("ux2",)))
    model.fix(0)
    model.fix(1)
    model.add_uniform_load(0, wx=wx)
    x, move = sampled(model)
    expected = wx * (2 * L * x - x**2) / (2 * E * SEC.A)
    assert np.abs(move[:, 0] - expected).max() < 1e-12 * expected.max()


def test_a_hinge_turns_the_beam_end_apart_from_its_node():
    """Fixed at node 0, hinged at node 1, on a roller at node 2, with a load at the hinge:
    the left beam bends as a cantilever, its end turning apart from node 1, and the right
    one turns rigidly about the roller. No beam carries a load, so drawing the shape
    without the load terms, as for a mode, changes nothing."""
    a, force = L / 2, 8e3
    model = Model()
    for i, x in enumerate((0.0, a, 2 * a)):
        model.add_node(i, (x, 0.0, 0.0))
    model.add_beam(0, 0, 1, MAT, SEC, releases=("rz2",))
    model.add_beam(1, 1, 2, MAT, SEC)
    model.fix(0)
    model.fix(2, ("ux", "uy", "uz", "rx"))
    model.add_load(1, fy=-force)
    table = BeamTable.from_model(model)
    moves = table.movements(model.solve_static().displacements)
    base, move = sample_table(table, moves, FINE + 1)
    x = base[0, :, 0]
    cantilever = -force * x**2 * (3 * a - x) / (6 * E * SEC.Iz)
    size = np.abs(cantilever).max()
    assert np.abs(move[0, :, 1] - cantilever).max() < 1e-12 * size
    rigid = cantilever[-1] * (2 * a - base[1, :, 0]) / a
    assert np.abs(move[1, :, 1] - rigid).max() < 1e-12 * size
    assert np.array_equal(sample_table(table, moves, FINE + 1, loads=False)[1], move)


def test_a_shear_beam_bends_and_shears_between_its_nodes():
    """A cantilever of one shear beam with a load at its tip, in both planes, against
    Timoshenko beam theory: P x^2 (3 L - x) / (6 E I) + P x / (G As)."""
    py, pz = 6e3, -10e3
    model = straight_beam(1, I_SECTION, shear=True)
    model.fix(0)
    model.add_load(1, fy=py, fz=pz)
    x, move = sampled(model)
    for axis, force, inertia, area in ((1, py, I_SECTION.Iz, I_SECTION.Asy),
                                       (2, pz, I_SECTION.Iy, I_SECTION.Asz)):
        expected = force * x**2 * (3 * L - x) / (6 * E * inertia) + force * x / (G * area)
        assert np.abs(move[:, axis] - expected).max() < 1e-10 * np.abs(expected).max()


def test_a_planar_column_bends_in_the_plane_with_its_own_section():
    """A column of one shear beam in a planar frame, with no 'up', so its section's z axis
    is global Y: in the plane it bends about that axis and shears along its own y, with Iz
    and Asy. Under a load at its top and its own load across it, it is Timoshenko's
    cantilever, P x^2 (3 L - x) / (6 E I) + P x / (G As) and
    w x^2 (6 L^2 - 4 L x + x^2) / (24 E I) + w x (2 L - x) / (2 G As). Its loads out of
    the plane bear only on the hold."""
    force, w = 6e3, 2e3
    model = Model()
    model.add_node(0, (0.0, 0.0, 0.0))
    model.add_node(1, (0.0, 0.0, L))
    model.add_beam(0, 0, 1, MAT, I_SECTION, shear=True)
    model.fix(0)
    model.fix(1, ("uy", "rx", "rz"))
    model.add_load(1, fx=force, fy=-4e3)
    model.add_uniform_load(0, wx=w, wy=3e3, local=False)
    table = BeamTable.from_model(model, planar=True)
    moves = table.movements(model.solve_static().displacements)
    base, move = sample_table(table, moves, FINE + 1)
    x = base[0, :, 2]
    bending, shear = E * I_SECTION.Iz, G * I_SECTION.Asy
    expected = (force * x**2 * (3 * L - x) / (6 * bending) + force * x / shear
                + w * x**2 * (6 * L**2 - 4 * L * x + x**2) / (24 * bending)
                + w * x * (2 * L - x) / (2 * shear))
    assert np.abs(move[0, :, 0] - expected).max() < 1e-10 * expected.max()
    assert not move[0, :, 1:].any()


def propped(x):
    """E I / w times the deflection of a beam fixed at x = 0 and pinned at x = L, under its
    own uniform load w."""
    return x**2 * (3 * L**2 - 5 * L * x + 2 * x**2) / 48


def held(x):
    """The same for a beam fixed at both ends."""
    return x**2 * (L - x)**2 / 24


@pytest.mark.parametrize("along, release, shape", [("x", "ry2", propped), ("x", "rz2", held),
                                                   ("z", "rz2", propped), ("z", "ry2", held)])
def test_a_release_in_a_planar_frame_frees_a_turn_about_global_y_alone(along, release, shape):
    """A beam held at both nodes and released at one end about one of its section's axes,
    under its own load in the plane and out of it. Along X its section's y axis is global
    Y; up Z, with no 'up', its z axis is. A release about global Y makes it a propped
    cantilever in the plane. One about its other axis frees only a turn out of the plane,
    which the hold takes, so it bends as held at both ends. Nothing moves it out of the
    plane."""
    w = 4e3
    across = 2 if along == "x" else 0  # the global axis across the beam, in the plane
    model = Model()
    model.add_node(0, (0.0, 0.0, 0.0))
    model.add_node(1, (L, 0.0, 0.0) if along == "x" else (0.0, 0.0, L))
    model.add_beam(0, 0, 1, MAT, SEC, releases=(release,))
    model.fix(0)
    model.fix(1)
    model.add_uniform_load(0, wy=3e3, local=False, **{"wz" if along == "x" else "wx": w})
    table = BeamTable.from_model(model, planar=True)
    moves = table.movements(model.solve_static().displacements)
    base, move = sample_table(table, moves, FINE + 1)
    inertia = SEC.Iy if along == "x" else SEC.Iz
    expected = w * shape(np.linalg.norm(base[0] - base[0, 0], axis=1)) / (E * inertia)
    assert np.abs(move[0, :, across] - expected).max() < 1e-12 * expected.max()
    assert not np.delete(move[0], across, axis=1).any()


def test_a_planar_frame_has_no_beam_along_global_y():
    """Such a beam has no direction across it in the X–Z plane to bend in."""
    model = straight_beam(1)
    model.add_node(9, (0.0, 2.0, 0.0))
    model.add_beam(9, 0, 9, MAT, SEC)
    with pytest.raises(ValueError, match="beam 9 runs along global Y"):
        BeamTable.from_model(model, planar=True)


@pytest.mark.parametrize("stem", V1_FILES)
def test_local_axes_many_matches_local_axes(stem):
    """On every beam of the v1 files: rolled, inclined, vertical and nearly vertical
    members, with the app's 'up' for vertical ones and without. To 1e-13, not to the bit:
    another machine's BLAS can round a length differently in the last bit, and a nearly
    vertical post magnifies that about 20 times in its axes."""
    model = build_mesh(native_json.load(V1 / f"{stem}.json")).model
    table = BeamTable.from_model(model)
    for i, bid in enumerate(table.beam_ids):
        R, length = model.beam_axes(bid)
        assert np.abs(table.R[i] - R).max() <= 1e-13, f"beam {bid}"
        assert abs(table.L[i] - length) <= 1e-13 * length, f"beam {bid}"


def test_local_axes_many_gives_local_axes_defaults_at_the_vertical_limit(monkeypatch):
    """Beams within rounding of the limit where local_axes takes global Y for 'up' get
    local_axes's axes, on whichever side they fall. Rounding that differs in the last bit
    on another machine could put them on the other side, so local_axes itself works them
    out, and only them: not one at the limit with its own 'up'. A row of NaN in 'up' takes
    the default, the others their own."""
    limit = geometry.VERTICAL_LIMIT
    run = np.sqrt(1 - limit**2)
    near = [(run * (1 + k * 1e-13), 0.0, limit) for k in range(-8, 9)]
    p2 = np.array(near + [(0.0, 0.0, -2.0), (1.0, 2.0, 3.0), (0.3, -0.2, -4.0),
                          (2.0, 0.0, 0.0), (run, 0.0, limit)])
    p1 = np.zeros_like(p2)
    sides = {local_axes(p1[i], p2[i])[0][0, 2] > limit for i in range(len(near))}
    assert sides == {True, False}  # the near beams fall on both sides of the limit
    roll = np.linspace(-1.0, 1.0, len(p2))
    up = np.full_like(p2, np.nan)
    up[-3:] = [(1.0, 0.0, 0.0), (0.0, 1.0, 1.0), (1.0, 0.0, 0.0)]
    asked = []

    def recorded(*args):
        asked.append(args)
        return local_axes(*args)

    monkeypatch.setattr(geometry, "local_axes", recorded)
    R, lengths = local_axes_many(p1, p2, roll, up)
    assert len(asked) == len(near)
    for i in range(len(p2)):
        given = None if np.isnan(up[i]).any() else up[i]
        expected, length = local_axes(p1[i], p2[i], roll[i], given)
        assert np.abs(R[i] - expected).max() <= 1e-13, f"beam {i}"
        assert abs(lengths[i] - length) <= 1e-13 * length, f"beam {i}"


def test_local_axes_many_refuses_what_local_axes_refuses():
    with pytest.raises(ValueError, match="beam 1 .* zero length"):
        local_axes_many([(0, 0, 0), (1, 1, 1)], [(1, 0, 0), (1, 1, 1)])
    nearly = (1e-10, 0.0, 1.0)  # 1e-10 off the beam's axis: too close for local_axes
    with pytest.raises(ValueError, match="parallel"):
        local_axes((0, 0, 0), (0, 0, 2), up=nearly)
    with pytest.raises(ValueError, match="parallel to the axis of beam 1 "):
        local_axes_many([(0, 0, 0), (0, 0, 0)], [(1, 0, 0), (0, 0, 2)],
                        up=[(0, 0, 1), nearly])


def test_a_shape_runs_from_node_to_node_exactly():
    """A beam's first and last samples are its nodes, to the bit, though p1 + (p2 - p1)
    misses p2 in the last bit for these two. Fewer than two samples can't reach both."""
    model = Model()
    model.add_node(0, (0.7, 0.1, 0.0))
    model.add_node(1, (0.1, 0.7, 0.3))
    model.add_beam(0, 0, 1, MAT, SEC)
    table = BeamTable.from_model(model)
    assert not np.array_equal(table.p1 + (table.p2 - table.p1), table.p2)
    base, _ = sample_table(table, np.zeros((2, 6)), 5)
    assert np.array_equal(base[:, 0], table.p1) and np.array_equal(base[:, -1], table.p2)
    with pytest.raises(ValueError, match="two samples"):
        sample_table(table, np.zeros((2, 6)), 1)


def test_a_shape_needs_six_movements_for_each_node():
    """Every column of a ModalResult at once, or a column from a finer mesh of the same
    project, would otherwise be drawn wrong without a word."""
    table = BeamTable.from_model(straight_beam(2))
    for wrong in (np.zeros((4, 6)), np.zeros(12), np.zeros((18, 3))):
        with pytest.raises(ValueError, match="six movements for each of the table's 3 nodes"):
            sample_table(table, wrong, 5)


def test_a_mode_is_drawn_from_its_column_without_any_load():
    """A ModalResult's columns are in the table's node order, so a column draws a mode
    as a mapping of its nodes does. (Split in two, the members meet their nodes in another
    order than the model lists them.) A mode carries no load: drawn on a model whose
    released beams carry loads, it is the same as on that model without them."""
    loaded = native_json.load(V1 / "releases_and_moments.json")
    bare = native_json.load(V1 / "releases_and_moments.json")
    for mid in list(bare.member_loads):
        bare.delete_member_load(mid)
    bare.self_weight = False
    models = []
    for project in (loaded, bare):
        project.settings.elements_per_member = 2
        models.append(build_mesh(project).model)
    table, bare_table = (BeamTable.from_model(model) for model in models)
    assert np.any(table.recover_load) and not np.any(bare_table.recover_load)
    modes = models[0].solve_modal(3)
    assert modes.node_ids == table.node_ids
    for k in range(3):
        column = modes.shapes[:, k]
        drawn = sample_table(table, column, 9, loads=False)
        mapping = {n: modes.shape_at(k, n) for n in modes.node_ids}
        for same in (sample_table(table, table.movements(mapping), 9, loads=False),
                     sample_table(bare_table, column, 9, loads=False)):
            for a, b in zip(drawn, same, strict=True):
                assert np.array_equal(a, b), f"mode {k + 1}"


def test_a_released_ends_own_movement_is_drawn_whatever_axes_the_table_has():
    """What a buckling shape says that a beam's released ends turn by beyond equilibrium is in
    global axes. One beam pinned to nodes that stand still bends to the cubic of those turns,
    also where its section is at an angle and the planar frame's table has the plane's axes."""
    model = Model()
    model.add_node(1, (0.0, 0.0, 0.0))
    model.add_node(2, (L, 0.0, 0.0))
    model.add_beam("b", 1, 2, MAT, SEC, roll=0.3, releases=("ry1", "rz1", "ry2", "rz2"))
    model.fix(1)
    model.fix(2)
    turn = 0.01
    beyond = {"b": np.array([0, 0, 0, 0, turn, 0, 0, 0, 0, 0, -turn, 0]), "other": np.ones(12)}
    x = np.linspace(0.0, 1.0, 9)
    for planar in (False, True):
        table = BeamTable.from_model(model, planar=planar)
        still = sample_table(table, np.zeros(12), 9, loads=False)[1]
        moved = sample_table(table, np.zeros(12), 9, loads=False, beyond=beyond)[1][0]
        assert not still.any()
        # a turn about +Y tips the beam towards -Z
        assert moved[:, 2] == pytest.approx(-turn * L * x * (1 - x), abs=1e-12)
        assert np.abs(moved[:, :2]).max() < 1e-12


class CancelAt(jobs.Progress):
    """Counts a job's checks for a cancel, and cancels the job at check number ``at``."""

    def __init__(self, at=None):
        self.at, self.checks = at, 0

    def check(self):
        self.checks += 1
        if self.checks == self.at:
            raise jobs.JobCancelled


def test_a_cancel_stops_a_table_at_the_next_beam():
    """A job builds the table of a big model, so it checks for a cancel at every beam, and
    again at every released one while it works out how their ends move."""
    model = build_mesh(native_json.load(V1 / "releases_and_moments.json")).model
    counting = CancelAt()
    with jobs.running(counting):
        table = BeamTable.from_model(model)
    assert len(table.released) and counting.checks >= len(table.beam_ids) + len(table.released)
    for at in (1, counting.checks):
        with jobs.running(CancelAt(at)), pytest.raises(jobs.JobCancelled):
            BeamTable.from_model(model)


def test_a_table_comes_back_whole_from_a_job():
    """A job hands its result back through a pickle, which the table survives."""
    mesh, result = solved(native_json.load(V1 / "releases_and_moments.json"), 4)
    table = BeamTable.from_model(mesh.model)
    moves = table.movements(result.displacements)
    copy = pickle.loads(pickle.dumps(table))
    for before, after in zip(sample_table(table, moves, 9), sample_table(copy, moves, 9),
                             strict=True):
        assert np.array_equal(before, after)


def test_a_table_of_some_beams_draws_them_as_the_whole_table_does():
    """Beams asked for in another order, released ones among them, get the rows the
    table of every beam gives them."""
    mesh, result = solved(native_json.load(V1 / "releases_and_moments.json"), 2)
    whole = BeamTable.from_model(mesh.model)
    some = whole.beam_ids[::-3]
    part = BeamTable.from_model(mesh.model, some)
    assert part.beam_ids == some and len(part.released)
    rows = [whole.beam_ids.index(bid) for bid in some]
    for a, b in zip(sample_table(whole, whole.movements(result.displacements), 9),
                    sample_table(part, part.movements(result.displacements), 9), strict=True):
        assert np.array_equal(a[rows], b)

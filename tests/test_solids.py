"""Members as solids (flexus.app.solids, and the solids of viz's scenes and results): each the
solid its section makes, at true size, turned by its roll, closed at its ends; bent with the
line view's points over a result; and the normal stress at each point of its surface.

These need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import math

import numpy as np
import pytest

from flexus.app import reports, solids, templates, viz
from flexus.app import views as rules
from flexus.core import sections, units
from flexus.core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad, Project,
                                       SectionDef)

FIXED = ("ux", "uy", "uz", "rx", "ry", "rz")
#: A section of each shape, in metres, as a project keeps it.
SHAPES = {
    "rectangle": SectionDef("rectangle", {"b": 0.1, "h": 0.2}),
    "circle": SectionDef("circle", {"d": 0.12}),
    "pipe": SectionDef("pipe", {"d": 0.1683, "t": 0.008}),
    "i": SectionDef("i", {"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107, "r": 0.015}),
    "channel": SectionDef("channel", {"h": 0.2, "b": 0.075, "tw": 0.0085, "tf": 0.0115,
                                      "r": 0.0115, "r2": 0.006, "slope": 8.0}),
    "tee": SectionDef("tee", {"h": 0.1, "b": 0.1, "tw": 0.011, "tf": 0.011, "r": 0.01}),
    "angle": SectionDef("angle", {"h": 0.1, "b": 0.065, "t": 0.008, "r1": 0.01, "r2": 0.005}),
    "box": SectionDef("box", {"h": 0.2, "b": 0.1, "t": 0.008}),
    "outline": SectionDef("outline", {"rings": [
        [(0.0, 0.0), (0.3, 0.0), (0.3, 0.05), (0.2, 0.2), (0.0, 0.2)],
        [(0.05, 0.05), (0.05, 0.12), (0.12, 0.05)]]}),
}


def one_member(section, end=(3.0, 0.0, 0.0), roll=0.0, start=(0.0, 0.0, 0.0)):
    """A project of one member from ``start`` to ``end`` of ``section`` (a SectionDef)."""
    project = Project(title="One")
    project.add_material("Steel", MaterialDef(E=200e9, nu=0.3, rho=7850.0))
    project.add_section("S", section)
    project.add_node(1, start)
    project.add_node(2, end)
    project.add_member(1, MemberDef(1, 2, "S", "Steel", roll=roll))
    return project


def model_solid(project):
    return solids.build(solids.shapes(project), viz.model_scene(project).members)


def area_of(definition):
    return sections.properties(definition).A


# ---- the shapes --------------------------------------------------------------------------

@pytest.mark.parametrize("shape", SHAPES)
def test_a_solids_volume_is_its_sections_area_times_its_length(shape):
    project = one_member(SHAPES[shape], end=(2.0, 1.0, 1.5))
    solid = model_solid(project)
    want = area_of(SHAPES[shape]) * project.member_length(1)
    assert solid.volume == pytest.approx(want, rel=1e-9)


@pytest.mark.parametrize("shape", SHAPES)
def test_a_solids_caps_close_it(shape):
    """A closed surface has no area as a vector, and the volume it holds is the same from
    any origin: neither holds where an end is left open."""
    solid = model_solid(one_member(SHAPES[shape], end=(0.5, 2.0, -1.0)))
    a, b, c = (solid.points[solid.triangles[:, k]] for k in range(3))
    vector_area = np.cross(b - a, c - a).sum(axis=0) / 2
    assert np.abs(vector_area).max() < 1e-12
    moved = solid.points + np.array([10.0, -7.0, 3.0])
    a, b, c = (moved[solid.triangles[:, k]] for k in range(3))
    assert np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6 == pytest.approx(solid.volume)


@pytest.mark.parametrize("shape", SHAPES)
def test_a_solids_triangles_face_out_and_its_normals_with_them(shape):
    solid = model_solid(one_member(SHAPES[shape]))
    a, b, c = (solid.points[solid.triangles[:, k]] for k in range(3))
    facing = np.cross(b - a, c - a)
    shaded = solid.normals[solid.triangles].mean(axis=1)
    assert (np.einsum("ij,ij->i", facing, shaded) > 0).all()
    assert solid.volume > 0  # outward, so the volume is positive


def test_a_general_section_is_a_square_of_its_area():
    section = SectionDef("general", {"A": 0.0049, "Iy": 2e-5, "Iz": 1e-5, "J": 1e-6})
    project = one_member(section)
    shapes = solids.shapes(project)
    assert shapes.squares == ("S",) and shapes.profiles[0].square
    solid = solids.build(shapes, viz.model_scene(project).members)
    assert solid.volume == pytest.approx(0.0049 * 3.0)
    assert np.abs(solid.yz).max(axis=0) == pytest.approx([0.035, 0.035])
    assert solids.square_note(shapes.squares) == (
        "Typed-in section S has no outline: drawn as a square of its area.")


def test_the_outline_is_drawn_coarse_but_with_the_sections_area():
    pipe, coarse = SHAPES["pipe"], sections.outline(SHAPES["pipe"], coarse=True)
    assert [len(ring) for ring in coarse] == [24, 24]
    assert [len(ring) for ring in sections.outline(pipe)] == [90, 90]
    assert solids.profile(pipe).area == pytest.approx(area_of(pipe), rel=1e-12)
    # an I's flanges and web are flat, each side shaded on its own; its fillets are round
    i = solids.profile(SHAPES["i"])
    assert len(i.creases) == 8 and len(i.wall) == len(i.cap) + 8
    assert len(solids.profile(pipe).creases) == 0
    assert solids.profile(pipe) is solids.profile(SectionDef("pipe", dict(pipe.params)))


# ---- placed on the member ----------------------------------------------------------------

def extent(solid, axis):
    return float(np.ptp(solid.points[:, axis]))


def test_an_is_web_lies_along_the_members_z_and_turns_with_its_roll():
    i = SHAPES["i"]
    flat = model_solid(one_member(i))
    assert extent(flat, 2) == pytest.approx(0.3) and extent(flat, 1) == pytest.approx(0.15)
    turned = model_solid(one_member(i, roll=90.0))
    assert extent(turned, 1) == pytest.approx(0.3) and extent(turned, 2) == pytest.approx(0.15)
    # the outline's y and z are the member's own axes, turned by the roll alone
    project = one_member(i, end=(1.0, 2.0, 0.5), roll=30.0)
    solid = model_solid(project)
    axes = project.section_axes(1)
    first = solid.step == 0
    start = np.array(project.nodes[1])
    offset = solid.points[first] - start
    assert offset @ axes[1] == pytest.approx(solid.yz[first, 0])
    assert offset @ axes[2] == pytest.approx(solid.yz[first, 1])


def test_a_vertical_member_is_turned_as_the_project_turns_it():
    project = one_member(SHAPES["i"], end=(0.0, 0.0, 4.0), roll=15.0)
    solid = model_solid(project)
    assert np.allclose(solid.axes[0], project.section_axes(1))


def test_an_angle_is_set_by_its_roll_and_not_by_its_principal_angle():
    angle = SHAPES["angle"]
    assert angle.principal_angle != 0
    solid = model_solid(one_member(angle))
    p = sections.properties(angle)
    # the heel at the outline's bottom left, the legs along +y and +z, unturned
    assert solid.points[:, 1].min() == pytest.approx(-p.yc)
    assert solid.points[:, 2].min() == pytest.approx(-p.zc)
    assert extent(solid, 1) == pytest.approx(0.065) and extent(solid, 2) == pytest.approx(0.1)


def test_the_towers_angles_face_as_it_sets_them():
    """A leg's heel is outside its corner of the tower and its legs lie in the two faces
    that meet there: along the faces, into the tower."""
    project = templates.transmission_tower()
    solid = model_solid(project)
    for mid in range(1, 25):  # the body's legs
        k = solid.ids.index(mid)
        member = project.members[mid]
        a, b = (np.array(project.nodes[n]) for n in (member.start, member.end))
        middle = (a + b) / 2
        p = sections.properties(project.sections[member.section])
        heel = middle + solid.axes[k, 1] * -p.yc + solid.axes[k, 2] * -p.zc
        assert np.hypot(*heel[:2]) > np.hypot(*middle[:2])
        inward = -middle[:2] / np.linalg.norm(middle[:2])
        for leg in (solid.axes[k, 1], solid.axes[k, 2]):  # each leg runs from the heel
            flat = leg[:2] / np.linalg.norm(leg[:2])
            assert flat @ inward == pytest.approx(math.sqrt(0.5), abs=0.05)
            assert abs(leg[2]) < 0.2


def test_the_triangle_count_is_what_build_makes():
    project = templates.footbridge()
    shapes = solids.shapes(project)
    solid = solids.build(shapes, viz.model_scene(project).members)
    assert solids.triangle_count(shapes, 2) == len(solid.triangles)
    assert len(solid.ids) == 131 and set(solid.owner) == set(range(131))
    assert solids.limit_note(12400) == (
        "Too many members to draw as solids (12 400): drawing lines.")


def test_a_member_the_shapes_havent_is_left_out():
    project = templates.footbridge()
    shapes = solids.shapes(project, ids=[1, 2, 999])
    assert shapes.ids == [1, 2]
    solid = solids.build(shapes, viz.model_scene(project).members)
    assert solid.ids == [1, 2]


# ---- results on the solids ---------------------------------------------------------------

def cantilever(section, load):
    project = one_member(section, end=(2.0, 0.0, 0.0))
    project.add_support(1, FIXED)
    project.add_node_load(2, load)
    return project


def solved(project):
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    return results, geometry


def test_a_deflected_solid_follows_the_line_views_points():
    project = cantilever(SHAPES["pipe"], NodeLoad(fz=-20e3, fy=5e3))
    results, geometry = solved(project)
    shapes = solids.shapes(project)
    sequence = rules.sequence(results, geometry, rules.DEFLECTED, shapes=shapes)
    frames = sequence.solid
    solid = frames.solid
    assert solid.stations == len(geometry.lines.points) - 2 + 2  # every point of the member
    # Each station's ring goes with its line point: the middle of a round ring moves as it.
    for step in range(solid.stations):
        ring = (solid.step == step) & (np.abs(solid.normals @ solid.axes[0, 0]) < 0.5)
        point = solid.station[ring][0]
        assert (solid.station[ring] == point).all()
        assert frames.moves[ring].mean(axis=0) == pytest.approx(sequence.displacement[point],
                                                                 abs=1e-12)
    # and turns square to the line's tangent there: the moved ring is flat across it
    scale = 50.0
    moved = solid.points + scale * frames.moves
    lines = geometry.lines.points + scale * sequence.displacement
    middle = solid.stations // 2
    ring = (solid.step == middle) & (np.abs(solid.normals @ solid.axes[0, 0]) < 0.5)
    chain = solids.polylines(geometry.lines)[0]
    tangent = lines[chain[middle + 1]] - lines[chain[middle - 1]]
    tangent /= np.linalg.norm(tangent)
    across = (moved[ring] - lines[chain[middle]]) @ tangent
    assert np.abs(across).max() < 2e-3 * 0.1683
    # coloured as the line's points are
    assert frames.values == pytest.approx(sequence.point_values[solid.station])


def test_a_mode_shapes_solid_moves_with_its_frames():
    project = templates.footbridge()
    results = reports.analyze(project, static=False, modal=True, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    sequence = rules.sequence(results, geometry, rules.MODES, 0,
                              shapes=solids.solved_shapes(results))
    assert sequence.solid.moves.shape == sequence.solid.solid.points.shape
    assert np.abs(sequence.solid.moves).max() > 0.5  # normalised to 1 at the largest
    assert len(sequence) == 48 and sequence.periodic


def stress_at(project, steps=(0,)):
    results, geometry = solved(project)
    shapes = solids.shapes(project)
    sequence = rules.sequence(results, geometry, rules.STRESS, shapes=shapes)
    solid = sequence.solid.solid
    where = np.isin(solid.step, steps)
    return sequence, solid.yz[where], sequence.solid.values[where]


def test_a_cantilevers_top_fibre_at_the_root_is_in_tension_and_its_bottom_in_compression():
    """A load down at the tip bends the root so that its top fibre reads +M.c/I and its
    bottom -M.c/I; one along +y squeezes the +y side."""
    b, h, length = 0.1, 0.2, 2.0
    load = 1000.0
    project = cantilever(SHAPES["rectangle"], NodeLoad(fz=-load))
    sequence, yz, sigma = stress_at(project)
    expect = load * length * (h / 2) / (b * h ** 3 / 12) / 1e6
    assert sigma[yz[:, 1] > h / 2 - 1e-9] == pytest.approx(expect)
    assert sigma[yz[:, 1] < -h / 2 + 1e-9] == pytest.approx(-expect)
    assert sequence.value_range == (-3.0, 3.0)  # 3 MPa is a round end already
    assert sequence.ends == ("Tension", "Compression") and sequence.scale == viz.DIVERGING
    sideways = cantilever(SHAPES["rectangle"], NodeLoad(fy=load))
    _, yz, sigma = stress_at(sideways)
    expect = load * length * (b / 2) / (h * b ** 3 / 12) / 1e6
    assert sigma[yz[:, 0] > b / 2 - 1e-9] == pytest.approx(-expect)
    assert sigma[yz[:, 0] < -b / 2 + 1e-9] == pytest.approx(expect)


def test_a_tie_reads_n_over_a_everywhere():
    project = one_member(SHAPES["i"], end=(4.0, 0.0, 0.0))
    project.add_support(1, FIXED)
    project.add_support(2, ("uy", "uz", "rx"))
    project.add_node_load(2, NodeLoad(fx=50e3))
    _, _, sigma = stress_at(project, steps=range(20))
    assert sigma == pytest.approx(50e3 / area_of(SHAPES["i"]) / 1e6, rel=1e-9)


def test_an_angle_bent_about_a_geometric_axis_reads_the_principal_axes_stresses():
    """A cantilevered angle with its load down, along its own z, which isn't a principal
    axis: the analysis turns it to its principal axes, and the stress on its surface is
    the unsymmetric bending formula's in its own axes."""
    angle = SHAPES["angle"]
    load, length = 2e3, 2.0
    project = cantilever(angle, NodeLoad(fz=-load))
    _, yz, sigma = stress_at(project)
    p = sections.properties(angle)
    moment = load * length  # about the section's own y, at the root
    expect = moment * (p.Iz * yz[:, 1] - p.Iyz * yz[:, 0]) / (p.Iy * p.Iz - p.Iyz ** 2) / 1e6
    assert sigma == pytest.approx(expect, rel=1e-6, abs=1e-6 * np.abs(expect).max())


def test_the_footbridges_normal_stress_is_the_mockups():
    """The SolidStress mockup's legend ends at ±150 MPa and its Properties says +134.7 and
    -127.5 MPa, in members 7 and 30, and 58.0 mm, from the same footbridge."""
    project = templates.footbridge()
    results, geometry = solved(project)
    sequence = rules.sequence(results, geometry, rules.STRESS,
                              shapes=solids.solved_shapes(results))
    assert sequence.value_range == (-150.0, 150.0)
    assert sequence.title == "Normal stress" and sequence.quantity == "Normal stress (MPa)"
    assert sequence.peak == pytest.approx(0.058, abs=1e-4)
    high, low = solids.extremes(results)
    # 6 and 7 meet at mid-span, where both are at their most: of equals, the first
    assert units.fmt(high[0] / 1e6) == "134.7" and high[1] == 6
    assert units.fmt(low[0] / 1e6) == "-127.5" and low[1] == 30
    assert np.nanmax(sequence.solid.values) == pytest.approx(134.7, abs=0.5)
    assert np.nanmin(sequence.solid.values) == pytest.approx(-127.5, abs=0.5)


def test_results_keep_the_sections_and_rolls_they_were_solved_with():
    """Results stay on show, greyed, after an edit has made them out of date, and stay those
    of the model they were solved for. An IPE 300 over 6 m under 10 kN/m has M/W = 45 kN m /
    557.1 cm³ = 80.8 MPa, whatever its section and roll are changed to since: with the new
    outline over the old forces and second moments, it would be a stress of neither."""
    project = one_member(SHAPES["i"], end=(6.0, 0.0, 0.0))
    project.add_support(1, ("ux", "uy", "uz", "rx"))
    project.add_support(2, ("uy", "uz"))
    project.add_member_load(1, MemberLoad(wz=-10e3))
    results, geometry = solved(project)
    project.sections["S"].params.update(h=0.6, b=0.22, tw=0.012, tf=0.019, r=0.024)
    project.members[1].roll = 90.0
    high, low = solids.extremes(results)
    assert high == (pytest.approx(80.8e6, rel=2e-3), 1)
    assert low == (pytest.approx(-80.8e6, rel=2e-3), 1)
    shapes = solids.solved_shapes(results)
    sequence = rules.sequence(results, geometry, rules.STRESS, shapes=shapes)
    assert np.nanmax(sequence.solid.values) == pytest.approx(80.8, rel=2e-3)
    was = sequence.solid.solid.points
    assert (np.ptp(was[:, 1]), np.ptp(was[:, 2])) == pytest.approx((0.15, 0.3))
    now = model_solid(project).points  # the model is drawn as it is now, on its side
    assert (np.ptp(now[:, 1]), np.ptp(now[:, 2])) == pytest.approx((0.6, 0.22))
    # A member deleted since is still one of the results', and one they never had isn't.
    del project.members[1]
    assert solids.solved_shapes(results, ids=[1, 999]).ids == [1]


def test_a_general_sections_square_has_no_stress():
    section = SectionDef("general", {"A": 0.0049, "Iy": 2e-5, "Iz": 1e-5, "J": 1e-6})
    project = cantilever(section, NodeLoad(fz=-1e3))
    sequence, _, sigma = stress_at(project)
    assert np.isnan(sigma).all() and "typed-in" in sequence.note


def test_symmetric_limits_are_round_with_round_halves():
    assert [viz.symmetric_limit(v) for v in (134.7, 150.0, 3.0, 0.31, 0.0, 7.2e5)] == [
        150.0, 150.0, 3.0, 0.4, 1.0, 8e5]


def test_a_member_load_bends_the_solid_between_the_nodes():
    project = one_member(SHAPES["box"], end=(5.0, 0.0, 0.0))
    project.add_support(1, ("ux", "uy", "uz", "rx"))
    project.add_support(2, ("uy", "uz"))
    project.add_member_load(1, MemberLoad(wz=-10e3))
    results, geometry = solved(project)
    sequence = rules.sequence(results, geometry, rules.DEFLECTED,
                              shapes=solids.solved_shapes(results))
    solid, moves = sequence.solid.solid, sequence.solid.moves
    walls = np.abs(solid.normals @ solid.axes[0, 0]) < 0.5  # the box is symmetric: its
    sinks = [moves[walls & (solid.step == k), 2].mean()      # walls' mean is its axis's
             for k in (0, solid.stations // 4, solid.stations // 2)]
    assert abs(sinks[0]) < 1e-12 and sinks[2] < sinks[1] < 0
    # the ends turn as the line does there, so their top and bottom move apart along x
    first = walls & (solid.step == 0)
    top, bottom = first & (solid.yz[:, 1] > 0.09), first & (solid.yz[:, 1] < -0.09)
    assert moves[top, 0].mean() > 0 > moves[bottom, 0].mean()


@pytest.mark.parametrize("shape", SHAPES)
def test_a_solids_points_at_one_place_are_joined_into_one_closed_surface(shape):
    """Through ``same``, every edge of the triangles is two triangles', as a silhouette needs."""
    solid = model_solid(one_member(SHAPES[shape]))
    assert np.allclose(solid.points[solid.same], solid.points)
    joined = solid.same[solid.triangles]
    edges = np.sort(np.concatenate([joined[:, [0, 1]], joined[:, [1, 2]], joined[:, [2, 0]]]),
                    axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    assert (counts == 2).all()

"""Scenes for a 3D view (flexus.app.viz): the model, its results frame by frame, cameras,
picking and readouts.

Picking is checked through a camera built here the way VTK builds one, so no VTK is
needed. These need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import pickle
from pathlib import Path

import numpy as np
import pytest

from flexus.app import reports, templates, viz
from flexus.core import units
from flexus.core.model.project import (Combination, LoadCase, MaterialDef, MemberDef,
                                       MemberLoad, NodeLoad, Project, SectionDef, StudyLoads,
                                       support_type)
from flexus.io import native_json

V1 = Path(__file__).parent / "data" / "projects" / "v1"
#: The desktop app's examples, then the v1 files with end releases, shear beams, rolled
#: sections, loads in local axes, a section without cy and cz, and a loose node.
PROJECTS = {name: templates.EXAMPLES[name] for name in templates.FIRST_EXAMPLES}
PROJECTS.update({f"{stem}.json": (lambda stem=stem: native_json.load(V1 / f"{stem}.json"))
                 for stem in ("releases_and_moments", "shear_roll_inclined")})
WIDTH, HEIGHT = 800, 600
FIXED = ("ux", "uy", "uz", "rx", "ry", "rz")


def steel_project(title="Test"):
    project = Project(title=title)
    project.add_material("Steel", MaterialDef(E=200e9, nu=0.3, rho=7850.0))
    project.add_section("Rect", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    return project


def chain(count):
    """``count`` members of 1 m in a line along X, each carrying a member load."""
    project = steel_project("Chain")
    project.add_nodes((i, (float(i), 0.0, 0.0)) for i in range(1, count + 2))
    project.add_members((i, MemberDef(i, i + 1, "Rect", "Steel")) for i in range(1, count + 1))
    for i in range(1, count + 1):
        project.add_member_load(i, MemberLoad(wz=-1e3))
    project.add_support(1, FIXED)
    return project


def crowd_and_wind():
    """Two members in a line: load case 1, a crowd on both, 2, a wind on the first and on the last
    node, and a combination of 1.5 times the one and 0.9 times the other."""
    project = chain(2)
    project.update_load_case(1, LoadCase("Crowd", "live"))
    project.member_loads = {1: MemberLoad(wz=-7.5e3), 2: MemberLoad(wz=-7.5e3)}
    project.add_load_case(LoadCase("Wind", "wind", node_loads={3: NodeLoad(fy=2e3)},
                                   member_loads={1: MemberLoad(wy=0.6e3)}))
    project.add_combination(Combination("ULS-1", "strength", {1: 1.5, 2: 0.9}))
    return project


def camera_matrix(camera, aspect):
    """The world-to-NDC matrix of a Camera, built as VTK builds it for a parallel projection
    (vtkCamera's view transform, then its orthographic projection), so that picks can be
    checked without VTK."""
    back = camera.position - camera.focal_point
    distance = np.linalg.norm(back)
    back = back / distance
    right = np.cross(camera.view_up, back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    view = np.eye(4)
    view[:3, :3] = [right, up, back]
    view[:3, 3] = -view[:3, :3] @ camera.position
    near, far = 0.01 * distance, 2.0 * distance
    s = camera.parallel_scale
    projection = np.array([[1 / (s * aspect), 0, 0, 0], [0, 1 / s, 0, 0],
                           [0, 0, -2 / (far - near), -(far + near) / (far - near)], [0, 0, 0, 1]])
    return projection @ view


def seen(points, name, **options):
    """Points fitted in view ``name`` on the WIDTH x HEIGHT viewport: (camera, matrix)."""
    camera = viz.fit_view(points, *viz.VIEWS[name], WIDTH / HEIGHT, **options)
    return camera, camera_matrix(camera, WIDTH / HEIGHT)


# ---- the model --------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(PROJECTS))
def test_every_project_becomes_a_scene(name):
    project = PROJECTS[name]()
    scene = viz.model_scene(project)
    lines = scene.members
    assert scene.title == project.title
    assert scene.node_ids == lines.node_ids == list(project.nodes)
    assert np.array_equal(scene.nodes, [project.nodes[n] for n in scene.node_ids])
    # One segment per member, between its own nodes.
    assert lines.ids == list(project.members) and lines.points is scene.nodes
    for k, mid in enumerate(lines.ids):
        member = project.members[mid]
        assert [lines.node_ids[i] for i in lines.segments[k]] == [member.start, member.end]
        assert lines.owner[k] == k
    # Every support, by its kind.
    found = {scene.node_ids[i]: kind for kind, at in scene.supports.items() for i in at}
    assert found == {n: support_type(dofs, project.settings.planar)
                     for n, dofs in project.supports.items()}
    assert set(scene.supports) <= set(viz.SUPPORT_KINDS)
    # Every load, with an arrow that has a length and a label with its value.
    assert {(a.kind, a.heads) for a in scene.loads} <= {("force", 1), ("moment", 2),
                                                        ("line_load", 1)}
    for arrows in scene.loads:
        assert arrows.tails.shape == arrows.vectors.shape == (len(arrows.owner), 3)
        assert np.all(np.linalg.norm(arrows.vectors, axis=1) > 0)
        owners = scene.node_ids if arrows.kind != "line_load" else lines.ids
        assert np.all((0 <= arrows.owner) & (arrows.owner < len(owners)))
        assert len(arrows.labels) == (len(arrows.lines) if arrows.kind == "line_load"
                                      else len(arrows.owner))
    loaded = {scene.node_ids[i] for a in scene.loads if a.kind != "line_load" for i in a.owner}
    assert loaded == set(project.node_loads)
    loaded = {lines.ids[i] for a in scene.loads if a.kind == "line_load" for i in a.owner}
    assert loaded == set(project.member_loads)
    # A label for each node and member: few enough to show them all.
    assert scene.label_count == len(project.nodes) + len(project.members) <= viz.LABEL_LIMIT
    assert [text for _, text in scene.node_labels] == [str(n) for n in project.nodes]
    for (where, text), mid in zip(scene.member_labels, project.members, strict=True):
        member = project.members[mid]
        middle = np.add(project.nodes[member.start], project.nodes[member.end]) / 2
        assert text == str(mid) and np.allclose(where, middle)
    assert scene.span == viz.span(scene.nodes) > 0


def test_an_empty_project_is_an_empty_scene():
    scene = viz.model_scene(templates.blank())
    assert scene.nodes.shape == (0, 3) and scene.members.segments.shape == (0, 2)
    assert scene.supports == {} and scene.loads == []
    assert scene.span == scene.size == 1.0
    assert scene.node_labels == scene.member_labels == []
    # A view of nothing is a view of the metre around the origin, where nothing is picked.
    camera = viz.fit_view(scene.nodes, *viz.VIEWS["Front"], 1.0)
    assert np.allclose(camera.focal_point, 0.0) and camera.parallel_scale == pytest.approx(0.54)
    cache = viz.screen_cache(scene.members, camera_matrix(camera, 1.0), WIDTH, HEIGHT)
    assert viz.pick(cache, (WIDTH / 2, HEIGHT / 2)) is None


def test_nodes_without_members_are_drawn_and_picked():
    project = steel_project()
    project.add_node(1, (0.0, 0.0, 0.0))
    project.add_node(2, (2.0, 0.0, 1.0))
    scene = viz.model_scene(project)
    assert scene.members.segments.shape == (0, 2) and scene.size == scene.span == 2.0
    _, matrix = seen(scene.nodes, "Front")
    cache = viz.screen_cache(scene.members, matrix, WIDTH, HEIGHT)
    assert viz.pick(cache, cache.xy[1] + (2, -2)) == ("node", 2)
    assert viz.pick(cache, (cache.xy[0] + cache.xy[1]) / 2) is None


def test_forces_end_at_their_node_and_moments_start_there():
    """As in the Tk app: the largest force is 22% of the reference size long and the
    largest moment 18%; smaller ones are shorter in proportion, down to 10% and 8%."""
    project = steel_project()
    for nid, xyz in {1: (0.0, 0.0, 0.0), 2: (4.0, 0.0, 0.0), 3: (4.0, 0.0, 3.0)}.items():
        project.add_node(nid, xyz)
    project.add_member(1, MemberDef(1, 2, "Rect", "Steel"))
    project.add_member(2, MemberDef(2, 3, "Rect", "Steel"))
    project.add_support(1, FIXED)
    project.add_node_load(2, NodeLoad(fz=-10e3, my=5e3))
    project.add_node_load(3, NodeLoad(fx=5e3))
    scene = viz.model_scene(project)
    assert scene.size == 4.0
    forces, moments = scene.loads
    assert forces.kind == "force" and forces.heads == 1
    assert [scene.node_ids[i] for i in forces.owner] == [2, 3]
    assert np.allclose(forces.vectors, [[0, 0, -0.88], [4 * 0.16, 0, 0]])
    assert np.allclose(forces.tails + forces.vectors, [[4, 0, 0], [4, 0, 3]])
    assert [text for _, text in forces.labels] == ["10 kN", "5 kN"]
    assert np.allclose([where for where, _ in forces.labels], forces.tails)
    assert moments.kind == "moment" and moments.heads == 2
    assert [scene.node_ids[i] for i in moments.owner] == [2]
    assert np.allclose(moments.tails, [[4, 0, 0]]) and np.allclose(moments.vectors, [[0, 0.72, 0]])
    assert moments.labels[0][1] == "5 kN·m"
    assert np.allclose(moments.labels[0][0], [4, 0.72, 0])


def test_member_loads_are_drawn_along_their_member_in_global_axes():
    project = steel_project()
    for nid, xyz in {1: (0.0, 0.0, 0.0), 2: (3.0, 1.0, 2.0), 3: (6.0, 1.0, 2.0)}.items():
        project.add_node(nid, xyz)
    project.add_member(1, MemberDef(1, 2, "Rect", "Steel", roll=30.0))
    project.add_member(2, MemberDef(2, 3, "Rect", "Steel"))
    project.add_support(1, FIXED)
    project.add_member_load(1, MemberLoad(wz=-4e3, axes="local"))
    project.add_member_load(2, MemberLoad(wy=2e3))
    scene = viz.model_scene(project)
    assert scene.size == 6.0
    (arrows,) = scene.loads
    assert arrows.kind == "line_load" and list(arrows.owner) == [0] * 7 + [1] * 7
    # Member 1's load is along its own -z, member 2's along +Y; the largest is 12% of the
    # reference size long, the other in proportion down to 6%.
    down = -project.member_axes(1)[2]
    assert np.allclose(arrows.vectors[:7], 0.72 * down)
    assert np.allclose(arrows.vectors[7:], [0, 0.54, 0])
    # The arrows end on the member, evenly spaced, and a line joins their tails.
    along = np.linspace(0.0, 1.0, 7)[:, None]
    for k, (start, end) in enumerate([((0, 0, 0), (3, 1, 2)), ((3, 1, 2), (6, 1, 2))]):
        start, end = np.array(start, float), np.array(end, float)
        tips = (arrows.tails + arrows.vectors)[7 * k:7 * k + 7]
        assert np.allclose(tips, start + along * (end - start))
        assert np.allclose(arrows.lines[k], [start - arrows.vectors[7 * k],
                                             end - arrows.vectors[7 * k]])
    assert [text for _, text in arrows.labels] == ["4 kN/m", "2 kN/m"]
    assert np.allclose(arrows.labels[0][0], np.mean(arrows.lines[0], axis=0))


def test_many_member_loads_get_fewer_arrows_each():
    project = chain(301)
    assert len(viz.model_scene(project).loads[0].tails) == 3 * 301
    project.delete_member_load(301)
    assert len(viz.model_scene(project).loads[0].tails) == 7 * 300
    assert len(viz.model_scene(project, arrows_per_line_load=2).loads[0].tails) == 2 * 300


def words(scene):
    """What the labels of the scene's loads say, in order."""
    return [text for arrows in scene.loads for _, text in arrows.labels]


def test_a_scene_has_the_loads_of_every_load_case_or_those_of_one():
    project = crowd_and_wind()
    scene = viz.model_scene(project)
    assert words(scene) == ["2 kN", "7.5 kN/m", "7.5 kN/m", "0.6 kN/m"]
    _, lines = scene.loads
    # Member 1 has the arrows of both, each as long as its load is next to the largest drawn.
    assert list(lines.owner) == [0] * 7 + [1] * 7 + [0] * 7
    assert np.allclose(lines.vectors[0], [0, 0, -0.12 * scene.size])
    assert np.allclose(lines.vectors[-1], [0, (0.06 + 0.06 * 0.6 / 7.5) * scene.size, 0])
    # One case's alone, on the same model: its largest is now the longest there is.
    wind = viz.with_loads(scene, project, StudyLoads("case", 2))
    assert wind.members is scene.members and wind.nodes is scene.nodes
    assert words(wind) == ["2 kN", "0.6 kN/m"]
    assert np.allclose(wind.loads[1].vectors, [0, 0.12 * scene.size, 0])
    crowd = viz.model_scene(project, StudyLoads("case", 1))
    assert words(crowd) == ["7.5 kN/m", "7.5 kN/m"]


def test_a_combinations_loads_are_sized_and_labelled_times_their_factors():
    project = crowd_and_wind()
    project.add_load_case(LoadCase("Self-weight", "dead", self_weight=True))
    project.add_combination(Combination("ULS-2", "strength", {1: 1.05, 2: -1.5, 3: 1.35}))
    scene = viz.model_scene(project, StudyLoads("combination", 1))
    assert words(scene) == ["1.8 kN", "11.25 kN/m", "11.25 kN/m", "0.54 kN/m"]
    _, lines = scene.loads
    assert np.allclose(lines.vectors[0], [0, 0, -0.12 * scene.size])
    assert np.allclose(lines.vectors[-1], [0, (0.06 + 0.06 * 0.54 / 11.25) * scene.size, 0])
    # A factor below 0 turns its loads round, and the members' own weight has no arrows.
    turned = viz.with_loads(scene, project, StudyLoads("combination", 2))
    assert words(turned) == ["3 kN", "7.875 kN/m", "7.875 kN/m", "0.9 kN/m"]
    assert np.allclose(turned.loads[0].vectors, [[0, -0.22 * scene.size, 0]])
    assert (turned.loads[1].vectors[-7:, 1] < 0).all()


def test_the_labels_of_loads_are_in_the_units_shown_when_they_are_made():
    scene = viz.model_scene(crowd_and_wind(), StudyLoads("case", 2))
    assert words(scene) == ["2 kN", "0.6 kN/m"]
    units.use("US · kip, ft")
    assert words(scene) == ["0.45 kip", "0.0411 kip/ft"]


def test_the_reference_size_is_the_span_unless_members_are_much_shorter():
    """A 20 m line of 1 m members is sized from 2.5 members, not from its 20 m span."""
    scene = viz.model_scene(chain(20))
    assert scene.span == 20.0 and scene.size == 2.5
    assert viz.reference_size(scene.nodes, scene.members.segments[:0]) == 20.0  # no members
    # Members of no length, between nodes in one place, don't shrink it to nothing.
    assert viz.reference_size([[0, 0, 0], [0, 0, 0], [3, 0, 0]], [[0, 1], [1, 0], [0, 2]]) == 3.0
    portal = viz.model_scene(templates.portal_frame())
    assert portal.size == portal.span == 6.0


def test_auto_scale_draws_the_largest_movement_at_12_percent_of_the_size():
    assert viz.auto_scale(8.08e-3, 6.0) == 89.0     # to two significant figures
    assert viz.auto_scale(0.0, 6.0) == 1.0          # nothing moves


@pytest.mark.parametrize("name", list(PROJECTS))
def test_auto_scale_is_the_tk_rule_wherever_the_reference_size_is_the_span(name):
    """As the Tk app draws each project's deflected shape. Its span is that of the nodes
    analysed, so the node that no member uses in releases_and_moments.json doesn't count."""
    project = PROJECTS[name]()
    results = reports.analyze(project, modal=False, buckling=False)
    peak = max(np.linalg.norm(v[:3]) for v in results.static.displacements.values())
    tk = float(f"{0.12 * viz.span(results.mesh.model.nodes.values()) / peak:.2g}")
    geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    drawn = viz.static_sequence(results, geometry)
    assert viz.auto_scale(drawn.peak, geometry.size) == tk


def test_results_are_sized_by_the_members_analysed():
    """A node that no member uses is left out of the analysis, and so out of the size the
    results are drawn to, though not out of the model view's: 60 m from a 3 m cantilever,
    it would draw the cantilever's movements 2.5 times as large."""
    project = templates.cantilever()
    project.add_node(9, (60.0, 0.0, 0.0))
    results = reports.analyze(project, modal=False, buckling=False)
    assert viz.result_geometry(results.mesh, planar=True).size == 3.0
    assert viz.model_scene(project).size == 7.5      # 2.5 times the member, not the span
    # A line of short members is sized by them, as its scene is.
    results = reports.analyze(chain(20), modal=False, buckling=False)
    assert viz.result_geometry(results.mesh, planar=False).size == 2.5


# ---- results ----------------------------------------------------------------------------

def test_pieces_per_element_aim_for_eight_per_member_within_the_budget():
    assert viz.pieces_per_element(3, 8) == 1            # the portal frame: through the nodes
    assert viz.pieces_per_element(3, 3) == 3
    assert viz.pieces_per_element(1, 1) == 8
    assert viz.pieces_per_element(2046, 2) == 4         # 16,368 segments
    assert viz.pieces_per_element(19760, 1) == 5        # 98,800 segments, not 158,080
    assert viz.pieces_per_element(19760, 8) == 1        # over the budget, but one at least


@pytest.mark.parametrize("per_element", [1, 3])
def test_result_lines_share_the_nodes_and_run_through_every_element(per_element):
    project = templates.space_frame()
    project.settings.elements_per_member = 2
    mesh = reports.analyze(project, modal=False, buckling=False).mesh
    geometry = viz.result_geometry(mesh, planar=False, per_element=per_element)
    lines, plan = geometry.lines, geometry.plan
    assert geometry.per_element == per_element and plan.samples == per_element + 1
    assert len(lines.segments) == mesh.element_count * per_element
    assert len(lines.points) == len(mesh.nodes) + len(mesh.elements) * (2 * per_element - 1)
    # The project's nodes come first, where they are, and the members meeting at one share
    # it; every other point is inside one member, between two of its segments.
    assert lines.node_ids == mesh.nodes and lines.ids == list(project.members)
    assert np.array_equal(lines.points[:len(mesh.nodes)], [project.nodes[n] for n in mesh.nodes])
    uses = np.bincount(lines.segments.ravel(), minlength=len(lines.points))
    assert np.all(uses[len(mesh.nodes):] == 2)
    # Each member is one polyline from its start node to its end node.
    for k, mid in enumerate(lines.ids):
        mine = lines.segments[lines.owner == k]
        member = project.members[mid]
        assert lines.node_ids[mine[0, 0]] == member.start
        assert lines.node_ids[mine[-1, 1]] == member.end
        assert np.array_equal(mine[1:, 0], mine[:-1, 1])
    # Each element's samples are evenly spaced along it, ending exactly on its nodes, and
    # its segments join them in order.
    for e, bid in enumerate(plan.beams):
        beam = mesh.model.beams[bid]
        start, end = (np.asarray(mesh.model.nodes[n], dtype=float) for n in (beam.n1, beam.n2))
        samples = lines.points[plan.at[e]]
        along = np.linspace(0, 1, plan.samples)[:, None]
        assert np.allclose(samples, start + along * (end - start), rtol=0, atol=1e-12)
        assert np.array_equal(samples[0], start) and np.array_equal(samples[-1], end)
        assert np.array_equal(lines.segments[lines.element == e],
                              np.stack([plan.at[e][:-1], plan.at[e][1:]], axis=1))


def test_result_geometry_pickles_so_a_job_can_hand_it_back():
    project = templates.portal_frame()
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=True)
    copy = pickle.loads(pickle.dumps(geometry))
    assert copy.size == geometry.size == 6.0
    assert np.array_equal(copy.lines.points, geometry.lines.points)
    assert np.array_equal(copy.lines.segments, geometry.lines.segments)
    assert copy.plan.beams == geometry.plan.beams
    assert np.array_equal(viz.static_sequence(results, copy).displacement,
                          viz.static_sequence(results, geometry).displacement)


def test_the_deflected_shape_moves_each_node_by_its_result():
    project = templates.portal_frame()
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=True)
    shape = viz.static_sequence(results, geometry)
    assert shape.kind == "static" and shape.quantity == "Movement (mm)"
    assert len(shape) == 1 and not shape.periodic
    # Every analysis node is a point, and moves by its own result.
    displacements = results.static.displacements
    peak = max(np.linalg.norm(v[:3]) for v in displacements.values())
    for e, bid in enumerate(geometry.plan.beams):
        beam = results.mesh.model.beams[bid]
        ends = shape.displacement[geometry.plan.at[e][[0, -1]]]
        truth = [displacements[beam.n1][:3], displacements[beam.n2][:3]]
        assert np.allclose(ends, truth, rtol=0, atol=1e-12 * peak)
    distance = np.linalg.norm(shape.displacement, axis=1)
    assert shape.peak == distance.max() == pytest.approx(peak, rel=1e-12)
    assert np.allclose(shape.point_values, units.to_display("disp", distance))
    assert shape.value_range == (0.0, shape.point_values.max())
    assert np.array_equal(shape.frame(0).displacement, shape.displacement)


def test_a_planar_frame_is_drawn_in_its_plane():
    """Planar frame mode holds a member split into elements in the X-Z plane all along,
    so a member load across the plane mustn't bow a single element out of it."""
    project = templates.portal_frame()
    project.settings.elements_per_member = 1
    project.update_member_load(2, 2, MemberLoad(wy=10e3, wz=-15e3))
    results = reports.analyze(project, modal=False, buckling=False)
    held = viz.static_sequence(results, viz.result_geometry(results.mesh, planar=True))
    loose = viz.static_sequence(results, viz.result_geometry(results.mesh, planar=False))
    assert np.abs(held.displacement[:, 1]).max() <= 1e-15 * held.peak
    assert np.abs(loose.displacement[:, 1]).max() > 0.5 * held.peak


def test_stress_is_nan_and_grey_where_a_section_has_no_fibres():
    project = PROJECTS["releases_and_moments.json"]()
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    stress = viz.stress_sequence(results, geometry)
    assert stress.kind == "stress" and stress.displacement is None
    assert stress.note == "Grey members have no cy and cz on their section, so no stress."
    lines = geometry.lines
    without = {mid for mid, peaks in results.static.peak_stress.items() if peaks is None}
    assert without == {4}  # the typed-in "Plate" section
    # Each element's pieces show that element's own peak.
    for mid in lines.ids:
        peaks = results.static.peak_stress[mid]
        for k, bid in enumerate(results.mesh.elements[mid]):
            values = stress.segment_values[lines.element == geometry.plan.beams.index(bid)]
            assert len(values) == geometry.per_element
            if peaks is None:
                assert np.isnan(values).all()
            else:
                assert np.all(values == units.to_display("stress", peaks[k]))
    finite = stress.segment_values[np.isfinite(stress.segment_values)]
    assert stress.value_range == (0.0, finite.max())
    plain = reports.analyze(templates.cantilever(), modal=False, buckling=False)
    stress = viz.stress_sequence(plain, viz.result_geometry(plain.mesh, planar=True))
    assert np.isfinite(stress.segment_values).all() and stress.note == ""


def test_modes_cycle_from_the_whole_shape_and_are_normalised():
    project = templates.portal_frame()
    results = reports.analyze(project)
    geometry = viz.result_geometry(results.mesh, planar=True)
    mode = viz.mode_sequence(results, "mode", 0, geometry, frames=8)
    assert mode.kind == "mode" and mode.periodic and len(mode) == 8
    assert mode.title == f"Mode 1: {units.fmt(results.modal.frequencies[0])} Hz"
    distance = np.linalg.norm(mode.displacement, axis=1)
    assert distance.max() == pytest.approx(1.0, rel=1e-12) and mode.peak == 1.0
    assert np.array_equal(mode.point_values, distance) and mode.value_range == (0.0, 1.0)
    # Frame 0, what a still picture shows, is the whole shape; then it swings back.
    assert np.array_equal(mode.frame(0).displacement, mode.displacement)
    assert np.allclose(mode.frame(2).displacement, 0.0, atol=1e-15)
    assert np.array_equal(mode.frame(4).displacement, -mode.displacement)
    assert np.array_equal(mode.frame(8).displacement, mode.frame(0).displacement)
    # Its shape is the analysis's, scaled by one number.
    drawn = np.array([mode.displacement[geometry.lines.node_ids.index(n)] for n in (2, 3)])
    found = np.array([results.modal.shapes[0][n][:3] for n in (2, 3)])
    scale = np.linalg.norm(drawn[0]) / np.linalg.norm(found[0])
    assert np.allclose(drawn, scale * found, rtol=0, atol=1e-12)
    buckling = viz.mode_sequence(results, "buckling", 0, geometry)
    assert buckling.kind == "buckling" and len(buckling) == 48
    assert buckling.title == (f"Buckling mode 1: load factor "
                              f"{units.fmt(results.buckling.factors[0])}")
    assert np.linalg.norm(buckling.displacement, axis=1).max() == pytest.approx(1.0)


def beam_project(supports, planar):
    """One 6 m member along X, analysed as one element."""
    project = steel_project("Beam")
    project.settings.planar = planar
    project.settings.elements_per_member = 1
    project.add_node(1, (0.0, 0.0, 0.0))
    project.add_node(2, (6.0, 0.0, 0.0))
    project.add_member(1, MemberDef(1, 2, "Rect", "Steel"))
    for nid, dofs in supports.items():
        project.add_support(nid, dofs)
    return project


def test_a_mode_whose_nodes_only_turn_is_drawn_between_them():
    """A simply supported beam of one element bends in its first modes with its nodes only
    turning. Straight lines through the nodes would draw nothing; the shape functions draw
    the bend, at full size."""
    project = beam_project({1: ("ux", "uz"), 2: ("uz",)}, planar=True)
    results = reports.analyze(project, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=True)
    shape = results.modal.shapes[0]
    assert max(np.linalg.norm(v[:3]) for v in shape.values()) == 0.0
    mode = viz.mode_sequence(results, "mode", 0, geometry)
    assert mode.note == "" and mode.peak == 1.0
    middle = geometry.plan.at[0][geometry.plan.samples // 2]
    assert np.linalg.norm(mode.displacement[middle]) == pytest.approx(1.0)


@pytest.mark.parametrize("each", [1, 8])
def test_a_column_pinned_to_nodes_that_stand_still_is_drawn_buckled_between_them(each):
    """Its ends turn and its nodes don't, so with one element to the member no node moves at
    all; with more, the nodes along it do. Either way it is drawn as the half wave it is."""
    project = beam_project({1: FIXED, 2: ("uy", "uz", "rx", "ry", "rz")}, planar=False)
    project.settings.elements_per_member = each
    project.members[1].releases = "both"
    project.add_node_load(2, NodeLoad(fx=-1e3))
    results = reports.analyze(project, modal=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    mode = viz.mode_sequence(results, "buckling", 0, geometry)
    assert mode.note == "" and mode.peak == 1.0
    along = geometry.lines.points[:, 0] / 6.0
    bend = np.linalg.norm(mode.displacement, axis=1)
    assert bend == pytest.approx(np.sin(np.pi * along), abs=0.06 if each == 1 else 1e-3)
    moved = max(np.linalg.norm(v[:3]) for v in results.buckling.shapes[0].values())
    assert moved < 1e-9 if each == 1 else moved > 0.1


def test_a_mode_that_only_twists_the_members_stays_still_with_a_note():
    project = beam_project({1: FIXED}, planar=False)
    results = reports.analyze(project, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    twists = [k for k, shape in enumerate(results.modal.shapes)
              if np.linalg.norm(shape[2][:3]) < 1e-9 * abs(shape[2][3])]
    assert len(twists) == 1
    mode = viz.mode_sequence(results, "mode", twists[0], geometry)
    assert mode.note == "The members twist; the nodes don't move."
    assert not mode.displacement.any() and mode.peak == 0.0
    bends = viz.mode_sequence(results, "mode", 0, geometry)
    assert bends.note == "" and bends.peak == 1.0


def test_a_shape_only_twists_while_it_moves_a_millionth_of_its_turn_across_the_span():
    """The Tk app's rule: a shape whose largest movement is no more than a millionth of its
    largest turn (radians) times the model's span only twists the members. Here the beam
    is 6 m long and its end turns 1 rad about the beam, so 6 micrometres is the limit."""
    project = beam_project({1: FIXED}, planar=False)
    results = reports.analyze(project, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    for lift, note in ((5e-6, "The members twist; the nodes don't move."), (7e-6, "")):
        results.modal.shapes[0] = {1: np.zeros(6), 2: np.array([0.0, 0.0, lift, 1.0, 0.0, 0.0])}
        assert viz.mode_sequence(results, "mode", 0, geometry).note == note


def test_a_result_with_nothing_to_colour_still_has_a_colour_range():
    """An unloaded frame doesn't move, and a frame whose sections have no cy and cz has no
    stress: their colours still need a range that isn't empty."""
    project = beam_project({1: FIXED}, planar=False)
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=False)
    still = viz.static_sequence(results, geometry)
    assert still.peak == 0.0 and still.value_range == (0.0, 1.0)
    assert viz.auto_scale(still.peak, geometry.size) == 1.0
    plain = SectionDef("general", {"A": 0.02, "Iy": 6.7e-5, "Iz": 1.7e-5, "J": 4.6e-5})
    project.update_section("Rect", "Plain", plain)
    project.add_node_load(2, NodeLoad(fz=-1e3))
    results = reports.analyze(project, modal=False, buckling=False)
    stress = viz.stress_sequence(results, viz.result_geometry(results.mesh, planar=False))
    assert np.isnan(stress.segment_values).all() and stress.value_range == (0.0, 1.0)
    assert stress.note == "Grey members have no cy and cz on their section, so no stress."


def test_a_shape_the_results_dont_have_is_refused():
    results = reports.analyze(templates.cantilever())  # buckling skipped: no compression
    geometry = viz.result_geometry(results.mesh, planar=True)
    with pytest.raises(ValueError, match="no buckling analysis"):
        viz.mode_sequence(results, "buckling", 0, geometry)
    with pytest.raises(ValueError, match="'mode' or 'buckling'"):
        viz.mode_sequence(results, "modes", 0, geometry)
    modal = reports.analyze(templates.cantilever(), static=False, buckling=False)
    for sequence in (viz.static_sequence, viz.stress_sequence):
        with pytest.raises(ValueError, match="no static analysis"):
            sequence(modal, geometry)


def test_lines_and_cycles_need_a_piece_and_a_frame_at_least():
    results = reports.analyze(templates.portal_frame(), buckling=False)
    with pytest.raises(ValueError, match="at least one piece per element"):
        viz.result_geometry(results.mesh, planar=True, per_element=0)
    geometry = viz.result_geometry(results.mesh, planar=True)
    with pytest.raises(ValueError, match="at least one frame"):
        viz.mode_sequence(results, "mode", 0, geometry, frames=0)
    results.mesh.elements[2] = results.mesh.elements[2][:1]
    with pytest.raises(ValueError, match="the same number of elements"):
        viz.result_geometry(results.mesh, planar=True)


@pytest.mark.parametrize("name", list(PROJECTS))
def test_every_result_of_every_project_can_be_shown(name):
    project = PROJECTS[name]()
    results = reports.analyze(project)
    geometry = viz.result_geometry(results.mesh, planar=project.settings.planar)
    lines = geometry.lines
    sequences = [viz.static_sequence(results, geometry), viz.stress_sequence(results, geometry)]
    for kind, part in (("mode", results.modal), ("buckling", results.buckling)):
        if part is not None:
            sequences += [viz.mode_sequence(results, kind, k, geometry)
                          for k in range(len(part.shapes))]
    for sequence in sequences:
        assert sequence.lines is lines
        if sequence.displacement is not None:
            assert sequence.displacement.shape == lines.points.shape
            assert np.isfinite(sequence.displacement).all()
        if sequence.point_values is not None:
            values = sequence.point_values
            assert values.shape == (len(lines.points),)
        else:
            values = sequence.segment_values
            assert values.shape == (len(lines.segments),)
        low, high = sequence.value_range
        finite = values[np.isfinite(values)]
        assert low == 0.0 < high and np.all((0.0 <= finite) & (finite <= high * (1 + 1e-12)))


# ---- cameras ------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(viz.VIEWS))
@pytest.mark.parametrize("model", ["3D frame", "releases_and_moments.json"])
def test_views_fit_the_model_and_keep_z_up(name, model):
    """A box-shaped frame, and one with a node far off to one side: the model is centred
    as it is seen, not by the middle of its bounding box."""
    points = viz.model_scene(PROJECTS[model]()).nodes
    camera, matrix = seen(points, name)
    xy, _ = viz.to_screen(points, matrix, WIDTH, HEIGHT)
    # Inside the viewport, centred, and filling it but for the margin one way or the other.
    assert np.all((xy >= 0) & (xy <= [WIDTH, HEIGHT]))
    low, high = xy.min(axis=0), xy.max(axis=0)
    assert np.allclose(low, [WIDTH, HEIGHT] - high, atol=1e-3)
    assert max((high - low) / [WIDTH, HEIGHT]) == pytest.approx(1 / 1.08, rel=1e-6)
    # The eye is in front of every point, by more than the model's span: VTK clips what is
    # behind it.
    ahead = camera.focal_point - camera.position
    ahead /= np.linalg.norm(ahead)
    assert ((points - camera.position) @ ahead).min() > viz.span(points)
    base = np.array([[1.0, 2.0, 3.0]])
    (x0, y0), (x_up, y_up), (x_x, y_x), (x_y, y_y) = viz.to_screen(
        np.concatenate([base, base + [0, 0, 1], base + [1, 0, 0], base + [0, 1, 0]]),
        matrix, WIDTH, HEIGHT)[0]
    if name == "Top":   # X to the right and Y up the screen
        assert x_x > x0 and y_x == pytest.approx(y0, abs=1e-3)
        assert y_y > y0 and x_y == pytest.approx(x0, abs=1e-3)
    else:               # Z straight up the screen
        assert np.array_equal(camera.view_up, [0.0, 0.0, 1.0])
        assert y_up > y0 and x_up == pytest.approx(x0, abs=1e-3)


def test_a_view_can_keep_room_for_a_colour_bar():
    points = viz.model_scene(templates.portal_frame()).nodes
    _, matrix = seen(points, "Front", reserve_right=0.16)
    xy, _ = viz.to_screen(points, matrix, WIDTH, HEIGHT)
    usable = 0.84 * WIDTH
    assert xy[:, 0].min() == pytest.approx(usable - xy[:, 0].max(), abs=1e-3)
    assert xy[:, 0].max() < usable
    with pytest.raises(ValueError, match="reserve_right"):
        viz.fit_view(points, *viz.VIEWS["Front"], 1.0, reserve_right=1.0)


@pytest.mark.parametrize("make, filled", [(templates.portal_frame, 0), (templates.column, 1)])
def test_a_view_can_keep_room_for_a_title_and_a_colour_bar(make, filled):
    """The model sits in the middle of what is left, as large as fits there: from the
    front, the portal frame, wider than it is tall, fills the width left of the colour bar,
    and the column the height left under the title."""
    points = viz.model_scene(make()).nodes
    _, matrix = seen(points, "Front", reserve_right=0.16, reserve_top=0.2, margin=1.0)
    xy, _ = viz.to_screen(points, matrix, WIDTH, HEIGHT)
    usable = (0.84 * WIDTH, 0.8 * HEIGHT)
    for axis in (0, 1):
        assert xy[:, axis].min() == pytest.approx(usable[axis] - xy[:, axis].max(), abs=1e-3)
    assert xy[:, filled].max() - xy[:, filled].min() == pytest.approx(usable[filled], rel=1e-6)
    with pytest.raises(ValueError, match="reserve_top is a share of the height"):
        viz.fit_view(points, *viz.VIEWS["Front"], 1.0, reserve_top=-0.1)


@pytest.mark.parametrize("make, filled", [(templates.portal_frame, 0), (templates.column, 1)])
def test_a_view_can_keep_room_on_every_side(make, filled):
    points = viz.model_scene(make()).nodes
    _, matrix = seen(points, "Front", reserve_left=0.3, reserve_top=0.1, reserve_right=0.16,
                     reserve_bottom=0.2, margin=1.0)
    xy, _ = viz.to_screen(points, matrix, WIDTH, HEIGHT)
    clear = np.array([[0.3 * WIDTH, 0.84 * WIDTH], [0.2 * HEIGHT, 0.9 * HEIGHT]])
    low, high = xy.min(axis=0), xy.max(axis=0)
    assert np.allclose(low - clear[:, 0], clear[:, 1] - high, atol=1e-3)
    assert high[filled] - low[filled] == pytest.approx(np.ptp(clear[filled]), rel=1e-6)
    front = (points, *viz.VIEWS["Front"], 1.0)
    with pytest.raises(ValueError, match="reserve_left is a share of the width"):
        viz.fit_view(*front, reserve_left=1.0)
    with pytest.raises(ValueError, match="reserve_bottom is a share of the height"):
        viz.fit_view(*front, reserve_bottom=-0.1)
    for sides in ("reserve_left", "reserve_right"), ("reserve_top", "reserve_bottom"):
        with pytest.raises(ValueError, match="leaves no room between"):
            viz.fit_view(*front, **dict.fromkeys(sides, 0.5))


def test_pad_is_room_in_metres_whichever_way_the_view_is_filled():
    """In Front view the portal frame, 6 m by 4 m, fills the viewport's width, and the 5 m
    column its height: pad adds its metres to either."""
    aspect = WIDTH / HEIGHT
    portal = viz.model_scene(templates.portal_frame()).nodes
    column = viz.model_scene(templates.column()).nodes
    for pad in (0.0, 0.5):
        wide = viz.fit_view(portal, *viz.VIEWS["Front"], aspect, pad=pad)
        assert wide.parallel_scale == pytest.approx((3.0 + pad) / aspect * 1.08)
        tall = viz.fit_view(column, *viz.VIEWS["Front"], aspect, pad=pad)
        assert tall.parallel_scale == pytest.approx((2.5 + pad) * 1.08)


@pytest.mark.parametrize("make, name", [(templates.cantilever, "Side"),
                                        (templates.column, "Top")])
def test_a_model_seen_end_on_is_framed_by_its_span(make, name):
    """A straight member seen along its length is a point. As in the Tk app, the view is
    still 0.3 of the span across each way, not a few millimetres, and pad adds to that. A
    lone node, whose span is 1 m, is framed the same way."""
    points = viz.model_scene(make()).nodes
    whole = viz.span(points)
    camera = viz.fit_view(points, *viz.VIEWS[name], WIDTH / HEIGHT)
    assert camera.parallel_scale == pytest.approx(0.15 * whole * 1.08)
    # In a viewport twice as high as it is wide, the least width is what counts.
    camera = viz.fit_view(points, *viz.VIEWS[name], 0.5)
    assert camera.parallel_scale == pytest.approx(0.15 * whole / 0.5 * 1.08)
    camera = viz.fit_view(points, *viz.VIEWS[name], WIDTH / HEIGHT, pad=0.5)
    assert camera.parallel_scale == pytest.approx((0.15 * whole + 0.5) * 1.08)
    camera = viz.fit_view(points[:1], *viz.VIEWS["3D"], WIDTH / HEIGHT)
    assert camera.parallel_scale == pytest.approx(0.15 * 1.08)


def test_a_viewport_squashed_flat_still_gets_a_camera():
    """As in a window being resized: a viewport of no width, or of no height."""
    points = viz.model_scene(templates.portal_frame()).nodes
    for aspect in (0.0, np.inf):
        for reserve in (0.0, 0.16):
            camera = viz.fit_view(points, *viz.VIEWS["Front"], aspect, reserve_right=reserve)
            assert np.isfinite(camera.focal_point).all() and np.isfinite(camera.position).all()
            assert np.isfinite(camera.parallel_scale) and camera.parallel_scale > 0


# ---- cameras that keep clear of the cards over the view -------------------------------------

ASPECT = WIDTH / HEIGHT


def lattice(length, width, height):
    """Points all over the edges of a box of that size, as a truss's nodes and members are."""
    along = np.linspace(-0.5, 0.5, 41)
    ends = [(a, b) for a in (-0.5, 0.5) for b in (-0.5, 0.5)]
    box = [np.insert(np.tile(end, (len(along), 1)), axis, along, axis=1)
           for axis in range(3) for end in ends]
    return np.concatenate(box) * (length, width, height)


BRIDGE, TOWER = lattice(36.0, 3.0, 3.0), lattice(4.0, 4.0, 34.0)


def shares(points, camera, aspect=ASPECT):
    """Where the camera puts the points, in shares of the viewport from its top left."""
    xy, _ = viz.to_screen(points, camera_matrix(camera, aspect), 1.0, 1.0)
    return np.column_stack([xy[:, 0], 1.0 - xy[:, 1]])


def under(points, camera, cards, aspect=ASPECT):
    """The share of the points that stand under a card."""
    x, y = shares(points, camera, aspect).T
    hidden = [(x > left) & (x < right) & (y > top) & (y < foot)
              for left, top, right, foot in cards]
    return np.any(hidden, axis=0).mean() if hidden else 0.0


def same_camera(a, b):
    """Whether they are the same but for the rounding of the points' sums."""
    size = 1e-9 * a.parallel_scale
    return bool(np.allclose([*a.focal_point, *a.position, a.parallel_scale],
                            [*b.focal_point, *b.position, b.parallel_scale], rtol=1e-12, atol=size)
                and np.allclose(a.view_up, b.view_up, atol=1e-12))


@pytest.mark.parametrize("name", list(viz.VIEWS))
def test_a_fit_goes_by_the_outermost_points_wherever_they_come_among_many(name):
    """A large model's load arrows have far more points than a fit goes through at a time."""
    look = viz.VIEWS[name]
    _, up, right = viz.view_pose(*look)
    many = np.random.default_rng(5).uniform(-1.0, 1.0, (3 * viz.AT_ONCE + 7, 3))
    outermost = np.array([1.5 * way for way in (*np.eye(3), *-np.eye(3), right, -right, up, -up)])
    wanted = viz.fit_view(outermost, *look, ASPECT)
    for first in (0, viz.AT_ONCE - 5, 2 * viz.AT_ONCE, len(many) - 10):
        points = many.copy()
        points[first:first + 10] = outermost
        assert same_camera(viz.fit_view(points, *look, ASPECT), wanted)
        assert same_camera(viz.fit_clear(points, (), *look, ASPECT, ()), wanted)


@pytest.mark.parametrize("name", list(viz.VIEWS))
@pytest.mark.parametrize("room", [{}, {"reserve_right": 0.16, "reserve_top": 0.1, "pad": 0.4}])
def test_a_view_with_no_card_over_the_model_is_as_it_is_with_no_cards(name, room):
    points = viz.model_scene(templates.space_frame()).nodes
    fitted = viz.fit_view(points, *viz.VIEWS[name], ASPECT, **room)
    corners = [(0.0, 0.0, 0.03, 0.03), (0.98, 0.98, 1.0, 1.0)]
    for cards in ([], corners):
        assert same_camera(viz.fit_clear(points, points, *viz.VIEWS[name], ASPECT, cards, **room),
                           fitted)
    # Nor does one that hides nothing drawn, however much of the view it takes.
    assert same_camera(viz.fit_clear(points, (), *viz.VIEWS[name], ASPECT,
                                     [(0.0, 0.0, 1.0, 1.0)], **room), fitted)


def test_a_card_over_the_end_of_a_bridge_has_it_moved_and_drawn_as_large():
    """There is room under the card, so nothing needs to be smaller, nor to move sideways."""
    card = (0.0, 0.0, 0.35, 0.52)
    plain = viz.fit_view(BRIDGE, *viz.VIEWS["Front"], ASPECT)
    assert under(BRIDGE, plain, [card]) > 0.1
    clear = viz.fit_clear(BRIDGE, BRIDGE, *viz.VIEWS["Front"], ASPECT, [card])
    assert under(BRIDGE, clear, [card]) == 0.0
    assert clear.parallel_scale == plain.parallel_scale
    before, after = shares(BRIDGE, plain), shares(BRIDGE, clear)
    assert np.allclose(after[:, 0], before[:, 0], atol=1e-6) and after[:, 1].min() > 0.52
    assert after[:, 1].max() < 1.0


def test_tools_over_the_foot_of_a_tower_have_it_drawn_a_little_smaller_in_the_middle():
    """At the side it could be as large, but a model at the edge of the view looks lost."""
    tools = (0.3, 0.9, 0.7, 0.97)
    plain = viz.fit_view(TOWER, *viz.VIEWS["3D"], ASPECT)
    assert under(TOWER, plain, [tools]) > 0.0
    clear = viz.fit_clear(TOWER, TOWER, *viz.VIEWS["3D"], ASPECT, [tools])
    x, y = shares(TOWER, clear).T
    assert y.min() > 0.0 and y.max() < 0.9
    assert (x.min() + x.max()) / 2 == pytest.approx(0.5, abs=1e-6)
    assert plain.parallel_scale < clear.parallel_scale < 1.12 * plain.parallel_scale


def test_a_model_is_never_drawn_under_least_size_to_be_clear_of_the_cards():
    """In a window too small for the model beside its cards, they hide as little of it as they
    can."""
    cards = [(0.0, 0.0, 0.9, 0.6), (0.3, 0.7, 1.0, 1.0)]
    for points in (BRIDGE, TOWER):
        plain = viz.fit_view(points, *viz.VIEWS["3D"], ASPECT)
        best = viz.fit_clear(points, points, *viz.VIEWS["3D"], ASPECT, cards)
        assert 0.0 < under(points, best, cards) <= under(points, plain, cards)
        assert best.parallel_scale <= plain.parallel_scale / viz.LEAST_SIZE * (1 + 1e-9)


def test_a_view_that_still_shows_everything_well_stays_as_it_is():
    look = viz.VIEWS["Front"]
    card = (0.0, 0.0, 0.35, 0.52)
    now = viz.fit_clear(BRIDGE, BRIDGE, *look, ASPECT, [card])

    def again(points, cards=(card,), **room):
        return viz.fit_clear(points, points, *look, ASPECT, list(cards), now, **room)

    assert again(BRIDGE) is now and again(0.95 * BRIDGE) is now and again(BRIDGE, ()) is now
    # But not where some of the model is out of sight, or its supports are, where a card has
    # grown over it, where it would be drawn a good deal larger, or where the colour bar goes.
    grown = (0.0, 0.0, 0.35, 0.75)
    for points, cards, room in ((1.2 * BRIDGE, (card,), {}), (BRIDGE, (card,), {"pad": 3.0}),
                                (BRIDGE, (grown,), {}), (0.8 * BRIDGE, (card,), {}),
                                (BRIDGE, (card,), {"reserve_right": 0.16}),
                                (BRIDGE, (card,), {"reserve_top": 0.75})):
        fresh = viz.fit_clear(points, points, *look, ASPECT, list(cards), **room)
        assert again(points, cards, **room) is not now
        assert same_camera(again(points, cards, **room), fresh)
        assert under(points, fresh, cards) == 0.0


def test_whatever_the_model_and_the_cards_all_of_it_is_in_sight_and_no_more_is_hidden():
    rng = np.random.default_rng(29)
    moved = 0
    for _ in range(300):
        points = lattice(*10.0 ** rng.uniform(-1, 2, 3)) + rng.uniform(-50, 50, 3)
        aspect, look = rng.uniform(0.5, 3.0), viz.VIEWS[rng.choice(list(viz.VIEWS))]
        cards = []
        for _ in range(rng.integers(0, 5)):
            left, top = rng.uniform(0.0, 0.8, 2)
            cards.append((left, top, *(np.array([left, top]) + rng.uniform(0.05, 0.6, 2))))
        room = {"pad": rng.choice([0.0, 0.5]), "reserve_right": rng.choice([0.0, 0.16]),
                "reserve_top": rng.choice([0.0, 0.1])}
        plain = viz.fit_view(points, *look, aspect, **room)
        best = viz.fit_clear(points, points, *look, aspect, cards, **room)
        x, y = shares(points, best, aspect).T
        assert x.min() >= 0.0 and x.max() <= 1.0 - room["reserve_right"]
        assert y.min() >= room["reserve_top"] and y.max() <= 1.0
        hidden = under(points, plain, cards, aspect)
        assert under(points, best, cards, aspect) <= hidden
        assert (plain.parallel_scale * (1 - 1e-9) <= best.parallel_scale
                <= plain.parallel_scale / viz.LEAST_SIZE * (1 + 1e-9))
        if hidden == 0.0:
            assert same_camera(best, plain)
        moved += not same_camera(best, plain)
        # The camera it gives is one it keeps.
        assert viz.fit_clear(points, points, *look, aspect, cards, best, **room) is best
    assert moved > 60


def test_a_viewport_squashed_flat_or_a_model_of_nothing_still_gets_a_camera_beside_cards():
    points = viz.model_scene(templates.portal_frame()).nodes
    for aspect in (0.0, 1.0, np.inf):
        for given in (points, points[:1], points[:0]):
            camera = viz.fit_clear(given, given, *viz.VIEWS["Front"], aspect,
                                   [(0.0, 0.0, 0.6, 0.6), (-2.0, -1.0, 9.0, 7.0)])
            assert np.isfinite([*camera.focal_point, *camera.position, camera.parallel_scale]).all()
            again = viz.fit_clear(given, given, *viz.VIEWS["Front"], aspect, [], camera)
            assert np.isfinite(again.parallel_scale)


# ---- picking ------------------------------------------------------------------------------

def portal_on_screen():
    scene = viz.model_scene(templates.portal_frame())
    _, matrix = seen(scene.nodes, "Front")
    cache = viz.screen_cache(scene.members, matrix, WIDTH, HEIGHT)
    return scene, cache, {n: cache.xy[i] for i, n in enumerate(scene.node_ids)}


def test_picks_find_nodes_members_and_empty_space():
    _, cache, at = portal_on_screen()
    assert viz.pick(cache, at[2] + (-3, 3)) == ("node", 2)   # up and left, off the members
    middle = (at[2] + at[3]) / 2
    assert viz.pick(cache, middle + (0, 4)) == ("member", 2)
    assert viz.pick(cache, middle - (0, 40)) is None
    assert viz.pick(cache, (WIDTH - 1, HEIGHT - 1)) is None


def test_members_are_picked_from_either_side():
    _, cache, at = portal_on_screen()
    column, beam = (at[1] + at[2]) / 2, (at[2] + at[3]) / 2
    assert viz.pick(cache, column + (-4, 0)) == viz.pick(cache, column + (4, 0)) == ("member", 1)
    assert viz.pick(cache, beam + (0, -4)) == viz.pick(cache, beam + (0, 4)) == ("member", 2)


def test_a_node_wins_where_members_meet_unless_a_member_is_clearly_nearer():
    """Member 2 runs right from node 2. Just above it, the node wins while it is no more
    than 2 px further away than the member."""
    _, cache, at = portal_on_screen()
    assert viz.pick(cache, at[2] + (2, 1)) == ("node", 2)
    assert viz.pick(cache, at[2] + (5, 1)) == ("member", 2)


def test_of_nodes_under_a_pixel_apart_the_one_nearer_the_eye_is_picked():
    """Distances count to the pixel: a node just behind another, a fraction of a pixel
    nearer the pointer, doesn't take the pick from the one in front. A pixel further on,
    it does."""
    lines = viz.Lines(np.zeros((2, 3)), np.zeros((0, 2), dtype=np.int64),
                      np.zeros(0, dtype=np.int64), [], ["front", "behind"])
    xy = np.array([[100.0, 100.0], [100.4, 100.0]], dtype=np.float32)
    cache = viz.ScreenCache(lines, xy, np.array([0.2, 0.6]), np.zeros((4, 0), dtype=np.float32))
    assert viz.pick(cache, (100.4, 100.0)) == ("node", "front")
    assert viz.pick(cache, (101.6, 100.0)) == ("node", "behind")


def crossing_members():
    """Two members that cross on the screen, seen from the front: member 1 starts nearer
    the eye than member 2 but runs away from it, and is behind member 2 where they cross.
    Both are at 45 degrees on the screen. Returns the ScreenCache and the camera's matrix."""
    project = steel_project()
    for nid, xyz in {1: (0.0, 0.0, 0.0), 2: (4.0, 6.0, 4.0), 3: (0.0, 1.0, 4.0),
                     4: (4.0, 1.0, 0.0)}.items():
        project.add_node(nid, xyz)
    project.add_member(1, MemberDef(1, 2, "Rect", "Steel"))
    project.add_member(2, MemberDef(3, 4, "Rect", "Steel"))
    scene = viz.model_scene(project)
    _, matrix = seen(scene.nodes, "Front")
    return viz.screen_cache(scene.members, matrix, WIDTH, HEIGHT), matrix


def test_picks_stop_at_the_ends_of_members():
    _, cache, at = portal_on_screen()
    assert viz.pick(cache, at[3] + (20, 0)) is None     # past node 3, in line with member 2
    # Just past the end of a slanting member: in line with it, but too far from its end.
    cache, _ = crossing_members()
    end = cache.xy[cache.lines.node_ids.index(2)]
    assert viz.pick(cache, end + (5.9, 5.9)) is None
    assert viz.pick(cache, end + (3, 3)) == ("node", 2)


def test_picks_take_what_is_nearer_the_eye():
    """Seen from the front, the 3D frame's back columns hide behind its front ones."""
    scene = viz.model_scene(templates.space_frame())
    _, matrix = seen(scene.nodes, "Front")
    cache = viz.screen_cache(scene.members, matrix, WIDTH, HEIGHT)
    at = {n: cache.xy[i] for i, n in enumerate(scene.node_ids)}
    assert np.allclose(at[1], at[4], atol=1e-3)                  # node 4 is behind node 1
    assert viz.pick(cache, at[1]) == ("node", 1)
    assert viz.pick(cache, (at[1] + at[5]) / 2 + (2, 0)) == ("member", 1)    # not 4
    assert viz.pick(cache, (at[5] + at[6]) / 2 + (0, 2)) == ("member", 5)    # not 7


def test_where_members_cross_the_one_nearer_the_eye_there_is_picked():
    cache, matrix = crossing_members()
    (crossing,), _ = viz.to_screen(np.array([[2.0, 3.0, 2.0]]), matrix, WIDTH, HEIGHT)
    assert viz.pick(cache, crossing) == ("member", 2)


def test_picks_find_a_moved_shape_where_it_is_drawn():
    """A front end picks among the points it draws, in float32, here a deflected
    cantilever: its tip is picked where it is drawn, not where it was."""
    project = templates.cantilever()
    results = reports.analyze(project, modal=False, buckling=False)
    geometry = viz.result_geometry(results.mesh, planar=True)
    shape = viz.static_sequence(results, geometry)
    scale = viz.auto_scale(shape.peak, viz.model_scene(project).size)
    drawn = (geometry.lines.points + scale * shape.displacement).astype(np.float32)
    _, matrix = seen(drawn, "Front")
    cache = viz.screen_cache(geometry.lines, matrix, WIDTH, HEIGHT, points=drawn)
    tip = geometry.lines.node_ids.index(2)
    assert viz.pick(cache, cache.xy[tip]) == ("node", 2)
    (was,), _ = viz.to_screen(geometry.lines.points[[tip]], matrix, WIDTH, HEIGHT)
    assert np.linalg.norm(was - cache.xy[tip]) > 50 and viz.pick(cache, was) is None
    assert viz.pick(cache, cache.xy[len(geometry.lines.node_ids) + 3]) == ("member", 1)
    with pytest.raises(ValueError, match="points"):
        viz.screen_cache(geometry.lines, matrix, WIDTH, HEIGHT, points=drawn[1:])


def test_points_in_double_precision_land_to_a_fraction_of_a_pixel_far_from_the_origin():
    """Moving the portal frame and its camera 500 km together moves nothing on the screen,
    with float64 points. In float32 it would be pixels off out there."""
    points = viz.model_scene(templates.portal_frame()).nodes
    far = points + [5e5, 5e5, 0.0]
    here, _ = viz.to_screen(points, seen(points, "Front")[1], WIDTH, HEIGHT)
    there, _ = viz.to_screen(far, seen(far, "Front")[1], WIDTH, HEIGHT)
    assert np.abs(there - here).max() < 1e-3


# ---- readouts -----------------------------------------------------------------------------

def test_readouts_describe_what_was_picked_with_its_results():
    project = templates.portal_frame()
    results = reports.analyze(project)
    assert viz.readout(None, project, results) == ""
    assert viz.readout(("node", 2), project) == "Node 2 at (0, 0, 4) m"
    assert viz.readout(("member", 2), project) == "Member 2: node 2 to 3, 6 m, IPE 300"
    assert viz.readout(("node", 1), project, results) == (
        "Node 1 at (0, 0, 0) m; doesn't move; "
        "reaction Fx 6.597, Fy 0, Fz 45.8 kN, Mx 0, My 3.935, Mz 0 kN·m")
    assert viz.readout(("node", 2), project, results) == (
        "Node 2 at (0, 0, 4) m; moves 3.416 mm (ux 3.414, uy 0, uz -0.1142)")
    assert viz.readout(("member", 2), project, results) == (
        "Member 2: node 2 to 3, 6 m, IPE 300; N -16.6 kN, peak stress 74.04 MPa")
    # 75.69 MPa when the example's HEB 200 was typed in: its worked-out properties differ in the
    # fifth figure (A 78.081 cm², Iy 5696.2 cm⁴)
    assert viz.readout(("member", 3), project, results) == (
        "Member 3: node 4 to 3, 4 m, HEB 200; N -51.49 to -49.09 kN, peak stress 75.68 MPa")
    # The same over the deflected shape or the stresses, which show the static result.
    geometry = viz.result_geometry(results.mesh, planar=True)
    for shown in (viz.static_sequence(results, geometry), viz.stress_sequence(results, geometry)):
        for hit in (("node", 2), ("member", 3)):
            assert viz.readout(hit, project, results, shown) == viz.readout(hit, project, results)


def test_readouts_over_a_mode_give_the_movement_in_that_shape():
    project = templates.portal_frame()
    results = reports.analyze(project)
    geometry = viz.result_geometry(results.mesh, planar=True)
    mode = viz.mode_sequence(results, "mode", 0, geometry)
    value = mode.point_values[geometry.lines.node_ids.index(2)]
    assert viz.readout(("node", 2), project, results, mode) == (
        f"Node 2 at (0, 0, 4) m; relative movement {units.fmt(value)}")
    assert viz.readout(("member", 2), project, results, mode) == (
        "Member 2: node 2 to 3, 6 m, IPE 300")
    buckling = viz.mode_sequence(results, "buckling", 0, geometry)
    value = buckling.point_values[geometry.lines.node_ids.index(2)]
    assert viz.readout(("node", 2), project, results, buckling) == (
        f"Node 2 at (0, 0, 4) m; relative movement {units.fmt(value)}")


def test_a_reaction_gives_its_moments_if_it_has_any():
    """A support that holds only a turn carries a moment and no force: its readout mustn't
    say it carries nothing. A pin and a roller carry no moment, and say none."""
    project = templates.portal_frame()
    project.add_support(3, ("ry",))
    results = reports.analyze(project, modal=False, buckling=False)
    assert viz.readout(("node", 3), project, results).endswith(
        "; reaction Fx 0, Fy 0, Fz 0 kN, Mx 0, My 40.28, Mz 0 kN·m")
    project = templates.simply_supported()
    results = reports.analyze(project, modal=False, buckling=False)
    assert viz.readout(("node", 1), project, results) == (
        "Node 1 at (0, 0, 0) m; doesn't move; reaction Fx 0, Fy 0, Fz 30 kN")


def test_readouts_say_only_what_the_results_hold():
    """A member without fibres has no stress, and a node the analysis left out, as one
    joined to no member, has no movement or reaction, though it has a support."""
    project = PROJECTS["releases_and_moments.json"]()
    results = reports.analyze(project, modal=False, buckling=False)
    assert viz.readout(("member", 4), project, results) == (
        "Member 4: node 3 to 5, 3 m, Plate; N 7.535 to 9.035 kN")
    assert 8 in project.supports
    assert viz.readout(("node", 8), project, results) == "Node 8 at (10, 10, 10) m"


def test_readouts_show_round_off_as_zero():
    """Round-off reads as 0, as in the result tables, though measured against the node's
    or member's own values: an axial force under a hundred-millionth of the member's largest
    force, such as rounding gives a member loaded square to its axis, and a movement, a
    reaction force or a reaction moment under a billionth of the largest of its three. Here
    it is added to a cantilever's results, which have none."""
    project = templates.cantilever()
    results = reports.analyze(project, modal=False, buckling=False)
    static = results.static
    static.diagrams[1]["N"] = 1e-5 * np.linspace(-1.0, 1.0, len(static.diagrams[1]["N"]))
    static.displacements[2] = static.displacements[2] + [1e-15, -1e-15, 0, 0, 0, 0]
    static.reactions[1] = static.reactions[1] + [1e-6, 0, 0, 1e-8, 0, 0]
    assert viz.readout(("member", 1), project, results) == (
        "Member 1: node 1 to 2, 3 m, Rect 100x200; N 0 kN, peak stress 45 MPa")
    assert viz.readout(("node", 2), project, results) == (
        "Node 2 at (3, 0, 0) m; moves 6.75 mm (ux 0, uy 0, uz -6.75)")
    assert viz.readout(("node", 1), project, results) == (
        "Node 1 at (0, 0, 0) m; doesn't move; reaction Fx 0, Fy 0, Fz 10 kN, "
        "Mx 0, My -30, Mz 0 kN·m")
    static.diagrams[1]["N"] = 1e-3 * np.ones(len(static.diagrams[1]["N"]))  # 1e-7 of 10 kN
    assert "; N 1.000e-06 kN," in viz.readout(("member", 1), project, results)


def test_readouts_of_what_is_gone_are_empty():
    """A view drawn before an edit can still find a node or member that is gone."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    assert viz.readout(("node", 99), project, results) == ""
    assert viz.readout(("member", 99), project, results) == ""

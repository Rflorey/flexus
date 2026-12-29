"""The members drawn as solids (flexus.gui.qt.render3d, Solid mode) on an off-screen PyVista
plotter, with no Qt involved: one mesh in the look's member colour with its edges, no node
dots; a click on a solid picks its member, the one in front where two overlap; the selection
coloured and outlined; a shape's frames moving the solid in place; and the normal stress in
the diverging scale."""

import dataclasses

import numpy as np
import pytest
import pyvista as pv

from flexus.app import reports, solids, templates, viz
from flexus.app import views as rules
from flexus.core.model.project import (LoadCase, MaterialDef, MemberDef, Project,
                                       StudyLoads)
from flexus.core.sections import catalogues
from flexus.gui import themes
from flexus.gui.qt.render3d import (ACCENT_LIFT_LIGHT, EDGE_LIGHT, HOVER_TINT, SOLID_LIGHT,
                                    SceneRenderer, vtk_colour)

SIZE = (640, 420)


@pytest.fixture
def plotter():
    shown = pv.Plotter(off_screen=True, window_size=SIZE)
    shown.render_window.SetMultiSamples(0)
    yield shown
    shown.close()


def daylight(renderer):
    look = themes.theme("daylight")
    renderer.set_colors(**themes.view_colors(look))
    return look


def solid_scene(project):
    return dataclasses.replace(viz.model_scene(project), solids=solids.shapes(project))


def surface(renderer, layer="members"):
    return renderer.actors(layer)[0].GetMapper().GetInput()


def rgb_of(hex_colour):
    return np.round(np.array(vtk_colour(hex_colour)) * 255)


@pytest.fixture(scope="module")
def footbridge():
    project = templates.footbridge()
    return project, reports.analyze(project, modal=True, buckling=False)


def test_the_members_are_one_lit_mesh_in_the_member_colour_with_their_edges(plotter):
    project = templates.footbridge()
    renderer = SceneRenderer(plotter)
    look = daylight(renderer)
    scene = solid_scene(project)
    renderer.show_model(scene, labels=False)
    renderer.set_view("3D")
    body, edges = renderer.actors("members")
    solid = solids.build(scene.solids, scene.members)
    mesh = body.GetMapper().GetInput()
    assert mesh.GetNumberOfCells() == len(solid.triangles) and mesh.n_points == len(solid.points)
    assert (np.asarray(mesh.point_data["rgb"]) == rgb_of(look.color("member").hex)).all()
    assert body.prop.lighting and body.prop.ambient == SOLID_LIGHT["ambient"]
    assert body.prop.specular == SOLID_LIGHT["specular"]
    assert edges.GetMapper().GetInput().n_lines == len(solid.edges)
    assert edges.prop.color == pv.Color(EDGE_LIGHT[0]) and edges.prop.opacity == EDGE_LIGHT[1]
    assert edges.GetMapper().GetInput().GetPoints() is mesh.GetPoints()  # shared
    assert renderer.actors("nodes") == []  # the solids cover the nodes
    assert renderer.actors("supports")  # still drawn
    plotter.render()


def test_without_solids_the_members_are_lines_and_the_nodes_dots(plotter):
    renderer = SceneRenderer(plotter)
    renderer.show_model(viz.model_scene(templates.footbridge()), labels=False)
    assert len(renderer.actors("members")) == 1 and renderer.actors("nodes")
    assert renderer.actors("members")[0].GetMapper().GetInput().n_lines == 131


def two_beams():
    """Two IPE 300 beams along X, one 2 m in front of the other (towards -Y)."""
    project = Project(title="Two")
    project.add_material("S355", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("IPE 300", catalogues.lookup("IPE 300"))
    project.add_nodes([(1, (0.0, 0.0, 0.0)), (2, (4.0, 0.0, 0.0)), (3, (0.0, 2.0, 0.0)),
                       (4, (4.0, 2.0, 0.0))])
    project.add_members([(1, MemberDef(1, 2, "IPE 300", "S355")),
                         (2, MemberDef(3, 4, "IPE 300", "S355"))])
    return project


def test_a_click_on_a_solid_picks_its_member_and_the_one_in_front_where_two_overlap(plotter):
    project = two_beams()
    renderer = SceneRenderer(plotter)
    scene = solid_scene(project)
    renderer.show_model(scene, labels=False)
    renderer.set_view("Front")  # from -Y: member 1 in front of member 2
    plotter.render()
    # A point on member 1's top flange, well away from its line on the screen.
    flange, _ = renderer.to_display(np.array([[2.0, 0.0, 0.14]]))
    line, _ = renderer.to_display(np.array([[2.0, 0.0, 0.0]]))
    assert np.hypot(*(flange[0] - line[0])) > 6  # beyond a line's reach
    assert renderer.pick(*flange[0]) == ("member", 1)
    lines_only = SceneRenderer(pv.Plotter(off_screen=True, window_size=SIZE))
    try:
        lines_only.show_model(viz.model_scene(project), labels=False)
        lines_only.plotter.renderer.GetActiveCamera().DeepCopy(
            plotter.renderer.GetActiveCamera())
        assert lines_only.pick(*flange[0]) is None  # drawn as a line, nothing is there
    finally:
        lines_only.plotter.close()
    # Off the solids, nothing.
    above, _ = renderer.to_display(np.array([[2.0, 0.0, 0.6]]))
    assert renderer.pick(*above[0]) is None


def test_a_selected_solid_is_in_the_accent_and_outlined_and_one_under_the_pointer_tinted(
        plotter):
    project = two_beams()
    renderer = SceneRenderer(plotter)
    look = daylight(renderer)
    scene = solid_scene(project)
    renderer.show_model(scene, labels=False)
    renderer.set_view("3D")
    mesh = surface(renderer)
    rgb = np.asarray(mesh.point_data["rgb"])
    member = renderer._solid.member
    accent = np.minimum(np.round(rgb_of(look.color("accent").hex) * ACCENT_LIFT_LIGHT), 255)
    steel = rgb_of(look.color("member").hex)
    renderer.highlight("member", 2)
    assert (rgb[member == 1] == accent).all() and (rgb[member == 0] == steel).all()
    outline = renderer.actors("selection")
    assert len(outline) == 1 and outline[0].prop.color == pv.Color(look.scene["text"])
    plotter.screenshot(return_img=True)  # drawn, which works the silhouette out
    assert outline[0].GetMapper().GetInput().GetNumberOfLines() > 0  # the silhouette, as seen
    assert renderer.hover(("member", 1))
    tinted = np.round(steel * (1 - HOVER_TINT) + accent * HOVER_TINT)
    assert (rgb[member == 0] == tinted).all() and (rgb[member == 1] == accent).all()
    renderer.hover(None)
    renderer.highlight(None, None)
    assert (rgb == steel).all() and renderer.actors("selection") == []


def test_a_shapes_frames_move_the_solid_in_place(plotter, footbridge):
    project, results = footbridge
    geometry = viz.result_geometry(results.mesh, planar=False)
    shapes = solids.solved_shapes(results)
    sequence = rules.sequence(results, geometry, rules.MODES, 0, shapes)
    renderer = SceneRenderer(plotter)
    renderer.show_result(solid_scene(project), sequence, 2.0)
    renderer.set_view("3D")
    mesh = surface(renderer, "result")
    points, normals = mesh.GetPoints(), mesh.GetPointData().GetNormals()
    frames = sequence.solid
    base = (frames.solid.points - renderer.origin).astype(np.float32)
    for phase in (0, 12, 30):
        renderer.set_phase(phase)
        amplitude = 2.0 * sequence.amplitudes[phase]
        assert surface(renderer, "result") is mesh and mesh.GetPoints() is points
        assert np.asarray(mesh.points) == pytest.approx(
            base + amplitude * frames.moves.astype(np.float32), abs=1e-5)
        assert np.asarray(mesh.point_data["Normals"]) == pytest.approx(
            frames.solid.normals + amplitude * frames.turns, abs=1e-5)
    assert mesh.GetPointData().GetNormals() is normals
    # The lines, which picks go by, move with it.
    lines = np.asarray(renderer._poly.points)
    assert lines == pytest.approx((geometry.lines.points - renderer.origin)
                                  + 2.0 * sequence.amplitudes[30] * sequence.displacement,
                                  abs=1e-5)


def test_the_normal_stress_colours_the_solids_in_the_diverging_scale(plotter, footbridge):
    project, results = footbridge
    geometry = viz.result_geometry(results.mesh, planar=False)
    sequence = rules.sequence(results, geometry, rules.STRESS,
                              shapes=solids.solved_shapes(results))
    renderer = SceneRenderer(plotter)
    daylight(renderer)
    renderer.show_result(solid_scene(project), sequence, 1.0)
    rgb = np.asarray(surface(renderer, "result").point_data["rgb"]).astype(int)
    values = sequence.solid.values
    hot, cold = rgb[values > 100], rgb[values < -100]
    assert len(hot) and len(cold)
    assert (hot[:, 0] > hot[:, 2] + 60).all() and (cold[:, 2] > cold[:, 0] + 60).all()
    middle = rgb[np.abs(values) < 2]
    assert (np.abs(middle[:, 0] - middle[:, 2]) < 40).all()  # grey about 0
    body = renderer.actors("result")[0]
    assert body.prop.ambient == 0.32 and body.prop.diffuse == 0.72
    assert renderer.legend_colours is not None  # its colour bar, in a picture
    assert renderer.actors("original")  # the members where they stood, in grey lines
    plotter.render()


def test_over_a_result_a_marked_solid_keeps_its_colours_and_is_outlined(plotter, footbridge):
    """Daylight's accent is a blue like the normal stress's compression: a selected member
    filled with it would read as one in heavy compression, and hide its own stress."""
    project, results = footbridge
    geometry = viz.result_geometry(results.mesh, planar=False)
    sequence = rules.sequence(results, geometry, rules.STRESS,
                              shapes=solids.solved_shapes(results))
    renderer = SceneRenderer(plotter)
    look = daylight(renderer)
    renderer.show_result(solid_scene(project), sequence, 1.0)
    rgb = np.asarray(surface(renderer, "result").point_data["rgb"])
    before = rgb.copy()
    renderer.highlight("member", 96)
    accent = pv.Color(look.color("accent").hex)
    assert renderer.hover(("member", 7))
    chosen, pointed = renderer.actors("selection"), renderer.actors("hover")
    assert [actor.prop.color for actor in chosen + pointed] == [accent, accent]
    assert chosen[0].prop.line_width > pointed[0].prop.line_width
    assert (rgb == before).all()
    plotter.screenshot(return_img=True)  # drawn, which works the outlines out
    for actor in renderer.actors("selection") + renderer.actors("hover"):
        assert actor.GetMapper().GetInput().GetNumberOfLines() > 0
    renderer.hover(None)
    renderer.highlight(None, None)
    assert renderer.actors("selection") == [] and renderer.actors("hover") == []


def test_the_solids_are_built_once_whatever_loads_are_drawn_on_them(plotter, monkeypatch):
    project = templates.portal_frame()
    project.add_load_case(LoadCase("Wind", "wind"))
    built = []
    real = solids.build
    monkeypatch.setattr(solids, "build", lambda *a: built.append(1) or real(*a))
    renderer, scene = SceneRenderer(plotter), solid_scene(project)
    renderer.show_model(scene)
    other = viz.with_loads(scene, project, StudyLoads("case", 2))
    renderer.show_loads(other)
    assert renderer.actors("loads") == [] and len(renderer.actors("members")) == 2
    renderer.show_model(other)
    assert built == [1]


def test_a_picture_of_the_view_draws_its_solids_as_the_view_does(plotter, footbridge):
    project, _ = footbridge
    renderer = SceneRenderer(plotter)
    renderer.show_model(solid_scene(project), labels=False)
    renderer.highlight("member", 96)
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter)
        copy.draw_as(renderer)
        assert len(copy.actors("members")) == 2
        assert copy._solid is not None and copy.selection == ("member", 96)
    finally:
        copy_plotter.close()

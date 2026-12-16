"""The 3D view's drawing (flexus.gui.qt.render3d) on an off-screen PyVista plotter, with no
Qt involved: what is drawn and in which colours, what a click picks, the selection, the
views, and a model far from the origin."""

import numpy as np
import pytest
import pyvista as pv

from flexus.app import templates, viz
from flexus.core.dofs import DOF_NAMES as FIXED
from flexus.core.model.project import MemberDef, NodeLoad
from flexus.gui import palette
from flexus.gui.qt.render3d import SceneRenderer

from .pictures import pixels_of

SIZE = (640, 420)


@pytest.fixture
def plotter():
    shown = pv.Plotter(off_screen=True, window_size=SIZE)
    shown.render_window.SetMultiSamples(0)
    yield shown
    shown.close()


def draw(plotter, project, view=None, **options):
    """Draw ``project`` with a new renderer on ``plotter``: (renderer, scene)."""
    renderer = SceneRenderer(plotter)
    scene = viz.model_scene(project)
    renderer.show_model(scene, **options)
    renderer.set_view(view or ("Front" if project.settings.planar else "3D"))
    return renderer, scene


def picture(plotter):
    plotter.render()  # off screen, pyvista would otherwise repeat the picture it last took
    return plotter.screenshot(return_img=True)


def on_screen(renderer, scene):
    """Where each node is drawn: node id -> display pixel (x, y), from the bottom left."""
    xy, _ = renderer.to_display(scene.nodes)
    return {nid: xy[i] for i, nid in enumerate(scene.node_ids)}


def moved(project, by):
    """``project`` with every node moved ``by`` (x, y, z) metres."""
    for nid, xyz in list(project.nodes.items()):
        project.update_node(nid, nid, tuple(np.add(xyz, by)))
    return project


def test_the_model_is_drawn_in_its_colours_and_picked_where_it_is_drawn(plotter):
    renderer, scene = draw(plotter, templates.portal_frame())
    drawn = picture(plotter)
    for colour in (palette.MEMBER, palette.SUPPORT, palette.LOAD, palette.INK):
        assert pixels_of(colour, drawn) > 100, colour
    at = on_screen(renderer, scene)
    assert renderer.pick(*at[3]) == ("node", 3)
    assert renderer.pick(*((at[2] + at[3]) / 2 + (0, 3))) == ("member", 2)
    assert renderer.pick(2, 2) is None


def test_each_load_arrow_has_a_head_and_a_moment_two(plotter):
    """Heads are copies of one cone, drawn by the graphics card, one at each arrow's tip."""
    project = templates.portal_frame()
    project.add_node_load(3, NodeLoad(mz=5e3))
    renderer, scene = draw(plotter, project)
    heads = [actor.GetMapper().GetInput().GetNumberOfPoints()
             for actor in renderer.actors("loads") if actor.GetMapper().IsA("vtkGlyph3DMapper")]
    assert sorted(heads) == sorted(len(arrows.tails) * arrows.heads for arrows in scene.loads)
    assert sorted(arrows.heads for arrows in scene.loads) == [1, 1, 2]


def test_each_kind_of_support_is_drawn_round_its_node(plotter):
    """Each kind as a set of glyphs of its own shape: Fixed a cube centred on its node."""
    project = templates.blank()
    project.add_nodes((i, (3.0 * i, 0.0, 0.0)) for i in range(1, 5))
    project.add_members((i, MemberDef(i, i + 1, "Rect 100x200", "Steel")) for i in range(1, 4))
    for nid, dofs in ((1, FIXED), (2, ("ux", "uy", "uz")), (3, ("uz",)), (4, ("ux", "rx"))):
        project.add_support(nid, dofs)
    renderer, scene = draw(plotter, project, "Front")
    assert list(scene.supports) == ["Fixed", "Pinned", "Roller", "Custom"]
    shapes = [actor.GetMapper().GetInput() for actor in renderer.actors("supports")]
    assert len({shape.GetNumberOfPoints() for shape in shapes}) == 4
    middle = np.reshape(shapes[0].GetBounds(), (3, 2)).mean(axis=1) + renderer.origin
    assert np.allclose(middle, project.nodes[1], atol=1e-6)


def test_a_selection_is_drawn_over_the_model_on_its_points(plotter):
    renderer, scene = draw(plotter, templates.portal_frame())
    before = pixels_of(palette.INK, picture(plotter))
    renderer.highlight("member", 2)
    [overlay] = renderer.actors("selection")
    # The members' own points, so a selection follows them, as a playing mode will move them.
    assert overlay.GetMapper().GetInput().GetPoints() is (
        renderer.actors("members")[0].GetMapper().GetInput().GetPoints())
    member = pixels_of(palette.INK, picture(plotter)) - before
    assert member > 500
    renderer.highlight("members", (1, 3))
    assert pixels_of(palette.INK, picture(plotter)) - before > member  # two columns: longer
    renderer.highlight("node", 2)
    assert 0 < pixels_of(palette.INK, picture(plotter)) - before < member
    # Ids the scene doesn't have, as a table may name before the view is drawn again.
    renderer.highlight("member", 99)
    assert renderer.selection == ("member", 99) and not renderer.actors("selection")
    renderer.highlight(None, None)
    assert renderer.selection is None and pixels_of(palette.INK, picture(plotter)) == before


def test_another_project_drops_the_selection_and_the_same_one_keeps_it(plotter):
    renderer, scene = draw(plotter, templates.portal_frame())
    renderer.highlight("member", 2)
    renderer.show_model(scene)
    assert renderer.selection == ("member", 2) and renderer.actors("selection")
    renderer.show_model(viz.model_scene(templates.space_frame()))  # it has a member 2 too
    assert renderer.selection is None and not renderer.actors("selection")


def test_an_empty_project_draws_nothing_and_picks_nothing(plotter):
    renderer, _ = draw(plotter, templates.blank(), "3D")
    drawn = picture(plotter)
    assert not any(renderer.actors(layer) for layer in ("members", "nodes", "labels"))
    assert pixels_of(palette.MEMBER, drawn) == 0
    assert renderer.pick(SIZE[0] / 2, SIZE[1] / 2) is None


def test_labels_show_on_a_small_model_and_can_be_taken_away(plotter):
    renderer, _ = draw(plotter, templates.portal_frame())
    assert renderer.labels and len(renderer.actors("labels")) == 3  # nodes, members, loads
    renderer.show_labels(False)
    assert not renderer.labels and not renderer.actors("labels")
    project = templates.blank()
    project.add_nodes((i, (float(i), 0.0, 0.0)) for i in range(1, 80))
    renderer.show_model(viz.model_scene(project))  # 79 nodes and no members: labelled
    assert renderer.labels
    project.add_nodes((i, (float(i), 0.0, 0.0)) for i in range(80, 152))
    renderer.show_model(viz.model_scene(project))  # 151 labels in all: too many
    assert not renderer.labels and not renderer.actors("labels")


@pytest.mark.parametrize("name", list(viz.VIEWS))
def test_views_are_parallel_with_z_up_and_fit_the_model(plotter, name):
    renderer, scene = draw(plotter, templates.space_frame(), name)
    camera = plotter.renderer.GetActiveCamera()
    assert camera.GetParallelProjection()
    up = (0, 1, 0) if name == "Top" else (0, 0, 1)
    assert np.allclose(camera.GetViewUp(), up, atol=1e-9)
    xy = np.array(list(on_screen(renderer, scene).values()))
    assert (xy > 0).all() and (xy < SIZE).all()


def test_a_view_nobody_moved_stays_fitted_as_the_window_changes_size(plotter):
    renderer, scene = draw(plotter, templates.portal_frame())
    plotter.window_size = (200, 500)  # narrower than the frame was drawn
    picture(plotter)
    xy = np.array(list(on_screen(renderer, scene).values()))
    assert (xy > 0).all() and (xy < (200, 500)).all()
    camera = plotter.renderer.GetActiveCamera()
    camera.SetParallelScale(2 * camera.GetParallelScale())  # zoomed out by hand
    renderer.camera_moved()
    plotter.window_size = SIZE
    picture(plotter)
    assert camera.GetParallelScale() == pytest.approx(2 * fitted_scale(renderer, (200, 500)))


def fitted_scale(renderer, size):
    """The parallel scale of the portal frame's Front view, fitted to a window of ``size``."""
    width, height = size
    return viz.fit_view(renderer._extent(), *viz.VIEWS["Front"], width / height,
                        pad=0.08 * renderer.scene.size).parallel_scale


def picks(renderer):
    """What a click picks at every 8th pixel across the window and up it."""
    return [renderer.pick(x, y) for x in range(0, SIZE[0], 8) for y in range(0, SIZE[1], 8)]


def test_a_model_far_from_the_origin_is_drawn_and_picked_as_one_near_it(plotter):
    """VTK draws in float32, which a frame 500 km out, as in a surveyor's coordinates,
    would be pixels off in: drawn from the origin, about 900 to 3,300 pixels of it moved,
    and picks landed 0.6 px off. Drawn from a point in its middle, it is drawn the same as
    at the origin, and picked where it is drawn."""
    renderer, _ = draw(plotter, templates.portal_frame())
    near, near_picks = picture(plotter), picks(renderer)
    far = viz.model_scene(moved(templates.portal_frame(), (512345.67, 387654.32, 0.0)))
    renderer.show_model(far)
    renderer.set_view("Front")
    assert (np.abs(picture(plotter).astype(int) - near.astype(int)).sum(axis=-1) > 30).sum() == 0
    # Where picking puts the nodes, from the float32 points VTK draws, against where they
    # are, worked out in float64.
    picked_at = renderer._screen().xy[:len(far.node_ids)]
    exact, _ = renderer.to_display(far.nodes)
    assert np.abs(picked_at - exact).max() < 0.01
    assert picks(renderer) == near_picks
    assert np.allclose(renderer.origin, np.add((3.0, 0.0, 2.0), (512345.67, 387654.32, 0.0)))


def test_line_widths_and_point_sizes_follow_the_screens_pixel_ratio(plotter):
    renderer = SceneRenderer(plotter, pixel_ratio=1.5)
    renderer.show_model(viz.model_scene(templates.portal_frame()))
    assert renderer.actors("members")[0].prop.line_width == 3.0
    assert renderer.actors("nodes")[0].prop.point_size == 10.5

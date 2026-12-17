"""The 3D view's drawing (flexus.gui.qt.render3d) on an off-screen PyVista plotter, with no
Qt involved: what is drawn and in which colours, what a click picks, the selection, the
views, and a model far from the origin."""

import math

import numpy as np
import pytest
import pyvista as pv

from flexus.app import templates, viz
from flexus.core.dofs import DOF_NAMES as FIXED
from flexus.core.model.project import MemberDef, NodeLoad
from flexus.gui import palette
from flexus.gui.qt.render3d import HEAD_SIZE, PAD, SUPPORT_SIZE, SceneRenderer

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


def looking_from(camera):
    """The way to the eye from what the camera looks at, as a unit vector."""
    eye = np.subtract(camera.GetPosition(), camera.GetFocalPoint())
    return eye / np.linalg.norm(eye)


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


def test_a_line_loads_arrows_are_joined_along_their_tails_and_have_heads_of_one_size(plotter):
    renderer, scene = draw(plotter, templates.portal_frame())
    [k] = [k for k, arrows in enumerate(scene.loads) if arrows.lines is not None]
    arrows = scene.loads[k]
    shafts, heads = renderer.actors("loads")[2 * k:2 * k + 2]  # each kind's shafts, then heads
    # A shaft for each arrow, and the lines along their tails.
    assert shafts.GetMapper().GetInput().GetNumberOfCells() == (len(arrows.tails)
                                                                 + len(arrows.lines))
    # Each head a copy of one cone a metre long, scaled to HEAD_SIZE of the model's size,
    # which VTK ignores with scaling off. (VTK's bounds of the copies are a sphere's.)
    mapper = heads.GetMapper()
    assert mapper.GetScaling() and mapper.GetScaleFactor() == pytest.approx(
        HEAD_SIZE * scene.size)


def test_load_heads_are_drawn_in_the_loads_colour(plotter):
    """VTK would colour the copies of the cone by their directions, red to blue, unless told
    not to."""
    renderer, _ = draw(plotter, templates.portal_frame())
    with_heads = pixels_of(palette.LOAD, picture(plotter))
    for actor in renderer.actors("loads"):
        actor.SetVisibility(not actor.GetMapper().IsA("vtkGlyph3DMapper"))
    assert with_heads - pixels_of(palette.LOAD, picture(plotter)) > 300


def test_each_kind_of_support_is_drawn_round_its_node(plotter):
    """Each kind as a set of glyphs of its own shape: Fixed a cube centred on its node, 0.8
    of a glyph across, and a glyph SUPPORT_SIZE of the model's size."""
    project = templates.blank()
    project.add_nodes((i, (3.0 * i, 0.0, 0.0)) for i in range(1, 5))
    project.add_members((i, MemberDef(i, i + 1, "Rect 100x200", "Steel")) for i in range(1, 4))
    for nid, dofs in ((1, FIXED), (2, ("ux", "uy", "uz")), (3, ("uz",)), (4, ("ux", "rx"))):
        project.add_support(nid, dofs)
    renderer, scene = draw(plotter, project, "Front")
    assert list(scene.supports) == ["Fixed", "Pinned", "Roller", "Custom"]
    shapes = [actor.GetMapper().GetInput() for actor in renderer.actors("supports")]
    assert len({shape.GetNumberOfPoints() for shape in shapes}) == 4
    cube = np.reshape(shapes[0].GetBounds(), (3, 2))
    assert np.allclose(cube.mean(axis=1) + renderer.origin, project.nodes[1], atol=1e-6)
    assert np.allclose(cube[:, 1] - cube[:, 0], 0.8 * SUPPORT_SIZE * scene.size)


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


def test_a_selection_shows_over_a_member_in_front_of_it(plotter):
    """From the front, member 1 hides member 2, which is behind it. Selected, member 2 is
    marked all along over member 1, which no longer shows."""
    project = templates.blank()
    project.add_nodes([(1, (0.0, 0.0, 0.0)), (2, (4.0, 0.0, 0.0)), (3, (0.0, 3.0, 0.0)),
                       (4, (4.0, 3.0, 0.0))])
    project.add_members([(1, MemberDef(1, 2, "Rect 100x200", "Steel")),
                         (2, MemberDef(3, 4, "Rect 100x200", "Steel"))])
    renderer, _ = draw(plotter, project, "Front")
    in_front = pixels_of(palette.MEMBER, picture(plotter))
    assert in_front > 300
    renderer.highlight("member", 2)
    assert pixels_of(palette.MEMBER, picture(plotter)) < in_front / 10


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
    project.add_nodes((i, (float(i), 0.0, 0.0)) for i in range(1, 151))
    renderer.show_model(viz.model_scene(project))  # 150 nodes and no members: labelled
    assert renderer.labels
    project.add_nodes([(151, (151.0, 0.0, 0.0))])
    renderer.show_model(viz.model_scene(project))  # 151 labels in all: too many
    assert not renderer.labels and not renderer.actors("labels")


def test_labels_show_over_the_selection(plotter):
    """The number of what is selected shows over the line that marks it, as in the Tk app:
    the labels are drawn on a layer over the selection's, as that is over the model's."""
    renderer, _ = draw(plotter, templates.portal_frame())
    renderer.highlight("member", 2)
    [selection] = renderer.actors("selection")
    layers = {"model": plotter.renderer, "selection": renderer.overlay,
              "labels": renderer.label_renderer}
    assert layers["model"].GetLayer() < layers["selection"].GetLayer() < layers[
        "labels"].GetLayer()
    assert layers["selection"].HasViewProp(selection)
    assert all(layers["labels"].HasViewProp(label) for label in renderer.actors("labels"))


@pytest.mark.parametrize("name", list(viz.VIEWS))
def test_views_are_parallel_with_z_up_and_fit_the_model_and_its_loads(plotter, name):
    renderer, scene = draw(plotter, templates.space_frame(), name)
    camera = plotter.renderer.GetActiveCamera()
    assert camera.GetParallelProjection()
    up = (0, 1, 0) if name == "Top" else (0, 0, 1)
    assert np.allclose(camera.GetViewUp(), up, atol=1e-9)
    arrows = [np.concatenate([a.tails, a.tails + a.vectors]) for a in scene.loads]
    xy, _ = renderer.to_display(np.concatenate([scene.nodes, *arrows]))
    assert (xy > 0).all() and (xy < SIZE).all()


def test_fit_keeps_the_way_the_view_looks_and_fits_the_model_again(plotter):
    renderer, scene = draw(plotter, templates.space_frame(), "3D")
    camera = plotter.renderer.GetActiveCamera()
    camera.Azimuth(30)  # turned and zoomed out by hand
    camera.Elevation(15)
    camera.OrthogonalizeViewUp()
    camera.SetParallelScale(4 * camera.GetParallelScale())
    renderer.camera_moved()
    eye = looking_from(camera)
    renderer.fit()
    assert np.allclose(looking_from(camera), eye, atol=1e-9)
    assert np.allclose(camera.GetViewUp(), (0, 0, 1), atol=1e-9)
    elevation, azimuth = math.degrees(math.asin(eye[2])), math.degrees(math.atan2(eye[1], eye[0]))
    fitted = viz.fit_view(renderer._extent(), elevation, azimuth, SIZE[0] / SIZE[1],
                          pad=PAD * scene.size)
    assert camera.GetParallelScale() == pytest.approx(fitted.parallel_scale)
    # Looking down Z, the screen's up stays as it was, as in the Top view.
    renderer.set_view("Top")
    top = camera.GetParallelScale()
    camera.SetParallelScale(3 * top)
    renderer.camera_moved()
    renderer.fit()
    assert np.allclose(camera.GetViewUp(), (0, 1, 0), atol=1e-9)
    assert camera.GetParallelScale() == pytest.approx(top)


def test_a_view_nobody_moved_fits_a_changed_model_and_one_moved_by_hand_stays(plotter):
    project = templates.portal_frame()
    renderer, _ = draw(plotter, project)
    camera = plotter.renderer.GetActiveCamera()
    fitted = camera.GetParallelScale()
    project.update_node(3, 3, (12.0, 0.0, 4.0))  # twice as wide
    project.update_node(4, 4, (12.0, 0.0, 0.0))
    renderer.show_model(viz.model_scene(project))
    wider = camera.GetParallelScale()
    assert wider > 1.5 * fitted
    camera.SetParallelScale(3 * wider)  # zoomed out by hand
    renderer.camera_moved()
    renderer.show_model(viz.model_scene(templates.portal_frame()))
    assert camera.GetParallelScale() == 3 * wider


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


def test_fxaa_is_turned_on_in_vtk_without_pyvista_making_a_render_window(plotter,
                                                                        monkeypatch):
    """The view smooths its lines with FXAA, and no multisampling, turned on in VTK
    itself. pyvista's enable_anti_aliasing("fxaa") would first make a render window of
    VTK's own to ask whether VTK draws with EGL, which left Qt's compositor without the
    OpenGL context it believed was current (see gl.forget_current_context)."""
    import pyvista.plotting.renderer as renderers

    monkeypatch.setattr(renderers, "uses_egl",
                        lambda: pytest.fail("pyvista made a render window to ask about EGL"))
    plotter.render_window.SetMultiSamples(4)
    SceneRenderer(plotter)
    assert plotter.renderer.GetUseFXAA()
    assert plotter.render_window.GetMultiSamples() == 0


def test_setting_up_the_drawing_leaves_vtks_context_current(plotter):
    """Setting up the view's drawing makes no other OpenGL context current, and leaves
    current the one that was: pyvista's enable_anti_aliasing("fxaa") made a render window
    behind it, to ask whether VTK draws with EGL, and so left Qt believing its context was
    current when none was (see gl.forget_current_context). Unlike the child test in
    test_platform.py, this one runs wherever the tests do, CI's Windows runners included."""
    plotter.render_window.Render()
    assert plotter.render_window.IsCurrent()
    SceneRenderer(plotter)
    assert plotter.render_window.IsCurrent()


def test_line_widths_and_point_sizes_follow_the_screens_pixel_ratio(plotter):
    renderer = SceneRenderer(plotter, pixel_ratio=1.5)
    renderer.show_model(viz.model_scene(templates.portal_frame()))
    assert renderer.actors("members")[0].prop.line_width == 3.0
    assert renderer.actors("nodes")[0].prop.point_size == 10.5

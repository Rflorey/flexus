"""The 3D view's drawing (flexus.gui.qt.render3d) on an off-screen PyVista plotter, with no
Qt involved: what is drawn and in which colours, a look's too, what a click picks, the
selection, the views, and a model far from the origin; then the results: a shape over its
original position, stress, the title and colour bar, a new exaggeration written in place,
and a picture drawn again as the view draws it."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest
import pyvista as pv
from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor

from flexus.app import reports, templates, views, viz
from flexus.core.dofs import DOF_NAMES as FIXED
from flexus.core.model.project import LoadCase, MemberDef, NodeLoad, StudyLoads
from flexus.gui import palette
from flexus.gui.qt.render3d import (BAR_ROOM, DEFAULT_COLORS, HEAD_SIZE, LAYERS,
                                    ORIGINAL_WIDTH, PAD, PICTURE_SAMPLES, SHAPE_WIDTH,
                                    STRESS_WIDTH, SUPPORT_SIZE, SceneRenderer, lookup_table,
                                    scale_table)
from flexus.io import native_json

from .pictures import colour_mask, pixels_of, share_near, view_colours

V1 = Path(__file__).parents[1] / "data" / "projects" / "v1"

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


def test_other_loads_are_drawn_on_the_same_model_from_where_the_view_looks(plotter):
    """From one load case to the next, only the arrows and their labels change: the camera stays,
    even as a fit left it, and so does the selection."""
    project = templates.portal_frame()
    project.add_load_case(LoadCase("Wind", "wind", node_loads={4: NodeLoad(fx=8e3)}))
    renderer, scene = draw(plotter, project)
    renderer.highlight("member", 2)
    kept = {layer: renderer.actors(layer) for layer in ("members", "nodes", "supports")}
    labels = [text for arrows in scene.loads for _, text in arrows.labels]
    assert "8 kN" in labels and len(labels) == 3
    camera = plotter.renderer.GetActiveCamera()
    held = camera.GetPosition(), camera.GetParallelScale()
    wind = viz.with_loads(scene, project, StudyLoads("case", 2))
    renderer.show_loads(wind)
    assert renderer.scene is wind and renderer.selection == ("member", 2)
    assert {layer: renderer.actors(layer) for layer in kept} == kept
    shafts, heads = renderer.actors("loads")
    assert shafts.mapper.dataset.n_cells == 1  # one force, of the three loads there were
    assert (camera.GetPosition(), camera.GetParallelScale()) == held
    said = renderer.actors("labels")[-1]  # the loads' labels
    assert renderer.labels and said is not None
    renderer.set_display(hidden=("loads",))  # Show or hide items ▸ Loads still hides them
    renderer.show_loads(viz.with_loads(scene, project, StudyLoads()))
    assert not any(actor.GetVisibility() for actor in renderer.actors("loads"))


def test_arrows_that_run_out_of_a_fitted_view_have_it_fitted_again(plotter):
    """A view nobody moved shows the whole of the loads it is given; one moved by hand stays."""
    project = templates.portal_frame()
    project.member_loads = {}
    project.node_loads = {2: NodeLoad(fx=5e3)}
    project.add_load_case(LoadCase("Lift", node_loads={2: NodeLoad(fz=-9e3)}))
    renderer = SceneRenderer(plotter)
    first = viz.model_scene(project, StudyLoads("case", 1))
    renderer.show_model(first)
    renderer.set_view("Front")

    def in_sight(scene):
        xy = np.concatenate([renderer.to_display(end)[0] for a in scene.loads
                             for end in (a.tails, a.tails + a.vectors)])
        return bool((xy >= 0).all() and (xy <= SIZE).all())

    assert in_sight(first)
    second = viz.with_loads(first, project, StudyLoads("case", 2))
    assert not in_sight(second)
    renderer.show_loads(second)
    assert in_sight(second)
    renderer.show_model(first)
    renderer.camera_moved()
    renderer.show_loads(second)
    assert not in_sight(second)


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
    _outline, overlay = renderer.actors("selection")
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
    _outline, selection = renderer.actors("selection")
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


def under_cards(renderer, cards, ratio=1.0):
    """Which of the scene's nodes, supports' feet and arrows' ends the cards hide, and whether
    all of them are in sight. ``cards`` are in pixels at a device pixel ratio of 1 from the
    window's top left."""
    scene, size = renderer.scene, renderer.plotter.window_size
    points = [scene.nodes, *(scene.nodes[at] - (0.0, 0.0, SUPPORT_SIZE * scene.size)
                             for at in scene.supports.values()),
              *(end for a in scene.loads for end in (a.tails, a.tails + a.vectors))]
    xy, _ = renderer.to_display(np.concatenate(points))
    x, y = xy[:, 0] / ratio, (size[1] - xy[:, 1]) / ratio
    hidden = np.any([(x > left) & (x < right) & (y > top) & (y < foot)
                     for left, top, right, foot in cards], axis=0)
    in_sight = (xy >= 0).all() and (xy <= size).all()
    return int(hidden.sum()), bool(in_sight)


@pytest.mark.parametrize("ratio", [1.0, 1.5])
def test_a_fitted_view_keeps_the_model_clear_of_the_cards_over_it(plotter, ratio):
    """From wherever it looks, and at each size of the window: a card at the top left and one
    at the foot, as the window's are."""
    renderer = SceneRenderer(plotter, pixel_ratio=ratio)
    size = [SIZE]

    def cards():
        width, height = (pixels / ratio for pixels in size[0])
        return [(12, 12, 0.45 * width, 0.3 * height),
                (0.3 * width, height - 50, 0.7 * width, height - 12)]

    renderer.show_model(viz.model_scene(templates.footbridge()))
    renderer.set_view("3D")
    assert under_cards(renderer, cards(), ratio)[0] > 0
    renderer.cards = cards
    for name in viz.VIEWS:
        renderer.set_view(name)
        assert under_cards(renderer, cards(), ratio) == (0, True), name
    renderer.set_view("3D")
    for wide in ((500, 500), (1000, 600), SIZE):
        size[0] = wide  # before the plotter's, which may draw at once
        plotter.window_size = wide
        picture(plotter)
        assert under_cards(renderer, cards(), ratio) == (0, True), wide
    renderer.camera_moved()  # turned by hand, a view stays where it was put
    camera = plotter.renderer.GetActiveCamera()
    held = camera.GetFocalPoint(), camera.GetParallelScale()
    renderer.cards = lambda: [(0, 0, 0.8 * SIZE[0], 0.8 * SIZE[1])]
    renderer.show_model(viz.model_scene(templates.footbridge()))
    assert (camera.GetFocalPoint(), camera.GetParallelScale()) == held


def test_arrows_that_run_under_a_card_have_a_fitted_view_fitted_again(plotter):
    """And no others: from one load case to the next the view holds still. One turned by hand
    does whatever its arrows do."""
    project = templates.portal_frame()
    project.member_loads, project.node_loads = {}, {2: NodeLoad(fx=5e3)}
    project.add_load_case(LoadCase("Weight", node_loads={3: NodeLoad(fz=-8e3)}))
    project.add_load_case(LoadCase("Push", node_loads={2: NodeLoad(fx=-8e3)}))
    first, weight, push = (viz.model_scene(project, StudyLoads("case", lid)) for lid in (1, 2, 3))
    renderer = SceneRenderer(plotter)
    renderer.show_model(first)
    renderer.set_view("Front")
    camera = plotter.renderer.GetActiveCamera()

    def looks():
        return (*camera.GetFocalPoint(), camera.GetParallelScale())

    held = looks()
    xy, _ = renderer.to_display(first.nodes[2:3])  # node 3, at the top right
    x, y = xy[0, 0], SIZE[1] - xy[0, 1]
    card = (x - 60, y - 80, x + 60, y - 14)  # over it, where a weight's arrow starts
    renderer.cards = lambda: [card]
    renderer.show_loads(push)
    assert looks() == held and under_cards(renderer, [card]) == (0, True)
    renderer.show_loads(weight)
    assert looks() != held and under_cards(renderer, [card]) == (0, True)
    renderer.set_view("Front")
    renderer.camera_moved()
    held = looks()
    renderer.cards = lambda: [(0, 0, *SIZE)]
    renderer.show_loads(first)
    assert looks() == held


def test_another_result_of_the_same_model_leaves_a_fitted_view_as_it_is(plotter, portal):
    """As from one combination of an envelope to the next, whose shapes are near alike: the view
    holds still while it shows all of each well."""
    renderer = SceneRenderer(plotter)
    camera = plotter.renderer.GetActiveCamera()

    def looks():
        return (*camera.GetPosition(), *camera.GetFocalPoint(), camera.GetParallelScale())

    shape = portal.sequence(views.DEFLECTED)
    other = dataclasses.replace(shape, displacement=0.9 * shape.displacement)
    renderer.show_result(portal.scene, shape, 100.0)
    renderer.set_view("Front")
    held = looks()
    renderer.show_result(portal.scene, other, 100.0)
    assert looks() == held
    renderer.show_result(portal.scene, other, 1500.0)  # it runs out of the view
    assert looks() != held
    xy, _ = renderer.to_display(drawn_points(renderer))
    assert (xy > 0).all() and (xy < SIZE).all()
    renderer.show_result(portal.scene, shape, 100.0)  # and here it would be drawn small
    assert np.allclose(looks(), held)
    renderer.show_result(portal.scene, other, 100.0)
    renderer.set_view("Front")  # asked for, it is fitted to what it shows now
    fitted = looks()
    assert fitted != held
    # What is another way to show the model is fitted afresh: here there is no colour bar.
    renderer.show_model(portal.scene)
    assert looks() != fitted
    # So is another project.
    wider = moved(templates.portal_frame(), (0.0, 0.0, 0.0))
    wider.update_node(3, 3, (6.4, 0.0, 4.0))
    held = looks()
    renderer.show_model(viz.model_scene(wider))
    assert looks() != held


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
    test_platform.py, this one runs wherever the tests do, CI's Windows runners included.
    The view's own smoothing only: a picture's, MSAA, is set on a new window before it
    draws, never on one that has drawn, as this would have to."""
    plotter.render_window.Render()
    assert plotter.render_window.IsCurrent()
    SceneRenderer(plotter)
    assert plotter.render_window.IsCurrent()


def test_line_widths_and_point_sizes_follow_the_screens_pixel_ratio(plotter):
    renderer = SceneRenderer(plotter, pixel_ratio=1.5)
    renderer.show_model(viz.model_scene(templates.portal_frame()))
    assert renderer.actors("members")[0].prop.line_width == 3.0
    assert renderer.actors("nodes")[0].prop.point_size == 10.5


def test_a_looks_colours_change_the_background_and_the_axes_letters_at_once(plotter):
    """Graphite's: the background shades from its colour at the bottom to another at the
    top, and the X, Y and Z by the axes are in its ink, which a dark background needs, as
    soon as the view draws again. Drafting has no shade, so its background is one colour.
    The model takes the new colours when it is drawn again, which the view does too."""
    renderer, _ = draw(plotter, templates.portal_frame())
    graphite = view_colours("graphite")
    renderer.set_colors(**graphite)
    shown = picture(plotter)
    height, width, _ = shown.shape
    axes = shown[-int(0.18 * height):, :int(0.12 * width)]  # the axes' corner
    assert colour_mask(graphite["top"], shown[:1], tolerance=6).all()
    assert colour_mask(graphite["background"], shown[-1:, int(0.12 * width):], tolerance=6).all()
    assert pixels_of(graphite["ink"], axes, tolerance=40) > 10  # the letters
    drafting = view_colours("drafting")
    renderer.set_colors(**drafting)
    shown = picture(plotter)
    assert drafting["top"] is None
    assert colour_mask(drafting["background"], shown[:1], tolerance=6).all()
    assert colour_mask(drafting["background"], shown[-1:, int(0.12 * width):],
                       tolerance=6).all()
    with pytest.raises(ValueError, match=r"no colours called \['paper'\]"):
        renderer.set_colors(paper="#FFFFFF")


# ---- results ------------------------------------------------------------------------------

class Solved:
    """A project solved, with what the view draws of it: its scene, results and the lines
    they are drawn on."""

    def __init__(self, project):
        self.project = project
        self.scene = viz.model_scene(project)
        self.results = reports.analyze(project)
        self.geometry = viz.result_geometry(self.results.mesh, planar=project.settings.planar)

    def sequence(self, view, mode=0):
        return views.sequence(self.results, self.geometry, view, mode)


@pytest.fixture(scope="module")
def portal():
    return Solved(templates.portal_frame())


def drawn_points(renderer, layer="result"):
    """Where the points of the lines of ``layer`` are drawn, in the project's coordinates."""
    [actor] = renderer.actors(layer)
    return np.asarray(actor.GetMapper().GetInput().points, dtype=float) + renderer.origin


def the_drawing(drawn_picture):
    """The part of a picture left of the colour bar, which shows every colour of the ramp."""
    return drawn_picture[:, :int((1 - BAR_ROOM) * drawn_picture.shape[1])]


def test_a_shape_is_drawn_moved_and_coloured_over_its_original_position_in_grey(plotter,
                                                                               portal):
    renderer, _ = draw(plotter, portal.project)
    shape = portal.sequence(views.DEFLECTED)
    renderer.show_result(portal.scene, shape, 50.0)
    renderer.set_view("Front")
    lines = portal.geometry.lines
    assert np.allclose(drawn_points(renderer), lines.points + 50.0 * shape.displacement,
                       atol=1e-5)
    assert np.allclose(drawn_points(renderer, "original"), lines.points, atol=1e-5)
    [original], [result] = renderer.actors("original"), renderer.actors("result")
    assert original.prop.line_width == ORIGINAL_WIDTH and original.prop.color == palette.AXIS
    assert result.prop.line_width == pytest.approx(SHAPE_WIDTH)
    # The model's members, nodes, loads and labels give way to the result; supports stay.
    assert not any(renderer.actors(layer) for layer in ("members", "nodes", "loads", "labels"))
    assert renderer.actors("supports") and renderer.sequence is shape
    shown = the_drawing(picture(plotter))
    # Where the members stood, under the title, whose letters are grey at their edges too.
    under_title = shown[int(renderer._title_room(SIZE[1]) * SIZE[1]):]
    assert pixels_of(palette.AXIS, under_title) > 300
    # Light where the frame hardly moves, at its feet, and dark where it moves most.
    assert pixels_of(palette.RAMP[0], shown, tolerance=30) > 30
    assert pixels_of(palette.RAMP[-1], shown, tolerance=30) > 30
    assert pixels_of(palette.MEMBER, picture(plotter), tolerance=10) < 400  # no model lines


def test_the_colours_are_the_tk_apps_ramp_over_the_results_range_and_grey_for_none(portal):
    lut = lookup_table(0.0, 8.0)
    assert lut.scalar_range == (0.0, 8.0) and lut.GetNumberOfColors() == 256
    assert np.allclose(lut.GetTableValue(0)[:3], [int(palette.RAMP[0][i:i + 2], 16) / 255
                                                  for i in (1, 3, 5)], atol=0.003)
    assert np.allclose(lut.GetTableValue(255)[:3], [int(palette.RAMP[-1][i:i + 2], 16) / 255
                                                    for i in (1, 3, 5)], atol=0.003)
    assert np.allclose(lut.GetNanColor()[:3], [int(palette.AXIS[i:i + 2], 16) / 255
                                               for i in (1, 3, 5)], atol=0.003)


def test_a_colour_scale_is_its_part_of_a_matplotlib_map():
    """§6.3, R3.6d: 256 colours from ``low`` to ``high`` of the map, as the design's renders
    sample it: Viridis whole, from its purple to its yellow; Plasma from 0.12; Rainbow, jet
    from pure blue to red (D6). With none, a result is drawn in the Tk app's ramp."""
    import matplotlib

    viridis = scale_table(("viridis", 0.0, 1.0))
    assert viridis.shape == (256, 3)
    assert np.allclose(viridis[0], [0x44 / 255, 0x01 / 255, 0x54 / 255], atol=1 / 255)
    assert np.allclose(viridis[-1], [0xFD / 255, 0xE7 / 255, 0x25 / 255], atol=1 / 255)
    plasma = scale_table(("plasma", 0.12, 1.0))
    assert np.allclose(plasma[0], matplotlib.colormaps["plasma"](0.12)[:3])
    assert np.allclose(plasma[128], matplotlib.colormaps["plasma"](0.12 + 0.88 * 128 / 255)[:3])
    blue, red = scale_table(("jet", 0.11, 0.89))[[0, -1]]
    assert blue[2] > 0.9 and max(blue[:2]) < 0.1 and red[0] > 0.9 and max(red[1:]) < 0.1
    assert DEFAULT_COLORS["scale"] is None
    lut = lookup_table(-2.0, 5.0, ("turbo", 0.08, 0.95))
    assert lut.scalar_range == (-2.0, 5.0) and lut.GetNumberOfColors() == 256
    turbo = matplotlib.colormaps["turbo"]
    assert np.allclose(lut.GetTableValue(0)[:3], turbo(0.08)[:3], atol=0.003)
    assert np.allclose(lut.GetTableValue(255)[:3], turbo(0.95)[:3], atol=0.003)
    assert np.allclose(lut.GetNanColor()[:3], [int(palette.AXIS[i:i + 2], 16) / 255
                                               for i in (1, 3, 5)], atol=0.003)


def test_a_scale_table_is_kept_as_it_was_made():
    """scale_table keeps each table it makes and hands every caller the same one, so none
    may write to it: a change would recolour every later result (review)."""
    table = scale_table(("viridis", 0.0, 1.0))
    with pytest.raises(ValueError, match="read-only"):
        table[0, 0] = 0.5
    assert scale_table(("viridis", 0.0, 1.0)) is table


def test_with_a_matplotlib_that_wont_load_a_scale_is_drawn_as_the_ramp(broken_matplotlib,
                                                                        caplog):
    """Where matplotlib is installed but won't load, a colour scale's results are drawn in
    the Tk app's ramp, which needs none of it, and the log says why once, not at each
    drawing (review: no result could be drawn)."""
    import logging

    from flexus.gui.qt import render3d

    scale_table.cache_clear()  # the scales an earlier test loaded
    render3d._ramp_instead.cache_clear()
    with caplog.at_level(logging.WARNING, logger="flexus.gui"):
        tables = [lookup_table(-2.0, 5.0, ("plasma", 0.12, 1.0)) for _ in range(2)]
    ramp = lookup_table(-2.0, 5.0)
    for lut in tables:
        assert np.array_equal(lut.values, ramp.values) and lut.scalar_range == (-2.0, 5.0)
    said = [record.getMessage() for record in caplog.records if "ramp" in record.getMessage()]
    assert len(said) == 1 and "_c_internal_utils" in said[0], said


def scale_ends(actor):
    """The first and last colours a result's actor or colour bar maps its values to."""
    table = (actor.GetLookupTable() if actor.IsA("vtkScalarBarActor")
             else actor.GetMapper().GetLookupTable())
    return np.array([table.GetTableValue(0)[:3], table.GetTableValue(255)[:3]])


def test_a_result_is_drawn_in_the_colour_scale_given(plotter, portal):
    """R3.6b: set_colors(scale=...) colours the next result's lines by it, and its colour
    bar; the picture shows it."""
    import matplotlib

    renderer, _ = draw(plotter, portal.project)
    renderer.set_colors(scale=("turbo", 0.08, 0.95))
    renderer.show_result(portal.scene, portal.sequence(views.DEFLECTED), 50.0)
    renderer.set_view("Front")
    turbo = matplotlib.colormaps["turbo"]
    wanted = np.array([turbo(0.08)[:3], turbo(0.95)[:3]])
    [result] = renderer.actors("result")
    [bar] = [actor for actor in renderer.actors("legend") if actor.IsA("vtkScalarBarActor")]
    for actor in (result, bar):
        assert np.allclose(scale_ends(actor), wanted, atol=0.003)
    top = "#" + "".join(f"{round(255 * c):02x}" for c in turbo(0.95)[:3])
    assert pixels_of(top, the_drawing(picture(plotter)), tolerance=30) > 30
    assert pixels_of(palette.RAMP[-1], the_drawing(picture(plotter)), tolerance=30) == 0
    with pytest.raises(ValueError, match=r"no colours called \['colour_scale'\]"):
        renderer.set_colors(colour_scale=("turbo", 0.08, 0.95))


def test_a_picture_is_drawn_in_the_views_colour_scale(plotter, portal):
    """R3.6b, R3.7c: Save image draws a result in the scale the view draws it in."""
    renderer = SceneRenderer(plotter)
    renderer.set_colors(scale=("plasma", 0.12, 1.0), background="#FFFFFF", top=None)
    renderer.show_result(portal.scene, portal.sequence(views.DEFLECTED), 50.0)
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter, smoothing="msaa")
        copy.draw_as(renderer)
        [result] = copy.actors("result")
        assert copy.colors["scale"] == ("plasma", 0.12, 1.0)
        assert np.allclose(scale_ends(result), scale_table(("plasma", 0.12, 1.0))[[0, -1]],
                           atol=0.003)
        assert colour_mask("#FFFFFF", picture(copy_plotter)[:1], tolerance=6).all()
    finally:
        copy_plotter.close()


def test_point_values_are_blended_along_the_lines_by_the_ramp(plotter, portal):
    renderer = SceneRenderer(plotter)
    shape = portal.sequence(views.DEFLECTED)
    renderer.show_result(portal.scene, shape, 10.0)
    [result] = renderer.actors("result")
    mapper, poly = result.GetMapper(), result.GetMapper().GetInput()
    assert np.array_equal(poly.point_data["value"], shape.point_values)
    assert mapper.GetScalarModeAsString() == "UsePointFieldData"
    assert mapper.GetInterpolateScalarsBeforeMapping()
    assert mapper.GetScalarRange() == shape.value_range


def test_stress_colours_each_piece_and_draws_members_without_any_in_grey(plotter):
    """The members of releases_and_moments.json whose section has no cy and cz have no
    stress, and are grey, as the title says."""
    solved = Solved(native_json.load(V1 / "releases_and_moments.json"))
    renderer = SceneRenderer(plotter)
    stress = solved.sequence(views.STRESS)
    assert np.isnan(stress.segment_values).any()
    renderer.show_result(solved.scene, stress)
    renderer.set_view("3D")
    [result] = renderer.actors("result")
    mapper = result.GetMapper()
    assert np.array_equal(mapper.GetInput().cell_data["value"], stress.segment_values,
                          equal_nan=True)
    assert mapper.GetScalarModeAsString() == "UseCellFieldData"
    assert result.prop.line_width == pytest.approx(STRESS_WIDTH)
    assert not renderer.actors("original")  # the members stand where they are
    assert np.allclose(drawn_points(renderer), solved.geometry.lines.points, atol=1e-5)
    assert pixels_of(palette.AXIS, the_drawing(picture(plotter)), tolerance=30) > 50
    title = renderer.actors("legend")[0]
    assert title.GetInput() == ("Peak normal stress along each member\nGrey members have no "
                                "cy and cz on their section, so no stress.")


def test_a_mode_is_drawn_as_its_whole_shape_in_a_still_picture(plotter, portal):
    """A mode's cycle starts from its whole shape (cos 0 = 1, flexus.app.viz), which a still
    picture shows."""
    renderer = SceneRenderer(plotter)
    mode = portal.sequence(views.MODES, 1)
    assert mode.amplitudes[0] == 1.0 and len(mode) > 1
    renderer.show_result(portal.scene, mode, 0.5)
    assert np.allclose(drawn_points(renderer), portal.geometry.lines.points
                       + 0.5 * mode.displacement, atol=1e-5)
    assert np.abs(mode.displacement).max() > 0.1


def test_a_result_has_its_title_and_a_colour_bar_marked_at_round_values(plotter, portal):
    renderer = SceneRenderer(plotter)
    shape = portal.sequence(views.DEFLECTED)
    renderer.show_result(portal.scene, shape, 89.0)
    title, bar, heading = renderer.actors("legend")
    assert title.GetInput() == views.title(shape, 89.0)
    assert isinstance(bar, vtkScalarBarActor) and heading.GetInput() == "Movement\n(mm)"
    marks = bar.GetCustomLabels()
    assert bar.GetUseCustomLabels() and [marks.GetValue(i) for i in range(
        marks.GetNumberOfTuples())] == views.ticks(*shape.value_range)
    assert bar.GetLookupTable().GetRange() == shape.value_range
    # Drawn over the rest, with the labels, where FXAA doesn't blur their text.
    assert all(renderer.label_renderer.HasViewProp(actor) for actor in (title, bar, heading))
    assert not renderer.label_renderer.GetUseFXAA()


def test_the_colour_bars_heading_is_centred_over_the_bar_and_fits_the_view(plotter, portal):
    """VTK centres a bar's own title over its whole box, marks included: off to the right of
    the bar, and past the view's edge in a narrow window."""
    renderer = SceneRenderer(plotter)
    for width in (600, 1200):
        plotter.window_size = (width, 420)
        renderer.show_result(portal.scene, portal.sequence(views.MODES))
        heading = renderer.actors("legend")[2]
        assert heading.GetInput() == "Relative\nmovement"
        strip = picture(plotter)[:, int((1 - BAR_ROOM) * width):]
        dark = np.abs(strip.astype(int) - (0x0e, 0x3d, 0x7e)).sum(axis=-1) < 20  # the bar's top
        ink = np.abs(strip.astype(int) - 0x19).sum(axis=-1) < 150  # the heading's text
        top = np.flatnonzero(dark.any(axis=1))[0]
        bar = np.flatnonzero(dark.any(axis=0))
        text = np.flatnonzero(ink[:top].any(axis=0))
        assert len(bar) > 5 and len(text) > 20, width
        # Within a few pixels: a title of VTK's own would be 56 px off at 1200 px.
        assert (text[0] + text[-1]) / 2 == pytest.approx((bar[0] + bar[-1]) / 2, abs=6), width
        assert text[-1] < strip.shape[1] - 2  # clear of the view's edge


def bars(renderer):
    """The colour bars drawn on any of the renderer's layers."""
    window = renderer.plotter.render_window
    layers = [window.GetRenderers().GetItemAsObject(i)
              for i in range(window.GetRenderers().GetNumberOfItems())]
    return [prop for layer in layers for prop in layer.GetViewProps()
            if prop.IsA("vtkScalarBarActor")]


def test_a_result_with_no_values_has_no_colour_bar(plotter, portal):
    """As the Tk app draws the stress where no section has cy and cz: every member grey, and
    the title says why, with no colour bar for values there aren't."""
    stress = portal.sequence(views.STRESS)
    grey = dataclasses.replace(stress, segment_values=np.full_like(stress.segment_values,
                                                                   np.nan),
                               note="Grey members have no cy and cz on their section, so no "
                                    "stress.")
    renderer = SceneRenderer(plotter)
    renderer.show_result(portal.scene, grey)
    renderer.set_view("Front")
    assert bars(renderer) == [] and len(renderer.actors("legend")) == 1
    assert renderer.actors("legend")[0].GetInput() == views.title(grey)
    drawing = the_drawing(picture(plotter))
    assert pixels_of(palette.AXIS, drawing, tolerance=30) > 500
    assert sum(pixels_of(step, drawing, tolerance=30) for step in palette.RAMP) == 0


def test_another_result_or_the_model_takes_the_last_ones_title_and_bar_away(plotter, portal):
    """Removing a result's lines leaves pyvista's own colour bar behind: this one goes with
    its result."""
    renderer = SceneRenderer(plotter)
    renderer.show_result(portal.scene, portal.sequence(views.DEFLECTED), 10.0)
    renderer.show_result(portal.scene, portal.sequence(views.STRESS))
    [bar] = bars(renderer)
    assert renderer.actors("legend")[1] is bar and len(renderer.actors("legend")) == 3
    assert renderer.actors("legend")[2].GetInput() == "Stress\n(MPa)"
    renderer.show_model(portal.scene)
    assert bars(renderer) == [] and not renderer.actors("legend")
    assert not renderer.actors("result") and not renderer.actors("original")
    assert renderer.sequence is None and renderer.actors("members")


@pytest.mark.parametrize("name", list(viz.VIEWS))
def test_a_result_is_fitted_clear_of_its_colour_bar_and_its_title(plotter, name):
    solved = Solved(templates.space_frame())
    renderer = SceneRenderer(plotter)
    renderer.show_result(solved.scene, solved.sequence(views.DEFLECTED), 200.0)
    renderer.set_view(name)
    xy, _ = renderer.to_display(drawn_points(renderer))
    width, height = SIZE
    lines = views.title(renderer.sequence, renderer.scale).count("\n") + 1
    assert lines == 2
    assert (xy[:, 0] > 0).all() and (xy[:, 0] < (1 - BAR_ROOM) * width).all()
    # Under the title's two lines of 13 px, from 1.5% of the height down.
    assert (xy[:, 1] > 0).all() and (xy[:, 1] < height - 0.015 * height - 2 * 13).all()


@pytest.mark.parametrize("dpi", [72, 108])
def test_a_result_keeps_the_top_of_the_view_for_its_title(plotter, dpi):
    """The column, taller than wide, fills the height left under the title, which is two
    lines of 13 points, 1.5% of the height from the top. A point is a pixel at 72 DPI, and
    more at the higher DPI that pyvistaqt sets on a screen scaled beyond 100%."""
    solved = Solved(templates.column())
    renderer = SceneRenderer(plotter)
    plotter.render_window.SetDPI(dpi)
    renderer.show_result(solved.scene, solved.sequence(views.MODES), 1.0)
    renderer.set_view("Front")
    width, height = SIZE
    room = (0.015 * height + (2 * 1.3 + 0.5) * 13 * dpi / 72) / height
    assert renderer._title_room(height) == pytest.approx(room)
    fitted = viz.fit_view(renderer._extent(), *viz.VIEWS["Front"], width / height,
                          reserve_right=BAR_ROOM, reserve_top=room,
                          pad=PAD * solved.scene.size)
    camera = plotter.renderer.GetActiveCamera()
    assert camera.GetParallelScale() == pytest.approx(fitted.parallel_scale)
    assert np.allclose(camera.GetFocalPoint(), fitted.focal_point)
    xy, _ = renderer.to_display(drawn_points(renderer))
    assert xy[:, 1].max() < (1 - room) * height < xy[:, 1].max() + 0.2 * height


def test_a_new_exaggeration_moves_the_points_in_place_and_the_title_says_it(plotter, portal):
    renderer = SceneRenderer(plotter)
    shape = portal.sequence(views.DEFLECTED)
    renderer.show_result(portal.scene, shape, 10.0)
    renderer.set_view("Front")
    renderer.highlight("member", 2)
    [result], (_outline, overlay) = renderer.actors("result"), renderer.actors("selection")
    points = result.GetMapper().GetInput().GetPoints()
    data, title = points.GetData(), renderer.actors("legend")[0]
    camera = plotter.renderer.GetActiveCamera()
    camera.SetParallelScale(1.5 * camera.GetParallelScale())  # zoomed out by hand, to stay
    renderer.camera_moved()
    before = the_drawing(picture(plotter))[SIZE[1] // 5:]  # under the title, which changes
    renderer.set_scale(100.0)
    # VTK is told that the points changed, so they are drawn where they now are.
    after = the_drawing(picture(plotter))[SIZE[1] // 5:]
    assert (np.abs(after.astype(int) - before).sum(axis=-1) > 60).sum() > 1000
    assert points.GetData() is data  # written into, not made again
    assert renderer.actors("result") == [result] and renderer.scale == 100.0
    assert np.allclose(drawn_points(renderer), portal.geometry.lines.points
                       + 100.0 * shape.displacement, atol=1e-5)
    assert overlay.GetMapper().GetInput().GetPoints() is points  # the selection follows
    assert title.GetInput() == views.title(shape, 100.0)
    assert "100× actual size" in title.GetInput()


def test_a_new_exaggeration_refits_a_view_nobody_moved_to_the_shape_and_where_it_stood(
        plotter, portal):
    """As set_view fits a result: the shape as drawn now, and the grey lines where the
    members stood, both in the part of the view clear of the title and the colour bar. A
    view moved by hand stays as it is."""
    shape = portal.sequence(views.DEFLECTED)
    # Every point moves 1 m along X, the supports' too, as in no analysis, so that the shape
    # drawn 8 times that stands wholly apart from where the members stood.
    sideways = dataclasses.replace(shape, displacement=np.tile([1.0, 0.0, 0.0],
                                                               (len(shape.displacement), 1)))
    renderer = SceneRenderer(plotter)
    renderer.show_result(portal.scene, sideways, 1.0)
    renderer.set_view("Front")
    renderer.set_scale(8.0)
    lines = portal.geometry.lines
    width, height = SIZE
    clear = (1 - renderer._title_room(height)) * height
    for points in (lines.points + 8.0 * sideways.displacement, lines.points):
        xy, _ = renderer.to_display(points)
        assert (xy[:, 0] > 0).all() and (xy[:, 0] < (1 - BAR_ROOM) * width).all()
        assert (xy[:, 1] > 0).all() and (xy[:, 1] < clear).all()
    camera = plotter.renderer.GetActiveCamera()
    camera.Zoom(1.2)  # by hand
    renderer.camera_moved()
    left = (camera.GetFocalPoint(), camera.GetParallelScale())
    renderer.set_scale(1.0)
    assert (camera.GetFocalPoint(), camera.GetParallelScale()) == left


def test_a_result_is_picked_where_it_is_drawn(plotter, portal):
    renderer = SceneRenderer(plotter)
    shape = portal.sequence(views.DEFLECTED)
    renderer.show_result(portal.scene, shape, 300.0)
    renderer.set_view("Front")
    lines = portal.geometry.lines
    moved = lines.points + 300.0 * shape.displacement
    def on_screen(point):
        xy, _ = renderer.to_display(np.asarray(point)[None])
        return xy[0]

    node = lines.node_ids.index(3)
    assert renderer.pick(*on_screen(moved[node])) == ("node", 3)
    stood = on_screen(portal.project.nodes[3])  # where node 3 stood
    assert np.hypot(*(on_screen(moved[node]) - stood)) > 20
    assert renderer.pick(*stood) != ("node", 3)
    # The middle of member 2, the beam, as it sags.
    beam = lines.segments[lines.owner == lines.ids.index(2)]
    assert renderer.pick(*on_screen(moved[beam[len(beam) // 2, 0]])) == ("member", 2)
    # A new exaggeration moves what is picked with what is drawn, though the camera stays.
    camera = plotter.renderer.GetActiveCamera()
    camera.SetParallelScale(2 * camera.GetParallelScale())  # zoomed out, to keep it in view
    renderer.camera_moved()
    assert renderer.pick(*on_screen(moved[node])) == ("node", 3)
    renderer.set_scale(600.0)
    assert renderer.pick(*on_screen(lines.points[node] + 600.0 * shape.displacement[node])) == (
        "node", 3)
    assert renderer.pick(*on_screen(moved[node])) != ("node", 3)


def test_a_selection_is_marked_on_the_result_and_one_it_doesnt_draw_passed_over(plotter):
    """Node 8 of releases_and_moments.json joins no member, so the analysis leaves it out,
    and its results don't draw it."""
    solved = Solved(native_json.load(V1 / "releases_and_moments.json"))
    renderer = SceneRenderer(plotter)
    renderer.show_model(solved.scene)
    renderer.highlight("node", 8)
    assert renderer.actors("selection")
    renderer.show_result(solved.scene, solved.sequence(views.DEFLECTED), 10.0)
    assert renderer.selection == ("node", 8) and not renderer.actors("selection")
    renderer.highlight("member", 1)
    _outline, overlay = renderer.actors("selection")
    [result] = renderer.actors("result")
    assert overlay.GetMapper().GetInput().GetPoints() is result.GetMapper().GetInput().GetPoints()
    pieces = solved.geometry.lines.owner == solved.geometry.lines.ids.index(1)
    assert overlay.GetMapper().GetInput().GetNumberOfCells() == pieces.sum() > 1


def test_a_result_draws_the_supports_only_of_the_nodes_the_analysis_has(plotter):
    """Node 8 of releases_and_moments.json joins no member, so the analysis leaves it out
    with its support, and as in the Tk app, a result doesn't draw that support either. The
    model draws both."""
    solved = Solved(native_json.load(V1 / "releases_and_moments.json"))
    renderer = SceneRenderer(plotter)
    glyph = SUPPORT_SIZE * solved.scene.size

    def from_a_support(nid):
        """How far node ``nid`` is from the nearest point of a support's glyph."""
        drawn = np.concatenate([np.asarray(actor.GetMapper().GetInput().points)
                                for actor in renderer.actors("supports")]) + renderer.origin
        return np.linalg.norm(drawn - solved.project.nodes[nid], axis=1).min()

    renderer.show_model(solved.scene)
    assert sorted(solved.project.supports) == [1, 4, 6, 8]
    assert all(from_a_support(nid) < glyph for nid in (1, 4, 6, 8))
    renderer.show_result(solved.scene, solved.sequence(views.DEFLECTED), 10.0)
    assert 8 not in solved.geometry.lines.node_ids
    assert all(from_a_support(nid) < glyph for nid in (1, 4, 6))
    assert from_a_support(8) > 5 * glyph


def test_a_result_is_labelled_where_the_model_stands_when_asked_and_has_no_load_labels(
        plotter, portal):
    renderer, _ = draw(plotter, portal.project)
    assert len(renderer.actors("labels")) == 3  # nodes, members, loads
    renderer.show_result(portal.scene, portal.sequence(views.DEFLECTED), 10.0)
    assert not renderer.actors("labels") and not renderer.labels  # not till asked
    renderer.show_labels(True)
    assert len(renderer.actors("labels")) == 2  # nodes and members: it draws no loads
    renderer.show_model(portal.scene, labels=True)
    assert renderer.actors("labels")


def test_a_picture_is_drawn_as_the_view_draws_it_with_smoother_lines(plotter, portal):
    renderer, _ = draw(plotter, portal.project)
    renderer.show_result(portal.scene, portal.sequence(views.MODES, 1), 0.4)
    renderer.set_view("3D")
    camera = plotter.renderer.GetActiveCamera()
    camera.Azimuth(25)  # turned by hand
    renderer.camera_moved()
    renderer.highlight("member", 2)
    renderer.hover(("member", 3))
    shown = picture(plotter)
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter, smoothing="msaa")
        copy.draw_as(renderer)
        assert copy_plotter.render_window.GetMultiSamples() == PICTURE_SAMPLES
        assert not copy_plotter.renderer.GetUseFXAA() and not copy.overlay.GetUseFXAA()
        assert copy.sequence is renderer.sequence and copy.scale == 0.4
        assert copy.selection == ("member", 2) and copy.hovered is None
        theirs = copy_plotter.renderer.GetActiveCamera()
        for get in ("GetPosition", "GetFocalPoint", "GetViewUp", "GetParallelScale"):
            assert np.allclose(getattr(theirs, get)(), getattr(camera, get)()), get
        again = picture(copy_plotter)
        # The same drawing, but for the pointer's orange.
        for layer in LAYERS:
            drawn = bool(renderer.actors(layer)) and layer != "hover"
            assert bool(copy.actors(layer)) is drawn, layer
    finally:
        copy_plotter.close()
    assert pixels_of(palette.LOAD, shown, tolerance=30) > 50
    assert pixels_of(palette.LOAD, again, tolerance=30) == 0
    # In the same places, with the edges smoothed another way. How many pixels a colour
    # fills then differs from one OpenGL to another, by over a third with CI's software
    # OpenGL, but not where they are. Grey isn't asked: every smoothed edge is partly grey.
    for ink in (palette.INK, palette.SUPPORT):
        ours, copied = colour_mask(ink, shown, 40), colour_mask(ink, again, 40)
        assert share_near(copied, ours) > 0.9 and share_near(ours, copied) > 0.9, ink


def test_a_picture_of_the_model_is_labelled_as_the_view_is(plotter, portal):
    """The portal frame is small enough to be labelled at first, but Labels may be
    unticked since."""
    renderer = SceneRenderer(plotter)
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter, smoothing="msaa")
        for labels in (False, True):
            renderer.show_model(portal.scene, labels=labels)
            copy.draw_as(renderer)
            assert copy.labels is labels and bool(copy.actors("labels")) is labels, labels
    finally:
        copy_plotter.close()


def test_a_picture_is_drawn_in_the_views_colours(plotter, portal):
    """A look's, here Graphite's, not the Tk app's that a new renderer starts with: Save
    image saves the view as it shows."""
    graphite = view_colours("graphite")
    renderer = SceneRenderer(plotter)
    renderer.set_colors(**graphite)
    renderer.show_model(portal.scene, labels=True)
    renderer.set_view("Front")
    renderer.highlight("member", 2)
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter, smoothing="msaa")
        copy.draw_as(renderer)
        again = picture(copy_plotter)
    finally:
        copy_plotter.close()
    assert copy.colors == renderer.colors
    assert colour_mask(graphite["top"], again[:1], tolerance=6).all()
    assert colour_mask(graphite["background"], again[-1:, int(0.12 * SIZE[0]):],
                       tolerance=6).all()
    # The selection, a line 5 px wide in Graphite's amber accent, outlined in its ink, which
    # the Tk app's background is near; the outline is a pixel each side, which smoothing
    # blends, so its colour is read from the copy rather than counted.
    assert pixels_of(graphite["accent"], again, tolerance=40) > 1000
    outline, _core = copy.actors("selection")
    assert outline.prop.color.hex_rgb.upper() == graphite["ink"].upper()


def test_smoothing_is_fxaa_or_multisampling(plotter):
    with pytest.raises(ValueError, match="smoothing is 'fxaa' or 'msaa', not 'ssaa'"):
        SceneRenderer(plotter, smoothing="ssaa")


def test_the_ghost_shows_only_while_a_shape_is_deformed_and_the_hidden_layers_go(plotter,
                                                                                 portal):
    renderer, _ = draw(plotter, portal.project)
    renderer.show_result(portal.scene, portal.sequence(views.DEFLECTED), 10.0)
    [ghost] = renderer.actors("original")
    assert ghost.GetVisibility()
    renderer.set_display(deformed=True, ghost=False)
    assert not ghost.GetVisibility()
    renderer.set_display(deformed=False, ghost=True)  # it would lie under the shape
    assert not ghost.GetVisibility()
    points = np.asarray(renderer._poly.points).copy()
    assert np.allclose(points, renderer._base)  # not moved
    renderer.set_display(deformed=True, ghost=True, hidden=("supports",))
    assert ghost.GetVisibility()
    assert all(not actor.GetVisibility() for actor in renderer.actors("supports"))


def test_a_phase_moves_the_points_of_a_mode_to_that_frame_and_a_static_shape_holds_still(
        plotter, portal):
    renderer, _ = draw(plotter, portal.project)
    sequence = portal.sequence(views.MODES, 0)
    renderer.show_result(portal.scene, sequence, 1.0)
    first = np.asarray(renderer._poly.points).copy()
    renderer.set_phase(12)
    assert renderer.phase == 12
    moved = np.asarray(renderer._poly.points)
    expected = renderer._base + renderer._moves * float(sequence.amplitudes[12])
    assert np.allclose(moved, expected, atol=1e-5) and not np.allclose(moved, first)
    renderer.set_phase(12 + len(sequence))  # the cycle repeats
    assert renderer.phase == 12


def test_what_is_selected_is_drawn_in_the_looks_accent_outlined_in_its_ink(plotter):
    """As the mockups draw the selected member: the look's accent over a wider line of its
    ink, so that it reads over any colour scale or force diagram; a node the same way."""
    renderer, _ = draw(plotter, templates.portal_frame())
    renderer.set_colors(ink="#111827", accent="#2563EB")
    renderer.highlight("member", 2)
    outline, core = renderer.actors("selection")
    assert outline.prop.color.hex_rgb.upper() == "#111827"
    assert core.prop.color.hex_rgb.upper() == "#2563EB"
    assert outline.prop.line_width > core.prop.line_width
    picture_ = picture(plotter)
    assert pixels_of("#2563EB", picture_) > 300 and pixels_of("#111827", picture_) > 100
    renderer.highlight("node", 2)
    outline, core = renderer.actors("selection")
    assert core.prop.color.hex_rgb.upper() == "#2563EB"
    assert outline.prop.point_size > core.prop.point_size

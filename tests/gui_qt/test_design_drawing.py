"""The members to look at and the half waves that members buckle in, as the 3D view draws them
(flexus.gui.qt.render3d.show_design) on an off-screen PyVista plotter, with no Qt involved: which
colour each is in, where a wave stands, how it is drawn in a dark look and over solids, and what a
saved picture says, which has no card and no chips over it."""

import dataclasses

import numpy as np
import pytest
import pyvista as pv

from flexus.app import designview, solids, viz
from flexus.app.designview import CHOSEN, LOOK
from flexus.core import units
from flexus.gui import palette
from flexus.gui.qt.render3d import (ACCENT_LIFT_LIGHT, FLAGGED_WIDTH, MEMBER_WIDTH, PICTURE_SAMPLES,
                                    WAVE_END, WAVE_FILL_DARK, WAVE_FILL_LIGHT, WAVE_WIDTH,
                                    SceneRenderer, vtk_colour)
from test_design_doc import CHORDS, bridge

from .pictures import colour_mask, pixels_of, view_colours

SIZE = (900, 600)
#: A top chord, whose length sideways is to look at, and a cross-beam, with none.
CHORD, BEAM = 30, 101


@pytest.fixture(autouse=True)
def metric():
    units.use(None)
    yield
    units.use(None)


@pytest.fixture(scope="module")
def project():
    return bridge()


@pytest.fixture
def plotter():
    shown = pv.Plotter(off_screen=True, window_size=SIZE)
    shown.render_window.SetMultiSamples(0)
    yield shown
    shown.close()


@pytest.fixture
def drawn(plotter, project):
    """drawn(*members, look=, solid=, how…): a renderer that shows the design data of the
    footbridge with ``members`` selected, as the interactive view does, with no words of its own."""
    def draw(*members, look="daylight", solid=False, words=False, **how):
        renderer = SceneRenderer(plotter)
        renderer.title_text = words
        renderer.set_colors(**view_colours(look))
        scene = viz.model_scene(project)
        if solid:
            scene = dataclasses.replace(scene, solids=solids.shapes(project))
        renderer.show_design(scene, designview.build(project, members), **how)
        renderer.set_view("3D")
        return renderer

    return draw


def picture(plotter):
    plotter.render()
    return plotter.screenshot(return_img=True)


def poly_of(actor):
    return actor.GetMapper().GetInput()


def at_middle(renderer, project, mid):
    """The pixel (row, column) of the middle of member ``mid`` in a picture."""
    member = project.members[mid]
    middle = np.mean([project.nodes[member.start], project.nodes[member.end]], axis=0)
    [(x, y)], _ = renderer.to_display(np.array([middle]))
    return round(SIZE[1] - 1 - y), round(x)


def colours_near(pixels, at, reach=2):
    row, column = at
    return pixels[row - reach:row + reach + 1, column - reach:column + reach + 1]


def test_the_members_to_look_at_are_in_the_warning_colour_and_the_loads_are_not_drawn(
        plotter, project, drawn):
    renderer, colours = drawn(labels=False), view_colours("daylight")
    [flagged] = renderer.actors("design")
    assert flagged.prop.color == pv.Color(colours["warning"])
    assert flagged.prop.line_width == FLAGGED_WIDTH > MEMBER_WIDTH
    assert poly_of(flagged).n_lines == len(CHORDS) == 22
    assert renderer.actors("loads") == [] and renderer.actors("legend") == []
    assert renderer.actors("members") and renderer.actors("nodes") and renderer.actors("supports")
    shown = picture(plotter)
    assert pixels_of(colours["warning"], shown) > 400
    assert pixels_of(palette.LOAD, shown, tolerance=20) == 0
    assert colour_mask(colours["warning"], colours_near(
        shown, at_middle(renderer, project, CHORD))).any()
    # a member that is ready is in the members' own colour
    beside = colours_near(shown, at_middle(renderer, project, BEAM))
    assert colour_mask(colours["member"], beside).any()
    assert not colour_mask(colours["warning"], beside).any()


def test_a_members_half_waves_stand_over_it_in_the_colours_of_what_is_said_of_them(
        plotter, project, drawn):
    """The one up and down is of its own length, a whole line in the accent; the one sideways runs
    the whole chord, in dashes and the warning colour. Each has its fill, its line and its ends."""
    renderer, colours = drawn(CHORD, labels=False), view_colours("daylight")
    up, sideways = renderer.design.waves
    assert (up.tone, up.dashes) == (CHOSEN, 0) and sideways.tone == LOOK and sideways.dashes > 10
    actors = renderer.actors("design")
    for wave, colour, (fill, line, ends) in ((up, "accent", actors[:3]),
                                             (sideways, "warning", actors[3:])):
        for actor in (fill, line, ends):
            assert actor.prop.color == pv.Color(colours[colour]) and not actor.prop.lighting
            assert not actor.GetPickable()  # a click is on the member behind it
        assert fill.prop.opacity == pytest.approx(WAVE_FILL_LIGHT)
        assert (line.prop.line_width, ends.prop.point_size) == (WAVE_WIDTH, WAVE_END)
        # where they are, in the project's coordinates
        points = np.asarray(poly_of(fill).points) + renderer.origin
        assert np.allclose(points, np.concatenate([wave.base, wave.curve]), atol=1e-4)
        assert np.allclose(np.asarray(poly_of(ends).points) + renderer.origin,
                           wave.base[[0, -1]], atol=1e-4)
        pieces = poly_of(line).connectivity(largest=False)["RegionId"].max() + 1
        assert pieces == max(wave.dashes, 1)
    assert len(actors) == 6
    shown = picture(plotter)
    assert pixels_of(colours["warning"], shown) > 150


def test_the_fill_of_a_wave_lets_the_model_be_seen_through_it(plotter, project, drawn):
    renderer, colours = drawn(CHORD, labels=False), view_colours("daylight")
    _up, wave = renderer.design.waves
    halfway = len(wave.base) // 3
    [(x, y)], _ = renderer.to_display(np.array([(wave.base[halfway] + wave.curve[halfway]) / 2]))
    at = round(SIZE[1] - 1 - y), round(x)
    with_it = picture(plotter)[at].astype(float)
    for actor in renderer.actors("design"):
        actor.SetVisibility(False)
    without = picture(plotter)[at].astype(float)
    ink = np.array([int(colours["warning"][k:k + 2], 16) for k in (1, 3, 5)])
    assert np.abs(with_it - (without * (1 - WAVE_FILL_LIGHT) + ink * WAVE_FILL_LIGHT)).max() <= 3


def test_in_a_dark_look_the_fill_is_a_little_stronger(drawn):
    fill = drawn(BEAM, look="graphite").actors("design")[0]
    assert fill.prop.color == pv.Color(view_colours("graphite")["accent"])
    assert fill.prop.opacity == pytest.approx(WAVE_FILL_DARK) and WAVE_FILL_DARK > WAVE_FILL_LIGHT


def test_the_waves_of_many_members_are_three_objects_of_each_colour(project, drawn):
    renderer = drawn(*project.members)
    tones = [wave.tone for wave in renderer.design.waves]
    assert len(tones) > 100 and set(tones) == {CHOSEN, LOOK}
    actors = renderer.actors("design")
    assert len(actors) == 6
    for tone, ends in ((CHOSEN, actors[2]), (LOOK, actors[5])):
        assert poly_of(ends).n_points == 2 * tones.count(tone)


def test_what_is_selected_is_marked_and_stays_so_with_another_look(plotter, project, drawn):
    renderer = drawn(CHORD, selection=("member", CHORD))
    assert renderer.selection == ("member", CHORD)
    outline, core = renderer.actors("selection")
    assert core.prop.color == pv.Color(view_colours("daylight")["accent"])
    renderer.set_colors(**view_colours("midnight"))
    renderer.show_design(renderer.scene, renderer.design, selection=renderer.selection)
    assert renderer.actors("selection")[1].prop.color == pv.Color(
        view_colours("midnight")["accent"])
    assert renderer.actors("design")[3].prop.color == pv.Color(view_colours("midnight")["warning"])
    # with nothing selected, nothing is marked
    renderer.show_design(renderer.scene, designview.build(project))
    assert renderer.selection is None and renderer.actors("selection") == []


def test_from_one_member_to_the_next_the_view_stays_as_it_was_turned(plotter, project, drawn):
    renderer = drawn(CHORD)
    camera = plotter.renderer.GetActiveCamera()
    camera.Azimuth(25)
    renderer.camera_moved()
    before = camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale()
    renderer.show_design(renderer.scene, designview.build(project, [CHORD + 1]))
    after = plotter.renderer.GetActiveCamera()
    assert np.allclose(after.GetPosition(), before[0])
    assert np.allclose(after.GetFocalPoint(), before[1])
    assert after.GetParallelScale() == pytest.approx(before[2])


def test_solids_to_look_at_are_painted_and_a_selected_one_is_in_the_accent(plotter, project, drawn):
    renderer, colours = drawn(solid=True), view_colours("daylight")
    assert renderer.actors("design") == []  # their own points are coloured, no lines over them
    body, _edges = renderer.actors("members")
    member = np.array(renderer._solid.ids)[renderer._solid.member]  # whose each point is
    rgb = np.asarray(poly_of(body).point_data["rgb"])

    def lifted(colour):
        return np.minimum(np.round(np.array(vtk_colour(colours[colour])) * 255
                                   * ACCENT_LIFT_LIGHT), 255)

    on = np.isin(member, CHORDS)
    plain = np.round(np.array(vtk_colour(colours["solid"])) * 255)
    assert on.any() and (rgb[on] == lifted("warning")).all() and (rgb[~on] == plain).all()
    renderer.highlight("member", CHORD)
    assert (rgb[member == CHORD] == lifted("accent")).all()
    assert (rgb[on & (member != CHORD)] == lifted("warning")).all()
    renderer.highlight(None, None)
    assert (rgb[on] == lifted("warning")).all()  # what it was, when it is let go
    # the waves of a solid are drawn over it as over a line
    renderer.show_design(renderer.scene, designview.build(project, [CHORD]))
    assert len(renderer.actors("design")) == 6
    assert (np.asarray(poly_of(renderer.actors("members")[0]).point_data["rgb"]) == plain).all()


def test_the_view_is_labelled_as_the_model_is(drawn):
    assert drawn().actors("labels") == []  # the footbridge is too large to be at first
    assert drawn(labels=True).actors("labels")


def words_of(renderer):
    """What the words that a picture has over the drawing say: the title's, then the chips'."""
    title, *chips = renderer.actors("legend")
    said = []
    for actor in chips:
        data = actor.GetMapper().GetInputAlgorithm().GetInputDataObject(0, 0)
        names = data.GetPointData().GetAbstractArray("labels")
        said += [names.GetValue(k) for k in range(names.GetNumberOfValues())]
    return title.GetInput().split("\n"), said


def test_a_saved_picture_says_what_the_card_and_the_chips_do(project, drawn):
    lines, chips = words_of(drawn(words=True))
    assert lines == ["Design data", "Ready to check: 109", "Buckling length to look at: 22"]
    assert chips == []
    lines, chips = words_of(drawn(CHORD, words=True))
    assert lines == ["Buckling lengths · Member 30",
                     "Whole line: up and down, about y",
                     "Dashed: sideways, about z: nothing holds it"]
    assert chips == ["Member 30 · 3.00 m", "33.00 m sideways"]
    assert drawn(CHORD).actors("legend") == []  # the window's card and chips say it


def test_a_picture_of_the_design_data_is_drawn_as_the_view_shows_it(plotter, project, drawn):
    renderer = drawn(CHORD, look="graphite", selection=("member", CHORD))
    camera = plotter.renderer.GetActiveCamera()
    camera.Azimuth(-20)
    renderer.camera_moved()
    copy_plotter = pv.Plotter(off_screen=True, window_size=SIZE)
    try:
        copy = SceneRenderer(copy_plotter, smoothing="msaa")
        copy.draw_as(renderer)
        assert copy_plotter.render_window.GetMultiSamples() == PICTURE_SAMPLES
        assert copy.design is renderer.design and copy.selection == ("member", CHORD)
        assert [actor.prop.color for actor in copy.actors("design")] == [
            actor.prop.color for actor in renderer.actors("design")]
        assert np.allclose(copy_plotter.renderer.GetActiveCamera().GetPosition(),
                           camera.GetPosition())
        lines, chips = words_of(copy)
        assert lines[0] == "Buckling lengths · Member 30" and len(chips) == 2
        assert pixels_of(view_colours("graphite")["warning"], picture(copy_plotter)) > 150
    finally:
        copy_plotter.close()


def test_the_model_is_drawn_plain_again_after_it(plotter, project, drawn):
    renderer = drawn(CHORD, selection=("member", CHORD))
    renderer.show_model(renderer.scene, labels=False)
    assert renderer.design is None and renderer.actors("design") == []
    assert renderer.actors("loads")

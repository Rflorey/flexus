"""What the 3D view shows of the members' buckling lengths (flexus.app.designview), for any front
end: which members stand out before any is selected, and for those that are, the waves they buckle
in, where they run and which way they bow, and what the card, the chips and the stepper say."""

import math
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import design, designview, templates
from flexus.app.designview import CHOSEN, LOOK, PLAIN, Key
from flexus.core import units
from flexus.core.model.project import Design, MemberDef, MemberDesign, Project
from test_design_doc import bridge, with_code
from test_study_lengths import ALL, model, strut

CHORDS = tuple(range(25, 47))


@pytest.fixture(autouse=True)
def metric():
    units.use(None)
    yield
    units.use(None)


def ends(wave):
    """Where a wave's base starts and ends, to a millimetre, in either order."""
    return {tuple(float(x) for x in np.round(at, 3)) for at in (wave.base[0], wave.base[-1])}


def at_nodes(project, *nodes):
    return {tuple(round(float(x), 3) for x in project.nodes[node]) for node in nodes}


def bow(wave):
    """How far, and which way, the wave stands from its base where it is the farthest: (m, the
    unit vector)."""
    off = wave.curve - wave.base
    far = np.linalg.norm(off, axis=1)
    return float(far.max()), off[far.argmax()] / far.max()


# ---- the overview ----------------------------------------------------------------------------

def test_the_members_that_are_not_ready_stand_out():
    view = designview.build(bridge())
    assert view.title == "Design data" and view.waves == () and not view.named
    assert view.keys == (Key("Ready to check", PLAIN, 109),
                         Key("Buckling length to look at", LOOK, 22))
    assert view.flagged == CHORDS
    # with no design code nothing is to be ready, but the lengths are there to look at
    view = designview.build(bridge(""))
    assert view.keys == (Key("Buckling length found", PLAIN, 109),
                         Key("Buckling length to look at", LOOK, 22))
    ready = designview.build(with_code(templates.office_frame(), "aisc-lrfd"))
    assert ready.keys == (Key("Ready to check", PLAIN, 56),) and ready.flagged == ()


def test_each_member_is_counted_once_by_the_first_thing_that_is_missing():
    """With no strength either, those with a length to look at are still counted by that, as the
    stepper goes through them."""
    view = designview.build(bridge(grade=""))
    assert view.keys == (Key("Ready to check", PLAIN, 0),
                         Key("Buckling length to look at", LOOK, 22),
                         Key(design.STATUS_TEXT[design.STRENGTH], LOOK, 109))
    assert view.flagged[:22] == CHORDS and len(set(view.flagged)) == len(view.flagged) == 131
    tower = with_code(templates.transmission_tower())
    view = designview.build(tower)
    assert view.keys[1:] == (Key(design.STATUS_TEXT[design.SECTION], LOOK, len(tower.members)),)


def test_what_the_stepper_goes_through_and_says():
    project = bridge()
    assert designview.steps(project) == list(CHORDS)
    assert designview.step_text(project) == ("22", "members to look at")
    one = bridge(typed={mid: MemberDesign(length_z=5.0) for mid in CHORDS[1:]})
    assert designview.step_text(one) == ("1", "member to look at")
    done = {mid: MemberDesign(length_z=5.0) for mid in CHORDS}
    assert designview.step_text(bridge(typed=done)) == ("", "All 131 members are ready to check")
    assert designview.step_text(bridge("", typed=done)) == ("", "No buckling length to look at")
    assert designview.step_text(bridge(typed=done, grade="")) == (
        "", "No buckling length to look at")
    assert designview.step_text(Project()) == ("", "No members yet")


# ---- one member ------------------------------------------------------------------------------

def cross_beam(project, *nodes):
    """The member between ``nodes``."""
    return next(mid for mid, m in project.members.items() if {m.start, m.end} == set(nodes))


def test_a_member_buckles_up_and_down_and_sideways():
    """The cross-beam at midspan, held at its own ends: a whole wave that bows up, and a dashed
    one that bows along the bridge."""
    project = bridge()
    view = designview.build(project, (101,))
    assert view.title == "Buckling lengths · Member 101" and view.flagged == ()
    assert view.keys == (Key("Up and down, about y", CHOSEN),
                         Key("Sideways, about z", CHOSEN, dashed=True))
    up, aside = view.waves
    for wave in (up, aside):
        assert wave.tone == CHOSEN and ends(wave) == at_nodes(project, 7, 20)
        assert np.allclose(wave.curve[[0, -1]], wave.base[[0, -1]])  # still at what holds it
        high, _ = bow(wave)
        assert high == pytest.approx(designview.CREST * 3.0)
        assert wave.at == len(wave.along) // 2  # the chip is at the crest
    assert bow(up)[1] == pytest.approx([0, 0, 1]) and (up.dashes, up.chip) == (
        0, "Member 101 · 3.00 m")
    assert abs(bow(aside)[1][0]) == pytest.approx(1.0)
    assert aside.dashes >= designview.FEWEST and aside.chip == "3.00 m sideways"
    assert view.named and view.chips == [up, aside]


def test_a_wave_bows_away_from_the_middle_of_the_model():
    """There is less in front of it there. At the middle it bows to where the 3D view is from."""
    project = bridge()
    for nodes, way in (((1, 14), -1), ((2, 15), -1), ((7, 20), 1), ((12, 25), 1), ((13, 26), 1)):
        _, aside = designview.build(project, (cross_beam(project, *nodes),)).waves
        assert bow(aside)[1] == pytest.approx([way, 0, 0]), nodes


def test_one_that_nothing_holds_shows_the_whole_strut_it_is_part_of():
    project = bridge()
    view = designview.build(project, (30,))
    assert view.keys == (Key("Up and down, about y", CHOSEN),
                         Key("Sideways, about z: nothing holds it", LOOK, dashed=True))
    up, aside = view.waves
    assert (up.tone, up.chip) == (CHOSEN, "Member 30 · 3.00 m")
    assert ends(up) == at_nodes(project, 32, 33)
    assert (aside.tone, aside.chip) == (LOOK, "33.00 m sideways")
    assert ends(aside) == at_nodes(project, 27, 38)
    # Its crest is higher, but not eleven times: both are to be seen.
    assert bow(aside)[0] == pytest.approx(designview.CREST * math.sqrt(33.0 * 3.0))
    # Its chip isn't at the crest, over the member's own, but towards the end that is farther.
    assert aside.along[aside.at] == pytest.approx(17 / 60) or aside.along[aside.at] == (
        pytest.approx(43 / 60))
    member = np.mean([project.nodes[32], project.nodes[33]], axis=0)
    far = max(aside.base[[0, -1]], key=lambda end: np.linalg.norm(end - member))
    assert np.linalg.norm(aside.base[aside.at] - far) == pytest.approx(33.0 * 17 / 60)


def test_a_free_end_is_what_moves():
    column = model([(0, 0, 0), (0, 0, 3), (0, 0, 6), (0, 0, 9)], [(1, 2), (2, 3), (3, 4)],
                   {1: ALL}, {4: dict(fz=-1e5)})
    view = designview.build(column, (2,))
    assert [key.text for key in view.keys] == ["Along X, about y",
                                               "Along Y, about z: nothing holds it"]
    for wave in view.waves:
        off = np.linalg.norm(wave.curve - wave.base, axis=1)
        foot, top = (0, -1) if wave.base[0][2] < wave.base[-1][2] else (-1, 0)
        assert off[foot] == pytest.approx(0.0) and off[top] == off.max() > 1.0
        assert wave.curve[foot] == pytest.approx([0, 0, 0])
        # a quarter wave, upright at its foot, where it is fixed
        near = 1 if foot == 0 else -2
        assert off[near] < 0.002 * off.max()
        assert wave.at in (0, len(wave.along) - 1)  # so the chip stands at the top
    assert [wave.chip for wave in view.waves] == ["Member 2 · 9.00 m × 2 along X",
                                                  "9.00 m × 2 along Y"]


def test_a_length_that_was_typed_stands_about_the_member():
    typed = {30: MemberDesign(length_z=4.72), 31: MemberDesign(length_z=0.0, k_y=0.8)}
    project = bridge(typed=typed)
    view = designview.build(project, (30,))
    assert view.keys[1] == Key("Sideways, about z: typed", CHOSEN, dashed=True)
    wave = view.waves[1]
    assert (wave.tone, wave.chip) == (CHOSEN, "4.72 m sideways")
    assert np.linalg.norm(wave.base[-1] - wave.base[0]) == pytest.approx(4.72)
    assert wave.base.mean(axis=0) == pytest.approx(
        np.mean([project.nodes[32], project.nodes[33]], axis=0))
    # Held all along, it doesn't buckle that way: there is no wave, and the card says why.
    view = designview.build(project, (31,))
    assert view.keys[1] == Key("Sideways, about z: held all along", PLAIN, dashed=True)
    assert [wave.chip for wave in view.waves] == ["Member 31 · 3.00 m × 0.8"]
    # One typed as long as what was found is drawn where that is.
    same = bridge(typed={30: MemberDesign(length_z=33.0)})
    assert ends(designview.build(same, (30,)).waves[1]) == at_nodes(same, 27, 38)


def test_a_member_whose_length_cannot_be_told_has_no_wave():
    floating = model([(0, 0, 0), (3, 0, 0)], [(1, 2)], {}, {})
    view = designview.build(floating, (1,))
    assert view.waves == () and [key.tone for key in view.keys] == [LOOK, LOOK]
    assert not view.named
    floating.set_member_design(1, MemberDesign(length_y=3.0, k_z=1.0))
    view = designview.build(replace(floating), (1,))
    assert [wave.chip for wave in view.waves] == ["Member 1 · 3.00 m", "3.00 m sideways"]


def test_the_axes_of_an_angle_are_its_principal_ones():
    view = designview.build(with_code(templates.transmission_tower()), (1,))
    assert [key.text for key in view.keys] == ["About u", "About v"]
    assert [wave.chip for wave in view.waves] == ["Member 1 · 3.05 m", "3.05 m about v"]


def test_a_strut_in_pieces_that_bend_a_little_goes_through_its_nodes():
    nodes = [(0, 0, 0), (4, 0, 0.02), (8, 0, 0.02), (12, 0, 0)]
    project = model(nodes, [(1, 2), (2, 3), (3, 4)], {1: ALL[:3], 4: ("uy", "uz")}, {})
    wave = designview.build(project, (2,)).waves[1]
    assert ends(wave) == at_nodes(project, 1, 4)
    for node in nodes:
        assert np.linalg.norm(wave.base - node, axis=1).min() < 1e-9


# ---- several members -------------------------------------------------------------------------

def test_members_of_one_strut_share_its_wave():
    view = designview.build(bridge(), CHORDS)
    assert view.title == "Buckling lengths · 22 members"
    assert view.keys == (Key("Up and down, about y", CHOSEN),
                         Key("Sideways, about z: nothing holds them", LOOK, dashed=True))
    assert [wave.tone for wave in view.waves] == [CHOSEN] * 22 + [LOOK] * 2
    assert view.chips == [] and not view.named  # a chip to each would hide them
    # the two of the top chords bow apart, away from the middle of the bridge
    left, right = (bow(wave)[1] for wave in view.waves[-2:])
    assert left == pytest.approx(-right)
    mixed = designview.build(bridge(), (30, 101))
    assert mixed.keys[1].text == "Sideways, about z: nothing holds 1 of them"
    assert mixed.keys[1].tone == LOOK


def test_members_with_other_axes_or_ways():
    """A column and a beam: they move other ways about each axis, so only the axis is named."""
    project = model([(0, 0, 0), (0, 0, 3), (5, 0, 3)], [(1, 2), (2, 3)],
                    {1: ALL, 3: ALL}, {})
    assert [key.text for key in designview.build(project, (1, 2)).keys] == ["About y", "About z"]


def test_of_very_many_waves_the_longest_are_drawn():
    count = designview.MOST_WAVES
    nodes = [(3.0 * k, y, 0.0) for k in range(count) for y in (0.0, 2.0 + 0.01 * k)]
    project = Project()
    for name, its in strut().materials.items():
        project.add_material(name, its)
    for name, its in strut().sections.items():
        project.add_section(name, its)
    for k, xyz in enumerate(nodes, 1):
        project.add_node(k, xyz)
        project.add_support(k, ALL)
    for k in range(count):
        project.add_member(k + 1, MemberDef(2 * k + 1, 2 * k + 2, "IPE 300", "Steel"))
    view = designview.build(project, tuple(project.members))
    assert len(view.waves) == count
    assert view.keys[-1] == Key(f"The {count} longest are drawn", PLAIN)
    lengths = [np.linalg.norm(wave.base[-1] - wave.base[0]) for wave in view.waves]
    assert min(lengths) == pytest.approx(2.0 + 0.01 * (count // 2))


# ---- how they are drawn ------------------------------------------------------------------------

def test_a_dashed_wave_is_drawn_in_pieces_of_its_curve():
    up, aside = designview.build(bridge(), (30,)).waves
    whole, = up.strokes
    assert whole is up.curve
    assert len(aside.strokes) == aside.dashes == round(designview.DASHES * 33 / 36)
    for stroke in aside.strokes:
        assert stroke.shape == (9, 3)
        # on the curve, but for the straight line between two of its points
        off = np.linalg.norm(aside.curve[None] - stroke[:, None], axis=2).min(axis=1)
        assert off.max() < 0.5
    x = [stroke[[0, -1], 0] for stroke in aside.strokes]
    gaps = [abs(b[0] - a[1]) for a, b in zip(x, x[1:], strict=False)]
    dashes = [abs(b - a) for a, b in x]
    assert max(gaps) < min(dashes)


def test_selecting_what_is_not_there_is_the_overview():
    assert designview.build(bridge(), (999,)).title == "Design data"


def test_lengths_in_the_units_of_the_project():
    project = templates.office_frame()
    project.set_design(Design("aisc-lrfd"))
    units.use(project.units)
    view = designview.build(project, (21,))
    assert [wave.chip for wave in view.waves] == ["Member 21 · 30.00 ft up and down",
                                                  "10.00 ft sideways"]

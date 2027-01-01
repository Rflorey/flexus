"""What a frame's leaning adds to the forces in it (flexus.fea.analyses.second_order), against
closed forms, against a solver for large moves (large_moves.py) and against the same frames with
every member cut into eight."""

import math
from dataclasses import replace
from itertools import pairwise

import numpy as np
import pytest
import scipy.linalg
import scipy.sparse as sp

from flexus import Model, Section
from flexus.core import jobs, linalg
from flexus.fea import assembly
from flexus.fea.analyses import second_order as module
from flexus.fea.analyses.bowing import Beams
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.analyses.drawn import Drawn
from flexus.fea.elements import beam as element

import test_sway
from large_moves import Plane
from test_sway import FIXED, HEB, IPE, PINNED, STEEL, Frame, storeys

ONE = np.ones((1, 1))
FLAT = ("uy", "rx", "rz")  # what holds a node in the X-Z plane


def analysed(model, times=1.0, along=None, factors=ONE, planar=False, **how):
    """The CaseResults of a model, and its SecondOrder. ``along`` (2, combinations) of what presses
    down pushes sideways too."""
    cases = solve_cases([model])
    return cases, module.second_order(
        Drawn(model, cases, planar), np.asarray(factors, dtype=float), times,
        sideways=None if along is None else along[:, None], **how)


def second_order(model, times=1.0, along=None, factors=ONE, planar=False, **how):
    """What acts on the start of each beam as the model leans, (beams, 6, combinations), the first
    set of it where a combination has two, and whether it stands."""
    cases, found = analysed(model, times, along, factors, planar, **how)
    first = np.flatnonzero(np.diff(found.of, prepend=-1))
    return cases.ends[:, :6] @ np.asarray(factors, dtype=float) + found.starts[..., first], (
        found.stands)


def stands(model, times, planar=False):
    return bool(second_order(model, times, planar=planar)[1][0])


def all_at_once(model, times=1.0):
    """What acts on the start of each beam, (beams, 6): from the whole of the model's equations at
    once, with every released end an unknown of its own."""
    cases = solve_cases([model])
    K, _, ids = model.assemble()
    ends = assembly.released_ends(model, False)
    axial = dict(zip(cases.beam_ids, times * cases.axial[:, 0], strict=True))
    G = assembly.assemble_geometric(model, axial, ids, ends)
    whole = (sp.block_diag([K, ends.stiffness]) if ends.beams else K) + G
    size, dofs = whole.shape[0], K.shape[0]
    push, free = np.zeros(size), np.ones(size, dtype=bool)
    push[:dofs] = assembly.load_vector(model, ids)
    free[:dofs] = ~assembly.constrained(model, ids)
    u = np.zeros(size)
    u[free] = linalg.solve(whole.tocsr()[free][:, free].tocsc(), push[free])
    index, found = {node: at for at, node in enumerate(ids)}, []
    for beam in model.beams.values():
        k, _, own, T, L = assembly.local_element(model, beam)
        moved, moves = u[assembly.beam_dofs(beam, index)], ends.moves.get(beam.id)
        if moves is None:
            shape = T @ moved
        else:
            first = dofs + ends.first[beam.id]
            shape = moves @ np.r_[moved, u[first:first + moves.shape[1] - 12]]
        section = beam.section
        g = element.geometric_stiffness(axial[beam.id], section.A, section.Iy, section.Iz, L)
        found.append((k @ (T @ moved) - own + g @ shape)[:6])
    return np.array(found)


def post(P, H=1e3, L=5.0, leaning=()):
    """A post that is free at its top, with ``P`` down on it and ``H`` along X. Posts that are
    pinned at both ends, with the loads ``leaning`` on them, are tied to its top, one to the
    next, and held along Y."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, L))
    model.add_beam(1, 1, 2, STEEL, HEB)
    model.fix(1)
    model.add_load(2, fx=H, fz=-P)
    for n, load in enumerate(leaning, 1):
        foot, top = 2 * n + 1, 2 * n + 2
        model.add_node(foot, (4.0 * n, 0, 0))
        model.add_node(top, (4.0 * n, 0, L))
        model.add_beam(foot, foot, top, STEEL, HEB, releases=("ry1", "rz1", "ry2", "rz2"))
        model.add_beam(top, top - 2, top, STEEL, HEB, releases=("ry1",))
        model.fix(foot)
        model.fix(top, ("uy",))
        model.add_load(top, fz=-load)
    return model


BENDS = STEEL.E * HEB.Iz  # a post along Z bends about its z as its top goes along X
EULER = math.pi**2 * BENDS / (4 * 5.0**2)


# ---- against closed forms ----------------------------------------------------------------

@pytest.mark.parametrize("part, within", [(0.05, 1e-5), (0.6, 2e-5), (0.9, 3e-4), (-1.0, 2e-5)])
def test_a_post_that_is_pushed_at_its_top(part, within):
    """H tan(kL) / k at its foot, or H tanh(kL) / k where it is pulled."""
    k = math.sqrt(abs(part) * EULER / BENDS)
    (ends,), stands = second_order(post(part * EULER))
    exact = 1e3 * (math.tan(5 * k) if part > 0 else math.tanh(5 * k)) / k
    assert stands.all()
    assert math.hypot(ends[4, 0], ends[5, 0]) == pytest.approx(exact, rel=within)
    # What it carries down stays what it is, and its shear goes with its moment, which ends at 0.
    assert ends[0, 0] == pytest.approx(part * EULER) and ends[4, 0] == pytest.approx(0, abs=1e-6)
    assert 5 * abs(ends[1, 0]) == pytest.approx(abs(ends[5, 0]), rel=1e-5)


def test_the_softer_a_frame_the_more_it_leans():
    """``times`` of a load on a frame does what that many loads do to it, but for their size."""
    (soft,), _ = second_order(post(0.2 * EULER), times=1.6)
    (heavy,), _ = second_order(post(0.32 * EULER))
    assert soft[5] == pytest.approx(heavy[5], rel=1e-5) and soft[0] == pytest.approx(heavy[0] / 1.6)


def test_a_post_that_has_lost_some_of_its_stiffness_in_bending():
    """As one does of which some yields: by a part of that which goes with what squeezes it."""
    asked = []

    def left(squeezed):
        asked.append(squeezed)
        return np.where(squeezed > 0.2 * EULER, 0.6, 1.0)

    for part, has in ((0.1, 1.0), (0.3, 0.6)):
        (ends,), stands = second_order(post(part * EULER), left=left)
        k = math.sqrt(part * EULER / BENDS / has)
        assert stands.all() and asked[-1] == pytest.approx(part * EULER)
        assert math.hypot(ends[4, 0], ends[5, 0]) == pytest.approx(1e3 * math.tan(5 * k) / k,
                                                                   rel=2e-5)
    assert stands_with(0.59, left) and not stands_with(0.61, left)


def stands_with(part, left):
    """Whether a post does under ``part`` of what buckles it, with what it has ``left``."""
    return bool(second_order(post(part * EULER), left=left)[1][0])


def test_a_post_leans_as_far_whatever_holds_it_on_its_way():
    """What holds a member between its ends holds it from bowing by itself. The frame that goes
    sideways bends all of it just the same."""
    (free,), _ = second_order(post(0.6 * EULER))
    for within in (0.98, 0.5, 0.0):
        (held,), stands = second_order(post(0.6 * EULER), within=np.full((1, 2), within))
        assert stands.all() and held == pytest.approx(free, rel=1e-9, abs=1e-6)
    assert not second_order(post(1.01 * EULER), within=np.zeros((1, 2)))[1].any()


def test_what_leans_on_a_post_pushes_it_over_too():
    """Posts that are pinned at both ends hold nothing upright. By statics, one that carries P
    pushes the top on by P / L of how far it has gone, as the one that is held at its foot has to
    hold it back."""
    own, others = 0.1 * EULER, (0.1 * EULER, 0.2 * EULER)
    (ends, *_), stands = second_order(post(own, leaning=others))
    k = math.sqrt(own / BENDS)
    holds, pushes = own * k / (math.tan(5 * k) - 5 * k), sum(others) / 5
    exact = (1e3 + pushes * 1e3 / (holds - pushes)) * math.tan(5 * k) / k
    assert stands.all() and exact > 1.5 * 5e3
    assert abs(ends[5, 0]) == pytest.approx(exact, rel=1e-4)
    # With loads on them alone it would be pushed over all the same.
    assert second_order(post(0.0, leaning=(0.0, 0.8 * EULER)))[1].all()
    assert not second_order(post(0.0, leaning=(0.0, 1.3 * EULER)))[1].any()


def test_a_post_that_carries_more_than_it_can_does_not_stand():
    # Whether something pushes it sideways or not, though then an analysis has nothing to show it.
    for H in (0.0, 1.0):
        for part, stands in ((0.999, True), (1.001, False)):
            assert second_order(post(part * EULER, H=H))[1].tolist() == [stands]
    ends, _ = second_order(post(1.02 * EULER))
    assert abs(ends[0, 5, 0]) == pytest.approx(5e3)  # what the post as it was drawn has


@pytest.mark.parametrize("up", [True, False])
@pytest.mark.parametrize("base, top, exact", [(PINNED, ("rx", "ry", "rz"), 3.4766),
                                              (FIXED, ("rz",), 7.8373)])
def test_a_post_stands_under_its_own_weight_up_to_what_buckles_it(base, top, exact, up):
    """A load that is spread along it, of so many E I / L² in all, on a post on a pin whose top
    moves without turning and on a mast, from Bessel functions. As much at the top would buckle
    either under 2.4674."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 5))
    model.add_beam(1, *((1, 2) if up else (2, 1)), STEEL, HEB)
    model.fix(1, base)
    model.fix(2, top)
    model.add_uniform_load(1, 0, 0, -exact * BENDS / 5**2 / 5, local=False)
    assert stands(model, 0.999) and not stands(model, 1.001)


def test_each_combination_leans_by_itself():
    """One that pulls, one that pushes, one that is too much and one without any load at all."""
    model = post(0.3 * EULER)
    together, stands = second_order(model, factors=[[-1.0, 1.0, 4.0, 0.0, 0.5]])
    assert stands.tolist() == [True, True, False, True, True]
    for k, factor in enumerate((-1.0, 1.0, 4.0, 0.0, 0.5)):
        alone, _ = second_order(model, factors=[[factor]])
        assert together[:, :, k] == pytest.approx(alone[:, :, 0], rel=1e-6, abs=1e-3)
    first = np.array([-1.0, 1.0, 4.0, 0.0, 0.5]) * 5e3
    ratios = np.abs(together[0, 5]) / np.maximum(np.abs(first), 1)
    assert ratios[0] < 1 < ratios[4] < ratios[1] and ratios[2] == pytest.approx(1)


def level(length=6.0, squeezed=0.0, across=-10e3, releases=()):
    """A beam of HEB along X on pins, ``squeezed`` between them, with a load of ``across`` on it."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (length, 0, 0))
    model.add_beam(1, 1, 2, STEEL, HEB, releases=releases)
    model.fix(1, ("ux", "uy", "uz", "rx"))
    model.fix(2, ("uy", "uz"))
    model.add_load(2, fx=-squeezed)
    model.add_uniform_load(1, wz=across)
    return model


def test_a_beam_that_is_squeezed_has_more_shear_where_it_starts():
    """It bows, and what squeezes it is across its slope there: w tan(kL/2) / k in all. None of
    that is in the shear that goes with its moments, which are 0 at both ends."""
    squeezed = 0.4 * math.pi**2 * STEEL.E * HEB.Iy / 6**2
    cases, found = analysed(level(squeezed=squeezed))
    k = math.sqrt(squeezed / (STEEL.E * HEB.Iy))
    assert (cases.ends[0, 2] + found.starts[0, 2])[0] == pytest.approx(30e3)
    assert found.shears[0, 1, 0] == pytest.approx(10e3 * math.tan(3 * k) / k - 30e3, rel=1e-3)
    assert found.shears[0, 0, 0] == pytest.approx(0, abs=1e-6)
    assert analysed(level(squeezed=squeezed), within=np.array([[1.0, 0.0]]))[1].shears[
        0, 1, 0] == pytest.approx(found.shears[0, 1, 0])


def test_a_load_bows_a_beam_less_that_something_holds_on_its_way():
    """Something that isn't in the model. What squeezes it is across its slope by as much less as
    goes with the square of how much of it can bow, and it bows as if so much less squeezed it."""
    squeezed = 0.4 * math.pi**2 * STEEL.E * HEB.Iy / 6**2

    def shear(within, squeezed=squeezed):
        model = level(squeezed=squeezed, releases=("ry1", "ry2"))
        for node in (1, 2):
            model.fix(node, ("ry", "rz"))
        return analysed(model, within=np.array([[within, 1.0]]))[1].shears[0, 1, 0]

    k = math.sqrt(squeezed / (STEEL.E * HEB.Iy))
    assert shear(1.0) == pytest.approx(10e3 * math.tan(3 * k) / k - 30e3, rel=1e-3)
    assert shear(0.5) == pytest.approx(shear(1.0, squeezed / 4), rel=1e-6)
    assert shear(0.0) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("part", [0.0, 0.3, 0.6, -2.0])
def test_a_strut_that_sags_is_easier_to_squeeze_than_a_straight_one(part):
    """It bows further as it is squeezed. Of its stiffness E A / L there is left
    1 / (1 + a² / (2 r² (1 - part)³)) if it bows by ``a`` with nothing squeezing it, ``part`` being
    how much of what buckles it does: from the work that it takes, for a bow that is half of a
    sine."""
    length, EI = 12.0, STEEL.E * HEB.Iy
    euler = math.pi**2 * EI / length**2
    for across in (5e3, 20e3):
        bow = 4 * across * length**4 / math.pi**5 / EI
        model = level(length, part * euler, across=-across, releases=("ry1", "ry2"))
        for node in (1, 2):
            model.fix(node, ("ry", "rz"))
        frame = Drawn(model, solve_cases([model]), False)
        (found,), = module.sagging(frame, ONE)
        assert found == pytest.approx(
            1 / (1 + bow**2 * HEB.A / HEB.Iy / 2 / (1 - part)**3), rel=0.01)
        assert 0.02 < found < 1
        # Not where something holds it on its way, nor if nothing bends it.
        (held,), = module.sagging(frame, ONE, within=np.array([[0.0, 1.0]]))
        assert held == pytest.approx(1)
    straight = Drawn(level(squeezed=0.3 * euler, across=0.0), solve_cases(
        [level(squeezed=0.3 * euler, across=0.0)]), False)
    assert module.sagging(straight, ONE) == pytest.approx(1)


def test_a_post_that_is_pulled_has_most_of_its_moment_near_its_foot():
    """So the shear there is what pushes it, all of it, and not its moment over its length."""
    cases, found = analysed(post(-3 * EULER))
    mean = abs(cases.ends[0, 1, 0] + found.starts[0, 1, 0])
    k = math.sqrt(3 * EULER / BENDS)
    assert mean == pytest.approx(1e3 * math.tanh(5 * k) / (5 * k), rel=5e-4)
    assert mean + found.shears[0, 0, 0] == pytest.approx(1e3, rel=1e-3)


def test_a_strut_does_not_bow_beyond_its_own_buckling():
    """That is for the check of the member. The frame doesn't fall for it."""
    euler = math.pi**2 * STEEL.E * HEB.Iz / 6**2
    for squeezed in (0.99 * euler, 1.5 * euler, 20 * euler):
        cases, found = analysed(level(squeezed=squeezed, across=0.0))
        assert found.stands.all()
        assert cases.ends[0, 0, 0] == pytest.approx(squeezed)
        assert np.abs(found.starts).max() < 1e-6 * squeezed


def flat_bar(H, pieces=1, weight=1.0):
    """A portal that is pushed by ``H``, braced by a flat bar on edge, 100 by 10 mm and 7.2 m long,
    that turns freely at its ends and sags under ``weight`` times its own weight. Cut into
    ``pieces``, it is held sideways where those meet."""
    model, bar = Model(), Section(1e-3, 0.01 * 0.1**3 / 12, 0.1 * 0.01**3 / 12, 3.3e-8, 5e-3, 0.05)
    for n, x, z in ((1, 0, 0), (2, 0, 4), (3, 6, 4), (4, 6, 0)):
        model.add_node(n, (x, 0, z))
    for n, (start, end, section) in enumerate(((1, 2, HEB), (4, 3, HEB), (2, 3, IPE))):
        model.add_beam(n, start, end, STEEL, section)
    along = [1, *range(11, 10 + pieces), 3]
    for k, n in enumerate(along[1:-1], 1):
        model.add_node(n, (6 * k / pieces, 0, 4 * k / pieces))
        model.fix(n, FLAT)
    for k, ends in enumerate(pairwise(along)):
        model.add_beam(3 + k, *ends, STEEL, bar, releases=(
            *("ry1", "rz1")[:2 * (k == 0)], *("ry2", "rz2")[:2 * (k == pieces - 1)]))
        model.add_uniform_load(3 + k, 0, 0, -77 * weight, local=False)
    for n in (1, 4):
        model.fix(n)
    for n, along_x in ((2, -H), (3, 0)):
        model.fix(n, ("uy",))
        model.add_load(n, fx=along_x, fz=-1e5)
    return model


def test_what_is_worth_looking_at_in_a_beam():
    """A strain of 0.0001, or a tenth of that at which the beam buckles between its ends."""
    least = module.worth(drawn(post(1e5, 0.0, leaning=(2e5,))))
    assert least.shape == (3, 1) and least[0, 0] == 1e-4
    slender = replace(HEB, Iy=HEB.Iy / 100, Iz=HEB.Iz / 100)
    model = post(1e5, 0.0)
    model.beams[1].section = slender
    slim = module.worth(drawn(model))
    assert slim[0, 0] < 1e-5 and slim == pytest.approx(0.1 * Beams(drawn(model)).buckling)


def test_analyses_that_were_worked_out_apart_are_joined():
    """Those of a frame along further ways are worked out after the ones that it had, and each is
    put where it belongs among all of them, with its sets of forces."""
    frame, of = drawn(post(2e5, 0.0, leaning=(2e5,))), np.zeros(3, dtype=int)
    along = np.array([[0.002, -0.002, 0.0], [0.0, 0.0, 0.002]])[:, None]
    whole = module.second_order(frame, ONE, 1.0, of, along)
    parts = (module.second_order(frame, ONE, 1.0, of[:2], along[..., [0, 2]]),
             module.second_order(frame, ONE, 1.0, of[:1], along[..., [1]]))
    found = module.joined(parts, ([0, 2], [1]))
    assert found.stands.tolist() == whole.stands.tolist() and whole.stands.all()
    assert found.of.tolist() == whole.of.tolist()
    for its, wanted in zip(found[:3], whole[:3], strict=True):
        assert its.shape == wanted.shape and its == pytest.approx(wanted, rel=1e-9, abs=1e-6)


def test_a_very_slender_strut_settles_as_closely_as_a_stocky_one(monkeypatch):
    """A column with pins at both ends, whose top only a flat bar holds: 100 by 12 mm, 3 m long,
    lying flat, so that it sags under its own weight. It buckles at a strain of 0.00001, which the
    turns have to settle well within for the frame to give way where it does."""
    column = Section(A=123e-4, Iy=22200e-8, Iz=7240e-8, J=91e-8)
    bar = Section(A=12e-4, Iy=100 * 12**3 / 12 * 1e-12, Iz=12 * 100**3 / 12 * 1e-12, J=5.8e-8)

    def held(load):
        model = Model()
        for n, x, z in ((1, 0, 0), (2, 0, 3.6), (3, 3, 3.6)):
            model.add_node(n, (x, 0, z))
        for n, section in ((1, column), (2, bar)):
            model.add_beam(n, n, n + 1, STEEL, section, releases=("ry1", "rz1", "ry2", "rz2"))
        model.add_uniform_load(2, 0, 0, -77e3 * bar.A, local=False)
        model.fix(1)
        model.fix(2, ("uy", "rx", "ry", "rz"))
        model.fix(3)
        model.add_load(2, fx=0.02 * load, fz=-load)
        return model

    def most():
        low, high = 0.0, 2e5
        for _ in range(12):
            middle = (low + high) / 2
            low, high = (middle, high) if stands(held(middle), 1.25) else (low, middle)
        return low

    found = most()
    monkeypatch.setattr(module, "STRAIN", 1e-9)
    assert found == pytest.approx(most(), rel=0.01)
    assert 20 * math.pi**2 * 210e9 * bar.Iy / 3**2 < found < 1e5  # not for the bar's own buckling


def test_a_flat_bar_on_edge_gives_way_in_its_stiff_plane_alone():
    """Sideways 0.3 kN would buckle it, which is for its own check, and it stays straight. In its
    stiff plane it sags, and so gives way as it is squeezed: by as much as one that is cut into
    pieces that are held sideways."""
    for H, weight, sets in ((1e4, 1.0, 1), (3e4, 4.0, 2)):
        whole, cut = (squeezes(flat_bar(H, pieces, weight)) for pieces in (1, 8))
        assert len(whole) == sets and whole == pytest.approx(cut, rel=2e-3)
    # It is squeezed by more than what buckles it in that plane too, if it stays as it was drawn.
    # Then the columns take what it gives way to.
    found = [squeezes(flat_bar(H)) for H in (5e4, 1e5, 2e5)]
    assert min(found[0]) > 0.8 * 33.2e3 and [max(each) / min(each) for each in found] == (
        pytest.approx([1.65, 3.0, 5.2], rel=0.02))


def squeezes(model):
    """What squeezes the fourth beam of a model at its start, in each set of its forces."""
    cases, found = analysed(model)
    assert found.stands.all()
    return (cases.ends[3, 0, 0] + found.starts[3, 0]).tolist()


def test_what_a_beam_pulls_is_found_in_a_few_turns_from_anywhere():
    """Stocky or slender, as stiff one way as the other or a flat bar, with and without loads and
    turned ends, and squeezed by far more than what buckles it by itself."""
    rng, model, size = np.random.default_rng(4), Model(), 90
    for k in range(size):
        r, flat = 10**rng.uniform(-2, -1), rng.choice([1, 10**rng.uniform(-2, 0)])
        A, L = 10**rng.uniform(-3, -2), r * math.sqrt(flat) * 10**rng.uniform(1.5, 2.8)
        for n, x in ((2 * k, 0), (2 * k + 1, L)):
            model.add_node(n, (x, 20.0 * k, 0))
            model.fix(n, FIXED if not x else FIXED[1:])
        model.add_beam(k, 2 * k, 2 * k + 1, STEEL, Section(A, A * r**2, flat * A * r**2, A * r**2,
                                                           2 * r, 2 * r), roll=rng.uniform(0, 2),
                       releases=("ry1", "rz1", "ry2", "rz2")[:2 * (2 - k % 3)])
        model.add_uniform_load(k, 0, 0, -77e3 * A * (k % 4), local=False)
    beams, most = Beams(drawn(model), 1.25), 0
    euler = (math.pi**2 / beams._slender.reshape(size, 2)).min(axis=1)[:, None]
    pinned = (np.arange(size) % 3 == 0)[:, None]
    for _ in range(40):
        ends = rng.uniform(-0.01, 0.01, (2 * size, 1, 4)) * rng.integers(0, 2, (2 * size, 1, 4))
        straight = -euler * np.where(pinned, 10**rng.uniform(-2, 2.5, (size, 1)),
                                     rng.uniform(-3, 1.2, (size, 1)))
        pulls = straight * rng.integers(0, 2, (size, 1)) * rng.uniform(0, 1.2, (size, 1))
        for turns in range(12):
            bowed = beams.bowed(np.stack([-pulls, -pulls]), beams.across[:, [0]])
            bent = beams.bent(bowed, ends)
            off = straight + beams.stiff * bent.short - pulls
            if beams.fit(off):
                most = max(most, turns)
                break
            pulls = beams.pull(bowed, bent, pulls, off)
        assert beams.fit(off) and beams.hold(bowed)
    assert most <= 5


@pytest.mark.parametrize("high, heavy", [(1.5, 1.0), (3.0, 3.0), (4.0, 2.0), (6.0, 2.0)])
def test_two_flat_struts_that_sag_give_way_where_they_should(high, heavy):
    """Squeezed by the part n of what buckles it, one that bows by b with nothing squeezing it does
    so by b / (1 - n), and is shorter for that. So two of them that lean on each other get flatter,
    and carry the most at some n. No load beyond that finds them at rest again."""
    A, I, L, H = 1.7169e-3, 2.5692e-6, math.hypot(10, high), heavy * 77e3 * 1.7169e-3
    tube, euler = Section(A, I, I, 2 * I, 0.057, 0.057), math.pi**2 * STEEL.E * I / L**2
    n = np.linspace(0, 1, 2000, endpoint=False)
    bows = 4 * H * 10 / L * L**4 / (math.pi**5 * STEEL.E * I) / (1 - n)
    left = np.maximum(L * (1 - n * euler / (STEEL.E * A) - (math.pi * bows / (2 * L))**2), 10)
    most = (2 * n * euler * np.sqrt(left**2 - 100) / left).max()

    def struts(load):
        model = Model()
        for node, x in ((1, -10), (2, 10), (3, 0)):
            model.add_node(node, (x, 0, 0 if x else high))
        for node in (1, 2):
            model.fix(node)
            model.add_beam(node, node, 3, STEEL, tube, releases=("ry1", "rz1", "ry2", "rz2"))
            model.add_uniform_load(node, 0, 0, -H, local=False)
        model.fix(3, ("uy", "rx", "ry", "rz"))
        model.add_load(3, fz=-load)
        return model

    for part, stands in ((0.98, True), (1.02, False), (1.3, False), (4.0, False)):
        assert second_order(struts(part * most - H * L))[1].tolist() == [stands]


# ---- flat roofs and arches ---------------------------------------------------------------

def bars(rise, half=5.0):
    """Two bars on hinges that lean on each other over a span of 10 m, with the load at their top
    that such bars snap through under (von Mises): 2 E A / (3 √3) times the cube of how steep they
    are."""
    model = Frame()
    for start, end in (((0, 0, 0), (half, 0, rise)), ((half, 0, rise), (2 * half, 0, 0))):
        model.member(start, end, HEB, pinned=True)
    for node, (_, _, z) in model.nodes.items():
        model.fix(node, (*FLAT, "ry", *(() if z else ("ux", "uz"))))
    model.add_load(2, fz=-2 * STEEL.E * HEB.A / 3**1.5 * (rise / math.hypot(half, rise))**3)
    return model


@pytest.mark.parametrize("rise", [0.05, 0.3])
def test_two_flat_bars_snap_through_and_no_load_beyond_that_brings_them_up_again(rise):
    """Long before the 5.2 times that they would buckle under with the forces that they have as
    they were drawn. Once they are through they would hang like a rope, which isn't standing."""
    factors = np.array([[0.5, 0.9, 0.99, 1.01, 1.1, 1.5, 2.0, 3.0, 5.0, 5.4]])
    _, found = second_order(bars(rise), factors=factors, planar=True)
    assert found.tolist() == [True] * 3 + [False] * 7


def arch(high, pieces=16, span=30.0):
    """A sine wave of an arch on hinges that is 2 ``high`` times as high as its section's radius of
    gyration, in its plane, with a sine wave of a load. The load is what it gives way under if it
    is a flat one: by snapping through if it is lower than √5.5, or else by going over sideways."""
    if high**2 < 5.5:
        most = high + 2 * ((high**2 - 1) / 3)**1.5
    else:
        most = high + 3 * math.sqrt(high**2 - 4)
    radius = math.sqrt(HEB.Iy / HEB.A)
    load = most * 2 * radius * STEEL.E * HEB.Iy * (math.pi / span)**4
    model, wave = Frame(), np.sin(np.pi * np.arange(pieces + 1) / pieces)
    spots = [(span * k / pieces, 0.0, 2 * radius * high * w) for k, w in enumerate(wave)]
    for start, end in zip(spots[:-1], spots[1:], strict=True):
        model.member(start, end, HEB)
    for node, (_, _, z) in model.nodes.items():
        model.fix(node, FLAT if z > 1e-9 else ("ux", "uz", *FLAT))
    for spot, w in zip(spots[1:-1], wave[1:-1], strict=True):
        model.add_load(model.node(*spot), fz=-load * w * span / pieces)
    return model


@pytest.mark.parametrize("high", [1.5, 2.0, 2.6, 4.0])
def test_a_flat_arch_gives_way_where_it_should(high):
    """Within 1.5 %, for being drawn in 16 straight pieces. A buckling analysis has it at up to
    three times that."""
    model = arch(high)
    assert stands(model, 0.985, planar=True) and not stands(model, 1.0, planar=True)


@pytest.mark.parametrize("high, buckles", [(6.0, 1.035), (10.0, 0.96), (20.0, 0.82)])
def test_an_arch_gets_lower_before_it_goes_over_sideways(high, buckles):
    """Which squeezes it harder, so that it goes over sooner than a buckling analysis has it. Its
    load doesn't push it sideways, so nothing in the forces shows that."""
    model = arch(high)
    limit = Plane(model, parts=1).limit()
    assert limit < model.solve_buckling(1, planar=True).load_factors[0] == pytest.approx(
        buckles, abs=0.02)
    assert stands(model, 0.997 * limit, planar=True)
    assert not stands(model, 1.004 * limit, planar=True)


@pytest.mark.parametrize("high, less", [(2.6, 0.3), (2.9, 0.6), (3.3, 0.3)])
def test_a_flat_arch_stands_under_no_load_beyond_what_it_holds(high, less):
    """One with ``less`` on its right half snaps through to where it hangs like a rope, which would
    hold any load. The step that puts a load on may not jump there."""
    model, wave = arch(high, pieces=8), np.sin(np.pi * np.arange(1, 8) / 8)
    for node, w in zip(range(2, 9), wave, strict=True):
        load = model._nodal_loads.pop(node)[2] / w
        model.add_load(node, fz=load * (1 if node < 5 else less))
    parts = [0.5, 0.98, 1.02, 1.1, 1.2, 1.35, 1.5, 1.65, 1.8, 2.0, 3.0, 5.0]
    limit = Plane(model, parts=1).limit()
    _, found = second_order(model, factors=[limit * np.array(parts)], planar=True)
    assert found.tolist() == [True] * 2 + [False] * 10


def test_a_beam_does_not_hang_like_a_rope():
    """One that is drawn in two pieces between supports that don't give pulls on them as it sags,
    and has less of a moment for it. Nobody counts on that, but what it pulls has to be carried,
    so it has both sets of forces."""
    model = Frame(parts=2)
    model.member((0, 0, 0), (6, 0, 0), HEB)
    for end in (0, 6):
        model.fix(model.node(end, 0, 0), ("ux", "uy", "uz", "rx"))
    model.add_load(model.node(3, 0, 0), fz=-2e5)
    cases, found = analysed(model)
    assert found.stands.all() and found.of.tolist() == [0, 0]
    ends = cases.ends[:, :6, [0]] + found.starts
    assert np.abs(ends[1, 4]) == pytest.approx([2e5 * 6 / 4, Plane(model).carries()[1][1] * -1],
                                               rel=1e-4)
    assert ends[:, 0] == pytest.approx(np.array([[0, -6e4]] * 2), rel=0.01, abs=1e-3)


@pytest.mark.parametrize("load", [3e4, 6e4, 9e4])
def test_the_tie_of_flat_rafters_pulls_harder_as_they_get_flatter(load):
    """By the solver for large moves. What squeezes the rafters or bends them comes out highest in
    one step, and what pulls the tie, which nothing else shows, some time after that."""
    model, half, rise = Frame(), 5.5, 0.6
    tie = Section(A=1.2e-3, Iy=4e-7, Iz=4e-7, J=8e-7)
    model.member((0, 0, 0), (half, 0, rise), HEB, pinned=True)
    model.member((half, 0, rise), (2 * half, 0, 0), HEB, pinned=True)
    model.member((0, 0, 0), (2 * half, 0, 0), tie, pinned=True)
    for node, more in ((1, ("ux", "uz")), (2, ()), (3, ("uz",))):
        model.fix(node, (*FLAT, "ry", *more))
    model.add_load(2, fz=-load)
    cases, found = analysed(model, planar=True)
    pulls = Plane(model).carries()[0]
    assert found.stands.all() and pulls[2] > 1.05 * -cases.ends[2, 0, 0]
    assert -(cases.ends[2, 0, 0] + found.starts[2, 0]).min() == pytest.approx(pulls[2], rel=6e-3)


@pytest.mark.parametrize("slender", [150, 350, 480])
def test_a_slender_strut_is_squeezed_by_all_that_presses_on_it(slender):
    """However far a load across it bows it, which makes it much shorter between its ends."""
    length = slender * math.sqrt(HEB.Iy / HEB.A)
    euler = math.pi**2 * STEEL.E * HEB.Iy / length**2
    model = level(length, squeezed=0.85 * euler, across=-0.2 * euler / length)
    model.fix(2, ("ry",)), model.fix(1, ("ry",))
    cases, found = analysed(model)
    assert found.stands.all()
    assert cases.ends[0, 0, 0] + found.starts[0, 0] == pytest.approx(0.85 * euler, rel=1e-6)


# ---- against a solver for large moves ----------------------------------------------------

def plane(*spots, foot=("ux", "uz"), sections=(HEB, IPE), load=0.0, along=0.0, push=0.0):
    """A frame through the ``spots`` (x, z) from foot to foot, in their plane, with the outer
    members of the one section and the others of the other. ``load`` is on each of its joints,
    ``along`` of it on each metre of its members, and ``push`` along X at its first joint."""
    model, last = Frame(), len(spots) - 2
    for k, (start, end) in enumerate(zip(spots[:-1], spots[1:], strict=True)):
        model.member((start[0], 0, start[1]), (end[0], 0, end[1]), sections[0 < k < last])
    for node, (_, _, z) in model.nodes.items():
        model.fix(node, (*FLAT, *foot) if z == 0 else FLAT)
        if z:
            model.add_load(node, fz=-load)
    for beam in model.beams:
        model.add_uniform_load(beam, wz=-along, local=False)
    model.add_load(2, fx=push)
    return model


PORTAL = (0, 0), (0, 5), (8, 5), (8, 0)


@pytest.mark.parametrize("make, most, high", [
    (lambda: plane(*PORTAL, load=9e5, push=6e3), 1.59, 0.01),
    (lambda: plane(*PORTAL, along=3e5, sections=(HEB, HEB), push=3e3), 0.653, 0.01),
    (lambda: plane(*PORTAL, foot=("ux", "uz", "ry"), load=2e6, along=2e4, push=2e4), 2.71, 0.015),
    (lambda: plane((0, 0), (0, 4), (6, 5), (12, 4), (12, 0), along=6e4, sections=(HEB, HEB)),
     3.68, 0.025),
    (lambda: plane((0, 0), (2, 5), (8, 5), (10, 0), load=5e5, along=2e4, push=5e3), 9.95, 0.025),
    (lambda: plane((0, 0), (5, 2), (10, 3), (15, 2), (20, 0), load=3e5, sections=(HEB, HEB),
                   push=1e4), 4.05, 0.005)],
    ids=["portal", "along", "fixed", "gable", "raking", "arch"])
def test_a_frame_leans_as_a_solver_for_large_moves_has_it(make, most, high):
    """It stands under ``most`` times its loads. That is no more than it carries, and most of what
    it buckles under. Up to 0.9 of that its moments are at most 0.5 % of the largest too low, and
    ``high`` too high where it has turned a long way."""
    model = make()
    solver = Plane(model)
    assert stands(model, most, planar=True) and not stands(model, 1.01 * most, planar=True)
    assert solver.limit() > 0.998 * most
    assert most > 0.84 * model.solve_buckling(1, planar=True).load_factors[0]
    for part in (0.5, 0.9):
        (ends, _), wanted = second_order(model, factors=[[part * most]], planar=True), np.abs(
            solver.carries(part * most)[1])
        off = (np.hypot(ends[:, 4, 0], ends[:, 5, 0]) - wanted) / wanted.max()
        assert -0.005 < off.min() and off.max() < high


# ---- whether a frame stands --------------------------------------------------------------

def stiff(monkeypatch):
    """Columns that are stiff enough against twisting not to do so before their frame sways."""
    monkeypatch.setattr(test_sway, "HEB", replace(HEB, J=1e-3))


@pytest.mark.parametrize("how", [dict(heights=(4, 8)), dict(heights=(4,), pinned=True),
                                 dict(heights=(4,), base=PINNED)])
def test_a_frame_stands_up_to_the_load_that_it_buckles_under(how, monkeypatch):
    """One whose loads only press on its columns, which they shorten alike."""
    stiff(monkeypatch)
    factor = storeys(parts=4, load=3e5, **how).solve_buckling(1).load_factors[0]
    model = storeys(load=3e5, **how)
    assert stands(model, 0.998 * factor) and not stands(model, 1.002 * factor)


def braced(parts=1, both=True):
    """A storey whose columns are held upright by pinned braces, one way or ``both`` ways."""
    made = storeys((4,), load=1e6, parts=parts)
    across = [[(0, y), (6, y)] for y in (0, 5)] + [[(x, 0), (x, 5)] for x in (0, 6)]
    for start, end in across + [pair[::-1] for pair in across if both]:
        made.member((*start, 0), (*end, 4), Section(A=2e-3, Iy=4e-6, Iz=4e-6, J=8e-6), pinned=True)
    return made


def modes_of_braced(both):
    """The first factor under which one of its braces buckles by itself, by an analysis of its
    buckling, and the first under which anything else does. Two braces that cross have no node in
    common, as each is in five parts."""
    fine = braced(5, both)
    modes, ids = fine.solve_buckling(40), fine.assemble()[2]
    joints = [6 * ids.index(fine.node(x, y, 4)) + way for x in (0, 6) for y in (0, 5)
              for way in range(6)]
    moves = np.abs(modes.shapes[joints]).max(axis=0) > 1e-6
    return modes.load_factors[~moves][0], modes.load_factors[moves][0]


def test_a_pinned_brace_that_buckles_by_itself_is_left_to_its_own_check(monkeypatch):
    """The nodes that it is between don't move for it. The frame stands up to the first load that
    buckles something else."""
    stiff(monkeypatch)
    braces, other = modes_of_braced(both=True)
    assert other > 7 * braces and stands(braced(), 1.1 * braces)
    assert stands(braced(), 0.995 * other) and not stands(braced(), 1.005 * other)


def test_a_frame_that_is_braced_one_way_leans_as_its_columns_get_shorter(monkeypatch):
    """That puts more on them than they have as it is drawn, so it stands up to less than what
    buckles it by those forces, and up to just what does by those that it ends with."""
    stiff(monkeypatch)
    model, most = braced(both=False), 0.975 * modes_of_braced(both=False)[1]
    assert stands(model, most) and not stands(model, 1.005 * most)
    ends, _ = second_order(model, most)
    fine = braced(4, both=False)
    K, _, ids = fine.assemble()
    released = assembly.released_ends(fine, False)
    G = assembly.assemble_geometric(
        fine, dict(zip(fine.beams, np.repeat(-ends[:, 0, 0], 4), strict=True)), ids, released)
    free = np.r_[~assembly.constrained(fine, ids), np.ones(released.count, dtype=bool)]
    K, G = (whole.toarray()[np.ix_(free, free)] for whole in (
        sp.block_diag([K, released.stiffness]), G))
    buckles = 1 / scipy.linalg.eigh(-G, K, eigvals_only=True)[-1]
    assert buckles == pytest.approx(most, rel=0.005)


def test_which_of_many_combinations_a_frame_stands_under():
    model = arch(8.0)
    limit = Plane(model, parts=1).limit()
    parts = np.array([0.3, 1.2, 0.9, -5.0, 0.0, 1.01, 0.99, 3.0, 0.5])
    _, found = second_order(model, factors=[parts * limit], planar=True)
    assert found.tolist() == (parts < 1).tolist()


def test_a_column_in_two_pieces_stands_in_space():
    """Nothing but its own stiffness against twisting holds the node in its middle from turning
    about it. An element knows nothing of the warping that helps there, so that isn't asked."""
    model = Frame(parts=2)
    model.member((0, 0, 0), (0, 0, 4), IPE)
    model.fix(model.node(0, 0, 0), PINNED)
    model.fix(model.node(0, 0, 4), ("ux", "uy", "rz"))
    twists = STEEL.G * IPE.J * IPE.A / (IPE.Iy + IPE.Iz)
    buckles = math.pi**2 * STEEL.E * IPE.Iz / 4**2
    model.add_load(model.node(0, 0, 4), fz=-buckles)
    assert model.solve_buckling(1).load_factors[0] == pytest.approx(twists / buckles, rel=0.01)
    assert twists < 0.9 * buckles
    assert stands(model, 0.998) and not stands(model, 1.002)


def test_a_beam_that_is_built_in_at_both_ends_leans_nowhere():
    """Nothing in it can move, and yet it bows."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 6))
    model.add_beam(1, 1, 2, STEEL, HEB)
    for node in (1, 2):
        model.fix(node)
    model.add_uniform_load(1, wx=-1e3, wy=2e3)
    cases, found = analysed(model)
    assert found.stands.all() and found.starts == pytest.approx(0, abs=10)
    assert cases.ends[0, 5, 0] == pytest.approx(-2e3 * 6**2 / 12)


# ---- against the same frames cut into parts ----------------------------------------------

def pushed(heights, H, along=0.0, **how):
    """A frame of storeys() with ``H`` along X and half of it along Y at each column, and a load of
    ``along`` on each of its beams."""
    frame = storeys(heights=heights, **how)
    for (x, y, z), node in list(frame.at.items()):
        if z in heights and x in (0, 6) and y in (0, 5):
            frame.add_load(node, fx=H, fy=H / 2)
    for bid, beam in frame.beams.items() if along else ():
        if frame.nodes[beam.n1][2] == frame.nodes[beam.n2][2]:
            frame.add_uniform_load(bid, wz=-along)
    return frame


@pytest.mark.parametrize("times, how", [
    (1.0, dict(heights=(4,), base=FIXED, load=2e6)), (1.0, dict(heights=(4,), load=3e6)),
    (1.25, dict(heights=(4,), base=PINNED, load=3e5)), (1.25, dict(heights=(4, 8), load=5e5)),
    (1.25, dict(heights=(4,), pinned=True, load=3e5)),
    (2.0, dict(heights=(4, 8), load=1e5, along=2e4))])
def test_the_moments_at_the_ends_of_a_frames_members(times, how):
    """Within 0.1 % of the largest, where an ordinary analysis has them up to 40 % too small."""
    ends, stands = second_order(pushed(H=1e4, **how), times)
    fine = all_at_once(pushed(H=1e4, parts=8, **how), times)[::8]
    first = solve_cases([pushed(H=1e4, **how)]).ends[:, :6, 0]
    largest = np.abs(fine[:, 4:]).max()
    assert stands.all()
    assert np.abs(ends[:, 4:, 0] - fine[:, 4:]).max() < 1e-3 * largest
    assert np.abs(first[:, 4:] - fine[:, 4:]).max() > 0.02 * largest
    assert ends[:, 0, 0] == pytest.approx(fine[:, 0], abs=1e-4 * np.abs(fine[:, 0]).max())


def test_a_leaning_frame_carries_what_it_carried():
    """More on the columns that it leans to and less on the others, and as much on all of them."""
    frame = pushed((4,), 5e4, load=3e6)
    feet = [frame.nodes[beam.n1][2] == 0 for beam in frame.beams.values()]
    first = solve_cases([frame]).ends[feet, 0, 0]
    ends, _ = second_order(frame)
    assert ends[feet, 0].sum() == pytest.approx(4 * 3e6, rel=1e-5) == first.sum()
    assert np.ptp(ends[feet, 0]) > 1.2 * np.ptp(first) > 0


# ---- notional loads ----------------------------------------------------------------------

@pytest.mark.parametrize("along", [(0.002, 0.0), (0.0, -0.003), (0.0012, 0.0016)])
def test_notional_loads_push_where_the_columns_take_a_load_up(along):
    """The same as loads typed in by hand at each floor: the beams' own loads, 6 m and 5 m of them,
    count at the columns that hold them. What acts along a column pushes it sideways all along."""
    def frame(sideways=(0.0, 0.0)):
        made = pushed(H=0.0, heights=(4, 8), load=2e5, along=2e4)
        for bid, beam in made.beams.items():
            if (made.nodes[beam.n1][:2] == made.nodes[beam.n2][:2]).all():
                made.add_uniform_load(bid, *(1e4 * part for part in sideways), -1e4, local=False)
        for (_, _, z), node in list(made.at.items()):
            if z in (4, 8):
                held = 2e5 + 2e4 * (6 + 5) / 2
                made.add_load(node, fx=sideways[0] * held, fy=sideways[1] * held)
        return made

    cases, more = analysed(frame(), 1.25, np.array(along)[:, None])
    typed, by_hand = analysed(frame(along), 1.25)
    starts, wanted = cases.ends[:, :6] + more.starts, typed.ends[:, :6] + by_hand.starts
    assert np.abs(wanted[:, 4:]).max() > 1e3
    assert starts == pytest.approx(wanted, abs=1e-5 * np.abs(wanted).max())
    assert cases.w + more.loads == pytest.approx(typed.w, abs=1e-6)
    assert more.shears == pytest.approx(by_hand.shears, abs=1.0)


def drawn(model, planar=False):
    return Drawn(model, solve_cases([model]), planar)


def test_notional_loads_push_where_a_load_comes_in():
    """The load at the ridge of a gable goes down through its rafters, as an axial force and as a
    shear. All of its push is at the ridge, and none at the eaves (C2.2b(a) of AISC 360)."""
    gable = plane((0, 0), (0, 4), (6, 5), (12, 4), (12, 0), sections=(HEB, HEB))
    gable.add_load(3, fz=-1e5)
    pushes = drawn(gable, planar=True).pushes[:, 0, 0].reshape(-1, 6)[:, 0]
    assert pushes == pytest.approx([0, 0, 1e5, 0, 0], abs=1e-3)
    # What acts all along the rafters pushes at both ends of each, half of it.
    for rafter in (2, 3):
        gable.add_uniform_load(rafter, wz=-1e4, local=False)
    half = 1e4 * math.hypot(6, 1) / 2
    pushes = drawn(gable, planar=True).pushes[:, 0, 0].reshape(-1, 6)[:, 0]
    assert pushes == pytest.approx([0, half, 1e5 + 2 * half, half, 0], abs=1e-3)


def degrees(model, **how):
    """The ways that a model is pushed, to either side, in degrees from X."""
    lines = drawn(model, **how).lines
    assert np.hypot(*lines.T) == pytest.approx(1)
    return np.degrees(np.arctan2(*lines[:, ::-1].T)) % 180


def ring(sides, radius=6.0):
    """Columns in a ring of as many ``sides``, with beams from each to the next."""
    model, turns = Frame(), 2 * np.pi * np.arange(sides + 1) / sides
    spots = np.round(radius * np.stack([np.cos(turns), np.sin(turns)], axis=1), 9)
    for spot, other in zip(spots[:-1], spots[1:], strict=True):
        model.member((*spot, 0), (*spot, 4), HEB)
        model.fix(model.node(*spot, 0), FIXED)
        model.member((*spot, 4), (*other, 4), IPE)
    model.add_load(2, fz=-1e4)
    return model


def every_15(first):
    return pytest.approx([(first + 15 * k) % 180 for k in range(12)])


def test_a_frame_that_is_square_in_plan_is_pushed_along_its_own_two_ways():
    straight = storeys((4,), load=1e5)
    assert drawn(straight).lines.tolist() == [[1, 0], [0, 1]]
    assert drawn(straight, planar=True).lines.tolist() == [[1, 0]]
    assert degrees(storeys((4,), load=1e5, turn=math.radians(37))) == pytest.approx([37, 127])
    assert drawn(post(1e5)).lines.tolist() == [[1, 0], [0, 1]]  # by its own axes
    # The ways are those of most of it, whatever is a little askew.
    askew = storeys((4,), load=1e5)
    askew.member((6, 5, 4), (12, 5.6, 4), IPE)
    assert degrees(askew) == pytest.approx([0, 90])


def test_any_other_frame_is_pushed_every_15_degrees():
    """Nobody knows in which way it is the weakest: those begin with the one that most of it
    goes."""
    for sides in (3, 5, 24):
        found, beams = degrees(ring(sides)), (180 + 360 * np.arange(sides)) / sides
        assert found == every_15(found[0])
        assert np.abs(beams % 90 - found[0] % 90).min() == pytest.approx(0, abs=1e-6)
    # However small the part of it that is askew: here one beam, as it leads to a column.
    wing = storeys((4, 8), load=1e5, xs=(0, 6, 12, 18), ys=(0, 5, 10), turn=math.radians(20))
    assert degrees(wing) == pytest.approx([20, 110])
    wing.member((18, 10, 4), (21, 13, 4), IPE)
    assert degrees(wing) == every_15(20)


def test_what_ties_columns_together_does_not_say_which_way_a_frame_is_weak():
    """Bracing in the plane of a floor, pinned at both ends, holds nothing up by itself. A brace
    that rises does, however little, and so does a beam."""
    def crossed(z, **how):
        frame = storeys((4,), load=1e5)
        frame.member((0, 0, z), (6, 5, 4), IPE, **how)
        return frame

    assert degrees(crossed(4, pinned=True)) == pytest.approx([0, 90])
    assert degrees(crossed(4)) == every_15(0)
    assert degrees(crossed(0, pinned=True)) == every_15(0)
    # One over a long bay rises by a quarter of its length.
    wide = storeys((4,), load=1e5, xs=(0, 12), ys=(0, 9))
    assert degrees(wide) == pytest.approx([0, 90])
    wide.member((0, 0, 0), (12, 9, 4), IPE, pinned=True)
    assert degrees(wide) == every_15(0)
    # A level strut to a wall holds the frame there, as a brace does.
    leant = storeys((4,), load=1e5)
    leant.member((6, 5, 4), (9, 8, 4), IPE, pinned=True)
    leant.fix(leant.node(9, 8, 4), FIXED)
    assert degrees(leant) == every_15(0)


@pytest.mark.parametrize("weak, more", [(0.34, True), (0.85, True), (0.95, False)])
def test_posts_that_are_turned_have_a_weak_way_of_their_own(weak, more):
    """An I does, and a square tube doesn't."""
    frame = storeys((4,), load=1e5)
    for bid in range(1, 5):
        post = frame.beams[bid]
        frame.beams[bid] = replace(post, roll=math.radians(30), section=replace(
            post.section, Iz=weak * post.section.Iy))
    assert degrees(frame) == (every_15(0) if more else pytest.approx([0, 90]))


def test_what_the_loads_put_on_a_frame():
    """Nothing that goes straight into its supports leans it."""
    def loaded(put):
        frame = storeys((4,), load=0.0)
        put(frame)
        return drawn(frame).loaded([frame])[:, 0].tolist()

    top, foot = (storeys((4,), load=0.0).at[0, 0, z] for z in (4, 0))
    assert loaded(lambda frame: frame.add_load(top, fx=1e3, fy=-2e3, fz=-5e3)) == [1e3, -2e3, -5e3]
    assert loaded(lambda frame: frame.add_load(foot, fx=1e3, fy=-2e3, fz=-5e3)) == [0, 0, 0]
    # What acts all along a column comes to its foot by half.
    assert loaded(lambda frame: frame.add_uniform_load(1, wx=1e3, wz=-2e3, local=False)) == (
        pytest.approx([2e3, 0, -4e3]))


def test_a_frame_whose_members_have_lost_some_of_their_stiffness():
    """In bending alone, as those do of which some yields (C2.3(b) of AISC 360)."""
    frame, left = drawn(storeys((4,), load=1e5)), np.ones(8)
    left[[0, 2]] = 0.5
    softer = frame.softer(left)
    for had, has, part in zip(frame.beams, softer.beams, left, strict=True):
        one, other = had.section, has.section
        assert (other.A, other.Iy, other.Iz, other.J) == (
            one.A, part * one.Iy, part * one.Iz, one.J)
    assert softer.beams[1] is frame.beams[1] and softer.cases is frame.cases


def test_a_planar_frame_takes_notional_loads_along_x_alone():
    frame = Frame()
    for x in (0, 6):
        frame.member((x, 0, 0), (x, 0, 4), HEB)
        frame.fix(frame.node(x, 0, 0))
        frame.add_load(frame.node(x, 0, 4), fz=-1e5)
    frame.member((0, 0, 4), (6, 0, 4), IPE)
    for node in frame.nodes:
        frame.fix(node, ("uy", "rx", "rz"))
    ways = np.array([[0.002, 0.0], [0.0, 0.002]])
    ends, _ = second_order(frame, 1.25, ways, np.ones((1, 2)), planar=True)
    first = solve_cases([frame]).ends[:, :6, 0]
    assert np.abs(ends[:2, 5, 0]).max() > 100 and ends[:, :, 1] == pytest.approx(first, abs=1)


# ---- how it is worked out ----------------------------------------------------------------

def test_a_few_combinations_at_a_time_give_the_same(monkeypatch):
    frame, factors = pushed((4, 8), 1e4, load=3e5), np.array([[0.4, 1.0, 1.4, -0.2, 0.9]])
    whole = second_order(frame, 1.25, factors=factors)
    monkeypatch.setattr(module, "AT_ONCE", 1)
    few = second_order(frame, 1.25, factors=factors)
    assert few[0] == pytest.approx(whole[0], rel=1e-6, abs=1e-2)
    assert (few[1] == whole[1]).all()


def test_a_frame_that_does_not_settle_goes_turn_by_turn(monkeypatch):
    """Nothing settles in one step, so every analysis takes the longer way, to the same place."""
    frame, factors = pushed((4, 8), 1e4, load=3e5), np.array([[0.4, 1.0, 1.4, 0.9]])
    usual = second_order(frame, 1.25, factors=factors)
    monkeypatch.setattr(module, "STEPS", 1)
    turned = second_order(frame, 1.25, factors=factors)
    assert usual[1].all() and turned[1].all()
    assert turned[0] == pytest.approx(usual[0], abs=2e-3 * np.abs(usual[0][:, 4:]).max())


def test_it_can_be_stopped():
    class Stopped(jobs.Progress):
        def check(self):
            raise jobs.JobCancelled

    frame = pushed((4, 8), 1e4, load=3e5)
    drawn = Drawn(frame, solve_cases([frame]))
    with jobs.running(Stopped()), pytest.raises(jobs.JobCancelled):
        module.second_order(drawn, ONE)

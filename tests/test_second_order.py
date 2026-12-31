"""What a frame's leaning adds to the forces in it (flexus.fea.analyses.sway, Leaning.second_order),
against closed forms and against the same frames with every member cut into eight."""

import math

import numpy as np
import pytest
import scipy.sparse as sp

from flexus import Model
from flexus.core import jobs, linalg
from flexus.fea import assembly
from flexus.fea.analyses import sway as module
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.analyses.sway import Leaning
from flexus.fea.elements import beam as element

from test_sway import FIXED, HEB, IPE, PINNED, STEEL, Frame, storeys

ONE = np.ones((1, 1))


def second_order(model, times=1.0, along=None, factors=ONE, planar=False):
    """What acts on the start of each beam as the model leans, (beams, 6, combinations), and
    whether it stands."""
    cases = solve_cases([model])
    factors = np.asarray(factors, dtype=float)
    found = Leaning(model, cases, planar).second_order(factors, times, along=along)
    return cases.ends[:, :6] @ factors + found.starts, found.stands


def stands(model, times):
    return bool(second_order(model, times)[1][0])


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

@pytest.mark.parametrize("part, within", [(0.05, 1e-5), (0.1, 1e-4), (0.2, 3e-4), (0.4, 2e-3),
                                          (0.6, 6e-3)])
def test_a_post_that_is_pushed_at_its_top(part, within):
    """H tan(kL) / k at its foot. A single element takes a cubic for its shape, so it comes out a
    little low, and only near to the load that it buckles under by more than a trace."""
    k = math.sqrt(part * EULER / BENDS)
    (ends,), stands = second_order(post(part * EULER))
    exact = 1e3 * math.tan(5 * k) / k
    assert stands.all()
    assert exact * (1 - within) <= math.hypot(ends[4, 0], ends[5, 0]) <= exact * (1 + 1e-9)
    # What it carries down stays what it is, and its shear goes with its moment, which ends at 0.
    assert ends[0, 0] == pytest.approx(part * EULER) and ends[4, 0] == pytest.approx(0, abs=1e-6)
    assert 5 * abs(ends[1, 0]) == pytest.approx(abs(ends[5, 0]))


def test_the_softer_a_frame_the_more_it_leans():
    """``times`` of a load on a frame does what that many loads do to it, but for their size."""
    (soft,), _ = second_order(post(0.2 * EULER), times=1.6)
    (heavy,), _ = second_order(post(0.32 * EULER))
    assert soft[5] == pytest.approx(heavy[5]) and soft[0] == pytest.approx(heavy[0] / 1.6)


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
    assert abs(ends[5, 0]) == pytest.approx(exact, rel=2e-3)
    # With loads on them alone it would be pushed over all the same.
    assert second_order(post(0.0, leaning=(0.0, 0.8 * EULER)))[1].all()
    assert not second_order(post(0.0, leaning=(0.0, 1.3 * EULER)))[1].any()


def test_a_post_that_carries_more_than_it_can_does_not_stand():
    for part, stands in ((0.98, True), (1.02, False)):
        assert second_order(post(part * EULER))[1].tolist() == [stands]
    # Nor does it if nothing pushes it sideways, though then an analysis has nothing to show it.
    assert second_order(post(1.02 * EULER, H=0.0))[1].tolist() == [False]
    ends, _ = second_order(post(1.02 * EULER))
    assert abs(ends[0, 5, 0]) == pytest.approx(5e3)  # what the post as it was drawn has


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


# ---- whether a frame stands --------------------------------------------------------------

def arch(rise, load=2e5, span=40.0, parts=12):
    """An arch of straight members on hinges, held in its plane, with a load at each joint."""
    model, spots = Frame(), np.linspace(-1, 1, parts + 1)
    for one, other in zip(spots[:-1], spots[1:], strict=True):
        model.member((span / 2 * one, 0, rise * (1 - one**2)),
                     (span / 2 * other, 0, rise * (1 - other**2)), HEB)
    for node, (_, _, z) in model.nodes.items():
        model.fix(node, PINNED if z == 0 else ("uy", "rx", "rz"))
        if z:
            model.add_load(node, fz=-load)
    return model


def loaded_along():
    """A portal on pinned feet whose loads all act along its columns."""
    frame = storeys((4,), base=PINNED, load=0.0)
    for bid in range(1, 5):
        frame.add_uniform_load(bid, wz=-1e5, local=False)
    return frame


@pytest.mark.parametrize("make", [
    lambda: arch(4.0), lambda: arch(12.0), loaded_along, lambda: storeys((4, 8), load=3e5),
    lambda: storeys((4,), pinned=True, load=3e5)])
def test_a_frame_stands_up_to_the_load_that_it_buckles_under(make):
    """However it does so: whether or not anything in it is upright, or the loads come in at its
    joints."""
    model = make()
    factor = model.solve_buckling(1).load_factors[0]
    assert stands(model, 0.999 * factor) and not stands(model, 1.001 * factor)


def test_a_pinned_brace_that_buckles_by_itself_is_left_to_its_own_check():
    """The nodes that it is between don't move for it. The frame stands up to the first load that
    buckles something else."""
    frame = storeys((4,), braces=[((0, y, 0), (6, y, 4)) for y in (0, 5)]
                    + [((x, 0, 0), (x, 5, 4)) for x in (0, 6)], load=1e6)
    modes = frame.solve_buckling(3)
    brace, _, other = modes.load_factors
    assert (np.abs(modes.shapes).max(axis=0) > 1e-6).tolist() == [False, False, True]
    assert stands(frame, 1.2 * brace) and other > 1.2 * brace
    assert stands(frame, 0.999 * other) and not stands(frame, 1.001 * other)


def test_which_of_many_combinations_a_frame_stands_under():
    model = arch(4.0)
    factor = model.solve_buckling(1).load_factors[0]
    parts = np.array([0.3, 1.2, 0.9, -5.0, 0.0, 1.01, 0.99, 3.0, 0.5])
    _, found = second_order(model, factors=[parts * factor])
    assert found.tolist() == (parts < 1).tolist()


@pytest.mark.parametrize("make, part", [
    (lambda: arch(4.0), 0.8), (loaded_along, 0.5), (lambda: arch(12.0), 0.3),
    (lambda: storeys((4, 7, 13), xs=(0, 6, 12), pinned=True, load=2e5,
                     braces=[((0, 0, 0), (6, 0, 4)), ((0, 5, 0), (6, 5, 4))]), 0.9)])
def test_the_forces_are_those_of_all_the_equations_at_once(make, part):
    """Even close to where it buckles. The shears are left out: here they are those across a
    member as it leans."""
    model = make()
    for node in list(model.nodes)[1::3]:
        model.add_load(node, fx=3e3, fy=1e3, my=2e3)
    times = part * model.solve_buckling(1).load_factors[0]
    ends, stood = second_order(model, times)
    wanted = all_at_once(model, times)
    assert stood.all()
    for force in (0, 3, 4, 5):
        assert ends[:, force, 0] == pytest.approx(
            wanted[:, force], abs=1e-5 * np.abs(wanted[:, 3 * (force // 3):][:, :3]).max())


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
    """Within 0.2 % of the largest, where an ordinary analysis has them up to 40 % too small."""
    ends, stands = second_order(pushed(H=1e4, **how), times)
    fine = all_at_once(pushed(H=1e4, parts=8, **how), times)[::8]
    first = solve_cases([pushed(H=1e4, **how)]).ends[:, :6, 0]
    largest = np.abs(fine[:, 4:]).max()
    assert stands.all()
    assert np.abs(ends[:, 4:, 0] - fine[:, 4:]).max() < 2e-3 * largest
    assert np.abs(first[:, 4:] - fine[:, 4:]).max() > 0.02 * largest
    assert ends[:, 0, 0] == pytest.approx(fine[:, 0], rel=0.01, abs=1.0)


def test_a_leaning_frame_carries_what_it_carried():
    """More on the columns that it leans to and less on the others, and as much on all of them."""
    frame = pushed((4,), 5e4, load=3e6)
    feet = [frame.nodes[beam.n1][2] == 0 for beam in frame.beams.values()]
    first = solve_cases([frame]).ends[feet, 0, 0]
    ends, _ = second_order(frame)
    assert ends[feet, 0].sum() == pytest.approx(4 * 3e6) == first.sum()
    assert np.ptp(ends[feet, 0]) > 1.2 * np.ptp(first) > 0


# ---- notional loads ----------------------------------------------------------------------

@pytest.mark.parametrize("along", [(0.002, 0.0), (0.0, -0.003), (0.0012, 0.0016)])
def test_notional_loads_push_where_the_columns_take_a_load_up(along):
    """The same as loads typed in by hand at each floor: the beams' own loads, 6 m and 5 m of them,
    count at the columns that hold them, and half of what acts along a column at either end."""
    def frame():
        made = pushed(H=0.0, heights=(4, 8), load=2e5, along=2e4)
        for bid, beam in made.beams.items():
            if (made.nodes[beam.n1][:2] == made.nodes[beam.n2][:2]).all():
                made.add_uniform_load(bid, wz=-1e4, local=False)
        return made

    ends, _ = second_order(frame(), 1.25, np.array(along)[:, None])
    typed = frame()
    held = 2e5 + 2e4 * (6 + 5) / 2 + 1e4 * 4 / 2
    for (_, _, z), node in list(typed.at.items()):
        if z in (4, 8):
            more = 1e4 * 4 / 2 if z == 4 else 0.0
            typed.add_load(node, fx=along[0] * (held + more), fy=along[1] * (held + more))
    by_hand, _ = second_order(typed, 1.25)
    assert np.abs(by_hand[:, 4:]).max() > 1e3
    assert ends == pytest.approx(by_hand, rel=1e-3, abs=2e-4 * np.abs(by_hand).max())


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


def test_it_can_be_stopped():
    class Stopped(jobs.Progress):
        def check(self):
            raise jobs.JobCancelled

    frame = pushed((4, 8), 1e4, load=3e5)
    leaning = Leaning(frame, solve_cases([frame]))
    with jobs.running(Stopped()), pytest.raises(jobs.JobCancelled):
        leaning.second_order(ONE)


def test_it_says_so_if_it_does_not_settle(monkeypatch):
    """Rather than give forces that aren't there yet."""
    monkeypatch.setattr(module, "STEPS", 1)
    with pytest.raises(np.linalg.LinAlgError, match="didn't settle"):
        second_order(pushed((4, 8), 1e4, load=3e5))

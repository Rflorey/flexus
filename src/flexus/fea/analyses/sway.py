"""How near a frame is to swaying over under its loads.

Loads that a frame carries down push it further over once it leans, so it goes further than an
analysis of the frame as it was drawn says, as every analysis here is. How many times its loads it
could bear before it goes over altogether is what αcr in EN 1993-1-1 (5.2.1) stands for. While that
is 10 or more, such an analysis has nearly all of the moments.

A frame can buckle in many ways under less than that, and most of them are no sway: a slender member
that buckles by itself, between two joints that stay where they are, has a check of its own. So αcr
is the least of two factors:

* What the frame bears with its members held, as squeezed.py says. None of them buckles by itself
  then, and the frame gives way only as its joints move.
* Where the frame first buckles, with nothing held, in a way of whose energy at least half goes into
  moving its joints. That comes sooner if a member is loaded close to what buckles it by itself, or
  beyond that: it holds the joints less, or pushes them on more, than one that is held.

The second alone counts if the frame, with nothing held, doesn't buckle in any way under as much as
the first. A member whose force changes along it can push its ends on by more if it is kept straight
than if it bends out.

Level girders that go sideways together with the beams across them are no sway of the frame either:
a floor, a roof or bracing holds most of them. Nothing in the model says so, though, and without
any, that can come long before the frame sways. So that is looked for too, and told of apart, as a
Floor.

There can be hundreds of ways to buckle, and only the first of each kind counts. The one that comes
close under some level is soon found. Whether there is another far below that is counted: it can't
be missed then, however many slender members buckle by themselves in between.

All of this takes Z to be up. In a frame that is drawn lying down, with Y up say, the columns are
level, so that a sway of it can be told of as a Floor. So the way in which the loads press the frame
onto its supports is found too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

from ...core import jobs
from .squeezed import STRAIGHT, Frame, Loaded, Loads

__all__ = ["Floor", "Sway", "solve_sway"]

#: A frame with a higher factor than this has none: by then its steel is squeezed by as much as its
#: own stiffness, and gives way for that.
NEVER = 1000
#: The forces on the joints without any pattern that go with those by which the frame leans; how
#: many times the loads' answer to them is asked for at the most; and it does once the growth
#: changes by less than this part of it.
OTHERS, TURNS, CLOSE = 3, 30, 1e-4
#: How near to where the frame goes over it has to be looked at; by how much of what is left to go
#: on until then; and how few of its loads to try where it can't bear them.
NEAR, STEP, FEW_LOADS = 0.99, 0.9, 1e-3
#: A way to buckle is a sway if this part of its energy goes into moving the joints. It is looked
#: for around PART of how many times the loads it can have at the most, which is what the frame
#: bears with its members held. If the frame buckles in no way under that, it is looked for around
#: as much as that, and a little BEYOND it.
SWAYS, PART, BEYOND = 0.5, 0.75, 1.01
#: Under how many times what such a way can have at the most the ways are counted that come of the
#: joints. Few of them are hidden at any one of these levels, and none was at all of them, of more
#: than ten thousand in random frames.
LEVELS = 1.0, 0.85, 0.7, 0.5
#: A way that a floor goes sideways has less than SWAYS in the joints that a sway moves. Under the
#: loads of some combinations all at once it may have more of that, so that up to so much will do.
MIXED = 0.9
#: How many ways that search starts from; how closely it has to know one; and how many times it goes
#: on at the least if it finds none, and has none that isn't known yet and has as much as DOUBT of
#: its energy in the joints.
START, SURE, LEAST, DOUBT = 6, 1e-3, 5, 0.4
#: Two factors that differ by less than this part of them are the same.
SAME = 1e-3
#: What is less than this part of the largest there is, is rounding.
ROUNDING = 1e-9


class Floor(NamedTuple):
    """How level girders go sideways together with the beams across them, with nothing else that
    holds them: at so many times, ``factor``, the loads of the ``k``-th combination; the id of the
    ``node`` that moves the most; and which way that ``moves``, (3,)."""

    factor: float
    k: int
    node: int
    moves: np.ndarray


@dataclass
class Sway:
    """How each combination of loads sways a frame: ``factors``, the αcr of each (inf where the
    loads hold the frame upright, as tension does, or where it is over NEVER); the ids of the
    ``nodes`` that move the most, of the joints; and which way each of those ``moves``,
    (combinations, 3). Where the node is None there is no factor, or αcr isn't less than that.
    ``onto`` is the way, (3,), in which some combination presses the frame, or a part of it, onto
    its supports if that isn't down, None if none does. ``floor`` is the Floor with the lowest
    factor if that is less than all of these, None if there is none."""

    factors: np.ndarray
    nodes: list
    moves: np.ndarray
    onto: np.ndarray | None = None
    floor: Floor | None = None

    @property
    def lowest(self):
        """The place of the combination with the lowest factor: the first, of some with the same."""
        some = np.where([node is not None for node in self.nodes], self.factors, np.inf)
        return int((some <= some.min() * (1 + 1e-9)).argmax())


def solve_sway(drawn, factors, upto=np.inf, floors=0.0):
    """The Sway of the frame ``drawn``, a Drawn, in each of the combinations in ``factors`` (a row
    to a load case, a column to a combination). Those that have more than ``upto``, and aren't the
    lowest, needn't be known: that takes a few times as long. A Floor is looked for that comes
    before all of them, and under fewer than so many times the loads, ``floors``."""
    factors = np.asarray(factors, dtype=float)
    frame, found, lowest = Frame(drawn), [_Found()] * factors.shape[1], np.inf
    order = _worst_first(drawn, factors)
    for k in order:
        found[k] = _swaying(frame, factors[:, k], max(upto, lowest * (1 - SAME)))
        if found[k].node is not None:
            lowest = min(lowest, found[k].factor)
    floors = min(floors, lowest * (1 - SAME))
    unsure = [k for k in order if not (found[k].clear and found[k].factor >= floors)]
    return Sway(np.array([its.factor for its in found]),
                [None if its.node is None else drawn.ids[its.node] for its in found],
                np.array([its.way for its in found]).reshape(-1, 3), _onto(drawn, factors),
                _floor(frame, factors, unsure, floors))


def _floor(frame, factors, which, upto):
    """The Floor of the ``frame``, a Frame, with the lowest factor in any of ``which`` combinations,
    of those under ``upto``, or None.

    Loads that squeeze each beam, all along it, by the most that any of the combinations does bring
    about nearly all that each of them does, at least as soon. So those are looked at first. If a
    floor goes sideways under them, the combination that squeezes what meets at its node the most is
    looked at by itself, and then the rest together again. If the joints bring about nothing under
    them, they don't in any of the combinations. If they do, but it is no floor, each is looked at
    by itself."""
    drawn, lowest, apart = frame.drawn, None, False
    if frame.floors is None:
        return None
    squeezed, more = -drawn.cases.axial @ factors, drawn.more @ factors
    most = squeezed + np.abs(more) / 2
    begin = np.random.default_rng(0).standard_normal((frame.floors.pushed.sum(), 2 * OTHERS))
    while which:
        k = which[0]
        if len(which) > 1 and not apart:
            its = _first(Loads(frame, most[:, which].max(axis=1), np.zeros(len(most))), begin,
                         upto, MIXED)
            if its.clear and its.node is None:
                break
            apart = its.node is None
            if not apart:
                there = (drawn.dofs[:, ::6] // 6 == its.node).any(axis=1)
                k = which[int(most[there][:, which].max(axis=0).argmax())]
        its = _first(Loads(frame, squeezed[:, k], more[:, k]), begin, upto, SWAYS)
        if its.node is not None:
            lowest = Floor(float(its.factor), int(k), drawn.ids[its.node], its.way)
            upto = lowest.factor * (1 - SAME)
        which = [other for other in which if other != k]
    return lowest


def _worst_first(drawn, factors):
    """The places of the combinations, those first that look like swaying the frame the most: by how
    far it goes, as it was drawn, under what pushes it on as it leans."""
    work = np.einsum("dli,dlj->lij", drawn.leans, drawn.settled(drawn.leans))
    return np.argsort(-np.einsum("ik,lij,jk->lk", factors, work, factors).max(axis=0),
                      kind="stable")


class _Found(NamedTuple):
    """How a frame sways: its ``factor``, with the place of the ``node`` that moves the most, of the
    joints, None if there is no factor, and which ``way`` that goes. ``forces`` are some on the
    joints that bring about that way and those like it, the best last. ``clear`` says that the
    joints, those that only floors move as well, were seen to bring about no way to buckle before
    that."""

    factor: float = np.inf
    node: int | None = None
    way: np.ndarray = np.zeros(3)
    forces: np.ndarray | None = None
    clear: bool = False


def _loads(frame, factors):
    """The Loads of one combination on the ``frame``, or None if they squeeze and pull nothing."""
    squeezed, more = -frame.drawn.cases.axial @ factors, frame.drawn.more @ factors
    return Loads(frame, squeezed, more) if squeezed.any() or more.any() else None


def _begin(joints, factors):
    """The forces on the ``joints``, a Joints, that the search begins with, (pushed, …): some
    without any pattern, and last those by which the frame leans in the combination."""
    drawn = joints.drawn
    return np.hstack([np.random.default_rng(0).standard_normal((len(drawn.free), OTHERS)),
                      drawn.leans @ factors])[joints.pushed]


def _found(joints, factor, moved, forces=None):
    """The _Found with this ``factor`` whose ``joints``, a Joints, have ``moved``, (pushed,)."""
    way = np.zeros(len(joints.pushed))
    way[joints.pushed] = moved
    way = way.reshape(-1, 6)[:, :3]
    far = np.linalg.norm(way, axis=1)
    node = int((far >= far.max() * (1 - 1e-3)).argmax())
    return _Found(factor, node, way[node] / far[node], forces)


def _swaying(frame, factors, upto):
    """The _Found of one combination on the ``frame``, a Frame. If that has a factor of more than
    ``upto``, it says no more than that."""
    loads = _loads(frame, factors)
    if loads is None or not frame.joints.pushed.any():
        return _Found(clear=loads is None)
    begin = _begin(frame.joints, factors)
    if upto < np.inf:
        if Loaded(loads, upto, held=False).stands:
            return _Found(upto, clear=True)  # it can't buckle in any way
        if loads.holds(upto) and Loaded(loads, upto, held=True).stands:
            return _first(loads, begin, upto)
    found = _held(loads, begin)
    if found.forces is not None:
        begin = found.forces
    most = min(found.factor, NEVER)
    if not most or not loads.holds(most):
        return found._replace(clear=True)
    if most < NEVER and Loaded(loads, most, held=False).stands:
        return _first_way(loads, begin, BEYOND * most / PART) or found._replace(clear=True)
    its = _first_way(loads, begin, most)
    its = _first(loads, begin, most if its is None else its.factor * (1 - SAME), found=its)
    return found._replace(clear=its.clear) if its.node is None else its


# ---- with its members held -------------------------------------------------------------------


def _held(loads, begin):
    """The _Found of the frame under so many times the ``loads``, a Loads, with its members held.

    How far it goes under as many times its loads as it can bear foretells how many that is. It does
    so exactly if forces on the joints are all that it takes for the way in which it goes over. As
    they aren't, a line through what it finds at two such levels does so better."""
    low, high, times, before, left, found = 0.0, np.inf, 1.0, np.inf, np.inf, None
    while True:
        its = _growing(Loaded(loads, times, held=True), begin, times)
        if its is not None and its.forces is not None:
            begin = its.forces
        if its is None:
            high = times
            if found is None:
                times *= FEW_LOADS
                if times < FEW_LOADS**4:
                    return _Found(0.0, 0)
                continue
        elif its.factor > NEVER:
            return found or _Found()
        else:
            before, left = left, its.factor - times
            part = min((times - low) / (before - left), 1.0) if low and before > left else 1.0
            low, found, at = times, its, times + part * left
        upto = min(at, high)
        if low >= NEAR * upto:
            return found._replace(factor=upto)
        times = low + (STEP if at < high else 0.5) * (upto - low)


def _growing(loaded, begin, times):
    """The _Found by how far the frame goes as it is ``loaded``, a Loaded, by so many ``times`` its
    loads, for forces on its joints, from ``begin`` on; or None if it doesn't stand.

    What counts is how many times as far as the frame as it was drawn, by the work that the forces
    do, for those forces for which that is the most: the growth. It is the largest eigenvalue of
    what takes some forces to those that hold the frame, as it was drawn, where they take it as it
    is loaded. So those are asked for again and again, and of all that came up, put together, the
    forces with the most growth are taken (the Lanczos method, with a block of forces)."""
    if not loaded.stands:
        return None
    joints = loaded.frame.joints
    on, whole = joints.pushed, np.zeros((len(joints.pushed), begin.shape[1]))
    whole[on] = begin
    forces, moved = _each_by_itself(begin, joints.drawn.settled(whole)[on])
    new, gone, grown = forces, np.zeros((len(forces), 0)), 0.0
    for turn in range(TURNS):
        jobs.check()
        goes = loaded.moved(new)
        gone = np.hstack([gone, goes])
        work = forces.T @ gone
        grows, mixes = np.linalg.eigh((work + work.T) / 2 - np.eye(len(work)))
        before, grown = grown, grows[-1]
        if turn > 1 and abs(grown - before) <= CLOSE * abs(grown):
            break
        goes = _beyond(goes, forces, moved)
        if not goes.any():
            break  # it has moved in every way that it can
        # The forces for what is new of that alone: were they to come from those for all of it,
        # rounding would grow from turn to turn.
        new, goes = _each_by_itself(joints.holding(goes), goes)
        old = moved.T @ new
        new, goes = new - forces @ old, goes - moved @ old
        forces, moved = np.hstack([forces, new]), np.hstack([moved, goes])
    if grown <= times / NEVER:
        return _Found()
    return _found(joints, times * (1 + 1 / grown), gone @ mixes[:, -1],
                  forces @ mixes[:, -START:])


def _beyond(goes, forces, moved):
    """What there is in ``goes`` that is no mix of the ``moved``, whose ``forces`` do a work of 1
    each on it and none on another."""
    whole = np.sqrt((goes**2).sum(axis=0))
    for _ in range(2):
        goes = goes - moved @ (forces.T @ goes)
    return np.where(np.sqrt((goes**2).sum(axis=0)) > ROUNDING * whole, goes, 0.0)


def _each_by_itself(forces, moved):
    """The same ``forces``, which move the joints as they are ``moved``, put together so that each
    does a work of 1, and none with another; and how those move them."""
    size = np.sqrt(np.maximum(np.einsum("dw,dw->w", forces, moved), 0.0))
    some = size > 0
    forces, moved = forces[:, some] / size[some], moved[:, some] / size[some]
    work = forces.T @ moved
    size, mixes = np.linalg.eigh((work + work.T) / 2)
    some = size > ROUNDING
    mixes = mixes[:, some] / np.sqrt(size[some])
    return forces @ mixes, moved @ mixes


# ---- with nothing held -----------------------------------------------------------------------


def _first(loads, begin, upto, but=None, found=None):
    """The _Found of the first way that _first_way() may find under fewer than ``upto`` times the
    ``loads``, or else what was ``found``, or no more than that it isn't under ``upto``.

    _first_way() finds one that comes close under ``upto``. One that comes far sooner can be hidden
    from it by others. But how many ways there are that come of the joints can be counted, and so
    they are at some LEVELS below ``upto``, and further down as long as there are any. It is called
    on for those levels alone, the lowest first. Below what it finds is looked in the same way,
    until there is nothing more."""
    frame, found = loads.frame, found or _Found(upto)
    joints, every = frame.joints if but is None else frame.floors, frame.floors or frame.joints
    while not Loaded(loads, upto, held=False).stands:
        its, clear, some, levels = None, True, [], [part * upto for part in LEVELS]
        while levels:
            level, *levels = levels
            loaded = Loaded(loads, level, held=False, falls=True)
            if loaded.stands:
                break
            if loaded.freed(every) > 0:
                clear = False
                if joints is every or loaded.freed(joints) > 0:
                    some.append(level)
                    levels = levels or [level * LEVELS[-1]]
        while some and its is None:
            its = _first_way(loads, begin, some.pop(), but)
        if its is None:
            return found._replace(clear=clear)
        found, upto = its, its.factor * (1 - SAME)
    return found._replace(clear=True)


def _first_way(loads, begin, upto, but=None):
    """The _Found of the first way in which the frame buckles, with nothing held, of whose energy at
    least SWAYS goes into moving its joints; or None if there is none under fewer than ``upto``
    times the ``loads``. It is looked for from what the forces ``begin`` on the joints do. To find
    what floors do, all of their joints count, and it is the first way that has less than ``but`` of
    its energy in those that count for a sway.

    Its ways to buckle are those that stay as they are if the forces that would move the frame that
    way, as it was drawn, are put on it as it is under PART of ``upto``. They only grow, or go the
    other way round, those the most that belong to about as many times the loads. So that is asked
    for again and again, and of all that came up, put together, the ways are taken that do that (the
    Lanczos method, with a block of ways, on the stiffness turned upside down at a shift)."""
    frame, at = loads.frame, PART * upto
    kinds = [frame.joints] if but is None else [frame.floors, frame.joints]
    joints, count = kinds[0], len(kinds[0].pushed)
    loaded = Loaded(loads, at, held=False, falls=True)
    whole = np.zeros((count, begin.shape[1]))
    whole[joints.pushed] = begin
    ways = np.vstack([frame.drawn.settled(whole), np.zeros((loaded.size - count, len(begin.T)))])
    forces, ways = _each_by_itself(loaded.stiffly(ways), ways)
    new, takes, last, quiet = forces, np.zeros((0, 0)), None, 0
    moving = [np.zeros((0, 0)) for _ in kinds]
    for turn in range(TURNS):
        jobs.check()
        goes = loaded.answers(new)
        takes = _with(takes, forces.T @ goes)
        for k, its in enumerate(kinds):
            moved = ways[:count][its.pushed]
            moving[k] = _with(moving[k], moved.T @ its.holding(moved[:, len(moving[k]):]))
        goes = _beyond(goes, forces, ways)
        new, more = _each_by_itself(loaded.stiffly(goes), goes)
        # Of each way: by how much it grows; how much of what comes of it isn't that way, but
        # something new; how much of its energy is in moving the joints; under how many times the
        # loads the frame buckles in it, and how few that may be for all that it knows.
        grows, mixes = np.linalg.eigh(takes)
        off = np.linalg.norm((new.T @ goes) @ mixes[-goes.shape[1]:], axis=0)
        shares = [np.einsum("kw,kw->w", mixes, its @ mixes) for its in moving]
        sways, doubt = shares[0] >= SWAYS, shares[0] >= DOUBT
        if but is not None:
            sways, doubt = sways & (shares[1] < but), doubt & (shares[1] < but + SWAYS - DOUBT)
        with np.errstate(divide="ignore", invalid="ignore"):
            factors = np.where((grows < 0) | (grows > 1), at / (1 - 1 / grows), np.inf)
            least = np.where(grows > 1, at / (1 - 1 / (grows + off)), factors)
        known = off <= SURE * np.abs(grows * (grows - 1))
        some = np.flatnonzero(known & sways & (factors < upto))
        if len(some):
            k = some[factors[some].argmin()]
            if not new.shape[1] or last is not None and abs(last - factors[k]) <= CLOSE * last:
                return _found(joints, factors[k], ways[:count][joints.pushed] @ mixes[:, k])
            last, quiet = factors[k], 0
        else:
            quiet = 0 if (~known & doubt & (least < upto)).any() else quiet + 1
            if not new.shape[1] or turn >= LEAST - 1 and quiet > 1:
                return None
        forces, ways = np.hstack([forces, new]), np.hstack([ways, more])
    return None


def _with(square, columns):
    """The symmetric matrix ``square`` with these last ``columns``, and so the same last rows."""
    old, new = columns[:len(square)], columns[len(square):]
    return np.block([[square, old], [old.T, (new + new.T) / 2]])


# ---- which way is down -----------------------------------------------------------------------


def _onto(drawn, factors):
    """Which way some combination presses the frame, or a part of it that nothing connects with the
    rest, onto its supports if that isn't down, (3,): the first such, or None. That is so where the
    loads act more sideways than down, and the supports are in the last third of the part that way,
    along the level. In a frame that stands and the wind blows on, they are to both sides of the
    middle."""
    ends, count = drawn.dofs[:, ::6] // 6, len(drawn.ids)
    _, of = connected_components(sp.coo_matrix(
        (np.ones(len(ends)), ends.T), shape=(count, count)), directed=False)
    at = np.array([drawn.model.nodes[n] for n in drawn.ids], dtype=float)
    back = drawn.cases.reactions.reshape(count, 6, -1)[:, :3] @ factors
    for part in range(of.max() + 1):
        here, by = at[of == part], back[of == part]
        size = np.linalg.svd(here - here.mean(axis=0), compute_uv=False)
        if len(size) < 2 or size[1] <= STRAIGHT * size[0]:
            continue  # it is all along one line
        pressed = -by.sum(axis=0)
        force = np.hypot(pressed[0], pressed[1])
        level = force > np.maximum(np.abs(pressed[2]), ROUNDING * np.abs(by).sum(axis=(0, 1)))
        for k in np.flatnonzero(level):
            way = np.array([pressed[0, k], pressed[1, k], 0.0]) / force[k]
            far = here @ way
            feet = far[np.abs(by[:, :, k]).max(axis=1) > ROUNDING * force[k]]
            deep = far.max() - far.min()
            if deep > STRAIGHT * size[0] and feet.mean() > far.max() - deep / 3:
                return way
    return None

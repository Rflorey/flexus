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

There can be hundreds of ways to buckle, and only the first of each kind counts. The search finds
those that the joints have a part in, the ones close under its level first. Whether there is one far
below is counted as well: the frame has more ways to buckle under some loads than it has with its
joints held, however many slender members buckle by themselves. A way that is nearly as much a
member's own as the joints' is counted only up to where that member buckles with the joints held,
though, which isn't far above it. So the search comes first and the counts after it, and both again
below whatever is found, until there is nothing.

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
from .squeezed import STRAIGHT, Frame, Joints, Loaded, Loads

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
#: Where none is found under some level, the ways that come of the joints are counted under these
#: parts of it. One is hidden from that where another follows it that the frame has with its joints
#: held: the sooner, the less of its energy is in the joints.
LEVELS = 0.85, 0.7, 0.5
#: A way that a floor goes sideways has less than SWAYS in the joints that a sway moves. Under the
#: loads of some combinations all at once a way can have a little more or less than it has under
#: those of one: there so much in the joints is enough, and up to so much in those of a sway.
SOME, MIXED = 0.4, 0.9
#: How many ways that search starts from; how closely it has to know one; and how many times it goes
#: on at the least if it finds none, and has none that isn't known yet and may have as much in the
#: joints, give or take so much.
START, SURE, LEAST, TAKE = 6, 1e-3, 5, 0.1
#: Where it starts so near to one of them that this grows by more than so much, rounding would hide
#: the others: it starts a little to the side instead, a few times at the most.
GROWS, ASIDE, TRIES = 1e5, 0.99, 4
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
    # The one that looks the worst by itself, and the rest together as far as that will do.
    groups = [group for group in (order[1:], order[:1]) if len(group)]
    while groups:
        which, below = groups.pop(), max(upto, lowest * (1 - SAME))
        if len(which) == 1:
            found[which[0]] = its = _swaying(frame, factors[:, which[0]], below)
            if its.node is not None:
                lowest = min(lowest, its.factor)
        elif below < np.inf and (its := _quiet(frame, factors[:, which], below)):
            for k in which:
                found[k] = its
        else:
            half = len(which) // 2
            groups += [which[half:], which[:half]]
    floors = min(floors, lowest * (1 - SAME))
    unsure = [k for k in order if not (found[k].clear and found[k].factor >= floors)]
    return Sway(np.array([its.factor for its in found]),
                [None if its.node is None else drawn.ids[its.node] for its in found],
                np.array([its.way for its in found]).reshape(-1, 3), _onto(drawn, factors),
                _floor(frame, factors, unsure, floors))


def _at_most(frame, factors):
    """The Loads on the ``frame`` that squeeze each beam, all along it, by the most that any of
    some combinations does, the columns of ``factors``. Whatever one of those brings about, these do
    at least as soon, or something very like it."""
    drawn = frame.drawn
    most = (-drawn.cases.axial @ factors + np.abs(drawn.more @ factors) / 2).max(axis=1)
    return Loads(frame, most, np.zeros(len(most)))


def _quiet(frame, factors, upto):
    """The _Found of each of some combinations, the columns of ``factors``, if all of them together
    show that the ``frame``, a Frame, sways in none of them under ``upto`` times the loads; else
    None. It does if nothing that comes of the joints is found or counted under them all at once:
    no way to buckle with as much as SOME of its energy in them."""
    loads = _at_most(frame, factors)
    if Loaded(loads, upto, held=False).stands:
        return _Found(upto, clear=True)
    if not (loads.holds(upto) and Loaded(loads, upto, held=True).stands):
        return None
    ways = _Ways(frame.joints, SOME)
    begin = _begin(frame.joints, factors.sum(axis=1))
    if _first_way(loads, begin, upto, ways) or _counted(loads, upto, frame.joints):
        return None
    return _Found(upto, clear=frame.floors is None)


def _floor(frame, factors, which, upto):
    """The Floor of the ``frame``, a Frame, with the lowest factor in any of ``which`` combinations,
    of those under ``upto``, or None.

    All of them together are looked at first. If a floor goes sideways under that, the combination
    that squeezes what meets at its node the most is looked at by itself, and then the rest together
    again. If one doesn't by itself what it does together with the rest, or if the joints bring
    about something together that is no such floor, each is looked at."""
    drawn, lowest, apart = frame.drawn, None, False
    if frame.floors is None:
        return None
    its_own = _Ways(frame.floors, SWAYS, frame.joints, SWAYS)
    of_some = _Ways(frame.floors, SOME, frame.joints, MIXED)
    squeezed, more = -drawn.cases.axial @ factors, drawn.more @ factors
    begin = np.random.default_rng(0).standard_normal((frame.floors.pushed.sum(), 2 * OTHERS))
    while which:
        k = which[0]
        if len(which) > 1 and not apart:
            its = _first(_at_most(frame, factors[:, which]), begin, upto, of_some)
            if its.node is None and not its.hidden:
                break
            if its.node is not None:
                there = (drawn.dofs[:, ::6] // 6 == its.node).any(axis=1)
                k = which[int((squeezed + np.abs(more) / 2)[there][:, which].max(axis=0).argmax())]
        its = _first(Loads(frame, squeezed[:, k], more[:, k]), begin, upto, its_own)
        apart = its.node is None
        if not apart:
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
    joints that bring about that way and those like it, the best last. ``clear`` says that there is
    nothing before that, no way in which a floor goes sideways either; ``hidden`` that some way to
    buckle was counted before it that comes of the joints, though none was found of those that were
    looked for."""

    factor: float = np.inf
    node: int | None = None
    way: np.ndarray = np.zeros(3)
    forces: np.ndarray | None = None
    clear: bool = False
    hidden: bool = False


class _Ways(NamedTuple):
    """What ways to buckle to look for: those with ``least`` or more of their energy in the
    ``joints``, a Joints, and with less than ``most`` in some ``others``, where there are any."""

    joints: Joints
    least: float
    others: Joints | None = None
    most: float = np.inf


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
    begin, sways = _begin(frame.joints, factors), _Ways(frame.joints, SWAYS)
    if upto < np.inf:
        if Loaded(loads, upto, held=False).stands:
            return _Found(upto, clear=True)  # it can't buckle in any way
        if loads.holds(upto) and Loaded(loads, upto, held=True).stands:
            return _first(loads, begin, upto, sways)
    found = _held(loads, begin)
    if found.forces is not None:
        begin = found.forces
    most = min(found.factor, NEVER)
    if not most or not loads.holds(most):
        return found._replace(clear=True)
    if most < NEVER and Loaded(loads, most, held=False).stands:
        return _first_way(loads, begin, BEYOND * most / PART, sways) or found._replace(clear=True)
    its = _first(loads, begin, most, sways)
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


def _first(loads, begin, upto, ways):
    """The _Found of the first of the ``ways``, a _Ways, in which the frame buckles with nothing
    held, or no more than that none was found under fewer than ``upto`` times the ``loads``.

    _first_way() finds one that comes close under ``upto``, but others can hide one that comes far
    sooner. Where it finds none, it is asked again for each of the levels below that at which some
    are counted that come of the joints, the lowest first. Below what it finds, all of that is done
    again, until there is nothing more."""
    found = _Found(upto)
    while not Loaded(loads, upto, held=False).stands:
        its = _first_way(loads, begin, upto, ways)
        levels = [] if its else _counted(loads, upto, ways.joints)
        hidden = bool(levels)
        while levels and its is None:
            its = _first_way(loads, begin, levels.pop(), ways)
        if its is None:
            return found._replace(hidden=hidden)
        found, upto = its, its.factor * (1 - SAME)
    return found._replace(clear=True)


def _counted(loads, upto, joints):
    """The levels at which the frame has more ways to buckle under fewer loads than it would have if
    the ``joints``, a Joints, stayed where they are, the highest first: of LEVELS below ``upto``
    times the ``loads``, and further down as long as there are any."""
    some, levels = [], [part * upto for part in LEVELS]
    while levels:
        level, *levels = levels
        loaded = Loaded(loads, level, held=False, falls=True)
        if loaded.stands:
            break
        if loaded.freed(joints) > 0:
            some.append(level)
            levels = levels or [level * LEVELS[-1]]
    return some


def _first_way(loads, begin, upto, ways, part=PART):
    """The _Found of the first of the ``ways``, a _Ways, in which the frame buckles with nothing
    held; or None if there is none under fewer than ``upto`` times the ``loads``. It is looked for
    from what the forces ``begin`` on the joints do.

    Its ways to buckle are those that stay as they are if the forces that would move the frame that
    way, as it was drawn, are put on it as it is under this ``part`` of ``upto``. They only grow, or
    go the other way round, those the most that belong to about as many times the loads. So that is
    asked for again and again, and of all that came up, put together, the ways are taken that do
    that (the Lanczos method, with a block of ways, on the stiffness turned upside down at a
    shift)."""
    joints, least, others, most = ways
    at, count = part * upto, len(joints.pushed)
    loaded = Loaded(loads, at, held=False, falls=True)
    whole = np.zeros((count, begin.shape[1]))
    whole[joints.pushed] = begin
    moved = np.vstack([joints.drawn.settled(whole), np.zeros((loaded.size - count, len(begin.T)))])
    forces, moved = _each_by_itself(loaded.stiffly(moved), moved)
    new, takes, last, quiet = forces, np.zeros((0, 0)), None, 0
    kinds = [joints] if others is None else [joints, others]
    moving = [np.zeros((0, 0)) for _ in kinds]
    for turn in range(TURNS):
        jobs.check()
        goes = loaded.answers(new)
        takes = _with(takes, forces.T @ goes)
        for k, its in enumerate(kinds):
            there = moved[:count][its.pushed]
            moving[k] = _with(moving[k], there.T @ its.holding(there[:, len(moving[k]):]))
        goes = _beyond(goes, forces, moved)
        new, more = _each_by_itself(loaded.stiffly(goes), goes)
        # Of each way: by how much it grows; how much of what comes of it isn't that way, but
        # something new; how much of its energy is in moving the joints; under how many times the
        # loads the frame buckles in it, and how few that may be for all that it knows.
        grows, mixes = np.linalg.eigh(takes)
        if np.abs(grows).max() > GROWS and part > PART * ASIDE**TRIES:
            return _first_way(loads, begin, upto, ways, part * ASIDE)
        off = np.linalg.norm((new.T @ goes) @ mixes[-goes.shape[1]:], axis=0)
        shares = [np.einsum("kw,kw->w", mixes, its @ mixes) for its in moving]
        fits, doubt = shares[0] >= least, shares[0] >= least - TAKE
        if others is not None:
            fits, doubt = fits & (shares[1] < most), doubt & (shares[1] < most + TAKE)
        with np.errstate(divide="ignore", invalid="ignore"):
            factors = np.where((grows < 0) | (grows > 1), at / (1 - 1 / grows), np.inf)
            lowest = np.where(grows > 1, at / (1 - 1 / (grows + off)), factors)
        known = off <= SURE * np.abs(grows * (grows - 1))
        some = np.flatnonzero(known & fits & (factors < upto))
        if len(some):
            k = some[factors[some].argmin()]
            if not new.shape[1] or last is not None and abs(last - factors[k]) <= CLOSE * last:
                return _found(joints, factors[k], moved[:count][joints.pushed] @ mixes[:, k])
            last, quiet = factors[k], 0
        else:
            quiet = 0 if (~known & doubt & (lowest < upto)).any() else quiet + 1
            if not new.shape[1] or turn >= LEAST - 1 and quiet > 1:
                return None
        forces, moved = np.hstack([forces, new]), np.hstack([moved, more])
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

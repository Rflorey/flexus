"""The forces along the lengths that members buckle over, for the checks of any design code.

Forces has the forces along every member in every combination of loads. Only uniform loads act
between the ends of a member, so N and the shears go along it in straight lines and the moments
in parabolas: the forces at its start and its loads say it all.

A member buckles between the points that hold it: over its own length, or together with others in
line, a run (flexus.core.design.lengths). Runs has every run as the members that it passes, one
after another, so that their moments can be read as those of one long member. spans() says which
of these each member's buckling lengths go with: one that a person typed may be neither its run's
nor its own, and then nobody knows just where along the run it is. acting() puts these
together: the largest forces along the lengths that some members buckle over, and the diagrams of
the moments along them.

In what spans() and acting() give, y is the axis that a section is the stronger about and z the
other. Of a box that is wider than it is deep, those are its own z and y.
"""

from __future__ import annotations

import math
from copy import copy
from dataclasses import dataclass, fields
from typing import NamedTuple

import numpy as np

from .lengths import AXES, FREE, RING

__all__ = ["ALONG", "CLASSES", "POINTS", "Acting", "Forces", "Runs", "Spans", "acting", "spans"]

#: How many points the diagram of a moment has along a length, and where they are, as parts of it.
#: Its middle and its quarters are among them.
POINTS = 49
ALONG = np.linspace(0.0, 1.0, POINTS)
#: How many places along a member its section is checked at, evenly spaced: besides those where
#: a moment is the largest.
PLACES = 41
#: What is less than this part of the largest force there is, is rounding.
ROUNDING = 1e-9
#: A length that is typed and within this part of one that was found is taken as that one.
SAME = 0.01
#: How many classes a section can be of, and how much less than the most a place along a member may
#: be used, as a part of it, to count as the most used one too: where two are used about as much,
#: next to nothing would change which of them it is.
CLASSES, NEAR = 4, 1e-3
#: A member is level, for where its loads act, if it rises by no more than 45 degrees.
LEVEL = math.sqrt(0.5) - 1e-9


class Largest(NamedTuple):
    """The largest forces in each member in each combination, none of them negative: the
    compression ``pressed`` and the tension ``pulled`` (members, combinations), and the moments
    ``bent`` about y and about z, whichever way they bend it (members, 2, combinations)."""

    pressed: np.ndarray
    pulled: np.ndarray
    bent: np.ndarray


class Forces:
    """The forces along the members in each combination: from ``starts`` (members, 6,
    combinations), what acts on the start of each as StaticResult.end_forces has it, ``loads``
    (members, 3, combinations), the uniform load along each in its own axes, and ``lengths``
    (members,). With ``shears`` (members, 2, combinations) there is up to so much more shear along
    its y and along its z anywhere in it, as in a member that bows under a compression."""

    def __init__(self, starts, loads, lengths, shears=None):
        self.starts, self.loads, self.lengths, self.shears = starts, loads, lengths, shears
        long = lengths[:, None]
        force = np.abs(starts[:, :3]).max(axis=1) + np.abs(loads).max(axis=1) * long
        moment = np.abs(starts[:, 3:]).max(axis=1) + force * long
        self._slack = [ROUNDING * float(size.max(initial=0.0)) for size in (force, moment)]
        self._bent = self.largest().bent > 0  # whether each has moments about y and z at all

    def only(self, k):
        """The same forces in the ``k``-th combination alone, or in several, whose places ``k`` has.
        What counts as rounding stays."""
        some, k = copy(self), np.atleast_1d(k)
        some.starts, some.loads = self.starts[:, :, k], self.loads[:, :, k]
        some.shears = None if self.shears is None else self.shears[:, :, k]
        some._bent = self._bent[:, :, k]
        return some

    def at(self, rows, x, k=None):
        """The forces in the members ``rows`` at the distances ``x`` (rows, places, combinations)
        from their starts: N, positive in tension, Vy, Vz, T, My and Mz by name, each as large
        as x, as StaticResult.internal_forces gives them. With ``k``, one combination for each of
        the members, there is one distance for each.

        What is only rounding is 0. But a moment that bends a member somewhere is nowhere quite 0
        in it: where it goes through 0, or starts from 0, it is the least that isn't rounding. The
        section there is like those beside it, and not like that of a member that nothing
        bends."""
        which = (rows, slice(None)) if k is None else (rows, slice(None), k)
        f, w, bent, *more = (
            values[which] if k is not None else values[which][:, :, None]
            for values in (self.starts, self.loads, self._bent, self.shears) if values is not None)
        found = {"N": -(f[:, 0] + w[:, 0] * x), "Vy": -(f[:, 1] + w[:, 1] * x),
                 "Vz": -(f[:, 2] + w[:, 2] * x), "T": -(f[:, 3] + 0 * x),
                 "My": -(f[:, 4] + x * f[:, 2] + w[:, 2] * x**2 / 2),
                 "Mz": -(f[:, 5] - x * f[:, 1] - w[:, 1] * x**2 / 2)}
        for shears in more:
            for axis, name in enumerate(("Vy", "Vz")):
                found[name] += np.copysign(shears[:, axis], found[name])
        force, moment = self._slack
        for name, values in found.items():
            values[np.abs(values) <= (moment if name in ("T", "My", "Mz") else force)] = 0.0
        for axis, name in enumerate(("My", "Mz")):
            found[name] = np.where((found[name] == 0) & bent[:, axis], moment, found[name])
        return found

    def places(self, rows):
        """Where to look at the forces in the members ``rows``: the distances from their starts,
        (rows, places, combinations), evenly spaced and then the two where a moment turns."""
        long = self.lengths[rows][:, None]
        f, w = self.starts[rows], self.loads[rows]
        even = np.linspace(0.0, 1.0, PLACES)[:, None] * long[:, None]
        turns = np.stack([_turn(f[:, axis], w[:, axis], long) for axis in (2, 1)], axis=1)
        return np.concatenate([np.broadcast_to(even, (len(f), PLACES, f.shape[2])), turns], axis=1)

    def crossings(self, rows):
        """Where the moments in the members ``rows`` go from bending them one way to the other: how
        far from their starts, (rows, 4, combinations), two about y and two about z; 0 for one that
        doesn't."""
        f, w, found = self.starts[rows], self.loads[rows], []
        for about, way in ((0, 1), (1, -1)):
            start, shear, load = f[:, 4 + about], way * f[:, 2 - about], way * w[:, 2 - about]
            with np.errstate(divide="ignore", invalid="ignore"):
                part = -(shear + np.copysign(np.sqrt(shear**2 - 2 * load * start), shear))
                found += [2 * start / part, part / load]
        x = np.stack(found, axis=1)
        return np.where((x > 0) & (x < self.lengths[rows][:, None, None]), x, 0.0)

    def largest(self):
        """The Largest forces in the members."""
        f, w, long = self.starts, self.loads, self.lengths
        pushes = f[:, 0], f[:, 0] + w[:, 0] * long[:, None]
        axial = np.maximum(*pushes), -np.minimum(*pushes)
        pressed, pulled = (np.where(size > self._slack[0], size, 0.0) for size in axial)
        rows = np.arange(len(f))
        return Largest(pressed, pulled, np.stack([
            self.most(rows, axis + 0 * rows, 0 * long, long) for axis in range(2)], axis=1))

    def moments(self, rows, about, x):
        """The moments about the axis ``about`` (0 for y, 1 for z) of the members ``rows`` at the
        distance ``x`` from their starts, all three of one shape: that shape and a last axis for
        the combinations."""
        found = self._moment(rows, about, x[..., None])
        found[np.abs(found) <= self._slack[1]] = 0.0
        return found

    def most(self, rows, about, low, high):
        """The largest moment about the axis ``about`` in the members ``rows``, whichever way,
        between the distances ``low`` and ``high`` from their starts, all four (K,):
        (K, combinations)."""
        turn = _turn(self.starts[rows, 2 - about], self.loads[rows, 2 - about], high[:, None])
        found = np.max([np.abs(self._moment(rows, about, x)) for x in
                        (low[:, None], high[:, None], np.maximum(turn, low[:, None]))], axis=0)
        found[found <= self._slack[1]] = 0.0
        return found

    def _moment(self, rows, about, x):
        way = (1.0 - 2.0 * about)[..., None]
        return -(self.starts[rows, 4 + about] + way * (
            x * self.starts[rows, 2 - about] + x**2 / 2 * self.loads[rows, 2 - about]))


def _turn(shear, load, long):
    """How far along a moment is where it is the largest, between the ends: where the shear that is
    ``shear`` at the start and changes with the ``load`` passes through 0; at an end if it
    doesn't."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(load != 0, np.clip(-shear / load, 0.0, long), 0.0)


class Runs:
    """The runs that the members of a project buckle in (a Lengths), and each member by itself.

    Every run is a row of steps: the members that it passes, in order. A member is in three of
    them: ``of`` (members, 3) has the numbers of its runs about its y axis and about its z axis,
    and of the one that is it alone. Which of the three is asked for is ``which``, 0, 1 or 2. A
    ring, which has no ends, is none: its members' runs are they alone."""

    def __init__(self, lengths):
        count = len(lengths.ids)
        steps, first = [(row, True, 0) for row in range(count)], list(range(count + 1))
        self.of = np.repeat(np.arange(count)[:, None], 3, axis=1)
        self._place = self.of.copy()  # which step of the run the member is
        together, done = lengths.together, np.zeros((count, 2), dtype=bool)
        several = (lengths.count > 1) & ~(lengths.held == RING).any(axis=2)
        for row, axis in np.argwhere(several).tolist():
            if done[row, axis]:
                continue
            passed = lengths.steps(lengths.ids[row], AXES[axis])
            for place, (member, _, about) in enumerate(passed, len(steps)):
                if together[member, about] == together[row, axis]:
                    self.of[member, about] = len(first) - 1
                    self._place[member, about] = place
                    done[member, about] = True
            steps += passed
            first.append(len(steps))
        member, forward, axis = (np.array(part, dtype=np.int64).reshape(-1) for part in
                                 (zip(*steps, strict=True) if steps else ((), (), ())))
        self._member, self._axis, self._forward = member, axis, forward == 1
        self._first = np.array(first)
        self._size = lengths.own[member]
        self._begins = np.cumsum(self._size) - self._size  # all the steps laid end to end
        self.length = np.add.reduceat(self._size, self._first[:-1]) if steps else np.zeros(0)
        self._sign = self._signs(lengths.ways[member][:, ::-1])

    def _signs(self, axes):
        """Which way round the moments of each step are, against those of the run's first step
        when that is passed from its start: 1 or -1, about the axis that it buckles about in
        this run, and about its other one. ``axes`` (steps, 2, 3) are its y and its z."""
        rows, about = np.arange(len(axes)), self._axis
        turned = np.zeros((len(axes), 2), dtype=np.int64)
        for column, mine in enumerate((axes[rows, about], axes[rows, 1 - about])):
            turned[1:, column] = np.cumsum((mine[1:] * mine[:-1]).sum(axis=1) < 0)
        turned -= np.repeat(turned[self._first[:-1]], np.diff(self._first), axis=0)
        # A member that is passed from its end to its start is cut on the other side.
        return np.where(turned % 2, -1.0, 1.0) * np.where(self._forward, 1.0, -1.0)[:, None]

    def forward(self, rows, which):
        """Whether the run ``which`` of each of the members ``rows`` passes it from its start to
        its end."""
        return self._forward[self._place[rows, which]]

    def middle(self, rows, which):
        """How far from the first end of the run ``which`` of each of the members ``rows`` the
        middle of that member is."""
        place = self._place[rows, which]
        first = self._first[self.of[rows, which]]
        return self._begins[place] - self._begins[first] + self._size[place] / 2

    def largest(self, values, rows, which, axis):
        """The largest of ``values`` along the run ``which`` of each of the members ``rows``:
        (rows, combinations). They are the members' own (members, combinations), or those
        about their y and z axes (members, 2, combinations), and those that go with the
        member's own ``axis``, 0 or 1, are taken of the others in the run."""
        other = self._axis[self._place[rows, which]] != axis
        asked, back = np.unique(2 * self.of[rows, which] + other, return_inverse=True)
        step, place, begins = self._steps(asked // 2)
        member = self._member[step]
        found = (values[member] if values.ndim == 2 else
                 values[member, self._axis[step] ^ (asked % 2)[place]])
        return np.maximum.reduceat(found, begins, axis=0)[back]

    def _steps(self, run):
        """The steps of the runs ``run``, one run's after another's, whose they are, as places in
        ``run``, and where each one's begin."""
        count = self._first[run + 1] - self._first[run]
        begins = np.cumsum(count) - count
        place = np.repeat(np.arange(len(run)), count)
        return (self._first[run] - begins)[place] + np.arange(count.sum()), place, begins

    def most(self, forces, rows, which, axis, start, over):
        """The largest moment, whichever way, along what moments() has the diagram of for the same
        arguments: (rows, combinations). It can be at a joint between two points of that."""
        run, other = self.of[rows, which], self._axis[self._place[rows, which]] != axis
        step, place, begins = self._steps(run)
        size = self._size[step]
        low = (self._begins[self._first[run]] + start)[place] - self._begins[step]
        low, high = np.clip(low, 0.0, size), np.clip(low + over[place], 0.0, size)
        ahead, reaches = self._forward[step], high > low
        low, high = np.where(ahead, low, size - high), np.where(ahead, high, size - low)
        found = forces.most(self._member[step], self._axis[step] ^ other[place], low, high)
        return np.maximum.reduceat(np.where(reaches[:, None], found, 0.0), begins, axis=0)

    def moments(self, forces, rows, which, axis, start=0.0, over=None):
        """The moments along the run ``which`` of each of the members ``rows``, about its own
        ``axis``, 0 or 1, and with the signs that they have in it: (rows, POINTS,
        combinations), from ``forces`` (Forces). Of a part of the run, if it is said how far
        from the run's first end each ``start``s and how long it is (``over``)."""
        place, run = self._place[rows, which], self.of[rows, which]
        other = (self._axis[place] != axis).astype(np.int64)
        over = self.length[run] if over is None else over
        at = (self._begins[self._first[run]] + start)[:, None] + over[:, None] * ALONG
        step = np.clip(np.searchsorted(self._begins, at, side="right") - 1,
                       self._first[run][:, None], self._first[run + 1][:, None] - 1)
        x = np.clip(at - self._begins[step], 0.0, self._size[step])
        x = np.where(self._forward[step], x, self._size[step] - x)
        found = forces.moments(self._member[step], self._axis[step] ^ other[:, None], x)
        sign = self._sign[step, other[:, None]] * self._sign[place, other][:, None]
        return found * sign[..., None]


@dataclass
class Spans:
    """The lengths that members buckle over, as a code's checks take them: arrays with a row to
    each member. ``strong`` is the member's own axis, 0 or 1, that is y here.

    ``length`` (members, 2) is how long it is when it buckles about y and about z, k included, 0
    if it is held all along, and ``sways`` (members, 2) says that its ends move apart sideways as
    it does, as k is over 1. ``braced`` (members, 2) is how long it would be if they didn't, with a
    k of no more than 1, and ``tall`` says that it rises by more than 45 degrees, like a column.
    ``turns`` says whether a beam of it can turn over, and ``lateral`` is the length between the
    points that keep it from that, 0 if it can't or is held all along.

    ``which`` (members, 3) is the run (Runs) to take the forces along each of the three lengths
    from, and ``known`` (members, 3) whether that is what the length is, so that the moments
    along it are known.

    ``free`` says that nothing holds one end of the lateral length, and ``flip`` that it is the
    end towards the first one of its run. The moments along the lateral length are those along
    the part of the run ``run`` that is ``over`` long and starts at ``start``: all of it, or as
    much of it around the member as the length has, and at least the member. A cantilever's
    are known by that, too. ``beyond`` says that a length that isn't known goes on past the
    ends of its member, to joints that loads may act at.

    ``sides`` (members, 2) is where its loads act: how far from the middle of its depth, as a part
    of half of it, towards the side that its own z points to (y, if it is the stronger about z).
    Of two that differ, the one that lets it turn over sooner counts. ``factor`` is the moment
    factor that was typed, NaN if none was."""

    strong: np.ndarray
    length: np.ndarray
    sways: np.ndarray
    braced: np.ndarray
    tall: np.ndarray
    turns: np.ndarray
    lateral: np.ndarray
    which: np.ndarray
    known: np.ndarray
    free: np.ndarray
    flip: np.ndarray
    run: np.ndarray
    start: np.ndarray
    over: np.ndarray
    beyond: np.ndarray
    sides: np.ndarray
    factor: np.ndarray

    def take(self, rows):
        """The Spans of the members ``rows``."""
        return Spans(*(getattr(self, field.name)[rows] for field in fields(self)))


def spans(project, lengths, runs):
    """The Spans of a project's members, from their ``lengths`` (Lengths) and the ``runs`` of
    them."""
    rows = np.arange(len(lengths.ids))
    strong = np.where(lengths.weak == 0, 1, 0)
    weak = 1 - strong
    turns = lengths.weak >= 0
    ring = (lengths.held == RING).any(axis=2)
    lateral = np.where(turns, lengths.lateral, 0.0)
    which, known = np.empty((len(rows), 3), dtype=np.int64), np.empty((len(rows), 3), dtype=bool)
    for column, (axis, length) in enumerate(((strong, lengths.length[rows, strong]),
                                             (weak, lengths.length[rows, weak]),
                                             (weak, lateral))):
        found = lengths.found[rows, axis]
        run = ~ring[rows, axis] & (np.abs(length - found) <= SAME * found)
        which[:, column] = np.where(run, axis, 2)
        known[:, column] = run | (np.abs(length - lengths.own) <= SAME * lengths.own)
    run = np.where(ring[rows, weak], 2, weak)
    whole, own, middle = runs.length[runs.of[rows, run]], lengths.own, runs.middle(rows, run)
    over = np.where(known[:, 2], np.where(which[:, 2] == 2, own, whole),
                    np.clip(lateral, own, whole))
    start = np.clip(middle - over / 2, 0.0, whole - over)
    free, tips = lengths.free, lengths.held[rows, weak] == FREE
    first, last = np.where(runs.forward(rows, run), tips.T, tips.T[::-1])
    flip = free & first & (~last | (middle < whole / 2))  # of two free ends, the nearer one
    known[:, 2] |= free
    k = np.stack([lengths.k[rows, strong], lengths.k[rows, weak]], axis=1)
    length = np.stack([lengths.length[rows, strong], lengths.length[rows, weak]], axis=1)
    level = np.hypot(lengths.along[:, 0], lengths.along[:, 1])
    sides, factor = _sides(project, lengths, strong, level)
    return Spans(strong, k * length, k > 1 + 1e-9, np.minimum(k, 1.0) * length, level < LEVEL,
                 turns, lateral, which, known, free, flip, run, start, over,
                 ~known[:, 2] & (lateral > own), sides, factor)


def _sides(project, lengths, strong, level):
    """Spans.sides and Spans.factor. If nobody typed where a member's loads act, they act on the
    upper flange of one that is ``level`` and upright, or at its shear centre if it would turn over
    sooner then, as under a load that lifts it; and for any other, on whichever flange is the
    worse."""
    rises = lengths.ways[np.arange(len(strong)), strong, 2]  # of the way it bends
    upright = (level >= LEVEL) & (np.abs(rises) >= LEVEL * level)
    top = np.where(upright & (rises < 0), -1.0, 1.0)
    sides = np.stack([top, np.where(upright, 0.0, -1.0)], axis=1)
    factor = np.full(len(strong), np.nan)
    for mid, typed in project.member_design.items():
        row = lengths.row[mid]
        if typed.loads_at is not None:
            sides[row] = {"top": 1.0, "centre": 0.0, "bottom": -1.0}[typed.loads_at] * top[row]
        if typed.moment_factor is not None:
            factor[row] = typed.moment_factor
    return sides, factor


@dataclass
class Acting:
    """What acts along the lengths that some members buckle over (``spans``, their Spans), in each
    combination: none of it negative but the diagrams and the load.

    ``N`` (members, 2, combinations) is the largest compression along the lengths that buckle
    about y and about z, ``My`` (members, 3, combinations) the largest moment about y along
    each of these and along the lateral length, and ``Mz`` (members, 2, combinations) that about
    z along the first two. ``pulled`` (members, combinations) is the largest tension in the member
    itself, and ``own`` (members, 2, combinations) its own largest moments about y and about z.

    ``along_y`` is the diagram of My along the length that buckles about y, and ``along_z`` that of
    Mz along the one about z: (members, combinations, POINTS), the member's own where a length
    isn't known (Spans.known). ``along_lateral`` is that of My along the lateral length, or the
    part of the run around the member that Spans.run has. It is positive where it compresses
    the side that Spans.sides counts towards, and its first end is the one that is held, if
    only one is. ``load`` (members, combinations) is the uniform load on the member itself that
    pushes from that side.

    ``cls`` (members, 2, combinations) is the class of the section where it is used the most along
    the length that buckles about y, and along the one about z or the lateral one, the worst
    there is where it is used about as much. It is None if nobody said how much the sections are
    used."""

    spans: Spans
    N: np.ndarray
    My: np.ndarray
    Mz: np.ndarray
    pulled: np.ndarray
    own: np.ndarray
    along_y: np.ndarray
    along_z: np.ndarray
    along_lateral: np.ndarray
    load: np.ndarray
    cls: np.ndarray | None = None


def acting(forces, largest, runs, held, rows, used=None):
    """The Acting of the members ``rows``, from the ``forces`` (Forces), what its largest() gives,
    the ``runs`` and the Spans ``held`` of all the members. ``used`` (CLASSES, members,
    combinations) says how much the axial force and the moments use the section of each member at
    the most: at all of its places, then where it is of class 2 or worse, of class 3 or 4, and of
    class 4, 0 if there is no such place."""
    here = held.take(rows)
    strong, weak, which = here.strong, 1 - here.strong, here.which
    pressed, bent = largest.pressed, largest.bent

    def along(column, axis):
        return np.moveaxis(runs.moments(forces, rows, which[:, column], axis), 1, 2)

    lateral = runs.moments(forces, rows, here.run, strong, here.start, here.over)
    lateral = np.moveaxis(lateral, 1, 2) * np.where(strong == 0, -1.0, 1.0)[:, None, None]
    lateral[here.flip] = lateral[here.flip][..., ::-1]
    My = [runs.largest(bent, rows, which[:, column], strong) for column in range(3)]
    free = np.flatnonzero(here.free)
    if len(free):  # its moments are known along the part of the run that a typed length has
        My[2][free] = runs.most(forces, rows[free], here.run[free], strong[free],
                                here.start[free], here.over[free])
    return Acting(
        here,
        N=np.stack([runs.largest(pressed, rows, which[:, 0], strong),
                    runs.largest(pressed, rows, which[:, 1], weak)], axis=1),
        My=np.stack(My, axis=1),
        Mz=np.stack([runs.largest(bent, rows, which[:, column], weak) for column in range(2)],
                    axis=1),
        pulled=largest.pulled[rows],
        own=np.stack([bent[rows, strong], bent[rows, weak]], axis=1),
        along_y=along(0, strong), along_z=along(1, weak), along_lateral=lateral,
        load=-forces.loads[rows, 2 - strong],
        cls=None if used is None else _classes(runs, here, rows, used))


def _classes(runs, here, rows, used):
    """Acting.cls. Each length is looked at by itself. Of a column that is held sideways part way
    up, the lower part buckles sideways as it would alone, whatever the section is like where the
    upper part is used more."""
    found = []
    for column in range(3):
        most = [runs.largest(its, rows, here.which[:, column], here.strong) for its in used]
        found.append(1 + sum((its > 0) & (its >= most[0] * (1 - NEAR)) for its in most[1:]))
    of_y, of_z, lateral = found
    # A member that is held all along from turning over has no lateral length.
    return np.stack([of_y, np.where(here.lateral[:, None] > 0, np.maximum(of_z, lateral), of_z)],
                    axis=1)

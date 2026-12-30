"""How long each member is when it buckles: how far apart the points are that hold it.

A member that is pushed along its length buckles sideways between the points that hold it, and a
beam turns over between those that keep its compression flange in line. survey() works these out
from the model, for every member at once, about the principal axes of its section that the
analysis takes as its local y and z: when it buckles about y it moves along its z, and about z
along its y.

- A joint holds a member against moving one way if a support there does, or if another member
  there runs that way at least in part: more than 15 degrees out of square to it. Whether what
  that member leads to is itself held isn't looked at, but one that leads only to a free tip
  holds nothing.
- Where nothing holds it and a member goes on in line, within 10 degrees, the two buckle as one.
  A column drawn in four pieces with nothing joined between them is a run as long as all four.
- The last joint of a run, where no member goes on in line, is taken to hold it if other members
  are joined there, even if none of them runs that way (JOINED), and is a free end if there are
  none.

The length of a run times k is the length that a code's formulas take. k is 1 where both ends
are held, which supposes that they can't move sideways, and 2 where one is free. What was typed
of a member (Project.member_design) takes the place of what is found here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import product

import numpy as np

from .. import sections
from ..geometry import many_axes

__all__ = ["AXES", "FREE", "HELD", "JOINED", "RING", "SLENDER", "Lengths", "Run", "survey"]

#: The axes a member buckles about, in the order of the columns of the arrays of Lengths.
AXES = ("y", "z")
#: The local axes that a member moves along as it buckles about each of them: z, and y.
WAYS = (2, 1)
#: What is at an end of a run: something that holds it; other members joined there, none of
#: which holds it, so that it is only taken to; nothing, a free end; or no end at all, for the
#: members of a ring that nothing holds.
HELD, JOINED, FREE, RING = range(4)
#: The sine of how far out of square to a movement a member runs, or a support acts, to stop it.
HOLDS = math.sin(math.radians(15.0))
#: The cosine of the kink up to which one member goes on from another.
IN_LINE = math.cos(math.radians(10.0))
#: A run of several members more slender than this is one to look at: the joints between them
#: may hold it in a way that Flexus can't tell. AISC 360-22 E2 advises no more than 200.
SLENDER = 200.0
#: About the most pairs of members meeting at joints that are looked at in one go.
PAIRS = 2_000_000


@dataclass(frozen=True)
class Run:
    """What one member buckles over about one axis.

    ``found`` is the length (m) between the points that hold it, ``ends`` the nodes there, and
    ``held`` what is at each (HELD, JOINED, FREE or RING). ``count`` is how many members in line
    are in it, and ``found_k`` the k that its ends say, or None if nothing holds it.

    ``length`` and ``k`` are the ones to use: what was typed, or what was found.
    ``slenderness`` is k times the length over the section's radius of gyration ``radius`` (m),
    None if k isn't known. ``to_look_at`` says that a person should give the length: nothing
    holds the member, or it is part of a very slender run of several."""

    found: float
    ends: tuple
    held: tuple
    count: int
    found_k: float | None
    length: float
    k: float | None
    length_typed: bool
    k_typed: bool
    radius: float
    slenderness: float | None
    to_look_at: bool


class Lengths:
    """The runs of all the members of a project, in arrays with a row to each member (``ids``;
    ``row`` finds one) and a column to each of the AXES. survey() makes it.

    ``own`` (M,) are the members' own lengths, ``found``, ``count``, ``found_k``, ``length``,
    ``k``, ``length_typed``, ``k_typed``, ``radius``, ``slenderness`` and ``to_look_at`` (M, 2)
    are as in Run, with NaN for None, and ``held`` (M, 2, 2) has what is at each member's start
    and end side. ``together`` (M, 2) is a number that the members of one run share, and
    ``unsure`` (M, 2) whether the length found is one to look at, typed over or not. ``along``
    (M, 3) is which way each member runs, from its start to its end, and ``ways`` (M, 2, 3)
    which way it moves when it buckles about each axis.

    ``weak`` (M,) is the axis (0 or 1) that a beam of the section moves sideways about when it
    turns over, or -1 for a section that can't: a round or square tube, or a solid of either
    shape. ``lateral`` (M,) is the length to use for that, NaN where it can't: what was typed
    (``lateral_typed``), or the length to use about that axis, as what keeps the member from
    moving sideways is taken to keep it from turning over too.

    ``free`` (M,) says that its run about that axis has a free end, so that it turns over as a
    cantilever does. Nothing that is typed changes that: a support at the end does. A length
    typed about the axis with a k of 1 or less isn't how far such a member sticks out, but how
    long a strut with pinned ends is that buckles at the same force, as a buckling study gives
    it: lateral is then the length that was found."""

    def __init__(self, project, ids, axes, own, found, count, held, together, last, ahead,
                 radius, weak, node):
        self.ids, self.own, self.found, self.count, self.held = ids, own, found, count, held
        self.together, self.along, self.ways = together, axes[:, 0], axes[:, WAYS]
        self.radius, self.weak = radius, weak
        self.row = {mid: k for k, mid in enumerate(ids)}
        self._nodes = list(project.nodes)
        self._last, self._ahead, self._node = last, ahead, node
        free, ring = (held == FREE).sum(axis=2), (held == RING).any(axis=2)
        self.found_k = np.where(ring | (free == 2), np.nan, 1.0 + free)
        with np.errstate(divide="ignore", invalid="ignore"):
            slender = (count > 1) & (self.found_k * found / radius > SLENDER)
        self.unsure = np.isnan(self.found_k) | slender
        self.length, self.k = found.copy(), self.found_k.copy()
        self.length_typed = np.zeros(found.shape, dtype=bool)
        self.k_typed = np.zeros(found.shape, dtype=bool)
        self.lateral_typed = np.zeros(len(ids), dtype=bool)
        for mid, typed in project.member_design.items():
            self._take(self.row[mid], typed)
        about = np.arange(len(ids)), np.maximum(weak, 0)
        self.free = (weak >= 0) & (free[about] > 0)
        length, k = self.length[about], self.k[about]
        pinned = (self.free & self.length_typed[about] & (length > 0)
                  & self.k_typed[about] & (k <= 1 + 1e-9))
        self.lateral = np.where(weak >= 0, np.where(pinned, found[about], length), np.nan)
        for mid, typed in project.member_design.items():
            row = self.row[mid]
            if typed.length_lt is not None and weak[row] >= 0:
                self.lateral[row], self.lateral_typed[row] = typed.length_lt, True
        with np.errstate(divide="ignore", invalid="ignore"):
            self.slenderness = self.k * self.length / radius
        self.to_look_at = self.unsure & ~self.length_typed & ~self.k_typed

    def _take(self, row, typed):
        """Use what was ``typed``, a MemberDesign, of the member in ``row``."""
        for axis, (length, k) in enumerate(((typed.length_y, typed.k_y),
                                            (typed.length_z, typed.k_z))):
            if length is not None:
                self.length[row, axis], self.length_typed[row, axis] = length, True
                if np.isnan(self.k[row, axis]):
                    self.k[row, axis] = 1.0  # what holds it is known to whoever typed it
            if k is not None:
                self.k[row, axis], self.k_typed[row, axis] = k, True

    def run(self, mid, axis):
        """The Run of member ``mid`` about ``axis``, one of AXES."""
        r, a = self.row[mid], AXES.index(axis)
        number = [float(array[r, a]) for array in (self.found_k, self.k, self.slenderness)]
        found_k, k, slenderness = (None if math.isnan(value) else value for value in number)
        return Run(float(self.found[r, a]), tuple(self._nodes[n] for n in self._last[r, a]),
                   tuple(int(h) for h in self.held[r, a]), int(self.count[r, a]), found_k,
                   float(self.length[r, a]), k, bool(self.length_typed[r, a]),
                   bool(self.k_typed[r, a]), float(self.radius[r, a]), slenderness,
                   bool(self.to_look_at[r, a]))

    def members(self, mid, axis):
        """The numbers of the members in member ``mid``'s run about ``axis``, in order along it."""
        return [self.ids[row] for row, _, _ in self.steps(mid, axis)]

    def steps(self, mid, axis):
        """The members in member ``mid``'s run about ``axis``, in order along it, each as its row,
        whether the run passes it from its start to its end, and which of its own AXES, 0 or
        1, it buckles about."""
        before, after = self._walked(mid, axis)
        back = [(state // 4, state // 2 % 2 == 0, state % 2) for state in reversed(before[1:])]
        return back + [(state // 4, state // 2 % 2 == 1, state % 2) for state in after]

    def nodes(self, mid, axis):
        """The numbers of the nodes along member ``mid``'s run about ``axis``, in order from the
        first of its ends to the last. A ring's first is its last too."""
        before, after = self._walked(mid, axis)
        return [self._nodes[self._node[state // 2]] for state in (*reversed(before), *after)]

    def _walked(self, mid, axis):
        """The member ends that the run passes, from member ``mid``'s start back to the run's
        first end, and from its end on to the last: numbered as in _follow. Those of a ring
        are all on the end's side."""
        r, a = self.row[mid], AXES.index(axis)
        after = self._from(4 * r + 2 + a)
        ring = self.held[r, a, 0] == RING and self.held[r, a, 1] == RING
        return ([4 * r + a] if ring else self._from(4 * r + a)), after

    def _from(self, state):
        first, passed, seen = state // 4, [state], {state}
        while (ahead := int(self._ahead[state])) != state and ahead // 4 != first \
                and ahead not in seen:
            state = ahead
            passed.append(state)
            seen.add(state)
        return passed


def survey(project):
    """The Lengths of ``project``'s members."""
    ids, members = list(project.members), list(project.members.values())
    place = {nid: k for k, nid in enumerate(project.nodes)}
    xyz = np.array(list(project.nodes.values()), dtype=float).reshape(-1, 3)
    # The ends of the members: 2 m is the start of the member in row m, and 2 m + 1 its end.
    node = np.array([(place[m.start], place[m.end]) for m in members], dtype=np.int64).ravel()
    turn, radii, weak = _of_sections(project, members)
    roll = np.radians(np.array([m.roll for m in members], dtype=float) + turn)
    axes, own = many_axes(xyz[node[0::2]], xyz[node[1::2]], roll)
    ways = axes[:, WAYS]
    onward = np.empty((len(node), 3))  # which way each end points, away from its member
    onward[0::2], onward[1::2] = -axes[:, 0], axes[:, 0]

    fixed = np.zeros((len(xyz), 3), dtype=bool)
    for nid, dofs in project.supports.items():
        fixed[place[nid]] = [dof in dofs for dof in ("ux", "uy", "uz")]
    loose = _loose(node, fixed.any(axis=1))
    flat = project.settings.planar
    if flat:  # a planar frame doesn't say what holds it out of its plane: its supports do
        fixed[[place[nid] for nid in project.supports], 1] = True
    way = np.repeat(ways, 2, axis=0)  # (2 M, 2, 3)
    held = np.sqrt((fixed[node][:, None] * way**2).sum(axis=2)) > HOLDS
    joined, on = _meet(node, onward, way, loose, flat, held)
    ahead = _ahead(held, on, way)
    length, count, last, ring = _follow(ahead, own)

    kind = np.where(held, HELD, np.where(joined[:, None], JOINED, FREE))
    at = np.where(ring, RING, kind.ravel()[last]).reshape(-1, 2, 2).swapaxes(1, 2)
    length, count = (part.reshape(-1, 2, 2).swapaxes(1, 2) for part in (length, count))
    rings = (at == RING).all(axis=2)  # a member of a ring: both its ways round are the ring
    found = np.where(rings, length[:, :, 0], own[:, None] + length.sum(axis=2))
    count = np.where(rings, count[:, :, 0], 1 + count.sum(axis=2))
    last = last.reshape(-1, 2, 2).swapaxes(1, 2)
    # The two ends where a run stops are no other's, so they number it.
    together = last.min(axis=2) * len(ahead) + last.max(axis=2)
    return Lengths(project, ids, axes, own, found, count, at, together, node[last // 2], ahead,
                   radii, weak, node)


def _of_sections(project, members):
    """Of each member's section: its principal angle (degrees), its radii of gyration about the
    principal axes that are the member's y and z (M, 2), and the axis, 0 or 1, that a beam of it
    is the weaker about, or -1 if it is as strong about both."""
    names = {name: k for k, name in enumerate(project.sections)}
    turns, radii, weak = [], [], []
    for section in project.sections.values():
        found = sections.properties(section)
        turns.append(found.alpha)
        radii.append((found.iu, found.iv))
        weak.append(-1 if math.isclose(found.Iu, found.Iv, rel_tol=1e-6)
                    else int(found.Iv < found.Iu))
    of = np.array([names[m.section] for m in members], dtype=np.int64)
    return (np.array(turns, dtype=float)[of], np.array(radii, dtype=float).reshape(-1, 2)[of],
            np.array(weak, dtype=np.int64)[of])


def _loose(node, anchored):
    """Whether each member end is where a branch starts that leads only to free tips, so that
    the member holds nothing there: a cantilever, seen from what carries it. ``anchored`` says
    which nodes a support keeps from moving."""
    ends, nodes = len(node), len(anchored)
    count = np.bincount(node, minlength=nodes).tolist()
    # The sum of the ends at each node that haven't been cut off: where one is left, that one.
    left = np.bincount(node, weights=np.arange(ends), minlength=nodes).astype(np.int64).tolist()
    loose = np.zeros(ends, dtype=bool)
    tips = [n for n in range(nodes) if count[n] == 1 and not anchored[n]]
    cut = {}  # the end that was cut off at each node that became a tip, in that order
    while tips:
        n = tips.pop()
        if count[n] != 1:
            continue  # what was left of its member's other end has gone
        cut[n] = left[n]
        root = left[n] ^ 1
        r = int(node[root])
        loose[root] = True
        count[n], count[r] = 0, count[r] - 1
        left[r] -= root
        if count[r] == 1 and not anchored[r]:
            tips.append(r)
    # Seen from its tip, a branch leads to what carries it, if anything does.
    for tip in reversed(cut.values()):
        r = int(node[tip ^ 1])
        loose[tip] = not anchored[r] and not count[r] and (r not in cut or loose[cut[r]])
    return loose


def _meet(node, onward, way, loose, flat, held):
    """What the members that meet at each joint do for each other, for each member end: whether
    others are joined there but for loose ones, and the end there of the member that goes on in
    line, or -1. Marks in ``held`` (2 M, 2) the ends that another member holds."""
    joined = np.zeros(len(node), dtype=bool)
    on = np.full(len(node), -1, dtype=np.int64)
    count = np.bincount(node)
    by_node, first = np.argsort(node, kind="stable"), np.cumsum(count) - count
    for many in np.unique(count[count > 1]).tolist():  # the joints of as many members at once
        joints = by_node[first[count == many][:, None] + np.arange(many)]
        some, wide = max(1, PAIRS // many**2), min(many, max(1, PAIRS // many))
        for j, i in product(range(0, len(joints), some), range(0, many, wide)):
            there = joints[j:j + some]  # (n, many), and those of them looked at now:
            these = there[:, i:i + wide]
            run = onward[there].swapaxes(1, 2)
            forward = -(onward[these] @ run)  # (n, these, there)
            others = these[:, :, None] != there[:, None]
            line = others & (forward >= IN_LINE)
            others &= ~line & ~loose[there][:, None]
            joined[these] = others.any(axis=2)
            for axis in range(2):
                along = way[these, axis]
                stops = np.abs(along @ run) > HOLDS
                if flat:  # what is joined there is taken to hold it out of the frame's plane
                    stops |= np.abs(along[:, :, 1:2]) > HOLDS
                held[these, axis] |= (stops & others).any(axis=2)
            best = np.where(line, forward, -2.0).argmax(axis=2)  # the straightest
            on[these] = np.where(line.any(axis=2), np.take_along_axis(there, best, axis=1), -1)
    return joined, on


def _ahead(held, on, way):
    """The step from each member end to the next along its run, for each axis: numbered twice the
    end plus the axis, (4 M,). An end that is held, or where no member goes on, is its own."""
    ends = np.arange(len(on))
    ahead = 2 * ends[:, None] + np.arange(2)
    for axis in range(2):
        go = np.flatnonzero(~held[:, axis] & (on >= 0))
        beyond = on[go] ^ 1  # the other end of the member that goes on
        along = way[go, axis]
        # It buckles about whichever of its own axes moves it the same way.
        same, cross = (np.abs(np.einsum("ij,ij->i", way[beyond, a], along))
                       for a in (axis, 1 - axis))
        ahead[go, axis] = 2 * beyond + np.where(same >= cross - 1e-9, axis, 1 - axis)
    return ahead.ravel()


def _follow(ahead, own):
    """Where each step of _ahead leads in the end: how long the members passed are together, how
    many they are, the last step, and whether there is none, because the run closes on itself.
    The length and count of such a one are those of the ring, and its last step the one of the
    ring that comes first."""
    steps = len(ahead)
    last = ahead
    moves = ahead != np.arange(steps)
    length = np.where(moves, own[ahead // 4], 0.0) if steps else np.zeros(0)
    count = moves.astype(np.int64)
    for _ in range(max(steps, 1).bit_length()):  # each round doubles how far they have gone
        if not moves[last].any():
            break
        length, count, last = length + length[last], count + count[last], last[last]
    ring = moves[last] if steps else moves
    known = {}
    for step in np.flatnonzero(ring).tolist():
        path, place = [], {}
        while step not in known and step not in place:
            place[step] = len(path)
            path.append(step)
            step = int(ahead[step])
        if step in place:
            around = path[place[step]:]
            known[step] = float(own[[s // 4 for s in around]].sum()), len(around), min(around)
        for passed in path:
            known[passed] = known[step]
    if known:
        last = last.copy()
    for step, (long, many, first) in known.items():
        length[step], count[step], last[step] = long, many, first
    return length, count, last, ring

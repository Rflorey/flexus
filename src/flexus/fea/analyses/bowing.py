"""The beams of a frame, each cut into parts, as they bow under what squeezes them.

An element takes a cubic for the shape that it bends in, which is what the forces on its ends bend
it into. Squeezed hard, a beam bows into other shapes. So it is cut into PARTS here, with an axial
force that goes in a straight line from its start to its end, as that of a column does that carries
its own weight. The nodes between the parts, and the ends of the beam that are released, go where
the beam is in balance, which is worked out beam by beam: so all that a frame has to do with is
what acts on the ends of its beams, and how far those go. second_order.py is what this is for.

A strut whose ends can turn freely buckles by itself, whatever the frame does, and so does a member
that something holds between its ends which isn't in the model. That is for the check of the member,
so here either of them bows as such a strut does under MOST of what buckles it. What squeezes them
beyond that pushes on their ends, as it does on those of a straight bar that leans.

How a compression makes a beam twist isn't in it. The beams here know nothing of the warping that
holds an open section against that.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import scipy.sparse as sp

from ..elements import beam as element

__all__ = ["SMALL", "Beams"]

#: How many parts each beam is cut into.
PARTS = 4
#: The part of what buckles a strut with free ends that one bows under at the most.
MOST = 0.9
#: How often the span is halved in which a strut may come to rest, and the part of what buckles one
#: between its ends that it goes up to.
HALVINGS, UP_TO = 45, 0.99
#: How closely what a beam pulls has to go with how long it is, as a strain.
FITS = 1e-10
#: What is less than this part of 1 is rounding.
ROUNDING = 1e-9
#: Less than this times E I / L² doesn't buckle a beam between its ends, however those are held.
SAFE = 2.0
#: What is too small a strain to look at.
SMALL = 1e-5
#: Half of the square of what is a long way for a beam to turn: about 1 in 22.
FAR = 1e-3


def _cut():
    """A beam 1 long, with an E I of 1, that is cut into PARTS and bends in one plane. The unknowns
    are how far each node along it goes across it, and how much it turns there. This is its
    stiffness, ``bends``, and what shear changes in that, ``shears``; what is taken off it by a
    squeeze of 1 that is all at its start and dies out towards its end, ``start``, by one that is
    the other way round, ``end``, and by one that pushes only its two ends, ``chord``; and what a
    load of 1 along it does, ``load``."""
    size, h, own = 2 * (PARTS + 1), 1 / PARTS, [1, 5, 7, 11]
    plain = element.local_stiffness(1, 1, 1, 1, 1, 1, h)
    sheared = element.local_stiffness(1, 1, 1, 1, 1, 1, h, 12 / h**2, 12 / h**2)  # a ratio of 1
    even = element.geometric_stiffness(1, 1, 1, 1, h)
    uneven = h * element.uneven_geometric_stiffness(1, h)
    load = element.uniform_load_vector((0, 1, 0), h)
    found = {name: np.zeros((size, size)) for name in ("bends", "shears", "start", "end", "chord")}
    found["load"] = np.zeros(size)
    for part in range(PARTS):
        at, middle = np.arange(4) + 2 * part, (part + 0.5) * h
        for name, matrix in (("bends", plain), ("shears", 2 * sheared - plain),
                             ("start", (1 - middle) * even - uneven),
                             ("end", middle * even + uneven)):
            found[name][np.ix_(at, at)] += matrix[np.ix_(own, own)]
        found["load"][at] += load[own]
    found["chord"][np.ix_([0, -2], [0, -2])] = [[1, -1], [-1, 1]]
    return SimpleNamespace(**found)


CUT = _cut()
#: What the stiffness of a beam that is cut is put together from, a row to each: all of its numbers.
PIECES = np.array([CUT.bends, CUT.shears, -CUT.start, -CUT.end, -CUT.chord]).reshape(5, -1)
#: The unknowns at the two ends of a beam that is cut, those between them, and where its nodes are.
ENDS, BETWEEN = [0, 1, 2 * PARTS, 2 * PARTS + 1], list(range(2, 2 * PARTS))
ALONG = np.linspace(0.0, 1.0, PARTS + 1)


def times(matrix, vectors):
    """The ``matrix`` of each row and analysis times its vector."""
    return (matrix @ vectors[..., None])[..., 0]


class Beams:
    """The beams of a frame, ``drawn`` (a Drawn), where what squeezes them pushes them on
    ``pushing`` times as hard as it does. ``within`` (beams, 2) is over how much of its length each
    of them can bow by itself, about its y and about its z: less than 1 where something holds it on
    the way that isn't in the model. ``left`` is a function that says how much of its stiffness in
    bending each has left once so much squeezes it, both (beams, analyses). Without them it is all
    of either.

    A beam bends in two planes, along its y and along its z, or in the one of a frame that is
    planar. A row here is a beam in one of its planes, those of a beam one after another, and any
    number of analyses go side by side. How far the ends of a row go, (rows, analyses, 4), is how
    far its start goes across the beam, as a part of its length, how much it turns, and then the
    same of its end. What acts on them, of the same shape, is in E I / L of the row: moments, and
    forces times the length."""

    def __init__(self, drawn, pushing=1.0, within=None, left=None):
        cases, beams, L = drawn.cases, drawn.beams, drawn.cases.lengths
        self.lengths, self._pushing, ways = L, pushing, _planes(drawn)
        self._planes, self._of = ways.shape[1], np.repeat(np.arange(len(beams)), ways.shape[1])
        of, (cy, cz) = self._of, ways.reshape(-1, 2).T
        released = np.zeros((len(beams), 12), dtype=bool)
        for row, beam in enumerate(beams):
            released[row, list(beam.releases)] = True
        E, G, J = np.array([(beam.material.E, beam.material.G, beam.section.J)
                            for beam in beams]).T
        A, Iy, Iz = cases.sections[:, :3].T
        inertia = cy**2 * Iz[of] + cz**2 * Iy[of]
        EI = E[of] * inertia
        #: What each beam pulls for being stretched by 1: ``stiff``, nothing if an end of it slides.
        self._EA = (E * A)[:, None]
        self.stiff = np.where(released[:, [0, 6]].any(axis=1), 0.0, E * A)[:, None]
        self._unit, self._slender = (EI / L[of])[:, None], (L[of]**2 / EI)[:, None]
        #: How far from its middle a section has its fibres, more or less, as a part of the length.
        self._deep = (np.sqrt(inertia / A[of]) / L[of])[:, None]
        #: The parts of a row's moment that are about the z of the beam and about its y.
        self._shares = np.stack([cy * Iz[of], cz * Iy[of]]) / inertia
        #: What a load case has across each row, (rows, cases), in E I / L³.
        self.across = (cy[:, None] * cases.w[of, 1] + cz[:, None] * cases.w[of, 2]) * (
            L[of] * self._slender[:, 0])[:, None]

        y, z, none = drawn.ways[of, 1], drawn.ways[of, 2], np.zeros((len(of), 3))
        goes = cy[:, None] * y + cz[:, None] * z
        about = cy[:, None] * z - cz[:, None] * y
        #: What it has there of what pushes sideways as well by as much as it presses down along a
        #: beam that rises, along X and along Y, (rows, 2, cases): all of that but what comes down
        #: from its end.
        self.aside = -goes[:, :2, None] * (
            drawn.along[of, 2:] * cases.w[of, 0] * (L[of] * self._slender[:, 0])[:, None])[:, None]
        self._goes, goes = np.stack([cy, cz]), goes / L[of, None]
        rows = np.stack([np.hstack(row) for row in (
            (goes, none, none, none), (none, about, none, none), (none, none, goes, none),
            (none, none, none, about))], axis=1)
        self.turns = _matrix(drawn, rows.reshape(-1, 12), np.repeat(drawn.dofs[of], 4, axis=0))
        along, none = drawn.along / L[:, None], np.zeros((len(beams), 3))
        self.stretch = _matrix(drawn, np.hstack([-along, none, along, none]), drawn.dofs)
        along = np.where(released[:, [3, 9]].any(axis=1), 0.0, G * J)[:, None] * along
        self.twists = _matrix(drawn, np.hstack([none, along, none, -along]), drawn.dofs)

        gone = np.stack([(released[of, y] | (np.abs(cy) < ROUNDING))
                         & (released[of, z] | (np.abs(cz) < ROUNDING))
                         for y, z in ((1, 2), (5, 4), (7, 8), (11, 10))], axis=1)
        self._keeps = ~gone[:, None, None]
        self._kept = np.zeros((len(of), 1, len(CUT.load), 4))
        self._kept[:, 0, ENDS, range(4)] = ~gone
        kinds, which = np.unique(gone, axis=0, return_inverse=True)
        #: Which of the unknowns of a row go where it is in balance by itself, for each kind there
        #: is of them, and of which kind each row is.
        self._gone = [np.array(sorted(
            BETWEEN + [at for at, out in zip(ENDS, kind, strict=True) if out])) for kind in kinds]
        self._kind = which.ravel()
        even = CUT.start + CUT.end
        #: What buckles a row whose ends are held as the frame has them, in E I / L².
        self._buckles = np.array([1 / np.linalg.eigvals(np.linalg.solve(
            CUT.bends[np.ix_(out, out)], even[np.ix_(out, out)])).real.max()
            for out in self._gone])[self._kind, None]
        #: The strain at which each beam does so, in the plane where that comes first, (beams, 1).
        self.buckling = (self._buckles / self._slender).reshape(len(beams), -1).min(
            axis=1)[:, None] / self._EA
        slack = np.array([[1 / area if beam.shear and area else 0.0 for area in (
            beam.section.Asy, beam.section.Asz)] for beam in beams])[of]
        #: How much a row gives by shear, beside how much it does by bending.
        self._shear = (12 * EI / (G[of] * L[of]**2) * (
            cy**2 * slack[:, 0] + cz**2 * slack[:, 1]))[:, None]
        self._within = np.ones(len(of)) if within is None else np.where(
            np.abs(cz) > np.abs(cy), within[of, 0], within[of, 1])
        #: Which rows buckle by themselves, whatever the frame does.
        self._alone = _loose(drawn, of, about, released, gone) | (self._within < 1)
        self._left = np.ones_like
        nothing = self.bowed(np.zeros((2, len(beams), 1)), np.ones((len(of), 1)))
        self._holds, self._loads, self._left = nothing.holds, nothing.loads, left or np.ones_like

    # ---- how far things go, and what acts on them ---------------------------------------------

    def ends_of(self, moved):
        """How far the ends of the rows go as the nodes have ``moved`` (dofs, analyses)."""
        return np.moveaxis((self.turns @ moved).reshape(len(self._of), 4, -1), 1, 2)

    def on_nodes(self, acts, pulls):
        """The forces on the dofs of the nodes for what ``acts`` on the ends of the rows, and for
        what the beams pull, ``pulls`` (beams, analyses)."""
        acts = np.moveaxis(acts * self._unit[..., None], 2, 1)
        return (self.turns.T @ acts.reshape(self.turns.shape[0], -1)
                + self.stretch.T @ (self.lengths[:, None] * pulls))

    def as_drawn(self, ends, load):
        """What acts on the ends of the rows once those have gone so far, by an ordinary analysis,
        with the ``load`` (rows, analyses) across them."""
        return times(self._holds, ends) - load[..., None] * self._loads

    def uneven(self, load):
        """What loads across the rows put on the dofs of the nodes beside half of each at either
        end: (rows, analyses) of ``load``."""
        acts = load[..., None] * (self._loads - [0.5, 0.0, 0.5, 0.0])
        return self.on_nodes(acts, np.zeros((len(self.lengths), load.shape[1])))

    def uniform(self, load):
        """A ``load`` (rows, analyses) across the rows as one along each beam in its own axes, in
        N/m, (beams, 3, analyses)."""
        load = load * self._unit / self.lengths[self._of][:, None]**2
        return np.stack([np.zeros((len(self.lengths), load.shape[1])), *(
            self._together(goes[:, None] * load) for goes in self._goes)], axis=1)

    def _together(self, values):
        """The sum of the ``values`` (rows, analyses) of each beam."""
        return values.reshape(-1, self._planes, values.shape[1]).sum(axis=1)

    # ---- how they bow ------------------------------------------------------------------------

    def bowed(self, squeeze, load):
        """The rows as they bow under what squeezes their beams at the start and at the end,
        ``squeeze`` (2, beams, analyses), and the ``load`` (rows, analyses) across them.

        ``holds`` (…, 4, 4) says what acts on their ends for how far those go, less ``loads``
        (…, 4). In the same way ``shape`` and ``sags`` say how far all the unknowns of a beam that
        is cut go, and ``gives`` how much further for what is put on them. ``K`` is what holds them,
        ``left`` how much of its stiffness in bending the row has, ``squeezed`` (2, …) what bows it,
        in E I / L², and ``chord`` what pushes its ends alone. From ``most`` on it bows no further,
        and from ``top`` on, or soon after, one without that buckles between its ends.

        What holds a beam on its way keeps a load across it from bowing it as far as one that is
        free there, but the frame that goes sideways still bends all of it. So for the load it is
        squeezed, and bows, only by as much as goes with the square of how much of its length can
        bow, as what buckles that does."""
        p, left = self._pushing * squeeze[:, self._of] * self._slender, self._left(
            squeeze.max(axis=0))[self._of]
        middle, shear, alone = p.mean(axis=0), left * self._shear, self._alone[:, None]

        def buckles(one):
            """What buckles the rows, if ``one`` does those that have all of their stiffness."""
            return left / (1 / one + shear / 12)

        most = np.where(alone, MOST * buckles(math.pi**2), np.inf)
        bows = np.divide(most, middle, out=np.ones_like(middle), where=middle > most)
        (start, end), chord = bows * p, (1 - bows) * middle
        ratio = PARTS**2 * shear  # that of a part
        bends = left / (1 + ratio)
        K, gives, shape = self._freed(np.stack([bends, ratio * bends, start, end, chord], axis=-1),
                                      np.arange(len(left)))
        sags, turned, held = gives @ CUT.load, np.swapaxes(shape, 2, 3), self._within < 1
        loads = turned @ CUT.load
        if held.any():
            bow = self._within[held, None]**2
            _, less, again = self._freed(np.stack(
                [bends[held], (ratio * bends)[held], bow * start[held], bow * end[held],
                 chord[held]], axis=-1), np.flatnonzero(held))
            sags[held] = bow[..., None] * (less @ CUT.load)
            loads[held] = np.swapaxes(again, 2, 3) @ CUT.load
        return SimpleNamespace(
            K=K, gives=gives, shape=shape, sags=load[..., None] * sags,
            holds=turned @ (K @ shape), loads=load[..., None] * loads, load=load,
            left=left, squeezed=np.stack([start, end]), bows=bows, chord=chord, most=most,
            top=np.where(alone, np.inf, UP_TO * buckles(self._buckles)))

    def _freed(self, parts, rows):
        """The ``K``, the ``gives`` and the ``shape`` that bowed() has for some of the ``rows``,
        whose stiffness has so much of each of the PIECES, ``parts`` (rows, analyses, 5)."""
        size, every = len(CUT.load), np.arange(parts.shape[1])
        K = (parts @ PIECES).reshape(*parts.shape[:2], size, size)
        gives = np.zeros_like(K)
        for kind, gone in enumerate(self._gone):
            at = np.ix_(np.flatnonzero(self._kind[rows] == kind), every, gone, gone)
            gives[at] = np.linalg.inv(K[at])
        return K, gives, self._kept[rows] - gives @ (K[..., ENDS] * self._keeps[rows])

    def hold(self, bowed):
        """Whether none of the rows as they are ``bowed`` buckles between its ends."""
        near = bowed.squeezed.max(axis=0) > SAFE * bowed.left
        for kind, gone in enumerate(self._gone):
            of, k = np.nonzero(near & (self._kind == kind)[:, None])
            own = np.linalg.eigvalsh(bowed.K[of, k][:, gone[:, None], gone])
            if (own[:, 0] <= ROUNDING * own[:, -1]).any():
                return False
        return True

    def lost(self, bowed):
        """How much less of what holds their ends the rows have left as they are ``bowed``."""
        return self._holds - bowed.holds

    def acting(self, bowed, ends):
        """What acts on the ends of the rows as they are ``bowed``, once those have gone so far."""
        return times(bowed.holds, ends) - bowed.loads

    def bent(self, bowed, ends):
        """The rows as they are ``bowed`` once their ends have gone so far. ``lines`` is how far all
        their unknowns have; ``short`` (beams, analyses) by how much a beam is shorter for being
        turned and bent, as a strain, ``slack`` by how much less so for each 1 N that it pulls, and
        ``rows`` both of them for each row, the first without what comes of its turning as a whole;
        and ``lever`` (rows, analyses, 4) by how much more so for each 1 that its ends go back.

        A strut that is squeezed by more than what it bows under gives way to that as it did there,
        though in fact it would by ever more. One that something holds on its way doesn't."""
        lines = times(bowed.shape, ends) + bowed.sags
        bows, slopes = bowed.bows[..., None], lines @ (CUT.start + CUT.end)
        per, held = self._pushing * self._slender, (self._within < 1)[:, None] & (bowed.chord > 0)
        slack = np.where(held, 0.0, self._pushing * per * (
            times(bowed.gives, slopes) * slopes).sum(axis=2))
        short = self._pushing / 2 * (lines * slopes).sum(axis=2) + slack * bowed.chord / per
        leans = self._pushing / 2 * (lines[..., -2] - lines[..., 0])**2
        slopes = bows * slopes + (1 - bows) * (lines @ CUT.chord)
        return SimpleNamespace(
            lines=lines, lever=self._pushing * times(np.swapaxes(bowed.shape, 2, 3), slopes),
            short=self._together(short), slack=self._together(slack), rows=(short - leans, slack))

    def longer(self, bent, moved):
        """By how much the beams get longer, as a strain, as the nodes have ``moved`` a little from
        where the rows are ``bent``."""
        return self.stretch @ moved + self._together(
            (bent.lever * self.ends_of(moved)).sum(axis=2))

    def pull(self, bowed, bent, pulls, off):
        """What to take next for what the beams pull, where they are ``bowed`` and ``bent`` as they
        are if they pull ``pulls``, and that is ``off`` by so much from what goes with how long they
        are then.

        What a strut is shorter by for its bow in a plane goes up as 1 over the square of how far
        what squeezes it is from what buckles it there, up to the most that it bows under, and from
        there on by as much for each 1 N as it did there. So from how much that is and how fast it
        changes, this foretells all of it, where Newton's method would take a straight line."""
        beam, at = np.nonzero(~self._fits(off))

        def rows(values):
            """Those of the planes of each of the beams that are off, (…, planes)."""
            return values.reshape(-1, self._planes, pulls.shape[1])[beam, :, at]

        per, stiff = self._pushing * self._slender, self.stiff[beam]
        most, top = rows(bowed.most / per), rows(bowed.top / per).min(axis=1)
        now, off = -pulls[beam, at], off[beam, at]
        bow, rate = (stiff * rows(its) for its in bent.rows)
        straight, beyond = off - now - bow.sum(axis=1), np.maximum(now[:, None] - most, 0)
        bow, bowing = bow - rate * beyond, now[:, None] - beyond
        nearer = np.divide(rate, 2 * bow, out=np.zeros_like(bow), where=bow > 0)

        def over(squeeze):
            """By how much more the struts are squeezed than goes with how long they are."""
            beyond = np.maximum(squeeze[:, None] - most, 0)
            far = 1 - nearer * (squeeze[:, None] - beyond - bowing)
            far = np.where(far > 0, far, np.nan)
            bows = (bow / far**2 + rate / far**3 * beyond).sum(axis=1)
            return straight + squeeze + np.where(np.isnan(bows), np.inf, bows)

        # Each 1 N makes a strut shorter by no less than it does a straight one.
        low, high = np.minimum(now, now - off), np.maximum(now, now - off)
        for _ in range(HALVINGS):
            middle = (low + high) / 2
            enough = over(middle) >= 0
            low, high = np.where(enough, low, middle), np.where(enough, middle, high)
        found = pulls.copy()
        found[beam, at] = -np.where(now > top, top, np.minimum((low + high) / 2, top))
        return found

    def _fits(self, off):
        """Which of the beams pull what goes with how long they are, if that is ``off`` by so
        much."""
        return np.abs(off) <= FITS * self._EA

    def fit(self, off):
        """Whether all of them do."""
        return self._fits(off).all()

    def pulling(self, bent, pulls):
        """What ``pulls`` (beams, analyses) in the beams do to the ends of the rows where those are
        ``bent``."""
        return bent.lever * (self._slender * pulls[self._of])[..., None]

    def turned(self, moved):
        """How far the rows have turned as the nodes have ``moved`` (dofs, analyses)."""
        ends = self.ends_of(moved)
        return ends[..., 2] - ends[..., 0]

    def past_flat(self, ends, pulls, most=False):
        """Which of the beams may have been squeezed the most before the ends of their rows had gone
        so far, or have turned a long way. The two halves of a flat arch are squeezed the most when
        they lie in one line, and then it snaps through. ``pulls`` is what the beams would pull if
        they were no shorter for being turned.

        A beam gets shorter by its load, and longer as it turns by the square of that. So it is
        squeezed the ``most`` where the second is half of the first, and without that this has it
        from a third on, and any that has turned a long way. One that was never squeezed by more
        than SMALL doesn't matter, such as a level beam whose one end has gone down further than its
        other."""
        short = np.maximum(-pulls / self._EA, 0.0)
        turned = self._pushing / 2 * self._together((ends[..., 2] - ends[..., 0])**2)
        flat = ((2 if most else 3) * turned > short) & (short**2 > 4 * SMALL * turned)
        return (self.stiff > 0) & (flat | (not most and turned > FAR))

    # ---- what a frame has of them ------------------------------------------------------------

    def softer(self, bowed, bent=None, part=None):
        """By how much less stiff a frame is, a matrix over the dofs of its nodes, with its rows
        ``bowed``, in one analysis, than as it was drawn: with what its beams pull as it is, or,
        where they are ``bent``, as that changes for the ``part`` (beams, 1) of ``stiff`` that each
        has then."""
        size = len(self._of)
        lost = sp.bsr_matrix((self._unit[..., None] * self.lost(bowed)[:, 0],
                              np.arange(size), np.arange(size + 1)))
        found = self.turns.T @ lost @ self.turns
        if bent is not None:
            whole = self.lengths * self.stiff[:, 0]
            lever = sp.csr_matrix((bent.lever[:, 0].ravel(),
                                   (np.repeat(self._of, 4), np.arange(4 * size))))
            stretch = self.stretch + lever @ self.turns
            found = found + self.stretch.T @ sp.diags(whole) @ self.stretch - (
                stretch.T @ sp.diags(whole * part[:, 0]) @ stretch)
        return found.tocsr()

    def strains(self, pulls):
        """How much each beam is stretched for what it ``pulls``, as a strain: less than nothing
        where it is squeezed."""
        return pulls / self._EA

    def asked(self, pulls, acts):
        """What is asked of each beam as strains, (…, beams, analyses): that of its compression and
        that of its tension, if it ``pulls`` so much, and that of the larger of the moments that act
        on its ends, in each of its rows."""
        bent = np.abs(acts[..., 1::2]).max(axis=2) * self._deep
        return np.stack([np.maximum(-pulls, 0.0) / self._EA, np.maximum(pulls, 0.0) / self._EA,
                         *np.moveaxis(bent.reshape(len(pulls), self._planes, -1), 1, 0)])

    def shears(self, bowed, bent, acts):
        """How much more shear there is across each beam, along its y and along its z, (beams, 2,
        analyses), than across the line between its ends."""
        s, load = ALONG, bowed.load[..., None]
        start, end = bowed.squeezed[..., None]
        start_goes = acts[..., 0] - bowed.chord * (bent.lines[..., -2] - bent.lines[..., 0])
        across = start_goes[..., None] + load * s - (
            start * (1 - s) + end * s) * bent.lines[..., 1::2]
        even = (acts[..., 1] + acts[..., 3])[..., None] + load * (s - 0.5)
        more = np.maximum((np.abs(across) - np.abs(even)).max(axis=2), 0.0)
        more = more * self._unit / self.lengths[self._of][:, None]
        return np.stack([self._together(np.abs(share)[:, None] * more)
                         for share in self._shares], axis=1)

    def starts(self, pulls, acts, twists, load=0.0):
        """What acts on the start of each beam in its own axes, (beams, 6, analyses), where it
        ``pulls``, so much ``acts`` on the ends of its rows, and ``twists`` its start. The shears
        are those that go with the moments at its ends, and with the ``load`` across its rows."""
        found = np.zeros((*pulls.shape[:1], 6, pulls.shape[1]))
        found[:, 0], found[:, 3] = -pulls, twists
        shears = acts[..., 1] + acts[..., 3] - load / 2
        shears = shears * self._unit / self.lengths[self._of][:, None]
        for share, across, about, sign in zip(self._shares, (1, 2), (5, 4), (1, -1), strict=True):
            found[:, across] = self._together(share[:, None] * shears)
            found[:, about] = sign * self._together(share[:, None] * self._unit * acts[..., 1])
        return found


def _planes(drawn):
    """The planes that each beam bends in, by the way it goes across itself then: how much of that
    is along its y and how much along its z, (beams, planes, 2)."""
    if not drawn.planar:
        return np.broadcast_to(np.eye(2), (len(drawn.beams), 2, 2))
    across = np.cross([0.0, 1.0, 0.0], drawn.along)
    return np.einsum("bi,bai->ba", across, drawn.ways[:, 1:])[:, None]


def _matrix(drawn, values, dofs):
    """The sparse matrix with a row of ``values`` at the ``dofs`` of each, but for those that are
    held, which never move."""
    values = np.where(drawn.free[dofs], values, 0.0)
    rows = np.repeat(np.arange(len(values)), values.shape[1])
    found = sp.csr_matrix((values.ravel(), (rows, dofs.ravel())),
                          shape=(len(values), len(drawn.free)))
    found.eliminate_zeros()
    return found


def _loose(drawn, of, about, released, gone):
    """Which rows are of struts whose ends both turn freely: released, or at a node that nothing
    else there bends with and that nothing holds from turning ``about`` that axis of the row."""
    nodes, fixed = drawn.dofs[:, [0, 6]] // 6, ~drawn.free.reshape(-1, 6)[:, 3:]
    bends = ~np.stack([released[:, 4:6].all(axis=1), released[:, 10:12].all(axis=1)], axis=1)
    joined = np.bincount(nodes.ravel(), weights=bends.ravel(), minlength=len(fixed))
    alone = joined[nodes[of]] - bends[of] == 0
    stopped = (fixed[nodes[of]] & (np.abs(about) > ROUNDING)[:, None]).any(axis=2)
    return (gone[:, [1, 3]] | (alone & ~stopped)).all(axis=1)

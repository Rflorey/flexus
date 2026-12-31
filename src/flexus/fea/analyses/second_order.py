"""What a frame's leaning adds to the forces in it, by an analysis of second order: one of the
frame in balance as it leans and as its members bow.

An ordinary analysis, as nearly every other one here is, has the frame in balance as it was drawn.
Once it leans, what comes down through it pushes it further over (P-Δ), and what squeezes a member
that bows pushes that further out (P-δ). second_order() finds where the frame comes to rest with
both, for any number of combinations of its load cases at once. bowing.py has how the beams bow.

It is done in two steps. In the first, the axial forces that push on are those in the frame as it
was drawn, as in most such analyses. That isn't enough for a frame that changes its shape for being
pushed. A flat arch gets flatter as it is squeezed, which squeezes it all the more, until it snaps
through, long before the forces that it had as it was drawn would buckle it. So the second step
takes a turn of Newton's method from there: with the axial forces as they have come out, and every
beam as much shorter between its ends as turning and bowing make it. Each beam gets the forces of
the step that asks for more of it. Where that is the first, it is mostly as the second hangs a beam
like a rope between supports that don't give, and nobody counts on those. Where the second asks for
more by over GROWS, one turn isn't enough, and the frame takes as many as it needs to come to rest.

The frame stands if it pushes back whichever way it is pushed. That is asked of it with what
squeezes its members as it was drawn, and then once more with the most that does as it leans. How a
compression makes a member twist isn't in that, nor how a moment makes one turn over: both are for
the checks of the member.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import scipy.sparse as sp

from ...core import jobs, linalg
from .bowing import Beams, times

__all__ = ["SecondOrder", "second_order"]

#: How closely the first step and the second find how far the nodes move, as a part of that, and in
#: how many STEPS they have to.
CLOSELY, ROUGHLY, STEPS = 1e-6, 1e-2, 400
#: The second step will do unless it asks for more of a beam by this part of what the first does,
#: beside a strain of STRAIN.
GROWS, STRAIN = 0.03, 1e-4
#: Newton's method: how many turns it has, how closely it settles, and the smallest part of the
#: loads to put on at once. It takes 6 to 9 turns to where the frame comes to rest, and what it
#: finds after many more is another place, such as one where the frame has fallen over.
TURNS, SETTLED, LEAST = 12, 1e-7, 1 / 16
#: How many beams times analyses to do together.
AT_ONCE = 20_000


class SecondOrder(NamedTuple):
    """The forces in a frame as it leans, by how they differ from those of an ordinary analysis.
    ``starts`` (beams, 6, analyses) is added to what acts on the start of each beam
    (CaseResults.ends), in its own axes, with what notional loads do, and ``loads`` (beams, 3,
    analyses) to the uniform loads along it (CaseResults.w). The shears in them are those across
    the line between the ends of the beam, so that they go with its moments. Across the beam
    itself, which bows off that line, there is up to ``shears`` (beams, 2, analyses) more, along its
    y and along its z.

    ``stands`` (analyses,) says whether the frame stands at all. Where it doesn't, there are no such
    forces, and ``starts`` has only what notional loads do to it as it was drawn."""

    starts: np.ndarray
    loads: np.ndarray
    shears: np.ndarray
    stands: np.ndarray


def second_order(drawn, factors, pushing=1.0, of=None, sideways=None, held=None):
    """The SecondOrder of a frame, ``drawn`` (a Drawn), under the combinations of its load cases in
    ``factors`` (a row to a case, a column to a combination), where what acts pushes the leaning
    frame ``pushing`` times as hard as it does. That is 1 for the frame as it is. One with a part
    of its stiffness leans under its loads as the whole one does under so many times more, so it is
    1 over that part; and 1.6 times that for loads that have to be safe 1.6 times over.

    A combination can have several analyses, each with other notional loads: ``of`` (analyses,) says
    which combination each is of, and ``sideways`` (2, cases, analyses) how much of what each load
    case has come down pushes sideways as well where it comes in, at the joints and along beams that
    rise, along X and along Y. Without them there is one of each, with none. ``held`` (beams, 2)
    says which beams something holds between their ends that isn't in the model, against bending
    about their y and about their z."""
    frame = _Frame(drawn, factors if of is None else factors[:, of], sideways,
                   Beams(drawn, pushing, held))
    (starts, loads), stands = frame.notional(), frame.stands(_squeezed(frame.first, frame.more))
    shears, some = np.zeros((len(drawn.beams), 2, len(stands))), np.flatnonzero(stands)
    if some.size:
        further, shears[..., some], stands[some] = frame.leaning(some)
        starts[..., some] += further
    return SecondOrder(starts, loads, shears, stands)


class _Frame:
    """A frame, ``drawn``, and its Beams, in some analyses: a combination of its load cases each,
    whose ``factors`` are a column to an analysis, with the notional loads ``sideways``.

    An analysis is a column of ``mix``: how much of each load case it has, and of what that one's
    notional loads are along X and along Y. What each of those does to the frame as it was drawn is
    in ``moves`` (dofs, …) and ``pulls`` (beams, …), and what acts across the rows of the beams in
    ``across`` (rows, …). ``first`` (beams, analyses) is what the beams pull then, ``load`` (rows,
    analyses) what acts across their rows, and ``more`` (beams, analyses) by how much more they are
    squeezed at their ends than at their starts."""

    def __init__(self, drawn, factors, sideways, beams):
        self.drawn, self.beams, self.mix = drawn, beams, factors
        self.moves, self.pulls, self.across = [drawn.cases.u], [drawn.cases.axial], [beams.across]
        if sideways is not None:
            for lean, its in zip(np.moveaxis(drawn.leans[:, :2], 1, 0), sideways, strict=False):
                aside = beams.aside[:, len(self.moves) - 1]
                self.moves.append(drawn.settled(lean + beams.uneven(aside)))
                self.pulls.append(beams.stiff * (beams.stretch @ self.moves[-1]))
                self.across.append(aside)
                self.mix = np.vstack([self.mix, factors * its])
        self.moves, self.pulls, self.across = (
            np.hstack(each) for each in (self.moves, self.pulls, self.across))
        self.first, self.load = self.pulls @ self.mix, self.across @ self.mix
        self.more = drawn.more @ factors
        free = drawn.free
        self._K = drawn.K[free][:, free]
        self._scale = sp.diags(1 / np.sqrt(self._K.diagonal()))

    def notional(self):
        """The starts and the loads of a SecondOrder for the frame as it was drawn: what the
        notional loads do to it."""
        cases, beams = self.drawn.cases.u.shape[1], self.beams
        moved, pulls, load = (its[:, cases:] @ self.mix[cases:]
                              for its in (self.moves, self.pulls, self.across))
        acts = beams.as_drawn(beams.ends_of(moved), load)
        return beams.starts(pulls, acts, beams.twists @ moved, load), beams.uniform(load)

    # ---- whether it stands -------------------------------------------------------------------

    def stands(self, squeezed):
        """Whether the frame holds itself up in each of some analyses, as it was drawn, where its
        beams are ``squeezed`` so much at their starts and at their ends, (2, beams, analyses). If
        it does under the most that squeezes each end in any of them, it does in all, as less of
        that never makes a frame fall."""
        most, count = squeezed.max(axis=2, keepdims=True), squeezed.shape[2]
        bowed = self.beams.bowed(most, np.zeros((len(self.load), 1)))
        if self.beams.hold(bowed) and self._stiffness(self.beams.softer(bowed)) is not None:
            return np.ones(count, dtype=bool)
        if count == 1:
            return np.zeros(1, dtype=bool)
        return np.concatenate([self.stands(half) for half in np.split(
            squeezed, [count // 2], axis=2)])

    def _stiffness(self, softer):
        """The stiffness of the frame, of its free dofs, where it is ``softer`` than as it was drawn
        by that, and a function that says how far a push moves them; or None if there is a way to
        push it in which it doesn't push back."""
        jobs.check()
        free = self.drawn.free
        if not free.any():
            return self._K, np.zeros_like
        K = (self._K - softer[free][:, free]).tocsc()
        factors = linalg.definite_factors(self._scale @ K @ self._scale)
        return None if factors is None else (
            K, lambda push: self._scale @ factors.solve(self._scale @ push))

    # ---- the forces in it --------------------------------------------------------------------

    def leaning(self, some):
        """The forces in the frame as it leans in ``some`` of the analyses, by how much they differ
        from those in it as it was drawn: the starts and the shears of a SecondOrder, and whether it
        stands. It does with what its beams pull as it was drawn."""
        most = max(1, AT_ONCE // len(self.first))
        found = [self._two_steps(some[first:first + most]) for first in range(0, len(some), most)]
        usual, turned, (squeezed, sure) = (
            [np.concatenate(its, axis=-1) for its in zip(*each, strict=True)]
            for each in zip(*found, strict=True))
        if sure.any():
            sure[sure] = self.stands(squeezed[..., sure])
        stands = np.ones(len(some), dtype=bool)
        for k in np.flatnonzero(~sure):
            at_rest = self._at_rest(some[k])
            stands[k] = at_rest is not None
            for its, new in zip(turned, at_rest or (0.0, 0.0, 0.0), strict=True):
                its[..., [k]] = new
        more = turned[2] > usual[2]
        starts, shears = (np.where(more[:, None], new, old) * stands
                          for new, old in zip(turned[:2], usual[:2], strict=True))
        return starts, shears, stands

    def _two_steps(self, some):
        """The _forces() that each of the two steps gives in ``some`` of the analyses, and with
        them the most that squeezes the beams in either, as _squeezed() has it, and whether these
        will do, for all that is known without asking whether the frame stands so."""
        beams, load, first, along = self.beams, *(
            its[:, some] for its in (self.load, self.first, self.more))
        stiff, none = beams.stiff, np.zeros_like(first)
        ends = beams.ends_of(self.moves @ self.mix[:, some])
        bowed = beams.bowed(_squeezed(first, along), load)
        drawn, lost = beams.as_drawn(ends, load), beams.lost(bowed)

        def pushed_on(moved):
            return beams.on_nodes(times(lost, beams.ends_of(moved)), none)

        moved, settled = self._further(
            beams.on_nodes(drawn - beams.acting(bowed, ends), none), pushed_on, CLOSELY)
        if not settled.all():
            raise np.linalg.LinAlgError("how far the frame leans didn't settle")
        ends = ends + beams.ends_of(moved)
        pulls, bent = stiff * (beams.stretch @ moved), beams.bent(bowed, ends)
        flat = beams.past_flat(ends, first + pulls).any(axis=0)
        squeezed = _squeezed(first + pulls, along)
        acts = beams.acting(bowed, ends)
        shears = beams.shears(bowed, bent, acts)
        usual = self._forces(first, pulls, drawn, acts, moved, shears)

        # The beams bow less for being pulled, so they have only a part of their stiffness against
        # being stretched. What they pull is off by how much their pulls have changed, and by how
        # much shorter they are.
        part = 1 / (1 + stiff * bent.slack)
        off = part * (pulls + stiff * bent.short)

        def pushed_from_there(moved):
            pull = part * stiff * beams.longer(bent, moved)
            return pushed_on(moved) + beams.on_nodes(-beams.pulling(bent, pull),
                                                     stiff * (beams.stretch @ moved) - pull)

        more, settled = self._further(beams.on_nodes(-beams.pulling(bent, off), pulls - off),
                                      pushed_from_there, ROUGHLY)
        pulls = part * stiff * beams.longer(bent, more) + off
        acts = beams.acting(bowed, ends + beams.ends_of(more)) + beams.pulling(bent, pulls)
        turned = self._forces(first, pulls, drawn, acts, moved + more, shears.copy())

        grows = ((turned[2] - usual[2]) / (usual[2] + STRAIN)).max(axis=0) > GROWS
        return usual, turned, (np.maximum(squeezed, _squeezed(first + pulls, along)),
                               settled & ~grows & ~flat)

    def _forces(self, first, pulls, drawn, acts, moved, shears):
        """The starts and the shears of a SecondOrder, and how much is asked of each beam (beams,
        analyses). The beams pull ``pulls`` more than ``first``, what they do as the frame was
        drawn. What acts on the ends of their rows is ``drawn`` then, and ``acts`` as it leans, and
        the nodes have ``moved`` from where they were."""
        beams = self.beams
        return [beams.starts(pulls, acts - drawn, beams.twists @ moved), shears,
                beams.asked(first + pulls, acts)]

    def _further(self, push, pushed_on, closely):
        """How much further than an ordinary analysis has them the nodes go under the forces
        ``push`` (dofs, analyses), if having ``moved`` some way pushes them on by
        pushed_on(moved), and which of the analyses settle.

        These are conjugate gradients, by the stiffness of the frame as it was drawn, for each
        analysis by itself. They get there in about as many steps as there are ways to move in which
        what pushes on is anything to that stiffness, and those are few."""
        drawn, moved = self.drawn, np.zeros_like(push)
        left, step = push.copy(), drawn.settled(push)
        held, size = left.copy(), (left * step).sum(axis=0)  # held: what the step takes
        enough, settled = closely**2 * size, np.ones(len(size), dtype=bool)
        for _ in range(STEPS):
            going = settled & (size > enough)
            if not going.any():
                break
            force = held - pushed_on(step)
            work = (step * force).sum(axis=0)
            settled &= ~going | (work > 0)
            going &= work > 0
            part = np.divide(size, work, out=np.zeros(len(size)), where=going)
            moved += part * step
            left -= part * force
            next_ = drawn.settled(left)
            new = (left * next_).sum(axis=0)
            again = np.divide(new, size, out=np.zeros(len(size)), where=going)
            step, held = next_ + again * step, left + again * held
            size = np.where(going, new, size)
        return moved, settled & (size <= enough)

    # ---- one analysis, turn by turn ----------------------------------------------------------

    def _at_rest(self, k):
        """The _forces() in the frame in the ``k``-th analysis where it comes to rest, as its loads
        are put on, or None if it doesn't."""
        moved, pulls = np.zeros((len(self.drawn.free), 1)), np.zeros((len(self.first), 1))
        done, bit = 0.0, 1.0
        while done < 1:
            loads = min(done + bit, 1.0)
            found = self._balanced(k, loads, moved, pulls)
            if found is not None:
                done, (moved, pulls, forces) = loads, found
            elif bit > LEAST:
                bit /= 2
            else:
                return None
        return forces

    def _balanced(self, k, loads, moved, pulls):
        """Where the nodes have ``moved`` to, and what the beams pull, once the frame is in balance
        with the part ``loads`` of what the ``k``-th analysis has, from where they were before, and
        the _forces() in it; or None if it doesn't get there, or wouldn't stand."""
        beams, free, stiff = self.beams, self.drawn.free, self.beams.stiff
        first, load, more = (loads * its[:, [k]] for its in (self.first, self.load, self.more))
        ordinary = loads * (self.moves @ self.mix[:, [k]])
        drawn = beams.as_drawn(beams.ends_of(ordinary), load)
        enough = SETTLED**2 * (ordinary * (self.drawn.K @ ordinary)).sum()
        size, goes = np.inf, None
        for _ in range(TURNS):
            ends, further = beams.ends_of(moved), moved - ordinary
            straight = first + stiff * (beams.stretch @ further)
            fits = self._fitted(ends, pulls, straight, load, more)
            if fits is None:
                return None
            pulls, bowed, bent, part = fits
            acts = beams.acting(bowed, ends)
            if size <= enough:
                return moved, pulls, self._forces(first, pulls - first, drawn, acts, further,
                                                  beams.shears(bowed, bent, acts))
            holds = self._stiffness(beams.softer(bowed, bent, part))
            if holds is None:
                return None
            K, moves = holds
            push = (beams.on_nodes(beams.as_drawn(ends, load) - acts, straight - pulls)
                    - self.drawn.K @ further)[free]
            if goes is not None and _least(
                    size, (goes * (K @ goes)).sum(), (goes * push).sum()) <= 0:
                return None
            goes, step = moves(push), np.zeros_like(moved)
            size, step[free] = (goes * push).sum(), goes
            moved = moved + step
            pulls = pulls + part * stiff * beams.longer(bent, step)
        return None

    def _fitted(self, ends, pulls, straight, load, more):
        """What the beams pull once the ends of their rows have gone so far, where they would pull
        ``straight`` if they were no shorter for being turned and bent, starting from ``pulls``; the
        rows as they are bowed and bent then, and the part that the beams have of their stiffness
        against being stretched. None if one of them buckles between its ends."""
        beams = self.beams
        for _ in range(TURNS):
            bowed = beams.bowed(_squeezed(pulls, more), load)
            if not beams.hold(bowed):
                return None
            bent = beams.bent(bowed, ends)
            part = 1 / (1 + beams.stiff * bent.slack)
            off = straight + beams.stiff * bent.short - pulls
            pulls = pulls + part * off
            if beams.fit(off):
                return pulls, bowed, bent, part
        return None


def _least(first, last, left):
    """How stiff a frame is along a step where it is least so. It is ``first`` at the start of the
    step, which goes as far as would do if it stayed that, and ``last`` at the end, where ``left``
    of what had to be done by the step still is. How stiff it is along a straight line is a
    quadratic. If that goes below 0, the step has gone over a place where the frame can't stay."""
    curve = 6 * left + 3 * (last - first)
    slope = last - first - curve
    at = min(-slope / (2 * curve), 1.0) if curve > 0 > slope else 0.0
    return min(last, first + at * (slope + at * curve))


def _squeezed(pulls, more):
    """What squeezes beams at their starts and at their ends, (2, beams, analyses), that ``pull`` so
    much in the middle and are squeezed by ``more`` at their ends than at their starts."""
    return np.stack([-pulls - more / 2, -pulls + more / 2])

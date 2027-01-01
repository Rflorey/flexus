"""What a frame's leaning adds to the forces in it, by an analysis of second order: one of the
frame in balance as it leans and as its members bow.

An ordinary analysis, as nearly every other one here is, has the frame in balance as it was drawn.
Once it leans, what comes down through it pushes it further over (P-Δ), and what squeezes a member
that bows pushes that further out (P-δ). second_order() finds where the frame comes to rest with
both, for any number of combinations of its load cases at once. bowing.py has how the beams bow.

It begins with a step in which the axial forces that push on are those in the frame as it was drawn,
as in most such analyses. That isn't enough for a frame that changes its shape for being pushed. A
flat arch gets flatter as it is squeezed, which squeezes it all the more, until it snaps through,
long before the forces that it had as it was drawn would buckle it. So from there on it takes turns
of Newton's method, mostly one: with the axial forces as they have come out, and every beam as much
shorter between its ends as turning and bowing make it. An arch, and any frame of which they ask for
more by over GROWS than the first step does, goes on by itself, as its loads are put on, and may not
pass a place on the way where it can't stay.

A beam between supports that don't give hangs from them like a rope after those turns, which pull on
it for that and take off some of its moments. Nobody counts on that. So a beam gets the forces of
the first step or those of the last, whichever ask for more of it. Where the others ask for more in
some way still, as for a larger tension, the analysis has both sets of forces.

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
from .bowing import SMALL, Beams, times

__all__ = ["SecondOrder", "joined", "sagging", "second_order", "worth"]

#: How closely the first step and each of the turns after it find how far the nodes move, as a part
#: of that, and in how many STEPS they have to.
CLOSELY, STEPS = 1e-6, 400
#: The analyses take up to so many turns together, until one changes what is asked of any beam by
#: no more than this part of it, beside a strain of STRAIN, or of PART of that at which the beam
#: buckles between its ends if that is less: a very slender strut is far from balance by a strain
#: that is nothing to a stocky one. One that has asked for more of a beam than the first step by
#: over GROWS goes on by itself.
TOGETHER, CHANGES, GROWS, STRAIN, PART = 5, 0.02, 0.03, 1e-4, 0.1
#: An analysis has both its sets of forces if the one that a beam doesn't get squeezes it, pulls it
#: or bends it more than the other by this part, beside so much of a strain.
APART, SQUEEZED, PULLED, BENT = 0.005, 5e-7, 3e-6, 2e-6
#: Newton's method for one analysis: how many turns it has, how closely it settles, and the smallest
#: part of the loads to put on at once. It takes 6 to 9 turns to where the frame comes to rest, and
#: what it finds after many more is another place, such as one where the frame has fallen over.
TURNS, SETTLED, LEAST = 12, 1e-7, 1 / 16
#: The least part of how far its beams turn from one place where it is in balance to the next that
#: the stiffness of a frame at the one has to foretell, times that which it does at the other, if
#: the frame hasn't jumped there.
FORETOLD = 0.3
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
    forces, and ``starts`` has only what notional loads do to it as it was drawn.

    An analysis may have two sets of forces, one after the other, which the members have to carry
    both: ``of`` says which analysis each is of, and it is what the last axis of ``starts``,
    ``loads`` and ``shears`` goes by."""

    starts: np.ndarray
    loads: np.ndarray
    shears: np.ndarray
    stands: np.ndarray
    of: np.ndarray


def second_order(drawn, factors, pushing=1.0, of=None, sideways=None, within=None, left=None):
    """The SecondOrder of a frame, ``drawn`` (a Drawn), under the combinations of its load cases in
    ``factors`` (a row to a case, a column to a combination), where what acts pushes the leaning
    frame ``pushing`` times as hard as it does. That is 1 for the frame as it is. One with a part
    of its stiffness leans under its loads as the whole one does under so many times more, so it is
    1 over that part; and 1.6 times that for loads that have to be safe 1.6 times over.

    A combination can have several analyses, each with other notional loads: ``of`` (analyses,) says
    which combination each is of, and ``sideways`` (2, cases, analyses) how much of what each load
    case has come down pushes sideways as well where it comes in, at the joints and along beams that
    rise, along X and along Y. Without them there is one of each, with none.

    ``within`` (beams, 2) is over how much of its length each beam can bow by itself, about its y
    and about its z: less than 1 where something holds it on the way that isn't in the model.
    ``left`` is a function that says how much of their stiffness in bending the beams have left once
    so much squeezes them (N), both (beams, analyses)."""
    frame = _Frame(drawn, factors if of is None else factors[:, of], sideways,
                   Beams(drawn, pushing, within, left))
    (starts, loads), stands = frame.notional(), frame.stands(_squeezed(frame.first, frame.more))
    shears, some = np.zeros((len(drawn.beams), 2, len(stands))), np.flatnonzero(stands)
    sets = [(np.arange(len(stands)), starts, shears)]
    if some.size:
        (further, across), others, stands[some] = frame.leaning(some)
        twice = some[others[0]]
        sets.append((twice, starts[..., twice] + others[1], others[2]))
        starts[..., some] += further
        shears[..., some] = across
    of, starts, shears = (np.concatenate(its, axis=-1) for its in zip(*sets, strict=True))
    order = np.argsort(of, kind="stable")
    of = of[order]
    return SecondOrder(starts[..., order], loads[..., of], shears[..., order], stands, of)


def joined(parts, places):
    """One SecondOrder of several, the ``parts``, that were worked out apart: ``places`` has an
    array for each, which says where its analyses belong among all of them."""
    of = np.concatenate([np.asarray(place)[part.of]
                         for part, place in zip(parts, places, strict=True)])
    order = np.argsort(of, kind="stable")
    stands = np.zeros(sum(len(part.stands) for part in parts), dtype=bool)
    for part, place in zip(parts, places, strict=True):
        stands[place] = part.stands
    starts, loads, shears = (np.concatenate(each, axis=-1)[..., order]
                             for each in list(zip(*parts, strict=True))[:3])
    return SecondOrder(starts, loads, shears, stands, of[order])


def worth(drawn):
    """The least strain that is worth looking at in each beam of a frame, ``drawn``, (beams, 1):
    STRAIN, or PART of that at which the beam buckles between its ends if that is less."""
    return np.minimum(STRAIN, PART * Beams(drawn).buckling)


def sagging(drawn, factors, pushing=1.0, within=None, left=None):
    """How much of its stiffness against being stretched each beam of a frame, ``drawn``, has left
    under each of the combinations in ``factors``, (beams, combinations). One that is bowed bows
    further as it is squeezed, and so gives way sooner than a straight one. That is next to
    nothing for most, but a long strut that sags under its own weight may have a tenth left, or
    less. The rest is what second_order() takes."""
    beams = Beams(drawn, pushing, within, left)
    frame, found = _Frame(drawn, factors, None, beams), []
    most = max(1, AT_ONCE // len(beams.lengths))
    for first in range(0, factors.shape[1], most):
        jobs.check()
        some = slice(first, first + most)
        bowed = beams.bowed(_squeezed(frame.first[:, some], frame.more[:, some]),
                            frame.load[:, some])
        bent = beams.bent(bowed, beams.ends_of(frame.moves @ frame.mix[:, some]))
        found.append(1 / (1 + beams.stiff * bent.slack))
    return np.hstack(found)


def _patterns(drawn, beams, factors, sideways):
    """What each load case does to a frame, ``drawn``, as it was drawn, and then, if anything
    pushes ``sideways``, what that one's notional loads do along X and what they do along Y, if the
    frame has a Y: how far its nodes move (dofs, …), what its Beams pull (beams, …) and what acts
    across their rows (rows, …). Last, how much of each of those some analyses have, (…, analyses):
    the ``factors`` of their combinations, and under them what of those pushes sideways."""
    moves, pulls, across, mix = [drawn.cases.u], [drawn.cases.axial], [beams.across], factors
    if sideways is not None:
        for push, its in zip(np.moveaxis(drawn.pushes, 1, 0), sideways, strict=False):
            aside = beams.aside[:, len(moves) - 1]
            moves.append(drawn.settled(push + beams.uneven(aside)))
            pulls.append(beams.stiff * (beams.stretch @ moves[-1]))
            across.append(aside)
            mix = np.vstack([mix, factors * its])
    return *(np.hstack(each) for each in (moves, pulls, across)), mix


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
        self.drawn, self.beams = drawn, beams
        self.moves, self.pulls, self.across, self.mix = _patterns(drawn, beams, factors, sideways)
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
        from those in it as it was drawn: the starts and the shears of a SecondOrder; then which of
        those analyses have another set of them, and that; and whether it stands. It does with what
        its beams pull as it was drawn."""
        most = max(1, AT_ONCE // len(self.first))
        found = [self._together(some[first:first + most]) for first in range(0, len(some), most)]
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
        more = _asked(turned) > _asked(usual)
        gets, other = ([np.where(of, *pair) for of, *pair in zip(
            (more[:, None], more[:, None], more), *sets, strict=True)]
            for sets in ((turned, usual), (usual, turned)))
        twice = np.flatnonzero(stands & _apart(gets[2], other[2]))
        return [its * stands for its in gets[:2]], (
            twice, *(its[..., twice] for its in other[:2])), stands

    def _together(self, some):
        """The _forces() that the first step gives in ``some`` of the analyses, those that the turns
        after it do, and with them the most that squeezes the beams in any of these, as _squeezed()
        has it, and whether the last of them will do, for all that is known without asking whether
        the frame stands so."""
        beams, load, first, along = self.beams, *(
            its[:, some] for its in (self.load, self.first, self.more))
        ends = beams.ends_of(self.moves @ self.mix[:, some])
        bowed = beams.bowed(_squeezed(first, along), load)
        drawn, lost, none = beams.as_drawn(ends, load), beams.lost(bowed), np.zeros_like(first)

        def pushed_on(moved):
            return beams.on_nodes(times(lost, beams.ends_of(moved)), none)

        moved, sure = self._further(
            beams.on_nodes(drawn - beams.acting(bowed, ends), none), pushed_on)
        ends = ends + beams.ends_of(moved)
        pulls, acts = beams.stiff * (beams.stretch @ moved), beams.acting(bowed, ends)
        usual = self._forces(first, pulls, drawn, acts, moved,
                             beams.shears(bowed, beams.bent(bowed, ends), acts))
        squeezed, turned = _squeezed(first + pulls, along), [its.copy() for its in usual]
        sure &= ~beams.past_flat(ends, first + pulls).any(axis=0)
        going, small = np.flatnonzero(sure), np.minimum(STRAIN, PART * beams.buckling)
        for _ in range(TOGETHER):
            if not going.size:
                break
            moved[:, going], pulls[:, going], forces, settled = self._turn(
                some[going], moved[:, going], pulls[:, going], drawn[:, going])
            asked = turned[2][..., going]
            changes = np.abs(forces[2] - asked).sum(axis=0) / (asked.sum(axis=0) + small)
            for its, new in zip(turned, forces, strict=True):
                its[..., going] = new
            squeezed[..., going] = np.maximum(squeezed[..., going], _squeezed(
                first[:, going] + pulls[:, going], along[:, going]))
            sure[going] = settled
            going = going[settled & (changes.max(axis=0) > CHANGES)]
        sure[going] = False
        sure &= (_asked(turned) - _asked(usual) <= GROWS * (_asked(usual) + small)).all(axis=0)
        return usual, turned, (squeezed, sure)

    def _turn(self, some, moved, pulls, drawn):
        """A turn of Newton's method in ``some`` of the analyses, from where the nodes have
        ``moved`` beyond where an ordinary analysis has them, and the beams pull ``pulls`` more than
        there, where ``drawn`` acts on the ends of their rows: how far they have moved and what the
        beams pull after it, the _forces() then, and whether it will do."""
        beams, stiff, free = self.beams, self.beams.stiff, self.drawn.free
        load, first, along = (its[:, some] for its in (self.load, self.first, self.more))
        ends = beams.ends_of(self.moves @ self.mix[:, some] + moved)
        bowed = beams.bowed(_squeezed(first + pulls, along), load)
        bent, lost = beams.bent(bowed, ends), beams.lost(bowed)
        # The beams bow less for being pulled, so they have only a part of their stiffness against
        # being stretched. What they pull is off by how much longer they are than it has them.
        part, straight = 1 / (1 + stiff * bent.slack), stiff * (beams.stretch @ moved)
        off = part * (straight + stiff * bent.short - pulls)
        left = beams.on_nodes(
            beams.as_drawn(ends, load) - beams.acting(bowed, ends) - beams.pulling(bent, off),
            straight - pulls - off)
        left[free] -= self._K @ moved[free]

        def pushed_on(moved):
            pull = part * stiff * beams.longer(bent, moved)
            return beams.on_nodes(times(lost, beams.ends_of(moved)) - beams.pulling(bent, pull),
                                  stiff * (beams.stretch @ moved) - pull)

        more, settled = self._further(left, pushed_on)
        off, moved = off + part * stiff * beams.longer(bent, more), moved + more
        ends, pulls = ends + beams.ends_of(more), pulls + off
        acts = beams.acting(bowed, ends) + beams.pulling(bent, off)
        settled &= ~beams.past_flat(ends, first + stiff * (beams.stretch @ moved)).any(axis=0)
        return moved, pulls, self._forces(first, pulls, drawn, acts, moved, beams.shears(
            bowed, beams.bent(bowed, ends), acts)), settled

    def _forces(self, first, pulls, drawn, acts, moved, shears):
        """The starts and the shears of a SecondOrder, and what is asked of each beam (Beams.asked).
        The beams pull ``pulls`` more than ``first``, what they do as the frame was drawn. What acts
        on the ends of their rows is ``drawn`` then, and ``acts`` as it leans, and the nodes have
        ``moved`` from where they were."""
        beams = self.beams
        return [beams.starts(pulls, acts - drawn, beams.twists @ moved), shears,
                beams.asked(first + pulls, acts)]

    def _further(self, push, pushed_on):
        """How far the forces ``push`` (dofs, analyses) take the nodes, if having ``moved`` some way
        pushes them on by pushed_on(moved), and which of the analyses settle. In the others they go
        nowhere.

        These are conjugate gradients, by the stiffness of the frame as it was drawn, for each
        analysis by itself. They get there in about as many steps as there are ways to move in which
        what pushes on is anything to that stiffness, and those are few."""
        drawn, moved = self.drawn, np.zeros_like(push)
        left, step = push.copy(), drawn.settled(push)
        held, size = left.copy(), (left * step).sum(axis=0)  # held: what the step takes
        enough, settled = CLOSELY**2 * size, np.ones(len(size), dtype=bool)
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
        settled &= size <= enough
        return moved * settled, settled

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
        the _forces() in it; or None if it doesn't get there, or jumps, or wouldn't stand."""
        beams, free, stiff = self.beams, self.drawn.free, self.beams.stiff
        first, load, more = (loads * its[:, [k]] for its in (self.first, self.load, self.more))
        ordinary = loads * (self.moves @ self.mix[:, [k]])
        drawn = beams.as_drawn(beams.ends_of(ordinary), load)
        enough = SETTLED**2 * (ordinary * (self.drawn.K @ ordinary)).sum()
        size, goes, before = np.inf, None, moved
        moves = began = begins = None
        for _ in range(TURNS):
            ends, further = beams.ends_of(moved), moved - ordinary
            straight = first + stiff * (beams.stretch @ further)
            fits = self._fitted(ends, pulls, straight, load, more)
            if fits is None:
                return None
            pulls, bowed, bent, part = fits
            acts = beams.acting(bowed, ends)
            if size <= enough:
                if beams.past_flat(ends, straight, most=True).any() and self._jumped(
                        moved - before, moves(began), begins):
                    return None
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
            if began is None:
                began, begins = push, goes
            size, step[free] = (goes * push).sum(), goes
            moved = moved + step
            pulls = pulls + part * stiff * beams.longer(bent, step)
        return None

    def _jumped(self, moved, *steps):
        """Whether the frame has jumped as its nodes have ``moved`` (dofs, 1) from one place where
        it is in balance to the next, where its stiffness at either would have taken its free dofs
        by ``steps``. A flat arch that snaps through is stiff before that and after it, and goes
        much further than either foretells. A frame that gets softer up to what it carries goes
        further than it would by its stiffness at the start, and less far by as much than by that at
        the end."""
        turns, foretold = self.beams.turned(moved), []
        for step in steps:
            whole = np.zeros_like(moved)
            whole[self.drawn.free] = step
            foretold.append(self.beams.turned(whole) * turns)
        far, (one, other) = turns**2 > 2 * SMALL, foretold
        return bool((far & ((np.minimum(one, other) <= 0)
                            | (one * other < FORETOLD * turns**4))).any())

    def _fitted(self, ends, pulls, straight, load, more):
        """What the beams pull once the ends of their rows have gone so far, where they would pull
        ``straight`` if they were no shorter for being turned and bent, starting from ``pulls``; the
        rows as they are bowed and bent then, and the part that the beams have of their stiffness
        against being stretched. None if one of them buckles between its ends."""
        beams = self.beams
        for _ in range(TURNS):
            bowed = beams.bowed(_squeezed(pulls, more), load)
            bent = beams.bent(bowed, ends)
            part = 1 / (1 + beams.stiff * bent.slack)
            off = straight + beams.stiff * bent.short - pulls
            if beams.fit(off):
                return (pulls + part * off, bowed, bent, part) if beams.hold(bowed) else None
            pulls = beams.pull(bowed, bent, pulls, off)
        return None


def _asked(forces):
    """How much is asked of each beam in all, (beams, analyses), by what squeezes and what bends it,
    in the _forces(). What pulls a beam doesn't count, as one that hangs like a rope has less of
    those for it."""
    return forces[2][0] + forces[2][2:].sum(axis=0)


def _apart(gets, other):
    """In which analyses some beam ``gets`` less of something than the ``other`` set of forces asks
    of it (Beams.asked)."""
    beside = np.array([SQUEEZED, PULLED, *[BENT] * (len(gets) - 2)])[:, None, None]
    return (other > (1 + APART) * gets + beside).any(axis=(0, 1))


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

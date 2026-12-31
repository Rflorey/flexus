"""Plane frames that may move and turn as far as they like: what an analysis of second order
(flexus.fea.analyses.second_order) is held against. It shares nothing with that but the model.

Each beam is cut into parts, and each part is followed as it turns. It is stretched by how far
apart its ends are and by how it bends off the line between them, and bent by how far its ends turn
from that line. The loads are put on little by little, so that no place where the frame can't stay
is stepped over.
"""

import math

import numpy as np

from flexus.core import geometry
from flexus.fea import assembly


class Plane:
    """The ``model``, which lies in the X-Z plane, with each of its beams cut into ``parts``. The
    unknowns are how far each node goes along X and along Z, and how much it turns from X to Z. An
    end that is released turns by itself."""

    def __init__(self, model, parts=4):
        ids = list(model.nodes)
        held = assembly.constrained(model, ids).reshape(-1, 6)[:, [0, 2, 4]].ravel()
        size, dofs, lines, stiff, loads = len(held), [], [], [], []
        for beam in model.beams.values():
            one, other = (np.array(model.nodes[n], dtype=float) for n in (beam.n1, beam.n2))
            ways = geometry.local_axes(one, other, beam.roll, beam.up)[0]
            y, z = ways[1:] @ np.cross([0.0, 1.0, 0.0], ways[0])
            ends = [3 * ids.index(n) + np.arange(3) for n in (beam.n1, beam.n2)]
            for end, (about_y, about_z) in zip(ends, ((4, 5), (10, 11)), strict=True):
                bends = (about_y, z), (about_z, y)
                if all(dof in beam.releases for dof, much in bends if abs(much) > 1e-9):
                    end[2], size = size, size + 1
            between = size + np.arange(3 * (parts - 1)).reshape(-1, 3)
            size += between.size
            places, line = [ends[0], *between, ends[1]], (other - one)[[0, 2]] / parts
            w = (ways.T @ model._beam_loads.get(beam.id, np.zeros(3)))[[0, 2]]
            half, turns = w * np.hypot(*line) / 2, (w @ [-line[1], line[0]]) * np.hypot(*line) / 12
            for start, end in zip(places[:-1], places[1:], strict=True):
                dofs.append([*start, *end])
                lines.append(line)
                stiff.append([beam.material.E * beam.section.A,
                              beam.material.E * (y**2 * beam.section.Iz + z**2 * beam.section.Iy)])
                loads.append([*half, turns, *half, -turns])
        self.dofs, self.lines, loads = np.array(dofs), np.array(lines), np.array(loads)
        self.EA, self.EI = np.array(stiff).T
        self.firsts, self.size = slice(None, None, parts), size
        self.free = np.r_[~held, np.ones(size - len(held), dtype=bool)]
        self.push, self._turns = np.zeros(size), loads[self.firsts, 2]
        np.add.at(self.push, self.dofs, loads)
        for nid, load in model._nodal_loads.items():
            self.push[3 * ids.index(nid) + np.arange(3)] += load[0], load[2], -load[4]

    def limit(self, step=0.02, closely=1e-3):
        """How many times its loads it holds."""
        moved, holds = np.zeros(self.size), 0.0
        while step > closely:
            found = self._rest(holds + step, moved)
            if found is None:
                step /= 2
            else:
                moved, holds = found, holds + step
        return holds

    def carries(self, times=1.0, step=0.02):
        """What each beam pulls at its start under ``times`` its loads and the moment that acts on
        it there, both (beams,), and how far everything has ``moved``."""
        moved = np.zeros(self.size)
        for holds in np.linspace(0, times, math.ceil(times / step) + 1)[1:]:
            moved = self._rest(holds, moved)
        pulls, moments = self._state(moved)[2:]
        return pulls[self.firsts], moments[self.firsts, 0] - times * self._turns, moved

    def _rest(self, times, moved):
        """Where it comes to rest under ``times`` its loads, from where it has ``moved`` to before,
        or None if it doesn't stay there."""
        free = self.free
        enough = 1e-9 * np.linalg.norm(times * self.push) + 1e-12 * self.EA.max()
        for _ in range(8):
            holds, stiff, *_ = self._state(moved)
            left, stiff = (times * self.push - holds)[free], stiff[np.ix_(free, free)]
            if np.linalg.norm(left) < enough:
                try:
                    np.linalg.cholesky(stiff)
                except np.linalg.LinAlgError:
                    return None
                return moved
            moved = moved.copy()
            moved[free] += np.linalg.solve(stiff, left)
        return None

    def _state(self, moved):
        """What holds it where it has ``moved`` to, how stiff it is there, and what each part pulls
        and has for moments at its ends."""
        moved, L = moved[self.dofs], np.hypot(*self.lines.T)
        x, z = (self.lines + moved[:, 3:5] - moved[:, :2]).T
        long, (x0, z0), none = np.hypot(x, z), self.lines.T, np.zeros(len(L))
        turned = np.arctan2(x0 * z - z0 * x, x0 * x + z0 * z)
        one, two = moved[:, 2] - turned, moved[:, 5] - turned
        pulls = self.EA * ((long - L) / L + (2 * one**2 - one * two + 2 * two**2) / 30)
        bends = np.array([[0, 0, 0], [0, 4, 2], [0, 2, 4]])
        bows = np.array([[0, 0, 0], [0, 4, -1], [0, -1, 4]]) / 30
        off = np.stack([none, one, two], axis=1)
        moments = (self.EI / L)[:, None] * (off @ bends) + (pulls * L)[:, None] * (off @ bows)
        longer = L[:, None] * (off @ bows) + [1, 0, 0]
        along = np.stack([-x, -z, none, x, z, none], axis=1) / long[:, None]
        across = np.stack([z, -x, none, -z, x, none], axis=1) / long[:, None]
        goes = np.stack([along, -across / long[:, None], -across / long[:, None]], axis=1)
        goes[:, 1, 2] += 1
        goes[:, 2, 5] += 1
        def each(values, matrix):
            return values[:, None, None] * matrix

        K = (each(self.EA / L, longer[:, :, None] * longer[:, None]) + each(self.EI / L, bends)
             + each(pulls * L, bows))
        turns = along[:, :, None] * across[:, None]
        K = (np.swapaxes(goes, 1, 2) @ K @ goes
             + each(pulls / long, across[:, :, None] * across[:, None])
             + each(moments.sum(axis=1) / long**2, turns + np.swapaxes(turns, 1, 2)))
        holds, stiff = np.zeros(self.size), np.zeros((self.size, self.size))
        acts = moments + pulls[:, None] * [1, 0, 0]
        np.add.at(holds, self.dofs, (acts[:, None] @ goes)[:, 0])
        np.add.at(stiff, (self.dofs[:, :, None], self.dofs[:, None]), K)
        return holds, stiff, pulls, moments[:, 1:]

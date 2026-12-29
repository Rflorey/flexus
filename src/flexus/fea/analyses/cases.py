"""Linear static analysis of several load cases at once, and of combinations of them.

The structure is linear, so what a combination of load cases does to it is the same combination
of what each does alone. solve_cases factorises the stiffness matrix once and solves every load
case with it; CaseResults holds what each gives, and works out from it what any number of
combinations give, in arrays, so that a hundred combinations cost little more than one solve.

A combination is a column of ``factors``, a matrix with a row to each load case.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ...core import jobs, linalg
from .. import assembly

#: The internal forces, in the order StaticResult.internal_forces gives them.
FORCES = ("N", "Vy", "Vz", "T", "My", "Mz")


@dataclass
class CaseResults:
    """What each load case gives, with the load cases along the last axis of each array."""

    node_ids: list
    beam_ids: list
    u: np.ndarray          # (6 x nodes, cases): the displacements, as the global dofs go
    reactions: np.ndarray  # (6 x nodes, cases): zero at free dofs
    ends: np.ndarray       # (beams, 12, cases): each beam's end forces, as StaticResult.end_forces
    w: np.ndarray          # (beams, 3, cases): the uniform load along each, in its own axes
    lengths: np.ndarray    # (beams,)
    sections: np.ndarray   # (beams, 5): A, Iy, Iz, cy and cz, the last two NaN where not known

    @property
    def axial(self):
        """The axial force in each beam, positive in tension, as StaticResult.axial_force:
        (beams, cases)."""
        return 0.5 * (self.ends[:, 6] - self.ends[:, 0])

    def forces(self, beams, factors, stations):
        """The internal forces of ``beams``, a slice of beam_ids, at ``stations`` points along
        each, both ends included, in each combination: {force: (beams, stations,
        combinations)}. They are what StaticResult.internal_forces gives."""
        f = (self.ends[beams] @ factors)[:, :, None]
        w = (self.w[beams] @ factors)[:, :, None]
        x = np.linspace(0.0, self.lengths[beams], stations, axis=1)[:, :, None]
        return {
            "N": -(f[:, 0] + w[:, 0] * x),
            "Vy": -(f[:, 1] + w[:, 1] * x),
            "Vz": -(f[:, 2] + w[:, 2] * x),
            "T": -np.repeat(f[:, 3], stations, axis=1),
            "My": -(f[:, 4] + x * f[:, 2] + w[:, 2] * x**2 / 2.0),
            "Mz": -(f[:, 5] - x * f[:, 1] - w[:, 1] * x**2 / 2.0),
        }

    def stresses(self, beams, forces):
        """The largest and the smallest normal stress over the section, (sigma_max,
        sigma_min), that ``forces``, from forces(), give in ``beams``: what
        StaticResult.stresses gives, and NaN where a section's extreme fibres aren't known."""
        A, Iy, Iz, cy, cz = self.sections[beams].T[:, :, None, None]
        axial = forces["N"] / A
        bending = np.abs(forces["Mz"]) * cy / Iz + np.abs(forces["My"]) * cz / Iy
        return axial + bending, axial - bending


def solve_cases(models):
    """Solve the load cases that ``models`` carry, one each: Models that are the same but for
    their loads. Raises ValueError as solve_static does."""
    model = models[0]
    K, _, ids = model.assemble()
    fixed = assembly.constrained(model, ids)
    if not fixed.any():
        raise ValueError("model has no supports")
    index = {n: i for i, n in enumerate(ids)}
    beams = list(model.beams.values())
    F = np.zeros((6 * len(ids), len(models)))
    w = np.zeros((len(beams), 3, len(models)))
    row = {beam.id: i for i, beam in enumerate(beams)}
    for case, loaded in enumerate(models):
        for nid, load in loaded._nodal_loads.items():
            F[6 * index[nid]:6 * index[nid] + 6, case] += load
        for bid, load in loaded._beam_loads.items():
            w[row[bid], :, case] = load
    for i in np.flatnonzero(w.any(axis=(1, 2))):
        jobs.check()
        _, _, f, T, _ = assembly.local_element(model, beams[i], loads=w[i])
        F[assembly.beam_dofs(beams[i], index)] += T.T @ f

    free = ~fixed
    u = np.zeros_like(F)
    Kff = K[free][:, free].tocsc()
    jobs.check()  # the solve can't be stopped part-way
    u[free] = linalg.solve(Kff, F[free])
    if not np.all(np.isfinite(u)):
        raise ValueError("singular stiffness matrix: check supports and connectivity")
    reactions = K @ u - F
    reactions[free] = 0.0

    ends = np.zeros((len(beams), 12, len(models)))
    lengths = np.zeros(len(beams))
    sections = np.zeros((len(beams), 5))
    for i, beam in enumerate(beams):
        jobs.check()
        k, _, f, T, lengths[i] = assembly.local_element(model, beam, loads=w[i])
        ends[i] = k @ (T @ u[assembly.beam_dofs(beam, index)]) - f
        s = beam.section
        sections[i] = s.A, s.Iy, s.Iz, *(np.nan if c is None else c for c in (s.cy, s.cz))
    return CaseResults(ids, [beam.id for beam in beams], u, reactions, ends, w, lengths,
                       sections)


def combined(cases, factors):
    """The CaseResults of the combinations in ``factors``, each a load case of its own."""
    return replace(cases, u=cases.u @ factors, reactions=cases.reactions @ factors,
                   ends=cases.ends @ factors, w=cases.w @ factors)

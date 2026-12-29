"""Linear buckling: load factors on the applied load case, or on each of several combinations of
load cases, and their mode shapes."""

from __future__ import annotations

import numpy as np

from ...core import jobs, linalg
from .. import assembly
from ..results import BucklingResult


def solve_buckling(model, n_modes=3):
    """Buckling of the model's load case; ``Model.solve_buckling`` calls this."""
    if any(b.releases for b in model.beams.values()):
        raise NotImplementedError("buckling does not support beams with end releases")
    res = model.solve_static()  # through the model, as in solve_static
    K, _, ids = model.assemble()
    axial = {}
    for beam in model.beams.values():
        jobs.check()
        axial[beam.id] = res.axial_force(beam.id)
    KG = assembly.assemble_geometric(model, axial, ids)
    result = _modes(K, KG, ~assembly.constrained(model, ids), ids, n_modes)
    if result is None:
        raise ValueError("no member is in compression, so there is no buckling mode")
    return result


def solve_buckling_combinations(model, cases, factors, n_modes=3):
    """The buckling of each of the combinations in ``factors`` (a row to a load case, a column
    to a combination) of the load cases whose CaseResults for ``model`` are ``cases``: a
    generator of a BucklingResult for each, or None for one with no member in compression, or
    the exception that kept one from being worked out, after which the others go on."""
    if any(b.releases for b in model.beams.values()):
        raise NotImplementedError("buckling does not support beams with end releases")
    K, _, ids = model.assemble()
    free = ~assembly.constrained(model, ids)
    KG = [assembly.assemble_geometric(model, dict(zip(cases.beam_ids, axial, strict=True)), ids)
          for axial in cases.axial.T]
    for column in np.transpose(factors):
        used = [factor * kg for factor, kg in zip(column, KG, strict=True) if factor]
        try:
            result = _modes(K, sum(used[1:], used[0]), free, ids, n_modes) if used else None
        except (ValueError, np.linalg.LinAlgError, RuntimeError) as exc:
            result = exc
        yield result


def _modes(K, KG, free, ids, n_modes):
    """The lowest ``n_modes`` buckling modes, from the stiffness ``K`` and the geometric
    stiffness ``KG`` of the loads, as a BucklingResult, or None if nothing is in compression."""
    Kff = K[free][:, free]
    Gff = -KG[free][:, free]
    # (-Kg) phi = mu K phi with mu = 1 / load factor; K is positive definite.
    jobs.check()  # a dense eigensolve can't be stopped part-way
    mu, V = linalg.largest_eigenpairs(Gff, Kff, n_modes)
    if not mu.size:
        return None
    shapes = np.zeros((6 * len(ids), mu.size))
    shapes[free] = V
    peak = np.abs(shapes).max(axis=0)
    shapes /= np.where(peak > 0, peak, 1.0)
    return BucklingResult(1.0 / mu, shapes, ids)

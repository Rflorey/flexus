"""Linear buckling: load factors on the applied load case, or on each of several combinations of
load cases, and their mode shapes."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import scipy.sparse as sp

from ...core import jobs, linalg
from .. import assembly
from ..results import BucklingResult


def solve_buckling(model, n_modes=3, planar=False):
    """Buckling of the model's load case; ``Model.solve_buckling`` calls this."""
    res = model.solve_static()  # through the model, as in solve_static
    K, _, ids = model.assemble()
    ends = assembly.released_ends(model, planar)
    axial = {}
    for beam in model.beams.values():
        jobs.check()
        axial[beam.id] = res.axial_force(beam.id)
    KG = assembly.assemble_geometric(model, axial, ids, ends)
    result = _modes(*_with_ends(K, ~assembly.constrained(model, ids), ends), KG, ids, ends, n_modes)
    if result is None:
        raise ValueError("no member is in compression, so there is no buckling mode")
    return replace(result, axial=np.array(list(axial.values())), beam_ids=list(axial))


def solve_buckling_combinations(model, cases, factors, n_modes=3, planar=False):
    """The buckling of each of the combinations in ``factors`` (a row to a load case, a column
    to a combination) of the load cases whose CaseResults for ``model`` are ``cases``: a
    generator of a BucklingResult for each, or None for one with no member in compression, or
    the exception that kept one from being worked out, after which the others go on.
    ``planar`` is as solve_buckling takes it."""
    K, _, ids = model.assemble()
    ends = assembly.released_ends(model, planar)
    K, free = _with_ends(K, ~assembly.constrained(model, ids), ends)
    axial = cases.axial
    KG = [assembly.assemble_geometric(model, dict(zip(cases.beam_ids, forces, strict=True)), ids,
                                      ends)
          for forces in axial.T]
    for column in np.transpose(factors):
        used = [factor * kg for factor, kg in zip(column, KG, strict=True) if factor]
        try:
            result = (_modes(K, free, sum(used[1:], used[0]), ids, ends, n_modes) if used
                      else None)
            if result is not None:
                result = replace(result, axial=axial @ column, beam_ids=cases.beam_ids)
        except (ValueError, np.linalg.LinAlgError, RuntimeError) as exc:
            result = exc
        yield result


def _with_ends(K, free, ends):
    """The stiffness and which dofs are free, with the unknowns of ``ends`` after the nodes'."""
    if not ends.count:
        return K, free
    return (sp.block_diag((K, ends.stiffness), format="csr"),
            np.append(free, np.ones(ends.count, dtype=bool)))


def _modes(K, free, KG, ids, ends, n_modes):
    """The lowest ``n_modes`` buckling modes, from the stiffness ``K`` and the geometric
    stiffness ``KG`` of the loads, as a BucklingResult, or None if nothing is in compression."""
    Kff = K[free][:, free]
    Gff = -KG[free][:, free]
    # (-Kg) phi = mu K phi with mu = 1 / load factor; K is positive definite.
    jobs.check()  # a dense eigensolve can't be stopped part-way
    mu, V = linalg.largest_eigenpairs(Gff, Kff, n_modes)
    if not mu.size:
        return None
    shapes = np.zeros((free.size, mu.size))
    shapes[free] = V
    peak = np.abs(shapes).max(axis=0)
    shapes /= np.where(peak > 0, peak, 1.0)
    if not ends.count:
        return BucklingResult(1.0 / mu, shapes, ids)
    at_nodes = 6 * len(ids)
    return BucklingResult(1.0 / mu, shapes[:at_nodes], ids, ends.beams,
                          ends.movements(shapes[at_nodes:]))

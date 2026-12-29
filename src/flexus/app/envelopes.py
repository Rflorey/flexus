"""Envelopes: the largest and the smallest of every result over a set of load combinations, and
which combination each comes from.

The structure is linear, so each load case is solved once (flexus.fea.analyses.cases) and every
combination is worked out from those, at the points along the members where an analysis of it
alone gives its results. That is done for some of the members at a time, so that a large model
with many combinations doesn't need much memory. The stresses are those of each combination's
own forces: the largest axial force and the largest moment at a point can come from different
combinations, and a stress worked out from the two would be of no combination at all.

results_of gives the results of one of the combinations, for the views that show one at a time.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..core import jobs
from ..core.model.common import listed
from ..core.model.project import ProjectError
from ..fea.analyses.buckling import solve_buckling_combinations
from ..fea.analyses.cases import FORCES, CaseResults, solve_cases
from ..fea.mesh import case_load, with_loads
from .results import (STATIONS, BucklingEnvelope, Extremes, Results,
                      StaticEnvelope, StaticResults, buckling_of)

#: How many numbers of each force to work out at once.
AT_ONCE = 2_000_000
#: Values that differ by less than this part of the largest there can be are equal.
ROUNDING = 1e-9
#: How many of an envelope's combinations keep the results that results_of gave.
KEPT = 3

NO_COMPRESSION = "No member is in compression under these loads, so nothing can buckle."


@dataclass
class Solved:
    """The load cases of an envelope, each solved by itself."""

    models: list         # the Model with the loads of each
    cases: CaseResults
    factors: np.ndarray  # a row to each load case, a column to each combination
    applied: np.ndarray  # (3, load cases): the total force of each


def cases_of(project, sets):
    """The ids of the load cases that any of ``sets`` (LoadSets) applies, in the project's order,
    or of its first if none does."""
    used = [lid for lid in project.load_cases if any(s.factors.get(lid) for s in sets)]
    return used or list(project.load_cases)[:1]


def solve(project, mesh, sets):
    """Solve each load case that the combinations ``sets`` apply, on ``mesh``, whose model
    carries no loads."""
    jobs.update(None, "Solving each load case")
    used = cases_of(project, sets)
    models = [with_loads(project, mesh, {lid: 1.0}).model for lid in used]
    try:
        cases = solve_cases(models)
    except ValueError as exc:
        raise ProjectError(f"The static analysis failed: {exc}.") from None
    factors = np.array([[s.factors.get(lid, 0.0) for s in sets] for lid in used])
    applied = np.array([case_load(project, mesh, project.load_cases[lid]) for lid in used]).T
    return Solved(models, cases, factors, applied)


def static(mesh, solved):
    """The StaticEnvelope of the combinations of ``solved`` load cases, on ``mesh``."""
    jobs.update(None, "Static analysis: member forces and stresses")
    cases, factors = solved.cases, solved.factors
    count, per = len(mesh.elements), mesh.element_count // len(mesh.elements)
    slack, stress_slack = _slack(cases, factors)
    parts = {key: [] for key in (*FORCES, "stress")}
    peak, peak_by = [], []
    step = max(1, AT_ONCE // (per * STATIONS * factors.shape[1]))
    for first in range(0, count, step):
        jobs.check()
        beams = slice(first * per, min(first + step, count) * per)
        values = cases.forces(beams, factors, STATIONS)
        for key in FORCES:
            parts[key].append(Extremes.over(_along(values[key], per), slack[key]))
        high, low = cases.stresses(beams, values)
        parts["stress"].append(Extremes.over(_along(high, per), stress_slack, _along(low, per)))
        each = Extremes.over(np.maximum(np.abs(high), np.abs(low)).max(axis=1), stress_slack)
        peak.append(each.high.reshape(-1, per))
        peak_by.append(each.high_by.reshape(-1, per))
    forces = {key: Extremes.joined(part) for key, part in parts.items()}

    index = {n: i for i, n in enumerate(cases.node_ids)}
    u, reactions = (v.reshape(len(index), 6, -1) for v in (cases.u, cases.reactions))
    movements = []
    for column in factors.T:
        jobs.check()
        moved = np.linalg.norm(u[:, :3] @ column, axis=1)
        furthest = int((moved >= moved.max() * (1 - ROUNDING)).argmax())
        movements.append((cases.node_ids[furthest], float(moved[furthest])))
    lengths = np.array([mesh.lengths[mid] for mid in mesh.elements])
    return StaticEnvelope(
        cases, [model._nodal_loads for model in solved.models], factors,
        members={mid: row for row, mid in enumerate(mesh.elements)},
        x=np.linspace(0.0, lengths, per * (STATIONS - 1) + 1, axis=1),
        stress=forces.pop("stress"), forces=forces,
        peak_stress=np.concatenate(peak), peak_stress_by=np.concatenate(peak_by),
        displacements=_at_nodes(u, [index[n] for n in mesh.nodes], factors),
        reactions=_at_nodes(reactions, [index[n] for n in mesh.supports], factors),
        applied=solved.applied @ factors,
        reaction_total=reactions[:, :3].sum(axis=0) @ factors, movements=movements)


def _along(values, per):
    """``values`` at the stations of each beam, (beams, stations, combinations), as (members,
    points, combinations): a member is ``per`` beams in turn, and the station that two of them
    share is the first one's, as reports.solve_static takes it."""
    values = values.reshape(-1, per, *values.shape[1:])
    first, rest = values[:, 0, :1], values[:, :, 1:]
    return np.concatenate([first, rest.reshape(len(values), -1, values.shape[-1])], axis=1)


def _slack(cases, factors):
    """What counts as rounding in each force, {force: how much}, and in the stresses: a small
    part of the largest there can be in any combination, if all that the load cases give at
    their largest came together."""
    size, ends = np.abs(factors), np.abs(cases.ends)
    force = ends[:, [0, 1, 2, 6, 7, 8]].max(axis=1)
    moment = ends[:, [3, 4, 5, 9, 10, 11]].max(axis=1) + force * cases.lengths[:, None]
    A, Iy, Iz, cy, cz = cases.sections.T[:, :, None]
    stress = np.nan_to_num(force / A + moment * (cy / Iz + cz / Iy))
    force, moment, stress = (ROUNDING * float((v.max(axis=0) @ size).max())
                             for v in (force, moment, stress))
    return {key: force if key in ("N", "Vy", "Vz") else moment for key in FORCES}, stress


def _at_nodes(values, rows, factors):
    """The Extremes, (nodes, 6), of ``values``, (nodes, 6, load cases), at the nodes ``rows``.
    Rounding is of a size for the first three of the six, and of another for the rest."""
    size = np.abs(values).max(axis=0) @ np.abs(factors)
    slack = ROUNDING * np.repeat([size[:3].max(), size[3:].max()], 3)
    return Extremes.over(values[rows] @ factors, slack)


def buckling(mesh, sets, solved, count, planar=False):
    """The BucklingEnvelope of the combinations ``sets``, of ``solved`` load cases: the lowest
    ``count`` modes of each, in the plane if the frame is ``planar``. ProjectError if nothing is
    in compression in any of them, or none could be worked out."""
    cases, factors = solved.cases, solved.factors
    pressed = []
    for k, column in enumerate(factors.T):
        jobs.check()
        ends = cases.ends @ column
        squeeze = max(ends[:, 0].max(), -ends[:, 6].min())
        if squeeze > ROUNDING * np.abs(ends).max():
            pressed.append(k)
    if not pressed:
        raise ProjectError(NO_COMPRESSION)
    found, failed = [None] * len(sets), {}
    results = solve_buckling_combinations(mesh.model, cases, factors[:, pressed], count, planar)
    for done, k in enumerate(pressed):
        jobs.update(done / len(pressed),
                    f"Buckling: solving {sets[k].name}, {done + 1} of {len(pressed)}")
        result = next(results)
        if isinstance(result, Exception):
            failed[k] = str(result)
        elif result is not None:
            # A shape is only drawn, so half the memory does for it.
            found[k] = replace(result, shapes=result.shapes.astype(np.float32),
                               end_moves=result.end_moves.astype(np.float32))
    if not any(found):
        for k, reason in failed.items():
            raise ProjectError(f"The buckling analysis of {sets[k].name} failed: {reason}.")
        raise ProjectError(NO_COMPRESSION)
    return BucklingEnvelope(found, failed)


def failed_note(results):
    """What to say of the combinations of ``results`` whose buckling couldn't be worked out, or
    nothing."""
    envelope = results.buckling_envelope
    if envelope is None or not envelope.failed:
        return ""
    names = [results.loads[k].name for k in envelope.failed]
    several = len(names) > 1
    return (f"The buckling analysis of {listed(names)} failed: "
            f"{next(iter(envelope.failed.values()))}. The lowest load factor leaves "
            f"{'them' if several else 'it'} out.")


def results_of(results, k):
    """The Results of the ``k``-th combination of an envelope's ``results``, as an analysis of it
    alone gives them. The latest few asked for are kept."""
    kept = results.each
    if k in kept:
        kept[k] = kept.pop(k)  # the latest last
        return kept[k]
    mesh, envelope = results.mesh, results.envelope
    if envelope is not None:
        mesh = _loaded(mesh, envelope, results.loads[k], k)
    one = Results(mesh, notes=list(results.notes), loads=[results.loads[k]])
    if envelope is not None:
        one.static = _static_of(mesh, envelope, k)
    if results.buckling_envelope is not None:
        found, failed = results.buckling_envelope.found[k], results.buckling_envelope.failed
        if found is not None:
            one.buckling = buckling_of(found)
        elif k in failed:
            one.notes.append(f"Buckling skipped: its analysis failed: {failed[k]}.")
        else:
            one.notes.append("Buckling skipped: n" + NO_COMPRESSION[1:])
    kept[k] = one
    while len(kept) > KEPT:
        del kept[next(iter(kept))]
    return one


def _loaded(mesh, envelope, loads, k):
    """``mesh`` with the loads of the ``k``-th combination, ``loads`` (a LoadSet)."""
    column = envelope.factors[:, k]
    w = envelope.cases.w @ column
    along = {envelope.cases.beam_ids[i]: w[i] for i in np.flatnonzero(w.any(axis=1))}
    at_nodes = {}
    for factor, node_loads in zip(column, envelope.node_loads, strict=True):
        for nid, load in node_loads.items() if factor else ():
            at_nodes[nid] = at_nodes.get(nid, 0.0) + factor * load
    model = replace(mesh.model, _beam_loads=along, _nodal_loads=at_nodes)
    return replace(mesh, model=model, factors=dict(loads.factors))


def _static_of(mesh, envelope, k):
    """The StaticResults of the ``k``-th combination, as reports.solve_static lays them out."""
    cases, column = envelope.cases, envelope.factors[:, k:k + 1]
    per = mesh.element_count // len(mesh.elements)
    values = cases.forces(slice(None), column, STATIONS)
    high, low = cases.stresses(slice(None), values)
    peak = np.maximum(np.abs(high), np.abs(low)).max(axis=(1, 2)).reshape(-1, per)
    along = {"x": envelope.x, **{key: _along(values[key], per)[..., 0] for key in FORCES}}
    stresses = {"sigma_max": _along(high, per)[..., 0], "sigma_min": _along(low, per)[..., 0]}
    diagrams, peak_stress = {}, {}
    for mid, row in envelope.members.items():
        stressed = not np.isnan(peak[row, 0])
        keys = {**along, **stresses} if stressed else along
        diagrams[mid] = {key: points[row] for key, points in keys.items()}
        peak_stress[mid] = peak[row] if stressed else None
    u, reactions = (v.reshape(-1, 6) for v in (cases.u @ column, cases.reactions @ column))
    index = {n: i for i, n in enumerate(cases.node_ids)}
    return StaticResults(dict(zip(cases.node_ids, u, strict=True)),
                         {n: reactions[index[n]] for n in mesh.supports}, diagrams, peak_stress,
                         envelope.applied[:, k], envelope.reaction_total[:, k])

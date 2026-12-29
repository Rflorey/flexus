"""What a project's load cases and combinations come to, for any front end: the total load of
each, which combinations a load case is in, where a combination's factors come from, and whether
the generated ones still go with the load cases.

They are worked out from the project alone, with no analysis: a total is there as soon as a
load is typed, to check it against what was meant."""

from __future__ import annotations

from collections import Counter
from itertools import chain

import numpy as np

from ..core import combinations
from ..core.model.loads import PURPOSES
from ..core.model.project import ProjectError
from ..core.units import GRAVITY
from ..fea.mesh import build_section
from .diagrams import member_axes

__all__ = ["OUTDATED", "case_total", "outdated", "source_of", "total_load", "used_in"]

#: What there is to say of generated combinations that are outdated().
OUTDATED = ("The combinations were generated before the load cases changed, so one that matters "
            "may be missing. Generate them again.")
#: A total this small next to the loads it is of is round-off, as loads that balance leave.
ROUND_OFF = 1e-12

#: The totals of the load cases of the latest project asked about, each worked out once. An
#: edit makes another project (flexus.app.session), so those of one never change.
_memory = {"project": None, "totals": {}}
#: What the latest combinations asked about were made from, and what generating them again gives
#: (_generated_again): together, as an analysis asks from a thread of its own.
_again = {"latest": (None, Counter())}


def total_load(project, factors):
    """The total force (Fx, Fy, Fz), in N, of the load cases in ``factors`` ({load case id:
    factor}), each times its factor."""
    return _sum([factor * case_total(project, lid) for lid, factor in factors.items()])


def case_total(project, lid):
    """The total force (Fx, Fy, Fz), in N, of the loads of the load case ``lid``, in global
    axes: its point loads, its loads along members and the members' own weight. It is
    flexus.fea.mesh.case_load without a mesh, for all the loads at once."""
    if _memory["project"] is not project:
        _memory["project"], _memory["totals"] = project, {}
    totals = _memory["totals"]
    if lid not in totals:
        totals[lid] = _case_total(project, project.load_cases[lid])
    return totals[lid]


def _case_total(project, case):
    along = case.member_loads
    w = _rows((load.wx, load.wy, load.wz) for load in along.values())
    turned = [k for k, load in enumerate(along.values()) if load.axes == "local"]
    if turned:
        ids = list(along)
        _, axes, _ = member_axes(project, [ids[k] for k in turned])
        w[turned] = np.einsum("ijk,ij->ik", axes, w[turned])
    parts = [_rows((load.fx, load.fy, load.fz) for load in case.node_loads.values()),
             w * _lengths(project, along)[:, None]]
    if case.self_weight:
        weight = np.zeros((len(project.members), 3))
        weight[:, 2] = -_weights(project) * _lengths(project, project.members)
        parts.append(weight)
    return _sum(np.concatenate(parts))


def _rows(triples):
    """An array (n, 3) of ``triples`` of numbers."""
    return np.fromiter(chain.from_iterable(triples), dtype=float).reshape(-1, 3)


def _lengths(project, ids):
    """The lengths (m) of the members ``ids``."""
    nodes, members = project.nodes, [project.members[mid] for mid in ids]
    return np.linalg.norm(_rows(nodes[m.end] for m in members)
                          - _rows(nodes[m.start] for m in members), axis=1)


def _weights(project):
    """How much each member weighs for its length (N/m), in the project's order."""
    kinds = [(m.section, m.material) for m in project.members.values()]
    each = {(section, material): project.materials[material].rho * GRAVITY
            * build_section(project.sections[section]).A for section, material in set(kinds)}
    return np.array([each[kind] for kind in kinds], dtype=float)


def _sum(forces):
    """The sum of ``forces``, with the round-off that balanced ones leave made 0."""
    forces = np.array(forces, dtype=float).reshape(-1, 3)
    total = forces.sum(axis=0)
    return np.where(np.abs(total) > ROUND_OFF * np.abs(forces).sum(), total, 0.0)


def used_in(project, lid):
    """Which combinations the load case ``lid`` is in, in words: "6 of 10 strength and 3 of 5
    service combinations", or "No combination"."""
    parts, last = [], 0
    for purpose in PURPOSES:
        of_it = project.envelope_combinations(purpose).values()
        count = sum(lid in c.factors for c in of_it)
        if count:
            parts.append(f"{count} of {len(of_it)} {purpose}")
            last = len(of_it)
    if not parts:
        return "No combination"
    return f"{' and '.join(parts)} combination{'' if last == 1 else 's'}"


def source_of(combination, load_cases):
    """Where a generated combination's factors come from, as sentences: the code, its rule, and
    what sets the combination apart there, "EN 1990, 6.10. Crowd leads."; or "" for one that a
    person typed."""
    if not combination.generated:
        return ""
    names = combinations.CODES[combination.code].split(", ")
    code = names[0 if combinations.is_european(combination.code) else 1]
    why = combinations.why(combination, load_cases)
    return f"{code}, {combination.rule}." + (f" {why[0].upper()}{why[1:]}." if why else "")


def outdated(project):
    """What shows that the load cases changed after the combinations were generated, so that
    generating them again would give others: ("combination", the first that isn't one of the
    new ones) or ("load_case", the first that they have and no generated one has); or None.
    That some of the new ones are missing shows nothing: a person deletes those that aren't
    needed, and one whose factors are typed over is a typed one."""
    generated = {cid: _what(c) for cid, c in project.combinations.items() if c.generated}
    if not generated or project.generated_with is None:
        return None
    again = _generated_again(project)
    unmatched = again.copy()
    for cid, what in generated.items():
        if not unmatched[what]:  # none has these factors, or another combination has them too
            return ("combination", cid)
        unmatched[what] -= 1
    held, wanted = ({lid for _, factors in some for lid, _ in factors}
                    for some in (generated.values(), again))
    return next((("load_case", lid) for lid in project.load_cases if lid in wanted - held), None)


def _what(combination):
    """What a combination is, whatever its name: its purpose and its factors."""
    return combination.purpose, frozenset(combination.factors.items())


def _generated_again(project):
    """How many combinations of each _what() generating them again would give: none if there
    would be too many. They depend on the load cases' types and ψ factors alone, and are worked
    out again when one of those changed: it can take half a second."""
    of = (project.generated_with,
          [(lid, case.kind, case.psi_factors) for lid, case in project.load_cases.items()])
    latest, again = _again["latest"]
    if latest != of:
        try:
            made = combinations.generate(project.load_cases, project.generated_with).combinations
        except ProjectError:
            made = ()
        again = Counter(map(_what, made))
        _again["latest"] = of, again
    return again

"""The problems with a project, for the bottom panel's Problems tab, for any front end: what its
model checks (flexus.fea.checks) find wrong before it is solved, the notes an analysis left, and
why one that was refused or failed didn't run, each a Problem with the part of the model it
names, so a front end can select it.

The checks here are the ones that take a moment on any model, so they can run after every edit:
a member that isn't connected to a support (fea.checks.loose_members), nodes and supports that
no member uses, planar mode with a node off the X–Z plane, and members too short to be intended;
own weight that is counted twice, combinations without loads, and generated ones that the load
cases have changed under (flexus.app.loads.outdated); and with a design code, the buckling
lengths that a person should look at, and combinations of another code (flexus.app.design).
The checks that need the model built and its stiffness looked at (an unstable structure, a node
every member is pinned at) run with an analysis, and what they find comes back as the analysis's
error. Nothing here imports Qt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from ..core import units
from ..core.model.common import listed, spanned
from ..core.model.design import CODES
from ..fea import checks
from . import design, loads, studies

__all__ = ["ERROR", "INFO", "MOST", "SHORT", "WARNING", "Problem", "collect", "count", "entity_in"]

#: A problem's severity. An INFO is a note, not a problem: a study a run passed over because it
#: doesn't apply to the model. It isn't counted, and never goes to the status bar.
ERROR, WARNING, INFO = "error", "warning", "info"
RANK = {ERROR: 0, WARNING: 1, INFO: 2}
#: A member shorter than this share of the model's extent is reported as short: the mockups'
#: "Member B21 is short (0.12 m)" is 0.7 % of its 18 m span.
SHORT = 0.01
#: The most problems of one kind that are listed one by one: more are summed up in one.
MOST = 100
#: How an analysis's words name a node or a member.
NAMED = re.compile(r"\b([Nn]ode|[Mm]ember)s? (\d+)")


@dataclass(frozen=True)
class Problem:
    """One thing wrong: ``severity`` (ERROR, WARNING or INFO), the ``message`` that says what and
    how to fix it, and ``entity``, the ("member", id), ("node", id), ("load_case", id) or
    ("combination", id) it is about, or None; or several of them, as a front end selects them:
    ("many", (("member", 25), ("member", 26))). The last three go by their ``name``. ``many`` is
    how many problems the row stands for: more than 1 for a row that sums up the ones that
    aren't listed one by one. ``short`` is what a line with little room says instead of the
    message's first sentence, or ""."""

    severity: str
    message: str
    entity: tuple | None = None
    many: int = 1
    name: str = ""
    short: str = ""

    @property
    def counts(self):
        """How many problems the row is: ``many``, or 0 for a note."""
        return 0 if self.severity == INFO else self.many

    @property
    def link(self):
        """The words of the link to the entity: "Member 3", or "Wind" for a load case."""
        if self.entity is None:
            return ""
        return self.name or f"{self.entity[0].capitalize()} {self.entity[1]}"

    @property
    def tip(self):
        """What pressing the link does: "Select member 3", "Select Wind", "Select them"."""
        if self.entity is not None and self.entity[0] == "many":
            return "Select them"
        return f"Select {self.name or self.link.lower()}"

    @property
    def brief(self):
        """The problem in one short line, without the stop: ``short``, or the message's first
        sentence."""
        return self.short or self.message.split(". ")[0].rstrip(".")


def count(found, severity=None):
    """How many problems ``found`` holds, the ones summed up in a row counted as they are, and
    notes not at all; only those of ``severity`` if it is given."""
    return sum(p.counts for p in found if severity in (None, p.severity))


def entity_in(text, project):
    """The first node or member that ``text`` names and ``project`` has, or None."""
    for kind, number in NAMED.findall(text):
        entity = (kind.lower(), int(number))
        held = project.nodes if entity[0] == "node" else project.members
        if entity[1] in held:
            return entity
    return None


def _model(project):
    found = []
    if not project.members:
        return found
    used = {n for m in project.members.values() for n in (m.start, m.end)}
    supports = [n for n in project.supports if n in used]
    if not supports:
        found.append(Problem(ERROR, "Add a support (Supports tab) so the structure is held "
                                    "in place."))
    else:
        loose = list(checks.loose_members(project, supports))
        for mid in loose[:MOST]:
            found.append(Problem(ERROR, f"Member {mid} is not connected to any support. Join it "
                                        "to the rest of the frame, or add a support.",
                                 ("member", mid)))
        if len(loose) > MOST:
            found.append(Problem(ERROR, f"{len(loose) - MOST} more members are not connected "
                                        "to any support", many=len(loose) - MOST))
    for n in dict.fromkeys(n for case in project.load_cases.values() for n in case.node_loads):
        if n in project.nodes and n not in used:
            found.append(Problem(ERROR, f"Node {n} has a load, but no member is connected to "
                                        "it.", ("node", n)))
    if project.settings.planar:
        for n in project.nodes:
            if n in used and abs(project.nodes[n][1]) > 1e-9:
                found.append(Problem(
                    ERROR, f"Planar frame mode works in the X–Z plane, but node {n} has Y = "
                           f"{units.fmt_display('length', project.nodes[n][1])} "
                           f"{units.unit('length')}. "
                           "Set its Y to 0, or turn off "
                           "Planar frame.", ("node", n)))
    return found + _loads(project) + _short(project) + _design(project)


def _loads(project):
    """What is odd in the load cases and the combinations of them."""
    cases, found = project.load_cases, []
    weighing = [lid for lid, case in cases.items() if case.self_weight]
    if len(weighing) > 1:
        names, last = [cases[lid].name for lid in weighing], weighing[-1]
        times = "twice" if len(names) == 2 else f"{len(names)} times"
        found.append(Problem(WARNING, f"The members' own weight is in {listed(names)}, so a "
                                      f"study of all the loads counts it {times}. Keep it in "
                                      "one load case.", ("load_case", last),
                             name=cases[last].name))
    if all(case.empty for case in cases.values()):
        return found  # the loads are still to come
    empty = [(cid, c) for cid, c in project.combinations.items()
             if all(cases[lid].empty for lid in c.factors)]
    for cid, c in empty[:MOST]:
        names = [cases[lid].name for lid in c.factors]
        why = (f": {listed(names)} {'has' if len(names) == 1 else 'have'} none." if names else
               ". Type a factor for a load case.")
        found.append(Problem(WARNING, f"Combination {c.name} has no loads in it{why}",
                             ("combination", cid), name=c.name))
    if len(empty) > MOST:
        found.append(Problem(WARNING, f"{len(empty) - MOST} more combinations have no loads in "
                                      "them", many=len(empty) - MOST))
    changed = loads.outdated(project)
    if changed:
        kind, key = changed
        held = cases if kind == "load_case" else project.combinations
        found.append(Problem(WARNING, loads.OUTDATED, changed, name=held[key].name))
    return found


def _design(project):
    """What the checks of the project's design code would go wrong on."""
    if not project.design.code:
        return []
    found, unsure = [], design.to_look_at(project)
    short = "have a buckling length to look at"
    short = (f"{len(unsure)} members {short}" if len(unsure) != 1 else
             f"Member {unsure[0]} {short.replace('have', 'has')}")
    reasons = design.doubts(project) if unsure else []
    for doubt in reasons[:MOST]:
        entity, name = ("member", doubt.members[0]), ""
        if len(doubt.members) > 1:
            entity = ("many", tuple(("member", mid) for mid in doubt.members))
            name = spanned("member", doubt.members).replace("m", "M", 1)
        found.append(Problem(WARNING, design.doubt_text(project, doubt), entity, name=name,
                             short=short))
    if len(reasons) > MOST:
        rest = len({mid for doubt in reasons[MOST:] for mid in doubt.members})
        found.append(Problem(WARNING, f"{rest} more member{'' if rest == 1 else 's'} "
                                      f"{'has' if rest == 1 else 'have'} a buckling length to "
                                      "look at", many=len(reasons) - MOST))
    wrong = design.of_another_code(project)
    if wrong:
        found.append(Problem(WARNING, design.another_code_text(project, wrong[0]),
                             ("combination", wrong[0]), name=project.combinations[wrong[0]].name,
                             short="The combinations don't go with "
                                   f"{CODES[project.design.code].name}"))
    return found


def _short(project):
    ids = list(project.members)
    points = np.array(list(project.nodes.values()), dtype=float).reshape(-1, 3)
    if not ids or not len(points):
        return []
    index = {nid: i for i, nid in enumerate(project.nodes)}
    start = np.array([index[project.members[m].start] for m in ids])
    end = np.array([index[project.members[m].end] for m in ids])
    length = np.linalg.norm(points[end] - points[start], axis=1)
    extent = float((points.max(axis=0) - points.min(axis=0)).max())
    short = np.flatnonzero(length < SHORT * extent)
    unit = units.unit("length")
    found = [Problem(WARNING, f"Member {ids[k]} is short "
                              f"({units.fmt_display('length', length[k])} {unit})",
                     ("member", ids[k])) for k in short[:MOST]]
    if len(short) > MOST:
        found.append(Problem(WARNING, f"{len(short) - MOST} more members are short",
                             many=len(short) - MOST))
    return found


def collect(project, results=None, error=""):
    """The problems of ``project``, errors first and in the order they were found: its model
    checks, then the notes of ``results``, the analysis it was solved by, and ``error``, the
    message of an analysis that was refused or failed, which names the part it is about, unless
    a check said the same. A study a run passed over is a note, last. That the combinations were
    outdated when it ran isn't said: a check says so for as long as they are."""
    found = _model(project)
    if error and error not in {p.message for p in found}:
        found.append(Problem(ERROR, error, entity_in(error, project)))
    for note in (results.notes if results is not None else ()):
        text = str(note)
        if text == loads.OUTDATED:
            continue
        skipped = any(text.startswith(start) for start in studies.SKIP_NOTES.values())
        found.append(Problem(INFO if skipped else WARNING, text, entity_in(text, project)))
    return sorted(found, key=lambda p: RANK[p.severity])  # stable: errors first

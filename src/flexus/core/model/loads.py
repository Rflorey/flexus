"""A project's loads: the load cases that hold them, the combinations of those, and which of
them a study applies.

A load case holds loads that act together, point loads, member loads and the members' own
weight, and has a type (dead, live, wind...) that the design codes' combinations go by
(flexus.core.combinations). A combination is some of the load cases, each times a factor. A
study applies all the load cases together, one of them, one combination, or each of a set of
combinations in turn, an envelope: its StudyLoads says which, and Project.load_sets gives them
as LoadSets, which flexus.fea.mesh applies.

Load cases and combinations are kept by id, a whole number from 1, as studies are, so that
renaming one leaves what refers to it alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import NamedTuple

from .common import ProjectError, check_name, check_number

LOAD_AXES = ("global", "local")


class Kind(NamedTuple):
    """A type of load case: its ``name`` in a list, the ``word`` for it in a sentence, and its
    letters in the combinations of EN 1990 (``en``) and of ASCE 7 (``asce``)."""

    name: str
    word: str
    en: str
    asce: str


#: The types of load case, in the order a list offers them.
KINDS = {
    "dead": Kind("Dead", "dead load", "G", "D"),
    "live": Kind("Live", "live load", "Q", "L"),
    "roof_live": Kind("Roof live", "roof live load", "Qr", "Lr"),
    "snow": Kind("Snow", "snow", "S", "S"),
    "rain": Kind("Rain", "rain", "R", "R"),
    "wind": Kind("Wind", "wind", "W", "W"),
    "earthquake": Kind("Earthquake", "earthquake", "E", "E"),
    "temperature": Kind("Temperature", "temperature", "T", "T"),
    "other": Kind("Other", "other loads", "F", "F"),
}

#: The categories that a live or a snow case's psi factors go by, as (words, (psi0, psi1,
#: psi2)): the recommended values of EN 1990:2002+A1:2005, table A1.1. A National Annex may
#: give others, which a load case then holds itself (LoadCase.psi).
CATEGORIES = {
    "live": {
        "A": ("A: homes", (0.7, 0.5, 0.3)),
        "B": ("B: offices", (0.7, 0.5, 0.3)),
        "C": ("C: where people gather", (0.7, 0.7, 0.6)),
        "D": ("D: shops", (0.7, 0.7, 0.6)),
        "E": ("E: storage", (1.0, 0.9, 0.8)),
        "F": ("F: vehicles up to 30 kN", (0.7, 0.7, 0.6)),
        "G": ("G: vehicles of 30 to 160 kN", (0.7, 0.5, 0.3)),
    },
    "snow": {
        "low": ("Up to 1000 m above sea level", (0.5, 0.2, 0.0)),
        "high": ("Above 1000 m, or in Finland, Iceland, Norway or Sweden", (0.7, 0.5, 0.2)),
    },
}
#: The psi factors of the types that have no categories (a roof's live load is category H).
#: EN 1990 gives none for rain, nor for what has no type: those a person types.
PSI = {"roof_live": (0.0, 0.0, 0.0), "wind": (0.6, 0.2, 0.0), "temperature": (0.6, 0.5, 0.0)}

#: What a combination is for, as a list says it.
PURPOSES = {"strength": "Strength (ULS)", "service": "Service (SLS)"}
#: What a study can apply (StudyLoads.what).
APPLIES = ("all", "case", "combination", "envelope")
#: The sets of combinations an envelope can be of: those for strength, for service, or all.
ENVELOPES = (*PURPOSES, "every")

#: A load's size at the end of a load case's name, "Crowd 5 kN/m²", which the short name drops.
_SIZE = re.compile(r"\s+[\d.,]+\s*(?:[kM]?N|[kMG]?Pa|[pk]sf|[pk]lf|psi|kips?|lbf?|kgf?|t)"
                   r"(?:/\S+)?\s*$")


def _check_load_values(load, names):
    for name in names:
        setattr(load, name, check_number(getattr(load, name), name))
    if not any(getattr(load, name) for name in names):
        raise ProjectError("Enter at least one load value that isn't zero.")


@dataclass
class NodeLoad:
    """Point forces (N) and moments (N m) at a node, in global axes."""

    fx: float = 0.0
    fy: float = 0.0
    fz: float = 0.0
    mx: float = 0.0
    my: float = 0.0
    mz: float = 0.0

    def check(self):
        _check_load_values(self, ("fx", "fy", "fz", "mx", "my", "mz"))


@dataclass
class MemberLoad:
    """Uniform force per length (N/m) along a whole member, in global or member axes."""

    wx: float = 0.0
    wy: float = 0.0
    wz: float = 0.0
    axes: str = "global"

    def check(self):
        if self.axes not in LOAD_AXES:
            raise ProjectError(f"Load axes must be 'global' or 'local', not {self.axes!r}.")
        _check_load_values(self, ("wx", "wy", "wz"))


@dataclass
class LoadCase:
    """Loads that act together. ``kind`` is its type (KINDS); ``self_weight`` puts the members'
    own weight in it; ``category`` (CATEGORIES, of a live or a snow case) picks its recommended
    psi factors, and ``psi``, if not None, are others typed in their place."""

    name: str
    kind: str = "other"
    self_weight: bool = False
    category: str = ""
    psi: tuple | None = None
    node_loads: dict = field(default_factory=dict)    # node id -> NodeLoad
    member_loads: dict = field(default_factory=dict)  # member id -> MemberLoad

    def check(self):
        """Check it and tidy its values, but for its loads, which are checked as they are
        added. A category that isn't one of its type's becomes the type's first, and psi
        factors typed the same as the recommended ones are those."""
        self.name = check_name(self.name, "load case")
        if self.kind not in KINDS:
            raise ProjectError(f"A load case's type must be one of {', '.join(KINDS)}, not "
                               f"{self.kind!r}.")
        self.self_weight = bool(self.self_weight)
        categories = CATEGORIES.get(self.kind, {})
        if self.category not in categories:
            self.category = next(iter(categories), "")
        if self.psi is None:
            return
        try:
            psi = tuple(check_number(v, "Each ψ factor") for v in self.psi)
        except TypeError:
            psi = ()
        if len(psi) != 3:
            raise ProjectError("Give all three ψ factors: ψ0, ψ1 and ψ2.")
        if not all(0 <= v <= 1 for v in psi):
            raise ProjectError("A ψ factor must be from 0 to 1.")
        self.psi = None if psi == self.recommended_psi else psi

    @property
    def recommended_psi(self):
        """(psi0, psi1, psi2) as EN 1990 recommends them for its type and category, or None."""
        categories = CATEGORIES.get(self.kind)
        if categories is not None:
            return categories.get(self.category, next(iter(categories.values())))[1]
        return PSI.get(self.kind)

    @property
    def psi_factors(self):
        """The psi factors it goes by: those typed, else those recommended, or None."""
        return self.recommended_psi if self.psi is None else self.psi

    @property
    def count(self):
        """How many loads it holds, its own weight not counted."""
        return len(self.node_loads) + len(self.member_loads)

    @property
    def empty(self):
        return not (self.count or self.self_weight)

    @property
    def short_name(self):
        """Its name without the size it may end in: "Crowd" for "Crowd 5 kN/m²"."""
        return _SIZE.sub("", self.name) or self.name


@dataclass
class Combination:
    """Some of the load cases, each times a factor: ``factors`` holds load case id -> factor,
    with none of them 0. ``purpose`` is what it is for (PURPOSES).

    One that flexus.core.combinations made has the ``code`` it goes by, the ``rule`` of it
    ("6.10"), and what sets it apart there: the load cases that ``leads``, those left
    ``without`` because they can help, and a ``note`` ("dead load at 1.0").
    Project.combination_reason words them. One that a person typed, or changed, has none."""

    name: str
    purpose: str = "strength"
    factors: dict = field(default_factory=dict)
    code: str = ""
    rule: str = ""
    leads: tuple = ()
    without: tuple = ()
    note: str = ""

    def check(self):
        """Check it and tidy its values: factors of 0 go."""
        self.name = check_name(self.name, "combination")
        if self.purpose not in PURPOSES:
            raise ProjectError(f"A combination is for {' or '.join(PURPOSES)}, not "
                               f"{self.purpose!r}.")
        factors = {k: check_number(v, "Each factor") for k, v in self.factors.items()}
        self.factors = {k: v for k, v in factors.items() if v}
        self.leads, self.without = tuple(self.leads), tuple(self.without)

    @property
    def generated(self):
        return bool(self.code)


@dataclass(frozen=True)
class StudyLoads:
    """Which loads a study applies: ``what`` is "all" the load cases together, one "case" or
    one "combination", whose id is ``key``, or an "envelope", whose ``key`` is the set of
    combinations it is of (ENVELOPES)."""

    what: str = "all"
    key: int | str | None = None

    def check(self):
        if self.what not in APPLIES:
            raise ProjectError(f"A study applies {', '.join(APPLIES[:-1])} or {APPLIES[-1]} "
                               f"loads, not {self.what!r}.")
        if self.what == "envelope" and self.key not in ENVELOPES:
            raise ProjectError(f"An envelope is of {', '.join(ENVELOPES[:-1])} or "
                               f"{ENVELOPES[-1]} combinations, not {self.key!r}.")
        if self.what in ("case", "combination") and (
                isinstance(self.key, bool) or not isinstance(self.key, int)):
            raise ProjectError(f"Say which {self.what} the study applies, by its number.")
        if self.what == "all" and self.key is not None:
            raise ProjectError("A study of all the load cases names none.")


@dataclass(frozen=True)
class LoadSet:
    """Loads that are solved together: the load cases in ``factors`` ({load case id: factor}),
    under the ``name`` that a report gives them. ``combination`` is the id of the combination
    it is, or None."""

    name: str
    factors: dict
    combination: int | None = None

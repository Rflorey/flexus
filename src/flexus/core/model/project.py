"""The project a person builds in the desktop app: its nodes, members, properties,
supports, loads, combinations and settings. Its loads are in load cases
(flexus.core.model.loads); node_loads and member_loads are those of the current one. What its
members are designed to is in design and member_design (flexus.core.model.design).

A project can be built and checked from plain Python, which is how the tests drive it.
Every quantity is stored in SI base units (m, N, Pa, kg); member roll angles are in
degrees. flexus.io.native_json reads and writes project files, and flexus.fea.mesh
builds the beam engine's materials and sections from a project's.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from itertools import chain, product

import numpy as np

from .. import sections, units
from ..design import curves, grades
from ..dofs import DOF_NAMES
from ..geometry import VERTICAL_LIMIT, VERTICAL_UP, local_axes
from ..sections import catalogues
from .common import (ProjectError, check_id, check_name, check_number, listed, numbered,
                     rename_key, unique_name, unnumbered)
from .design import Design, MemberDesign
from .loads import (LOAD_AXES, Combination, LoadCase, LoadSet, MemberLoad, NodeLoad,
                    StudyLoads)

__all__ = [
    "LOAD_AXES", "MAX_BUCKLING_MODES", "MAX_ELEMENTS", "MAX_MODES", "MAX_STUDY_NAME",
    "RELEASES", "SHAPES", "SHAPE_PARAMS", "STUDY_KINDS", "Combination", "Design", "LoadCase",
    "LoadSet", "MaterialDef", "MemberDef", "MemberDesign", "MemberLoad", "NodeLoad", "Project",
    "ProjectError",
    "SectionDef", "Settings", "StudyDef", "StudyLoads", "check_study_name",
    "default_study_name", "numbered", "support_type",
]

MAX_ELEMENTS = 50
MAX_MODES = 30
MAX_BUCKLING_MODES = 20

RELEASES = ("none", "start", "end", "both")
SHAPES = ("rectangle", "circle", "pipe", "general", *sections.NEW_SHAPES)

#: Parameters of each section shape, as (key, label, unit quantity, required). A flange
#: slope's quantity is None: it is in percent. A custom outline's "rings" are corners, not one
#: number (flexus.core.sections.check_rings).
SHAPE_PARAMS = {
    "rectangle": (("b", "Width b", "dim", True), ("h", "Depth h", "dim", True)),
    "circle": (("d", "Diameter d", "dim", True),),
    "pipe": (("d", "Outer diameter D", "dim", True), ("t", "Wall thickness t", "dim", True)),
    "general": (
        ("A", "Area A", "area", True),
        ("Iy", "Second moment Iy", "inertia", True),
        ("Iz", "Second moment Iz", "inertia", True),
        ("J", "Torsion constant J", "inertia", True),
        ("cy", "Half-width cy", "dim", False),
        ("cz", "Half-depth cz", "dim", False),
    ),
    **sections.NEW_SHAPE_PARAMS,
}
#: The words a size's text starts with, by shape (SectionDef.size_text).
SIZE_LETTERS = {"i": "I", "channel": "U", "tee": "T", "angle": "L", "box": "Box"}


def support_type(dofs, planar=False):
    """A plain name for what a support holds: Fixed, Pinned, Roller or Custom."""
    held = set(dofs) | ({"uy", "rx", "rz"} if planar else set())
    moves = held & {"ux", "uy", "uz"}
    turns = held & {"rx", "ry", "rz"}
    turns_free = turns <= ({"rx", "rz"} if planar else set())
    if len(moves) == 3 and len(turns) == 3:
        return "Fixed"
    if len(moves) == 3 and turns_free:
        return "Pinned"
    if moves and turns_free:
        return "Roller"
    return "Custom"


def _in_use(users, name, kind):
    one = len(users) == 1
    return ProjectError(f"{numbered('Member', users)} {'uses' if one else 'use'} {name!r}. Give "
                        f"{'it' if one else 'them'} another {kind} first.")


def _same_position(p, q):
    """Whether two nodes are at the same position: within 1e-9 m in every coordinate."""
    return max(abs(a - b) for a, b in zip(p, q, strict=True)) < 1e-9


def _cell(v):
    """floor(v * 2**29), worked out exactly for any finite coordinate v."""
    # Scaling by a power of two doesn't round. A coordinate of 2**52 or more is a whole
    # number, scaled as an int because the float could overflow.
    return math.floor(v * 536870912.0) if abs(v) < 4503599627370496.0 else int(v) << 29


class _Positions:
    """Nodes filed by position, so that finding the node at the same position as a new
    one looks only at the nodes near it, not at every node.

    The cells are 2**-29 m (about 1.9 nm) wide along each axis: wider than the 1e-9 m that
    _same_position allows, so two nodes at the same position are in the same cell or the
    next one along each axis, and find looks in those 27 cells. Yet a cell is narrow
    enough to hold at most 8 nodes at different positions, so however close together the
    nodes are, find compares a new one with at most 216. A position that isn't three
    finite floats, which only a project changed directly can hold, goes on a list that
    find compares one by one, as add_node compares every node.
    """

    def __init__(self, nodes):
        self.cells = {}  # cell -> [(order filed, node id, position)]
        self.unfiled = []  # [(order filed, node id, position)]
        self.filed = 0
        for nid, xyz in nodes.items():
            self.add(nid, xyz)

    def add(self, nid, xyz):
        entry = (self.filed, nid, xyz)
        self.filed += 1
        if len(xyz) == 3 and all(type(v) is float and math.isfinite(v) for v in xyz):
            self.cells.setdefault(tuple(_cell(v) for v in xyz), []).append(entry)
        else:
            self.unfiled.append(entry)

    def find(self, xyz):
        """The first node filed that is at the same position as xyz, or None. xyz is
        three finite floats, as _check_position makes it."""
        near = (self.cells.get(cell, ())
                for cell in product(*((c - 1, c, c + 1) for c in map(_cell, xyz))))
        found = None
        for order, nid, p in chain(*near, self.unfiled):
            if (found is None or order < found[0]) and _same_position(p, xyz):
                found = (order, nid)
        return None if found is None else found[1]


@dataclass
class MaterialDef:
    """An isotropic, linear-elastic material.

    ``grade`` is the steel grade it is of (flexus.core.design.grades), "" for none, whose
    strengths the design codes' checks take. ``strengths`` are others typed in their place, from
    the thinnest parts: (thickness, fy, fu) for the parts up to each thickness (m), the last one's
    None for any, in Pa. An fu that isn't known is None: only checks at holes need it. Neither
    changes an analysis, and a grade never changes E."""

    E: float
    nu: float
    rho: float = 0.0
    grade: str = ""
    strengths: tuple = ()

    @property
    def bands(self):
        """Its strengths, as grades.Bands from the thinnest parts: those typed, or its grade's.
        Empty if it has neither."""
        if self.strengths:
            return tuple(grades.Band(*band) for band in self.strengths)
        return grades.GRADES[self.grade].bands if self.grade else ()

    def strength(self, section):
        """The Band of strengths that a member of ``section`` (a SectionDef) in it takes, by its
        thickest part. None if it has no strengths, or none for parts as thick as that."""
        return grades.band_for(self.bands, grades.thickest(section)[0])

    def check(self):
        self.E = check_number(self.E, "Young's modulus E")
        self.nu = check_number(self.nu, "Poisson's ratio")
        self.rho = check_number(self.rho, "Density")
        if self.E <= 0:
            raise ProjectError("Young's modulus E must be greater than zero.")
        if not -1.0 < self.nu < 0.5:
            raise ProjectError("Poisson's ratio must be between -1 and 0.5 (steel is about 0.3).")
        if self.rho < 0:
            raise ProjectError("Density can't be negative.")
        self._check_strengths()

    def _check_strengths(self):
        name = str(self.grade or "").strip()
        found = grades.find(name) if name else None
        if name and found is None:
            raise ProjectError(f"There is no steel grade called {name!r} here. There are "
                               f"{listed(grades.GRADES)}. Type the strengths of any other.")
        self.grade = found.name if found else ""
        clean = []
        for band in self.strengths or ():
            try:
                thickness, fy, fu = band
            except (TypeError, ValueError):
                raise ProjectError("Each strength needs a thickness, fy and fu.") from None
            if clean and clean[-1][0] is None:
                raise ProjectError("Only the last strength can be for parts of any thickness.")
            if thickness is not None:
                thickness = check_number(thickness, "The thickness that a strength goes up to")
                if thickness <= (clean[-1][0] if clean else 0.0):
                    raise ProjectError("The thicknesses that the strengths go up to must be "
                                       "greater than zero, each greater than the one before.")
            fy = check_number(fy, "The yield strength fy")
            if fu is not None:
                fu = check_number(fu, "The tensile strength fu")
            if fy <= 0:
                raise ProjectError("The yield strength fy must be greater than zero.")
            if fu is not None and fu < fy:
                raise ProjectError("The tensile strength fu can't be less than the yield "
                                   "strength fy.")
            clean.append((thickness, fy, fu))
        self.strengths = tuple(clean)


@dataclass
class SectionDef:
    """A cross-section: a shape with its sizes (flexus.core.sections), or typed-in properties.

    ``size`` is the catalogue designation it came from, such as "IPE 300"
    (flexus.core.sections.catalogues), or None: check() keeps it only while the shape and
    sizes are that designation's, so changing a size clears it.

    ``made`` is how it is made, "hot", "cold", "rolled" or "welded" (flexus.core.design.curves,
    whose how_made says what it is taken for if this is None): it changes how it buckles, and no
    analysis."""

    shape: str
    params: dict = field(default_factory=dict)
    size: str | None = None
    made: str | None = None

    def check(self):
        self._check_sizes()
        self.made = self._checked_made()

    def _checked_made(self):
        """How it is made, if that isn't what its size and shape say already; else None, as for
        a way that sections of its shape aren't made."""
        ways = {way for made in curves.MADE.values() for way, _ in made}
        if self.made is not None and self.made not in ways:
            raise ProjectError(f"A section is made one of these ways: {listed(sorted(ways))}, not "
                               f"{self.made!r}.")
        if self.made not in dict(curves.MADE.get(self.shape, ())):
            return None
        taken = curves.how_made(replace(self, made=None))
        return None if self.made == taken else self.made

    def _check_sizes(self):
        if self.shape not in SHAPES:
            raise ProjectError(f"Unknown section shape {self.shape!r}.")
        if self.shape in sections.NEW_SHAPES:
            try:
                self.params = sections.check_params(self.shape, self.params)
            except sections.ShapeError as exc:
                raise ProjectError(str(exc)) from None
            self.size = self._checked_size()
            return
        specs = SHAPE_PARAMS[self.shape]
        known = [key for key, *_ in specs]
        for key in self.params:
            if key not in known:
                raise ProjectError(f"A {self.shape} section has no value called {key!r}.")
        clean = {}
        for key, label, _, required in specs:
            value = self.params.get(key)
            if value is None:
                if required:
                    raise ProjectError(f"{label} is required.")
                continue
            value = check_number(value, label)
            if value <= 0:
                raise ProjectError(f"{label} must be greater than zero.")
            clean[key] = value
        if self.shape == "pipe" and clean["t"] >= clean["d"] / 2:
            raise ProjectError("The wall thickness must be less than half the outer diameter.")
        if self.shape == "general" and ("cy" in clean) != ("cz" in clean):
            raise ProjectError("Give both cy and cz, or neither. They are only needed for "
                               "stresses.")
        self.params = clean
        self.size = self._checked_size()

    def _checked_size(self):
        """The catalogue designation, as the standard writes it, if the section is still that
        size; else None."""
        if not isinstance(self.size, str) or not self.size.strip():
            return None
        found = catalogues.entry(self.size)
        if found is None or found.shape != self.shape:
            return None
        sizes = found.sizes
        if set(sizes) != set(self.params) or any(
                not math.isclose(self.params[k], v, rel_tol=1e-9) for k, v in sizes.items()):
            return None
        return found.designation

    @property
    def has_shear_areas(self):
        return self.shape != "general"

    @property
    def principal_angle(self):
        """The angle (degrees) from the section's y axis to its principal axis u, which the
        solver takes as the member's local y: 0 unless the product of inertia isn't, as for
        an angle (flexus.core.sections.principal_angle)."""
        return sections.principal_angle(self)

    def size_text(self):
        if self.shape == "general":
            return "typed-in properties"
        if self.size:
            return self.size
        if self.shape == "outline":
            corners = sum(len(ring) for ring in self.params["rings"])
            return f"custom outline ({corners} corners)"
        mm = {k: units.fmt(units.to_display("dim", v)) for k, v in self.params.items()
              if k != "slope"}
        unit = units.unit("dim")
        if self.shape == "rectangle":
            return f"{mm['b']} × {mm['h']} {unit}"
        if self.shape == "circle":
            return f"Ø{mm['d']} {unit}"
        if self.shape == "pipe":
            return f"Ø{mm['d']} × {mm['t']} {unit}"
        letter = SIZE_LETTERS[self.shape]
        if self.shape == "angle":
            return f"{letter} {mm['h']} × {mm['b']} × {mm['t']} {unit}"
        if self.shape == "box":
            return f"{letter} {mm['h']} × {mm['b']} × {mm['t']} {unit}"
        text = f"{letter} {mm['h']} × {mm['b']} × {mm['tw']} × {mm['tf']} {unit}"
        if self.shape == "i" and ("b2" in mm or "tf2" in mm):
            text += (f", bottom flange {mm.get('b2', mm['b'])} × {mm.get('tf2', mm['tf'])} "
                     f"{unit}")
        return text


@dataclass
class MemberDef:
    """A straight member between two nodes. ``roll`` turns its section, in degrees."""

    start: int
    end: int
    section: str
    material: str
    roll: float = 0.0
    releases: str = "none"
    shear: bool = False


@dataclass
class Settings:
    """How the project is analysed."""

    elements_per_member: int = 8
    planar: bool = False
    modes: int = 6
    buckling_modes: int = 3

    def check(self):
        limits = (
            ("elements_per_member", "Elements per member", MAX_ELEMENTS),
            ("modes", "The number of modes", MAX_MODES),
            ("buckling_modes", "The number of buckling modes", MAX_BUCKLING_MODES),
        )
        for name, label, high in limits:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= high:
                raise ProjectError(f"{label} must be a whole number from 1 to {high}.")
        self.planar = bool(self.planar)


STUDY_KINDS = ("static", "modal", "buckling")
MAX_STUDY_NAME = 60
#: What a study of all the load cases together is called, and one of each envelope.
ALL_LOADS = "All loads"
ENVELOPE_NAMES = {"strength": "Strength envelope", "service": "Service envelope",
                  "every": "Envelope"}


def default_study_name(kind, settings, loads=ALL_LOADS):
    """The name a new study of ``kind`` starts with, after the dash of its title: Static and
    Buckling are named by their ``loads`` (Project.loads_name), Modal by how many modes it
    asks for."""
    if kind == "modal":
        return f"{settings.modes} mode{'' if settings.modes == 1 else 's'}"
    return loads


def check_study_name(name):
    """``name`` as a study's name: trimmed, 1 to MAX_STUDY_NAME characters. Raises
    ProjectError saying why not."""
    if not isinstance(name, str):
        raise ProjectError("A study's name must be text.")
    name = name.strip()
    if not name:
        raise ProjectError("Give the study a name.")
    if len(name) > MAX_STUDY_NAME:
        raise ProjectError(f"Keep the study's name to {MAX_STUDY_NAME} characters or fewer.")
    return name


@dataclass
class StudyDef:
    """One study of a project: an analysis of its ``kind`` (static, modal or buckling) with its
    own ``elements_per_member``; ``modes`` is the number of modes a modal study finds and
    ``buckling_modes`` those a buckling study does (each is ignored by the other kinds).
    ``loads`` says which loads it applies; a modal study applies none, so its are always the
    default."""

    name: str
    kind: str = "static"
    elements_per_member: int = 8
    modes: int = 6
    buckling_modes: int = 3
    loads: StudyLoads = StudyLoads()

    def check(self):
        self.name = check_study_name(self.name)
        if self.kind not in STUDY_KINDS:
            raise ProjectError(f"A study's kind must be one of {', '.join(STUDY_KINDS)}, "
                               f"not {self.kind!r}.")
        limits = (("elements_per_member", "Elements per member", MAX_ELEMENTS),
                  ("modes", "The number of modes", MAX_MODES),
                  ("buckling_modes", "The number of buckling modes", MAX_BUCKLING_MODES))
        for name, label, high in limits:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= high:
                raise ProjectError(f"{label} must be a whole number from 1 to {high}.")
        if self.kind == "modal":
            self.loads = StudyLoads()
        elif not isinstance(self.loads, StudyLoads):
            raise ProjectError("A study's loads must be a StudyLoads.")
        self.loads.check()


#: What the load case that every project starts with is called.
FIRST_CASE = "Load case 1"
#: The words for what a load is on, and where a load case keeps such loads.
_LOADS = {"node": ("at node", "node_loads"), "member": ("on member", "member_loads")}


def _first_load_cases():
    return {1: LoadCase(FIRST_CASE)}


@dataclass
class Project:
    """Everything the person has entered: geometry, properties, supports, loads, settings."""

    title: str = "Untitled"
    nodes: dict = field(default_factory=dict)         # id -> (x, y, z)
    sections: dict = field(default_factory=dict)      # name -> SectionDef
    materials: dict = field(default_factory=dict)     # name -> MaterialDef
    members: dict = field(default_factory=dict)       # id -> MemberDef
    supports: dict = field(default_factory=dict)      # node id -> restrained dof names
    load_cases: dict = field(default_factory=_first_load_cases)  # id (from 1) -> LoadCase
    combinations: dict = field(default_factory=dict)  # id (from 1) -> Combination, in order
    settings: Settings = field(default_factory=Settings)
    studies: dict = field(default_factory=dict)       # id (from 1) -> StudyDef, in order
    #: What the project is shown and typed in: display only, the project holds SI.
    units: units.Units = units.DEFAULT
    #: How the generated combinations were made (flexus.core.combinations.Options), or None.
    generated_with: object = None
    design: Design = Design()
    member_design: dict = field(default_factory=dict)  # member id -> MemberDesign, if typed
    #: The id of the load case that a new load goes into. It is not a part of the model: files
    #: leave it out, and changing it is no edit.
    current_case: int = field(default=1, compare=False)

    def ensure_studies(self):
        """Give a project with no studies the three its settings stand for: Static, Modal and
        Buckling, named as default_study_name does. Returns whether it made them."""
        if self.studies:
            return False
        s = self.settings
        for number, kind in enumerate(STUDY_KINDS, 1):
            self.studies[number] = StudyDef(default_study_name(kind, s), kind,
                                            s.elements_per_member, s.modes, s.buckling_modes)
        return True

    def next_study_id(self):
        return max(self.studies, default=0) + 1

    def unique_study_name(self, kind, name, ignore=None):
        """``name``, or if a study of ``kind`` has it already (in any case; the study with id
        ``ignore`` doesn't count), the name with " (2)", " (3)"... after it, whichever is the
        first free, the base cut short if it would be over MAX_STUDY_NAME. A " (n)" the name
        ends in is taken for an earlier such number."""
        return unique_name(name, [s.name for sid, s in self.studies.items()
                                  if s.kind == kind and sid != ignore], MAX_STUDY_NAME)

    def add_study(self, kind, name=None, source=None, loads=None):
        """Add a study of ``kind`` at the end, and return its id. It takes the settings'
        elements per member and modes, or ``source``'s (a StudyDef, as when duplicating), and
        ``name``, or one made as default_study_name does, made unique within its kind. It
        applies ``loads`` (a StudyLoads), or the source's, or every load case together."""
        if source is not None:
            kind = source.kind
        elif kind not in STUDY_KINDS:
            raise ProjectError(f"A study's kind must be one of {', '.join(STUDY_KINDS)}.")
        s = source or self.settings
        if loads is None:
            loads = source.loads if source else StudyLoads()
        self.check_study_loads(loads)
        name = check_study_name(
            name if name is not None else source.name if source else
            default_study_name(kind, s, self.loads_name(loads)))
        study = StudyDef(self.unique_study_name(kind, name), kind, s.elements_per_member,
                         s.modes, s.buckling_modes, loads)
        study.check()
        sid = self.next_study_id()
        self.studies[sid] = study
        return sid

    def rename_study(self, sid, name):
        """Name study ``sid`` ``name``, trimmed. Refused with ProjectError, saying why, if the
        name is empty, longer than MAX_STUDY_NAME or a study of the same kind has it already
        (in any case)."""
        self._require(sid, self.studies, "Study")
        study = self.studies[sid]
        name = check_study_name(name)
        if self.unique_study_name(study.kind, name, ignore=sid).casefold() != name.casefold():
            raise ProjectError(f"Another {study.kind} study is called {name!r} already. "
                               "Give this one another name.")
        study.name = name

    def delete_study(self, sid):
        """Delete study ``sid``. A project keeps at least one study: ProjectError otherwise."""
        self._require(sid, self.studies, "Study")
        if len(self.studies) == 1:
            raise ProjectError("A project keeps at least one study.")
        del self.studies[sid]

    def study_settings(self, study):
        """The Settings an analysis of ``study`` runs with: the model's planar, and the
        study's own other values."""
        return Settings(study.elements_per_member, self.settings.planar, study.modes,
                        study.buckling_modes)

    # ---- the loads of a study ---------------------------------------------------------
    def check_study_loads(self, loads):
        """Check that a study can apply ``loads`` (a StudyLoads): that the load case or the
        combination it names is there. An envelope may have no combinations yet."""
        loads.check()
        if loads.what == "case":
            self._require(loads.key, self.load_cases, "Load case")
        elif loads.what == "combination":
            self._require(loads.key, self.combinations, "Combination")

    def set_study_loads(self, sid, loads):
        """Have study ``sid`` apply ``loads``, a StudyLoads that check_study_loads allows. If
        its name is still the one that its loads gave it, with a number after it or not, it
        goes by the new ones: "All loads" becomes "Strength envelope". A name that was typed
        stays. A modal study applies none, so it stays as it is."""
        self._require(sid, self.studies, "Study")
        self.check_study_loads(loads)
        study = self.studies[sid]
        if study.kind == "modal" or loads == study.loads:
            return
        if self.loads_name(study.loads) in (study.name, unnumbered(study.name)):
            study.name = self.unique_study_name(study.kind, self.loads_name(loads), ignore=sid)
        study.loads = loads

    def loads_name(self, loads):
        """What to call ``loads`` (a StudyLoads): "All loads", the load case's or the
        combination's name, or "Strength envelope"."""
        if loads.what == "case":
            return self.load_cases[loads.key].name
        if loads.what == "combination":
            return self.combinations[loads.key].name
        return ENVELOPE_NAMES[loads.key] if loads.what == "envelope" else ALL_LOADS

    def envelope_combinations(self, key):
        """The combinations an envelope is of ({id: Combination}): those for "strength", for
        "service", or "every" one."""
        return {cid: c for cid, c in self.combinations.items() if key in ("every", c.purpose)}

    def load_sets(self, loads):
        """The loads that a study of ``loads`` (a StudyLoads) applies, as LoadSets: one, or for
        an envelope one for each of its combinations. ProjectError says why there are none."""
        self.check_study_loads(loads)
        if loads.what == "all":
            return [LoadSet(ALL_LOADS, dict.fromkeys(self.load_cases, 1.0))]
        if loads.what == "case":
            return [LoadSet(self.load_cases[loads.key].name, {loads.key: 1.0})]
        if loads.what == "combination":
            chosen = {loads.key: self.combinations[loads.key]}
        else:
            chosen = self.envelope_combinations(loads.key)
            if not chosen:
                kind = "" if loads.key == "every" else f"{loads.key} "
                raise ProjectError(f"There are no {kind}combinations for the envelope yet. "
                                   "Generate them, or type one.")
        return [LoadSet(c.name, dict(c.factors), cid) for cid, c in chosen.items()]

    def studies_of(self, what, key):
        """The ids of the studies that apply just the load case or the combination (``what``,
        "case" or "combination") with id ``key``."""
        return [sid for sid, s in self.studies.items() if s.loads == StudyLoads(what, key)]

    @staticmethod
    def _require(key, mapping, what):
        if key not in mapping:
            raise ProjectError(f"{what} {key} doesn't exist.")

    # ---- nodes ------------------------------------------------------------------
    def next_node_id(self):
        return max(self.nodes, default=0) + 1

    def add_node(self, nid, xyz):
        nid = check_id(nid, "The node number")
        if nid in self.nodes:
            raise ProjectError(f"Node {nid} already exists.")
        self.nodes[nid] = self._check_position(xyz)
        return nid

    def add_nodes(self, nodes):
        """Add nodes from (number, (x, y, z)) pairs, each checked as add_node checks it.

        The first one refused raises its ProjectError, and then none is added. Use this
        to add many nodes: add_node compares a new node with every node in the project,
        and this compares it only with the nodes near it, so tens of thousands of nodes
        take a moment rather than minutes. Each is checked against the project as it was
        when the call began, plus the nodes before it, so the pairs mustn't change the
        project, or take numbers from it as next_node_id does, while they are read.
        Returns the new numbers.
        """
        positions = _Positions(self.nodes)
        new = {}
        for nid, xyz in nodes:
            nid = check_id(nid, "The node number")
            if nid in self.nodes or nid in new:
                raise ProjectError(f"Node {nid} already exists.")
            new[nid] = xyz = self._check_position(xyz, positions=positions)
            positions.add(nid, xyz)
        self.nodes.update(new)
        return list(new)

    def update_node(self, old, nid, xyz):
        self._require(old, self.nodes, "Node")
        nid = check_id(nid, "The node number")
        if nid != old and nid in self.nodes:
            raise ProjectError(f"Node {nid} already exists.")
        xyz = self._check_position(xyz, ignore=old)
        self.nodes = {(nid if k == old else k): (xyz if k == old else v)
                      for k, v in self.nodes.items()}
        if nid != old:
            for m in self.members.values():
                m.start = nid if m.start == old else m.start
                m.end = nid if m.end == old else m.end
            self.supports = rename_key(self.supports, old, nid)
            for case in self.load_cases.values():
                case.node_loads = rename_key(case.node_loads, old, nid)
        return nid

    def _check_position(self, xyz, ignore=None, positions=None):
        """The checked coordinates. ``positions``, the nodes filed by position, saves
        comparing them with every node."""
        try:
            xyz = tuple(check_number(v, "Each coordinate") for v in xyz)
        except TypeError:
            raise ProjectError("A node needs X, Y and Z coordinates.") from None
        if len(xyz) != 3:
            raise ProjectError("A node needs X, Y and Z coordinates.")
        if positions is None:
            there = next((k for k, p in self.nodes.items()
                          if k != ignore and _same_position(p, xyz)), None)
        else:
            there = positions.find(xyz)
        if there is not None:
            raise ProjectError(f"Node {there} is already at that position.")
        return xyz

    def members_at(self, nid):
        return [k for k, m in self.members.items() if nid in (m.start, m.end)]

    def members_by_node(self):
        """members_at for every node at once: node -> its members. A node with no
        member isn't a key."""
        at = {}
        for k, m in self.members.items():
            for n in dict.fromkeys((m.start, m.end)):  # once, as in members_at
                at.setdefault(n, []).append(k)
        return at

    def node_dependents(self, nid):
        """What deleting a node would also delete, described for a confirmation message."""
        parts = []
        mids = self.members_at(nid)
        if mids:
            parts.append(numbered("member", mids))
        if nid in self.supports:
            parts.append("its support")
        loads = len(self.loads_on("node", nid))
        if loads:
            parts.append("its load" if loads == 1 else "its loads")
        return parts

    def delete_node(self, nid):
        self._require(nid, self.nodes, "Node")
        for mid in self.members_at(nid):
            self.delete_member(mid)
        self.supports.pop(nid, None)
        for case in self.load_cases.values():
            case.node_loads.pop(nid, None)
        del self.nodes[nid]

    # ---- members ----------------------------------------------------------------
    def next_member_id(self):
        return max(self.members, default=0) + 1

    def add_member(self, mid, member):
        mid = check_id(mid, "The member number")
        if mid in self.members:
            raise ProjectError(f"Member {mid} already exists.")
        self._check_member(member)
        self.members[mid] = member
        return mid

    def add_members(self, members):
        """Add members from (number, MemberDef) pairs, each checked as add_member checks it.

        The first one refused raises its ProjectError, and then none is added. Use this
        to add many members: add_member compares a new member with every member in the
        project to see if one already joins its two nodes, and this looks the pair up
        instead. Each is checked against the project as it was when the call began, plus
        the members before it, so the pairs mustn't change the project while they are
        read. As add_member does, it tidies each MemberDef it checks, turning numbers
        typed as text into numbers, even if a later one is refused. Returns the new
        numbers.
        """
        joins = {}  # the pair of nodes -> the first member joining them
        for k, m in self.members.items():
            joins.setdefault(frozenset((m.start, m.end)), k)
        new = {}
        for mid, member in members:
            mid = check_id(mid, "The member number")
            if mid in self.members or mid in new:
                raise ProjectError(f"Member {mid} already exists.")
            self._check_member(member, joins=joins)
            joins[frozenset((member.start, member.end))] = mid
            new[mid] = member
        self.members.update(new)
        return list(new)

    def update_member(self, old, mid, member):
        self._require(old, self.members, "Member")
        mid = check_id(mid, "The member number")
        if mid != old and mid in self.members:
            raise ProjectError(f"Member {mid} already exists.")
        self._check_member(member, ignore=old)
        self.members = {(mid if k == old else k): (member if k == old else v)
                        for k, v in self.members.items()}
        if mid != old:
            for case in self.load_cases.values():
                case.member_loads = rename_key(case.member_loads, old, mid)
            self.member_design = rename_key(self.member_design, old, mid)
        return mid

    def update_members(self, updates):
        """Change members from (number, MemberDef) pairs, each checked as update_member checks
        it, the numbers staying as they are. The first one refused raises its ProjectError,
        and then none is changed. Use this to change many members: update_member compares a
        member with every member in the project, and this looks the pair of nodes up instead,
        so a thousand members of 20,000 take a moment rather than seconds. As update_member
        does, it tidies each MemberDef it checks. Returns the numbers."""
        updates = list(updates)
        changing = {mid for mid, _ in updates}
        joins = {}  # the pair of nodes -> the first member that stays joining them
        for k, m in self.members.items():
            if k not in changing:
                joins.setdefault(frozenset((m.start, m.end)), k)
        new = {}
        for mid, member in updates:
            self._require(mid, self.members, "Member")
            self._check_member(member, joins=joins)
            joins[frozenset((member.start, member.end))] = mid
            new[mid] = member
        self.members = {k: new.get(k, m) for k, m in self.members.items()}
        return list(new)

    def _check_member(self, m, ignore=None, joins=None):
        """Check a member and tidy its values. ``joins``, each pair of nodes with the first
        member joining them, saves comparing it with every member."""
        m.start = check_id(m.start, "The start node")
        m.end = check_id(m.end, "The end node")
        for n in (m.start, m.end):
            if n not in self.nodes:
                raise ProjectError(f"Node {n} doesn't exist.")
        if m.start == m.end:
            raise ProjectError("A member needs two different nodes.")
        if joins is None:
            there = next((k for k, other in self.members.items()
                          if k != ignore and {other.start, other.end} == {m.start, m.end}),
                         None)
        else:
            there = joins.get(frozenset((m.start, m.end)))
        if there is not None:
            raise ProjectError(f"Member {there} already joins nodes {m.start} and {m.end}.")
        if m.section not in self.sections:
            raise ProjectError(f"There is no section called {m.section!r}." if m.section
                               else "Choose a section for the member.")
        if m.material not in self.materials:
            raise ProjectError(f"There is no material called {m.material!r}." if m.material
                               else "Choose a material for the member.")
        if m.releases not in RELEASES:
            raise ProjectError(f"Unknown end release {m.releases!r}.")
        m.roll = check_number(m.roll, "The roll angle")
        m.shear = bool(m.shear)
        if m.shear and not self.sections[m.section].has_shear_areas:
            raise ProjectError("Shear deformation needs a section with a shape. A general "
                               "section's typed-in properties have no shear areas.")

    def delete_member(self, mid):
        self._require(mid, self.members, "Member")
        del self.members[mid]
        for case in self.load_cases.values():
            case.member_loads.pop(mid, None)
        self.member_design.pop(mid, None)

    def member_length(self, mid):
        m = self.members[mid]
        return float(np.linalg.norm(np.subtract(self.nodes[m.end], self.nodes[m.start])))

    def member_up(self, member):
        """The 'up' vector the solver uses to orient this member's section."""
        d = np.subtract(self.nodes[member.end], self.nodes[member.start])
        return VERTICAL_UP if abs(d[2]) > VERTICAL_LIMIT * np.linalg.norm(d) else None

    def member_turn(self, mid):
        """The angle (degrees) that turns member ``mid``'s section for the analysis: its roll,
        plus its section's principal angle, so that the solver's local y and z are the
        section's principal axes u and v (0 but for a section like an angle)."""
        m = self.members[mid]
        section = self.sections.get(m.section)
        return m.roll + (section.principal_angle if section is not None else 0.0)

    def member_axes(self, mid):
        """Rows are the member's local x, y, z axes in global coordinates, as the analysis
        takes them: y and z are its section's principal axes (member_turn)."""
        m = self.members[mid]
        R, _ = local_axes(self.nodes[m.start], self.nodes[m.end],
                          math.radians(self.member_turn(mid)), self.member_up(m))
        return R

    def section_axes(self, mid):
        """Rows are member ``mid``'s x axis and its section's own y and z axes, in global
        coordinates: turned by the roll alone, as the section is drawn (its outline's y and z,
        flexus.core.sections.outline). The same as member_axes but for a section whose
        principal axes are at an angle."""
        m = self.members[mid]
        R, _ = local_axes(self.nodes[m.start], self.nodes[m.end], math.radians(m.roll),
                          self.member_up(m))
        return R

    # ---- materials and sections -----------------------------------------------------
    def material_users(self, name):
        return [k for k, m in self.members.items() if m.material == name]

    def section_users(self, name):
        return [k for k, m in self.members.items() if m.section == name]

    def add_material(self, name, material):
        name = check_name(name, "material")
        if name in self.materials:
            raise ProjectError(f"There is already a material called {name!r}.")
        material.check()
        self.materials[name] = material
        return name

    def update_material(self, old, name, material):
        self._require(old, self.materials, "Material")
        name = check_name(name, "material")
        if name != old and name in self.materials:
            raise ProjectError(f"There is already a material called {name!r}.")
        material.check()
        self.materials = {(name if k == old else k): (material if k == old else v)
                          for k, v in self.materials.items()}
        for m in self.members.values():
            m.material = name if m.material == old else m.material
        return name

    def delete_material(self, name):
        self._require(name, self.materials, "Material")
        users = self.material_users(name)
        if users:
            raise _in_use(users, name, "material")
        del self.materials[name]

    def add_section(self, name, section):
        name = check_name(name, "section")
        if name in self.sections:
            raise ProjectError(f"There is already a section called {name!r}.")
        section.check()
        self.sections[name] = section
        return name

    def update_section(self, old, name, section):
        self._require(old, self.sections, "Section")
        name = check_name(name, "section")
        if name != old and name in self.sections:
            raise ProjectError(f"There is already a section called {name!r}.")
        section.check()
        sheared = [k for k in self.section_users(old) if self.members[k].shear]
        if sheared and not section.has_shear_areas:
            raise ProjectError(f"{numbered('Member', sheared)} use shear deformation, which needs "
                               "a section with a shape, not typed-in properties.")
        self.sections = {(name if k == old else k): (section if k == old else v)
                         for k, v in self.sections.items()}
        for m in self.members.values():
            m.section = name if m.section == old else m.section
        return name

    def delete_section(self, name):
        self._require(name, self.sections, "Section")
        users = self.section_users(name)
        if users:
            raise _in_use(users, name, "section")
        del self.sections[name]

    # ---- design -----------------------------------------------------------------------
    def set_design(self, design):
        """Have the members designed as ``design``, a Design, says."""
        self.design = design.checked()

    def set_member_design(self, mid, design):
        """Keep ``design``, a MemberDesign, as what is typed of member ``mid``'s buckling
        lengths. One with nothing typed leaves them all to be worked out."""
        self._require(mid, self.members, "Member")
        design = design.checked()
        if design.typed:
            self.member_design[mid] = design
        else:
            self.member_design.pop(mid, None)

    # ---- supports ---------------------------------------------------------------------
    @staticmethod
    def _check_dofs(dofs):
        dofs = set(dofs)
        unknown = sorted(dofs - set(DOF_NAMES))
        if unknown:
            raise ProjectError(f"Unknown direction {unknown[0]!r}.")
        if not dofs:
            raise ProjectError("Tick at least one direction for the support to hold.")
        return tuple(d for d in DOF_NAMES if d in dofs)

    def add_support(self, nid, dofs):
        nid = check_id(nid, "The node number")
        self._require(nid, self.nodes, "Node")
        if nid in self.supports:
            raise ProjectError(f"Node {nid} already has a support. Select it in the table to "
                               "change it.")
        self.supports[nid] = self._check_dofs(dofs)
        return nid

    def update_support(self, old, nid, dofs):
        self._require(old, self.supports, "The support at node")
        nid = check_id(nid, "The node number")
        self._require(nid, self.nodes, "Node")
        if nid != old and nid in self.supports:
            raise ProjectError(f"Node {nid} already has a support.")
        dofs = self._check_dofs(dofs)
        self.supports = {(nid if k == old else k): (dofs if k == old else v)
                         for k, v in self.supports.items()}
        return nid

    def delete_support(self, nid):
        self._require(nid, self.supports, "The support at node")
        del self.supports[nid]

    # ---- load cases -------------------------------------------------------------------
    def load_case(self, lid=None):
        """The load case with id ``lid``, or the current one."""
        lid = self.current_case if lid is None else lid
        self._require(lid, self.load_cases, "Load case")
        return self.load_cases[lid]

    def next_load_case_id(self):
        return max(self.load_cases, default=0) + 1

    def unique_load_case_name(self, name, ignore=None):
        """``name``, or if another load case has it already, that with " (2)" and so on."""
        return unique_name(name, [c.name for k, c in self.load_cases.items() if k != ignore], 40)

    def add_load_case(self, case, lid=None):
        """Add a load case at the end, and return its id: ``lid``, or the next one free. The
        current load case stays the current one."""
        lid = (self.next_load_case_id() if lid is None else
               check_id(lid, "The load case's number"))
        if lid in self.load_cases:
            raise ProjectError(f"Load case {lid} already exists.")
        case.check()
        self._check_free(case.name, self.load_cases, "load case")
        self.load_cases[lid] = case
        return lid

    def update_load_case(self, lid, case):
        """Give load case ``lid`` the name, type, own weight and psi factors of ``case`` (a
        LoadCase). It keeps its loads."""
        old = self.load_case(lid)
        case.check()
        self._check_free(case.name, self.load_cases, "load case", ignore=lid)
        case.node_loads, case.member_loads = old.node_loads, old.member_loads
        self.load_cases[lid] = case
        return lid

    def delete_load_case(self, lid):
        """Delete load case ``lid``, with its loads, the generated combinations that include
        it, and its factor in the typed ones. A project keeps at least one load case, and one
        that a study runs, by itself or in a combination that would go, isn't deleted:
        ProjectError otherwise."""
        self.load_case(lid)
        if len(self.load_cases) == 1:
            raise ProjectError("A project keeps at least one load case.")
        gone = [cid for cid, c in self.combinations.items() if c.generated and lid in c.factors]
        self._check_unused("case", [lid], "this load case")
        self._check_unused("combination", gone, "a combination that includes it")
        order = list(self.load_cases)
        del self.load_cases[lid]
        for cid in gone:
            del self.combinations[cid]
        for c in self.combinations.values():
            c.factors = {k: v for k, v in c.factors.items() if k != lid}
            c.leads = tuple(k for k in c.leads if k != lid)
            c.without = tuple(k for k in c.without if k != lid)
        if self.current_case == lid:  # the one before it is now, or the first
            at = order.index(lid)
            self.current_case = order[at - 1] if at else order[1]

    @property
    def self_weight(self):
        """Whether a load case includes the members' own weight. Setting it to True puts it in
        the only load case, or else the first dead one, or else a new one; to False, takes it
        out of every one."""
        return any(case.self_weight for case in self.load_cases.values())

    @self_weight.setter
    def self_weight(self, on):
        if not on:
            for case in self.load_cases.values():
                case.self_weight = False
        elif not self.self_weight:
            cases = list(self.load_cases.values())
            dead = cases if len(cases) == 1 else [c for c in cases if c.kind == "dead"]
            if dead:
                dead[0].self_weight = True
            else:
                self.add_load_case(LoadCase(self.unique_load_case_name("Self-weight"), "dead",
                                            self_weight=True))

    # ---- combinations -----------------------------------------------------------------
    def next_combination_id(self):
        return max(self.combinations, default=0) + 1

    def add_combination(self, combination, cid=None):
        """Add a combination at the end, and return its id: ``cid``, or the next one free."""
        cid = (self.next_combination_id() if cid is None else
               check_id(cid, "The combination's number"))
        if cid in self.combinations:
            raise ProjectError(f"Combination {cid} already exists.")
        self._check_combination(combination)
        self.combinations[cid] = combination
        return cid

    def update_combination(self, cid, combination):
        """Change combination ``cid`` to ``combination``. A generated one whose factors or
        purpose change is a typed one from then on: it no longer is what the code says."""
        self._require(cid, self.combinations, "Combination")
        self._check_combination(combination, ignore=cid)
        old = self.combinations[cid]
        if (combination.factors, combination.purpose) != (old.factors, old.purpose):
            combination = Combination(combination.name, combination.purpose, combination.factors)
        self.combinations[cid] = combination
        return cid

    def delete_combination(self, cid):
        """Delete combination ``cid``. One that a study runs by itself isn't deleted:
        ProjectError."""
        self._require(cid, self.combinations, "Combination")
        self._check_unused("combination", [cid], "this combination")
        del self.combinations[cid]

    def replace_generated(self, combinations, options=None):
        """Put ``combinations``, just generated with ``options``, in the place of those that
        were generated before, and return their ids. The typed ones stay. One with the name of
        one it replaces takes its id, so that a study of ULS-3 stays one of ULS-3; if a study
        runs one that would be gone, ProjectError says so and nothing changes."""
        old = {c.name.casefold(): cid for cid, c in self.combinations.items() if c.generated}
        names = {c.name.casefold() for c in combinations}
        self._check_unused("combination", [cid for name, cid in old.items() if name not in names],
                           "a combination that would be gone")
        typed = {cid: c for cid, c in self.combinations.items() if not c.generated}
        number = self.next_combination_id()
        new = {}
        for c in combinations:
            self._check_combination(c, among={**typed, **new})
            cid = old.get(c.name.casefold())
            if cid is None:
                cid, number = number, number + 1
            new[cid] = c
        before = []  # the typed ones ahead of the first generated one stay ahead
        for cid, c in self.combinations.items():
            if c.generated:
                break
            before.append(cid)
        self.combinations = {**{k: typed.pop(k) for k in before}, **new, **typed}
        self.generated_with = options
        return list(new)

    def _check_combination(self, combination, ignore=None, among=None):
        combination.check()
        for lid in combination.factors:
            self._require(lid, self.load_cases, "Load case")
        # What a generated one says of load cases that are gone is of no use.
        combination.leads, combination.without = (
            tuple(lid for lid in ids if lid in self.load_cases)
            for ids in (combination.leads, combination.without))
        self._check_free(combination.name, self.combinations if among is None else among,
                         "combination", ignore)

    @staticmethod
    def _check_free(name, items, what, ignore=None):
        """Check that none of ``items`` has ``name``, but the one whose key is ``ignore``."""
        if any(k != ignore and item.name.casefold() == name.casefold()
               for k, item in items.items()):
            raise ProjectError(f"There is already a {what} called {name!r}.")

    def _check_unused(self, what, keys, words):
        """Check that no study runs one of the load cases or combinations (``what``) with ids
        ``keys``; ``words`` says in the message what it runs."""
        users = [repr(self.studies[sid].name) for key in keys for sid in
                 self.studies_of(what, key)]
        if users:
            one = len(users) == 1
            raise ProjectError(f"{'Study' if one else 'Studies'} {listed(users)} "
                               f"{'runs' if one else 'run'} {words}. Choose other loads for "
                               f"{'it' if one else 'them'} first.")

    # ---- loads ------------------------------------------------------------------------
    # A load is in the load case whose id is ``case``: the current one, unless it is given.
    @property
    def node_loads(self):
        """The current load case's loads at nodes: node id -> NodeLoad."""
        return self.load_cases[self.current_case].node_loads

    @node_loads.setter
    def node_loads(self, loads):
        self.load_cases[self.current_case].node_loads = loads

    @property
    def member_loads(self):
        """The current load case's loads on members: member id -> MemberLoad."""
        return self.load_cases[self.current_case].member_loads

    @member_loads.setter
    def member_loads(self, loads):
        self.load_cases[self.current_case].member_loads = loads

    def loads_on(self, on, key):
        """The loads on the "node" or "member" (``on``) numbered ``key``, one at most in each
        load case: {load case id: load}."""
        found = {lid: getattr(case, _LOADS[on][1]).get(key)
                 for lid, case in self.load_cases.items()}
        return {lid: load for lid, load in found.items() if load is not None}

    def add_node_load(self, nid, load, case=None):
        return self._add_load("node", nid, load, case)

    def update_node_load(self, old, nid, load, case=None, to=None):
        """Change the load at node ``old``, to ``load`` at node ``nid``; ``to`` is the id of
        the load case to move it to, if it goes to another."""
        return self._update_load("node", old, nid, load, case, to)

    def delete_node_load(self, nid, case=None):
        self._delete_load("node", nid, case)

    def add_member_load(self, mid, load, case=None):
        return self._add_load("member", mid, load, case)

    def update_member_load(self, old, mid, load, case=None, to=None):
        """Change the load on member ``old``, as update_node_load does one at a node."""
        return self._update_load("member", old, mid, load, case, to)

    def delete_member_load(self, mid, case=None):
        self._delete_load("member", mid, case)

    def _in(self, case):
        """" in Wind", for a message, if there are several load cases to tell apart."""
        return f" in {case.name}" if len(self.load_cases) > 1 else ""

    def _load_place(self, on, key):
        """``key`` as the number of a node or member (``on``) that there is."""
        key = check_id(key, f"The {on} number")
        self._require(key, self.nodes if on == "node" else self.members, on.capitalize())
        return key

    def _loads_with(self, on, key, case):
        """The loads on nodes or members (``on``) of ``case``, which has one on ``key``."""
        words, name = _LOADS[on]
        loads = getattr(case, name)
        if key not in loads:
            raise ProjectError(f"The load {words} {key}{self._in(case)} doesn't exist.")
        return loads

    def _add_load(self, on, key, load, case):
        case = self.load_case(case)
        key = self._load_place(on, key)
        loads = getattr(case, _LOADS[on][1])
        if key in loads:
            raise ProjectError(f"{on.capitalize()} {key} already has a load{self._in(case)}. "
                               "Select it in the table to change it.")
        load.check()
        loads[key] = load
        return key

    def _update_load(self, on, old, key, load, case, to):
        case = self.load_case(case)
        to = case if to is None else self.load_case(to)
        loads = self._loads_with(on, old, case)
        key = self._load_place(on, key)
        there = getattr(to, _LOADS[on][1])
        if (to is not case or key != old) and key in there:
            raise ProjectError(f"{on.capitalize()} {key} already has a load{self._in(to)}.")
        load.check()
        if to is case:
            setattr(case, _LOADS[on][1], {(key if k == old else k): (load if k == old else v)
                                          for k, v in loads.items()})
        else:
            del loads[old]
            there[key] = load
        return key

    def _delete_load(self, on, key, case):
        del self._loads_with(on, key, self.load_case(case))[key]

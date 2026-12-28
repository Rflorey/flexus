"""The project a person builds in the desktop app: its nodes, members, properties,
supports, loads and settings.

A project can be built and checked from plain Python, which is how the tests drive it.
Every quantity is stored in SI base units (m, N, Pa, kg); member roll angles are in
degrees. flexus.io.native_json reads and writes project files, and flexus.fea.mesh
builds the beam engine's materials and sections from a project's.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from itertools import chain, product

import numpy as np

from .. import sections, units
from ..dofs import DOF_NAMES
from ..geometry import VERTICAL_LIMIT, local_axes
from ..sections import catalogues

MAX_ELEMENTS = 50
MAX_MODES = 30
MAX_BUCKLING_MODES = 20

RELEASES = ("none", "start", "end", "both")
LOAD_AXES = ("global", "local")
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

# Vertical members point their section depth along -X. A frame drawn in the
# X-Z plane then bends every member about its local y axis, which is global Y.
VERTICAL_UP = (-1.0, 0.0, 0.0)


class ProjectError(ValueError):
    """A problem with the project, worded for the person using the app."""


def numbered(word, items):
    """Name items in a sentence: 'node 3', 'nodes 3 and 4', 'nodes 3, 4 and 7'."""
    items = [str(i) for i in items]
    if len(items) == 1:
        return f"{word} {items[0]}"
    return f"{word}s {', '.join(items[:-1])} and {items[-1]}"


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


def _number(value, what):
    try:
        if isinstance(value, bool):
            raise TypeError
        value = float(value)
    except (TypeError, ValueError):
        raise ProjectError(f"{what} must be a number.") from None
    if not math.isfinite(value):
        raise ProjectError(f"{what} must be a finite number.")
    return value


def _check_id(value, what):
    try:
        if isinstance(value, bool):
            raise TypeError
        if isinstance(value, str):
            number = int(value.strip())
        elif isinstance(value, float) and value.is_integer():
            number = int(value)
        elif isinstance(value, int):
            number = value
        else:
            raise TypeError
    except (TypeError, ValueError):
        raise ProjectError(f"{what} must be a whole number.") from None
    if number < 1:
        raise ProjectError(f"{what} must be 1 or more.")
    return number


def _check_name(value, what):
    name = str(value).strip()
    if not name:
        raise ProjectError(f"Give the {what} a name.")
    if len(name) > 40:
        raise ProjectError(f"Keep the {what} name to 40 characters or fewer.")
    return name


def _rename_key(mapping, old, new):
    return {(new if k == old else k): v for k, v in mapping.items()}


def _in_use(users, name, kind):
    one = len(users) == 1
    return ProjectError(f"{numbered('Member', users)} {'uses' if one else 'use'} {name!r}. Give "
                        f"{'it' if one else 'them'} another {kind} first.")


def _check_load_values(load, names):
    for name in names:
        setattr(load, name, _number(getattr(load, name), name))
    if not any(getattr(load, name) for name in names):
        raise ProjectError("Enter at least one load value that isn't zero.")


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
    """An isotropic, linear-elastic material."""

    E: float
    nu: float
    rho: float = 0.0

    def check(self):
        self.E = _number(self.E, "Young's modulus E")
        self.nu = _number(self.nu, "Poisson's ratio")
        self.rho = _number(self.rho, "Density")
        if self.E <= 0:
            raise ProjectError("Young's modulus E must be greater than zero.")
        if not -1.0 < self.nu < 0.5:
            raise ProjectError("Poisson's ratio must be between -1 and 0.5 (steel is about 0.3).")
        if self.rho < 0:
            raise ProjectError("Density can't be negative.")


@dataclass
class SectionDef:
    """A cross-section: a shape with its sizes (flexus.core.sections), or typed-in properties.

    ``size`` is the catalogue designation it came from, such as "IPE 300"
    (flexus.core.sections.catalogues), or None: check() keeps it only while the shape and
    sizes are that designation's, so changing a size clears it."""

    shape: str
    params: dict = field(default_factory=dict)
    size: str | None = None

    def check(self):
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
            value = _number(value, label)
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
class Settings:
    """How the project is analysed."""

    elements_per_member: int = 8
    planar: bool = False
    self_weight: bool = False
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
        self.self_weight = bool(self.self_weight)


STUDY_KINDS = ("static", "modal", "buckling")
MAX_STUDY_NAME = 60


def default_study_name(kind, settings):
    """The name a new study of ``kind`` starts with, after the dash of its title: Static and
    Buckling are named by their loads, Modal by how many modes it asks for."""
    if kind == "modal":
        return f"{settings.modes} mode{'' if settings.modes == 1 else 's'}"
    return "All loads"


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
    ``buckling_modes`` those a buckling study does (each is ignored by the other kinds)."""

    name: str
    kind: str = "static"
    elements_per_member: int = 8
    modes: int = 6
    buckling_modes: int = 3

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


@dataclass
class Project:
    """Everything the person has entered: geometry, properties, supports, loads, settings."""

    title: str = "Untitled"
    nodes: dict = field(default_factory=dict)         # id -> (x, y, z)
    sections: dict = field(default_factory=dict)      # name -> SectionDef
    materials: dict = field(default_factory=dict)     # name -> MaterialDef
    members: dict = field(default_factory=dict)       # id -> MemberDef
    supports: dict = field(default_factory=dict)      # node id -> restrained dof names
    node_loads: dict = field(default_factory=dict)    # node id -> NodeLoad
    member_loads: dict = field(default_factory=dict)  # member id -> MemberLoad
    settings: Settings = field(default_factory=Settings)
    studies: dict = field(default_factory=dict)       # id (from 1) -> StudyDef, in order
    #: What the project is shown and typed in: display only, the project holds SI.
    units: units.Units = units.DEFAULT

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
        taken = {s.name.casefold() for sid, s in self.studies.items()
                 if s.kind == kind and sid != ignore}
        if name.casefold() not in taken:
            return name
        base = re.sub(r" \(\d+\)$", "", name)
        number = 2
        while True:
            tail = f" ({number})"
            candidate = base[:MAX_STUDY_NAME - len(tail)].rstrip() + tail  # still fits
            if candidate.casefold() not in taken:
                return candidate
            number += 1

    def add_study(self, kind, name=None, source=None):
        """Add a study of ``kind`` at the end, and return its id. It takes the settings'
        elements per member and modes, or ``source``'s (a StudyDef, as when duplicating), and
        ``name``, or one made as default_study_name does, made unique within its kind."""
        if source is not None:
            kind = source.kind
        elif kind not in STUDY_KINDS:
            raise ProjectError(f"A study's kind must be one of {', '.join(STUDY_KINDS)}.")
        s = source or self.settings
        name = check_study_name(name if name is not None else
                                (source.name if source else default_study_name(kind, s)))
        sid = self.next_study_id()
        self.studies[sid] = StudyDef(self.unique_study_name(kind, name), kind,
                                     s.elements_per_member, s.modes, s.buckling_modes)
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
        """The Settings an analysis of ``study`` runs with: the model's planar and
        self-weight, and the study's own other values."""
        return Settings(study.elements_per_member, self.settings.planar,
                        self.settings.self_weight, study.modes, study.buckling_modes)

    @staticmethod
    def _require(key, mapping, what):
        if key not in mapping:
            raise ProjectError(f"{what} {key} doesn't exist.")

    # ---- nodes ------------------------------------------------------------------
    def next_node_id(self):
        return max(self.nodes, default=0) + 1

    def add_node(self, nid, xyz):
        nid = _check_id(nid, "The node number")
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
            nid = _check_id(nid, "The node number")
            if nid in self.nodes or nid in new:
                raise ProjectError(f"Node {nid} already exists.")
            new[nid] = xyz = self._check_position(xyz, positions=positions)
            positions.add(nid, xyz)
        self.nodes.update(new)
        return list(new)

    def update_node(self, old, nid, xyz):
        self._require(old, self.nodes, "Node")
        nid = _check_id(nid, "The node number")
        if nid != old and nid in self.nodes:
            raise ProjectError(f"Node {nid} already exists.")
        xyz = self._check_position(xyz, ignore=old)
        self.nodes = {(nid if k == old else k): (xyz if k == old else v)
                      for k, v in self.nodes.items()}
        if nid != old:
            for m in self.members.values():
                m.start = nid if m.start == old else m.start
                m.end = nid if m.end == old else m.end
            self.supports = _rename_key(self.supports, old, nid)
            self.node_loads = _rename_key(self.node_loads, old, nid)
        return nid

    def _check_position(self, xyz, ignore=None, positions=None):
        """The checked coordinates. ``positions``, the nodes filed by position, saves
        comparing them with every node."""
        try:
            xyz = tuple(_number(v, "Each coordinate") for v in xyz)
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
        if nid in self.node_loads:
            parts.append("its load")
        return parts

    def delete_node(self, nid):
        self._require(nid, self.nodes, "Node")
        for mid in self.members_at(nid):
            self.delete_member(mid)
        self.supports.pop(nid, None)
        self.node_loads.pop(nid, None)
        del self.nodes[nid]

    # ---- members ----------------------------------------------------------------
    def next_member_id(self):
        return max(self.members, default=0) + 1

    def add_member(self, mid, member):
        mid = _check_id(mid, "The member number")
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
            mid = _check_id(mid, "The member number")
            if mid in self.members or mid in new:
                raise ProjectError(f"Member {mid} already exists.")
            self._check_member(member, joins=joins)
            joins[frozenset((member.start, member.end))] = mid
            new[mid] = member
        self.members.update(new)
        return list(new)

    def update_member(self, old, mid, member):
        self._require(old, self.members, "Member")
        mid = _check_id(mid, "The member number")
        if mid != old and mid in self.members:
            raise ProjectError(f"Member {mid} already exists.")
        self._check_member(member, ignore=old)
        self.members = {(mid if k == old else k): (member if k == old else v)
                        for k, v in self.members.items()}
        if mid != old:
            self.member_loads = _rename_key(self.member_loads, old, mid)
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
        m.start = _check_id(m.start, "The start node")
        m.end = _check_id(m.end, "The end node")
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
        m.roll = _number(m.roll, "The roll angle")
        m.shear = bool(m.shear)
        if m.shear and not self.sections[m.section].has_shear_areas:
            raise ProjectError("Shear deformation needs a section with a shape. A general "
                               "section's typed-in properties have no shear areas.")

    def delete_member(self, mid):
        self._require(mid, self.members, "Member")
        del self.members[mid]
        self.member_loads.pop(mid, None)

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
        name = _check_name(name, "material")
        if name in self.materials:
            raise ProjectError(f"There is already a material called {name!r}.")
        material.check()
        self.materials[name] = material
        return name

    def update_material(self, old, name, material):
        self._require(old, self.materials, "Material")
        name = _check_name(name, "material")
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
        name = _check_name(name, "section")
        if name in self.sections:
            raise ProjectError(f"There is already a section called {name!r}.")
        section.check()
        self.sections[name] = section
        return name

    def update_section(self, old, name, section):
        self._require(old, self.sections, "Section")
        name = _check_name(name, "section")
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
        nid = _check_id(nid, "The node number")
        self._require(nid, self.nodes, "Node")
        if nid in self.supports:
            raise ProjectError(f"Node {nid} already has a support. Select it in the table to "
                               "change it.")
        self.supports[nid] = self._check_dofs(dofs)
        return nid

    def update_support(self, old, nid, dofs):
        self._require(old, self.supports, "The support at node")
        nid = _check_id(nid, "The node number")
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

    # ---- loads ------------------------------------------------------------------------
    def add_node_load(self, nid, load):
        nid = _check_id(nid, "The node number")
        self._require(nid, self.nodes, "Node")
        if nid in self.node_loads:
            raise ProjectError(f"Node {nid} already has a load. Select it in the table to "
                               "change it.")
        load.check()
        self.node_loads[nid] = load
        return nid

    def update_node_load(self, old, nid, load):
        self._require(old, self.node_loads, "The load at node")
        nid = _check_id(nid, "The node number")
        self._require(nid, self.nodes, "Node")
        if nid != old and nid in self.node_loads:
            raise ProjectError(f"Node {nid} already has a load.")
        load.check()
        self.node_loads = {(nid if k == old else k): (load if k == old else v)
                           for k, v in self.node_loads.items()}
        return nid

    def delete_node_load(self, nid):
        self._require(nid, self.node_loads, "The load at node")
        del self.node_loads[nid]

    def add_member_load(self, mid, load):
        mid = _check_id(mid, "The member number")
        self._require(mid, self.members, "Member")
        if mid in self.member_loads:
            raise ProjectError(f"Member {mid} already has a load. Select it in the table to "
                               "change it.")
        load.check()
        self.member_loads[mid] = load
        return mid

    def update_member_load(self, old, mid, load):
        self._require(old, self.member_loads, "The load on member")
        mid = _check_id(mid, "The member number")
        self._require(mid, self.members, "Member")
        if mid != old and mid in self.member_loads:
            raise ProjectError(f"Member {mid} already has a load.")
        load.check()
        self.member_loads = {(mid if k == old else k): (load if k == old else v)
                             for k, v in self.member_loads.items()}
        return mid

    def delete_member_load(self, mid):
        self._require(mid, self.member_loads, "The load on member")
        del self.member_loads[mid]

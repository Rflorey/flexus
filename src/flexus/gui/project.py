"""The project a person builds in the desktop app, and its file format.

Nothing here imports tkinter or matplotlib, so a project can be built, checked,
saved and solved from plain Python, which is how the tests drive it. Every
quantity is stored in SI base units (m, N, Pa, kg); member roll angles are in
degrees.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import numpy as np

from ..core.dofs import DOF_NAMES
from ..core.geometry import local_axes
from ..fea import Material, Section
from . import units

FILE_FORMAT = "flexus-project"
#: Format IDs of earlier versions, whose files still open: frame3d 0.2 wrote this one.
OLD_FILE_FORMATS = ("frame3d-project",)
FILE_VERSION = 1
MAX_ELEMENTS = 50
MAX_MODES = 30
MAX_BUCKLING_MODES = 20

RELEASES = ("none", "start", "end", "both")
LOAD_AXES = ("global", "local")
SHAPES = ("rectangle", "circle", "pipe", "general")

#: Parameters of each section shape, as (key, label, unit quantity, required).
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
}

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

    def build(self):
        return Material.isotropic(self.E, self.nu, self.rho)


@dataclass
class SectionDef:
    """A cross-section: a standard shape with its sizes, or typed-in properties."""

    shape: str
    params: dict = field(default_factory=dict)

    def check(self):
        if self.shape not in SHAPES:
            raise ProjectError(f"Unknown section shape {self.shape!r}.")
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

    def build(self, nu=0.3):
        p = self.params
        if self.shape == "rectangle":
            return Section.rectangle(p["b"], p["h"], nu)
        if self.shape == "circle":
            return Section.circle(p["d"], nu)
        if self.shape == "pipe":
            return Section.pipe(p["d"], p["t"], nu)
        return Section(A=p["A"], Iy=p["Iy"], Iz=p["Iz"], J=p["J"], cy=p.get("cy"), cz=p.get("cz"))

    @property
    def has_shear_areas(self):
        return self.shape != "general"

    def size_text(self):
        if self.shape == "general":
            return "typed-in properties"
        mm = {k: units.fmt(units.to_display("dim", v)) for k, v in self.params.items()}
        if self.shape == "rectangle":
            return f"{mm['b']} × {mm['h']} mm"
        if self.shape == "circle":
            return f"Ø{mm['d']} mm"
        return f"Ø{mm['d']} × {mm['t']} mm"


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

    def _check_position(self, xyz, ignore=None):
        try:
            xyz = tuple(_number(v, "Each coordinate") for v in xyz)
        except TypeError:
            raise ProjectError("A node needs X, Y and Z coordinates.") from None
        if len(xyz) != 3:
            raise ProjectError("A node needs X, Y and Z coordinates.")
        for k, p in self.nodes.items():
            if k != ignore and max(abs(a - b) for a, b in zip(p, xyz, strict=True)) < 1e-9:
                raise ProjectError(f"Node {k} is already at that position.")
        return xyz

    def members_at(self, nid):
        return [k for k, m in self.members.items() if nid in (m.start, m.end)]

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

    def _check_member(self, m, ignore=None):
        m.start = _check_id(m.start, "The start node")
        m.end = _check_id(m.end, "The end node")
        for n in (m.start, m.end):
            if n not in self.nodes:
                raise ProjectError(f"Node {n} doesn't exist.")
        if m.start == m.end:
            raise ProjectError("A member needs two different nodes.")
        for k, other in self.members.items():
            if k != ignore and {other.start, other.end} == {m.start, m.end}:
                raise ProjectError(f"Member {k} already joins nodes {m.start} and {m.end}.")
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
            raise ProjectError("Shear deformation needs a rectangle, circle or pipe section. "
                               "A general section has no shear areas.")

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
        return VERTICAL_UP if abs(d[2]) > 0.999 * np.linalg.norm(d) else None

    def member_axes(self, mid):
        """Rows are the member's local x, y, z axes in global coordinates."""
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
                               "a rectangle, circle or pipe section.")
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

    # ---- files --------------------------------------------------------------------------
    def to_dict(self):
        return {
            "format": FILE_FORMAT,
            "version": FILE_VERSION,
            "title": self.title,
            "units": "SI: m, N, Pa, kg; member roll in degrees",
            "settings": asdict(self.settings),
            "materials": [{"name": k, **asdict(v)} for k, v in self.materials.items()],
            "sections": [{"name": k, "shape": v.shape, **v.params}
                         for k, v in self.sections.items()],
            "nodes": [{"id": k, "x": x, "y": y, "z": z} for k, (x, y, z) in self.nodes.items()],
            "members": [{"id": k, **asdict(v)} for k, v in self.members.items()],
            "supports": [{"node": k, "restrain": list(v)} for k, v in self.supports.items()],
            "node_loads": [{"node": k, **asdict(v)} for k, v in self.node_loads.items()],
            "member_loads": [{"member": k, **asdict(v)} for k, v in self.member_loads.items()],
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("format") not in (FILE_FORMAT, *OLD_FILE_FORMATS):
            raise ProjectError("This file isn't a Flexus project.")
        version = data.get("version")
        if not isinstance(version, int) or version > FILE_VERSION:
            raise ProjectError("This project was saved by a newer version of Flexus. "
                               "Update Flexus to open it.")
        project = cls(title=str(data.get("title") or "Untitled"))
        try:
            known = {f.name for f in fields(Settings)}
            project.settings = Settings(**{k: v for k, v in data.get("settings", {}).items()
                                           if k in known})
            project.settings.check()
            for item in data.get("materials", []):
                item = dict(item)
                project.add_material(item.pop("name"), MaterialDef(**item))
            for item in data.get("sections", []):
                item = dict(item)
                name, shape = item.pop("name"), item.pop("shape")
                params = {k: v for k, v in item.items() if v is not None}
                project.add_section(name, SectionDef(shape, params))
            for item in data.get("nodes", []):
                project.add_node(item["id"], (item["x"], item["y"], item["z"]))
            for item in data.get("members", []):
                item = dict(item)
                project.add_member(item.pop("id"), MemberDef(**item))
            for item in data.get("supports", []):
                project.add_support(item["node"], item["restrain"])
            for item in data.get("node_loads", []):
                item = dict(item)
                project.add_node_load(item.pop("node"), NodeLoad(**item))
            for item in data.get("member_loads", []):
                item = dict(item)
                project.add_member_load(item.pop("member"), MemberLoad(**item))
        except ProjectError as exc:
            raise ProjectError(f"The project file has a problem: {exc}") from None
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ProjectError(f"The project file is damaged or incomplete ({exc}).") from None
        return project

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ProjectError("This file isn't a Flexus project.") from None
        return cls.from_dict(data)

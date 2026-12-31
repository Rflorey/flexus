"""A project turned into the beam engine's Model, with each member split into elements.

Each project member is split into several beam elements, so mode shapes, buckling loads
and drawn deflections come out accurate without the person having to think about
meshing. build_mesh runs the checks in flexus.fea.checks as it goes, and raises a
ProjectError that says what to fix. build_material and build_section make the Material
and Section the solver uses from a project's definitions, which describe them the way
the desktop app's forms take them.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace

import numpy as np

from ..core import jobs, units
from ..core.model.project import ProjectError, numbered
from ..core.sections import properties
from ..core.units import GRAVITY
from .checks import (check_parts_supported, check_pinned_joints, check_stable,
                     has_out_of_plane_loads)
from .materials.elastic import Material
from .model import Model
from .sections.elastic import Section

PLANAR_DOFS = ("uy", "rx", "rz")
RELEASE_DOFS = {
    "none": ((), ()),
    "start": (("ry1", "rz1"), ()),
    "end": ((), ("ry2", "rz2")),
    "both": (("ry1", "rz1"), ("ry2", "rz2")),
}


def build_material(definition):
    """The Material for a project's MaterialDef."""
    return Material.isotropic(definition.E, definition.nu, definition.rho)


def build_section(definition, nu=0.3):
    """The Section for a project's SectionDef. ``nu``, the material's Poisson's ratio, sets
    the shear correction of the rectangle, circle and pipe; a general section takes none.

    The other shapes take their properties from flexus.core.sections.properties, which keeps
    them once worked out, a custom outline's included: A, the principal second moments (Iu as
    Iy and Iv as Iz, the member being turned by the principal angle, Project.member_turn),
    the torsion constant, the extreme fibres and the shear areas along the principal axes. The
    member stays on its centroid line; the shear centre's offset isn't modelled."""
    p = definition.params
    if definition.shape == "rectangle":
        return Section.rectangle(p["b"], p["h"], nu)
    if definition.shape == "circle":
        return Section.circle(p["d"], nu)
    if definition.shape == "pipe":
        return Section.pipe(p["d"], p["t"], nu)
    if definition.shape == "general":
        return Section(A=p["A"], Iy=p["Iy"], Iz=p["Iz"], J=p["J"], cy=p.get("cy"),
                       cz=p.get("cz"))
    worked = properties(definition, nu)
    return Section(A=worked.A, Iy=worked.Iu, Iz=worked.Iv, J=worked.It, cy=worked.cy,
                   cz=worked.cz, Asy=worked.Avu, Asz=worked.Avv)


@dataclass
class Mesh:
    """The Flexus model built from a project, and how its parts map back."""

    model: Model
    nodes: list         # project nodes in the analysis
    chains: dict        # member id -> analysis node ids from start to end
    elements: dict      # member id -> beam ids from start to end
    lengths: dict       # member id -> length
    sections: dict      # member id -> Flexus Section
    restrained: dict    # analysis node id -> set of restrained dof names
    supports: list      # project nodes with supports
    warnings: list = field(default_factory=list)
    #: member id -> (its section's name, the section, its roll in degrees) as it was solved:
    #: copies, which no later edit of the project changes, to draw the results on the members
    #: they are of.
    solved_with: dict = field(default_factory=dict)
    #: The loads the model carries: load case id -> the factor its loads were multiplied by.
    factors: dict = field(default_factory=dict)

    @property
    def element_count(self):
        return sum(len(beams) for beams in self.elements.values())

    def describe(self, nid):
        """Where an analysis node is, in words that refer to the project."""
        if isinstance(nid, tuple):
            _, mid, k = nid
            x = self.lengths[mid] * k / len(self.elements[mid])
            where = f"{units.fmt_display('length', x)} {units.unit('length')}"
            return f"member {mid}, {where} from node {self.chains[mid][0]}"
        return f"node {nid}"


def build_mesh(project, factors=None, loaded=True, count=None, taken=None):
    """Build the analysis model, or raise ProjectError saying what to fix. It carries the loads
    of the load cases in ``factors`` ({load case id: factor}), each times its factor: of every
    load case, times 1, if that is None. Without ``loaded`` those loads are checked, but the
    model has none: with_loads gives it some. Each member is split into ``count`` elements, or
    if that is None, into as many as the project's settings say. ``taken`` is a function that
    gives the section to take each as, for a design code that doesn't count on all of it. The
    members weigh what their own do."""
    s = project.settings
    if factors is None:
        factors = dict.fromkeys(project.load_cases, 1.0)
    applied = applied_cases(project, factors)
    if not project.members:
        raise ProjectError("Add at least one member before running an analysis.")
    used = {n for m in project.members.values() for n in (m.start, m.end)}
    nodes = [n for n in project.nodes if n in used]
    warnings = []

    loose = [n for n in project.nodes if n not in used]
    for n in loose:
        if any(n in case.node_loads for case, _ in applied):
            raise ProjectError(f"Node {n} has a load, but no member is connected to it.")
    if loose:
        verb = "is" if len(loose) == 1 else "are"
        warnings.append(f"Left out {numbered('node', loose)}, which {verb} not connected to any "
                        "member.")
    if s.planar:
        for n in nodes:
            y = project.nodes[n][1]
            if abs(y) > 1e-9:
                raise ProjectError(f"Planar frame mode works in the X–Z plane, but node {n} has "
                                   f"Y = {units.fmt_display('length', y)} {units.unit('length')}. "
                                   "Set its Y to 0, or turn off Planar "
                                   "frame.")
    supports = [n for n in project.supports if n in used]
    for n in project.supports:
        if n not in used:
            warnings.append(f"Left out the support at node {n}, which has no member connected "
                            "to it.")
    if not supports:
        raise ProjectError("Add a support (Supports tab) so the structure is held in place.")
    check_parts_supported(project, supports)

    # Stability depends on how members, supports and releases connect, not on how
    # finely members are split, so check it on the smallest model.
    coarse = _build(project, nodes, supports, 1, taken)
    check_pinned_joints(project, coarse)
    jobs.check()
    check_stable(project, coarse)
    jobs.check()
    count = count or s.elements_per_member
    mesh = coarse if count == 1 else _build(project, nodes, supports, count, taken)
    mesh.warnings = warnings
    if loaded:
        add_loads(project, mesh, factors)
    if s.planar and has_out_of_plane_loads(mesh, [case for case, _ in applied]):
        warnings.append("Planar frame mode ignores load components out of the X–Z plane "
                        "(Fy, Mx and Mz).")
    return mesh


def applied_cases(project, factors):
    """The load cases that ``factors`` applies, each with its factor, in the project's order:
    [(LoadCase, factor)]. One whose factor is 0 isn't."""
    return [(case, factors[lid]) for lid, case in project.load_cases.items() if factors.get(lid)]


def add_loads(project, mesh, factors):
    """Put the loads of the load cases in ``factors``, each times its factor, on ``mesh``'s
    model, which has none yet: loads along members, the members' own weight, and loads at
    nodes."""
    model, applied = mesh.model, applied_cases(project, factors)
    for case, factor in applied:
        for mid, load in case.member_loads.items():
            jobs.check()
            w = (factor * load.wx, factor * load.wy, factor * load.wz)
            for bid in mesh.elements[mid]:
                model.add_uniform_load(bid, *w, local=load.axes == "local")
        for mid, m in project.members.items() if case.self_weight else ():
            jobs.check()
            rho = project.materials[m.material].rho
            if rho > 0:
                weight = factor * rho * mesh.sections[mid].A * GRAVITY
                for bid in mesh.elements[mid]:
                    model.add_uniform_load(bid, wz=-weight, local=False)
        for n, load in case.node_loads.items():
            model.add_load(n, fx=factor * load.fx, fy=factor * load.fy, fz=factor * load.fz,
                           mx=factor * load.mx, my=factor * load.my, mz=factor * load.mz)
    mesh.factors = {lid: f for lid, f in factors.items() if f}


def case_load(project, mesh, case):
    """The total force (Fx, Fy, Fz), in N, of the loads of one load case."""
    total = np.zeros(3)
    for load in case.node_loads.values():
        total += (load.fx, load.fy, load.fz)
    for mid, load in case.member_loads.items():
        w = np.array([load.wx, load.wy, load.wz])
        if load.axes == "local":
            w = mesh.model.beam_axes(mesh.elements[mid][0])[0].T @ w
        total += w * mesh.lengths[mid]
    if case.self_weight:
        for mid, m in project.members.items():
            rho = project.materials[m.material].rho
            total[2] -= rho * mesh.sections[mid].A * GRAVITY * mesh.lengths[mid]
    return total


def with_loads(project, mesh, factors):
    """A Mesh that shares everything with ``mesh`` but its loads, which are those of the load
    cases in ``factors``, each times its factor."""
    loaded = replace(mesh, model=replace(mesh.model, _nodal_loads={}, _beam_loads={}))
    add_loads(project, loaded, factors)
    return loaded


def _build(project, nodes, supports, count, taken):
    """The Flexus model with each member split into ``count`` elements, with no loads yet, of the
    sections that ``taken`` gives for the project's, or of those themselves."""
    s = project.settings
    model = Model()
    for n in nodes:
        model.add_node(n, project.nodes[n])
    chains, elements, lengths, sections, built = {}, {}, {}, {}, {}
    solved_with, copies = {}, {}
    for mid, m in project.members.items():
        jobs.check()
        p1 = np.asarray(project.nodes[m.start], dtype=float)
        p2 = np.asarray(project.nodes[m.end], dtype=float)
        chain = [m.start]
        for k in range(1, count):
            model.add_node(("n", mid, k), p1 + (p2 - p1) * (k / count))
            chain.append(("n", mid, k))
        chain.append(m.end)

        if (m.section, m.material) not in built:
            mat, own = project.materials[m.material], project.sections[m.section]
            its = own if taken is None else taken(own)
            whole = build_section(own, mat.nu)
            built[m.section, m.material] = (
                whole, whole if its is own else build_section(its, mat.nu), build_material(mat))
        sections[mid], section, material = built[m.section, m.material]
        turn = project.member_turn(mid)
        start_rel, end_rel = RELEASE_DOFS[m.releases]
        beams = []
        for k in range(count):
            releases = (start_rel if k == 0 else ()) + (end_rel if k == count - 1 else ())
            try:
                model.add_beam(("e", mid, k), chain[k], chain[k + 1], material, section,
                               roll=math.radians(turn), up=project.member_up(m),
                               releases=releases, shear=m.shear)
            except ValueError as exc:
                raise ProjectError(f"Member {mid}: {exc}.") from None
            beams.append(("e", mid, k))
        chains[mid], elements[mid] = chain, beams
        lengths[mid] = float(np.linalg.norm(p2 - p1))
        if m.section not in copies:
            copies[m.section] = copy.deepcopy(project.sections[m.section])
        solved_with[mid] = (m.section, copies[m.section], m.roll)

    restrained = {}
    for n in supports:
        model.fix(n, project.supports[n])
        restrained.setdefault(n, set()).update(project.supports[n])
    if s.planar:
        for n in model.nodes:
            model.fix(n, PLANAR_DOFS)
            restrained.setdefault(n, set()).update(PLANAR_DOFS)
    return Mesh(model, nodes, chains, elements, lengths, sections, restrained, supports,
                solved_with=solved_with)

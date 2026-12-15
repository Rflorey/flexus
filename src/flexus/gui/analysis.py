"""Turn a project into a Flexus model, check it, solve it, and report the results.

Each project member is split into several beam elements, so mode shapes,
buckling loads and drawn deflections come out accurate without the person
having to think about meshing. Results are reported per project node and member.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from .. import Model, __version__
from ..core import linalg
from ..core import units
from ..core.dofs import DOF_NAMES
from ..core.model.project import ProjectError, numbered
from ..fea.mesh import build_material, build_section

GRAVITY = 9.80665
STATIONS = 5  # result points per element, both ends included
PLANAR_DOFS = ("uy", "rx", "rz")
DIAGRAM_KEYS = ("x", "N", "Vy", "Vz", "T", "My", "Mz")
RELEASE_DOFS = {
    "none": ((), ()),
    "start": (("ry1", "rz1"), ()),
    "end": ((), ("ry2", "rz2")),
    "both": (("ry1", "rz1"), ("ry2", "rz2")),
}
DOF_WORDS = {
    "ux": "movement along X", "uy": "movement along Y", "uz": "movement along Z",
    "rx": "rotation about X", "ry": "rotation about Y", "rz": "rotation about Z",
}

# The stability check runs on one element per member, with the stiffness matrix
# scaled to a unit diagonal. There a mechanism shows up as an eigenvalue (or LU
# pivot) at round-off level, near 1e-15, while real structures stay above 1e-9
# even for chains of hundreds of members.
MIN_EIGENVALUE = 1e-11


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

    @property
    def element_count(self):
        return sum(len(beams) for beams in self.elements.values())

    def describe(self, nid):
        """Where an analysis node is, in words that refer to the project."""
        if isinstance(nid, tuple):
            _, mid, k = nid
            x = self.lengths[mid] * k / len(self.elements[mid])
            return f"member {mid}, {units.fmt(x)} m from node {self.chains[mid][0]}"
        return f"node {nid}"


@dataclass
class StaticResults:
    displacements: dict   # analysis node id -> (ux, uy, uz, rx, ry, rz)
    reactions: dict       # supported project node -> (Fx, Fy, Fz, Mx, My, Mz)
    diagrams: dict        # member id -> arrays along the member, keyed like DIAGRAM_KEYS
    peak_stress: dict     # member id -> peak |stress| in each element, or None
    applied: np.ndarray   # total applied force (Fx, Fy, Fz)
    reaction_total: np.ndarray

    def peak_movement(self):
        nid = max(self.displacements, key=lambda n: np.linalg.norm(self.displacements[n][:3]))
        return nid, float(np.linalg.norm(self.displacements[nid][:3]))

    def peak_stress_member(self):
        """(member id, stress) for the highest extreme-fiber stress, or None."""
        best = None
        for mid, d in self.diagrams.items():
            if "sigma_max" in d:
                value = float(max(np.abs(d["sigma_max"]).max(), np.abs(d["sigma_min"]).max()))
                if best is None or value > best[1]:
                    best = (mid, value)
        return best


@dataclass
class ModalResults:
    frequencies: np.ndarray
    shapes: list          # one dict per mode: analysis node id -> 6 values


@dataclass
class BucklingResults:
    factors: np.ndarray
    shapes: list


@dataclass
class Results:
    mesh: Mesh
    static: StaticResults | None = None
    modal: ModalResults | None = None
    buckling: BucklingResults | None = None
    notes: list = field(default_factory=list)


@dataclass
class Table:
    """A results table: column headings, and rows of a label then numbers in display units."""

    title: str
    columns: list
    rows: list
    note: str = ""


# ---- building and checking ------------------------------------------------------------

def build_mesh(project):
    """Build the analysis model, or raise ProjectError saying what to fix."""
    s = project.settings
    if not project.members:
        raise ProjectError("Add at least one member before running an analysis.")
    used = {n for m in project.members.values() for n in (m.start, m.end)}
    nodes = [n for n in project.nodes if n in used]
    warnings = []

    loose = [n for n in project.nodes if n not in used]
    for n in loose:
        if n in project.node_loads:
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
                                   f"Y = {units.fmt(y)} m. Set its Y to 0, or turn off Planar "
                                   "frame.")
    supports = [n for n in project.supports if n in used]
    for n in project.supports:
        if n not in used:
            warnings.append(f"Left out the support at node {n}, which has no member connected "
                            "to it.")
    if not supports:
        raise ProjectError("Add a support (Supports tab) so the structure is held in place.")
    _check_parts_supported(project, supports)

    # Stability depends on how members, supports and releases connect, not on how
    # finely members are split, so check it on the smallest model.
    coarse = _build(project, nodes, supports, 1)
    _check_pinned_joints(project, coarse)
    _check_stable(project, coarse)
    count = s.elements_per_member
    mesh = coarse if count == 1 else _build(project, nodes, supports, count)
    mesh.warnings = warnings
    if s.planar and _has_out_of_plane_loads(project, mesh):
        warnings.append("Planar frame mode ignores load components out of the X–Z plane "
                        "(Fy, Mx and Mz).")
    return mesh


def _build(project, nodes, supports, count):
    """The Flexus model with each member split into ``count`` elements."""
    s = project.settings
    model = Model()
    for n in nodes:
        model.add_node(n, project.nodes[n])
    chains, elements, lengths, sections, built = {}, {}, {}, {}, {}
    for mid, m in project.members.items():
        p1 = np.asarray(project.nodes[m.start], dtype=float)
        p2 = np.asarray(project.nodes[m.end], dtype=float)
        chain = [m.start]
        for k in range(1, count):
            model.add_node(("n", mid, k), p1 + (p2 - p1) * (k / count))
            chain.append(("n", mid, k))
        chain.append(m.end)

        if (m.section, m.material) not in built:
            mat = project.materials[m.material]
            built[m.section, m.material] = (build_section(project.sections[m.section], mat.nu),
                                            build_material(mat))
        section, material = built[m.section, m.material]
        start_rel, end_rel = RELEASE_DOFS[m.releases]
        beams = []
        for k in range(count):
            releases = (start_rel if k == 0 else ()) + (end_rel if k == count - 1 else ())
            try:
                model.add_beam(("e", mid, k), chain[k], chain[k + 1], material, section,
                               roll=math.radians(m.roll), up=project.member_up(m),
                               releases=releases, shear=m.shear)
            except ValueError as exc:
                raise ProjectError(f"Member {mid}: {exc}.") from None
            beams.append(("e", mid, k))

        load = project.member_loads.get(mid)
        if load is not None:
            for bid in beams:
                model.add_uniform_load(bid, load.wx, load.wy, load.wz, local=load.axes == "local")
        if s.self_weight and material.rho > 0:
            for bid in beams:
                model.add_uniform_load(bid, wz=-material.rho * section.A * GRAVITY, local=False)
        chains[mid], elements[mid], sections[mid] = chain, beams, section
        lengths[mid] = float(np.linalg.norm(p2 - p1))

    restrained = {}
    for n in supports:
        model.fix(n, project.supports[n])
        restrained.setdefault(n, set()).update(project.supports[n])
    if s.planar:
        for n in model.nodes:
            model.fix(n, PLANAR_DOFS)
            restrained.setdefault(n, set()).update(PLANAR_DOFS)
    for n, load in project.node_loads.items():
        model.add_load(n, fx=load.fx, fy=load.fy, fz=load.fz, mx=load.mx, my=load.my, mz=load.mz)
    return Mesh(model, nodes, chains, elements, lengths, sections, restrained, supports)


def _check_parts_supported(project, supports):
    parent = {n: n for n in project.nodes}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for m in project.members.values():
        parent[root(m.start)] = root(m.end)
    held = {root(n) for n in supports}
    loose = [mid for mid, m in project.members.items() if root(m.start) not in held]
    if loose:
        one = len(loose) == 1
        raise ProjectError(f"{numbered('Member', loose)} {'is' if one else 'are'} not connected "
                           f"to any support. Join {'it' if one else 'them'} to the rest of the "
                           "frame, or add a support.")


def _has_out_of_plane_loads(project, mesh):
    for load in project.node_loads.values():
        if load.fy or load.mx or load.mz:
            return True
    for mid, load in project.member_loads.items():
        w = np.array([load.wx, load.wy, load.wz])
        if load.axes == "local":
            w = mesh.model.beam_axes(mesh.elements[mid][0])[0].T @ w
        if abs(w[1]) > 1e-9 * np.abs(w).max():
            return True
    return False


def _check_pinned_joints(project, mesh):
    """Every member pinned at a node leaves the node free to spin unless something holds it."""
    for n in mesh.nodes:
        axes = []
        for mid in project.members_at(n):
            m = project.members[mid]
            if not ((m.start == n and m.releases in ("start", "both"))
                    or (m.end == n and m.releases in ("end", "both"))):
                break
            d = np.subtract(project.nodes[m.end], project.nodes[m.start])
            axes.append(d / np.linalg.norm(d))
        else:
            held = mesh.restrained.get(n, set())
            axes += [np.eye(3)[i] for i, r in enumerate(("rx", "ry", "rz")) if r in held]
            if np.linalg.matrix_rank(np.array(axes), tol=1e-6) < 3:
                raise ProjectError(f"Every member is pinned at node {n}, so nothing stops that "
                                   "node from rotating. Remove the end release from one member "
                                   "there, or hold the node's rotation with a support.")


def _check_stable(project, mesh):
    """Raise ProjectError if the supported structure can move without resistance."""
    K, _, ids = mesh.model.assemble()
    names = [(n, d) for n in ids for d in DOF_NAMES]
    free = np.array([d not in mesh.restrained.get(n, ()) for n, d in names])
    if not free.any():
        return
    names = [nd for nd, keep in zip(names, free, strict=True) if keep]
    Kff = K[free][:, free].tocsc()
    diag = Kff.diagonal()
    weak = np.flatnonzero(diag <= 1e-12 * diag.max())
    if weak.size:
        raise _unstable(project, mesh, names[weak[0]])
    scale = 1.0 / np.sqrt(diag)
    motion = _free_motion(sp.diags(scale) @ Kff @ sp.diags(scale))
    if motion is not None:
        # Name the largest part of the motion, preferring a movement to a rotation:
        # "node 2 moves along X" is easier to picture than the matching rotation.
        u = motion * scale
        size = max(_extent(mesh.model.nodes.values()), 1e-9)
        weight = [abs(v) / (0.1 * size) if d.startswith("u") else abs(v)
                  for v, (_, d) in zip(u, names, strict=True)]
        raise _unstable(project, mesh, names[int(np.argmax(weight))])


def _free_motion(scaled):
    """A motion that a unit-diagonal stiffness matrix can't resist, or None if there is none."""
    n = scaled.shape[0]
    if n <= linalg.DENSE_LIMIT:
        values, vectors = sla.eigh(scaled.toarray(), subset_by_index=[0, 0])
        return vectors[:, 0] if values[0] < MIN_EIGENVALUE else None
    options = {"permc_spec": "MMD_AT_PLUS_A", "diag_pivot_thresh": 0.0,
               "options": {"SymmetricMode": True}}
    try:
        lu = spla.splu(scaled.tocsc(), **options)
        if np.abs(lu.U.diagonal()).min() >= MIN_EIGENVALUE:
            return None
    except RuntimeError:
        lu = spla.splu((scaled + 1e-10 * sp.identity(n)).tocsc(), **options)
    # The response to a random load is dominated by the free motion.
    return lu.solve(np.random.default_rng(0).standard_normal(n))


def _unstable(project, mesh, where):
    text = "The structure is unstable: part of it can move without any resistance (a mechanism)."
    if where is not None:
        nid, dof = where
        text += f" The free movement includes {DOF_WORDS[dof]} at {mesh.describe(nid)}."
    text += " Check the supports and the member end releases."
    if not project.settings.planar and all(abs(project.nodes[n][1]) < 1e-9 for n in mesh.nodes):
        text += (" This frame lies in the X–Z plane, so turning on Planar frame would hold its "
                 "out-of-plane movement for you.")
    return ProjectError(text)


def _extent(points):
    pts = np.array(list(points), dtype=float).reshape(-1, 3)
    return float((pts.max(axis=0) - pts.min(axis=0)).max()) if len(pts) else 0.0


# ---- solving --------------------------------------------------------------------------

def analyze(project, static=True, modal=True, buckling=True, strict=False):
    """Check and solve a project.

    Without ``strict``, a modal or buckling analysis that doesn't apply to this
    model (no density, no compression, end releases) is skipped with a note
    instead of stopping everything.
    """
    mesh = build_mesh(project)
    results = Results(mesh=mesh, notes=list(mesh.warnings))
    if static:
        results.static = solve_static(project, mesh)
    solvers = ((modal, "modal", lambda: solve_modal(project, mesh), "Natural frequencies"),
               (buckling, "buckling", lambda: solve_buckling(project, mesh, results.static),
                "Buckling"))
    for wanted, name, solver, title in solvers:
        if not wanted:
            continue
        try:
            setattr(results, name, solver())
        except ProjectError as exc:
            if strict:
                raise
            text = str(exc)
            results.notes.append(f"{title} skipped: {text[:1].lower()}{text[1:]}")
    return results


def solve_static(project, mesh):
    try:
        res = mesh.model.solve_static()
    except ValueError as exc:
        raise ProjectError(f"The static analysis failed: {exc}.") from None
    displacements = {n: np.array(res.displacements[n]) for n in res.node_ids}
    reactions = {n: np.array(res.reactions[n]) for n in mesh.supports}
    reaction_total = np.sum([res.reactions[n][:3] for n in res.node_ids], axis=0)

    diagrams, peak_stress = {}, {}
    for mid, beams in mesh.elements.items():
        piece = mesh.lengths[mid] / len(beams)
        section = mesh.sections[mid]
        with_stress = section.cy is not None and section.cz is not None
        keys = DIAGRAM_KEYS + (("sigma_max", "sigma_min") if with_stress else ())
        parts = {key: [] for key in keys}
        peaks = []
        for k, bid in enumerate(beams):
            values = res.internal_forces(bid, STATIONS)
            if with_stress:
                values.update(res.stresses(bid, STATIONS))
                peaks.append(max(np.abs(values["sigma_max"]).max(),
                                 np.abs(values["sigma_min"]).max()))
            keep = slice(1, None) if k else slice(None)
            for key in keys:
                part = values[key][keep]
                parts[key].append(part + k * piece if key == "x" else part)
        diagrams[mid] = {key: np.concatenate(v) for key, v in parts.items()}
        peak_stress[mid] = np.array(peaks) if with_stress else None
    return StaticResults(displacements, reactions, diagrams, peak_stress,
                         applied_load(project, mesh), reaction_total)


def applied_load(project, mesh):
    """Total applied force (Fx, Fy, Fz) in N, from point, member and self-weight loads."""
    total = np.zeros(3)
    for load in project.node_loads.values():
        total += (load.fx, load.fy, load.fz)
    for mid, load in project.member_loads.items():
        w = np.array([load.wx, load.wy, load.wz])
        if load.axes == "local":
            w = mesh.model.beam_axes(mesh.elements[mid][0])[0].T @ w
        total += w * mesh.lengths[mid]
    if project.settings.self_weight:
        for mid, m in project.members.items():
            rho = project.materials[m.material].rho
            total[2] -= rho * mesh.sections[mid].A * GRAVITY * mesh.lengths[mid]
    return total


def _free_dof_count(mesh):
    return sum(6 - len(mesh.restrained.get(n, ())) for n in mesh.model.nodes)


def _shapes(res):
    ids = res.node_ids
    return [{n: res.shapes[6 * i:6 * i + 6, k].copy() for i, n in enumerate(ids)}
            for k in range(res.shapes.shape[1])]


def solve_modal(project, mesh):
    used = {m.material for m in project.members.values()}
    massless = [name for name in project.materials
                if name in used and project.materials[name].rho <= 0]
    if massless:
        raise ProjectError(f"Natural frequencies need a density for every material, and "
                           f"{massless[0]!r} has none. Set it on the Materials tab.")
    count = min(project.settings.modes, _free_dof_count(mesh))
    try:
        res = mesh.model.solve_modal(count)
    except (ValueError, np.linalg.LinAlgError) as exc:
        raise ProjectError(f"The modal analysis failed: {exc}.") from None
    return ModalResults(np.array(res.frequencies), _shapes(res))


def solve_buckling(project, mesh, static=None):
    released = [mid for mid, m in project.members.items() if m.releases != "none"]
    if released:
        one = len(released) == 1
        raise ProjectError(f"Buckling analysis doesn't handle member end releases yet, and "
                           f"{numbered('member', released)} {'has' if one else 'have'} "
                           f"{'one' if one else 'them'}.")
    static = static or solve_static(project, mesh)
    no_compression = ProjectError("No member is in compression under these loads, so nothing "
                                  "can buckle.")
    largest = max(max(np.abs(d[k]).max() for k in DIAGRAM_KEYS[1:])
                  for d in static.diagrams.values())
    squeeze = max(-d["N"].min() for d in static.diagrams.values())
    if squeeze <= 1e-9 * largest:
        raise no_compression
    count = min(project.settings.buckling_modes, _free_dof_count(mesh))
    try:
        res = mesh.model.solve_buckling(count)
    except ValueError as exc:
        if "compression" in str(exc):
            raise no_compression from None
        raise ProjectError(f"The buckling analysis failed: {exc}.") from None
    except (np.linalg.LinAlgError, RuntimeError) as exc:
        raise ProjectError(f"The buckling analysis failed: {exc}.") from None
    return BucklingResults(np.array(res.load_factors), _shapes(res))


# ---- reporting ------------------------------------------------------------------------

def _converter(quantity):
    def convert(value):
        return float(units.to_display(quantity, value))
    return convert


def _tidy(rows, groups, rel=1e-8):
    """Zero out round-off: values tiny next to the largest value in their group of columns."""
    for group in groups:
        values = [abs(row[i]) for row in rows for i in group if row[i] is not None]
        ref = max(values, default=0.0)
        for row in rows:
            for i in group:
                if row[i] is not None and abs(row[i]) < rel * ref:
                    row[i] = 0.0
    return rows


def tables(results, project):
    """The result tables shown in the app and written to CSV."""
    out = []
    mesh, st = results.mesh, results.static
    disp, force, moment, stress = (_converter(q) for q in ("disp", "force", "moment", "stress"))
    if st is not None:
        rows = [[n, *(disp(v) for v in st.displacements[n][:3]), *st.displacements[n][3:]]
                for n in mesh.nodes]
        out.append(Table("Displacements",
                         ["Node", "ux (mm)", "uy (mm)", "uz (mm)", "rx (rad)", "ry (rad)",
                          "rz (rad)"],
                         _tidy(rows, [[1, 2, 3], [4, 5, 6]]),
                         "How far each node moves and turns, in global axes."))

        rows = [[n, *(force(v) for v in st.reactions[n][:3]),
                 *(moment(v) for v in st.reactions[n][3:])] for n in mesh.supports]
        _tidy(rows, [[1, 2, 3], [4, 5, 6]])
        rows.append(["Total", *(sum(row[i] for row in rows) for i in (1, 2, 3)), None, None, None])
        out.append(Table("Reactions",
                         ["Node", "Fx (kN)", "Fy (kN)", "Fz (kN)", "Mx (kN·m)", "My (kN·m)",
                          "Mz (kN·m)"],
                         _tidy(rows, [[1, 2, 3]]),
                         "Forces and moments the supports apply to the frame, in global axes."))

        rows = []
        for mid, d in st.diagrams.items():
            row = [mid, mesh.lengths[mid], force(d["N"].max()), force(d["N"].min()),
                   force(np.abs(d["Vy"]).max()), force(np.abs(d["Vz"]).max()),
                   moment(np.abs(d["T"]).max()), moment(np.abs(d["My"]).max()),
                   moment(np.abs(d["Mz"]).max())]
            if "sigma_max" in d:
                row += [stress(d["sigma_max"].max()), stress(d["sigma_min"].min())]
            else:
                row += [None, None]
            rows.append(row)
        out.append(Table("Member forces",
                         ["Member", "Length (m)", "N max (kN)", "N min (kN)", "|Vy| max (kN)",
                          "|Vz| max (kN)", "|T| max (kN·m)", "|My| max (kN·m)",
                          "|Mz| max (kN·m)", "σ max (MPa)", "σ min (MPa)"],
                         _tidy(rows, [[2, 3, 4, 5], [6, 7, 8], [9, 10]]),
                         "Extreme values along each member, in its own axes. N > 0 is tension. "
                         "σ is the normal stress at the outer fibres."))
    if results.modal is not None:
        rows = [[k, f, 1.0 / f if f > 0 else None, 2 * math.pi * f]
                for k, f in enumerate(results.modal.frequencies, 1)]
        out.append(Table("Natural frequencies",
                         ["Mode", "Frequency (Hz)", "Period (s)", "ω (rad/s)"], rows,
                         "Mass comes from the material densities."))
    if results.buckling is not None:
        rows = [[k, f] for k, f in enumerate(results.buckling.factors, 1)]
        out.append(Table("Buckling", ["Mode", "Load factor"], rows,
                         "Buckling starts when every applied load is multiplied by the load "
                         "factor."))
    return out


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _xyz(v):
    v = units.to_display("force", np.asarray(v, dtype=float))
    ref = np.abs(v).max()
    v = np.where(np.abs(v) < 1e-9 * ref, 0.0, v)
    return f"Fx {units.fmt(v[0])}, Fy {units.fmt(v[1])}, Fz {units.fmt(v[2])} kN"


def summary(results, project):
    """Plain-language summary lines for the Results tab and the CSV export."""
    mesh, s = results.mesh, project.settings
    kind = "a planar frame in the X–Z plane" if s.planar else "a 3D frame"
    lines = [f"{project.title}: {_count(len(mesh.nodes), 'node')} and "
             f"{_count(len(project.members), 'member')}, analysed as {kind} with "
             f"{_count(mesh.element_count, 'beam element')} "
             f"({s.elements_per_member} per member)."]
    if s.self_weight:
        lines.append("Self-weight is included as a downward (−Z) load.")
    st = results.static
    if st is not None:
        where, move = st.peak_movement()
        lines += ["", "STATIC ANALYSIS",
                  f"Largest movement: {units.fmt_display('disp', move)} mm, at "
                  f"{mesh.describe(where)}."]
        peak = st.peak_stress_member()
        if peak:
            lines.append(f"Highest normal stress: {units.fmt_display('stress', peak[1])} MPa, in "
                         f"member {peak[0]}.")
        lines.append(f"Total applied load: {_xyz(st.applied)}.")
        lines.append(f"Total support reaction: {_xyz(st.reaction_total)}.")
        error = np.abs(st.applied + st.reaction_total).max()
        if error <= 1e-6 * max(np.abs(st.applied).max(), 1.0):
            lines.append("The reactions balance the applied loads.")
        else:
            lines.append(f"Warning: the reactions are out of balance by "
                         f"{units.fmt_display('force', error)} kN.")
    if results.modal is not None:
        lines += ["", "NATURAL FREQUENCIES"]
        lines += [f"Mode {k}: {units.fmt(f)} Hz"
                  for k, f in enumerate(results.modal.frequencies, 1)]
    if results.buckling is not None:
        factors = results.buckling.factors
        loads = "every load, self-weight included," if s.self_weight else "every load"
        lines += ["", "BUCKLING",
                  f"Lowest load factor: {units.fmt(factors[0])}. Buckling starts when {loads} is "
                  "multiplied by this factor."]
        if factors[0] < 1:
            lines.append("Warning: this is below 1, so the structure would buckle under the loads "
                         "as applied.")
        lines += [f"Mode {k}: load factor {units.fmt(f)}" for k, f in enumerate(factors, 1)]
    if results.notes:
        lines += ["", "NOTES"] + [f"• {note}" for note in results.notes]
    return lines


def write_csv(results, project, path):
    """Write the summary and every result table to one CSV file that opens in Excel."""
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        out = csv.writer(fh)
        out.writerow([f"Flexus {__version__} results", project.title])
        for line in summary(results, project):
            out.writerow([line] if line else [])
        for table in tables(results, project):
            out.writerow([])
            out.writerow([table.title])
            out.writerow(table.columns)
            for row in table.rows:
                out.writerow([row[0], *("" if v is None else f"{v:.6g}" for v in row[1:])])

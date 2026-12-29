"""Solve a project and report the results, per project node and member.

flexus.fea.mesh turns the project into a model, split into elements and checked first,
so mode shapes, buckling loads and drawn deflections come out accurate without the
person having to think about meshing.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field

import numpy as np

from .. import __version__
from ..core import jobs, units
from ..core.model.project import ProjectError, numbered
from ..core.units import GRAVITY
from ..fea.mesh import Mesh, applied_cases, build_mesh
from ..io.files import write_atomically

STATIONS = 5  # result points per element, both ends included
DIAGRAM_KEYS = ("x", "N", "Vy", "Vz", "T", "My", "Mz")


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


# ---- solving --------------------------------------------------------------------------

def check(project):
    """Run the checks a project must pass before it is solved, without solving it. Returns
    the analysis model they ran on, whose warnings are notes on the project, or raises
    ProjectError saying what to fix."""
    return build_mesh(project)


def analyze(project, static=True, modal=True, buckling=True, strict=False):
    """Check and solve a project.

    Without ``strict``, a modal or buckling analysis that doesn't apply to this
    model (no density, no compression, end releases) is skipped with a note
    instead of stopping everything.
    """
    jobs.update(None, "Checking the model")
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
        jobs.update(None, f"{title}: solving")
        try:
            setattr(results, name, solver())
        except ProjectError as exc:
            if strict:
                raise
            text = str(exc)
            results.notes.append(f"{title} skipped: {text[:1].lower()}{text[1:]}")
    return results


def solve_static(project, mesh):
    jobs.update(None, "Static analysis: solving")
    try:
        res = mesh.model.solve_static()
    except ValueError as exc:
        raise ProjectError(f"The static analysis failed: {exc}.") from None
    displacements = {n: np.array(res.displacements[n]) for n in res.node_ids}
    reactions = {n: np.array(res.reactions[n]) for n in mesh.supports}
    reaction_total = np.sum([res.reactions[n][:3] for n in res.node_ids], axis=0)

    jobs.update(None, "Static analysis: member forces and stresses")
    diagrams, peak_stress = {}, {}
    for mid, beams in mesh.elements.items():
        piece = mesh.lengths[mid] / len(beams)
        section = mesh.sections[mid]
        with_stress = section.cy is not None and section.cz is not None
        keys = DIAGRAM_KEYS + (("sigma_max", "sigma_min") if with_stress else ())
        parts = {key: [] for key in keys}
        peaks = []
        for k, bid in enumerate(beams):
            jobs.check()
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
    """Total applied force (Fx, Fy, Fz) in N, from the loads that ``mesh`` carries: point,
    member and self-weight loads of each load case, times its factor."""
    total = np.zeros(3)
    for case, factor in applied_cases(project, mesh.factors):
        total += factor * case_load(project, mesh, case)
    return total


def case_load(project, mesh, case):
    """Total force (Fx, Fy, Fz) in N of the loads of one load case."""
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


def _principal_note(project, members):
    """What the member forces' note adds where some of ``members`` have sections whose
    principal axes are at an angle to their own y and z, as an angle's are: their y and z are
    those principal axes, u and v, which the analysis turns the member to."""
    turned = [mid for mid in members if mid in project.members
              and project.sections[project.members[mid].section].principal_angle]
    if not turned:
        return ""
    return (f" For {numbered('member', turned) if len(turned) <= 5 else f'{len(turned)} members'}"
            ", whose sections' principal axes are at an angle (as an angle's are), y and z are "
            "those axes, u and v: Vy is Vu, My is Mu, Vz is Vv and Mz is Mv.")


def tables(results, project):
    """The result tables shown in the app and written to CSV."""
    out = []
    mesh, st = results.mesh, results.static
    disp, force, moment, stress, turn, length = (
        _converter(q) for q in ("disp", "force", "moment", "stress", "rotation", "length"))
    mm, kn, knm = units.unit("disp"), units.unit("force"), units.unit("moment")
    mpa, rad, metre = units.unit("stress"), units.unit("rotation"), units.unit("length")
    if st is not None:
        rows = [[n, *(disp(v) for v in st.displacements[n][:3]),
                 *(turn(v) for v in st.displacements[n][3:])] for n in mesh.nodes]
        out.append(Table("Displacements",
                         ["Node", f"ux ({mm})", f"uy ({mm})", f"uz ({mm})", f"rx ({rad})",
                          f"ry ({rad})", f"rz ({rad})"],
                         _tidy(rows, [[1, 2, 3], [4, 5, 6]]),
                         "How far each node moves and turns, in global axes."))

        rows = [[n, *(force(v) for v in st.reactions[n][:3]),
                 *(moment(v) for v in st.reactions[n][3:])] for n in mesh.supports]
        _tidy(rows, [[1, 2, 3], [4, 5, 6]])
        rows.append(["Total", *(sum(row[i] for row in rows) for i in (1, 2, 3)), None, None, None])
        out.append(Table("Reactions",
                         ["Node", f"Fx ({kn})", f"Fy ({kn})", f"Fz ({kn})", f"Mx ({knm})",
                          f"My ({knm})", f"Mz ({knm})"],
                         _tidy(rows, [[1, 2, 3]]),
                         "Forces and moments the supports apply to the frame, in global axes."))

        rows = []
        for mid, d in st.diagrams.items():
            row = [mid, length(mesh.lengths[mid]), force(d["N"].max()), force(d["N"].min()),
                   force(np.abs(d["Vy"]).max()), force(np.abs(d["Vz"]).max()),
                   moment(np.abs(d["T"]).max()), moment(np.abs(d["My"]).max()),
                   moment(np.abs(d["Mz"]).max())]
            if "sigma_max" in d:
                row += [stress(d["sigma_max"].max()), stress(d["sigma_min"].min())]
            else:
                row += [None, None]
            rows.append(row)
        out.append(Table("Member forces",
                         ["Member", f"Length ({metre})", f"N max ({kn})", f"N min ({kn})",
                          f"|Vy| max ({kn})", f"|Vz| max ({kn})", f"|T| max ({knm})",
                          f"|My| max ({knm})", f"|Mz| max ({knm})", f"σ max ({mpa})",
                          f"σ min ({mpa})"],
                         _tidy(rows, [[2, 3, 4, 5], [6, 7, 8], [9, 10]]),
                         "Extreme values along each member, in its own axes. N > 0 is tension. "
                         "σ is the normal stress at the outer fibres." + _principal_note(
                             project, st.diagrams)))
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
    return f"Fx {units.fmt(v[0])}, Fy {units.fmt(v[1])}, Fz {units.fmt(v[2])} {units.unit('force')}"


def summary(results, project):
    """Plain-language summary lines for the Results tab and the CSV export."""
    mesh, s = results.mesh, project.settings
    kind = "a planar frame in the X–Z plane" if s.planar else "a 3D frame"
    lines = [f"{project.title}: {_count(len(mesh.nodes), 'node')} and "
             f"{_count(len(project.members), 'member')}, analysed as {kind} with "
             f"{_count(mesh.element_count, 'beam element')} "
             f"({s.elements_per_member} per member)."]
    weight = any(case.self_weight for case, _ in applied_cases(project, mesh.factors))
    if weight:
        lines.append("Self-weight is included as a downward (−Z) load.")
    st = results.static
    if st is not None:
        where, move = st.peak_movement()
        lines += ["", "STATIC ANALYSIS",
                  f"Largest movement: {units.fmt_display('disp', move)} {units.unit('disp')}, at "
                  f"{mesh.describe(where)}."]
        peak = st.peak_stress_member()
        if peak:
            lines.append(f"Highest normal stress: {units.fmt_display('stress', peak[1])} "
                         f"{units.unit('stress')}, in "
                         f"member {peak[0]}.")
        lines.append(f"Total applied load: {_xyz(st.applied)}.")
        lines.append(f"Total support reaction: {_xyz(st.reaction_total)}.")
        error = np.abs(st.applied + st.reaction_total).max()
        if error <= 1e-6 * max(np.abs(st.applied).max(), 1.0):
            lines.append("The reactions balance the applied loads.")
        else:
            lines.append(f"Warning: the reactions are out of balance by "
                         f"{units.fmt_display('force', error)} {units.unit('force')}.")
    if results.modal is not None:
        lines += ["", "NATURAL FREQUENCIES"]
        lines += [f"Mode {k}: {units.fmt(f)} Hz"
                  for k, f in enumerate(results.modal.frequencies, 1)]
    if results.buckling is not None:
        factors = results.buckling.factors
        loads = "every load, self-weight included," if weight else "every load"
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


def number_text(value):
    """A number as the CSV files write it: 6 significant figures, nothing for no value."""
    return "" if value is None else f"{value:.6g}"


def write_table_csv(path, headings, rows):
    """Write one table, its ``headings`` and its ``rows`` (lists of the texts of their cells),
    to a CSV file that opens in Excel: as write_csv writes, in one step."""
    text = io.StringIO(newline="")
    out = csv.writer(text)
    out.writerow(headings)
    out.writerows(rows)
    write_atomically(path, text.getvalue().encode("utf-8-sig"))


def table_texts(table):
    """The rows of a results ``table`` as the texts of their cells, numbers as write_csv
    writes them."""
    return [[str(row[0]), *(number_text(v) for v in row[1:])] for row in table.rows]


def write_csv(results, project, path):
    """Write the summary and every result table to one CSV file that opens in Excel, in one
    step: if that fails, a file already there is left as it was."""
    text = io.StringIO(newline="")
    out = csv.writer(text)
    out.writerow([f"Flexus {__version__} results", project.title])
    for line in summary(results, project):
        out.writerow([line] if line else [])
    for table in tables(results, project):
        out.writerow([])
        out.writerow([table.title])
        out.writerow(table.columns)
        for row in table.rows:
            out.writerow([row[0], *(number_text(v) for v in row[1:])])
    write_atomically(path, text.getvalue().encode("utf-8-sig"))

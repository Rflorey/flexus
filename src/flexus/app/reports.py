"""Solve a project and report the results, per project node and member.

flexus.fea.mesh turns the project into a model, split into elements and checked first,
so mode shapes, buckling loads and drawn deflections come out accurate without the
person having to think about meshing.
"""

from __future__ import annotations

import csv
import io
import math

import numpy as np

from .. import __version__
from ..core import jobs, units
from ..core.combinations import sum_text
from ..core.model.project import ProjectError, StudyLoads, listed, numbered
from ..fea.mesh import applied_cases, build_mesh, case_load
from ..io.files import write_atomically
from . import envelopes
from .loads import OUTDATED, outdated
from .results import (DIAGRAM_KEYS, STATIONS, BucklingResults, ModalResults, Results,
                      StaticResults, Table, shapes_of)

__all__ = ["DIAGRAM_KEYS", "STATIONS", "BucklingResults", "ModalResults", "Results",
           "StaticResults", "Table", "analyze", "applied_load", "cell_text", "check",
           "number_text",
           "solve_buckling", "solve_modal", "solve_static", "summary", "table_texts", "tables",
           "write_csv", "write_table_csv"]

# ---- solving --------------------------------------------------------------------------

def check(project):
    """Run the checks a project must pass before it is solved, without solving it. Returns
    the analysis model they ran on, whose warnings are notes on the project, or raises
    ProjectError saying what to fix."""
    return build_mesh(project)


def analyze(project, static=True, modal=True, buckling=True, strict=False, loads=None):
    """Check and solve a project, with the ``loads`` that a study applies (a StudyLoads): all
    its load cases together, if that is None. For an envelope the static and the buckling results
    are Results.envelope and .buckling_envelope.

    Without ``strict``, a modal or buckling analysis that doesn't apply to this
    model (no density, no compression, end releases) is skipped with a note
    instead of stopping everything. Generated combinations that no longer go with the load
    cases (loads.outdated) are solved, with a note that says so.
    """
    loads = loads or StudyLoads()
    sets = project.load_sets(loads)
    several = loads.what == "envelope"
    jobs.update(None, "Checking the model")
    if several:
        mesh = build_mesh(project, dict.fromkeys(envelopes.cases_of(project, sets), 1.0),
                          loaded=False)
    else:
        mesh = build_mesh(project, sets[0].factors)
    results = Results(mesh=mesh, notes=list(mesh.warnings), loads=sets)
    combined = [project.combinations[s.combination] for s in sets if s.combination is not None]
    if any(c.generated for c in combined) and outdated(project):
        results.notes.append(OUTDATED)
    if several and (static or buckling):
        solved = envelopes.solve(project, mesh, sets)
    if static:
        if several:
            results.envelope = envelopes.static(mesh, solved)
        else:
            results.static = solve_static(project, mesh)
    if several:
        buckle = ("buckling_envelope", lambda: envelopes.buckling(
            mesh, sets, solved, _buckling_modes(project, mesh)))
    else:
        buckle = ("buckling", lambda: solve_buckling(project, mesh, results.static))
    solvers = ((modal, "modal", lambda: solve_modal(project, mesh), "Natural frequencies"),
               (buckling, *buckle, "Buckling"))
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
    if note := envelopes.failed_note(results):
        results.notes.append(note)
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


def _free_dof_count(mesh):
    return sum(6 - len(mesh.restrained.get(n, ())) for n in mesh.model.nodes)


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
    return ModalResults(np.array(res.frequencies), shapes_of(res))


def _buckling_modes(project, mesh):
    """How many buckling modes to solve for, or ProjectError if the project's members have end
    releases, which the buckling analysis doesn't handle."""
    released = [mid for mid, m in project.members.items() if m.releases != "none"]
    if released:
        one = len(released) == 1
        raise ProjectError(f"Buckling analysis doesn't handle member end releases yet, and "
                           f"{numbered('member', released)} {'has' if one else 'have'} "
                           f"{'one' if one else 'them'}.")
    return min(project.settings.buckling_modes, _free_dof_count(mesh))


def solve_buckling(project, mesh, static=None):
    count = _buckling_modes(project, mesh)
    static = static or solve_static(project, mesh)
    no_compression = ProjectError(envelopes.NO_COMPRESSION)
    largest = max(max(np.abs(d[k]).max() for k in DIAGRAM_KEYS[1:])
                  for d in static.diagrams.values())
    squeeze = max(-d["N"].min() for d in static.diagrams.values())
    if squeeze <= 1e-9 * largest:
        raise no_compression
    try:
        res = mesh.model.solve_buckling(count)
    except ValueError as exc:
        if "compression" in str(exc):
            raise no_compression from None
        raise ProjectError(f"The buckling analysis failed: {exc}.") from None
    except (np.linalg.LinAlgError, RuntimeError) as exc:
        raise ProjectError(f"The buckling analysis failed: {exc}.") from None
    return BucklingResults(np.array(res.load_factors), shapes_of(res))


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
    out = _envelope_tables(results, project) if results.envelope is not None else []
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
    if results.buckling_envelope is not None:
        found, failed = results.buckling_envelope.found, results.buckling_envelope.failed
        modes = max(len(r.load_factors) for r in found if r is not None)
        rows = [[loads.name, *(() if r is None else (float(f) for f in r.load_factors))]
                for loads, r in zip(results.loads, found, strict=True)]
        out.append(Table("Buckling", ["Combination", *(f"Mode {k}" for k in range(1, modes + 1))],
                         [row + [None] * (modes + 1 - len(row)) for row in rows],
                         "The load factors of each combination's lowest modes. Buckling starts "
                         "when every load of the combination is multiplied by its load factor. "
                         "One with none has nothing in compression"
                         + (", or couldn't be worked out." if failed else ".")))
    return out


def _envelope_tables(results, project):
    """The result tables of an envelope: those of a static analysis, with the largest and the
    smallest of each value over its combinations, and beside each the combination it is from."""
    mesh, envelope = results.mesh, results.envelope
    names = [loads.name for loads in results.loads]
    over = f" over {_count(len(names), 'combination')}, and the combination that gives each."

    def cells(convert, value, k, idle):
        """A value and the name of the combination it is from; none for a value that is 0 in
        them all, or that there isn't."""
        if math.isnan(value):
            return [None, None]
        return [0.0, None] if idle else [convert(value), names[k]]

    def at_nodes(title, nodes, extremes, headings, note):
        """A table with two rows to a node: its largest values, and its smallest."""
        columns = ["Node", "Value"]
        for name, quantity in headings:
            columns += [f"{name} ({units.unit(quantity)})", f"{name} from"]
        converters, idle = [_converter(quantity) for _, quantity in headings], extremes.idle
        rows = []
        for i, node in enumerate(nodes):
            for word, values, by in (("Largest", extremes.high[i], extremes.high_by[i]),
                                     ("Smallest", extremes.low[i], extremes.low_by[i])):
                row = [node, word]
                for value in zip(converters, values, by, idle[i], strict=True):
                    row += cells(*value)
                rows.append(row)
        return Table(title, columns, _tidy(rows, [[2, 4, 6], [8, 10, 12]]), note + over,
                     (1, 3, 5, 7, 9, 11, 13))

    out = [at_nodes("Displacements", mesh.nodes, envelope.displacements,
                    [*((n, "disp") for n in ("ux", "uy", "uz")),
                     *((n, "rotation") for n in ("rx", "ry", "rz"))],
                    "How far each node moves and turns, in global axes: the largest and the "
                    "smallest of each movement"),
           at_nodes("Reactions", mesh.supports, envelope.reactions,
                    [*((n, "force") for n in ("Fx", "Fy", "Fz")),
                     *((n, "moment") for n in ("Mx", "My", "Mz"))],
                    "Forces and moments the supports apply to the frame, in global axes: the "
                    "largest and the smallest of each")]

    # Each column's heading, its quantity, and for each member its value, the combination that
    # is from, and whether it is 0 in them all.
    along = {key: extremes.overall() for key, extremes in envelope.forces.items()}
    axial, stress = along["N"], envelope.stress.overall()
    extremes = [("N max", "force", axial.high, axial.high_by, axial.idle),
                ("N min", "force", axial.low, axial.low_by, axial.idle),
                *((f"|{key}| max", "force" if key in ("Vy", "Vz") else "moment",
                   *along[key].furthest(), along[key].idle)
                  for key in ("Vy", "Vz", "T", "My", "Mz")),
                ("σ max", "stress", stress.high, stress.high_by, stress.idle),
                ("σ min", "stress", stress.low, stress.low_by, stress.idle)]
    columns = ["Member", f"Length ({units.unit('length')})"]
    for name, quantity, *_ in extremes:
        columns += [f"{name} ({units.unit(quantity)})", f"{name} from"]
    length = _converter("length")
    converters = [_converter(quantity) for _, quantity, *_ in extremes]
    rows = []
    for mid, i in envelope.members.items():
        row = [mid, length(mesh.lengths[mid])]
        for convert, (_, _, *values) in zip(converters, extremes, strict=True):
            row += cells(convert, *(value[i] for value in values))
        rows.append(row)
    out.append(Table("Member forces", columns,
                     _tidy(rows, [[2, 4, 6, 8], [10, 12, 14], [16, 18]]),
                     "Extreme values along each member, in its own axes," + over + " N > 0 is "
                     "tension. σ is the normal stress at the outer fibres."
                     + _principal_note(project, envelope.members), tuple(range(3, 20, 2))))
    return out


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _xyz(v):
    v = units.to_display("force", np.asarray(v, dtype=float))
    ref = np.abs(v).max()
    v = np.where(np.abs(v) < 1e-9 * ref, 0.0, v)
    return f"Fx {units.fmt(v[0])}, Fy {units.fmt(v[1])}, Fz {units.fmt(v[2])} {units.unit('force')}"


def _loads_lines(results, project):
    """What the summary says of the loads that were applied: nothing for a project whose loads
    are all in one load case, unless they were combined."""
    if not results.loads:
        return []
    first, several = results.loads[0], len(project.load_cases)
    if results.envelope is not None or results.buckling_envelope is not None:
        names = [loads.name for loads in results.loads]
        if len(names) > 4:
            names = [*names[:3], f"{len(names) - 3} more"]
        return [f"Loads: an envelope of {_count(len(results.loads), 'combination')}: "
                f"{listed(names)}."]
    if first.combination is not None:
        cases = {lid: case.short_name for lid, case in project.load_cases.items()}
        return [f"Loads: {first.name}, which is {sum_text(first.factors, cases) or 'no loads'}."]
    if several == 1:
        return []
    if len(first.factors) == several:
        return [f"Loads: all {several} load cases together, each times 1."]
    return [f"Loads: {first.name} only."]


def _envelope_lines(results):
    """What the summary says of the static results of an envelope."""
    mesh, envelope = results.mesh, results.envelope
    names = [loads.name for loads in results.loads]
    where, move, k = envelope.peak_movement()
    lines = ["", "STATIC ANALYSIS",
             f"Largest movement: {units.fmt_display('disp', move)} {units.unit('disp')}, at "
             f"{mesh.describe(where)}, in {names[k]}."]
    peak = envelope.peak_stress_member()
    if peak:
        lines.append(f"Highest normal stress: {units.fmt_display('stress', peak[1])} "
                     f"{units.unit('stress')}, in member {peak[0]}, in {names[peak[2]]}.")
    errors = np.abs(envelope.applied + envelope.reaction_total).max(axis=0)
    limits = 1e-6 * np.maximum(np.abs(envelope.applied).max(axis=0), 1.0)
    if np.all(errors <= limits):
        lines.append("The reactions balance the applied loads in every combination.")
    else:
        k = int((errors / limits).argmax())
        lines.append(f"Warning: the reactions are out of balance by "
                     f"{units.fmt_display('force', errors[k])} {units.unit('force')} in "
                     f"{names[k]}.")
    return lines


def summary(results, project):
    """Plain-language summary lines for the Results tab and the CSV export."""
    mesh, s = results.mesh, project.settings
    kind = "a planar frame in the X–Z plane" if s.planar else "a 3D frame"
    lines = [f"{project.title}: {_count(len(mesh.nodes), 'node')} and "
             f"{_count(len(project.members), 'member')}, analysed as {kind} with "
             f"{_count(mesh.element_count, 'beam element')} "
             f"({s.elements_per_member} per member)."]
    applied = [loads.factors for loads in results.loads] or [mesh.factors]
    weight = any(case.self_weight for factors in applied
                 for case, _ in applied_cases(project, factors))
    if weight:
        lines.append("Self-weight is included as a downward (−Z) load.")
    if results.has("static") or results.has("buckling"):
        lines += _loads_lines(results, project)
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
    if results.envelope is not None:
        lines += _envelope_lines(results)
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
    if results.buckling_envelope is not None:
        found = results.buckling_envelope
        lowest = found.found[found.governing].load_factors[0]
        lines += ["", "BUCKLING",
                  f"Lowest load factor: {units.fmt(lowest)}, in "
                  f"{results.loads[found.governing].name}. Buckling starts when every load of that "
                  "combination is multiplied by this factor."]
        if lowest < 1:
            lines.append("Warning: this is below 1, so the structure would buckle under the loads "
                         "of that combination.")
    if results.notes:
        lines += ["", "NOTES"] + [f"• {note}" for note in results.notes]
    return lines


def cell_text(value):
    """A cell of a table as a window shows it: a number as units.fmt writes it, an em dash for
    no value, and text as it is."""
    return value if isinstance(value, str) else units.fmt(value)


def number_text(value):
    """A cell of a table as the CSV files write it: a number to 6 significant figures, nothing
    for no value, and text as it is."""
    if isinstance(value, str):
        return value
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

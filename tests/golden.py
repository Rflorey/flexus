"""Golden files: results stored by a trusted version that every later version must reproduce.

The Phase 0 restructure moves code without changing what it computes. To check
that, each case below is solved by the code under test and compared with the
results stored for it in ``tests/data/golden``. The cases are

- the projects in ``tests/data/projects/v1``, saved by frame3d 0.2.0 and never
  rewritten, as the desktop app solves them: the five examples from its File >
  New from example menu, and two more that use what the examples don't (end
  releases, node moments, shear deformation, section roll, local-axis loads,
  inclined and nearly vertical members);
- models built with the ``flexus.Model`` API: the two README examples as they
  stood in 0.2.0, and two more that reach what the app can't (the library's
  default orientation for vertical members, explicit up vectors, roll in
  radians, partial end releases).

Rewriting the stored results
----------------------------
``pytest --update-golden`` rewrites them from the code under test. Use it only
in a change meant to alter results, never in a Phase 0 restructure, and say in
the CHANGELOG what changed and why. Items that still match keep their stored
digits, so the diff shows only what changed.

How results are compared
------------------------
Static results agree to ``RTOL`` times the largest stored value of the same
kind (translation, rotation, force, moment, stress, length) in the same case,
with moments judged against at least force times length and rotations against
at least translation over length. A value that should be zero is then judged
against the size of the problem, not against its own round-off. RTOL is 1e-9:
harmless changes such as renumbering the degrees of freedom already move the
stiffest case by up to half of 1e-10, while real errors are millions of times
larger.

Eigenvalues and mode shapes can't all be held to that. Rounding moves a
computed eigenvalue by about machine epsilon times the largest eigenvalue of
the problem, and a mode shape by that amount over the distance to the nearest
other eigenvalue. Rotational degrees of freedom carry little mass, so the
largest eigenvalue can be a million times the lowest, and two correct solvers
(or two LAPACK drivers) already disagree around the tenth digit. So each stored
eigenvalue and mode shape carries its own tolerance, ``EIG_SAFETY`` times that
rounding estimate, worked out when the file is written. Eigenvalues get at least
``RTOL``; buckling load factors inherit the rounding of the static solve that
gives the axial forces, and in practice that floor sets their tolerance. Shapes
get at least ``SHAPE_RTOL``, because an eigensolver's error in a shape goes as
its residual but its error in the eigenvalue as the residual squared.

Modes too close for their shapes to be told apart (a round tube bends alike in
every plane) are stored as a group and compared as a subspace: each computed
shape must lie in the stored span, and the computed shapes must fill it. Their
size is checked through what doesn't depend on the basis chosen: for modal
shapes the file stores the mass matrix in the coordinates of its basis, so each
computed shape must have unit mass and be mass-orthogonal to the others; each
buckling shape must have a largest value of 1. When a group runs past the last
computed mode, the file also stores the group's remaining modes so the span is
complete.

The report (summary and tables, as written to CSV) is compared as text. Its
numbers may differ by one unit in their last place but may not show more
digits than the format allows (4 in the summary, 6 in the tables); integers,
such as member and node numbers, must match exactly. The
member or node it names for the highest stress or the largest movement may
change between ones that tie.
"""

from __future__ import annotations

import csv
import json
import math
import os
import platform
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import scipy
import scipy.linalg as sla

import flexus
from flexus import Material, Model, Section
from flexus.app import reports
from flexus.core.dofs import DOF_NAMES
from flexus.fea.elements.beam import geometric_stiffness, local_stiffness, transformation
from flexus.io import native_json

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
V1_PROJECTS = DATA / "projects" / "v1"
GOLDEN = DATA / "golden"

FORMAT, VERSION = "golden-results", 1

RTOL = 1e-9         # static results and eigenvalues, relative to the largest value of the kind
SHAPE_RTOL = 1e-8   # the least tolerance a mode shape gets, relative to its largest value
EIG_SAFETY = 100.0  # eigenvalues and shapes may move this many times their rounding estimate
SHAPE_MAX = 1e-4    # modes whose shapes can't be pinned down this well are compared as a group
INDEPENDENT = 1e-3  # computed shapes of a group nearer to dependent than this are repeats
TIE_RTOL = 1e-6     # peak values this close tie, for the summary's highest stress and movement
SUMMARY_DIGITS = 4  # significant digits of numbers in the report's summary lines
TABLE_DIGITS = 6    # and in its tables
DIGITS = 12         # significant digits stored: rounding takes at most 5% of a tolerance
EPS = float(np.finfo(float).eps)
DOFS = DOF_NAMES

UNITS = {"length": "m", "translation": "m", "rotation": "rad", "force": "N",
         "moment": "N m", "stress": "Pa"}
DIAGRAM_KINDS = {"x": "length", "N": "force", "Vy": "force", "Vz": "force", "T": "moment",
                 "My": "moment", "Mz": "moment", "sigma_max": "stress", "sigma_min": "stress"}
EIGEN = {"modal": "frequency (Hz)", "buckling": "load factor"}
TIED = {"stress": re.compile(r"(Highest normal stress: .+ MPa, in member )(\d+)\."),
        "movement": re.compile(r"(Largest movement: .+ mm, at )(.+)\.")}

#: Filled as tests run: case -> item -> share of its tolerance used; golden files rewritten.
USED = {}
REWRITTEN = []


# ---- cases --------------------------------------------------------------------------------

@dataclass
class Solved:
    """One case's results in comparable form, plus what writing a golden file needs."""

    meta: dict
    quantities: dict             # name -> {"kind", "rows": {label: array}}
    modes: dict                  # "modal"/"buckling" -> {"kind", "values", "labels", "shapes"}
    report: list = field(default_factory=list)
    ties: dict = field(default_factory=dict)          # "stress"/"movement" -> names that tie
    eigen_sources: dict = field(default_factory=dict)  # name -> () -> (model, restrained dofs)


@dataclass(frozen=True)
class Case:
    name: str
    source: str
    kind: str     # "project": a v1 file solved by the app; "library": built with flexus.Model
    run: object   # () -> Solved


#: Library cases by name. Each one's source text is stored in its golden file, so it keeps
#: the package's name when the case was written (frame3d).
LIBRARY = {}


def library(source):
    """Register a function that builds and solves a model as a golden case."""
    def register(build):
        LIBRARY[build.__name__] = (source, build)
        return build
    return register


def cases():
    projects = [Case(p.stem, p.relative_to(HERE.parent).as_posix(), "project",
                     lambda p=p: solve_project(p))
                for p in sorted(V1_PROJECTS.glob("*.json"))]
    return projects + [Case(name, source, "library", build)
                       for name, (source, build) in LIBRARY.items()]


def solve_project(path):
    project = native_json.load(path)
    return from_app(project, reports.analyze(project))


# ---- library models ------------------------------------------------------------------------

@library("README.md as of 0.2.0, first example: a cantilever, static and modal")
def readme_cantilever():
    steel = Material.isotropic(E=200e9, nu=0.3, rho=7850.0)
    section = Section.rectangle(b=0.1, h=0.2)
    m = Model()
    for i in range(9):
        m.add_node(i, (3.0 * i / 8, 0, 0))
    for i in range(8):
        m.add_beam(i, i, i + 1, steel, section)
    m.fix(0)
    m.add_load(8, fy=10e3)
    return from_library(m, {0: DOFS}, static=m.solve_static(), modal=m.solve_modal(n_modes=3))


@library("README.md as of 0.2.0, buckling example: a fixed-free column")
def readme_column():
    steel = Material.isotropic(E=200e9, nu=0.3, rho=7850.0)
    section = Section.rectangle(b=0.1, h=0.2)
    col = Model()
    for i in range(17):
        col.add_node(i, (3.0 * i / 16, 0, 0))
    for i in range(16):
        col.add_beam(i, i, i + 1, steel, section)
    col.fix(0)
    col.add_load(16, fx=-1e3)
    return from_library(col, {0: DOFS}, buckling=col.solve_buckling(1))


def _member(model, mid, a, b, count, material, section, releases=(), **options):
    """A member from node a to node b split into ``count`` beams, numbered 100 * mid + k."""
    p, q = model.nodes[a], model.nodes[b]
    chain = [a] + [100 * mid + k for k in range(1, count)] + [b]
    for k in range(1, count):
        model.add_node(chain[k], p + (q - p) * k / count)
    start = tuple(r for r in releases if r.endswith("1"))
    end = tuple(r for r in releases if r.endswith("2"))
    beams = []
    for k in range(count):
        beams.append(100 * mid + k)
        model.add_beam(beams[-1], chain[k], chain[k + 1], material, section,
                       releases=(start if k == 0 else ()) + (end if k == count - 1 else ()),
                       **options)
    return beams


@library("frame3d.Model: vertical and nearly vertical members on the default orientation, "
         "an explicit up vector, roll, shear, local and global loads, buckling")
def library_frame():
    steel = Material.isotropic(E=210e9, nu=0.3, rho=7850.0)
    rect = Section.rectangle(b=0.12, h=0.25)
    tube = Section.pipe(0.1143, 0.006)
    m = Model()
    for nid, xyz in {1: (0, 0, 0), 2: (0, 0, 3.0), 3: (4.0, 0, 0), 4: (4.0, 0, 3.0),
                     5: (2.1, 2.5, 0), 6: (2.0, 2.5, 3.2), 7: (4.4, 0, 0)}.items():
        m.add_node(nid, xyz)
    _member(m, 1, 1, 2, 4, steel, rect)                         # vertical
    _member(m, 2, 3, 4, 4, steel, rect, roll=0.3, shear=True)   # vertical, rolled
    beam = _member(m, 3, 2, 4, 4, steel, rect, shear=True)
    _member(m, 4, 5, 6, 4, steel, rect)                         # |ex.Z| = 0.9995: vertical
    _member(m, 5, 2, 6, 4, steel, rect, up=(0.2, 0.1, 1.0), roll=-0.2)
    brace = _member(m, 6, 4, 6, 4, steel, tube)
    _member(m, 7, 7, 4, 4, steel, rect)                         # |ex.Z| = 0.991: not vertical
    for nid in (1, 3, 5, 7):
        m.fix(nid)
    for bid in beam:
        m.add_uniform_load(bid, wz=-5e3, local=False)
    for bid in brace:
        m.add_uniform_load(bid, wy=1e3, wz=-2e3)                 # member axes, the default
    m.add_load(2, fx=8e3, fz=-150e3, mz=1.5e3)
    m.add_load(4, fz=-150e3)
    m.add_load(6, fy=3e3, fz=-40e3, mx=500.0)
    return from_library(m, dict.fromkeys((1, 3, 5, 7), DOFS), static=m.solve_static(),
                        modal=m.solve_modal(5), buckling=m.solve_buckling(3))


@library("frame3d.Model: partial end releases (one rotation, torsion), which the app can't make")
def library_releases():
    m = releases_model()
    return from_library(m, dict.fromkeys((1, 4, 6), DOFS), static=m.solve_static(),
                        modal=m.solve_modal(4))


def releases_model():
    """library_releases's model: ends released about one axis, in torsion too, or about both."""
    steel = Material.isotropic(E=200e9, nu=0.3, rho=7850.0)
    rect = Section.rectangle(b=0.1, h=0.2)
    tube = Section.pipe(0.1683, 0.0071)
    m = Model()
    for nid, xyz in {1: (0, 0, 0), 2: (0, 0, 3.0), 3: (5.0, 0, 3.0), 4: (5.0, 0, 0),
                     5: (5.0, 3.0, 3.0), 6: (5.0, 3.0, 0)}.items():
        m.add_node(nid, xyz)
    _member(m, 1, 1, 2, 3, steel, rect)
    girder = _member(m, 2, 2, 3, 3, steel, rect, releases=("rz2",))
    _member(m, 3, 4, 3, 3, steel, rect)
    _member(m, 4, 3, 5, 3, steel, rect, releases=("ry1", "rx1"))
    _member(m, 5, 6, 5, 3, steel, tube)
    _member(m, 6, 2, 5, 3, steel, rect, releases=("ry1", "rz1", "ry2", "rz2"))
    for nid in (1, 4, 6):
        m.fix(nid)
    for bid in girder:
        m.add_uniform_load(bid, wz=-4e3, local=False)
    m.add_load(3, fx=6e3, fy=-2e3, fz=-10e3, my=1e3)
    m.add_load(5, mz=800.0)
    return m


# ---- extracting results ------------------------------------------------------------------

def _rows(kind, rows):
    return {"kind": kind, "rows": {label: np.asarray(v, dtype=float) for label, v in rows.items()}}


def mesh_labels(mesh):
    """Analysis node id -> a name that doesn't depend on how the mesh numbers its nodes."""
    labels = {n: f"node {n}" for n in sorted(mesh.nodes)}
    for mid in sorted(mesh.chains):
        chain = mesh.chains[mid]
        for k, nid in enumerate(chain[1:-1], 1):
            labels[nid] = f"member {mid} at {k}/{len(chain) - 1}"
    missing = set(mesh.model.nodes) - set(labels)
    if missing:
        raise AssertionError(f"analysis nodes without a golden label: {sorted(map(str, missing))}")
    return labels


def _mode_block(kind, values, shape_of, labels):
    """Eigenvalues and shapes, each shape as one row of 6 values per labelled node."""
    shapes = [np.array([shape_of(k, n) for n in labels]) for k in range(len(values))]
    return {"kind": kind, "values": np.asarray(values, dtype=float),
            "labels": list(labels.values()), "shapes": shapes}


def from_app(project, results):
    """Results of ``flexus.app.reports.analyze`` in comparable form."""
    mesh = results.mesh
    labels = mesh_labels(mesh)
    q, ties = {}, {}
    st = results.static
    if st is not None:
        q["static.translation"] = _rows("translation",
                                        {labels[n]: st.displacements[n][:3] for n in labels})
        q["static.rotation"] = _rows("rotation",
                                     {labels[n]: st.displacements[n][3:] for n in labels})
        supports = sorted(st.reactions)
        q["static.reaction_force"] = _rows("force",
                                           {f"node {n}": st.reactions[n][:3] for n in supports})
        q["static.reaction_moment"] = _rows("moment",
                                            {f"node {n}": st.reactions[n][3:] for n in supports})
        q["static.load_totals"] = _rows("force", {"applied": st.applied,
                                                  "reaction": st.reaction_total})
        members = sorted(st.diagrams)
        for key, kind in DIAGRAM_KINDS.items():
            rows = {f"member {m}": st.diagrams[m][key] for m in members if key in st.diagrams[m]}
            if rows:
                q[f"static.diagram.{key}"] = _rows(kind, rows)
        peaks = {f"member {m}": st.peak_stress[m] for m in sorted(st.peak_stress)
                 if st.peak_stress[m] is not None}
        if peaks:
            q["static.peak_stress"] = _rows("stress", peaks)
        ties = _ties(mesh, st)

    modes = {}
    if results.modal is not None:
        modes["modal"] = _mode_block(EIGEN["modal"], results.modal.frequencies,
                                     lambda k, n: results.modal.shapes[k][n], labels)
    if results.buckling is not None:
        modes["buckling"] = _mode_block(EIGEN["buckling"], results.buckling.factors,
                                        lambda k, n: results.buckling.shapes[k][n], labels)
    meta = {"title": project.title, "nodes": len(mesh.nodes), "members": len(project.members),
            "elements": mesh.element_count, "notes": list(results.notes)}
    sources = {name: lambda: (mesh.model, mesh.restrained) for name in modes}
    return Solved(meta, q, modes, report(results, project), ties, sources)


def _ties(mesh, st):
    """What the summary could name for the highest stress and the largest movement:
    every member or node within TIE_RTOL of the top, since round-off picks among those."""
    ties = {}
    peaks = {m: max(np.abs(d["sigma_max"]).max(), np.abs(d["sigma_min"]).max())
             for m, d in st.diagrams.items() if "sigma_max" in d}
    if peaks:
        top = max(peaks.values())
        ties["stress"] = {str(m) for m, v in peaks.items() if v >= (1 - TIE_RTOL) * top}
    moves = {n: np.linalg.norm(u[:3]) for n, u in st.displacements.items()}
    top = max(moves.values())
    ties["movement"] = {mesh.describe(n) for n, v in moves.items() if v >= (1 - TIE_RTOL) * top}
    return ties


def report(results, project):
    """The CSV export row by row, with the package and version in its first row masked."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "results.csv"
        reports.write_csv(results, project, path)
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    if rows and rows[0]:
        rows[0][0] = re.sub(r"^\S+ \S+ results$", "<package> <version> results", rows[0][0])
    return rows


def from_library(model, restrained, static=None, modal=None, buckling=None):
    """Results of the ``flexus.Model`` solvers in comparable form.

    ``restrained`` maps node -> fixed dof names, as the builder fixed them; it is only
    used when a golden file is written.
    """
    labels = {n: f"node {n}" for n in sorted(model.nodes)}
    beams = sorted(model.beams)
    q = {}
    if static is not None:
        d, r = static.displacements, static.reactions
        q["static.translation"] = _rows("translation", {labels[n]: d[n][:3] for n in labels})
        q["static.rotation"] = _rows("rotation", {labels[n]: d[n][3:] for n in labels})
        q["static.reaction_force"] = _rows("force", {labels[n]: r[n][:3] for n in labels})
        q["static.reaction_moment"] = _rows("moment", {labels[n]: r[n][3:] for n in labels})
        ends = {b: static.end_forces(b) for b in beams}
        q["static.end_force"] = _rows("force", {f"beam {b}": ends[b][[0, 1, 2, 6, 7, 8]]
                                                for b in beams})
        q["static.end_moment"] = _rows("moment", {f"beam {b}": ends[b][[3, 4, 5, 9, 10, 11]]
                                                  for b in beams})
        diagrams = {b: {**static.internal_forces(b), **static.stresses(b)} for b in beams}
        for key, kind in DIAGRAM_KINDS.items():
            q[f"static.diagram.{key}"] = _rows(kind, {f"beam {b}": diagrams[b][key]
                                                      for b in beams})

    def shape_of(result):
        index = {n: i for i, n in enumerate(result.node_ids)}
        return lambda k, n: result.shapes[6 * index[n]:6 * index[n] + 6, k]

    modes = {}
    if modal is not None:
        modes["modal"] = _mode_block(EIGEN["modal"], modal.frequencies, shape_of(modal), labels)
    if buckling is not None:
        modes["buckling"] = _mode_block(EIGEN["buckling"], buckling.load_factors,
                                        shape_of(buckling), labels)
    meta = {"nodes": len(model.nodes), "beams": len(model.beams)}
    sources = {name: lambda: (model, restrained) for name in modes}
    return Solved(meta, q, modes, [], {}, sources)


# ---- tolerances for eigenvalues and mode shapes (when writing) ---------------------------

def _free(ids, restrained):
    return np.array([d not in restrained.get(n, ()) for n in ids for d in DOFS])


def buckling_matrices(model, ids):
    """The global stiffness and the geometric stiffness of the current load case, from public
    pieces. Each released end is an unknown of its own after the nodes' dofs, in both: the
    analysis takes it out of the stiffness instead, and measures it from where that puts it."""
    res = model.solve_static()
    index = {n: i for i, n in enumerate(ids)}
    released = [(bid, r) for bid, beam in model.beams.items() for r in beam.releases]
    own = {end: 6 * len(ids) + i for i, end in enumerate(released)}
    size = 6 * len(ids) + len(own)
    K, G = np.zeros((size, size)), np.zeros((size, size))
    for bid, beam in model.beams.items():
        R, L = model.beam_axes(bid)
        s, m = beam.section, beam.material
        k = local_stiffness(m.E, m.G, s.A, s.Iy, s.Iz, s.J, L,
                            *((s.Asy, s.Asz) if beam.shear else ()))
        kg = geometric_stiffness(res.axial_force(bid), s.A, s.Iy, s.Iz, L)
        dofs = np.r_[6 * index[beam.n1] + np.arange(6), 6 * index[beam.n2] + np.arange(6),
                     [own[bid, r] for r in beam.releases]].astype(int)
        T = np.hstack([transformation(R), np.eye(12)[:, list(beam.releases)]])
        T[list(beam.releases), :12] = 0.0
        K[np.ix_(dofs, dofs)] += T.T @ k @ T
        G[np.ix_(dofs, dofs)] += T.T @ kg @ T
    return K, G


def spectrum(name, model, restrained):
    """Every eigenvalue of the problem as solved, in the order the solver reports modes.

    Modal: omega squared, lowest first. Buckling: mu = 1 / load factor, largest first,
    negative ones (members in tension) included, since they set the rounding scale too.
    """
    K, M, ids = model.assemble(with_mass=name == "modal")
    free = _free(ids, restrained)
    if name == "modal":
        return sla.eigh(K.toarray()[np.ix_(free, free)], M.toarray()[np.ix_(free, free)],
                        eigvals_only=True)
    K, G = buckling_matrices(model, ids)
    free = np.append(free, np.ones(len(K) - free.size, dtype=bool))
    return sla.eigh(-G[np.ix_(free, free)], K[np.ix_(free, free)], eigvals_only=True)[::-1]


def _as_eigenvalues(name, values):
    values = np.asarray(values, dtype=float)
    return (2 * np.pi * values) ** 2 if name == "modal" else 1.0 / values


def _sign_fixed(v):
    """The same vector or its negative, chosen the same way on every machine."""
    ref = np.random.default_rng(0).standard_normal(v.size)
    return -v if ref @ v < 0 else v


def _canonical_basis(V):
    """An orthonormal basis of span(V) that depends only on the span, not on V."""
    Q = sla.orth(V)
    ref = np.random.default_rng(0).standard_normal((V.shape[0], Q.shape[1]))
    basis = []
    for r in (Q @ (Q.T @ ref)).T:
        for b in basis:
            r = r - (b @ r) * b
        basis.append(r / np.linalg.norm(r))
    return np.array(basis).T


def eigen_golden(name, block, model, restrained):
    """The stored form of one eigen analysis: values, tolerances, and grouped shapes."""
    full = spectrum(name, model, restrained)
    values = block["values"]
    lam = _as_eigenvalues(name, values)
    n = lam.size
    if not np.allclose(lam, full[:n], rtol=1e-6):
        raise AssertionError(f"{name}: the solver's eigenvalues don't lead the full spectrum")
    noise = EIG_SAFETY * EPS * np.abs(full).max()   # in eigenvalue units
    rtol = noise / np.abs(lam)
    if name == "modal":
        rtol = rtol / 2  # frequency goes as the square root of the eigenvalue
    rtol = np.maximum(RTOL, rtol)

    # Group neighbours too close for their shapes to be told apart.
    groups, start = [], 0
    for i in range(1, full.size + 1):
        if i == full.size or abs(full[i] - full[i - 1]) > noise / SHAPE_MAX:
            if start < n:
                groups.append(list(range(start, i)))
            start = i
    vectors = np.column_stack([s.ravel() for s in block["shapes"]])
    need = max(g[-1] for g in groups) + 1
    if need > n:
        # A group runs past the computed modes. Its span must come from one solve: the
        # computed modes of a repeated eigenvalue are an arbitrary basis, so mixing two
        # solves could leave part of the span out.
        more = model.solve_modal(need) if name == "modal" else model.solve_buckling(need)
        if more.shapes.shape[1] < need:
            raise AssertionError(f"{name}: the solver found fewer than {need} modes")
        more = from_library_modes(more, model, block["labels"])

    stored = []
    for g in groups:
        outside = np.delete(full, g)
        gap = np.abs(full[g][:, None] - outside[None, :]).min() if outside.size else np.inf
        entry = {"modes": [i + 1 for i in g if i < n], "extra_modes": sum(i >= n for i in g),
                 "tol": max(SHAPE_RTOL, noise / gap)}
        mine = [i for i in g if i < n]
        if len(g) == 1:
            entry["shape"] = _sign_fixed(vectors[:, g[0]])
        else:
            span = more[:, g] if g[-1] >= n else vectors[:, g]
            basis = _canonical_basis(span)
            entry["basis"] = list(basis.T)
            if name == "modal":
                # The span's shapes are mass-normalised, so in their coordinates the mass
                # matrix is the identity; in the stored basis's (basis = span @ C) it is C^T C.
                C = np.linalg.lstsq(span, basis, rcond=None)[0]
                entry["mass_gram"] = C.T @ C
            if name == "buckling":
                entry["peaks"] = np.abs(vectors[:, mine]).max(axis=0)
        stored.append(entry)
    return {"kind": block["kind"], "values": values, "value_rtol": rtol,
            "spectral_radius": float(np.abs(full).max()), "labels": block["labels"],
            "groups": stored}


def from_library_modes(result, model, labels):
    """Mode shapes from a ``Model`` result, as flat columns in the order of ``labels``."""
    index = {n: i for i, n in enumerate(result.node_ids)}
    by_label = {lab: n for n, lab in _all_labels(model, labels).items()}
    take = np.concatenate([6 * index[by_label[lab]] + np.arange(6) for lab in labels])
    return result.shapes[take, :]


def _all_labels(model, labels):
    """Model node id -> golden label, for the model behind a case (app mesh or library)."""
    names = {f"node {n}": n for n in model.nodes if not isinstance(n, tuple)}
    out = {}
    for lab in labels:
        if lab in names:
            out[names[lab]] = lab
        else:  # "member M at k/count", an interior analysis node ("n", M, k)
            mid, k = re.fullmatch(r"member (\d+) at (\d+)/\d+", lab).groups()
            out[("n", int(mid), int(k))] = lab
    return out


# ---- reading and writing ---------------------------------------------------------------

def _round(values, scale):
    """Values to DIGITS significant digits, with round-off below 1e-14 * scale set to 0."""
    values = np.asarray(values, dtype=float)
    if not np.all(np.isfinite(values)):
        raise AssertionError("non-finite result")
    values = np.where(np.abs(values) < 1e-14 * scale, 0.0, values) + 0.0
    return [float(f"{v:.{DIGITS}g}") for v in values.ravel()]


def _scales(quantities):
    """The largest value of each kind, with moments at least force x length and rotations
    at least translation / length, so a kind that is all zero gets a sensible tolerance."""
    scales = {}
    for q in quantities.values():
        top = max((float(np.abs(np.asarray(v, dtype=float)).max())
                   for v in q["rows"].values() if np.size(v)), default=0.0)
        scales[q["kind"]] = max(scales.get(q["kind"], 0.0), top)
    length = scales.get("length", 0.0)
    if length > 0:
        if "moment" in scales:
            scales["moment"] = max(scales["moment"], scales.get("force", 0.0) * length)
        if "rotation" in scales:
            scales["rotation"] = max(scales["rotation"], scales.get("translation", 0.0) / length)
    return scales


def _rounded_shapes(vectors):
    rows = []
    for v in vectors:
        flat = _round(v, np.abs(v).max())
        rows.append([flat[i:i + 6] for i in range(0, len(flat), 6)])
    return rows


def golden_dict(case, solved):
    """Everything stored for a case: results, their tolerances, and how they were made."""
    scales = _scales(solved.quantities)
    quantities = {
        name: {"kind": q["kind"], "unit": UNITS[q["kind"]],
               "rows": {lab: _round(v, scales[q["kind"]]) for lab, v in q["rows"].items()}}
        for name, q in solved.quantities.items()}
    modes = {}
    for name, block in solved.modes.items():
        g = eigen_golden(name, block, *solved.eigen_sources[name]())
        groups = []
        for entry in g["groups"]:
            out = {"modes": entry["modes"], "extra_modes": entry["extra_modes"],
                   "tol": float(f"{entry['tol']:.3g}")}
            if "shape" in entry:
                out["shape"] = _rounded_shapes([entry["shape"]])[0]
            else:
                out["basis"] = _rounded_shapes(entry["basis"])
            if "mass_gram" in entry:
                gram = entry["mass_gram"]
                out["mass_gram"] = [_round(row, np.abs(gram).max()) for row in gram]
            if "peaks" in entry:
                out["peaks"] = _round(entry["peaks"], np.abs(entry["peaks"]).max())
            groups.append(out)
        modes[name] = {"kind": g["kind"], "values": _round(g["values"], 1.0),
                       "value_rtol": [float(f"{t:.3g}") for t in g["value_rtol"]],
                       "spectral_radius": float(f"{g['spectral_radius']:.6g}"),
                       "labels": g["labels"], "groups": groups}
    return {
        "format": FORMAT, "version": VERSION, "case": case.name, "source": case.source,
        "made_with": {"flexus": flexus.__version__, "python": platform.python_version(),
                      "numpy": np.__version__, "scipy": scipy.__version__},
        "meta": solved.meta, "quantities": quantities, "modes": modes, "report": solved.report,
    }


def _dump(value, indent=0):
    """JSON with one line per list of plain values, so diffs read row by row."""
    pad = " " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        items = [f"{pad}  {json.dumps(k, ensure_ascii=False)}: {_dump(v, indent + 2)}"
                 for k, v in value.items()]
        return "{\n" + ",\n".join(items) + f"\n{pad}}}"
    if isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value):
        items = [f"{pad}  {_dump(v, indent + 2)}" for v in value]
        return "[\n" + ",\n".join(items) + f"\n{pad}]"
    return json.dumps(value, ensure_ascii=False)


def path_for(case):
    return GOLDEN / f"{case.name}.json"


def read(case):
    data = json.loads(path_for(case).read_text(encoding="utf-8"))
    if data.get("format") != FORMAT or data.get("version") != VERSION:
        raise AssertionError(f"{path_for(case).name} isn't a version {VERSION} golden file")
    return data


def write(case, solved):
    """Write a case's golden file, and say whether it changed.

    Items that still match the stored file keep their stored form, so the diff shows
    only what changed, and rewriting results that all still match writes nothing.
    """
    path = path_for(case)
    fresh = golden_dict(case, solved)
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if (stored.get("format"), stored.get("version")) == (FORMAT, VERSION):
            fresh = _keep_matching(stored, fresh, solved)
            if {**fresh, "made_with": None} == {**stored, "made_with": None}:
                return False
    # Write a new, uniquely named file beside the golden one, then swap it in: an interrupted
    # or concurrent rewrite leaves the old file or a whole new one, never half of one.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(_dump(fresh) + "\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return True


def _keep_matching(stored, fresh, solved):
    """``fresh`` with every item that the stored file still matches taken from the stored file."""
    out = dict(fresh)
    scales = _scales(stored["quantities"])
    out["quantities"] = {}
    for name, q in fresh["quantities"].items():
        old = stored["quantities"].get(name)
        if old is None or old["kind"] != q["kind"]:
            out["quantities"][name] = q
            continue
        atol = RTOL * scales.get(q["kind"], 0.0)
        rows = {}
        for label, row in q["rows"].items():
            prev, have = old["rows"].get(label), solved.quantities[name]["rows"][label]
            same = prev is not None and len(prev) == have.size and bool(
                np.all(np.abs(np.asarray(prev, dtype=float) - have) <= atol))
            rows[label] = prev if same else row
        out["quantities"][name] = {**q, "rows": rows}
    out["modes"] = {}
    for name, block in fresh["modes"].items():
        old = stored["modes"].get(name)
        # Keep the stored block only if its results still match and its tolerances are
        # still the ones the current rules give (a change of rules rewrites them).
        same = old is not None and not _mode_problems(name, old, solved.modes[name], 1, {}) \
            and not layout_problems({"quantities": {}, "modes": {name: old}, "report": []},
                                    {"quantities": {}, "modes": {name: block}, "report": []})
        out["modes"][name] = old if same else block
    old_report = stored["report"]
    out["report"] = [old_report[i] if i < len(old_report)
                     and _same_row(old_report[i], row, solved.ties) else row
                     for i, row in enumerate(fresh["report"])]
    return out


# ---- comparing ---------------------------------------------------------------------------

def compare(golden, solved, limit=8, used=None):
    """Every way the results differ from the golden file, as readable lines (none if equal).

    Pass a dict as ``used`` to learn how much of its tolerance each compared item took:
    item -> the largest error divided by what was allowed (1 is at the limit).
    """
    problems, used = [], {} if used is None else used
    if golden["meta"] != solved.meta:
        problems.append(f"meta: expected {golden['meta']}, got {solved.meta}")
    _compare_quantities(golden["quantities"], solved.quantities, problems, limit, used)
    for name in _compare_keys("modes", golden["modes"], solved.modes, problems):
        problems += _mode_problems(name, golden["modes"][name], solved.modes[name], limit, used)
    _compare_report(golden["report"], solved.report, problems, limit, solved.ties)
    return problems


def _use(used, item, error, allowed):
    error = float(error)
    if not math.isfinite(error):
        ratio = math.inf
    else:
        ratio = error / allowed if allowed > 0 else (0.0 if error == 0 else math.inf)
    used[item] = max(used.get(item, 0.0), ratio)


def _compare_keys(what, expected, got, problems):
    missing, extra = [k for k in expected if k not in got], [k for k in got if k not in expected]
    if missing:
        problems.append(f"{what}: missing {missing}")
    if extra:
        problems.append(f"{what}: not in the golden file: {extra}")
    return [k for k in expected if k in got]


def _compare_quantities(expected, got, problems, limit, used):
    scales = _scales(expected)
    for name in _compare_keys("quantities", expected, got, problems):
        g, c = expected[name], got[name]
        if g["kind"] != c["kind"]:
            problems.append(f"{name}: kind {c['kind']}, expected {g['kind']}")
            continue
        atol = RTOL * scales[g["kind"]]
        bad = []
        for label in _compare_keys(name, g["rows"], c["rows"], problems):
            gv, cv = np.asarray(g["rows"][label], dtype=float), np.asarray(c["rows"][label])
            if gv.shape != cv.shape:
                problems.append(f"{name}[{label}]: {cv.size} values, expected {gv.size}")
                continue
            if gv.size:
                _use(used, name, np.abs(cv - gv).max(), atol)
            for i in np.flatnonzero(~(np.abs(cv - gv) <= atol)):
                bad.append(f"{name}[{label}][{i}]: {cv[i]!r} vs golden {gv[i]!r} (off by "
                           f"{abs(cv[i] - gv[i]):.3g}, allowed {atol:.3g} {UNITS[g['kind']]})")
        problems += bad[:limit] + ([f"{name}: and {len(bad) - limit} more"] if len(bad) > limit
                                   else [])


def _unit(v):
    norm = np.linalg.norm(v)
    return v / norm if norm > 0 else v


def _mode_problems(name, g, c, limit, used):
    """How one eigen analysis differs from its golden block."""
    problems = []
    gv, cv = np.asarray(g["values"], dtype=float), np.asarray(c["values"], dtype=float)
    if gv.shape != cv.shape:
        return [f"{name}: {cv.size} modes, expected {gv.size}"]
    rtol = np.asarray(g["value_rtol"], dtype=float)
    for i in range(gv.size):
        _use(used, f"{name} mode {i + 1} value", abs(cv[i] - gv[i]), rtol[i] * abs(gv[i]))
    for i in np.flatnonzero(~(np.abs(cv - gv) <= rtol * np.abs(gv)))[:limit]:
        problems.append(f"{name} mode {i + 1}: {g['kind']} {cv[i]!r} vs golden {gv[i]!r} "
                        f"(relative error {abs(cv[i] / gv[i] - 1):.3g}, allowed {rtol[i]:.3g})")
    if c["labels"] != g["labels"]:
        return problems + [f"{name}: shapes are given at other nodes than in the golden file"]
    covered = sorted(m for group in g["groups"] for m in group["modes"])
    if covered != list(range(1, gv.size + 1)) or any(
            ("shape" in group) == ("basis" in group) for group in g["groups"]):
        return problems + [f"{name}: the golden file's mode groups don't cover modes 1 to "
                           f"{gv.size} once each, with a shape or a basis"]
    size = "mass_gram" if name == "modal" else "peaks"  # how each group's scale is checked
    if any("basis" in group and size not in group for group in g["groups"]):
        return problems + [f"{name}: a group in the golden file has no {size}, so its shapes' "
                           f"size can't be checked; it predates that check: rewrite it"]
    computed = np.column_stack([s.ravel() for s in c["shapes"]])
    for group in g["groups"]:
        problems += _group_problems(name, group, computed, used)
    return problems


def _group_problems(name, group, computed, used):
    idx = [m - 1 for m in group["modes"]]
    tol = group["tol"]
    if "shape" in group:
        ref = np.asarray(group["shape"], dtype=float).ravel()
        v = computed[:, idx[0]]
        v = -v if v @ ref < 0 else v
        err = np.abs(v - ref).max() / np.abs(ref).max()
        _use(used, f"{name} mode {idx[0] + 1} shape", err, tol)
        if not err <= tol:
            return [f"{name} mode {idx[0] + 1}: shape differs by {err:.3g} of its largest value "
                    f"(allowed {tol:.3g})"]
        return []
    problems = []
    basis = np.column_stack([np.asarray(b, dtype=float).ravel() for b in group["basis"]])
    if basis.shape[1] != len(idx) + group["extra_modes"]:
        return [f"{name} modes {group['modes']}: the golden basis has {basis.shape[1]} shapes, "
                f"expected {len(idx) + group['extra_modes']}"]
    Q = sla.orth(basis)
    mine = computed[:, idx]
    for j, v in zip(idx, mine.T, strict=True):
        off = np.linalg.norm(_unit(v) - Q @ (Q.T @ _unit(v)))
        _use(used, f"{name} mode {j + 1} shape", off, tol)
        if not off <= tol:
            problems.append(f"{name} mode {j + 1}: shape leaves the golden span of modes "
                            f"{group['modes']} by {off:.3g} (allowed {tol:.3g})")
    # The computed shapes must be as many directions as there are modes, and fill the span.
    directions = sla.svdvals(np.column_stack([_unit(v) for v in mine.T]))
    if directions.min() < INDEPENDENT * directions.max():
        problems.append(f"{name} modes {group['modes']}: the computed shapes are nearly "
                        f"repeats of each other")
    elif not group["extra_modes"]:
        Qc = sla.orth(mine)
        for b in basis.T:
            off = np.linalg.norm(_unit(b) - Qc @ (Qc.T @ _unit(b)))
            _use(used, f"{name} modes {group['modes']} span", off, tol)
            if not off <= tol:
                problems.append(f"{name} modes {group['modes']}: the computed shapes miss part "
                                f"of the golden span ({off:.3g}, allowed {tol:.3g})")
                break
    # Sizes, through what doesn't depend on the basis chosen within the span.
    allowed = 4 * math.sqrt(len(idx)) * tol
    if "mass_gram" in group:  # mass-normalised and mass-orthogonal: A^T G A is the identity
        A = basis.T @ mine
        products = A.T @ np.asarray(group["mass_gram"], dtype=float) @ A
        err = np.abs(products - np.eye(len(idx))).max()
        _use(used, f"{name} modes {group['modes']} mass", err, allowed)
        if not err <= allowed:
            problems.append(f"{name} modes {group['modes']}: the shapes' mass products are "
                            f"{np.round(products, 9).tolist()}, not the identity")
    if "peaks" in group:  # each buckling shape scaled to a largest value of 1
        want = np.sort(np.asarray(group["peaks"], dtype=float))
        have = np.sort(np.abs(mine).max(axis=0))
        err = np.abs(have - want).max() / want.max()
        _use(used, f"{name} modes {group['modes']} peaks", err, allowed)
        if not err <= allowed:
            problems.append(f"{name} modes {group['modes']}: largest values "
                            f"{np.round(have, 9).tolist()} vs golden {want.tolist()}")
    return problems


# A decimal point belongs to a number only when a digit follows it: "member 12." ends a
# sentence, and its full stop must not make 12 look like a decimal.
NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")


def _digits(token):
    """Significant digits shown in a number as printed (trailing zeros of integers don't count)."""
    mantissa = re.split(r"[eE]", token.lstrip("+-"))[0]
    digits = mantissa.replace(".", "").lstrip("0")
    if "." not in mantissa:
        digits = digits.rstrip("0")
    return max(len(digits), 1)


def _same_number(x, y, budget):
    """Two printed numbers that a round-off flip in the last allowed digit could explain."""
    a, b = float(x), float(y)
    if a == b:
        return True
    if _digits(x) > budget or _digits(y) > budget:
        return False
    unit = 10.0 ** (math.floor(math.log10(max(abs(a), abs(b)))) - budget + 1)
    return abs(a - b) <= unit * (1 + 1e-9)


def _integer(token):
    return not re.search(r"[.eE]", token)


def _same_text(a, b, budget):
    """Text equal except for numbers that round-off could have flipped in their last digit.
    Two integers must match exactly: they are member, node and mode numbers, or counts."""
    if a == b:
        return True
    if NUMBER.sub("#", a) != NUMBER.sub("#", b):
        return False
    return all(x == y or (not (_integer(x) and _integer(y)) and _same_number(x, y, budget))
               for x, y in zip(NUMBER.findall(a), NUMBER.findall(b), strict=True))


def _same_row(g, c, ties):
    if len(g) != len(c):
        return False
    budget = SUMMARY_DIGITS if len(g) == 1 else TABLE_DIGITS
    if all(_same_text(a, b, budget) for a, b in zip(g, c, strict=True)):
        return True
    if len(g) == 1:
        for key, pattern in TIED.items():
            mg, mc = pattern.fullmatch(g[0]), pattern.fullmatch(c[0])
            names = ties.get(key, ())
            if mg and mc and mg.group(2) in names and mc.group(2) in names:
                return _same_text(mg.group(1), mc.group(1), budget)
    return False


def _compare_report(expected, got, problems, limit, ties):
    if len(expected) != len(got):
        problems.append(f"report: {len(got)} rows, expected {len(expected)}")
    bad = [f"report row {i + 1}: {c} vs golden {g}"
           for i, (g, c) in enumerate(zip(expected, got, strict=False))  # lengths checked above
           if not _same_row(g, c, ties)]
    problems += bad[:limit]


# ---- the layout of a fresh golden file ------------------------------------------------

def layout_problems(stored, fresh):
    """How a golden dict written now would differ in layout from the stored file: other
    quantities, rows, mode groups, or tolerances more than a factor of 2 apart."""
    problems = []

    def near(a, b):
        return len(a) == len(b) and all(0.5 <= y / x <= 2 for x, y in zip(a, b, strict=True))

    def layout(block):
        return [(grp["modes"], grp["extra_modes"],
                 sorted(set(grp) & {"shape", "basis", "mass_gram", "peaks"}))
                for grp in block["groups"]]

    for name in _compare_keys("quantities", stored["quantities"], fresh["quantities"], problems):
        a, b = stored["quantities"][name], fresh["quantities"][name]
        if a["kind"] != b["kind"] or list(a["rows"]) != list(b["rows"]) or any(
                len(a["rows"][k]) != len(b["rows"][k]) for k in a["rows"]):
            problems.append(f"{name}: other rows than stored")
    for name in _compare_keys("modes", stored["modes"], fresh["modes"], problems):
        a, b = stored["modes"][name], fresh["modes"][name]
        if a["labels"] != b["labels"] or len(a["values"]) != len(b["values"]):
            problems.append(f"{name}: other modes or nodes than stored")
        elif layout(a) != layout(b):
            problems.append(f"{name}: groups {layout(b)}, stored {layout(a)}")
        elif abs(b["spectral_radius"] / a["spectral_radius"] - 1) > 1e-5:  # stored to 6 digits
            problems.append(f"{name}: largest eigenvalue {b['spectral_radius']}, stored "
                            f"{a['spectral_radius']}")
        elif not near(a["value_rtol"], b["value_rtol"]) or not near(
                [grp["tol"] for grp in a["groups"]], [grp["tol"] for grp in b["groups"]]):
            problems.append(f"{name}: tolerances moved by more than a factor of 2")
    if len(stored["report"]) != len(fresh["report"]):
        problems.append("report: another number of rows than stored")
    return problems

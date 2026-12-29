"""The checks a project's model must pass before it is solved.

Every member must reach a support, no node may be left free to spin because every member
there is pinned, and the supported structure must not be a mechanism. Each failure raises
a ProjectError, worded for the person using the desktop app, that says what to fix.
flexus.fea.mesh runs them as it builds the model. has_out_of_plane_loads raises nothing:
build_mesh calls it last, to warn that planar mode ignores loads out of the X–Z plane.
"""

from __future__ import annotations

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from ..core import jobs, linalg
from ..core.dofs import DOF_NAMES
from ..core.model.project import ProjectError, numbered

DOF_WORDS = {
    "ux": "movement along X", "uy": "movement along Y", "uz": "movement along Z",
    "rx": "rotation about X", "ry": "rotation about Y", "rz": "rotation about Z",
}

# The stability check runs on one element per member, with the stiffness matrix
# scaled to a unit diagonal. There a mechanism shows up as an eigenvalue (or LU
# pivot) at round-off level, near 1e-15, while real structures stay above 1e-9
# even for chains of hundreds of members.
MIN_EIGENVALUE = 1e-11


def loose_members(project, supports):
    """The ids of the members that aren't connected, through others, to a support."""
    parent = {n: n for n in project.nodes}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for m in project.members.values():
        parent[root(m.start)] = root(m.end)
    held = {root(n) for n in supports}
    return [mid for mid, m in project.members.items() if root(m.start) not in held]


def check_parts_supported(project, supports):
    """Raise ProjectError if a member isn't connected, through others, to a support."""
    loose = loose_members(project, supports)
    if loose:
        one = len(loose) == 1
        raise ProjectError(f"{numbered('Member', loose)} {'is' if one else 'are'} not connected "
                           f"to any support. Join {'it' if one else 'them'} to the rest of the "
                           "frame, or add a support.")


def has_out_of_plane_loads(mesh, cases):
    """Whether a load of one of the load ``cases`` has a part out of the X–Z plane, which planar
    mode ignores."""
    for case in cases:
        for load in case.node_loads.values():
            if load.fy or load.mx or load.mz:
                return True
        for mid, load in case.member_loads.items():
            w = np.array([load.wx, load.wy, load.wz])
            if load.axes == "local":
                w = mesh.model.beam_axes(mesh.elements[mid][0])[0].T @ w
            if abs(w[1]) > 1e-9 * np.abs(w).max():
                return True
    return False


def check_pinned_joints(project, mesh):
    """Every member pinned at a node leaves the node free to spin unless something holds it."""
    members_at = project.members_by_node()  # once, not a scan of every member per node
    for n in mesh.nodes:
        jobs.check()
        axes = []
        for mid in members_at.get(n, ()):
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


def check_stable(project, mesh):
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
    jobs.check()  # the solver can't be stopped part-way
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

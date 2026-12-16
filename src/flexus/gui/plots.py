"""Matplotlib drawings for the desktop app: the model, deflected shapes and stresses, in 3D.

The functions draw onto a ``matplotlib.figure.Figure`` and never touch pyplot, so
they work the same inside the Tk window and in headless tests. The member diagrams are in
diagrams.py, which uses no mplot3d.
"""

from __future__ import annotations

import matplotlib
import numpy as np
from matplotlib import font_manager
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from mpl_toolkits.mplot3d.art3d import Line3DCollection

from ..core import units
from ..core.model.project import support_type
from . import palette
from .diagrams import draw_diagrams  # noqa: F401  (tests/test_gui_plots.py draws it from here)
from .palette import AXIS, GRID, INK, INK_2, LOAD, MEMBER, SUPPORT, SURFACE

RAMP = LinearSegmentedColormap.from_list("flexus-blue", palette.RAMP)

#: View name -> (elevation, azimuth) in degrees.
VIEWS = {"3D": (24.0, -58.0), "Front": (0.0, -90.0), "Top": (90.0, -90.0), "Side": (0.0, 0.0)}
_DEPTH_AXIS = {"Front": "y", "Top": "z", "Side": "x"}
_MARKERS = {"Fixed": "s", "Pinned": "^", "Roller": "o", "Custom": "D"}
LABEL_Z = 1000
# Straight-on views have no perspective box around them, so they can be drawn
# larger, but not so large that the tick labels fall off the edge.
FLAT_ZOOM = 1.12


def apply_style():
    """Set matplotlib defaults for the app's figures."""
    installed = {f.name for f in font_manager.fontManager.ttflist}
    family = next((f for f in ("Segoe UI", "Helvetica Neue", "Helvetica", "Arial")
                   if f in installed), "DejaVu Sans")
    matplotlib.rcParams.update({
        # Listing DejaVu Sans second lets symbols the main font lacks fall back to it.
        "font.family": [family, "DejaVu Sans"],
        "font.size": 9,
        "text.color": INK,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": AXIS,
        "axes.titlecolor": INK,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
    })


def span(points):
    """The largest extent of a set of points, or 1 m if they all coincide."""
    pts = np.asarray(list(points), dtype=float).reshape(-1, 3)
    extent = float((pts.max(axis=0) - pts.min(axis=0)).max()) if len(pts) else 0.0
    return extent if extent > 0 else 1.0


def draw_message(fig, text):
    fig.clear()
    fig.text(0.5, 0.5, text, ha="center", va="center", color=INK_2, fontsize=10)


def _axes(fig):
    fig.clear()
    ax = fig.add_subplot(projection="3d")
    ax.set_proj_type("ortho")
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.set_pane_color((1.0, 1.0, 1.0, 1.0))
        axis.pane.set_edgecolor(GRID)
        axis.line.set_color(AXIS)
    ax.tick_params(colors=INK_2, labelsize=7.5)
    ax.set_xlabel("X (m)")
    ax.set_ylabel("Y (m)")
    ax.set_zlabel("Z (m)")
    fig.subplots_adjust(left=0.02, right=1.0, bottom=0.02, top=0.94)
    return ax


def _same_angle(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0) < 0.5


def _depth_axis(view):
    """The axis pointing at the viewer in a straight-on view, or None for a 3D view."""
    elev, azim = view
    for name, (e, a) in VIEWS.items():
        if name in _DEPTH_AXIS and _same_angle(e, elev) and _same_angle(a, azim):
            return _DEPTH_AXIS[name]
    return None


def _frame(ax, points, view):
    """Fit the axes around the points with equal scales, and set the viewing angle."""
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    size = span(pts)
    box = np.maximum(hi - lo, 0.3 * size) + 0.15 * size
    mid = (lo + hi) / 2
    ax.set_xlim(mid[0] - box[0] / 2, mid[0] + box[0] / 2)
    ax.set_ylim(mid[1] - box[1] / 2, mid[1] + box[1] / 2)
    ax.set_zlim(mid[2] - box[2] / 2, mid[2] + box[2] / 2)
    ax.view_init(elev=view[0], azim=view[1])
    flat = _depth_axis(view)
    if flat:  # the axis pointing at the viewer has nothing to show
        getattr(ax, f"set_{flat}ticks")([])
        getattr(ax, f"set_{flat}label")("")
    try:
        ax.set_box_aspect(tuple(box), zoom=FLAT_ZOOM if flat else 1.05)
    except TypeError:  # matplotlib before 3.6 has no zoom
        ax.set_box_aspect(tuple(box))


def _draw_supports(ax, project, positions):
    for kind, marker in _MARKERS.items():
        pts = [positions[n] for n, dofs in project.supports.items()
               if n in positions and support_type(dofs, project.settings.planar) == kind]
        if pts:
            pts = np.array(pts)
            ax.scatter(pts[:, 0], pts[:, 1], pts[:, 2], s=90, marker=marker, color=SUPPORT,
                       edgecolors=SURFACE, linewidths=1.5, depthshade=False, zorder=5)


def _draw_loads(ax, project, positions, size, labels):
    """Draw load arrows. Returns the arrow tails, so the view can make room for them."""
    tails = []

    def arrows(vectors, unit_quantity, longest, shortest, pivot, double=False):
        peak = max((np.linalg.norm(v) for v in vectors.values()), default=0.0)
        for n, v in vectors.items():
            mag = np.linalg.norm(v)
            if mag == 0 or n not in positions:
                continue
            length = size * (shortest + (longest - shortest) * mag / peak)
            vec = v / mag * length
            p = np.asarray(positions[n], dtype=float)
            ax.quiver(*p, *vec, pivot=pivot, color=LOAD, linewidth=1.6, arrow_length_ratio=0.22)
            if double:
                ax.quiver(*p, *(0.78 * vec), color=LOAD, linewidth=1.6, arrow_length_ratio=0.28)
            end = p - vec if pivot == "tip" else p + vec
            tails.append(end)
            if labels:
                text = f" {units.fmt_display(unit_quantity, mag, 3)} {units.unit(unit_quantity)}"
                ax.text(*end, text, color=INK, fontsize=7.5, zorder=LABEL_Z)

    loads = project.node_loads
    arrows({n: np.array([v.fx, v.fy, v.fz]) for n, v in loads.items()}, "force", 0.22, 0.1, "tip")
    arrows({n: np.array([v.mx, v.my, v.mz]) for n, v in loads.items()}, "moment", 0.18, 0.08,
           "tail", double=True)

    lines = {}
    for mid, load in project.member_loads.items():
        w = np.array([load.wx, load.wy, load.wz])
        if load.axes == "local":
            w = project.member_axes(mid).T @ w
        lines[mid] = w
    peak = max((np.linalg.norm(w) for w in lines.values()), default=0.0)
    for mid, w in lines.items():
        m = project.members[mid]
        p1, p2 = (np.asarray(project.nodes[n], dtype=float) for n in (m.start, m.end))
        mag = np.linalg.norm(w)
        if mag == 0:
            continue
        vec = w / mag * size * (0.06 + 0.06 * mag / peak)
        for t in np.linspace(0.0, 1.0, 7):
            ax.quiver(*(p1 + (p2 - p1) * t), *vec, pivot="tip", color=LOAD, linewidth=1.0,
                      arrow_length_ratio=0.3)
        ax.plot(*np.array([p1 - vec, p2 - vec]).T, color=LOAD, linewidth=1.0)
        tails += [p1 - vec, p2 - vec]
        if labels:
            ax.text(*((p1 + p2) / 2 - vec), f" {units.fmt_display('line_load', mag, 3)} kN/m",
                    color=INK, fontsize=7.5, zorder=LABEL_Z)
    return tails


def _legend(ax, kinds):
    handles = []
    if "members" in kinds:
        handles.append(Line2D([], [], color=MEMBER, linewidth=2, label="Members"))
    if "supports" in kinds:
        handles.append(Line2D([], [], color=SUPPORT, marker="s", linewidth=0, markersize=7,
                              markeredgecolor=SURFACE, label="Supports"))
    if "loads" in kinds:
        handles.append(Line2D([], [], color=LOAD, linewidth=1.6, marker=">", markersize=5,
                              label="Loads"))
    if len(handles) >= 2:  # one row along the top, clear of the drawing
        ax.figure.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.01, 0.995),
                         ncol=len(handles), frameon=False, fontsize=8, labelcolor=INK,
                         handlelength=1.8, columnspacing=1.6)


def draw_model(fig, project, view, labels=True, highlight=None):
    """The model as entered: members, nodes, supports and loads.

    ``highlight`` is ("node", id), ("member", id) or ("members", ids) for the
    item selected in the input tables.
    """
    ax = _axes(fig)
    if not project.nodes:
        ax.set_axis_off()
        fig.text(0.5, 0.5, "Add nodes and members to see the model here,\n"
                 "or open one from File ▸ New from example.",
                 ha="center", va="center", color=INK_2, fontsize=10)
        return ax
    positions = {n: np.asarray(p, dtype=float) for n, p in project.nodes.items()}
    pts = np.array(list(positions.values()))
    size = span(pts)
    kinds = set()
    if project.members:
        segments = [(positions[m.start], positions[m.end]) for m in project.members.values()]
        ax.add_collection3d(Line3DCollection(segments, colors=MEMBER, linewidths=2.0))
        kinds.add("members")
    ax.scatter(pts[:, 0], pts[:, 1], pts[:, 2], s=12, color=INK, depthshade=False)
    if project.supports:
        _draw_supports(ax, project, positions)
        kinds.add("supports")
    tails = _draw_loads(ax, project, positions, size, labels)
    if tails:
        kinds.add("loads")

    if highlight is not None:
        kind, key = highlight
        mids = [key] if kind == "member" else list(key) if kind == "members" else []
        segments = [(positions[project.members[k].start], positions[project.members[k].end])
                    for k in mids if k in project.members]
        if segments:
            ax.add_collection3d(Line3DCollection(segments, colors=INK, linewidths=4.0))
        if kind == "node" and key in positions:
            ax.scatter(*positions[key], s=200, facecolors="none", edgecolors=INK, linewidths=2.0,
                       depthshade=False)

    if labels:  # a high zorder keeps labels above the depth-sorted lines
        for n, p in positions.items():
            ax.text(*p, f"  {n}", color=INK, fontsize=8, zorder=LABEL_Z)
        for mid, m in project.members.items():
            ax.text(*((positions[m.start] + positions[m.end]) / 2), str(mid), color=INK,
                    fontsize=8, ha="center", va="center", zorder=LABEL_Z,
                    bbox={"boxstyle": "round,pad=0.25", "fc": SURFACE, "ec": MEMBER, "lw": 0.8})
    _legend(ax, kinds)
    _frame(ax, list(pts) + tails, view)
    return ax


def _colorbar(fig, ax, norm, label, view):
    # A 3D view draws axis labels between the box and the bar, so it needs more room.
    pad = 0.03 if _depth_axis(view) else 0.1
    bar = fig.colorbar(ScalarMappable(norm=norm, cmap=RAMP), ax=ax, shrink=0.55, pad=pad,
                       fraction=0.08, aspect=28)
    bar.set_label(label, color=INK_2)
    bar.outline.set_edgecolor(AXIS)
    bar.ax.tick_params(colors=INK_2, labelsize=8)


def draw_shape(fig, project, mesh, vectors, view, title, scale, label, factor):
    """A deflected or mode shape over the original position.

    ``vectors`` maps analysis nodes to their six movements. Movements are drawn
    ``scale`` times larger than life, and the colour bar shows each movement's
    size times ``factor`` (1000 for millimetres).
    """
    ax = _axes(fig)
    original, moved, values, pts = [], [], [], []
    for chain in mesh.chains.values():
        base = np.array([mesh.model.nodes[n] for n in chain])
        move = np.array([vectors[n][:3] for n in chain])
        size = np.linalg.norm(move, axis=1) * factor
        shifted = base + scale * move
        original.append(base[[0, -1]])
        moved += [shifted[i:i + 2] for i in range(len(chain) - 1)]
        values += [0.5 * (size[i] + size[i + 1]) for i in range(len(chain) - 1)]
        pts += list(base) + list(shifted)
    ax.add_collection3d(Line3DCollection(original, colors=AXIS, linewidths=1.0))
    norm = Normalize(0.0, max(values) or 1.0)
    lines = Line3DCollection(moved, cmap=RAMP, norm=norm, linewidths=2.6)
    lines.set_array(np.asarray(values))
    ax.add_collection3d(lines)
    positions = {n: mesh.model.nodes[n] for n in mesh.nodes}
    _draw_supports(ax, project, positions)
    _colorbar(fig, ax, norm, label, view)
    ax.set_title(f"{title}\nGrey lines: original position", loc="left", fontsize=9.5, color=INK)
    _frame(ax, pts, view)
    return ax


def draw_stress(fig, project, mesh, static, view):
    """Members coloured by the peak extreme-fiber stress along them."""
    ax = _axes(fig)
    segments, values, plain, pts = [], [], [], []
    for mid, chain in mesh.chains.items():
        base = np.array([mesh.model.nodes[n] for n in chain])
        pts += list(base)
        peaks = static.peak_stress.get(mid)
        if peaks is None:
            plain.append(base[[0, -1]])
            continue
        segments += [base[i:i + 2] for i in range(len(chain) - 1)]
        values += [units.to_display("stress", v) for v in peaks]
    title = "Peak normal stress along each member"
    if plain:
        ax.add_collection3d(Line3DCollection(plain, colors=AXIS, linewidths=2.0))
        title += "\nGrey members have no cy and cz on their section, so no stress."
    if segments:
        norm = Normalize(0.0, max(values) or 1.0)
        lines = Line3DCollection(segments, cmap=RAMP, norm=norm, linewidths=3.0)
        lines.set_array(np.asarray(values))
        ax.add_collection3d(lines)
        _colorbar(fig, ax, norm, "Stress (MPa)", view)
    _draw_supports(ax, project, {n: mesh.model.nodes[n] for n in mesh.nodes})
    ax.set_title(title, loc="left", fontsize=9.5, color=INK)
    _frame(ax, pts, view)
    return ax

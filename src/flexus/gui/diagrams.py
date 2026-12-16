"""Member diagrams: the internal forces along one member, drawn on a matplotlib Figure.

Only 2D drawing: no mplot3d, which the 3D view's plots need, and no pyplot. So a window
with any toolkit can show them on its own matplotlib canvas. apply_style, the style of
every figure, and draw_message, for a figure with nothing to show, are here for the same
reason.
"""

from __future__ import annotations

from dataclasses import dataclass

import matplotlib
import numpy as np
from matplotlib import font_manager

from ..core import units
from .palette import AXIS, GRID, INK, INK_2, MEMBER, SURFACE

#: Member diagram panels: (result key, title, unit quantity).
QUANTITIES = (
    ("N", "Axial N", "force"),
    ("Vy", "Shear Vy", "force"),
    ("Vz", "Shear Vz", "force"),
    ("T", "Torsion T", "moment"),
    ("My", "Moment My", "moment"),
    ("Mz", "Moment Mz", "moment"),
)


@dataclass
class Readout:
    """What the diagram hover readout needs for one panel."""

    x: np.ndarray
    y: np.ndarray
    unit: str
    line: object
    text: object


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


def draw_message(fig, text):
    fig.clear()
    fig.text(0.5, 0.5, text, ha="center", va="center", color=INK_2, fontsize=10)


def draw_diagrams(fig, diagram, title, xlabel):
    """Six panels of internal forces along one member. Returns hover readouts by axes."""
    fig.clear()
    axes = fig.subplots(2, 3, sharex=True)
    x = diagram["x"]
    readouts = {}
    for ax, (key, name, quantity) in zip(axes.flat, QUANTITIES, strict=True):
        y = units.to_display(quantity, np.asarray(diagram[key], dtype=float))
        ref = np.abs(y).max()
        y = np.where(np.abs(y) < 1e-8 * ref, 0.0, y) if ref > 0 else np.zeros_like(y)
        unit = units.unit(quantity)
        ax.axhline(0.0, color=AXIS, linewidth=0.8)
        ax.fill_between(x, y, 0.0, color=MEMBER, alpha=0.14, linewidth=0)
        ax.plot(x, y, color=MEMBER, linewidth=2.0)
        ax.set_title(f"{name} ({unit})", loc="left", fontsize=9, color=INK)
        ax.grid(True, axis="y")
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(AXIS)
        ax.tick_params(colors=INK_2, labelsize=8)
        if ref > 0:
            i = int(np.argmax(np.abs(y)))
            up = y[i] >= 0
            where = (x[i] - x[0]) / ((x[-1] - x[0]) or 1.0)
            align = "left" if where < 0.15 else "right" if where > 0.85 else "center"
            ax.annotate(units.fmt(y[i]), (x[i], y[i]), xytext=(0, 5 if up else -5),
                        textcoords="offset points", ha=align, va="bottom" if up else "top",
                        fontsize=8, color=INK)
            low, high = min(y.min(), 0.0), max(y.max(), 0.0)
            pad = 0.22 * (high - low)
            ax.set_ylim(low - pad, high + pad)
        else:
            ax.set_ylim(-1.0, 1.0)
            ax.set_yticks([0.0])
            ax.text(0.5, 0.62, "Zero along the member", transform=ax.transAxes, ha="center",
                    va="center", fontsize=8, color=INK_2)
        line = ax.axvline(x[0], color=INK_2, linewidth=0.8, visible=False)
        text = ax.text(0.98, 0.96, "", transform=ax.transAxes, ha="right", va="top", fontsize=8,
                       color=INK, visible=False,
                       bbox={"boxstyle": "round,pad=0.3", "fc": SURFACE, "ec": GRID})
        readouts[ax] = Readout(x, y, unit, line, text)
    fig.suptitle(title, x=0.01, ha="left", fontsize=10, color=INK)
    fig.supxlabel(xlabel, fontsize=9, color=INK_2)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.88, bottom=0.12, hspace=0.36, wspace=0.3)
    return readouts


def hover(readouts, x, axes):
    """Show the readout of the panel ``axes`` at ``x`` along the member, and hide the others.

    ``readouts`` is what draw_diagrams returned. ``axes`` and ``x`` are None when the pointer
    is over no panel. Returns whether anything changed, so the window knows to redraw.
    """
    changed = False
    for ax, ro in readouts.items():
        active = ax is axes and x is not None
        if active:
            y = float(np.interp(x, ro.x, ro.y))
            ro.line.set_xdata([x, x])
            ro.text.set_text(f"x = {units.fmt(x, 3)} m\n{units.fmt(y)} {ro.unit}")
        if active or ro.line.get_visible():
            ro.line.set_visible(active)
            ro.text.set_visible(active)
            changed = True
    return changed

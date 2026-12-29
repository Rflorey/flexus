"""The bottom panel's Plot tab, drawn to the Diagrams mockup: a title line (what is plotted, the
span it covers, and chips that say what its colours and lines mean), and under it one figure, the
force along the selected member in two stacked panels that share x, or a modal or buckling
study's modes. Nothing at all is drawn but a muted line that says what to do, while there is
nothing to plot. Under an envelope of load combinations it is the Envelope mockup's: each panel
has the largest values solid and the smallest dashed, and the largest and the smallest of all
are marked with the combination that gives each.

The figure is drawn by matplotlib behind PlotBackend, a small interface (render and save), so
another library can take its place: MplBackend draws with matplotlib's Agg alone, no pyplot and
no window of its own, in the look's colours and bundled fonts, and loads matplotlib only when a
plot is first drawn, which is only while the tab shows. PlotCanvas puts what it draws in the tab,
with the playhead the pointer and the arrow keys move.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass, replace

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget

from ...app import diagrams, plots
from .. import themes
from . import icons
from .chrome import Themed, draw_text, laid_out_width, text_width
from .look import paint_box, snapped, unhinted

#: The mockups' figure, in px: the room left of the panels for the axis' numbers, right of
#: them, above the first, between the two, the height of the first, of the second, and under
#: the last for its ticks and numbers and for the axis' title. A figure taller than FIGURE
#: gives the panels the extra, two thirds to the first.
LEFT, RIGHT, TOP, GAP, FIRST, SECOND, FOOT = 56, 12, 12, 10, 60, 30, 38
FIGURE = TOP + FIRST + GAP + SECOND + FOOT  # 150, the mockups'
#: Where the axis' numbers and its title stand under the last panel (baselines), the ticks'
#: length, and how far the y numbers stand left of the axis.
NUMBERS, TITLE, TICK, Y_GAP = 16, 34, 4, 8
#: How opaque the fill under a diagram is, as the mockups': 0.26.
FILL = 0.26
#: The least a figure is drawn: narrower or lower, it only gets cut.
LEAST = QSize(160, 70)
#: How small the mockup's drawing is scaled to fit a narrow figure, at the least: its text stays
#: readable there, and the x axis takes the narrowness.
READABLE = 0.85
#: The room the title line keeps: its height, and between its rows.
TITLE_ROW, ROW_GAP, CHIP_H = 24, 6, 22
#: The room between the title and the span after it, in px.
TITLE_GAP = 10
#: The loop before the note of a plot of results that are out of date: its size and the gap.
NOTE_ICON, NOTE_GAP = 14, 6
#: How the sub-script drops, as a share of the text's size, and how large it is.
SUB_DROP, SUB_SIZE = 0.34, 0.75
#: The mockup's x chip, in px wide.
CHIP_WIDTH = 37
#: An envelope's largest curve, solid, and its smallest, dashed, as the chips and the figure draw
#: them: the dash's length and the gap after it, in px. The strip's band is this opaque.
SOLID, DASHED, DASH, BAND = "solid", "dashed", (6, 3), 0.10


# ---- what is drawn: geometry ------------------------------------------------------------------

@dataclass(frozen=True)
class Layout:
    """Where the parts of a figure are, in px from its top left: the plot's x range ``x_lo`` to
    ``x_hi`` runs from ``left`` to ``right``, and each panel from its ``top`` to its ``bottom``
    ((top, bottom) each); ``foot`` is the last panel's bottom, where the axis is. ``s`` is the
    scale the mockup's 820 by 150 drawing is drawn at, which sizes its text and offsets: 1 where
    there is room, as an SVG scaled to fit is smaller, but not below READABLE."""

    width: float
    height: float
    x_lo: float
    x_hi: float
    panels: tuple
    s: float = 1.0
    left: float = LEFT
    right: float = 0.0

    @property
    def foot(self):
        return self.panels[-1][1]

    def px(self, x):
        """Where ``x``, in the plot's units, is along the figure."""
        return self.left + (x - self.x_lo) / (self.x_hi - self.x_lo) * (self.right - self.left)

    def at(self, px):
        """The plot's x at ``px`` along the figure."""
        return self.x_lo + (px - self.left) / (self.right - self.left) * (self.x_hi - self.x_lo)

    def inside(self, px, py):
        return self.left <= px <= self.right and self.panels[0][0] <= py <= self.foot


def layout_for(plot, width, height, meet=False):
    """The Layout of ``plot`` in a figure ``width`` by ``height`` px. As an SVG whose viewBox is
    the mockups' 820 by 150 and is scaled to fit and centred, the drawing is scaled by the
    least of width / 820 and height / 150, but not above 1, so the text doesn't grow, nor below
    READABLE, so it stays readable; and the x axis alone stretches to a wider figure, where the
    mockup, whose svg keeps its aspect ratio, leaves the sides empty, as ``meet`` does. Height
    over 150 goes to the panels, two thirds to the first."""
    s = min(1.0, max(READABLE, min(width / 820.0, height / FIGURE)))
    s = min(s, height / FIGURE)
    extra = max(0.0, height - FIGURE)
    oy = (height - (FIGURE * s + extra)) / 2
    top = oy + TOP * s
    if isinstance(plot, plots.MemberPlot):
        x_lo, x_hi = 0.0, plot.length or 1.0
    else:
        x_lo, x_hi = 0.5, len(plot.values) + 0.5
    if isinstance(plot, plots.MemberPlot) and plot.strip is not None:
        first, second = FIRST * s + extra * 2 / 3, SECOND * s + extra / 3
        panels = ((top, top + first), (top + first + GAP * s, top + first + GAP * s + second))
    else:
        panels = ((top, top + (FIRST + GAP + SECOND) * s + extra),)
    margin = max(0.0, (width - 820 * s) / 2) if meet else 0.0
    return Layout(width, height, x_lo, x_hi, panels, s, margin + LEFT * s,
                  width - margin - RIGHT * s)


# ---- the backend interface ----------------------------------------------------------------------

class PlotBackend:
    """What the Plot tab draws with. ``render`` gives the figure of ``plot`` (a flexus.app.plots
    MemberPlot or ModePlot) in ``look``, ``width`` by ``height`` px at ``ratio`` device px to
    the px, with the playhead at ``at`` (x in the plot's units, or None for none) reading the
    strip's value as well as the top panel's if ``both``, as it always does an envelope's, and
    the figure kept to the mockup's 820 px if ``meet``, as a QImage with its device pixel ratio
    set; ``save`` writes it to ``path`` as PNG or SVG, with a title line over it."""

    def render(self, plot, look, width, height, ratio, at, both=True, meet=False):
        raise NotImplementedError  # pragma: no cover - interface

    def save(self, plot, look, path, width, height, at):
        raise NotImplementedError  # pragma: no cover - interface


@functools.cache
def font_path(family, weight):
    """The bundled font file of ``family`` at the weight nearest ``weight``."""
    best, gap = None, None
    for entry in themes.fonts():
        if entry["family"] != family:
            continue
        low, high = entry["weights"][0], entry["weights"][-1]
        distance = 0 if low <= weight <= high else min(abs(weight - low), abs(weight - high))
        if gap is None or distance < gap:
            best, gap = entry, distance
    return str(themes.font_file(best["file"]))


def minus(text):
    """``text`` with its hyphen-minus a true minus sign, as the mockups' axes have it."""
    return text.replace("-", "−")


def axis_number(value):
    """An axis' number as the mockups write it: "−6", "0", "2.5"."""
    return minus(f"{value:g}") if abs(value) > 1e-12 else "0"


def tick_label(value, step):
    """A distance along the member as the axis writes it: "0", then "0.5", "1.0", "1.5"."""
    if abs(value) < 1e-12:
        return "0"
    word = f"{step:g}"
    return f"{value:.{len(word.split('.')[1]) if '.' in word else 0}f}"


class MplBackend(PlotBackend):
    """Draws a plot with matplotlib (Agg), in a figure of one axes that covers it, in px, with
    y down, so every line and text stands where the mockup puts it. matplotlib is loaded when
    the first figure is drawn."""

    def __init__(self, blit=True):
        self._mpl = None
        #: Whether a figure is drawn but for the playhead (and the words of an envelope's that
        #: make room for it) once, and those alone drawn on a copy of it each time it moves;
        #: else every move draws the whole figure.
        self.blit = blit
        self._base = None
        self.drawn = 0  # how many whole figures were drawn, for tests

    def _modules(self):
        if self._mpl is None:
            import matplotlib
            from matplotlib import patches, patheffects
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from matplotlib.figure import Figure
            from matplotlib.font_manager import FontProperties

            self._mpl = (matplotlib, Figure, FigureCanvasAgg, patches, patheffects,
                         FontProperties)
        return self._mpl

    def render(self, plot, look, width, height, ratio, at, both=True, meet=False):
        if self.blit:
            canvas = self._blitted(plot, look, width, height, ratio, at, both, meet)
        else:
            figure, canvas = self._figure(plot, look, width, height, ratio, at, solid=False,
                                          both=both, meet=meet)
            canvas.draw()
            self.drawn += 1
        pixels, (w, h) = canvas.buffer_rgba(), canvas.get_width_height()
        image = QImage(bytes(pixels), w, h, QImage.Format.Format_RGBA8888).copy()
        image.setDevicePixelRatio(ratio)
        return image

    def _blitted(self, plot, look, width, height, ratio, at, both, meet):
        """The canvas of ``plot`` with its playhead at ``at``: the figure without the playhead
        is drawn once and kept, for the plot, size, look and ratio, and each move restores it
        and draws only the playhead, its dot, ring, readout and chip, as a full draw would
        have them, on top."""
        key = (plot.identity, look.name, look.color("panel").rgba(), width, height, ratio, meet)
        if self._base is None or self._base[0] != key:
            figure, canvas = self._figure(plot, look, width, height, ratio, None, solid=False,
                                          meet=meet, moving=False)
            paint = canvas.painter
            canvas.draw()
            self.drawn += 1
            self._base = (key, canvas, paint, canvas.copy_from_bbox(figure.bbox))
        _, canvas, paint, background = self._base
        canvas.restore_region(background)
        paint.draw_moving(at, both)
        return canvas

    def save(self, plot, look, path, width, height, at):
        suffix = str(path).rsplit(".", 1)[-1].lower()
        ratio = 2.0 if suffix == "png" else 1.0
        figure, canvas = self._figure(plot, look, width, height, ratio, at, solid=True,
                                      title=True)
        figure.savefig(path, format=suffix, facecolor=figure.get_facecolor())

    # ---- one figure ---------------------------------------------------------------------------
    def _figure(self, plot, look, width, height, ratio, at, solid, title=False, both=True,
                meet=False, moving=True):
        matplotlib, Figure, Canvas, patches, effects, FontProperties = self._modules()
        extra = 34 if title else 0
        w, h = max(round(width * ratio), 1), max(round((height + extra) * ratio), 1)
        dpi = 100.0 * ratio
        figure = Figure(figsize=(w / dpi, h / dpi), dpi=dpi)
        canvas = Canvas(figure)
        paint = _Painter(self, look, ratio, figure, w / ratio, h / ratio, extra, solid)
        paint.draw(plot, layout_for(plot, w / ratio, h / ratio - extra, meet), title)
        if moving:
            paint.add_moving(at, both)
        canvas.painter = paint
        return figure, canvas


def _covered(box, taken):
    """Whether ``box``, (x0, y0, x1, y1), meets any of the boxes ``taken``."""
    x0, y0, x1, y1 = box
    return any(x0 < right and left < x1 and y0 < bottom and top < y1
               for left, top, right, bottom in taken)


class _Painter:
    """One figure's drawing: the look's colours and fonts, the device's pixel grid, and the
    parts of a plot, in px. Every size and offset of the mockup's drawing is its px times the
    layout's scale ``s``."""

    def __init__(self, backend, look, ratio, figure, width, height, extra, solid):
        (self.mpl, _, _, self.patches, self.effects, self.Font) = backend._modules()
        self.look, self.ratio, self.fig, self.extra = look, ratio, figure, extra
        self.width, self.height = width, height
        self.s = 1.0
        self.c = {name: self._rgba(look.color(name)) for name in (
            "panel", "border", "faint", "muted", "text", "accent", "onAccent", "diagPos",
            "diagNeg", "diagPosStale", "diagNegStale")}
        #: What the lines and dots, and the words, of a plot are drawn in: the text colour,
        #: or for results that are out of date (draw), faint and muted.
        self.ink = self.words = self.c["text"]
        figure.set_facecolor(self.c["panel"] if solid else (0, 0, 0, 0))
        self.ax = figure.add_axes((0, 0, 1, 1))
        self.ax.set_xlim(0, width)
        self.ax.set_ylim(height - extra, -extra)
        self.ax.axis("off")
        self.ax.set_facecolor((0, 0, 0, 0))
        self.hair = 0.72 / ratio  # a device pixel, in points
        self.r_sm = look.px("rSm")

    @staticmethod
    def _rgba(color):
        return (color.redF(), color.greenF(), color.blueF(), color.alphaF())

    # ---- primitives -----------------------------------------------------------------------
    def snap(self, v):
        """``v`` px put on the middle of the device pixel it falls in, so a one-pixel line is
        one crisp row or column, at any ratio."""
        return (math.floor(v * self.ratio) + 0.5) / self.ratio

    def pt(self, px):
        return px * 0.72

    def font(self, role, px, weight=400):
        family = self.look.theme.families(role)[0]
        return self.Font(fname=font_path(family, weight), size=self.pt(px * self.s))

    def line(self, xs, ys, color, width=1.0, dash=None, cap="butt", clip=None, z=2, alpha=1.0):
        """A line of ``width`` px (one device pixel for 1), dashed as ``dash`` (on, off in px)
        says."""
        lw = self.hair if width == 1.0 else self.pt(width * self.s)
        (artist,) = self.ax.plot(xs, ys, color=color, lw=lw, solid_capstyle=cap,
                                 solid_joinstyle="round", dash_capstyle="butt", zorder=z,
                                 alpha=alpha)
        artist.set_snap(False)  # they are put on the device's pixels here, not by matplotlib
        if dash:  # matplotlib counts a dash in line widths
            artist.set_linestyle((0, (dash[0] * 0.72 / lw, dash[1] * 0.72 / lw)))
        if clip is not None:
            artist.set_clip_path(clip)
        return artist

    def sharp(self, v):
        """The playhead's x: on a device pixel where the screen has more than one to the px, so
        its line is one pixel wide there. At 1 it stays where it is, as the mockup's, which
        Chrome draws across two px where it falls between them."""
        return self.snap(v) if self.ratio != 1.0 else v

    def edge(self, v):
        """``v`` px on the nearest device pixel's edge, as a crisp line's ends are."""
        return math.floor(v * self.ratio + 0.5) / self.ratio

    def hline(self, y, x0, x1, color, z=1):
        y = self.snap(y)
        self.line([self.edge(x0), self.edge(x1)], [y, y], color, z=z)

    def vline(self, x, y0, y1, color, z=1):
        x = self.snap(x)
        self.line([x, x], [self.edge(y0), self.edge(y1)], color, z=z)

    def text(self, x, y, s, role, px, weight, color, ha="left", halo=False, z=6):
        artist = self.ax.text(x, y, s, fontproperties=self.font(role, px, weight), color=color,
                              ha=ha, va="baseline", zorder=z)
        if halo:
            artist.set_path_effects([self.effects.withStroke(
                linewidth=self.pt(3 * self.s), foreground=self.c["panel"])])
        return artist

    def width_of(self, s, role, px, weight=400):
        return text_width(self.look.font(px * self.s, weight, role), s)

    def laid_out(self, s, role, px, weight=400):
        """The width of ``s`` in px as Chrome sets it: unhinted, so not rounded to whole px."""
        size = px * self.s
        return laid_out_width(unhinted(self.look.font(size, weight, role)), s, size)

    def runs(self, x, y, parts, color, halo=True):
        """Texts one after another on a baseline: ``parts`` of (text, size px, weight, role,
        drop px), the room each takes by the look's own font's advance."""
        for t, px, wt, role, drop in parts:
            self.text(x, y + drop * self.s, t, role, px, wt, color, halo=halo)
            x += self.width_of(t, role, px, wt)

    def circle(self, x, y, r, face, edge=None, edge_width=0.0, z=5):
        patch = self.patches.Circle((x, y), r * self.s, facecolor=face, edgecolor=edge or "none",
                                    linewidth=self.pt(edge_width * self.s), zorder=z)
        self.ax.add_patch(patch)
        return patch

    def clip_rect(self, x0, y0, x1, y1):
        return self.patches.Rectangle((x0, y0), x1 - x0, y1 - y0, transform=self.ax.transData)

    # ---- a plot ---------------------------------------------------------------------------------
    def draw(self, plot, lay, title):
        """Everything of ``plot`` but what moves (add_moving)."""
        self.s = lay.s
        self.plot, self.lay = plot, lay
        if plot.stale:  # results out of date: the greyed colours, the lines faint
            self.c = {**self.c, "diagPos": self.c["diagPosStale"],
                      "diagNeg": self.c["diagNegStale"]}
            self.ink, self.words = self.c["faint"], self.c["muted"]
        if title:
            self.heading(plot)
        if isinstance(plot, plots.MemberPlot):
            self.member(plot, lay)
        else:
            self.modes(plot, lay)

    def add_moving(self, at, both):
        """The playhead at ``at``, unless that is None, and what it reads, each as an artist of
        the figure; and an envelope's marks and the names of its panels, but for those that what
        is read would cover, which has two values to each panel."""
        self.both = both
        plot, lay = self.plot, self.lay
        if isinstance(plot, plots.MemberPlot) and plot.combinations:
            taken = [] if at is None else self.both_playhead(plot, lay, at)
            names = [name for panel, span in zip(plot.panels, lay.panels, strict=True)
                     for name in self.names(panel, lay, *span, first=panel is plot.top)]
            self.marks(plot, lay, taken, [box for box, _ in names])
            for box, write in names:
                if not _covered(box, taken):
                    write()
        elif at is not None:
            if isinstance(plot, plots.MemberPlot):
                self.playhead(plot, lay, at, lay.panels)
            else:
                self.mode_playhead(plot, lay, at)

    def draw_moving(self, at, both):
        """Draw the playhead alone, on what is drawn of the figure already, as a full draw
        puts it there: in the same order, the figure's own by their z."""
        ax = self.ax
        before = set(ax.get_children())
        self.add_moving(at, both)
        new = [a for a in ax.get_children() if a not in before]
        try:
            for artist in sorted(new, key=lambda a: a.get_zorder()):  # a stable sort
                ax.draw_artist(artist)
        finally:
            for artist in new:
                artist.remove()

    def heading(self, plot):
        """The title line, plain, over a figure that is saved."""
        self.text(16, -self.extra + 18, plot.title, "ui", 13, 600, self.c["text"])
        self.text(16, -self.extra + 32, plot.caption, "ui", 12, 400, self.c["muted"])

    def frame(self, lay, ticks, labels):
        """The grid, the axes and the x axis' numbers and title."""
        c, s = self.c, lay.s
        for top, bottom in lay.panels:
            for t in ticks:
                self.vline(lay.px(t), top, bottom, c["border"])
        # The axes: left edge and floor of each panel, ticks beyond the foot.
        for top, bottom in lay.panels:
            self.vline(lay.left, top, bottom, c["faint"], z=2)
            self.hline(bottom, lay.left, lay.right, c["faint"], z=2)
        for t in ticks:
            self.vline(lay.px(t), lay.foot, lay.foot + TICK * s, c["faint"], z=2)
        for t, label in zip(ticks, labels, strict=True):
            self.text(lay.px(t), lay.foot + NUMBERS * s, label, "mono", 11, 400, c["muted"],
                      ha="center")

    def axis_title(self, lay, text):
        middle = (lay.left + lay.right) / 2
        self.text(middle, lay.foot + TITLE * lay.s, text, "ui", 11, 400, self.c["muted"],
                  ha="center")

    def x_chip(self, lay, x, text, fixed=True):
        """The playhead's x on the axis, in the accent: the mockup's 37 px wide where the text
        fits in it with 3 px each side, else as wide as that takes. A mode's number, which the
        mockup has no chip for, is as wide as its text takes."""
        c, s = self.c, lay.s
        room = self.width_of(text, "mono", 10.5, 600) + (6 if fixed else 11.8) * s
        wide = max(CHIP_WIDTH * s, room) if fixed else room
        px, r = lay.px(x), self.r_sm * s
        rect = self.patches.FancyBboxPatch(
            (px - wide / 2 + r, lay.foot + 5 * s + r), wide - 2 * r, 15 * s - 2 * r,
            boxstyle=f"round,pad={r},rounding_size={r}", facecolor=c["accent"],
            edgecolor="none", zorder=7)
        self.ax.add_patch(rect)
        self.text(px, lay.foot + NUMBERS * s, text, "mono", 10.5, 600, c["onAccent"],
                  ha="center", z=8)

    def member(self, plot, lay):
        x = plot.x
        step = plots.tick_step(plot.length)
        ticks = np.arange(0.0, plot.length + step * 1e-6, step)
        self.frame(lay, ticks, [tick_label(t, step) for t in ticks])
        self.axis_title(lay, plot.axis_label)
        for panel, (top, bottom) in zip(plot.panels, lay.panels, strict=True):
            self.panel_axes(panel, lay, top, bottom, first=panel is plot.top)
        if plot.combinations:
            for panel, (top, bottom) in zip(plot.panels, lay.panels, strict=True):
                self.band(panel, lay, x, top, bottom)
            return
        for panel, (top, bottom) in zip(plot.panels, lay.panels, strict=True):
            self.curve(panel, lay, x, top, bottom)
        self.ends(plot, lay, lay.panels[0])

    def y_of(self, panel, top, bottom, value):
        middle, half = (top + bottom) / 2, (bottom - top) / 2
        return middle - panel.side * value * half / panel.limit

    def panel_axes(self, panel, lay, top, bottom, first):
        """One panel's horizontal grid and y numbers, and its corner label and direction, but
        an envelope's, which make room for what the playhead reads (add_moving)."""
        c, s = self.c, lay.s
        middle, half = (top + bottom) / 2, (bottom - top) / 2

        def number(y):
            return axis_number((y - middle) / half * panel.limit * -panel.side)

        if panel.zero:
            # A force that is nothing anywhere has no scale to read: the grid, and what it is.
            for y in ((top + k * (bottom - top) / 4 for k in range(5)) if first
                      else (middle,)):
                self.hline(y, lay.left, lay.right, c["border"])
            words = diagrams.ZERO_TEXT if panel.extremes is None else diagrams.ZERO_IN_ALL
            self.text((lay.left + lay.right) / 2, middle + 4 * s, words, "ui", 11, 400,
                      c["muted"], ha="center", halo=True)
        elif first:
            rows = 5 if len(lay.panels) > 1 or panel.fill else 3
            for k in range(rows):
                y = top + k * (bottom - top) / (rows - 1)
                self.hline(y, lay.left, lay.right, c["border"])
                self.hline_tick(y, lay)
                self.text(lay.left - Y_GAP * s, y + 4 * s, number(y), "mono", 11, 400,
                          c["muted"], ha="right")
        else:
            self.hline(middle, lay.left, lay.right, c["border"])
            for y, inset in ((top, 1), (bottom, -1)):
                self.hline_tick(y + inset * s, lay)
                self.text(lay.left - Y_GAP * s, y + inset * s + 4 * s, number(y), "mono", 11,
                          400, c["muted"], ha="right")
        if panel.extremes is None:
            for _box, write in self.names(panel, lay, top, bottom, first):
                write()

    def names(self, panel, lay, top, bottom, first):
        """A panel's corner label and, of the first, its direction: the box each takes, and what
        writes it."""
        c, s = self.c, lay.s
        base, sub, unit = panel.label
        parts = [(base, 11, 400, "ui", 0)]
        if sub:
            parts.append((sub, 8, 400, "ui", 2))
        parts.append((f" ({unit})", 11, 400, "ui", 0))
        corner, left = bottom - 4 * s if first else top + 10 * s, lay.left + 6 * s
        wide = sum(self.width_of(text, role, px, weight) for text, px, weight, role, _ in parts)
        found = [((left, corner - 9 * s, left + wide, corner + 4 * s),
                  lambda: self.runs(left, corner, parts, c["muted"]))]
        if first and panel.fill and panel.force.positive and not panel.zero:
            way = "down" if panel.side < 0 else "up"
            words = f"{panel.force.positive} + ({way})"
            # From the left, where the box ends 4 px short of the frame as the mockup's does, by
            # the width Chrome sets it: matplotlib's own idea of that width is short in some
            # fonts (Drafting's), so a right-aligned label would stand against the frame.
            end, foot = lay.right - 4 * s, bottom - 4 * s
            start = end - self.laid_out(words, "ui", 10.5, 500)
            found.append(((start, foot - 9 * s, end, foot + 4 * s),
                          lambda: self.text(start, foot, words, "ui", 10.5, 500, c["muted"],
                                            halo=True)))
        return found

    def hline_tick(self, y, lay):
        y = self.snap(y)
        self.line([lay.left - TICK * lay.s, lay.left], [y, y], self.c["faint"], z=2)

    def curve(self, panel, lay, x, top, bottom):
        xs = [lay.px(v) for v in x]
        ys = [self.y_of(panel, top, bottom, v) for v in panel.values]
        if panel.zero:
            return
        if not panel.fill:
            self.line(xs, ys, self.ink, width=1.5, cap="round", z=4)
            return
        for colour, clips in self.sides(panel, lay, top, bottom):
            for clip, alpha in clips:
                self.under(xs, ys, (top + bottom) / 2, colour, clip, alpha)
                self.line(xs, ys, colour, width=2, cap="round", clip=clip, z=4, alpha=alpha)

    def under(self, xs, ys, zero, colour, clip, alpha):
        """What is between a curve and the zero line, filled in ``colour`` inside ``clip``."""
        fill = self.patches.Polygon(
            [*zip(xs, ys, strict=True), (xs[-1], zero), (xs[0], zero)], closed=True,
            facecolor=(*colour[:3], FILL * alpha), edgecolor="none", zorder=3)
        self.ax.add_patch(fill)
        fill.set_clip_path(clip)

    def band(self, panel, lay, x, top, bottom):
        """An envelope's curves, the largest solid and the smallest dashed. The top panel's are
        in the colour of the side of the zero line they are on, and what is between that and the
        largest is filled on the positive side, and up to the smallest on the negative, as the
        3D view's diagrams are, so that no place is filled twice; the strip's are plain, with what
        is between the two filled."""
        if panel.zero:
            return
        xs = [lay.px(v) for v in x]
        high, low = ([self.y_of(panel, top, bottom, v) for v in values]
                     for values in panel.curves)
        dash = tuple(v * self.s for v in DASH)
        if not panel.fill:
            self.ax.add_patch(self.patches.Polygon(
                [*zip(xs, high, strict=True), *zip(reversed(xs), reversed(low), strict=True)],
                closed=True, facecolor=(*self.ink[:3], BAND), edgecolor="none", zorder=3))
            self.line(xs, high, self.ink, width=1.5, z=4)
            self.line(xs, low, self.ink, width=1.5, dash=dash, z=4)
            return
        sides = self.sides(panel, lay, top, bottom)
        for (colour, clips), furthest in zip(sides, (high, low), strict=True):
            for clip, alpha in clips:
                self.under(xs, furthest, (top + bottom) / 2, colour, clip, alpha)
                self.line(xs, high, colour, width=2, clip=clip, z=4, alpha=alpha)
                self.line(xs, low, colour, width=2, dash=dash, clip=clip, z=4, alpha=alpha)

    def sides(self, panel, lay, top, bottom):
        """The two sides of a panel's zero line, that of the positive values first: the colour
        of each, and what to draw there is clipped to, [(clip, alpha)]."""
        # Positive values are on one side of the zero line and negative on the other: each in
        # its colour, as the mockup clips one curve twice. Chrome clips with an antialiased
        # edge, so the row of device pixels the zero line is in has each colour in the share
        # of the row it covers: whole rows are clipped, and that row is drawn once more in each
        # colour, at its share.
        c, zero = self.c, (top + bottom) / 2
        ratio, extra = self.ratio, self.extra
        row = math.floor((zero + extra) * ratio)
        edge0, edge1 = row / ratio - extra, (row + 1) / ratio - extra
        above_share = (zero + extra) * ratio - row  # of that row, the part above the line
        regions = {"above": (self.clip_rect(lay.left, top - 1, lay.right, edge0), above_share),
                   "below": (self.clip_rect(lay.left, edge1, lay.right, bottom + 1),
                             1 - above_share)}
        row_clip = self.clip_rect(lay.left, edge0, lay.right, edge1)
        positive_below = panel.side < 0
        sides = []
        for colour, where in ((c["diagPos"], "below" if positive_below else "above"),
                              (c["diagNeg"], "above" if positive_below else "below")):
            clip, share = regions[where]
            sides.append((colour, [(clip, 1.0), (row_clip, share)]))
        return sides

    def ends(self, plot, lay, span):
        """A dot at each end of the top panel's curve, in its sign's colour."""
        c = self.c
        for i in (0, -1):
            value = plot.top.values[i]
            if value == 0:
                continue
            y = self.y_of(plot.top, *span, value)
            self.circle(lay.px(plot.x[i]), y, 3, c["diagPos" if value > 0 else "diagNeg"],
                        c["panel"], 1.5)

    def playhead(self, plot, lay, at, spans):
        c, s = self.c, lay.s
        px = self.sharp(lay.px(at))
        self.line([px, px], [lay.panels[0][0], lay.foot], c["accent"], dash=(2 * s, 3 * s), z=6)
        for (panel, value), (top, bottom) in zip(plot.readings(at), spans, strict=True):
            if not (panel.fill or self.both) or panel.zero:
                continue
            y = self.y_of(panel, top, bottom, value)
            if panel.fill:
                tone = c["diagPos" if value >= 0 else "diagNeg"]
                self.circle(px, y, 5.5, c["panel"], tone, 2, z=7)
                self.circle(px, y, 2.2, tone, z=8)
                weight, ink, lift = 600, self.words, 10
            else:
                self.circle(px, y, 3, self.ink, c["panel"], 1.5, z=7)
                weight, ink, lift = 500, c["muted"], 6
            text = f"{diagrams.signed(value)} {panel.unit}"
            wide = self.width_of(text, "mono", 10.5, weight)
            right = px + 10 * s + wide > lay.right
            # Over the point where there is room for it, else under.
            baseline = y - lift * s if y - lift * s - 9 * s > top else y + (lift + 8) * s
            self.text(px - 10 * s if right else px + 10 * s, baseline, text, "mono", 10.5,
                      weight, ink, ha="right" if right else "left", halo=True, z=8)
        self.x_chip(lay, at, f"{at:.2f}")

    def marks(self, plot, lay, taken, names):
        """The largest and the smallest value along the member under an envelope, each a ring on
        its curve with the value and the combination that gives it, where they aren't covered by
        what the playhead reads, whose boxes are ``taken``. They keep off the panels'
        ``names``, a little further from the point if they must, if there is room."""
        held, span = [], lay.panels[0]
        for _word, x, value, name in plot.marks:
            px, y = lay.px(x), self.y_of(plot.top, *span, value)
            text = f"{diagrams.signed(value)} {plot.top.unit} · {name}"
            place = (self.beside(px, y, text, 600, lay, span, held + names, 9, 9)
                     or self.beside(px, y, text, 600, lay, span, held + names, 9, 13)
                     or self.beside(px, y, text, 600, lay, span, held, 9, 9))
            if place is not None:
                held.append(place[0])
            r = 5.5 * lay.s
            if _covered((px - r, y - r, px + r, y + r), taken):
                continue
            tone = self.c["diagPos" if value > 0 else "diagNeg"]
            self.circle(px, y, 4.5, self.c["panel"], tone, 2, z=7)
            self.circle(px, y, 1.8, tone, z=8)
            if place is not None and not _covered(place[0], taken):
                place[1](self.words)

    def both_playhead(self, plot, lay, at):
        """The playhead over an envelope at ``at``: in each panel the largest and the smallest
        value there, each with the combination that gives it. Returns the boxes they take."""
        c, s = self.c, lay.s
        px = self.sharp(lay.px(at))
        self.line([px, px], [lay.panels[0][0], lay.foot], c["accent"], dash=(2 * s, 3 * s), z=6)
        taken = []
        for (panel, readings), span in zip(plot.both_readings(at), lay.panels, strict=True):
            if panel.zero:
                continue
            points = [(self.y_of(panel, *span, value), value, name) for value, name in readings]
            r = (6.5 if panel.fill else 3.75) * s
            taken += [(px - r, y - r, px + r, y + r) for y, _, _ in points]
            for y, value, name in points:
                if panel.fill:
                    tone = c["diagPos" if value >= 0 else "diagNeg"]
                    self.circle(px, y, 5.5, c["panel"], tone, 2, z=7)
                    self.circle(px, y, 2.2, tone, z=8)
                    weight, ink, lift = 600, self.words, 10
                else:
                    self.circle(px, y, 3, self.ink, c["panel"], 1.5, z=7)
                    weight, ink, lift = 500, c["muted"], 6
                # The upper of the two is said over its point and the lower under it.
                ways = ("over", "beside", "under")
                place = self.beside(px, y, f"{diagrams.signed(value)} {panel.unit} · {name}",
                                    weight, lay, span, taken, 10, lift,
                                    ways if y == min(points)[0] else ways[::-1])
                if place is not None:
                    taken.append(place[0])
                    place[1](ink)
        self.x_chip(lay, at, f"{at:.2f}")
        return taken

    def beside(self, x, y, text, weight, lay, span, taken, gap, lift,
               ways=("over", "beside", "under")):
        """Where to write ``text`` by the point (x, y) of the panel that ``span`` is the top and
        bottom of: ``lift`` px over or under it, or beside it, as the first of ``ways`` says that
        keeps it in the panel and off the boxes ``taken``, and ``gap`` px to its right, or to its
        left where the plot ends. The box it takes, and what writes it, in a colour; or None
        where there is no room."""
        s, (top, bottom) = lay.s, span
        wide = self.laid_out(text, "mono", 10.5, weight)
        below = {"over": -lift * s, "beside": 4 * s, "under": (lift + 8) * s}
        for way in ways:
            baseline = y + below[way]
            above, foot = baseline - 9 * s, baseline + 2 * s
            if above < top - 4 * s or foot > bottom + 4 * s:
                continue
            for start in (x + gap * s, x - gap * s - wide):
                box = (start, above, start + wide, foot)
                if start >= lay.left and box[2] <= lay.right and not _covered(box, taken):
                    # From its left on either side, as matplotlib's idea of its width is short (see
                    # names), and against its right it would run into the point.
                    return box, functools.partial(self.text, start, baseline, text, "mono", 10.5,
                                                  weight, halo=True, z=8)
        return None

    # ---- the modes ------------------------------------------------------------------------------
    def modes(self, plot, lay):
        c, s = self.c, lay.s
        n = len(plot.values)
        top, bottom = lay.panels[0]
        step = 1 if n <= 12 else int(max(1, plots.tick_step(n, 10)))
        ticks = np.arange(1, n + 1, step, dtype=float)
        self.frame(lay, ticks, [f"{int(t)}" for t in ticks])
        self.axis_title(lay, plot.axis_label)
        limit = self.mode_limit(plot)
        rows = 5
        for k in range(rows):
            y = bottom - k * (bottom - top) / (rows - 1)
            self.hline(y, lay.left, lay.right, c["border"])
            self.hline_tick(y, lay)
            self.text(lay.left - Y_GAP * s, y + 4 * s, axis_number(limit * k / (rows - 1)),
                      "mono", 11, 400, c["muted"], ha="right")
        words = plot.quantity + (f" ({plot.unit})" if plot.unit else "")
        self.text(lay.left + 6 * s, top + 10 * s, words, "ui", 11, 400, c["muted"], halo=True)
        for k, v in enumerate(plot.values):
            x = lay.px(k + 1)
            y = bottom - v / limit * (bottom - top)
            self.line([x, x], [bottom, y], c["accent"], width=2, cap="round", z=4)
            self.circle(x, y, 3.5, c["accent"], c["panel"], 1.5, z=5)

    def mode_limit(self, plot):
        return plots.axis_limit(float(plot.values.max()), 2, plots.HEADROOM)

    def mode_playhead(self, plot, lay, at):
        c, s = self.c, lay.s
        top, bottom = lay.panels[0]
        limit = self.mode_limit(plot)
        px = self.sharp(lay.px(at))
        self.line([px, px], [top, lay.foot], c["accent"], dash=(2 * s, 3 * s), z=6)
        value = plot.values[int(round(at)) - 1]
        y = bottom - value / limit * (bottom - top)
        self.circle(px, y, 5.5, c["panel"], c["accent"], 2, z=7)
        self.circle(px, y, 2.2, c["accent"], z=8)
        text = f"{diagrams.signed(float(value))}" + (f" {plot.unit}" if plot.unit else "")
        wide = self.width_of(text, "mono", 10.5, 600)
        right = px + 10 * s + wide > lay.right
        self.text(px - 10 * s if right else px + 10 * s, max(y - 10 * s, top + 10 * s), text,
                  "mono", 10.5, 600, self.words, ha="right" if right else "left",
                  halo=True, z=8)
        self.x_chip(lay, at, f"{int(round(at))}", fixed=False)


# ---- the title line ----------------------------------------------------------------------

class PlotHeader(Themed, QWidget):
    """The title line over the figure, as the mockup's: the title in the heading font, 13 px
    heavy, with the force's letter set below the line; the span in muted small text, 10 px on;
    and at the right the legend's chips, each 22 px high with a glyph, in the plot's colours.
    Where they don't all fit in one row, the chips take a row of their own, 6 px below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.plot = None
        self.setFixedHeight(TITLE_ROW)
        self.setAccessibleName("Plot title")

    def set_plot(self, plot):
        self.plot = plot
        self._fit()
        self.update()

    def restyle(self):
        self._fit()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    # ---- what is said ---------------------------------------------------------------------
    def title_parts(self):
        """The title as runs: (text, size px, weight, drop px)."""
        plot = self.plot
        if isinstance(plot, plots.MemberPlot):
            force = plot.top.force
            parts = [(force.title, 13, 600, 0)]
            if force.sub:
                parts.append((force.sub, 13 * SUB_SIZE, 600, 13 * SUB_DROP))
            parts.append((f" along {plot.member}", 13, 600, 0))
            return parts
        return [(plot.title, 13, 600, 0)]

    def chips(self):
        """The legend's chips: [(glyph, [item])], the glyph a colour's token, for a line in it
        with a dot, or SOLID or DASHED, for an envelope's curve; an item is the pieces of one
        span, [(text, tone, is a sub-script)], and the items stand 6 px apart."""
        plot = self.plot
        if isinstance(plot, plots.MemberPlot):
            force = plot.top.force
            tone = "muted" if plot.stale else "text"
            if plot.combinations:
                return [(SOLID, [[("Largest", tone, False)]]),
                        (DASHED, [[("Smallest", tone, False)]])]
            chips = [("diagPosStale" if plot.stale else "diagPos",
                      [[(f"{force.positive} +", tone, False)]]),
                     ("diagNegStale" if plot.stale else "diagNeg",
                      [[(f"{force.negative} −", tone, False)]])]
            if plot.strip is not None:
                base, sub, unit = plot.strip.label
                name = [(base, tone, False)] + ([(sub, tone, True)] if sub else [])
                chips.append(("faint" if plot.stale else "text",
                              [name, [(unit, "muted", False)]]))
            return chips
        return [("muted" if plot.stale else "accent",
                 [[(plot.quantity, "muted" if plot.stale else "text", False)]])]

    def _metrics(self):
        look = self.look
        title_w = sum(laid_out_width(unhinted(look.font(px, wt, "head")), t, px)
                      for t, px, wt, _ in self.title_parts())
        sub_w = laid_out_width(unhinted(look.font("fsSm", 400)), self._span(), look.px("fsSm"))
        if self.plot.stale:
            sub_w += NOTE_ICON + NOTE_GAP
        chips = [self._chip_width(chip) for chip in self.chips()]
        return TITLE_GAP, title_w, sub_w, chips

    def _span(self):
        """What the line says after the title: the plot's span, or for results that are out of
        date, the note that says so."""
        return plots.STALE_NOTE if self.plot.stale else self.plot.subtitle

    def _piece_width(self, text, sub):
        size = 12 * SUB_SIZE if sub else "fsSm"
        return laid_out_width(unhinted(self.look.font(size, 400)), text, self.look.px(size))

    def _chip_width(self, chip):
        _, items = chip
        words = sum(self._piece_width(t, sub) for item in items for t, _tone, sub in item)
        # border, padding, the glyph, and the gap before the glyph's words and between spans
        return 1 + 8 + 18 + 6 * len(items) + words + 8 + 1

    def _rows(self, width=None):
        """How many rows the line takes in ``width`` px, or in its own."""
        if self.plot is None:
            return 1
        gap, title_w, sub_w, chips = self._metrics()
        need = title_w + gap + sub_w + (gap + sum(chips) + 6 * max(len(chips) - 1, 0)
                                        if chips else 0)
        return 1 if need <= (self.width() if width is None else width) else 2

    def height_in(self, width):
        """How high the line is in ``width`` px."""
        return TITLE_ROW if self._rows(width) == 1 else TITLE_ROW + ROW_GAP + CHIP_H

    def _fit(self):
        if self.plot is None:
            return
        height = self.height_in(self.width())
        if self.height() != height:
            self.setFixedHeight(height)

    # ---- painting ----------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        if self.plot is None:
            return
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 0.0
        baseline = look.baseline(3, 18, 13, "head")
        for text, px, weight, drop in self.title_parts():
            font = unhinted(look.font(px, weight, "head"))
            painter.setPen(look.color("text"))
            draw_text(painter, QPointF(x, baseline + drop), text, font, px)
            x += laid_out_width(font, text, px)
        x += TITLE_GAP
        font = unhinted(look.font("fsSm", 400))
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        if self.plot.stale:  # the loop, in the warning colour, before the note
            icons.paint(painter, QRectF(x, (TITLE_ROW - NOTE_ICON) / 2, NOTE_ICON, NOTE_ICON),
                        "loop", look.color("warning"))
            x += NOTE_ICON + NOTE_GAP
        room = max(self.width() - x, 0)
        subtitle = painter.fontMetrics().elidedText(self._span(),
                                                    Qt.TextElideMode.ElideRight, int(room))
        draw_text(painter, QPointF(x, look.baseline(4, 16.19, "fsSm")), subtitle, font,
                  look.px("fsSm"))
        for chip, rect in zip(self.chips(), self.chip_rects(), strict=True):
            self._paint_chip(painter, chip, rect)

    def chip_rects(self):
        """Where the chips are, in the header's px: 22 px high, 6 px apart, at the right of the
        row, or if they don't fit there, in a row of their own."""
        if self.plot is None:
            return []
        _, _, _, chips = self._metrics()
        if not chips:
            return []
        total = sum(chips) + 6 * (len(chips) - 1)
        left = self.width() - total
        top = (TITLE_ROW - CHIP_H) / 2 if self._rows() == 1 else TITLE_ROW + ROW_GAP
        rects = []
        for width in chips:
            rects.append(QRectF(max(left, 0), top, width, CHIP_H))
            left += width + 6
        return rects

    def _paint_chip(self, painter, chip, rect):
        look = self.look
        token, items = chip
        # The box on the device's pixels and its border one of them, the border's colour under
        # the card's, so it is one crisp pixel at any scale.
        box = snapped(painter, rect)
        one = 1 / painter.deviceTransform().m11()
        paint_box(painter, box, look, fill=look.color("border"), corners=look.px("rChip"))
        paint_box(painter, box.adjusted(one, one, -one, -one), look, fill=look.color("panelAlt"),
                  corners=max(look.px("rChip") - one, 0.0))
        x = rect.left() + 9
        middle = rect.center().y()
        curve = token in (SOLID, DASHED)
        if curve:
            token = "faint" if self.plot.stale else "text"
        colour = look.color(token)
        pen = QPen(colour, 1.5 if token in ("text", "faint") and not curve else 2.0)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap if curve else Qt.PenCapStyle.RoundCap)
        if chip[0] == DASHED:
            pen.setDashPattern([v / pen.widthF() for v in DASH])  # Qt counts in pen widths
        painter.setPen(pen)
        painter.drawLine(QPointF(x + 1, middle), QPointF(x + 17, middle))
        if not curve:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(QPointF(x + 9, middle), 2.2, 2.2)
        x += 18
        baseline = look.baseline(rect.top() + 2.905, 16.19, "fsSm")
        for item in items:
            x += 6
            for text, tone, sub in item:
                size = 12 * SUB_SIZE if sub else "fsSm"
                painter.setPen(look.color(tone))
                draw_text(painter, QPointF(x, baseline + (12 * SUB_DROP if sub else 0)), text,
                          unhinted(look.font(size, 400)), look.px(size))
                x += self._piece_width(text, sub)


# ---- the figure --------------------------------------------------------------------------

class PlotCanvas(Themed, QWidget):
    """The figure, drawn in the tab, with the playhead: a dashed line, at the plot's peak to
    start, that the pointer moves while it is over the figure and a click keeps where it is; on
    an envelope's, whose largest and smallest are marked, there is none until then.
    With the keyboard here, Left and Right move it a station (a mode, on a modal plot), Home
    and End to the ends. ``playheadMoved`` says where, in m along the member, and ``modeRequested``
    that a mode of a modal or buckling plot was chosen, counted from 0."""

    playheadMoved = Signal(float)
    modeRequested = Signal(int)

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.plot = None
        self.pinned = None  # where a click or key left the playhead, or None for its start
        self.hovered = None  # where the pointer is over the figure, or None
        self._image, self._key = None, None
        self.draws = 0  # how many times the figure was drawn, for tests
        #: Whether the figure keeps the mockup's 820 px, as its svg does, rather than fills the
        #: tab's width.
        self.meet = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Plot")
        self.setCursor(Qt.CursorShape.CrossCursor)

    def sizeHint(self):  # noqa: N802
        return QSize(500, FIGURE)

    def minimumSizeHint(self):  # noqa: N802
        return LEAST

    def set_plot(self, plot):
        """Show ``plot``, which is a MemberPlot or ModePlot. The playhead goes to its peak,
        unless it is the same member's and force's and the click's place is still in it."""
        old = self.plot
        self.plot = plot
        same = (isinstance(old, plots.MemberPlot) and isinstance(plot, plots.MemberPlot)
                and old.member == plot.member and old.top.force.key == plot.top.force.key)
        if not same or isinstance(plot, plots.ModePlot):
            self.pinned = self.hovered = None
        elif self.pinned is not None and not 0 <= self.pinned <= plot.length:
            self.pinned = None
        if self.hovered is not None and not 0 <= self.hovered <= plot.length:
            self.hovered = None
        self._describe()
        self.update()

    def layout(self):
        return layout_for(self.plot, self.width(), self.height(), self.meet)

    def position(self):
        """Where the playhead stands: x in m along a member, or a mode's number from 1; None
        where there is none yet, on an envelope's plot."""
        plot = self.plot
        here = self.pinned if self.hovered is None else self.hovered
        if isinstance(plot, plots.MemberPlot):
            if here is None:
                return None if plot.combinations else float(plot.x[plot.peak])
            return min(max(here, 0.0), plot.length)  # the plot may have changed under it
        if here is None:
            return float(plot.current + 1)
        return float(min(max(round(here), 1), len(plot.values)))

    def readout(self):
        """What the playhead reads, in words: the screen reader's description of the figure. Of
        an envelope, before there is one, what is marked."""
        plot = self.plot
        if plot is None:
            return ""
        at = self.position()
        if at is None:
            marks = [f"{word} {diagrams.signed(value)} {plot.top.unit} ({name}) at x = {x:.2f} "
                     f"{plot.length_unit}" for word, x, value, name in plot.marks]
            return f"{plot.title}: " + (", ".join(marks) or "zero in every combination")
        if isinstance(plot, plots.MemberPlot) and plot.combinations:
            parts = [f"{panel.name} largest {diagrams.signed(high)} {panel.unit} ({most}), "
                     f"smallest {diagrams.signed(low)} {panel.unit} ({least})"
                     for panel, ((high, most), (low, least)) in plot.both_readings(at)]
            return f"{plot.title}, at x = {at:.2f} {plot.length_unit}: " + "; ".join(parts)
        if isinstance(plot, plots.MemberPlot):
            parts = [f"{panel.name} {diagrams.signed(value)} {panel.unit}"
                     for panel, value in plot.readings(at)]
            return f"{plot.title}, at x = {at:.2f} {plot.length_unit}: " + ", ".join(parts)
        mode = int(round(at))
        value = plot.values[mode - 1]
        return f"{plot.title}, mode {mode}: {diagrams.signed(float(value))} {plot.unit}".rstrip()

    def _describe(self):
        self.setAccessibleDescription(self.readout())

    # ---- drawing ------------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        if self.plot is None:
            return
        ratio = self.devicePixelRatioF()
        at = self.position()
        # The playhead reads both panels once it has been moved: at the peak to start, only the
        # top panel's, as the mockup draws it.
        both = self.hovered is not None or self.pinned is not None
        key = (self.plot.identity, self.look.name, self.width(), self.height(), ratio,
               None if at is None else round(at, 6), self.look.color("panel").rgba(), both,
               self.meet)
        if key != self._key:
            self._image = self.backend.render(self.plot, self.look, self.width(),
                                              self.height(), ratio, at, both, self.meet)
            self._key = key
            self.draws += 1
        QPainter(self).drawImage(0, 0, self._image)

    def restyle(self):
        self._key = None

    def save(self, path, size=None):
        """Write the figure to ``path``, a PNG or SVG picture by its name, with its title line
        over it, ``size`` px (width, height) or as it is in the tab."""
        width, height = size or (self.width(), self.height())
        self.backend.save(self.plot, self.look, path, width, height, self.position())

    # ---- the playhead -----------------------------------------------------------------------
    def _x_at(self, event):
        lay = self.layout()
        point = event.position()
        if not lay.inside(point.x(), point.y()):
            return None
        x = lay.at(point.x())
        if isinstance(self.plot, plots.MemberPlot):
            return min(max(x, 0.0), self.plot.length)
        return float(min(max(round(x), 1), len(self.plot.values)))

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.plot is None:
            return
        x = self._x_at(event)
        if x != self.hovered:
            self.hovered = x
            self._describe()
            self.update()

    def leaveEvent(self, event):  # noqa: N802
        if self.hovered is not None:
            self.hovered = None
            self._describe()
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if self.plot is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        x = self._x_at(event)
        if x is None:
            return
        self._move_to(x)

    def _move_to(self, x):
        self.hovered = None
        if isinstance(self.plot, plots.MemberPlot):
            self.pinned = x
            self.playheadMoved.emit(x)
        else:
            self.modeRequested.emit(int(x) - 1)
        self._describe()
        self.update()

    def keyPressEvent(self, event):  # noqa: N802
        plot = self.plot
        key = event.key()
        if plot is None or key not in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home,
                                       Qt.Key.Key_End):
            super().keyPressEvent(event)
            return
        if isinstance(plot, plots.MemberPlot):
            start = self.position()
            if start is None:  # from the largest of an envelope, which is marked
                start = next((x for _, x, _, _ in plot.marks), 0.0)
            here = int(np.abs(plot.x - start).argmin())
            last = len(plot.x) - 1
            there = {Qt.Key.Key_Left: max(here - 1, 0), Qt.Key.Key_Right: min(here + 1, last),
                     Qt.Key.Key_Home: 0, Qt.Key.Key_End: last}[key]
            self._move_to(float(plot.x[there]))
        else:
            here = int(round(self.position()))
            there = {Qt.Key.Key_Left: here - 1, Qt.Key.Key_Right: here + 1, Qt.Key.Key_Home: 1,
                     Qt.Key.Key_End: len(plot.values)}[key]
            self._move_to(float(min(max(there, 1), len(plot.values))))
        event.accept()


# ---- the tab -----------------------------------------------------------------------------

class PlotTab(Themed, QWidget):
    """The Plot tab: the title line and the figure, with the room round them that the
    mockup's panel has (its plot padding above and below, the panel padding at the sides, 4 px
    between them), or while there is nothing to plot, one muted line that says what to do.
    ``playheadMoved`` and ``modeRequested`` are the figure's."""

    playheadMoved = Signal(float)
    modeRequested = Signal(int)

    def __init__(self, backend=None, parent=None):
        super().__init__(parent)
        self.backend = MplBackend() if backend is None else backend
        self.plot = plots.Nothing(plots.NO_MEMBER)
        self.header = PlotHeader()
        self.canvas = PlotCanvas(self.backend)
        self.canvas.playheadMoved.connect(self.playheadMoved)
        self.canvas.modeRequested.connect(self.modeRequested)
        self.content = QWidget()
        self.column = QVBoxLayout(self.content)
        self.column.setSpacing(4)
        self.column.addWidget(self.header)
        self.column.addWidget(self.canvas, 1)
        self.message = QLabel(plots.NO_MEMBER)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.message)
        self.stack.addWidget(self.content)
        self.stack.setCurrentWidget(self.message)
        self.setAccessibleName("Plot")

    @property
    def shows(self):
        """Whether there is a plot, rather than the line that says there is nothing."""
        return self.stack.currentWidget() is self.content

    def show_plot(self, plot, stale=False):
        """Show ``plot`` (flexus.app.plots'): a MemberPlot, a ModePlot, or Nothing, whose line
        is then all the tab says; with ``stale``, of results that are out of date, drawn greyed
        with a note in the title line. The same plot as before is left as it is."""
        if stale and not isinstance(plot, plots.Nothing):
            plot = replace(plot, stale=True)
        old = self.plot
        self.plot = plot
        if plot.identity is not None and plot.identity == getattr(old, "identity", None):
            return
        if isinstance(plot, plots.Nothing):
            self.message.setText(plot.text)
            self.stack.setCurrentWidget(self.message)
            return
        self.header.set_plot(plot)
        self.canvas.set_plot(plot)
        self.stack.setCurrentWidget(self.content)

    def restyle(self):
        look = self.look
        pad_x, pad_y = round(look.px("padX")), round(look.px("plotPad"))
        self.column.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        self.message.setFont(look.font("fs", 400))
        pal = self.message.palette()
        pal.setColor(self.message.foregroundRole(), look.color("muted"))
        self.message.setPalette(pal)
        for part in (self.header, self.canvas):
            part.set_look(look)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(LEAST.width(), 40)

    def figure_size(self, page):
        """The figure's size, (width, height) px, in the tab when it is ``page`` px (a QSize)
        and shows a plot: what the margins, the title line and the gap under it leave."""
        margins = self.column.contentsMargins()
        width = page.width() - margins.left() - margins.right()
        height = (page.height() - margins.top() - margins.bottom() - self.column.spacing()
                  - self.header.height_in(width))
        return max(width, 1), max(height, 1)

    def save(self, path, page=None):
        """Write the plot to ``path`` by its name's ending: a PNG or SVG picture, or the
        numbers as CSV. The picture is as large as the figure is in a tab of ``page`` px (a
        QSize), which it hasn't been in while the tab was never shown, or as it is now.
        Raises ValueError where there is nothing to plot."""
        if isinstance(self.plot, plots.Nothing):
            raise ValueError(self.plot.text)
        if str(path).lower().endswith(".csv"):
            with open(path, "w", encoding="utf-8-sig", newline="") as out:
                out.write(plots.csv_text(self.plot))
        else:
            self.canvas.save(path, None if page is None else self.figure_size(page))

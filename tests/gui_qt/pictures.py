"""Reading the pictures the tests draw: pixels as arrays, counted by colour, and where a
colour is drawn, and the colours a look draws the 3D view in. Pictures differ in their
edges from one OpenGL to another, so the tests count pixels of a colour, or ask whether two
pictures draw a colour in the same places, rather than compare pictures.

For the window and its dialogs, which Qt draws the same everywhere: a pixel's colour, how
far two colours are apart, and a look's CSS background where a pixel is, as a browser
composites it, Midnight's glows and all, so that what the app paints is held to the CSS
worked out here, not to the app's own painting. What a window shows after a change is read
from the screen (on_screen), as last painted, so that a part not asked to paint again shows
as it was, which grab(), painting it all afresh, would hide."""

import itertools
import math

import numpy as np
from PySide6.QtCore import QPoint
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from scipy import ndimage

from flexus.gui import palette, themes
from flexus.gui.themes import Color, css

#: How far a colour drawn may be from the CSS's, in each channel: the gradients' rounding.
NEAR = 3


def view_colours(name):
    """The 3D view's colours in the look ``name``, by the generated tokens: its background
    at the bottom ("background") and at the top ("top", None where it has no shade), "ink"
    for the nodes, labels, titles and the selection's outline, "accent" for the selection, and
    "muted" for the colour bar's numbers,
    from the look's scene; "surface", which the members' labels stand on, its panels'
    colour; "scale", the colour scale of results, (colour map, low, high), the scene's; and
    "member" and "support", the members' plain lines and the supports, the same in every look
    while the results shown are up to date; "solid", the look's member colour, which
    members drawn as solids are; and "warning", which the members to look at are."""
    theme = themes.theme(name)
    bottom, top = theme.scene["bg"]
    panel = theme.color("panel")
    return {"background": bottom, "top": top, "ink": theme.scene["text"],
            "accent": theme.color("accent").hex, "muted": theme.scene["muted"],
            "surface": f"#{panel.r:02X}{panel.g:02X}{panel.b:02X}",
            "scale": tuple(theme.scene["cmap"]), "diag_pos": theme.color("diagPos").hex,
            "diag_neg": theme.color("diagNeg").hex, "member": palette.MEMBER,
            "support": palette.SUPPORT, "solid": theme.color("member").hex,
            "warning": theme.color("warning").hex}


def scale_colours(scale, count=9):
    """``count`` colours of a colour scale for results, (colour map, low, high), evenly from
    its low end to its high end, as matplotlib gives them: "#rrggbb"."""
    import matplotlib

    cmap, low, high = scale
    colours = matplotlib.colormaps[cmap](np.linspace(low, high, count))[:, :3]
    return ["#" + "".join(f"{round(255 * c):02x}" for c in colour) for colour in colours]


def look_scale(name, count=9):
    """``count`` colours of the look ``name``'s own colour scale for results (scale_colours),
    by its tokens: what a window in the look draws results in."""
    return scale_colours(tuple(themes.theme(name).scene["cmap"]), count)


def on_screen(window):
    """What ``window`` shows, once the paints asked for are done: as it was last painted, a
    QImage, as the screen has it (offscreen, the window's own picture). Unlike
    window.grab(), which paints every part afresh, a part that changed but wasn't asked to
    paint again (a missing update()) shows as it was."""
    for _ in range(2):
        QApplication.processEvents()
    return window.screen().grabWindow(window.winId()).toImage()


def at(window, widget):
    """``widget``'s place in ``window``, or in any widget it is in: (x, y, width, height)."""
    corner = widget.mapTo(window, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


def pixel(image, x, y):
    """The colour of the pixel at (x, y) of a QImage, rounded: (red, green, blue)."""
    found = image.pixelColor(round(x), round(y))
    return found.red(), found.green(), found.blue()


def channels(color):
    """A QColor, a themes.Color or "#rrggbb" as (red, green, blue)."""
    if isinstance(color, str):
        color = Color.parse(color)
    if isinstance(color, Color):
        return color.r, color.g, color.b
    if isinstance(color, tuple):
        return color[:3]
    return color.red(), color.green(), color.blue()


def apart(one, other):
    """How far apart two colours are: the most they differ in a channel."""
    return max(abs(a - b) for a, b in zip(channels(one), channels(other), strict=True))


def near(found, color, within=NEAR):
    return apart(found, color) <= within


def background_at(look, key, x, y, width, height):
    """The colour the look's background ``key`` paints at (x, y) of a box ``width`` by
    ``height``, as CSS composites its layers: radial glows over a colour."""
    bg = css.background(look.token(key))
    color = bg.color or Color(0, 0, 0, 0.0)
    for layer in reversed(bg.layers):
        if isinstance(layer, css.Radial):
            reach = math.hypot((x - layer.cx * width) / layer.rx,
                               (y - layer.cy * height) / layer.ry)
        else:  # linear, top to bottom
            reach = y / height
        stops = layer.stops
        if reach <= stops[0].at:
            stop = stops[0].color
        elif reach >= stops[-1].at:
            stop = stops[-1].color
        else:
            a, b = next((a, b) for a, b in itertools.pairwise(stops)
                        if a.at <= reach <= b.at)
            t = (reach - a.at) / (b.at - a.at)
            stop = Color(*(round(u + (v - u) * t) for u, v in zip(
                (a.color.r, a.color.g, a.color.b), (b.color.r, b.color.g, b.color.b),
                strict=True)), a.color.a + (b.color.a - a.color.a) * t)
        color = stop.over(color)
    return color


def rgb(image):
    """A copy of a QImage's pixels, as an array of rows of red, green and blue."""
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    rows = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    rows = rows.reshape(image.height(), image.bytesPerLine())
    # A copy: the array read from constBits is the image's memory, freed with the image.
    return rows[:, :3 * image.width()].reshape(image.height(), image.width(), 3).copy()


def colour_mask(colour, pixels, tolerance=60):
    """Which of ``pixels`` are within ``tolerance`` of ``colour``, "#rrggbb"."""
    wanted = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)])
    return np.abs(pixels[..., :3].astype(int) - wanted).sum(axis=-1) < tolerance


def pixels_of(colour, pixels, tolerance=60):
    """How many of ``pixels`` are within ``tolerance`` of ``colour``, "#rrggbb"."""
    return int(colour_mask(colour, pixels, tolerance).sum())


def share_near(some, others, reach=2):
    """The share of the pixels set in the mask ``some`` that lie within ``reach`` pixels of
    one set in the mask ``others``: near 1 where two pictures draw a colour in the same
    places, however each smooths its edges, and 0 when either has none of it."""
    if not some.any() or not others.any():
        return 0.0
    return float((ndimage.distance_transform_edt(~others)[some] <= reach).mean())


def ink(pixels, box, behind=None, threshold=48):
    """Which pixels of ``box`` (x0, y0, x1, y1) of ``pixels`` are drawn on: those far from the
    commonest colour in it, or from ``behind``."""
    x0, y0, x1, y1 = box
    part = pixels[y0:y1, x0:x1].astype(int)
    if behind is None:
        colours, counts = np.unique(part.reshape(-1, 3), axis=0, return_counts=True)
        behind = colours[counts.argmax()]
    return np.abs(part - np.array(behind)).max(axis=2) > threshold


def extent(flags):
    """((first, last) column, (first, last) row) of True in ``flags``, or None."""
    rows, columns = np.flatnonzero(flags.any(axis=1)), np.flatnonzero(flags.any(axis=0))
    if not len(rows):
        return None
    return (int(columns[0]), int(columns[-1])), (int(rows[0]), int(rows[-1]))

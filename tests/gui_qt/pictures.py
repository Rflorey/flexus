"""Reading the pictures the tests draw: pixels as arrays, counted by colour, and where a
colour is drawn, and the colours a look draws the 3D view in. Pictures differ in their
edges from one OpenGL to another, so the tests count pixels of a colour, or ask whether two
pictures draw a colour in the same places, rather than compare pictures."""

import numpy as np
from PySide6.QtGui import QImage
from scipy import ndimage

from flexus.gui import themes


def view_colours(name):
    """The 3D view's colours in the look ``name``, by the generated tokens: its background
    at the bottom ("background") and at the top ("top", None where it has no shade), "ink"
    for the nodes, labels, titles and selection, and "muted" for the colour bar's numbers,
    from the look's scene; and "surface", which the members' labels stand on, its panels'
    colour."""
    theme = themes.theme(name)
    bottom, top = theme.scene["bg"]
    panel = theme.color("panel")
    return {"background": bottom, "top": top, "ink": theme.scene["text"],
            "muted": theme.scene["muted"],
            "surface": f"#{panel.r:02x}{panel.g:02x}{panel.b:02x}"}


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

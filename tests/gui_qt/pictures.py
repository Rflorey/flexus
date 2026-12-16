"""Reading the pictures the tests draw: pixels as arrays, counted by colour. Pictures differ
in their edges from one OpenGL to another, so the tests count pixels of a colour rather than
compare pictures."""

import numpy as np
from PySide6.QtGui import QImage


def rgb(image):
    """A copy of a QImage's pixels, as an array of rows of red, green and blue."""
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    rows = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    rows = rows.reshape(image.height(), image.bytesPerLine())
    # A copy: the array read from constBits is the image's memory, freed with the image.
    return rows[:, :3 * image.width()].reshape(image.height(), image.width(), 3).copy()


def pixels_of(colour, pixels, tolerance=60):
    """How many of ``pixels`` are within ``tolerance`` of ``colour``, "#rrggbb"."""
    wanted = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)])
    return int((np.abs(pixels[..., :3].astype(int) - wanted).sum(axis=-1) < tolerance).sum())

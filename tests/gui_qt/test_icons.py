"""The icons (flexus.gui.qt.icons) as the mockups draw them: their lines 1.5 px wide at any
size, Play, Stop, Previous and Next filled, and the 3D view's camera buttons the cube with the
face looked at filled in, as the screens' toolbar draws them (docs/design/mockups/Main.dc.html)."""

import numpy as np
import pytest
from PySide6.QtGui import QColor, QImage

from flexus.gui.qt import icons
from flexus.gui.themes.icons import VIEWS

BLACK = QColor("#000000")
#: The camera buttons by the names the app gives them, with the view each is in the
#: mockups and the face of the cube it looks at.
CAMERA = {"viewFront": ("Front", "faceFront"), "viewTop": ("Top", "faceTop"),
          "viewSide": ("Right", "faceRight")}
#: A point inside each face of the cube, on the 20-unit grid, clear of its lines.
INSIDE = {"faceFront": (8, 12), "faceTop": (9, 5), "faceRight": (14, 10)}


def alpha(name, size, color=BLACK):
    """The icon ``name`` drawn ``size`` px square: how much each pixel is inked, 0 to 1."""
    image = icons.pixmap(name, color, size).toImage().convertToFormat(
        QImage.Format.Format_ARGB32)
    bits = np.frombuffer(image.constBits(), np.uint32, image.sizeInBytes() // 4)
    rows = bits.reshape(image.height(), image.bytesPerLine() // 4)[:, :image.width()]
    return (rows >> 24).astype(float) / 255


@pytest.mark.parametrize("size", [14, 16, 18, 20])
def test_an_icons_lines_are_1_5_px_wide_at_every_size(qapp, size):
    """The mockups stroke their icons 1.5 px wide whatever size they draw them: winMin, a
    level line, inks 1.5 px of each column it crosses, not 1.5 of the grid's 20 units."""
    column = alpha("winMin", size)[:, size // 2]
    assert column.sum() == pytest.approx(1.5, abs=0.06)


@pytest.mark.parametrize("name", ["play", "stop"])
def test_play_and_stop_are_filled(qapp, name):
    """As Run's and Stop's are in the mockups: inked through, not outlined."""
    assert alpha(name, 14)[7, 7] == 1.0


@pytest.mark.parametrize("name, x", [("stepBack", 12), ("stepFwd", 7)])
def test_previous_and_next_are_filled(qapp, name, x):
    """The stepper's triangles, as every board draws them: inked through, not outlined."""
    assert alpha(name, 20)[10, x] == 1.0


def test_stop_is_drawn_filled_on_the_command_bar(window):
    """The command bar's Stop: a filled square in the look's muted while nothing runs, as
    the mockups draw it (fidelity F15: it was faint)."""
    stop = window.command_bar.stop_button
    assert not stop.isEnabled()
    image = stop.grab().toImage()
    middle = image.pixelColor(image.width() // 2, image.height() // 2)
    assert middle.rgb() == window.look.color("muted").rgb()


@pytest.mark.parametrize("name", sorted(CAMERA))
def test_the_camera_buttons_fill_the_face_they_look_at(qapp, name):
    """The cube stroked, as for the 3D view's Isometric; the face looked at filled in at the
    mockups' fill-opacity, under it; the other faces left clear."""
    view, face = CAMERA[name]
    icon, filled, opacity = VIEWS[view]
    assert (icon, filled) == ("cube", face)
    inked = alpha(name, 20)
    for other, (x, y) in INSIDE.items():
        wanted = opacity if other == face else 0.0
        assert inked[y, x] == pytest.approx(wanted, abs=0.02), other
    # The cube's lines: down the front face's left edge, and along the top's back edge.
    assert inked[12, 3] > 0.6 and inked[4, 12] > 0.6
    assert icons.path(name) == icons.path("cube")

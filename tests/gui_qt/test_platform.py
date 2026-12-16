"""Canaries for what the new desktop app stands on. When one fails, Qt, VTK or the
machine's OpenGL is broken, not Flexus's code:

- the window draws offscreen, with its text in a real font;
- VTK draws a picture off screen in this process (on CI's Windows runners, with Mesa's
  software OpenGL, which tests/conftest.py loads there);
- the interactive 3D view draws in a hidden window, in a child process. It must on Linux
  CI, which sets FLEXUS_REQUIRE_3D; elsewhere the test skips where the display has no
  OpenGL 3.2, as on CI's Windows runners.

Pictures differ in their edges from one OpenGL to another, so the checks count pixels of
a colour rather than compare pictures.
"""

import json
import os
import subprocess
import sys

import numpy as np
import pytest
from PySide6.QtGui import QFontDatabase, QFontInfo, QImage, QRawFont

from flexus.gui import palette
from flexus.gui.qt import boot, gl
from flexus.gui.qt.window import UNITS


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


def test_the_window_draws_text_in_a_real_font(window):
    """Without fonts, Qt draws text as boxes, and in a symbol font as symbols: a font that
    has every letter of the text, and some dark pixels, rule both out."""
    font = window.units.font()
    family = QFontInfo(font).family()
    assert family in QFontDatabase.families(), f"no font to draw text with: {family!r}"
    raw = QRawFont.fromFont(font)
    # By code point: PySide6 passes a str of a character beyond ASCII on wrongly.
    lacking = sorted({c for c in UNITS if not c.isspace() and not raw.supportsCharacter(ord(c))})
    assert not lacking, f"{family} has no {lacking}"
    text = rgb(window.units.grab().toImage())
    assert (text.max(axis=-1) < 160).sum() > 50, "the units label drew no text"


def test_vtk_draws_a_picture_in_this_process():
    problem = gl.vtk_problem()
    assert problem is None, problem
    import pyvista

    plotter = pyvista.Plotter(off_screen=True, window_size=(400, 300))
    try:
        boot.draw_frame(plotter)
        picture = plotter.screenshot(return_img=True)
        drawn_with = boot.opengl(plotter)
    finally:
        plotter.close()
    assert pixels_of(palette.MEMBER, picture) > 500, f"drawn with {drawn_with}"


def test_the_interactive_view_draws_in_a_hidden_window(tmp_path):
    """In a child process, so that a graphics driver that crashes takes only the child
    down, and on Qt's native platform, windows or xcb: the child mustn't inherit what
    tests/conftest.py set for this process's offscreen one."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR")}
    env["FLEXUS_LOG_DIR"] = str(tmp_path / "logs")
    picture = tmp_path / "smoke.png"
    out = subprocess.run([sys.executable, "-m", "flexus.gui.qt", "--smoke-test", str(picture)],
                         capture_output=True, encoding="utf-8", errors="replace", env=env,
                         cwd=tmp_path, timeout=180)
    lines = out.stdout.splitlines()
    facts = json.loads(lines[-1]) if lines else {}
    if out.returncode == boot.NO_3D_VIEW and not os.environ.get("FLEXUS_REQUIRE_3D"):
        pytest.skip(f"no interactive 3D view here: {facts.get('skipped')}")
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts["view"] == "interactive" and not facts["errors"], facts
    assert pixels_of(palette.MEMBER, rgb(QImage(str(picture)))) > 1000, facts
    if sys.platform == "win32":
        # The app's own taskbar button, and no DPI call before Qt's: the Tk app's would
        # have left the process "system" aware, blurred on a second monitor.
        assert facts["app_id"] == boot.APP_ID
        assert facts["dpi_awareness"] == "per-monitor v2"
    assert "Smoke test" in (tmp_path / "logs" / boot.LOG_NAME).read_text(encoding="utf-8")

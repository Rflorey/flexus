"""docs/design/tools/app_screenshots.py, which draws the real window beside the mockups for
a pull request to show: at the mockups' size and scale, on the tab the mockup shows, with the
mockup's time for the analysis, so that the time doesn't change from one run to the next."""

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from flexus.gui import themes
from flexus.gui.qt import boot, viewport
from flexus.gui.qt import window as window_module
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport
from .pictures import rgb

DESIGN = Path(__file__).resolve().parents[2] / "docs" / "design"
TOOL = DESIGN / "tools" / "app_screenshots.py"
#: Qt's variables for drawing windows larger, set as someone's environment may have them.
SCALED = {"QT_SCALE_FACTOR": "1.5", "QT_SCREEN_SCALE_FACTORS": "2", "QT_FONT_DPI": "144",
          "QT_USE_PHYSICAL_DPI": "1"}


@pytest.fixture
def tool(qapp, monkeypatch):
    """The tool, loaded as a module, drawing with this process's QApplication as it is, and
    with a NullViewport for the 3D view, which these tests don't look at: the script's own
    run draws the real one."""
    monkeypatch.setattr(boot, "application", lambda: qapp)
    monkeypatch.setattr(viewport, "make_viewport", NullViewport)
    spec = importlib.util.spec_from_file_location("app_screenshots", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pixels(path):
    """The picture at ``path``, as an array of rows of red, green and blue."""
    return np.asarray(Image.open(path).convert("RGB"))


def height(look, key):
    """The height ``key`` of ``look``, in whole pixels, as the window lays it out."""
    return round(Look(look).px(key))


def test_the_pictures_have_the_mockups_pixels_whatever_qt_is_told_to_scale(tmp_path):
    """Run as a script, the tool draws the window 1440 px wide, as wide as the mockup, even
    where Qt's variables would draw it larger, and puts the mockup's screen, its title bar
    cut off, above it, pixel for pixel, in the picture to compare."""
    out = tmp_path / "pictures"
    run = subprocess.run([sys.executable, str(TOOL), str(out), "--looks", "daylight",
                          "--tabs", ""], env=dict(os.environ, **SCALED), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr
    assert sorted(path.name for path in out.iterdir()) == ["app-daylight.png",
                                                           "compare-daylight.png"]
    screen = pixels(DESIGN / "reference" / "fea-daylight.webp")[height("daylight", "titleH"):]
    app = pixels(out / "app-daylight.png")
    assert app.shape == screen.shape == (900 - height("daylight", "titleH"), 1440, 3)
    both, gap = pixels(out / "compare-daylight.png"), 12
    assert both.shape == (2 * len(screen) + gap, 1440, 3)
    assert (both[:len(screen)] == screen).all() and (both[len(screen) + gap:] == app).all()


def test_the_settings_pictures_have_the_mockups_pixels(tmp_path):
    """--screen settings: the dialog as its mockup shows it, under its title bar, which
    Windows draws, 958 by 598 px whatever Qt's variables say, set below the mockup's dialog
    cut to the same part, pixel for pixel, and how far apart they are; at --scale 1.25 with
    Match Windows on, 1198 by 748 px, with no picture of the mockup to set it beside."""
    out = tmp_path / "pictures"
    runs = [subprocess.run([sys.executable, str(TOOL), str(out), "--screen", "settings",
                            "--looks", "midnight", *options], env=dict(os.environ, **SCALED),
                           capture_output=True, encoding="utf-8", errors="replace", timeout=300)
            for options in (["--diff"], ["--match", "--scale", "1.25"])]
    for run in runs:
        assert run.returncode == 0, run.stdout + run.stderr
    assert "no mockup's picture of midnight-match@1.25x" in runs[1].stdout
    assert sorted(path.name for path in out.iterdir()) == [
        "settings-app-midnight-match@1.25x.png", "settings-app-midnight.png",
        "settings-compare-midnight.png", "settings-diff-midnight.png"]
    mockup = pixels(DESIGN / "reference" / "settings-midnight.webp")[41:639, 1:959]
    app = pixels(out / "settings-app-midnight.png")
    assert app.shape == mockup.shape == (598, 958, 3)
    both, gap = pixels(out / "settings-compare-midnight.png"), 12
    assert (both[:598] == mockup).all() and (both[598 + gap:] == app).all()
    assert (pixels(out / "settings-diff-midnight.png") == np.minimum(
        255, 4 * np.abs(mockup.astype(int) - app))).all()
    assert pixels(out / "settings-app-midnight-match@1.25x.png").shape == (748, 1198, 3)


def window_in(qtbot, dialogs, look):
    """A window in ``look``, at the size the tool draws one."""
    appearance = Appearance(None)
    appearance.choose(look)
    shown = MainWindow(dialogs=dialogs, settings=None, viewports=NullViewport,
                       appearance=appearance)
    qtbot.addWidget(shown)
    shown.setMinimumSize(0, 0)
    shown.resize(1440, 900 - height(look, "titleH"))
    with qtbot.waitExposed(shown):
        shown.show()
    return shown


def tab_strip(picture, window):
    """The part of ``picture``, of ``window`` or one like it, that shows its tabs."""
    last = window.command_bar.tabs[-1]
    corner = last.mapTo(window, last.rect().bottomRight())
    return picture[:corner.y() + 1, :corner.x() + 1]


@pytest.mark.parametrize("look", themes.NAMES)
def test_the_picture_to_compare_is_of_the_tab_the_mockup_shows(tool, qtbot, dialogs,
                                                               tmp_path, look):
    """The mockup shows the Results tab, so the picture set beside it is of the window on
    Results. The tool draws it on Home too, the tab it opens on, which no mockup shows."""
    pictures, _ = tool.shoot(tmp_path, look, "3D frame", False, "", ["Home"])
    assert [picture.name for picture in pictures] == [f"app-{look}.png", f"app-{look}-home.png"]
    expected = window_in(qtbot, dialogs, look)
    for picture, tab in zip(pictures, ("Results", "Home"), strict=True):
        [chosen] = [each for each in expected.command_bar.tabs if each.text() == tab]
        chosen.click()
        qtbot.wait(50)
        drawn = rgb(expected.grab().toImage())
        assert (tab_strip(pixels(picture), expected) == tab_strip(drawn, expected)).all(), tab


class SlowClock:
    """The window's clock (time), for an analysis that seems to take ``lag`` s longer than it
    does: each reading is ``lag`` s later than the one before would be."""

    def __init__(self, lag):
        self.lag, self.readings = lag, 0

    def monotonic(self):
        self.readings += 1
        return time.monotonic() + self.lag * self.readings

    def __getattr__(self, name):
        return getattr(time, name)


def test_two_runs_draw_the_same_status_bar_however_long_the_analysis_takes(tool, tmp_path,
                                                                           monkeypatch):
    """The status bar says how long the analysis took, which changes from run to run, and
    would make two runs of the same code draw different pictures: the tool has it say the
    mockup's time instead. Only the status bar is compared: at the mockups' size, the bar of
    boxes over the 3D view, which the mockups don't have, holds Labels in some runs and not
    in others, as the window lays it out."""
    status_bars = []
    for lag in (0, 7):
        monkeypatch.setattr(window_module, "time", SlowClock(lag))
        out = tmp_path / f"lag {lag}"
        out.mkdir()
        pictures, _ = tool.shoot(out, "daylight", "3D frame", True, "member:1")
        status_bars.append(pixels(pictures[0])[-height("daylight", "statusH"):])
    assert (status_bars[0] == status_bars[1]).all()


def test_the_status_bar_gives_the_mockups_time_for_the_analysis(tool, window):
    """However long the analysis took, the status bar says 4.2 s, as the mockup's does, in
    the window's own words."""
    mockup = (DESIGN / "mockups" / "Main.dc.html").read_text(encoding="utf-8")
    for measured in ("0.7 s", "42 s"):
        window.solved_item.setText(f"Solved in {measured}")
        tool.steady_solve_time(window)
        assert window.solved_item.text() == "Solved in 4.2 s"
        assert window.solved_item.text() in mockup

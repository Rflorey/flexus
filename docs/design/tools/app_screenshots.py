"""Pictures of the real app beside the mockups, in every look, for a pull request to show.

For each look, this opens the app's main window at the size of the mockups' window, 1440 by
900 px less the title bar, which Windows draws, on one of the app's examples, solved if
asked, with Qt's offscreen platform and the 3D view drawn as a picture, and saves

    OUT/app-<look>.png        the window on the Results tab, the tab the mockup shows;
    OUT/compare-<look>.png    the mockup's screen above it, its title bar cut off, to compare;
    OUT/app-<look>-<tab>.png  the window on each tab that --tabs names, which no mockup
                              shows: Home, the tab it opens on, unless --tabs says otherwise.

Usage, from the repository, in an environment with the app's Qt extra:

    python docs/design/tools/app_screenshots.py OUT [--example "3D frame"] [--solve]
        [--pick member:1] [--looks daylight,graphite] [--tabs Home,View]

--tabs "" leaves out the other tabs.

It draws on Qt's offscreen platform at a scale of 1, whatever QT_QPA_PLATFORM and Qt's
scaling variables say, so that a pixel of the window is a pixel of the mockup. The window
gets no settings, so it reads and keeps none: the person's are never touched, and one run
never changes the next. The status bar says the analysis took 4.2 s, as the mockup does,
whatever it took, so that the time doesn't make two runs of the same code draw different
pictures.
"""
import argparse
import os
import pathlib
import re
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent / "reference"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
#: The tab the mockup shows, and so the one the pictures to compare are of.
MOCKUP_TAB = "Results"
#: Qt's variables for scaling windows, which would draw the window with more pixels than
#: the mockup has: they are dropped before Qt starts.
SCALING = ("QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS", "QT_FONT_DPI", "QT_USE_PHYSICAL_DPI",
           "QT_ENABLE_HIGHDPI_SCALING", "QT_SCALE_FACTOR_ROUNDING_POLICY")
#: How long the status bar says the analysis took: the mockup's time, since the real one
#: changes from run to run, and the pictures with it.
SOLVE_TIME = "4.2 s"


def wait(app, done, seconds=60.0):
    """Run Qt's events until ``done()``, or fail after ``seconds``."""
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise TimeoutError("the window didn't get there in time")
        app.processEvents()
        time.sleep(0.01)


def settle(app):
    """Run Qt's events for a while, for the window to lay itself out and draw."""
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)


class Quiet:
    """Answers the window's questions without a box: discard what isn't saved, on closing."""

    def ask_save(self):
        return "discard"

    def __getattr__(self, name):
        raise RuntimeError(f"the window asked {name}, which these pictures never need")


def choose_tab(app, window, name):
    """Click the command bar's tab ``name``, as a person would, and let the window draw it."""
    tabs = {tab.text(): tab for tab in window.command_bar.tabs}
    if name not in tabs:
        raise SystemExit(f"the window has no tab {name!r}, only {', '.join(tabs)}")
    tabs[name].click()
    settle(app)


def steady_solve_time(window):
    """Make the status bar say, in the window's own words, that the analysis took
    SOLVE_TIME."""
    item = window.solved_item
    text, found = re.subn(r"\d+(\.\d+)? s$", SOLVE_TIME, item.text())
    if not found:
        raise RuntimeError(f"the status bar's {item.text()!r} gives no time in seconds")
    item.setText(text)


def shoot(out, look, example, solve, pick, tabs=()):
    """Draw the window in ``look`` on MOCKUP_TAB and on each of ``tabs``, and save the
    pictures in ``out``. Returns their paths, MOCKUP_TAB's first, and the height of the
    mockup's title bar, which the window leaves to Windows."""
    from PySide6.QtWidgets import QApplication

    from flexus.gui.qt import boot
    from flexus.gui.qt.appearance import Appearance
    from flexus.gui.qt.window import MainWindow

    app = boot.application()
    appearance = Appearance(None)
    appearance.choose(look)
    window = MainWindow(dialogs=Quiet(), settings=None, appearance=appearance)
    title = round(window.look.px("titleH"))
    window.setMinimumSize(0, 0)
    window.resize(1440, 900 - title)
    window.show()
    window.new_example(example)
    wait(app, lambda: window.view.viewport is not None)
    if solve:
        window.run_analysis()
        wait(app, lambda: not window.jobs.running and window.session.results is not None)
        steady_solve_time(window)
    window.reset_layout()
    if pick:
        kind, key = pick.split(":")
        window.view.highlight(kind, int(key))
        window._picked((kind, int(key)))
    pictures = []
    for tab in dict.fromkeys((MOCKUP_TAB, *tabs)):
        choose_tab(app, window, tab)
        name = f"app-{look}.png" if tab == MOCKUP_TAB else f"app-{look}-{tab.lower()}.png"
        window.grab().save(str(out / name))
        pictures.append(out / name)
    window.close()
    QApplication.processEvents()
    return pictures, title


def compare(out, look, picture, title):
    from PIL import Image

    reference = Image.open(REFERENCE / f"fea-{look}.webp").convert("RGB")
    reference = reference.crop((0, title, reference.width, reference.height))
    app = Image.open(picture).convert("RGB")
    gap = 12
    both = Image.new("RGB", (max(reference.width, app.width), reference.height + gap + app.height),
                     (255, 0, 255))
    both.paste(reference, (0, 0))
    both.paste(app, (0, reference.height + gap))
    path = out / f"compare-{look}.png"
    both.save(path)
    return path


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--example", default="3D frame")
    parser.add_argument("--solve", action="store_true")
    parser.add_argument("--pick", default="")
    parser.add_argument("--looks", default=",".join(LOOKS))
    parser.add_argument("--tabs", default="Home")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    for name in SCALING:
        os.environ.pop(name, None)
    os.environ["FLEXUS_VIEWPORT"] = "image"
    tabs = [tab for tab in args.tabs.split(",") if tab]
    for look in args.looks.split(","):
        pictures, title = shoot(args.out, look, args.example, args.solve, args.pick, tabs)
        pictures.append(compare(args.out, look, pictures[0], title))
        print("wrote", ", ".join(str(picture) for picture in pictures))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

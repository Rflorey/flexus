"""Pictures of the real app beside the mockups, in every look, for a pull request to show.

For each look, this opens the app's main window at the size of the mockups' window, 1440 by
900 px less the title bar, which Windows draws, on one of the app's examples, solved if
asked, with Qt's offscreen platform and the 3D view drawn as a picture, and saves

    OUT/app-<look>.png        the window on the Results tab, the tab the mockup shows;
    OUT/compare-<look>.png    the mockup's screen above it, its title bar cut off, to compare;
    OUT/app-<look>-<tab>.png  the window on each tab that --tabs names, which no mockup
                              shows: Home, the tab it opens on, unless --tabs says otherwise.

With --screen settings, it opens the Settings dialog over the window instead, with no
project, in the state its mockup shows: the look picked, Match Windows off (on, with
--match: the look then Windows' mode's choice, the mode the look's), the rest as a new
install has it; and saves

    OUT/settings-app-<look>.png      the dialog, under its title bar, which Windows draws;
    OUT/settings-compare-<look>.png  the mockup's dialog above it, its header and border cut
                                     off, where there is one to compare with;
    OUT/settings-diff-<look>.png     with --diff, how far the two differ, four times over.

The repository has the mockup's pictures with Match Windows off at 100 %; --references
names a folder of others, client-<look>-match<off|on>@<scale>x.png, the dialog's client area
as Chrome draws it (render_mockups.py --scale, cut to it). With --match or --scale, the
names end in -match and @<scale>x.

Usage, from the repository, in an environment with the app's Qt extra:

    python docs/design/tools/app_screenshots.py OUT [--example "3D frame"] [--solve]
        [--pick member:1] [--looks daylight,graphite] [--tabs Home,View]
    python docs/design/tools/app_screenshots.py OUT --screen settings [--match]
        [--scale 1.25] [--diff] [--references DIR] [--looks ...]

--tabs "" leaves out the other tabs.

It draws on Qt's offscreen platform at a scale of 1, or that --scale gives, whatever
QT_QPA_PLATFORM and Qt's scaling variables say, so that a pixel of the window is a pixel of
the mockup. The window gets no settings, so it reads and keeps none: the person's are never
touched, and one run never changes the next. The status bar says the analysis took 4.2 s, as
the mockup does, whatever it took, so that the time doesn't make two runs of the same code
draw different pictures.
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


# ---- the Settings dialog ---------------------------------------------------------------------

#: Where the Settings mockup's pictures have the dialog's client area, below its header and
#: inside its border: (left, top, right, bottom), at 100 %.
CLIENT = (1, 41, 959, 639)


def windows_mode(scheme):
    """Stands in for Qt's style hints, so the dialog shows its look whatever Windows' mode
    is: Windows in ``scheme``, "light" or "dark", which never changes."""
    from PySide6.QtCore import QObject, Qt, Signal

    class Hints(QObject):
        colorSchemeChanged = Signal(Qt.ColorScheme)

        def colorScheme(self):  # noqa: N802 (Qt's name)
            return Qt.ColorScheme.Dark if scheme == "dark" else Qt.ColorScheme.Light

    return Hints()


def shoot_settings(out, look, match, suffix):
    """Draw the Settings dialog in ``look``, Match Windows on or not, over the main window,
    and save its picture in ``out``. Returns its path."""
    from PySide6.QtWidgets import QApplication

    from flexus.gui import themes
    from flexus.gui.qt import boot
    from flexus.gui.qt.appearance import Appearance
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.settings import SettingsDialog
    from flexus.gui.qt.window import MainWindow

    app = boot.application()
    scheme = themes.theme(look).scheme
    appearance = Appearance(None, windows_mode(scheme))
    appearance.choose(look)
    if match:
        appearance.set_match(True, **{scheme: look})
    window = MainWindow(dialogs=Quiet(), settings=None, appearance=appearance)
    window.show()
    dialog = SettingsDialog(window.appearance, window)
    restyle_all(dialog, window.look)
    dialog.show()
    settle(app)
    path = out / f"settings-app-{look}{suffix}.png"
    dialog.grab().save(str(path))
    dialog.reject()
    window.close()
    QApplication.processEvents()
    return path


def settings_reference(look, match, scale, references):
    """The mockup's picture of the dialog's client area to compare with, as a PIL image, or
    None where there is none."""
    from PIL import Image

    name = f"client-{look}-match{'on' if match else 'off'}@{scale:g}x.png"
    if references is not None and (references / name).exists():
        return Image.open(references / name).convert("RGB")
    if match or scale != 1:
        return None
    return Image.open(REFERENCE / f"settings-{look}.webp").convert("RGB").crop(CLIENT)


def compare_settings(out, look, picture, reference, suffix, diff):
    """The mockup's dialog above the app's, 12 px of magenta apart, as compare() sets them;
    and with ``diff``, how far apart they are. Returns the paths written."""
    from PIL import Image, ImageChops

    app = Image.open(picture).convert("RGB")
    gap = 12
    both = Image.new("RGB", (max(reference.width, app.width), reference.height + gap
                             + app.height), (255, 0, 255))
    both.paste(reference, (0, 0))
    both.paste(app, (0, reference.height + gap))
    written = [out / f"settings-compare-{look}{suffix}.png"]
    both.save(written[0])
    if diff:
        apart = ImageChops.difference(reference, app.crop((0, 0, *reference.size)))
        written.append(out / f"settings-diff-{look}{suffix}.png")
        apart.point(lambda level: min(255, 4 * level)).save(written[-1])
    return written


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--screen", choices=("main", "settings"), default="main")
    parser.add_argument("--example", default="3D frame")
    parser.add_argument("--solve", action="store_true")
    parser.add_argument("--pick", default="")
    parser.add_argument("--looks", default=",".join(LOOKS))
    parser.add_argument("--tabs", default="Home")
    parser.add_argument("--match", action="store_true")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--references", type=pathlib.Path)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    for name in SCALING:
        os.environ.pop(name, None)
    if args.scale != 1:
        os.environ["QT_SCALE_FACTOR"] = f"{args.scale:g}"
    os.environ["FLEXUS_VIEWPORT"] = "image"
    if args.screen == "settings":
        suffix = ("-match" if args.match else "") + (f"@{args.scale:g}x" if args.scale != 1
                                                    else "")
        for look in args.looks.split(","):
            pictures = [shoot_settings(args.out, look, args.match, suffix)]
            reference = settings_reference(look, args.match, args.scale, args.references)
            if reference is None:
                print(f"no mockup's picture of {look}{suffix} to compare with")
            else:
                pictures += compare_settings(args.out, look, pictures[0], reference, suffix,
                                             args.diff)
            print("wrote", ", ".join(str(picture) for picture in pictures))
        return 0
    tabs = [tab for tab in args.tabs.split(",") if tab]
    for look in args.looks.split(","):
        pictures, title = shoot(args.out, look, args.example, args.solve, args.pick, tabs)
        pictures.append(compare(args.out, look, pictures[0], title))
        print("wrote", ", ".join(str(picture) for picture in pictures))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Pictures of the real app beside the mockups, in every look, for a pull request to show.

For each look, this opens the app's main window at the size of the mockups' window, 1440 by
900 px less the title bar, which Windows draws, on one of the app's examples, solved if
asked, with Qt's offscreen platform and the 3D view drawn as a picture, and saves

    OUT/app-<look>.png      the window, as it draws;
    OUT/compare-<look>.png  the mockup's screen above it, its title bar cut off, to compare.

Usage, from the repository, in an environment with the app's Qt extra:

    python docs/design/tools/app_screenshots.py OUT [--example "3D frame"] [--solve]
        [--pick member:1] [--looks daylight,graphite]

It runs on Qt's offscreen platform whatever QT_QPA_PLATFORM says, with settings and a log
of its own in OUT, so it never touches the person's.
"""
import argparse
import os
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent / "reference"
LOOKS = ("daylight", "drafting", "graphite", "midnight")


def wait(app, done, seconds=60.0):
    """Run Qt's events until ``done()``, or fail after ``seconds``."""
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise TimeoutError("the window didn't get there in time")
        app.processEvents()
        time.sleep(0.01)


class Quiet:
    """Answers the window's questions without a box: discard what isn't saved, on closing."""

    def ask_save(self):
        return "discard"

    def __getattr__(self, name):
        raise RuntimeError(f"the window asked {name}, which these pictures never need")


def shoot(out, look, example, solve, pick):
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
    window.reset_layout()
    if pick:
        kind, key = pick.split(":")
        window.view.highlight(kind, int(key))
        window._picked((kind, int(key)))
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)
    picture = out / f"app-{look}.png"
    window.grab().save(str(picture))
    window.close()
    QApplication.processEvents()
    return picture, title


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
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["FLEXUS_VIEWPORT"] = "image"
    os.environ["FLEXUS_SETTINGS"] = str(args.out / "settings.ini")
    os.environ["FLEXUS_LOG_DIR"] = str(args.out / "logs")
    for look in args.looks.split(","):
        picture, title = shoot(args.out, look, args.example, args.solve, args.pick)
        print("wrote", picture, "and", compare(args.out, look, picture, title))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

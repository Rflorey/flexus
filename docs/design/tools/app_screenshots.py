"""Pictures of the real app beside the mockups, in every look, for a pull request to show.

For each look, this opens the app's main window at the size of the mockups' window, 1440 by
900 px less the title bar, which Windows draws, on one of the app's examples, solved if
asked, with Qt's offscreen platform and the 3D view drawn as a picture, and saves

    OUT/app-<look>.png        the window on the Results tab, the tab the mockup shows;
    OUT/compare-<look>.png    the mockup's screen above it, its title bar cut off, to compare;
    OUT/app-<look>-<tab>.png  the window on each tab that --tabs names, which no mockup
                              shows: Home, the tab it opens on, unless --tabs says otherwise;
    OUT/browser-<look>.png    the Browser's card, as the window draws it;
    OUT/browser-compare-<look>.png  the mockup's Browser card, the app's, and how far they
                              differ, four times over, side by side, 12 px of magenta apart.

The Browser opens the groups --expand names, by their parts ("Sections,Loads", the groups
a new project opens with, by default), and makes --study the current study. With
--browser-rows Main, Dynamics or Multibody, the Browser is given that mockup's own rows
instead, in the state the mockup shows (browser_rows.py), and set beside that mockup.
--states also writes OUT/browser-states-<look>.png: the Browser running, an analysis held
open; with a study skipped (the portal frame with no density); refused; out of date; with
the filter open on "IPE"; with a row under the pointer; and with the keyboard's ring, side
by side in that order.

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

With --screen solid, it draws the window as the solid members' boards show it, the
footbridge solved, in their units (cm² and cm⁴), its members drawn as solids and its loads
hidden, the 3D view looking from where their pictures do, and saves

    OUT/solid-app-<look>.png            the View tab, cross beam 96 (the boards' C2) selected;
    OUT/solidstress-app-<look>.png      the Results tab, the Stress drawn as the normal stress
                                        on the solids, deformed ×1, nothing selected;
    OUT/solid-compare-<look>.png and OUT/solidstress-compare-<look>.png, each below its
                                        board's picture, the title bar cut off.

With --screen loads, it draws the window as the boards of loads show it, on the footbridge
example, the 3D view looking from where their pictures do, and saves

    OUT/loadcases-app-<look>.png        the Loads tab, the load case Wind selected, the table of
                                        member loads open;
    OUT/combinations-app-<look>.png     the Loads tab, ULS-1 selected in the Combinations table;
    OUT/envelope-app-<look>.png         the Results tab, the studies solved, the envelope of the
                                        bending moment My drawn, member 7 (the board's B7)
                                        selected;
    OUT/<board>-compare-<look>.png      each below its board's picture, the title bar cut off,
                                        where there is one: the repository's, or in the folder
                                        that --references names, <board>-<look>.webp, 1440 × 900.

With --screen design, it draws the window as the boards of the design data show it, on the Design
tab, the 3D view looking from where their pictures do, and saves, with a compare picture of each as
above,

    OUT/designcode-app-<look>.png        the footbridge's design code, its members to look at in
                                         the warning colour, the Problems tab open;
    OUT/memberdesign-app-<look>.png      the studies solved, the buckling lengths of member 30 (the
                                         board's T6), and the Member design table, five lengths
                                         typed in it;
    OUT/memberdesignaisc-app-<look>.png  the office frame drawn as solids, the lengths of member 21
                                         (the board's G2), and the table in US units.

Usage, from the repository, in an environment with the app's Qt extra:

    python docs/design/tools/app_screenshots.py OUT [--example "3D frame"] [--solve]
        [--pick member:1] [--looks daylight,graphite] [--tabs Home,View]
        [--expand Sections,Loads] [--study modal] [--browser-rows Main] [--states]
    python docs/design/tools/app_screenshots.py OUT --screen settings [--match]
        [--scale 1.25] [--diff] [--references DIR] [--looks ...]
    python docs/design/tools/app_screenshots.py OUT --screen solid [--looks ...]
    python docs/design/tools/app_screenshots.py OUT --screen loads [--references DIR]
        [--looks ...]
    python docs/design/tools/app_screenshots.py OUT --screen design [--references DIR]
        [--looks ...]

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
from typing import NamedTuple

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent / "reference"
#: The mockups' reference pictures, by the screen whose Browser rows --browser-rows names.
SCREENS = {"Main": "fea", "Dynamics": "dynamics", "Multibody": "multibody"}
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
    """Answers the window's questions without a box: discard what isn't saved, on closing;
    and says nothing of an analysis that didn't run, which --states draws."""

    def ask_save(self):
        return "discard"

    def error(self, title, text, details=""):
        pass

    def study_settings(self, values, kind="static"):
        return {**values, "elements_per_member": values["elements_per_member"] + 1}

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


def load_browser_rows():
    """browser_rows.py, beside this file, as a module."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("browser_rows", HERE / "browser_rows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def set_browser(window, expand=None, study=None, mockup=None):
    """Open the Browser's groups ``expand`` names (by their parts' names; None leaves them
    as the window opens them), make ``study`` the current study, or give the Browser the
    mockup ``mockup``'s own rows, as it shows them."""
    panel = window.browser_panel
    if mockup:
        rows = load_browser_rows().rows(mockup)
        panel.show_model(rows.model, fresh=False)
        panel.show_studies(rows.studies)
        panel.show_results(rows.results_title, rows.results)
        panel.tree.set_open(rows.open)
        panel.show_selection(rows.selected)
        return
    if study:  # a kind: the first study of it
        window.choose_study(next(sid for sid, each in window.session.project.studies.items()
                                 if each.kind == study))
    if expand is not None:
        panel.tree.set_open({("part", name) for name in expand})


def shoot(out, look, example, solve, pick, tabs=(), expand=None, study=None, mockup=None):
    """Draw the window in ``look`` on MOCKUP_TAB and on each of ``tabs``, and save the
    pictures in ``out``, and the Browser's card (set_browser). Returns their paths,
    MOCKUP_TAB's first and the Browser's last, and the height of the mockup's title bar,
    which the window leaves to Windows."""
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
        window.run_all()  # every study, one after another
        wait(app, lambda: not window.jobs.running and all(
            window.session.results_of(sid) is not None for sid in window.session.project.studies))
        steady_solve_time(window)
    window.reset_layout()
    if pick:
        kind, key = pick.split(":")
        window.select((kind, int(key)), reveal=True)
    set_browser(window, expand, study, mockup)
    pictures = []
    for tab in dict.fromkeys((MOCKUP_TAB, *tabs)):
        choose_tab(app, window, tab)
        name = f"app-{look}.png" if tab == MOCKUP_TAB else f"app-{look}-{tab.lower()}.png"
        window.grab().save(str(out / name))
        pictures.append(out / name)
    window.browser.grab().save(str(out / f"browser-{look}.png"))
    pictures.append(out / f"browser-{look}.png")
    corner = window.browser.mapTo(window, window.browser.rect().topLeft())
    card = (corner.x(), corner.y(), window.browser.width(), window.browser.height())
    window.close()
    QApplication.processEvents()
    return pictures, title, card


def compare_browser(out, look, picture, window_box, title, mockup=None):
    """The mockup's Browser card, the app's, and how far apart they are, four times over,
    side by side, 12 px of magenta apart. ``window_box`` is where the card is in the window,
    (x, y, width, height). Returns the path written."""
    from PIL import Image, ImageChops

    x, y, w, h = window_box
    reference = Image.open(REFERENCE / f"{SCREENS[mockup or 'Main']}-{look}.webp").convert("RGB")
    reference = reference.crop((x, y + title, x + w, y + title + h))
    app = Image.open(picture).convert("RGB")
    apart = ImageChops.difference(reference, app.crop((0, 0, *reference.size)))
    apart = apart.point(lambda level: min(255, 4 * level))
    gap = 12
    sheet = Image.new("RGB", (3 * w + 2 * gap, max(h, app.height)), (255, 0, 255))
    for n, part in enumerate((reference, app, apart)):
        sheet.paste(part, (n * (w + gap), 0))
    path = out / f"browser-compare-{look}.png"
    sheet.save(path)
    return path


class Held:
    """An analysis that runs until the pictures are taken, saying it is solving the natural
    frequencies, and ends only when it is stopped."""

    progress = (None, "Natural frequencies: solving")

    def __init__(self):
        self.stopped = False

    def poll(self):
        from flexus.app.jobs import JobEvent

        return [JobEvent("cancelled")] if self.stopped else []

    def cancel(self):
        self.stopped = True


class HoldingRunner:
    def submit(self, fn, /, *args, **kwargs):
        return Held()


def point_at(widget, where):
    """Move the pointer over ``widget`` to ``where``, as the platform tells a widget, rather
    than as QTest does, which maps a place to a window offscreen otherwise than Qt does."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    QApplication.sendEvent(widget, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(where), QPointF(widget.mapToGlobal(where)),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def shoot_states(out, look):
    """The Browser in the states the mockups don't draw, side by side (--states). Returns
    the path written."""
    from PIL import Image
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from flexus.app import templates
    from flexus.gui.qt import boot
    from flexus.gui.qt.appearance import Appearance
    from flexus.gui.qt.window import MainWindow

    app = boot.application()
    pictures = []

    def window_of(runner=None):
        appearance = Appearance(None)
        appearance.choose(look)
        window = MainWindow(dialogs=Quiet(), settings=None, appearance=appearance,
                            runner=runner)
        window.setMinimumSize(0, 0)
        window.resize(1440, 900 - round(window.look.px("titleH")))
        window.show()
        wait(app, lambda: window.view.viewport is not None)
        window.reset_layout()
        return window

    def take(window):
        settle(app)
        path = out / f"state-{len(pictures)}.png"
        window.browser.grab().save(str(path))
        pictures.append(path)

    def solved(window):
        window.run_all()
        wait(app, lambda: not window.jobs.running)

    running = window_of(HoldingRunner())
    running.new_example("Portal frame (2D)")
    running.run_analysis()
    running.jobs.poll()
    take(running)
    running.stop_analysis()
    running.jobs.poll()
    running.close()
    window = window_of()
    project = templates.portal_frame()
    project.materials["Steel"].rho = 0.0
    window.session.load(project)
    solved(window)
    window.choose_study(2)
    take(window)
    refused = templates.portal_frame()
    refused.supports.clear()
    window.session.load(refused)
    solved(window)
    take(window)
    window.new_example("Portal frame (2D)")
    solved(window)
    window.edit_study_settings()  # one more element: the current study's results are out of date
    take(window)
    panel = window.browser_panel
    panel.open_filter()
    QTest.keyClicks(panel.field, "IPE")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    take(window)
    panel.close_filter(mouse=True)
    tree = panel.tree
    rect = tree.visualRect(tree.model().index_of(("part", "Supports")))
    point_at(tree.viewport(), rect.center())
    take(window)
    point_at(tree.viewport(), QPoint(tree.viewport().width() - 2, tree.viewport().height() - 2))
    tree.clearFocus()  # then Tab brings the keyboard back to the list
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    take(window)
    window.close()
    QApplication.processEvents()
    images = [Image.open(path).convert("RGB") for path in pictures]
    gap = 12
    sheet = Image.new("RGB", (sum(image.width for image in images) + gap * (len(images) - 1),
                              max(image.height for image in images)), (255, 0, 255))
    x = 0
    for image, path in zip(images, pictures, strict=True):
        sheet.paste(image, (x, 0))
        x += image.width + gap
        path.unlink()
    path = out / f"browser-states-{look}.png"
    sheet.save(path)
    return path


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


# ---- the examples' boards ---------------------------------------------------------------------

class Aim(NamedTuple):
    """Where the 3D picture of a board of an example looks from, as viz.VIEWS has views,
    (elevation, azimuth), and how near: its camera sees in perspective and the app's in parallel,
    so the app's is set where the board's picture has two ``nodes`` as far ``apart``, in parts of
    the view's width, and the first of them ``at`` as much of it across and down."""

    view: tuple
    nodes: tuple
    apart: float
    at: tuple


#: The near end's supports, nodes 1 and 14, in the Solid and SolidStress boards.
SOLID_AIM = Aim((24.0, -146.0), ((0.0, -1.5, 0.0), (0.0, 1.5, 0.0)), 0.24, (0.59, 0.81))
#: The ends of the front bottom chord, nodes 1 and 13, in the boards of loads, by their pictures'
#: names.
FRONT = (28.0, -120.0), ((0.0, -1.5, 0.0), (36.0, -1.5, 0.0))
LOADS_AIMS = {"loadcases": Aim(*FRONT, 0.691, (0.193, 0.758)),
              "combinations": Aim(*FRONT, 0.691, (0.193, 0.758)),
              "envelope": Aim(*FRONT, 0.688, (0.143, 0.739))}
#: The same nodes in the footbridge's boards of design data, the first with a taller 3D view; and
#: the feet at the ends of the office frame's front, nodes 1 and 5.
DESIGN_AIMS = {"designcode": Aim(*FRONT, 0.691, (0.193, 0.708)),
               "memberdesign": LOADS_AIMS["loadcases"],
               "memberdesignaisc": Aim((15.0, -126.0), ((0.0, 0.0, 0.0), (18.288, 0.0, 0.0)),
                                       0.394, (0.469, 0.748))}
#: The lengths about z, in m, that the MemberDesign board has typed: the first five pieces' of a top
#: chord, the footbridge's members 25 to 29.
DESIGN_TYPED = {25: 8.50, 26: 6.33, 27: 5.45, 28: 5.01, 29: 4.79}
#: The member the Solid board selects: cross beam C2, the footbridge's member 96.
SOLID_PICK = 96


def board_window(look):
    """The app and its window, shown in ``look`` at the size of a board less its title bar, and that
    title bar's height."""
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
    return app, window, title


def solve(app, window):
    """Run every study of the window's project."""
    window.run_all()
    wait(app, lambda: not window.jobs.running and all(
        window.session.results_of(sid) is not None for sid in window.session.project.studies))
    steady_solve_time(window)


def shoot_board(app, window, look, board, looked_from, out):
    """Save the window's picture as that of ``board``, its 3D view aimed. Returns the path."""
    aim(window, *looked_from)
    settle(app)
    path = out / f"{board}-app-{look}.png"
    window.grab().save(str(path))
    return path


def aim(window, view, nodes, apart, at):
    """Look at the model as a board's picture does (Aim). Where there is no 3D view, as
    without OpenGL, its words stand there, and nothing is to aim."""
    import numpy as np

    from flexus.app import viz

    viewport = window.view.viewport
    if viewport.kind == "none":
        return
    renderer = viewport.renderer
    camera = renderer.plotter.renderer.GetActiveCamera()
    width, height = renderer.plotter.render_window.GetSize()
    eye, up, right = viz.view_pose(*view)
    first, second = (np.array(node) - renderer.origin for node in nodes)
    per_metre = apart * width / np.hypot((first - second) @ right, (first - second) @ up)
    middle = (right * (first @ right - (at[0] - 0.5) * width / per_metre)
              + up * (first @ up - (0.5 - at[1]) * height / per_metre))
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(*middle)
    camera.SetPosition(*(middle + 200.0 * eye))
    camera.SetViewUp(0.0, 0.0, 1.0)
    camera.SetParallelScale(height / 2 / per_metre)
    renderer.camera_moved()
    renderer.plotter.renderer.ResetCameraClippingRange()
    viewport._render()


def shoot_solid(out, look):
    """The window as the Solid and SolidStress boards show it, in ``look``: the two pictures'
    paths, and the height of the boards' title bar."""
    from PySide6.QtWidgets import QApplication

    from flexus.app import templates
    from flexus.app import views as rules
    from flexus.core import units

    app, window, title = board_window(look)
    window.session.load(templates.footbridge())
    wait(app, lambda: window.view.viewport is not None)
    window.set_units(units.current().with_unit("area", "cm²").with_unit("inertia", "cm⁴"))
    solve(app, window)
    window.reset_layout()
    window.view.set_solid(True)
    window.view.item_actions["loads"].setChecked(False)  # the boards draw none
    pictures = []
    for board, tab in (("solid", "View"), ("solidstress", "Results")):
        if board == "solid":
            window.view.choose(rules.MODEL)
            window.select(("member", SOLID_PICK), reveal=True)
        else:
            window.select(None)
            window.view.set_scale_text("1")
            window.view.choose(rules.STRESS)
        choose_tab(app, window, tab)
        pictures.append(shoot_board(app, window, look, board, SOLID_AIM, out))
    window.close()
    QApplication.processEvents()
    return pictures, title


def shoot_loads(out, look):
    """The window as the LoadCases, Combinations and Envelope boards show it, in ``look``: the
    three pictures' paths, and the height of the boards' title bar."""
    from PySide6.QtWidgets import QApplication

    app, window, title = board_window(look)
    window.new_example("Footbridge 36 m")
    wait(app, lambda: window.view.viewport is not None)
    pictures = []
    for board in LOADS_AIMS:
        for table in list(window.table_pages.values()):
            window.results_panel.close_title(table.spec.title)
        window.reset_layout()
        if board == "envelope":
            solve(app, window)
            window.view.choose("Bending moment My")
            window.view.set_diagram_scale("4.5")  # the board's, 1 m = 4.5 kN·m
            window.results_panel.show_table("Plot")
            opened, picked = {("part", "Loads")}, ("member", 7)
        elif board == "combinations":
            window.open_table("combinations")
            opened = {("part", "Combinations"), ("combinations", "strength")}
            picked = "combination", 1
        else:
            window.open_table("member_loads")
            opened, picked = {("part", "Sections"), ("part", "Loads")}, ("load_case", 3)
        window.browser_panel.tree.set_open(opened)
        window.select(picked, reveal=True)
        choose_tab(app, window, "Results" if board == "envelope" else "Loads")
        pictures.append(shoot_board(app, window, look, board, LOADS_AIMS[board], out))
    window.close()
    QApplication.processEvents()
    return pictures, title


def shoot_design(out, look):
    """The window as the DesignCode, MemberDesign and MemberDesignAisc boards show it, in ``look``:
    the three pictures' paths, and the height of the boards' title bar."""
    from PySide6.QtWidgets import QApplication

    from flexus.app import templates
    from flexus.core.model.project import MemberDesign

    app, window, title = board_window(look)
    pictures = []
    for board in DESIGN_AIMS:
        project = (templates.office_frame() if board == "memberdesignaisc"
                   else templates.footbridge_with_combinations())
        if board == "memberdesign":
            for mid, length in DESIGN_TYPED.items():
                project.set_member_design(mid, MemberDesign(length_z=length))
        window.session.load(project)
        wait(app, lambda: window.view.viewport is not None)
        window.reset_layout()
        choose_tab(app, window, "Design")
        window.view.set_solid(board == "memberdesignaisc")
        opened, picked = set(), ("design", None)
        if board == "designcode":
            window.results_panel.show_table("Problems")
        else:
            if board == "memberdesign":
                solve(app, window)
                picked = "member", 30
            else:
                opened, picked = {("part", "Sections")}, ("member", 21)
            window.show_lengths(True)
            window.open_table("member_design")
        window.browser_panel.tree.set_open(opened)
        window.select(picked, reveal=True)
        window.message.setText("")  # what the window said of the project before
        pictures.append(shoot_board(app, window, look, board, DESIGN_AIMS[board], out))
    window.close()
    QApplication.processEvents()
    return pictures, title


def compare_board(out, look, board, picture, title, references=None):
    """The board's picture, from the folder ``references`` or the repository's, over the app's,
    12 px of magenta apart; or None if there is none."""
    from PIL import Image

    found = [folder / f"{board}-{look}.webp" for folder in (references, REFERENCE)
             if folder is not None and (folder / f"{board}-{look}.webp").exists()]
    if not found:
        return None
    reference = Image.open(found[0]).convert("RGB")
    reference = reference.crop((0, title, reference.width, reference.height))
    app = Image.open(picture).convert("RGB")
    gap = 12
    both = Image.new("RGB", (max(reference.width, app.width), reference.height + gap + app.height),
                     (255, 0, 255))
    both.paste(reference, (0, 0))
    both.paste(app, (0, reference.height + gap))
    path = out / f"{board}-compare-{look}.png"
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


#: What --screen draws beside boards of its own: their names, and what draws them.
BOARDS = {"solid": (("solid", "solidstress"), shoot_solid),
          "loads": (tuple(LOADS_AIMS), shoot_loads),
          "design": (tuple(DESIGN_AIMS), shoot_design)}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--screen", choices=("main", "settings", *BOARDS), default="main")
    parser.add_argument("--example", default="3D frame")
    parser.add_argument("--solve", action="store_true")
    parser.add_argument("--pick", default="")
    parser.add_argument("--looks", default=",".join(LOOKS))
    parser.add_argument("--tabs", default="Home")
    parser.add_argument("--match", action="store_true")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--references", type=pathlib.Path)
    parser.add_argument("--expand", default=None)
    parser.add_argument("--study", choices=("static", "modal", "buckling"))
    parser.add_argument("--browser-rows", choices=tuple(SCREENS))
    parser.add_argument("--states", action="store_true")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    for name in SCALING:
        os.environ.pop(name, None)
    if args.scale != 1:
        os.environ["QT_SCALE_FACTOR"] = f"{args.scale:g}"
    os.environ["FLEXUS_VIEWPORT"] = "image"
    if args.screen in BOARDS:
        boards, take = BOARDS[args.screen]
        for look in args.looks.split(","):
            pictures, title = take(args.out, look)
            for board, picture in zip(boards, list(pictures), strict=True):
                compared = compare_board(args.out, look, board, picture, title, args.references)
                if compared is None:
                    print(f"no picture of the board {board}-{look} to compare with")
                else:
                    pictures.append(compared)
            print("wrote", ", ".join(str(picture) for picture in pictures))
        return 0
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
    expand = None if args.expand is None else [name for name in args.expand.split(",") if name]
    for look in args.looks.split(","):
        pictures, title, card = shoot(args.out, look, args.example, args.solve, args.pick,
                                      tabs, expand, args.study, args.browser_rows)
        pictures.append(compare(args.out, look, pictures[0], title))
        pictures.append(compare_browser(args.out, look, pictures[-2], card, title,
                                        args.browser_rows))
        if args.states:
            pictures.append(shoot_states(args.out, look))
        print("wrote", ", ".join(str(picture) for picture in pictures))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

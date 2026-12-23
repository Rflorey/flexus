"""The Studies ribbon held to the Dynamics mockup (docs/design/mockups/Dynamics.dc.html) in
every look, as test_results_look.py holds the Results ribbon: each button the app has of the
mockup's Study and Run groups is as wide and high, and as far down the ribbon, as Chrome has
it (studies_mockup.py, measured in headless Edge, never the app's own numbers), the picture
against Edge's but for the glyphs, and each text's ink where the mockup's is, within
TEXT_SLACK. The buttons of the groups that wait for dynamics (Time functions, Damping,
Initial conditions, Queue, and the Output group) are left out, and the app has none of them.

The Browser's study rows are held to what U3 measured (test_browser_look.py), with four
studies in four states.
"""

from pathlib import Path

import numpy as np
import pytest
from flexus.gui.qt.window import TABS
from PIL import Image

from flexus.gui import themes
from flexus.gui.qt.browser import RowRole

from .allresults import MODAL, STATIC
from .pictures import extent, ink
from .studies_mockup import ORACLE
from .test_browser import rect_of, tree_of
from .test_results_look import (HEIGHT, LEVEL, TEXT_SLACK, WIDTH, centroid, crop,
                                level_of, picture, shown, snapped, where)

LOOKS = themes.NAMES
#: The mockup's buttons the app has, by name.
HAVE = ("New study", "Duplicate", "Settings", "Run", "Run all")
#: The colour token of a study's mark by its state, as the mockups draw them: the check of
#: a study that has run and the loop of one out of date are muted, Run's play the accent.
MARK_COLOURS = {"done": "muted", "stale": "muted", "running": "accent"}
LEFT_OUT = ("Time functions", "Damping", "Initial conditions", "Queue", "Probes", "Animation",
            "Export")


def reference(name):
    path = Path(__file__).parent / "studies_reference" / f"dynamics-{name}-ribbon.png"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def studies_buttons(window):
    """The Studies ribbon's buttons by their names, with the group each is in."""
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    return {button.defaultAction().iconText(): (button, group) for group in page.groups
            for button in group.buttons if not button.isHidden()}


def mockup_buttons(name):
    return {text: (rect, svg, colour, chevron) for text, rect, _bg, _w, _t, svg, colour, chevron
            in ORACLE[name]["ribbon"]["buttons"]}


def shift_for(window, name, group_title):
    """How far the app's group ``group_title`` stands from the mockup's, in px: the mockup has
    groups before it that the app leaves out (Time, before Run)."""
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    group = next(g for g in page.groups if g.title == group_title)
    ribbon_x, _ = where(window, window.ribbon)
    app_x = where(window, group)[0] - ribbon_x
    want = dict(ORACLE[name]["ribbon"]["groups"])[group_title]
    return app_x - want[0]


@pytest.mark.parametrize("name", LOOKS)
def test_the_ribbons_groups_and_buttons_are_the_mockups_and_leave_out_what_waits(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Studies")
    buttons = studies_buttons(window)
    assert list(buttons) == list(HAVE)
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    assert [g.title for g in page.groups] == ["Study", "Run"]
    assert not set(LEFT_OUT) & set(buttons)
    want = mockup_buttons(name)
    ribbon_x, ribbon_y = where(window, window.ribbon)
    close = min(TEXT_SLACK, 2)  # measured: widths 1 off at most, the first button of a group 0
    first_of = {"Study": "New study", "Run": "Run"}
    for text in HAVE:
        button, group = buttons[text]
        (x, y, w, h), *_ = want[text]
        bx, by = where(window, button)
        assert button.height() == h and abs(button.width() - round(w)) <= close, text
        assert abs(by - ribbon_y - snapped(y)) <= 1, text
        # Across the ribbon, from where its group stands in the mockup (each button before it
        # in the group, a pixel wider or narrower, moves it on).
        dx = shift_for(window, name, group.title)
        slack = close if first_of[group.title] == text else 2
        assert abs(bx - ribbon_x - round(x + dx)) <= slack, (text, bx - ribbon_x, x + dx)
    # A group's buttons are as far apart as the mockup's.
    for first, second in (("New study", "Duplicate"), ("Duplicate", "Settings"),
                          ("Run", "Run all")):
        (x1, _, w1, _), *_ = want[first]
        (x2, *_), *_ = want[second]
        gap = buttons[second][0].x() - (buttons[first][0].x() + buttons[first][0].width())
        assert abs(gap - round(x2 - (x1 + w1))) <= close, (first, second, gap)


@pytest.mark.parametrize("name", LOOKS)
def test_new_study_has_the_chevron_of_a_menu_and_the_others_have_none(
        qtbot, dialogs, settings, name):
    window, _ = shown(qtbot, dialogs, settings, name, "Studies")
    buttons = studies_buttons(window)
    want = mockup_buttons(name)
    for text in HAVE:
        assert (buttons[text][0].menu() is not None) == want[text][3], text
    assert buttons["New study"][0].menu() is window.new_study_menu


@pytest.mark.parametrize("name", LOOKS)
def test_the_group_names_are_where_the_mockup_has_them(qtbot, dialogs, settings, name):
    """"Study" and "Run" under their buttons, in the label font, centred in their groups
    (which are as wide as their buttons make them, so the mockup's label is moved by half the
    difference), their ink where Edge's is."""
    window, look = shown(qtbot, dialogs, settings, name, "Studies")
    pixels = picture(window)
    ref = reference(name)
    box = ORACLE[name]["ribbon"]
    groups = dict(box["groups"])
    page = window.ribbon.pages.widget(TABS.index("Studies"))
    for title in ("Study", "Run"):
        group = next(g for g in page.groups if g.title == title)
        label = next(t for t in box["labels"] if t[0].casefold() == title.casefold())
        _, x, y, w, h, *_ = label
        gx, gy = where(window, group)
        want_x, want_y, want_w, want_h = groups[title]
        assert group.height() == want_h  # as high as the mockup's
        ours = crop(pixels, window, gx, gy, group.width(), group.height())
        theirs = ref[snapped(want_y):snapped(want_y) + want_h]
        theirs = theirs[:, snapped(want_x):snapped(want_x) + round(want_w)]
        move = (group.width() - want_w) / 2  # the label stays centred
        edges = (int(x - want_x) - 2, int(y - want_y) + 3, int(x - want_x + w) + 3,
                 int(y - want_y + h) + 1)  # the label's own rows: not the buttons' descenders
        in_theirs = extent(ink(theirs, edges))
        shifted = (round(edges[0] + move), edges[1], round(edges[2] + move), edges[3])
        in_ours = extent(ink(ours, shifted))
        assert in_ours and in_theirs, (title, name)
        for axis, slack in ((0, TEXT_SLACK + 1), (1, TEXT_SLACK)):
            for side in (0, 1):
                got = in_ours[axis][side]  # (each from the corner of its own box)
                assert abs(got - in_theirs[axis][side]) <= slack, (
                    title, name, in_ours, in_theirs, move)


@pytest.mark.parametrize("name", LOOKS)
def test_the_ribbons_picture_is_the_mockups_where_the_buttons_are_alike(
        qtbot, dialogs, settings, name):
    """Each button's box within a few levels of Edge's with its icon and name masked, and each
    name's ink where Edge's is, centred where Chrome centres it."""
    window, look = shown(qtbot, dialogs, settings, name, "Studies")
    want = mockup_buttons(name)
    ribbon_x, ribbon_y = where(window, window.ribbon)
    pixels = picture(window)
    ref = reference(name)
    buttons = studies_buttons(window)
    checked = 0
    for text in ("Duplicate", "Settings", "Run all", "Run"):
        button, _ = buttons[text]
        (x, y, _w, h), (sx, sy, _sw, _sh), *_ = want[text]
        bx, by = where(window, button)
        width = button.width()
        ours = crop(pixels, window, bx, by, width, h)
        # (the mockup's Run group stands further along, past the Time group the app leaves out)
        theirs = ref[snapped(y):snapped(y) + h, snapped(x):snapped(x) + width]
        assert ours.shape == theirs.shape, text
        keep = np.ones(ours.shape[:2], bool)
        keep[2:-2, 6:-6] = False  # the icon and the name, which are held apart
        assert level_of(ours, theirs, keep) <= LEVEL, text
        # The icon, apart from the name: its ink within its own 20 px box, as far across and
        # down as Edge's (the mockup's SVG at the same place), so a glyph drawn 2 px off or
        # smaller fails here, which the masked picture above can't say.
        icon_box = (max(round(sx - x) - 2, 0), 0, round(sx - x) + 22, round(sy - y) + 21)
        icon_ours, icon_ref = extent(ink(ours, icon_box)), extent(ink(theirs, icon_box))
        assert icon_ours and icon_ref, text
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(icon_ours[axis][side] - icon_ref[axis][side]) <= TEXT_SLACK, (
                    text, "icon", icon_ours, icon_ref)
        box_ours = (0, 26, ours.shape[1], h - 1)
        in_ours, in_ref = extent(ink(ours, box_ours)), extent(ink(theirs, box_ours))
        assert in_ours and in_ref, text
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= TEXT_SLACK + 1, (
                    text, in_ours, in_ref)
        sub_ours, sub_ref = ours[26:h - 1], theirs[26:h - 1]
        cols = slice(3, ours.shape[1] - 3)
        (ox, oy), (rx, ry) = (centroid(part[:, cols], (0, 0, part[:, cols].shape[1],
                                                       part.shape[0]))
                              for part in (sub_ours, sub_ref))
        assert abs(oy - ry) <= 0.4 and abs(ox - rx) <= 1.5, (text, ox - rx, oy - ry)
        checked += 1
    assert checked == 4


@pytest.mark.parametrize("name", LOOKS)
def test_runs_icon_is_the_accent_and_the_others_the_muted_colour(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Studies")
    buttons = studies_buttons(window)
    want = mockup_buttons(name)
    pixels = picture(window)
    seen = {}
    for text in HAVE:
        button, _ = buttons[text]
        _, (sx, sy, sw, sh), colour, _ = want[text]
        (bx0, by0, *_), *_ = want[text]
        # The icon's 20 px box, in the button: where the mockup puts it.
        ix, iy = round(sx - bx0), round(sy - by0)
        bx, by = where(window, button)
        box = crop(pixels, window, bx + ix, by + iy, 20, 20)
        marked = box[(np.abs(box - box[0, 0]).sum(axis=2) > 60)]
        assert len(marked), text
        r, g, b = (int(v) for v in colour[4:-1].split(","))
        # The glyph's own ink, drawn in the look's colour: its most solid pixel is that colour
        # (measured exact in every look), Run's the accent and the other four the muted one.
        darkest = marked[np.argmax(np.abs(marked - box[0, 0]).sum(axis=1))]
        assert np.abs(darkest - np.array([r, g, b])).max() <= 6, (
            text, look.name, darkest, (r, g, b))
        seen[text] = darkest
    accent = seen["Run"]
    for text in HAVE:
        if text != "Run":
            assert np.abs(seen[text] - accent).max() > 40, (text, look.name)  # not the accent
            assert np.abs(seen[text] - seen["Duplicate"]).max() <= 6, (text, look.name)


# ---- the Browser's study rows --------------------

@pytest.mark.parametrize("name", LOOKS)
def test_four_studies_in_four_states_are_rows_of_the_height_and_marks_u3_measured(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Studies")
    window.run_all()
    window.new_study("modal")  # the fourth, not run
    window.choose_study(STATIC)
    window.studies.of(3).state = "stale"
    window.studies.of(4).started()
    window._show_studies()
    qtbot.wait(20)
    tree = tree_of(window)
    keys = [("study", sid) for sid in (1, 2, 3, 4)]
    heights = [rect_of(window, key).height() for key in keys]
    row = round(look.px("rowH"))
    assert heights == [row + 10, row, row, row]  # the current study has its second line
    marks = [tree.model().index_of(key).data(RowRole).mark for key in keys]
    assert marks == ["done", "done", "stale", "running"]
    # Each mark is drawn where the mockups put a study's check: 18 px in from the right, 12 px.
    pixels = picture(window)
    marks_seen = {}
    for key in keys[1:]:
        rect = rect_of(window, key)
        corner = tree.viewport().mapTo(window, rect.topLeft())
        x = corner.x() + rect.width() - 18 - tree.bleed
        y = corner.y() + (rect.height() - 12) // 2 + round(look.px("titleH"))
        part = pixels[y - round(look.px("titleH")):y - round(look.px("titleH")) + 12, x:x + 12]
        assert np.abs(part - part[0, 0]).max() > 30, key  # something is drawn there
        # ...in the colour of its state: the most solid pixel is that colour (a check for done,
        # the warning for out of date, the accent for a study running), to the rounding of
        # the anti-aliasing.
        state = tree.model().index_of(key).data(RowRole).mark
        solid = part.reshape(-1, 3)[np.argmax(np.abs(part - part[0, 0]).sum(axis=2).ravel())]
        marks_seen[state] = solid
    assert set(marks_seen) == set(MARK_COLOURS)
    for state, solid in marks_seen.items():
        c = themes.theme(name).color(MARK_COLOURS[state])
        assert np.abs(solid - np.array([c.r, c.g, c.b])).max() <= 40, (state, solid, c)
    dialogs.answers.append(("ask_save", "discard"))  # as the window closes after the test


def test_the_look_of_the_editing_field_is_the_looks_field(qtbot, dialogs, settings):
    window, look = shown(qtbot, dialogs, settings, "daylight", "Studies")
    tree = tree_of(window)
    assert tree.edit_study(MODAL)
    editor = tree.editor
    row = rect_of(window, ("study", MODAL))
    assert 0 < editor.height() <= row.height() and editor.width() > 40
    assert editor.font().pixelSize() == tree.look.font("fs", 400).pixelSize()
    tree.close_editor(keep=False)
    assert (WIDTH, HEIGHT) == (1440, 900)


# ---- at other display scales --------------------

@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_studies_buttons_keep_glyphs_in_and_the_chevron_off_the_name_at_125_and_150_percent(
        scale, name):
    """New study's chevron stands clear of its name, and every glyph's ink stays in its own
    box in its button, as the page is drawn at a display scale of 125 or 150 %
    (tests/gui_qt/scaled_studies.py, in a process of its own, as a scale can't be changed
    once the app is up)."""
    import json
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_studies"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name,
                               "PYTHONPATH": os.pathsep.join(
                                   [str(root / "src"), str(root), os.environ.get(
                                       "PYTHONPATH", "")])},
                          capture_output=True, text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    assert list(seen["buttons"]) == list(HAVE)
    for text, button in seen["buttons"].items():
        left, top, side = button["box"]
        assert button["icon"], text
        first, first_row, last, last_row = button["icon"]
        assert left - 1 <= first and last <= left + side + 1, (text, button)
        assert top - 1 <= first_row and last_row <= top + side + 1, (text, button)
        assert 0 <= first and last < button["w"], (text, button)
        # and centred in it, to a device pixel and a half (measured: within 1), so a glyph
        # drawn a couple of px off fails
        assert abs((first + last) / 2 - (left + side / 2)) <= 1.5, (text, button)
    new = seen["buttons"]["New study"]
    # blank columns between the name and the chevron
    assert new["chevron_inside"] and new["apart"] >= 2, new

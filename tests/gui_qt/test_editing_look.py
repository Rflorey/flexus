"""U8 held to the mockups, in every look.

The ribbon component is held to the Multibody mockup's Model tab (model_mockup.py, measured in
headless Edge with the fonts the app bundles by model_measure.py, never the app's own numbers):
a probe page of the mockup's own groups, laid out by the same RibbonButton and RibbonGroup the
Geometry, Model and Loads tabs use, has every button as wide and high, and as far across and
down, as Chrome has it, its picture within a few levels of Edge's but for the glyphs, each
text's ink where the mockup's is (within TEXT_SLACK); and the three new tabs are laid out as
that page is: the buttons' height and place, the gap between them, their groups' height, the
names under them and the rules between the groups.

The editors are held to U4's boxes: an editable box idle is pixel for pixel what U4 draws (a
select's chevron aside, which the mockup draws and U4 left out), and the focus ring, the error
outline and message, the ticks and the Add and Cancel buttons are drawn in each look's own
tokens.
"""

import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication

from flexus.app import editing
from flexus.gui.qt.chrome import ICON, text_width
from flexus.gui.qt.look import unhinted
from flexus.gui.qt.properties import FieldBox, FieldEdit, SelectBox, TickBox
from flexus.gui.qt.window import TABS

from .model_mockup import ORACLE
from .pictures import extent, ink, rgb
from .test_properties_look import drawn, panel_picture, rect_of
from .test_results_look import (LEVEL, LOOKS, TEXT_SLACK, centroid, crop, level_of, picture,
                                shown, snapped, where)

#: The Model tab's groups of the Multibody mockup, with the icon of each button.
MODEL = (("Bodies", (("Rigid body", "rigid"), ("Flexible body (from FEA)", "flexBody"),
                     ("Ground", "ground"))),
         ("Joints", (("Revolute", "revolute"), ("Prismatic", "prismatic"),
                     ("Spherical", "spherical"), ("Fixed", "fixed"))),
         ("Drivers", (("Motion", "motion"), ("Force", "force"), ("Actuator", "actuator"))),
         ("Contact", (("Pairs", "contact"),)))
#: The new tabs, as the app lays them out.
NEW_TABS = {"Geometry": (("Add", ("Node", "Member")), ("Edit", ("Delete",))),
            "Model": (("Properties", ("Section", "Material")), ("Supports", ("Support",)),
                      ("Tables", ("Tables",))),
            "Loads": (("Load cases", ("New case",)), ("Loads", ("Point load", "Member load")),
                      ("Gravity", ("Self-weight",)),
                      ("Combinations", ("New combination", "Generate", "Table")))}


def reference(name):
    path = Path(__file__).parent / "model_reference" / f"multibody-{name}-ribbon.png"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def mockup(name):
    return ORACLE[name]["ribbon"]


def mockup_buttons(name):
    return {text: (rect, svg, colour) for text, rect, _bg, _w, _t, svg, colour, _c
            in mockup(name)["buttons"] if text != "Collapse ribbon"}


def probe(window):
    """The mockup's Model tab, made of the app's own ribbon parts: a page of its groups. Its
    buttons by name, with the group each is in."""
    page = window.ribbon.add_page("Probe")
    found = {}
    for title, buttons in MODEL:
        actions = []
        for text, icon in buttons:
            action = QAction(text, window)
            action.setProperty(ICON, icon)
            actions.append(action)
        group = page.add_group(title, actions)
        for button in group.buttons:
            found[button.defaultAction().text()] = (button, group)
    window.command_bar.tabs[-1].click()
    QApplication.processEvents()
    return page, found


def snap_to(value):
    return int(np.floor(value + 0.5))


# ---- the ribbon, as the Model tab ---------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_models_buttons_groups_and_rules_are_laid_out_as_chrome_lays_them(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Home")
    page, found = probe(window)
    want = mockup_buttons(name)
    box = mockup(name)
    ribbon_x, ribbon_y = where(window, window.ribbon)
    assert window.ribbon.height() == box["rect"][3]
    close = min(TEXT_SLACK, 2)
    for text, (button, group) in found.items():
        (x, y, w, h), *_ = want[text]
        bx, by = where(window, button)
        assert button.height() == h and abs(button.width() - round(w)) <= 1, text
        # Chrome puts the mockup's half pixel (5.5, 4.5) on the pixel below, Qt's centring on
        # the one above, as it does on every tab (test_chrome's ribbon group test holds that
        # to the pixel, the odd pixel going below): each button is 1 px above the mockup's.
        assert by - ribbon_y == snap_to(y) - 1 == math.floor(y), text
        # Across the ribbon, from where its group stands (each button before it, a px wider or
        # narrower than Chrome's fractions, moves what follows on), the groups, from the first
        # button of the ribbon, within the sum of those.
        gx, _ = where(window, group)
        move = gx - ribbon_x - dict(mockup(name)["groups"])[group.title][0]
        before = sum(len(b) for t, b in MODEL[:[t for t, _ in MODEL].index(group.title)])
        # (measured: 0.4 px a button before it, 4.0 px after the 10 before Contact)
        assert abs(move) <= 0.45 * before + 0.5, (group.title, move)
        assert abs(bx - ribbon_x - round(x + move)) <= 2, (text, bx - ribbon_x, x + move)
    groups = dict(box["groups"])
    for group in page.groups:
        gx, gy, gw, gh = groups[group.title]
        # (as wide as its buttons: each a px off Chrome's fraction at most, and the 12 px of
        # padding the same)
        assert group.height() == gh and abs(group.width() - gw) <= 2, (
            group.title, group.width(), gw)
    for rule, (_rx, _ry, rw, rh) in zip(
            [w for w in page.children() if w.__class__.__name__ == "RibbonRule"],
            box["rules"], strict=True):
        assert rule.height() == rh + 20 and rule.width() == 9 and rw == 1  # 10 px short each end
    # A group's buttons are 2 px apart, and the names under them are centred in their groups.
    for _title, buttons in MODEL:
        names = [text for text, _ in buttons]
        for first, second in zip(names, names[1:], strict=False):
            (x1, _, w1, _), *_ = want[first]
            (x2, *_), *_ = want[second]
            gap = found[second][0].x() - (found[first][0].x() + found[first][0].width())
            assert abs(gap - round(x2 - (x1 + w1))) <= close, (first, second, gap)


@pytest.mark.parametrize("name", LOOKS)
def test_the_models_picture_is_the_mockups_where_the_buttons_are_alike(
        qtbot, dialogs, settings, name):
    """Each button's box within a few levels of Edge's with its icon and name masked, the icon's
    ink and each name's ink where Edge's is, and the name centred where Chrome centres it."""
    window, look = shown(qtbot, dialogs, settings, name, "Home")
    page, found = probe(window)
    want = mockup_buttons(name)
    pixels = picture(window)
    ref = reference(name)
    checked = 0
    for text, (button, _group) in found.items():
        (x, y, _w, h), (sx, sy, _sw, _sh), _colour = want[text]
        bx, by = where(window, button)
        width = button.width()
        ours = crop(pixels, window, bx, by, width, h)
        theirs = ref[snapped(y):snapped(y) + h, snapped(x):snapped(x) + width]
        assert ours.shape == theirs.shape, text
        keep = np.ones(ours.shape[:2], bool)
        keep[2:-2, 6:-6] = False
        assert level_of(ours, theirs, keep) <= LEVEL, text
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
    assert checked == 11


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("tab", list(NEW_TABS))
def test_the_new_tabs_are_laid_out_as_the_model_tab_is(qtbot, dialogs, settings, name, tab):
    """Geometry, Model and Loads: groups of buttons as high as the mockup's, at its height
    down the ribbon, 2 px apart, at least 52 px wide, as the groups' height and rules and the
    names under them in the mockup, which centres each in its group."""
    window, look = shown(qtbot, dialogs, settings, name, tab)
    page = window.ribbon.pages.widget(TABS.index(tab))
    box = mockup(name)
    ribbon_x, ribbon_y = where(window, window.ribbon)
    first = box["buttons"][0]
    (_, y, _, height) = first[1]
    assert [(g.title, [b.defaultAction().iconText() for b in g.buttons])
            for g in page.groups] == [(t, list(b)) for t, b in NEW_TABS[tab]]
    group_h = dict(box["groups"])["Bodies"][3]
    label = box["labels"][0]
    rules = [w for w in page.children() if w.__class__.__name__ == "RibbonRule"]
    assert len(rules) == len(page.groups) - 1
    for group in page.groups:
        gx, gy = where(window, group)
        assert group.height() == group_h
        previous = None
        for button in group.buttons:
            bx, by = where(window, button)
            assert button.height() == height
            assert by - ribbon_y == snap_to(y) - 1  # 1 px above the mockup's, as the probe's
            name = button.defaultAction().iconText()
            # as wide as its name, 12 px at 500, with 8 px each side, and at least 52 px; a
            # menu's button (Tables) has the chevron after its name, 2 px on, 12 px wide
            chevron = 2 + 12 if button.menu() is not None else 0
            assert button.width() == max(52, round(text_width(
                unhinted(look.font(12, 500)), name) + chevron + 16 + 0.49)), name
            assert button.sizeHint() == button.size()
            if previous is not None:
                assert button.x() - (previous.x() + previous.width()) == 2
            previous = button
        # the name under the buttons: its 13 px line where the mockup puts it in its group
        # (the group's top is 1 px down the ribbon), centred across it
        title = group.label
        assert title.height() == 13
        assert abs(title.y() - (label[2] - dict(box["groups"])["Bodies"][1])) <= 2
        assert abs(title.geometry().center().x() - group.width() / 2) <= 1.5
    for rule in rules:
        assert rule.height() == group_h and rule.width() == 9  # 10 px short of the border, each end
    # no more buttons than the app has commands, none left blank
    assert all(b.icon_name() for g in page.groups for b in g.buttons)


@pytest.mark.parametrize("name", LOOKS)
def test_the_new_tabs_icons_are_in_the_looks_muted_colour(qtbot, dialogs, settings, name):
    """Every icon of the Model tab is drawn in the muted colour of the look, as it is in the
    mockup; the new tabs' are too, and their names in the text colour."""
    window, look = shown(qtbot, dialogs, settings, name, "Geometry")
    want = mockup(name)["buttons"][0][6]
    muted = look.color("muted")
    assert f"rgb({muted.red()}, {muted.green()}, {muted.blue()})" == want
    for tab in NEW_TABS:
        window.command_bar.tabs[TABS.index(tab)].click()
        QApplication.processEvents()
        pixels = picture(window)
        page = window.ribbon.pages.widget(TABS.index(tab))
        for group in page.groups:
            for button in group.buttons:
                if button.defaultAction().isChecked():
                    continue
                bx, by = where(window, button)
                part = crop(pixels, window, bx, by, button.width(), button.height())
                icon = part[8:23, :]  # the icon's rows, above the name's
                back = look.color("cardBg")
                far = np.abs(icon - np.array([back.red(), back.green(), back.blue()])).max(axis=2)
                dark = icon.reshape(-1, 3)[far.reshape(-1).argmax()]
                assert np.abs(dark - np.array([muted.red(), muted.green(), muted.blue()])
                              ).max() <= 30, (tab, button.defaultAction().iconText(), dark)


# ---- the editors, as U4's boxes -----------------------------------------------------------------

def editable_doc(controls):
    """A member's DEFINITION with a select, a box of numbers and a number with a unit, as the
    mockup lists them, with or without the controls that make them editors."""
    from flexus.app.inspector import Doc, Line, Section

    def line(kind, label, values, unit="", *keys):
        made = tuple(editing.Control(key, text, "choice" if kind == "box" else "number",
                                     (("a", "a"),) if kind == "box" else ())
                     for key, text in zip(keys, values, strict=True)) if controls else ()
        return Line(kind, label, values, unit=unit, controls=made)

    lines = (line("box", "Section", ("CHS 168.3×8",), "", "members.section"),
             line("box", "Material", ("S355",), "", "members.material"),
             line("boxes", "Position", ("0", "−12.5", "3"), "m", "nodes.x", "nodes.y", "nodes.z"),
             line("boxes", "Roll", ("0",), "°", "members.roll"),
             line("box", "Releases", ("none",), "", "members.releases"))
    return Doc("member", "member", "Member B7", "Bottom chord",
               (Section("definition", "Definition", lines),))


@pytest.mark.parametrize("name", LOOKS)
def test_an_editable_box_idle_is_pixel_for_pixel_what_u4_draws(qtbot, dialogs, settings, name):
    """The same rows with and without their controls: numbers in boxes and a name's box are
    identical in every pixel; a select is too, but for its chevron, which the mockup draws."""
    window, panel, look = drawn(qtbot, dialogs, settings, "Main", name)
    panel.show_doc(editable_doc(False))
    qtbot.wait(20)
    plain = panel_picture(window, panel)
    plain_rects = [(row.line.label, [rect_of(c, panel) for c in row.cells])
                   for row in panel.section("definition").rows]
    panel.show_doc(editable_doc(True))
    qtbot.wait(20)
    editable = panel_picture(window, panel)
    rects = [(row.line.label, [rect_of(c, panel) for c in row.cells])
             for row in panel.section("definition").rows]
    assert plain_rects == rects  # the same boxes in the same places
    assert plain.shape == editable.shape
    mask = np.ones(plain.shape[:2], bool)
    selects = [c for row in panel.section("definition").rows for c in row.cells
               if isinstance(c, SelectBox)]
    assert len(selects) == 3 and [isinstance(c, FieldEdit) for row in panel.section(
        "definition").rows for c in row.cells].count(True) == 4
    for box in selects:
        x, y, w, h = rect_of(box, panel)
        mask[y:y + h, x + w - 30:x + w] = False  # the chevron's room
    different = np.abs(plain - editable).max(axis=2) > 0
    assert not (different & mask).any(), np.argwhere(different & mask)[:5]
    # the chevron itself: its 14 px box 9 px in from the right, so its ink is centred 16 px in
    x, y, w, h = rect_of(selects[0], panel)
    region = np.abs(plain - editable).max(axis=2)[y:y + h, x + w - 30:x + w] > 0
    cols = np.flatnonzero(region.any(axis=0))
    rows = np.flatnonzero(region.any(axis=1))
    assert abs((cols[0] + cols[-1]) / 2 + (x + w - 30) - (x + w - 16)) <= 1  # 15.5 px in
    assert abs((rows[0] + rows[-1]) / 2 - (h - 1) / 2) <= 0.5  # and centred in the box's height
    assert cols[-1] - cols[0] + 1 <= 9  # ink within the 14 px box, a chevron's width
    assert 4 <= rows[-1] - rows[0] + 1 <= 6  # measured 8 x 5: a chevron's height
    # in the look's muted colour: its darkest pixel, over the field colour, within a few levels
    part = editable[y:y + h, x + w - 30:x + w]
    ink_at = np.argwhere(region)
    darkest = min((part[r, c] for r, c in ink_at), key=lambda px: int(px.sum())
                  if not look.dark else -int(px.sum()))
    muted = look.color("muted")
    assert np.abs(darkest - np.array([muted.red(), muted.green(), muted.blue()])).max() <= 30


@pytest.mark.parametrize("name", LOOKS)
def test_the_focus_ring_and_the_error_outline_are_the_looks_tokens(qtbot, dialogs, settings, name):
    window, panel, look = drawn(qtbot, dialogs, settings, "Main", name)
    panel.show_doc(editable_doc(True))
    qtbot.wait(20)
    box = panel.field("nodes.y")
    with qtbot.waitActive(window):
        window.activateWindow()
    box.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    def edge(widget, dx=0):
        image = widget.grab().toImage()
        return rgb(image)[1, image.width() // 2 + dx]  # 2 px of ring: the second row

    ring = look.color("accent")
    assert np.abs(edge(box) - np.array([ring.red(), ring.green(), ring.blue()])).max() <= 3
    panel.show_error("nodes.y", "Y must be a number, not 'abc'.")
    qtbot.wait(20)
    box = panel.field("nodes.y")
    warning = look.color("warning")
    assert np.abs(edge(box) - np.array([warning.red(), warning.green(), warning.blue()])).max() <= 3
    row = next(r for r in panel.section("definition").rows if r.line.label == "Position")
    message = row._error_cells[0]
    assert message.palette().color(message.foregroundRole()) == warning
    assert message.font().pointSizeF() == look.font("fsSm").pointSizeF()  # the small text
    # an outline on a select and a tick too
    panel.show_error("members.section", "no")
    qtbot.wait(20)
    select = panel.field("members.section")
    assert select.error and np.abs(edge(select) - np.array(
        [warning.red(), warning.green(), warning.blue()])).max() <= 3


@pytest.mark.parametrize("name", LOOKS)
def test_the_new_forms_add_and_cancel_and_the_ticks_use_the_looks_tokens(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Model")
    with qtbot.waitActive(window):
        window.activateWindow()
    window.select(("node", 1))
    window.add_part("support")
    qtbot.wait(20)
    panel = window.properties_panel
    rows = panel.section("definition").rows
    add, cancel = rows[-1].cells
    assert (add.text(), cancel.text()) == ("Add", "Cancel")
    assert add.role == "primary" and cancel.role == "link"
    pixels = picture(window)
    ax, ay = where(window, add)
    accent = look.color("accent")
    centre = pixels[ay - round(look.px("titleH")) + 2, ax + add.width() // 2]
    assert np.abs(centre - np.array([accent.red(), accent.green(), accent.blue()])).max() <= 3
    # a ticked box is the accent, an unticked one the field colour ruled in the border
    ticks = [c for c in rows[-2].cells if isinstance(c, TickBox)]
    assert [t.checked for t in ticks] == [True] * 6
    tick_x, tick_y = where(window, ticks[0])
    inside = pixels[tick_y - round(look.px("titleH")) + (ticks[0].height() - 14) // 2 + 2,
                    tick_x + 2]
    assert np.abs(inside - np.array([accent.red(), accent.green(), accent.blue()])).max() <= 3
    ticks[0].toggle()
    qtbot.wait(20)
    ticks = [c for c in panel.section("definition").rows[-2].cells if isinstance(c, TickBox)]
    assert not ticks[0].checked
    pixels = picture(window)
    tick_x, tick_y = where(window, ticks[0])
    field_colour = look.color("field")
    inside = pixels[tick_y - round(look.px("titleH")) + (ticks[0].height() - 14) // 2 + 7,
                    tick_x + 7]
    assert np.abs(inside - np.array([field_colour.red(), field_colour.green(),
                                     field_colour.blue()])).max() <= 3


def test_editing_widgets_are_what_properties_tests_expect_of_a_box():
    """A select is a FieldBox (U4's tests read the boxes of a row as those); a number's editor
    is a line edit, and takes its place as one of the row's cells."""
    assert issubclass(SelectBox, FieldBox) and not issubclass(FieldEdit, FieldBox)


@pytest.mark.parametrize("name", LOOKS)
def test_the_new_forms_add_is_the_settings_ok_in_size_and_cancel_clears_it(
        qtbot, dialogs, settings, name):
    """Add is 88 px wide as the Settings mockup's OK is, a control high, Cancel the width its
    words give it, and they do not overlap (the stylesheet's least width must not widen them)."""
    window, look = shown(qtbot, dialogs, settings, name, "Geometry")
    window.select(("node", 2))
    window.add_part("member")
    qtbot.wait(20)
    add, cancel = window.properties_panel.section("definition").rows[-1].cells
    height = round(look.px("ctrlH"))  # 30 px in Daylight, as the OK's
    assert (add.width(), add.height()) == (88, height) == (add.sizeHint().width(), height)
    assert cancel.width() == cancel.sizeHint().width() and cancel.height() == height
    assert add.x() + add.width() + 8 == cancel.x()  # 8 px between them, none over


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_editing_parts_are_single_device_pixel_lines_at_125_and_150_percent(scale, name):
    """The rules between the new tabs' groups and the panel's, a number box's focus ring and its
    error ring, a select's, a tick box's border and its ring, and the New form's Add, drawn at a
    display scale that puts them between device pixels (tests/gui_qt/scaled_editing.py, in a
    process of its own, as a scale can't be changed once the app is up): each rule and border
    one device pixel thick, each ring as thick as 2 px is at the scale, with no fainter second
    line beside it, and Add as wide as 88 px is, Cancel 8 px after."""
    import json
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_editing"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name,
                               "PYTHONPATH": os.pathsep.join(
                                   [str(root / "src"), str(root), os.environ.get(
                                       "PYTHONPATH", "")])},
                          capture_output=True, text=True, check=True, timeout=240)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    factor = float(scale)
    assert seen["scale"] == factor
    ring = int(2 * factor)  # a 2 px ring, in whole device pixels
    for part, (runs, stray) in seen["parts"].items():
        assert stray == 0, (part, stray)
        if part.endswith("ring") and part.startswith(("focus", "error", "select")):
            assert runs == [ring], (part, runs)
        elif part in ("tick-ring", "tick-ring-row"):
            assert runs == [ring, ring], (part, runs)  # its two sides
        elif part == "tick-border":
            assert runs == [1, 1], (part, runs)  # its two sides
        elif part == "add-button":
            assert len(runs) == 1, (part, runs)  # one run, no seam
        else:
            assert runs == [1], (part, runs)  # a rule
    width_device, width, gap, _height = seen["add"]
    assert width == 88 and width_device == round(88 * factor) and gap == 8


# ---- the finer points of the new tabs' icons and names, the rings and Mixed ---------------------

#: Where the ink of the Node icon starts down its button, and the new tabs' icons' greatest
#: height, as measured in each look (Daylight 4, Drafting and Graphite 3, Midnight 4).
NODE_ICON_TOP = {"daylight": 4, "drafting": 3, "graphite": 3, "midnight": 4}


def farthest(part, back):
    """The pixel of ``part`` (rows of RGB) farthest from the colour ``back``."""
    flat = part.reshape(-1, 3)
    return flat[np.abs(flat - np.array(back)).sum(axis=1).argmax()]


def rgb_of(colour):
    return [colour.red(), colour.green(), colour.blue()]


@pytest.mark.parametrize("name", LOOKS)
def test_the_new_tabs_icons_and_names_are_where_and_what_colour_the_mockup_has_them(
        qtbot, dialogs, settings, name):
    """Each icon's ink within a 16 px square starting where Edge's does (the Node icon's ink
    4 px down its button in Daylight), the icon in the muted colour and the name in the text
    colour, and the checked Self-weight's icon in the accent, on the soft accent."""
    window, look = shown(qtbot, dialogs, settings, name, "Geometry")
    muted, text = rgb_of(look.color("muted")), rgb_of(look.color("text"))
    back = rgb_of(look.color("cardBg"))
    seen = 0
    for tab in NEW_TABS:
        window.command_bar.tabs[TABS.index(tab)].click()
        QApplication.processEvents()
        pixels = picture(window)
        for group in window.ribbon.pages.widget(TABS.index(tab)).groups:
            for button in group.buttons:
                bx, by = where(window, button)
                part = crop(pixels, window, bx, by, button.width(), button.height())
                checked = button.defaultAction().isChecked()
                fill = rgb_of(look.color("accentSoft")) if checked else back
                far = np.abs(part - np.array(fill)).max(axis=2) > 60
                icon_rows = np.flatnonzero(far[:24].any(axis=1))
                assert icon_rows.size and icon_rows[-1] - icon_rows[0] + 1 <= 16, button.text()
                if button.defaultAction().iconText() == "Node":
                    assert icon_rows[0] == NODE_ICON_TOP[name]
                icon_ink = farthest(part[:24], fill)
                want = rgb_of(look.color("accent")) if checked else muted
                assert np.abs(icon_ink - np.array(want)).max() <= 30, (
                    button.defaultAction().iconText(), icon_ink, want)
                name_ink = farthest(part[24:button.height() - 1], fill)
                assert np.abs(name_ink - np.array(text)).max() <= 30, (
                    button.defaultAction().iconText(), name_ink, text)
                seen += 1
    assert seen == sum(len(names) for groups in NEW_TABS.values() for _title, names in groups)
    assert window.self_weight_action.isChecked()  # the example includes it: the checked state


@pytest.mark.parametrize("name", LOOKS)
def test_mixed_is_drawn_in_the_faint_colour_in_a_select_and_in_a_number_box(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Geometry")
    with qtbot.waitActive(window):
        window.activateWindow()
    window.session.edit("x", lambda p: setattr(p.members[1], "roll", 10.0))
    window.select(("many", (("member", 1), ("member", 2), ("member", 3))))
    window.browser_panel.tree.setFocus()  # no caret in a box
    qtbot.wait(20)
    panel = window.properties_panel
    faint = np.array(rgb_of(look.color("faint")))
    field = np.array(rgb_of(look.color("field")))
    for key in ("members.section", "members.roll"):
        box = panel.field(key)
        assert box.control.mixed
        image = rgb(box.grab().toImage()).astype(int)
        ink = farthest(image[3:-3, 3:box.width() - 30], field)
        assert np.abs(ink - faint).max() <= 30, (key, ink, faint)
    dialogs.answers.append(("ask_save", "discard"))  # the roll was edited


@pytest.mark.parametrize("name", LOOKS)
def test_the_rings_are_exactly_2_px_on_every_side_and_the_message_is_where_the_mockup_puts_it(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Geometry")
    with qtbot.waitActive(window):
        window.activateWindow()
    window.select(("member", 2))
    panel = window.properties_panel
    field_colour = np.array(rgb_of(look.color("field")))
    for kind, token in (("focus", "accent"), ("error", "warning")):
        if kind == "focus":
            panel.field("members.roll").setFocus(Qt.FocusReason.TabFocusReason)
        else:
            panel.show_error("members.roll", "The roll angle must be a number, not 'abc'.")
        qtbot.wait(20)
        box = panel.field("members.roll")
        image = rgb(box.grab().toImage()).astype(int)
        h, w = image.shape[:2]
        ring = np.array(rgb_of(look.color(token)))
        middle_row, middle_col = image[h // 2], image[:, w // 2]
        for line in (middle_col, middle_col[::-1], middle_row, middle_row[::-1]):
            assert (np.abs(line[:2] - ring).max(axis=1) <= 3).all(), (kind, line[:3], ring)
            assert np.abs(line[2] - field_colour).max() <= 3, (kind, line[:4])  # exactly 2 px
    # the reason: at the values' column, 4 px under the boxes, 16 px high, in the warning
    row = next(r for r in panel.section("definition").rows if r.line.label == "Roll")
    message = row._error_cells[0]
    assert message.x() == box.x() and message.height() == 16
    assert message.y() == box.y() + box.height() + 4
    x, y = where(window, message)
    part = crop(picture(window), window, x, y, message.width(), message.height())
    back = part[0, 0]
    ink = farthest(part, back)
    assert np.abs(ink - np.array(rgb_of(look.color("warning")))).max() <= 30


@pytest.mark.parametrize("name", LOOKS)
def test_a_tick_boxes_keyboard_ring_shows_whole_on_all_four_sides(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, "Model")
    with qtbot.waitActive(window):
        window.activateWindow()
    window.select(("node", 1))
    tick = window.properties_panel.field("supports.ux")
    tick.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    image = rgb(tick.grab().toImage()).astype(int)
    top = (tick.height() - 14) // 2
    ring = np.array(rgb_of(look.color("accent")))
    mid_x, mid_y = 7, top + 7
    for line in (image[top:top + 14, mid_x], image[top:top + 14, mid_x][::-1],
                 image[mid_y, 0:14], image[mid_y, 0:14][::-1]):
        assert (np.abs(line[:2] - ring).max(axis=1) <= 3).all(), line[:3]  # 2 px, from the edge
    assert tick.width() == tick.sizeHint().width()  # the box stays where U4 puts it: x = 0

"""A2b held to its mockups (docs/design/mockups/Agents, AgentAsk and AgentOn .dc.html), in every
look at 100 % (and in a process of its own at 125 %, scaled_agent.py): Settings ▸ AI agents, the
Allow an agent? dialog and where it opens, and the status bar's agent item with its menu. Each
part is where Chrome lays the mockup out and paints it (agent_mockup.py, measured by
agent_measure.py in headless Edge); colours are read from the ink. Linux's font engine draws
words a little differently: off Windows the slack is looser."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from flexus.gui import themes
from flexus.gui.qt import agentask, agents_page
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.studycard import advance

from . import agent_mockup as am
from .pictures import apart, at
from .test_results_look import shown
from .test_units_look import css, ink_rows, px

WINDOWS = sys.platform == "win32"
#: Where a box stands: to a px where Chrome and Qt lay out alike.
SLACK = 1 if WINDOWS else 3
#: A place a text's width decides: Qt's widths differ from Chrome's by a few px.
WIDE = 3.5 if WINDOWS else 7.0
#: How far a colour read from the ink may be from the mockup's, in a channel.
NEAR = 3
#: The status item's words are a label's, which draws Drafting's 11.5 px at 12: that much wider.
ITEM_SLACK = {"drafting": 8 if WINDOWS else 12}
#: Where the mockup's page has the dialog's client area: inside its border, under its header.
LEFT, TOP = 1, 41


def client(rect):
    return (rect[0] - LEFT, rect[1] - TOP, rect[2], rect[3])


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def close(found, want, slack):
    return all(abs(a - b) <= s for a, b, s in zip(found, want, slack, strict=True))


def rect_of(q):
    return (q.x(), q.y(), q.width(), q.height())


def chrome_font(text, look, size, weight):
    """The mockup's words ``text`` are set at ``size`` (px or token) and ``weight``."""
    assert (text["size"], text["weight"]) == (f"{look.px(size):g}px", str(weight)), text


def pretend_connected(window):
    """The window as with an agent connected since 14:02, twelve changes made."""
    link = window.agent_link
    link._caller = SimpleNamespace(drop=lambda: None)  # what makes it connected
    link.client, link.since, link.changes = "Claude Code", "14:02", 12
    link.changed.emit()


# ---- Settings ▸ AI agents ----------------------------------------------------------------------

@pytest.fixture(params=themes.NAMES)
def page(request, window, qtbot):
    window.appearance.choose(request.param)
    look = Look(request.param)
    pretend_connected(window)
    window.agent_link.access.enabled = True
    window.units_choice.begin()
    window.agent_link.access.begin()
    dialog = SettingsDialog(window.appearance, window, window.units_choice, "AI agents",
                            window.agent_link)
    restyle_all(dialog, look)
    dialog.show()
    qtbot.addWidget(dialog)
    pump()
    yield dialog, look, am.ORACLE["Agents"][request.param]
    dialog.reject()
    window.agent_link._caller = None


def layout_of(look):
    return agents_page.page_layout(
        look, lambda text, size, weight: advance(look, text, look.px(size), weight))


def test_the_pages_parts_are_where_the_mockup_lays_them(page):
    dialog, look, mock = page
    parts = layout_of(look)
    heading = mock["heading"]["texts"][0]
    assert close((parts["heading"].x(), parts["heading"].y()), client(
        (heading["x"], heading["base"], 0, 0))[:2], (SLACK, SLACK))
    chrome_font(heading, look, 20, 600)
    for name, paragraph in zip(("intro", "note"), mock["paragraphs"], strict=False):
        first = paragraph["texts"][0]
        if WINDOWS:  # broken where Chrome breaks it
            assert [line for line, _at in parts[name]] == paragraph["lines"]
        assert abs(parts[name][0][1].y() - (first["base"] - TOP)) <= SLACK
        chrome_font(first, look, "fs" if name == "intro" else "fsSm", 400)
    for name, label in zip(("access", "connected", "setup"), mock["labels"], strict=True):
        text = label["texts"][0]
        assert abs(parts[name].y() - (text["base"] - TOP)) <= SLACK, name
    for name, row, box in zip(("enable", "ask"), mock["checks"], mock["boxes"], strict=True):
        assert close(rect_of(parts[name]), client(row["rect"]), (SLACK, SLACK, WIDE, SLACK))
        assert close(rect_of(parts[f"{name}.box"]), client(box["rect"]), (SLACK,) * 4)
    for name, ruled in zip(("rule.1", "rule.2"), mock["rules"], strict=True):
        assert close(rect_of(parts[name]), client(ruled["rect"]), (SLACK,) * 4)
    assert close(rect_of(parts["row"]), client(mock["row"]["rect"]), (SLACK,) * 4)
    icon, _name, _since, button = mock["rowparts"]
    assert close(rect_of(parts["icon"]), client(icon["rect"]), (SLACK,) * 4)
    assert close(rect_of(parts["disconnect"]), client(button["rect"]), (WIDE, SLACK, WIDE, SLACK))
    name_text, since_text = mock["row"]["texts"][:2]
    assert close((parts["name"].x(), parts["name"].y()),
                 (name_text["x"] - LEFT, name_text["base"] - TOP), (SLACK, SLACK))
    chrome_font(name_text, look, "fs", 600)
    after = parts["since"].x() + advance(look, "Claude Code", look.px("fs"), 600) + 10
    assert abs(after - (since_text["x"] - LEFT)) <= WIDE
    assert since_text["text"] == agents_page.since("14:02", 12)
    chrome_font(since_text, look, "fsSm", 400)
    see, link = mock["paragraphs"][2]["texts"]
    assert (see["text"], link["text"]) == (agents_page.SEE, agents_page.LINK)
    assert abs(parts["see"].y() - (see["base"] - TOP)) <= SLACK
    assert close((parts["link"].x(), parts["link"].width()),
                 (mock["link"]["rect"][0] - LEFT, mock["link"]["rect"][2]), (WIDE, WIDE))
    chrome_font(link, look, "fs", 500)


def test_the_pages_widgets_and_colours_are_the_mockups(page):
    dialog, look, mock = page
    shown_page = dialog.page
    assert [item.text() for item in dialog.nav.items] == ["Appearance", "Units", "AI agents"]
    nav = dialog.nav.items[2]
    assert nav.current and nav.icon == "agent" and nav.height() == mock["nav"][5]["rect"][3]
    found = at(dialog, shown_page.disconnect)
    assert close(found, client(mock["rowparts"][3]["rect"]), (WIDE, SLACK, WIDE, SLACK))
    image = dialog.grab().toImage()
    for box, painted in zip((shown_page.enable, shown_page.ask), mock["boxes"], strict=True):
        x, y, width, _high = client(painted["rect"])
        # checked: the accent, sampled inside the border clear of the tick
        assert apart(px(image, x + 2, y + 2), css(painted["paint"]["bg"])) <= NEAR, box.text()
        assert width == 14
    for painted in mock["rules"]:
        x, y, width, _high = client(painted["rect"])
        assert apart(px(image, x + width // 2, y), css(painted["paint"]["bg"])) <= NEAR + 2
    x, y, width, high = found
    edge = mock["rowparts"][3]["paint"]
    assert apart(px(image, x, y + high // 2), css(edge["bc"])) <= NEAR + 4
    nav_x, nav_y = at(dialog, nav)[:2]
    soft = mock["nav"][5]["paint"]["bg"]
    assert apart(px(image, nav_x + 4, nav_y + nav.height() // 2), css(soft)) <= NEAR
    # the name's ink ends on the mockup's baseline
    text = mock["row"]["texts"][0]
    left, base = round(text["x"] - LEFT), round(text["base"] - TOP)
    behind = px(image, left - 3, base)
    bottom = ink_rows(image, (left, base - 12, left + 9, base + 4), behind)[1]
    assert abs(bottom - base) <= 1


def test_without_an_agent_the_row_says_so_in_the_same_place(page):
    dialog, look, _mock = page
    before = dialog.page.parts
    window = dialog.parent()
    window.agent_link._caller = None
    window.agent_link.changed.emit()
    pump()
    assert not dialog.page.disconnect.isVisible()
    assert dialog.page.parts == before  # nothing moves


# ---- the Allow an agent? dialog ----------------------------------------------------------------

@pytest.fixture(params=themes.NAMES)
def asking(request, qtbot, dialogs, settings):
    window, look = shown(qtbot, dialogs, settings, request.param, "Results")
    dialog = agentask.AskDialog("Claude Code", "Footbridge 36 m", window)
    restyle_all(dialog, look)
    dialog.show()
    dialog.place_over(window)
    qtbot.addWidget(dialog)
    pump()
    yield window, dialog, look, am.ORACLE["AgentAsk"][request.param]
    dialog.reject()


def test_the_dialog_is_the_mockups(asking):
    window, dialog, look, mock = asking
    assert dialog.windowTitle() == mock["header"]["texts"][0]["text"] == agentask.TITLE
    box = mock["dialog"]["rect"]
    assert close((dialog.width(), dialog.height()), (box[2] - 2, box[3] - 2 - 40), (0, SLACK))
    parts = dialog.parts
    assert close(rect_of(parts["icon"]), client(mock["icon"]["rect"]), (SLACK,) * 4)
    want = [(parts["wants"][0][1], mock["wants"]["texts"][0], 600),
            (parts["can"], mock["can"]["texts"][0], 400),
            *((parts[f"ability.{i}.text"], mock["items"][i]["texts"][0], 400) for i in range(4)),
            (parts["always.text"], mock["label"]["texts"][0], 400)]
    for where, text, weight in want:
        assert close((where.x(), where.y()), (text["x"] - LEFT, text["base"] - TOP),
                     (SLACK, SLACK)), text["text"]
        chrome_font(text, look, "fs", weight)
    assert [m["texts"][0]["text"] for m in mock["items"]] == [t for _i, t in agentask.ABILITIES]
    note = mock["from"]["texts"][0]
    assert parts["from"][0][0] == agentask.FROM == note["text"]
    assert abs(parts["from"][0][1].y() - (note["base"] - TOP)) <= SLACK
    chrome_font(note, look, "fsSm", 400)
    assert close(rect_of(parts["always.box"]), client(mock["box"]["rect"]), (SLACK,) * 4)
    assert close(rect_of(parts["footer"]), client(mock["footer"]["rect"]), (SLACK,) * 4)
    for button, painted in zip((dialog.allow_button, dialog.deny_button), mock["buttons"],
                               strict=True):
        assert button.text() == painted["texts"][0]["text"]
        assert close(at(dialog, button), client(painted["rect"]), (WIDE, SLACK, WIDE, SLACK))
    image = dialog.grab().toImage()
    x, y, width, high = at(dialog, dialog.allow_button)
    assert apart(px(image, x + 6, y + high // 2),
                 css(mock["buttons"][0]["paint"]["bg"])) <= NEAR
    x, y, _w, _h = client(mock["box"]["rect"])
    assert apart(px(image, x, y + 7), css(mock["box"]["paint"]["bc"])) <= NEAR + 6
    assert not dialog.always and QApplication.focusWidget() in (None, dialog.deny_button)


def test_the_dialog_opens_over_the_middle_of_the_3d_view(asking):
    window, dialog, _look, _mock = asking
    across = window.mapToGlobal(window.rect().center()).x()
    view = window.viewport_card
    down = view.mapToGlobal(view.rect().center()).y()
    middle = dialog.frameGeometry().center()
    assert abs(middle.x() - across) <= 1 and abs(middle.y() - down) <= 1


# ---- the status bar's item and its menu --------------------------------------------------------

@pytest.fixture(params=themes.NAMES)
def connected(request, qtbot, dialogs, settings):
    window, look = shown(qtbot, dialogs, settings, request.param, "Results")
    pretend_connected(window)
    pump()
    yield window, look, am.ORACLE["AgentOn"][request.param], request.param
    window.agent_menu.hide()
    window.agent_link._caller = None


def test_the_status_item_is_the_mockups_after_the_solved_time(connected):
    window, look, mock, name = connected
    item = window.agent_item
    want = mock["item"]
    assert item.isVisible() and item.text() == want["texts"][0]["text"] == "Claude Code connected"
    row = window.status_bar.layout()
    order = [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget()]
    assert order.index(item) == order.index(window.solved_item) + 1
    assert order.index(window.problem_item) == order.index(item) + 1
    assert abs(item.width() - want["rect"][2]) <= ITEM_SLACK.get(name, WIDE)
    chrome_font(want["texts"][0], look, "fsSm", 400)
    assert css(want["texts"][0]["color"])[:3] == look.color("text").getRgb()[:3]
    assert item.label.palette().color(item.label.foregroundRole()) == look.color("text")
    # its icon in the accent
    image = item.grab().toImage()
    middle = item.height() // 2
    accent = look.color("accent")
    assert any(apart(px(image, x, y), accent) <= NEAR for x in range(4, 18)
               for y in range(middle - 7, middle + 7))


def test_its_menu_is_the_mockups_4_px_above_the_status_bar(connected):
    window, look, mock, _name = connected
    window.agent_item.clicked.emit()
    pump()
    menu = window.agent_menu
    want = mock["menu"]["rect"]
    assert menu.isVisible() and window.agent_item.active
    assert (menu.width(), menu.height()) == (want[2], want[3])
    bar = window.status_bar.mapToGlobal(QPoint(0, 0)).y()
    assert menu.y() + menu.height() == bar - 4 == bar - (mock["bar"]["rect"][1]
                                                         - want[1] - want[3])
    assert menu.x() == window.agent_item.mapToGlobal(QPoint(0, 0)).x()

    def relative(rect):
        return (rect[0] - want[0], rect[1] - want[1], rect[2], rect[3])

    assert close(rect_of(menu.rule_rect()), relative(mock["rule"]["rect"]), (0.5,) * 4)
    for index, row in enumerate(mock["rows"]):
        assert close(rect_of(menu.row_rect(index)), relative(row["rect"]), (0.5,) * 4)
        assert row["texts"][0]["text"] == menu.ROWS[index]
        chrome_font(row["texts"][0], look, 12.5, 500)
    name_text, said = (line["texts"][0] for line in mock["headlines"])
    assert (menu.client, menu.said) == (name_text["text"], said["text"])
    chrome_font(name_text, look, 12.5, 600)
    chrome_font(said, look, "fsSm", 400)
    image = menu.grab().toImage()
    assert apart(px(image, 0, menu.height() // 2), css(mock["menu"]["paint"]["bc"])) <= NEAR + 3
    assert apart(px(image, menu.width() - 8, 8), css(mock["menu"]["paint"]["bg"])) <= NEAR
    for text in (name_text, said):
        x, base = round(text["x"] - want[0]), round(text["base"] - want[1])
        bottom = ink_rows(image, (x, base - 11, x + 8, base + 1), px(image, x - 4, base))[1]
        assert abs(bottom - base) <= 1, text["text"]


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_menu_and_checkbox_borders_are_whole_device_pixels_at_125_percent(name):
    env = {**os.environ, "QT_SCALE_FACTOR": "1.25", "FLEXUS_LOOK": name,
           "QT_QPA_PLATFORM": "offscreen"}
    root = Path(__file__).parents[2]
    env["PYTHONPATH"] = os.pathsep.join([str(root / "src"), str(root / "tests"),
                                         env.get("PYTHONPATH", "")])
    done = subprocess.run([sys.executable, "-m", "gui_qt.scaled_agent"], env=env,
                          cwd=root / "tests", capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout.strip().splitlines()[-1])
    assert found["menu_border"] == 1 and found["box_border"] == 1
    assert found["menu_width"] == round(220 * 1.25)

"""A4 held to its mockups (docs/design/mockups/Assistant, AssistantBudget, AssistantStart and
AssistantSettings .dc.html), in every look at 100 %: the right card's tabs, the conversation
with the mockup's own words, the cards, the composer, the way in, the API key dialog and
Settings ▸ Assistant. Each part is where Chrome lays the mockup out and paints it
(assistant_mockup.py, measured by assistant_measure.py in headless Edge); colours are read
from the ink. Linux's font engine draws words a little differently: off Windows the slack is
looser."""

import sys

import pytest
from PySide6.QtCore import QPoint, QRectF
from PySide6.QtWidgets import QApplication

pytest.importorskip("anthropic")

from flexus.app.assistant import asking, chat, conversation, steps  # noqa: E402
from flexus.gui import themes  # noqa: E402
from flexus.gui.qt import assistantpanel as panels  # noqa: E402
from flexus.gui.qt.assistant_page import page_layout  # noqa: E402
from flexus.gui.qt.assistantask import KeyDialog  # noqa: E402
from flexus.gui.qt.chrome import restyle_all  # noqa: E402
from flexus.gui.qt.look import Look  # noqa: E402
from flexus.gui.qt.settings import SettingsDialog  # noqa: E402
from flexus.gui.qt.studycard import advance  # noqa: E402

from . import assistant_mockup as am  # noqa: E402
from .pictures import apart  # noqa: E402
from .test_assistant import opened, use  # noqa: E402
from .test_units_look import css, px  # noqa: E402

WINDOWS = sys.platform == "win32"
#: Where a box stands: to a px where Chrome and Qt lay out alike.
SLACK = 1.01 if WINDOWS else 3
#: A place or size that a text's width decides.
WIDE = 3.5 if WINDOWS else 7.0
#: How far a colour read from the ink may be from the mockup's, in a channel.
NEAR = 3

YOU = "Build the footbridge from these drawings, add the crowd load and find its ultimate load."
PLAN = ("I'll build the truss from the elevation, take the sections from the schedule, then "
        "run the nonlinear study.")
RESULT = ("At λ\u00a0=\u00a00.90 the highest utilisation is 0.86, in bottom chord B7 at midspan; "
          "B7 first yields at about λ\u00a0=\u00a00.97. One thing to tidy: member B21 is only "
          "0.12\u00a0m long.")
ASKED = "Claude wants to delete B21 and join nodes N21 and N22. You can undo it."
#: The mockup's text has B7 once as a link; the app links every mention.
MOCK_LINKS = ["B7", "B21"]


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def look_window(window, name, tmp_path, key=True):
    """The window in the look ``name`` at the mockups' size, the Assistant shown."""
    use(window, tmp_path, key=None if not key else
        "sk-ant-api03-FAKEfakeFAKEfake0123456789")
    window.appearance.choose(name)
    window.setMinimumSize(0, 0)
    look = Look(name)
    window.resize(1440, 900 - round(look.px("titleH")))
    window.reset_layout()
    window.new_example("Footbridge 36 m")
    panel = opened(window)
    pump()
    return panel, look


def conversation_of(window, budget=False):
    """The mockup's conversation, as the engine would hold it."""
    engine = window.assistant.engine
    step = steps.Step
    engine.items += [
        chat.You(YOU, ["C:/w/elevation.dxf", "C:/w/sections.xlsx"]),
        chat.Claude("1", PLAN, True),
        chat.StepList([step("read", "Read elevation.dxf and sections.xlsx"),
                       step("edit", "Added 50 nodes and 131 members", before=0, after=1),
                       step("edit", "Set 3 sections, S355", before=1, after=2),
                       step("edit", "Added load case Crowd 5 kN/m²", before=2, after=3),
                       step("run", "Ran Ultimate load", "you allowed · 4.2 s")]),
        chat.Claude("2", RESULT, True)]
    engine.undo_state = lambda step: "undo" if step.kind == "edit" else ""
    engine.spent = 201 if budget else 42
    if budget:
        engine.items.append(chat.BudgetCard(201, 200))
        engine.state = "budget"
    else:
        engine.items.append(chat.Card(
            conversation.ToolCall("c", "delete_rows", {}),
            asking.Question("Delete member B21?", ASKED, "Delete")))
        engine.state = "asking"
    window.assistant.changed.emit()
    pump()


def on_card(window, widget, rect=None):
    """``rect`` (``widget``'s own px), or the widget, in the right card's px."""
    at = widget.mapTo(window.properties, QPoint(0, 0))
    rect = QRectF(widget.rect()) if rect is None else rect
    return (at.x() + rect.x(), at.y() + rect.y(), rect.width(), rect.height())


def off(found, want):
    return tuple(round(a - b, 2) for a, b in zip(found, want, strict=True))


class Differences:
    """What is checked against the mockup, each part's difference in px kept, so that a
    failure lists all that differ."""

    def __init__(self):
        self.bad = []
        self.worst = 0.0

    def rect(self, name, found, want, slack=(SLACK,) * 4):
        found_off = off(found, want)
        self.worst = max(self.worst, max(abs(d) for d in found_off))
        if any(abs(d) > s for d, s in zip(found_off, slack, strict=True)):
            self.bad.append((name, found_off))

    def at(self, name, found, want, slack=SLACK):
        self.worst = max(self.worst, abs(found - want))
        if abs(found - want) > slack:
            self.bad.append((name, round(found - want, 2)))

    def same(self, name, found, want):
        if found != want:
            self.bad.append((name, found, want))


def block_of(panel, kind, index=0):
    return [b for _i, b in panel.conversation.blocks.values() if isinstance(b, kind)][index]


def text_of(line):
    return "".join(run.text for run in line)


def baseline(window, block, top, size="fs", line=None):
    return on_card(window, block)[1] + block.baseline(top, size, line)


def check_composer(d, window, panel, look, mock, ink):
    composer = panel.composer
    d.rect("composer", on_card(window, composer), mock["composer"]["rect"])
    d.rect("textarea", on_card(window, composer, composer.box), mock["textarea"]["rect"])
    attach = on_card(window, composer.attach_button)
    d.rect("attach", attach, mock["attach"]["rect"])
    d.rect("stop", on_card(window, composer.send_button), mock["stop"]["rect"])
    words = mock["textarea"]["texts"]
    if words:  # the placeholder, where Chrome sets the textarea's text
        d.same("placeholder", composer.placeholder, words[0]["text"])
    foot_base = on_card(window, composer)[1] + look.baseline(composer.box.bottom() + 8, 16,
                                                             "fsSm")
    model, cost = mock["foot"][0], mock["foot"]
    d.at("foot baseline", foot_base, model["texts"][0]["base"])
    d.at("foot left", on_card(window, composer, composer.box)[0], model["rect"][0])
    engine = window.assistant.engine
    d.same("model", engine.model_name, model["texts"][0]["text"])
    right = cost[-1]["rect"]
    d.at("cost right", on_card(window, composer, composer.box)[0] + composer.box.width(),
         right[0] + right[2])
    x, y, _w, _h = on_card(window, composer)
    d.same("composer rule", apart(px(ink, round(x) + 3, round(y)),
                                  look_rgb(look, "border")) <= NEAR + 6, True)


def look_rgb(look, token):
    color = look.color(token)
    return (color.red(), color.green(), color.blue())


@pytest.fixture(params=themes.NAMES)
def asked(request, window, tmp_path):
    panel, look = look_window(window, request.param, tmp_path)
    conversation_of(window)
    return window, panel, look, am.ORACLE["Assistant"][request.param]


def test_the_tabs_and_their_buttons_are_the_mockups(asked):
    window, panel, look, mock = asked
    d = Differences()
    header = window.right_header
    for index, tab in enumerate(mock["tabs"]):
        rect = QRectF(header.tabs.tabRect(index))
        d.rect(f"tab {index}", on_card(window, header.tabs, rect), tab["rect"],
               (SLACK, SLACK, WIDE, SLACK))
    for button, found in zip((header.new_button, header.more_button), mock["buttons"],
                             strict=True):
        d.rect(button.accessibleName(), on_card(window, button), found["rect"])
    assert not d.bad, d.bad
    image = window.properties.grab().toImage()
    x, y, width, high = mock["tabs"][1]["rect"]
    assert apart(px(image, int(x + width / 2), int(y + high - 1)),
                 look_rgb(look, "accent")) <= NEAR


def test_the_conversation_is_the_mockups(asked):
    window, panel, look, mock = asked
    d = Differences()
    you = block_of(panel, panels.YouBlock)
    d.rect("bubble", on_card(window, you, you.box), mock["bubble"]["rect"],
           (WIDE, SLACK, WIDE, SLACK))
    words = mock["bubbletext"]
    if WINDOWS:  # broken where Chrome breaks it
        d.same("your lines", [text_of(line) for line in you.lines], words["lines"])
    d.at("your text", baseline(window, you, you.box.top() + 8), words["texts"][0]["base"])
    for (name, chip), found in zip(you.chips, mock["chips"], strict=True):
        d.rect(name, on_card(window, you, chip), found["rect"], (WIDE, SLACK, WIDE, SLACK))
    claude = [block_of(panel, panels.ClaudeBlock, i) for i in range(2)]
    labels = mock["labels"]
    for block, label in zip((you, *claude), labels, strict=True):
        d.at(label["texts"][0]["text"] + " label",
             on_card(window, block)[1] + look.baseline(block.dy, 14, "lblSize"),
             label["texts"][0]["base"])
    for block, found in zip(claude, mock["claude"], strict=True):
        if WINDOWS:
            d.same("Claude's lines", [text_of(line).replace("\u00a0", " ")
                                      for line in block.lines],
                   [line.replace("\u00a0", " ") for line in found["lines"]])
        d.at("Claude's text", baseline(window, block, block.dy + 16),
             found["texts"][0]["base"])
    links = {link.text(): link for link in reversed(claude[1].links)}  # the first of each
    for name, found in zip(MOCK_LINKS, mock["links"], strict=True):
        link = links[name]
        x, y = on_card(window, link)[:2]
        d.at(f"{name} x", x + link.base.x(), found["texts"][0]["x"], WIDE)
        d.at(f"{name} baseline", y + link.base.y(), found["texts"][0]["base"])
    assert not d.bad, d.bad
    image = window.properties.grab().toImage()
    x, y, width, high = mock["bubble"]["rect"]
    assert apart(px(image, int(x + width - 4), int(y + high / 2)),
                 css(mock["bubble"]["paint"]["bg"])) <= NEAR


def test_the_steps_are_the_mockups(asked):
    window, panel, look, mock = asked
    d = Differences()
    block = block_of(panel, panels.StepsBlock)
    box = QRectF(0, block.dy, block.width(), 2 + 28 + 4 * 29)
    d.rect("steps", on_card(window, block, box), mock["steps"]["rect"])
    for number, ((_icon, runs, _right, _tip, top), row) in enumerate(
            zip(block.rows, mock["rows"], strict=True)):
        x, y, width, high = row["rect"]
        d.at(f"row {number}", on_card(window, block)[1] + top - (1 if number else 0), y)
        line = look.line("fsSm")
        base = baseline(window, block, top + (28 - line) / 2, "fsSm")
        d.at(f"row {number} text", base, row["texts"][0]["base"])
        d.same(f"row {number} words", text_of(runs),
               "".join(t["text"] for t in row["texts"] if t["text"] not in (
                   "Undo", "you allowed · ", " s") and (number != 4 or t["text"] != "4.2")))
        icon = row["icons"][0]["rect"]
        d.at(f"row {number} icon x", on_card(window, block)[0] + 11, icon[0])
        d.at(f"row {number} icon y", on_card(window, block)[1] + top + 6, icon[1])
    for number, found in zip((1, 2, 3), mock["undos"], strict=True):
        link = block.undos[number]
        x, y = on_card(window, link)[:2]
        d.at(f"undo {number} x", x + link.base.x(), found["rect"][0], WIDE)
        d.at(f"undo {number} baseline", y + link.base.y(), found["texts"][0]["base"])
    assert not d.bad, d.bad
    image = window.properties.grab().toImage()
    x, y, width, _high = mock["steps"]["rect"]
    assert apart(px(image, int(x + width / 2), int(y + 0.5)),
                 css(mock["steps"]["paint"]["bc"])) <= NEAR + 12


def check_card(d, window, panel, look, mock):
    card = block_of(panel, panels.CardBlock)
    box = QRectF(0, card.dy, card.width(), card.high)
    d.rect("card", on_card(window, card, box), mock["card"]["rect"])
    title = mock["cardtitle"]["texts"][0]
    inset = 24 if card.budget else 0
    d.at("title x", on_card(window, card)[0] + 13 + inset, title["x"])
    d.at("title", baseline(window, card, card.dy + 13, "fs", 18), title["base"])
    words = mock["cardtext"]
    if WINDOWS:
        d.same("card lines", [text_of(line) for line in card.text_lines], words["lines"])
    top = card.dy + 13 + 18 * len(card.title_lines) + 4
    d.at("card text", baseline(window, card, top, "fsSm", 16), words["texts"][0]["base"])
    for button, found in zip((card.yes, card.no), mock["cardbuttons"], strict=True):
        d.rect(button.text(), on_card(window, button), found["rect"],
               (WIDE, SLACK, WIDE, SLACK))
    return card


def test_the_card_and_the_composer_are_the_mockups(asked):
    window, panel, look, mock = asked
    d = Differences()
    card = check_card(d, window, panel, look, mock)
    image = window.properties.grab().toImage()
    check_composer(d, window, panel, look, mock, image)
    assert not d.bad, d.bad
    x, y, width, _high = mock["card"]["rect"]
    assert apart(px(image, int(x + width / 2), int(y + 0.5)),
                 look_rgb(look, "accent")) <= NEAR + 8
    bx, by, _bw, bh = on_card(window, card.yes)
    assert apart(px(image, int(bx + 6), int(by + bh / 2)), look_rgb(look, "accent")) <= NEAR


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_budget_board_is_the_mockups(window, tmp_path, name):
    panel, look = look_window(window, name, tmp_path)
    conversation_of(window, budget=True)
    mock = am.ORACLE["AssistantBudget"][name]
    d = Differences()
    card = check_card(d, window, panel, look, mock)
    icon = mock["icon"]["rect"]
    d.at("icon x", on_card(window, card)[0] + 13, icon[0])
    d.at("icon y", on_card(window, card)[1] + card.dy + 14, icon[1])
    image = window.properties.grab().toImage()
    check_composer(d, window, panel, look, mock, image)
    assert not d.bad, d.bad
    x, y, width, _high = mock["card"]["rect"]
    assert apart(px(image, int(x + width / 2), int(y + 0.5)),
                 look_rgb(look, "warning")) <= NEAR + 8
    # the spent part of the cost is in the warning colour
    spent = mock["foot"][-1]["texts"][0]
    left, base = int(spent["x"]), int(spent["base"])
    warning = look_rgb(look, "warning")
    assert any(apart(px(image, left + i, base - j), warning) <= 40
               for i in range(30) for j in range(11))


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_way_in_is_the_mockups(window, tmp_path, name):
    panel, look = look_window(window, name, tmp_path, key=False)
    mock = am.ORACLE["AssistantStart"][name]
    start, parts = panel.start, panel.start.parts
    d = Differences()
    d.rect("tile", on_card(window, start, parts["tile"]), mock["tile"]["rect"])
    for key, found, high, size, role in (("heading", mock["heading"], 20, 16, "head"),
                                         ("text", mock["paragraphs"][0], 18, "fs", "ui"),
                                         ("billing", mock["paragraphs"][1], 16, "fsSm", "ui")):
        lines, top = parts[key]
        if WINDOWS:
            d.same(f"{key} lines", [text_of(line).replace("\u00a0", " ") for line in lines],
                   [line.replace("\u00a0", " ") for line in found["lines"]])
        d.at(key, on_card(window, start)[1] + look.baseline(top, high, size, role),
             found["texts"][0]["base"])
    for button, found in zip((start.sign_in, start.use_key), mock["buttons"], strict=True):
        d.rect(button.text(), on_card(window, button), found["rect"])
    x, y = on_card(window, start.link)[:2]
    link = mock["link"]["texts"][0]
    d.at("link x", x + start.link.base.x(), link["x"])
    d.at("link", y + start.link.base.y(), link["base"])
    assert not d.bad, d.bad
    image = window.properties.grab().toImage()
    x, y, _w, _h = mock["tile"]["rect"]
    assert apart(px(image, int(x + 4), int(y + 20)), look_rgb(look, "accentSoft")) <= NEAR
    assert not window.right_header.new_button.isVisible()


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_key_dialog_is_the_mockups(window, qtbot, tmp_path, name):
    _panel, look = look_window(window, name, tmp_path, key=False)
    mock = am.ORACLE["AssistantStart"][name]
    dialog = KeyDialog(window.assistant, window)
    qtbot.addWidget(dialog)
    restyle_all(dialog, look)
    dialog.show()
    pump()
    d = Differences()
    # The mockup's box has its border and its own header, which Windows draws.
    bx, by, width, high = mock["dialog"]["rect"]
    left, top = bx + 1, by + 41

    def client(rect):
        return (rect[0] - left, rect[1] - top, rect[2], rect[3])

    d.at("width", dialog.width(), width - 2)
    d.at("height", dialog.height(), high - 42)
    d.rect("field", (dialog.parts["field"].x(), dialog.parts["field"].y(),
                     dialog.parts["field"].width(), dialog.parts["field"].height()),
           client(mock["field"]["rect"]))
    for key, found, line, size in (("paste", mock["words"][0], 18, "fs"),
                                   ("kept", mock["words"][1], 16, "fsSm")):
        lines, y = dialog.parts[key]
        if WINDOWS:
            d.same(f"{key} lines", [text_of(run) for run in lines], found["lines"])
        d.at(key, look.baseline(y, line, size), found["texts"][0]["base"] - top)
    for button, found in zip((dialog.save_button, dialog.cancel_button), mock["footbuttons"],
                             strict=True):
        at = button.mapTo(dialog, QPoint(0, 0))
        d.rect(button.text(), (at.x(), at.y(), button.width(), button.height()),
               client(found["rect"]), (WIDE, SLACK, WIDE, SLACK))
    assert not d.bad, d.bad
    dialog.reject()


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_settings_page_is_the_mockups(window, qtbot, tmp_path, name):
    use(window, tmp_path)
    # signed in with the Console, as the board shows
    folder = tmp_path / "anthropic"
    for part in ("configs", "credentials"):
        (folder / part).mkdir(parents=True)
        (folder / part / "default.json").write_text("{}")
    window.assistant.account._keyring.stored.clear()
    window.appearance.choose(name)
    look = Look(name)
    window.units_choice.begin()
    window.agent_link.access.begin()
    window.assistant.begin()
    dialog = SettingsDialog(window.appearance, window, window.units_choice, "Assistant",
                            window.agent_link, window.assistant)
    restyle_all(dialog, look)
    qtbot.addWidget(dialog)
    dialog.show()
    pump()
    mock = am.ORACLE["AssistantSettings"][name]
    page = dialog.page
    parts = page_layout(look, lambda text, size, weight: advance(look, text, look.px(size),
                                                                 weight))
    d = Differences()
    left, top = 1, 41  # the mockup's border and header

    def client(rect):
        return (rect[0] - left, rect[1] - top, rect[2], rect[3])

    def rect_of(q):
        return (q.x(), q.y(), q.width(), q.height())

    heading = mock["heading"]["texts"][0]
    d.at("heading", parts["heading"].y(), heading["base"] - top)
    for key, found in zip(("intro", "billed", "sent"), mock["paragraphs"], strict=True):
        if WINDOWS:
            d.same(f"{key} lines", [line for line, _at in parts[key]], found["lines"])
        d.at(key, parts[key][0][1].y(), found["texts"][0]["base"] - top)
    for key, found in zip(("account", "conversations", "data"), mock["labels"], strict=True):
        d.at(key, parts[key].y(), found["texts"][0]["base"] - top)
    d.same("who", "Signed in with Claude Console", mock["who"]["texts"][0]["text"])
    d.at("who", parts["who"].y(), mock["who"]["texts"][0]["base"] - top)
    d.rect("sign out", rect_of(parts["sign_out"]), client(mock["signout"]["rect"]),
           (WIDE, SLACK, WIDE, SLACK))
    d.rect("model", rect_of(parts["model"]), client(mock["select"]["rect"]))
    d.rect("budget", rect_of(parts["budget"]), client(mock["budget"]["rect"]))
    for key, box, row in zip(("ask_run", "ask_delete"), mock["boxes"], mock["checks"][-2:],
                             strict=True):
        d.rect(f"{key} box", rect_of(parts[f"{key}.box"]), client(box["rect"]))
        d.at(key, parts[f"{key}.text"].y(), row["texts"][0]["base"] - top)
    for key, ruled in zip(("rule.1", "rule.2"), mock["rules"], strict=True):
        d.rect(key, rect_of(parts[key]), client(ruled["rect"]))
    d.rect("delete all", rect_of(parts["delete_all"]), client(mock["delete"]["rect"]),
           (SLACK, SLACK, WIDE, SLACK))
    assert not d.bad, d.bad
    assert page.sign_out.isVisible()
    nav = dialog.nav.items[2]
    assert nav.text() == "Assistant" and nav.icon == "spark" and nav.current
    image = dialog.grab().toImage()
    x, y, _w, _h = client(mock["boxes"][0]["rect"])
    assert apart(px(image, int(x + 2), int(y + 2)), look_rgb(look, "accent")) <= NEAR
    dialog.reject()

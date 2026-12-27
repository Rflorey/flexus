"""Settings ▸ AI agents, drawn to its mockup (docs/design/mockups/Agents.dc.html) in every
look: whether an agent may work on the open project and whether to ask each time one
connects, the agent connected now with Disconnect, and where the setup is told.

It works on the draft of an AgentAccess (flexus.gui.qt.agentlink), which OK keeps and Cancel
drops; Disconnect acts at once. Like the other pages it is laid out as Chrome lays the mockup
out (page_layout), the words on Chrome's baselines.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import QAbstractButton, QWidget

from ...app import help as helping
from . import icons
from .agentwidgets import BOX, GAP, CheckRow, wrap
from .appearance_page import NAV, RIGHT, TOP, painted
from .chrome import DialogButton, Themed, paint_ring, shows_ring
from .look import half_up, layout_units, rule
from .studycard import advance as text_advance, draw_text

LEFT = 236
TITLE = "AI agents"
INTRO = ("Let an AI agent app on this computer, such as Claude Desktop or Claude Code, work "
         "on the project open here. Every change it makes is one step you can undo.")
ACCESS, CONNECTED, SETUP = "Access", "Connected now", "Set up"
ENABLE = "Let agents work on the open project"
ASK = "Ask me each time an agent connects"
NOTE = ("Agents connect from this computer only. Flexus holds no key and sends nothing "
        "itself: the agent app talks to Claude with your own account.")
NONE = "No agent is connected."
DISCONNECT = "Disconnect"
SEE, LINK = "To connect Claude Desktop or Claude Code, see ", "Using Flexus from Claude"
GUIDE = helping.REPO_URL + "/blob/main/docs/agent-mcp.md"
#: The indent of the second box, under the first.
INDENT = 22


def open_url(url):
    """Show ``url`` in the person's browser."""
    QDesktopServices.openUrl(QUrl(url))


def since(client_since, changes):
    """What the page says of the agent connected, beside its name."""
    return f"since {client_since} · {changes} change{'' if changes == 1 else 's'}"


def page_layout(look, advance):
    """Where the mockup's CSS puts each part of the page in ``look``, in the dialog's client
    px: boxes (QRectF) and where each word starts on its baseline (QPointF), by name; the
    paragraphs' lines, (text, where), as "intro" and "note"; and "bottom", where its content
    ends with its padding under it. ``advance(text, size, weight)`` is how wide a text is."""
    width = RIGHT - LEFT
    small, ctrl = look.px("fsSm"), look.px("ctrlH")
    parts = {"heading": QPointF(LEFT, look.baseline(TOP, 26, 20, "head"))}

    def paragraph(text, top, high, size):
        lines = wrap(text, width, lambda words: advance(words, size, 400))
        return [(line, QPointF(LEFT, look.baseline(top + k * high, high, size)))
                for k, line in enumerate(lines)], top + len(lines) * high

    def label(name, top):
        parts[name] = QPointF(LEFT, look.baseline(top, 14, "lblSize"))
        return top + 14

    parts["intro"], y = paragraph(INTRO, TOP + 26 + 6, 18, "fs")
    y = label("access", y + 20) + 10
    for name, x in (("enable", LEFT), ("ask", LEFT + INDENT)):
        text = ENABLE if name == "enable" else ASK
        parts[name] = QRectF(x, y, BOX + GAP + advance(text, "fs", 400), 18)
        parts[f"{name}.box"] = QRectF(x, y + 2, BOX, BOX)
        parts[f"{name}.text"] = QPointF(x + BOX + GAP,
                                        look.baseline(y + layout_units((18 - look.line()) / 2),
                                                      look.line()))
        y += 18 + 10
    parts["note"], y = paragraph(NOTE, y, 16, "fsSm")  # the gap of 10 px above it
    parts["rule.1"] = QRectF(LEFT, y + 20, width, 1)
    y = label("connected", y + 20 + 1 + 20) + 10
    parts["row"] = QRectF(LEFT, y, width, ctrl)

    def centred(size):
        line = look.line(size)
        return look.baseline(y + layout_units((ctrl - line) / 2), line, size)

    parts["icon"] = QRectF(LEFT, y + (ctrl - 18) / 2, 18, 18)
    parts["name"] = QPointF(LEFT + 28, centred("fs"))
    parts["since"] = QPointF(LEFT + 28, centred(small))  # after the name, however wide
    parts["none"] = QPointF(LEFT, centred("fs"))
    button = max(88.0, advance(DISCONNECT, "fs", 500) + 32)
    parts["disconnect"] = QRectF(RIGHT - button, y, button, ctrl)
    y += ctrl
    parts["rule.2"] = QRectF(LEFT, y + 20, width, 1)
    y = label("setup", y + 20 + 1 + 20) + 10
    base = look.baseline(y, 18)
    parts["see"] = QPointF(LEFT, base)
    x = LEFT + advance(SEE, "fs", 400)
    parts["link"] = QRectF(x, y, advance(LINK, "fs", 500), 18)
    parts["link.text"] = QPointF(x, base)
    parts["bottom"] = y + 18 + TOP
    return parts


class GuideLink(Themed, QAbstractButton):
    """The link to the setup, in the accent, underlined under the pointer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setText(LINK)
        self.base = QPointF()
        self.setAccessibleName(LINK)
        self.setToolTip(GUIDE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _checked=False: open_url(GUIDE))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(self.width(), self.height())

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = look.px("fs")
        draw_text(painter, look, LINK, self.base.x(), self.base.y(), size, 500, "ui",
                  "accentText")
        if self.underMouse():
            rule(painter, QRectF(self.base.x(), self.base.y() + 2,
                                 text_advance(look, LINK, size, 500), 1),
                 look.color("accentText"))
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (look.px("rSm"),) * 4,
                       look.color("accent"))


class AgentsPage(Themed, QWidget):
    """Settings ▸ AI agents' page, showing ``agents``, the window's AgentLink: its access
    settings' draft, and the agent connected now."""

    ORIGIN = QPointF(NAV, 0)

    def __init__(self, agents, parent=None):
        super().__init__(parent)
        self.agents = agents
        self.access = agents.access
        self.parts = {}
        self.setAccessibleName(TITLE)
        self.setAccessibleDescription(INTRO)
        self.enable = CheckRow(ENABLE, self)
        self.ask = CheckRow(ASK, self)
        self.disconnect = DialogButton(DISCONNECT, "secondary", self)
        self.link = GuideLink(self)
        self.enable.toggled.connect(lambda on: self._set("enabled", on))
        self.ask.toggled.connect(lambda on: self._set("ask", on))
        self.disconnect.clicked.connect(lambda _checked=False: agents.disconnect())
        agents.changed.connect(self.sync)
        self.sync()

    def _set(self, name, on):
        self.access.draft[name] = on
        self.sync()

    def reset(self):
        """Reset to defaults: a new install's choice."""
        self.access.reset()
        self.sync()

    def controls(self):
        """Its controls in the order Tab takes them."""
        return [self.enable, self.ask, self.disconnect, self.link]

    def sync(self):
        """Show the draft, and the agent connected, or that none is."""
        draft = self.access.draft
        for box, on in ((self.enable, draft["enabled"]), (self.ask, draft["ask"])):
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self.ask.setEnabled(draft["enabled"])
        self.disconnect.setVisible(self.agents.connected)
        said = (f"{self.agents.client}, {since(self.agents.since, self.agents.changes)}"
                if self.agents.connected else NONE)
        self.setAccessibleDescription(f"{INTRO} {CONNECTED}: {said}")
        self.update()

    def _advance(self, text, size, weight):
        return text_advance(self.look, text, self.look.px(size), weight)

    def restyle(self):
        self.parts = parts = page_layout(self.look, self._advance)
        for name, box in (("enable", self.enable), ("ask", self.ask)):
            box.place(*(value.translated(-self.ORIGIN) for value in
                        (parts[name], parts[f"{name}.box"])),
                      parts[f"{name}.text"] - self.ORIGIN)
        button = parts["disconnect"]
        top = half_up(button.top())
        self.disconnect.setGeometry(painted(button).translated(-NAV, 0))
        self.disconnect.exact_top = button.top() - top
        at = painted(parts["link"]).adjusted(0, 0, 1, 0).translated(-NAV, 0)
        self.link.setGeometry(at)
        self.link.base = parts["link.text"] - self.ORIGIN - QPointF(at.topLeft())
        self.setMinimumHeight(int(parts["bottom"]))
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-self.ORIGIN)  # in the dialog's client px, as page_layout

        def text(at, words, size, weight, color, role="ui"):
            draw_text(painter, look, words, at.x(), at.y(), look.px(size), weight, role, color)

        text(parts["heading"], TITLE, 20, 600, "text", "head")
        for name, size in (("intro", "fs"), ("note", "fsSm")):
            for line, at in parts[name]:
                text(at, line, size, 400, "muted")
        for name, words in (("access", ACCESS), ("connected", CONNECTED), ("setup", SETUP)):
            font, shown = look.painted_label(words)
            painter.setFont(font)
            painter.setPen(look.color("muted"))
            painter.drawText(parts[name], shown)
        for name in ("rule.1", "rule.2"):
            rule(painter, parts[name], look.color("border"))
        if self.agents.connected:
            icons.paint(painter, parts["icon"], "agent", look.color("accentText"))
            name = self.agents.client
            text(parts["name"], name, "fs", 600, "text")
            after = parts["since"] + QPointF(self._advance(name, "fs", 600) + 10, 0)
            text(after, since(self.agents.since, self.agents.changes), "fsSm", 400, "muted")
        else:
            text(parts["none"], NONE, "fs", 400, "muted")
        text(parts["see"], SEE, "fs", 400, "muted")

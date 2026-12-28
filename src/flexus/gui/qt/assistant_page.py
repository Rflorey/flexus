"""Settings ▸ Assistant, drawn to its mockup (docs/design/mockups/AssistantSettings.dc.html) in
every look: how the person is signed in, with what can be done about it; the model, the budget and what to ask
first; and deleting every conversation.

The choices go in the draft of the window's AssistantControl (flexus.gui.qt.assistant), which
OK keeps and Cancel drops; signing in and out, saving a key and Delete all conversations act at
once. The account row's buttons depend on the credential in use (BUTTONS). Like the other
pages it is laid out as Chrome lays the mockup out (page_layout).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QLineEdit, QWidget

from ...app.assistant.settings import BUDGET_LEAST, BUDGET_MOST, MODELS
from .agentwidgets import BOX, GAP, CheckRow, wrap
from .appearance_page import NAV, RIGHT, TOP, SettingsList, painted
from .assistantpanel import CANCEL_SIGN_IN, SIGN_IN, USE_KEY, WAITING
from .chrome import DialogButton, Themed
from .look import half_up, layout_units, paint_bordered, rule
from .studycard import advance as text_advance, draw_text

LEFT = 236
TITLE = "Assistant"
INTRO = ("Claude, inside Flexus. It reads your model and the files you give it, makes changes "
         "you can undo, and runs studies when you allow it.")
ACCOUNT, CONVERSATIONS, DATA = "Account", "Conversations", "Your data"
#: What the account row says, by the credential in use.
SIGNED_IN = {"console": "Signed in with Claude Console",
             "api_key": "Signed in with an API key saved in Flexus",
             "environment": "Using the API key in your environment",
             None: "Not signed in"}
SIGN_OUT = "Sign out"
SIGN_IN_AGAIN, USE_ANOTHER = "Sign in again", "Use another key…"
#: The account row's buttons by the credential in use, from the left: (which, what it says).
BUTTONS = {"console": (("sign_in", SIGN_IN_AGAIN), ("sign_out", SIGN_OUT)),
           "api_key": (("use_key", USE_ANOTHER), ("sign_out", SIGN_OUT)),
           "environment": (("use_key", USE_KEY),),
           None: (("sign_in", SIGN_IN), ("use_key", USE_KEY))}
BILLED = ("Billed to that account: tokens, plus $0.08 an hour while Claude works. Keys stay in "
          "Windows Credential Manager.")
NOT_SIGNED_IN = ("Sign in to a Claude Console account, or save an API key from it. Keys stay "
                 "in Windows Credential Manager.")
ENVIRONMENT = ("Billed to that key's account: tokens, plus $0.08 an hour while Claude works. The "
               "environment's key is in use; a key saved in Flexus takes priority over it.")
MODEL, BUDGET, USD = "Model", "Budget per conversation", "USD"
ASK_RUN, ASK_DELETE = "Ask before running a study", "Ask before deleting anything"
SENT = "Anthropic gets what Claude reads, and keeps each conversation until you delete it."
DELETE_ALL = "Delete all conversations…"
#: The labels' width, the model list's and the budget box's.
LABEL, LIST_WIDTH, BOX_WIDTH = 180, 180, 100


def page_layout(look, advance, credential="console", note="", status="", signing_in=False):
    """Where the mockup's CSS puts each part of the page in ``look``, in the dialog's client
    px: boxes (QRectF) and where each word starts on its baseline (QPointF), by name; the
    paragraphs' lines, (text, where), as "intro", "billed" and "sent"; and "bottom", where
    its content ends with its padding under it. The account row is for ``credential``, its
    buttons named as in BUTTONS; ``status``, if any, is what signing in says, under it. ``advance(text, size, weight)`` is how wide
    a text is."""
    width = RIGHT - LEFT
    ctrl = look.px("ctrlH")
    parts = {"heading": QPointF(LEFT, look.baseline(TOP, 26, 20, "head"))}

    def paragraph(text, top, high, size):
        lines = wrap(text, width, lambda words: advance(words, size, 400))
        return [(line, QPointF(LEFT, look.baseline(top + k * high, high, size)))
                for k, line in enumerate(lines)], top + len(lines) * high

    def label(name, top):
        parts[name] = QPointF(LEFT, look.baseline(top, 14, "lblSize"))
        return top + 14

    def centred(x, top, high, size="fs"):
        line = look.line(size)
        return QPointF(x, look.baseline(top + layout_units((high - line) / 2), line, size))

    parts["intro"], y = paragraph(INTRO, TOP + 26 + 6, 18, "fs")
    y = label("account", y + 20) + 10
    parts["who"] = centred(LEFT, y, ctrl)
    right = RIGHT
    for name, words in reversed(BUTTONS[credential]):
        if signing_in and name == "sign_in":
            words = CANCEL_SIGN_IN
        button = max(88.0, advance(words, "fs", 500) + 32)
        parts[name] = QRectF(right - button, y, button, ctrl)
        right -= button + 8
    y += ctrl
    billed = {None: NOT_SIGNED_IN, "environment": ENVIRONMENT}.get(credential, BILLED)
    parts["billed"], y = paragraph(billed, y + 10, 16, "fsSm")
    if status:
        parts["status"], y = paragraph(status, y + 8, 16, "fsSm")
    parts["rule.1"] = QRectF(LEFT, y + 20, width, 1)
    y = label("conversations", y + 20 + 1 + 20) + 10
    x = LEFT + LABEL + 8
    parts["model.label"] = centred(LEFT, y, ctrl)
    parts["model"] = QRectF(x, y, LIST_WIDTH, ctrl)
    y += ctrl + 10
    parts["budget.label"] = centred(LEFT, y, ctrl)
    parts["budget"] = QRectF(x, y, BOX_WIDTH, ctrl)
    parts["usd"] = centred(x + BOX_WIDTH + 8, y, ctrl)
    y += ctrl + 10
    for name, text in (("ask_run", ASK_RUN), ("ask_delete", ASK_DELETE)):
        parts[name] = QRectF(LEFT, y, BOX + GAP + advance(text, "fs", 400), 18)
        parts[f"{name}.box"] = QRectF(LEFT, y + 2, BOX, BOX)
        parts[f"{name}.text"] = centred(LEFT + BOX + GAP, y, 18)
        y += 18 + 10
    y -= 10
    parts["rule.2"] = QRectF(LEFT, y + 20, width, 1)
    y = label("data", y + 20 + 1 + 20) + 10
    parts["sent"], y = paragraph(SENT, y, 18, "fs")
    y += 10
    delete = max(88.0, advance(DELETE_ALL, "fs", 500) + 32)
    parts["delete_all"] = QRectF(LEFT, y, delete, ctrl)
    y += ctrl
    if note:
        parts["note"], y = paragraph(note, y + 8, 16, "fsSm")
    parts["bottom"] = y + TOP
    return parts


def money_text(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def cents_of(text):
    """The budget typed in ``text``, in cents, within the least and most allowed; None if it
    isn't a number."""
    try:
        value = float(text.strip().lstrip("$").replace(",", "."))
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return min(max(round(value * 100), BUDGET_LEAST), BUDGET_MOST)


class BudgetBox(QLineEdit):
    """The budget, in USD, right-aligned in the mono font, in the mockup's box."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrame(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setStyleSheet("QLineEdit { background: transparent; border: none; padding: 0; "
                           "min-height: 0; }")
        self.setAccessibleName(f"{BUDGET}, {USD}, {money_text(BUDGET_LEAST)} to "
                               f"{money_text(BUDGET_MOST)}")


class AssistantPage(Themed, QWidget):
    """Settings ▸ Assistant's page, showing ``control``, the window's AssistantControl: its
    choices' draft, and the account."""

    ORIGIN = QPointF(NAV, 0)

    def __init__(self, control, parent=None):
        super().__init__(parent)
        self.control = control
        self.parts = {}
        self.setAccessibleName(TITLE)
        self.setAccessibleDescription(INTRO)
        self.sign_in = DialogButton(SIGN_IN, "secondary", self)
        self.use_key = DialogButton(USE_KEY, "secondary", self)
        self.sign_out = DialogButton(SIGN_OUT, "secondary", self)
        self.model = SettingsList(MODEL, self)
        for key, name in MODELS.items():
            self.model.addItem(name, key)
        self.budget = BudgetBox(self)
        self.ask_run = CheckRow(ASK_RUN, self)
        self.ask_delete = CheckRow(ASK_DELETE, self)
        self.delete_all = DialogButton(DELETE_ALL, "secondary", self)
        for button in (self.sign_in, self.use_key, self.sign_out, self.delete_all):
            button.setAutoDefault(False)
        self.sign_in.clicked.connect(lambda _checked=False: control.sign_in())
        self.use_key.clicked.connect(lambda _checked=False: control.use_api_key())
        self.sign_out.clicked.connect(lambda _checked=False: control.sign_out())
        self.delete_all.clicked.connect(lambda _checked=False: control.delete_all())
        self.model.currentIndexChanged.connect(
            lambda i: self._set("model", self.model.itemData(i)))
        self.budget.textEdited.connect(self._budget_typed)
        self.budget.editingFinished.connect(self._budget_done)
        self.ask_run.toggled.connect(lambda on: self._set("ask_run", on))
        self.ask_delete.toggled.connect(lambda on: self._set("ask_delete", on))
        control.changed.connect(self._changed)
        self._fill()

    def _set(self, name, value):
        self.control.draft[name] = value

    def _budget_typed(self, text):
        cents = cents_of(text)
        if cents is not None:
            self._set("budget_cents", cents)

    def _budget_done(self):
        self.budget.setText(money_text(self.control.draft["budget_cents"]))

    def reset(self):
        """Reset to defaults: a new install's choice."""
        self.control.reset()
        self._fill()

    def controls(self):
        """Its controls in the order Tab takes them."""
        return [self.sign_in, self.use_key, self.sign_out, self.model, self.budget, self.ask_run, self.ask_delete,
                self.delete_all]

    def _fill(self):
        """Show the draft."""
        draft = self.control.draft
        widgets = (self.model, self.budget, self.ask_run, self.ask_delete)
        for widget in widgets:
            widget.blockSignals(True)
        self.model.setCurrentIndex(self.model.findData(draft["model"]))
        self.budget.setText(money_text(draft["budget_cents"]))
        self.ask_run.setChecked(draft["ask_run"])
        self.ask_delete.setChecked(draft["ask_delete"])
        for widget in widgets:
            widget.blockSignals(False)

    def _changed(self):
        if self.isVisible():
            self.sync()

    def sync(self):
        """Show the account, and what Delete all said."""
        credential = self.control.credential
        shown = dict(BUTTONS[credential])
        for name in ("sign_in", "use_key", "sign_out"):
            button = getattr(self, name)
            button.setVisible(name in shown)
            if name in shown:
                waiting = self.control.signing_in
                button.setText(CANCEL_SIGN_IN if waiting and name == "sign_in" else shown[name])
                button.setAccessibleName(button.text())
                button.setEnabled(not (waiting and name == "use_key"))
        self.delete_all.setEnabled(not self.control.deleting)
        self.setAccessibleDescription(f"{INTRO} {SIGNED_IN[credential]}. {self._status()} "
                                      f"{self.control.deleted_note}")
        self.restyle()

    def _status(self):
        """What signing in says, under the account row."""
        return WAITING if self.control.signing_in else self.control.sign_in_error

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync()

    def _advance(self, text, size, weight):
        return text_advance(self.look, text, self.look.px(size), weight)

    def restyle(self):
        look = self.look
        # Only a page on screen reads the credential store.
        credential = self.control.credential if self.isVisible() else "console"
        self.parts = parts = page_layout(look, self._advance, credential, self.control.deleted_note,
                                         self._status(), self.control.signing_in)
        for name in ("sign_in", "use_key", "sign_out", "delete_all"):
            if name not in parts:
                continue
            at, box = parts[name], getattr(self, name)
            box.setGeometry(painted(at).translated(-NAV, 0))
            box.exact_top = at.top() - half_up(at.top())
        for name, box in (("ask_run", self.ask_run), ("ask_delete", self.ask_delete)):
            box.place(parts[name].translated(-self.ORIGIN),
                      parts[f"{name}.box"].translated(-self.ORIGIN),
                      parts[f"{name}.text"] - self.ORIGIN)
        margin = SettingsList.MARGIN
        at = painted(parts["model"]).adjusted(-margin, -margin, margin, margin)
        self.model.setGeometry(at.translated(-NAV, 0))
        self.model.box = parts["model"].translated(-QPointF(at.topLeft()))
        self.budget.setFont(look.font("fs", 400, "mono"))
        pal = self.budget.palette()
        pal.setColor(QPalette.ColorRole.Text, look.color("text"))
        self.budget.setPalette(pal)
        self.budget.setGeometry(painted(parts["budget"]).adjusted(11, 1, -11, -1)
                                .translated(-NAV, 0))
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
        for name, size in (("intro", "fs"), ("billed", "fsSm"), ("sent", "fs"),
                           ("note", "fsSm"), ("status", "fsSm")):
            color = "warning" if name == "status" and not self.control.signing_in else "muted"
            for line, at in parts.get(name, ()):
                text(at, line, size, 400, color)
        for name, words in (("account", ACCOUNT), ("conversations", CONVERSATIONS),
                            ("data", DATA)):
            font, shown = look.painted_label(words)
            painter.setFont(font)
            painter.setPen(look.color("muted"))
            painter.drawText(parts[name], shown)
        for name in ("rule.1", "rule.2"):
            rule(painter, parts[name], look.color("border"))
        text(parts["who"], SIGNED_IN[self.control.credential], "fs", 600, "text")
        text(parts["model.label"], MODEL, "fs", 400, "text")
        text(parts["budget.label"], BUDGET, "fs", 400, "text")
        text(parts["usd"], USD, "fs", 400, "muted")
        paint_bordered(painter, parts["budget"], look.px("rBtn"), look.color("field"),
                       look.color("accent" if self.budget.hasFocus() else "border"))

"""The "Allow an agent?" dialog, drawn to its mockup (docs/design/mockups/AgentAsk.dc.html)
under Windows' own title bar, in every look. It opens over the middle of the 3D view and
leaves the window usable; Enter, Escape and closing it don't allow."""

from __future__ import annotations

import math

from PySide6.QtCore import QEventLoop, QMargins, QPointF, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QDialog

from . import icons
from .agentwidgets import BOX, GAP, CheckRow, wrap
from .chrome import DialogButton, DialogFooter, KeyboardUse, Themed, restyle_all
from .look import current, fill_background
from .studycard import advance as text_advance, draw_text

TITLE = "Allow an agent?"
ALLOW, DENY = "Allow", "Don't allow"
WANTS = "{} wants to work on {}"
CAN = "It will be able to:"
#: What it will be able to do, with each line's icon.
ABILITIES = (("report", "Read the model, its studies and results"),
             ("folder", "Read tables, drawings, PDFs and images on this computer"),
             ("pickMember", "Change the model; each change is one step you can undo"),
             ("playOutline", "Run studies"),
             ("csv", "Save the project and export results"))
FROM = "It connects from this computer. You can disconnect it from the status bar."
ALWAYS = "Always allow {}"
#: The dialog's width (the mockup's 480 less its border), its body's padding, and the gap
#: between the body's parts.
WIDTH, SIDE, PAD, GAP_Y = 478, 24, 20, 14
#: Where Midnight's glows are laid out, from the client area's top: across the mockup's box.
HEADER = 40


def layout(look, advance, client, project):
    """Where the mockup's CSS puts each part of the dialog in ``look``, in its client px: boxes
    (QRectF) and where each word starts on its baseline (QPointF), by name; the lines of the
    paragraphs, (text, where); and "height", the client's, its footer included."""
    width = WIDTH - 2 * SIDE

    parts = {}
    words = wrap(WANTS.format(client, project), width - 36,
                 lambda text: advance(text, "fs", 600))
    high = max(24, 18 * len(words))
    parts["icon"] = QRectF(SIDE, PAD + (high - 24) / 2, 24, 24)
    top = PAD + (high - 18 * len(words)) / 2
    parts["wants"] = [(text, QPointF(SIDE + 36, look.baseline(top + k * 18, 18)))
                      for k, text in enumerate(words)]
    y = PAD + high + GAP_Y
    parts["can"] = QPointF(SIDE, look.baseline(y, 18))
    y += 18 + 8
    for index, (_icon, _text) in enumerate(ABILITIES):
        parts[f"ability.{index}"] = QRectF(SIDE, y + 1, 16, 16)
        parts[f"ability.{index}.text"] = QPointF(SIDE + 26, look.baseline(y, 18))
        y += 18 + 6
    y += GAP_Y - 6
    lines = wrap(FROM, width, lambda text: advance(text, "fsSm", 400))
    parts["from"] = [(text, QPointF(SIDE, look.baseline(y + k * 16, 16, "fsSm")))
                     for k, text in enumerate(lines)]
    y += 16 * len(lines) + GAP_Y
    text = ALWAYS.format(client)
    parts["always"] = QRectF(SIDE, y, BOX + GAP + advance(text, "fs", 400), 18)
    parts["always.box"] = QRectF(SIDE, y + 2, BOX, BOX)
    parts["always.text"] = QPointF(SIDE + BOX + GAP, look.baseline(y, 18))
    y += 18 + PAD
    parts["footer"] = QRectF(0, y, WIDTH, DialogFooter.HEIGHT)
    parts["height"] = math.ceil(y + DialogFooter.HEIGHT)
    return parts


class AskDialog(Themed, QDialog):
    """Asks whether the agent ``client`` may work on ``project``, over ``parent``. Accepted
    is Allow; ``always`` says whether Always allow is checked."""

    def __init__(self, client, project, parent=None):
        super().__init__(parent)
        self.client, self.project = client, project
        self.parts = {}
        self.setWindowTitle(TITLE)
        self.setObjectName("agentask")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.setAccessibleDescription(" ".join(
            [WANTS.format(client, project) + ".", CAN,
             *(f"{text}." for _icon, text in ABILITIES), FROM]))
        self.keyboard = KeyboardUse(self)
        self.always_box = CheckRow(ALWAYS.format(client), self)
        self.footer = DialogFooter(self)
        self.allow_button = self.footer.add_right(DialogButton(ALLOW, "primary"))
        self.deny_button = self.footer.add_right(DialogButton(DENY, "secondary"))
        self.deny_button.setDefault(True)  # Enter, as Escape, doesn't allow
        self.allow_button.setAutoDefault(False)
        self.allow_button.clicked.connect(self.accept)
        self.deny_button.clicked.connect(self.reject)
        for first, second in ((self.always_box, self.allow_button),
                              (self.allow_button, self.deny_button)):
            self.setTabOrder(first, second)
        restyle_all(self, current())

    @property
    def always(self):
        return self.always_box.isChecked()

    def _advance(self, text, size, weight):
        return text_advance(self.look, text, self.look.px(size), weight)

    def restyle(self):
        if not hasattr(self, "footer"):
            return
        self.parts = parts = layout(self.look, self._advance, self.client, self.project)
        self.setFixedSize(WIDTH, parts["height"])
        self.always_box.place(parts["always"], parts["always.box"], parts["always.text"])
        self.footer.setGeometry(0, parts["height"] - DialogFooter.HEIGHT, WIDTH,
                                DialogFooter.HEIGHT)
        self.update()

    def place_over(self, window):
        """Stand in the middle of ``window`` across, and of its 3D view down."""
        handle = self.windowHandle()
        frame = handle.frameMargins() if handle is not None else QMargins()
        across = window.mapToGlobal(window.rect().center()).x()
        view = getattr(window, "viewport_card", window)
        down = view.mapToGlobal(view.rect().center()).y()
        self.move(across - (self.width() + frame.left() + frame.right()) // 2,
                  down - (self.height() + frame.top() + frame.bottom()) // 2)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self.keyboard.start()
        self.deny_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        client = QRectF(self.rect())
        fill_background(painter, client, look.background("dlgBg"),
                        client.adjusted(0, -HEADER, 0, 0))

        def text(at, words, size, weight, color):
            draw_text(painter, look, words, at.x(), at.y(), look.px(size), weight, "ui", color)

        icons.paint(painter, parts["icon"], "agent", look.color("accentText"))
        for words, at in parts["wants"]:
            text(at, words, "fs", 600, "text")
        text(parts["can"], CAN, "fs", 400, "text")
        for index, (icon, words) in enumerate(ABILITIES):
            icons.paint(painter, parts[f"ability.{index}"], icon, look.color("muted"))
            text(parts[f"ability.{index}.text"], words, "fs", 400, "text")
        for words, at in parts["from"]:
            text(at, words, "fsSm", 400, "muted")


def ask(window, client, project):
    """Ask over ``window`` whether the agent ``client`` may work on ``project``, waiting
    while the window stays usable. Returns (allow, always). The window's agent link saying
    the agent has gone (``over``) closes it."""
    above = QApplication.activeModalWidget()
    # The window's own child: a modal dialog, such as a run's progress window, is deleted
    # once it closes, and would take this one with it.
    dialog = AskDialog(client, project, window)
    if above is not None:  # over that dialog, so that it can be answered
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    loop = QEventLoop()
    dialog.finished.connect(loop.quit)
    dialog.destroyed.connect(loop.quit)
    window.agent_link.over.connect(dialog.reject)
    try:
        dialog.show()
        dialog.place_over(window)
        loop.exec()
        answer = dialog.result() == QDialog.DialogCode.Accepted
        always = answer and dialog.always
    finally:
        window.agent_link.over.disconnect(dialog.reject)
        dialog.hide()
        dialog.deleteLater()
    return answer, always

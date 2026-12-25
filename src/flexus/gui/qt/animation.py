"""The Save animation dialog, drawn to its mockup (docs/design/mockups/Animation.dc.html, over
the window in Animate.dc.html): the shape the 3D view shows, the size of the pictures, how many
cycles of the shape, how many frames a second, whether it loops, what to draw in the pictures
(the colour legend, the study card), what the file will weigh, and Save… and Cancel.

Like the Settings dialog's pages it is laid out as Chrome lays the mockup out (layout): the
parts at the boxes Chrome paints them in, the words on Chrome's baselines. Its title bar is
Windows' own, which TitleBars colours, so the dialog is the mockup under its header: 558 by
378 px. It is given the options it last had (flexus.app.animation.Options), and the facts of
the view it saves, an ``AnimationInfo``; what it chose it returns with ``options()``.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QIntValidator, QPainter
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QWidget

from ...app import animation as plan
from . import icons
from .appearance_page import SettingsList, painted
from .chrome import DialogButton, DialogFooter, KeyboardUse, Themed, paint_ring, shows_ring
from .studycard import advance, draw_text
from .look import fill_background, layout_units, paint_bordered, snapped

TITLE = "Save animation"
SAVE, CANCEL = "Save…", "Cancel"
#: The dialog's client area: the mockup, 560 by 420, inside its border and under its header.
CLIENT = QSize(558, 378)
HEADER = 40
#: The main column's padding (top, sides, bottom), the label column and its gap, and the gap
#: between rows; a checkbox's box and the gap to its words, and between two boxes.
PAD_TOP, PAD_SIDE, PAD_BOTTOM = 20, 24, 14
LABEL, COLUMN_GAP, ROW_GAP = 104, 12, 14
BOX, BOX_GAP, BOXES_GAP = 14, 8, 24
#: The number field's width, and the gap between it and "cycles".
FIELD, FIELD_GAP = 64, 8
SHAPE_NOTE = "The mode the 3D view shows; change it there."
ESTIMATE_TIP = ("Worked out before saving: the pixels of every frame, times what a rendered "
                "shape's frames weigh once a GIF has compressed them. The file may differ.")


@dataclass(frozen=True)
class AnimationInfo:
    """What the dialog says of the view it saves: ``shape``, "Modal · Mode 1 · 2.41 Hz",
    ``view`` the size of the 3D view in px, ``cycle`` how many frames one cycle of the shape
    has in the view's sequence."""

    shape: str
    view: tuple
    cycle: int


def layout(look, advance, width=558, height=378):
    """Where the mockup's CSS puts each part of the dialog in ``look``, in the dialog's client
    px: boxes (QRectF) and where each word starts on its baseline (QPointF), by name.
    ``advance(text, size, weight, role)`` is how wide a text is."""
    line, small, ctrl = look.line("fs"), look.line("fsSm"), look.px("ctrlH")
    parts = {}
    x0 = PAD_SIDE
    x1 = PAD_SIDE + LABEL + COLUMN_GAP
    x2 = width - PAD_SIDE
    y = float(PAD_TOP)
    # Shape: top-aligned, its label 6 px down, its value and the muted line under it.
    parts["label.shape"] = QPointF(x0, look.baseline(y + 6, 18))
    parts["shape"] = QPointF(x1, look.baseline(y, 18))
    parts["shape.note"] = QPointF(x1, look.baseline(y + 18 + 2, 16, "fsSm"))
    y += 18 + 2 + 16 + ROW_GAP

    def centred(name, high):
        """A row's label, its 18 px line centred in a row ``high`` px high."""
        parts[f"label.{name}"] = QPointF(x0, look.baseline(y + layout_units((high - 18) / 2),
                                                            18))

    centred("size", ctrl)
    parts["size"] = QRectF(x1, y, x2 - x1, ctrl)
    y += ctrl + ROW_GAP
    centred("length", ctrl)
    parts["length"] = QRectF(x1, y, FIELD, ctrl)
    parts["cycles"] = QPointF(x1 + FIELD + FIELD_GAP,
                              look.baseline(y + layout_units((ctrl - line) / 2), line))
    parts["frames.y"] = look.baseline(y + layout_units((ctrl - small) / 2), small, "fsSm")
    y += ctrl + ROW_GAP
    centred("rate", ctrl)
    parts["rate"] = QRectF(x1, y, x2 - x1, ctrl)
    y += ctrl + ROW_GAP
    row = max(18, line, BOX)  # the label's line is 18 px, the rows' least
    centred("loop", row)
    parts["loop"] = QRectF(x1, y, BOX_GAP + BOX + advance("Play over and over", "fs", 400),
                           row)
    y += row + ROW_GAP
    centred("include", row)
    legend = BOX + BOX_GAP + advance("Colour legend", "fs", 400)
    card = BOX + BOX_GAP + advance("Study card", "fs", 400)
    parts["legend"] = QRectF(x1, y, legend, row)
    parts["card"] = QRectF(x1 + legend + BOXES_GAP, y, card, row)
    # The estimate, with the main column's padding under it.
    foot = height - DialogFooter.HEIGHT
    parts["estimate"] = QPointF(x0, look.baseline(foot - PAD_BOTTOM - small, small, "fsSm"))
    parts["estimate.y"] = foot - PAD_BOTTOM - small
    parts["right"] = float(x2)
    return parts


class CycleField(Themed, QLineEdit):
    """The number of cycles: a field 64 px wide with its number at the right in the mono
    font, which takes whole numbers from 1 to 10 as typed and says what it holds clamped."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setValidator(QIntValidator(0, 99, self))
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setAccessibleName("Length in cycles")
        self.setStyleSheet("QLineEdit { padding: 0 10px; }")

    def restyle(self):
        self.setFont(self.look.font("fs", 400, "mono"))

    def cycles(self):
        """What it holds, within the cycles allowed: a field with nothing is the least."""
        try:
            value = int(self.text())
        except ValueError:
            value = plan.CYCLES[0]
        return min(max(value, plan.CYCLES[0]), plan.CYCLES[1])


class Tick(Themed, QCheckBox):
    """A checkbox as the mockup draws it: a 14 px box, in the accent with a check while on, a
    border in the faint colour on the field's while off, and its words 8 px beside it."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        look = self.look
        width = BOX + BOX_GAP + advance(look, self.text(), look.px("fs"), 400)
        return QSize(round(width), max(round(look.line("fs")), BOX))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        box = QRectF(0, (rect.height() - BOX) / 2, BOX, BOX)
        on = self.isChecked()
        radius = min(look.px("rSm"), 3)
        paint_bordered(painter, box, radius, look.color("accent" if on else "field"),
                       look.color("accent" if on else "faint"))
        if on:
            mark = snapped(painter, QRectF(box.left() + 1, box.top() + 1, 12, 12))
            # Stroked 2.2 on the 20 grid, scaled with it to 12 px, as the mockup's check is.
            icons.paint(painter, mark, "check", look.color("onAccent"), stroke=2.2 * 12 / 20)
        line = look.line("fs")
        draw_text(painter, look, self.text(), BOX + BOX_GAP,
                  look.baseline(layout_units((rect.height() - line) / 2), line), look.px("fs"),
                  400, "ui", "text")
        if shows_ring(self):
            paint_ring(painter, box.adjusted(-3, -3, 3, 3), (radius + 3,) * 4,
                       look.color("accent"))


class AnimationDialog(Themed, QDialog):
    """The Save animation dialog over ``parent``, starting from ``options`` (flexus.app.
    animation.Options) for the view that ``info`` (an AnimationInfo) tells of. Its controls:
    ``size_list``, ``cycles_field``, ``rate_list``, ``loop_box``, ``legend_box``, ``card_box``
    and, in the foot, ``save_button`` and ``cancel_button``; ``frames_text()`` and
    ``estimate_text()`` say what it says of the length and the file."""

    def __init__(self, options, info, parent=None, centre=None):
        super().__init__(parent)
        self.info = info
        #: Where its middle goes, in screen px, or None to leave it to Qt: as Animate.dc.html
        #: places it, in the middle of the window across and of the 3D view down.
        self.centre = centre
        self.setWindowTitle(TITLE)
        self.setObjectName("animation")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.keyboard = KeyboardUse(self)
        self.parts = {}
        self.size_list = SettingsList("Size", self)
        self.size_list.addItem(plan.size_words(plan.AS_VIEW, info.view), plan.AS_VIEW)
        for size in plan.SIZES:
            self.size_list.addItem(plan.size_words(size), size)
        self.cycles_field = CycleField(self)
        self.rate_list = SettingsList("Frame rate", self)
        for rate in plan.RATES:
            self.rate_list.addItem(f"{rate} frames a second", rate)
        self.loop_box = Tick("Play over and over", self)
        self.loop_box.setAccessibleName("Loop")
        self.legend_box = Tick("Colour legend", self)
        self.card_box = Tick("Study card", self)
        options = options.clamped()
        self.size_list.setCurrentIndex(max(self._index(self.size_list, options.size), 0))
        self.rate_list.setCurrentIndex(max(self._index(self.rate_list, options.rate), 0))
        self.cycles_field.setText(str(options.cycles))
        self.loop_box.setChecked(options.loop)
        self.legend_box.setChecked(options.legend)
        self.card_box.setChecked(options.card)
        self.footer = DialogFooter(self)
        self.save_button = self.footer.add_right(DialogButton(SAVE, "primary"))
        self.cancel_button = self.footer.add_right(DialogButton(CANCEL, "secondary"))
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.size_list.activated.connect(self._changed)
        self.cycles_field.textChanged.connect(self._changed)
        self.cycles_field.editingFinished.connect(self._finished)
        self.setFixedSize(CLIENT)
        self._changed()
        chain = [self.size_list, self.cycles_field, self.rate_list, self.loop_box,
                 self.legend_box, self.card_box, self.save_button, self.cancel_button]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)
        self._opened = False
        self._lay_out()

    # ---- what it says ---------------------------------------------------------------------
    @staticmethod
    def _value(box):
        """What the item of ``box`` that is current stands for: a size is a pair, which Qt
        hands back as a list."""
        data = box.currentData()
        return tuple(data) if isinstance(data, list) else data

    @staticmethod
    def _index(box, value):
        """The index of the item of ``box`` that stands for ``value``, or -1."""
        for index in range(box.count()):
            data = box.itemData(index)
            if (tuple(data) if isinstance(data, list) else data) == value:
                return index
        return -1

    def options(self):
        """What the dialog holds, as animation.Options."""
        return plan.Options(self._value(self.size_list), self.cycles_field.cycles(),
                            self.rate_list.currentData(), self.loop_box.isChecked(),
                            self.legend_box.isChecked(), self.card_box.isChecked())

    def pixels(self):
        """The (width, height) of the pictures, from the size chosen."""
        return plan.pixel_size(self._value(self.size_list), self.info.view)

    def frames(self):
        """How many frames the animation has."""
        return plan.length(self.info.cycle, self.cycles_field.cycles())

    def frames_text(self):
        return plan.frames_text(self.frames())

    def cycles_word(self):
        """The word after the number field: "cycle" for 1, so it reads as a length."""
        return "cycle" if self.cycles_field.cycles() == 1 else "cycles"

    def too_large(self):
        """Whether the choices make more frames than may be kept in memory."""
        width, height = self.pixels()
        return plan.too_large(width, height, self.frames())

    def estimate_text(self):
        width, height = self.pixels()
        if self.too_large():
            return plan.too_large_text(width, height, self.frames())
        return (f"{plan.size_text(plan.estimate_bytes(width, height, self.frames()))}. "
                f"{plan.EXTRA}")

    def _changed(self, *_args):
        self.save_button.setEnabled(not self.too_large())
        self.update()

    def _finished(self):
        self.cycles_field.setText(str(self.cycles_field.cycles()))
        self._changed()

    # ---- laying it out --------------------------------------------------------------------
    def _advance(self, text, size, weight, role="ui"):
        return advance(self.look, text, self.look.px(size), weight, role)

    def restyle(self):
        self._lay_out()

    def _lay_out(self):
        look = self.look
        self.parts = parts = layout(look, self._advance)
        for name, widget in (("size", self.size_list), ("rate", self.rate_list)):
            exact = parts[name]
            at = painted(exact).adjusted(-widget.MARGIN, -widget.MARGIN, widget.MARGIN,
                                         widget.MARGIN)
            widget.setGeometry(at)
            widget.box = QRectF(exact).translated(-at.left(), -at.top())
        self.cycles_field.setGeometry(painted(parts["length"]))
        for name, widget in (("loop", self.loop_box), ("legend", self.legend_box),
                             ("card", self.card_box)):
            widget.setGeometry(painted(parts[name]))
        low = self.height() - DialogFooter.HEIGHT
        self.footer.setGeometry(0, low, self.width(), DialogFooter.HEIGHT)
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        client = QRectF(self.rect())
        fill_background(painter, client, look.background("dlgBg"),
                        client.adjusted(0, -HEADER, 0, 0))
        shape = self.info.shape
        words = [("label.shape", look.font("fs"), "muted", "Shape"),
                 ("shape", look.font("fs", 500), "text", shape),
                 ("shape.note", look.font("fsSm"), "muted", SHAPE_NOTE),
                 ("label.size", look.font("fs"), "muted", "Size"),
                 ("label.length", look.font("fs"), "muted", "Length"),
                 ("cycles", look.font("fs"), "text", self.cycles_word()),
                 ("label.rate", look.font("fs"), "muted", "Frame rate"),
                 ("label.loop", look.font("fs"), "muted", "Loop"),
                 ("label.include", look.font("fs"), "muted", "Include"),
                 ("estimate", look.font("fsSm"), "danger" if self.too_large() else "muted",
                  self.estimate_text())]
        for key, font, color, text in words:
            painter.setFont(font)
            painter.setPen(look.color(color))
            painter.drawText(parts[key], text)
        note = self.frames_text()
        painter.setFont(look.font("fsSm"))
        painter.setPen(look.color("muted"))
        painter.drawText(QPointF(parts["right"] - self._advance(note, "fsSm", 400),
                                 parts["frames.y"]), note)

    # ---- showing it -----------------------------------------------------------------------
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._opened:
            return
        self._opened = True
        self.keyboard.start()
        self.save_button.setFocus(Qt.FocusReason.OtherFocusReason)
        if self.centre is not None:
            frame = self.frameGeometry()
            frame.moveCenter(self.centre)
            self.move(frame.topLeft() + (self.pos() - self.frameGeometry().topLeft()))


def edit(options, info, parent):
    """Ask over ``parent`` what to save: the Options the person chose with Save…, or None if
    they cancel. The dialog is deleted once answered."""
    from .chrome import restyle_all
    from .look import current

    centre = None
    card = getattr(parent, "viewport_card", None)
    if card is not None and parent.isVisible():
        middle = card.mapToGlobal(card.rect().center())
        centre = QPoint(parent.mapToGlobal(parent.rect().center()).x(), middle.y())
    dialog = AnimationDialog(options, info, parent, centre)
    restyle_all(dialog, current())
    try:
        return dialog.options() if dialog.exec() == QDialog.DialogCode.Accepted else None
    finally:
        dialog.deleteLater()


__all__ = ["AnimationDialog", "AnimationInfo", "CycleField", "Tick", "edit", "layout"]

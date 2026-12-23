"""The stepper strip at the top of the bottom panel, drawn to the mockups' "Increments and
plots": Previous, Play and Next, a track with a mark for each step, and in words which step
it is on. Today a static study has one load case, so its controls are off, as the Diagrams
mockup draws them; modal and buckling studies step through their modes, and Play animates the
mode shape on the 3D view.

The strip says what the person asks for (stepped, playToggled) and draws what it is told
(show); it moves nothing itself. With the keyboard on any of its controls, Left and Right
step and Space plays or pauses.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractSlider, QHBoxLayout, QSizePolicy, QWidget

from ...app import views as rules
from .chrome import _Button, Themed, text_width
from .look import device_width, paint_bordered, rule, snapped, unhinted
from . import icons

#: What a stepper over a static study's one load case calls what it steps through.
LOAD_CASE = "load case"
#: The mockups' strip: the room left of the buttons, the gap between its parts, the track's
#: least width, its inside: the bar's top and height, how far the ends stand in, the ticks'
#: top and length, and the thumb's size and border, in px.
LEFT, GAP, TRACK_MIN = 8, 12, 160
TRACK_HEIGHT, BAR_TOP, BAR_THICK, END = 24, 8, 4, 7
TICK_TOP, TICK_LENGTH = 16, 5
THUMB, THUMB_BORDER = 14, 2
#: How much fainter a control is where it does nothing, as the Diagrams mockup has it.
OFF_OPACITY = 0.6
#: The most ticks drawn on the track: with more steps than this, a tick would sit under 3 px
#: from the next, and the track would be a comb.
MOST_TICKS = 60


class StepButton(_Button):
    """A button of the stepper: a 16 px icon, filled in, in a box ``btn`` px square, as the
    mockups draw them. Play stands on the soft accent, in the accent; the others are muted.
    Off, a button is faint, and fainter by OFF_OPACITY."""

    def __init__(self, icon, tip, primary=False, parent=None):
        super().__init__(parent)
        self.setProperty("iconName", icon)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.primary = primary
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def name(self, icon, tip):
        """Show icon ``icon`` and say ``tip``, as Play and Pause do."""
        self.setProperty("iconName", icon)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.update()

    def sizeHint(self):  # noqa: N802
        side = round(self.look.px("btn"))
        return QSize(side, side)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("rBtn"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.isEnabled()
        if not enabled:
            painter.setOpacity(OFF_OPACITY)
        rect = QRectF(self.rect())
        if enabled and (self.primary or self.underMouse()):
            fill = "accentSoft" if self.primary else "panelAlt"
            path = QPainterPath()
            path.addRoundedRect(snapped(painter, rect), look.px("rBtn"), look.px("rBtn"))
            painter.fillPath(path, look.color(fill))
        color = look.color(("accent" if self.primary else "muted") if enabled else "faint")
        box = QRectF(0, 0, 16, 16)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon_name(), color)


class TrackSlider(Themed, QAbstractSlider):
    """The strip's track: a bar with a mark under each step and a round thumb at the one
    shown, the part of the bar before it filled in the accent. A press or a drag on it
    chooses the step there; the arrow keys step it. With one step, or off, it is faint."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOrientation(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(TRACK_MIN)
        #: The words after it, whose width the layout rounds up to a whole px, leaving the
        #: track that much less than Chrome's flexible track: the thumb stands on the
        #: track's width as Chrome has it, to the fraction (see room).
        self.words = None

    def room(self):
        """The track's width between its ends' insets, in px, as Chrome lays it out: the
        fraction the words' whole px took off it given back."""
        extra = 0.0 if self.words is None else self.words.width() - self.words.natural()
        return self.width() + max(min(extra, 1.0), 0.0) - 2 * END

    def sizeHint(self):  # noqa: N802
        return QSize(240, TRACK_HEIGHT)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(TRACK_MIN, TRACK_HEIGHT)

    def _share(self, value=None):
        """How far along the track, from 0 to 1, step ``value`` is: the shown one by default."""
        value = self.value() if value is None else value
        span = self.maximum() - self.minimum()
        return (value - self.minimum()) / span if span else 0.0

    def _step_at(self, x):
        """The step whose place on the track is nearest ``x``."""
        room = max(self.width() - 2 * END, 1)
        share = min(max((x - END) / room, 0.0), 1.0)
        return self.minimum() + round(share * (self.maximum() - self.minimum()))

    def mousePressEvent(self, event):  # noqa: N802
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self.setValue(self._step_at(event.position().x()))

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.isEnabled() and event.buttons() & Qt.MouseButton.LeftButton:
            self.setValue(self._step_at(event.position().x()))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.isEnabled() and self.maximum() > self.minimum()
        room = self.width() - 2 * END
        bar = QRectF(END, BAR_TOP, room, BAR_THICK)
        track = QPainterPath()
        track.addRoundedRect(bar, BAR_THICK / 2, BAR_THICK / 2)
        painter.fillPath(track, look.color("track"))
        x = END + self._share() * self.room()
        if enabled:
            filled = QPainterPath()
            filled.addRoundedRect(QRectF(END, BAR_TOP, x - END, BAR_THICK), BAR_THICK / 2,
                                  BAR_THICK / 2)
            painter.fillPath(filled, look.color("accent"))
        steps = self.maximum() - self.minimum() + 1
        if steps <= MOST_TICKS:
            for index in range(steps):
                at = END + (index / (steps - 1) if steps > 1 else 0.0) * (room - 1)
                rule(painter, QRectF(at, TICK_TOP, 1, TICK_LENGTH), look.color("faint"))
        thumb = QRectF(x - THUMB / 2, 3, THUMB, THUMB)
        paint_bordered(painter, thumb, THUMB / 2, look.color("panel"),
                       look.color("accent" if enabled else "faint"), THUMB_BORDER)
        if self.hasFocus() and enabled:
            self._paint_focus(painter, thumb)

    def _paint_focus(self, painter, thumb):
        """The keyboard's ring, 2 px of the accent round the thumb, where the keyboard is."""
        look = self.look
        outer = thumb.adjusted(-3, -3, 3, 3)
        paint_bordered(painter, outer, outer.width() / 2, None, look.color("accent"),
                       device_width(painter, 2.0))


class StepWords(Themed, QWidget):
    """What the strip says of the step shown, on one line: the noun in the muted colour,
    then "3 / 12" and, after a dot, its name, in the mono font at weight 500: "Load case 1 /
    1 · All loads", "Mode 3 / 12 · 12.35 Hz"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.noun, self.count_text, self.detail = "Load case", "1 / 1", ""
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def show_words(self, noun, count_text, detail):
        self.noun, self.count_text, self.detail = noun, count_text, detail
        self.updateGeometry()
        self.update()

    def _scale(self):
        """How many times larger than it is drawn the font is made: 2 where the look's size
        has a half px (Drafting's 12.5), which Qt would set a whole px larger, 4 % wide, and
        which drawn at twice the size, then at half, comes out as Chrome sets it."""
        size = self.look.px("fs")
        return 1 if size == int(size) else 2

    def _pieces(self):
        """(text, font, colour key) of each piece of the line, in order, the fonts at
        _scale() times their size."""
        look, k = self.look, self._scale()
        size = look.px("fs") * k
        mono, plain = unhinted(look.font(size, 500, "mono")), unhinted(look.font(size, 400))
        pieces = [(self.noun, plain, "muted")] if self.noun else []
        pieces.append((self.count_text, mono, "text"))
        if self.detail:
            pieces += [("·", plain, "muted"), (self.detail, mono, "text")]
        return pieces

    def natural(self):
        """How wide the line is, in px, to the fraction: what Chrome lays the row out with."""
        k = self._scale()
        widths = [text_width(font, text) / k for text, font, _ in self._pieces()]
        return sum(widths) + 6 * (len(widths) - 1)

    def sizeHint(self):  # noqa: N802
        return QSize(round(self.natural() + 0.49), round(self.look.line("fs")))

    def paintEvent(self, _event):  # noqa: N802
        look, k = self.look, self._scale()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(1 / k, 1 / k)
        # The line stands where Chrome puts it in the strip, whose last px is its rule, and its
        # baseline falls on the px below the fraction (which is how the strip's centring
        # leaves it, a px higher than the whole px a widget is placed on would give).
        above, below = look.reach("fs")
        strip = self.parentWidget().height() - 1
        line = look.line("fs")
        baseline = (math.floor((strip - line) / 2 + (line - above - below) / 2 + above + 1e-6)
                    - self.y()) * k
        # It ends at the right edge of the widget, where the row's padding begins, as the
        # line is not a whole px wide.
        x = max(self.width() - self.natural(), 0.0) * k
        for text, font, key in self._pieces():
            painter.setFont(font)
            painter.setPen(look.color(key))
            painter.drawText(QPointF(x, baseline), text)
            x += text_width(font, text) + 6 * k


class Stepper(Themed, QWidget):
    """The strip: Previous, Play, Next, the track and the words. ``show`` sets what it
    steps through; the person's steps and plays are signalled."""

    #: The person chose step ``index``, from 0: by a button, the keys or the track.
    stepped = Signal(int)
    #: The person asked to play (True) or pause (False).
    playToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.noun, self.count, self.index = "load case", 1, 0
        self.playing = False
        self.setAccessibleName("Load case stepper (one load case, controls off)")
        self.previous = StepButton("stepBack", "Previous load case", parent=self)
        self.play = StepButton("play", "Play through load cases", primary=True, parent=self)
        self.next = StepButton("stepFwd", "Next load case", parent=self)
        self.track = TrackSlider(self)
        self.words = StepWords(self)
        self.track.words = self.words
        self._buttons = QWidget(self)
        buttons = QHBoxLayout(self._buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(2)
        for button in (self.previous, self.play, self.next):
            buttons.addWidget(button)
        self.row = QHBoxLayout(self)
        self.row.setSpacing(GAP)
        self.row.addWidget(self._buttons)
        self.row.addWidget(self.track, 1)
        self.row.addWidget(self.words)
        self.previous.clicked.connect(lambda: self._step(-1))
        self.next.clicked.connect(lambda: self._step(1))
        self.play.clicked.connect(self._play)
        self.track.valueChanged.connect(self.stepped)
        for control in (self.previous, self.play, self.next, self.track):
            control.installEventFilter(self)
        self.setTabOrder(self.previous, self.play)
        self.setTabOrder(self.play, self.next)
        self.setTabOrder(self.next, self.track)
        self.show_steps("load case", 1, 0, rules.LOAD_CASE)

    # ---- what it shows -------------------------------------------------------------------
    def show_steps(self, noun, count, index, detail):
        """Step through ``count`` steps called ``noun`` ("load case", "mode"), at the one
        numbered ``index`` from 0, whose name or value is ``detail``. With one load case, the
        controls are off, as the Diagrams mockup draws them; with none (a study without
        results) they are off too; with one mode, only Play is on, to animate it.
        """
        self.noun, self.count, self.index = noun, count, index
        many = count > 1
        for button in (self.previous, self.next, self.track):
            button.setEnabled(many)
        self.play.setEnabled(count > 0 and noun != LOAD_CASE)
        self.previous.setEnabled(many and index > 0)
        self.next.setEnabled(many and index < count - 1)
        self.track.blockSignals(True)
        self.track.setRange(0, max(count - 1, 0))
        self.track.setValue(index)
        self.track.blockSignals(False)
        if count:
            self.words.show_words(noun[:1].upper() + noun[1:], f"{index + 1} / {count}", detail)
        else:
            self.words.show_words("", f"No {noun}s", "")
        self._name(detail)
        self.track.update()

    def _name(self, detail):
        """Name the controls for a screen reader as the mockups' aria-labels do."""
        noun, count = self.noun, self.count
        group = f"{noun[:1].upper()}{noun[1:]} stepper"
        if noun == LOAD_CASE:
            group += " (one load case, controls off)"
        elif not count:
            group += " (no results, controls off)"
        self.setAccessibleName(group)
        self.previous.name("stepBack", f"Previous {noun}")
        self.next.name("stepFwd", f"Next {noun}")
        self.set_playing(self.playing)
        self.track.setAccessibleName(noun[:1].upper() + noun[1:])
        self.track.setAccessibleDescription(
            f"No {noun}s" if not count else
            f"{noun[:1].upper()}{noun[1:]} {self.index + 1} of {count}"
            + (f", {detail}" if detail else ""))

    def set_playing(self, playing):
        """Show Pause in place of Play while the mode shape plays, and Play again after."""
        self.playing = bool(playing)
        if self.playing:
            self.play.name("pause", "Pause")
        else:
            self.play.name("play", f"Play through {self.noun}s")

    # ---- what the person does ------------------------------------------------------------
    def _step(self, by):
        index = self.index + by
        if self.count > 1 and 0 <= index < self.count:
            self.stepped.emit(index)

    def _play(self):
        if self.play.isEnabled():
            self.playToggled.emit(not self.playing)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.KeyPress and watched.isEnabled():
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and not event.modifiers():
                self._step(-1 if key == Qt.Key.Key_Left else 1)
                return True
            if key == Qt.Key.Key_Space and not event.modifiers():
                self._play()
                return True
        return False

    def minimumSizeHint(self):  # noqa: N802
        """No width of its own to ask for: the mockups' strip wraps where it is narrow, and
        asking for its parts' widths would squeeze the Browser and Properties in a small
        window, so it is cut short instead."""
        return QSize(0, self.height())

    def restyle(self):
        height, side = round(self.look.px("tlH")), round(self.look.px("btn"))
        self.setFixedHeight(height)
        pad = round(self.look.px("padX"))
        # The rule under the row is its last px, and what is centred in the rest goes where
        # Chrome puts it, a px lower where the room left over is odd, which Qt's layout would
        # put a px higher.
        self.row.setContentsMargins(LEFT, (height - 1 - side) % 2, pad, 1)
        for widget in (self.previous, self.play, self.next):
            widget.updateGeometry()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rule(painter, QRectF(0, self.height() - 1, self.width(), 1), look.color("border"))

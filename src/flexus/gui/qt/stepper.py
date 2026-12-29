"""The stepper strip at the top of the bottom panel, drawn to the mockups' "Increments and
plots": Previous, Play and Next, a track with a mark for each step, and in words which step
it is on. While the 3D view shows the model, it steps through the load cases, or the
combinations, that the model is shown with, as the LoadCases and Combinations mockups draw it.
Over a result it steps through the study's: a static study of one load case or combination has
nothing to step to, so its controls are off, as the Diagrams mockup draws them, as they are over
the model of a project with one load case; modal and buckling studies step through their modes,
and Play animates the mode shape on the 3D view; and a study of an envelope steps through its
combinations, after the envelope itself, as the Envelope mockup draws it. Play shows the
combinations, or the load cases, one after another (Turning).

While the view shows the design data, it steps through the members that have a buckling length to
look at, after all of them at once, as the DesignCode and MemberDesign mockups draw it; and with
none left it says so, with its controls off, as MemberDesignAisc does.

The strip says what the person asks for (stepped, playToggled) and draws what it is told
(show); it moves nothing itself. With the keyboard on any of its controls, Left and Right
step and Space plays or pauses.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractSlider, QHBoxLayout, QSizePolicy, QWidget

from ...app import views as rules
from .chrome import _Button, Themed, text_width
from .look import device_width, paint_bordered, rule, snapped, unhinted
from . import icons

#: What a stepper over loads calls each: a load case, or a combination.
LOAD_CASE, COMBINATION = "load case", "combination"
#: What it steps through while the view shows the design data, and how the strip is then named.
TO_LOOK_AT, MEMBERS = "member to look at", "Members to look at"
#: How long each of them shows while they play, in seconds, and how long the next waits at least
#: after one that took longer than that to draw, so that Pause can still be pressed.
PACE, REST = 1.0, 0.15
#: The mockups' strip: the room left of the buttons, the gap between its parts, the track's
#: least width, its inside: the bar's top and height, how far the ends stand in, the ticks'
#: top and length, and the thumb's size and border, in px.
LEFT, GAP, TRACK_MIN = 8, 12, 160
TRACK_HEIGHT, BAR_TOP, BAR_THICK, END = 24, 8, 4, 7
TICK_TOP, TICK_LENGTH = 16, 5
THUMB, THUMB_BORDER = 14, 2
#: What Play is called where it shows load cases or combinations one after another.
PLAY_THROUGH = "Play through the {}s"
#: The icon before what the strip says where nothing is left to step through, and its gap, in px.
CHECK, CHECK_GAP = 14, 6
#: How much fainter a control is where it does nothing, as the Diagrams mockup has it.
OFF_OPACITY = 0.6
#: The most ticks drawn on the track: with more steps than this, a tick would sit under 3 px
#: from the next, and the track would be a comb.
MOST_TICKS = 60


class StepButton(_Button):
    """A button of the stepper: a 16 px icon, filled in, in a box ``btn`` px square, as the
    mockups draw them. Play stands on the soft accent, in the accent (``primary``), where it
    animates a mode shape; elsewhere it is muted, as the others are. Off, a button is faint, and
    fainter by OFF_OPACITY."""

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
        rect = QRectF(self.rect())
        if enabled and (self.primary or self.underMouse()):
            fill = "accentSoft" if self.primary else "panelAlt"
            path = QPainterPath()
            path.addRoundedRect(snapped(painter, rect), look.px("rBtn"), look.px("rBtn"))
            painter.fillPath(path, look.color(fill))
        color = look.color(("accent" if self.primary else "muted") if enabled else "faint")
        box = QRectF(0, 0, 16, 16)
        box.moveCenter(rect.center())
        if enabled:
            icons.paint(painter, box, self.icon_name(), color)
            return
        # Its picture is faded, not what it is drawn with: its fill and its line overlap, and there
        # the two would show darker than either.
        painter.setOpacity(OFF_OPACITY)
        painter.drawPixmap(box.topLeft(), icons.pixmap(self.icon_name(), color, 16,
                                                       self.devicePixelRatioF()))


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
        #: Whether there is nothing to step through, so that it is a bare bar from end to end.
        self.bare = False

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
        bar = (QRectF(0, (TRACK_HEIGHT - BAR_THICK) / 2, self.width(), BAR_THICK) if self.bare
               else QRectF(END, BAR_TOP, room, BAR_THICK))
        track = QPainterPath()
        track.addRoundedRect(bar, BAR_THICK / 2, BAR_THICK / 2)
        painter.fillPath(track, look.color("track"))
        if self.bare:
            return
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
    1 · All loads", "Mode 3 / 12 · 12.35 Hz", "Envelope · 10 combinations". Or a count and what
    it is of (``rest``), "22 members to look at", or after a tick (``ticked``), that there is
    nothing to step through: "All 56 members are ready to check"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.noun, self.count_text, self.detail = "Load case", "1 / 1", ""
        self.rest, self.ticked = "", False
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def show_words(self, noun, count_text, detail, rest="", ticked=False):
        self.noun, self.count_text, self.detail = noun, count_text, detail
        self.rest, self.ticked = rest, ticked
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
        if self.count_text:
            pieces.append((self.count_text, mono, "text"))
        if self.rest:
            pieces.append((self.rest, plain, "muted"))
        if self.detail:
            pieces += [("·", plain, "muted"), (self.detail, mono, "text")]
        return pieces

    def natural(self):
        """How wide the line is, in px, to the fraction: what Chrome lays the row out with."""
        k = self._scale()
        widths = [text_width(font, text) / k for text, font, _ in self._pieces()]
        return sum(widths) + 6 * (len(widths) - 1) + (CHECK + CHECK_GAP) * self.ticked

    def sizeHint(self):  # noqa: N802
        return QSize(round(self.natural() + 0.49), round(self.look.line("fs")))

    def paintEvent(self, _event):  # noqa: N802
        look, k = self.look, self._scale()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.ticked:
            middle = (self.parentWidget().height() - 1) / 2 - self.y()
            icons.paint(painter, QRectF(max(self.width() - self.natural(), 0.0),
                                        middle - CHECK / 2, CHECK, CHECK), "check",
                        look.color("muted"))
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
        x = (max(self.width() - self.natural(), 0.0)
             + (CHECK + CHECK_GAP) * self.ticked) * k
        for text, font, key in self._pieces():
            painter.setFont(font)
            painter.setPen(look.color(key))
            painter.drawText(QPointF(x, baseline), text)
            x += text_width(font, text) + 6 * k


class Turning(QObject):
    """Plays through load cases or combinations, or the members to look at: ``show_next`` shows the
    next one, and returns whether there is another after it, about once a second, and slower where
    one takes longer than that to show, as on a large model."""

    #: It started or stopped.
    changed = Signal(bool)

    def __init__(self, show_next, parent=None):
        super().__init__(parent)
        self.show_next = show_next
        self.on = False
        self.clock = time.monotonic
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._turn)

    def start(self):
        """Go on from what is shown, at once."""
        if not self.on:
            self.on = True
            self.changed.emit(True)
            self._turn()

    def stop(self):
        if self.on:
            self.on = False
            self._timer.stop()
            self.changed.emit(False)

    def _turn(self):
        began = self.clock()
        more = self.show_next()
        if not self.on:
            return  # showing it stopped the playing, as other results do
        if more:
            self._timer.start(round(1000 * max(PACE - (self.clock() - began), REST)))
        else:
            self.stop()


class Stepper(Themed, QWidget):
    """The strip: Previous, Play, Next, the track and the words. ``show_steps``, ``show_loads``,
    ``show_envelope`` and ``show_members`` set what it steps through; the person's steps and plays
    are signalled."""

    #: The person chose step ``index``, from 0: by a button, the keys or the track. Of an
    #: envelope, 0 is the envelope itself, and its combinations are numbered from 1; of the
    #: members to look at, 0 is all of them.
    stepped = Signal(int)
    #: The person asked to play (True) or pause (False).
    playToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.noun, self.count, self.index = LOAD_CASE, 1, 0
        self.playing = False
        self._playable = ""  # what Play does, in words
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
        self.show_steps(LOAD_CASE, 1, 0, rules.LOAD_CASE)

    # ---- what it shows -------------------------------------------------------------------
    def show_steps(self, noun, count, index, detail):
        """Step through ``count`` steps called ``noun`` ("load case", "mode"), at the one
        numbered ``index`` from 0, whose name or value is ``detail``. With one load case or
        combination, the controls are off, as the Diagrams mockup draws them; with none (a study
        without results) they are off too; with one mode, only Play is on, to animate it.
        """
        title, loads = noun[:1].upper() + noun[1:], noun in (LOAD_CASE, COMBINATION)
        if count:
            self.words.show_words(title, f"{index + 1} / {count}", detail)
        else:
            self.words.show_words("", f"No {noun}s", "")
        self._playable, self.play.primary = f"Play through {noun}s", True
        self._show(noun, count, index, count > 1, count > 0 and not loads,
                   f"one {noun}" if loads else "" if count else "no results",
                   f"{title} {index + 1} of {count}" + (f", {detail}" if detail else "")
                   if count else f"No {noun}s")

    def show_loads(self, noun, names, place):
        """Step through the loads that the model can be shown with: its load cases, or its
        combinations, as ``noun`` says, called ``names``, at the one at ``place``, from 0. The
        controls are on, unless there is only one."""
        more = len(names) > 1
        self._show_one(noun, names, place, len(names), place, more,
                       "" if more else f"one {noun}")

    def show_envelope(self, names, place):
        """Step through an envelope: the envelope itself, the first step, then its combinations,
        called ``names``, of which the one at ``place``, from 0, is shown, or with None the
        envelope."""
        if place is not None:
            self._show_one(COMBINATION, names, place, len(names) + 1, place + 1)
            return
        of = f"{len(names)} combination{'' if len(names) == 1 else 's'}"
        self.words.show_words("", "Envelope", of)
        self._playable, self.play.primary = PLAY_THROUGH.format(COMBINATION), False
        self._show(COMBINATION, len(names) + 1, 0, True, True, "", f"Envelope of {of}")

    def show_members(self, count, said, place=None, name="", ticked=True):
        """Step through the ``count`` members that have a buckling length to look at: all of them,
        the first step, of which ``said``, (how many, the rest), says what there is, then each, of
        which the one at ``place``, from 0, called ``name``, is shown, or with None all of them.
        With none, the strip says what is so instead, after a tick (``ticked``), and its controls
        are off."""
        many, rest = said
        self._playable, self.play.primary = PLAY_THROUGH.format("member") + " to look at", False
        if not count:
            self.words.show_words("", "", "", rest, ticked)
            self._show(TO_LOOK_AT, 0, 0, False, False, "none to look at", rest, MEMBERS)
            self.track.bare = True
        elif place is None:
            self.words.show_words("", many, "", rest)
            self._show(TO_LOOK_AT, count + 1, 0, True, True, "", f"{many} {rest}", MEMBERS)
        else:
            self.words.show_words("To look at", f"{place + 1} / {count}", name)
            self._show(TO_LOOK_AT, count + 1, place + 1, True, True, "",
                       f"Member {place + 1} of {count} to look at, {name}", MEMBERS)

    def _show_one(self, noun, names, place, count, index, on=True, off=""):
        """Stand at the load case or combination (``noun``) at ``place`` among ``names``, which is
        step ``index`` of ``count``, the controls being on, or off for the reason ``off``."""
        title = noun[:1].upper() + noun[1:]
        self.words.show_words(title, f"{place + 1} / {len(names)}", names[place])
        self._playable, self.play.primary = PLAY_THROUGH.format(noun), False
        self._show(noun, count, index, on, on, off,
                   f"{title} {place + 1} of {len(names)}, {names[place]}")

    def _show(self, noun, count, index, steps, plays, off, said, title=None):
        """Stand at step ``index`` of ``count``, with the controls on that ``steps`` and ``plays``
        say, and name them for a screen reader as the mockups' aria-labels do: ``off`` is why
        they are off, ``said`` the step shown, in words, and ``title`` what the strip steps
        through, if not a ``noun``."""
        self.noun, self.count, self.index = noun, count, index
        title = title or noun[:1].upper() + noun[1:]
        self.track.bare = False
        self.track.setEnabled(steps)
        self.play.setEnabled(plays)
        self.previous.setEnabled(steps and index > 0)
        self.next.setEnabled(steps and index < count - 1)
        self.track.blockSignals(True)
        self.track.setRange(0, max(count - 1, 0))
        self.track.setValue(index)
        self.track.blockSignals(False)
        self.setAccessibleName(f"{title} stepper" + (f" ({off}, controls off)" if off else ""))
        self.previous.name("stepBack", f"Previous {noun}")
        self.next.name("stepFwd", f"Next {noun}")
        self.set_playing(self.playing)
        self.track.setAccessibleName(title)
        self.track.setAccessibleDescription(said)
        self.track.update()

    def set_playing(self, playing):
        """Show Pause in place of Play while the mode shape or the combinations play, and Play
        again after."""
        self.playing = bool(playing)
        if self.playing:
            self.play.name("pause", "Pause")
        else:
            self.play.name("play", self._playable)

    # ---- what the person does ------------------------------------------------------------
    def _step(self, by):
        index = self.index + by
        if self.track.isEnabled() and 0 <= index < self.count:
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

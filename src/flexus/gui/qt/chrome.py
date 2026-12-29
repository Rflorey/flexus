"""The new window's chrome, drawn to the mockups (docs/design/mockups/Main.dc.html): the
command bar with its tabs and Run and Stop, the ribbon of commands under it, the cards the
panels sit on with their headers, the gutters between them, and the status bar.

Each piece paints itself from the look (flexus.gui.qt.look), with the mockups' sizes:
nothing here has a colour, size or radius of its own. Root, the window's central widget,
paints the window's background, Midnight's glows too, and the soft shadows under the ribbon,
the cards and Run, since a shadow falls outside what casts it. set_look() restyles a piece;
Root.set_look restyles every piece it holds, and lays the window out again, for the looks'
sizes differ: Drafting's bars are lower, its gutters 1 px.

The commands are QActions, which the window owns: a tab's ribbon page holds RibbonButtons
standing for them, as a menu item would, enabled, checked and named as they are. An action
tells a button its icon by the name in flexus.gui.qt.icons, in its "iconName" property.

The keyboard reaches every button: Tab goes along the command bar's tabs, Run and Stop,
then the ribbon's commands, and Space or Enter presses the one it is on, which shows a ring
in the look's accent while the keyboard is there. Alt and a tab's first letter choose it
from anywhere in the window. The mockups show none of this: it is drawn here.

A dialog's foot, as the Settings mockup draws it, holds DialogButtons: OK in the accent,
Cancel on a field, and a button drawn as a link, as Reset to defaults. Their ring shows while
the keyboard is in use in the dialog (KeyboardUse).
"""

from __future__ import annotations

import itertools
import math

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QAction, QColor, QFontInfo, QFontMetricsF, QKeyEvent, QKeySequence,
                           QPainter,
                           QPainterPath)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QSplitter, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from ..themes import css
from . import icons, sectiondraw
from .look import (current, device_width, fill_background, half_up, layout_units, paint_bordered,
                   paint_box, paint_shadows, qcolor, rounded, rule, snapped, unhinted)

#: The property of a QAction that names its icon (flexus.gui.qt.icons).
ICON = "iconName"


def icon_of(action):
    return action.property(ICON) if action is not None else None


def text_width(font, text):
    return QFontMetricsF(font).horizontalAdvance(text)


def draw_text(painter, point, text, font, px):
    """Draw ``text`` with its baseline at ``point``, in ``font``, at ``px`` as Chrome sets it:
    Qt draws a font of 12.5 px, as Drafting's, at 13, so where it does, the painter is scaled
    to the size the look asks for, about the point."""
    drawn = QFontInfo(font).pixelSize()
    painter.setFont(font)
    if not drawn or abs(drawn - px) < 0.01:
        painter.drawText(point, text)
        return
    painter.save()
    painter.translate(point)
    painter.scale(px / drawn, px / drawn)
    painter.drawText(QPointF(0, 0), text)
    painter.restore()


def laid_out_width(font, text, px):
    """How wide Chrome sets ``text`` in ``font`` at ``px``: Qt draws a font of 12.5 px, as
    Drafting's, at 13, so its advance is scaled back to the size the look asks for."""
    return text_width(font, text) * px / (QFontInfo(font).pixelSize() or px)


class HistoryKeys:
    """For a QLineEdit that is not a cell editor: Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z undo and redo
    the field's own text only while it has some to undo or redo, and otherwise they are the
    window's, which undo and redo the project. A QLineEdit takes these keys whenever it is
    editable, so that, left alone, the window's Undo does nothing while a field has the
    keyboard, as it does after Return in a Properties field."""

    def event(self, event):
        if event.type() == QEvent.Type.ShortcutOverride:
            if event.matches(QKeySequence.StandardKey.Undo):
                own = self.isUndoAvailable()
            elif event.matches(QKeySequence.StandardKey.Redo) or (
                    QKeySequence(event.keyCombination()) in REDO_KEYS):
                own = self.isRedoAvailable()
            else:
                return super().event(event)
            if not own:
                event.ignore()  # the shortcut of the window runs
                return True
        return super().event(event)


#: The keys the window redoes with (beside the platform's own, which QKeySequence.Redo is).
REDO_KEYS = (QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z"))


class Themed:
    """A piece of chrome that draws itself in a look. set_look(look) restyles it; until then it
    draws in the app's (look.current), as a dialog made before it is given one does."""

    _look = None

    @property
    def look(self):
        return self._look if self._look is not None else current()

    def set_look(self, look):
        self._look = look
        self.restyle()
        self.updateGeometry()
        self.update()

    def restyle(self):
        """Take the look's fonts and sizes: for what holds widgets of its own."""


def restyle_all(widget, look):
    """Give ``widget`` and every piece of chrome in it ``look``, parents first."""
    pieces = [widget] + widget.findChildren(QWidget)
    for piece in pieces:
        if isinstance(piece, Themed):
            piece.set_look(look)


# ---- buttons -------------------------------------------------------------------------------

#: Why a button gets the keyboard that shows its ring: Tab, Shift+Tab or a shortcut.
KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason)
#: Why the keyboard comes back as it was, ring and all: the window, or a menu, was away.
RETURNING = (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason)
#: The apps whose keyboard moves _keyboard_moved follows.
_FOLLOWED = []


def paint_ring(painter, box, corners, color):
    """The keyboard's ring: 2 px of ``color`` just inside ``box``, its corners (tl, tr, br,
    bl) rounded as ``corners`` give them, on the device's pixels as a border is, so it stays
    crisp wherever the button stands, at 125 % too."""
    outer = snapped(painter, box)
    width = device_width(painter, 2.0)
    inner = outer.adjusted(width, width, -width, -width)
    corners = css.clamp(corners, outer.width(), outer.height())
    ring = rounded(outer, corners)
    ring.addPath(rounded(inner, tuple(max(c - width, 0.0) for c in corners)))
    ring.setFillRule(Qt.FillRule.OddEvenFill)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillPath(ring, color)
    painter.restore()


def _keyboard_moved(old, now):
    """Qt passes the keyboard on as Tab would when what had it is hidden, which a click can
    do: on Maximise, which hides the 3D view, or on View's panels. A button it lands on that
    way shows no ring, as a browser shows :focus-visible only for the keyboard's own moves.
    (A window that closes gives the keyboard back to another window, which keeps its ring.)"""
    if not isinstance(now, _Button) or not now._ring or now._reason not in (
            Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
        return
    try:
        hidden = old is not None and old.window() is now.window() and not old.isVisible()
    except RuntimeError:  # what had it is being deleted
        hidden = False
    if hidden:
        now._ring = False
        now.update()


def _follow_the_keyboard():
    """Have _keyboard_moved see every move of the app's keyboard, once."""
    app = QApplication.instance()
    if app is not None and not any(followed is app for followed in _FOLLOWED):
        app.focusChanged.connect(_keyboard_moved)
        _FOLLOWED.append(app)


class _Button(Themed, QToolButton):
    """A button that paints itself, standing for an action (setDefaultAction) or not.

    Tab and Shift+Tab reach it, and Space or Enter presses it; a click doesn't give it the
    keyboard. While it has the keyboard from the keyboard, it shows a ring in the look's
    accent over whatever it paints (ring), as a browser shows :focus-visible; a click
    anywhere on the chrome hides the ring until the keyboard moves again."""

    def __init__(self, parent=None, action=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._ring = False  # whether it shows the ring while it has the keyboard
        self._reason = None  # why it last had the keyboard
        _follow_the_keyboard()
        if action is not None:
            self.setDefaultAction(action)

    def icon_name(self):
        """The icon it draws: its own, if it was given one, else its action's."""
        return self.property(ICON) or icon_of(self.defaultAction())

    def _hovered(self):
        return self.isEnabled() and self.underMouse()

    def shows_ring(self):
        """Whether it shows the keyboard's ring: it has the keyboard, from the keyboard."""
        return self._ring and self.hasFocus()

    def take_keyboard(self):
        """Take the keyboard for a shortcut, with the ring, even if it had the keyboard
        already, its ring hidden by a click."""
        self._ring = True
        self.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.update()

    def ring(self):
        """The ring's box, its corners (tl, tr, br, bl) and its colour: the button's own
        box, corners as its look rounds a button's, in the accent."""
        look = self.look
        return QRectF(self.rect()), (look.px("rBtn"),) * 4, look.color("accent")

    def paint_ring(self, painter):
        """The keyboard's ring: 2 px just inside the ring's box, its corners rounded."""
        paint_ring(painter, *self.ring())

    def event(self, event):
        if event.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave):
            self.update()
        handled = super().event(event)
        if event.type() == QEvent.Type.Paint and self.shows_ring():
            # Over what the button painted, whichever button it is.
            self.paint_ring(QPainter(self))
        return handled

    def focusInEvent(self, event):  # noqa: N802 (Qt's name)
        self._reason = event.reason()
        if event.reason() in KEYBOARD:
            self._ring = True
        elif event.reason() not in RETURNING:
            self._ring = False
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):  # noqa: N802
        if event.reason() not in RETURNING:
            self._ring = False
        super().focusOutEvent(event)
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        focused = QApplication.focusWidget()
        if isinstance(focused, _Button) and focused._ring:
            focused._ring = False  # the pointer is in use: the keyboard's ring goes
            focused.update()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        super().keyPressEvent(as_space(event))

    def keyReleaseEvent(self, event):  # noqa: N802
        super().keyReleaseEvent(as_space(event))


def as_space(event):
    """A key ``event`` as a button takes it: Enter and Return, with no modifier but the
    keypad's, press it as Space does."""
    plain = not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or not plain:
        return event
    return QKeyEvent(event.type(), Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ",
                     event.isAutoRepeat(), event.count())


class CommandTab(_Button):
    """A tab of the command bar, above the ribbon: Home, Studies, Results, View. Checked,
    it is the one whose ribbon shows, and joins the ribbon as the look joins them."""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setAutoExclusive(True)

    def name_font(self):
        """The font of its name: the look's, at 600 while it is the current tab, else 500."""
        return self.look.font("fs", 600 if self.isChecked() else 500)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        width = 2 + 24 + text_width(self.name_font(), self.text())
        return QSize(round(width + 0.49), round(self.look.px("cmdTabH")))

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def nextCheckState(self):  # noqa: N802
        super().nextCheckState()
        self.updateGeometry()

    def checkStateSet(self):  # noqa: N802
        super().checkStateSet()
        self.updateGeometry()

    def box(self):
        """Where the tab's box is drawn, in its own px: one lower than it stands when the
        look's tabs overlap the ribbon (tabMb is -1), which then draws the rest."""
        drop = -min(self.look.px("tabMb"), 0)
        return QRectF(self.rect()).translated(0, drop)

    def ring(self):
        _, _, color = super().ring()
        return QRectF(self.rect()), self.look.radii("tabOnR"), color

    def focusInEvent(self, event):  # noqa: N802
        super().focusInEvent(event)
        # Qt leaves Tab only the tab with the keyboard, as it does radio buttons: here each
        # is a stop of Tab's, and the arrow keys go along them as well.
        for tab in self.group().buttons() if self.group() is not None else ():
            tab.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            paint_tab_box(painter, self.box(), look)
            color = look.color("tabOnFg")
        else:
            color = look.color("text" if self._hovered() else "muted")
        painter.setFont(self.name_font())
        painter.setPen(color)
        painter.drawText(self.box().adjusted(1, 1, -1, -1), Qt.AlignmentFlag.AlignCenter,
                         self.text())


def paint_tab_box(painter, box, look):
    """The current tab's box: its background, its border (its bottom edge in its own colour,
    to join the ribbon), and Drafting's accent rule along its foot (its inset shadow)."""
    corners = css.clamp(look.radii("tabOnR"), box.width(), box.height())
    paint_box(painter, box, look, fill=look.background("tabOnBg"), corners=corners)
    border, bottom = look.color("tabOnBorder"), look.color("tabOnBorderB")
    if border.alpha():
        paint_box(painter, box, look, border=border, widths=1, corners=corners)
        if bottom != border:
            painter.fillRect(QRectF(box.left() + 1, box.bottom() - 1, box.width() - 2, 1),
                             bottom)
    # An inset shadow falls inside the border, which every tab has, 1 px, if only clear: so
    # Drafting's rule stops 1 px short of the tab's foot and of its sides.
    inner = box.adjusted(1, 1, -1, -1)
    for shadow in look.shadows("tabOnShadow"):
        if shadow.inset and shadow.blur == 0 and shadow.x == 0:
            height = abs(shadow.y) + shadow.spread
            top = inner.bottom() - height if shadow.y < 0 else inner.top()
            painter.fillRect(QRectF(inner.left(), top, inner.width(), height),
                             qcolor(shadow.color))


#: How strongly Run shows while it is off, as an analysis runs, its shadow too: as CSS
#: fades an element with opacity (the mockups don't show it off: designed here).
FADED = 0.45
#: How opaque the command bar's Undo and Redo are while there is nothing to undo or redo.
UNDO_FADED = 0.6
#: A ribbon button's chevron, in px, where it has a menu to open (the Diagrams mockup's Forces).
CHEVRON = 12


class RunButton(_Button):
    """The command bar's Run: the look's accent, with the Play icon, standing for the
    window's Run analysis. Its shadow is the root's to draw (Root.cast_shadow), as strongly
    as Run shows (shadow_opacity)."""

    def __init__(self, action, parent=None):
        super().__init__(parent, action)
        self.setText("Run")

    def actionEvent(self, event):  # noqa: N802
        super().actionEvent(event)
        self.setText("Run")  # not the action's own text, "Run analysis"

    def shadow_opacity(self):
        """How strongly its shadow shows: as strongly as Run does, FADED while it's off."""
        return 1.0 if self.isEnabled() else FADED

    def sizeHint(self):  # noqa: N802
        width = 10 + 16 + 6 + text_width(self.look.font("fs", 600), self.text()) + 14
        return QSize(round(width + 0.49), round(self.look.px("ctrlH")))

    def ring(self):
        # On the accent, in the colour drawn on it, 2 px in from the edge.
        look = self.look
        radius = max(look.px("r") - 2, 0)
        return (QRectF(self.rect()).adjusted(2, 2, -2, -2), (radius,) * 4,
                look.color("onAccent"))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(FADED)
        fill = look.color("accent")
        if self.isDown():
            fill = fill.darker(112)
        elif self._hovered():
            fill = fill.lighter(108) if look.dark else fill.darker(106)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill=fill, corners=look.px("r"))
        on = look.color("onAccent")
        icons.paint(painter, QRectF(10, rect.center().y() - 8, 16, 16), "play", on)
        painter.setFont(look.font("fs", 600))
        painter.setPen(on)
        painter.drawText(rect.adjusted(32, 0, -14, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class FieldButton(_Button):
    """A square button on a field, as the command bar's Stop: a border, the field's colour,
    and its icon, filled, 14 px, muted. Off, as Stop is while nothing runs, it looks the
    same, as the mockups draw Stop beside a study that has finished, but doesn't light up
    under the pointer."""

    def sizeHint(self):  # noqa: N802
        side = round(self.look.px("ctrlH"))
        return QSize(side, side)

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("r"),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        fill = look.color("panelAlt" if self._hovered() else "field")
        paint_box(painter, rect, look, fill=fill, border="border", widths=1,
                  corners=look.px("r"))
        color = look.color("text" if self._hovered() else "muted")
        box = QRectF(0, 0, 14, 14)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon_name(), color)


class GhostButton(_Button):
    """A small square button that shows only its icon until the pointer is over it: the
    ribbon's collapse, a panel header's, the bottom panel's. ``size`` and ``icon_size`` in
    px; ``radius`` the look's token for its corners; ``faded``, if given, how opaque it is
    while it is off (the command bar's Undo and Redo: 0.6, as the mockups draw a button
    that does nothing)."""

    def __init__(self, icon, tip, size=24, icon_size=16, radius="rBtn", parent=None,
                 action=None, faded=None, stroke=icons.STROKE):
        super().__init__(parent, action)
        self.setProperty(ICON, icon)
        if action is None:  # an action's tip follows its changes
            self.setToolTip(tip)
        self.setAccessibleName(tip)
        self._side, self._icon_size, self._radius = size, icon_size, radius
        self._faded, self._stroke = faded, stroke
        self.setFixedSize(size, size)

    def sizeHint(self):  # noqa: N802
        return QSize(self._side, self._side)

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px(self._radius),) * 4, color

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        if self._faded is not None and not self.isEnabled():
            painter.setOpacity(self._faded)
        if self._hovered() or self.isChecked():
            paint_box(painter, rect, look, fill=look.color("accentSoft" if self.isChecked()
                                                           else "panelAlt"),
                      corners=look.px(self._radius))
        color = look.color("muted" if self.isEnabled() else "faint")
        if self._hovered():
            color = look.color("text")
        box = QRectF(0, 0, self._icon_size, self._icon_size)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon_name(), color, stroke=self._stroke)


class CommandRule(Themed, QWidget):
    """The 1 px rule that parts the command bar's Undo and Redo from what follows, 18 px high,
    in the border colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(1, 18)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        rule(painter, QRectF(0, 0, 1, 18), self.look.color("border"))


class RibbonButton(_Button):
    """A command on the ribbon: its icon, 20 px, over its name, 12 px. Checked, as a
    display that is on, it sits on the soft accent, its icon in the accent; and if it is
    one of a choice, as the looks are, its name is heavier, as the mockups' chosen result
    is, where their displays that are on aren't. A button with a menu (setMenu) opens it,
    and says so with a small chevron after its name."""

    def __init__(self, action, parent=None, menu=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # The menu first: setMenu after setDefaultAction drops the action again.
        if menu is not None:
            self.setMenu(menu)
        self.setDefaultAction(action)

    def actionEvent(self, event):  # noqa: N802 (Qt's name)
        super().actionEvent(event)
        action = self.defaultAction()
        if action is not None and event.type() == QEvent.Type.ActionChanged:
            self.setVisible(action.isVisible())  # a command left off the ribbon has no button

    def _label(self):
        action = self.defaultAction()
        text = action.iconText() if action is not None else self.text()
        return text.replace("&&", "\0").replace("&", "").replace("\0", "&")

    def one_of_a_choice(self):
        """Whether it stands for one of a choice: an action of an exclusive QActionGroup."""
        action = self.defaultAction()
        group = action.actionGroup() if action is not None else None
        return group is not None and group.isExclusive()

    def name_font(self):
        """The font of its name, 12 px: at 600 while it is the choice made, else 500."""
        return self.look.font(12, 600 if self.isChecked() and self.one_of_a_choice() else 500)

    def sizeHint(self):  # noqa: N802
        # One of a choice is as wide as its name in the heavier weight, chosen or not, so
        # choosing it moves nothing.
        weight = 600 if self.one_of_a_choice() else 500
        # Its width is its name's as Chrome sets it, to the fraction, as paintEvent draws it:
        # the hinted width, a px or two over, made Drafting's Forces button 1.2 px too wide.
        width = text_width(unhinted(self.look.font(12, weight)), self._label())
        if self.menu() is not None:
            gap, pull = self._chevron_join()
            width += gap + CHEVRON - pull  # the name, the gap, then the mockup's 12 px chevron
        return QSize(max(52, round(width + 16 + 0.49)), round(self.look.px("ribBtnH")))

    def _chevron_join(self):
        """(the gap between a menu button's name and its chevron, how far the chevron is
        pulled into its right padding), in px: the Diagrams mockup's Forces has 2 and 0; the
        Dynamics mockup's New study, tight: 1 and 3."""
        action = self.defaultAction()
        tight = action is not None and action.property("chevronTight")
        return (1, 3) if tight else (2, 0)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        on = self.isChecked()
        if on or self.isDown() or self._hovered():
            fill = look.color("accentSoft" if on or self.isDown() else "panelAlt")
            paint_box(painter, rect, look, fill=fill, corners=look.px("rBtn"))
        enabled = self.isEnabled()
        # Run's icon is in the accent, as the Dynamics mockup draws it (ribbonAccent).
        action = self.defaultAction()
        accent = on or (action is not None and action.property("ribbonAccent"))
        icon_color = look.color("accent" if accent else "muted") if enabled else look.color("faint")
        text_color = look.color("text" if enabled else "faint")
        # The icon and the name, 2 px apart, centred together: 20 + 2 + 14 px of line.
        top = rect.center().y() - (20 + 2 + 14) / 2
        icons.paint(painter, QRectF(rect.center().x() - 10, top, 20, 20), self.icon_name(),
                    icon_color)
        font = unhinted(self.name_font())  # set as Chrome sets it, to the fraction
        painter.setFont(font)
        painter.setPen(text_color)
        label = self._label()
        line = QRectF(rect.left(), top + 22, rect.width(), 14)
        # The name's baseline where Chrome sets it in its 14 px line: on the px below the
        # fraction the line's centring leaves it at (Qt would centre the text in the line
        # itself, a px lower).
        above, below = look.reach(12)
        base = math.floor(line.top() + (14 - above - below) / 2 + above + 1e-6)
        width = text_width(font, label)
        if self.menu() is None:
            painter.drawText(QPointF(rect.center().x() - width / 2, base), label)
            return
        gap, pull = self._chevron_join()
        left = rect.center().x() - (width + gap + CHEVRON - pull) / 2
        painter.drawText(QPointF(left, base), label)
        icons.paint(painter, QRectF(left + width + gap, line.top() + (14 - CHEVRON) / 2, CHEVRON,
                                    CHEVRON), "chevD",
                    look.color("muted" if enabled else "faint"))


# ---- the command bar and the ribbon ---------------------------------------------------------

class CommandBar(Themed, QWidget):
    """The bar of tabs above the ribbon, with Run and Stop at its right end. ``tabChanged``
    says which tab was chosen, by its index. Alt and a tab's first letter choose it from
    anywhere in the window, Alt+H Home say, and give it the keyboard."""

    tabChanged = Signal(int)

    def __init__(self, run_action, stop_action, parent=None, undo_action=None,
                 redo_action=None, search=None):
        super().__init__(parent)
        self.tabs = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self.tabChanged)
        self._tab_row = QHBoxLayout()
        self._tab_row.setSpacing(2)
        self._tab_row.setContentsMargins(0, 0, 0, 0)
        self.run_button = RunButton(run_action)
        self.stop_button = FieldButton(action=stop_action)
        self._right = QHBoxLayout()
        self._right.setSpacing(8)
        self._right.setContentsMargins(0, 0, 0, 0)
        # Undo and Redo, 2 px apart, and a rule, left of what the mockups' command search
        # leaves room for, and of Run.
        self.undo_button = self.redo_button = self.history_rule = None
        #: The search of the title bar (flexus.gui.qt.search.SearchBox), left of all that follows.
        self.search = search
        if search is not None:
            # The field's box takes the room in the layout, a slot as wide and high; the search
            # stands in it, and its ring 2 px out of it (search.RING), over what is round it.
            self._search_slot = QWidget(self)
            self._search_slot.installEventFilter(self)
            search.setParent(self)
            self._right.addWidget(self._search_slot)
        if undo_action is not None:
            history = QHBoxLayout()
            history.setSpacing(2)
            history.setContentsMargins(0, 0, 0, 0)
            side = 30  # ctrlH, which restyle sets
            self.undo_button = GhostButton("undo", "Undo", side, 16, "rBtn", self,
                                           undo_action, faded=UNDO_FADED)
            self.redo_button = GhostButton("redo", "Redo", side, 16, "rBtn", self,
                                           redo_action, faded=UNDO_FADED)
            self.history_rule = CommandRule(self)
            history.addWidget(self.undo_button)
            history.addWidget(self.redo_button)
            self._right.addLayout(history)
            self._right.addWidget(self.history_rule)
        self._right.addWidget(self.run_button)
        self._right.addWidget(self.stop_button)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(16)
        self._row.addLayout(self._tab_row)
        self._row.addStretch(1)
        self._row.addLayout(self._right)
        self._row.setAlignment(self._tab_row, Qt.AlignmentFlag.AlignBottom)
        self._row.setAlignment(self._right, Qt.AlignmentFlag.AlignBottom)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if (self.search is not None and watched is self._search_slot
                and event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show)):
            self._place_search()
        return False

    def _place_search(self):
        """Stand the search over its slot, its ring's room round it."""
        ring = 2
        self.search.setGeometry(self._search_slot.geometry().adjusted(-ring, -ring, ring, ring))
        self.search.raise_()

    def add_tab(self, text):
        tab = CommandTab(text, self)
        self._group.addButton(tab, len(self.tabs))
        self.tabs.append(tab)
        self._tab_row.addWidget(tab, 0, Qt.AlignmentFlag.AlignBottom)
        if len(self.tabs) == 1:
            tab.setChecked(True)
        tab.set_look(self.look)
        choose = QAction(f"Choose {text}", self)
        choose.setShortcut(QKeySequence(f"Alt+{text[0]}"))
        choose.triggered.connect(lambda _checked=False, tab=tab: self._choose(tab))
        self.addAction(choose)  # as the window's own actions: its keys work all over it
        return tab

    def _choose(self, tab):
        """Choose ``tab`` from the keyboard, as a click would, and give it the keyboard."""
        tab.take_keyboard()
        tab.click()

    def current(self):
        return self._group.checkedId()

    def set_current(self, index):
        self.tabs[index].setChecked(True)
        for tab in self.tabs:
            tab.updateGeometry()

    def restyle(self):
        look = self.look
        frame = round(look.px("frameX"))
        self._row.setContentsMargins(frame, 0, frame, 0)
        self._tab_row.setContentsMargins(0, 0, 0, max(round(look.px("tabMb")), 0))
        if self.undo_button is not None:
            side = round(look.px("ctrlH"))
            for button in (self.undo_button, self.redo_button):
                button._side = side
                button.setFixedSize(side, side)
        self._right.setContentsMargins(0, 0, 0, round(look.px("cmdRightMb")))
        self.setMinimumHeight(round(look.px("cmdH")))
        if self.search is not None:
            self._search_slot.setFixedSize(300, round(look.px("ctrlH")))


class RibbonGroup(Themed, QWidget):
    """A group of commands on the ribbon, its name under them: "Result", "Export"."""

    def __init__(self, title, actions=(), parent=None):
        super().__init__(parent)
        self.title = title
        self.buttons = []
        self._row = QHBoxLayout()
        self._row.setSpacing(2)
        self._row.setContentsMargins(0, 0, 0, 0)
        # The name centred on its 13 px line, as CSS centres the font's height on it.
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        # The buttons and the name, centred together on the ribbon, as the mockups centre
        # them; an odd pixel left over goes below, where the mockups' pictures, drawn at
        # twice the size, show their text.
        column = QVBoxLayout(self)
        column.setSpacing(2)
        column.setContentsMargins(6, 0, 6, 0)
        column.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(self._row)
        column.addWidget(self.label, 0, Qt.AlignmentFlag.AlignHCenter)
        for action in actions:
            self.add(action)

    def add(self, action, menu=None):
        button = RibbonButton(action, self, menu)
        self.buttons.append(button)
        self._row.addWidget(button)
        button.set_look(self.look)
        return button

    def restyle(self):
        look = self.look
        self.label.setFont(look.label_font(500))
        self.label.setText(look.label_text(self.title))
        self.label.setFixedHeight(13)
        pal = self.label.palette()
        pal.setColor(self.label.foregroundRole(), look.color("muted"))
        self.label.setPalette(pal)


class RibbonRule(Themed, QWidget):
    """The rule between two groups: 1 px, 10 px short of the ribbon's border above and
    below, 4 px of room each side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(9)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        # Whole device pixels, one wide, at any scale (rule), as the mockups' 1 px rules are.
        rule(painter, QRectF(4, 10, 1, max(self.height() - 20, 0)), self.look.color("border"))


class RibbonPage(Themed, QWidget):
    """A tab's commands: groups, side by side, ruled apart."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.groups = []
        self._row = QHBoxLayout(self)
        self._row.setSpacing(0)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.addStretch(1)

    def add_group(self, title, actions=()):
        if self.groups:
            self._row.insertWidget(self._row.count() - 1, RibbonRule(self))
        group = RibbonGroup(title, actions, self)
        self.groups.append(group)
        self._row.insertWidget(self._row.count() - 1, group)
        restyle_all(group, self.look)
        return group


class Ribbon(Themed, QWidget):
    """The ribbon: the current tab's commands on a card, which ``collapse`` folds away, to
    leave only the tabs; choosing a tab unfolds it again."""

    collapsedChanged = Signal(bool)

    def __init__(self, bar, parent=None):
        super().__init__(parent)
        self.bar = bar
        self.pages = QStackedWidget(self)
        self.collapse = GhostButton("chevU", "Collapse the ribbon", 24, 16, "rBtn", self)
        self.collapse.clicked.connect(lambda: self.set_collapsed(True))
        # As the mockups place it, its margin: at the right, 6 px below the ribbon's border
        # and 2 px short of its padding (restyle).
        side = QVBoxLayout()
        side.setContentsMargins(0, 6, 2, 0)
        side.addWidget(self.collapse)
        side.addStretch(1)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(0)
        self._row.addWidget(self.pages, 1)
        self._row.addLayout(side)
        self.collapsed = False
        bar.tabChanged.connect(self._tab_chosen)

    def add_page(self, title):
        page = RibbonPage(self)
        self.pages.addWidget(page)
        self.bar.add_tab(title)
        page.set_look(self.look)
        return page

    def _tab_chosen(self, index):
        self.pages.setCurrentIndex(index)
        if self.collapsed:
            self.set_collapsed(False)
        self.update()

    def set_collapsed(self, collapsed):
        if collapsed == self.collapsed:
            return
        self.collapsed = collapsed
        self.setVisible(not collapsed)
        self.collapsedChanged.emit(collapsed)

    def restyle(self):
        look = self.look
        self.setFixedHeight(round(look.px("ribbonH")))
        # What it holds sits inside its border and its padding, 6 px at each end, as in the
        # mockups: the groups, the rules between them and the collapse button.
        top, right, bottom, left = (round(width) for width in css.widths(look.token("ribBw")))
        self._row.setContentsMargins(left + 6, top, right + 6, bottom)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        widths = css.widths(look.token("ribBw"))
        if len(set(widths)) == 1 and widths[0] > 0:
            # The border is whole device pixels, one crisp line at 125 % and 150 % too, as a
            # card's is (Card.paintEvent): the fill stops halfway under it.
            corners = look.radii("ribR")
            outer = snapped(painter, rect)
            half = device_width(painter, widths[0]) / 2
            paint_box(painter, outer.adjusted(half, half, -half, -half), look, fill="cardBg",
                      corners=tuple(max(c - half, 0.0) for c in corners))
            paint_bordered(painter, rect, corners[0], None, look.color("border"), widths[0])
        elif not any(look.radii("ribR")):
            # No corners to round, and rules of one side or another, as Drafting's, above and
            # below: each is whole device pixels, one at least, as Chrome takes a border down.
            paint_box(painter, rect, look, fill="cardBg")
            top, right, bottom, left = widths
            color = look.color("border")
            if top:
                rule(painter, QRectF(rect.left(), rect.top(), rect.width(), top), color)
            if bottom:
                rule(painter, QRectF(rect.left(), rect.bottom() - bottom, rect.width(), bottom),
                     color)
            if left:
                rule(painter, QRectF(rect.left(), rect.top(), left, rect.height()), color)
            if right:
                rule(painter, QRectF(rect.right() - right, rect.top(), right, rect.height()),
                     color)
        else:  # no border, as Graphite's
            paint_box(painter, rect, look, fill="cardBg", corners="ribR")
        # The current tab reaches 1 px into the ribbon in the looks whose tabs overlap it:
        # the row of the ribbon's border under it is the tab's.
        drop = -min(look.px("tabMb"), 0)
        tab = self.bar.tabs[self.bar.current()] if self.bar.current() >= 0 else None
        if drop and tab is not None and tab.isVisible():
            left = tab.mapTo(self.window(), QPoint(0, 0)).x() - self.mapTo(
                self.window(), QPoint(0, 0)).x()
            box = QRectF(left, -tab.height() + drop, tab.width(), tab.height())
            painter.save()
            painter.setClipRect(QRectF(left, 0, tab.width(), drop))
            paint_tab_box(painter, box, look)
            painter.restore()


# ---- cards ------------------------------------------------------------------------------------

class Card(Themed, QWidget):
    """A card the panels sit on: the look's card colour, border and corners, or ``fill``
    for its background, as the 3D view's card takes the view's. ``padding``, (above and
    below, at the sides) as CSS writes it, each a token or px, is the room inside its
    border, as the Browser's (4 px, selInset). Its shadow is the root's to draw."""

    def __init__(self, name, fill="cardBg", strip=False, padding=(0, 0), lead=None, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.fill = fill
        #: The token for the height of what stands above the strip, as the bottom panel's
        #: stepper does, or None.
        self.lead = lead
        #: Whether the card's top is a strip of tabs, as the bottom panel's: the look's
        #: alternate panel colour, ptabH high, ruled off below.
        self.strip = strip
        self.padding = padding
        self.bleed = 0  # px the right margin gives up to what is in it, whole device px
        self.body = QVBoxLayout(self)
        self.body.setSpacing(0)

    def restyle(self):
        look = self.look
        width = look.px("cardBw")
        y, x = (look.px(p) if isinstance(p, str) else p for p in self.padding)
        self.body.setContentsMargins(round(width + x), round(width + y),
                                     round(width + x) - self.bleed, round(width + y))

    def corners(self):
        return (self.look.px("cardR"),) * 4

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        radius, width = look.px("cardR"), look.px("cardBw")
        # The fill, on the device's pixels and stopping halfway under the border, which is
        # whole device pixels too (paint_bordered), so it is one crisp line at 125 % as well.
        # A look whose cards have no border (Drafting, Graphite) gets the fill alone:
        # paint_bordered would draw it at least one device pixel wide.
        outer = snapped(painter, rect)
        half = device_width(painter, width) / 2 if width > 0 else 0.0
        paint_box(painter, outer.adjusted(half, half, -half, -half), look, fill=self.fill,
                  corners=max(radius - half, 0.0))
        if width > 0:
            paint_bordered(painter, rect, radius, None, look.color("border"), width)
        corners = (radius,) * 4
        if self.strip:
            edge = width
            inner = rect.adjusted(edge, edge, -edge, -edge)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setClipPath(rounded(inner, tuple(max(c - edge, 0) for c in corners)))
            height = look.px("ptabH")
            top = inner.top() + (look.px(self.lead) if self.lead else 0)
            strip = snapped(painter, QRectF(inner.left(), top, inner.width(), height - 1))
            painter.fillRect(strip, look.color("panelAlt"))
            rule(painter, QRectF(inner.left(), top + height - 1, inner.width(), 1),
                 look.color("border"))
            painter.restore()


class PanelHeader(Themed, QWidget):
    """A panel's title, "MODEL" or "PROPERTIES", with its buttons at the right. ``height`` and
    ``margins`` (left, top, right) are the mockups' for that panel; the right margin a token
    or px."""

    def __init__(self, title, height, margins, parent=None):
        super().__init__(parent)
        self.title = title
        self._height, self._margins = height, margins
        self.label = QLabel()
        self._row = QHBoxLayout(self)
        self._row.setSpacing(2)
        self._row.addWidget(self.label, 1)

    def add_button(self, button):
        self._row.addWidget(button)
        return button

    def restyle(self):
        look = self.look
        left, top, right = (look.px(m) if isinstance(m, str) else m for m in self._margins)
        self._row.setContentsMargins(round(left), round(top), round(right), 0)
        self.setFixedHeight(self._height)
        self.label.setFont(look.label_font(600))
        self.label.setText(look.label_text(self.title))
        pal = self.label.palette()
        pal.setColor(self.label.foregroundRole(), look.color("muted"))
        self.label.setPalette(pal)


class Splitter(Themed, QSplitter):
    """The gutters between cards: as wide as the look's gutter, and see-through."""

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setChildrenCollapsible(False)

    def restyle(self):
        self.setHandleWidth(max(1, round(self.look.px("gutter"))))


# ---- the status bar ------------------------------------------------------------------------

#: How the status bar's words are laid out: a label only as high as its font, in the middle
#: of the bar, an odd pixel left over going below, which puts them on the mockups' line.
#: (A label as high as the bar would centre them itself, and draw them 1 px lower.)
CENTRED = Qt.AlignmentFlag.AlignVCenter


class StatusItem(Themed, QWidget):
    """An item of the status bar: an icon, 14 px, and a few words, 6 px apart, the words in
    the colour ``ink``. The units, the agent connected and the zoom are buttons in the
    mockups, with 4 px of padding each side: so they are here too, known by their icons
    (BUTTONS)."""

    #: The icons of the items that the mockups make buttons.
    BUTTONS = ("ruler", "zoom", "agent")

    #: The button was pressed, for an item that is one.
    clicked = Signal()

    def __init__(self, icon, text="", tone="muted", mono=False, link=False, parent=None,
                 ink="muted"):
        super().__init__(parent)
        self.ink = ink
        self.icon, self.tone, self.mono, self.link = icon, tone, mono, link
        #: The room each side of the icon and the words: 4 px for a button, else none. A
        #: link, as the Diagrams mockup's warning is, presses like a button but has none.
        self.padding = 4 if icon in self.BUTTONS else 0
        self.label = QLabel(text)
        row = QHBoxLayout(self)
        # The icon is painted in the first 14 + 6 px after the padding.
        row.setContentsMargins(self.padding + 20, 0, self.padding, 0)
        row.setSpacing(0)
        row.addWidget(self.label, 0, CENTRED)
        self._pressed = False
        #: Whether its menu is open: it is drawn pressed, as the mockup's units item is.
        self.active = False
        if icon in self.BUTTONS or link:
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # Tab reaches it, as a button
        if link:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def pressable(self):
        return self.icon in self.BUTTONS or self.link

    def set_active(self, on):
        """Draw the item pressed, its menu being open: on the soft accent, its icon in the
        accent and its words in the text colour."""
        self.active = bool(on)
        self.restyle()
        self.update()

    def show_icon(self, icon, tone):
        """Draw icon ``icon`` in the colour ``tone``, as a link to a warning and to an error
        differ."""
        self.icon, self.tone = icon, tone
        self.update()

    def text(self):
        return self.label.text()

    def setText(self, text):  # noqa: N802 (as QLabel's)
        self.label.setText(text)

    def restyle(self):
        look = self.look
        font = look.font("fsSm", 400, "mono" if self.mono else "ui")
        # A link's words are a sentence, and unhinted, as Chrome sets text, are as wide as the
        # mockup's; the short words of the others come out right either way.
        self.label.setFont(unhinted(font) if self.link else font)
        pal = self.label.palette()
        pal.setColor(self.label.foregroundRole(), look.color("text" if self.active else self.ink))
        self.label.setPalette(pal)

    def mousePressEvent(self, event):  # noqa: N802
        self._pressed = self.pressable() and event.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        pressed, self._pressed = self._pressed, False
        if (pressed and event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        """Space or Enter presses a button item, as they press a button."""
        if self.pressable() and event.key() in (
                Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        if self.active:
            painter.fillPath(rounded(QRectF(0, middle - 10, self.width(), 20),
                                     (self.look.px("rSm"),) * 4), self.look.color("accentSoft"))
        icons.paint(painter, QRectF(self.padding, middle - 7, 14, 14), self.icon,
                    self.look.color("accent" if self.active else self.tone))
        if self.hasFocus() and self.focusPolicy() != Qt.FocusPolicy.NoFocus:
            look = self.look
            paint_ring(painter, QRectF(self.rect()), (look.px("rBtn"),) * 4,
                       look.color("accent"))


class StatusBar(Themed, QWidget):
    """The status bar: items from the left, 16 px apart, on the look's status colour, with
    its rule above, for Drafting."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(16)
        self._row.addStretch(1)

    def add(self, widget, right=False):
        # A plain label, as the window's latest message, centred as an item centres its
        # words; an item fills the bar's height, its icon on the bar's middle.
        alignment = Qt.AlignmentFlag(0) if isinstance(widget, StatusItem) else CENTRED
        if right:
            self._row.addWidget(widget, 0, alignment)
        else:
            self._row.insertWidget(self._row.count() - 1, widget, 0, alignment)
        return widget

    def restyle(self):
        look = self.look
        frame = round(look.px("frameX"))
        rule = css.rule(look.token("statusRule"))
        self._row.setContentsMargins(frame, round(rule.width) if rule else 0, frame, 0)
        self.setFixedHeight(round(look.px("statusH")))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        fill_background(painter, rect, look.background("statusBg"))
        rule = css.rule(look.token("statusRule"))
        if rule is not None:
            painter.fillRect(QRectF(0, 0, rect.width(), rule.width),
                             QColor(rule.color.r, rule.color.g, rule.color.b,
                                    round(rule.color.a * 255)))


# ---- dialogs -------------------------------------------------------------------------------------

class WheelGuard(QObject):
    """An event filter that lets the mouse wheel turn a box only while the box has the
    keyboard focus, as the Tk window's boxes do: a box takes the focus when clicked into
    (Qt.StrongFocus), but not from the wheel. Elsewhere the wheel goes on to what is behind
    the box, which may scroll."""

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()  # not taken: for what is behind the box
            return True
        return False



#: The keys that are only held with another: pressed alone, the keyboard isn't in use.
MODIFIERS = (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta,
             Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock)


class KeyboardUse(QObject):
    """Whether the keyboard is in use in ``window``, a dialog, so that what has its focus
    shows the keyboard's ring, as a browser shows :focus-visible: from a key pressed in it,
    but a modifier alone, until the pointer is pressed in it; and not as it opens (start).
    It watches the window and all it holds as they are when it starts: a dialog gives its
    focus a Tab's reason as it shows, so a reason can't tell. (D8: the mockup draws no ring.)"""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.on = False

    def start(self):
        """Watch the window, and take the keyboard as not in use."""
        for widget in (self.window, *self.window.findChildren(QWidget)):
            widget.removeEventFilter(self)  # once each, whenever it starts
            widget.installEventFilter(self)
        self._set(False)

    def shows(self, widget):
        """Whether ``widget`` shows the ring: it has the focus while the keyboard is in use."""
        return self.on and widget.hasFocus()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() not in MODIFIERS:
            self._set(True)
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            self._set(False)
        return False

    def _set(self, on):
        if on != self.on:
            self.on = on
            if self.window.focusWidget() is not None:
                self.window.focusWidget().update()


def shows_ring(widget):
    """Whether ``widget``, in a window whose ``keyboard`` is a KeyboardUse, shows the
    keyboard's ring: it has the focus while the keyboard is in use there."""
    use = getattr(widget.window(), "keyboard", None)
    return isinstance(use, KeyboardUse) and use.shows(widget)


#: How each kind of DialogButton is drawn, by its role: its padding at each side, the weight
#: of its words, and its least width, as the Settings mockup's OK, Cancel and Reset to
#: defaults.
ROLES = {"primary": (20, 600, 88), "secondary": (16, 500, 88), "link": (8, 500, 0)}


class DialogButton(Themed, QPushButton):
    """A button at a dialog's foot, as the Settings mockup draws them, by its ``role``:
    "primary", in the accent, as OK; "secondary", on a field with a border, as Cancel; or
    "link", its words in the accent and nothing round them, as Reset to defaults. It is drawn
    by its role, whichever button is the default (Qt makes a button with the focus the
    default). Under the pointer, and pressed, as the mockup shows neither (D8): OK darker in
    a light look and lighter in a dark one, as Run, and darker still pressed; Cancel on the
    border's colour, as the alternate panel colour is the foot's own in a light look and the
    field's own in a dark one; and Reset on the soft accent. While the keyboard is in use,
    with the focus, it shows its ring, 2 px just inside its edge: in the colour on the
    accent for OK, else in the accent.

    ``exact_top`` is how far its top is laid out from where it stands, as a fraction of a px,
    so that its words sit on Chrome's baseline."""

    def __init__(self, text, role, parent=None):
        super().__init__(text, parent)
        if role not in ROLES:
            raise ValueError(f"a button is primary, secondary or link, not {role!r}")
        self.role = role
        self.exact_top = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def text_font(self):
        return self.look.font("fs", ROLES[self.role][1])

    def sizeHint(self):  # noqa: N802 (Qt's name)
        padding, _, least = ROLES[self.role]
        width = max(least, text_width(self.text_font(), self.text()) + 2 * padding)
        return QSize(half_up(width), round(self.look.px("ctrlH")))

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def event(self, event):
        kind = event.type()
        if kind in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave):
            self.update()
        handled = super().event(event)
        if kind in (QEvent.Type.Polish, QEvent.Type.StyleChange):
            # The app's style sheet gives a push button a least width, padding and all, as
            # it polishes one: this one is as wide as its role makes it (sizeHint).
            self.setMinimumSize(0, 0)
        return handled

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        radius = look.px("rBtn")
        if not self.isEnabled():  # faded, as a browser fades what is off
            painter.setOpacity(0.45)
        lit = self.isDown() or (self.underMouse() and self.isEnabled())
        if self.role == "primary":
            fill = look.color("accent")
            if self.isDown():
                fill = fill.darker(112)
            elif lit:
                fill = fill.lighter(108) if look.dark else fill.darker(106)
            box = snapped(painter, rect)
            painter.fillPath(rounded(box, (radius,) * 4), fill)
            ink = look.color("onAccent")
        elif self.role == "secondary":
            shade = "border" if lit else "field"
            paint_bordered(painter, rect, radius, look.color(shade), look.color("border"))
            ink = look.color("text")
        else:
            if lit:
                painter.fillPath(rounded(snapped(painter, rect), (radius,) * 4),
                                 look.color("accentSoft"))
            ink = look.color("accentText")
        self._paint_text(painter, rect, ink)
        if shows_ring(self):
            if self.role == "primary":
                inner = max(radius - 2, 0)
                paint_ring(painter, rect.adjusted(2, 2, -2, -2), (inner,) * 4, ink)
            else:
                paint_ring(painter, rect, (radius,) * 4, look.color("accent"))

    def _paint_text(self, painter, rect, ink):
        """Its words on the baseline Chrome gives them: their line centred in the button."""
        look = self.look
        font = self.text_font()
        line = look.line("fs")
        top = self.exact_top + layout_units((rect.height() - line) / 2)
        baseline = look.baseline(top, line, "fs")
        if self.role == "link":
            x = ROLES["link"][0]
        else:
            x = (rect.width() - text_width(font, self.text())) / 2
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(QPointF(x, baseline), self.text())


class DialogFooter(Themed, QWidget):
    """A dialog's foot, as the Settings mockup's: 56 px on the look's footer colour, ruled
    off above, a link-like button at the left if any, and its buttons at the right, 8 px
    apart, 16 px in from each side. They are as high as the look's controls, and centred in
    the 55 px under the rule, as CSS centres them, their tops taken to the whole px as
    Chrome paints them (a DialogButton's words where CSS puts them still)."""

    HEIGHT = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(16, 0, 16, 0)
        self._row.setSpacing(8)
        self._row.addStretch(1)

    def add_left(self, widget):
        self._row.insertWidget(0, widget)
        self.restyle()
        return widget

    def add_right(self, widget):
        self._row.addWidget(widget)
        self.restyle()
        return widget

    def button_top(self):
        """Where its buttons' tops are laid out, below its own: (exact, as painted)."""
        exact = 1 + (self.HEIGHT - 1 - self.look.px("ctrlH")) / 2
        return exact, half_up(exact)

    def restyle(self):
        exact, top = self.button_top()
        high = round(self.look.px("ctrlH"))
        self._row.setContentsMargins(16, top, 16, self.HEIGHT - top - high)
        self.setFixedHeight(self.HEIGHT)
        for button in self.findChildren(DialogButton):
            button.exact_top = exact - top

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        fill_background(painter, snapped(painter, rect), look.background("footBg"))
        rule(painter, QRectF(0, 0, rect.width(), 1), look.color("border"))


# ---- the root ----------------------------------------------------------------------------------

class Root(Themed, QWidget):
    """The window's central widget: the command bar, the ribbon, the main row of cards and
    the status bar, on the window's background. It draws the shadows of what it is told
    casts one (cast_shadow), as each moves or resizes, under them."""

    def __init__(self, command_bar, ribbon, main, status, parent=None):
        super().__init__(parent)
        self.command_bar, self.ribbon, self.main, self.status_bar = (
            command_bar, ribbon, main, status)
        self._casters = []  # (widget, corners token or callable, shadows token)
        self._ribbon_row = QHBoxLayout()
        self._ribbon_row.addWidget(ribbon)
        self._main_row = QHBoxLayout()
        self._main_row.addWidget(main)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(command_bar)
        column.addLayout(self._ribbon_row)
        column.addLayout(self._main_row, 1)
        column.addWidget(status)
        self.cast_shadow(ribbon, lambda: self.look.radii("ribR"), "cardShadow")
        self.cast_shadow(command_bar.run_button, lambda: (self.look.px("r"),) * 4,
                         "runShadow")
        # Tab goes along the command bar's tabs, to Run and Stop, then along the ribbon's
        # commands, the page's that shows, and to its collapse button, then on to the
        # panels: in one window now, so the order holds.
        history = [] if command_bar.undo_button is None else [command_bar.undo_button,
                                                               command_bar.redo_button]
        for first, second in itertools.pairwise([*command_bar.tabs, *history,
                                                 command_bar.run_button,
                                                 command_bar.stop_button,
                                                 *ribbon.findChildren(RibbonButton),
                                                 ribbon.collapse]):
            QWidget.setTabOrder(first, second)
        self._shown = False  # whether it has shown yet

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        if not self._shown:
            self._shown = True
            # The window starts with the keyboard here, on none of its buttons, so the
            # first Tab goes to the first tab, Home, as in a browser.
            if self.window().focusWidget() is None:
                self.setFocus(Qt.FocusReason.OtherFocusReason)

    def cast_shadow(self, widget, corners, shadows):
        """Draw ``widget``'s shadow, the look's ``shadows`` token, under it, its ``corners``
        (a function giving them) as its own."""
        self._casters.append((widget, corners, shadows))
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
                            QEvent.Type.Hide, QEvent.Type.EnabledChange):
            self.update()  # EnabledChange: Run's shadow fades with it (shadow_opacity)
        return False

    def restyle(self):
        look = self.look
        margin = round(look.px("ribMx"))
        self._ribbon_row.setContentsMargins(margin, 0, margin, 0)
        pad = round(look.px("pad"))
        self._main_row.setContentsMargins(pad, pad, pad, pad)

    def main_rect(self):
        """Where the main row is, padding and all: what the look's mainBg fills."""
        margins = self._main_row.contentsMargins()
        return QRectF(self.main.geometry()).adjusted(-margins.left(), -margins.top(),
                                                     margins.right(), margins.bottom())

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Laid out across the whole window, as the mockups' glows are across their page:
        # from the top of the title bar, which Windows draws above this, titleH high.
        rect = QRectF(self.rect())
        page = rect.adjusted(0, -look.px("titleH"), 0, 0)
        fill_background(painter, rect, look.background("rootBg"), page)
        main = look.background("mainBg")
        if not main.clear:
            fill_background(painter, self.main_rect(), main)
        for widget, corners, token in self._casters:
            shadows = look.shadows(token)
            if not shadows or not widget.isVisible():
                continue
            at = QRectF(widget.mapTo(self, QPoint(0, 0)), widget.size().toSizeF())
            opacity = widget.shadow_opacity() if hasattr(widget, "shadow_opacity") else 1.0
            if opacity >= 1:
                paint_shadows(painter, at, corners(), shadows)
                continue
            # A faded box would show its shadow through it, which CSS keeps outside a box:
            # faded with it, and only round it.
            painter.save()
            painter.setOpacity(opacity)
            outside = QPainterPath()
            outside.addRect(QRectF(self.rect()))
            painter.setClipPath(outside.subtracted(rounded(at, corners())))
            paint_shadows(painter, at, corners(), shadows)
            painter.restore()


class Segmented(Themed, QWidget):
    """A segmented control, as the boards draw one: a field with a button to each choice, the
    chosen one on the soft accent, as the Section dialog's EN | AISC. Left and Right move it,
    and a click chooses (``chosen`` says which)."""

    chosen = Signal(str)

    def __init__(self, choices, parent=None):
        super().__init__(parent)
        self.choices = tuple(choices)
        self.value = self.choices[0]
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Catalogue")

    def set_value(self, value):
        self.value = value
        self.setAccessibleDescription(value)
        self.update()

    def choose(self, value):
        if value != self.value:
            self.set_value(value)
            self.chosen.emit(value)

    def segment(self, index):
        """The button of the ``index``th choice, in its own px."""
        width = (self.width() - 6 - 2 * (len(self.choices) - 1)) / len(self.choices)
        return QRectF(3 + index * (width + 2), 3, width, self.height() - 6)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        for index, choice in enumerate(self.choices):
            if self.segment(index).contains(event.position()):
                self.choose(choice)

    def keyPressEvent(self, event):  # noqa: N802
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        index = self.choices.index(self.value) + step
        self.choose(self.choices[max(0, min(index, len(self.choices) - 1))])

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = look.px("rBtn")
        paint_bordered(painter, QRectF(self.rect()), radius, look.color("field"),
                       look.color("border"))
        line = look.line("fs")
        for index, choice in enumerate(self.choices):
            box = self.segment(index)
            on = choice == self.value
            if on:
                painter.fillPath(rounded(snapped(painter, box), (radius,) * 4),
                                 look.color("accentSoft"))
            weight = 600 if on else 500
            width = sectiondraw.text_width(look, choice, "fs", weight)
            sectiondraw.draw_text(
                painter, look, box.center().x() - width / 2,
                look.baseline(box.top() + layout_units((box.height() - line) / 2), line),
                choice, "fs", weight)
        if shows_ring(self):
            paint_ring(painter, QRectF(self.rect()), (radius,) * 4, look.color("accent"))

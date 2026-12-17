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
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QSizePolicy, QSplitter,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from ..themes import css
from . import icons
from .look import current, fill_background, paint_box, paint_shadows, rounded

#: The property of a QAction that names its icon (flexus.gui.qt.icons).
ICON = "iconName"


def icon_of(action):
    return action.property(ICON) if action is not None else None


def text_width(font, text):
    return QFontMetricsF(font).horizontalAdvance(text)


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

class _Button(Themed, QToolButton):
    """A button that paints itself, standing for an action (setDefaultAction) or not."""

    def __init__(self, parent=None, action=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # as a ribbon's: the keys are shortcuts
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if action is not None:
            self.setDefaultAction(action)

    def icon_name(self):
        """The icon it draws: its own, if it was given one, else its action's."""
        return self.property(ICON) or icon_of(self.defaultAction())

    def _hovered(self):
        return self.isEnabled() and self.underMouse()

    def event(self, event):
        if event.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave):
            self.update()
        return super().event(event)


class CommandTab(_Button):
    """A tab of the command bar, above the ribbon: Home, Studies, Results, View. Checked,
    it is the one whose ribbon shows, and joins the ribbon as the look joins them."""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setAutoExclusive(True)

    def _font(self, current=None):
        current = self.isChecked() if current is None else current
        return self.look.font("fs", 600 if current else 500)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        width = 2 + 24 + text_width(self._font(), self.text())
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

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            paint_tab_box(painter, self.box(), look)
            color = look.color("tabOnFg")
        else:
            color = look.color("text" if self._hovered() else "muted")
        painter.setFont(self._font())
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
    for shadow in look.shadows("tabOnShadow"):
        if shadow.inset and shadow.blur == 0 and shadow.x == 0:
            height = abs(shadow.y) + shadow.spread
            top = box.bottom() - height if shadow.y < 0 else box.top()
            painter.fillRect(QRectF(box.left(), top, box.width(), height),
                             QColor(*(int(v) for v in (shadow.color.r, shadow.color.g,
                                                       shadow.color.b)),
                                    round(shadow.color.a * 255)))


class RunButton(_Button):
    """The command bar's Run: the look's accent, with the Play icon, standing for the
    window's Run analysis. Its shadow is the root's to draw (Root.shadowed)."""

    def __init__(self, action, parent=None):
        super().__init__(parent, action)
        self.setText("Run")

    def actionEvent(self, event):  # noqa: N802
        super().actionEvent(event)
        self.setText("Run")  # not the action's own text, "Run analysis"

    def sizeHint(self):  # noqa: N802
        width = 10 + 16 + 6 + text_width(self.look.font("fs", 600), self.text()) + 14
        return QSize(round(width + 0.49), round(self.look.px("ctrlH")))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.45)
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
    and its icon, filled, 14 px."""

    def sizeHint(self):  # noqa: N802
        side = round(self.look.px("ctrlH"))
        return QSize(side, side)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        fill = look.color("panelAlt" if self._hovered() else "field")
        paint_box(painter, rect, look, fill=fill, border="border", widths=1,
                  corners=look.px("r"))
        color = look.color("muted" if self.isEnabled() else "faint")
        if self.isEnabled() and self._hovered():
            color = look.color("text")
        box = QRectF(0, 0, 14, 14)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon_name(), color)


class GhostButton(_Button):
    """A small square button that shows only its icon until the pointer is over it: the
    ribbon's collapse, a panel header's, the bottom panel's. ``size`` and ``icon_size`` in
    px; ``radius`` the look's token for its corners."""

    def __init__(self, icon, tip, size=24, icon_size=16, radius="rBtn", parent=None,
                 action=None):
        super().__init__(parent, action)
        self.setProperty(ICON, icon)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self._side, self._icon_size, self._radius = size, icon_size, radius
        self.setFixedSize(size, size)

    def sizeHint(self):  # noqa: N802
        return QSize(self._side, self._side)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        if self._hovered() or self.isChecked():
            paint_box(painter, rect, look, fill=look.color("accentSoft" if self.isChecked()
                                                           else "panelAlt"),
                      corners=look.px(self._radius))
        color = look.color("muted" if self.isEnabled() else "faint")
        if self._hovered():
            color = look.color("text")
        box = QRectF(0, 0, self._icon_size, self._icon_size)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon_name(), color)


class RibbonButton(_Button):
    """A command on the ribbon: its icon, 20 px, over its name, 12 px. Checked, as a
    display that is on, it sits on the soft accent, its icon in the accent. A button with a
    menu (setMenu) opens it, and says so with a small chevron after its name."""

    def __init__(self, action, parent=None, menu=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # The menu first: setMenu after setDefaultAction drops the action again.
        if menu is not None:
            self.setMenu(menu)
        self.setDefaultAction(action)

    def _label(self):
        action = self.defaultAction()
        text = action.iconText() if action is not None else self.text()
        return text.replace("&&", "\0").replace("&", "").replace("\0", "&")

    def _font(self):
        return self.look.font(12, 600 if self.isChecked() else 500)

    def sizeHint(self):  # noqa: N802
        # As wide as its name in the heavier of its two weights, so checking it moves nothing.
        weight = 600 if self.isCheckable() else 500
        width = text_width(self.look.font(12, weight), self._label())
        if self.menu() is not None:
            width += 2 + 10
        return QSize(max(52, round(width + 16 + 0.49)), round(self.look.px("ribBtnH")))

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
        icon_color = look.color("accent" if on else "muted") if enabled else look.color("faint")
        text_color = look.color("text" if enabled else "faint")
        # The icon and the name, 2 px apart, centred together: 20 + 2 + 14 px of line.
        top = rect.center().y() - (20 + 2 + 14) / 2
        icons.paint(painter, QRectF(rect.center().x() - 10, top, 20, 20), self.icon_name(),
                    icon_color)
        font = self._font()
        painter.setFont(font)
        painter.setPen(text_color)
        label = self._label()
        line = QRectF(rect.left(), top + 22, rect.width(), 14)
        if self.menu() is None:
            painter.drawText(line, Qt.AlignmentFlag.AlignCenter, label)
            return
        width = text_width(font, label)
        left = rect.center().x() - (width + 2 + 10) / 2
        painter.drawText(QRectF(left, line.top(), width + 1, 14),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
        icons.paint(painter, QRectF(left + width + 2, line.top() + 2, 10, 10), "chevD",
                    look.color("muted" if enabled else "faint"))


# ---- the command bar and the ribbon ---------------------------------------------------------

class CommandBar(Themed, QWidget):
    """The bar of tabs above the ribbon, with Run and Stop at its right end. ``tabChanged``
    says which tab was chosen, by its index."""

    tabChanged = Signal(int)

    def __init__(self, run_action, stop_action, parent=None):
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
        self._right.addWidget(self.run_button)
        self._right.addWidget(self.stop_button)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(16)
        self._row.addLayout(self._tab_row)
        self._row.addStretch(1)
        self._row.addLayout(self._right)
        self._row.setAlignment(self._tab_row, Qt.AlignmentFlag.AlignBottom)
        self._row.setAlignment(self._right, Qt.AlignmentFlag.AlignBottom)

    def add_tab(self, text):
        tab = CommandTab(text, self)
        self._group.addButton(tab, len(self.tabs))
        self.tabs.append(tab)
        self._tab_row.addWidget(tab, 0, Qt.AlignmentFlag.AlignBottom)
        if len(self.tabs) == 1:
            tab.setChecked(True)
        tab.set_look(self.look)
        return tab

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
        self._right.setContentsMargins(0, 0, 0, round(look.px("cmdRightMb")))
        self.setMinimumHeight(round(look.px("cmdH")))


class RibbonGroup(Themed, QWidget):
    """A group of commands on the ribbon, its name under them: "Result", "Export"."""

    def __init__(self, title, actions=(), parent=None):
        super().__init__(parent)
        self.title = title
        self.buttons = []
        self._row = QHBoxLayout()
        self._row.setSpacing(2)
        self._row.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column = QVBoxLayout(self)
        column.setSpacing(2)
        column.setContentsMargins(6, 0, 6, 0)
        column.addStretch(1)
        column.addLayout(self._row)
        column.addWidget(self.label, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch(1)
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
    """The rule between two groups: 1 px, 10 px short of the ribbon's edges, 4 px of room
    each side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(9)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(QRectF(4, 10, 1, max(self.height() - 20, 0)), self.look.color("border"))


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
        # As the mockups place it: at the right, 6 px from the top and 2 from the edge.
        side = QVBoxLayout()
        side.setContentsMargins(0, 6, 0, 0)
        side.addWidget(self.collapse)
        side.addStretch(1)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(0)
        self._row.setContentsMargins(6, 0, 2, 0)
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
        self.setFixedHeight(round(self.look.px("ribbonH")))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill="cardBg", border="border",
                  widths=css.widths(look.token("ribBw")), corners="ribR")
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
    for its background, as the 3D view's card takes the view's. Its shadow is the root's
    to draw."""

    def __init__(self, name, fill="cardBg", strip=False, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.fill = fill
        #: Whether the card's top is a strip of tabs, as the bottom panel's: the look's
        #: alternate panel colour, ptabH high, ruled off below.
        self.strip = strip
        self.body = QVBoxLayout(self)
        self.body.setSpacing(0)

    def restyle(self):
        width = round(self.look.px("cardBw"))
        self.body.setContentsMargins(width, width, width, width)

    def corners(self):
        return (self.look.px("cardR"),) * 4

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        corners = paint_box(painter, rect, look, fill=self.fill, border="border",
                            widths=look.px("cardBw"), corners=look.px("cardR"))
        if self.strip:
            edge = look.px("cardBw")
            inner = rect.adjusted(edge, edge, -edge, -edge)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setClipPath(rounded(inner, tuple(max(c - edge, 0) for c in corners)))
            height = look.px("ptabH")
            painter.fillRect(QRectF(inner.left(), inner.top(), inner.width(), height - 1),
                             look.color("panelAlt"))
            painter.fillRect(QRectF(inner.left(), inner.top() + height - 1, inner.width(), 1),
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

class StatusItem(Themed, QWidget):
    """An item of the status bar: an icon, 14 px, and a few words, 6 px apart."""

    def __init__(self, icon, text="", tone="muted", parent=None):
        super().__init__(parent)
        self.icon, self.tone = icon, tone
        self.label = QLabel(text)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 0, 0, 0)  # the icon is painted in the first 14 + 6 px
        row.setSpacing(0)
        row.addWidget(self.label)

    def text(self):
        return self.label.text()

    def setText(self, text):  # noqa: N802 (as QLabel's)
        self.label.setText(text)

    def restyle(self):
        look = self.look
        self.label.setFont(look.font("fsSm", 400))
        pal = self.label.palette()
        pal.setColor(self.label.foregroundRole(), look.color("muted"))
        self.label.setPalette(pal)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        icons.paint(painter, QRectF(0, middle - 7, 14, 14), self.icon,
                    self.look.color(self.tone))


class StatusBar(Themed, QWidget):
    """The status bar: items from the left, 16 px apart, on the look's status colour, with
    its rule above, for Drafting."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(16)
        self._row.addStretch(1)

    def add(self, widget, right=False):
        if right:
            self._row.addWidget(widget)
        else:
            self._row.insertWidget(self._row.count() - 1, widget)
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

class DialogFooter(Themed, QWidget):
    """A dialog's foot, as the Settings mockup's: 56 px on the look's footer colour, ruled
    off above, a link-like button at the left if any, and its buttons at the right, 8 px
    apart."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(16, 0, 16, 0)
        self._row.setSpacing(8)
        self._row.addStretch(1)

    def add_left(self, widget):
        self._row.insertWidget(0, widget)
        return widget

    def add_right(self, widget):
        self._row.addWidget(widget)
        return widget

    def restyle(self):
        self.setFixedHeight(56)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        rect = QRectF(self.rect())
        fill_background(painter, rect, look.background("footBg"))
        painter.fillRect(QRectF(0, 0, rect.width(), 1), look.color("border"))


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

    def cast_shadow(self, widget, corners, shadows):
        """Draw ``widget``'s shadow, the look's ``shadows`` token, under it, its ``corners``
        (a function giving them) as its own."""
        self._casters.append((widget, corners, shadows))
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
                            QEvent.Type.Hide):
            self.update()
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
        # Laid out across a 1440 by 900 window, as the mockups' glows are, from the top.
        rect = QRectF(self.rect())
        fill_background(painter, rect, look.background("rootBg"), rect)
        main = look.background("mainBg")
        if not main.clear:
            fill_background(painter, self.main_rect(), main)
        ratio = self.devicePixelRatioF()
        for widget, corners, token in self._casters:
            shadows = look.shadows(token)
            if not shadows or not widget.isVisible():
                continue
            at = QRectF(widget.mapTo(self, QPoint(0, 0)), widget.size().toSizeF())
            paint_shadows(painter, at, corners(), shadows, ratio)

"""The bottom panel's strip of tabs, with its buttons and Maximise, drawn to the mockups. The
Browser is flexus.gui.qt.browser and Properties flexus.gui.qt.properties.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QSplitter, QTabBar, QTabWidget, QWidget

from . import icons
from .chrome import ICON, GhostButton, Themed, draw_text, laid_out_width, text_width
from .look import paint_box, snapped, unhinted

#: The bottom panel's buttons, in px: as wide as high.
CORNER_BUTTON = 26
#: The most a badge writes out: more is "99+".
BADGE_MOST = 99


def badge_text(count):
    """The words in a badge: its count, or "99+" above 99."""
    return str(count) if count <= BADGE_MOST else f"{BADGE_MOST}+"


# ---- the bottom panel's tabs ----------------------------------------------------------------

class PanelTabBar(Themed, QTabBar):
    """The bottom panel's tabs, as the mockups draw them: names 10 px apart, muted, the
    current one in the text colour and heavier, ruled underneath in the accent. A tab can
    carry a count in a chip after its name (set_badge: Problems, in the warning colour) and a
    close button (set_closable: the results tables), which asks to close it with the bar's
    tabCloseRequested, as a middle click does."""

    #: The room each side of a name, and between it and what follows it, in px: the mockups'.
    PAD, GAP = 10, 6
    #: A close button's size, in px, and the room right of it.
    CLOSE, CLOSE_PAD = 16, 4
    #: A badge's height and least width, and the room each side of its number: the mockups'.
    BADGE, BADGE_MIN, BADGE_PAD = 18, 18, 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self._badges = {}   # tab index -> count, for those that have one
        self._closable = set()
        self._pressed_close = None
        self.currentChanged.connect(lambda _index: self.restyle())

    def set_badge(self, index, count):
        """Show ``count`` in a chip after tab ``index``'s name, or with 0, none."""
        if count:
            self._badges[index] = count
        else:
            self._badges.pop(index, None)
        self.restyle()

    def badge(self, index):
        return self._badges.get(index, 0)

    def set_closable(self, index, closable=True):
        (self._closable.add if closable else self._closable.discard)(index)
        self.restyle()

    def closable(self, index):
        return index in self._closable

    def tabRemoved(self, index):  # noqa: N802 (Qt's name)
        # The tabs after it move up one.
        self._badges = {i - (i > index): n for i, n in self._badges.items() if i != index}
        self._closable = {i - (i > index) for i in self._closable if i != index}
        super().tabRemoved(index)

    def tabInserted(self, index):  # noqa: N802 (Qt's name)
        self._badges = {i + (i >= index): n for i, n in self._badges.items()}
        self._closable = {i + (i >= index) for i in self._closable}
        super().tabInserted(index)

    def _width(self, index, text=None):
        """How wide Chrome sets tab ``index``'s name: Qt draws a font of 12.5 px, as Drafting's,
        at 13, so its advance is scaled back to what the look asks for."""
        words = self.tabText(index) if text is None else text
        return laid_out_width(self._font(index), words, self.look.px("fs"))

    def _baseline(self, index, rect):
        """Where the name of tab ``index`` stands, the line centred in the tab, which Chrome
        puts a little above the middle: half a px, to the ink."""
        look = self.look
        above, below = look.reach("fs")
        return rect.top() + (rect.height() - above - below) / 2 + above - 0.5

    def _font(self, index):
        # Unhinted, as Chrome sets text: its advances are not rounded to whole px.
        return unhinted(self.look.font("fs", 600 if index == self.currentIndex() else 500))

    def _badge_width(self, index):
        look = self.look
        text = text_width(look.font(11, 600, "mono"), badge_text(self._badges[index]))
        return max(self.BADGE_MIN, text + 2 * self.BADGE_PAD)

    def close_rect(self, index):
        """Where tab ``index``'s close button is, in the bar's px, or None if it has none."""
        if index not in self._closable:
            return None
        rect = self.tabRect(index)
        return QRectF(rect.right() + 1 - self.CLOSE_PAD - self.CLOSE,
                      rect.center().y() - self.CLOSE / 2 + 0.5, self.CLOSE, self.CLOSE)

    def _exact(self, index):
        """How wide tab ``index`` is as Chrome lays it out, to a fraction of a px: padding, name,
        badge and close button."""
        width = self._width(index) + 2 * self.PAD
        if index in self._badges:
            width += self.GAP + self._badge_width(index)
        if index in self._closable:
            width += self.GAP + self.CLOSE + self.CLOSE_PAD - self.PAD
        return width

    def tabSizeHint(self, index):  # noqa: N802
        # Whole px, but each edge as near as it goes to where the tabs' exact widths put it,
        # so the rounding of one tab isn't carried to the next.
        before = sum(self._exact(i) for i in range(index))
        return QSize(round(before + self._exact(index)) - round(before),
                     round(self.look.px("ptabH")) - 1)

    def minimumTabSizeHint(self, index):  # noqa: N802
        return self.tabSizeHint(index)

    def restyle(self):
        # QTabBar keeps its tabs' sizes until its font changes, so tell it of a new look's,
        # or a change from Daylight's 31 px strip to Midnight's 33, or back, leaves the tabs
        # at the old height.
        QApplication.sendEvent(self, QEvent(QEvent.Type.FontChange))
        self.updateGeometry()
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        index = self.tabAt(event.position().toPoint())
        self._pressed_close = None
        if index >= 0 and event.button() == Qt.MouseButton.MiddleButton and (
                index in self._closable):
            self._pressed_close = index
            return
        box = self.close_rect(index) if index >= 0 else None
        if box is not None and box.contains(event.position()):
            self._pressed_close = index
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        index, self._pressed_close = self._pressed_close, None
        if index is not None:
            box = self.close_rect(index)
            at = event.position()
            middle = event.button() == Qt.MouseButton.MiddleButton
            if self.tabAt(at.toPoint()) == index and (middle or (
                    box is not None and box.contains(at))):
                self.tabCloseRequested.emit(index)
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index in range(self.count()):
            rect = QRectF(self.tabRect(index))
            current = index == self.currentIndex()
            painter.setFont(self._font(index))
            painter.setPen(look.color("text" if current else "muted"))
            name = self.tabText(index)
            # Where Chrome puts the tab, not where its whole-px rectangle does.
            first = self.tabRect(0).left() if self.count() else 0
            left = first + sum(self._exact(i) for i in range(index)) + self.PAD
            # Chrome centres the line a little above the middle: half a px, to the ink.
            text = QRectF(left, rect.top() - 0.5, self._width(index), rect.height())
            draw_text(painter, QPointF(text.left(), self._baseline(index, rect)), name,
                      painter.font(), look.px("fs"))
            if index in self._badges:
                width = self._badge_width(index)
                # Chrome puts a box's edges on whole device px, halves up.
                chip = QRectF(math.floor(text.right() + self.GAP + 0.5),
                              math.floor(rect.center().y() - self.BADGE / 2 + 0.5 + 0.5),
                              round(width), self.BADGE)
                paint_box(painter, snapped(painter, chip), look, fill=look.color("warning"),
                          corners=look.px("rChip"))
                painter.setFont(unhinted(look.font(11, 600, "mono")))
                painter.setPen(look.color("onWarning"))
                # On the baseline Chrome gives it: its line, 14 px high, 1.08 px under the
                # chip's top, and the font's ascent from there.
                above = look.reach(11, "mono")[0]
                number = badge_text(self._badges[index])
                painter.drawText(QPointF(chip.center().x() - text_width(painter.font(), number) / 2,
                                         chip.top() + 1.08 + above), number)
            box = self.close_rect(index)
            if box is not None:
                hot = box.contains(QPointF(self.mapFromGlobal(QCursor.pos())))
                if hot:
                    paint_box(painter, box, look, fill=look.color("panelAlt"),
                              corners=look.px("rBtn"))
                icons.paint(painter, box.adjusted(2, 2, -2, -2), "close",
                            look.color("text" if hot else "muted"))
            if current:
                # On the device's pixels, so it is whole ones at 125 % too.
                painter.fillRect(snapped(painter, QRectF(rect.left(), rect.bottom() - 2,
                                                         rect.width(), 2)), look.color("accent"))


class PanelTabs(Themed, QTabWidget):
    """The bottom panel: its strip of tabs, on the look's alternate panel colour and ruled
    off below, over the page of the tab chosen. As in the mockups, the tabs start 4 px in,
    and at the right, 6 px in and centred on the strip, are its buttons (add_corner_button),
    then Maximise, which makes the panel fill the room it shares with the 3D view and gives
    it back (set_maximised). The card it sits on paints the strip (chrome.Card)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabBar(PanelTabBar(self))
        self.setDocumentMode(True)
        # The strip's padding, 4 px at its left, as the mockups'; Qt's QTabWidget takes it
        # only from a style sheet.
        self.setStyleSheet("QTabWidget::tab-bar { left: 4px; }")
        self.corner = QWidget(self)
        self.corner_row = QHBoxLayout(self.corner)
        self.corner_row.setSpacing(2)
        self.maximise_button = GhostButton("chevU", "Maximise panel", CORNER_BUTTON, 16)
        self.maximise_button.clicked.connect(lambda: self.set_maximised(not self.maximised))
        self.corner_row.addWidget(self.maximise_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setCornerWidget(self.corner, Qt.Corner.TopRightCorner)
        self._centre_corner()
        self._hidden = []  # what Maximise hid, to show again
        self.maximised = False

    def add_corner_button(self, button):
        """Put ``button`` at the strip's right, before Maximise."""
        self.corner_row.insertWidget(self.corner_row.count() - 1, button, 0,
                                     Qt.AlignmentFlag.AlignVCenter)
        return button

    def set_maximised(self, on):
        """With True, make the panel fill the room it shares with the 3D view: hide what
        else the splitter it sits in holds. With False, show that again, at the sizes it
        had, which the splitter keeps."""
        if on == self.maximised:
            return
        if on:
            holder, splitter = self._place()
            if splitter is None:
                return
            others = (splitter.widget(index) for index in range(splitter.count()))
            self._hidden = [widget for widget in others
                            if widget is not holder and not widget.isHidden()]
            for widget in self._hidden:
                widget.hide()
        else:
            for widget in self._hidden:
                widget.show()
            self._hidden = []
        self.maximised = on
        self._name_maximise()

    def _name_maximise(self):
        """Maximise as it now acts: a chevron up, or once maximised, down, to restore."""
        tip = "Restore panel" if self.maximised else "Maximise panel"
        button = self.maximise_button
        button.setProperty(ICON, "chevD" if self.maximised else "chevU")
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.update()

    def _place(self):
        """The splitter the panel sits in, and its widget that holds the panel, if any:
        (holder, splitter), or (None, None)."""
        holder = self
        while holder.parentWidget() is not None:
            parent = holder.parentWidget()
            if isinstance(parent, QSplitter):
                return holder, parent
            holder = parent
        return None, None

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        # Hidden with what holds it (View ▸ Panels), not with the window: what it hid would
        # leave the room empty, so show that again.
        holder, _splitter = self._place()
        if self.maximised and holder is not None and holder.isHidden():
            self.set_maximised(False)

    def restyle(self):
        self._centre_corner()
        self.tabBar().updateGeometry()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        """Nothing: the card paints the strip (chrome.Card). In document mode QTabWidget
        would draw a tab bar's base, a line in the card's colour, under the corner buttons."""

    def _centre_corner(self):
        """Put the buttons 6 px in from the strip's right and centred on it: QTabWidget sets
        its corner on the strip's foot, so room under them lifts them."""
        strip = round(self.look.px("ptabH")) - 1
        self.corner_row.setContentsMargins(0, 0, 6, max(0, (strip - CORNER_BUTTON) // 2))

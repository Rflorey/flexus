"""What the window's side panels show, drawn to the mockups, until their own pull requests
build them out: the Browser's rows of the model's parts, each with how many it has (the
tree under them comes with U3), the Properties panel, with what is picked in the 3D view,
what the results say of it and the study's settings (forms come with U4 and U8), and the
bottom panel's strip of tabs, with its buttons and Maximise.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QSplitter, QTabBar,
                               QTabWidget, QVBoxLayout, QWidget)

from ...core import units
from . import icons
from .chrome import ICON, GhostButton, Themed, text_width
from .look import paint_box
from .study import FIRST_COLUMN, SettingsRows

#: The Browser's rows: the model's parts, as the mockups list them, with their icons.
PARTS = (("Geometry", "geometry"), ("Materials", "material"), ("Sections", "section"),
         ("Supports", "support"), ("Connections", "connection"), ("Loads", "load"))
#: How many ends each kind of end release frees.
RELEASED_ENDS = {"none": 0, "start": 1, "end": 1, "both": 2}
#: The share of its width that the mockups' Results table gives the values' column, after
#: the first (study.FIRST_COLUMN).
VALUE_COLUMN = 0.25
#: The bottom panel's buttons, in px: as wide as high.
CORNER_BUTTON = 26


def counted(n, one, many=None):
    """"1 member", "3 members"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def part_counts(project):
    """What each of the Browser's rows says of ``project``: by PARTS's titles."""
    materials = project.materials
    loads = len(project.node_loads) + len(project.member_loads)
    releases = sum(RELEASED_ENDS[m.releases] for m in project.members.values())
    return {
        "Geometry": (f"{counted(len(project.members), 'member')} · "
                     f"{counted(len(project.nodes), 'node')}"),
        "Materials": next(iter(materials)) if len(materials) == 1 else str(len(materials)),
        "Sections": str(len(project.sections)),
        "Supports": str(len(project.supports)),
        "Connections": counted(releases, "release"),
        "Loads": counted(loads, "load"),
    }


class TreeRow(Themed, QWidget):
    """A row of the Browser: its icon, its name, and at the right what it holds, muted and
    smaller. Laid out as the mockups' top rows, which leave room on the left for the
    chevron the tree will add. What it holds gives way to the name: it is cut short with
    "…" rather than run over the name, which keeps at least half the room if it needs it."""

    def __init__(self, title, icon, parent=None):
        super().__init__(parent)
        self.title, self.icon = title, icon
        self.count = ""
        self.setAccessibleName(title)

    def set_count(self, text):
        self.count = text
        self.setAccessibleDescription(text)
        self.update()

    def sizeHint(self):  # noqa: N802
        return QSize(200, round(self.look.px("rowH")))

    def restyle(self):
        self.setFixedHeight(round(self.look.px("rowH")))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        middle = rect.center().y()
        # 2 px of padding, the chevron's 16 and 6 apart, then the icon, 16, and 6 again.
        icons.paint(painter, QRectF(24, middle - 8, 16, 16), self.icon, look.color("muted"))
        title_font, count_font = look.font("fs", 400), look.font("fsSm", 400)
        room = rect.width() - 46 - 6  # from the name's left to the right padding
        count = ""
        if self.count:
            kept = min(text_width(title_font, self.title), room / 2)
            count = QFontMetricsF(count_font).elidedText(
                self.count, Qt.TextElideMode.ElideRight, max(0.0, room - kept - 6))
        count_width = text_width(count_font, count) + 6 if count else 0
        painter.setFont(title_font)
        painter.setPen(look.color("text"))
        name = QRectF(46, rect.top(), max(0.0, room - count_width), rect.height())
        painter.drawText(name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(self.title,
                                                          Qt.TextElideMode.ElideRight,
                                                          int(name.width())))
        if count:
            painter.setFont(count_font)
            painter.setPen(look.color("muted"))
            # Ending 6 px from the right, on the row's middle as CSS centres a line: its
            # baseline half the font's ascent less its descent below the middle, from the
            # font's own metrics, as a browser takes them, not the whole pixels hinting
            # rounds them to (Qt's AlignVCenter put it a pixel lower than the mockups).
            exact = QFont(count_font)
            exact.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            design = QFontMetricsF(exact)
            baseline = round(middle + (design.ascent() - design.descent()) / 2)
            advance = QFontMetricsF(count_font).horizontalAdvance(count)
            painter.drawText(QPointF(rect.right() - 6 - advance, baseline), count)


class ModelPanel(Themed, QWidget):
    """The Browser's rows of the model's parts, with how many of each the project has."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = {title: TreeRow(title, icon, self) for title, icon in PARTS}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        for row in self.rows.values():
            column.addWidget(row)
        column.addStretch(1)

    def show_project(self, project):
        for title, text in part_counts(project).items():
            self.rows[title].set_count(text)

    def counts(self):
        """What each row says, by its title."""
        return {title: row.count for title, row in self.rows.items()}


def picked_titles(hit, project):
    """The title and subtitle of what ``hit`` picked, as the Properties panel heads it:
    ("Member 7", "Node 1 to 2 · 5.00 m · IPE 300") or ("Node 3", "At (0, 0, 3) m"); None if
    it is no longer in the project."""
    kind, key = hit
    if kind == "member" and key in project.members:
        member = project.members[key]
        return (f"Member {key}", f"Node {member.start} to {member.end} · "
                f"{units.fmt(project.member_length(key))} m · {member.section}")
    if kind == "node" and key in project.nodes:
        return (f"Node {key}", f"At ({', '.join(units.fmt(v) for v in project.nodes[key])}) m")
    return None


def result_rows(hit, results):
    """What ``results`` (flexus.app.reports.Results) say of what ``hit`` picked, as the
    Properties panel's Results table lists it: (name, value, unit) rows, the values as
    units.fmt writes them. A member has the range of its axial force and its peak stress, a
    node how far it moves, in all and along each axis, and any reaction, as the 3D view's
    readout (flexus.app.viz.readout) says them; there are none without a static analysis's
    results for it."""
    static = None if results is None else results.static
    if hit is None or static is None:
        return []
    kind, key = hit
    if kind == "member":
        return _member_rows(static, key)
    return _node_rows(static, key)


def _member_rows(static, key):
    diagram = static.diagrams.get(key)
    if diagram is None:
        return []
    # N is 0 where it is round-off next to the member's largest force, as in the readout.
    largest = max(float(np.abs(diagram[name]).max()) for name in ("N", "Vy", "Vz"))
    axial = np.asarray(diagram["N"], dtype=float)
    axial = units.to_display("force", np.where(np.abs(axial) < 1e-8 * largest, 0.0, axial))
    low, high = units.fmt(axial.min()), units.fmt(axial.max())
    rows = [("N", low, "kN")] if low == high else [("N max", high, "kN"), ("N min", low, "kN")]
    peaks = static.peak_stress.get(key)
    if peaks is not None:
        rows.append(("Peak stress", units.fmt_display("stress", float(np.max(peaks))), "MPa"))
    return rows


def _node_rows(static, key):
    rows = []
    if key in static.displacements:
        movement = units.to_display("disp", np.asarray(static.displacements[key][:3], float))
        rows.append(("Movement", units.fmt(np.linalg.norm(movement)), "mm"))
        if movement.any():  # a support's, held exactly, has none to list
            rows += _components(("ux", "uy", "uz"), movement, "mm")
    if key in static.reactions:
        reaction = np.asarray(static.reactions[key], dtype=float)
        rows += _components(("Fx", "Fy", "Fz"), units.to_display("force", reaction[:3]), "kN")
        moment = units.to_display("moment", reaction[3:])
        if moment.any():  # a support that holds no turn carries no moment
            rows += _components(("Mx", "My", "Mz"), moment, "kN·m")
    return rows


def _components(names, values, unit):
    """Rows of ``values`` with their names, round-off next to the largest shown as 0."""
    largest = float(np.abs(values).max())
    values = np.where(np.abs(values) < 1e-9 * largest, 0.0, values)
    return [(name, units.fmt(value), unit) for name, value in zip(names, values, strict=True)]


class PropertiesPanel(Themed, QWidget):
    """The Properties panel: what is picked in the 3D view, if anything, with what its
    results say, and the study's settings, which Edit changes (``editRequested``) and the
    chevron by their title folds away."""

    editRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.picked = None  # (kind, key) shown, or None
        self.tile = IconTile(self)
        self.title = QLabel(self)
        self.subtitle = QLabel(self)
        self.subtitle.setWordWrap(True)
        self.empty = QLabel("Click a node or member in the 3D view to see it here.", self)
        self.empty.setWordWrap(True)
        self.rule = Rule(self)
        self.results_title = QLabel(self)
        self.results_rows = ResultRows(self)
        self.results_rule = Rule(self)
        self.settings_toggle = SectionToggle("Study settings", self)
        self.settings_toggle.toggled.connect(lambda _shown: self._lay_out())
        self.edit = EditButton(self)
        self.edit.clicked.connect(self.editRequested)
        self.settings_rows = SettingsRows(self)

    def show_settings(self, settings):
        self.settings_rows.show_settings(settings)
        self._lay_out()

    def show_picked(self, hit, project, results=None):
        """Head the panel with what ``hit`` picked, ("node", id) or ("member", id), and list
        what ``results`` say of it; or with None, with nothing."""
        titles = None if hit is None else picked_titles(hit, project)
        self.picked = None if titles is None else hit
        if titles is not None:
            self.tile.icon = "member" if hit[0] == "member" else "pickNode"
            self.title.setText(titles[0])
            self.subtitle.setText(titles[1])
        self.results_rows.show_rows(result_rows(self.picked, results))
        self._lay_out()

    def restyle(self):
        look = self.look
        self.title.setFont(look.font(16, 600, "head"))
        for label in (self.subtitle, self.empty):
            label.setFont(look.font("fsSm", 400))
        self.results_title.setFont(look.label_font(600))
        self.results_title.setText(look.label_text("Results"))
        for label, key in ((self.title, "text"), (self.subtitle, "muted"),
                           (self.empty, "muted"), (self.results_title, "muted")):
            pal = label.palette()
            pal.setColor(label.foregroundRole(), look.color(key))
            label.setPalette(pal)
        self._lay_out()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._lay_out()

    def event(self, event):
        # A part's size changed (its updateGeometry), as when it takes a new look after the
        # panel has: the panel has no layout of its own to place it again.
        if event.type() == QEvent.Type.LayoutRequest:
            self._lay_out()
        return super().event(event)

    def _lay_out(self):
        """Place the parts as the mockups do (Main.dc.html's Properties): the head 6 px under
        the panel's title and 12 px over a rule; then, if the results say anything of the
        pick, their section, 16 px in from its rules; then Study settings, 8 px under its
        rule, its title and Edit in a row 30 px high, over its rows."""
        look = self.look
        pad = round(look.px("padX"))
        width = self.width()
        inner = max(0, width - 2 * pad)
        shown = self.picked is not None
        for widget in (self.tile, self.title, self.subtitle):
            widget.setVisible(shown)
        self.empty.setVisible(not shown)
        y = 6 + (self._lay_out_head(pad, width) if shown else self._lay_out_empty(pad, inner))
        y += 12
        self.rule.setGeometry(0, y, width, 1)
        y += 1
        listed = bool(self.results_rows.rows)
        for widget in (self.results_title, self.results_rows, self.results_rule):
            widget.setVisible(listed)
        if listed:
            self.results_title.setGeometry(pad, y + 16, inner, 14)
            height = self.results_rows.heightForWidth(inner)
            self.results_rows.setGeometry(pad, y + 16 + 14 + 6, inner, height)
            y += 16 + 14 + 6 + height + 16
            self.results_rule.setGeometry(0, y, width, 1)
            y += 1
        y += 8
        edit = self.edit.sizeHint()
        self.edit.setGeometry(width - pad - edit.width(), y + 3, edit.width(), edit.height())
        toggle = min(self.settings_toggle.sizeHint().width(), max(0, inner - edit.width()))
        self.settings_toggle.setGeometry(pad, y, toggle, 30)
        y += 30
        rows = self.settings_rows
        rows.setVisible(self.settings_toggle.isChecked())
        rows.setGeometry(pad, y, inner, rows.heightForWidth(inner))

    def _lay_out_head(self, pad, width):
        """Place the tile, title and subtitle 6 px down, as the mockups' head: the title in
        a line of 20 px over the subtitle's of 16, the tile centred on them, 10 px to their
        left. Their height."""
        text_left = pad + 32 + 10
        text_width = max(0, width - text_left - pad)
        subtitle = max(16, self.subtitle.heightForWidth(text_width))
        height = max(32, 20 + subtitle)
        top = 6 + (height - 20 - subtitle) // 2
        self.title.setGeometry(text_left, top, text_width, 20)
        self.subtitle.setGeometry(text_left, top + 20, text_width, subtitle)
        self.tile.setGeometry(pad, 6 + (height - 32) // 2, 32, 32)
        return height

    def _lay_out_empty(self, pad, inner):
        """Place the line that says how to pick something, 6 px down. Its height."""
        height = self.empty.heightForWidth(inner)
        self.empty.setGeometry(pad, 6, inner, height)
        return height


class IconTile(Themed, QWidget):
    """The tile that heads the Properties panel: 32 px, the soft accent, its icon in the
    accent."""

    icon = "member"

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill=look.color("accentSoft"), corners=look.px("r"))
        box = QRectF(0, 0, 18, 18)
        box.moveCenter(rect.center())
        icons.paint(painter, box, self.icon, look.color("accent"))


class Rule(Themed, QWidget):
    """A 1 px rule across a panel, in the look's border colour."""

    def paintEvent(self, _event):  # noqa: N802
        QPainter(self).fillRect(self.rect(), self.look.color("border"))


class ResultRows(Themed, QWidget):
    """The Properties panel's table of what the results say of the pick, as the mockups'
    Results table: a row 26 px high for each, its name muted in the first 32 % of the width,
    its value in the mono font, right-aligned in the next 25 %, and its unit, small and
    muted, 8 px past that."""

    ROW = 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []  # (name, value, unit) shown

    def show_rows(self, rows):
        self.rows = list(rows)
        self.setAccessibleDescription("; ".join(" ".join(row).strip() for row in self.rows))
        self.updateGeometry()
        self.update()

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, _width):  # noqa: N802
        return self.ROW * len(self.rows)

    def sizeHint(self):  # noqa: N802
        return QSize(200, self.heightForWidth(200))

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        width = self.width()
        first, values = FIRST_COLUMN * width, (FIRST_COLUMN + VALUE_COLUMN) * width
        # What is too wide for its column, as the panel is dragged narrow, ends in an
        # ellipsis rather than running over the column beside it.
        left, right = (side | Qt.AlignmentFlag.AlignVCenter
                       for side in (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight))
        for index, (name, value, unit) in enumerate(self.rows):
            top = index * self.ROW
            for font, color, box, align, text in (
                    (look.font("fs"), "muted", QRectF(0, top, first, self.ROW), left, name),
                    (look.font("fs", 400, "mono"), "text",
                     QRectF(first, top, values - first, self.ROW), right, value),
                    (look.font("fsSm"), "muted",
                     QRectF(values + 8, top, max(0.0, width - values - 8), self.ROW), left,
                     unit)):
                painter.setFont(font)
                painter.setPen(look.color(color))
                painter.drawText(box, align, QFontMetricsF(font).elidedText(
                    text, Qt.TextElideMode.ElideRight, box.width()))


class SectionToggle(GhostButton):
    """A section's title that folds the section away, as the mockups head Study settings: a
    chevron, 14 px, pointing down while the section shows and right while it is folded,
    then 6 px on, the title in the look's label font, all muted. Checked while the section
    shows. As the chrome's buttons, Tab reaches it, Space or Enter folds and unfolds, and it
    shows the keyboard's ring while the keyboard put it there."""

    def __init__(self, title, parent=None):
        super().__init__("chevD", f"Show or hide {title.lower()}", 30, 14, "rBtn", parent)
        self.title = title
        self.setMinimumSize(0, 0)  # as wide as its title (sizeHint), not GhostButton's square
        self.setMaximumSize(16777215, 16777215)
        self.setCheckable(True)
        self.setChecked(True)
        self.setAccessibleName(title)

    def sizeHint(self):  # noqa: N802
        look = self.look
        width = 14 + 6 + text_width(look.label_font(600), look.label_text(self.title))
        return QSize(round(width + 0.49), 30)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        color = look.color("muted")
        icons.paint(painter, QRectF(0, rect.center().y() - 7, 14, 14),
                    "chevD" if self.isChecked() else "chevR", color)
        painter.setFont(look.label_font(600))
        painter.setPen(color)
        painter.drawText(rect.adjusted(20, 0, 0, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         look.label_text(self.title))


class EditButton(GhostButton):
    """Edit, at the right of Study settings: a small bordered button, the sliders icon and
    "Edit", 24 px high."""

    def __init__(self, parent=None):
        super().__init__("sliders", "Edit the study's settings", 24, 14, "rBtn", parent)
        self.setText("Edit")
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)

    def sizeHint(self):  # noqa: N802
        width = 8 + 14 + 6 + text_width(self.look.font("fsSm", 500), "Edit") + 8 + 2
        return QSize(round(width + 0.49), 24)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        fill = look.color("panelAlt") if self._hovered() else None
        paint_box(painter, rect, look, fill=fill, border="border", widths=1,
                  corners=look.px("rBtn"))
        icons.paint(painter, QRectF(9, rect.center().y() - 7, 14, 14), "sliders",
                    look.color("muted"))
        painter.setFont(look.font("fsSm", 500))
        painter.setPen(look.color("text" if self.isEnabled() else "faint"))
        painter.drawText(rect.adjusted(29, 0, -8, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Edit")


# ---- the bottom panel's tabs ----------------------------------------------------------------

class PanelTabBar(Themed, QTabBar):
    """The bottom panel's tabs, as the mockups draw them: names 10 px apart, muted, the
    current one in the text colour and heavier, ruled underneath in the accent."""

    def tabSizeHint(self, index):  # noqa: N802
        width = text_width(self.look.font("fs", 600), self.tabText(index)) + 20
        return QSize(round(width + 0.49), round(self.look.px("ptabH")) - 1)

    def minimumTabSizeHint(self, index):  # noqa: N802
        return self.tabSizeHint(index)

    def restyle(self):
        # QTabBar keeps its tabs' sizes until its font changes, so tell it of a new look's,
        # or a change from Daylight's 31 px strip to Midnight's 33, or back, leaves the tabs
        # at the old height.
        QApplication.sendEvent(self, QEvent(QEvent.Type.FontChange))
        self.updateGeometry()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        for index in range(self.count()):
            rect = QRectF(self.tabRect(index))
            current = index == self.currentIndex()
            painter.setFont(look.font("fs", 600 if current else 500))
            painter.setPen(look.color("text" if current else "muted"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.tabText(index))
            if current:
                painter.fillRect(QRectF(rect.left(), rect.bottom() - 2, rect.width(), 2),
                                 look.color("accent"))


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

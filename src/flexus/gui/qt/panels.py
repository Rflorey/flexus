"""What the window's side panels show, drawn to the mockups, until their own pull requests
build them out: the Browser's rows of the model's parts, each with how many it has (the
tree under them comes with U3), the Properties panel, with what is picked in the 3D view
and the study's settings (forms come with U4 and U8), and the bottom panel's strip of tabs.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QTabBar, QTabWidget, QVBoxLayout,
                               QWidget)

from ...app import viz
from ...core import units
from . import icons
from .chrome import GhostButton, Themed, text_width
from .look import paint_box
from .study import SettingsRows

#: The Browser's rows: the model's parts, as the mockups list them, with their icons.
PARTS = (("Geometry", "geometry"), ("Materials", "material"), ("Sections", "section"),
         ("Supports", "support"), ("Connections", "connection"), ("Loads", "load"))
#: How many ends each kind of end release frees.
RELEASED_ENDS = {"none": 0, "start": 1, "end": 1, "both": 2}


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
    chevron the tree will add."""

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
        count_font = look.font("fsSm", 400)
        count_width = text_width(count_font, self.count) if self.count else 0
        painter.setFont(look.font("fs", 400))
        painter.setPen(look.color("text"))
        name = QRectF(46, rect.top(), rect.width() - 46 - 6 - count_width - 6, rect.height())
        painter.drawText(name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(self.title,
                                                          Qt.TextElideMode.ElideRight,
                                                          int(name.width())))
        if self.count:
            painter.setFont(count_font)
            painter.setPen(look.color("muted"))
            painter.drawText(rect.adjusted(0, 0, -6, 0),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             self.count)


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


class PropertiesPanel(Themed, QWidget):
    """The Properties panel: what is picked in the 3D view, if anything, with what its
    results say, and the study's settings, which Edit changes (``editRequested``)."""

    editRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.picked = None  # (kind, key) shown, or None
        self.tile = IconTile(self)
        self.title = QLabel(self)
        self.subtitle = QLabel(self)
        self.subtitle.setWordWrap(True)
        self.details = QLabel(self)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.rule = Rule(self)
        self.settings_title = QLabel(self)
        self.edit = EditButton(self)
        self.edit.clicked.connect(self.editRequested)
        self.settings_rows = SettingsRows(self)
        self.empty = QLabel("Click a node or member in the 3D view to see it here.", self)
        self.empty.setWordWrap(True)

    def show_settings(self, settings):
        self.settings_rows.show_settings(settings)
        self._lay_out()

    def show_picked(self, hit, project, results=None, sequence=None):
        """Head the panel with what ``hit`` picked, ("node", id) or ("member", id), and what
        ``results`` say of it; or with None, with nothing."""
        titles = None if hit is None else picked_titles(hit, project)
        self.picked = None if titles is None else hit
        if titles is not None:
            self.tile.icon = "member" if hit[0] == "member" else "pickNode"
            self.title.setText(titles[0])
            self.subtitle.setText(titles[1])
            said = viz.readout(hit, project, results, sequence)
            rest = said.split("; ", 1)[1] if "; " in said else ""
            self.details.setText(rest[:1].upper() + rest[1:] if rest else "")
        self._lay_out()

    def restyle(self):
        look = self.look
        self.title.setFont(look.font(16, 600, "head"))
        for label in (self.subtitle, self.details, self.empty):
            label.setFont(look.font("fsSm", 400))
        self.settings_title.setFont(look.label_font(600))
        self.settings_title.setText(look.label_text("Study settings"))
        for label, key in ((self.title, "text"), (self.subtitle, "muted"),
                           (self.details, "text"), (self.empty, "muted"),
                           (self.settings_title, "muted")):
            pal = label.palette()
            pal.setColor(label.foregroundRole(), look.color(key))
            label.setPalette(pal)
        self._lay_out()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._lay_out()

    def _lay_out(self):
        """Place the parts as the mockups do: the head 6 px under the title bar, 10 px from
        its tile, then a rule, then Study settings, with Edit at the right."""
        look = self.look
        pad = look.px("padX")
        width = self.width()
        y = 6.0
        shown = self.picked is not None
        for widget in (self.tile, self.title, self.subtitle, self.details):
            widget.setVisible(shown)
        self.empty.setVisible(not shown)
        if shown:
            self.tile.setGeometry(round(pad), round(y), 32, 32)
            text_left = round(pad + 32 + 10)
            self.title.setGeometry(text_left, round(y - 2), width - text_left - round(pad), 20)
            self.subtitle.setGeometry(text_left, round(y + 18), width - text_left - round(pad),
                                      self.subtitle.heightForWidth(width - text_left
                                                                   - round(pad)))
            y = max(y + 32, y + 18 + self.subtitle.height()) + 12
            if self.details.text():
                self.details.setGeometry(round(pad), round(y), width - 2 * round(pad),
                                         self.details.heightForWidth(width - 2 * round(pad)))
                y += self.details.height() + 12
        else:
            self.empty.setGeometry(round(pad), round(y), width - 2 * round(pad),
                                   self.empty.heightForWidth(width - 2 * round(pad)))
            y += self.empty.height() + 12
        self.rule.setGeometry(0, round(y), width, 1)
        y += 1 + 8
        self.settings_title.setGeometry(round(pad), round(y), width - 2 * round(pad) - 70, 30)
        edit = self.edit.sizeHint()
        self.edit.setGeometry(round(width - pad - edit.width()), round(y + 3), edit.width(),
                              edit.height())
        y += 30 + 4
        rows = self.settings_rows
        rows.setGeometry(round(pad), round(y), width - 2 * round(pad),
                         rows.sizeHint().height())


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
    off below, with buttons at its right (corner_buttons), over the page of the tab chosen.
    The card it sits on paints the strip (BottomCard)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabBar(PanelTabBar(self))
        self.setDocumentMode(True)
        self.corner = QWidget(self)
        self.corner_row = QHBoxLayout(self.corner)
        self.corner_row.setContentsMargins(0, 0, 6, 0)
        self.corner_row.setSpacing(2)
        self.setCornerWidget(self.corner, Qt.Corner.TopRightCorner)

    def add_corner_button(self, button):
        self.corner_row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        return button

    def restyle(self):
        self.tabBar().updateGeometry()


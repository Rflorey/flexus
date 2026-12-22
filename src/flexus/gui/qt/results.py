"""The bottom panel's results: the summary of an analysis and a table for each kind of
result, each on a tab of the panel, as the Tk window's Results tab has them, with Export to
CSV at the right of the tabs."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, Qt
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QLabel, QTableView, QTextBrowser,
                               QVBoxLayout, QWidget)

from ...core import units
from .chrome import GhostButton, Themed
from .panels import PanelTabs
from .texts import write

#: What the summary says until there are results, as in the Tk window.
NO_RESULTS = "Press Run analysis (F5) to see results here."
#: Where a table's first column, the node, member or mode, sits in its cells, and where the
#: numbers do, as in the Tk window.
FIRST, NUMBERS = (Qt.AlignmentFlag.AlignCenter,
                  Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
#: The widest text units.fmt writes for a number: negative, in scientific notation.
WIDEST_NUMBER = "-8.888e-88"


class ReportTableModel(QAbstractTableModel):
    """A table of results (flexus.app.reports.Table), read-only, as the Tk window shows it:
    the first column centred, the numbers as units.fmt writes them, and a Total row in
    bold."""

    def __init__(self, table, parent=None):
        super().__init__(parent)
        self.table = table
        self._bold = QFont()
        self._bold.setBold(True)

    def rowCount(self, parent=None):
        # A table's cells have no rows of their own under them.
        return 0 if parent is not None and parent.isValid() else len(self.table.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.table.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, column = self.table.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return str(row[0]) if column == 0 else units.fmt(row[column])
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return FIRST if column == 0 else NUMBERS
        if role == Qt.ItemDataRole.FontRole and row[0] == "Total":
            return self._bold
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.table.columns[section]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return FIRST if section == 0 else NUMBERS
        return None

    def text(self, row, column):
        """The value in a cell as Export to CSV writes it: numbers to 6 significant figures,
        and nothing where there is no value."""
        value = self.table.rows[row][column]
        if column == 0:
            return str(value)
        return "" if value is None else f"{value:.6g}"


class ReportTableView(QTableView):
    """A table of results, for reading: cells can be selected, not edited, and Ctrl+C
    copies those selected for a spreadsheet."""

    def __init__(self, table, parent=None):
        super().__init__(parent)
        self.setModel(ReportTableModel(table, self))
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setWordWrap(False)
        # Rows of one height, 1.4 lines as in the Tk window, which a table of 20,000 members
        # needn't measure one by one.
        rows = self.verticalHeader()
        rows.hide()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        rows.setMinimumSectionSize(1)
        rows.setDefaultSectionSize(round(1.4 * self.fontMetrics().lineSpacing()))
        self._size_columns(table)

    def _size_columns(self, table):
        """Make each column wide enough for its heading and any of its cells, with room to
        spare, and no narrower than about the Tk window's least, 64 pixels. A cell of numbers
        is no wider than WIDEST_NUMBER, and one of the first column no wider than its longest
        name, each in bold, as the Total row is. Qt's resizeColumnsToContents would measure
        the first 1,000 cells of each column one by one instead, which holds the window up
        for most of a second as it shows the tables of 2,000 members."""
        bold = QFont(self.font())
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        char = self.fontMetrics().averageCharWidth()
        longest = max((str(row[0]) for row in table.rows), key=len, default="")
        for column in range(len(table.columns)):
            text = longest if column == 0 else WIDEST_NUMBER
            width = max(self.horizontalHeader().sectionSizeHint(column),
                        metrics.horizontalAdvance(text))
            self.setColumnWidth(column, max(width + 2 * char, 10 * char))

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        super().keyPressEvent(event)  # which would copy only the current cell

    def copy(self):
        """Copy the selected cells to the clipboard, a line for each row and a tab between
        cells, which a spreadsheet pastes as cells, with their numbers as Export to CSV
        writes them."""
        rows = {}
        for index in self.selectionModel().selectedIndexes():
            rows.setdefault(index.row(), []).append(index.column())
        if not rows:
            return
        model = self.model()
        QGuiApplication.clipboard().setText("\n".join(
            "\t".join(model.text(row, column) for column in sorted(columns))
            for row, columns in sorted(rows.items())))


class ResultsPanel(Themed, QWidget):
    """The bottom panel's results: a tab for the summary, with its headings in bold, and one
    for each table of results, with its note, as in the Tk window. At the right of the tabs,
    ``export_button`` stands for the window's Export results to CSV, once the window gives it
    that action (setDefaultAction), so that it is on only when the action is."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.export_button = GhostButton("shareOut", "Export results to CSV", 26, 16)
        self.summary = QTextBrowser()  # read-only; its text can be selected and copied
        self.tabs = PanelTabs()
        self.tabs.add_corner_button(self.export_button)
        self.tabs.addTab(self.summary, "Summary")
        self.views = {}  # each table's, by its title
        self.notes = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)
        self.show_report(None)

    def show_report(self, report):
        """Show ``report``, the outcome of an analysis (flexus.app.analysis.Solved), or
        with None, say how to get one. The tab that was showing stays, if the report has
        it."""
        showing = self.tabs.tabText(self.tabs.currentIndex())
        while self.tabs.count() > 1:
            page = self.tabs.widget(1)
            self.tabs.removeTab(1)
            page.deleteLater()
        self.views = {}
        self.notes = []
        if report is None:
            write(self.summary, NO_RESULTS, heading=lambda line: False)
            return
        write(self.summary, "\n".join(report.summary), heading=str.isupper)  # as Tk's
        for table in report.tables:
            self.tabs.addTab(self._page(table), table.title)
            if table.title == showing:
                self.tabs.setCurrentIndex(self.tabs.count() - 1)

    def show_table(self, title):
        """Make the tab of the table ``title`` the one shown. Returns whether there is one."""
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == title:
                self.tabs.setCurrentIndex(index)
                return True
        return False

    def _page(self, table):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 6, 8, 0)
        if table.note:
            note = QLabel(table.note)
            note.setWordWrap(True)
            self.notes.append(note)
            self._mute(note)
            layout.addWidget(note)
        self.views[table.title] = ReportTableView(table)
        layout.addWidget(self.views[table.title])
        return page

    def _mute(self, label):
        pal = label.palette()
        pal.setColor(label.foregroundRole(), self.look.color("muted"))
        label.setPalette(pal)

    def restyle(self):
        for note in self.notes:
            self._mute(note)
        self.summary.document().setDocumentMargin(8)

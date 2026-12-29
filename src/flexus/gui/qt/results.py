"""The bottom panel, as the mockups draw it: the tabs Plot, Problems (with the count of them),
Log and Jobs, and at their right Export plot and Maximise. The tables of results (Displacements,
Reactions, ...) open as closable tabs after Jobs, when the Browser's Results rows ask for them.
The tables themselves are ReportTableView, as the Tk window's Results tab shows them. The model's
own tables (Nodes, Members, ...; flexus.gui.qt.tables.TablePage) open on closable tabs of their
own in the same place (open_model_table), and stay open across projects."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QLabel, QTableView, QVBoxLayout,
                               QWidget)

from ...app import reports
from ...app.problems import ERROR, INFO, WARNING, count
from .chrome import GhostButton, Themed
from .panels import PanelTabs
from .jobsview import JobsView
from .menus import show_table_menu
from .logview import LogView
from .plot import PlotTab
from .problemsview import ProblemsView

#: Where a table's first column, the node, member or mode, sits in its cells, and where the
#: numbers do, as in the Tk window.
FIRST, NUMBERS = (Qt.AlignmentFlag.AlignCenter,
                  Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
#: And where the text beside a number does: the combination that an envelope's value is from.
TEXTS = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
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
        #: The colour the rows are drawn in while the results are out of date, or None.
        self.muted = None

    def set_muted(self, color):
        """Draw the rows in ``color`` (a QColor), as for results that are out of date, or with
        None, in the table's own colour."""
        if color != self.muted:
            self.muted = color
            if self.rowCount():
                self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1,
                                                                    self.columnCount() - 1),
                                      [Qt.ItemDataRole.ForegroundRole])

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
            return str(row[0]) if column == 0 else reports.cell_text(row[column])
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._alignment(column)
        if role == Qt.ItemDataRole.FontRole and row[0] == "Total":
            return self._bold
        if role == Qt.ItemDataRole.ForegroundRole and self.muted is not None:
            return self.muted
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.table.columns[section]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._alignment(section)
        return None

    def _alignment(self, column):
        return FIRST if column == 0 else TEXTS if column in self.table.texts else NUMBERS

    def text(self, row, column):
        """The value in a cell as Export to CSV writes it: numbers to 6 significant figures,
        and nothing where there is no value."""
        value = self.table.rows[row][column]
        return str(value) if column == 0 else reports.number_text(value)


class ReportTableView(QTableView):
    """A table of results, for reading: cells can be selected, not edited, and Ctrl+C
    copies those selected for a spreadsheet. Its menu, on a right click, also copies the whole
    table and exports it (``exportRequested``)."""

    #: Export table to CSV… was chosen in the table's menu.
    exportRequested = Signal()

    def __init__(self, table, parent=None):
        super().__init__(parent)
        #: Why Export table to CSV… is off ("" when it is on).
        self.export_off = ""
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
        is no wider than WIDEST_NUMBER, and one of names no wider than the longest in its
        column, each in bold, as the Total row is. Qt's resizeColumnsToContents would measure
        the first 1,000 cells of each column one by one instead, which holds the window up
        for most of a second as it shows the tables of 2,000 members."""
        bold = QFont(self.font())
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        char = self.fontMetrics().averageCharWidth()
        for column in range(len(table.columns)):
            text = WIDEST_NUMBER
            if column == 0 or column in table.texts:
                text = max((str(row[column] or "") for row in table.rows), key=len, default="")
            width = max(self.horizontalHeader().sectionSizeHint(column),
                        metrics.horizontalAdvance(text))
            self.setColumnWidth(column, max(width + 2 * char, 10 * char))

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        super().keyPressEvent(event)  # which would copy only the current cell

    def contextMenuEvent(self, event):  # noqa: N802 (Qt's name)
        show_table_menu(self, event)

    def copy_all(self):
        """Copy every row of the table, as copy copies a selection (Copy whole table)."""
        model = self.model()
        columns = range(model.columnCount())
        self._copy({row: list(columns) for row in range(model.rowCount())})

    def copy(self):
        """Copy the selected cells to the clipboard, a line for each row and a tab between
        cells, which a spreadsheet pastes as cells, with their numbers as Export to CSV
        writes them."""
        rows = {}
        for index in self.selectionModel().selectedIndexes():
            rows.setdefault(index.row(), []).append(index.column())
        self._copy(rows)

    def _copy(self, rows):
        if not rows:
            return
        model = self.model()
        QGuiApplication.clipboard().setText("\n".join(
            "\t".join(model.text(row, column) for column in sorted(columns))
            for row, columns in sorted(rows.items())))


def below_the_rule(page):
    """``page`` in a widget that leaves the 1 px row of the strip's rule, which the tab widget
    gives its pages, clear: the mockups' panel starts under the rule."""
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 1, 0, 0)
    layout.addWidget(page)
    return holder


#: What the panel's export button is called, as its tip and its accessible name: on a plot, and
#: on a table.
EXPORT_PLOT, EXPORT_TABLE = "Export plot", "Export table to CSV"
#: Why a table of results can't be exported while the results are out of date.
EXPORT_STALE = "The results are out of date: run the study again to export them."


#: The bottom panel's own tabs, in order. A table opens after them.
PLOT, PROBLEMS, LOG, JOBS = "Plot", "Problems", "Log", "Jobs"
TABS = (PLOT, PROBLEMS, LOG, JOBS)


class ResultsPanel(Themed, QWidget):
    """The bottom panel: the four tabs of TABS, and the tables of results that have been opened
    (open_table), each on a closable tab of its own with its note. At the right of the tabs,
    ``export_button`` stands for Export plot, once the window gives it that action
    (setDefaultAction), so that it is on only when the action is, and Maximise.

    ``jobs`` is the flexus.app.eventlog.JobList the Jobs tab lists. The panel shows what it is
    told: show_problems, show_report, and through ``plot``, ``log`` and ``jobs_view``, the
    tabs themselves."""

    #: A table was closed, by its title.
    tableClosed = Signal(str)
    #: Export table to CSV… was chosen in the menu of a table of results.
    tableExportRequested = Signal()

    def __init__(self, jobs, parent=None):
        super().__init__(parent)
        self.export_button = GhostButton("shareOut", EXPORT_PLOT, 26, 16)
        self.tabs = PanelTabs()
        self.tabs.add_corner_button(self.export_button)
        self.plot = PlotTab()
        self.problems = ProblemsView()
        self.log = LogView()
        self.jobs_view = JobsView(jobs)
        for page, name in zip((self.plot, self.problems, self.log, self.jobs_view), TABS,
                              strict=True):
            self.tabs.addTab(below_the_rule(page), name)
        self.tabs.tabBar().tabCloseRequested.connect(self.close_table)
        self.views = {}  # each open table's view, by its title
        self.model_pages = {}  # each open table of the model's page, by its title
        self.notes = []
        self.report = None
        self.stale = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)

    def titles(self):
        """The titles of the tabs, in order."""
        return [self.tabs.tabText(i) for i in range(self.tabs.count())]

    def show_problems(self, problems):
        """List ``problems`` on the Problems tab, and put their count on the tab, with the
        first one as its tip, as the mockups' tab has it."""
        index = TABS.index(PROBLEMS)
        bar = self.tabs.tabBar()
        self.problems.show_problems(problems)
        bar.set_badge(index, count(problems))
        if problems:
            first = next((p for p in problems if p.severity != INFO), problems[0])
            words = ", ".join(f"{n} {word}{'s' if n != 1 else ''}"
                              for n, word in ((count(problems, ERROR), "error"),
                                              (count(problems, WARNING), "warning"),
                                              (sum(p.severity == INFO for p in problems), "note"))
                              if n)
            self.tabs.setTabToolTip(index, first.message)
            bar.setAccessibleTabName(index, f"{PROBLEMS}, {words}: {first.message}")
        else:
            self.tabs.setTabToolTip(index, "")
            bar.setAccessibleTabName(index, PROBLEMS)

    def save_plot(self, path):
        """Write the Plot tab's plot to ``path`` (PlotTab.save), at the size the tab has now
        where the others' pages stand, shown or not."""
        page = self.tabs.currentWidget()
        self.plot.save(path, QSize(page.width(), page.height() - 1))  # under the strip's rule

    def show_report(self, report, stale=False, lacks=""):
        """Show ``report``, the outcome of an analysis (flexus.app.analysis.Solved), or with
        None, the lack of one: the tables that are open show its tables, and with None they
        close. With ``stale``, the results are out of date, and the rows are drawn in the
        muted colour. ``lacks`` says why the results of one combination of an envelope lack a
        table that others have, as Buckling: one that is open then stays open, with that in place
        of its rows, for the next combination."""
        self.report = report
        self.stale = stale
        # Only the open tables need the report's tables, which may not be worked out yet.
        tables = {table.title: table for table in report.tables} if report and self.views else {}
        for title in list(self.views):
            if title not in tables and lacks:
                tables[title] = reports.Table(title, [], [], lacks)
            elif title not in tables:
                self.close_title(title)
        for title, table in tables.items():
            if title in self.views:
                self._refill(title, table)
        self._mute_rows()

    def open_table(self, title):
        """Open the table ``title`` of the report on a tab after the others, or if it is open,
        show it. Returns whether there is such a table."""
        table = next((t for t in (self.report.tables if self.report else ())
                      if t.title == title), None)
        if table is None:
            return False
        if title not in self.views:
            page = self._page(table)
            index = self.tabs.addTab(page, title)
            self.tabs.tabBar().set_closable(index, True)
            self.tabs.setTabToolTip(index, f"{title}. Click the cross to close it.")
        self.show_table(title)
        return True

    def open_model_table(self, page):
        """Open ``page``, a TablePage of the model, on a tab after the others, or if its table
        is open, show that."""
        title = page.spec.title
        if title not in self.model_pages:
            self.model_pages[title] = page
            index = self.tabs.addTab(below_the_rule(page), title)
            self.tabs.tabBar().set_closable(index, True)
            self.tabs.setTabToolTip(index, f"{title}. Click the cross to close it.")
        self.show_table(title)

    def current_model_title(self):
        """The title of the table of the model on the tab shown, or None."""
        title = self.tabs.tabText(self.tabs.currentIndex())
        return title if title in self.model_pages else None

    def show_table(self, title):
        """Make the tab of the table ``title`` the one shown. Returns whether it is open."""
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == title:
                self.tabs.setCurrentIndex(index)
                return True
        return False

    def close_table(self, index):
        """Close the table on tab ``index``, if it is one: the four first can't be closed."""
        if index >= len(TABS):
            self.close_title(self.tabs.tabText(index))

    def close_title(self, title):
        for index in range(len(TABS), self.tabs.count()):
            if self.tabs.tabText(index) == title:
                page = self.tabs.widget(index)
                self.tabs.removeTab(index)
                self.views.pop(title, None)
                self.model_pages.pop(title, None)
                self.notes = [n for n in self.notes if n.parent() is not page]
                page.deleteLater()
                self.tableClosed.emit(title)
                return

    def _refill(self, title, table):
        """Show ``table`` in the open tab ``title``. The rows in sight stay where they are if
        the new table has them too, as another combination's has."""
        view = self.views[title]
        if view.model().table is table:
            return
        rows, columns = view.verticalScrollBar().value(), view.horizontalScrollBar().value()
        same = [row[0] for row in view.model().table.rows] == [row[0] for row in table.rows]
        view.setModel(ReportTableModel(table, view))
        view._size_columns(table)
        for note in self.notes:
            if note.parent() is view.parent():
                note.setText(table.note)
        if same:
            view.updateGeometries()
            view.verticalScrollBar().setValue(rows)
            view.horizontalScrollBar().setValue(columns)

    def _mute_rows(self):
        """Draw the open tables' rows in the muted colour while the results are out of date."""
        color = self.look.color("muted") if self.stale else None
        for view in self.views.values():
            table = view.model().table
            view.model().set_muted(color)
            view.export_off = EXPORT_STALE if self.stale else "" if table.columns else table.note

    def _page(self, table):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 7, 8, 0)
        if table.note:
            note = QLabel(table.note)
            note.setWordWrap(True)
            self.notes.append(note)
            self._mute(note)
            layout.addWidget(note)
        self.views[table.title] = ReportTableView(table)
        self.views[table.title].exportRequested.connect(self.tableExportRequested)
        self.views[table.title].model().set_muted(
            self.look.color("muted") if self.stale else None)
        self.views[table.title].export_off = EXPORT_STALE if self.stale else ""
        layout.addWidget(self.views[table.title])
        return page

    def _mute(self, label):
        pal = label.palette()
        pal.setColor(label.foregroundRole(), self.look.color("muted"))
        label.setPalette(pal)

    def restyle(self):
        for note in self.notes:
            self._mute(note)
        self._mute_rows()

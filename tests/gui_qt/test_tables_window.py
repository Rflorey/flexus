"""U9: the model's tables in the bottom panel, through their real widgets: each opens from the
Model tab's Tables menu and from the Browser, as a closable tab; editing in place (a number, a
choice, a tick), what refusing, Tab and Escape do; paste and copy; Add, Delete and the last
line; the filter and its count; the selection shared with the 3D view, Properties, the status
bar and the Browser; what an analysis that runs forbids; and how the tables follow edits made
elsewhere, other units and other projects. Clicks and keys go to the widgets; the project is
read back from the session. What the tables look like is test_tables_look.py's.
"""

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import tables as specs
from flexus.core.model.project import NodeLoad
from flexus.gui.qt.chrome import ICON
from flexus.gui.qt.tables import BLOCKED
from test_load_cases import frame

from .runners import ManualRunner
from .test_browser import tree_of

NAMES = [spec.name for spec in specs.SPECS]


@pytest.fixture(autouse=True)
def no_held_keys(monkeypatch):
    """No key is held, whatever QTest's last click with Ctrl or Shift left behind."""
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier(0)))


@pytest.fixture
def bridge_window(window, qtbot):
    window.new_example("Footbridge 36 m")
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def project(window):
    return window.session.project


def pump(count=3):
    for _ in range(count):
        QApplication.processEvents()


def column_of(page, key):
    return next(i for i, c in enumerate(page.view.columns) if c.key == key)


def cell(page, row_key, column_key):
    """The index of the cell of row ``row_key`` and column ``column_key``."""
    model = page.model
    return model.index(model.row_of(row_key), column_of(page, column_key))


def centre(page, row_key, column_key):
    view = page.view
    return view.visualRect(cell(page, row_key, column_key)).center()


def double_click(page, row_key, column_key):
    page.view.scrollTo(cell(page, row_key, column_key))
    where = centre(page, row_key, column_key)
    # As the pointer does: press and release, then the second press as a double-click.
    QTest.mouseClick(page.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                     where)
    QTest.mouseDClick(page.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                      where)
    pump()


def click_cell(page, row_key, column_key="id", modifiers=Qt.KeyboardModifier.NoModifier):
    page.view.scrollTo(cell(page, row_key, column_key))
    QTest.mouseClick(page.view.viewport(), Qt.MouseButton.LeftButton, modifiers,
                     centre(page, row_key, column_key))
    pump()


def editor(page):
    found = page.view.delegate.editor
    assert found is not None and page.view.has_editor, "no editor is open"
    return found


def type_text(page, text, key=Qt.Key.Key_Return):
    box = editor(page)
    box.line.selectAll()
    QTest.keyClicks(box.line, text)
    if key is not None:
        QTest.keyClick(box.line, key)
    pump()


def edit_cell(page, row_key, column_key, text, key=Qt.Key.Key_Return):
    double_click(page, row_key, column_key)
    type_text(page, text, key)


def shown(page, row_key, column_key):
    return cell(page, row_key, column_key).data()


def change(window, name, key, **values):
    """Edit a row of the model as another part of the window would: one edit of the session."""
    spec = next(s for s in specs.SPECS if s.name == name)

    def make(project):
        row = spec.row(project, key)
        row.update(values)
        return spec.update(project, key, row)

    return window.bridge.edit("Change", make, "Changed.")


def status(window):
    return window.message.text()


def titles(window):
    return window.results_panel.titles()


def with_rows(window, name):
    """Make sure the table ``name`` has a row in the window's project, adding one as the
    New form would: the footbridge has no point loads."""
    spec = next(s for s in specs.SPECS if s.name == name)
    if spec.keys(project(window)):
        return
    values = spec.defaults(project(window))
    values["node"] = min(project(window).nodes)
    values["fz"] = -5.0
    window._edit(specs.add_row(spec, project(window), specs.form_texts(spec, values)))


def open_all(window):
    return {name: window.open_table(name) for name in NAMES}


def tables_menu(window):
    return window.tables_menu


# ---- opening ----------------------------------------------------------------------------------

def test_the_model_tab_has_a_tables_group_after_supports_with_a_menu_of_the_tables(window):
    page = window.ribbon.pages.widget(window.command_bar.tabs.index(
        next(t for t in window.command_bar.tabs if t.text() == "Model")))
    assert [g.title for g in page.groups] == ["Properties", "Supports", "Tables"]
    button = page.groups[2].buttons[0]
    assert button.defaultAction() is window.tables_action
    assert button.menu() is window.tables_menu
    assert [a.text() for a in window.tables_menu.actions()] == [
        "Nodes", "Members", "Sections", "Materials", "Supports", "Point loads", "Member loads",
        "Load cases", "Combinations", "Member design"]
    assert window.tables_action.property(ICON) == "table"


@pytest.mark.parametrize("name", NAMES)
def test_every_table_opens_from_the_menu_as_a_closable_tab_after_jobs(bridge_window, name):
    window = bridge_window
    spec = next(s for s in specs.SPECS if s.name == name)
    action = next(a for a in window.tables_menu.actions() if a.text() == spec.title)
    action.trigger()
    pump()
    assert titles(window) == ["Plot", "Problems", "Log", "Jobs", spec.title]
    tabs = window.results_panel.tabs
    assert tabs.tabText(tabs.currentIndex()) == spec.title
    assert tabs.tabBar().closable(tabs.currentIndex())
    page = window.table_pages[name]
    assert page.rows == len(spec.keys(project(window)))
    assert page.model.rowCount() == page.rows
    # opening it again shows it, and opens no second tab
    tabs.setCurrentIndex(0)
    window.tables_menu.actions()[NAMES.index(name)].trigger()
    assert titles(window).count(spec.title) == 1
    assert tabs.tabText(tabs.currentIndex()) == spec.title


@pytest.mark.parametrize("name,row", [
    ("nodes", ("group", "Nodes")), ("members", ("group", "Members")),
    ("sections", ("part", "Sections")), ("materials", ("part", "Materials")),
    ("supports", ("part", "Supports")), ("node_loads", ("part", "Loads"))])
def test_double_clicking_a_part_in_the_browser_opens_its_table(bridge_window, name, row):
    window = bridge_window
    tree = tree_of(window)
    tree.expandAll()
    pump()
    index = window.browser_panel.model.index_of(row)
    assert index.isValid()
    tip = index.data(Qt.ItemDataRole.ToolTipRole)
    assert tip.startswith("Double-click to open the ") and tip.endswith(" table.")
    QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                      tree.visualRect(index).center())
    pump()
    assert name in window.table_pages
    assert window.results_panel.current_model_title() == window.table_pages[name].spec.title


def test_a_table_opens_the_panel_to_the_mockups_height_but_not_above_half_the_window(
        bridge_window):
    window = bridge_window
    window.resize(1440, 900)
    pump(5)
    look = window.look
    window.middle.setSizes([window.middle.height() - 150, 150])
    pump()
    window.open_table("members")
    pump()
    wanted = round(2 * look.px("cardBw") + look.px("tlH") + look.px("ptabH") + look.px("tbStripH")
                   + look.px("tbHeadH") + 9 * look.px("tbRowH") + look.px("tbFootH"))
    assert window.middle.sizes()[1] == min(wanted, window.height() // 2)
    # a panel that is taller is left as it is
    window.middle.setSizes([window.middle.height() - 500, 500])
    window.open_table("nodes")
    pump()
    assert window.middle.sizes()[1] == 500


def test_closing_a_tab_forgets_the_table_and_its_browser_highlight(bridge_window):
    window = bridge_window
    window.open_table("members")
    pump()
    assert window.browser_panel.model.source == ("group", "Members")
    assert window.table_item.isVisible() and window.table_item.text() == "Members: 131 rows"
    tabs = window.results_panel.tabs
    tabs.tabBar().tabCloseRequested.emit(tabs.currentIndex())
    pump()
    assert "members" not in window.table_pages
    assert titles(window) == ["Plot", "Problems", "Log", "Jobs"]
    assert window.browser_panel.model.source is None
    assert not window.table_item.isVisible()
    # and opening it again starts afresh
    window.open_table("members")
    assert window.table_pages["members"].rows == 131


def test_the_status_bar_and_browser_follow_the_table_shown(bridge_window):
    window = bridge_window
    window.open_table("members")
    window.open_table("nodes")
    pump()
    assert window.table_item.text() == "Nodes: 50 rows"
    assert window.browser_panel.model.source == ("group", "Nodes")
    window.results_panel.show_table("Members")
    pump()
    assert window.table_item.text() == "Members: 131 rows"
    assert window.browser_panel.model.source == ("group", "Members")
    window.results_panel.tabs.setCurrentIndex(0)
    pump()
    assert not window.table_item.isVisible()
    assert window.browser_panel.model.source is None


def test_the_cells_say_what_the_spec_shows(bridge_window):
    window = bridge_window
    for name, page in open_all(window).items():
        spec = page.spec
        for row, key in enumerate(spec.keys(project(window))[:30]):
            values = spec.row(project(window), key)
            for col, column in enumerate(spec.shown_columns(project(window))):
                index = page.model.index(row, col)
                if column.kind == "check":
                    assert index.data(Qt.ItemDataRole.CheckStateRole) == (
                        Qt.CheckState.Checked if values[column.key] else Qt.CheckState.Unchecked)
                else:
                    assert index.data() == column.show(values[column.key]), (name, key, column.key)


def test_ids_and_numbers_are_right_aligned_and_text_left_and_ticks_centred(bridge_window):
    window = bridge_window
    for page in open_all(window).values():
        for col, column in enumerate(page.spec.shown_columns(project(window))):
            align = page.model.headerData(col, Qt.Orientation.Horizontal,
                                          Qt.ItemDataRole.TextAlignmentRole)
            want = {"right": Qt.AlignmentFlag.AlignRight, "left": Qt.AlignmentFlag.AlignLeft,
                    "center": Qt.AlignmentFlag.AlignHCenter}[column.align]
            assert align & want, (page.spec.name, column.key)
            if column.kind in ("id", "number") or column.numeric:
                assert column.align == "right"
            if column.kind == "check":
                assert column.align == "center"


def test_the_strip_counts_the_rows_and_has_the_specs_hint(bridge_window):
    window = bridge_window
    pages = open_all(window)
    members = pages["members"]
    assert members.strip.count_text() == "131 members"
    assert pages["nodes"].strip.count_text() == "50 nodes"
    assert members.strip.info.toolTip() == members.spec.hint_for(project(window))
    assert pages["supports"].strip.info.toolTip() == pages["supports"].spec.hint_for(
        project(window))
    assert members.strip.filter.placeholderText() == "Filter members…"
    assert pages["node_loads"].strip.filter.placeholderText() == "Filter point loads…"
    assert members.foot.words == "Add a member, or paste rows from a spreadsheet (Ctrl+V)"
    assert pages["node_loads"].foot.words == (
        "Add a point load, or paste rows from a spreadsheet (Ctrl+V)")


def test_one_row_is_counted_in_the_singular(window):
    window.new()
    page = window.open_table("nodes")
    assert page.strip.count_text() == "0 nodes"
    window.bridge.edit("Add node 1", lambda p: p.add_node(1, (0.0, 0.0, 0.0)), "Added node 1.")
    assert page.strip.count_text() == "1 node"
    assert window.table_item.text() == "Nodes: 1 row"


# ---- filtering --------------------------------------------------------------------------------

def test_the_filter_keeps_the_rows_with_a_cell_that_holds_the_text_in_any_case(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.strip.filter.setText("chs 114")
    pump()
    expected = [k for k, m in project(window).members.items() if m.section == "CHS 114.3x6"]
    assert expected and page.model.keys == expected
    assert page.strip.count_text() == f"{len(expected)} of 131 members"
    page.strip.filter.setText("")
    assert page.strip.count_text() == "131 members" and page.model.rowCount() == 131
    # a number matches any cell that shows it
    page.strip.filter.setText("zzz")
    assert page.model.rowCount() == 0
    assert page.strip.count_text() == "0 of 131 members"
    page.strip.filter.setText("s355")
    assert page.model.rowCount() == 131


def test_the_filter_follows_edits_and_keeps_the_selection(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.strip.filter.setText("None")
    window.select(("member", 7))
    pump()
    assert page.selected_keys() == [7]
    change(window, "members", 7, releases="start")
    pump()
    assert 7 not in page.model.keys
    page.strip.filter.setText("start")
    assert page.model.keys == [7]
    assert page.selected_keys() == [7]


def test_the_filter_follows_a_length_that_a_moved_node_changed(bridge_window):
    window = bridge_window
    page = window.open_table("members")

    def expected(text):
        spec, found = page.spec, project(window)
        return [k for k in spec.keys(found) if text in "\t".join(
            c.show(spec.row(found, k)[c.key]) for c in spec.columns).lower()]

    # a member whose length's text is in no other cell of its row
    key = next(k for k in page.model.keys if len(shown(page, k, "length")) > 3 and not any(
        shown(page, k, "length") in str(cell(page, k, c.key).data()) for c in page.spec.columns
        if c.key != "length"))
    length = shown(page, key, "length")
    page.strip.filter.setText(length)
    assert page.model.keys == expected(length) and key in page.model.keys
    node = project(window).members[key].end
    change(window, "nodes", node, x=project(window).nodes[node][0] + 0.5)
    pump()
    assert page.spec.columns[3].show(page.spec.row(project(window), key)["length"]) != length
    assert key not in page.model.keys
    assert page.model.keys == expected(length)  # the lengths of every member that has it
    page.strip.filter.setText("")
    page.strip.filter.setText(length)
    assert page.model.keys == expected(length)


# ---- editing in place -------------------------------------------------------------------------

def test_a_number_is_edited_by_double_click_typing_and_enter(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    edit_cell(page, 3, "z", "1.5")
    assert project(window).nodes[3][2] == 1.5
    assert shown(page, 3, "z") == "1.5"
    assert status(window) == "Updated node 3."
    assert window.session.dirty
    assert not page.view.has_editor


def test_the_editor_starts_with_the_value_all_selected(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    double_click(page, 3, "x")
    box = editor(page)
    assert box.text() == page.spec.column("x").edit_text(project(window).nodes[3][0])
    assert box.line.selectedText() == box.text()


def test_f2_and_typing_start_an_editor_too(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    page.view.setFocus()
    click_cell(page, 3, "y")
    QTest.keyClick(page.view, Qt.Key.Key_F2)
    pump()
    assert editor(page).text() == page.spec.column("y").edit_text(project(window).nodes[3][1])
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)
    pump()
    assert not page.view.has_editor
    click_cell(page, 3, "y")
    QTest.keyClicks(page.view, "7")
    pump()
    assert editor(page).text() == "7"
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)


def test_text_left_as_it_was_makes_no_edit(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    revision = window.session.revision
    double_click(page, 3, "x")
    QTest.keyClick(editor(page).line, Qt.Key.Key_Return)
    pump()
    assert window.session.revision == revision
    assert not page.view.has_editor


def test_escape_gives_up_the_editor_and_changes_nothing(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    was = project(window).nodes[3]
    edit_cell(page, 3, "x", "42", key=Qt.Key.Key_Escape)
    assert project(window).nodes[3] == was
    assert not page.view.has_editor


def test_a_choice_cell_offers_the_projects_choices_in_a_list(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    double_click(page, 7, "section")
    box = editor(page)
    assert box.choices() == list(project(window).sections)
    box.open_list()
    pump()
    assert box._list is not None
    assert [box._list.item(i).text() for i in range(box._list.count())] == list(
        project(window).sections)
    box._list.itemClicked.emit(box._list.item(1))
    pump()
    assert project(window).members[7].section == "CHS 114.3x6"
    assert shown(page, 7, "section") == "CHS 114.3x6"
    assert not page.view.has_editor


def test_the_releases_column_offers_its_labels(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    double_click(page, 7, "releases")
    assert editor(page).choices() == ["None", "Start", "End", "Both"]
    type_text(page, "Both")
    assert project(window).members[7].releases == "both"


def test_a_node_choice_is_typed_as_a_number(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    edit_cell(page, 12, "end", "14")
    assert project(window).members[12].end == 14
    assert status(window) == "Updated member 12."


def test_a_tick_is_toggled_by_a_click_and_by_space(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.view.scrollTo(cell(page, 7, "shear"))
    box = page.view.delegate.box(page.view.visualRect(cell(page, 7, "shear")))
    QTest.mouseClick(page.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                     box.center().toPoint())
    pump()
    assert project(window).members[7].shear is True
    assert cell(page, 7, "shear").data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
    page.view.setCurrentIndex(cell(page, 7, "shear"))
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_Space)
    pump()
    assert project(window).members[7].shear is False


def test_a_supports_ticks_are_the_dofs_it_holds_and_a_click_changes_one(bridge_window):
    window = bridge_window
    page = window.open_table("supports")
    key = page.model.key_at(0)
    row = page.spec.row(project(window), key)
    for dof in ("ux", "uy", "uz", "rx", "ry", "rz"):
        state = cell(page, key, dof).data(Qt.ItemDataRole.CheckStateRole)
        assert (state == Qt.CheckState.Checked) == bool(row[dof]), dof
    box = page.view.delegate.box(page.view.visualRect(cell(page, key, "rx")))
    QTest.mouseClick(page.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                     box.center().toPoint())
    pump()
    assert page.spec.row(project(window), key)["rx"] != row["rx"]
    assert status(window) == f"Updated support {key}."


def test_a_computed_column_is_not_editable(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.view.scrollTo(cell(page, 7, "length"))
    assert not page.model.flags(cell(page, 7, "length")) & Qt.ItemFlag.ItemIsEditable
    double_click(page, 7, "length")
    assert not page.view.has_editor


def test_tab_writes_the_cell_and_opens_the_next_editable_one(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    double_click(page, 12, "start")
    type_text(page, "12", key=Qt.Key.Key_Tab)
    current = page.view.currentIndex()
    assert (current.row(), page.spec.columns[current.column()].key) == (
        page.model.row_of(12), "end")  # the next editable one
    assert editor(page).text() == "13"
    assert editor(page).line.selectedText() == "13"
    # past the worked-out Length, to Section
    type_text(page, "13", key=Qt.Key.Key_Tab)
    assert page.spec.columns[page.view.currentIndex().column()].key == "section"
    # Shift+Tab goes back
    type_text(page, "CHS 168.3x8", key=Qt.Key.Key_Backtab)
    assert page.spec.columns[page.view.currentIndex().column()].key == "end"
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)


def test_tab_goes_on_to_the_next_row_from_the_last_editable_cell(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    double_click(page, 3, "z")
    type_text(page, "0", key=Qt.Key.Key_Tab)
    current = page.view.currentIndex()
    assert page.model.key_at(current.row()) == page.model.key_at(page.model.row_of(3) + 1)
    assert page.spec.columns[current.column()].key == "id"
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)


def test_a_refused_value_keeps_the_editor_the_text_the_ring_and_the_message(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    edit_cell(page, 12, "end", "99")
    box = editor(page)
    assert box.text() == "99"
    assert box.error == "Node 99 doesn't exist."
    assert project(window).members[12].end == 13
    assert page.chip.isVisible() and page.chip.message == "Node 99 doesn't exist."
    # the chip is under the cell
    rect = page.view.visualRect(cell(page, 12, "end"))
    top_left = page.view.viewport().mapTo(page, rect.bottomLeft())
    assert page.chip.y() + page.chip.PAD == top_left.y() + 1 + 3
    assert page.chip.x() + page.chip.PAD == top_left.x() + 2


def test_correcting_a_refused_value_clears_the_refusal_and_writes_it(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    edit_cell(page, 12, "end", "99")
    box = editor(page)
    QTest.keyClick(box.line, Qt.Key.Key_Backspace)  # typing clears it
    pump()
    assert box.error == "" and not page.chip.isVisible()
    type_text(page, "14")
    assert project(window).members[12].end == 14
    assert not page.view.has_editor and not page.chip.isVisible()


def test_escape_clears_a_refusal_and_its_chip(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    edit_cell(page, 12, "end", "99")
    assert page.chip.isVisible()
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)
    pump()
    assert not page.view.has_editor and not page.chip.isVisible()
    assert project(window).members[12].end == 13


def test_an_unreadable_number_is_refused_in_the_tk_apps_words(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    edit_cell(page, 3, "x", "abc")
    assert editor(page).error == "X must be a number, not 'abc'."
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)


def test_a_refused_tab_stays_where_it_is(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    double_click(page, 12, "start")
    type_text(page, "99", key=Qt.Key.Key_Tab)
    assert editor(page).error
    assert page.spec.columns[page.view.currentIndex().column()].key == "start"
    QTest.keyClick(editor(page).line, Qt.Key.Key_Escape)


def test_renaming_a_row_keeps_it_selected_under_its_new_key(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "x")
    assert window.selection == ("node", 3)
    edit_cell(page, 3, "id", "500")
    assert 500 in project(window).nodes and 3 not in project(window).nodes
    assert page.selected_keys() == [500]
    assert window.selection == ("node", 500)


def test_a_row_the_edit_moves_keeps_its_place_in_the_selection(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 7, "id")
    edit_cell(page, 7, "section", "CHS 114.3x6")
    assert page.selected_keys() == [7]
    assert window.selection == ("member", 7)


def test_the_editor_closes_if_the_rows_start_again_under_it(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    double_click(page, 3, "x")
    assert page.view.has_editor
    window.bridge.edit("t", lambda p: p.delete_member(next(iter(p.members))), "t")
    pump()
    window.bridge.edit("t", lambda p: p.add_node(900, (1.0, 1.0, 1.0)), "t")
    pump()
    assert not page.view.has_editor
    assert 900 in page.model.keys


# ---- paste and copy ---------------------------------------------------------------------------

def paste(page, text):
    QGuiApplication.clipboard().setText(text)
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    pump()


def test_paste_writes_tab_separated_cells_at_the_current_cell_as_one_edit(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "x")
    edits = []
    window.bridge.edited.connect(edits.append)
    paste(page, "1.25\t2.5\t3.75\n4\t5\t6\n")
    nodes = project(window).nodes
    assert nodes[3] == (1.25, 2.5, 3.75)
    nxt = page.model.key_at(page.model.row_of(3) + 1)
    assert nodes[nxt] == (4.0, 5.0, 6.0)
    assert status(window).startswith("Pasted into 2 rows of Nodes.")
    assert len(edits) == 1  # one edit


def test_paste_starts_at_the_current_cell_not_the_first(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "y")
    x = project(window).nodes[3][0]
    paste(page, "7\t8")
    assert project(window).nodes[3] == (x, 7.0, 8.0)


def test_paste_past_the_last_row_adds_new_rows(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    last = page.model.key_at(page.model.rowCount() - 1)
    click_cell(page, last, "id")
    nodes = len(project(window).nodes)
    paste(page, f"{last}\t0\t0\t0\n9001\t1\t2\t3\n9002\t4\t5\t6")
    assert len(project(window).nodes) == nodes + 2
    assert project(window).nodes[9001] == (1.0, 2.0, 3.0)
    assert project(window).nodes[9002] == (4.0, 5.0, 6.0)
    assert page.selected_keys()[-2:] == [9001, 9002] or 9001 in page.selected_keys()


def test_a_refused_paste_changes_nothing_and_says_which_cell_in_the_status_and_the_log(
        bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "x")
    was = dict(project(window).nodes)
    paste(page, "1\t2\t3\n4\t5\toops")
    assert project(window).nodes == was
    row = page.model.row_of(3) + 2  # the second line pasted, counted from 1
    assert status(window) == f"Row {row}, Z (m): Z must be a number, not 'oops'."
    assert status(window) in window.results_panel.log.toPlainText()


def test_a_paste_the_project_refuses_names_the_row(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 12, "start")
    was = project(window).members[12]
    paste(page, "99")
    assert project(window).members[12] == was
    assert status(window) == f"Row {page.model.row_of(12) + 1}: Node 99 doesn't exist."


def test_pasting_into_worked_out_columns_alone_is_refused_and_beside_others_skips_them(
        bridge_window):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 12, "length")
    paste(page, "5")
    assert status(window).startswith("Nothing was pasted: ")
    assert project(window).member_length(12) == pytest.approx(3.0)
    click_cell(page, 12, "end")
    paste(page, "14\t7\tCHS 168.3x8")
    assert project(window).members[12].end == 14
    assert "worked out from the rest of the row" in status(window)


def test_paste_past_the_last_column_is_refused(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "z")
    paste(page, "1\t2")
    assert "past the last column" in status(window)


def test_paste_works_on_the_rows_shown_when_filtered(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    change(window, "members", 47, releases="start")
    page.strip.filter.setText("None")  # every member but 47
    assert 47 not in page.model.keys
    click_cell(page, 46, "roll")
    paste(page, "10\n20")
    members = project(window).members
    assert (members[46].roll, members[47].roll, members[48].roll) == (10.0, 0.0, 20.0)


def test_copy_puts_the_selected_rows_on_the_clipboard_tab_separated(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 5, "id")
    click_cell(page, 7, "id", Qt.KeyboardModifier.ShiftModifier)
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    text = QGuiApplication.clipboard().text()
    lines = text.split("\n")
    assert len(lines) == 3
    assert lines[0].split("\t")[:3] == ["5", "5", "6"]
    assert len(lines[0].split("\t")) == len(page.spec.columns)
    # and it pastes back as it was: nothing changes
    revision = window.session.revision
    click_cell(page, 5, "id")
    paste(page, text)
    assert window.session.revision == revision


# ---- adding and deleting ----------------------------------------------------------------------

@pytest.mark.parametrize("name", [n for n in NAMES if n != "sections"])
def test_add_opens_the_new_form_for_that_kind(bridge_window, name):
    window = bridge_window
    page = window.open_table(name)
    page.strip.add.click()
    pump()
    assert window.new_form is not None
    assert window.new_form.kind == {
        "nodes": "node", "members": "member", "sections": "section", "materials": "material",
        "supports": "support", "node_loads": "node_load", "member_loads": "member_load"}[name]
    window.cancel_new()


def test_the_last_line_and_the_insert_key_add_too(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.foot.click()
    pump()
    assert window.new_form is not None and window.new_form.kind == "member"
    window.cancel_new()
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_Insert)
    assert window.new_form is not None
    window.cancel_new()


def test_the_sections_table_adds_with_the_section_dialog(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("sections")
    dialogs.answers += [("section", None), ("section", None), ("section", None)]
    page.strip.add.click()
    page.foot.click()
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_Insert)
    pump()
    assert dialogs.asked == [("section", None, None)] * 3 and window.new_form is None


def test_the_row_a_new_form_adds_is_selected_in_the_table(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    page.strip.add.click()
    pump()
    window.confirm_new()
    pump()
    new = max(project(window).nodes)
    assert window.selection == ("node", new)
    assert page.selected_keys() == [new]
    assert page.model.row_of(new) == page.model.rowCount() - 1


def test_delete_asks_first_and_deletes_the_selected_rows_as_one_edit(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 20, "id")
    click_cell(page, 22, "id", Qt.KeyboardModifier.ControlModifier)
    assert sorted(page.selected_keys()) == [20, 22]
    dialogs.answers.append(("confirm", False))
    page.strip.delete.click()
    pump()
    assert 20 in project(window).members
    assert dialogs.asked[-1][0] == "confirm"
    dialogs.answers.append(("confirm", True))
    page.strip.delete.click()
    pump()
    assert 20 not in project(window).members and 22 not in project(window).members
    assert status(window).startswith("Deleted members 20 and 22")
    assert page.rows == 129


def test_the_delete_key_deletes_through_the_same_question(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 20, "id")
    page.view.setFocus()
    dialogs.answers.append(("confirm", True))
    QTest.keyClick(page.view, Qt.Key.Key_Delete)
    pump()
    assert 20 not in project(window).members
    assert "Delete member 20" in dialogs.asked[-1][2]


def test_deleting_a_node_row_says_what_goes_with_it(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("nodes")
    click_cell(page, 3, "id")
    dialogs.answers.append(("confirm", False))
    page.strip.delete.click()
    assert "members" in dialogs.asked[-1][2] and "Delete node 3" in dialogs.asked[-1][2]


def test_deleting_support_rows_deletes_the_supports_not_the_nodes(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("supports")
    keys = list(project(window).supports)
    nodes = len(project(window).nodes)
    click_cell(page, keys[0], "node")
    click_cell(page, keys[1], "node", Qt.KeyboardModifier.ControlModifier)
    dialogs.answers.append(("confirm", True))
    page.strip.delete.click()
    pump()
    assert keys[0] not in project(window).supports and keys[1] not in project(window).supports
    assert len(project(window).nodes) == nodes
    assert keys[2] in project(window).supports


def test_delete_with_no_row_selected_says_so(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    page.strip.delete.click()
    assert status(window) == "Select a row in the table to delete it."


def test_deleting_a_section_in_use_is_refused_in_the_status_bar(bridge_window):
    window = bridge_window
    page = window.open_table("sections")
    click_cell(page, "CHS 168.3x8", "name")
    page.strip.delete.click()
    pump()
    assert "CHS 168.3x8" in status(window)
    assert "CHS 168.3x8" in project(window).sections


# ---- the selection ----------------------------------------------------------------------------

@pytest.mark.parametrize("name", NAMES)
def test_selecting_a_row_selects_it_in_the_view_properties_and_the_status_bar(
        bridge_window, name):
    window = bridge_window
    with_rows(window, name)
    page = window.open_table(name)
    key = page.model.key_at(1 if page.rows > 1 else 0)
    click_cell(page, key, page.spec.key_column)
    mark = page.spec.selection(project(window), [key]).highlight
    assert window.view.selection == mark or window.view.selection == (mark[0], mark[1])
    assert window.selection is not None
    assert window.properties_panel.body is not None
    expected = {"nodes": "1 node selected", "members": "1 member selected",
                "supports": "1 node selected", "node_loads": "1 node selected",
                "member_loads": "1 member selected"}
    if name in expected:
        assert window.selected.text() == expected[name]
    else:
        assert window.selected.text().endswith("selected") or window.selected.text() == ""


def test_several_rows_are_selected_as_many_in_the_view_and_counted(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    click_cell(page, 5, "id")
    click_cell(page, 8, "id", Qt.KeyboardModifier.ShiftModifier)
    assert window.selection == ("many", tuple(("member", k) for k in (5, 6, 7, 8)))
    assert window.selected.text() == "4 members selected"
    assert window.view.selection == ("members", (5, 6, 7, 8))
    page2 = window.open_table("nodes")
    click_cell(page2, 2, "id")
    click_cell(page2, 4, "id", Qt.KeyboardModifier.ControlModifier)
    assert window.selection == ("many", (("node", 2), ("node", 4)))
    assert window.selected.text() == "2 nodes selected"


def test_selecting_rows_of_sections_marks_the_members_that_use_them(bridge_window):
    window = bridge_window
    page = window.open_table("sections")
    click_cell(page, "CHS 114.3x6", "name")
    users = tuple(sorted(k for k, m in project(window).members.items()
                         if m.section == "CHS 114.3x6"))
    assert window.selection == ("section", "CHS 114.3x6")
    assert window.view.selection == ("members", users)
    both = window.open_table("materials")
    click_cell(both, "S355", "name")
    assert window.selection == ("material", "S355")
    assert len(window.view.selection[1]) == 131


def test_several_sections_mark_the_members_using_any(bridge_window):
    window = bridge_window
    page = window.open_table("sections")
    click_cell(page, "CHS 168.3x8", "name")
    click_cell(page, "CHS 114.3x6", "name", Qt.KeyboardModifier.ControlModifier)
    users = tuple(sorted(k for k, m in project(window).members.items()
                         if m.section in ("CHS 168.3x8", "CHS 114.3x6")))
    assert window.view.selection == ("members", users)


def test_a_selection_made_elsewhere_selects_its_rows_in_every_open_table_and_scrolls(
        bridge_window):
    window = bridge_window
    members = window.open_table("members")
    nodes = window.open_table("nodes")
    window.select(("member", 90))
    pump()
    assert members.selected_keys() == [90]
    assert nodes.selected_keys() == []
    row = members.model.row_of(90)
    first = members.view.rowAt(0)
    assert first <= row <= members.view.rowAt(members.view.viewport().height() - 1)
    window.select(("node", 40))
    pump()
    assert nodes.selected_keys() == [40] and members.selected_keys() == []
    window.select(("many", (("node", 3), ("node", 7))))
    pump()
    assert nodes.selected_keys() == [3, 7]
    window.select(None)
    pump()
    assert nodes.selected_keys() == []


def test_the_browser_and_the_3d_view_select_table_rows_too(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    window._picked(("member", 33))
    pump()
    assert page.selected_keys() == [33]
    window._browser_selected(("member", 12))
    assert page.selected_keys() == [12]


def test_loads_and_supports_rows_follow_the_selection(bridge_window):
    window = bridge_window
    supports = window.open_table("supports")
    loads = window.open_table("node_loads")
    keys = list(project(window).supports)
    window.select(("node", keys[0]))
    assert supports.selected_keys() == [keys[0]]
    assert loads.selected_keys() == (
        [(1, keys[0])] if keys[0] in project(window).node_loads else [])
    window.select(("node", max(project(window).nodes)))
    assert supports.selected_keys() == [] or max(project(window).nodes) in keys


# ---- while an analysis runs -------------------------------------------------------------------

@pytest.fixture
def running(window):
    window.jobs.runner = ManualRunner()
    window.new_example("Footbridge 36 m")
    return window


def test_nothing_in_a_table_can_change_while_an_analysis_runs(running):
    window = running
    members = window.open_table("members")
    window.run_analysis()
    assert window.jobs.running
    assert not members.model.editable
    assert not members.strip.add.isEnabled() and not members.strip.delete.isEnabled()
    assert not members.foot.isEnabled()
    was = project(window).members[7].end
    double_click(members, 7, "end")
    assert not members.view.has_editor
    assert status(window) == "Wait for the analysis to finish."
    # a tick can't be ticked
    box = members.view.delegate.box(members.view.visualRect(cell(members, 7, "shear")))
    QTest.mouseClick(members.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                     box.center().toPoint())
    assert project(window).members[7].shear is False
    window.status("")
    paste(members, "99")
    assert status(window) == "Wait for the analysis to finish."
    assert project(window).members[7].end == was
    # the rows can still be selected
    click_cell(members, 9, "id")
    assert window.selection == ("member", 9)
    # and a table opened now is read-only too
    nodes = window.open_table("nodes")
    assert not nodes.model.editable


def test_a_table_is_editable_again_once_the_analysis_has_ended(open_window, qtbot):
    from .null_viewport import NullViewport

    window = open_window(NullViewport)
    window.new_example("Portal frame (2D)")
    page = window.open_table("nodes")
    window.run_analysis()
    qtbot.waitUntil(lambda: not window.jobs.running, timeout=30000)
    assert page.model.editable and page.strip.add.isEnabled()


# ---- staying current --------------------------------------------------------------------------

def test_an_edit_in_properties_refreshes_the_open_table_at_once(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    window.select(("member", 7))
    window.properties_panel.fieldCommitted.emit("members.section", "CHS 114.3x6")
    assert shown(page, 7, "section") == "CHS 114.3x6"
    assert page.selected_keys() == [7]


def test_an_edit_from_the_ribbon_adds_and_removes_rows_in_the_open_table(bridge_window,
                                                                         dialogs):
    window = bridge_window
    page = window.open_table("nodes")
    window.add_part("node")
    window.confirm_new()
    assert page.rows == 51 and page.strip.count_text() == "51 nodes"
    window.select(("node", max(project(window).nodes)))
    dialogs.answers.append(("confirm", True))
    window.delete_selected()
    assert page.rows == 50


def test_a_paste_or_cell_edit_updates_the_other_tables_that_show_the_row(bridge_window):
    window = bridge_window
    members = window.open_table("members")
    nodes = window.open_table("nodes")
    edit_cell(nodes, 3, "z", "2")
    assert shown(nodes, 3, "z") == "2"
    # a node moved makes its members' lengths change in the Members table
    assert project(window).member_length(3) != 3.0
    expected = project(window).member_length(3)
    assert shown(members, 3, "length") == members.spec.column("length").show(expected)


def test_changing_the_units_changes_the_headings_and_the_values(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    assert page.model.headerData(1, Qt.Orientation.Horizontal) == "X (m)"
    window.set_units("US · kip, ft")
    pump()
    assert page.model.headerData(1, Qt.Orientation.Horizontal) == "X (ft)"
    key = page.model.key_at(1)
    x = project(window).nodes[key][0]
    assert shown(page, key, "x") == page.spec.column("x").show(x)
    assert shown(page, key, "x") != specs.NodesSpec().column("x").header


def test_another_project_keeps_the_tabs_open_showing_its_rows(bridge_window):
    window = bridge_window
    members = window.open_table("members")
    nodes = window.open_table("nodes")
    window.new_example("Portal frame (2D)")
    pump()
    assert titles(window)[-2:] == ["Members", "Nodes"]
    assert members.rows == len(project(window).members) != 131
    assert nodes.rows == len(project(window).nodes)
    assert members.selected_keys() == []
    window.new()
    pump()
    assert members.rows == 0 and members.strip.count_text() == "0 members"


def test_a_new_project_clears_the_table_selection(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    window.select(("member", 4))
    assert page.selected_keys() == [4]
    window.new_example("Portal frame (2D)")
    assert page.selected_keys() == []


def test_saving_and_reopening_keeps_what_a_table_edited(bridge_window, tmp_path):
    window = bridge_window
    page = window.open_table("nodes")
    edit_cell(page, 3, "z", "4.5")
    path = tmp_path / "t.json"
    window.session.save_as(path)
    window.new()
    assert page.rows == 0
    window.open(path)
    pump()
    assert page.rows == 50 and shown(page, 3, "z") == "4.5"


def test_selecting_in_the_table_while_a_refused_editor_is_open_lets_it_go(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    edit_cell(page, 12, "end", "99")
    assert page.view.has_editor
    click_cell(page, 14, "id")
    assert not page.view.has_editor
    assert window.selection == ("member", 14)
    assert project(window).members[12].end == 13


def test_the_window_commits_a_cell_being_typed_before_run(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    double_click(page, 3, "z")
    box = editor(page)
    box.line.selectAll()
    QTest.keyClicks(box.line, "2.25")
    assert window._commit_field()
    assert project(window).nodes[3][2] == 2.25
    assert not page.view.has_editor


def test_blocked_is_a_distinct_answer():
    assert BLOCKED is not None and BLOCKED is not True


# ---- the fixes of the behaviour review ----------------------------------------------------------

def test_a_choice_list_opens_again_after_a_pick_the_project_refuses(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    key = page.model.key_at(3)
    member = project(window).members[key]
    double_click(page, key, "end")
    box = editor(page)
    QTest.keyClick(box.line, Qt.Key.Key_F4)
    pump()
    box._list._take(str(member.start))  # a pick: "A member needs two different nodes."
    pump(5)
    assert page.view.has_editor and box.error
    assert box._list is None and not box._popup_open
    QTest.keyClick(box.line, Qt.Key.Key_F4)
    pump()
    assert box._list is not None and box._list.isVisible()


def test_a_choice_list_dismissed_opens_again_and_a_node_typed_after_it_is_written(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    key = page.model.key_at(3)
    member = project(window).members[key]
    other = next(n for n in project(window).nodes if n not in (member.start, member.end))
    double_click(page, key, "end")
    box = editor(page)
    QTest.keyClick(box.line, Qt.Key.Key_F4)
    pump()
    box._list.close()  # as a click outside it does: hides it
    pump(5)
    assert box._list is None and not box._popup_open
    QTest.keyClick(box.line, Qt.Key.Key_F4)
    pump()
    assert box._list.isVisible()
    box._list.close()
    pump(5)
    box.line.selectAll()
    QTest.keyClicks(box.line, str(other))
    window.browser_panel.tree.setFocus(Qt.FocusReason.MouseFocusReason)  # the keyboard leaves
    pump(5)
    assert not page.view.has_editor
    assert project(window).members[key].end == other


def test_escape_in_the_open_choice_list_closes_it_and_leaves_the_editor(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    key = page.model.key_at(3)
    double_click(page, key, "end")
    box = editor(page)
    QTest.keyClick(box.line, Qt.Key.Key_F4)
    pump()
    assert box._list.isVisible()
    QTest.keyClick(box._list, Qt.Key.Key_Escape)
    pump(5)
    assert box._list is None and not box._popup_open
    assert page.view.has_editor


def tick(page, key, column):
    view = page.view
    box = view.delegate.box(view.visualRect(cell(page, key, column)))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0),
                     box.center().toPoint())
    pump()


def test_a_refused_tick_says_why_in_the_status_bar_and_the_log(bridge_window):
    window = bridge_window
    page = window.open_table("supports")
    holds = project(window).supports[13]
    assert len(holds) == 2  # uy and uz
    tick(page, 13, holds[0])
    window.status("")
    why = "Tick at least one direction for the support to hold."
    tick(page, 13, holds[1])
    assert project(window).supports[13] == holds[1:]
    assert status(window) == why
    assert why in window.results_panel.log.toPlainText()
    window.status("")
    page.view.setCurrentIndex(cell(page, 13, holds[1]))
    page.view.setFocus()
    QTest.keyClick(page.view, Qt.Key.Key_Space)
    pump()
    assert status(window) == why


def test_a_table_opens_in_a_bottom_panel_that_view_hid(bridge_window, qtbot):
    window = bridge_window
    window.show_panel("bottom", False)
    pump()
    assert not window.bottom.isVisible()
    window.tables_menu.actions()[1].trigger()
    pump()
    assert window.bottom.isVisible()
    assert window.results_panel.current_model_title() == "Members"
    window.show_panel("bottom", False)
    pump()
    tree = window.browser_panel.tree
    tree.expandAll()
    pump()
    from .test_browser import click
    click(qtbot, window, ("part", "Sections"), double=True)
    pump()
    assert window.bottom.isVisible()
    assert window.results_panel.current_model_title() == "Sections"


def test_enter_in_a_multi_row_selection_keeps_the_current_cell_and_the_scroll(bridge_window):
    window = bridge_window
    page = window.open_table("members")
    view, keys = page.view, page.model.keys
    click_cell(page, keys[2], "roll")
    click_cell(page, keys[120], "roll", Qt.KeyboardModifier.ShiftModifier)
    view.setFocus()
    scrolled, current = view.verticalScrollBar().value(), view.currentIndex().row()
    assert current == 120
    QTest.keyClick(view, Qt.Key.Key_F2)
    pump()
    box = editor(page)
    box.line.selectAll()
    QTest.keyClicks(box.line, "2")
    QTest.keyClick(box.line, Qt.Key.Key_Return)
    pump()
    assert project(window).members[keys[120]].roll == 2.0
    assert len(page.selected_keys()) == 119
    assert view.currentIndex().row() == current
    assert view.verticalScrollBar().value() == scrolled
    QTest.keyClick(view, Qt.Key.Key_Down)
    pump()
    assert page.selected_keys() == [keys[current + 1]]


def test_typed_text_in_a_cell_keeps_its_meaning_when_the_units_change(bridge_window):
    window = bridge_window
    page = window.open_table("nodes")
    key = page.model.key_at(1)
    double_click(page, key, "x")
    box = editor(page)
    box.line.selectAll()
    QTest.keyClicks(box.line, "10")  # 10 m, not yet entered
    window.set_units("US · kip, ft")
    pump(5)
    assert page.view.has_editor
    assert float(editor(page).text()) == pytest.approx(10 / 0.3048, rel=1e-6)
    QTest.keyClick(editor(page).line, Qt.Key.Key_Return)
    pump()
    assert project(window).nodes[key][0] == pytest.approx(10.0)


def test_several_selected_sections_stay_selected_through_an_edit_elsewhere(bridge_window):
    window = bridge_window
    page = window.open_table("sections")
    keys = page.model.keys
    click_cell(page, keys[0], "name")
    click_cell(page, keys[1], "name", Qt.KeyboardModifier.ControlModifier)
    assert sorted(page.selected_keys()) == sorted(keys[:2])
    marked = window.view.selection
    node = next(iter(project(window).nodes))
    change(window, "nodes", node, x=project(window).nodes[node][0] + 1.0)
    pump()
    assert sorted(page.selected_keys()) == sorted(keys[:2])
    assert window.view.selection == marked


def test_deleting_several_supports_names_where_they_are(bridge_window, dialogs):
    window = bridge_window
    page = window.open_table("supports")
    keys = page.model.keys
    click_cell(page, keys[0], "node")
    click_cell(page, keys[1], "node", Qt.KeyboardModifier.ControlModifier)
    dialogs.answers.append(("confirm", False))
    page.strip.delete.click()
    pump()
    _kind, title, text = dialogs.asked[-1][:3]
    assert title == "Delete supports"
    assert text == f"Delete the supports at nodes {keys[0]} and {keys[1]}?"


def test_double_clicking_a_group_row_opens_its_table_and_leaves_it_folded_as_it_was(
        bridge_window, qtbot):
    from .test_browser import click, index_of, tree_of
    window = bridge_window
    tree = tree_of(window)
    pump()
    for key in (("group", "Members"), ("part", "Sections")):
        was = tree.isExpanded(index_of(window, key))
        click(qtbot, window, key, double=True)
        pump()
        assert tree.isExpanded(index_of(window, key)) == was, key


# ---- several load cases -------------------------------------------------------------------------

@pytest.fixture
def cased(window, qtbot):
    """The portal frame with its loads in three load cases: 1 its own weight, 2 a floor load,
    also at node 2, and 3 a wind, at nodes 2, 1 and 3."""
    frame_ = frame()
    frame_.add_node_load(2, NodeLoad(fz=-5e3), case=2)
    for node in (1, 3):
        frame_.add_node_load(node, NodeLoad(fx=1e3), case=3)
    window.session.load(frame_)
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def headings(page):
    return [page.model.headerData(i, Qt.Orientation.Horizontal)
            for i in range(page.model.columnCount())]


def test_a_table_of_loads_has_the_case_column_while_there_are_several(cased):
    page = cased.open_table("node_loads")
    assert headings(page)[:3] == ["Case", "Node", "Fx (kN)"]
    assert page.model.keys == [(2, 2), (3, 2), (3, 1), (3, 3)]
    assert [shown(page, key, "case") for key in page.model.keys] == [
        "Floor 5 kN/m²", "Wind", "Wind", "Wind"]
    click_cell(page, (3, 1), "fx")

    def fits():
        return sum(page.view.columnWidth(i) for i in range(page.model.columnCount())) == max(
            660, page.view.viewport().width())

    assert fits()
    cased.bridge.edit("Delete", lambda p: [p.delete_load_case(lid) for lid in (1, 2)], "Gone.")
    pump()
    assert headings(page)[:2] == ["Node", "Fx (kN)"] and page.model.keys == [
        (3, 2), (3, 1), (3, 3)]
    assert page.selected_keys() == [(3, 1)] and fits()
    assert page.view.currentIndex().column() == column_of(page, "fx")  # the same cell
    cased.undo()
    pump()
    assert headings(page)[0] == "Case" and page.rows == 4 and fits()


def test_a_load_goes_to_the_load_case_chosen_in_its_cell_and_stays_selected(cased):
    page = cased.open_table("node_loads")
    double_click(page, (3, 1), "case")
    assert editor(page).choices() == ["Self-weight", "Floor 5 kN/m²", "Wind"]
    type_text(page, "Floor 5 kN/m²")
    assert project(cased).loads_on("node", 1) == {2: NodeLoad(fx=1e3)}
    assert page.selected_keys() == [(2, 1)] and cased.selection == ("node_load", (2, 1))
    assert status(cased).startswith("Updated point load at node 1 in Floor 5 kN/m².")
    edit_cell(page, (3, 2), "case", "Floor 5 kN/m²")  # node 2 has a load there
    assert editor(page).error == "Node 2 already has a load in Floor 5 kN/m²."
    assert set(project(cased).loads_on("node", 2)) == {2, 3}


def test_the_rows_selected_stay_the_ones_selected_whatever_else_loads_their_nodes(cased, dialogs):
    page = cased.open_table("node_loads")
    click_cell(page, (3, 2), "node")
    click_cell(page, (3, 3), "node", Qt.KeyboardModifier.ControlModifier)
    assert cased.selection == ("many", (("node", 2), ("node", 3)))
    change(cased, "nodes", 4, x=7.0)  # an edit elsewhere
    pump()
    assert page.selected_keys() == [(3, 2), (3, 3)]
    dialogs.answers.append(("confirm", True))
    page.strip.delete.click()
    pump()
    assert dialogs.asked[-1][2] == "Delete the point loads at nodes 2 and 3 in Wind?"
    assert page.model.keys == [(2, 2), (3, 1)]
    cased.undo()
    # two loads of one node are that node, which selects all its loads when it is selected itself
    click_cell(page, (2, 2), "node")
    click_cell(page, (3, 2), "node", Qt.KeyboardModifier.ControlModifier)
    assert cased.selection == ("node", 2)
    cased.select(None)
    assert page.selected_keys() == []
    cased.select(("node", 2))
    assert page.selected_keys() == [(2, 2), (3, 2)]


def test_the_filter_finds_loads_by_their_load_case_as_it_is_called_now(cased):
    page = cased.open_table("node_loads")
    page.strip.filter.setText("wind")
    assert page.model.keys == [(3, 2), (3, 1), (3, 3)]

    def rename(project):
        project.load_cases[3].name = "Gale"

    cased.bridge.edit("Change", rename, "Changed.")
    pump()
    assert page.model.keys == []
    page.strip.filter.setText("gale")
    assert page.model.keys == [(3, 2), (3, 1), (3, 3)]


def test_a_new_load_goes_into_the_load_case_its_form_says(cased):
    from .test_editing_window import choose, field, type_into

    page = cased.open_table("node_loads")
    cased.select(("node", 4))
    page.strip.add.click()
    pump()
    assert field(cased, "node_loads.case").text() == "Self-weight"
    choose(cased, "node_loads.case", "Wind")
    type_into(field(cased, "node_loads.fz"), "-2", key=Qt.Key.Key_Return)
    pump()
    assert project(cased).loads_on("node", 4) == {3: NodeLoad(fz=-2e3)}
    assert cased.selection == ("node_load", (3, 4)) and page.selected_keys() == [(3, 4)]


# ---- a value that Flexus works out until one is typed ------------------------------------------

@pytest.fixture
def graded(bridge_window):
    """The Materials table of the footbridge, its material of grade S355."""
    name = next(iter(project(bridge_window).materials))
    change(bridge_window, "materials", name, grade="S355")
    page = bridge_window.open_table("materials")
    pump()
    return bridge_window, page, name


def inks(page, row_key, column_key):
    """The colours of the pixels of a cell as it is drawn, by how many there are."""
    page.view.scrollTo(cell(page, row_key, column_key))
    pump()
    picture = page.view.viewport().grab(
        page.view.visualRect(cell(page, row_key, column_key))).toImage()
    assert not picture.isNull(), "the cell isn't shown"
    found = {}
    for y in range(picture.height()):
        for x in range(picture.width()):
            colour = picture.pixelColor(x, y).name()
            found[colour] = found.get(colour, 0) + 1
    return found


def test_a_grades_strengths_are_faint_until_one_is_typed(graded):
    window, page, name = graded
    look = window.look
    faint, text = (look.color(token).name() for token in ("faint", "text"))
    assert [shown(page, name, key) for key in ("grade", "fy", "fu")] == ["S355", "355", "490"]
    page.view.clearSelection()
    drawn = inks(page, name, "fy")
    assert faint in drawn and text not in drawn
    # Its editor starts blank, saying what a blank one has.
    double_click(page, name, "fy")
    line = editor(page).line
    assert (line.text(), line.placeholderText()) == ("", "355")
    QTest.keyClick(line, Qt.Key.Key_Return)
    pump()
    assert project(window).materials[name].strengths == ()
    edit_cell(page, name, "fy", "345")
    assert project(window).materials[name].strengths == ((None, 345e6, 490e6),)
    assert [shown(page, name, key) for key in ("fy", "fu")] == ["345", "490"]
    page.view.clearSelection()
    drawn = inks(page, name, "fy")
    assert text in drawn and faint not in drawn
    # Cleared, it is the grade's again.
    double_click(page, name, "fy")
    assert editor(page).line.text() == "345"
    for key in (Qt.Key.Key_Delete, Qt.Key.Key_Return):  # the text starts selected
        QTest.keyClick(editor(page).line, key)
    pump()
    assert project(window).materials[name].strengths == ()
    assert shown(page, name, "fy") == "355"


def test_the_placeholder_of_an_open_editor_follows_the_units(graded):
    window, page, name = graded
    double_click(page, name, "fy")
    window.set_units("US · kip, ft")
    pump()
    assert editor(page).line.placeholderText() == "51.49"


def test_a_cell_that_cant_be_typed_in_says_why_as_a_tip_and_tab_passes_it(graded):
    window, page, name = graded
    window.session.edit("Type strengths", lambda p: p.update_material(name, name, replace(
        p.materials[name], strengths=((0.016, 355e6, 470e6), (0.04, 345e6, 470e6)))))
    pump()
    index = cell(page, name, "fy")
    assert index.data() == "355"  # of parts as thick as the example's
    assert index.data(Qt.ItemDataRole.ToolTipRole) == (
        "Its strengths are typed by thickness. Change them in Properties.")
    assert not index.flags() & Qt.ItemFlag.ItemIsEditable
    double_click(page, name, "fy")
    assert not page.view.has_editor
    assert cell(page, name, "E").data(Qt.ItemDataRole.ToolTipRole) is None
    edit_cell(page, name, "grade", "S275", key=Qt.Key.Key_Tab)  # which has its own strengths
    assert project(window).materials[name].strengths == ()
    assert editor(page).column.key == "fy"


def test_a_value_to_look_at_is_marked_in_the_warning_colour(graded):
    window, page, name = graded
    window.session.edit("Type strengths", lambda p: p.update_material(name, name, replace(
        p.materials[name], strengths=((0.004, 355e6, 470e6),))))
    pump()
    page.view.clearSelection()
    assert shown(page, name, "fy") == "–"  # none is for parts as thick as the example's
    drawn = inks(page, name, "fy")
    assert drawn.get(window.look.color("warning").name(), 0) > 5


def test_a_row_with_worked_out_values_is_copied_and_pasted_back_unchanged(graded):
    window, page, name = graded
    click_cell(page, name, "name")
    page.view.copy()
    copied = QGuiApplication.clipboard().text().split("\t")
    assert copied[-3:] == ["S355", "355", "490"]
    before = window.session.revision
    paste(page, "\t".join(copied))
    assert window.session.revision == before
    # The filter finds a value that is worked out too.
    page.model.set_filter("490")
    assert page.model.keys == [name]
    page.model.set_filter("491")
    assert page.model.keys == []

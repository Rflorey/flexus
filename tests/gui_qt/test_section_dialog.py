"""The Section dialog (flexus.gui.qt.sectiondialog), the ways into it, and Properties'
SECTION block."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import sectioncalc as calc
from flexus.core import units
from flexus.core.model.project import SectionDef
from flexus.core.sections import catalogues
from flexus.gui.qt.chrome import DialogButton
from flexus.gui.qt.properties import SectionBlock
from flexus.gui.qt.sectiondialog import SectionDialog

from .test_browser import index_of, tree_of


def pump(count=3):
    for _ in range(count):
        QApplication.processEvents()


@pytest.fixture
def portal(window):
    window.new_example("Portal frame (2D)")
    return window


@pytest.fixture
def made(portal, qtbot):
    """made(old=None): the dialog over the window, as the window opens it, shown."""
    def open_dialog(old=None):
        definition = None if old is None else portal.session.project.sections[old]
        dialog = SectionDialog(portal, old, definition,
                               lambda name, d: portal._commit_section(old, name, d))
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog

    return open_dialog


@pytest.fixture
def opened(portal, qtbot, monkeypatch):
    """The dialogs the window's ways in open, made but not run."""
    found = []

    def section(old=None, definition=None, commit=None):
        dialog = SectionDialog(portal, old, definition, commit)
        qtbot.addWidget(dialog)
        found.append(dialog)
        return False

    monkeypatch.setattr(portal.dialogs, "section", section)
    return found


def rows(dialog):
    return {calc.plain(label): value for column in dialog.preview.columns
            for label, value, _unit in column}


def type_in(dialog, shape, key, text):
    field = dialog.fields[shape, key]
    field.selectAll()
    QTest.keyClicks(field, text) if text else QTest.keyClick(field, Qt.Key.Key_Delete)


def search(dialog, text):
    dialog.search.clear()
    QTest.keyClicks(dialog.search, text)


# ---- the catalogue ------------------------------------------------------------------------

def test_it_opens_on_the_catalogues_ipe_300(made):
    dialog = made()
    assert dialog.windowTitle() == "New section"
    assert dialog.add_button.text() == "Add section" and dialog.add_button.isEnabled()
    assert (dialog.standards.value, dialog.families.currentText()) == ("EN", "IPE")
    assert dialog.sizes.rows[dialog.sizes.current][0] == "IPE 300"
    assert dialog.sizes.current - dialog.sizes.first == 2  # third of the six, as drawn
    assert dialog.name_field.text() == "IPE 300" and rows(dialog)["Iz"]


def test_choosing_a_standard_family_and_size_fills_the_name_and_properties(made, qtbot):
    dialog = made()
    search(dialog, "IPE 4")
    assert dialog.sizes.rows[dialog.sizes.current][0] == "IPE 400"
    assert dialog.name_field.text() == "IPE 400"
    assert len(dialog.sizes.rows) == 18  # the search hides nothing
    search(dialog, "HEB 20")
    assert dialog.families.currentText() == "HEB" and dialog.name_field.text() == "HEB 200"
    dialog.families.setCurrentText("UPN")
    assert dialog.name_field.text().startswith("UPN ")
    mass = rows(dialog)["Mass"]
    dialog.sizes.setFocus()
    QTest.keyClick(dialog.sizes, Qt.Key.Key_Down)
    assert rows(dialog)["Mass"] != mass
    box = dialog.sizes.row_box(dialog.sizes.current + 1)
    qtbot.mouseClick(dialog.sizes, Qt.MouseButton.LeftButton, pos=box.center().toPoint())
    assert dialog.name_field.text() == dialog.sizes.rows[dialog.sizes.current][0]
    qtbot.mouseClick(dialog.standards, Qt.MouseButton.LeftButton,
                     pos=dialog.standards.segment(1).center().toPoint())
    assert dialog.standards.value == "AISC" and dialog.families.currentText() == "W"
    assert dialog.name_field.text().startswith("W")
    search(dialog, "W14x22")
    assert dialog.name_field.text() == "W14x22"
    dialog.search.setFocus()
    QTest.keyClick(dialog.search, Qt.Key.Key_Return)
    assert dialog.isVisible()  # Enter in the search adds nothing


def test_a_name_the_person_typed_is_kept(made):
    dialog = made()
    dialog.name_field.clear()
    QTest.keyClicks(dialog.name_field, "Deck beam")
    search(dialog, "IPE 4")
    assert dialog.name_field.text() == "Deck beam"


# ---- the shapes ----------------------------------------------------------------------------

@pytest.mark.parametrize("shape", [key for key, *_ in calc.SHAPES[1:]])
def test_each_shape_has_its_fields_and_properties(made, shape):
    dialog = made()
    dialog.show_page("angle" if shape == "rectangle" else "rectangle")
    dialog.items[shape].click()
    assert dialog.page == shape and dialog.items[shape].current
    shown = [key for (owner, key), field in dialog.fields.items() if field.isVisible()]
    assert shown == [key for key, _label in calc.FIELDS.get(shape, ())]
    assert dialog.outline.isVisible() == (shape == "outline")
    assert dialog.definition.shape == shape and dialog.add_button.isEnabled()
    assert rows(dialog)["A"] and dialog.name_field.text() == calc.name_for(dialog.definition)


def test_the_properties_follow_the_typing(made):
    dialog = made()
    dialog.show_page("rectangle")
    type_in(dialog, "rectangle", "b", "100")
    type_in(dialog, "rectangle", "h", "300")
    assert rows(dialog)["A"] == units.fmt(units.to_display("area", 0.03), 4)
    assert dialog.name_field.text() == "Rectangle 100 × 300"


def test_a_size_that_makes_no_section_says_why_and_greys_the_last_good_one(made):
    dialog = made()
    dialog.show_page("pipe")
    good = dialog.preview.definition
    type_in(dialog, "pipe", "t", "90")
    assert dialog.error == "The wall thickness must be less than half the outer diameter."
    assert dialog.fields["pipe", "t"].error and not dialog.add_button.isEnabled()
    assert dialog.preview.stale and dialog.preview.definition.params["t"] != 0.09
    assert good is not None and dialog.messages()[1] == dialog.error
    type_in(dialog, "pipe", "t", "")
    assert dialog.error == "Wall thickness t is required."
    type_in(dialog, "pipe", "t", "ten")
    assert "must be a number" in dialog.error
    type_in(dialog, "pipe", "t", "5")
    assert not dialog.error and not dialog.preview.stale and dialog.add_button.isEnabled()


def test_a_catalogue_size_can_be_changed_as_a_shape(made):
    dialog = made()
    search(dialog, "IPE 2")
    dialog.show_page("i")
    assert dialog.fields["i", "h"].text() == "200" and dialog.definition.size is None
    assert dialog.definition.params == catalogues.lookup("IPE 200").params


# ---- the custom outline -----------------------------------------------------------------------

def test_an_outline_is_typed_and_says_what_is_wrong(made, qtbot):
    dialog = made()
    dialog.show_page("outline")
    dialog.outline.setPlainText("0, 0\n100, 0\n100, 50\n0, 50\n\n20, 10\n80, 10\n80, 40")
    qtbot.waitUntil(lambda: not dialog.debounce.isActive(), timeout=2000)
    assert [len(r) for r in dialog.definition.params["rings"]] == [4, 3]
    dialog.outline.setPlainText("0, 0\nhello")
    qtbot.waitUntil(lambda: not dialog.debounce.isActive(), timeout=2000)
    assert dialog.error.startswith("Line 2") and dialog.outline.error
    assert not dialog.add_button.isEnabled() and dialog.preview.stale


def test_read_dxf_fills_the_outline(made, tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 4
    drawing.modelspace().add_lwpolyline([(0, 0), (80, 0), (80, 40), (0, 40)], close=True)
    path = tmp_path / "plate.dxf"
    drawing.saveas(path)
    dialog = made()
    dialog.show_page("outline")
    dialog.choose_dxf = lambda: str(path)
    dialog.dxf.click()
    assert dialog.outline.toPlainText() == "0, 0\n80, 0\n80, 40\n0, 40"
    assert dialog.definition.params["rings"][0][2] == pytest.approx((0.08, 0.04))
    dialog.choose_dxf = lambda: str(tmp_path / "missing.dxf")
    dialog.dxf.click()
    assert dialog.error and not dialog.add_button.isEnabled()


def test_read_dxf_is_off_without_the_files_extra_and_says_why(made, monkeypatch):
    monkeypatch.setattr(calc, "dxf_refusal", lambda: "Reading DXF drawings needs ezdxf.")
    dialog = made()
    dialog.show_page("outline")
    assert not dialog.dxf.isEnabled() and "ezdxf" in dialog.messages()[0]


# ---- add and update -----------------------------------------------------------------------------

def test_add_is_one_step_and_selects_the_section(portal, made):
    dialog = made()
    search(dialog, "IPE 45")
    steps = portal.session.undo_steps
    dialog.add_button.click()
    assert not dialog.isVisible()
    assert portal.session.project.sections["IPE 450"] == catalogues.lookup("IPE 450")
    assert portal.session.undo_steps == steps + 1
    assert portal.selection == ("section", "IPE 450")
    portal.undo()
    assert "IPE 450" not in portal.session.project.sections


def test_a_name_in_use_is_refused_with_the_tables_sentence(portal, made):
    name = next(iter(portal.session.project.sections))
    dialog = made()
    dialog.name_field.clear()
    QTest.keyClicks(dialog.name_field, name)
    steps = portal.session.undo_steps
    dialog.add_button.click()
    assert dialog.isVisible() and dialog.refused == f"There is already a section called {name!r}."
    assert portal.session.undo_steps == steps


def test_update_changes_a_section_in_use_in_one_step(portal, made):
    name = next(iter(portal.session.project.sections))
    users = portal.session.project.section_users(name)
    assert users
    portal.select(("member", users[0]))
    dialog = made(name)
    assert dialog.windowTitle() == "Edit section"
    assert dialog.add_button.text() == "Update section" and dialog.name_field.text() == name
    steps = portal.session.undo_steps
    search(dialog, "HEA 16")
    dialog.add_button.click()
    project = portal.session.project
    assert portal.session.undo_steps == steps + 1
    # A section named as its size was follows the new size's name; its members too.
    renamed = "HEA 160" if name == catalogues.lookup(name).size else name
    assert project.sections[renamed].size == "HEA 160"
    assert project.section_users(renamed) == users
    assert portal.selection == ("member", users[0])  # it stays on what was selected


def test_update_without_a_change_is_no_edit(portal, made):
    name = next(iter(portal.session.project.sections))
    dialog = made(name)
    steps = portal.session.undo_steps
    dialog.add_button.click()
    assert not dialog.isVisible() and portal.session.undo_steps == steps


def test_a_general_section_opens_with_nothing_chosen(portal, made):
    portal.session.edit("Add", lambda p: p.add_section(
        "Typed", SectionDef("general", {"A": 0.01, "Iy": 1e-4, "Iz": 2e-5, "J": 1e-6})))
    dialog = made("Typed")
    assert dialog.sizes.current == -1 and not dialog.add_button.isEnabled()
    assert dialog.name_field.text() == "Typed"


# ---- the ways in ----------------------------------------------------------------------------

def open_sections(window):
    tree = tree_of(window)
    group = index_of(window, ("part", "Sections"))
    tree.expand(group)
    return tree


def menu_of(tree, window, key):
    spot = tree.visualRect(index_of(window, key)).center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, spot,
                              tree.viewport().mapToGlobal(spot))
    tree.contextMenuEvent(event)
    return tree.menu


def test_the_browsers_menus_and_a_double_click_open_it(portal, opened, qtbot):
    tree = open_sections(portal)
    name = next(iter(portal.session.project.sections))
    menu = menu_of(tree, portal, ("part", "Sections"))
    assert [a.text() for a in menu.actions()] == ["New section…"]
    menu.actions()[0].trigger()
    tree.close_menu()
    assert opened[-1].old is None
    menu = menu_of(tree, portal, ("section", name))
    assert [a.text() for a in menu.actions()] == ["Edit section…"]
    menu.actions()[0].trigger()
    tree.close_menu()
    assert opened[-1].old == name
    count = len(opened)
    spot = tree.visualRect(index_of(portal, ("section", name))).center()
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=spot)
    qtbot.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=spot)
    assert len(opened) == count + 1 and opened[-1].old == name


def block_of(window):
    pump()
    (block,) = window.properties_panel.body.findChildren(SectionBlock)
    button = next(b for b in window.properties_panel.body.findChildren(DialogButton)
                  if b.text() == "Edit section…")
    return block, button


@pytest.mark.parametrize("kind", ["member", "section"])
def test_properties_shows_the_section_and_edits_it(portal, opened, kind):
    name = next(iter(portal.session.project.sections))
    member = portal.session.project.section_users(name)[0]
    portal.select((kind, member if kind == "member" else name))
    block, button = block_of(portal)
    assert block.line.label == name and block.drawing is not None
    assert [calc.plain(row[0]) for row in block.line.values] == ["A", "Iy", "Iz"]
    assert button.isEnabled()
    button.click()
    assert opened[-1].old == name and opened[-1].name_field.text() == name


def test_a_general_sections_block_has_no_drawing(portal):
    portal.session.edit("Add", lambda p: p.add_section(
        "Typed", SectionDef("general", {"A": 0.01, "Iy": 1e-4, "Iz": 2e-5, "J": 1e-6})))
    portal.select(("section", "Typed"))
    block, _button = block_of(portal)
    assert block.drawing is None and block.line.note == "Typed-in properties"


def test_nothing_opens_while_an_analysis_runs(portal, opened, monkeypatch):
    monkeypatch.setattr(type(portal.jobs), "running", property(lambda _self: True))
    assert portal.open_section() is False and not opened
    assert portal._commit_section(None, "IPE 300", catalogues.lookup("IPE 300"))
    monkeypatch.undo()

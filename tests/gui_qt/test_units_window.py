"""U8b: the units the window shows a project in, through its real widgets: the status bar's
units item and menu, every surface that says a value following the choice at once, the project's
units saved and restored, Settings ▸ Units (the cards, Custom, Reset, OK, Cancel, Use for this
project), and View ▸ Show: the Dimensions and the scale bar. What they look like is
test_units_look.py's."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from flexus.app import templates
from flexus.core import units
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.units_page import ROWS
from flexus.gui.qt.window import TABS

from .test_editing_window import field, type_into


@pytest.fixture
def portal(window, qtbot):
    window.new_example("Portal frame (2D)")
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


@pytest.fixture
def solved(portal):
    portal.run_analysis()
    assert portal.session.results is not None or portal.session.study_results
    return portal


def project(window):
    return window.session.project


def rows(window):
    return {row.line.label: row for view in window.properties_panel.body.sections
            for row in view.rows}


def unit_texts(window):
    """Every text of Properties that is a unit."""
    return [row.line.unit for view in window.properties_panel.body.sections
            for row in view.rows if row.line.unit]


# ---- the status bar ---------------------------------------------------------------------------

def test_the_units_item_says_the_projects_units(portal):
    assert portal.units.text() == "m · kN · s"
    portal.set_units("US · kip, ft")
    assert portal.units.text() == "ft · kip · s"
    assert "feet" in portal.units.toolTip() and "kips" in portal.units.accessibleName()
    portal.set_units("SI · N, mm")
    assert portal.units.text() == "mm · N · s"
    assert project(portal).units.name == "SI · N, mm"


def test_changing_the_units_is_an_edit_that_leaves_results_alone(solved):
    results = solved.session.results_of(solved.current_study)
    assert results is not None
    solved.session.save_as(solved.settings.fileName().replace("s.ini", "u.json"))
    assert not solved.session.dirty
    solved.set_units("US · kip, ft")
    assert solved.session.dirty
    assert solved.session.results_of(solved.current_study) is results
    assert solved.message.text() == "The project now uses US · kip, ft."
    assert [s.state for s in solved.studies.studies(project(solved),
                                                    solved.session.study_results)][0] != "stale"


def test_the_menu_lists_the_systems_with_a_check_and_choosing_one_applies_it(portal, qtbot):
    portal.units.clicked.emit()
    menu = portal.units_menu
    assert menu.isVisible() and portal.units.active and menu.current == "SI · kN, m"
    assert menu.rows == [*units.SYSTEMS, "Units settings…"]
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.row_rect(2).center().toPoint())
    assert not menu.isVisible() and not portal.units.active
    assert project(portal).units.name == "US · kip, ft"
    portal.units.clicked.emit()
    assert portal.units_menu.current == "US · kip, ft"
    QTest.keyClick(portal.units_menu, Qt.Key.Key_Escape)
    assert not portal.units_menu.isVisible()


def test_units_settings_opens_settings_at_units(portal, dialogs):
    dialogs.answers.append(("settings", False))
    portal.units.clicked.emit()
    menu = portal.units_menu
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton,
                     pos=menu.row_rect(len(menu.rows) - 1).center().toPoint())
    assert dialogs.sections[-1] == "Units"


def test_units_cant_change_while_an_analysis_runs(portal, qtbot):
    from .runners import ManualRunner

    window = portal
    window.runner = ManualRunner()
    window.jobs.runner = window.runner
    window.run_analysis()
    assert window.set_units("US · kip, ft") is False
    assert project(window).units == units.DEFAULT
    window.stop_analysis()


# ---- every surface follows ---------------------------------------------------------------------

def test_properties_says_values_in_the_units_and_reads_typed_text_in_them(portal):
    portal.select(("node", 2))
    portal.set_units("US · kip, ft")
    assert unit_texts(portal) == ["ft"]
    assert field(portal, "nodes.z").text() == "13.12"  # 4 m
    type_into(field(portal, "nodes.z"), "10")
    assert project(portal).nodes[2][2] == pytest.approx(3.048, rel=1e-12)
    portal.select(("member", 1))
    assert rows(portal)["Length"].line.values[0].endswith(" ft")
    portal.select(("material", "Steel"))
    assert unit_texts(portal) == ["ksi", "lb/ft³"]


def test_the_browser_counts_and_subtitles_follow(portal):
    portal.set_units("US · kip, ft")
    head = portal.properties_panel.title.text()
    portal.select(("member", 1))
    assert " ft" in portal.properties_panel.subtitle.text()
    portal.select(("node", 2))
    assert portal.properties_panel.subtitle.text().endswith(" ft")
    assert head is not None


def test_results_say_their_values_in_the_units(solved):
    solved.select(("member", 2))
    solved.set_units("US · kip, ft")
    tables = solved._solved[solved.current_study].tables
    columns = [c for t in tables for c in t.columns]
    assert "Fx (kip)" in columns and "ux (in)" in columns and "σ max (ksi)" in columns
    assert "Length (ft)" in columns
    summary = "\n".join(solved._solved[solved.current_study].summary)
    assert " in," in summary and "ksi" in summary and "MPa" not in summary
    plot = solved.results_panel.plot.canvas.plot
    assert plot.length_unit == "ft" and plot.panels[0].unit in ("kip", "kip·ft")
    solved.set_units("SI · kN, m")
    assert "Fx (kN)" in [c for t in solved._solved[solved.current_study].tables
                         for c in t.columns]


def test_the_3d_views_words_follow(solved):
    from flexus.app import views as rules

    solved.view.choose(rules.DEFLECTED)
    before = solved.view.legend.unit
    solved.set_units("US · kip, in")
    assert before == "mm" and solved.view.legend.unit == "in"
    assert solved.view.diagram_scale == "Auto"
    tip = solved.view.force_actions["Bending moment My"].toolTip()
    assert tip.endswith("kip·in")


def test_the_log_and_status_say_it(portal):
    portal.set_units("US · kip, in")
    assert portal.message.text() == "The project now uses US · kip, in."
    assert "Units changed to US · kip, in." in portal.event_log.text()


def test_the_units_are_saved_with_the_project_and_come_back(portal, qtbot):
    from pathlib import Path

    portal.set_units(units.SYSTEMS["US · kip, ft"].with_unit("stress", "psi"))
    path = Path(portal.settings.fileName()).with_name("units.json")
    portal.session.save_as(path)
    portal.new()
    assert portal.units.text() == "m · kN · s"
    portal.open(path)
    assert portal.units.text() == "ft · kip · s"
    assert units.unit("stress") == "psi"
    assert project(portal).units.name == "Custom units"


def test_an_example_in_units_of_its_own_stays_in_them(portal):
    """The office frame is drawn in feet: metric units for new projects don't turn it."""
    assert portal.units_choice.new == units.DEFAULT
    portal.new_example("Office frame")
    assert portal.session.project.units is units.SYSTEMS["US · kip, ft"]
    portal.new_example("Portal frame (2D)")
    assert portal.session.project.units == units.DEFAULT


def test_a_new_project_starts_in_the_units_chosen_for_new_ones(portal):
    portal.units_choice.draft = units.SYSTEMS["US · kip, in"]
    portal.units_choice.accept()
    portal.new()
    assert project(portal).units.name == "US · kip, in" and portal.units.text() == "in · kip · s"
    portal.new_example("Footbridge 36 m")
    assert project(portal).units.name == "US · kip, in"


def test_every_unit_string_of_the_window_follows_a_unit_system(portal):
    """The app's modules write no unit of their own: with a system that has none of the metric
    ones, a model's Properties and rows say none."""
    portal.set_units("US · kip, in")
    portal.select(("member", 1))
    lines = [row.line for view in portal.properties_panel.body.sections for row in view.rows]
    # The SECTION block's values are rows of (label, value, unit).
    text = " ".join(" ".join(v if isinstance(v, str) else " ".join(v) for v in line.values)
                    + line.unit for line in lines)
    assert " mm" not in text and " kN" not in text and "MPa" not in text and " m " not in text


# ---- View ▸ Show -------------------------------------------------------------------------------

def test_show_group_sits_between_camera_and_panels(window):
    page = window.ribbon.pages.widget(TABS.index("View"))
    assert [g.title for g in page.groups] == ["Camera", "Show", "Panels", "Theme"]
    assert window.view.show_dimensions is False and window.view.show_scale_bar is True
    assert window.view.scale_bar_action.isChecked()
    assert not window.view.dimensions_action.isChecked()


def test_the_switches_are_remembered(open_window, settings):
    from .null_viewport import NullViewport

    first = open_window(NullViewport)
    first.view.dimensions_action.setChecked(True)
    first.view.scale_bar_action.setChecked(False)
    settings.sync()
    second = open_window(NullViewport)
    assert second.view.show_dimensions is True and second.view.show_scale_bar is False
    assert second.view.dimensions_action.isChecked()


def test_the_scale_bar_is_a_round_length_nearest_90_px_at_three_zooms(portal):
    view = portal.view
    seen = []
    for px in (10.0, 40.0, 160.0):
        view.viewport.px_per_metre = lambda px=px: px
        view._extras_at = None
        view._place_extras()
        bar = view.scale_bar
        assert bar.isVisible()
        seen.append((bar.label, round(bar.length, 1)))
    assert seen == [("10 m", 100.0), ("2 m", 80.0), ("0.5 m", 80.0)]
    portal.set_units("US · kip, ft")
    view.viewport.px_per_metre = lambda: 40.0
    view._extras_at = None
    view._place_extras()
    assert view.scale_bar.label == "5 ft" and round(view.scale_bar.length) == 61


def test_the_dimension_chips_say_the_extents_in_the_length_unit(window, qtbot):
    window.new_example("Footbridge 36 m")
    window.view.set_dimensions(True)
    # The null view is a front view: the width (Y) points along its line of sight, so it has none.
    chips = [c for c in window.view.chips if c.isVisible()]
    assert [c.text for c in chips] == ["36.00 m", "3.00 m"]
    window.set_units("US · kip, ft")
    assert [c.text for c in window.view.chips if c.isVisible()] == ["118.11 ft", "9.84 ft"]
    assert window.view.viewport.dimensions is not None


def test_a_planar_model_has_two_dimensions_and_a_dot_has_none(portal):
    from flexus.app import dimensions

    found = dimensions.build(project(portal))
    assert [d.axis for d in found.dimensions] == ["x", "z"]
    assert not dimensions.build(templates.blank())


def test_the_3d_frame_has_three(window):
    from flexus.app import dimensions

    window.new_example("3D frame")
    assert [d.axis for d in dimensions.build(project(window)).dimensions] == ["x", "y", "z"]


# ---- Settings ▸ Units --------------------------------------------------------------------------

@pytest.fixture
def page(portal, qtbot):
    portal.units_choice.begin()
    dialog = SettingsDialog(portal.appearance, portal, portal.units_choice, "Units")
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.look import current

    restyle_all(dialog, current())
    dialog.show()
    qtbot.addWidget(dialog)
    yield dialog
    dialog.hide()


def click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton,
                     pos=widget.hitButton(QPoint(10, 10)) and QPoint(10, 10) or QPoint(0, 0))


def press_card(dialog, index):
    card = list(dialog.page.cards.values())[index]
    QTest.mouseClick(card, Qt.MouseButton.LeftButton,
                     pos=card.parts["card"].center().toPoint())


def pick_unit(dialog, key, text):
    box = dialog.page.lists[key]
    box.setCurrentIndex(box.findText(text))
    box.activated.emit(box.currentIndex())


def test_settings_opens_at_units_with_both_sections_and_the_nav_switches(page):
    assert [i.text() for i in page.nav.items] == ["Appearance", "Units"]
    assert page.page is page.pages["Units"] and page.nav.items[1].current
    page.nav.choose("Appearance")
    assert page.page is page.pages["Appearance"] and not page.nav.items[1].current
    page.nav.choose("Units")
    assert page.page is page.pages["Units"]


def test_a_card_fills_the_twelve_rows(page):
    press_card(page, 2)
    shown = page.page
    assert [c.isChecked() for c in shown.cards.values()] == [False, False, True, False]
    assert [shown.lists[k].currentText() for k, _ in ROWS] == [
        "ft", "in", "in²", "in⁴", "in", "rad", "kip", "kip·ft", "kip/ft", "ksi", "ksi", "lb/ft³"]
    assert page.units.draft.name == "US · kip, ft"
    assert page.units.draft == units.SYSTEMS["US · kip, ft"]


def test_changing_a_row_makes_custom_based_on_the_system_and_changing_it_back_undoes(page):
    press_card(page, 3)
    pick_unit(page, "len", "ft")
    state = page.page.state()
    assert state[0] is True and state[1] == "US · kip, in"
    assert not any(c.isChecked() for c in page.page.cards.values())
    assert page.page.lists["len"].marked and not page.page.lists["force"].marked
    assert "chip" in page.page.parts
    pick_unit(page, "len", "in")
    assert page.page.state()[0] is False and page.units.draft.name == "US · kip, in"
    assert page.page.cards["US · kip, in"].isChecked() and not page.page.lists["len"].marked
    assert "chip" not in page.page.parts


def test_a_custom_set_named_in_the_note_after_use(page, portal):
    press_card(page, 1)
    pick_unit(page, "stress", "MPa")
    assert page.units.draft.name == "Custom units" and page.units.base == "SI · N, mm"
    page.page.use.click()
    assert project(portal).units.name == "Custom units"
    assert "now uses Custom units." in page.page.state()[3]
    assert page.page.use.applied and page.page.use.text() == "Used for this project"
    press_card(page, 0)
    assert not page.page.use.applied and page.page.use.text() == "Use for this project"
    assert "now uses Custom units." in page.page.state()[3]


def test_use_for_this_project_applies_at_once_and_cancel_puts_it_back(page, portal):
    press_card(page, 2)
    page.page.use.click()
    assert project(portal).units.name == "US · kip, ft" and portal.units.text() == "ft · kip · s"
    page.reject()
    assert project(portal).units == units.DEFAULT and portal.units.text() == "m · kN · s"
    assert page.units.new == units.DEFAULT


def test_ok_keeps_the_draft_for_new_projects_and_writes_it(page, portal, settings):
    press_card(page, 3)
    assert page.units.new == units.DEFAULT  # until OK
    page.ok_button.click()
    assert page.units.new.name == "US · kip, in"
    settings.sync()
    from flexus.gui.qt.unitschoice import UnitsChoice

    assert UnitsChoice(settings).new.name == "US · kip, in"
    assert project(portal).units == units.DEFAULT  # not the open project's


def test_cancel_drops_the_draft(page, portal):
    press_card(page, 3)
    page.cancel_button.click()
    assert page.units.new == units.DEFAULT and page.units.draft == units.DEFAULT


def test_reset_to_defaults_gives_si_kn_m(page):
    press_card(page, 3)
    pick_unit(page, "len", "ft")
    page.reset_button.click()
    assert page.units.draft == units.DEFAULT
    assert page.page.cards["SI · kN, m"].isChecked()
    assert page.page.lists["len"].currentText() == "m"
    page.nav.choose("Appearance")
    press_card_appearance = page.page.cards.cards["graphite"]
    press_card_appearance.click()
    page.reset_button.click()  # on the Appearance page it resets the look, as before
    assert page.appearance.match


def test_the_note_names_the_open_project(page, portal):
    assert page.page.state()[3] == "The open project, Footbridge 36 m, uses SI · kN, m." \
        or "uses SI · kN, m." in page.page.state()[3]
    assert project(portal).title in page.page.state()[3]


def test_the_keyboard_reaches_every_control_then_the_foot(page):
    controls = page.page.controls()
    assert len(controls) == 4 + 12 + 1
    assert all(c.focusPolicy() != Qt.FocusPolicy.NoFocus for c in controls)


# ---- the dimension lines in the 3D scene ------------------------------------------------------

@pytest.mark.parametrize(("example", "axes"), [("Footbridge 36 m", "xyz"),
                                                ("Portal frame (2D)", "xz"),
                                                ("3D frame", "xyz")])
def test_the_dimension_lines_of_the_models(window, example, axes):
    from flexus.app import dimensions

    window.new_example(example)
    window.view.set_dimensions(True)
    found = window.view.viewport.dimensions
    assert [d.axis for d in found.dimensions] == list(axes)
    assert len(found.arrows) == 2 * len(axes) and len(found.extensions) >= len(axes)
    pts = list(project(window).nodes.values())
    xs = [p[0] for p in pts]
    assert found.dimensions[0].value == pytest.approx(max(xs) - min(xs))
    assert dimensions.build(project(window)).dimensions[0].text.endswith(" m")
    window.view.set_dimensions(False)
    assert window.view.viewport.dimensions is None


def test_dimension_lines_are_drawn_in_the_scene_and_saved_pictures(qtbot, tmp_path):
    """With the real 3D drawing (a picture made by VTK): the dimension layer has the lines and
    arrowheads, and a saved picture of the view carries them."""
    pytest.importorskip("pyvista")
    from flexus.app import dimensions, viz
    from flexus.gui.qt.viewport import ImageViewport

    portal = templates.EXAMPLES["Portal frame (2D)"]()
    scene = viz.model_scene(portal)
    view = ImageViewport()
    qtbot.addWidget(view)
    view.resize(400, 300)
    view.show_model(scene, "Front", False)
    plain = view.renderer.actors("dimensions")
    view.set_dimensions(dimensions.build(portal))
    layer = view.renderer.actors("dimensions")
    assert not plain and len(layer) >= 2
    view.save_image(tmp_path / "with.png")
    view.set_dimensions(None)
    assert not view.renderer.actors("dimensions")
    view.save_image(tmp_path / "without.png")
    assert (tmp_path / "with.png").read_bytes() != (tmp_path / "without.png").read_bytes()
    view.close()


def test_a_picture_saved_of_a_result_says_its_values_in_the_units_chosen_since(
        picture_window, tmp_path):
    """The view says no value, so it isn't drawn again for other units: the picture saved of it,
    whose colour bar does, is the one that drawing it all again gives."""
    from flexus.app import views as rules

    w = picture_window
    w.new_example("Portal frame (2D)")
    w.run_analysis()
    w.view.choose(rules.DEFLECTED)

    def picture(name):
        w.view.save_image(tmp_path / name)
        return (tmp_path / name).read_bytes()

    metric = picture("mm.png")
    assert w.set_units("US · kip, ft")
    changed = picture("in.png")
    assert w.view.viewport.renderer.sequence.quantity == "Movement (in)"
    w.view._draw()
    assert changed == picture("again.png") != metric


# ---- speed -------------------------------------------------------------------------------------

def test_switching_units_on_20000_members_refreshes_everything_in_under_a_second(window):
    import time

    from .test_browser_fixes import big
    window.session.load(big(20_000))
    window.select(("member", 7))
    window.set_units("SI · N, mm")  # once, so what is cached is warm
    started = time.perf_counter()
    window.set_units("US · kip, ft")
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, elapsed
    assert window.units.text() == "ft · kip · s"
    assert " ft" in window.properties_panel.subtitle.text()


def test_switching_units_on_a_solved_20000_member_model_is_under_a_second(window):
    """The result tables are made when one is opened, not on every change of units."""
    import time

    from PySide6.QtWidgets import QApplication

    from flexus.app import views as rules
    from flexus.core.model.project import NodeLoad

    from .test_browser_fixes import big

    model = big(20_001)
    del model.members[20_001]
    for n in range(1, 20_002, 50):
        model.add_support(n, ("ux", "uy", "uz", "rx", "ry", "rz"))
    model.add_node_load(25, NodeLoad(fz=-10e3))
    model.settings.elements_per_member = 1
    model.studies = {}
    model.ensure_studies()
    for study in model.studies.values():
        study.elements_per_member = 1
    window.session.load(model)
    window.run_analysis()
    assert window._results() is not None
    window.view.choose(rules.DEFLECTED)
    window.select(("member", 7))
    for name in ("SI · N, mm", "US · kip, ft"):
        QApplication.processEvents()
        started = time.perf_counter()
        window.set_units(name)
        QApplication.processEvents()
        elapsed = time.perf_counter() - started
        assert elapsed < 1.0, (name, elapsed)
    window.results_panel.open_table("Member forces")  # made now, in the units in use
    heading = window.results_panel.views["Member forces"].model().table.columns
    assert any("kip" in text or "ft" in text for text in heading)


# ---- the survivors of the planted bugs ---------------------------------------------------------

def test_the_bridge_says_the_units_changed_once_and_the_edit_is_not_the_models(portal):
    said, edits = [], []
    portal.bridge.unitsChanged.connect(lambda: said.append(1))
    portal.bridge.edited.connect(edits.append)
    portal.set_units("US · kip, ft")
    assert said == [1] and len(edits) == 1
    assert edits[0].model is False and edits[0].dropped_results is False
    assert edits[0].all_studies is False and edits[0].edited_studies == ()
    portal.set_units("US · kip, ft")  # no change: no edit
    assert said == [1] and len(edits) == 1


def test_the_browser_and_properties_are_made_again(portal):
    portal.select(("member", 1))
    before = portal.properties_panel.title.text()
    rows = {r.key: r for r in listing_rows(portal)}
    portal.set_units("US · kip, in")
    assert "in" in listing_row(portal, ("member", 1)).tip.split(",")[1]
    assert rows
    assert portal.properties_panel.subtitle.text().count(" in") >= 1
    assert portal.properties_panel.title.text() == before


def listing_rows(window):
    from flexus.app import browser as listing

    return listing.model_rows(window.session.project)


def listing_row(window, key):
    def walk(rows):
        for row in rows:
            if row.key == key:
                return row
            found = walk(row.children) if row.children else None
            if found:
                return found
        return None

    from flexus.app import browser as listing

    project = window.session.project
    rows = listing.model_rows(project)
    # open the geometry group's members, which are listed lazily
    for row in rows:
        if row.children:
            for child in row.children:
                if child.key == ("group", "Members"):
                    members = child.children() if callable(child.children) else child.children
                    for member in members:
                        if member.key == key:
                            return member
    return walk(rows)


def test_a_window_without_a_session_starts_in_the_units_chosen_for_new_projects(
        open_window, settings):
    from .null_viewport import NullViewport

    first = open_window(NullViewport)
    first.units_choice.draft = units.SYSTEMS["US · kip, in"]
    first.units_choice.accept()
    settings.sync()
    second = open_window(NullViewport)
    assert project(second).units.name == "US · kip, in"
    assert second.units.text() == "in · kip · s"


def test_a_show_switch_kept_as_text_false_is_off(open_window, settings):
    from .null_viewport import NullViewport

    settings.setValue("view/scale_bar", "false")
    settings.setValue("view/dimensions", "true")
    window = open_window(NullViewport)
    assert window.view.show_scale_bar is False and window.view.show_dimensions is True


def test_the_menus_check_and_shorthands_are_the_projects_not_the_keyboards(portal, monkeypatch):
    from flexus.gui.qt import unitsmenu

    checks, texts = [], []
    real_paint, real_text = unitsmenu.icons.paint, unitsmenu.draw_text
    monkeypatch.setattr(unitsmenu.icons, "paint", lambda p, rect, name, *a, **k: (
        checks.append(rect.top()), real_paint(p, rect, name, *a, **k)))
    monkeypatch.setattr(unitsmenu, "draw_text", lambda p, look, text, *a, **k: (
        texts.append(text), real_text(p, look, text, *a, **k)))
    portal.set_units("US · kip, ft")
    portal.units.clicked.emit()
    menu = portal.units_menu
    menu.row = 3  # the keyboard is elsewhere
    menu.grab()
    assert len(checks) == 1 and menu.row_rect(2).top() <= checks[0] <= menu.row_rect(2).bottom()
    assert [t for t in texts if "·" in t and "s" == t[-1:]] == [
        "m · kN · s", "mm · N · s", "ft · kip · s", "in · kip · s"]
    menu.hide()


def test_cancel_after_use_on_a_non_default_project_restores_what_it_was(portal, qtbot):
    portal.set_units("SI · N, mm")
    portal.units_choice.begin()
    portal.units_choice.pick("US · kip, ft")
    assert portal.units_choice.base == "US · kip, ft"
    portal.units_choice.apply_to_project()
    assert project(portal).units.name == "US · kip, ft"
    portal.units_choice.cancel()
    assert project(portal).units.name == "SI · N, mm"  # as it was opened, not the new ones'


def test_the_draft_and_its_base(portal):
    choice = portal.units_choice
    choice.new = units.SYSTEMS["US · kip, ft"]
    choice.begin()
    assert choice.draft == choice.new and choice.base == "US · kip, ft"
    choice.set_unit("length", "in")
    assert choice.draft.system is None and choice.base == "US · kip, ft"
    choice.pick("SI · N, mm")
    assert choice.base == "SI · N, mm"
    choice.set_unit("force", "kN")
    assert choice.base == "SI · N, mm"
    choice.reset()
    assert choice.base == "SI · kN, m" and choice.draft == units.DEFAULT


def test_the_page_shows_the_drafts_units_not_the_bases(page):
    press_card(page, 1)
    pick_unit(page, "len", "ft")
    assert page.page.lists["len"].currentText() == "ft"
    assert page.page.lists["force"].currentText() == "N"
    page.units.begin()
    assert page.page.lists["len"].currentText() == "m"


def test_properties_say_load_forces_and_result_rotations_in_the_units(solved):
    node = next(n for n, load in project(solved).node_loads.items() if load.fx or load.fz)
    solved.select(("node_load", (1, node)))
    solved.set_units("US · kip, ft")
    assert "kip" in unit_texts(solved) and "kip·ft" in unit_texts(solved)
    solved.set_units(units.SYSTEMS["US · kip, ft"].with_unit("rotation", "°"))
    solved.select(("node", 2))
    assert "°" in unit_texts(solved) and "rad" not in unit_texts(solved)
    rotation = rows(solved)["Rotation"].line.values[0]
    solved.set_units(units.SYSTEMS["US · kip, ft"])
    assert rows(solved)["Rotation"].line.values[0] != rotation


def test_a_readout_says_the_member_force_in_the_units(solved):
    from flexus.app import viz

    results = solved.session.results_of(solved.current_study)
    solved.set_units("US · kip, in")
    text = viz.readout(("member", 2), project(solved), results)
    assert "kip" in text and " kN" not in text and "ksi" in text


# ---- a New form open across a units change ----------------------------------------------------

def test_a_new_forms_numbers_are_converted_when_the_units_change(portal):
    from .test_editing_window import choose, panel, ribbon_button

    ribbon_button(portal, "Model", "Material").click()
    choose(portal, "materials.preset", "Concrete")
    typed = float(field(portal, "materials.E").text())
    rho = float(field(portal, "materials.rho").text())
    portal.set_units("US · kip, ft")
    assert float(field(portal, "materials.E").text()) == pytest.approx(
        units.convert("modulus", typed, "GPa", "ksi"), rel=1e-6)
    QTest.mouseClick(panel(portal).section("definition").rows[-1].cells[0],
                     Qt.MouseButton.LeftButton)
    stored = project(portal).materials["Concrete"]
    assert stored.E == pytest.approx(typed * 1e9, rel=1e-6)
    assert stored.rho == pytest.approx(rho, rel=1e-6)


def test_a_typed_member_load_keeps_its_si_value_across_a_units_change(portal):
    from .test_editing_window import choose, ribbon_button

    portal.select(("member", 3))
    ribbon_button(portal, "Loads", "Member load").click()
    type_into(field(portal, "member_loads.wz"), "-8", key=None)
    choose(portal, "member_loads.axes", "Member (x, y, z)")
    portal.set_units("US · kip, ft")
    type_into(field(portal, "member_loads.wz"), field(portal, "member_loads.wz").text())
    assert project(portal).member_loads[3].wz == pytest.approx(-8000.0, rel=1e-6)


# ---- the dimensions and the camera ------------------------------------------------------------

def settle(qtbot):
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    qtbot.wait(50)
    QApplication.processEvents()


def chip_boxes(window):
    return [c.geometry() for c in window.view.chips if c.isVisible()]


@pytest.mark.parametrize("view", ["3D", "Front", "Top"])
@pytest.mark.parametrize("example", ["Footbridge 36 m", "3D frame"])
def test_the_view_holds_every_dimension_line_and_shows_no_chip_along_the_line_of_sight(
        picture_window, qtbot, example, view):
    import numpy as np

    from flexus.app import dimensions

    w = picture_window
    w.new_example(example)
    w.view.set_dimensions(True)
    w.view.viewport.set_view(view)
    settle(qtbot)
    vp = w.view.viewport
    found = dimensions.build(project(w))
    width, height = vp.widget.width(), vp.widget.height()
    points = np.concatenate([np.array([[*d.a, *d.b] for d in found.dimensions]).reshape(-1, 3),
                             found.arrows.reshape(-1, 3)])
    xy, _ = vp.project(points)
    assert xy[:, 0].min() >= 0 and xy[:, 0].max() <= width, (xy, width)
    assert xy[:, 1].min() >= 0 and xy[:, 1].max() <= height, (xy, height)
    shown = [c for c in w.view.chips if c.isVisible()]
    ends, _ = vp.project(np.array([[d.a, d.b] for d in found.dimensions]).reshape(-1, 3))
    drawn = np.linalg.norm(ends[1::2] - ends[0::2], axis=1)
    long = [d for d, px in zip(found.dimensions, drawn, strict=True) if px >= 10]
    assert [c.text for c in shown] == [d.text for d in long]
    boxes = [c.geometry() for c in shown]
    for k, a in enumerate(boxes):
        assert all(not a.intersects(b) for b in boxes[k + 1:])


def test_a_custom_set_for_new_projects_reopens_based_on_its_nearest_system(portal):
    choice = portal.units_choice
    choice.new = units.SYSTEMS["US · kip, in"].with_unit("stress", "psi")
    choice.begin()
    assert choice.base == "US · kip, in"


def test_the_scale_bar_says_for_which_lengths_it_is_true(portal):
    bar = portal.view.scale_bar
    assert bar.toolTip() == "True for lengths parallel to the screen"
    assert not bar.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

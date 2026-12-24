"""U8b: the units the window shows a project in, through its real widgets: the status bar's
units item and menu, every surface that says a value following the choice at once, the project's
units saved and restored, Settings ▸ Units (the cards, Custom, Reset, OK, Cancel, Use for this
project), and View ▸ Show: the Dimensions and the scale bar. What they look like is
test_units_look.py's."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from flexus.app import editing, templates
from flexus.core import units
from flexus.gui.qt.settings import SettingsDialog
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
    text = " ".join(" ".join(row.line.values) + row.line.unit
                    for view in portal.properties_panel.body.sections for row in view.rows)
    assert " mm" not in text and " kN" not in text and "MPa" not in text and " m " not in text


# ---- View ▸ Show -------------------------------------------------------------------------------

def test_show_group_sits_between_camera_and_panels(window):
    page = window.ribbon.pages.widget(TABS.index("View"))
    assert [g.title for g in page.groups] == ["Camera", "Show", "Panels", "Theme"]
    assert window.view.show_dimensions is False and window.view.show_scale_bar is True
    assert window.view.scale_bar_action.isChecked() and not window.view.dimensions_action.isChecked()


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
    chips = [c for c in window.view.chips if c.isVisible()]
    assert [c.text for c in chips] == ["36.00 m", "3.00 m", "3.00 m"]
    window.set_units("US · kip, ft")
    assert [c.text for c in window.view.chips if c.isVisible()] == [
        "118.11 ft", "9.84 ft", "9.84 ft"]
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

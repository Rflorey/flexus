"""Members as solids in the window: Ctrl+L and the tools' Lines | Solid switch the 3D view
between lines and solids, the choice is kept, a model too large stays as lines and the status
bar says why, a typed-in section is drawn as a square and said so once, and over the results
the shapes are drawn on the solids and the Stress is the normal stress on them, drawn deformed,
as the SolidStress board shows it. A click on a solid in the picture view selects its member.

Most use a NullViewport, which records what it is asked to draw."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt

from flexus.app import solids, templates
from flexus.app import views as rules
from flexus.core.model.project import SectionDef
from flexus.gui.qt.overlays import LINES, SOLID
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport


def drawn(window, kind="show_model"):
    """What the view was last asked to draw: the scene of the model, or the sequence of a
    result."""
    call = [call for call in window.view.viewport.calls if call[0] == kind][-1]
    return call[1] if kind == "show_model" else call[2]


def press_ctrl_l(qtbot, window):
    qtbot.keyClick(window, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)


@pytest.fixture
def bridge(window):
    """The window with the bridge that the SolidStress board draws, its loads in one load case."""
    window.session.load(templates.footbridge())
    return window


def test_ctrl_l_and_the_tools_control_switch_the_members_between_lines_and_solids(bridge,
                                                                                  qtbot):
    window = bridge
    assert drawn(window).solids is None and not window.view.solid
    press_ctrl_l(qtbot, window)
    assert window.view.solid and window.view.solid_action.isChecked()
    assert window.view.tools.members_as.value == SOLID
    shapes = drawn(window).solids
    assert shapes is not None and shapes.ids == list(window.session.project.members)
    press_ctrl_l(qtbot, window)
    assert not window.view.solid and drawn(window).solids is None
    control = window.view.tools.members_as
    qtbot.mouseClick(control, Qt.MouseButton.LeftButton,
                     pos=control.segment(1).center().toPoint())
    assert window.view.solid and drawn(window).solids is not None
    assert window.view.solid_action.isChecked()
    qtbot.mouseClick(control, Qt.MouseButton.LeftButton,
                     pos=control.segment(0).center().toPoint())
    assert not window.view.solid and control.value == LINES


def test_the_choice_is_kept_for_the_next_window(bridge, qtbot, dialogs, settings, runner):
    bridge.view.set_solid(True)
    assert settings.value("view/solid") in (True, "true")
    again = MainWindow(dialogs=dialogs, settings=settings, runner=runner,
                       viewports=NullViewport)
    qtbot.addWidget(again)
    assert again.view.solid and again.view.tools.members_as.value == SOLID
    again.view.set_solid(False)
    assert settings.value("view/solid") in (False, "false")


def test_a_model_too_large_for_solids_is_drawn_as_lines_and_the_status_bar_says_why_once(
        bridge, monkeypatch):
    window = bridge
    said = []
    window.view.noted.connect(said.append)
    monkeypatch.setattr(solids, "LIMIT", 1000)
    window.view.set_solid(True)
    assert drawn(window).solids is None  # lines, as it is too large
    note = "Too many members to draw as solids (131): drawing lines."
    assert said == [note] and window.message.text() == note
    window.view.set_labels(True)
    window.view.fit()
    window.view.refresh(window.session.project)
    assert said == [note]  # once
    window.view.set_solid(False)
    window.view.set_solid(True)
    assert said == [note, note]  # and again each time Solid is chosen


def test_a_typed_in_section_is_drawn_as_a_square_and_said_so_once(window):
    project = templates.portal_frame()
    project.add_section("Typed", SectionDef("general", {"A": 0.01, "Iy": 1e-4, "Iz": 5e-5,
                                                        "J": 1e-6}))
    project.members[1].section = "Typed"
    window.session.load(project)
    said = []
    window.view.noted.connect(said.append)
    window.view.set_solid(True)
    scene = drawn(window)
    assert scene.solids.squares == ("Typed",)
    assert said == ["Typed-in section Typed has no outline: drawn as a square of its area."]
    window.view.refresh(window.session.project)
    assert len(said) == 1


def test_over_the_results_the_stress_is_the_normal_stress_on_the_solids_drawn_deformed(
        bridge):
    window = bridge
    window.run_analysis()
    window.view.set_solid(True)
    window.view.choose(rules.STRESS)
    sequence = drawn(window, "show_result")
    assert sequence.kind == "normal_stress" and sequence.solid is not None
    assert sequence.value_range == (-150.0, 150.0) and sequence.ends == ("Tension", "Compression")
    # a shape: deformed, with a scale, as the card's Deformation says
    assert window.view.deformed_action.isEnabled() and window.view.scale_action.isEnabled()
    card = window.view.card
    names = [name for _, name in card.items]
    assert "Normal stress" in names and "Stress" not in names
    assert not card.scale.isHidden() and card.quantity.accessibleName()
    legend = window.view.legend
    assert legend.isVisible() and legend.ends == ("Tension", "Compression")
    assert [text for _, text in legend.marks] == ["+150", "+75", "0", "−75", "−150"]
    window.view.set_scale_text("1")
    assert window.view._exaggerated[1] == 1.0
    assert window.view.picture_name() == "normal stress"
    # Lines: the stress as it was, peak stress per element, held still
    window.view.set_solid(False)
    lines = drawn(window, "show_result")
    assert lines.kind == "stress" and lines.solid is None
    assert not window.view.deformed_action.isEnabled()
    assert "Stress" in [name for _, name in card.items] and card.scale.isHidden()


def test_results_out_of_date_are_drawn_with_the_sections_they_were_solved_with(bridge):
    """The chords' tube is made larger after the run, and the stress is asked for only then:
    the greyed results are still the solved bridge's, +134.7 and -127.5 MPa, on its own tubes,
    while the model is drawn with the new one."""
    window = bridge
    window.run_analysis()
    window.view.set_solid(True)
    chord = "CHS 168.3x8"
    window.session.edit("Change section", lambda p: p.update_section(
        chord, chord, SectionDef("pipe", {"d": 0.3239, "t": 0.01})))
    assert window.view.stale is not None
    window.view.choose(rules.STRESS)
    sequence = drawn(window, "show_result")
    assert sequence.kind == "normal_stress" and sequence.value_range == (-150.0, 150.0)
    values = sequence.solid.values
    assert (np.nanmax(values), np.nanmin(values)) == pytest.approx((134.7, -127.5), abs=0.5)

    def reaches(found):  # how far each section goes from its centroid, to the mm
        return sorted(set(np.round(found, 3)))

    assert reaches(sequence.solid.solid.reach) == pytest.approx([0.057, 0.085, 0.168], abs=1e-3)
    rows = {row.line.label: row for row in window.properties_panel.section("results").rows}
    assert rows["Max tension"].line.values == ("+134.7",)
    window.view.choose(rules.MODEL)
    model = [profile.reach for profile in drawn(window).solids.profiles]
    assert reaches(model) == pytest.approx([0.057, 0.163, 0.168], abs=1e-3)


def test_the_deflected_shape_and_a_mode_are_drawn_on_the_solids(bridge):
    window = bridge
    window.run_analysis()
    window.view.set_solid(True)
    window.view.choose(rules.DEFLECTED)
    sequence = drawn(window, "show_result")
    assert sequence.kind == "static" and sequence.solid.moves is not None
    assert len(sequence.solid.values) == len(sequence.solid.solid.points)


def test_with_nothing_selected_properties_lists_the_largest_stresses_and_movement(bridge):
    window = bridge
    window.run_analysis()
    assert window.view.selection is None
    rows = {row.line.label: row for row in window.properties_panel.section("results").rows}
    assert list(rows)[:3] == ["Max tension", "Max compression", "Max displacement"]
    assert rows["Max tension"].line.values == ("+134.7",)
    assert rows["Max compression"].line.values == ("−127.5",)
    assert rows[""].line.values == ("Largest in members 6 (tension) and 30 (compression).",)


def test_a_click_on_a_solid_in_the_picture_view_selects_its_member(picture_window, qtbot):
    window = picture_window
    window.new_example("Footbridge 36 m")
    window.view.set_solid(True)
    view = window.view.viewport
    renderer = view.renderer
    assert renderer._solid is not None
    # a point on cross beam 96's top flange, off its line on the screen
    project = window.session.project
    a, b = (np.array(project.nodes[n]) for n in (project.members[96].start,
                                                  project.members[96].end))
    middle = (a + b) / 2
    for _ in range(3):  # zoom in on it, so its solid is wide on the screen
        renderer.plotter.renderer.GetActiveCamera().Zoom(2.0)
        renderer.camera_moved()
    camera = renderer.plotter.renderer.GetActiveCamera()
    shift = middle - renderer.origin - np.array(camera.GetFocalPoint())
    camera.SetFocalPoint(*(np.array(camera.GetFocalPoint()) + shift))
    camera.SetPosition(*(np.array(camera.GetPosition()) + shift))
    view._render()
    xy, _ = view.project(np.array([middle + [0.0, 0.0, 0.14]]))
    line, _ = view.project(np.array([middle]))
    assert np.hypot(*(xy[0] - line[0])) > 6
    qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPoint(round(xy[0][0]),
                                                                 round(xy[0][1])))
    assert window.view.selection == ("member", 96)

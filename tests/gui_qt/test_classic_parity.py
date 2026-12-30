"""The classic (Tk) app's window tests that the new app had no test for, ported for U12, so that
every behaviour the classic tests prove is proved for the new app too. Each docstring names the
classic test it ports. The rest of the classic tests have counterparts in the new app's own
files: the table is in the U12 notes (tests/test_gui_app.py, test_gui_main.py,
test_gui_diagrams.py and test_gui_plots.py are the classic ones, which stay for one release)."""

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import diagrams, plots, reports, templates, views, viz
from flexus.gui.qt.look import current
from flexus.gui.qt.plot import MplBackend
from flexus.gui.qt.render3d import SceneRenderer
from flexus.gui.qt.study import StudySettingsDialog

from .edits import edit
from .test_bottom_plot import at_member
from .test_editing_window import choose, panel, project, ribbon_button
from .test_render3d import picture, plotter  # noqa: F401  (a fixture)


def test_material_presets_fill_the_form(window):
    """Ports test_gui_app.py::test_material_presets_fill_the_form: every preset of
    templates.MATERIALS, chosen in the New material form (at the end of its list of steel
    grades), adds a material with its numbers."""
    window.new_example("Portal frame (2D)")
    for name, preset in templates.MATERIALS.items():
        ribbon_button(window, "Model", "Material").click()
        choose(window, "materials.grade", name)
        QTest.mouseClick(panel(window).section("definition").rows[-1].cells[0],
                         Qt.MouseButton.LeftButton)
        added = project(window).materials[name]
        assert (added.E, added.nu, added.rho) == pytest.approx((preset.E, preset.nu, preset.rho))
        assert window.selection == ("material", name)


def test_the_elements_per_member_count_without_pressing_enter(window, qtbot):
    """Ports test_gui_app.py::test_toolbar_numbers_count_without_pressing_enter. The new app
    has no toolbar box: the number is in the study's settings. What is typed there counts
    when OK is pressed, and the next run uses it. Letters can't be typed into the box, which
    the classic app's status message told the person."""
    dialog = StudySettingsDialog({"planar": True, "self_weight": False,
                                  "elements_per_member": 8, "modes": 4}, kind="static")
    qtbot.addWidget(dialog)
    line = dialog.elements.lineEdit()
    line.selectAll()
    qtbot.keyClicks(line, "lots")
    assert dialog.values()["elements_per_member"] == 8
    line.selectAll()
    qtbot.keyClicks(line, "3")
    assert dialog.values()["elements_per_member"] == 3

    window.new_example("Cantilever beam")
    edit(window, elements_per_member=3)  # as the dialog answers, then straight to Run
    window.run_all()
    results = window.session.results_of(window.current_study)
    assert results.mesh.element_count == 3
    assert project(window).study_settings(
        project(window).studies[window.current_study]).elements_per_member == 3


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_every_drawing_renders(plotter, qapp, name):  # noqa: F811
    """Ports test_gui_plots.py::test_every_drawing_renders: each first example, solved, is
    drawn in every view, as the model and as each result the 3D view shows, and every member's
    force plots are drawn, for each of the six forces."""
    project_ = templates.EXAMPLES[name]()
    results = reports.analyze(project_)
    scene = viz.model_scene(project_)
    geometry = viz.result_geometry(results.mesh, planar=project_.settings.planar)
    renderer = SceneRenderer(plotter)
    for view in viz.VIEWS:
        renderer.show_model(scene)
        renderer.set_view(view)
        assert picture(plotter).any()
        for shown in (views.DEFLECTED, views.STRESS, views.MODES):
            if shown == views.MODES and results.modal is None:
                continue
            renderer.show_result(scene, views.sequence(results, geometry, shown), 10.0)
            renderer.set_view(view)
            assert picture(plotter).any()
    backend, look = MplBackend(), current()
    for member in project_.members:
        for force in diagrams.FORCES:
            plot = plots.member_plot(project_, results, member, force)
            image = backend.render(plot, look, 820, 150, 1.0, None)
            assert not image.isNull() and image.width() == 820 and image.height() == 150


def test_diagram_readouts_are_in_display_units(window):
    """Ports test_gui_plots.py::test_diagram_readouts_are_in_display_units: the cantilever's
    moment plots at 30 kN·m at the root, in kN·m, over the member's 3 m."""
    plot = at_member(window, 1, "Cantilever beam")
    assert plot.top.force.key == "My" and plot.top.unit == "kN·m"
    assert np.abs(plot.top.values).max() == pytest.approx(30.0, rel=1e-9)
    assert plot.x[0] == 0.0 and plot.x[-1] == pytest.approx(3.0)
    assert plot.length_unit == "m" and plot.readings(3.0)[0][1] == pytest.approx(
        plot.top.values[-1])


@pytest.mark.parametrize("streams", ["console", "none"])
def test_without_a_console_what_stops_the_app_is_said_in_a_box(monkeypatch, capsys, streams):
    """Ports test_gui_main.py::test_without_explain_a_missing_matplotlib_is_said_in_a_box, for
    boot.explain, which the new app says what stops it from starting with when it is given no
    explain of its own: flexus-gui runs under pythonw, where nothing printed is seen, so on
    Windows, with no stderr, a message box says it; with a console, stderr does."""
    import ctypes
    import sys

    from flexus.gui.qt import boot

    boxes = []

    class User32:
        @staticmethod
        def MessageBoxW(parent, text, title, style):  # noqa: N802
            boxes.append((parent, text, title, style))

    class Windll:
        user32 = User32()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", Windll(), raising=False)
    if streams == "none":
        monkeypatch.setattr(sys, "stderr", None)
    boot.explain("The new Flexus desktop app needs PySide6.")
    if streams == "none":
        assert boxes == [(None, "The new Flexus desktop app needs PySide6.", "Flexus", 0x10)]
    else:
        assert boxes == []
        assert capsys.readouterr().err == "The new Flexus desktop app needs PySide6.\n"

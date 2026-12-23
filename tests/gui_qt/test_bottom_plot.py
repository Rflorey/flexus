"""The bottom panel's Plot tab through the real window: the numbers it plots against what the
analysis gives (through diagrams.shown, the one function that gives the screen its signs), on the
portal frame and a hand-checked beam; what it plots as the selection, the 3D view's force, the study
and the project change; the playhead by pointer and keys; the modes of a modal study with the
stepper; Export plot to each format; Maximise; and selecting member after member on a model of
20,000 members, the figure drawn only while its tab shows."""

import csv
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import diagrams, plots
from flexus.app import studies as runs
from flexus.app import views as rules
from flexus.gui.qt.dialogs import PLOT_FILES

from .pictures import near
from .test_browser_fixes import big
from .test_diagrams_view import fake_results
from .test_results3d import solved

PLOT = 0  # the Plot tab's place
MY, VZ = diagrams.force_named("My"), diagrams.force_named("Vz")


def tab(window):
    return window.results_panel.plot


def plotted(window):
    return tab(window).plot


def at_member(window, member=2, example="Portal frame (2D)"):
    solved(window, example)
    window.select(("member", member))
    return plotted(window)


def pixel_of(window, x, row=None):
    """The point of the figure where the playhead for ``x`` m is, in the canvas's px."""
    canvas = tab(window).canvas
    lay = canvas.layout()
    return QPoint(round(lay.px(x)), round(lay.panels[0][0] + 10) if row is None else row)


# ---- the numbers ---------------------------------------------------------------------------

def test_the_portal_frames_beam_is_plotted_through_the_one_sign_function(window):
    """Member 2 (the roof beam), My on top: the values diagrams.shown gives of the analysis's own
    arrays, which are -22.45 at i, +38.64 at 2.81 m and -39.53 at j (sagging positive)."""
    plot = at_member(window)
    raw = window.session.results.static.diagrams[2]
    assert isinstance(plot, plots.MemberPlot) and plot.member == 2
    assert plot.top.force is MY and plot.strip.force is VZ
    np.testing.assert_allclose(plot.x, raw["x"])
    np.testing.assert_allclose(plot.top.values, diagrams.shown(MY, raw["My"]))
    np.testing.assert_allclose(plot.strip.values, diagrams.shown(VZ, raw["Vz"]))
    assert plot.top.values[0] == pytest.approx(-22.45, abs=0.01)
    assert plot.top.values[-1] == pytest.approx(-39.53, abs=0.01)
    peak = plot.peak
    assert plot.x[peak] == pytest.approx(2.8125) and plot.top.values[peak] == pytest.approx(
        38.64, abs=0.01)
    assert plot.length == pytest.approx(6.0)
    assert (plot.top.side, plot.strip.side) == (-1, 1)  # a moment drawn down where it sags
    assert plot.title == "Bending moment My along 2"
    assert plot.subtitle == "x = 0–6.00 m, drawn on the tension side"
    assert plot.axis_label == "Distance x along member 2 (m)"


def test_a_hand_checked_beam_has_its_sagging_moment_and_shears(window):
    """The 6 m beam under 10 kN/m, its first 3 m: M = 30x - 5x^2, so 33.75 kN.m at 1.5 m and 45
    at the middle node, 0 at the pin; the shear 30 - 10x in size, 30 kN at the pin."""
    plot = at_member(window, 1, "Simply supported beam")
    i = int(np.abs(plot.x - 1.5).argmin())
    assert plot.x[i] == pytest.approx(1.5)
    assert plot.top.values[0] == pytest.approx(0.0, abs=0.01)
    assert plot.top.values[i] == pytest.approx(33.75, abs=0.05)
    assert plot.top.values[-1] == pytest.approx(45.0, abs=0.05)
    assert plot.top.values.min() >= -0.01  # sagging all along: no hogging
    assert abs(plot.strip.values[0]) == pytest.approx(30.0, abs=0.05)
    assert abs(plot.strip.values[-1]) == pytest.approx(0.0, abs=0.05)  # no shear at midspan
    # Its peak is the largest, at the end where it ends: no turn inside to find.
    assert plot.x[plot.peak] == pytest.approx(3.0)


def test_axes_hold_the_largest_value_with_room_and_round_numbers(window):
    plot = at_member(window)
    for panel in plot.panels:
        assert panel.limit >= float(np.abs(panel.values).max())
        assert panel.limit > 0
    # Ticked in twos: -50 -25 0 25 50 for a largest of 39.5.
    assert plot.top.limit == 50 and plots.axis_limit(4.84) == 6 and plots.axis_limit(11.8, 1,
                                                                                    1.0) == 12
    assert plots.tick_step(3.0) == 0.5 and plots.tick_step(6.0) == 1.0


def test_values_at_a_place_are_read_between_the_stations(window):
    plot = at_member(window)
    x0, x1 = plot.x[10], plot.x[11]
    middle = (x0 + x1) / 2
    want = (plot.top.values[10] + plot.top.values[11]) / 2
    assert plot.readings(middle)[0][1] == pytest.approx(want)
    assert [p.force for p, _ in plot.readings(middle)] == [MY, VZ]


# ---- what it plots -----------------------------------------------------------------------------

def test_with_nothing_selected_or_solved_it_says_what_to_do(window):
    window.new_example("Portal frame (2D)")
    assert not tab(window).shows
    assert plotted(window).text == plots.NO_MEMBER  # nothing is selected yet
    window.select(("member", 2))
    assert plotted(window).text == plots.NO_RESULTS and not tab(window).shows
    assert tab(window).message.text() == plots.NO_RESULTS
    window.run_analysis()
    assert tab(window).shows and isinstance(plotted(window), plots.MemberPlot)
    window.select(("node", 2))  # a node has no member's forces
    assert plotted(window).text == plots.NO_MEMBER == tab(window).message.text()
    window.select(None)
    assert not tab(window).shows
    assert tab(window).message.text() == "Select a member to plot the forces along it."


def test_the_plot_follows_the_selection_and_the_force_the_3d_view_shows(window):
    solved(window)
    for member in (1, 2, 3):
        window.select(("member", member))
        assert plotted(window).member == member and plotted(window).top.force is MY
    window.select(("member", 2))
    pairs = {"Axial force N": ("N", None), "Shear Vy": ("Vy", "Mz"), "Shear Vz": ("Vz", "My"),
             "Torsion T": ("T", None), "Bending moment My": ("My", "Vz"),
             "Bending moment Mz": ("Mz", "Vy")}
    for name, (top, strip) in pairs.items():
        window.view.choose(name)
        plot = plotted(window)
        assert plot.top.force.key == top and (plot.strip.force.key if plot.strip else None) == strip
        assert plot.title.startswith(diagrams.force_named(name).title)
    # A view that is no force (Displacement) plots My.
    window.view.choose(rules.DEFLECTED)
    assert plotted(window).top.force is MY
    assert tab(window).header.plot is plotted(window)


def test_a_force_chosen_in_the_ribbon_or_the_card_changes_the_plot(window):
    from .test_diagrams_view import choose_from_ribbon
    from .test_study_card import choose_in_card

    solved(window)
    window.select(("member", 2))
    choose_from_ribbon(window, "Shear Vz")
    assert plotted(window).top.force is VZ and plotted(window).strip.force is MY
    window.view.choose(rules.DEFLECTED)
    choose_in_card(window.view.card, "Bending moment Mz")
    assert plotted(window).top.force.key == "Mz"


def test_changing_the_study_plots_the_modes_and_back(window):
    solved(window)
    window.select(("member", 2))
    window.choose_study(runs.MODAL)
    plot = plotted(window)
    assert isinstance(plot, plots.ModePlot) and plot.view == rules.MODES
    np.testing.assert_allclose(plot.values, window.session.results.modal.frequencies)
    assert (plot.title, plot.unit, plot.axis_label) == ("Natural frequencies", "Hz", "Mode number")
    window.choose_study(runs.BUCKLING)
    plot = plotted(window)
    assert plot.view == rules.BUCKLING and plot.title == "Buckling load factors"
    np.testing.assert_allclose(plot.values, window.session.results.buckling.factors)
    window.choose_study(runs.STATIC)
    assert isinstance(plotted(window), plots.MemberPlot) and plotted(window).member == 2


def test_running_again_keeps_the_member_and_a_new_project_clears_it(window, dialogs):
    plot = at_member(window)
    canvas = tab(window).canvas
    canvas.pinned = 3.0  # the playhead left at 3 m
    window.run_analysis()  # the same results: the same plot is kept as it is
    assert canvas.pinned == 3.0 and plotted(window).member == 2
    window.session.edit("Move a node", lambda project: project.add_node(9, (9.0, 0.0, 9.0)))
    assert plotted(window).text == plots.NO_RESULTS  # the edit dropped the results
    window.run_analysis()
    assert plotted(window).member == 2 and plotted(window).identity == plot.identity
    dialogs.answers.append(("ask_save", "discard"))
    window.new()
    assert isinstance(plotted(window), plots.Nothing) and window.selection is None


# ---- the playhead --------------------------------------------------------------------------------

def test_the_playhead_starts_at_the_peak_and_the_pointer_moves_it_and_reads_both_panels(
        window, qtbot):
    plot = at_member(window)
    window.results_panel.tabs.setCurrentIndex(PLOT)
    canvas = tab(window).canvas
    canvas.show()
    qtbot.wait(30)
    assert canvas.position() == pytest.approx(plot.x[plot.peak]) and canvas.draws >= 1
    assert "+38.64 kN·m" in canvas.accessibleDescription()
    QTest.mouseMove(canvas, pixel_of(window, 1.0))
    assert canvas.hovered == pytest.approx(1.0, abs=0.03) and canvas.pinned is None
    readings = dict((p.force.key, v) for p, v in plot.readings(canvas.hovered))
    text = canvas.accessibleDescription()
    assert f"{diagrams.signed(readings['My'])} kN·m" in text
    assert f"{diagrams.signed(readings['Vz'])} kN" in text and "Shear Vz" in text
    draws = canvas.draws
    QTest.mouseMove(canvas, pixel_of(window, 4.0))
    canvas.repaint()
    assert canvas.hovered == pytest.approx(4.0, abs=0.03) and canvas.draws > draws
    QApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))  # off the figure: back to the peak
    assert canvas.hovered is None and canvas.position() == pytest.approx(plot.x[plot.peak])


def test_a_click_keeps_the_playhead_where_it_is_and_the_pointer_leaving_leaves_it(window, qtbot):
    at_member(window)
    canvas = tab(window).canvas
    moved = []
    canvas.playheadMoved.connect(moved.append)
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=pixel_of(window, 5.0))
    assert canvas.pinned == pytest.approx(5.0, abs=0.03) and moved == [canvas.pinned]
    QApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))
    assert canvas.position() == canvas.pinned
    QTest.mouseMove(canvas, pixel_of(window, 2.0))
    assert canvas.position() == pytest.approx(2.0, abs=0.03)  # the pointer over, not the click
    # Off the figure (left of its axis) nothing moves.
    QTest.mouseMove(canvas, QPoint(5, 40))
    assert canvas.hovered is None and canvas.pinned == pytest.approx(5.0, abs=0.03)


def test_the_arrow_keys_move_the_playhead_a_station_when_the_plot_has_the_keyboard(window, qtbot):
    plot = at_member(window)
    canvas = tab(window).canvas
    canvas.setFocus()
    here = plot.peak
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert canvas.pinned == pytest.approx(plot.x[here + 1])
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    assert canvas.pinned == pytest.approx(plot.x[here - 1])
    QTest.keyClick(canvas, Qt.Key.Key_Home)
    assert canvas.pinned == 0.0
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    assert canvas.pinned == 0.0  # not past the end
    QTest.keyClick(canvas, Qt.Key.Key_End)
    assert canvas.pinned == pytest.approx(plot.length)
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert canvas.pinned == pytest.approx(plot.length)
    assert "x = 6.00 m" in canvas.accessibleDescription()


def test_the_playhead_goes_back_to_the_peak_for_another_member_but_stays_for_the_same(window):
    at_member(window)
    canvas = tab(window).canvas
    canvas.pinned = 1.0
    window.view.choose("Shear Vz")  # another force of the same member: a new playhead
    assert canvas.pinned is None
    canvas.pinned = 1.0
    window.view.choose("Shear Vz")
    assert canvas.pinned == 1.0
    window.select(("member", 3))
    assert canvas.pinned is None


# ---- modal studies ----------------------------------------------------------------------

def test_a_modal_plot_has_the_stepper_modes_playhead_and_a_click_chooses_one(window):
    solved(window)
    window.choose_study(runs.MODAL)
    canvas = tab(window).canvas
    count = len(plotted(window).values)
    assert count >= 4 and plotted(window).current == 0 and canvas.position() == 1.0
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=pixel_of(window, 3.0))
    assert window.view.modes[rules.MODES] == 2 and plotted(window).current == 2
    assert canvas.position() == 3.0 and window.stepper.noun == "mode"
    window.stepper.stepped.emit(4)  # the stepper's, the other way
    assert plotted(window).current == 4 and window.view.modes[rules.MODES] == 4
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    assert window.view.modes[rules.MODES] == 3 and plotted(window).current == 3
    QTest.keyClick(canvas, Qt.Key.Key_End)
    assert plotted(window).current == count - 1
    QTest.keyClick(canvas, Qt.Key.Key_Home)
    assert plotted(window).current == 0
    assert f"mode 1: +{diagrams.signed(float(plotted(window).values[0]))[1:]} Hz" in (
        canvas.accessibleDescription())


def test_a_buckling_plot_does_the_same_with_load_factors(window):
    solved(window)
    window.choose_study(runs.BUCKLING)
    plot = plotted(window)
    assert plot.unit == "" and plot.quantity == "Load factor"
    canvas = tab(window).canvas
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=pixel_of(window, 2.0))
    assert window.view.modes[rules.BUCKLING] == 1 and plotted(window).current == 1


# ---- Export plot -----------------------------------------------------------------------------

@pytest.mark.parametrize("suffix", ["png", "svg"])
def test_export_plot_writes_a_picture_by_the_names_ending(window, dialogs, tmp_path, suffix):
    at_member(window)
    path = tmp_path / f"beam.{suffix}"
    dialogs.answers.append(("save_path", str(path)))
    window.results_panel.export_button.click()
    assert dialogs.asked[-1][:2] == ("save_path", "Export plot")
    assert dialogs.asked[-1][2].endswith("Portal frame plot.png")
    data = path.read_bytes()
    if suffix == "png":
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        from PIL import Image

        image = Image.open(path)
        assert image.width >= 2 * tab(window).canvas.width() - 4  # at twice the screen's px
    else:
        text = data.decode("utf-8")
        assert "<svg" in text and "Bending moment" in text
    assert window.message.text() == f"Plot saved to {path}"
    assert window.event_log.entries[-1].text == f"Saved the plot to {path}"


def test_export_plot_writes_the_numbers_as_csv_and_a_name_with_no_ending_is_a_png(
        window, dialogs, tmp_path):
    plot = at_member(window)
    path = tmp_path / "beam.csv"
    dialogs.answers.append(("save_path", str(path)))
    assert window.export_plot()
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["x (m)", "Bending moment My (kN·m)", "Shear Vz (kN)"]
    assert len(rows) == 1 + len(plot.x)
    assert float(rows[1 + plot.peak][1]) == pytest.approx(38.64, abs=0.01)
    assert float(rows[1][0]) == 0.0 and float(rows[-1][0]) == pytest.approx(6.0)
    bare = tmp_path / "bare"
    dialogs.answers.append(("save_path", str(bare)))
    assert window.export_plot()
    assert (tmp_path / "bare.png").read_bytes()[:4] == b"\x89PNG"


def test_export_plot_of_modes_in_csv_and_with_nothing_to_plot_or_a_cancel_or_a_failure(
        window, dialogs, tmp_path):
    window.new_example("Portal frame (2D)")
    assert not window.export_plot()  # nothing to plot: told so, no file dialog
    assert dialogs.asked[-1][0] == "info" and dialogs.asked[-1][2] == plots.NO_MEMBER
    assert not window.results_panel.export_button.isEnabled()
    solved(window)
    window.choose_study(runs.MODAL)
    assert window.results_panel.export_button.isEnabled()
    path = tmp_path / "modes.csv"
    dialogs.answers.append(("save_path", str(path)))
    assert window.export_plot()
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["Mode", "Frequency (Hz)"] and len(rows) == 1 + len(
        window.session.results.modal.frequencies)
    dialogs.answers.append(("save_path", None))
    assert not window.export_plot()  # cancelled: nothing written
    dialogs.answers.append(("save_path", str(tmp_path / "missing" / "x.png")))
    assert not window.export_plot()
    assert dialogs.asked[-1][0] == "error" and dialogs.asked[-1][1] == "Couldn't export the plot"


def test_the_exports_file_dialog_offers_the_three_formats():
    assert PLOT_FILES == "PNG picture (*.png);;SVG picture (*.svg);;CSV for Excel (*.csv)"


# ---- Maximise, the look, the keys ---------------------------------------------------------

def test_maximise_gives_the_plot_the_whole_middle_and_it_is_drawn_taller(window, qtbot):
    at_member(window)
    canvas = tab(window).canvas
    qtbot.waitUntil(lambda: canvas.height() > 0)
    before = canvas.height()
    window.results_panel.tabs.maximise_button.click()
    qtbot.waitUntil(lambda: canvas.height() > before + 100, timeout=2000)
    lay = canvas.layout()
    assert lay.panels[0][1] - lay.panels[0][0] > 60 and lay.foot > 200  # the panels took it
    canvas.repaint()
    assert canvas._image.height() >= canvas.height()
    window.results_panel.tabs.maximise_button.click()
    qtbot.waitUntil(lambda: canvas.height() == before, timeout=2000)


@pytest.mark.parametrize("name", ["daylight", "midnight"])
def test_a_new_look_redraws_the_plot_in_its_colours(window, qtbot, name):
    at_member(window)
    canvas = tab(window).canvas
    canvas.show()
    qtbot.wait(30)
    window.look_actions["drafting" if name == "daylight" else "daylight"].trigger()
    canvas.repaint()
    before = canvas._image.copy()
    draws = canvas.draws
    window.look_actions[name].trigger()
    canvas.repaint()
    assert canvas.draws > draws and canvas._image != before
    panel = window.look.theme.color("diagPos")
    pixels = canvas._image.convertToFormat(canvas._image.Format.Format_RGB888)
    # The curve is drawn in this look's sagging colour somewhere.
    found = False
    for y in range(0, pixels.height(), 2):
        for x in range(0, pixels.width(), 3):
            c = pixels.pixelColor(x, y)
            if near((c.red(), c.green(), c.blue()), (panel.r, panel.g, panel.b), 6):
                found = True
                break
        if found:
            break
    assert found


def test_matplotlib_is_loaded_only_when_a_figure_is_first_drawn(window):
    backend = tab(window).backend
    assert backend._mpl is None  # nothing was drawn: the tab never showed a plot
    at_member(window)
    window.results_panel.tabs.setCurrentIndex(PLOT)
    tab(window).canvas.show()
    tab(window).canvas.repaint()
    assert backend._mpl is not None


# ---- speed --------------------------------------------------------------------------------------

def test_selecting_member_after_member_on_20000_members_is_quick_and_draws_only_while_shown(
        window, qtbot):
    window.session.load(big(20_000))
    results = fake_results(20_000)
    window.session._results = results  # as the session keeps them; the tables aren't made
    window.view.results = results
    canvas = tab(window).canvas
    window.results_panel.tabs.setCurrentIndex(2)  # the Log: the plot isn't showing
    before = canvas.draws
    started = time.perf_counter()
    for member in range(1, 41):
        window.select(("member", member))
    elapsed = time.perf_counter() - started
    assert canvas.draws == before  # nothing was drawn while its tab was hidden
    assert elapsed < 4.0, elapsed  # 40 selections in a model of 20,000, with all they update
    assert isinstance(plotted(window), plots.MemberPlot) and plotted(window).member == 40
    window.results_panel.tabs.setCurrentIndex(PLOT)
    canvas.repaint()
    assert canvas.draws == before + 1
    started = time.perf_counter()
    for member in range(41, 61):
        window.select(("member", member))
        canvas.repaint()
    per_member = (time.perf_counter() - started) / 20
    assert per_member < 0.35, per_member  # shown: drawn each time, in a fraction of a second
    assert canvas.draws == before + 21


def test_working_out_a_members_plot_costs_nothing_next_to_drawing_it(window):
    window.session.load(big(20_000))
    results = fake_results(20_000)
    started = time.perf_counter()
    for member in range(1, 2001):
        plots.plot_for(window.session.project, results, ("member", member), rules.MODEL,
                       runs.STATIC, {})
    assert (time.perf_counter() - started) / 2000 < 0.002


# ---- how the figure is laid out -----------------------------------------------------------------

def test_the_figure_scales_like_the_mockups_svg_to_fit_but_not_up_nor_below_readable(window):
    """Its text and offsets follow the mockup's 820 by 150 drawing, scaled by the least of
    width / 820 and height / 150, never above 1 nor below 0.85 unless the height is less; the x
    axis alone takes a wider figure, and the panels height over 150 (two thirds to the first)."""
    from flexus.gui.qt.plot import READABLE, layout_for

    plot = at_member(window)
    assert layout_for(plot, 802, 150).s == pytest.approx(802 / 820)  # the mockup's own size
    assert layout_for(plot, 1400, 150).s == 1.0  # wider: the text doesn't grow
    assert layout_for(plot, 400, 150).s == READABLE == 0.85  # narrow: not smaller than readable
    assert layout_for(plot, 400, 100).s == pytest.approx(100 / 150)  # too low for even that
    wide, tall = layout_for(plot, 1400, 150), layout_for(plot, 1400, 450)
    assert wide.right - wide.left > 1300 and wide.right == 1400 - 12
    assert tall.s == 1.0 and tall.foot - wide.foot == pytest.approx(300)
    first, second = tall.panels
    assert first[1] - first[0] == pytest.approx(60 + 200) and second[1] - second[0] == (
        pytest.approx(30 + 100))
    assert layout_for(plot, 1400, 150, meet=True).left == pytest.approx((1400 - 820) / 2 + 56)


# ---- the review's findings ---------------------------------------------------------------------

def mode_plot(count, current=0):
    return plots.ModePlot(rules.MODES, np.linspace(5.0, 90.0, count), "Hz", current)


def a_canvas(qtbot, plot, size=(876, 104)):
    from flexus.gui.qt.plot import MplBackend, PlotCanvas

    canvas = PlotCanvas(MplBackend())
    qtbot.addWidget(canvas)
    canvas.resize(*size)
    canvas.set_plot(plot)
    canvas.show()
    return canvas


def test_a_hover_that_outlives_its_plot_is_dropped_or_held_inside_the_new_one(window, qtbot):
    """Member 2's playhead at 5.9 m, then another member (4 m), the buckling study (3 modes): the
    pointer's place isn't a place of those, and nothing reads past their ends."""
    plot = at_member(window)
    canvas = tab(window).canvas
    canvas.show()
    canvas.hovered = 5.9
    window.select(("member", 1))
    shorter = plotted(window)
    assert shorter.length < 5.9 and canvas.hovered is None
    assert canvas.position() == pytest.approx(shorter.x[shorter.peak])
    assert "x = 5.90" not in canvas.accessibleDescription()
    # Whatever sets it, what is drawn and read is inside the plot.
    canvas.hovered = 5.9
    assert canvas.position() == pytest.approx(shorter.length)
    assert f"x = {shorter.length:.2f} m" in canvas.readout()
    canvas.repaint()
    window.select(("member", 2))
    assert plotted(window).identity == plot.identity
    canvas.hovered = 5.9
    window.choose_study(runs.BUCKLING)  # was an IndexError, at the next paint
    assert canvas.hovered is None
    canvas.repaint()
    assert "mode" in canvas.readout()
    canvas.hovered = 5.9
    assert canvas.position() == float(len(plotted(window).values))  # held to the last mode
    assert f"mode {len(plotted(window).values)}" in canvas.readout()
    canvas.repaint()


def test_a_hover_over_a_mode_that_is_gone_when_the_study_has_fewer_modes_is_dropped(qtbot):
    canvas = a_canvas(qtbot, mode_plot(8, 5))
    canvas.hovered = 6.0
    canvas.repaint()
    canvas.set_plot(mode_plot(3))  # the modes were edited to 3 and the study run again
    assert canvas.hovered is None and canvas.position() == 1.0
    canvas.repaint()
    canvas.hovered = 6.0  # however it came
    assert canvas.position() == 3.0 and "mode 3" in canvas.readout()
    canvas.repaint()
    canvas.hovered = -2.0
    assert canvas.position() == 1.0


def test_a_skipped_study_plots_what_the_run_said_of_it_not_to_run_it(window):
    window.new_example("Cantilever beam")
    window.run_analysis()
    assert window.session.results.buckling is None
    window.choose_study(runs.BUCKLING)
    text = plotted(window).text
    assert text != plots.NO_RESULTS
    assert text.startswith("Buckling was skipped: ") and text.endswith(".")
    assert tab(window).message.text() == text and not tab(window).shows
    window.choose_study(runs.MODAL)
    assert plotted(window).kind == "modes"  # the modal study wasn't skipped
    # Not run at all: it still says to run.
    window.new_example("Cantilever beam")
    window.choose_study(runs.BUCKLING)
    assert plotted(window).text == plots.NO_RESULTS
    note = "Natural frequencies skipped: the model has no mass. Add a density."
    results = type("R", (), {"modal": None, "buckling": None, "notes": [note]})()
    assert plots.plot_for(None, results, None, rules.MODES, runs.MODAL, {}).text == (
        "Natural frequencies were skipped: the model has no mass. Add a density.")


def test_a_force_that_is_zero_everywhere_says_so_instead_of_made_up_ticks(window, qtbot):
    from flexus.gui.qt.plot import MplBackend

    at_member(window)
    window.view.choose("Torsion T")  # the portal frame is planar: no torsion anywhere
    plot = plotted(window)
    assert plot.top.force.key == "T" and plot.top.zero and not plot.top.values.any()
    figure, _ = MplBackend()._figure(plot, window.look, 876, 104, 1.0, plot.x[plot.peak],
                                     solid=False, meet=True)
    words = [t.get_text() for t in figure.axes[0].texts]
    assert diagrams.ZERO_TEXT in words
    assert not any("−" in t for t in words)  # no -2 ... 2 of a scale made up
    assert not any(t.endswith("kN") and t[:1] in "+−0" for t in words)  # no reading of the zero
    # A force that isn't zero keeps its scale.
    window.view.choose("Bending moment My")
    figure, _ = MplBackend()._figure(plotted(window), window.look, 876, 104, 1.0, 1.0,
                                     solid=False, meet=True)
    words = [t.get_text() for t in figure.axes[0].texts]
    assert diagrams.ZERO_TEXT not in words and "−50" in words


def test_hovering_draws_only_the_playhead_and_the_picture_is_that_of_a_full_redraw(
        window, qtbot):
    """The figure but for the playhead, its dot and ring, its readout and the x chip is kept and
    restored; what is drawn on it is the very picture drawing everything gives, at any ratio."""
    from flexus.gui.qt.plot import MplBackend

    plot = at_member(window)
    fast, full = MplBackend(), MplBackend(blit=False)
    look = window.look
    for ratio in (1.0, 1.25, 2.0):
        for at, both in ((plot.x[plot.peak], False), (0.0, True), (1.234, True), (6.0, True),
                         (4.1, False)):
            a = fast.render(plot, look, 876, 104, ratio, at, both, True)
            b = full.render(plot, look, 876, 104, ratio, at, both, True)
            assert a.size() == b.size() and a == b, (ratio, at, both)
    drawn = fast.drawn
    fast.render(plot, look, 876, 104, 2.0, 3.3, True, True)
    assert fast.drawn == drawn  # a move draws no whole figure again
    fast.render(plot, look, 700, 104, 2.0, 3.3, True, True)  # another size does
    assert fast.drawn == drawn + 1
    modes = mode_plot(8, 2)
    for at in (1.0, 3.0, 8.0):
        assert fast.render(modes, look, 876, 104, 1.0, at, True, True) == full.render(
            modes, look, 876, 104, 1.0, at, True, True)
    # What was drawn last, the playhead of the move before, isn't left in the kept picture.
    fast.render(plot, look, 876, 104, 1.0, 1.0, True, True)
    assert fast.render(plot, look, 876, 104, 1.0, 5.0, True, True) == full.render(
        plot, look, 876, 104, 1.0, 5.0, True, True)


def test_a_move_of_the_pointer_costs_a_fraction_of_drawing_the_figure(window, qtbot):
    from flexus.gui.qt.plot import MplBackend

    plot = at_member(window)
    fast, full = MplBackend(), MplBackend(blit=False)
    look = window.look
    full.render(plot, look, 876, 104, 1.0, 1.0, True, True)  # loads matplotlib and the fonts
    fast.render(plot, look, 876, 104, 1.0, 1.0, True, True)
    started = time.perf_counter()
    for k in range(10):
        full.render(plot, look, 876, 104, 1.0, 0.5 + 0.1 * k, True, True)
    whole = (time.perf_counter() - started) / 10
    started = time.perf_counter()
    for k in range(20):
        fast.render(plot, look, 876, 104, 1.0, 0.5 + 0.1 * k, True, True)
    move = (time.perf_counter() - started) / 20
    if whole > 0.4:
        pytest.skip("this machine draws a figure too slowly to time a move on")
    assert move < 0.04 and move < whole / 2, (move, whole)


def test_export_while_the_plot_was_never_shown_is_the_size_the_tab_would_have(
        window, dialogs, tmp_path, qtbot):
    from PIL import Image

    solved(window)
    window.select(("member", 2))
    tabs = window.results_panel.tabs
    tabs.setCurrentIndex(2)  # the Log is current, and the window then changes size: the Plot
    window.resize(window.width() + 240, window.height() + 90)  # tab, hidden, keeps its old one
    qtbot.wait(80)
    assert tab(window).canvas.width() < tabs.currentWidget().width() - 100
    sizes = []
    panel = window.results_panel
    for k, index in enumerate((2, PLOT, "table")):
        if index == "table":
            panel.open_table(window._solved.tables[0].title)
        else:
            tabs.setCurrentIndex(index)
        qtbot.wait(50)
        path = tmp_path / f"{k}.png"
        dialogs.answers.append(("save_path", str(path)))
        assert window.export_plot()
        sizes.append(Image.open(path).size)
        if k == 0:
            assert not tab(window).canvas.isVisible()
    canvas = tab(window).canvas
    tabs.setCurrentIndex(PLOT)
    qtbot.wait(50)
    assert canvas.isVisible() and canvas.width() > 100
    assert sizes[0] == sizes[1] == (2 * canvas.width(), 2 * (canvas.height() + 34))
    assert sizes[2][0] == sizes[0][0] and abs(sizes[2][1] - sizes[0][1]) <= 2  # the rule's row

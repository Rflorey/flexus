"""The window's side panels and status bar: the Browser's rows of the model's parts, with
how many of each; Properties, with what the 3D view picked, what the results say of it and
the study's settings, laid out as the mockups (docs/design/mockups/Main.dc.html) lay it out;
and the status bar, which says what is selected and how long the analysis took."""

import math
import sys

import numpy as np
import pytest
from PySide6.QtCore import QPoint

from flexus.app import templates, viz
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.gui import themes
from flexus.gui.qt.chrome import restyle_all, text_width
from flexus.gui.qt.look import Look, current
from flexus.gui.qt.panels import TreeRow, part_counts, picked_titles
from flexus.gui.qt.window import PROPERTIES_WIDTH, seconds

from .edits import edit
from .pictures import rgb

WIDTH, HEIGHT = 1440, 900  # the mockups' window


def at(window, widget):
    """``widget``'s place in the window: (x, y, width, height)."""
    corner = widget.mapTo(window, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


def ink(pixels, box, threshold=60):
    """Which pixels of ``box`` (x0, y0, x1, y1) in ``pixels`` are drawn on: those far from
    the box's commonest colour, its background."""
    x0, y0, x1, y1 = box
    part = pixels[y0:y1, x0:x1].astype(int)
    colours, counts = np.unique(part.reshape(-1, 3), axis=0, return_counts=True)
    return np.abs(part - colours[counts.argmax()]).max(axis=2) > threshold


def runs(flags):
    """The (first, last) index of each run of True in ``flags``."""
    found = []
    for index in np.flatnonzero(flags):
        if found and index == found[-1][1] + 1:
            found[-1][1] = index
        else:
            found.append([index, index])
    return [tuple(run) for run in found]


@pytest.fixture(params=themes.NAMES)
def mocked(request, window, qtbot):
    """The window in the look ``request.param``, at the mockups' size and laid out as it
    starts, with the portal frame solved and its member 1 picked, as the mockups show a
    member, and a picture of it."""
    look = Look(request.param)
    window.look_actions[look.name].trigger()
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(look.px("titleH")))
    window.reset_layout()
    window.new_example("Portal frame (2D)")
    window.run_analysis()  # the tests' runner solves at once
    window.view.viewport.picked.emit(("member", 1))
    qtbot.waitUntil(lambda: window.properties.width() == PROPERTIES_WIDTH, timeout=1000)
    return window, look, rgb(window.grab().toImage())


# ---- the Browser ------------------------------------------------------------------------------

def test_the_browser_counts_the_models_parts(window):
    window.new_example("Portal frame (2D)")
    assert window.model_panel.counts() == {
        "Geometry": "3 members · 4 nodes", "Materials": "Steel", "Sections": "2",
        "Supports": "2", "Connections": "0 releases", "Loads": "2 loads"}
    window.new_example("3D frame")
    assert window.model_panel.counts() == {
        "Geometry": "8 members · 8 nodes", "Materials": "Steel", "Sections": "2",
        "Supports": "4", "Connections": "0 releases", "Loads": "3 loads"}


#: Where the mockups put the Browser's Geometry count, from its row's top: its ink's first
#: and last rows (fea-*.webp). CSS centres its line from the font's own ascent and descent.
COUNT_ROWS = {"daylight": (9, 17), "drafting": (7, 15), "graphite": (8, 16), "midnight": (9, 17)}


def test_the_browsers_counts_sit_on_the_mockups_line(mocked):
    """Qt's AlignVCenter, from the whole pixels hinting rounds a font's metrics to, put them a
    pixel lower than the mockups in every look (review). On Linux, whose fonts are hinted
    more lightly, within a pixel."""
    window, look, pixels = mocked
    row = next(row for row in window.findChildren(TreeRow) if row.title == "Geometry")
    x, y, w, h = at(window, row)
    lines = np.flatnonzero(ink(pixels, (x + w - 120, y, x + w - 6, y + h), 40).any(axis=1))
    found, wanted = (int(lines[0]), int(lines[-1])), COUNT_ROWS[look.name]
    if sys.platform == "win32":
        assert found == wanted
    else:
        assert all(abs(a - b) <= 1 for a, b in zip(found, wanted, strict=True)), found


def test_part_counts_say_one_and_many_and_name_a_single_material():
    project = Project()
    project.nodes = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    project.materials = {"S355 steel": MaterialDef(E=210e9, nu=0.3)}
    project.sections = {"Box": SectionDef(shape="rectangle", params={"b": 0.1, "h": 0.2})}

    def member(releases):
        return MemberDef(start=1, end=2, section="Box", material="S355 steel",
                         releases=releases)

    project.members = {1: member("both")}
    counts = part_counts(project)
    assert counts["Geometry"] == "1 member · 2 nodes" and counts["Materials"] == "S355 steel"
    assert counts["Connections"] == "2 releases" and counts["Loads"] == "0 loads"
    project.members = {1: member("end")}
    assert part_counts(project)["Connections"] == "1 release"
    project.members = {1: member("start"), 2: member("end"), 3: member("both"),
                       4: member("none")}
    assert part_counts(project)["Connections"] == "4 releases"


def test_examples_are_counted_too(window):
    for name in templates.EXAMPLES:
        window.new_example(name)
        assert window.model_panel.counts() == part_counts(window.session.project)


def test_a_long_count_gives_way_to_the_rows_name(qtbot):
    """As a single material's name, which may be 40 characters: it is cut short with "…"
    rather than drawn over the name and the icon."""
    look = current()
    pictures = []
    for count in ("", "M" * 40):
        row = TreeRow("Materials", "material")
        qtbot.addWidget(row)
        restyle_all(row, look)
        row.resize(270, round(look.px("rowH")))
        row.set_count(count)
        pictures.append(rgb(row.grab().toImage()))
    alone, crowded = pictures
    name_end = math.ceil(46 + text_width(look.font("fs", 400), "Materials"))
    # The icon and the name are drawn whole, as with no count beside them...
    assert (crowded[:, :name_end] == alone[:, :name_end]).all()
    # ...and the count, cut short, starts past them and ends 6 px from the row's right.
    drawn = runs(ink(crowded, (name_end, 0, 270, crowded.shape[0])).any(axis=0))
    assert drawn and drawn[0][0] + name_end >= name_end + 6
    assert 270 - 6 - 3 <= drawn[-1][1] + name_end < 270 - 6


# ---- Properties --------------------------------------------------------------------------------

def test_picking_a_member_shows_it_in_properties_and_the_status_bar(window):
    window.new_example("Portal frame (2D)")
    panel = window.properties_panel
    assert panel.picked is None and panel.empty.isVisible() and not window.selected.isVisible()
    window.view.viewport.picked.emit(("member", 2))
    assert picked_titles(("member", 2), window.session.project) == (
        "Member 2", "Node 2 to 3 · 6 m · IPE 300")
    assert panel.picked == ("member", 2) and panel.title.text() == "Member 2"
    assert panel.subtitle.text() == "Node 2 to 3 · 6 m · IPE 300"
    assert not panel.empty.isVisible()
    assert panel.results_rows.rows == [] and not panel.results_rows.isVisible()  # no results yet
    assert window.selected.isVisible() and window.selected.text() == "1 member selected"
    window.view.viewport.picked.emit(("node", 1))
    assert panel.title.text() == "Node 1" and panel.subtitle.text() == "At (0, 0, 0) m"
    assert window.selected.text() == "1 node selected"
    window.view.viewport.picked.emit(None)
    assert panel.picked is None and panel.empty.isVisible() and not window.selected.isVisible()


def test_after_a_run_properties_lists_what_the_results_say_and_how_long_it_took(window):
    window.new_example("Portal frame (2D)")
    window.view.viewport.picked.emit(("member", 1))
    window.run_analysis()  # the tests' runner solves at once
    panel, results = window.properties_panel, window.session.results
    project = window.session.project
    assert panel.results_rows.isVisible() and panel.results_title.isVisible()
    assert panel.results_title.text() == panel.look.label_text("Results")
    # The member's axial force, which varies along it, and its peak stress: what the 3D
    # view's readout says of it.
    (_, high, _), (_, low, _), (_, stress, _) = rows = panel.results_rows.rows
    assert [(name, unit) for name, _, unit in rows] == [
        ("N max", "kN"), ("N min", "kN"), ("Peak stress", "MPa")]
    assert viz.readout(("member", 1), project, results).endswith(
        f"; N {low} to {high} kN, peak stress {stress} MPa")
    # A support: how far it moves, which is not at all, and what it holds the frame with.
    window.view.viewport.picked.emit(("node", 1))
    rows = panel.results_rows.rows
    assert rows[0] == ("Movement", "0", "mm")
    said = viz.readout(("node", 1), project, results)
    forces = ", ".join(f"{name} {value}" for name, value, unit in rows if unit == "kN")
    moments = ", ".join(f"{name} {value}" for name, value, unit in rows if unit == "kN·m")
    assert said.endswith(f"; doesn't move; reaction {forces} kN, {moments} kN·m")
    # A node that moves: in all, then along each axis.
    window.view.viewport.picked.emit(("node", 2))
    rows = panel.results_rows.rows
    assert [name for name, _, _ in rows] == ["Movement", "ux", "uy", "uz"]
    assert viz.readout(("node", 2), project, results).endswith(
        f"; moves {rows[0][1]} mm (" + ", ".join(f"{n} {v}" for n, v, _ in rows[1:]) + ")")
    assert window.solved_item.isVisible() and window.solved_item.text().startswith("Solved in ")
    edit(window)  # which drops the results
    assert not window.solved_item.isVisible() and panel.results_rows.rows == []
    assert not panel.results_rows.isVisible() and not panel.results_rule.isVisible()
    assert panel.picked == ("node", 2)  # still picked, as the view still marks it


def test_a_pick_of_what_is_no_longer_there_shows_nothing(window):
    window.new_example("Portal frame (2D)")
    window.view.viewport.picked.emit(("member", 99))
    assert window.properties_panel.picked is None and not window.selected.isVisible()


def test_properties_is_laid_out_as_the_mockups(mocked):
    """Main.dc.html's Properties, in px from the panel's top under its title: the head 6 px
    down, the tile centred on a 20 px title over a 16 px subtitle, 12 px over a rule; the
    Results section 16 px in from its rules, its title 14 px high, 6 px over its rows of 26
    px; Study settings 8 px under its rule, a header row 30 px high with Edit at its right,
    3 px down, over its rows."""
    window, look, _ = mocked
    panel = window.properties_panel
    pad, width = round(look.px("padX")), panel.width()
    inner = width - 2 * pad

    def place(widget):
        return at(panel, widget)

    assert place(panel.tile) == (pad, 8, 32, 32)
    assert place(panel.title) == (pad + 42, 6, width - pad - 42 - pad, 20)
    assert place(panel.subtitle) == (pad + 42, 26, width - pad - 42 - pad, 16)
    assert place(panel.rule) == (0, 54, width, 1)
    rows = len(panel.results_rows.rows)
    assert rows == 3 and panel.results_title.isVisible()
    assert place(panel.results_title) == (pad, 55 + 16, inner, 14)
    assert place(panel.results_rows) == (pad, 55 + 16 + 14 + 6, inner, 26 * rows)
    rule = 55 + 16 + 14 + 6 + 26 * rows + 16
    assert place(panel.results_rule) == (0, rule, width, 1)
    header = rule + 1 + 8
    assert place(panel.settings_toggle)[:2] == (pad, header)
    assert panel.settings_toggle.height() == 30
    x, y, edit_width, edit_height = place(panel.edit)
    assert (x + edit_width, y, edit_height) == (width - pad, header + 3, 24)
    settings = panel.settings_rows
    assert place(settings) == (pad, header + 30, inner, settings.heightForWidth(inner))
    assert settings.isVisible() and settings.height() > 4 * 26 - 1


def test_properties_draws_its_tables_and_headers_where_the_mockups_do(mocked):
    """Measured in the window's picture. Study settings: the chevron, 14 px, at the left of
    its header and the title 20 px in; the values 9 px past the first 32 % of the width.
    Results: the values right-aligned at 57 % of it, the units 8 px past them."""
    window, look, pixels = mocked
    panel = window.properties_panel
    pad = round(look.px("padX"))
    left, top, width, _ = at(window, panel)
    inner = width - 2 * pad
    # Study settings' header: the chevron's ink in its first 14 px, then the title's.
    _, y, _, _ = at(window, panel.settings_toggle)
    header = runs(ink(pixels, (left, y, left + width // 2, y + 30)).any(axis=0))
    chevron, title = header[0], header[1]
    assert left + pad <= chevron[0] + left and chevron[1] + left < left + pad + 14
    assert left + pad + 20 <= title[0] + left <= left + pad + 22
    # Its values, each a line in the column 9 px past the first 32 % of the width.
    x, y, _, height = at(window, panel.settings_rows)
    column = x + 0.32 * inner + 9
    near = math.floor(column) - 3
    values = ink(pixels, (near, y, x + inner, y + height))
    starts = [near + np.flatnonzero(values[first:last + 1].any(axis=0))[0]
              for first, last in runs(values.any(axis=1))]
    assert len(starts) == 4 and all(column - 1 <= start <= column + 2 for start in starts)
    # Results: each value ends at 57 % of the width, its unit starts 8 px past that.
    x, y, _, _ = at(window, panel.results_rows)
    edge = x + 0.57 * inner
    for row in range(len(panel.results_rows.rows)):
        box = (x, y + 26 * row, x + inner, y + 26 * row + 26)
        drawn = [(x + first, x + last) for first, last in runs(ink(pixels, box).any(axis=0))]
        value = [run for run in drawn if x + 0.32 * inner < run[1] < edge + 1]
        unit = [run for run in drawn if run[0] > edge]
        assert edge - 3 <= value[-1][1] < edge
        assert edge + 8 <= unit[0][0] <= edge + 8 + 2


def test_study_settings_rows_show_after_each_change(window, qtbot):
    """They are drawn as soon as they change, not only once something lays the panel out
    again: after an example, New, and an edit of the settings."""
    panel = window.properties_panel
    rows = panel.settings_rows

    def drawn_lines():
        x, y, width, height = at(window, rows)
        pixels = rgb(window.grab().toImage())
        return len(runs(ink(pixels, (x, y, x + width, y + height)).any(axis=1)))

    for change in (lambda: window.new_example("Portal frame (2D)"), window.new,
                   lambda: edit(window)):
        change()
        qtbot.wait(20)  # as after a click, events run
        assert rows.isVisible() and rows.height() == rows.heightForWidth(rows.width()) > 0
        assert drawn_lines() >= 4  # a line or more for each of the four settings
    assert rows.values()[3] == ("Modes", str(window.session.project.settings.modes))


def test_properties_places_its_parts_again_when_they_change_size(window, qtbot):
    """As when they take a new look after the panel has, which stays as large: here the
    Study settings title, narrower in Drafting's small capitals than in Daylight's."""
    window.look_actions["daylight"].trigger()
    panel = window.properties_panel
    toggle = panel.settings_toggle
    qtbot.waitUntil(lambda: toggle.width() == toggle.sizeHint().width(), timeout=1000)
    wide, size = toggle.width(), panel.size()
    restyle_all(panel, Look("drafting"))
    qtbot.waitUntil(lambda: toggle.width() == toggle.sizeHint().width() < wide, timeout=1000)
    assert panel.size() == size


def test_study_settings_fold_away_under_their_chevron(window):
    toggle, rows = window.properties_panel.settings_toggle, window.properties_panel.settings_rows

    def chevron():
        """The chevron's ink: (width, height)."""
        x, y, _, height = at(window, toggle)
        drawn = ink(rgb(window.grab().toImage()), (x, y, x + 14, y + height))
        across, down = runs(drawn.any(axis=0)), runs(drawn.any(axis=1))
        return across[-1][1] - across[0][0] + 1, down[-1][1] - down[0][0] + 1

    wide, high = chevron()
    assert toggle.isChecked() and rows.isVisible() and wide > high  # pointing down
    toggle.click()
    wide, high = chevron()
    assert not toggle.isChecked() and not rows.isVisible() and high > wide  # pointing right
    toggle.click()
    assert rows.isVisible() and rows.height() > 0


def test_the_study_settings_fold_answers_the_keyboard(window, qtbot):
    """As every command: Tab reaches it, with the keyboard's ring, and Space folds the
    settings away and back (review: once a click folded them, the keyboard couldn't)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    toggle, rows = window.properties_panel.settings_toggle, window.properties_panel.settings_rows
    assert toggle.focusPolicy() & Qt.FocusPolicy.TabFocus
    with qtbot.waitActive(window):
        window.activateWindow()
    toggle.setFocus(Qt.FocusReason.TabFocusReason)  # as Tab gives it
    assert toggle.hasFocus() and toggle.shows_ring()
    QTest.keyClick(toggle, Qt.Key.Key_Space)
    assert not toggle.isChecked() and not rows.isVisible()
    QTest.keyClick(toggle, Qt.Key.Key_Space)
    assert toggle.isChecked() and rows.isVisible()


# ---- the status bar ---------------------------------------------------------------------------

def test_how_long_an_analysis_took_is_said_to_a_tenth_of_a_second_under_ten():
    assert [seconds(s) for s in (0.04, 0.42, 4.25, 9.94, 9.96, 42.4)] == [
        "0.0 s", "0.4 s", "4.2 s", "9.9 s", "10 s", "42 s"]


def test_a_value_too_wide_for_its_column_keeps_to_it(qtbot):
    """In Properties' Results, at the narrowest the panel goes, a value ends in an ellipsis
    rather than running left over the names (review: "F6.597")."""
    from flexus.gui.qt.look import apply
    from flexus.gui.qt.panels import ResultRows
    from flexus.gui.qt.study import FIRST_COLUMN
    from PySide6.QtWidgets import QApplication

    apply(QApplication.instance(), Look("daylight"))
    rows = ResultRows()
    qtbot.addWidget(rows)
    rows.set_look(Look("daylight"))
    rows.show_rows([("", "-12345.678", "kN"), ("", "6.597", "mm")])  # names left out
    width = 110
    rows.resize(width, rows.heightForWidth(width))
    pixels = rgb(rows.grab().toImage()).astype(int)
    first = FIRST_COLUMN * width
    left_of_values = pixels[:, :math.floor(first) - 1]
    assert np.abs(left_of_values - pixels[0, -1]).max() < 60


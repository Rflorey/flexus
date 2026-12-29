"""An envelope's results in the window, through the real widgets: the envelope and each of its
combinations chosen on the study card, with the stepper and by Properties' links, which always
agree; what the 3D view, the plot, Properties, the tables and the files saved say of each; one
combination shown as a study of it alone is; a combination with nothing in compression; results
that an edit made out of date; and a model of 20,000 members. The window runs each analysis at
once here (conftest.py's InlineJobRunner), and the 3D view is a NullViewport.
"""

import csv
import time
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import diagrams, inspector, reports
from flexus.app import views as rules
from flexus.app.results import Extremes, Results, StaticEnvelope
from flexus.core import linalg
from flexus.core.model.loads import LoadSet
from flexus.core.model.project import Combination, MemberLoad, StudyDef, StudyLoads
from flexus.gui.qt import stepper as strip
from flexus.gui.qt.properties import CombinationLink
from flexus.gui.qt.results import EXPORT_STALE
from flexus.gui.qt.studycard import LongMenu

from test_envelopes import STRENGTH, bridge, column

from .test_browser_fixes import big
from .test_diagrams_view import fake_results, roomy, shown_diagram
from .test_results3d import calls, drawn_result, solved

MY = "Bending moment My"
NAMES = [f"ULS-{k}" for k in range(1, 11)]
LEFT = Qt.MouseButton.LeftButton


def opened(window, project, *studies, run=True):
    """The window with ``project``, whose studies are ``studies``, StudyDefs numbered from 1, the
    first current, and with ``run``, solved."""
    project.studies = dict(enumerate(studies, 1))
    window.session.load(project)
    if run:
        window.run_all()
    return window


def enveloped(window, project=None, kind="static", elements=8, **how):
    """The window with the mockups' footbridge, or ``project``, solved for its strength
    envelope."""
    return opened(window, project or bridge(),
                  StudyDef("Strength envelope", kind, elements, 12, 3, STRENGTH), **how)


def heading(window):
    rows = window.browser_panel.model.top
    return next(row.count for row in rows if row.key == ("heading", "results"))


def qualifier(window):
    return next((s.qualifier for s in window.properties_panel.body.doc.sections
                 if s.key == "results"), None)


def said(window):
    """Which loads each part of the window says its results are of: the study card's menu, the
    stepper, the Browser and Properties."""
    words = window.stepper.words
    return (window.view.card.combination.shown,
            " ".join(text for text in (words.noun, words.count_text, "·", words.detail) if text),
            heading(window), qualifier(window))


def of(place):
    """What they all say of the envelope (None), or of the combination at ``place``."""
    if place is None:
        return ("Envelope", "Envelope · 10 combinations", "Strength envelope",
                "Strength envelope")
    name = NAMES[place]
    return name, f"Combination {place + 1} / 10 · {name}", name, name


def choose_combination(window, name):
    """Open the study card's menu of combinations with a click and choose ``name`` in it."""
    card = window.view.card
    QTest.mouseClick(card.combination, LEFT)
    assert card.combinations.isVisible()
    [action] = [a for a in card.combinations.actions() if a.text() == name]
    action.trigger()
    card.combinations.hide()


def links(window):
    """The links in Properties to combinations: {(the row's name, the combination): the link}."""
    return {(row.line.label, cell.accessibleName()): cell
            for row in window.properties_panel.section("results").rows for cell in row.cells
            if isinstance(cell, CombinationLink)}


def labels(window):
    """What the labels of the 3D view's diagram say, placed again as when the view is drawn."""
    window.view.viewport.rendered.emit()
    return [label.texts for label in window.view.peaks if not label.isHidden()]


def from_afar(window):
    """The mockups' size of window, with its 3D view looking at the bridge from so far that all
    of it shows: 20 px to the metre."""
    roomy(window).view.viewport.project = lambda points: (
        np.column_stack([40 + 20 * np.asarray(points)[:, 0], 300 - 20 * np.asarray(points)[:, 2]]),
        np.zeros(len(points)))
    return window


def results_text(window):
    """What Properties lists under Results, as text, without its title."""
    text = inspector.copy_text(replace(window.properties_panel.body.doc, sections=tuple(
        s for s in window.properties_panel.body.doc.sections if s.key == "results")))
    return text.splitlines()[2:]


# ---- choosing what is shown --------------------------------------------------------------------

def test_an_envelope_offers_itself_and_each_combination(window):
    enveloped(window)
    card, stepper = window.view.card, window.stepper
    window.select(("member", 7))
    assert card.isVisible() and card.combination.isVisible()
    assert card.combination.accessibleName() == "Combination shown"
    assert card.combination.options == ["Envelope", *NAMES]
    assert card.text().startswith("Static — Strength envelope")
    assert said(window) == of(None)
    assert (stepper.track.minimum(), stepper.track.maximum()) == (0, 10)
    assert not stepper.previous.isEnabled()
    assert all(c.isEnabled() for c in (stepper.play, stepper.next, stepper.track))
    assert [c.accessibleName() for c in (stepper.previous, stepper.play, stepper.next)] == [
        "Previous combination", "Play through the combinations", "Next combination"]
    study = next(row for row in window.browser_panel.model.top if row.key == ("study", 1))
    assert (study.label, study.subtitle) == ("Static — Strength envelope",
                                             "Finished · 10 combinations")


def test_the_card_the_stepper_and_the_links_always_agree(window):
    enveloped(window)
    window.select(("member", 7))
    window.view.choose(MY)
    stepper = window.stepper
    choose_combination(window, "ULS-3")
    assert said(window) == of(2)
    QTest.mouseClick(stepper.next, LEFT)
    assert said(window) == of(3)
    QTest.mouseClick(stepper.previous, LEFT)
    assert said(window) == of(2)
    stepper.track.setFocus()
    QTest.keyClick(stepper.track, Qt.Key.Key_End)
    assert said(window) == of(9) and not stepper.next.isEnabled()
    QTest.keyClick(stepper.track, Qt.Key.Key_Home)
    assert said(window) == of(None)
    # And from Properties, by a click and by the keyboard.
    QTest.mouseClick(links(window)["My", "ULS-1"], LEFT)
    assert said(window) == of(0)
    assert not links(window)  # one combination has today's rows
    choose_combination(window, "Envelope")
    link = links(window)["My", "ULS-3"]
    link.setFocus()
    QTest.keyClick(link, Qt.Key.Key_Space)
    assert said(window) == of(2)
    # The 3D view, the plot and the Browser's rows are the combination's at each step.
    assert not shown_diagram(window).envelope
    assert window.results_panel.plot.plot.subtitle.endswith("· ULS-3")


def test_choosing_a_combination_over_the_model_shows_its_result(window):
    enveloped(window)
    window.select(("member", 7))
    window.view.choose(rules.MODEL)
    assert not window.view.card.isVisible()
    QTest.mouseClick(links(window)["My", "ULS-1"], LEFT)
    assert window.view.show == rules.DEFLECTED and window.view.card.combination.shown == "ULS-1"


def test_each_study_keeps_its_own_combination(window):
    opened(window, bridge(2), StudyDef("Strength envelope", "static", 2, 12, 3, STRENGTH),
           StudyDef("Service envelope", "static", 2, 12, 3, StudyLoads("envelope", "service")),
           StudyDef("All loads", "static", 2, 12, 3))
    window.show_combination(4)
    window.choose_study(2)
    assert window.view.card.combination.options[:2] == ["Envelope", "SLS-1"]
    assert window.view.card.combination.shown == "Envelope"
    window.show_combination(1)
    window.choose_study(3)
    assert window.view.card.combination.isHidden()
    assert window.stepper.words.detail == "All loads"
    window.choose_study(1)
    assert window.view.card.combination.shown == "ULS-5"
    window.choose_study(2)
    assert window.view.card.combination.shown == "SLS-2"


def test_a_study_of_one_combination_names_it_and_has_nothing_to_step_to(window):
    opened(window, bridge(2), StudyDef("ULS-3", "static", 2, 12, 3,
                                       StudyLoads("combination", 3)))
    card, stepper = window.view.card, window.stepper
    assert card.text() == "Static — ULS-3" and card.combination.isHidden()
    words = stepper.words
    assert (words.noun, words.count_text, words.detail) == ("Combination", "1 / 1", "ULS-3")
    assert not any(c.isEnabled() for c in (stepper.previous, stepper.play, stepper.next,
                                           stepper.track))
    assert stepper.accessibleName() == "Combination stepper (one combination, controls off)"


def test_before_an_envelope_has_run_the_stepper_steps_through_the_models_load_cases(window):
    project = bridge()
    project.current_case = 2
    enveloped(window, project, run=False)
    words = window.stepper.words
    assert (words.noun, words.count_text, words.detail) == ("Load case", "2 / 3", "Crowd 5 kN/m²")
    assert window.stepper.next.isEnabled()
    assert not window.view.card.isVisible() and window.view.loads_card.isVisible()


def test_a_long_list_of_combinations_scrolls_in_one_column(window, qtbot):
    menu = LongMenu(window)
    for k in range(300):
        menu.addAction(f"ULS-{k + 1}")
    menu.popup(window.mapToGlobal(window.rect().topLeft()))
    screen = window.screen().availableGeometry()
    assert menu.height() <= screen.height()
    lefts = {menu.actionGeometry(action).x() for action in menu.actions()}
    assert len(lefts) == 1
    menu.setActiveAction(menu.actions()[-1])
    qtbot.waitUntil(lambda: menu.rect().contains(menu.actionGeometry(menu.actions()[-1])))
    menu.hide()


# ---- playing -----------------------------------------------------------------------------------

def test_play_goes_through_the_combinations_and_stops_at_the_last(window, qtbot, monkeypatch):
    monkeypatch.setattr(strip, "PACE", 0.0)
    monkeypatch.setattr(strip, "REST", 0.0)
    enveloped(window, bridge(2), elements=2)
    seen = []
    show = window.view.show_results
    monkeypatch.setattr(window.view, "show_results", lambda *args, **more: (
        seen.append(args[-1].place), show(*args, **more)))
    QTest.mouseClick(window.stepper.play, LEFT)
    assert window.stepper.play.accessibleName() == "Pause"
    qtbot.waitUntil(lambda: not window.turning.on)
    assert seen == list(range(10))
    assert window.stepper.play.accessibleName() == "Play through the combinations"
    # Again, from the last, it starts from the first; a choice made meanwhile stops it.
    window.turning.start()
    assert window.view.card.combination.shown == "ULS-1"
    choose_combination(window, "ULS-7")
    QTest.qWait(30)
    assert not window.turning.on and window.view.card.combination.shown == "ULS-7"


def test_each_combination_shows_a_second_or_waits_for_one_that_takes_longer(qtbot, monkeypatch):
    now = [0.0]
    waits, shown = [], []

    def show_next():
        now[0] += [0.2, 3.0][len(shown) % 2]  # what it takes to show this one
        shown.append(now[0])
        return len(shown) < 3

    turning = strip.Turning(show_next)
    turning.clock = lambda: now[0]
    monkeypatch.setattr(turning._timer, "start", waits.append)
    changes = []
    turning.changed.connect(changes.append)
    turning.start()
    turning._timer.timeout.emit()
    turning._timer.timeout.emit()
    assert waits == [800, 150]  # a second from when it was asked for, or a moment to press Pause
    assert changes == [True, False] and not turning.on


# ---- what is shown -----------------------------------------------------------------------------

def test_the_boards_member_is_labelled_plotted_and_listed_with_its_numbers(window):
    enveloped(from_afar(window))
    window.view.choose(MY)
    window.select(("member", 7))
    assert sorted(labels(window)) == [("", "+5.994", "· ULS-3"), ("", "−7.282", "· ULS-1")]
    assert window.view.tag.isVisible() and window.view.tag.text == "7"
    canvas = window.results_panel.plot.canvas
    assert [(word, x, diagrams.signed(value), name)
            for word, x, value, name in canvas.plot.marks] == [
        ("largest", 1.5, "+5.994", "ULS-3"), ("smallest", 3.0, "−7.282", "ULS-1")]
    assert "My\t+5.994\tULS-3\t−7.282\tULS-1\tkN·m" in results_text(window)
    # With nothing selected, the model's largest are labelled, each with its member as well.
    window.select(None)
    assert labels(window)[0] == ("14", "−10.3", "· ULS-1")


def test_a_shape_names_the_combination_it_is_of(window):
    enveloped(window)
    view = window.view
    assert view.show == rules.DEFLECTED
    assert view.card.text() == "Static — Strength envelope · ULS-1 moves the most"
    view.choose(rules.STRESS)
    assert view.card.text() == "Static — Strength envelope"  # the largest of every one's
    view.set_solid(True)
    assert view.card.text() == "Static — Strength envelope · ULS-1 has the largest stress"
    window.show_combination(4)
    assert view.card.text() == "Static — Strength envelope"


def everything(window):
    """What the window shows of the current study's results, in each of its panels: the 3D view's
    drawings of a shape, the stress and two forces, the plot, Properties and the tables."""
    view, out = window.view, {}
    for what in (rules.DEFLECTED, rules.STRESS):
        view.choose(what)
        [_, sequence, scale, _] = drawn_result(window)
        out[what] = (sequence.displacement if sequence.displacement is not None
                     else sequence.values, scale)
        out[f"{what} colours"] = sequence.value_range
        out[f"{what} card"] = [kind for _, kind in view.card.pieces]
    for what in (MY, "Axial force N"):
        view.choose(what)
        diagram = shown_diagram(window)
        assert not diagram.envelope
        out[what] = (diagram.points, diagram.per_metre)
        out[f"{what} key"] = view.key.texts
        if what == MY:  # where a constant force is largest is only rounding, as it always was
            out[f"{what} labels"] = labels(window)
    for selection in (("member", 7), ("node", 5), ("node", 1), None):
        window.select(selection)
        out[selection] = results_text(window)
    window.select(("member", 7))
    plot = window.results_panel.plot.plot
    out["plot"] = np.concatenate([p.values for p in plot.panels]), plot.top.limit
    out["plot title"] = plot.title, plot.subtitle, plot.caption
    out["tables"] = [(table.title, table.columns, reports.table_texts(table))
                     for table in window.results_panel.report.tables]
    return out


def same(a, b):
    if isinstance(a, tuple) and a and isinstance(a[0], np.ndarray):
        return np.allclose(a[0], b[0], rtol=1e-7, atol=1e-7) and a[1:] == pytest.approx(b[1:])
    if isinstance(a, tuple) and a and isinstance(a[0], float):
        return a == pytest.approx(b)
    return a == b


def test_one_combination_shows_exactly_what_a_study_of_it_alone_shows(window):
    opened(roomy(window), bridge(4),
           StudyDef("Strength envelope", "static", 4, 12, 3, STRENGTH),
           StudyDef("ULS-3", "static", 4, 12, 3, StudyLoads("combination", 3)))
    choose_combination(window, "ULS-3")
    window.results_panel.show_table("Plot")
    one = everything(window)
    window.choose_study(2)
    alone = everything(window)
    assert one.keys() == alone.keys()
    assert [name for name in one if name != "tables" and not same(one[name], alone[name])] == []
    for (title, columns, cells), (title_2, columns_2, cells_2) in zip(
            one["tables"], alone["tables"], strict=True):
        assert (title, columns) == (title_2, columns_2)
        for row, row_2 in zip(cells, cells_2, strict=True):
            assert row[0] == row_2[0]
            assert [float(v or 0) for v in row[1:]] == pytest.approx(
                [float(v or 0) for v in row_2[1:]], rel=1e-4, abs=1e-6)


def test_a_member_in_tension_in_every_combination_has_both_curves_on_one_side(window):
    enveloped(from_afar(window))
    window.view.choose("Axial force N")
    window.select(("member", 7))
    assert labels(window) == [("", "+614.6", "· ULS-3"), ("", "+23.41", "· ULS-9")]
    found = window.results_panel.plot.plot
    assert found.top.force.key == "N"
    assert [m[0] for m in found.marks] == ["largest", "smallest"]
    assert min(found.top.extremes.low) > 0


# ---- buckling ----------------------------------------------------------------------------------

def buckled(window):
    return enveloped(window, column(), "buckling")


def test_the_buckling_of_an_envelope_is_the_governing_combinations(window):
    buckled(window)
    card, stepper = window.view.card, window.stepper
    first = window.session.results_of(1).buckling_envelope.found[2].load_factors[0]
    assert card.text() == (f"Buckling — Strength envelope · Mode 1 of 3 · factor "
                           f"{inspector.number(first)} · Turned governs")
    assert card.combination.options == ["Envelope", "Push", "Both", "Turned"]
    assert (stepper.words.count_text, stepper.words.detail) == ("Envelope", "3 combinations")
    # The modes are chosen in the Browser and the plot; the stepper steps the combinations.
    window.show_result(("mode", 1, 2))
    assert window.view.modes[rules.BUCKLING] == 1
    QTest.mouseClick(stepper.next, LEFT)
    assert card.combination.shown == "Push" and "Mode 2 of 3" in card.text()
    assert "governs" not in card.text()


def test_a_combination_with_nothing_in_compression_says_so_and_can_be_left(window):
    buckled(window)
    panel, card = window.results_panel, window.view.card
    window.show_result(("table", 1, "Buckling"))
    assert panel.views["Buckling"].model().rowCount() == 3
    window.show_combination(1)
    assert card.isVisible() and card.combination.shown == "Both"
    assert card.text() == "Buckling — Strength envelope · No member in compression"
    assert not card.quantity.isVisible()
    assert window.view.show == rules.MODEL and calls(window, "show_model")
    [note] = [row.label for row in window.browser_panel.model.result_rows]
    assert note.startswith("Skipped: no member is in compression")
    window.select(("study", 1))
    assert results_text(window)[0].strip().startswith("No member is in compression")
    # The table that is open stays, and says why it is empty.
    view = panel.views["Buckling"]
    assert view.model().rowCount() == 0
    assert view.parent().findChildren(type(panel.notes[0]))[0].text().startswith(
        "Buckling skipped: no member is in compression")
    assert not panel.export_button.isEnabled()
    QTest.mouseClick(window.stepper.next, LEFT)
    assert card.combination.shown == "Turned" and card.quantity.isVisible()
    assert view.model().rowCount() == 3 and panel.export_button.isEnabled()
    assert window.view.show == rules.BUCKLING


def test_a_combination_whose_buckling_could_not_be_worked_out_says_that(window, monkeypatch):
    real, calls = linalg.largest_eigenpairs, []

    def first_fails(*args):
        calls.append(args)
        if len(calls) == 1:
            raise np.linalg.LinAlgError("the eigenvalues didn't converge")
        return real(*args)

    monkeypatch.setattr(linalg, "largest_eigenpairs", first_fails)
    buckled(window)
    window.show_result(("table", 1, "Buckling"))
    window.show_combination(0)
    card, view = window.view.card, window.results_panel.views["Buckling"]
    why = "its analysis failed: the eigenvalues didn't converge."
    assert card.combination.shown == "Push"
    assert card.text() == "Buckling — Strength envelope · The analysis failed"
    [note] = [row.label for row in window.browser_panel.model.result_rows]
    assert note == f"Skipped: {why}"
    window.select(("study", 1))
    assert results_text(window)[0].strip() == f"I{why[1:]}"
    assert view.model().rowCount() == 0  # the open table stays, for the next combination
    window.show_combination(2)
    assert view.model().rowCount() == 3 and window.view.show == rules.BUCKLING


def test_a_mechanism_says_so_as_for_any_loads(window, dialogs):
    project = column()
    project.supports = {}
    buckled_or_not = enveloped(window, project)
    assert buckled_or_not.session.results_of(1) is None
    assert dialogs.asked[-1][0] == "error"
    # The model is shown, with its load cases to step through, and nothing of the envelope.
    assert window.stepper.words.detail == "Load case 1" and not window.view.card.isVisible()


# ---- the tables and the files ------------------------------------------------------------------

def test_the_tables_are_those_of_what_is_shown(window):
    enveloped(window)
    panel = window.results_panel
    window.show_result(("table", 1, "Member forces"))
    view = panel.views["Member forces"]
    note = next(n for n in panel.notes if n.parent() is view.parent())
    assert "N max from" in view.model().table.columns
    assert "over 10 combinations" in note.text()
    window.show_combination(2)
    assert "N max from" not in view.model().table.columns
    assert "over 10 combinations" not in note.text()
    # A step to the next leaves the rows in sight where they are.
    view.verticalScrollBar().setValue(60)
    QTest.mouseClick(window.stepper.next, LEFT)
    assert view.verticalScrollBar().value() == 60 and panel.views["Member forces"] is view
    seven = next(row for row in view.model().table.rows if row[0] == 7)
    alone = window.results_panel.report.results.static.diagrams[7]["N"].max() / 1000
    assert seven[2] == pytest.approx(alone)


def test_files_are_of_what_is_shown_and_named_after_it(window, dialogs, tmp_path):
    enveloped(window, bridge(2), elements=2)
    stem = window.session.project.title

    def saved(action, title, suffix):
        path = tmp_path / f"{title}{suffix}"
        dialogs.answers.append(("save_path", path))
        assert action()
        return path, dialogs.asked[-1][2].replace("\\", "/").rsplit("/", 1)[1]

    path, name = saved(window.export_results, "all", ".csv")
    assert name == f"{stem} results.csv"
    text = path.read_text(encoding="utf-8-sig")
    assert "an envelope of 10 combinations" in text and "N max from" in text
    window.show_combination(2)
    path, name = saved(window.export_results, "one", ".csv")
    assert name == f"{stem} results ULS-3.csv"
    text = path.read_text(encoding="utf-8-sig")
    assert "Loads: ULS-3, which is" in text and "N max from" not in text
    window.select(("member", 7))
    assert saved(window.export_plot, "plot", ".csv")[1] == f"{stem} plot ULS-3.png"
    window.show_result(("table", 1, "Reactions"))
    path, name = saved(window.export_table, "table", ".csv")
    assert name == f"{stem} Reactions ULS-3.csv"
    with path.open(encoding="utf-8-sig", newline="") as file:
        assert next(csv.reader(file)) == window.results_panel.views["Reactions"].model(
            ).table.columns
    window.view.choose(MY)
    assert window.view.picture_name() == "bending moment my ULS-3"
    assert shown_diagram(window).note == "Loads: ULS-3."
    window.show_combination(None)
    assert shown_diagram(window).note == "The largest and smallest over 10 combinations."


# ---- results out of date, and a run again ------------------------------------------------------

def test_an_edit_and_a_run_again_keep_the_combination_shown(window):
    enveloped(window, bridge(2), elements=2)
    window.select(("member", 7))
    window.show_result(("table", 1, "Reactions"))
    window.show_combination(2)
    window.session.edit("Heavier crowd", lambda p: p.member_loads.update(
        {1: MemberLoad(wz=-9000.0)}))
    card = window.view.card
    assert card.isVisible() and card.stale is not None and card.combination.shown == "ULS-3"
    assert said(window)[:2] == of(2)[:2]
    # They can still be looked through, greyed, and can't be exported.
    QTest.mouseClick(window.stepper.next, LEFT)
    assert said(window)[:2] == of(3)[:2] and card.stale is not None
    assert window.results_panel.views["Reactions"].export_off == EXPORT_STALE
    window.session.undo()
    assert card.stale is None and said(window) == of(3)
    window.session.redo()
    window.run_analysis()
    assert card.stale is None and said(window) == of(3)
    # One that is gone gives way to the envelope, in which it no longer is.
    window.session.edit("Delete ULS-4", lambda p: p.combinations.pop(4))
    assert card.combination.shown == "ULS-4"  # still what those results are of
    window.run_analysis()
    assert card.combination.shown == "Envelope" and "ULS-4" not in card.combination.options


def test_another_project_starts_with_its_envelope(window):
    enveloped(window, bridge(2), elements=2)
    window.show_combination(2)
    enveloped(window, bridge(1), elements=1)
    assert window.view.card.combination.shown == "Envelope"
    solved(window, everything=False)
    assert window.view.card.combination.isHidden()


# ---- a large model -----------------------------------------------------------------------------

def fake_envelope(members, stations=33, combinations=10):
    """An envelope's results of a project of ``members`` members for the window to show: only the
    forces along them and their stress."""
    rng = np.random.default_rng(5)
    shape = members, stations

    def extremes(scale):
        return Extremes(rng.uniform(0.0, scale, shape), rng.uniform(-scale, 0.0, shape),
                        rng.integers(0, combinations, shape, dtype=np.int32),
                        rng.integers(0, combinations, shape, dtype=np.int32), 1e-9 * scale)

    nothing = np.zeros((0, 6))
    envelope = StaticEnvelope(
        SimpleNamespace(node_ids=[]), [], np.zeros((1, combinations)),
        {mid: row for row, mid in enumerate(range(1, members + 1))},
        np.tile(np.linspace(0.0, 1.0, stations), (members, 1)),
        {key: extremes(1e3) for key in ("N", "Vy", "Vz", "T", "My", "Mz")}, extremes(1e6),
        rng.uniform(0.0, 1e6, (members, 4)),
        rng.integers(0, combinations, (members, 4), dtype=np.int32),
        *[Extremes(*[nothing] * 4)] * 2, *[np.zeros((3, combinations))] * 2, [])
    return Results(SimpleNamespace(element_count=members, nodes=[], supports=[]),
                   envelope=envelope,
                   loads=[LoadSet(f"ULS-{k + 1}", {}, k + 1) for k in range(combinations)])


def test_on_20000_members_an_envelope_draws_and_selects_about_as_quickly(window):
    """Choosing a force builds the diagrams of both curves, and selecting a member has its labels,
    plot and Properties follow: held to what each takes for one set of loads, here and now."""
    project = big(20_000)
    for k in range(10):
        project.add_combination(Combination(f"ULS-{k + 1}", "strength", {1: 1.0}))
    window.session.load(project)
    window.select(("member", 1))
    window.results_panel.tabs.setCurrentIndex(2)  # the Log: drawing the plot is the same work
    took = []
    for results in (fake_results(20_000), fake_envelope(20_000)):
        window.session.project.studies[1].loads = (StudyLoads() if results.envelope is None
                                                   else STRENGTH)
        window.session._solved = {1: (results, window.session.revision)}
        window.view.show_results(results, SimpleNamespace(size=20_000.0), len(took),
                                 loads=window._loads())
        window.view.choose(MY)
        choosing, selecting = [], []
        for name in rules.FORCES[:5]:
            began = time.perf_counter()
            window.view.choose(name)
            choosing.append(time.perf_counter() - began)
        for member in range(1, 16):
            began = time.perf_counter()
            window.select(("member", member))
            window.view.viewport.rendered.emit()
            selecting.append(time.perf_counter() - began)
            QTest.qWait(1)  # Properties' old rows are deleted as events run
        took.append((np.median(choosing), np.median(selecting)))
    assert links(window)  # Properties did list the envelope's
    (choose, select), (choose_all, select_all) = took
    # Two curves take up to twice as long to draw as one, and a member as long to select. The two
    # are timed some seconds apart, on a computer that may be busy, so each has some room.
    assert choose_all < 2.5 * choose + 0.05, took
    assert select_all < 1.6 * select + 0.05, took

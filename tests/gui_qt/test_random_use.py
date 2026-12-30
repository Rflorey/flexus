"""The window under random use: a person who selects, steps, types, pastes, generates, runs, undoes
and deletes at random, some of it while an analysis runs. After each thing they do, every panel
must agree on the project, the loads it is shown with and the results; nothing on the screen may
be out of date, which showing it all again would change; and results that are called current are
those a run would give now.

A few things done at a time run with the suite. To look for faults, do more of them:
FLEXUS_RANDOM_SEEDS="5-9" and FLEXUS_RANDOM_STEPS="400" run five other people for longer. A seed
does the same things each time, and one that fails prints the last of them.
"""

import os
import random
from dataclasses import fields, is_dataclass, replace

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import (analysis, design, designview, diagrams, dimensions, editing, solids,
                        studylengths, viz)
from flexus.app import browser as listing
from flexus.app import views as rules
from flexus.app.generating import Answer, refusal
from flexus.app.jobs import InlineJobRunner, JobEvent
from flexus.core import combinations, units
from flexus.core.model.project import Design, MemberDesign, StudyLoads
from flexus.gui.qt import stepper
from flexus.gui.qt.loadscard import ALL_CASES, THIS_CASE
from flexus.gui.qt.look import Look
from flexus.gui.qt.properties import FieldEdit, SelectBox, TickBox, WordsLink
from flexus.gui.qt.study import NAMES
from flexus.gui.qt.studycard import ENVELOPE
from flexus.io import native_json

from test_envelopes import bridge
from test_load_cases import frame, with_combinations
from test_study_lengths import strut

from .conftest import FakeDialogs
from .test_clear_view import standing
from .test_diagrams_view import roomy

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier


def _seeds():
    first, _, last = os.environ.get("FLEXUS_RANDOM_SEEDS", "1-3").partition("-")
    return range(int(first), int(last or first) + 1)


STEPS = int(os.environ.get("FLEXUS_RANDOM_STEPS", "60"))


class LateHandle:
    """An analysis that is done, which says so once ``out`` is set."""

    progress = (0.5, "Solving")

    def __init__(self, handle, out):
        self.handle, self.out = handle, out
        self.cancelled = self.finished = False

    def cancel(self):
        self.cancelled = True

    def poll(self):
        if not self.out:
            return []
        self.finished = True
        events = self.handle.poll()
        return [JobEvent("cancelled")] if events and self.cancelled else events


class LateRunner:
    """Runs each job at once, and while it ``holds`` them, lets the test say when each ends."""

    def __init__(self):
        self.inline, self.jobs, self.holds = InlineJobRunner(), [], False

    def submit(self, fn, /, *args, **kwargs):
        handle = LateHandle(self.inline.submit(fn, *args, **kwargs), not self.holds)
        self.jobs.append(handle)
        return handle


class RandomDialogs(FakeDialogs):
    """Answers what the test has no answer for as a person might, at random."""

    def __init__(self):
        super().__init__()
        self.rng = random.Random(0)

    def _answer(self, *question):
        if self.answers:
            return super()._answer(*question)
        self.asked.append(question)
        return getattr(self, f"_{question[0]}")(*question[1:])

    def _confirm(self, _title, _text):
        return self.rng.random() < 0.85

    def _ask_save(self):
        return self.rng.choice(("discard", "cancel"))

    def _scale(self, _current):
        return self.rng.choice((None, 2.0, 50.0))

    def _section(self, _old, _definition):
        return None

    def _study_settings(self, values):
        rng, chosen = self.rng, dict(values)
        name = rng.choice(NAMES)
        if name == "planar":
            return None  # the frame's supports may not allow it, which the dialog can't tell
        if name == "loads":
            choices = values["choices"]
            offered = [StudyLoads(), *(StudyLoads("case", lid) for lid, _ in choices.cases),
                       *(StudyLoads("combination", cid) for cid, _ in choices.combinations)]
            if choices.combinations:
                offered.append(StudyLoads("envelope", "every"))
            chosen["loads"] = rng.choice(offered)
        else:
            chosen[name] = rng.randint(1, 4)
        return chosen

    def _generate(self):
        def answered(project):
            rng = self.rng
            if rng.random() < 0.1:
                return None
            options = combinations.Options(
                code=rng.choice(list(combinations.CODES)), service=rng.random() < 0.6,
                dead_at_one=rng.random() < 0.7, leave_out=rng.random() < 0.7,
                dead_together=rng.random() < 0.5)
            made = combinations.generate(project.load_cases, options).combinations
            answer = Answer({}, [c for c in made if rng.random() < 0.8], options)
            return None if refusal(project, answer) else answer  # as the dialog, which says why

        return answered


@pytest.fixture
def dialogs():
    return RandomDialogs()


@pytest.fixture
def runner():
    return LateRunner()


# ---- what the person does ------------------------------------------------------------------------

def flat_rows(rows, depth=0):
    """Every row under ``rows`` with how deep it is, the long lists' made."""
    for row in rows:
        yield depth, row
        yield from flat_rows(row.children, depth + 1)


class Person:
    """What a person does, one thing at a time, by ``act``: each method does one, and says what in
    a few words, or returns None if there was nothing to do it on."""

    #: What is done, and how often against the others.
    HABITS = {"select": 10, "choose_on_card": 6, "press_which": 4, "step": 8, "slide": 3,
              "play": 3, "wait": 5, "new_part": 7, "type_in_properties": 9, "choose_in_field": 5,
              "tick": 3, "edit_cell": 7, "paste_cells": 2, "select_in_table": 4, "filter": 2,
              "open_table": 3, "close_table": 1, "delete": 4, "delete_in_table": 1, "generate": 2,
              "undo": 6, "redo": 4, "run": 9, "run_all": 2, "end_run": 8, "stop_run": 1,
              "show_combination": 9, "choose_view": 6, "solid": 1, "dimension": 1, "press_row": 8,
              "row_command": 6, "study": 4, "study_settings": 4, "units": 1, "weight": 2,
              "leave_form": 3, "ctrl_pick": 2, "look": 1, "design_code": 3, "lengths": 5,
              "follow_link": 5, "look_at": 2, "study_to_rows": 2, "fold": 2}
    WORDS = ("Wind", "Snow", "W2", "Crowd 5 kN/m²", "ULS-1", "Load case 1", "x")
    CODE = ("design", None)

    def __init__(self, window, runner, seed):
        self.window, self.runner = window, runner
        self.rng = random.Random(seed)
        self.done = []

    @property
    def project(self):
        return self.window.session.project

    def act(self):
        names, weights = list(self.HABITS), list(self.HABITS.values())
        while True:
            name = self.rng.choices(names, weights)[0]
            self.runner.holds = self.rng.random() < 0.3
            self.done.append(name)
            said = getattr(self, name)()
            if said is not None:
                self.done[-1] = f"{name}: {said}"
                return
            self.done.pop()

    def typed(self):
        rng = self.rng
        if rng.random() < 0.8:
            return str(rng.choice((0, 1, 2, -1, 2.5, 1000, -7500, 1e-3, 1.35, 3)))
        return rng.choice((*self.WORDS, "", "abc", "1e400"))

    # -- selecting, and the loads shown
    def _parts(self):
        project = self.project
        pools = {"node": list(project.nodes), "member": list(project.members),
                 "section": list(project.sections), "material": list(project.materials),
                 "load_case": list(project.load_cases), "study": list(project.studies),
                 "combination": list(project.combinations)}
        for part in ("node", "member"):
            pools[f"{part}_load"] = [(lid, at) for lid, case in project.load_cases.items()
                                     for at in getattr(case, f"{part}_loads")]
        pools["design"] = [None]
        return {kind: keys for kind, keys in pools.items() if keys}

    def select(self):
        rng, pools = self.rng, self._parts()
        kind = rng.choice(list(pools))
        if rng.random() < 0.3 and self.project.members:
            kind = "member"
        picked = (kind, rng.choice(pools[kind]))
        if rng.random() < 0.12:
            picked = None
        elif rng.random() < 0.1 and len(pools.get("node", ())) > 1:
            picked = ("many", tuple(("node", n) for n in rng.sample(pools["node"], 2)))
        self.window.select(picked, reveal=rng.random() < 0.3)
        return picked or "nothing"

    def ctrl_pick(self):
        window, members = self.window, list(self.project.members)
        if not members:
            return None
        hit = ("member", self.rng.choice(members))
        held = window.selection
        if held is not None and held[0] in ("member", "node"):
            picked = ("many", (held, hit)) if held[0] == "member" and held != hit else hit
        elif held is not None and held[0] == "many" and held[1][0][0] == "member":
            picked = ("many", tuple(dict.fromkeys((*held[1], hit))))
        else:
            picked = hit
        window.view.picked.emit(picked) if picked[0] != "many" else window.select(picked)
        return picked

    def choose_on_card(self):
        card = self.window.view.loads_card
        if not card.isVisible():
            return None
        QTest.mouseClick(card.choice, LEFT)
        if not card.menu.isVisible():
            return "refused"
        action = self.rng.choice([a for a in card.menu.actions() if not a.isSeparator()])
        name = action.text()
        action.trigger()
        card.menu.hide()
        return name

    def press_which(self):
        which = self.window.view.loads_card.which
        if not which.isVisible():
            return None
        words = self.rng.choice(which.choices)
        QTest.mouseClick(which, LEFT, pos=which.segment(
            which.choices.index(words)).center().toPoint())
        return words

    def step(self):
        stepper = self.window.stepper
        button = self.rng.choice((stepper.previous, stepper.next))
        if not button.isEnabled():
            return None
        QTest.mouseClick(button, LEFT)
        return "back" if button is stepper.previous else "on"

    def slide(self):
        track = self.window.stepper.track
        if not track.isEnabled() or track.maximum() < 1:
            return None
        track.setValue(self.rng.randint(0, track.maximum()))
        return track.value()

    def play(self):
        play = self.window.stepper.play
        if not play.isEnabled():
            return None
        words = play.toolTip()
        QTest.mouseClick(play, LEFT)
        return words

    def wait(self):
        """Time passes: what plays goes on, and what waits for the event loop comes."""
        turning, turns = self.window.turning, self.rng.randint(1, 3)
        QApplication.processEvents()
        for _ in range(turns):
            if turning.on:
                turning._turn()
        return turns

    # -- editing
    def new_part(self):
        window, rng = self.window, self.rng
        kind = rng.choice([k for k in editing.FORM_KINDS if k != "section"])
        window.add_part(kind)
        if window.new_form is None:
            return f"{kind}, refused"
        if rng.random() < 0.25:
            return f"{kind}, left open"
        body = window.properties_panel.body
        for key, field in list(body.fields.items()):
            if isinstance(field, FieldEdit) and rng.random() < 0.5:
                field.setText(self.typed())
                self.done[-1] = f"new_part: {kind}, typed {key}={field.text()!r}"
        window.confirm_new()
        return f"{kind}, {'refused' if window.new_form is not None else 'added'}"

    def leave_form(self):
        if self.window.new_form is None:
            return None
        done = self.rng.choice((self.window.confirm_new, self.window.cancel_new))
        done()
        return done.__name__

    def _fields(self, kind):
        body = self.window.properties_panel.body
        return [(key, field) for key, field in body.fields.items()
                if isinstance(field, kind) and field.isEnabled() and field.isVisible()]

    def type_in_properties(self):
        fields, rng = self._fields(FieldEdit), self.rng
        if not fields:
            return None
        key, field = rng.choice(fields)
        text = self.typed()
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, text) if text else QTest.keyClick(field, Qt.Key.Key_Delete)
        how = rng.choice(("Return", "Return", "Return", "Tab", "left", "Escape"))
        self.done[-1] = f"type_in_properties: {key}={text!r}, {how}"
        if how != "left":
            QTest.keyClick(field, getattr(Qt.Key, f"Key_{how}"))
        return f"{key}={text!r}, {how}"

    def choose_in_field(self):
        fields = self._fields(SelectBox)
        if not fields:
            return None
        key, field = self.rng.choice(fields)
        choices = [read for _shown, read in field.control.choices] + [
            read for group in field.control.groups for _shown, read, _note in group.items]
        if not choices or key in ("sections.shape",):
            return None
        chosen = self.rng.choice(choices)
        self.done[-1] = f"choose_in_field: {key}={chosen!r}"
        self.window.properties_panel.body.press(field, lambda: self.window._field_committed(
            key, chosen))
        return f"{key}={chosen!r}"

    def tick(self):
        fields = self._fields(TickBox)
        if not fields:
            return None
        key, field = self.rng.choice(fields)
        self.window.properties_panel.body.press(field, field.toggle)
        return key

    def _table(self):
        pages = self.window.table_pages
        return self.rng.choice(list(pages.items())) if pages else (None, None)

    def edit_cell(self):
        name, page = self._table()
        if page is None or not page.model.rowCount():
            return None
        model, rng = page.model, self.rng
        index = model.index(rng.randrange(model.rowCount()), rng.randrange(model.columnCount()))
        if not model.flags(index) & Qt.ItemFlag.ItemIsEditable:
            return None
        text = self.typed()
        self.done[-1] = f"edit_cell: {name}{index.row(), index.column()}={text!r}"
        model.setData(index, text)
        return f"{name}{index.row(), index.column()}={text!r}"

    def paste_cells(self):
        name, page = self._table()
        if page is None or not page.model.rowCount():
            return None
        model, rng = page.model, self.rng
        page.view.setCurrentIndex(model.index(rng.randrange(model.rowCount()),
                                              rng.randrange(model.columnCount())))
        text = "\n".join("\t".join(self.typed() for _ in range(rng.randint(1, 3)))
                         for _ in range(rng.randint(1, 3)))
        self.done[-1] = f"paste_cells: {name} {text!r}"
        page.view.paste(text)
        return f"{name} {text!r}"

    def select_in_table(self):
        name, page = self._table()
        if page is None or not page.model.rowCount() or not page.isVisible():
            return None
        view, model = page.view, page.model
        rows = sorted(self.rng.sample(range(model.rowCount()),
                                      min(model.rowCount(), self.rng.choice((1, 1, 2, 3)))))
        for at, row in enumerate(rows):
            index = model.index(row, 0)
            view.scrollTo(index)
            point = view.visualRect(index).center()
            QTest.mouseClick(view.viewport(), LEFT,
                             CTRL if at else Qt.KeyboardModifier.NoModifier, point)
        return f"{name} {rows}"

    def filter(self):
        name, page = self._table()
        if page is None:
            return None
        text = self.rng.choice(("", "", "1", "Wind", "nothing like it"))
        page.strip.filter.setText(text)
        return f"{name} {text!r}"

    def open_table(self):
        name = self.rng.choice(("nodes", "members", "sections", "materials", "supports",
                                "node_loads", "member_loads", "node_loads", "member_loads",
                                "load_cases", "combinations", "combinations",
                                "member_design", "member_design"))
        self.window.open_table(name)
        return name

    def close_table(self):
        name, page = self._table()
        if page is None:
            return None
        self.window.results_panel.close_title(page.spec.title)
        return name

    def delete(self):
        self.window.delete_selected()
        return self.window.selection or "nothing"

    def delete_in_table(self):
        name, page = self._table()
        if page is None:
            return None
        self.window.delete_table_rows(name)
        return name

    def generate(self):
        return self.window.generate_combinations()

    def weight(self):
        action = self.window.self_weight_action
        if not action.isEnabled():
            return None
        action.trigger()
        return action.isChecked()

    def undo(self):
        steps = self.rng.choice((1, 1, 1, 2, 4))
        return f"{steps} {self.window.undo(steps)}"

    def redo(self):
        if not self.window.session.can_redo:
            return None
        steps = self.rng.choice((1, 1, 2))
        return f"{steps} {self.window.redo(steps)}"

    def units(self):
        name = self.rng.choice(list(units.SYSTEMS))
        self.window.set_units(name)
        return name

    def look(self):
        name = self.rng.choice(("daylight", "drafting", "graphite", "midnight"))
        self.window.apply_look(Look(name))
        return name

    # -- the design data
    def design_code(self):
        self.window.design_action.trigger()
        return self.window.selection

    def lengths(self):
        """Design ▸ Buckling lengths."""
        self.window.lengths_action.trigger()
        return self.window.lengths_action.isChecked()

    def follow_link(self):
        """Click words in Properties that do something."""
        body = self.window.properties_panel.body
        links = [cell for view in body.sections for row in view.rows for cell in row.cells
                 if isinstance(cell, WordsLink) and cell.isVisible()]
        if not links:
            return None
        link = self.rng.choice(links)
        words = self.done[-1] = f"follow_link: {link.words}"
        QTest.mouseClick(link, LEFT)
        return words

    def look_at(self):
        """To look at, over the Member design table."""
        page = self.window.table_pages.get("member_design")
        if page is None or page.strip.marked.isHidden() or not page.isVisible():
            return None
        QTest.mouseClick(page.strip.marked, LEFT)
        return page.strip.marked.isChecked()

    def study_to_rows(self):
        page = self.window.table_pages.get("member_design")
        if page is None or not page.strip.study.isEnabled() or not page.isVisible():
            return None
        QTest.mouseClick(page.strip.study, LEFT)
        return page.selected_keys()

    def fold(self):
        """Fold or unfold a section of Properties."""
        views = [view for view in self.window.properties_panel.body.sections
                 if view.heading.isVisible()]
        if not views:
            return None
        view = self.rng.choice(views)
        QTest.mouseClick(view.heading, LEFT)
        return view.key

    # -- studies and results
    def run(self):
        self.window.run_analysis()
        return "held" if self.window.jobs.running else "done"

    def run_all(self):
        self.window.run_all()
        return "held" if self.window.jobs.running else "done"

    def end_run(self):
        """The analysis that runs ends."""
        if not self.window.jobs.running:
            return None
        for handle in self.runner.jobs:
            handle.out = True
        self.window.jobs.poll()
        return "held" if self.window.jobs.running else "done"

    def stop_run(self):
        if not self.window.jobs.running:
            return None
        self.window.stop_analysis()
        return ""

    def show_combination(self):
        loads = self.window._loads()
        if not loads.combinations:
            return None
        place = self.rng.choice((None, *range(len(loads.combinations))))
        self.window.show_combination(place)
        return place

    def choose_view(self):
        view = self.rng.choice([*rules.available(self.window.view.results), rules.DESIGN])
        self.window.view.choose(view)
        return view

    def solid(self):
        """Lines | Solid."""
        action = self.window.view.solid_action
        action.trigger()
        return action.isChecked()

    def dimension(self):
        action = self.window.view.dimensions_action
        action.trigger()
        return action.isChecked()

    def press_row(self):
        panel = self.window.browser_panel
        rows = [row for _, row in flat_rows(panel.model.top) if row.acts and row.kind != "group"]
        row = self.rng.choice(rows)
        panel.choose(row)
        return row.key

    def row_command(self):
        """A command of a row's own menu."""
        window, rng = self.window, self.rng
        rows = [row for _, row in flat_rows(window.browser_panel.model.model_rows)]
        found = [(row, commands) for row in rows if (commands := window.row_menu(row))]
        row, commands = rng.choice(found)
        name, does = rng.choice(commands)
        while not callable(does):
            name, does = rng.choice(does)
        self.done[-1] = f"row_command: {row.key} {name}"
        does()
        return f"{row.key} {name}"

    def study(self):
        window, rng = self.window, self.rng
        sid = rng.choice(list(self.project.studies))
        what = rng.choice(("new", "new", "duplicate", "rename", "delete", "choose", "choose"))
        self.done[-1] = f"study: {what} {sid}"
        if what == "new":
            window.new_study(rng.choice(("static", "static", "modal", "buckling")))
        elif what == "duplicate":
            window.duplicate_study(sid)
        elif what == "rename":
            window.rename_study(sid, self.typed())
        elif what == "delete":
            window.delete_study(sid)
        else:
            window.choose_study(sid)
        return f"{what} {sid}"

    def study_settings(self):
        self.window.edit_study_settings()
        return self.project.studies[self.window.current_study].loads


# ---- what must hold ------------------------------------------------------------------------------

def numbers(thing, seen=None):
    """Every number and word that ``thing`` holds, in order: arrays, and the fields of its objects,
    whatever they are nested in."""
    seen = set() if seen is None else seen
    if isinstance(thing, np.ndarray):
        return [thing]
    if thing is None or isinstance(thing, (bool, int, float, str, np.generic)):
        return [thing]
    if id(thing) in seen:
        return []
    seen.add(id(thing))
    if isinstance(thing, dict):
        return [x for key, value in thing.items() for x in (*numbers(key, seen),
                                                            *numbers(value, seen))]
    if isinstance(thing, (list, tuple, set, frozenset)):
        return [x for value in thing for x in numbers(value, seen)]
    if is_dataclass(thing):
        return [x for field in fields(thing) for x in numbers(getattr(thing, field.name), seen)]
    if type(thing).__module__.startswith("flexus") and hasattr(thing, "__dict__"):
        return [x for key, value in sorted(vars(thing).items()) if not key.startswith("__")
                for x in numbers(value, seen)]
    return []


def same(a, b, tolerance=0.0):
    """Whether ``a`` and ``b`` hold the same numbers and words."""
    a, b = numbers(a), numbers(b)
    if len(a) != len(b):
        return False
    for x, y in zip(a, b, strict=True):
        if isinstance(x, np.ndarray) or isinstance(x, (float, np.floating)):
            x, y = np.asarray(x), np.asarray(y)
            if x.shape != y.shape:
                return False
            if x.dtype.kind in "fc":
                scale = np.nanmax(np.abs(x[np.isfinite(x)]), initial=0.0)
                if not np.allclose(x, y, rtol=1e-9, atol=tolerance * scale, equal_nan=True):
                    return False
            elif not np.array_equal(x, y):
                return False
        elif x != y:
            return False
    return True


def seen(window):
    """All that the window shows, in words: what a person could read off it."""
    view, stepper, results = window.view, window.stepper, window.results_panel
    card, study, browser = view.loads_card, view.card, window.browser_panel.model
    panel, body = window.properties_panel, window.properties_panel.body
    plot = results.plot.plot
    return {
        "title": (window.windowTitle(), window.isWindowModified()),
        "selected": (window.selected.isVisible(), window.selected.text()),
        "table item": (window.table_item.isVisible(), window.table_item.text()),
        "solved": (window.solved_item.isVisible(), window.solved_item.text()),
        "units": window.units.text(),
        "problem": (window.problem_item.isVisible(), window.problem_item.toolTip()),
        "actions": {(a.text(), a.iconText()): (a.isEnabled(), a.isChecked(), a.isVisible(),
                                               a.toolTip())
                    for a in window.findChildren(QAction)
                    if a.text() and a.parent() in (window, view)},
        "rows": [(depth, row.key, row.label, row.count, row.subtitle, row.mark, row.current,
                  row.muted, row.tip) for depth, row in flat_rows(browser.top)],
        "browser": (browser.results_title, browser.source, browser.selection),
        # What is typed in a New form, or was refused, is the person's: it isn't shown again.
        "properties": (None if body.errors or body.form_mode or window.pending_shape
                       else repr(panel.doc)),
        "loads card": card.isVisible() and (card.title, card.loads.note, card.choice.shown,
                                            card.which.isVisible() and card.which.value),
        "study card": study.isVisible() and (
            study.pieces, study.stale, study.items, study.quantity.shown, study.place,
            study.combination.isVisible() and study.combination.shown,
            study.scale.isVisible() and study.scale.shown),
        "design card": view.design_card.isVisible() and (view.design_card.title,
                                                         view.design_card.keys),
        "design strip": [(strip.marked.isHidden() or strip.marked.count, strip.marked.isChecked(),
                          strip.study.isEnabled(), strip.study.toolTip(), strip.delete.isEnabled())
                         for name, page in window.table_pages.items() if name == "member_design"
                         for strip in (page.strip,)],
        "stepper": (stepper.words.noun, stepper.words.count_text, stepper.words.rest,
                    stepper.words.detail,
                    stepper.playing, stepper.previous.isEnabled(), stepper.play.isEnabled(),
                    stepper.next.isEnabled(), stepper.track.value(), stepper.track.maximum(),
                    stepper.play.toolTip()),
        "view": (view.show, dict(view.modes), view.selection, view.stale, id(view.results)),
        "tables": {name: (page.strip.count_text(), [
            [page.model.index(r, c).data() for c in range(page.model.columnCount())]
            for r in range(page.model.rowCount())], page.selected_keys())
            for name, page in window.table_pages.items()},
        "tabs": results.titles(),
        "reports": {title: [[t.model().text(r, c) for c in range(t.model().columnCount())]
                            for r in range(min(t.model().rowCount(), 40))]
                    for title, t in results.views.items()},
        "problems": [(p.severity, p.message) for p in window.problems],
        "plot": (type(plot).__name__, [str(x) if not isinstance(x, np.ndarray) else x.tolist()
                                       for x in numbers(plot)][:400]),
    }


def differences(before, after):
    said = []
    for key, was in before.items():
        now = after[key]
        if was == now:
            continue
        if isinstance(was, dict) and isinstance(now, dict):
            said += [f"{key}[{k!r}]: {was.get(k)!r} -> {now.get(k)!r}"
                     for k in {**was, **now} if was.get(k) != now.get(k)]
        elif isinstance(was, list) and isinstance(now, list):
            said += [f"{key}: {a!r} -> {b!r}" for a, b in zip(was, now, strict=False) if a != b]
            if len(was) != len(now):
                said.append(f"{key}: {len(was)} -> {len(now)} of them")
        else:
            said.append(f"{key}: {was!r} -> {now!r}")
    return [text[:700] for text in said]


def show_it_all_again(window):
    """Have every panel shown anew from the session."""
    window.browser_panel.show_model(listing.model_rows(window.session.project), False)
    window.browser_panel.show_selection(window.selection)
    window._show_results()
    window._show_model_loads()
    window._refresh_tables()
    window._sync_tables()
    window._show_problems()
    window._update_title()
    window._update_actions()


def check_loads(window):
    """The card, the stepper, the Browser, the tables of loads, the arrows and the selection say
    the same of the loads that the model is shown with, which the project has."""
    project, view, stepper = window.session.project, window.view, window.stepper
    shown, model = window.shown_loads, view.show == rules.MODEL
    cases, combined = project.load_cases, project.combinations
    several = len(cases) > 1 or bool(combined)
    assert project.current_case in cases
    if shown.what == "case":
        assert several and shown.key == project.current_case
    elif shown.what == "combination":
        assert shown.key in combined
    else:
        assert shown == StudyLoads()
    # A selected load case or combination is the one shown.
    if window.selection is not None and window.selection[0] == "load_case":
        assert window.selection[1] == project.current_case and shown.what != "combination"
    if window.selection is not None and window.selection[0] == "combination" and model and several:
        assert shown == StudyLoads("combination", window.selection[1])

    card, words = view.loads_card, stepper.words
    offered = several and model and not view._has_none()
    # With no nodes, the view says in place of the model that there is nothing to draw.
    assert card.isVisible() == (offered and bool(project.nodes))
    current = cases[project.current_case].name
    if offered and shown.what == "combination":
        name = combined[shown.key].name
        assert (card.title, card.choice.shown) == ("Combination", name)
        assert card.which.isHidden()
        said = "Combination", f"{list(combined).index(shown.key) + 1} / {len(combined)}", name
    elif offered:
        assert (card.title, card.choice.shown) == ("Load case", current)
        assert not card.which.isHidden()
        assert card.which.value == (ALL_CASES if shown.what == "all" else THIS_CASE)
        assert card.loads.note == f"New loads go into {current}."
        place = list(cases).index(project.current_case) + 1
        said = "Load case", f"{place} / {len(cases)}", current
    if offered:
        assert (words.noun, words.count_text, words.detail) == said
        assert stepper.track.value() == int(said[1].partition(" / ")[0]) - 1

    rows = {row.key: row for _, row in flat_rows(window.browser_panel.model.model_rows)}
    dots = [key for key, row in rows.items() if key[0] == "case" and row.current]
    assert dots == ([("case", project.current_case)] if several else [])

    held = [shown.key] if shown.what == "case" else list(cases)
    for part in ("node", "member"):
        page = window.table_pages.get(f"{part}_loads")
        if page is not None:
            keys = [(lid, at) for lid in held for at in getattr(cases[lid], f"{part}_loads")]
            assert sorted(page.model._all) == sorted(keys)
            named = page.strip.count_text().endswith(f" in {current}")
            assert named == (shown.what == "case" and len(cases) > 1)

    if model and view.viewport.kind != "none" and project.nodes:
        drawn = next(call[1] for call in reversed(view.viewport.calls)
                     if call[0] in ("show_model", "show_loads"))
        assert same(drawn.loads, viz.model_scene(project, shown).loads), "the arrows are others"
        factors = ({lid: 1.0 for lid in held} if shown.what != "combination"
                   else combined[shown.key].factors)
        loaded = {at for lid, factor in factors.items() if factor for at, load in
                  cases[lid].member_loads.items() if any((load.wx, load.wy, load.wz))}
        owners = {drawn.members.ids[o] for arrows in drawn.loads if arrows.kind == "line_load"
                  for o in np.unique(arrows.owner)}
        assert owners == loaded


def check_design(window):
    """The card, the stepper, the ribbon and the Member design table say the same of the design
    data, which is the project's."""
    project, view, stepper = window.session.project, window.view, window.stepper
    over, picked = view.show == rules.DESIGN, window.selection or (None, None)
    look = list(design.to_look_at(project))
    # With no nodes, the view says in place of the model that there is nothing to draw.
    assert view.design_card.isVisible() == (over and bool(project.nodes))
    assert window.lengths_action.isChecked() == (over and picked != Person.CODE)
    if over:
        words, (many, rest) = stepper.words, designview.step_text(project)
        if picked[0] == "member" and picked[1] in look:
            place = look.index(picked[1]) + 1
            said, at = ("To look at", f"{place} / {len(look)}", "", f"Member {picked[1]}"), place
        else:
            said, at = ("", many, rest, ""), 0
        assert (words.noun, words.count_text, words.rest, words.detail) == said
        assert stepper.track.value() == at
        assert stepper.play.isEnabled() == bool(look)
    page = window.table_pages.get("member_design")
    if page is not None:
        strip, keys, idle = page.strip, page.selected_keys(), not window.jobs.running
        assert strip.marked.isHidden() == (not look) and strip.marked.count == len(look)
        assert page.model._all == list(project.members)
        if not strip.filter.text():
            assert page.model._keys == (look if strip.marked.isChecked() else page.model._all)
        missing = studylengths.missing(project, window.session.study_results)
        assert strip.study.isEnabled() == (idle and bool(keys) and not missing)
        assert strip.delete.isEnabled() == (
            idle and any(key in project.member_design for key in keys))


def check_picture(window):
    """The 3D view draws the project as it is, with its dimensions where they are on, and over it
    the results shown, on the members they are of: those of the combination that was chosen for
    the study and that the card names. The cards stand over it where the view is told."""
    view, project = window.view, window.session.project
    solved, results, place = window._solved_for()[0], window._displayed(), window._place()
    assert view.results is results
    if rules.is_envelope(solved):  # the one chosen may be gone since, by another Generate, say
        ids = [loads.combination for loads in solved.loads]
        chosen = window._combinations.get(window.current_study)
        assert place == (ids.index(chosen) if chosen in ids else None)
    if place is not None:
        assert results.loads == [solved.loads[place]]
    if view.viewport.kind == "none":
        return
    if view.tools.isVisible():  # over a view that is drawn, not over a message
        assert sorted(view.viewport.cards()) == standing(view), "the cards stand elsewhere"
    assert same(getattr(view.viewport, "dimensions", None),
                (dimensions.build(project) or None) if view.show_dimensions else None)
    scene = viz.model_scene(project, window.shown_loads)
    calls = view.viewport.calls[::-1]
    at = next(k for k, call in enumerate(calls) if call[0] in (
        "show_model", "show_loads", "show_result", "show_diagram", "show_design"))
    what, under, *drawn = calls[at]
    if view.show == rules.MODEL:
        assert what in ("show_model", "show_loads")
        shapes = solids.shapes(project) if view.solid else None
        assert same(under, replace(scene, solids=shapes)), "another model is drawn"
        return
    if view.show == rules.DESIGN:
        assert what == "show_design"
        shapes = solids.shapes(project) if view.solid else None
        assert same(replace(under, loads=[]), replace(scene, loads=[], solids=shapes))
        kind, key = window.selection or (None, None)
        members = [key] if kind == "member" else sorted(
            at for part, at in key if part == "member") if kind == "many" else []
        again = designview.build(project, members)
        assert same(drawn[0], again), "other buckling lengths are drawn"
        assert (view.design_card.title, view.design_card.keys) == (again.title, again.keys)
        return
    assert same(replace(under, loads=[]), replace(scene, loads=[])), "it is over another model"
    if rules.is_envelope(solved):
        assert view.card.combination.shown == (ENVELOPE if place is None
                                               else solved.loads[place].name)
    if view.show in rules.FORCES:
        assert what == "show_diagram"
        static = results.static if results.envelope is None else results.envelope
        again = diagrams.build(
            diagrams.stack(results.mesh, static, [loads.name for loads in results.loads]),
            diagrams.forces_by_view()[view.show], None, rules.loads_note(results, view.show))
    else:
        assert what == "show_result"
        drawn = [call[1] for call in calls[:at] if call[0] == "set_sequence"] or drawn
        geometry = viz.result_geometry(results.mesh, planar=view.geometry.planar)
        ids, mode = geometry.lines.ids, view.modes.get(view.show, 0)
        again = rules.sequence(results, geometry, view.show, mode,
                               *([solids.solved_shapes(results, ids)] if view.solid else []))
    assert same(drawn[0], again), f"{view.show} is drawn of other results"


def check_results(window):
    """Results that are called current are those that a run of the study gives now."""
    session, project = window.session, window.session.project
    for sid, results in session.study_results.items():
        again = analysis.solve(project, project.studies[sid]).results
        for part in ("static", "modal", "buckling", "envelope", "buckling_envelope"):
            assert same(getattr(results, part), getattr(again, part), 1e-7), (
                f"study {sid} has another {part}")
        assert [(x.name, x.factors) for x in results.loads] == [
            (x.name, x.factors) for x in again.loads], f"study {sid}: other loads"


def check(window, dialogs, person):
    assert not [asked for asked in dialogs.asked if asked[0] == "error"
                and asked[1] != "Can't run the analysis"], dialogs.asked[-1]
    check_loads(window)
    check_design(window)
    check_picture(window)
    rng, last = person.rng, person.done[-1].partition(":")[0] if person.done else ""
    if rng.random() < (0.9 if last in ("show_combination", "undo", "redo", "end_run") else 0.3):
        before = seen(window)
        show_it_all_again(window)
        after = seen(window)
        if before["properties"] is None:
            after["properties"] = None
        assert not (found := differences(before, after)), "out of date:\n" + "\n".join(found)
    if rng.random() < 0.06:
        check_results(window)
    if rng.random() < 0.06:
        data = native_json.to_dict(window.session.project)
        assert native_json.to_dict(native_json.from_dict(data)) == data


def start(seed):
    """A small frame with three load cases; or it, or the footbridge, with combinations and studies
    of their envelopes; or a strut that nothing holds sideways. Some have a design code."""
    if seed % 3 == 0:
        project = strut(elements=2)
        project.set_design(Design(("en-1993", "aisc-lrfd", "")[seed // 3 % 3]))
        project.set_member_design(2, MemberDesign(length_y=6.0))
        return project
    if seed % 2 == 0:
        return frame()
    project = bridge(1) if seed % 5 == 4 else with_combinations()
    for kind in ("static", "buckling"):
        project.add_study(kind, loads=StudyLoads("envelope", "strength"))
    return project


@pytest.mark.parametrize("seed", _seeds())
def test_every_panel_agrees_whatever_is_done(window, dialogs, runner, seed, monkeypatch):
    monkeypatch.setattr(stepper, "PACE", 3600.0)  # what plays goes on when the person waits
    dialogs.rng = random.Random(seed)
    project = start(seed)
    project.ensure_studies()
    roomy(window).session.load(project)
    window.activateWindow()
    person = Person(window, runner, seed)
    try:
        check(window, dialogs, person)
        for _ in range(STEPS):
            person.act()
            check(window, dialogs, person)
        # And back to the start, and on again to the same project.
        while window.jobs.running:
            person.end_run()
        window.cancel_new()
        if window._commit_field(again_ok=True):
            last, steps = native_json.to_dict(window.session.project), window.session.undo_steps
            for _ in range(steps):
                assert window.undo(1)
                check_loads(window)
            for _ in range(steps):
                assert window.redo(1)
                check_loads(window)
            now = native_json.to_dict(window.session.project)
            last.pop("current_case", None), now.pop("current_case", None)
            assert now == last
    except BaseException:
        print(f"\nseed {seed}, after {len(person.done)} things done; the last of them:")
        for number, said in list(enumerate(person.done, 1))[-25:]:
            print(f"  {number}. {said}")
        raise

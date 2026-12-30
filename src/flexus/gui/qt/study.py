"""The current study's settings, as the dialog that edits them shows them (the Properties panel
lists them, flexus.app.inspector), drawn to its board (docs/design/mockups/StudyLoads.dc.html).
Two kinds are grouped apart: the study's own, its loads, its elements per member and its modes
(a modal study) or buckling modes (a buckling one), and the model's, Planar frame, which every
study solves with. Studies ▸ Settings opens the dialog, and so does Edit in the panel.

The loads are all the load cases together, one load case or combination, or an envelope of the
combinations of a set. A modal study applies none, and a project with one load case and no
combinations leaves nothing to choose: neither has them.

The dialog changes no project itself: it gives back the settings it shows when the person
presses OK, and the window makes them one edit. Its boxes refuse what isn't a whole number in
their range as it is typed, and the mouse wheel turns a box only once it has been clicked
into, so that scrolling past one can't change the model.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QDialog, QSpinBox, QWidget

from ...app.generating import counted
from ...core.model.loads import PURPOSES, StudyLoads
from ...core.model.project import MAX_BUCKLING_MODES, MAX_ELEMENTS, MAX_MODES
from .boardparts import BOX, BOX_GAP, BoardList, Choice, RadioRow, Words, advance
from .chrome import DialogButton, DialogFooter, KeyboardUse, Themed, WheelGuard, restyle_all
from .look import current, fill_background, layout_units

#: The settings, by their names in flexus.core.model.project (Settings and StudyDef), with
#: what the panel and the dialog call them.
NAMES = ("planar", "loads", "elements_per_member", "modes", "buckling_modes")
#: The model's settings, which every study solves with; the others are the study's.
MODEL_NAMES = ("planar",)
TITLES = {"planar": "Planar frame (X–Z)", "loads": "Loads",
          "elements_per_member": "Elements per member", "modes": "Modes",
          "buckling_modes": "Buckling modes"}
#: The study's own settings that a study of each kind has, besides its elements per member.
OWN = {"static": (), "modal": ("modes",), "buckling": ("buckling_modes",)}
HEADINGS = ("This study", "The model, for every study")
INTRO = "What this study solves, and how finely."
NOTE = ("These belong to the model: changing them makes every study\u2019s results out of "
        "date.")
#: The three ways to choose a study's loads, by StudyLoads.what ("case" and "combination"
#: are one way).
CHOICES = {"all": "All load cases together", "one": "One load case or combination",
           "envelope": "An envelope of"}
ENVELOPE_NOTE = ("Solves each load case once, and keeps the largest and smallest of every "
                 "result with the combination it came from.")
#: The dialog's width, its content's left and width, and the height it has with loads, as the
#: board's 500 px leave it under its header and inside its border.
WIDTH, LEFT, CONTENT, WITH_LOADS = 438, 24, 390, 458


class LoadChoices(NamedTuple):
    """What a study's loads can be: the load ``cases`` and ``combinations`` ((id, name) each),
    and the sets an envelope can be of (``envelopes``: (key, words) each)."""

    cases: tuple
    combinations: tuple
    envelopes: tuple


def choices_of(project, loads):
    """The LoadChoices of ``project``, for a study that applies ``loads``."""
    envelopes = []
    for key in (*PURPOSES, "every"):
        number = len(project.envelope_combinations(key))
        if number or loads == StudyLoads("envelope", key):
            envelopes.append((key, f"All {counted(number)}" if key == "every"
                              else f"{PURPOSES[key]}, {counted(number)}"))
    return LoadChoices(tuple((lid, case.name) for lid, case in project.load_cases.items()),
                       tuple((cid, c.name) for cid, c in project.combinations.items()),
                       tuple(envelopes))


def values_of(project, sid):
    """The settings of the study ``sid`` of ``project`` as a dict by NAMES: the model's
    planar, the study's own the rest, and "choices", the LoadChoices of its loads."""
    study = project.studies[sid]
    return {"planar": project.settings.planar,
            "choices": choices_of(project, study.loads),
            **{name: getattr(study, name) for name in NAMES if name not in MODEL_NAMES}}


def set_value(project, sid, name, value):
    """Set the setting ``name`` of the study ``sid`` of ``project``, or of the model."""
    if name == "loads":
        project.set_study_loads(sid, value)
    else:
        setattr(project.settings if name in MODEL_NAMES else project.studies[sid], name, value)


class StudySettingsDialog(Themed, QDialog):
    """The dialog for a study's settings, showing ``values`` (a dict by NAMES, and its
    "choices") at first, of a study of ``kind``: the boxes of the settings its kind has."""

    def __init__(self, values, parent=None, kind="static"):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle("Study settings")
        self.setObjectName("studySettings")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.keyboard = KeyboardUse(self)
        choices = values.get("choices")
        loads = values.get("loads", StudyLoads())
        self.offers_loads = bool(
            kind != "modal" and choices is not None
            and (len(choices.cases) > 1 or choices.combinations or loads.what == "envelope"))
        self.intro = Words(INTRO, self, line=18)
        self.headings = [Words(text, self, heading=True) for text in HEADINGS]
        self.loads_label = Words(TITLES["loads"], self)
        self.radios = {key: RadioRow(text, self) for key, text in CHOICES.items()}
        self.one_list = BoardList("The load case or combination", self)
        self.envelope_list = BoardList("The envelope\u2019s combinations", self)
        self.about = Words(ENVELOPE_NOTE, self, size="fsSm", line=16)
        self.one, self.envelopes = [], []  # what each row of the lists is, or None for a line
        if self.offers_loads:
            self._fill_lists(choices)
        self.guard = WheelGuard(self)
        self.elements = self._number_box(MAX_ELEMENTS, "elements_per_member")
        self.modes = self._number_box(MAX_MODES, "modes")
        self.buckling_modes = self._number_box(MAX_BUCKLING_MODES, "buckling_modes")
        self.boxes = {"elements_per_member": self.elements, "modes": self.modes,
                      "buckling_modes": self.buckling_modes}
        self.labels = []
        for name in ("elements_per_member", *OWN[kind]):
            label = Words(TITLES[name], self)
            label.setBuddy(self.boxes[name])
            self.labels.append(label)
        for name, box in self.boxes.items():
            box.setVisible(name in ("elements_per_member", *OWN[kind]))
        for widget in (self.loads_label, *self.radios.values(), self.one_list,
                       self.envelope_list, self.about):
            widget.setVisible(self.offers_loads)
        self.planar = Choice(TITLES["planar"], self)
        self.note = Words(NOTE, self, size="fsSm", line=16)
        self.footer = DialogFooter(self)
        self.ok = self.footer.add_right(DialogButton("OK", "primary"))
        self.cancel = self.footer.add_right(DialogButton("Cancel", "secondary"))
        self.ok.setDefault(True)
        self.ok.clicked.connect(lambda _c=False: self.accept())
        self.cancel.clicked.connect(lambda _c=False: self.reject())
        for radio in self.radios.values():
            radio.toggled.connect(self._enable_lists)
        self.show_values(values)
        chain = [*self.radios.values(), self.one_list, self.envelope_list,
                 *(self.boxes[n] for n in ("elements_per_member", *OWN[kind])), self.planar,
                 self.ok, self.cancel]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)
        self._place()

    def _fill_lists(self, choices):
        for what, items in (("case", choices.cases), ("combination", choices.combinations)):
            if what == "combination" and items:
                self.one_list.insertSeparator(self.one_list.count())
                self.one.append(None)
            for key, name in items:
                self.one_list.addItem(name)
                self.one.append(StudyLoads(what, key))
        for key, words in choices.envelopes:
            self.envelope_list.addItem(words)
            self.envelopes.append(StudyLoads("envelope", key))

    def _number_box(self, high, name):
        box = QSpinBox(self)
        box.setRange(1, high)
        box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        box.setAccessibleName(TITLES[name])
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not from the wheel
        box.installEventFilter(self.guard)
        return box

    def show_values(self, values):
        self.planar.setChecked(values["planar"])
        for name, box in self.boxes.items():
            if name in values:
                box.setValue(values[name])
        if self.offers_loads:
            self._show_loads(values["loads"])

    def _show_loads(self, loads):
        # A list not chosen offers the first combination, or else the first load case; and
        # the envelope its first set.
        first = next((i for i, one in enumerate(self.one)
                      if one is not None and one.what == "combination"), 0)
        self.one_list.setCurrentIndex(self.one.index(loads) if loads in self.one else first)
        if loads in self.envelopes:
            self.envelope_list.setCurrentIndex(self.envelopes.index(loads))
        self.radios["envelope"].setEnabled(bool(self.envelopes))
        way = "one" if loads.what in ("case", "combination") else loads.what
        self.radios[way].setChecked(True)
        self._enable_lists()

    def _enable_lists(self, _on=None):
        self.one_list.setEnabled(self.radios["one"].isChecked())
        self.envelope_list.setEnabled(self.radios["envelope"].isChecked())

    def loads(self):
        """The StudyLoads chosen."""
        if self.radios["one"].isChecked():
            return self.one[self.one_list.currentIndex()]
        if self.radios["envelope"].isChecked():
            return self.envelopes[self.envelope_list.currentIndex()]
        return StudyLoads()

    def values(self):
        """The settings shown, by NAMES: a number typed but not yet entered counts. The
        loads are there only where the dialog offers them."""
        names = ("elements_per_member", *OWN[self.kind])
        for name in names:
            self.boxes[name].interpretText()
        found = {"planar": self.planar.isChecked(),
                 **{name: self.boxes[name].value() for name in names}}
        if self.offers_loads:
            found["loads"] = self.loads()
        return found

    # ---- where each part is ---------------------------------------------------------------------
    def _place(self):
        """Lay the parts out as the board's column does, and take the height they need."""
        look = self.look
        ctrl, line = look.px("ctrlH"), look.line("fs")

        def words(label, x, top, width):
            high = len(label.lines(width)) * label.line()
            label.setGeometry(round(x), round(top), round(width), round(high + 0.5))
            return top + high

        def field(name, text, top):
            label = self.labels[("elements_per_member", *OWN[self.kind]).index(name)]
            wide = advance(look, text, look.px("fs"))
            words(label, LEFT, top + layout_units((ctrl - line) / 2), wide + 1)
            self.boxes[name].setGeometry(round(LEFT + wide + 12), round(top), 64, round(ctrl))
            return top + ctrl

        y = words(self.intro, LEFT, 16, CONTENT) + 18
        y = words(self.headings[0], LEFT, y, CONTENT) + 10
        if self.offers_loads:
            y = words(self.loads_label, LEFT, y, CONTENT) + 6
            lists = {"one": self.one_list, "envelope": self.envelope_list}
            for key, radio in self.radios.items():
                top = y + layout_units((ctrl - line) / 2)
                wide = BOX + BOX_GAP + advance(look, CHOICES[key], look.px("fs"))
                radio.place(QRectF(LEFT, top, wide, line),
                            QRectF(LEFT, top + (line - BOX) / 2, BOX, BOX),
                            QPointF(LEFT + BOX + BOX_GAP, look.baseline(top, line)))
                if key in lists:
                    left = LEFT + wide + 8
                    lists[key].place(QRectF(left, y, LEFT + CONTENT - left, ctrl))
                y += ctrl + 6
            y = words(self.about, LEFT, y + 4, CONTENT) + 10
        for name in ("elements_per_member", *OWN[self.kind]):
            y = field(name, TITLES[name], y) + 10
        y = words(self.headings[1], LEFT, y + 8, CONTENT) + 8
        y += self.planar.arrange(LEFT, y, CONTENT) + 8
        y = words(self.note, LEFT, y, CONTENT) + 12
        if self.offers_loads:
            y = max(y, WITH_LOADS - DialogFooter.HEIGHT)
        height = round(y) + DialogFooter.HEIGHT
        self.setFixedSize(WIDTH, height)
        self.footer.setGeometry(0, height - DialogFooter.HEIGHT, WIDTH, DialogFooter.HEIGHT)
        self.update()

    def restyle(self):
        for box in self.boxes.values():
            box.setFont(self.look.font("fs", 400, "mono"))
        for piece in (self.intro, *self.headings, self.loads_label, *self.labels, self.about,
                      self.note):
            piece.restyle()
        for widget in (self.one_list, self.envelope_list):
            widget.restyle()
        self._place()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        client = QRectF(self.rect())
        fill_background(painter, client, self.look.background("dlgBg"),
                        client.adjusted(0, -40, 0, 0))

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.keyboard.start()
        chosen = next((r for r in self.radios.values() if r.isChecked()), None)
        focus = chosen if self.offers_loads else self.elements
        focus.setFocus(Qt.FocusReason.OtherFocusReason)


def is_number(text):
    """Whether ``text`` is a number, which the Properties panel writes in the mono font."""
    try:
        float(text)
    except ValueError:
        return False
    return True


#: The pieces that a word may be broken into: each up to the hyphen or dash at its end.
BREAKS = re.compile(r"(?:[^-–]|-(?=\d))*(?:-(?!\d)|–)|(?:[^-–]|-(?=\d))+")


def wrapped(font, text, width):
    """``text`` broken into lines no wider than ``width`` px in ``font``, as a browser wraps a
    table's cell: at its spaces, or after a hyphen or dash, as "Self-" and "weight", but not at a
    hyphen before a digit, as in "EN 1993-1-1". What can't be broken and is wider than that has a
    line of its own."""
    metrics = QFontMetricsF(font)
    lines = []
    for word in text.split(" "):
        for index, piece in enumerate(BREAKS.findall(word)):
            joined = (lines[-1] + (" " if index == 0 else "") + piece) if lines else piece
            if lines and metrics.horizontalAdvance(joined) <= width:
                lines[-1] = joined
            else:
                lines.append(piece)
    return lines or [""]


def edit(values, kind, parent):
    """Show the dialog over ``parent`` with ``values``, for a study of ``kind``, and return the
    settings it shows once the person presses OK, or None if they cancel. The dialog is
    deleted once answered."""
    dialog = StudySettingsDialog(values, parent, kind)
    restyle_all(dialog, current())
    answer = dialog.values() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return answer


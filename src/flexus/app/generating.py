"""What the Generate combinations dialog says and lists, and the edit it makes: the words of the
options a code has, the notes under the load cases, the rows of the combinations, and apply().

The dialog itself is flexus.gui.qt.generate; the combinations are flexus.core.combinations'.
"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass

from ..core import combinations as cb
from ..core.model.common import listed
from ..core.model.loads import KINDS, Combination

TITLE = "Generate combinations"
#: What the edit is called in Undo.
LABEL = TITLE
#: The tip of the buttons that open the dialog.
TIP = "Generate combinations from a design code"
FOOTNOTE = "Replaces the ones generated before. Combinations you typed stay."
CASES, INCLUDE, HELP, HALF = "Load cases", "Include", "Loads that help", "Live load with wind"
HALF_LIVE = ("At 0.5: for 100 psf (4.79 kN/m²) or less, but not garages or where people "
             "gather")
SDS = "S_{DS}"
SDS_NOTE = "For the vertical part of the earthquake, 0.2 S_{DS} D."
NONE_MADE = "These load cases and options make no combinations."
#: What is said besides of combinations added to a project whose studies run none.
CHOOSE = "Study settings choose which of them a study runs."
NOTHING_WANTED = "Tick something under Include."
#: The loads that a code can leave out where they help, as the words for it name them, and
#: those that only EN 1990 can: ASCE 7 has combinations of its own without the wind.
_LEFT_OUT, _LEFT_OUT_EN = ("live", "roof_live", "snow", "rain"), ("wind", "temperature")


@dataclass
class Answer:
    """What the dialog gives: the load cases whose type or category changed ({id: LoadCase}),
    the ``combinations`` that are ticked, and the ``options`` they were made with."""

    cases: dict
    combinations: list
    options: cb.Options


def apply(project, answer):
    """Make ``answer`` to ``project``: change its load cases, and put the combinations in the
    place of those generated before. ProjectError says why it can't, such as a study that
    runs a combination that would be gone; make it one edit, which then changes nothing."""
    for lid, case in answer.cases.items():
        project.update_load_case(lid, copy(case))
    project.replace_generated([copy(c) for c in answer.combinations], answer.options)


def refusal(project, answer):
    """Why apply() would be refused, or None. It changes nothing."""
    trial = copy(project)
    trial.load_cases = dict(project.load_cases)
    trial.combinations = dict(project.combinations)
    try:
        apply(trial, answer)
    except ValueError as exc:
        return str(exc)
    return None


def counted(number):
    """"15 combinations", "1 combination"."""
    return f"{number} combination{'' if number == 1 else 's'}"


def added_message(number, project):
    """What the status bar says of ``number`` combinations added to ``project``, and of how to
    run them while no study of it does."""
    run = any(study.loads.what in ("combination", "envelope")
              for study in project.studies.values())
    return f"Added {counted(number)}." + ("" if run else f" {CHOOSE}")


def button_text(number):
    return f"Add {counted(number)}" if number else "Add combinations"


def includes(code):
    """[(Options field, words)] of what ``code`` can make."""
    if cb.is_european(code):
        return [("strength", "Strength (6.10a and 6.10b)" if code == "en-6.10ab"
                 else "Strength (6.10)"),
                ("service", "Service, characteristic (6.14)"),
                ("frequent", "Service, frequent (6.15)"),
                ("quasi_permanent", "Service, quasi-permanent (6.16)")]
    clause = "2.3.1" if code.startswith("lrfd") else "2.4.1"
    return [("strength", f"Strength ({clause})"), ("service", "Service (D + L)")]


def helps(options, load_cases):
    """[(Options field, words)] of the choices about loads that help, for ``load_cases`` that
    have such loads: those that change anything with the others of ``options``."""
    european = cb.is_european(options.code)
    present = [case.kind for case in load_cases.values()]
    kinds = [kind for kind in _LEFT_OUT + (_LEFT_OUT_EN if european else ()) if kind in present]
    found = [("dead_at_one", "Dead load at 1.0 where it helps")] if european else []
    if european and options.dead_at_one and present.count("dead") > 1:
        found.append(("dead_together", "All dead load cases take the same factor"))
    if kinds:
        words = listed(KINDS[kind].name.lower() for kind in kinds)
        words = words[:1].upper() + words[1:]
        if len(kinds) == 1:
            load = " load" if kinds[0] in ("live", "roof_live") else ""
            found.append(("leave_out", f"{words}{load} left out where it helps"))
        else:
            found.append(("leave_out", f"{words} left out where they help"))
    return found


def has_half_live(code, load_cases):
    """Whether ``code`` may take the live load at half beside the wind: LRFD, with one."""
    return code.startswith("lrfd") and any(c.kind == "live" for c in load_cases.values())


def has_sds(code, load_cases):
    """Whether ``code`` needs S_DS: an American one, with an earthquake among the loads."""
    return not cb.is_european(code) and any(c.kind == "earthquake" for c in load_cases.values())


def psi_note(case):
    """A load case's ψ₀, as "ψ_{0} 0.7", or None if it has no factors."""
    psi = case.psi_factors
    return None if psi is None else f"ψ_{{0}} {psi[0]:.6g}"


def one_at_a_time(load_cases, code):
    """"Wind and snow cases are taken one at a time.", of the types that have several cases, or
    of wind if none has; or None."""
    kinds = [case.kind for case in load_cases.values()]
    types = ["wind", "snow", "earthquake"] + (["temperature"] if cb.is_european(code) else [])
    named = [k for k in types if kinds.count(k) > 1] or [k for k in ("wind",) if k in kinds]
    if not named:
        return None
    words = listed(KINDS[kind].word for kind in named)
    return f"{words[:1].upper()}{words[1:]} cases are taken one at a time."


def letters(load_cases, code):
    """{load case id: its letter}, in ``code``'s letters, before anything is made."""
    return cb.letters(load_cases, [Combination("", code=code)])


def headings(code):
    """What the list calls its two groups, by purpose."""
    if cb.is_european(code):
        return {"strength": "Strength (ULS)", "service": "Service (SLS)"}
    return {"strength": f"Strength ({code.split('-')[0].upper()})", "service": "Service"}


def rows(load_cases, combinations, code):
    """The list's rows for ``combinations``, just made by ``code``: ("group", words) before
    each group, and (index in combinations, name, sum, what sets it apart or where it is
    from) for each."""
    letter = letters(load_cases, code)
    said = cb.why if cb.is_european(code) else cb.origin
    found = []
    for purpose, heading in headings(code).items():
        group = [(i, c) for i, c in enumerate(combinations) if c.purpose == purpose]
        if group:
            found.append(("group", f"{heading} · {len(group)}"))
            found += [(i, c.name, cb.sum_text(c.factors, letter), said(c, load_cases))
                      for i, c in group]
    return found

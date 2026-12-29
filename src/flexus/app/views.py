"""What a 3D view shows of a project's results, and what it says about it, for any front end:
the rules of the Tk app's 3D view tab, which the new desktop app's view bar follows.

A view shows the model, or once the project is solved, a result: the deflected shape, the
stress in the members, or a mode or buckling shape, as the analyses that ran give them
(available). A mode or buckling shape is chosen by its label (mode_labels). Shapes are
drawn with their movements exaggerated: "Auto" by default, which draws the largest
movement at 12% of the size of the members analysed (flexus.app.viz.auto_scale), or a
number typed in, with anything else taken as Auto (exaggeration). Each result has its title
(title), and its colour bar is marked at round values (ticks).

The results of an envelope of load combinations are shown as the envelope, or as one of its
combinations, whose own results are like any other study's (flexus.app.envelopes.results_of):
Loads says which, for all that names it. The forces have a largest and a smallest at every
point, and the stress in an element a largest; a shape can't be the largest of several, so
under the envelope it is that of the combination that governs it (governing).

The model is shown with the loads of all its load cases, or where there are several to choose
from, with those of one, or of a combination: ModelLoads says which, for all that names them.

Nothing here draws: sequence() gives the frames a view draws, as a viz.FrameSequence, and the
front end draws them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..core import combinations, units
from ..core.model.project import ALL_LOADS, ENVELOPE_NAMES, StudyLoads
from . import diagrams, envelopes, viz

__all__ = ["AUTO", "BUCKLING", "DEFLECTED", "DESIGN", "EXAGGERATIONS", "FORCES", "LOAD_CASE",
           "MODEL", "MODES",
           "MOST_TIMES_AUTO", "SHAPES", "STRESS", "Loads", "ModelLoads", "available",
           "buckling_factors", "exaggeration",
           "governing", "is_envelope", "lacking", "loads_of", "loads_note", "mode_labels",
           "model_loads", "sequence", "several_loads", "stepping", "still_shown", "ticks",
           "title"]
#: What the loads of a study are called where it applies every load case together, as it does
#: until the person chooses otherwise.
LOAD_CASE = ALL_LOADS

#: The views a project can show, in their order (the Tk app's Show box has them so).
MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (
    "Model", "Deflected shape", "Stress", "Mode shapes", "Buckling shapes")
#: What else the model can show, whatever its results: how long its members are when they buckle,
#: and which of them aren't ready to be checked (flexus.app.designview).
DESIGN = "Design data"
#: The member forces drawn as diagrams on every member (flexus.app.diagrams), each a view of a
#: static study's results, named as the ribbon, the study card and the diagram key name it.
FORCES = tuple(force.name for force in diagrams.FORCES)
#: The results drawn as a shape that moves, whose movements are exaggerated.
SHAPES = (DEFLECTED, MODES, BUCKLING)
#: The exaggerations the Tk app's box offers: Auto first, then factors to type over (the
#: Qt app's menus have their own list, flexus.gui.qt.views.SCALES).
AUTO = "Auto"
EXAGGERATIONS = (AUTO, "1", "10", "100", "1000")
#: The most an exaggeration typed in counts for, as a multiple of Auto's. A million times
#: Auto draws a shape's largest movement over 100,000 times the size of the model, which is
#: then a dot beside it. Far more overflows the float32 points that VTK draws, which then
#: draws nothing at all.
MOST_TIMES_AUTO = 1e6
#: The kind of shape viz.mode_sequence draws for each view of mode shapes.
_MODE_KINDS = {MODES: "mode", BUCKLING: "buckling"}


def available(results):
    """The views there are of a project with ``results``, or with None, of one not solved,
    in their order: always the model; with a static analysis, the deflected shape,
    the stress and the six member forces; then the mode shapes and the buckling shapes, for
    those analyses that ran."""
    views = [MODEL]
    if results is not None:
        if results.has("static"):
            views += [DEFLECTED, STRESS, *FORCES]
        if results.has("modal"):
            views.append(MODES)
        if results.has("buckling"):
            views.append(BUCKLING)
    return views


# ---- which loads the results are of -----------------------------------------------------------

@dataclass(frozen=True)
class Loads:
    """The loads that the results shown are of, which the study card, the stepper, Properties
    and the Browser all name from here. ``name`` is what the study applies: "All loads", a load
    case or a combination, as ``noun`` says, or an envelope ("Strength envelope"), which has
    ``combinations`` too, their names in the project's order, and ``place``, the one of them
    shown, from 0, or None while the envelope itself is."""

    name: str = LOAD_CASE
    noun: str = "load case"
    combinations: tuple = ()
    place: int | None = None

    @property
    def shown(self):
        """What to call what is shown: the combination of an envelope, if one is."""
        return self.name if self.place is None else self.combinations[self.place]


def is_envelope(results):
    """Whether ``results`` are those of an envelope as a whole, and not of one set of loads."""
    return results is not None and (results.envelope is not None
                                    or results.buckling_envelope is not None)


def loads_of(project, study, results=None, place=None):
    """The Loads of ``study``, a StudyDef of ``project``: with its ``results``, as an analysis
    gave them, those it was solved with, which an edit since may have changed, and without, those
    it applies now. ``place`` is the combination of its envelope that is shown, or None."""
    many = study.loads.what == "envelope"
    if results is None or not results.loads:
        names = [c.name for c in project.envelope_combinations(study.loads.key).values()
                 ] if many else ()
        return Loads(project.loads_name(study.loads),
                     "combination" if many or study.loads.what == "combination" else "load case",
                     tuple(names))
    if is_envelope(results):
        return Loads(project.loads_name(study.loads) if many else ENVELOPE_NAMES["every"],
                     "combination", tuple(loads.name for loads in results.loads), place)
    one = results.loads[0]
    return Loads(one.name, "load case" if one.combination is None else "combination")


# ---- which loads the model is shown with -------------------------------------------------------

def several_loads(project):
    """Whether ``project`` has loads to choose from: several load cases, or any combination."""
    return len(project.load_cases) > 1 or bool(project.combinations)


@dataclass(frozen=True)
class ModelLoads:
    """The loads that the model of a project with several_loads is shown with, which the card
    over it and the stepper name from here. ``shown``, a StudyLoads, says which: "all" the load
    cases, the current "case", or a "combination". ``cases`` and ``combinations`` are those there
    are to choose from, in the project's order, as (StudyLoads, name), and ``place`` which of its
    kind is shown, from 0, or with all the load cases, which is the current one. ``note`` is what
    there is to say of it: "New loads go into Wind.", or a combination as a sum, which is set in
    the number font (``mono``)."""

    shown: StudyLoads
    cases: tuple
    combinations: tuple
    place: int
    note: str
    mono: bool = False

    @property
    def noun(self):
        return "combination" if self.shown.what == "combination" else "load case"

    @property
    def steps(self):
        """What a stepper goes through: the load cases, or while one is shown, the
        combinations."""
        return self.combinations if self.shown.what == "combination" else self.cases

    @property
    def name(self):
        return self.steps[self.place][1]


def model_loads(project, shown):
    """The ModelLoads of ``project``, whose model is shown with ``shown`` (a StudyLoads), or None
    where there is nothing to choose from (several_loads)."""
    if not several_loads(project):
        return None
    cases = tuple((StudyLoads("case", lid), case.name)
                  for lid, case in project.load_cases.items())
    combined = tuple((StudyLoads("combination", cid), c.name)
                     for cid, c in project.combinations.items())
    if shown.what != "combination":
        return ModelLoads(shown, cases, combined, list(project.load_cases).index(
            project.current_case), f"New loads go into {project.load_case().name}.")
    letter = combinations.letters(project.load_cases, project.combinations.values())
    loads = combinations.sum_text(project.combinations[shown.key].factors, letter)
    return ModelLoads(shown, cases, combined, list(project.combinations).index(shown.key),
                      loads or "No loads.", bool(loads))


def still_shown(project, shown):
    """Which loads the model of ``project`` is shown with, now that it has changed under
    ``shown`` (a StudyLoads): the same, one load case always being the current one, or all the
    load cases if what was shown is gone, or there is nothing left to choose from."""
    held = {"case": project.load_cases, "combination": project.combinations}
    if shown.key not in held.get(shown.what, ()) or not several_loads(project):
        return StudyLoads()
    return StudyLoads("case", project.current_case) if shown.what == "case" else shown


#: What is said of the combination whose shape stands for an envelope's.
_GOVERNS = {DEFLECTED: "moves the most", STRESS: "has the largest stress", BUCKLING: "governs"}


def governing(results, view, solid=False):
    """The combination that ``view`` of an envelope's ``results`` draws, where it draws one: (its
    place, what the view says of it, "ULS-2 governs"), or None for any other view, and for
    results that aren't an envelope's. The deflected shape is that of the combination that moves
    the most and the buckling shapes are those of the one with the lowest load factor; and
    with ``solid``, the stress on the members' solids is that of the one with the highest."""
    if not is_envelope(results):
        return None
    if view == BUCKLING and results.buckling_envelope is not None:
        place = results.buckling_envelope.governing
    elif results.envelope is None or not (view == DEFLECTED or (view == STRESS and solid)):
        return None
    else:
        highest = results.envelope.peak_stress_member() if view == STRESS else None
        if highest is None:  # none has a stress where no section has its extreme fibres
            view = DEFLECTED
        place = (highest or results.envelope.peak_movement())[2]
    return place, f"{results.loads[place].name} {_GOVERNS[view]}"


def loads_note(results, view, solid=False):
    """What a saved picture of ``view`` says of the loads its ``results`` are of, as the study
    card isn't on it: "" where every load case acts together, as in a project that has only
    one."""
    if not is_envelope(results):
        name = results.loads[0].name if results.loads else LOAD_CASE
        return "" if name == LOAD_CASE else f"Loads: {name}."
    count = len(results.loads)
    over = f"{count} combination{'' if count == 1 else 's'}"
    governs = governing(results, view, solid)
    if governs is not None:
        return f"Of {over}, {governs[1]}."
    return f"The largest and smallest over {over}." if view in FORCES else (
        f"The largest over {over}.")


def mode_labels(results, view):
    """The modes there are in ``view``, numbered from 1: each natural mode as "k: f Hz"
    in Mode shapes, each buckling mode as "k: factor f" in Buckling shapes, and nothing in
    the other views, nor where ``results`` have no such analysis. Under an envelope the buckling
    modes are the governing combination's."""
    if results is None:
        return []
    if view == MODES and results.modal is not None:
        return [f"{k}: {units.fmt(f)} Hz" for k, f in enumerate(results.modal.frequencies, 1)]
    if view == BUCKLING:
        return [f"{k}: factor {units.fmt(f)}" for k, f in enumerate(buckling_factors(results), 1)]
    return []


def buckling_factors(results):
    """The load factors of the buckling modes of ``results``, or under an envelope those of the
    combination that governs; () where they have none."""
    found = results.buckling_envelope
    if found is not None:
        return found.found[found.governing].load_factors
    return () if results.buckling is None else results.buckling.factors


def lacking(results):
    """Why the ``results`` of one combination of an envelope have no buckling shapes, in the few
    words that the study card has room for: their note says it in full."""
    pressed = not any(note.endswith(envelopes.NO_COMPRESSION[1:]) for note in results.notes)
    return "The analysis failed" if pressed else "No member in compression"


def stepping(results, view, mode=0, loads=Loads()):
    """What a stepper over a study's results steps through, as (noun, count, index, detail):
    for the study whose result is ``view``, with ``mode``, from 0, shown. Modal and
    buckling studies step through their modes, each with its frequency or load factor as
    its detail; any other study has the one load case or combination that ``loads`` says, which
    has nothing to step to. A modal or buckling study with no results has no modes, so 0 of
    them. An envelope is stepped through by its combinations instead (Loads.combinations)."""
    if view not in _MODE_KINDS:
        return loads.noun, 1, 0, loads.name
    noun = "mode" if view == MODES else "buckling mode"
    labels = mode_labels(results, view)
    if not labels:
        return noun, 0, 0, ""
    mode = min(max(mode, 0), len(labels) - 1)
    return noun, len(labels), mode, labels[mode].partition(": ")[2]


def sequence(results, geometry, view, mode=0, shapes=None):
    """The frames of ``view`` of ``results``, drawn on ``geometry``, the viz.ResultGeometry of
    their mesh: for Mode shapes and Buckling shapes, of mode ``mode``, counted from 0. The
    model is no result, so it has none: ValueError, as for a view the results don't have.

    With ``shapes``, the results' own (flexus.app.solids.solved_shapes), they are drawn on the
    members' solids, as in a view's Solid mode: the shapes as the lines' are, and the Stress as
    the normal stress at each point of the solids' surface (viz.normal_stress_sequence), drawn
    deformed.

    Of an envelope's results a shape is that of the combination that governs it (governing), and
    the stress on the lines is the largest of all the combinations. The note says so, as it says
    what loads any other results are of, if a study can tell them apart (loads_note)."""
    found = governing(results, view, shapes is not None)
    drawn = results
    if found is not None:
        drawn = envelopes.results_of(results, found[0])
        if drawn.mesh is not results.mesh:
            geometry = viz.loaded_geometry(geometry, drawn.mesh)
    drawn = _sequence(drawn, geometry, view, mode, shapes)
    said = loads_note(results, view, shapes is not None)
    return replace(drawn, note="\n".join(n for n in (drawn.note, said) if n)) if said else drawn


def _sequence(results, geometry, view, mode, shapes):
    """The frames of ``view``, as sequence has them, without the note of the loads."""
    if view == STRESS and shapes is not None:
        return viz.normal_stress_sequence(results, geometry, shapes)
    if view == DEFLECTED:
        found = viz.static_sequence(results, geometry)
    elif view == STRESS:
        return viz.stress_sequence(results, geometry)
    elif view in _MODE_KINDS:
        found = viz.mode_sequence(results, _MODE_KINDS[view], mode, geometry)
    else:
        found = None
    if found is not None:
        return found if shapes is None else viz.with_solid(found, shapes)
    raise ValueError(f"{view!r} shows no result: a result is shown in "
                     f"{', '.join(map(repr, (DEFLECTED, STRESS, MODES, BUCKLING)))}")


def exaggeration(text, auto):
    """The exaggeration that ``text``, typed in as the Scale, asks for, with the text
    the Scale should then say: (scale, text). Auto, or nothing, gives ``auto``, the automatic
    one. A number greater than 0, and no more than MOST_TIMES_AUTO times ``auto``, gives
    itself, as it was typed. Anything else gives ``auto`` too, and the Scale goes back to
    Auto, as in the Tk app: a scale of 0, less, none at all or one that large would draw
    nothing sensible."""
    typed = text.strip()
    if typed.lower() not in ("", AUTO.lower()):
        try:
            value = float(typed)
        except ValueError:
            value = math.nan
        if math.isfinite(value) and 0 < value <= MOST_TIMES_AUTO * auto:
            return value, typed
    return auto, AUTO


def title(sequence, scale=1.0):
    """What a view says over ``sequence``, a line at a time, as the Tk app's titles say it:
    the deflected shape with its exaggeration, ``scale``, and the other results by their
    own titles, such as a mode's with its frequency; then the sequence's note, if it has
    one, such as that a mode only twists the members; and for a shape that moves, that the
    grey lines are where the members stand."""
    if sequence.kind == "static":
        lines = [f"Deflected shape, movements drawn {units.fmt(scale)}× actual size"]
    elif sequence.kind == "normal_stress":
        lines = [f"Normal stress, on the shape drawn {units.fmt(scale)}× actual size"]
    else:
        lines = [sequence.title]
    if sequence.note:
        lines.append(sequence.note)
    if sequence.displacement is not None and sequence.peak > 0:
        lines.append("Grey lines: original position")
    return "\n".join(lines)


def ticks(low, high, most=6):
    """Round values from ``low`` to ``high`` to mark on a colour bar, as a chart's axis marks
    them: 0, 2, 4, 6 and the like, steps of 1, 2, 2.5 or 5 times a power of ten, no more
    than ``most`` of them and as many as that allows. With no range between them, just
    ``low``."""
    if not high > low:
        return [low]
    # The smallest round step that leaves no more than ``most`` marks in the range.
    power = 10.0 ** math.floor(math.log10((high - low) / most))
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0):
        step = power * factor
        first = math.ceil(low / step - 1e-9)
        count = math.floor(high / step + 1e-9) - first + 1
        if count <= most:
            break
    # Round off what the steps added, so 0.30000000000000004 is marked as 0.3.
    digits = 12 - math.floor(math.log10(step))
    return [round((first + i) * step, digits) for i in range(count)]

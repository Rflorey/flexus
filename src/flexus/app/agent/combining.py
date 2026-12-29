"""The tool that generates load combinations, and how the tools say which loads a study
applies."""

from __future__ import annotations

from ...core.combinations import CODES, Options, generate, letters, origin, sum_text
from ...core.model.loads import APPLIES, ENVELOPES, StudyLoads
from .. import tables
from ..session import copy_project
from .common import Tool, ToolError, obj, page

__all__ = ["LOADS", "shown_loads", "study_loads", "tools"]

#: The schema of the loads a study applies.
LOADS = obj(("apply",), apply={"type": "string", "enum": list(APPLIES)},
            of={"type": ["string", "integer"]})
#: The options that only some codes have: how those codes start, and what they are called.
_ONLY = {**dict.fromkeys(("frequent", "quasi_permanent", "dead_at_one", "dead_together"),
                         ("en", "EN 1990")),
         "half_live": ("lrfd", "LRFD"), "sds": (("lrfd", "asd"), "ASCE 7")}


def study_loads(project, given):
    """The StudyLoads that ``given``, a tool's loads, says: shown_loads gives it back."""
    what, of = given["apply"], given.get("of")
    if what == "all":
        if of is not None:
            raise ToolError("loads: \"all\" applies every load case, so leave of out. For one, "
                            "apply \"case\".")
        return StudyLoads()
    if what == "envelope":
        if of not in ENVELOPES:
            raise ToolError(f"loads: of says which combinations an envelope is of: one of "
                            f"{', '.join(ENVELOPES)}.")
        return StudyLoads(what, of)
    find = tables.find_case if what == "case" else tables.find_combination
    return StudyLoads(what, find(project, of))


def shown_loads(project, loads):
    """``loads`` (a StudyLoads) for a result, as study_loads takes them, by name."""
    if loads.what == "all":
        return {"apply": "all"}
    of = loads.key if loads.what == "envelope" else project.loads_name(loads)
    return {"apply": loads.what, "of": of}


def _generate(box, args):
    dry_run = args.get("dry_run", False)
    if not dry_run:
        box.wait()
    project = box.session.project
    options = Options(**{name: value for name, value in args.items() if name != "dry_run"})
    for name, (codes, whose) in _ONLY.items():
        if getattr(options, name) != getattr(Options, name) and not options.code.startswith(codes):
            raise ToolError(f"{name} is an option of {whose} alone.")
    typed = [c.name for c in project.combinations.values() if not c.generated]
    made = generate(project.load_cases, options, typed)
    left_out = {project.load_cases[lid].name: why for lid, why in made.left_out.items()}
    if not made.combinations:
        raise ToolError(" ".join(["That gives no combinations.",
                                  *(f"{name}: {why}" for name, why in left_out.items())]))

    def change(project):
        project.replace_generated(made.combinations, options)

    after = copy_project(project)
    change(after)  # which refuses if a study runs one that would be gone
    changed = (list(after.combinations.items()) != list(project.combinations.items())
               or after.generated_with != project.generated_with)
    if changed and not dry_run:
        box.edit("Generate combinations", change)
    letter = letters(project.load_cases, made.combinations)
    rows = [{"name": c.name, "purpose": c.purpose, "sum": sum_text(c.factors, letter),
             "reason": origin(c, project.load_cases)} for c in made.combinations]
    listed = page(rows, 0, len(rows))
    return {**({"dry_run": True} if dry_run else {"changed": changed}),
            "code": CODES[options.code], "count": len(rows),
            "letters": {project.load_cases[lid].name: text for lid, text in letter.items()},
            "combinations": listed, "more": len(rows) - len(listed), "left_out": left_out}


def tools(box):
    def flag(text):
        return {"type": "boolean", "description": text}

    return [
        Tool("generate_combinations",
             "Make the load combinations of a design code from the load cases' types, in the "
             "place of those generated before; typed ones stay. It returns each one's name, "
             "purpose, sum and reason, and the load cases left out, with why. Set dry_run true "
             "to see them without changing anything. It is one Undo step. The factors are the "
             "code's recommended ones: tell the user that a National Annex or the building code "
             "in force may change them, and that a qualified engineer must check them.",
             obj(("code",),
                 code={"type": "string", "enum": list(CODES),
                       "description": "EN 1990 by expression 6.10, or by 6.10a and 6.10b; or "
                                      "AISC LRFD or ASD, by ASCE 7-22 or 7-16."},
                 strength=flag("Those for strength. True by default."),
                 service=flag("Those for service: EN 1990's characteristic ones, or ASCE 7's "
                              "D + L. True by default."),
                 frequent=flag("EN 1990's frequent ones for service too."),
                 quasi_permanent=flag("EN 1990's quasi-permanent ones for service too."),
                 dead_at_one=flag("EN 1990: some with the dead load at 1.0 too, for where it "
                                  "helps. True by default."),
                 dead_together=flag("EN 1990: all the dead load cases take the same factor, as "
                                    "loads of one source, not each its own."),
                 leave_out=flag("Some without the other loads too, for where they help. True by "
                                "default."),
                 half_live=flag("LRFD: the live load at 0.5 beside wind, snow or an earthquake, "
                                "for 100 psf (4.79 kN/m²) or less, but not garages or where "
                                "people gather."),
                 sds={"type": "number", "minimum": 0,
                      "description": "ASCE 7's S_DS, for the vertical part of an earthquake. "
                                     "Without it, an earthquake load case is left out."},
                 dry_run={"type": "boolean"}),
             lambda args: _generate(box, args), "edit"),
    ]

"""The tools for the design of the members: the code they are checked to, and buckling lengths
from a buckling study. The lengths themselves are rows of the table member_design."""

from __future__ import annotations

from dataclasses import fields, replace

from ...core import units
from ...core.design.lengths import AXES
from ...core.model.design import CODES, GAMMAS, INTERACTION, LATERAL
from .. import design, studylengths
from .common import Tool, ToolError, number_of, obj, page

__all__ = ["described_design", "tools"]

#: The name that set_design_code gives no code.
NONE = "none"
#: What to do about the lengths to look at, for which a window offers to select the members.
_LENGTHS = "Type them in member_design, or take them from a buckling study (take_study_lengths)"


def described_design(project):
    """The design code of ``project`` and what the checks to it still need, for a result."""
    chosen = project.design
    if not chosen.code:
        return {"code": None}
    its = {"code": chosen.code, "name": CODES[chosen.code].name}
    if chosen.family == "en":
        its.update({field.name: getattr(chosen, field.name) for field in fields(chosen)
                    if field.name != "code"})
    ready = sum(what == design.READY for what in design.status(project).values())
    return {**its, "members_ready": ready,
            "needs": [{"name": need.name, "is": need.text, "enough": need.ok,
                       **({} if need.ok else
                          {"do": _LENGTHS if need.name == "Buckling lengths" else need.tip})}
                      for need in design.needs(project)]}


def _set_code(box, args):
    box.wait()
    if not args:
        raise ToolError("Give a code, or what to change of EN 1993-1-1's factors and methods.")
    now = box.session.project.design
    code = args.get("code", now.code or NONE)
    code = "" if code == NONE else code
    others = {name: value for name, value in args.items() if name != "code"}
    if others and (not code or CODES[code].family != "en"):
        raise ToolError(f"{next(iter(others))} is a choice of EN 1993-1-1 alone.")
    chosen = replace(now, code=code, **others).checked()
    if chosen != now:
        box.edit("Change the design code" if code != now.code else "Change the design settings",
                 lambda project: project.set_design(chosen))
    return {"changed": chosen != now, "design": described_design(box.session.project)}


def _buckling(box, asked):
    """The id of the buckling study to take lengths from, and its Results: the one ``asked`` for,
    or the one with the lowest load factor of those with results."""
    project, ran = box.session.project, box.session.study_results
    results = {sid: found for sid, found in ran.items()
               if found is not None and found.has("buckling")}
    if asked is None:
        lowest = studylengths.lowest(results)
        if lowest is None:
            if studylengths.missing(project, ran) == studylengths.NOTHING_BUCKLES:
                raise ToolError(studylengths.NOTHING_BUCKLES)
            there = [sid for sid, study in project.studies.items()
                     if study.kind == "buckling" and ran.get(sid) is None]
            raise ToolError("No buckling study has results for the model as it is now. "
                            + (f"Run study {there[0]} first (run_studies)." if there else
                               "Add one first (add_study), with 2 or more elements in each "
                               "member, and run it (run_studies)."))
        return next((sid, found) for sid, found in results.items() if found is lowest)
    sid = int(asked)
    if sid not in project.studies:
        raise ToolError(f"Study {sid} doesn't exist.")
    if project.studies[sid].kind != "buckling":
        raise ToolError(f"Study {sid} isn't a buckling study.")
    if ran.get(sid) is None:
        raise ToolError(f"Study {sid} has no results for the model as it is now. Run it first "
                        "(run_studies).")
    if sid not in results:
        raise ToolError(studylengths.NOTHING_BUCKLES)
    return sid, results[sid]


def _take(box, args):
    box.wait()
    project = box.session.project
    axes = tuple(dict.fromkeys(args.get("axes", AXES)))
    if "members" in args:
        mids = list(dict.fromkeys(number_of(mid) for mid in args["members"]))
        for mid in mids:
            if mid not in project.members:
                raise ToolError(f"Member {mid} doesn't exist.")
    else:
        mids = design.to_look_at(project)
        if not mids:
            return {"taken": 0, "note": "No member has a buckling length to look at, so there is "
                                        "nothing to take."}
    sid, results = _buckling(box, args.get("study"))
    found = studylengths.study_lengths(project, results)
    edit = studylengths.take(found, mids, axes)
    box.edit(edit.label, edit.change)
    rows = [{"member": mid, "axis": axis,
             "length": float(units.fmt_display("length", studylengths.typed_length(length))),
             "from": found.source(mid, axis)}
            for mid in mids for axis in axes if (length := found.of(mid, axis)) is not None]
    listed = page(rows, 0, len(rows))
    return {"taken": len({row["member"] for row in rows}), "study": sid,
            "unit": units.unit("length"), "lengths": listed, "more": len(rows) - len(listed),
            "note": edit.message}


def tools(box):
    factor = {"type": "number"}
    return [
        Tool("set_design_code",
             "Choose the design code that the steel members are checked to: en-1993 (EN "
             "1993-1-1:2005), aisc-lrfd or aisc-asd (AISC 360-22), or none. EN 1993-1-1 leaves "
             "open its partial factors, gamma_m0, gamma_m1 and gamma_m2 (1.00, 1.00 and 1.25 "
             "recommended), and how lateral-torsional buckling (lateral) and compression with "
             "bending (interaction) are worked out: a National Annex may say. What is left out "
             "stays as it is. It is one Undo step, changes no analysis, and returns the design "
             "code with what the checks still need: strengths (a material's grade), sections "
             "they cover, buckling lengths (member_design) and combinations. check_members then "
             "checks the members, so far to EN 1993-1-1 alone: never say that they pass AISC 360.",
             obj(code={"type": "string", "enum": [NONE, *CODES]},
                 **{name: {**factor, "description": f"The partial factor γM{name[-1]}."}
                    for name in GAMMAS},
                 lateral={"type": "string", "enum": list(LATERAL),
                          "description": "general: the general case, 6.3.2.2; rolled: rolled "
                                         "sections or equivalent welded ones, 6.3.2.3."},
                 interaction={"type": "string", "enum": list(INTERACTION),
                              "description": "Annex A or Annex B of EN 1993-1-1, for 6.3.3."}),
             lambda args: _set_code(box, args), "edit"),
        Tool("take_study_lengths",
             "Type the lengths that members buckle over in a buckling study as their buckling "
             "lengths, with a k of 1. It is for members that nothing was found to hold, those "
             "check_project and member_design say to look at; every other keeps what was found. "
             "members says which, by default all of those; axes which axes, by default both; study "
             "which study, by default the one with the lowest load factor that has results. The "
             "study needs 2 or more elements in each member. It is one Undo step and returns each "
             "length with what it is from. Tell the user which lengths came from the study.",
             obj(members={"type": "array", "items": {"type": ["integer", "string"]},
                          "minItems": 1, "maxItems": 5000},
                 axes={"type": "array", "items": {"type": "string", "enum": list(AXES)},
                       "minItems": 1, "maxItems": 2},
                 study={"type": "integer", "minimum": 1}),
             lambda args: _take(box, args), "edit"),
    ]

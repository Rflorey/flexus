"""The tool that checks the members to the design code.

A Toolbox works the checks out through one callable, ``check() -> Checked``, those of the
session's project as it is then: by default here, in this thread (flexus.app.checks.check). A
window can give its own, which goes through its job queue.
"""

from __future__ import annotations

from .. import checks, checktext
from ..design import STATUS_TEXT
from .common import LIMIT, Tool, ToolError, number_of, obj, page, size

__all__ = ["tools"]

#: How many of the columns of checktext.table a row has here: all but the ratio of each check,
#: which come with the numbers of one member.
SHOWN = 9
#: The room that a page of rows leaves in a result besides what else is in it, and the most
#: members a result names that weren't checked for the same reason.
SPARE, NAMED = 500, 100


def _checked(box):
    """The Checked of the project as it is, and the project."""
    found = checks.kept(box.session.project)
    if found is None:
        box.wait()
        found = box.check()
    return found, box.session.project


def _key(checked, asked):
    """The key of the check that ``asked``, its name or its key, is for."""
    for check in checked.checks:
        if asked.strip().casefold() in (check.key, check.name.casefold()):
            return check.key
    raise ToolError(f"There is no check {asked!r}. The checks are: "
                    f"{'; '.join(check.name for check in checked.checks)}.")


def _not_checked(checked):
    """Why some members weren't checked, the first of them, and how many there are."""
    found = {}
    for mid, why in checked.left_out.items():
        found.setdefault(why, []).append(mid)
    return [{"why": STATUS_TEXT[why], "count": len(mids), "members": mids[:NAMED]}
            for why, mids in found.items()]


def _rounded(value):
    return float(f"{value:.4g}") if isinstance(value, float) else value


def _check_members(box, args):
    if "check" in args and "member" not in args:
        raise ToolError("Give the member whose numbers behind that check to return.")
    checked, project = _checked(box)
    if "member" in args:
        mid = number_of(args["member"])
        key = _key(checked, args["check"]) if "check" in args else None
        return {"member": mid, "calculation": checktext.calculation(checked, project, mid, key)}
    offset, limit = int(args.get("offset", 0)), int(args.get("limit", 20))
    table = checktext.table(checked, project)
    rows = {row[0]: [_rounded(value) for value in row[:SHOWN]] for row in table.rows}
    worst = checked.worst()
    result = {} if offset else {"summary": checktext.summary(checked, project),
                                "not_checked": _not_checked(checked)}
    result.update(checked=len(worst), failing=len(checked.failing),
                  headings=table.columns[:SHOWN], offset=offset)
    taken = page([rows[mid] for mid in worst], offset, limit, LIMIT - size(result) - SPARE)
    result["rows"] = taken
    if offset + len(taken) < len(worst):
        result["next_offset"] = offset + len(taken)
    return result


def tools(box):
    return [
        Tool("check_members",
             "Check the steel members to the project's design code (set_design_code), EN 1993-1-1 "
             "or AISC 360-22, in every combination for strength. A member's utilisation is how "
             "much is asked of it, as a part of what it carries: up to 1 it passes. It returns a "
             "summary with notes, which members weren't checked and why, how many were and how "
             "many fail, and a row to each of those checked, the highest utilisation first (20 "
             "rows unless limit says otherwise): the check that governs, its clause of the code, "
             "the combination and how far along the member. With member it returns every check of "
             "that one, and the numbers and formulas behind the one that governs, or behind "
             "check, given by its name. It changes nothing. Always tell the user which weren't "
             "checked and why, what the notes say, and that a qualified engineer has to look at "
             "the results.",
             obj(member={"type": ["integer", "string"]}, check={"type": "string"},
                 offset={"type": "integer", "minimum": 0},
                 limit={"type": "integer", "minimum": 1, "maximum": 500}),
             lambda args: _check_members(box, args), "read"),
    ]

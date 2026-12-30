"""The steps the panel lists for Claude's tool calls, and Undo of one."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["Step", "add_step", "mentions", "undo", "undo_state"]

_MENTION = re.compile(r"(?<![A-Za-z0-9])([NB])([1-9][0-9]*)(?![A-Za-z0-9])")
#: An edit's label in the past tense, by its first word.
_PAST = {"Add": "Added", "Change": "Changed", "Clear": "Cleared", "Delete": "Deleted",
         "Import": "Imported", "Remove": "Removed", "Rename": "Renamed", "Set": "Set",
         "Split": "Split", "Move": "Moved", "Merge": "Merged", "Renumber": "Renumbered",
         "Take": "Took"}
_LOOKS = frozenset({"describe_project", "describe_table", "list_rows", "check_project",
                    "get_results", "check_members"})
_FILES = frozenset({"list_folder", "read_file"})


@dataclass
class Step:
    """One line of the steps box. ``kind`` is "read", "look", "edit", "run", "file" or
    "refused"; ``text`` what it says, ``detail`` what stands at its right. An edit that can be
    undone keeps the session's revision ``before`` and ``after`` it."""

    kind: str
    text: str
    detail: str = ""
    before: int | None = None
    after: int | None = None
    undone: bool = False
    files: list = field(default_factory=list)


def mentions(text):
    """Where ``text`` names a node or member, as [(start, end, "node" or "member", number)],
    for links."""
    return [(m.start(), m.end(), "node" if m[1] == "N" else "member", int(m[2]))
            for m in _MENTION.finditer(text)]


def _first_sentence(text):
    text = " ".join(str(text).split())
    end = re.search(r"[.!?](?=\s|$)", text)
    return text[:end.end()] if end else text


def _listed(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _count(value):
    """How many keys a result's list gives: a list, or ranges with a count."""
    return value["count"] if isinstance(value, dict) else len(value)


def _counted(n, one):
    return f"1 {one}" if n == 1 else f"{n} {one}s"


def _past(label):
    label = label.split(": ", 1)[-1] if label.startswith("Claude: ") else label
    label = label[:1].upper() + label[1:]
    first, _, rest = label.partition(" ")
    return f"{_PAST.get(first, first)} {rest}".strip()


def _edit_text(name, result, labels):
    added = result.get("added")
    if name in ("generate_structure", "import_dxf") and isinstance(added, dict):
        parts = [_counted(_count(added[key]), key[:-1]) for key in ("nodes", "members")
                 if added.get(key) and _count(added[key])]
        if parts:
            return "Added " + " and ".join(parts)
    if name == "generate_combinations":
        return f"Generated {_counted(result['count'], 'combination')}"
    return ", ".join(_past(label) for label in labels)


def _file_text(name, result):
    if name == "new_project":
        return "Started a new project"
    if name == "open_project":
        return f"Opened {Path(result.get('file') or result.get('name', '')).name}"
    if name == "save_project":
        return f"Saved the project as {Path(result['saved']).name}"
    return f"Exported results to {Path(result['exported']).name}"


def add_step(steps, name, arguments, result, *, kind, before=None, after=None, labels=(),
             allowed=False):
    """Add to ``steps``, a list of Step, what the call ``name`` did: ``kind`` is the tool's,
    ``before`` and ``after`` the session's revisions around it, ``labels`` those of the edits
    it made, ``allowed`` whether the user was asked and said yes. Consecutive reads of files,
    or looks at the project, become one step. A call that changed nothing may add none."""
    if "error" in result:
        steps.append(Step("refused", _first_sentence(result["error"])))
        return
    if name == "run_studies":
        _run_step(steps, result, allowed)
        return
    if name == "check_members" and "summary" in result:
        failing, checked = result["failing"], result["checked"]
        steps.append(Step("run", "Checked the members", detail=(
            f"{failing} of {checked} fail" if failing else f"{checked} pass")))
        return
    looked = (name in _LOOKS
              or (name in ("delete_rows", "generate_combinations") and result.get("dry_run"))
              or (name in ("import_tables", "import_dxf") and not result.get("applied")))
    if name in _FILES or looked:
        _read_step(steps, name, arguments)
        return
    if kind == "file":
        steps.append(Step("file", _file_text(name, result)))
        return
    if before == after or not labels:  # nothing changed
        return
    if name in ("undo", "redo"):
        word = "Undid" if name == "undo" else "Redid"
        steps.append(Step("edit", f"{word} {_counted(result.get('steps', 1), 'change')}"))
        return
    text = _edit_text(name, result, labels)
    if name == "add_study" and arguments.get("name"):
        text = f"Added study {arguments['name']}"
    steps.append(Step("edit", text, before=before, after=after))


def _read_step(steps, name, arguments):
    kind = "read" if name in _FILES else "look"
    if not (steps and steps[-1].kind == kind):
        steps.append(Step(kind, "Read files" if kind == "read" else "Looked at the project"))
    step = steps[-1]
    if name == "read_file":
        file = Path(str(arguments.get("path", ""))).name
        if file and file not in step.files:
            step.files.append(file)
        if len(step.files) <= 3:
            step.text = f"Read {_listed(step.files)}" if step.files else "Read files"
        else:
            step.text = f"Read {len(step.files)} files"


def _run_step(steps, result, allowed):
    studies = result.get("studies", [])
    if not studies:
        return
    failed = [s for s in studies if s["state"] in ("Didn't run", "Failed", "Not run", "Skipped")]
    done = [s for s in studies if s not in failed]
    if done:
        seconds = sum(s["seconds"] or 0 for s in done)
        took = f"{seconds:.1f} s"
        what = (_listed([s["name"] for s in done]) if len(done) <= 2
                else f"{len(done)} studies")
        steps.append(Step("run", f"Ran {what}",
                          detail=f"you allowed · {took}" if allowed else took))
    for study in failed:
        note = _first_sentence(study.get("note", ""))
        steps.append(Step("refused", f"Couldn't run {study['name']}." + (f" {note}" if note
                                                                       else "")))


def _applied(step, session):
    """Whether the edit of ``step`` is in the project: its state after it is the one now, or
    in the history."""
    return session.revision == step.after or session.steps_back_to(step.after) is not None


def undo_state(step, session):
    """"undo" if the step can be undone, "undone" if it has been, else ""."""
    if step.before is None or step.after is None:
        return ""
    if _applied(step, session) and session.steps_back_to(step.before) is not None:
        return "undo"
    if step.undone or session.can_redo_to(step.after):
        return "undone"
    return ""


def undo(step, session, undo_steps=None):
    """Take the project back to before ``step``, undoing it and every change after it, one
    Undo step each. ``undo_steps(n)``, if given, undoes in the session's place, and may
    refuse, returning False. Returns whether it did."""
    if undo_state(step, session) != "undo":
        return False
    steps = session.steps_back_to(step.before)
    if undo_steps is None:
        session.undo(steps)
    elif not undo_steps(steps):
        return False
    step.undone = True
    return True

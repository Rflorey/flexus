"""Running a task with Claude: the Assistant's own engine, with no window, on a new project,
every tool call answered here.

Only the user runs this, with their own sign-in (flexus evals run): it costs money. Claude's
messages are kept in memory, for a task that asks a question and to print, and are never
written. The session is deleted from Anthropic when the task ends, whatever happened.
"""

from __future__ import annotations

import logging
import queue
import time
from dataclasses import dataclass
from pathlib import Path

from .. import templates
from ..agent import Toolbox
from ..assistant import conversation as talk
from ..assistant.account import Account, available
from ..assistant.errors import AssistantError
from ..assistant.provision import Provisioner
from ..session import ProjectSession
from . import recording
from .checks import Grade, grade
from .tasks import ANSWER

__all__ = ["AGENT_NAME", "DELETE_HINT", "FATAL", "NUDGE", "Run", "default_account",
           "provisioner", "run_task"]

LOG = logging.getLogger("flexus.evals")

#: What the Console calls the evals' agent and environment, apart from the Assistant's.
AGENT_NAME = "Flexus checks"
#: Sent once if a turn ends with no current results of the kind the task asks for.
NUDGE = ("There's no one here to answer questions. Make sensible choices, finish the task and "
         "run the analysis.")
#: The kinds of failure that no other task would get past.
FATAL = frozenset({"signed_out", "no_credit", "bad_key", "not_allowed", "no_extra"})
DELETE_HINT = ("Delete it in the Console: at console.anthropic.com, open Managed Agents' "
               f"sessions and delete the session of the agent \"{AGENT_NAME}\".")
NO_ASSISTANT = "flexus evals run needs the assistant extra: uv sync --extra gui"
_NOT_HEARD = "Flexus didn't hear whether the conversation was deleted."
_TOOL_FAILED = {"error": "Flexus failed running this tool."}


@dataclass
class Run:
    """A task run with Claude. ``failure`` is None, or (kind, sentence); ``delete_error`` ""
    or why the conversation may still be at Anthropic; ``replies`` Claude's messages."""

    task: object
    grade: Grade
    recording: dict
    replies: list
    cost_cents: int
    seconds: float
    nudged: bool
    budget: bool
    timed_out: bool
    failure: tuple | None
    delete_error: str

    @property
    def calls(self):
        return len(self.recording["calls"])


def default_account(settings):
    """The account as the Assistant finds it."""
    if not available():
        raise AssistantError("no_extra", NO_ASSISTANT)
    return Account(settings)


def provisioner(settings):
    return Provisioner(settings, AGENT_NAME)


def run_task(task, *, account, settings, provisioner, model, budget_cents, minutes, folder,
             on_progress=None, backoff=talk.BACKOFF, delete_seconds=60):
    """Run ``task`` in ``folder``, where its files are written, and grade what it leaves.
    ``on_progress(kind, text)`` hears of each tool call ("call", the tool's name) and each
    message of Claude's ("reply", its text). Returns the Run."""
    progress = on_progress or (lambda kind, text: None)
    folder = Path(folder).absolute()
    folder.mkdir(parents=True, exist_ok=True)
    if task.files is not None:
        task.files(folder)
    session = ProjectSession(templates.blank())
    box = Toolbox(session, workdir=folder)
    events = queue.Queue()
    conversation = talk.Conversation(account, settings, provisioner, model=model,
                                     tools=box.tools, on_event=events.put,
                                     budget_cents=budget_cents, backoff=backoff)
    calls, replies = [], {}
    state = {"cost": 0, "nudged": False, "budget": False, "timed_out": False, "failure": None,
             "delete_error": ""}
    began = time.monotonic()
    try:
        conversation.send(task.message(folder))
        _talk(task, box, conversation, events, folder, calls, replies, state,
              began + 60 * minutes, progress)
        seconds = time.monotonic() - began
        texts = list(replies.values())
        found = grade(task, session, replies=texts, folder=folder)
    finally:
        state["delete_error"] = _delete(conversation, events, delete_seconds)
    answer = next((c.value for c in found.checks if c.name == ANSWER), None)
    made = recording.make(
        task, model=model, source="live", calls=calls, grade_=found, answer=answer,
        cost_cents=state["cost"], seconds=seconds, nudged=state["nudged"],
        budget=state["budget"], timed_out=state["timed_out"])
    return Run(task, found, made, texts, state["cost"], seconds, state["nudged"],
               state["budget"], state["timed_out"], state["failure"], state["delete_error"])


def _talk(task, box, conversation, events, folder, calls, replies, state, deadline, progress):
    """Answer Claude until its turn is over, or something ends it."""
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            state["timed_out"] = True
            conversation.stop()
            return
        try:
            event = events.get(timeout=min(left, 0.5))
        except queue.Empty:
            continue
        if isinstance(event, talk.ToolCall):
            if conversation.waiting(event.call_id):
                progress("call", event.name)
                conversation.answer(event.call_id, _call(box, folder, event, calls))
        elif isinstance(event, talk.Text):
            if event.done and event.text:
                replies[event.id] = event.text
                progress("reply", event.text)
        elif isinstance(event, talk.Cost):
            state["cost"] = event.spent
        elif isinstance(event, talk.BudgetReached):
            state["cost"], state["budget"] = event.spent, True
            return
        elif isinstance(event, talk.Failed):
            state["failure"] = (event.kind, event.sentence)
            return
        elif isinstance(event, talk.Ended):
            return
        elif isinstance(event, talk.Idle):
            if state["nudged"] or not task.study or _current(box.session, task.study):
                return
            state["nudged"] = True
            conversation.send(NUDGE)


def _call(box, folder, event, calls):
    try:
        result, outside = recording.call_tool(box, folder, event.name, event.arguments)
    except Exception as exc:  # a bug in a tool: say so, and go on
        LOG.warning("Evals: a tool failed (%s)", type(exc).__name__)
        result, outside = dict(_TOOL_FAILED), False
    calls.append(recording.entry(event.name, event.arguments, result, folder, outside))
    return result


def _current(session, kind):
    return any(session.results_of(sid) is not None
               for sid, study in session.project.studies.items() if study.kind == kind)


def _delete(conversation, events, seconds):
    """Delete the conversation from Anthropic and let it go. Returns "" or why not."""
    try:
        conversation.delete()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                event = events.get(timeout=max(0.01, min(0.5, end - time.monotonic())))
            except queue.Empty:
                continue
            if isinstance(event, talk.Deleted):
                return event.error
        return _NOT_HEARD
    finally:
        conversation.close()
        conversation.join()

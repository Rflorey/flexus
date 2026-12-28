"""The conversation as the Assistant panel shows it: its items, what Claude is doing, its
cost, and what the user can do. It asks before a tool runs when the settings say so, has the
owner run it, lists the step, and sends Claude the result.

Everything here runs on one thread, the owner's (the window's): ``post`` brings the
conversation's events there. A window shows ``items`` and ``state`` again each time
``on_change`` is called.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from . import asking, conversation, steps
from .account import NOT_CONNECTED
from .provision import Provisioner
from .settings import model_name

__all__ = ["Assistant", "BudgetCard", "Card", "Claude", "Notice", "StepList", "ToolOutcome",
           "You", "money"]

#: The states: "idle" (the composer sends), "working" (it stops), "asking" (the user answers a
#: card), "budget" (at the budget: raise it or end here) and "ended" (start a new one).
STATES = ("idle", "working", "asking", "budget", "ended")


def money(cents):
    return f"${cents // 100}.{cents % 100:02d}"


@dataclass
class You:
    """The user's message: its text, and the attached paths and their names."""

    text: str
    paths: list = field(default_factory=list)

    @property
    def files(self):
        return [Path(path).name or path for path in self.paths]


@dataclass
class Claude:
    """A message of Claude's, ``done`` once all of it has come."""

    id: str
    text: str
    done: bool = False


@dataclass
class StepList:
    """A box of steps (steps.Step)."""

    steps: list = field(default_factory=list)


@dataclass
class Card:
    """An approval card: asking.Question, about the call ``call``."""

    call: conversation.ToolCall
    question: asking.Question


@dataclass
class BudgetCard:
    """"This conversation reached its budget": raise it to ``raise_to`` or end here."""

    spent: int
    cap: int

    @property
    def raise_to(self):
        return 2 * self.cap if 2 * self.cap > self.spent else self.spent + self.cap


@dataclass
class Notice:
    """A muted line: something went wrong, and what to do."""

    text: str
    kind: str = ""


@dataclass(frozen=True)
class ToolOutcome:
    """What running a tool gave: Toolbox.call's ``result``, the session's revision ``before``
    and ``after``, and the ``labels`` of the edits it made."""

    result: dict
    before: int
    after: int
    labels: tuple = ()


class Assistant:
    """``account`` (account.Account) and ``settings`` are the user's; ``session`` the project's
    ProjectSession; ``tools`` the flexus.app.agent.Tool list Claude is given.

    ``run_tool(name, arguments, done)`` runs a tool on the owner's thread, now or later, and
    calls ``done(ToolOutcome)`` there; ``cancel_tools()`` drops those not started.
    ``post(function)`` calls it on the owner's thread, and may be called from any.
    ``undo_steps(n)``, if given, undoes the session's last n edits for a step's Undo, or
    returns False if the owner won't now.
    ``conversations(**kwargs)`` makes a conversation.Conversation, as the tests replace."""

    def __init__(self, account, settings, session, *, tools, run_tool, cancel_tools=None,
                 post=None, on_change=None, on_stream=None, provisioner=None,
                 conversations=None, undo_steps=None):
        self.account, self.settings, self.session = account, settings, session
        self.tools = list(tools)
        self.run_tool = run_tool
        self.cancel_tools = cancel_tools or (lambda: None)
        self.undo_steps = undo_steps
        self.post = post or (lambda function: function())
        self.on_change = on_change or (lambda: None)
        #: Told instead of on_change when a message of Claude's only grew.
        self.on_stream = on_stream or self.on_change
        self.provisioner = provisioner or Provisioner(settings)
        self._conversations = conversations or conversation.Conversation
        self._reset()

    def _reset(self):
        self.conversation = None
        self.items = []
        self.state, self.status = "idle", ""
        self.spent, self.cap = 0, self.settings.budget_cents
        self._calls = deque()  # those waiting their turn
        self._current = None  # the call being asked about or run

    def _changed(self):
        self.on_change()

    # ---- what the panel shows ----------------------------------------------------------------
    @property
    def model(self):
        return self.conversation.model if self.conversation else self.settings.model

    @property
    def model_name(self):
        return model_name(self.model)

    @property
    def cost_text(self):
        """"$0.42 of $2.00"."""
        return f"{money(self.spent)} of {money(self.cap)}"

    @property
    def over_budget(self):
        return self.state == "budget"

    @property
    def can_send(self):
        return self.state == "idle"

    def undo_state(self, step):
        return steps.undo_state(step, self.session)

    def undo(self, step):
        """Undo the step and every change after it. The session's event tells the window."""
        done = steps.undo(step, self.session, self.undo_steps)
        self._changed()
        return done

    # ---- what the user does --------------------------------------------------------------------
    def send(self, text, paths=()):
        """Send a message, with the attached files and folders' paths. Returns whether it
        went: not while Claude works or asks, nor when not signed in (a Notice says so)."""
        paths = [str(path) for path in paths]
        if not self.can_send or not (text.strip() or paths):
            return False
        if self.account.credential() is None:
            self.items.append(Notice(NOT_CONNECTED, "signed_out"))
            self._changed()
            return False
        if self.conversation is None:
            self.cap = self.settings.budget_cents
            box = []

            def on_event(event):
                self.post(lambda: self.handle(event, box[0]))

            box.append(self._conversations(
                account=self.account, settings=self.settings, provisioner=self.provisioner,
                model=self.settings.model, tools=self.tools, on_event=on_event,
                budget_cents=self.cap))
            self.conversation = box[0]
        self.items.append(You(text.strip(), paths))
        self.state = "working"
        self.conversation.send(text, paths)
        self._changed()
        return True

    def stop(self):
        """Stop Claude. A tool already running finishes; its step is listed."""
        if self.conversation is None or self.state not in ("working", "asking"):
            return
        self._drop_calls()
        self.conversation.stop()
        self.state = "idle"
        self._changed()

    def allow(self):
        """The card's yes button."""
        card = self._take_card()
        if card is None:
            return
        self.state = "working"
        self._changed()
        self._run(card.call, allowed=True)

    def deny(self):
        """"Don't allow"."""
        card = self._take_card()
        if card is None:
            return
        self.state = "working"
        self._step(card.call, asking.NOT_ALLOWED)
        self.conversation.answer(card.call.call_id, asking.NOT_ALLOWED)
        self._current = None
        self._changed()
        self._next()

    def raise_budget(self):
        if self.state != "budget":
            return
        self._remove(BudgetCard)
        self.state = "working"
        self.conversation.raise_budget()
        self._changed()

    def end_here(self):
        if self.state != "budget":
            return
        self._remove(BudgetCard)
        self._drop_calls()
        self.conversation.end()
        self.state = "ended"
        self._changed()

    def new_conversation(self):
        """Start afresh. The old conversation stays with Anthropic until deleted."""
        self.close()
        self._reset()
        self._changed()

    def delete(self):
        """Delete this conversation from Anthropic (ask the user first), then start afresh."""
        if self.conversation is None:
            self.new_conversation()
            return
        self.stop()
        self.conversation.delete()

    def close(self):
        """Let the conversation go: the window is closing, or another starts."""
        if self.conversation is not None:
            if self.state in ("working", "asking"):
                self.stop()
            self.conversation.close()

    # ---- the events ----------------------------------------------------------------------------
    def handle(self, event, source):
        """An event of the conversation ``source``; one of an earlier conversation is left."""
        if source is not self.conversation:
            return
        if isinstance(event, conversation.Text):
            if self._text(event) and not event.done:
                self.on_stream()
                return
        elif isinstance(event, conversation.ToolCall):
            if not self.conversation.waiting(event.call_id):
                return  # stopped, or closed
            if self.state != "asking":
                self.state = "working"
            self._calls.append(event)
            self._next()
        elif isinstance(event, conversation.Working):
            if self.state == "idle":  # after a stop, the next message's turn
                self.state = "working"
        elif isinstance(event, conversation.CallEnded):
            self._ended_call(event.call_id)
        elif isinstance(event, conversation.Idle):
            if self.state not in ("ended", "budget"):
                self._drop_calls()
                self.state = "idle"
        elif isinstance(event, conversation.BudgetReached):
            self.spent, self.cap = event.spent, event.cap
            self._remove(BudgetCard)
            self.items.append(BudgetCard(event.spent, event.cap))
            self.state = "budget"
        elif isinstance(event, conversation.Cost):
            self.spent, self.cap = event.spent, event.cap
        elif isinstance(event, conversation.Failed):
            self.items.append(Notice(event.sentence, event.kind))
        elif isinstance(event, conversation.Status):
            self.status = event.text
        elif isinstance(event, conversation.Ended):
            self._drop_calls()
            self.state = "ended"
        elif isinstance(event, conversation.Deleted):
            if event.error:
                self.items.append(Notice(event.error))
            else:
                self._reset()
        self._changed()

    def _text(self, event):
        for item in reversed(self.items):
            if isinstance(item, Claude) and item.id == event.id:
                item.text, item.done = event.text, event.done
                return True
        if event.text:
            self.items.append(Claude(event.id, event.text, event.done))
        return False

    # ---- the calls -----------------------------------------------------------------------------
    def _next(self):
        while self._current is None and self._calls:
            call = self._calls.popleft()
            if not self.conversation.waiting(call.call_id):
                continue
            question = asking.question(
                call.name, call.arguments, session=self.session, tools=self.tools,
                ask_run=self.settings.ask_run, ask_delete=self.settings.ask_delete)
            if question is not None:
                self._current = call
                self.items.append(Card(call, question))
                self.state = "asking"
                self._changed()
                return
            self._run(call)

    def _run(self, call, allowed=False):
        self._current = call
        source = self.conversation

        def done(outcome):
            if source is not self.conversation:
                return
            self._step(call, outcome.result, outcome, allowed)
            source.answer(call.call_id, outcome.result)
            if self._current is call:
                self._current = None
                self._next()
            self._changed()

        self.run_tool(call.name, call.arguments, done)

    def _step(self, call, result, outcome=None, allowed=False):
        kind = next((tool.kind for tool in self.tools if tool.name == call.name), "read")
        box = self.items[-1] if self.items and isinstance(self.items[-1], StepList) else None
        new = box is None
        box = StepList() if new else box
        steps.add_step(box.steps, call.name, call.arguments, result, kind=kind,
                       before=None if outcome is None else outcome.before,
                       after=None if outcome is None else outcome.after,
                       labels=() if outcome is None else outcome.labels, allowed=allowed)
        if new and box.steps:
            self.items.append(box)

    def _take_card(self):
        for item in self.items:
            if isinstance(item, Card):
                self.items.remove(item)
                return item
        return None

    def _remove(self, kind):
        self.items = [item for item in self.items if not isinstance(item, kind)]

    def _drop_calls(self):
        self._calls.clear()
        self._current = None
        self._remove(Card)
        self.cancel_tools()

    def _ended_call(self, call_id):
        """The server closed a call that was waiting."""
        if self.state == "asking" and self._current is not None \
                and self._current.call_id == call_id:
            self._remove(Card)
            self._current = None
            self.state = "working"
            self._next()

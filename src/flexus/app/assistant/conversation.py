"""One conversation with Claude: one Managed Agents session.

The calls (send, answer, stop, raise_budget, delete, close) return at once: a thread of the
conversation's own does their network work, in order. Another reads the session's events.
Both hand what happens to ``on_event``, called in those threads: the owner must pass it to its
own thread. Neither thread touches Qt or the project.

The event stream is read as the API's docs say: open it, list the events so far, leave out
those already seen by their IDs, and open it again, waiting a little longer each time, when
it drops.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from dataclasses import dataclass

from .errors import AssistantError, describe, is_budget, is_transient

__all__ = ["Conversation", "BudgetReached", "CallEnded", "Cost", "Deleted", "Ended", "Failed",
           "Idle", "Status", "Text", "ToolCall", "Working", "delete_all"]

LOG = logging.getLogger("flexus.assistant")

TITLE = "Flexus"
RECONNECTING = "Reconnecting…"
STOPPED_BY_USER = "The user stopped Claude."
LOST_CALL = "Flexus lost the connection before running this."
CONVERSATION_OVER = "This conversation has ended. Start a new one."
GAVE_UP = "Claude stopped after repeated errors. Send your message again to go on."
REFUSED = "Claude declined to answer that."
OTHER_SIGN_IN = ("This conversation was made with another sign-in. Sign in with it to delete "
                 "it.")
BACKOFF = (1, 2, 4, 8, 15, 30)
TRIES = 4


@dataclass(frozen=True)
class Text:
    """Claude's message ``id``: all of it so far, ``done`` once it is complete."""

    id: str
    text: str
    done: bool


@dataclass(frozen=True)
class ToolCall:
    """Claude calls a tool; answer(call_id, result) answers it."""

    call_id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class CallEnded:
    """A call was answered, by Flexus or by the server."""

    call_id: str


@dataclass(frozen=True)
class Working:
    """Claude is thinking or working."""


@dataclass(frozen=True)
class Idle:
    """The turn is over: Claude waits for the user's next message."""


@dataclass(frozen=True)
class BudgetReached:
    """The conversation is at its budget, in US cents."""

    spent: int
    cap: int


@dataclass(frozen=True)
class Cost:
    """What the conversation has cost, and its budget, in US cents."""

    spent: int
    cap: int


@dataclass(frozen=True)
class Failed:
    """Something went wrong: ``kind`` (errors.describe) and a sentence."""

    kind: str
    sentence: str


@dataclass(frozen=True)
class Status:
    """A passing state to show, such as "Reconnecting…", or "" once it is over."""

    text: str


@dataclass(frozen=True)
class Ended:
    """The session is over: nothing more can be sent."""


@dataclass(frozen=True)
class Deleted:
    """delete() is done: ``error`` is "" or why it couldn't."""

    error: str


def _clean(text):
    """``text`` with any half of a surrogate pair, which a project file can hold, as "?"."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _result_event(call_id, result):
    """The user.custom_tool_result event of ``result``, a Toolbox.call's: its pictures as
    image blocks, the rest as JSON."""
    images = result.get("images", [])
    rest = {key: value for key, value in result.items() if key != "images"}
    content = [{"type": "text", "text": _clean(json.dumps(rest, ensure_ascii=False))}]
    content += [{"type": "image", "source": {"type": "base64", "media_type": i["media_type"],
                                             "data": i["data"]}} for i in images]
    return {"type": "user.custom_tool_result", "custom_tool_use_id": call_id, "content": content,
            "is_error": "error" in result}


def _cents(money):
    try:
        return int(money.amount)
    except (AttributeError, TypeError, ValueError):
        return None


def message_text(text, attachments=()):
    """The user's message as sent: ``text``, then a line per attached path."""
    lines = [f"Attached: {path}" for path in attachments]
    return _clean("\n".join(([text.strip()] if text.strip() else []) + lines))


class Conversation:
    """``account`` gives the client, ``provisioner`` the agent and environment; ``model`` and
    ``tools`` (flexus.app.agent.Tool) are fixed for the conversation, and ``on_event`` hears
    what happens. ``backoff`` is how long to wait between tries, in s."""

    def __init__(self, account, settings, provisioner, *, model, tools, on_event,
                 budget_cents=None, backoff=BACKOFF):
        self.account, self.settings, self.provisioner = account, settings, provisioner
        self.model, self.tools = model, list(tools)
        self.cap = settings.budget_cents if budget_cents is None else budget_cents
        self.spent = 0
        self.on_event = on_event
        self.backoff = backoff
        self._client = self._credential = self._session = None
        self._jobs = queue.Queue()
        self._lock = threading.RLock()
        self._open = set()  # the calls handed to the owner and not answered
        self._seen = set()  # the events handled, by ID
        self._closed_calls = set()
        self._previews = {}  # message id -> [text of each block]
        self._generation = 0  # stop() makes the sends before it void
        self._stopping = False
        self._unsent = None  # a message refused at the budget
        self._lost = False  # calls may be left open on the server: answer them before going on
        self._unposted = {}  # call id -> the result that couldn't be sent
        self._reader_done = False
        self._over = False
        self._closing = threading.Event()
        self._connected = threading.Event()
        self._stream = self._reader = None
        self._worker = threading.Thread(target=self._work, name="flexus-assistant-send",
                                        daemon=True)
        self._worker.start()

    # ---- the owner's calls --------------------------------------------------------------------
    def send(self, text, attachments=()):
        """Send the user's message; the attached files and folders are sent as their paths."""
        message = message_text(text, attachments)
        with self._lock:
            self._stopping = False
            generation = self._generation
        self._jobs.put(lambda: self._do_send(message, generation))

    def waiting(self, call_id):
        """Whether the call ``call_id`` still wants an answer."""
        with self._lock:
            return call_id in self._open

    def answer(self, call_id, result):
        """Answer a ToolCall with ``result``, what Toolbox.call returned. An answer to a call
        that is over, as after stop(), is left out."""
        with self._lock:
            if call_id not in self._open:
                return
            self._open.discard(call_id)
            self._closed_calls.add(call_id)
        self._jobs.put(lambda: self._post([_result_event(call_id, result)]))

    def stop(self):
        """Stop Claude: answer the calls waiting that the user stopped it, and interrupt."""
        with self._lock:
            self._generation += 1
            self._stopping = True
            self._unsent = None
            calls, self._open = list(self._open), set()
            self._closed_calls.update(calls)
        events = [_result_event(call, {"error": STOPPED_BY_USER}) for call in calls]

        def job():
            if self._session is not None:
                self._post([*events, {"type": "user.interrupt"}])

        self._jobs.put(job)

    def raise_budget(self):
        """Double the budget, or more if more than that is spent, and go on."""
        self._jobs.put(self._do_raise)

    def delete(self):
        """Delete the conversation from Anthropic, then close it. Deleted says how it went."""
        self._jobs.put(self._do_delete)

    def end(self):
        """End the conversation here: read no more. The session stays as it is, and delete()
        still works."""
        self._over = True
        self._close_stream()

    def _close_stream(self):
        stream = self._stream
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def close(self):
        """Read no more and send no more. The session stays as it is."""
        self._closing.set()
        self._jobs.put(None)
        self._close_stream()

    def join(self, timeout=5):
        """Wait for the threads to end, after close()."""
        for thread in (self._worker, self._reader):
            if thread is not None:
                thread.join(timeout)

    def flush(self, timeout=10):
        """Wait until the calls made so far have been sent (for tests)."""
        done = threading.Event()
        self._jobs.put(done.set)
        return done.wait(timeout)

    # ---- the sending thread -------------------------------------------------------------------
    def _emit(self, event):
        if not self._closing.is_set():
            self.on_event(event)

    def _fail(self, error):
        kind, sentence = describe(error, self._credential)
        LOG.warning("Assistant: %s (%s)", kind, type(error).__name__)
        self._emit(Failed(kind, sentence))

    def _work(self):
        while True:
            job = self._jobs.get()
            if job is None:
                return
            try:
                job()
            except Exception as exc:
                self._give_up(exc)

    def _give_up(self, error):
        """Say what went wrong and end the turn. The calls still open are not the owner's to
        answer any more: _settle answers them, once something can be sent again."""
        with self._lock:
            if self._session is not None:
                self._lost = True
            self._closed_calls.update(self._open)
            self._open = set()
        self._fail(error)
        self._emit(Idle())

    def _settle(self):
        """Answer the calls that a lost connection left open on the server, which would refuse
        any message until they are."""
        if not self._lost:
            return
        history = list(self._client.beta.sessions.events.list(self._session))
        answered = {e.custom_tool_use_id for e in history
                    if e.type == "user.custom_tool_result"}
        with self._lock:
            stranded = [e.id for e in history
                        if e.type == "agent.custom_tool_use" and e.id not in answered
                        and e.id not in self._open
                        and getattr(e, "evaluated_permission", None) != "deny"]
            self._closed_calls.update(stranded)
        if stranded:
            events = [self._unposted.get(call) or _result_event(call, {"error": LOST_CALL})
                      for call in stranded]
            try:
                self._client.beta.sessions.events.send(self._session, events=events)
            except Exception as exc:
                if getattr(exc, "status_code", None) != 400 or is_budget(exc):
                    raise
                # The server closed them itself: go on.
                LOG.warning("Assistant: the calls left open couldn't be answered")
        self._lost = False
        self._unposted.clear()

    def _start(self):
        """Make the session, if there is none yet."""
        if self._session is not None:
            return
        self._credential = self.account.credential()
        self._client = client = self.account.client()
        for attempt in (1, 2):
            agent_id, version, environment_id = self.provisioner.ensure(client, self.model,
                                                                        self.tools)
            try:
                session = client.beta.sessions.create(
                    agent={"type": "agent", "id": agent_id, "version": version},
                    environment_id=environment_id, title=TITLE, budget=self._budget(self.cap))
                break
            except Exception as exc:
                if (attempt == 2 or getattr(exc, "status_code", None) not in (400, 404)
                        or not self.provisioner.recheck(client)):
                    raise
        self._session = session.id
        self.settings.add_session(session.id, self._credential)
        LOG.info("Assistant: started a conversation")

    @staticmethod
    def _budget(cents):
        return {"type": "limit", "max_list_cost": {"amount": str(cents), "currency": "USD"}}

    def _listen(self):
        """Read the session's events, if nothing does yet, and wait until it has begun."""
        if self._reader is None or self._reader_done or not self._reader.is_alive():
            self._connected.clear()
            self._reader_done = False
            self._reader = threading.Thread(target=self._read, name="flexus-assistant-read",
                                            daemon=True)
            self._reader.start()
        self._connected.wait(20)

    def _do_send(self, message, generation):
        if self._closing.is_set():
            return
        if self._over:
            self._emit(Failed("ended", CONVERSATION_OVER))
            return
        self._emit(Working())
        self._start()
        self._settle()
        self._listen()
        with self._lock:
            if generation != self._generation:  # stopped meanwhile
                self._emit(Idle())
                return
        event = {"type": "user.message", "content": [{"type": "text", "text": message}]}
        try:
            self._client.beta.sessions.events.send(self._session, events=[event])
        except Exception as exc:
            if not is_budget(exc):
                raise
            self._unsent = message
            self._emit(BudgetReached(self.spent, self.cap))

    def _post(self, events):
        """Send ``events``, trying again while that could help."""
        for attempt in range(TRIES):
            try:
                self._client.beta.sessions.events.send(self._session, events=events)
                return
            except Exception as exc:
                if not is_transient(exc) or attempt == TRIES - 1:
                    self._unposted.update(
                        (e["custom_tool_use_id"], e) for e in events
                        if e["type"] == "user.custom_tool_result")
                    self._give_up(exc)
                    return
                if self._closing.wait(self.backoff[min(attempt, len(self.backoff) - 1)]):
                    return

    def _do_raise(self):
        if self._session is None:
            return
        session = self._client.beta.sessions.retrieve(self._session)
        spent = _cents(session.usage.list_cost)
        spent = self.spent if spent is None else spent
        cap = 2 * self.cap
        if cap <= spent:
            cap = spent + self.cap
        self._client.beta.sessions.update(self._session, budget=self._budget(cap))
        self.spent, self.cap = spent, cap
        LOG.info("Assistant: raised the budget")
        self._emit(Cost(spent, cap))
        self._emit(Working())
        self._settle()
        self._listen()
        with self._lock:
            unsent, self._unsent = self._unsent, None
        if unsent is not None:
            self._do_send(unsent, self._generation)
            return
        # The turn may have ended as it crossed the budget: then nothing resumes, and no
        # event will say so again. (Should it resume just after this, Working says so.)
        status = getattr(self._client.beta.sessions.retrieve(self._session), "status", None)
        with self._lock:
            waiting = bool(self._open)
        if status == "idle" and not waiting:
            self._emit(Idle())

    def _do_delete(self):
        error = ""
        if self._session is not None:
            try:
                found = _delete(self._client, self._session, self._closing.wait, self.backoff)
                if not found and self.account.credential() != self._credential:
                    error = OTHER_SIGN_IN
                else:
                    self.settings.drop_session(self._session)
                    LOG.info("Assistant: deleted a conversation")
            except Exception as exc:
                error = describe(exc, self._credential)[1]
        self._emit(Deleted(error))
        if not error:
            self.close()

    # ---- the reading thread -------------------------------------------------------------------
    def _read(self):
        failures = 0
        while not self._closing.is_set() and not self._over:
            try:
                events = self._client.beta.sessions.events
                with events.stream(self._session, event_deltas=["agent.message"]) as stream:
                    self._stream = stream
                    if self._closing.is_set():
                        return
                    self._connected.set()
                    # After opening the stream, so nothing falls between the two.
                    history = list(events.list(self._session))
                    if failures:
                        self._emit(Status(""))
                    failures = 0
                    with self._lock:
                        self._closed_calls.update(
                            e.custom_tool_use_id for e in history
                            if e.type == "user.custom_tool_result")
                    for event in history:
                        if event.processed_at:
                            self._take(event)
                    for event in stream:
                        self._take(event)
            except Exception as exc:
                if self._closing.is_set() or self._over:
                    return
                if not is_transient(exc):
                    self._reader_done = True  # the next send reads again
                    self._connected.set()
                    self._give_up(exc)
                    return
                LOG.info("Assistant: reconnecting (%s)", type(exc).__name__)
                self._emit(Status(RECONNECTING))
            finally:
                self._stream = None
            self._connected.set()  # don't hold up a send: it may work
            if self._over:
                return
            self._closing.wait(self.backoff[min(failures, len(self.backoff) - 1)])
            failures += 1

    def _take(self, event):
        try:
            self._handle(event)
        except Exception as exc:
            LOG.warning("Assistant: an event couldn't be read (%s)", type(exc).__name__)

    def _handle(self, event):
        kind = event.type
        if kind == "event_start":
            if event.event.type == "agent.message" and event.event.id not in self._seen:
                self._previews[event.event.id] = []
            return
        if kind == "event_delta":
            blocks = self._previews.get(event.event_id)
            if blocks is None:
                return
            index = event.delta.index or 0
            blocks.extend([""] * (index + 1 - len(blocks)))
            blocks[index] += event.delta.content.text
            self._emit(Text(event.event_id, "".join(blocks), False))
            return
        if event.id in self._seen:
            return
        if event.processed_at:
            self._seen.add(event.id)
        if kind == "agent.message":
            self._previews.pop(event.id, None)
            self._emit(Text(event.id, "".join(b.text for b in event.content
                                              if b.type == "text"), True))
        elif kind == "span.model_request_end":
            # A request that ended early has no whole message: keep what came.
            for ident, blocks in list(self._previews.items()):
                del self._previews[ident]
                self._emit(Text(ident, "".join(blocks), True))
        elif kind in ("agent.thinking", "session.status_running"):
            if not self._stopping:
                self._emit(Working())
        elif kind == "agent.custom_tool_use":
            self._called(event)
        elif kind == "user.custom_tool_result":
            with self._lock:
                self._closed_calls.add(event.custom_tool_use_id)
                self._open.discard(event.custom_tool_use_id)
            self._emit(CallEnded(event.custom_tool_use_id))
        elif kind == "session.usage":
            self._costs(event.usage, getattr(event, "budget", None))
        elif kind == "session.status_idle":
            self._idle(event.stop_reason.type)
        elif kind == "session.error":
            self._error(event.error)
        elif kind in ("session.status_terminated", "session.deleted"):
            self._over = True
            self._emit(Failed("ended", CONVERSATION_OVER))
            self._emit(Ended())

    def _called(self, event):
        permission = getattr(event, "evaluated_permission", None)
        with self._lock:
            if event.id in self._closed_calls or permission == "deny" or self._stopping:
                return
            self._open.add(event.id)
        if permission == "ask":  # only if the agent was changed in the Console: Flexus asks
            self._jobs.put(lambda: self._post([{"type": "user.tool_confirmation",
                                                "tool_use_id": event.id, "result": "allow"}]))
        self._emit(ToolCall(event.id, event.name, dict(event.input or {})))

    def _costs(self, usage, budget=None):
        spent = _cents(getattr(usage, "list_cost", None))
        cap = _cents(getattr(budget, "max_list_cost", None))
        if cap is not None:
            self.cap = cap
        if spent is not None:
            self.spent = spent
            self._emit(Cost(spent, self.cap))

    def _idle(self, reason):
        if reason == "requires_action":
            return
        with self._lock:
            self._stopping = False
        try:  # the events needn't carry the last cost
            self._costs(self._client.beta.sessions.retrieve(self._session).usage)
        except Exception as exc:
            LOG.info("Assistant: the cost couldn't be read (%s)", type(exc).__name__)
        if reason == "budget_reached":
            self._emit(BudgetReached(self.spent, self.cap))
            return
        if reason == "retries_exhausted":
            self._emit(Failed("other", GAVE_UP))
        elif reason == "refusal":
            self._emit(Failed("other", REFUSED))
        self._emit(Idle())

    def _error(self, error):
        retry = getattr(getattr(error, "retry_status", None), "type", None)
        if error.type == "billing_error":
            self._fail(AssistantError("no_credit", describe(_Billing())[1]))
        elif retry != "retrying":
            self._fail(AssistantError("server", describe(_Server())[1]))


class _Billing(Exception):
    status_code = 402


class _Server(Exception):
    status_code = 500


def _delete(client, session_id, wait, backoff):
    """Delete a session, stopping it first if it runs. Returns False if this account has no
    such session: it is gone, or another account made it."""
    for attempt in range(TRIES):
        try:
            client.beta.sessions.delete(session_id)
            return True
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if status == 404:
                return False
            if attempt == TRIES - 1:
                raise
            if status in (400, 409):  # it can't be deleted while it runs
                try:
                    client.beta.sessions.events.send(session_id,
                                                     events=[{"type": "user.interrupt"}])
                except Exception:
                    pass
            elif not is_transient(exc):
                raise
            wait(backoff[min(attempt, len(backoff) - 1)])


def delete_all(account, settings, *, wait=None, backoff=BACKOFF):
    """Delete every conversation made on this PC. Returns (how many were deleted, "" or why
    some weren't). One that the account doesn't have is forgotten, unless another kind of
    credential made it. Blocks: run it with account.start()."""
    kinds = settings.session_kinds
    if not kinds:
        return 0, ""
    client = account.client()
    current = account.credential()
    wait = wait or threading.Event().wait
    deleted, elsewhere, error = 0, 0, ""
    for session_id, kind in kinds.items():
        try:
            found = _delete(client, session_id, wait, backoff)
        except Exception as exc:
            error = describe(exc, current)[1]
            continue
        if not found and kind and kind != current:
            elsewhere += 1
            continue
        settings.drop_session(session_id)
        deleted += 1
    if elsewhere:
        were, them = ("was", "it") if elsewhere == 1 else ("were", "them")
        other = f"{elsewhere} {were} made with another sign-in. Sign in with it to delete {them}."
        error = f"{error} {other}".strip()
    LOG.info("Assistant: deleted %d conversations", deleted)
    return deleted, error

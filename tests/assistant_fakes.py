"""Stand-ins for the Claude API, the credential store and ant, for the Assistant's tests. No
test calls the network, reads the user's ant profile or touches their credential store."""

import json
import queue
import threading
import time
from itertools import count
from types import SimpleNamespace as NS

KEY = "sk-ant-api03-FAKEfakeFAKEfake0123456789-_AA"


class ApiError(Exception):
    """Stands in for anthropic.APIStatusError."""

    def __init__(self, status_code, message=""):
        super().__init__(message or f"Error code: {status_code}")
        self.status_code = status_code


class FakeKeyring:
    def __init__(self, key=None):
        self.stored = {} if key is None else {("Flexus", "Anthropic API key"): key}

    def get_password(self, service, user):
        return self.stored.get((service, user))

    def set_password(self, service, user, password):
        self.stored[service, user] = password

    def delete_password(self, service, user):
        del self.stored[service, user]


class FileStore:
    """A settings store kept in a JSON file, as QSettings keeps its ini file."""

    def __init__(self, path):
        self.path = path

    def _read(self):
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def value(self, key):
        return self._read().get(key)

    def setValue(self, key, value):  # noqa: N802
        self.path.write_text(json.dumps({**self._read(), key: value}))

    def remove(self, key):
        values = self._read()
        values.pop(key, None)
        self.path.write_text(json.dumps(values))

    def sync(self):
        pass


def money(cents):
    return NS(amount=str(cents), currency="USD")


class Stream:
    def __init__(self):
        self.items = queue.Queue()

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    def __iter__(self):
        while True:
            item = self.items.get()
            if item is None:
                return
            if isinstance(item, Exception):
                raise item
            yield item

    def close(self):
        self.items.put(None)


class Server:
    """A Managed Agents API of one account, with its sessions' events. ``script(server,
    events)`` hears what is sent to a session, to answer it with emit()."""

    def __init__(self, script=None):
        self.script = script
        self.sent = []  # every event sent, in order
        self.calls = []  # (what, keyword arguments)
        self.history = []
        self.streams = []
        self.cost = 0
        self.status = "running"  # what sessions.retrieve says
        self.ids = count(1)
        self.agents, self.environments, self.sessions = {}, {}, {}
        self.deleted = []
        self.fail = {}  # "what" -> exceptions to raise, one a time
        self.lock = threading.RLock()
        self.client = self._client()

    def _call(self, what, **kwargs):
        self.calls.append((what, kwargs))
        if self.fail.get(what):
            raise self.fail[what].pop(0)

    def done(self, what):
        return [kwargs for name, kwargs in self.calls if name == what]

    # ---- the API --------------------------------------------------------------------------
    def _client(self):
        def created(kind, prefix):
            def create(**kwargs):
                self._call(f"{kind}.create", **kwargs)
                ident = f"{prefix}_01Fake{next(self.ids):04d}"
                thing = NS(id=ident, version=1, archived_at=None)
                getattr(self, kind)[ident] = thing
                return thing
            return create

        def retrieve(kind):
            def get(ident):
                self._call(f"{kind}.retrieve", id=ident)
                if ident not in getattr(self, kind):
                    raise ApiError(404)
                return getattr(self, kind)[ident]
            return get

        def update_agent(ident, **kwargs):
            self._call("agents.update", id=ident, **kwargs)
            if ident not in self.agents:
                raise ApiError(404)
            self.agents[ident].version += 1
            return self.agents[ident]

        def create_session(**kwargs):
            self._call("sessions.create", **kwargs)
            if (kwargs["agent"]["id"] not in self.agents
                    or kwargs["environment_id"] not in self.environments):
                raise ApiError(404)
            ident = f"sesn_01Fake{next(self.ids):04d}"
            with self.lock:  # a new session starts with no events
                self.history, self.streams = [], []
            self.sessions[ident] = NS(id=ident, usage=NS(list_cost=money(0)))
            return self.sessions[ident]

        def get_session(ident):
            self._call("sessions.retrieve", id=ident)
            return NS(id=ident, status=self.status,
                      usage=NS(list_cost=money(self.cost)))

        def update_session(ident, **kwargs):
            self._call("sessions.update", id=ident, **kwargs)

        def delete_session(ident):
            self._call("sessions.delete", id=ident)
            if ident not in self.sessions:
                raise ApiError(404)
            del self.sessions[ident]
            self.deleted.append(ident)

        def stream(ident, **kwargs):
            self._call("events.stream", id=ident, **kwargs)
            opened = Stream()
            with self.lock:
                self.streams.append(opened)
            return opened

        def list_events(ident):
            self._call("events.list", id=ident)
            with self.lock:
                return list(self.history)

        def send(ident, events):
            self._call("events.send", id=ident, events=events)
            with self.lock:
                self.sent.extend(events)
            for event in events:
                if event["type"] == "user.custom_tool_result":
                    self.emit("user.custom_tool_result",
                              custom_tool_use_id=event["custom_tool_use_id"])
            if self.script is not None:
                self.script(self, events)

        def models(**kwargs):
            self._call("models.list", **kwargs)
            return []

        sessions = NS(create=create_session, retrieve=get_session, update=update_session,
                      delete=delete_session,
                      events=NS(stream=stream, list=list_events, send=send))
        beta = NS(agents=NS(create=created("agents", "agent"), update=update_agent,
                            retrieve=retrieve("agents")),
                  environments=NS(create=created("environments", "env"),
                                  retrieve=retrieve("environments")),
                  sessions=sessions)
        return NS(beta=beta, models=NS(list=models))

    def factory(self, **kwargs):
        self.calls.append(("client", kwargs))
        return self.client

    # ---- what the session does ------------------------------------------------------------
    def event(self, kind, **fields):
        ident = fields.pop("id", None) or f"sevt_01Fake{next(self.ids):04d}"
        return NS(type=kind, id=ident, processed_at="2026-12-27T10:00:00Z", **fields)

    def emit(self, kind, **fields):
        event = self.event(kind, **fields)
        with self.lock:
            self.history.append(event)
            for stream in self.streams:
                stream.items.put(event)
        return event

    def live(self, event):
        """An event only the open streams get, as a preview."""
        with self.lock:
            for stream in self.streams:
                stream.items.put(event)

    def drop(self):
        """Drop the open streams."""
        with self.lock:
            streams, self.streams = self.streams, []
        for stream in streams:
            stream.items.put(ConnectionError("dropped"))

    def say(self, text):
        return self.emit("agent.message", content=[NS(type="text", text=text)])

    def call(self, name, **arguments):
        return self.emit("agent.custom_tool_use", name=name, input=arguments,
                         evaluated_permission="allow").id

    def idle(self, reason="end_turn"):
        self.emit("session.status_idle", stop_reason=NS(type=reason))

    def results(self):
        """The tool results sent: {call id: (the JSON, is_error, the event)}."""
        return {e["custom_tool_use_id"]: (json.loads(e["content"][0]["text"]), e["is_error"], e)
                for e in self.sent if e["type"] == "user.custom_tool_result"}


class Inbox:
    """Events posted from the conversation's threads, handled on the test's."""

    def __init__(self):
        self.waiting = queue.Queue()

    def post(self, function):
        self.waiting.put(function)

    def until(self, ready, seconds=10.0):
        end = time.monotonic() + seconds
        while not ready():
            assert time.monotonic() < end, "it never happened"
            try:
                self.waiting.get(timeout=0.01)()
            except queue.Empty:
                pass

    def drain(self, seconds=0.15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                self.waiting.get(timeout=0.01)()
            except queue.Empty:
                pass

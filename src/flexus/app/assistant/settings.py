"""What the Assistant keeps on this PC, under assistant/ in Flexus's settings: its choices,
the IDs of the agent and environment it made, and those of this PC's conversations, each with
the kind of credential that made it (never whose), so that they can be deleted. Nothing else, and never a key or a word of a conversation."""

from __future__ import annotations

import threading

__all__ = ["BUDGET_DEFAULT", "BUDGET_MOST", "BUDGET_LEAST", "MODELS", "MemoryStore", "Settings",
           "model_name"]

#: The models the user can choose, with their names, the default first.
MODELS = {"claude-opus-5-5": "Claude Opus 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
          "claude-haiku-5-5": "Claude Haiku 5.5"}
#: A conversation's budget in US cents: by default, and the least and most allowed.
BUDGET_DEFAULT, BUDGET_LEAST, BUDGET_MOST = 200, 50, 10_000

_PREFIX = "assistant/"


def model_name(model):
    return MODELS.get(model, model)


class MemoryStore:
    """A settings store that keeps nothing past the process, for where there is none."""

    def __init__(self):
        self.values = {}

    def value(self, key):
        return self.values.get(key)

    def setValue(self, key, value):  # noqa: N802 (QSettings' name)
        self.values[key] = value

    def remove(self, key):
        self.values.pop(key, None)

    def sync(self):
        pass


class Settings:
    """The Assistant's settings in the stores that ``open_store()`` gives: a QSettings, or
    anything with value, setValue, remove and sync. It is used from several threads, so it
    takes one at a time, and ``open_store`` is called for each use: give a function that
    makes a new QSettings each time, since one QSettings mustn't be shared by threads."""

    def __init__(self, open_store=None):
        if open_store is None:
            memory = MemoryStore()

            def open_store():
                return memory

        self._open = open_store
        self._lock = threading.RLock()

    def _get(self, key):
        with self._lock:
            return self._open().value(_PREFIX + key)

    def _set(self, key, value):
        with self._lock:
            store = self._open()
            if value is None or value == []:
                store.remove(_PREFIX + key)
            else:
                store.setValue(_PREFIX + key, value)
            store.sync()

    def _flag(self, key, default):
        value = self._get(key)
        if value is None:
            return default
        return value.lower() == "true" if isinstance(value, str) else bool(value)

    def _text(self, key):
        value = self._get(key)
        return "" if value is None else str(value)

    # ---- the choices ----------------------------------------------------------------------
    @property
    def model(self):
        value = self._text("model")
        return value if value in MODELS else next(iter(MODELS))

    @model.setter
    def model(self, value):
        self._set("model", value)

    @property
    def budget_cents(self):
        try:
            value = int(self._get("budget_cents"))
        except (TypeError, ValueError):
            return BUDGET_DEFAULT
        return min(max(value, BUDGET_LEAST), BUDGET_MOST)

    @budget_cents.setter
    def budget_cents(self, value):
        self._set("budget_cents", min(max(int(value), BUDGET_LEAST), BUDGET_MOST))

    @property
    def ask_run(self):
        return self._flag("ask_run", True)

    @ask_run.setter
    def ask_run(self, value):
        self._set("ask_run", bool(value))

    @property
    def ask_delete(self):
        return self._flag("ask_delete", True)

    @ask_delete.setter
    def ask_delete(self, value):
        self._set("ask_delete", bool(value))

    @property
    def use_console(self):
        """Whether to use the Console sign-in there is: false once the user has signed out."""
        return self._flag("use_console", True)

    @use_console.setter
    def use_console(self, value):
        self._set("use_console", bool(value))

    # ---- what was made --------------------------------------------------------------------
    @property
    def agent(self):
        """(agent id, version, environment id, config hash), each "" if there is none."""
        with self._lock:
            return tuple(self._text(key) for key in
                         ("agent_id", "agent_version", "environment_id", "config_hash"))

    def keep_agent(self, agent_id, version, environment_id, config_hash):
        with self._lock:
            for key, value in (("agent_id", agent_id), ("agent_version", str(version)),
                               ("environment_id", environment_id), ("config_hash", config_hash)):
                self._set(key, value or None)

    @property
    def session_kinds(self):
        """The conversations made on this PC and not deleted: {ID: the kind of credential
        that made it (account.Account.credential), or "" if it isn't known}."""
        value = self._get("sessions")
        value = [value] if isinstance(value, str) else list(value or ())
        # Each is "ID kind"; an older Flexus kept the ID alone.
        return {parts[0]: (parts + [""])[1] for item in value if (parts := str(item).split())}

    @property
    def sessions(self):
        """Their IDs."""
        return list(self.session_kinds)

    def _keep_sessions(self, kinds):
        self._set("sessions", [f"{ident} {kind}".strip() for ident, kind in kinds.items()])

    def add_session(self, session_id, kind=""):
        with self._lock:
            kept = self.session_kinds
            if session_id not in kept:
                self._keep_sessions({**kept, session_id: kind or ""})

    def drop_session(self, session_id):
        with self._lock:
            kept = self.session_kinds
            kept.pop(session_id, None)
            self._keep_sessions(kept)

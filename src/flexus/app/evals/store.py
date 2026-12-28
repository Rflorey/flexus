"""Where the evals keep what they made with Claude: a JSON file in the user's own Flexus
state folder, never in a repository. It holds the eval agent's and environment's IDs and
those of sessions not yet deleted."""

from __future__ import annotations

import json
from pathlib import Path

from ..agent.link import private_dir
from ..assistant.settings import Settings

__all__ = ["FileStore", "evals_dir", "settings"]


def evals_dir():
    return private_dir() / "evals"


class FileStore:
    """A settings store kept in a JSON file, as QSettings keeps its ini file."""

    def __init__(self, path):
        self.path = Path(path)

    def _read(self):
        try:
            found = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def _write(self, values):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.write_text(json.dumps(values), encoding="utf-8")

    def value(self, key):
        return self._read().get(key)

    def setValue(self, key, value):  # noqa: N802 (QSettings' name)
        self._write({**self._read(), key: value})

    def remove(self, key):
        values = self._read()
        if values.pop(key, None) is not None:
            self._write(values)

    def sync(self):
        pass


def settings():
    """The evals' Settings, in settings.json in evals_dir()."""
    path = evals_dir() / "settings.json"
    return Settings(lambda: FileStore(path))

"""The agent and environment that conversations run on: made once per account, kept in the
settings, updated when the model, the prompt or the tools change, and made again if the ones
kept are gone (another account, or deleted in the Console). These calls block."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import threading

from .prompt import SYSTEM, custom_tools

__all__ = ["Provisioner"]

LOG = logging.getLogger("flexus.assistant")

NAME = "Flexus"
#: A container the agent never uses: its tools are all Flexus's own, so nothing is allowed
#: out of it.
ENVIRONMENT = {"type": "cloud",
               "networking": {"type": "limited", "allowed_hosts": [],
                              "allow_package_managers": False, "allow_mcp_servers": False}}


def _status(error):
    return getattr(error, "status_code", None)


def _config_hash(model, system, tools):
    text = json.dumps([model, system, tools], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


class Provisioner:
    """``name`` is what the agent and environment are called in the Console."""

    def __init__(self, settings, name=NAME):
        self.settings, self.name = settings, name
        self._lock = threading.Lock()

    def ensure(self, client, model, tools):
        """(agent id, version, environment id) for ``model`` and ``tools``, a list of
        flexus.app.agent.Tool, making or updating them as needed."""
        with self._lock:
            custom = custom_tools(tools)
            wanted = _config_hash(model, SYSTEM, custom)
            agent_id, version, environment_id, kept = self.settings.agent
            if not environment_id:
                environment_id = self._environment(client)
                # Kept at once, so that a failure below doesn't make another next time.
                self.settings.keep_agent(agent_id, version, environment_id, kept)
            if agent_id and kept != wanted:
                try:
                    agent = client.beta.agents.update(agent_id, model=model, system=SYSTEM,
                                                      tools=custom)
                    version, kept = agent.version, wanted
                    LOG.info("Assistant: updated the agent")
                except Exception as exc:
                    if _status(exc) not in (400, 404):  # gone, or archived
                        raise
                    agent_id = ""
            if not agent_id:
                agent = client.beta.agents.create(name=self.name, model=model, system=SYSTEM,
                                                  tools=custom)
                agent_id, version, kept = agent.id, agent.version, wanted
                LOG.info("Assistant: made the agent")
            self.settings.keep_agent(agent_id, version, environment_id, kept)
            return agent_id, int(version), environment_id

    def _environment(self, client):
        try:
            environment = client.beta.environments.create(name=self.name, config=ENVIRONMENT)
        except Exception as exc:
            if _status(exc) != 409:  # the name is taken
                raise
            environment = client.beta.environments.create(
                name=f"{self.name} {secrets.token_hex(3)}", config=ENVIRONMENT)
        LOG.info("Assistant: made the environment")
        return environment.id

    def recheck(self, client):
        """Forget whichever of the two kept is gone or archived, after a session couldn't be
        made with them. Returns whether one was forgotten."""
        with self._lock:
            agent_id, version, environment_id, kept = self.settings.agent
            forgot = False
            for kind, ident in (("agents", agent_id), ("environments", environment_id)):
                if not ident:
                    continue
                try:
                    found = getattr(client.beta, kind).retrieve(ident)
                    gone = getattr(found, "archived_at", None) is not None
                except Exception as exc:
                    if _status(exc) != 404:
                        raise
                    gone = True
                if gone:
                    forgot = True
                    if kind == "agents":
                        agent_id, version, kept = "", "", ""
                    else:
                        environment_id = ""
            self.settings.keep_agent(agent_id, version, environment_id, kept)
            return forgot

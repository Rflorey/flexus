"""After a whole conversation, signed in with a key, with tool calls, an edit and a save:
no key, ID or message text in the saved project, the logs or the crash log, and in the
settings only the IDs that must be kept, under assistant/. And the log filter."""

import faulthandler
import json
import logging
import sys

import pytest

pytest.importorskip("anthropic")

from assistant_fakes import KEY, FakeKeyring, FileStore, Inbox, Server  # noqa: E402

from flexus.app import templates  # noqa: E402
from flexus.app.agent import Toolbox  # noqa: E402
from flexus.app.assistant import chat  # noqa: E402
from flexus.app.assistant.account import Account  # noqa: E402
from flexus.app.assistant.conversation import Conversation  # noqa: E402
from flexus.app.assistant.settings import Settings  # noqa: E402
from flexus.app.redact import HIDDEN, Redact, mask  # noqa: E402
from flexus.app.session import ProjectSession  # noqa: E402

ASKED = "Please add the zebra node and keep my secret plan"
SAID = "Adding the quokka node now"
ID_STARTS = ("agent_", "env_", "sesn_", "sevt_", "evt_", "file_", "vlt_")


@pytest.fixture
def logs(tmp_path, monkeypatch):
    """The app's own logging, into the test's folder, and put back afterwards."""
    from flexus.gui.qt import boot

    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    enabled = faulthandler.is_enabled()
    monkeypatch.setattr(boot, "_crash_file", None)
    boot.start_logging(tmp_path / "logs")
    yield tmp_path / "logs"
    faulthandler.disable()
    for handler in root.handlers[:]:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    boot._crash_file.close()
    root.setLevel(level)
    logging.captureWarnings(False)
    if enabled:
        faulthandler.enable(file=sys.__stderr__)


def test_nothing_secret_is_left_anywhere(tmp_path, logs):
    server = Server()

    def script(server, events):
        kind = events[0]["type"]
        if kind == "user.message":
            server.say(SAID)
            server.call("add_rows", table="nodes", rows=[{"x": 7}])
            server.idle("requires_action")
        elif len(server.results()) == 1:
            server.call("save_project", path=str(tmp_path / "job.json"))
            server.idle("requires_action")
        else:
            server.idle()

    server.script = script
    session = ProjectSession(templates.EXAMPLES["Cantilever beam"]())
    box = Toolbox(session, workdir=tmp_path)
    settings = Settings(lambda: FileStore(tmp_path / "settings.json"))
    keyring = FakeKeyring()
    account = Account(settings, keyring=keyring, client_factory=server.factory, environ={})
    account.save_key(KEY)
    inbox = Inbox()

    def run_tool(name, arguments, done):
        before = session.revision
        result = box.call(name, arguments)
        logging.getLogger("flexus.agent").info("Assistant: %s done", name)
        done(chat.ToolOutcome(result, before, session.revision, ("Add a node",)))

    assistant = chat.Assistant(
        account, settings, session, tools=box.tools, run_tool=run_tool, post=inbox.post,
        conversations=lambda **kwargs: Conversation(backoff=(0.01,), **kwargs))
    assistant.send(ASKED)
    inbox.until(lambda: assistant.state == "asking")
    assistant.allow()
    inbox.until(lambda: assistant.state == "idle")
    server.drop()  # a reconnection is logged
    inbox.drain()
    assistant.close()
    assistant.conversation.join()
    logging.getLogger("httpx2").info("HTTP Request: POST /v1/sessions/sesn_01Abc/events")
    logging.getLogger("flexus.assistant").error("failed for %s with %s", "sevt_01Abc9", KEY)
    try:
        raise RuntimeError(f"agent_01Zzz9 refused {KEY}")
    except RuntimeError:
        logging.getLogger("flexus.gui").exception("Unexpected error")
    for handler in logging.getLogger().handlers:
        handler.flush()

    log = (logs / "flexus-gui.log").read_text(encoding="utf-8")
    assert "Assistant: started a conversation" in log and "Assistant: add_rows done" in log
    assert f"failed for {HIDDEN} with {HIDDEN}" in log and "HTTP Request" not in log
    assert f"RuntimeError: {HIDDEN} refused {HIDDEN}" in log
    crash = (logs / "flexus-gui-crash.log").read_text(encoding="utf-8")
    project = (tmp_path / "job.json").read_text(encoding="utf-8")
    kept = json.loads((tmp_path / "settings.json").read_text())
    session_ids = [*server.sessions]
    assert kept["assistant/sessions"] == [f"{ident} api_key" for ident in session_ids]
    assert kept["assistant/agent_id"] in server.agents
    assert kept["assistant/environment_id"] in server.environments
    assert set(kept) <= {f"assistant/{name}" for name in (
        "agent_id", "agent_version", "environment_id", "config_hash", "sessions")}
    for text in (log, crash, project, json.dumps(kept)):
        for secret in (KEY, "sk-ant-", "zebra", "quokka", "secret plan", "sevt_"):
            assert secret not in text, secret
    for text in (log, crash, project):
        for start in ID_STARTS:
            assert f"{start}01" not in text, start
    assert keyring.get_password("Flexus", "Anthropic API key") == KEY


@pytest.mark.parametrize("secret", [
    KEY, "agent_011CZxAbc", "env_01Ab", "sesn_01Ab9", "sevt_123", "evt_01A", "file_011CNha8",
    "vlt_01Xy", "toolu_01Ab9", "msg_01XyZ", "user_01Ab", "org-01AbCdEf"])
def test_keys_and_ids_are_masked(secret):
    assert mask(f"see /v1/x/{secret}, '{secret}'") == f"see /v1/x/{HIDDEN}, '{HIDDEN}'"


@pytest.mark.parametrize("plain", ["the env_name and file_path", "agent_menu", "skin-ant",
                                   "my_file_2", "org-wide rules", "user_name"])
def test_ordinary_words_are_left(plain):
    assert mask(plain) == plain


def test_the_filter_masks_arguments_and_stacks():
    record = logging.LogRecord("x", logging.INFO, "", 1, "id %s", ("sesn_01Ab9",), None,
                               sinfo="at sesn_01Ab9")
    assert Redact().filter(record)
    assert record.getMessage() == f"id {HIDDEN}" and record.stack_info == f"at {HIDDEN}"

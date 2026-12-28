"""The live runner, on a fake of the API: no test calls the network."""

import json
import threading
import time

import pytest
from agent_eval_references import PREVIEW, REFERENCES
from assistant_fakes import KEY, FakeKeyring, Server

from flexus.app.assistant.account import Account
from flexus.app.evals import TASKS, live, recording, store

NEEDS = {"dxf-portal": "ezdxf", "spreadsheet-frame": "openpyxl"}


def plan(*turns, cost=42):
    """A script of ``turns``: each a list of calls (name, arguments), after which Claude says
    so and ends its turn. A user message starts the next turn. An apply call's PREVIEW takes
    the token of the result before it."""
    turns = [list(turn) for turn in turns]
    current = []

    def step(server):
        if current:
            name, arguments = current.pop(0)
            if arguments.get("preview") == PREVIEW:
                token = list(server.results().values())[-1][0]["preview"]
                arguments = {**arguments, "preview": token}
            server.call(name, **arguments)
            server.idle("requires_action")
        else:
            server.cost = cost
            server.say("The first vertical frequency is 11.4 Hz. secret words")
            server.idle()

    def script(server, events):
        if events[0]["type"] == "user.message":
            current[:] = turns.pop(0) if turns else []
            step(server)
        elif events[0]["type"] == "user.custom_tool_result" and len(events) == 1:
            step(server)

    return script


class Bench:
    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path / "state"))
        self.tmp_path = tmp_path
        self.settings = store.settings()

    def run(self, server, task_id="simple-beam", minutes=1, **kwargs):
        if task_id in NEEDS:
            pytest.importorskip(NEEDS[task_id])
        account = Account(self.settings, keyring=FakeKeyring(KEY),
                          client_factory=server.factory,
                          environ={"ANTHROPIC_CONFIG_DIR": str(self.tmp_path)})
        self.progress = []
        return live.run_task(
            TASKS[task_id], account=account, settings=self.settings,
            provisioner=live.provisioner(self.settings), model="claude-opus-5-5",
            budget_cents=200, minutes=minutes, folder=self.tmp_path / "run" / task_id,
            on_progress=lambda kind, text: self.progress.append((kind, text)),
            backoff=(0.01,), **kwargs)


@pytest.fixture
def bench(tmp_path, monkeypatch):
    return Bench(tmp_path, monkeypatch)


def deleted(server):
    return not server.sessions and len(server.deleted) == 1


@pytest.mark.parametrize("task_id", TASKS)
def test_a_scripted_session_passes_is_recorded_and_deleted(bench, task_id):
    server = Server(plan(REFERENCES[task_id]()))
    run = bench.run(server, task_id)
    assert run.grade.passed, [c for c in run.grade.checks if not c.passed]
    assert run.failure is None and run.delete_error == "" and deleted(server)
    assert (run.cost_cents, run.nudged, run.budget, run.timed_out) == (42, False, False, False)
    assert bench.settings.sessions == []
    path = bench.tmp_path / "out.json"
    recording.write(path, run.recording)
    text = path.read_text(encoding="utf-8")
    for secret in ("secret words", "sesn_", "agent_01", "env_01", "sevt_", KEY, "run/"):
        assert secret not in text
    assert [c["tool"] for c in run.recording["calls"]] == [n for n, _ in REFERENCES[task_id]()]
    assert [t for k, t in bench.progress if k == "call"] == [n for n, _ in
                                                            REFERENCES[task_id]()]
    assert recording.replay(run.recording)[1] == []
    assert run.recording["source"] == "live" and run.recording["answer"] == (
        11.4 if task_id == "beam-frequency" else None)


def test_the_eval_agent_has_its_own_name_and_is_kept_in_the_state_folder(bench):
    server = Server(plan([]))
    bench.run(server)
    assert server.done("agents.create")[0]["name"] == "Flexus checks"
    assert server.done("environments.create")[0]["name"] == "Flexus checks"
    kept = json.loads((bench.tmp_path / "state" / "evals" / "settings.json").read_text())
    assert kept["assistant/agent_id"] in server.agents
    sent = server.sent[0]["content"][0]["text"]
    assert sent.startswith("Model a 6 m") and "no one to answer questions" in sent
    assert str(bench.tmp_path / "run" / "simple-beam") in sent and "{folder}" not in sent


def test_a_path_outside_the_folder_is_refused(bench):
    outside = bench.tmp_path / "elsewhere.json"
    calls = [("save_project", {"path": str(outside)}), ("read_file", {"path": "../x.json"})]
    server = Server(plan([*calls, *REFERENCES["simple-beam"]()]))
    run = bench.run(server)
    assert not outside.exists()
    first, second = run.recording["calls"][:2]
    assert first["arguments"] == second["arguments"] == {"path": "{outside}"}
    assert first["error"] and second["error"]
    answers = [result for result, _, _ in server.results().values()][:2]
    assert answers == [{"error": recording.OUTSIDE_ERROR}] * 2
    assert recording.replay(run.recording)[1] == []


def messages(server):
    return [e["content"][0]["text"] for e in server.sent if e["type"] == "user.message"]


def test_the_nudge_is_sent_once(bench):
    calls = REFERENCES["simple-beam"]()
    server = Server(plan(calls[:-1], calls[-1:]))
    run = bench.run(server)
    assert run.nudged and run.grade.passed and messages(server)[1:] == [live.NUDGE]
    server = Server(plan(calls[:-1], [], []))
    run = bench.run(server)
    assert run.nudged and messages(server)[1:] == [live.NUDGE] and not run.grade.passed


def test_reaching_the_budget_ends_the_task(bench):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.cost = 201
            server.idle("budget_reached")

    server = Server(script)
    run = bench.run(server)
    assert run.budget and run.cost_cents == 201 and not run.grade.passed and deleted(server)
    assert run.recording["budget"] and len(messages(server)) == 1


def test_running_out_of_time_stops_claude(bench):
    server = Server(lambda server, events: None)  # says nothing
    started = time.monotonic()
    run = bench.run(server, minutes=0.01)
    assert run.timed_out and time.monotonic() - started < 20 and deleted(server)
    assert any(e["type"] == "user.interrupt" for e in server.sent)


def test_a_failure_ends_the_task_and_still_deletes_the_session(bench):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.emit("session.error", error=__import__("types").SimpleNamespace(
                type="billing_error", retry_status=None))
            server.idle("retries_exhausted")

    server = Server(script)
    run = bench.run(server)
    assert run.failure[0] == "no_credit" and run.failure[0] in live.FATAL
    assert deleted(server) and run.delete_error == ""


def test_a_session_that_cannot_be_made_fails(bench):
    server = Server()
    server.fail["sessions.create"] = [ConnectionError("no")] * 3
    run = bench.run(server)
    assert run.failure[0] == "network" and run.delete_error == "" and not server.sessions


def test_a_session_that_cannot_be_deleted_is_reported_without_its_id(bench):
    server = Server(plan(REFERENCES["simple-beam"]()))
    server.fail["sessions.delete"] = [ConnectionError("no")] * 10
    run = bench.run(server)
    assert run.delete_error and "sesn_" not in run.delete_error and server.sessions
    assert run.grade.passed and bench.settings.sessions == [*server.sessions]


def test_a_tool_that_raises_is_answered_and_the_run_goes_on(bench, monkeypatch):
    from flexus.app.agent import Toolbox

    original = Toolbox.call

    def call(self, name, arguments=None):
        if name == "check_project":
            raise RuntimeError("a bug")
        return original(self, name, arguments)

    monkeypatch.setattr(Toolbox, "call", call)
    server = Server(plan(REFERENCES["simple-beam"]()))
    run = bench.run(server)
    assert run.grade.passed and [c["error"] for c in run.recording["calls"]].count(True) == 1


def test_no_thread_is_left(bench):
    before = threading.active_count()
    bench.run(Server(plan(REFERENCES["simple-beam"]())))
    assert threading.active_count() == before

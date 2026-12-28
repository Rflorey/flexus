"""One session: provisioning, the stream and its reconnection, tool calls and their answers,
stop, the budget, the cost and deleting, against a scripted fake of the API."""

from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic")

from assistant_fakes import KEY, ApiError, FakeKeyring, Inbox, Server, money  # noqa: E402

from flexus.app import templates  # noqa: E402
from flexus.app.agent import Toolbox  # noqa: E402
from flexus.app.assistant import conversation as talk  # noqa: E402
from flexus.app.assistant.account import Account  # noqa: E402
from flexus.app.assistant.provision import Provisioner  # noqa: E402
from flexus.app.assistant.settings import Settings  # noqa: E402
from flexus.app.session import ProjectSession  # noqa: E402

TOOLS = Toolbox(ProjectSession(templates.blank())).tools


class Talk:
    def __init__(self, server, settings=None, **kwargs):
        self.server = server
        self.settings = settings or Settings()
        self.account = Account(self.settings, keyring=FakeKeyring(KEY),
                               client_factory=server.factory, environ={})
        self.events = []
        self.inbox = Inbox()
        self.conversation = talk.Conversation(
            self.account, self.settings, Provisioner(self.settings), model="claude-opus-5-5",
            tools=TOOLS, on_event=lambda e: self.inbox.post(lambda: self.events.append(e)),
            backoff=(0.01,), **kwargs)

    def of(self, kind):
        return [e for e in self.events if isinstance(e, kind)]

    def until(self, kind, count=1):
        self.inbox.until(lambda: len(self.of(kind)) >= count)
        return self.of(kind)[count - 1]


@pytest.fixture
def made():
    talks = []

    def make(server=None, **kwargs):
        talks.append(Talk(server or Server(), **kwargs))
        return talks[-1]

    yield make
    for each in talks:
        each.conversation.close()
        each.conversation.join()


def answers(text="Done.", cost=12):
    """A script: Claude says ``text`` and ends its turn, having cost ``cost`` cents."""

    def script(server, events):
        if events[0]["type"] == "user.message":
            server.cost = cost
            server.say(text)
            server.idle()

    return script


def test_a_conversation_is_made_and_the_message_sent_with_the_paths(made):
    server = Server(answers())
    t = made(server)
    t.conversation.send("Build this", ["C:/x/elevation.dxf", "C:/x/loads"])
    t.until(talk.Idle)
    [environment] = server.done("environments.create")
    assert environment["config"]["type"] == "cloud"
    assert environment["config"]["networking"] == {
        "type": "limited", "allowed_hosts": [], "allow_package_managers": False,
        "allow_mcp_servers": False}
    [agent] = server.done("agents.create")
    assert agent["model"] == "claude-opus-5-5" and "Assistant panel" in agent["system"]
    assert [tool["name"] for tool in agent["tools"]] == [tool.name for tool in TOOLS]
    assert all(tool["type"] == "custom" for tool in agent["tools"])
    [session] = server.done("sessions.create")
    assert session["title"] == "Flexus"
    assert session["budget"] == {"type": "limit",
                                 "max_list_cost": {"amount": "200", "currency": "USD"}}
    assert server.sent[0]["content"][0]["text"] == (
        "Build this\nAttached: C:/x/elevation.dxf\nAttached: C:/x/loads")
    assert t.settings.sessions == list(server.sessions)
    assert t.of(talk.Text) == [talk.Text(t.of(talk.Text)[0].id, "Done.", True)]
    assert t.of(talk.Cost)[-1] == talk.Cost(12, 200)
    assert server.done("events.stream")[0]["event_deltas"] == ["agent.message"]


def test_the_agent_is_reused_updated_on_a_change_and_made_again_if_gone(made):
    server = Server(answers())
    settings = Settings()

    def turn(model="claude-opus-5-5"):
        t = made(server, settings=settings)
        t.conversation.model = model
        t.conversation.send("Hello")
        t.until(talk.Idle)

    turn()
    turn()
    assert len(server.done("agents.create")) == 1 and not server.done("agents.update")
    turn("claude-sonnet-5-5")
    assert len(server.done("agents.create")) == 1
    [updated] = server.done("agents.update")
    assert updated["model"] == "claude-sonnet-5-5" and settings.agent[1] == "2"
    # Another account: neither is there.
    server.agents.clear()
    server.environments.clear()
    turn("claude-sonnet-5-5")
    assert len(server.done("agents.create")) == 2
    assert len(server.done("environments.create")) == 2
    assert settings.agent[0] in server.agents and settings.agent[2] in server.environments


def test_text_arrives_as_it_streams(made):
    def script(server, events):
        start = NS(type="event_start", event=NS(type="agent.message", id="sevt_01Msg"))
        delta = [NS(type="event_delta", event_id="sevt_01Msg",
                    delta=NS(index=0, content=NS(type="text", text=word)))
                 for word in ("Hel", "lo")]
        for event in (start, *delta):
            server.live(event)
        server.emit("agent.message", id="sevt_01Msg",
                    content=[NS(type="text", text="Hello.")])
        server.idle()

    t = made(Server(script))
    t.conversation.send("Hi")
    t.until(talk.Idle)
    assert [(e.text, e.done) for e in t.of(talk.Text)] == [
        ("Hel", False), ("Hello", False), ("Hello.", True)]


def test_a_dropped_stream_is_read_again_without_repeating(made):
    def script(server, events):
        server.say("One.")
        server.drop()
        server.say("Two.")  # while no stream is open: only the history has it
        server.idle()

    t = made(Server(script))
    t.conversation.send("Hi")
    t.until(talk.Idle)
    t.inbox.drain()
    assert [e.text for e in t.of(talk.Text)] == ["One.", "Two."]
    assert len(t.of(talk.Idle)) == 1
    assert [e.text for e in t.of(talk.Status)] == [talk.RECONNECTING, ""]


def test_a_tool_call_is_answered_with_json_and_pictures(made):
    ids = []

    def script(server, events):
        if events[0]["type"] == "user.message":
            ids.append(server.call("read_file", path="a.png"))
            ids.append(server.call("describe_project"))
            server.idle("requires_action")

    server = Server(script)
    t = made(server)
    t.conversation.send("Look")
    first = t.until(talk.ToolCall)
    second = t.until(talk.ToolCall, 2)
    assert (first.name, first.arguments) == ("read_file", {"path": "a.png"})
    assert t.conversation.waiting(first.call_id) and not t.of(talk.Idle)
    t.conversation.answer(first.call_id, {"kind": "image", "images": [
        {"media_type": "image/png", "data": "AAAA"}]})
    t.conversation.answer(second.call_id, {"error": "No."})
    t.conversation.answer(second.call_id, {"ok": 1})  # already answered: left out
    assert t.conversation.flush()
    results = server.results()
    assert list(results) == ids and len(server.sent) == 3
    text, is_error, event = results[ids[0]]
    assert text == {"kind": "image"} and not is_error
    assert event["content"][1] == {"type": "image", "source": {
        "type": "base64", "media_type": "image/png", "data": "AAAA"}}
    assert results[ids[1]][:2] == ({"error": "No."}, True)


def test_a_call_answered_before_a_reconnection_isnt_handed_out_again(made):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.call("describe_project")
            server.idle("requires_action")

    server = Server(script)
    t = made(server)
    t.conversation.send("Look")
    call = t.until(talk.ToolCall)
    t.conversation.answer(call.call_id, {})
    t.conversation.flush()
    server.drop()
    t.inbox.drain()
    assert len(t.of(talk.ToolCall)) == 1


def test_stop_answers_the_waiting_call_and_interrupts(made):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.call("run_studies")
            server.idle("requires_action")

    server = Server(script)
    t = made(server)
    t.conversation.send("Run it")
    call = t.until(talk.ToolCall)
    t.conversation.stop()
    t.conversation.answer(call.call_id, {"studies": []})  # too late
    assert t.conversation.flush()
    assert [e["type"] for e in server.sent] == [
        "user.message", "user.custom_tool_result", "user.interrupt"]
    assert server.results()[call.call_id][:2] == ({"error": "The user stopped Claude."}, True)
    assert not t.conversation.waiting(call.call_id)


def test_the_budget_is_reached_doubled_and_the_work_goes_on(made):
    def script(server, events):
        if events[0]["type"] == "user.message" and server.cost == 0:
            server.cost = 201
            server.emit("session.usage", usage=NS(list_cost=money(201)), budget=NS(
                max_list_cost=money(200)))
            server.idle("budget_reached")

    server = Server(script)
    t = made(server)
    t.conversation.send("Big job")
    assert t.until(talk.BudgetReached) == talk.BudgetReached(201, 200)
    t.conversation.raise_budget()
    assert t.conversation.flush()
    [update] = server.done("sessions.update")
    assert update["budget"]["max_list_cost"] == {"amount": "400", "currency": "USD"}
    t.inbox.until(lambda: t.of(talk.Cost)[-1] == talk.Cost(201, 400))
    assert len(server.sent) == 1  # nothing to send again: the update resumes the work


def test_a_message_refused_at_the_budget_is_sent_once_it_is_raised(made):
    server = Server(answers(cost=30))
    t = made(server)
    t.conversation.send("First")
    t.until(talk.Idle)
    server.cost = 500
    server.fail["events.send"] = [ApiError(400, "the session is at its budget")]
    t.conversation.send("Second")
    t.until(talk.BudgetReached)
    t.conversation.raise_budget()
    t.until(talk.Idle, 2)
    # More than double is spent, so the cap goes above what is spent.
    assert server.done("sessions.update")[0]["budget"]["max_list_cost"]["amount"] == "700"
    assert [e["content"][0]["text"] for e in server.sent if e["type"] == "user.message"] == [
        "First", "Second"]


def test_errors_become_failed_events(made):
    server = Server()
    server.fail["sessions.create"] = [ApiError(400, "credit balance is too low")]
    t = made(server)
    t.conversation.send("Hi")
    assert t.until(talk.Failed).kind == "no_credit"
    t.until(talk.Idle)


def test_a_session_error_and_the_end_are_said(made):
    def script(server, events):
        server.emit("session.error", error=NS(type="model_overloaded_error",
                                              retry_status=NS(type="retrying")))
        server.emit("session.error", error=NS(type="billing_error",
                                              retry_status=NS(type="terminal")))
        server.emit("session.status_terminated")

    t = made(Server(script))
    t.conversation.send("Hi")
    t.until(talk.Ended)
    assert [e.kind for e in t.of(talk.Failed)] == ["no_credit", "ended"]


def test_delete_stops_a_running_session_and_forgets_it(made):
    server = Server(answers())
    t = made(server)
    t.conversation.send("Hi")
    t.until(talk.Idle)
    server.fail["sessions.delete"] = [ApiError(400, "cannot delete while running")]
    t.conversation.delete()
    assert t.until(talk.Deleted).error == ""
    assert server.deleted and t.settings.sessions == []
    assert server.sent[-1] == {"type": "user.interrupt"}


def test_delete_all_forgets_what_is_gone_and_keeps_what_failed():
    server = Server()
    settings = Settings()
    account = Account(settings, keyring=FakeKeyring(KEY), client_factory=server.factory,
                      environ={})
    server.sessions = {"sesn_01A": None, "sesn_01C": None}
    for ident in ("sesn_01A", "sesn_01B", "sesn_01C"):
        settings.add_session(ident)
    server.fail["sessions.delete"] = []
    deleted, error = talk.delete_all(account, settings, wait=lambda s: None)
    assert (deleted, error) == (3, "") and settings.sessions == []
    settings.add_session("sesn_01D")
    server.sessions["sesn_01D"] = None
    server.fail["sessions.delete"] = [ApiError(403)]
    deleted, error = talk.delete_all(account, settings, wait=lambda s: None)
    assert deleted == 0 and "isn't allowed" in error and settings.sessions == ["sesn_01D"]


def test_raising_the_budget_of_a_turn_that_had_ended_leaves_it_idle(made):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.cost = 201
            server.say("Done.")
            server.idle("budget_reached")

    server = Server(script)
    server.status = "idle"  # nothing was paused, so nothing resumes
    t = made(server)
    t.conversation.send("Small job")
    t.until(talk.BudgetReached)
    assert not t.of(talk.Idle)
    t.conversation.raise_budget()
    t.until(talk.Idle)


def test_delete_all_keeps_the_conversations_another_sign_in_made():
    server = Server()
    settings = Settings()
    settings._set("sessions", ["sesn_01Old"])  # as an older Flexus kept it: the ID alone
    settings.add_session("sesn_01Gone", "api_key")
    settings.add_session("sesn_01Other", "console")
    settings.add_session("sesn_01Env", "environment")
    assert settings.session_kinds == {"sesn_01Old": "", "sesn_01Gone": "api_key",
                                      "sesn_01Other": "console", "sesn_01Env": "environment"}
    account = Account(settings, keyring=FakeKeyring(KEY), client_factory=server.factory,
                      environ={})
    deleted, error = talk.delete_all(account, settings, wait=lambda s: None)
    assert deleted == 2  # those not there under this sign-in's kind, or of no known kind
    assert error == "2 were made with another sign-in. Sign in with it to delete them."
    assert settings.sessions == ["sesn_01Other", "sesn_01Env"]


def test_deleting_a_conversation_another_sign_in_made_keeps_it(made):
    server = Server(answers())
    t = made(server)
    t.conversation.send("Hello")
    t.until(talk.Idle)
    [ident] = server.sessions
    assert t.settings.session_kinds == {ident: "api_key"}
    t.account._keyring.stored.clear()
    t.account._environ["ANTHROPIC_API_KEY"] = "other"
    server.sessions.clear()  # this sign-in has no such session
    t.conversation.delete()
    assert t.until(talk.Deleted).error == talk.OTHER_SIGN_IN
    assert t.settings.sessions == [ident]


def test_calls_a_lost_stream_left_open_are_answered_before_the_next_message(made):
    def script(server, events):
        if events[0]["type"] == "user.message" and not server.done("lost"):
            server.calls.append(("lost", {}))
            server.call("describe_project")
            server.call("list_rows", table="nodes")
            server.idle("requires_action")

    server = Server(script)
    t = made(server)
    t.conversation.send("Look")
    first, second = t.until(talk.ToolCall), t.until(talk.ToolCall, 2)
    for stream in server.streams:
        stream.items.put(ApiError(401))
    assert t.until(talk.Failed).kind == "bad_key"
    t.until(talk.Idle)
    assert not t.conversation.waiting(first.call_id)
    t.conversation.answer(second.call_id, {"ok": True})  # too late: not sent
    t.conversation.send("Again")
    assert t.conversation.flush()
    results = server.results()
    assert {call: result[0] for call, result in results.items()} == {
        first.call_id: {"error": talk.LOST_CALL}, second.call_id: {"error": talk.LOST_CALL}}
    assert [e["type"] for e in server.sent[1:]] == [
        "user.custom_tool_result", "user.custom_tool_result", "user.message"]
    assert len(server.done("events.stream")) == 2  # it reads again
    assert len(t.of(talk.ToolCall)) == 2  # not asked for again


def test_a_result_that_could_not_be_sent_is_sent_before_the_next_message(made):
    def script(server, events):
        if events[0]["type"] == "user.message" and not server.done("lost"):
            server.calls.append(("lost", {}))
            server.call("describe_project")
            server.idle("requires_action")

    server = Server(script)
    t = made(server)
    t.conversation.send("Look")
    call = t.until(talk.ToolCall)
    server.fail["events.send"] = [ApiError(401)]
    t.conversation.answer(call.call_id, {"ok": True})
    t.until(talk.Idle)
    t.conversation.send("Again")
    assert t.conversation.flush()
    assert server.results()[call.call_id][0] == {"ok": True}
    assert server.sent[-1]["type"] == "user.message"

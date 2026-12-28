"""The conversation as the panel shows it: asking first, the steps, stop, the budget."""

from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic")

from assistant_fakes import KEY, FakeKeyring, Inbox, Server, money  # noqa: E402

from flexus.app import templates  # noqa: E402
from flexus.app.agent import Toolbox  # noqa: E402
from flexus.app.assistant import chat  # noqa: E402
from flexus.app.assistant.account import Account  # noqa: E402
from flexus.app.assistant.settings import Settings  # noqa: E402
from flexus.app.session import ProjectSession  # noqa: E402


class Panel:
    """A chat.Assistant on a real session and Toolbox, run on the test's thread."""

    def __init__(self, server, tmp_path, key=KEY):
        self.server, self.inbox = server, Inbox()
        self.session = ProjectSession(templates.EXAMPLES["Cantilever beam"]())
        self.box = Toolbox(self.session, workdir=tmp_path,
                           label=lambda t: f"Claude: {t[:1].lower()}{t[1:]}")
        self.settings = Settings()
        account = Account(self.settings, keyring=FakeKeyring(key),
                          client_factory=server.factory,
                          environ={"ANTHROPIC_CONFIG_DIR": str(tmp_path)})
        self.ran, self.cancelled = [], 0

        def conversations(**kwargs):
            from flexus.app.assistant.conversation import Conversation

            return Conversation(backoff=(0.01,), **kwargs)

        def cancel():
            self.cancelled += 1

        self.chat = chat.Assistant(account, self.settings, self.session, tools=self.box.tools,
                                   run_tool=self.run_tool, cancel_tools=cancel,
                                   post=self.inbox.post, conversations=conversations)

    def run_tool(self, name, arguments, done):
        self.ran.append(name)
        before, events = self.session.revision, []
        stop = self.session.subscribe(events.append)
        result = self.box.call(name, arguments)
        stop()
        done(chat.ToolOutcome(result, before, self.session.revision,
                              tuple(e.label for e in events if e.kind == "edited")))

    def until_state(self, state):
        self.inbox.until(lambda: self.chat.state == state)

    def items(self, kind):
        return [i for i in self.chat.items if isinstance(i, kind)]

    def steps(self):
        return [(s.kind, s.text) for box in self.items(chat.StepList) for s in box.steps]


def plan(*calls):
    """A script: Claude says its plan, makes ``calls`` one turn at a time, then finishes."""
    remaining = list(calls)

    def step(server):
        if remaining:
            name, arguments = remaining.pop(0)
            server.call(name, **arguments)
            server.idle("requires_action")
        else:
            server.cost = 42
            server.say("Done: see B1 and N2.")
            server.idle()

    def script(server, events):
        if events[0]["type"] == "user.message":
            server.say("I'll do it.")
            step(server)
        elif events[0]["type"] == "user.custom_tool_result" and len(events) == 1:
            step(server)

    return script


@pytest.fixture
def made(tmp_path):
    panels = []

    def make(server, **kwargs):
        panels.append(Panel(server, tmp_path, **kwargs))
        return panels[-1]

    yield make
    for panel in panels:
        panel.chat.close()


ADD = ("add_rows", {"table": "nodes", "rows": [{"x": 7}]})
DELETE = ("delete_rows", {"table": "members", "keys": [1]})


def test_a_whole_turn_with_a_question_allowed(made):
    panel = made(Server(plan(("describe_project", {}), ADD, DELETE)))
    nodes = len(panel.session.project.nodes)
    assert panel.chat.send("Change it", ["C:/w/a.dxf"])
    assert panel.chat.state == "working" and not panel.chat.send("again")
    panel.until_state("asking")
    [card] = panel.items(chat.Card)
    assert card.question.title == "Delete member B1?" and panel.ran == [
        "describe_project", "add_rows"]
    panel.chat.allow()
    panel.until_state("idle")
    assert panel.items(chat.You)[0].files == ["a.dxf"]
    assert [c.text for c in panel.items(chat.Claude)] == ["I'll do it.", "Done: see B1 and N2."]
    assert panel.steps() == [("look", "Looked at the project"), ("edit", "Added a node"),
                             ("edit", panel.steps()[2][1])]
    assert panel.steps()[2][1].startswith("Deleted member 1")
    assert not panel.items(chat.Card) and len(panel.items(chat.StepList)) == 1
    assert panel.chat.cost_text == "$0.42 of $2.00"
    assert panel.chat.model_name == "Claude Opus 5.5"
    step = panel.items(chat.StepList)[0].steps[1]
    assert panel.chat.undo_state(step) == "undo" and panel.chat.undo(step)
    assert len(panel.session.project.nodes) == nodes
    assert panel.chat.undo_state(step) == "undone"


def test_dont_allow_tells_claude_and_runs_nothing(made):
    server = Server(plan(("run_studies", {"studies": "all"})))
    panel = made(server)
    panel.chat.send("Run")
    panel.until_state("asking")
    panel.chat.deny()
    panel.until_state("idle")
    assert panel.ran == []
    assert panel.steps() == [("refused", "The user didn't allow this.")]
    [(result, is_error, _)] = server.results().values()
    assert result == {"error": "The user didn't allow this."} and is_error


def test_with_asking_off_nothing_is_asked(made):
    panel = made(Server(plan(DELETE)))
    panel.settings.ask_delete = False
    panel.chat.send("Delete it")
    panel.until_state("idle")
    assert panel.ran == ["delete_rows"] and not panel.items(chat.Card)


def test_stop_while_asking(made):
    server = Server(plan(DELETE))
    panel = made(server)
    panel.chat.send("Delete it")
    panel.until_state("asking")
    panel.chat.stop()
    assert panel.chat.state == "idle" and not panel.items(chat.Card) and panel.cancelled
    panel.chat.conversation.flush()
    panel.inbox.drain()
    assert panel.ran == [] and panel.chat.state == "idle"
    assert [e["type"] for e in server.sent][-2:] == ["user.custom_tool_result", "user.interrupt"]
    panel.chat.allow()  # the card has gone
    assert panel.ran == []


def test_the_budget_card_raise_and_end_here(made):
    def script(server, events):
        if events[0]["type"] == "user.message":
            server.cost = 201
            server.emit("session.usage", usage=NS(list_cost=money(201)),
                        budget=NS(max_list_cost=money(200)))
            server.idle("budget_reached")

    panel = made(Server(script))
    panel.chat.send("Big")
    panel.until_state("budget")
    [card] = panel.items(chat.BudgetCard)
    assert (card.spent, card.cap, card.raise_to) == (201, 200, 400)
    assert panel.chat.over_budget and not panel.chat.can_send
    panel.chat.raise_budget()
    assert panel.chat.state == "working" and not panel.items(chat.BudgetCard)
    panel.inbox.until(lambda: panel.chat.cap == 400)
    assert panel.chat.cost_text == "$2.01 of $4.00"

    panel = made(Server(script))
    panel.chat.send("Big")
    panel.until_state("budget")
    panel.chat.end_here()
    assert panel.chat.state == "ended" and not panel.chat.send("more")
    assert not panel.server.done("sessions.update") and not panel.server.done("sessions.delete")
    panel.chat.delete()  # it can still be deleted
    panel.inbox.until(lambda: not panel.chat.items)
    assert panel.server.deleted
    panel.chat.new_conversation()
    assert panel.chat.state == "idle" and panel.chat.items == []


def test_delete_starts_afresh(made):
    server = Server(plan())
    panel = made(server)
    panel.chat.send("Hi")
    panel.until_state("idle")
    panel.chat.delete()
    panel.inbox.until(lambda: not panel.chat.items)
    assert server.deleted and panel.settings.sessions == []


def test_not_signed_in_says_so(made):
    panel = made(Server(), key=None)
    assert not panel.chat.send("Hi")
    [notice] = panel.items(chat.Notice)
    assert notice.kind == "signed_out" and not panel.server.calls

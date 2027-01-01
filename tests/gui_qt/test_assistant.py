"""The Assistant panel, its dialogs and its Settings page, in the window: a fake Claude
(tests/assistant_fakes.py) behind the real conversation and tools. Nothing calls the network,
runs ant or reads the user's account."""

import threading
from types import SimpleNamespace as NS

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

pytest.importorskip("anthropic")

from assistant_fakes import KEY, ApiError, FakeKeyring, Server, money  # noqa: E402

from flexus.app.assistant import chat  # noqa: E402
from flexus.app.assistant.account import NO_EXTRA, Account  # noqa: E402
from flexus.app.assistant.conversation import Conversation, Text  # noqa: E402
from flexus.app.assistant.errors import CANCELLED, AssistantError  # noqa: E402
from flexus.app.assistant.ownant import RELEASES  # noqa: E402
from flexus.gui.qt import assistantpanel as panels  # noqa: E402
from flexus.gui.qt.assistant_page import SIGNED_IN, AssistantPage  # noqa: E402
from flexus.gui.qt.assistantask import KeyDialog, missing_ant  # noqa: E402
from flexus.gui.qt.chrome import restyle_all  # noqa: E402
from flexus.gui.qt.settings import SettingsDialog  # noqa: E402
from flexus.gui.qt.studycard import advance  # noqa: E402
from flexus.gui.qt.window import ASSISTANT_WIDTH, PROPERTIES_WIDTH  # noqa: E402
from flexus.gui.qt.window import WAIT as WAIT_STATUS  # noqa: E402

WAIT = 10_000


def use(window, tmp_path, server=None, key=KEY, **account):
    """Give the window's Assistant a fake account and Claude; the server and the keyring."""
    server = server or Server()
    keyring = FakeKeyring(key)
    account.setdefault("which", lambda _name: None)
    account.setdefault("own_ant", NS(release=None, find=lambda: None))
    window.assistant.account = Account(
        window.assistant.settings, keyring=keyring, client_factory=server.factory,
        environ={"ANTHROPIC_CONFIG_DIR": str(tmp_path / "anthropic")}, **account)
    window.assistant.conversations = lambda **kwargs: Conversation(backoff=(0.01,), **kwargs)
    return server, keyring


@pytest.fixture
def wide(window):
    """The window at the mockups' size."""
    window.setMinimumSize(0, 0)
    window.resize(1440, 868)
    window.reset_layout()
    window.new_example("Footbridge 36 m")
    QApplication.processEvents()
    return window


def opened(window):
    window.show_assistant()
    QApplication.processEvents()
    return window.assistant_panel


def say(panel, text):
    panel.composer.edit.setPlainText(text)
    panel.composer.send_button.click()


def until(qtbot, window, state):
    qtbot.waitUntil(lambda: window.assistant.engine.state == state, timeout=WAIT)
    QApplication.processEvents()


def blocks(panel, kind):
    return [block for _item, block in panel.conversation.blocks.values()
            if isinstance(block, kind)]


def turns(*calls, last="Done: see B1 and N2.", cost=42):
    """A script: Claude says its plan, makes ``calls`` a turn at a time, then finishes."""
    remaining = list(calls)

    def step(server):
        if remaining:
            name, arguments = remaining.pop(0)
            server.call(name, **arguments)
            server.idle("requires_action")
        else:
            server.cost = cost
            server.emit("session.usage", usage=NS(list_cost=money(cost)),
                        budget=NS(max_list_cost=money(200)))
            server.say(last)
            server.idle()

    def script(server, events):
        if events[0]["type"] == "user.message":
            server.say("I'll do it.")
            step(server)
        elif events[0]["type"] == "user.custom_tool_result" and len(events) == 1:
            step(server)

    return script


# ---- the tabs and the way in --------------------------------------------------------------------

def test_the_right_cards_tabs_each_keep_their_width(wide, tmp_path):
    use(wide, tmp_path)
    header = wide.right_header
    assert [header.tabs.tabText(i) for i in range(2)] == ["Properties", "Assistant"]
    assert wide.properties.width() == PROPERTIES_WIDTH and not header.new_button.isVisible()
    header.tabs.setCurrentIndex(1)
    QApplication.processEvents()
    assert wide.properties.width() == ASSISTANT_WIDTH
    assert wide.assistant_panel.isVisible() and header.new_button.isVisible()
    header.tabs.setCurrentIndex(0)
    QApplication.processEvents()
    assert wide.properties.width() == PROPERTIES_WIDTH and not header.new_button.isVisible()
    wide.show_assistant()
    wide.add_part("node")  # its New form is in Properties
    assert header.tabs.currentIndex() == 0 and wide.properties_panel.isVisible()
    wide.show_panel("properties", False)  # View ▸ Panels hid the card
    wide.show_assistant()
    QApplication.processEvents()
    assert wide.properties.isVisible() and wide.properties.width() == ASSISTANT_WIDTH


def test_nothing_of_the_account_is_read_until_the_assistant_shows(open_window, monkeypatch):
    from flexus.app.assistant import account

    from .null_viewport import NullViewport

    def fail():
        raise AssertionError("the credential store was read")

    monkeypatch.setattr(account, "_keyring", fail)
    window = open_window(NullViewport)
    assert not window.assistant_panel.isVisible()


def test_signed_out_it_shows_the_way_in(wide, tmp_path, dialogs):
    server, _keyring = use(wide, tmp_path, key=None)
    panel = opened(wide)
    assert panel.start_area.isVisible() and not panel.composer.isVisible()
    assert not wide.right_header.new_button.isVisible()
    start = panel.start
    assert start.sign_in.text() == panels.SIGN_IN and start.use_key.text() == panels.USE_KEY
    assert start.sign_in.width() == start.use_key.width() == start.width() - 32
    assert not server.calls
    dialogs.answers.append(("settings", None))
    start.link.click()
    assert dialogs.sections == ["AI agents"]


def test_without_ant_signing_in_offers_a_key(wide, qtbot, tmp_path, dialogs):
    use(wide, tmp_path, key=None)
    panel = opened(wide)
    dialogs.answers += [("no_ant", "key"), ("api_key", False)]
    panel.start.sign_in.click()
    qtbot.waitUntil(lambda: not dialogs.answers, timeout=WAIT)
    [(_, why, size)] = [asked for asked in dialogs.asked if asked[0] == "no_ant_said"]
    assert "isn't on this computer" in why and size is None


class Running:
    """ant auth login while it waits for the browser."""

    returncode = None
    stdin = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode


class Download:
    """Flexus's own copy of ant, a third of which is here until ``go_on`` is set."""

    release = NS(size=12_291_921)

    def __init__(self):
        self.kept, self.go_on = None, threading.Event()

    def find(self):
        return self.kept

    def get(self, cancelled, tell):
        tell(4_100_000, self.release.size)
        while not self.go_on.wait(0.01):
            if cancelled.is_set():
                raise AssistantError("cancelled", CANCELLED)
        self.kept = "C:/Flexus/ant.exe"


def test_ant_is_installed_if_the_person_says_so_and_the_sign_in_goes_on(wide, qtbot, tmp_path,
                                                                        dialogs):
    own, process, ran = Download(), Running(), []
    use(wide, tmp_path, key=None, own_ant=own,
        popen=lambda command, **_: ran.append(command) or process)
    control, panel = wide.assistant, opened(wide)
    dialogs.answers.append(("no_ant", "install"))
    panel.start.sign_in.click()
    qtbot.waitUntil(lambda: control.waiting == "Installing ant: 4 of 12 MB.", timeout=WAIT)
    [(_, _why, size)] = [asked for asked in dialogs.asked if asked[0] == "no_ant_said"]
    assert size == own.release.size
    # The panel says so, with the way to stop it.
    assert panel.start.sign_in.text() == panels.CANCEL_SIGN_IN
    assert "waiting" in panel.start.parts and "4 of 12" in panel.start.accessibleDescription()

    own.go_on.set()
    qtbot.waitUntil(lambda: "browser" in control.waiting and len(ran) == 1, timeout=WAIT)
    assert ran == [["C:/Flexus/ant.exe", "auth", "login"]]
    for part in ("configs", "credentials"):
        (tmp_path / "anthropic" / part).mkdir(parents=True)
        (tmp_path / "anthropic" / part / "default.json").write_text("{}")
    process.returncode = 0
    qtbot.waitUntil(lambda: not control.signing_in, timeout=WAIT)
    assert control.credential == "console" and control.waiting == control.sign_in_error == ""


def test_the_install_can_be_cancelled(wide, qtbot, tmp_path, dialogs):
    own = Download()
    use(wide, tmp_path, key=None, own_ant=own)
    control, panel = wide.assistant, opened(wide)
    dialogs.answers.append(("no_ant", "install"))
    panel.start.sign_in.click()
    qtbot.waitUntil(lambda: "4 of 12" in control.waiting, timeout=WAIT)
    panel.start.sign_in.click()
    qtbot.waitUntil(lambda: not control.signing_in, timeout=WAIT)
    assert own.kept is None and control.waiting == control.sign_in_error == ""
    assert panel.start.sign_in.text() == panels.SIGN_IN


@pytest.mark.parametrize("size, clicked, answer", [
    (12_291_921, "Install and sign in", "install"), (12_291_921, "Use an API key…", "key"),
    (12_291_921, "Cancel", None), (None, "Get ant", None), (None, "Use an API key…", "key")])
def test_the_box_about_ant(qapp, monkeypatch, modal_boxes, size, clicked, answer):
    def button(box):
        return next(b for b in box.buttons() if b.text().replace("&", "") == clicked)

    opened = []
    monkeypatch.setattr(QMessageBox, "clickedButton", button)
    monkeypatch.setattr("flexus.gui.qt.assistantask.QDesktopServices.openUrl", opened.append)
    modal_boxes.answers.append(0)
    assert missing_ant(None, "There is no ant.", size) == answer
    [(_, title, text)] = modal_boxes.shown
    assert title == "Sign in with Claude Console" and text.startswith("There is no ant.\n\n")
    assert ("downloads 12 MB" in text) is bool(size)
    urls = [url.toString() for url in opened]
    assert urls == ([RELEASES] if clicked == "Get ant" else [])


def test_a_sign_in_that_fails_says_so_and_can_be_cancelled(wide, qtbot, tmp_path):
    process = Running()
    use(wide, tmp_path, key=None, which=lambda _name: "ant",
        run=lambda *a, **k: NS(stdout="ant 1.0", stderr=""), popen=lambda *a, **k: process)
    panel = opened(wide)
    panel.start.sign_in.click()
    assert panel.start.sign_in.text() == panels.CANCEL_SIGN_IN
    assert not panel.start.use_key.isEnabled()
    panel.start.sign_in.click()
    qtbot.waitUntil(lambda: not wide.assistant.signing_in, timeout=WAIT)
    assert wide.assistant.sign_in_error == "" and process.returncode == 1

    process.returncode = None
    panel.start.sign_in.click()
    process.returncode = 3
    qtbot.waitUntil(lambda: not wide.assistant.signing_in, timeout=WAIT)
    assert "didn't finish" in wide.assistant.sign_in_error
    assert "didn't finish" in panel.start.accessibleDescription()


def test_without_the_extra_it_says_what_to_install(wide, tmp_path, monkeypatch):
    use(wide, tmp_path)
    monkeypatch.setattr(wide.assistant, "available", lambda: False)
    panel = opened(wide)
    assert panel.start_area.isVisible() and not panel.start.sign_in.isVisible()
    assert panel.start.accessibleDescription() == NO_EXTRA


def test_the_key_dialog_saves_a_key_and_shows_none_of_it(wide, qtbot, tmp_path, dialogs):
    server, keyring = use(wide, tmp_path, key=None)
    panel = opened(wide)
    seen = {}

    def ask(control):
        dialog = KeyDialog(control, wide)
        dialog.show()
        QApplication.processEvents()
        assert dialog.windowTitle() == "Use an API key" and not dialog.save_button.isEnabled()
        assert dialog.field.echoMode() == dialog.field.EchoMode.Password
        dialog.field.setText(KEY)  # pasted whole: its start stands before the box
        assert dialog.field.text() == KEY[len("sk-ant-"):]
        dialog.save_button.click()
        qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted
                        and not dialog.isVisible(), timeout=WAIT)
        seen["left"] = dialog.field.text()
        return True

    dialogs.answers.append(("api_key", ask))
    panel.start.use_key.click()
    assert keyring.stored == {("Flexus", "Anthropic API key"): KEY} and seen["left"] == ""
    assert server.done("models.list")
    qtbot.waitUntil(panel.composer.isVisible, timeout=WAIT)
    assert not panel.start_area.isVisible()


def test_the_key_dialog_keeps_a_refused_key_to_try_again(wide, qtbot, tmp_path):
    from assistant_fakes import ApiError

    server, keyring = use(wide, tmp_path, key=None)
    server.fail["models.list"] = [ApiError(401)]
    dialog = KeyDialog(wide.assistant, wide)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.field.setText("abcdefghijkl")
    dialog.save()
    qtbot.waitUntil(lambda: dialog.field.isEnabled(), timeout=WAIT)
    assert "didn't accept the API key" in dialog.note and dialog.isVisible()
    assert keyring.stored == {}
    dialog.reject()
    assert dialog.field.text() == ""


# ---- a conversation --------------------------------------------------------------------------

def test_a_conversation_end_to_end(wide, qtbot, tmp_path, dialogs):
    delete = ("delete_rows", {"table": "members", "keys": [1]})
    server, _ = use(wide, tmp_path, Server(turns(
        ("describe_project", {}),
        ("add_rows", {"table": "nodes", "rows": [{"x": 7, "z": 40}]}),
        delete,
        ("delete_rows", {"table": "members", "keys": [2]}),
        ("run_studies", {"studies": "all"}))))
    nodes, members = len(wide.session.project.nodes), len(wide.session.project.members)
    panel = opened(wide)
    composer = panel.composer
    assert composer.send_button.mode == "send" and not composer.send_button.isEnabled()
    dialogs.answers += [("attach_files", ["C:/w/elevation.dxf", "C:/w/sections.xlsx"]),
                        ("attach_folder", "C:/w/drawings")]
    menu = composer.attach_menu()
    assert [a.text() for a in menu.actions()] == ["Attach files…", "Attach a folder…"]
    for action in menu.actions():
        action.trigger()
    assert [chip.name for chip in composer.chips] == [
        "elevation.dxf", "sections.xlsx", "drawings"]
    composer.chips[2].click()  # taken off
    assert [chip.name for chip in composer.chips] == ["elevation.dxf", "sections.xlsx"]

    say(panel, "Build it")
    assert composer.edit.toPlainText() == "" and composer.chips == []
    until(qtbot, wide, "asking")
    [you] = blocks(panel, panels.YouBlock)
    assert you.item.files == ["elevation.dxf", "sections.xlsx"]
    [card] = blocks(panel, panels.CardBlock)
    assert (card.title, card.yes.text(), card.no.text()) == (
        "Delete member B1?", "Delete", "Don't allow")
    assert composer.placeholder == panels.ANSWER and not composer.edit.isVisible()
    assert not composer.attach_button.isEnabled() and composer.send_button.mode == "stop"
    card.yes.click()
    until(qtbot, wide, "asking")  # the second delete
    [card] = blocks(panel, panels.CardBlock)
    assert card.title == "Delete member B2?"
    card.no.click()
    until(qtbot, wide, "asking")  # the run
    [card] = blocks(panel, panels.CardBlock)
    assert card.yes.text() == "Run"
    card.yes.click()
    until(qtbot, wide, "idle")
    assert len(wide.session.project.members) == members - 1

    [steps] = blocks(panel, panels.StepsBlock)
    said = [(step.kind, step.text) for step in steps.item.steps]
    assert said[0] == ("look", "Looked at the project") and said[1] == ("edit", "Added a node")
    assert said[3] == ("refused", "The user didn't allow this.")
    ran = steps.item.steps[-1]
    assert ran.kind == "run" and ran.detail.startswith("you allowed · ")
    assert [b.item.text for b in blocks(panel, panels.ClaudeBlock)] == [
        "I'll do it.", "Done: see B1 and N2."]
    assert panel.composer.control.engine.cost_text == "$0.42 of $2.00"
    assert composer.send_button.mode == "send" and composer.edit.isVisible()

    # B1 was deleted, so only N2 is a link; it selects the node, as the tree does.
    last = blocks(panel, panels.ClaudeBlock)[-1]
    assert [link.text() for link in last.links] == ["N2"]
    last.links[0].click()
    assert wide.selection == ("node", 2) and wide.right_header.tabs.currentIndex() == 1
    assert wide.selected.text() == "1 node selected"

    # Undo on the node's step takes it, and what came after, back.
    assert steps.undos[1].text() == "Undo"
    steps.undos[1].click()
    QApplication.processEvents()
    assert len(wide.session.project.nodes) == nodes
    assert len(wide.session.project.members) == members
    assert steps.undos[1].text() == "Undone" and not steps.undos[1].isEnabled()
    wide.redo()
    qtbot.waitUntil(lambda: steps.undos[1].text() == "Undo", timeout=WAIT)
    texts = [e.text for e in wide.event_log.entries]
    assert any(text.startswith("Claude: add a node") for text in texts)
    assert server.done("sessions.create")


def test_stop_while_claude_works_and_shift_enter(wide, qtbot, tmp_path):
    server, _ = use(wide, tmp_path, Server())  # which never answers
    panel = opened(wide)
    edit = panel.composer.edit
    edit.setFocus()
    qtbot.keyClicks(edit, "one")
    qtbot.keyClick(edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClicks(edit, "two")
    assert edit.toPlainText() == "one\ntwo"
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    until(qtbot, wide, "working")
    assert panel.composer.send_button.mode == "stop" and edit.isEnabled()
    qtbot.keyClicks(edit, "next")  # it can be typed while Claude works
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    assert edit.toPlainText() == "next" and len(wide.assistant.engine.items) == 1
    panel.composer.send_button.click()
    assert wide.assistant.engine.state == "idle"
    assert panel.composer.send_button.mode == "send"
    wide.assistant.engine.conversation.flush()
    assert "user.interrupt" in [event["type"] for event in server.sent]


def test_files_dropped_on_the_composer_are_attached(wide, tmp_path):
    use(wide, tmp_path)
    composer = opened(wide).composer
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "frame.dxf"))])
    drop = QDropEvent(QPoint(20, 20), Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    composer.dropEvent(drop)  # as Qt calls it
    assert [chip.name for chip in composer.chips] == ["frame.dxf"]
    composer.edit.insertFromMimeData(mime)  # once only, and not written in
    assert len(composer.chips) == 1 and composer.edit.toPlainText() == ""


def over_budget(server, events):
    if events[0]["type"] == "user.message":
        server.cost = 201
        server.emit("session.usage", usage=NS(list_cost=money(201)),
                    budget=NS(max_list_cost=money(200)))
        server.idle("budget_reached")


def test_the_budget_card_raises_or_ends(wide, qtbot, tmp_path):
    server, _ = use(wide, tmp_path, Server(over_budget))
    panel = opened(wide)
    say(panel, "Big")
    until(qtbot, wide, "budget")
    [card] = blocks(panel, panels.CardBlock)
    assert card.budget and card.title == "This conversation reached its $2.00 budget"
    assert (card.yes.text(), card.no.text()) == ("Raise to $4.00", "End here")
    assert panel.composer.placeholder == panels.RAISE and wide.assistant.engine.over_budget
    card.yes.click()
    qtbot.waitUntil(lambda: wide.assistant.engine.cap == 400, timeout=WAIT)
    assert server.done("sessions.update") and not blocks(panel, panels.CardBlock)

    wide.right_header.new_button.click()
    QApplication.processEvents()
    assert not panel.conversation.blocks and wide.assistant.engine.state == "idle"
    say(panel, "Big again")
    until(qtbot, wide, "budget")
    [card] = blocks(panel, panels.CardBlock)
    card.no.click()
    until(qtbot, wide, "ended")
    composer = panel.composer
    assert composer.again.isVisible() and not composer.send_button.isVisible()
    composer.again.click()
    assert wide.assistant.engine.state == "idle" and composer.send_button.isVisible()


def test_more_deletes_the_conversation_and_opens_settings(wide, qtbot, tmp_path, dialogs):
    server, _ = use(wide, tmp_path, Server(turns()))
    panel = opened(wide)
    delete, settings = panel.more_menu().actions()
    assert (delete.text(), settings.text()) == (
        "Delete this conversation…", "Assistant settings…")
    assert not delete.isEnabled()
    say(panel, "Hi")
    until(qtbot, wide, "idle")
    dialogs.answers.append(("confirm", False))
    panel.more_menu().actions()[0].trigger()
    assert not server.deleted
    dialogs.answers.append(("confirm", True))
    panel.more_menu().actions()[0].trigger()
    qtbot.waitUntil(lambda: not wide.assistant.engine.items, timeout=WAIT)
    assert server.deleted and wide.assistant.settings.sessions == []
    dialogs.answers.append(("settings", None))
    panel.more_menu().actions()[1].trigger()
    assert dialogs.sections == ["Assistant"]


def test_the_conversation_stays_at_its_end_unless_scrolled_up(wide, qtbot, tmp_path):
    use(wide, tmp_path, Server(turns(last="Line.\n" * 60)))
    panel = opened(wide)
    say(panel, "Hi")
    until(qtbot, wide, "idle")
    bar = panel.conversation.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    panel.conversation.bar.triggerAction(panel.conversation.bar.SliderAction.SliderToMinimum)
    QApplication.processEvents()
    assert bar.value() == 0 and not panel.conversation.follow
    wide.assistant.changed.emit()
    assert bar.value() == 0


def test_search_finds_show_assistant_and_new_conversation(wide, tmp_path):
    use(wide, tmp_path)
    commands = {command.name if hasattr(command, "name") else command.label
                for command in wide._search_commands()}
    assert {"Show Assistant", "New conversation"} <= commands
    wide.assistant_action.trigger()
    assert wide.assistant_panel.isVisible()


def test_the_link_and_the_panel_take_turns(wide, qtbot, tmp_path):
    use(wide, tmp_path, Server(turns(("add_rows", {"table": "nodes", "rows": [{"x": 3}]}))))
    order = []
    other = wide.window_tools.caller("Claude Code")
    panel = opened(wide)
    assert wide.assistant.caller.tools is other.tools  # one queue for both
    say(panel, "Add a node")
    other.submit("add_rows", {"table": "nodes", "rows": [{"x": 4}]},
                 lambda outcome: order.append(outcome.labels[0]))
    until(qtbot, wide, "idle")
    qtbot.waitUntil(lambda: bool(order), timeout=WAIT)
    texts = [e.text for e in wide.event_log.entries]
    assert order[0].startswith("Claude Code: ") and any(t.startswith("Claude: add") for t in texts)


def test_closing_the_window_ends_the_conversation(wide, qtbot, tmp_path, dialogs):
    use(wide, tmp_path, Server())
    panel = opened(wide)
    say(panel, "Hi")
    until(qtbot, wide, "working")
    conversation = wide.assistant.engine.conversation
    wide.assistant.close()
    conversation.join()
    assert wide.assistant.caller.dropped


# ---- Settings ▸ Assistant --------------------------------------------------------------------

def settings_dialog(window, qtbot):
    window.units_choice.begin()
    window.agent_link.access.begin()
    window.assistant.begin()
    dialog = SettingsDialog(window.appearance, window, window.units_choice, "Assistant",
                            window.agent_link, window.assistant)
    restyle_all(dialog, window.look)
    qtbot.addWidget(dialog)
    dialog.show()
    QApplication.processEvents()
    return dialog


def test_the_settings_page_keeps_with_ok_and_drops_with_cancel(wide, qtbot, tmp_path):
    use(wide, tmp_path)
    dialog = settings_dialog(wide, qtbot)
    assert [item.text() for item in dialog.nav.items] == [
        "Appearance", "Units", "Assistant", "AI agents"]
    page = dialog.page
    assert isinstance(page, AssistantPage) and page.model.currentText() == "Claude Opus 5.5"
    assert page.budget.text() == "2.00" and page.ask_run.isChecked()

    def change():
        page.model.setCurrentIndex(1)
        page.budget.setText("")
        qtbot.keyClicks(page.budget, "500")  # held to the most
        page.ask_run.click()
        page.ask_delete.click()

    change()
    dialog.reject()
    kept = wide.assistant.settings
    assert (kept.model, kept.budget_cents, kept.ask_run, kept.ask_delete) == (
        "claude-opus-5-5", 200, True, True)
    dialog = settings_dialog(wide, qtbot)
    page = dialog.page
    change()
    opened(wide)
    wide.assistant.engine  # noqa: B018 (made, with no conversation yet)
    dialog.accept()
    assert wide.assistant.engine.cost_text == "$0.00 of $100.00"
    assert (kept.model, kept.budget_cents, kept.ask_run, kept.ask_delete) == (
        "claude-sonnet-5-5", 10_000, False, False)
    dialog = settings_dialog(wide, qtbot)
    assert dialog.page.budget.text() == "100.00"
    dialog.reset_button.click()
    assert dialog.page.budget.text() == "2.00" and dialog.page.ask_run.isChecked()
    dialog.reject()


def test_signing_out_and_deleting_all_act_at_once(wide, qtbot, tmp_path, dialogs):
    server, keyring = use(wide, tmp_path, Server(turns()))
    panel = opened(wide)
    say(panel, "Hi")
    until(qtbot, wide, "idle")
    dialog = settings_dialog(wide, qtbot)
    page = dialog.page
    assert page.sign_out.isVisible()
    dialogs.answers.append(("confirm", False))
    page.delete_all.click()
    assert not server.deleted
    dialogs.answers.append(("confirm", True))
    page.delete_all.click()
    qtbot.waitUntil(lambda: not wide.assistant.deleting, timeout=WAIT)
    assert server.deleted and wide.assistant.deleted_note == "Deleted 1 conversation."
    assert wide.assistant.engine.items == []
    page.sign_out.click()
    assert keyring.stored == {} and not page.sign_out.isVisible()
    dialog.reject()
    assert keyring.stored == {}
    assert panel.start_area.isVisible()


def test_the_conversations_cards_are_the_engines(wide, qtbot, tmp_path):
    use(wide, tmp_path)
    panel = opened(wide)
    engine = wide.assistant.engine
    engine.items.append(chat.Notice("Claude is busy.", "busy"))
    engine.status = "Reconnecting…"
    wide.assistant.changed.emit()
    assert [b.text for b in blocks(panel, panels.NoticeBlock)] == [
        "Claude is busy.", "Reconnecting…"]


def test_text_that_streams_lays_out_only_the_block_that_grows(wide, qtbot, tmp_path,
                                                              monkeypatch):
    server, _keyring = use(wide, tmp_path)
    server.script = lambda server, events: None  # Claude is still working
    panel = opened(wide)
    say(panel, "Go on")
    engine = wide.assistant.engine
    qtbot.waitUntil(lambda: bool(server.done("events.send")), timeout=WAIT)
    long = "I'll check B1 and N2 against the Ultimate load case, then report. " * 8
    source = engine.conversation
    for number in range(60):
        engine.handle(Text(f"old{number}", long, True), source)
    engine.handle(Text("new", "Growing", False), source)
    QApplication.processEvents()
    wrapped = []
    real = panels.wrap
    monkeypatch.setattr(panels, "wrap", lambda look, runs, *a, **k: (
        wrapped.append(runs), real(look, runs, *a, **k))[1])
    for number in range(20):
        engine.handle(Text("new", "Growing " + "word " * number, False), source)
    assert not wrapped  # waits for the timer
    qtbot.waitUntil(lambda: bool(wrapped), timeout=WAIT)
    qtbot.wait(120)
    assert len(wrapped) == 1
    block = panel.conversation.block(engine.items[-1])
    assert block.accessibleName() == "Claude: Growing " + "word " * 19
    bar = panel.conversation.verticalScrollBar()
    assert bar.value() == bar.maximum()


@pytest.mark.parametrize("escape", [False, True])
def test_the_key_dialog_closed_during_the_check_ignores_its_answer(wide, qtbot, tmp_path,
                                                                   escape):
    server, keyring = use(wide, tmp_path, key=None)
    checking, go = threading.Event(), threading.Event()

    def models(**_kwargs):
        checking.set()
        assert go.wait(10)
        return []

    server.client.models.list = models
    control = wide.assistant
    dialog = KeyDialog(control, wide)
    dialog.show()
    dialog.field.setText(KEY.removeprefix("sk-ant-"))
    dialog.save()
    assert checking.wait(10)
    task = dialog.task
    if escape:
        qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        dialog.cancel_button.click()
    assert task.cancelled.is_set()
    dialog.deleteLater()  # as Dialogs.api_key does after exec()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    with qtbot.capture_exceptions() as raised:
        go.set()
        task.thread.join(10)
        qtbot.wait(100)
    assert not raised and keyring.stored == {}


def test_a_key_saved_just_before_cancel_stays_and_shows(wide, qtbot, tmp_path):
    _server, keyring = use(wide, tmp_path, key=None)
    control = wide.assistant
    assert control.credential is None
    dialog = KeyDialog(control, wide)
    dialog.field.setText(KEY.removeprefix("sk-ant-"))
    dialog.save()
    task = dialog.task
    task.thread.join(10)  # stored, its answer still posted
    dialog.reject()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    with qtbot.capture_exceptions() as raised:
        qtbot.waitUntil(lambda: control.credential == "api_key", timeout=WAIT)
    assert not raised and keyring.stored


def test_a_steps_undo_waits_for_a_running_analysis_as_ctrl_z_does(wide, qtbot, tmp_path,
                                                                  monkeypatch):
    server, _keyring = use(wide, tmp_path)
    server.script = turns(("add_rows", {"table": "nodes", "rows": [{"x": 1, "y": 2, "z": 3}]}))
    panel = opened(wide)
    nodes = len(wide.session.project.nodes)
    say(panel, "Add a node")
    until(qtbot, wide, "idle")
    [steps] = blocks(panel, panels.StepsBlock)
    [link] = steps.undos.values()
    said = []
    monkeypatch.setattr(wide, "status", lambda text, *a: said.append(text))
    monkeypatch.setattr(type(wide.jobs), "running", property(lambda _jobs: True))
    link.click()
    assert said == [WAIT_STATUS] and len(wide.session.project.nodes) == nodes + 1
    assert link.text() == panels.UNDO and not steps.item.steps[0].undone
    monkeypatch.undo()
    link.click()
    assert len(wide.session.project.nodes) == nodes and steps.item.steps[0].undone


def test_a_study_removed_while_it_runs_didnt_run(wide, tmp_path, monkeypatch):
    session = wide.session
    sid = next(iter(session.project.studies))
    caller = wide.window_tools.caller("Claude")

    def vanish(ids):
        session.edit("Delete the study", lambda project: project.studies.pop(sid))

    monkeypatch.setattr(wide, "_run", vanish)
    outcomes = []
    caller.submit("run_studies", {"studies": [sid]}, outcomes.append, later=False)
    [listed] = outcomes[0].result["studies"]
    assert listed["state"] == "Didn't run" and "removed" in listed["note"]


@pytest.mark.parametrize("credential, shown", [
    ("console", {"sign_in": "Sign in again", "sign_out": "Sign out"}),
    ("api_key", {"use_key": "Use another key…", "sign_out": "Sign out"}),
    ("environment", {"use_key": "Use an API key…"}),
    (None, {"sign_in": "Sign in with Claude Console", "use_key": "Use an API key…"})])
def test_the_account_row_offers_the_way_on(wide, qtbot, tmp_path, dialogs, credential, shown):
    use(wide, tmp_path, key=KEY if credential == "api_key" else None)
    control = wide.assistant
    if credential == "environment":
        control.account._environ["ANTHROPIC_API_KEY"] = "bad"
    if credential == "console":
        for part in ("configs", "credentials"):
            (tmp_path / "anthropic" / part).mkdir(parents=True)
            (tmp_path / "anthropic" / part / "default.json").write_text("{}")
    control.begin()
    dialog = SettingsDialog(wide.appearance, wide, wide.units_choice, "Assistant",
                            wide.agent_link, control)
    qtbot.addWidget(dialog)
    dialog.show()
    QApplication.processEvents()
    page = dialog.page
    assert control.credential == credential
    buttons = {name: getattr(page, name) for name in ("sign_in", "use_key", "sign_out")}
    assert {name: b.text() for name, b in buttons.items() if b.isVisible()} == shown
    # At the row's right, one after the other, clear of the words.
    rects = [buttons[name].geometry() for name in shown]
    assert abs(page.parts[list(shown)[-1]].right() - 930) < 0.01
    assert all(a.right() < b.left() for a, b in zip(rects, rects[1:], strict=False))
    who = page.parts["who"].x() + advance(page.look, SIGNED_IN[credential],
                                          page.look.px("fs"), 600)
    assert who < page.parts[next(iter(shown))].left()
    if credential == "environment":
        assert "takes priority" in " ".join(line for line, _at in page.parts["billed"])
    if "use_key" in shown:
        dialogs.answers.append(("api_key", False))
        page.use_key.click()
    if credential == "console":
        page.sign_in.click()  # no ant here
        dialogs.answers.append(("no_ant", None))
        qtbot.waitUntil(lambda: not dialogs.answers and not control.signing_in, timeout=WAIT)
    dialog.reject()


@pytest.mark.parametrize("status, linked", [(401, True), (402, True), (500, False)])
def test_an_account_error_links_to_the_settings(wide, qtbot, tmp_path, dialogs, status,
                                                linked):
    server, _keyring = use(wide, tmp_path)
    server.fail["sessions.create"] = [ApiError(status)]
    panel = opened(wide)
    say(panel, "Hello")
    until(qtbot, wide, "idle")
    [notice] = blocks(panel, panels.NoticeBlock)
    assert (notice.link is not None) == linked
    if linked:
        assert notice.link.isVisible() and notice.link.text() == "Open Settings ▸ Assistant"
        dialogs.answers.append(("settings", None))
        notice.link.click()
        assert dialogs.sections == ["Assistant"]

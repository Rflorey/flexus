"""The window's end of the Assistant: the account, the settings and the conversation
(flexus.app.assistant), which the panel (flexus.gui.qt.assistantpanel) shows and Settings ▸
Assistant (flexus.gui.qt.assistant_page) changes. Claude's calls run through the window's
tool server (flexus.gui.qt.windowtools) as "Claude".

Nothing is read from the credential store, and no conversation is made, until the panel or
the settings page is first shown. What waits on the network runs in a thread of its own
(account.start, and the conversation's), which comes back to the window's thread through
post(). The logs name what happened, never a key, an ID or a word of a conversation.
"""

from __future__ import annotations

import logging
from importlib.util import find_spec

from PySide6.QtCore import QObject, QSettings, QTimer, Signal

from ...app.assistant import chat
from ...app.assistant import conversation as conversations_module
from ...app.assistant.account import CANCELLED, Account, start
from ...app.assistant.errors import AssistantError
from ...app.assistant.settings import Settings

__all__ = ["AssistantControl"]

LOG = logging.getLogger("flexus.assistant")

#: The choices Settings ▸ Assistant's OK keeps.
CHOICES = ("model", "budget_cents", "ask_run", "ask_delete")
#: What the panel and the page say while a sign-in is under way: what the person has to do, or
#: how much of ant is here, if Flexus is getting it for them.
IN_BROWSER = "Finish signing in in your browser."
INSTALLING = "Installing ant: {:.0f} of {:.0f} MB."
#: How often at most the panel is laid out again for text that streams, in ms.
STREAM_MS = 50
#: A new install's choices.
NEW = {"model": "claude-opus-5-5", "budget_cents": 200, "ask_run": True, "ask_delete": True}


class AssistantControl(QObject):
    """The Assistant of ``window``, a MainWindow. ``changed`` says that what the panel and the
    page show has changed. The tests give it an ``account`` of fakes, and ``conversations``,
    which makes the conversation."""

    changed = Signal()
    #: A message of Claude's grew; nothing else changed. At most every STREAM_MS.
    streamed = Signal()
    _posted = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.settings = Settings(self._opener(window.settings))
        self.account = Account(self.settings)
        self.conversations = None
        self.caller = window.window_tools.caller("Claude", log_name="Assistant")
        self.draft = {name: NEW[name] for name in CHOICES}
        #: Whether a Console sign-in is under way, what it waits for, and what the last one
        #: said went wrong.
        self.signing_in, self.waiting, self.sign_in_error = False, "", ""
        #: What deleting all conversations is doing, or said.
        self.deleting, self.deleted_note = False, ""
        self._engine = None
        self._credential, self._known = None, False
        self._tasks = []
        self._closed = False
        self._posted.connect(self._run_posted)
        self._refresh_soon = QTimer(self)
        self._refresh_soon.setSingleShot(True)
        self._refresh_soon.timeout.connect(self.changed.emit)
        self._stream_soon = QTimer(self)
        self._stream_soon.setSingleShot(True)
        self._stream_soon.setInterval(STREAM_MS)
        self._stream_soon.timeout.connect(self.streamed.emit)

    @staticmethod
    def _opener(settings):
        """What opens the settings afresh each time, since the conversation's threads use
        them too: a new QSettings of the window's file, or None to keep them in memory."""
        if settings is None:
            return None
        name, fmt = settings.fileName(), settings.format()
        return lambda: QSettings(name, fmt)

    # ---- threads ---------------------------------------------------------------------------
    def post(self, function):
        """Run ``function`` on the window's thread. May be called from any."""
        try:
            self._posted.emit(function)
        except RuntimeError:  # the window has gone
            pass

    def _run_posted(self, function):
        if not self._closed:
            function()

    def _start(self, work, done):
        """Run ``work(cancelled)`` in a thread, then ``done(result, error)`` here."""
        task = start(work, lambda result, error: self.post(lambda: done(result, error)))
        self._tasks.append(task)
        return task

    # ---- what there is ---------------------------------------------------------------------
    def available(self):
        """Whether the assistant extra is installed, without loading it, which takes
        seconds: the conversation's own thread does that."""
        return find_spec("anthropic") is not None

    @property
    def credential(self):
        """Which credential is in use (account.Account.credential), read once and kept until
        refresh()."""
        if not self._known:
            self._credential, self._known = self.account.credential(), True
        return self._credential

    def refresh(self):
        """Look again at which credential there is, and show it."""
        self._known = False
        self.changed.emit()

    @property
    def engine(self):
        """The conversation (chat.Assistant), made when first asked for."""
        if self._engine is None:
            self._engine = chat.Assistant(
                self.account, self.settings, self.window.session, tools=self.caller.box.tools,
                run_tool=self.caller.submit, cancel_tools=self.caller.cancel, post=self.post,
                on_change=self.changed.emit, on_stream=self._text_grew,
                conversations=self.conversations,
                undo_steps=self.window.undo)  # refused when Ctrl+Z would be
            self.window.session.subscribe(self._project_changed)
        return self._engine

    def _text_grew(self):
        if not self._stream_soon.isActive():  # or the text would wait while more comes
            self._stream_soon.start()

    def _project_changed(self, _event):
        # Ctrl+Z and Redo change what each step's Undo can do; once for a batch of events.
        if not self._closed:
            self._refresh_soon.start(0)

    # ---- what the person does --------------------------------------------------------------
    def send(self, text, paths=()):
        sent = self.engine.send(text, paths)
        if not sent:
            self.refresh()  # signed out meanwhile
        return sent

    def new_conversation(self):
        if self._engine is not None:
            self._engine.new_conversation()

    def delete_conversation(self):
        """Delete this conversation from Anthropic, once the person says so."""
        engine = self.engine
        if engine.conversation is None:
            return
        if self.window.dialogs.confirm(
                "Delete this conversation?",
                "Delete this conversation from Anthropic? It can't be brought back. The changes "
                "Claude made to the project stay."):
            engine.delete()

    def sign_in(self, install=False):
        """Sign in with Claude Console, in the browser, after getting ant for the person if
        ``install`` is set; again while it waits cancels it."""
        if self.signing_in:
            for task in self._tasks:
                task.cancel()
            return
        self.signing_in, self.sign_in_error = True, ""
        account = self.account
        self.waiting = (INSTALLING.format(0, account.own_ant.release.size / 1e6) if install
                        else IN_BROWSER)

        def work(cancelled):
            if install:
                account.own_ant.get(cancelled, self._downloaded)
                self.post(lambda: self._wait_for(IN_BROWSER))
            account.sign_in(cancelled)

        self._start(work, self._signed_in)
        self.changed.emit()

    def _downloaded(self, done, size):
        """Say how much of ant is here. Runs in the sign-in's thread, for each part that
        comes."""
        text = INSTALLING.format(done / 1e6, size / 1e6)
        if text != self.waiting:
            self.post(lambda: self._wait_for(text))

    def _wait_for(self, text):
        if self.signing_in and text != self.waiting:
            self.waiting = text
            self.changed.emit()

    def _signed_in(self, _result, error):
        self.signing_in, self.waiting = False, ""
        if error is None:
            self.sign_in_error = ""
            self._credentials_changed()
            return
        if error.kind == "no_ant":
            self.changed.emit()
            release = self.account.own_ant.release
            answer = self.window.dialogs.no_ant(str(error), release.size if release else None)
            if answer == "install":
                self.sign_in(install=True)
            elif answer == "key":
                self.use_api_key()
            return
        self.sign_in_error = "" if str(error) == CANCELLED else str(error)
        self.changed.emit()

    def use_api_key(self):
        """Ask for a key, check it and keep it."""
        self.window.dialogs.api_key(self)

    def save_key(self, key, done):
        """Check and keep ``key`` in a thread, then ``done(error)`` here, None once saved.
        Returns the Task."""
        account = self.account

        def finished(_result, error):
            if error is None:
                self.sign_in_error = ""
                self._credentials_changed()
            done(error)

        return self._start(lambda cancelled: account.save_key(key, cancelled), finished)

    def _credentials_changed(self):
        self.new_conversation()
        self.refresh()

    def sign_out(self):
        try:
            self.account.sign_out()
        except AssistantError as error:
            self.window.dialogs.error("Couldn't sign out", str(error))
        self._credentials_changed()

    def delete_all(self):
        """Delete every conversation this PC made, once the person says so."""
        if self.deleting or not self.window.dialogs.confirm(
                "Delete all conversations?",
                "Delete every conversation Flexus has made on this computer from Anthropic? "
                "They can't be brought back."):
            return
        self.deleting, self.deleted_note = True, "Deleting…"
        account, settings = self.account, self.settings
        self._start(lambda _cancelled: conversations_module.delete_all(account, settings),
                    self._all_deleted)
        self.changed.emit()

    def _all_deleted(self, result, error):
        self.deleting = False
        if error is not None:
            self.deleted_note = str(error)
        else:
            count, failed = result
            said = f"Deleted {count} conversation{'' if count == 1 else 's'}." if count else ""
            self.deleted_note = (f"{said} {failed}".strip()
                                 or "There are no conversations to delete.")
            self.new_conversation()
        self.changed.emit()

    # ---- Settings ▸ Assistant --------------------------------------------------------------
    def begin(self):
        self.draft = {name: getattr(self.settings, name) for name in CHOICES}
        self.deleted_note = ""

    def reset(self):
        self.draft = dict(NEW)

    def cancel(self):
        self.begin()

    def accept(self):
        for name in CHOICES:
            if self.draft[name] != getattr(self.settings, name):
                setattr(self.settings, name, self.draft[name])
        if self._engine is not None and self._engine.conversation is None:
            self._engine.cap = self.settings.budget_cents  # the next conversation's
        self.changed.emit()

    # ---- the end ---------------------------------------------------------------------------
    def close(self):
        """The window is closing: stop Claude, and drop what waits."""
        if self._closed:
            return
        self._closed = True
        for task in self._tasks:
            task.cancel()
        if self._engine is not None:
            self._engine.close()
        self.caller.drop()

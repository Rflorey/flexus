"""Which credential the Assistant uses, signing in and out, and saving an API key.

A key the user saved in Flexus, kept in Windows Credential Manager (keyring), wins. Without
one, the client is the SDK's own, which takes ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN, or
else the sign-in that ``ant auth login`` made. Flexus only checks that the sign-in's files
exist: it never reads, copies or logs the file that holds its tokens.

Every method that can take a while (save_key, sign_in) blocks: run it with start().
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..redact import quiet_the_sdk
from .errors import CANCELLED, AssistantError, describe
from .ownant import OwnAnt, for_this_computer
from .settings import Settings

__all__ = ["Account", "Task", "available", "start"]

LOG = logging.getLogger("flexus.assistant")

SERVICE, USER = "Flexus", "Anthropic API key"
NO_EXTRA = "The Assistant needs the assistant extra: uv sync --extra gui"
NO_ANT = "Signing in uses Anthropic's sign-in program, ant, which isn't on this computer."
APACHE_ANT = ("Signing in uses Anthropic's sign-in program, ant. The ant on this computer is a "
              "different program, Apache Ant.")
NOT_STARTED = ("This computer didn't let Anthropic's sign-in program, ant, start. An antivirus "
               "program or your organisation may block it. You can use an API key instead.")
NOT_SIGNED_IN = "The sign-in didn't finish. Try again, or use an API key."
NOT_A_KEY = "That doesn't look like an Anthropic API key, which starts with sk-ant-."
NO_KEYRING = "Flexus couldn't use this computer's credential store, so the key isn't saved."
NOT_CONNECTED = "Sign in, or save an API key, to use the Assistant."

_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
#: How long ant waits for the browser is 5 minutes; a little more, then it is ended.
SIGN_IN_SECONDS = 360


def available():
    """Whether the anthropic package (the assistant extra) is installed."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


class Task:
    """What start() runs: cancel() asks it to stop."""

    def __init__(self):
        self.cancelled = threading.Event()
        self.thread = None

    def cancel(self):
        self.cancelled.set()


def start(work, done):
    """Run ``work(cancelled)``, a threading.Event, in a thread of its own, then call
    ``done(result, error)`` in that thread: ``error`` is None, or an AssistantError with a
    sentence. Returns the Task."""
    task = Task()

    def run():
        try:
            result = work(task.cancelled)
        except Exception as exc:
            done(None, AssistantError(*describe(exc)))
            return
        done(result, None)

    task.thread = threading.Thread(target=run, name="flexus-assistant-task", daemon=True)
    task.thread.start()
    return task


def _keyring():
    import keyring

    return keyring


def _client(**kwargs):
    import anthropic

    quiet_the_sdk()
    return anthropic.Anthropic(**kwargs)


class Account:
    """The user's Claude account. Each collaborator can be given, as the tests do: the
    ``keyring`` module, ``client_factory(**kwargs)`` for anthropic.Anthropic, ``which`` to
    find ant, ``run`` and ``popen`` for subprocess's, the ``environ`` and the ``platform``.
    ``own_ant`` is Flexus's own copy of ant (ownant.OwnAnt), if it has one."""

    def __init__(self, settings=None, *, keyring=None, client_factory=None, which=shutil.which,
                 run=subprocess.run, popen=subprocess.Popen, environ=None, platform=sys.platform,
                 clock=time.monotonic, own_ant=None):
        self.settings = settings or Settings()
        self.own_ant = own_ant or OwnAnt(for_this_computer())
        self._keyring = keyring
        self._factory = client_factory or _client
        self._which, self._run, self._popen = which, run, popen
        self._environ = os.environ if environ is None else environ
        self._platform, self._clock = platform, clock

    # ---- which ------------------------------------------------------------------------------
    def _saved_key(self):
        try:
            return (self._keyring or _keyring()).get_password(SERVICE, USER) or None
        except Exception as exc:  # no keyring package, or no store it can use
            LOG.warning("Assistant: the credential store can't be read (%s)",
                        type(exc).__name__)
            return None

    def credential(self):
        """"api_key" (a key saved in Flexus), "environment", "console" (the ant sign-in) or
        None."""
        if self._saved_key():
            return "api_key"
        if self._environ.get("ANTHROPIC_API_KEY") or self._environ.get("ANTHROPIC_AUTH_TOKEN"):
            return "environment"
        if self.settings.use_console and self.profile_exists():
            return "console"
        return None

    def config_dir(self):
        """Where ant keeps its profiles."""
        given = self._environ.get("ANTHROPIC_CONFIG_DIR")
        if given:
            return Path(given)
        if self._platform == "win32":
            appdata = self._environ.get("APPDATA")
            return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
                    ) / "Anthropic"
        return Path.home() / ".config" / "anthropic"

    def profile_exists(self):
        """Whether the active ant profile has its two files. Neither is opened."""
        folder = self.config_dir()
        name = self._environ.get("ANTHROPIC_PROFILE")
        if not name:
            try:  # the pointer to the active profile holds its name alone
                name = (folder / "active_config").read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):
                name = ""
        name = name or "default"
        if Path(name).name != name:
            return False
        return all((folder / part / f"{name}.json").is_file()
                   for part in ("configs", "credentials"))

    def client(self):
        """An anthropic.Anthropic for the credential in use. Raises AssistantError if there is
        none, or the assistant extra isn't installed."""
        which = self.credential()
        if which is None:
            raise AssistantError("signed_out", NOT_CONNECTED)
        try:
            if which == "api_key":
                return self._factory(api_key=self._saved_key())
            return self._factory()
        except ImportError:
            raise AssistantError("no_extra", NO_EXTRA) from None
        except AssistantError:
            raise
        except Exception as exc:
            raise AssistantError(*describe(exc, which)) from None

    # ---- signing in and out ------------------------------------------------------------------
    def save_key(self, key, cancelled=None):
        """Check ``key``, that it looks like one and works, then keep it in the credential
        store. Raises AssistantError. Blocks on the network."""
        key = key.strip()
        if not _KEY.fullmatch(key):
            raise AssistantError("bad_key", NOT_A_KEY)
        try:
            self._factory(api_key=key).models.list(limit=1)
        except ImportError:
            raise AssistantError("no_extra", NO_EXTRA) from None
        except Exception as exc:
            raise AssistantError(*describe(exc, "api_key")) from None
        if cancelled is not None and cancelled.is_set():
            raise AssistantError("cancelled", CANCELLED)
        try:
            (self._keyring or _keyring()).set_password(SERVICE, USER, key)
        except Exception as exc:
            LOG.warning("Assistant: the key couldn't be saved (%s)", type(exc).__name__)
            raise AssistantError("no_keyring", NO_KEYRING) from None
        LOG.info("Assistant: saved an API key")

    def find_ant(self):
        """The path of Anthropic's ant: the person's own, on PATH, or else Flexus's. Raises
        AssistantError, kind "no_ant"."""
        ant, why = self._which("ant"), NO_ANT
        if ant:
            try:
                said = self._run([ant, "--version"], capture_output=True, text=True, timeout=30,
                                 stdin=subprocess.DEVNULL, **self._quiet())
            except (OSError, subprocess.SubprocessError):
                pass
            else:
                if "apache ant" not in f"{said.stdout}\n{said.stderr}".lower():
                    return ant
                why = APACHE_ANT
        own = self.own_ant.find()
        if own is None:
            raise AssistantError("no_ant", why)
        return own

    def _quiet(self):
        flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flag} if self._platform == "win32" and flag else {}

    def sign_in(self, cancelled=None):
        """Run ``ant auth login``, which signs in in the browser, until it ends or
        ``cancelled``, a threading.Event, is set. What it prints (the organisation and email)
        is thrown away. Raises AssistantError. Blocks."""
        cancelled = cancelled or threading.Event()
        ant = self.find_ant()
        try:
            # Its input is a pipe held open and never written to: ant may ask for a code
            # there, and an end of input would stop it waiting for the browser.
            process = self._popen([ant, "auth", "login"], stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  **self._quiet())
        except OSError as exc:
            LOG.warning("Assistant: ant didn't start (%s)", type(exc).__name__)
            raise AssistantError("signed_out", NOT_STARTED) from None
        end = self._clock() + SIGN_IN_SECONDS
        try:
            while process.poll() is None:
                if cancelled.wait(0.2):
                    raise AssistantError("cancelled", CANCELLED)
                if self._clock() > end:
                    raise AssistantError("signed_out", NOT_SIGNED_IN)
        finally:
            _end(process)
        if process.returncode != 0 or not self.profile_exists():
            raise AssistantError("signed_out", NOT_SIGNED_IN)
        self.settings.use_console = True
        LOG.info("Assistant: signed in")

    def sign_out(self):
        """Delete the key saved in Flexus, and stop using the Console sign-in here. It stays
        for other programs: ``ant auth logout`` is never run."""
        try:
            (self._keyring or _keyring()).delete_password(SERVICE, USER)
        except Exception:  # there was none
            if self._saved_key():
                raise AssistantError(
                    "no_keyring", "Flexus couldn't delete the saved key. Delete \"Flexus\" in "
                                  "Windows Credential Manager.") from None
        self.settings.use_console = False
        LOG.info("Assistant: signed out")


def _end(process):
    """End ``process`` if it still runs, and close its pipe."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    stdin = getattr(process, "stdin", None)
    if stdin is not None:
        try:
            stdin.close()
        except OSError:
            pass

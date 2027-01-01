"""Flexus's own copy of ant: got from a stand-in for GitHub, checked and kept. Nothing is
downloaded or run."""

import hashlib
import io
import platform
import sys
import threading
import urllib.error
import zipfile
from http.client import IncompleteRead

import pytest

from flexus.app.assistant import ownant
from flexus.app.assistant.errors import CANCELLED, AssistantError
from flexus.app.assistant.ownant import NO_DOWNLOAD, NOT_KEPT, NOT_THEIRS, OwnAnt, Release

PROGRAM = bytes(range(256)) * 2000


def packed(program=PROGRAM):
    """A release's file: ant.exe among others."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as files:
        files.writestr("LICENSE", "Apache")
        files.writestr("ant.exe", program)
    return file.getvalue()


FILE = packed()
RELEASE = Release("ant_windows.zip", len(FILE), hashlib.sha256(FILE).hexdigest(),
                  hashlib.sha256(PROGRAM).hexdigest())


@pytest.fixture
def make(tmp_path):
    """An OwnAnt, ``ant``, that is sent ``sent``: bytes, an exception to raise, or a file.
    Each URL that it opens is in ``ant.asked``."""
    def own(sent=FILE, folder=None):
        asked = []

        def open_url(url, timeout):
            asked.append(url)
            assert timeout == ownant.STALLED
            if isinstance(sent, Exception):
                raise sent
            return io.BytesIO(sent) if isinstance(sent, bytes) else sent

        ant = OwnAnt(RELEASE, folder or tmp_path / "Flexus" / "ant", open_url)
        ant.asked = asked
        return ant

    return own


def fails(ant, cancelled=None):
    """What getting it says went wrong, with nothing left behind."""
    with pytest.raises(AssistantError) as raised:
        ant.get(cancelled or threading.Event())
    assert ant.find() is None
    assert not ant.path.parent.is_dir() or not list(ant.path.parent.iterdir())
    return str(raised.value)


def test_ant_is_got_from_anthropics_releases_checked_and_kept(make):
    ant, told = make(), []
    assert ant.find() is None
    ant.get(threading.Event(), lambda done, size: told.append((done, size)))
    assert ant.asked == [f"https://github.com/anthropics/anthropic-cli/releases/download/"
                         f"v{ownant.VERSION}/ant_windows.zip"]
    assert ant.find() == str(ant.path) and ant.path.read_bytes() == PROGRAM
    assert [path.name for path in ant.path.parent.iterdir()] == ["ant.exe"]
    assert told[-1] == (len(FILE), len(FILE)) and len(told) > 1
    assert told == sorted(told)


@pytest.mark.parametrize("sent", [
    packed(PROGRAM[1:]), FILE[:-1], FILE + b"0", b"<html>Blocked by your network</html>", b""],
    ids=["another program", "cut short", "longer", "a web page", "nothing"])
def test_any_other_file_is_thrown_away(make, sent):
    assert fails(make(sent)) == NOT_THEIRS


def test_a_file_without_end_is_left_off(make):
    class Endless(io.BytesIO):
        sent = 0

        def read1(self, size):
            self.sent += size
            return bytes(size)

    sent = Endless()
    assert fails(make(sent)) == NOT_THEIRS
    assert sent.sent < len(FILE) + 2 * ownant.CHUNK


@pytest.mark.parametrize("error", [
    urllib.error.URLError("no route"), TimeoutError(), ConnectionResetError(),
    urllib.error.HTTPError("https://example.test", 404, "Not Found", None, None)],
    ids=lambda error: type(error).__name__)
def test_without_a_connection_it_says_so(make, error):
    assert fails(make(error)) == NO_DOWNLOAD


def test_a_connection_that_breaks_off_says_so(make):
    class Broken(io.BytesIO):
        def read1(self, size):
            if self.tell():
                raise IncompleteRead(b"")
            return super().read1(size)

    assert fails(make(Broken(FILE))) == NO_DOWNLOAD


def test_getting_it_can_be_cancelled(make):
    cancelled = threading.Event()
    cancelled.set()
    assert fails(make(), cancelled) == CANCELLED


def test_a_copy_that_has_changed_isnt_run_and_can_be_got_again(make):
    ant = make()
    ant.get(threading.Event())
    ant.path.write_bytes(PROGRAM + b"!")
    assert ant.find() is None
    ant.get(threading.Event())
    assert ant.find() == str(ant.path)


def test_where_it_cant_be_kept_it_says_so(make, tmp_path):
    (tmp_path / "file").write_text("")
    assert fails(make(folder=tmp_path / "file" / "ant")) == NOT_KEPT


def test_a_copy_that_is_taken_away_at_once_says_so(make, monkeypatch):
    ant = make()
    monkeypatch.setattr(ant, "_keep", lambda program: None)  # an antivirus program, say
    assert fails(ant) == NOT_KEPT


@pytest.mark.parametrize("system, machine, file", [
    ("win32", "AMD64", "ant_2.24.0_windows_amd64.zip"),
    ("win32", "ARM64", "ant_2.24.0_windows_arm64.zip"),
    ("win32", "x86", None), ("linux", "x86_64", None), ("darwin", "arm64", None)])
def test_the_release_goes_by_the_computer(monkeypatch, system, machine, file):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    release = ownant.for_this_computer()
    assert (release and release.file) == file


def test_where_there_is_none_to_get_none_is_found(tmp_path):
    (tmp_path / "ant.exe").write_bytes(PROGRAM)
    assert OwnAnt(None, tmp_path).find() is None


def test_it_is_kept_in_this_users_own_flexus_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path))
    assert OwnAnt(RELEASE).path == tmp_path / "anthropic-ant" / "ant.exe"

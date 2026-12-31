"""Flexus's own copy of ant, Anthropic's program that signs in to Claude Console in the
browser (flexus.app.assistant.account), for someone who hasn't got it. Flexus downloads it from
Anthropic's releases on GitHub, once the person says so, and keeps it in this user's own Flexus
folder. PATH, the registry and other programs stay as they are; deleting the folder removes it.

ant.exe has no digital signature. What says that it is Anthropic's is the SHA-256 of the file it
comes in, which they publish with each release. So Flexus gets the one release that is named
here and throws away any other file, and it doesn't run a copy that has changed since.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import logging
import os
import platform
import sys
import urllib.request
import zipfile
from http.client import HTTPException
from typing import NamedTuple

from ..agent.link import private_dir
from .errors import CANCELLED, AssistantError

__all__ = ["RELEASES", "OwnAnt", "Release", "for_this_computer"]

LOG = logging.getLogger("flexus.assistant")

RELEASES = "https://github.com/anthropics/anthropic-cli/releases"
VERSION = "2.24.0"
NO_DOWNLOAD = ("Flexus couldn't download ant. Check your internet connection and try again, or "
               "use an API key.")
NOT_THEIRS = ("The download wasn't the file that Anthropic published, so Flexus didn't keep it. "
              "The connection may have broken off, or your network may block it. Try again, or "
              "use an API key.")
NOT_KEPT = ("Flexus couldn't keep ant on this computer. The disk may be full, or an antivirus "
            "program may block it. You can use an API key instead.")
#: How long to wait for more of the download, in seconds, and how much of it to take at a time.
STALLED, CHUNK = 10, 1 << 16


class Release(NamedTuple):
    """The file of a release for one kind of computer: its name, its length in bytes, its
    SHA-256 as Anthropic publish it, and that of the ant.exe in it."""

    file: str
    size: int
    sha256: str
    program: str


#: By what platform.machine() says on Windows. The sums are in the release's checksums.txt.
FILES = {
    "amd64": Release(f"ant_{VERSION}_windows_amd64.zip", 12_291_921,
                     "5a09a9a1cab197ef3f171223a1534e0812cae797bd0f039f2f06ecb439616377",
                     "a9b3f2b7a4436af63d82c62d00edf8a4bea31c033c3a2eb1619cb57b68e1bf01"),
    "arm64": Release(f"ant_{VERSION}_windows_arm64.zip", 11_169_125,
                     "9ee9f3628092334396f3de82b413d9cd8989e53593bbeb64d28cd55c86f2b48a",
                     "4779cf7734b193a5ef5b0110aacbcc0a283d584ee3d7045c147926214f862503"),
}


def for_this_computer():
    """The Release to get, or None on other systems than Windows, where the person gets ant by
    themselves."""
    return FILES.get(platform.machine().lower()) if sys.platform == "win32" else None


class OwnAnt:
    """The copy of ``release``, None where there is none to get, that is kept in ``folder``, or
    in this user's Flexus folder. ``open_url`` is urllib's; the tests give their own."""

    def __init__(self, release=None, folder=None, open_url=urllib.request.urlopen):
        self.release, self._folder, self._open = release, folder, open_url

    @property
    def path(self):
        return (self._folder or private_dir() / "anthropic-ant") / "ant.exe"

    def find(self):
        """Its path, or None if it isn't there, or isn't as it came."""
        if self.release is None:
            return None
        try:
            program = self.path.read_bytes()
        except OSError:
            return None
        return str(self.path) if _sha256(program) == self.release.program else None

    def get(self, cancelled, tell=lambda done, size: None):
        """Download it, check it and keep it. ``tell(done, size)`` hears how many of its bytes
        are here. Raises AssistantError, also once ``cancelled``, a threading.Event, is set.
        Blocks."""
        data = self._download(cancelled, tell)
        if _sha256(data) != self.release.sha256:
            LOG.warning("Assistant: the download of ant wasn't the file it should be")
            raise AssistantError("other", NOT_THEIRS)
        with zipfile.ZipFile(io.BytesIO(data)) as files:
            self._keep(files.read("ant.exe"))
        if self.find() is None:  # an antivirus program took it away
            LOG.warning("Assistant: ant didn't stay where it was saved")
            raise AssistantError("other", NOT_KEPT)
        LOG.info("Assistant: installed ant %s", VERSION)

    def _download(self, cancelled, tell):
        data, size = bytearray(), self.release.size
        try:
            with self._open(f"{RELEASES}/download/v{VERSION}/{self.release.file}",
                            timeout=STALLED) as answer:
                while len(data) <= size and (part := answer.read1(CHUNK)):
                    if cancelled.is_set():
                        raise AssistantError("cancelled", CANCELLED)
                    data += part
                    tell(len(data), size)
        except (OSError, HTTPException) as exc:
            LOG.warning("Assistant: ant couldn't be downloaded (%s)", type(exc).__name__)
            raise AssistantError("network", NO_DOWNLOAD) from None
        return bytes(data)

    def _keep(self, program):
        """Put ``program`` in its place whole, or not at all."""
        path = self.path
        part = path.with_name("ant.part")  # the next install writes over one that was left
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(program)
            os.replace(part, path)
        except OSError as exc:
            LOG.warning("Assistant: ant couldn't be saved (%s)", type(exc).__name__)
            raise AssistantError("other", NOT_KEPT) from None
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()

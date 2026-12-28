"""Keeping keys and IDs out of the logs.

Flexus's log handlers each take a Redact filter, which masks, in messages, exception text and
stack text, anything that looks like an Anthropic key or one of the IDs of Claude's Managed
Agents. It imports nothing but the standard library, so that any process can use it.
"""

from __future__ import annotations

import logging
import re
import traceback

__all__ = ["HIDDEN", "Redact", "mask", "quiet_the_sdk"]

HIDDEN = "[hidden]"
_KEY = r"sk-ant-[A-Za-z0-9_\-]+"
# An ID has a digit or a capital in its tail, which tells it from a word such as env_name.
_ID = (r"(?<![A-Za-z0-9])(?:agent|env|sesn|sevt|evt|file|vlt|toolu|msg|user)_"
       r"(?=[A-Za-z0-9]*[0-9A-Z])[A-Za-z0-9]{3,}")
# An organisation's, whose tail has a digit.
_ORG = r"(?<![A-Za-z0-9])org-(?=[A-Za-z0-9\-]*[0-9])[A-Za-z0-9\-]{8,}"
_SECRETS = re.compile(f"{_KEY}|{_ID}|{_ORG}")

#: The libraries under the Assistant, whose own log lines below a warning name URLs that
#: hold IDs, and at debug level, the messages sent.
_SDK_LOGGERS = ("anthropic", "httpx", "httpx2", "httpcore", "httpcore2")


def mask(text):
    """``text`` with each key and ID in it replaced by HIDDEN."""
    return _SECRETS.sub(HIDDEN, text)


def quiet_the_sdk():
    """Log nothing below a warning from the SDK and its HTTP libraries. The SDK sets its own
    level from ANTHROPIC_LOG as it is imported, so call this after importing it too."""
    for name in _SDK_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


class Redact(logging.Filter):
    """A handler's filter that masks each record's message, exception and stack (mask)."""

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:  # arguments that don't fit: show neither
            message = str(record.msg)
        record.msg, record.args = mask(message), None
        if record.exc_info:
            if not record.exc_text:
                record.exc_text = "".join(traceback.format_exception(*record.exc_info)).rstrip()
        if record.exc_text:
            record.exc_text = mask(record.exc_text)
        if record.stack_info:
            record.stack_info = mask(record.stack_info)
        return True

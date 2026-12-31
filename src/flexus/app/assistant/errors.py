"""What went wrong with Claude, as a sentence for the user. The API's own messages aren't
shown: they can hold IDs."""

from __future__ import annotations

__all__ = ["AssistantError", "CANCELLED", "NO_CREDIT", "describe", "is_budget", "is_transient"]

NO_CREDIT = ("Your Claude Console account has no credit left. Add some at "
             "console.anthropic.com.")
BAD_KEY = "Claude didn't accept the API key. Check it, or save another in Settings ▸ Assistant."
SIGNED_OUT = "You're signed out of Claude Console. Sign in again in Settings ▸ Assistant."
BAD_ENVIRONMENT = ("Claude didn't accept the key that the ANTHROPIC_API_KEY or "
                   "ANTHROPIC_AUTH_TOKEN environment variable gives. Save a key in Settings ▸ "
                   "Assistant, which Flexus uses first.")
NOT_ALLOWED = ("Your account isn't allowed to do this. Check its workspace and permissions at "
               "console.anthropic.com.")
NETWORK = "Flexus couldn't reach Claude. Check your internet connection and try again."
BUSY = "Claude is busy, or you've reached your rate limit. Wait a moment and try again."
SERVER = "Claude had a problem on its side. Try again in a moment."
CANCELLED = "The sign-in was cancelled."


class AssistantError(Exception):
    """A failure with its ``kind`` (such as "signed_out", "no_credit", "bad_key", "network",
    "busy", "no_ant") and, as its text, a sentence for the user."""

    def __init__(self, kind, sentence):
        super().__init__(sentence)
        self.kind = kind


def _status(error):
    status = getattr(error, "status_code", None)
    return status if isinstance(status, int) else None


def describe(error, credential=None):
    """(kind, sentence) for ``error``, raised while using the ``credential`` named
    (account.Account.credential)."""
    if isinstance(error, AssistantError):
        return error.kind, str(error)
    status, text = _status(error), str(error).lower()
    if status == 402 or "credit balance" in text:
        return "no_credit", NO_CREDIT
    if status == 401 or type(error).__name__ == "CredentialsError":
        if credential == "api_key":
            return "bad_key", BAD_KEY
        if credential == "environment":
            return "bad_key", BAD_ENVIRONMENT
        return "signed_out", SIGNED_OUT
    if status == 403:
        return "not_allowed", NOT_ALLOWED
    if status == 429:
        return "busy", BUSY
    if status is not None and status >= 500:
        return "server", SERVER
    if status is not None:
        return "other", f"Claude couldn't answer (error {status}). Try again."
    if type(error).__name__ in ("APIConnectionError", "APITimeoutError") or isinstance(
            error, (ConnectionError, TimeoutError)):
        return "network", NETWORK
    return "other", "Something went wrong while talking to Claude. Try again."


def is_budget(error):
    """Whether the API refused because the session is at its budget."""
    return _status(error) == 400 and "budget" in str(error).lower()


def is_transient(error):
    """Whether trying again could help."""
    status = _status(error)
    return status is None or status in (408, 409, 429) or status >= 500 or status < 400

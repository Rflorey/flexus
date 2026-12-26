"""Flexus's tools for an agent: one set of operations on the open project.

A front end makes a Toolbox on its ProjectSession, offers each of ``toolbox.tools`` (a name,
a description written for a language model, a JSON Schema of its arguments and a kind) and
passes each call to ``toolbox.call(name, arguments)``, which returns JSON-able output. The
reference is docs/agent-tools.md. Nothing here imports a UI toolkit, or uses the network.

The rules:

- Every change goes through the session's edits, so it is one Undo step, all or nothing,
  shown by whatever listens to the session, and refused for the same reasons a person's
  would be, in the tables' own words.
- A refusal is returned as {"error": a sentence}; only a bug raises.
- Values go in and come out in the project's units.
- A tool reads nothing but the project and the files whose paths it is given: no environment
  variables and no credentials.
- One thread at a time: the units in use are the process's.
"""

from __future__ import annotations

from .common import Tool
from .running import RunOutcome, run_inline
from .toolbox import Toolbox

__all__ = ["RunOutcome", "Tool", "Toolbox", "run_inline"]

"""What Claude is told, and the tools it is given."""

from __future__ import annotations

from ..agent.instructions import WINDOW_INSTRUCTIONS

__all__ = ["SYSTEM", "custom_tools"]

SYSTEM = WINDOW_INSTRUCTIONS + (
    "\n\nThe user is chatting with you in the Assistant panel of the Flexus window. First say in "
    "a sentence or two what you will do, then do it. Keep your messages short, in plain text. "
    "Name nodes and members by their IDs written as N13 and B7 (node 13, member 7), and loads, "
    "load cases, combinations and studies by their numbers or names: the panel turns N13 and B7 "
    "into links. A line \"Attached: path\" names a file or folder on the user's computer: read it "
    "with read_file, or list_folder. Flexus asks the user before a study runs or anything is "
    "deleted or replaced; if a result says the user didn't allow it, stop and ask what they want "
    "instead."
)


def custom_tools(tools):
    """``tools`` (flexus.app.agent.Tool) as the agent's custom tools."""
    return [{"type": "custom", "name": tool.name, "description": tool.description,
             "input_schema": tool.input_schema} for tool in tools]

"""Checks for the agent: tasks a user might type, graded by Flexus itself.

tasks holds the eight tasks, checks grades the model an agent leaves behind by solving it,
files writes the input files of the folder tasks, recording keeps what a run did and plays it
again, and live runs the tasks on Claude. See docs/agent-evals.md. Nothing here but live
talks to Anthropic, and nothing imports a UI toolkit.
"""

from __future__ import annotations

from .checks import Check, Grade, grade
from .tasks import TASKS, Task

__all__ = ["TASKS", "Check", "Grade", "Task", "grade"]

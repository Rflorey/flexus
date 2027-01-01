"""The Toolbox: the tools on one ProjectSession, and how one is called."""

from __future__ import annotations

from pathlib import Path

from ...core import units
from ...core.model.project import ProjectError
from .. import checks
from . import (checking, combining, designing, editing_tools, filing, folder, importing, reading,
               running)
from .common import Tool, ToolError, fit, with_images
from .schema import SchemaError, validate

__all__ = ["DESTRUCTIVE", "Tool", "Toolbox"]

#: The tools that can lose work: a client asks the user before running one. Saving and
#: exporting are among them, since with overwrite they replace a file.
DESTRUCTIVE = frozenset({"delete_rows", "delete_study", "new_project", "open_project",
                         "save_project", "export_csv"})


class Toolbox:
    """The tools on ``session``, a flexus.app.session.ProjectSession.

    ``run`` is how studies run, ``run(study_ids) -> {study id: RunOutcome}``; by default each
    is solved here, in this thread (flexus.app.agent.running.run_inline). ``check`` is how the
    members are checked, ``check() -> Checked`` (flexus.app.agent.checking), by default here too.
    ``busy`` returns why edits and runs must wait now, or "" if they needn't. ``workdir`` is where
    relative paths start, by default the current directory. ``label`` gives the label each edit is
    recorded with, ``label(the tool's own) -> str``; by default the tool's own.
    """

    def __init__(self, session, *, run=None, check=None, busy=None, workdir=None, label=None):
        self.session = session
        self.run = run or (lambda ids: running.run_inline(session, ids))
        self.check = check or (lambda: checks.check(session.project))
        self.busy = busy or (lambda: "")
        self.workdir = Path(workdir or ".").absolute()
        self.label = label or (lambda text: text)
        #: The studies whose last run here was refused: id -> (revision, message).
        self.refused = {}
        #: The tokens that the previews of an import have given (agent.importing).
        self.previews = set()
        self.tools = [*reading.tools(self), *editing_tools.tools(self), *combining.tools(self),
                      *designing.tools(self), *checking.tools(self), *running.tools(self),
                      *filing.tools(self), *folder.tools(self), *importing.tools(self)]
        self._by_name = {tool.name: tool for tool in self.tools}

    def edit(self, label, change, drops=None, model=True):
        """An edit of the session (ProjectSession.edit), recorded as ``self.label`` says."""
        return self.session.edit(self.label(label), change, drops, model)

    def wait(self):
        """Raise ToolError if edits and runs must wait now."""
        reason = self.busy()
        if reason:
            raise ToolError(reason)

    def call(self, name, arguments=None):
        """Call the tool ``name`` with ``arguments``, a dict, and return its JSON-able output.
        A picture a tool returns is in "images" (flexus.app.agent.common.with_images).
        A refusal is returned as {"error": a sentence}, never raised; only a bug raises.

        Values are read and shown in the project's units, which are left in use
        (flexus.core.units.use), as a window showing the project has them."""
        tool = self._by_name.get(name)
        if tool is None:
            return {"error": f"There is no tool called {name!r}."}
        units.use(self.session.project.units)
        try:
            arguments = {} if arguments is None else arguments
            validate(arguments, tool.input_schema)
            return with_images(tool.handler(arguments))
        except (SchemaError, ToolError, ProjectError) as exc:
            return fit({"error": str(exc)})
        except OSError as exc:
            where = f" ({exc.filename})" if exc.filename else ""
            return {"error": f"{exc.strerror or exc}{where}."}
        finally:
            units.use(self.session.project.units)  # the call may have changed them

"""The MCP server on a Toolbox: the same tools, names and argument schemas, over stdio.

The SDK's low-level Server is used, since the tools have their JSON Schemas already. It checks
no arguments against them, so every call goes through Toolbox.call, which does. Standard output
is the protocol's: the log goes to standard error, and names each call's tool and how it went,
never its arguments or result, which can hold the user's paths and data.
"""

from __future__ import annotations

import json
import logging
import sys

import anyio
import anyio.to_thread
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ImageContent,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)

from .. import __version__
from ..app.agent.instructions import INSTRUCTIONS, WINDOW_INSTRUCTIONS
from ..app.agent.link import client_name
from ..app.agent.toolbox import DESTRUCTIVE
from ..app.redact import Redact
from .window import WindowLink

__all__ = ["INSTRUCTIONS", "WINDOW_INSTRUCTIONS", "build_server", "serve"]

LOG = logging.getLogger("flexus.mcp")

#: Each tool's name for people.
TITLES = {
    "describe_project": "Describe the project",
    "describe_table": "Describe a table",
    "list_rows": "List rows",
    "find_sections": "Find catalogue sections",
    "check_project": "Check the project",
    "add_rows": "Add rows",
    "update_rows": "Change rows",
    "delete_rows": "Delete rows",
    "generate_structure": "Generate a structure",
    "set_units": "Set the units",
    "set_analysis_settings": "Set the analysis settings",
    "add_study": "Add a study",
    "change_study": "Change a study",
    "delete_study": "Delete a study",
    "undo": "Undo",
    "redo": "Redo",
    "generate_combinations": "Generate combinations",
    "set_design_code": "Set the design code",
    "take_study_lengths": "Take buckling lengths from a study",
    "check_members": "Check the members to the design code",
    "run_studies": "Run studies",
    "get_results": "Read results",
    "new_project": "New project",
    "open_project": "Open a project",
    "save_project": "Save the project",
    "export_csv": "Export results to CSV",
    "list_folder": "List a folder",
    "read_file": "Read a file",
    "import_tables": "Import tables",
    "import_dxf": "Import a drawing",
}

# Whether calling again with the same arguments changes nothing more.
_IDEMPOTENT = {"set_units": True, "set_analysis_settings": True, "generate_combinations": True,
               "set_design_code": True, "take_study_lengths": True, "undo": False, "redo": False}

_BUG = ("Something went wrong inside Flexus, and the call may not have finished. The details "
        "are in the server's log. Check the project with describe_project before going on.")


def _listed(tool):
    read_only = tool.kind == "read"
    return Tool(
        name=tool.name, title=TITLES[tool.name], description=tool.description,
        input_schema=tool.input_schema,
        annotations=ToolAnnotations(
            read_only_hint=read_only,
            destructive_hint=None if read_only else tool.name in DESTRUCTIVE,
            idempotent_hint=_IDEMPOTENT.get(tool.name),
            open_world_hint=False))


def _refusal(message):
    return CallToolResult(content=[TextContent(type="text", text=message)], is_error=True)


def build_server(toolbox, call=None, *, on_client=None, instructions=INSTRUCTIONS):
    """The MCP server of ``toolbox``'s tools, answered by ``call(name, arguments)``, the
    toolbox's own by default. ``on_client(name)`` is told, before each call, the name the
    client gave itself, or None. Calls run one at a time, in a worker thread, so that a long
    run doesn't hold up the protocol and no two calls touch the session at once."""
    call = toolbox.call if call is None else call
    tools = [_listed(tool) for tool in toolbox.tools]
    names = {tool.name for tool in tools}
    lock = anyio.Lock()

    async def list_tools(ctx: ServerRequestContext,
                         params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=tools)

    async def call_tool(ctx: ServerRequestContext,
                        params: CallToolRequestParams) -> CallToolResult:
        # A name that is no tool's is the client's own text, so it isn't logged.
        name = params.name if params.name in names else "(unknown tool)"
        try:
            async with lock:
                if on_client is not None:
                    client = ctx.session.client_params
                    on_client(client.client_info.name if client is not None else None)
                # Not abandoned if the request is cancelled: the lock is held until the
                # thread is done with the session.
                result = await anyio.to_thread.run_sync(call, params.name,
                                                        params.arguments)
            images = result.get("images", [])  # sent as pictures, not as text
            result = {key: value for key, value in result.items() if key != "images"}
            # Half of a surrogate pair, which a project file can hold, can't be sent.
            text = json.dumps(result, ensure_ascii=False).encode("utf-8", "replace").decode()
            result = json.loads(text)
        except Exception:
            LOG.exception("%s: failed inside Flexus", name)
            return _refusal(_BUG)
        if "error" in result:
            LOG.info("%s: refused", name)
            return _refusal(result["error"])
        LOG.info("%s: done", name)
        pictures = [ImageContent(type="image", data=image["data"],
                                 mime_type=image["media_type"]) for image in images]
        return CallToolResult(content=[TextContent(type="text", text=text), *pictures],
                              structured_content=result)

    return Server("flexus", version=__version__, instructions=instructions,
                  on_list_tools=list_tools, on_call_tool=call_tool)


class _UntilItEnds:
    """The stream of the client's messages ``stream``, which calls ``ended()`` once the
    client has closed it. The server then waits for the calls under way before it returns,
    so a call waiting on the window has to be ended at that moment, not after."""

    def __init__(self, stream, ended):
        self._stream, self._ended = stream, ended

    @property
    def last_context(self):  # what the SDK runs each message's handler in
        return getattr(self._stream, "last_context", None)

    async def receive(self):
        try:
            return await self._stream.receive()
        except anyio.EndOfStream:
            self._ended()
            raise

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return await self.receive()
        except anyio.EndOfStream:
            raise StopAsyncIteration from None

    async def aclose(self):
        await self._stream.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        await self.aclose()


async def _serve_stdio(server, ended=None):
    async with stdio_server() as (read, write):
        if ended is not None:
            read = _UntilItEnds(read, ended)
        await server.run(read, write, server.create_initialization_options())


def serve(toolbox, *, window=False):
    """Serve ``toolbox``'s tools over standard input and output until the client closes them.
    With ``window``, the calls go to the Flexus window (flexus.mcp.window), and ``toolbox``
    only says what the tools are."""
    link = WindowLink() if window else None
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("flexus mcp: %(message)s"))
    handler.addFilter(Redact())
    level, propagate = LOG.level, LOG.propagate
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    try:
        if link is None:
            server = build_server(toolbox)
        else:
            def named(raw):
                link.client = client_name(raw)

            server = build_server(toolbox, link.call, on_client=named,
                                  instructions=WINDOW_INSTRUCTIONS)
        anyio.run(_serve_stdio, server, None if link is None else link.close)
    finally:
        if link is not None:
            link.close()
        LOG.removeHandler(handler)
        LOG.setLevel(level)
        LOG.propagate = propagate

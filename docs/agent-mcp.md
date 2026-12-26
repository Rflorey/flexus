# Using Flexus from Claude

`flexus mcp` serves Flexus's [tools](agent-tools.md) over MCP, the Model Context Protocol, so
that Claude Desktop or Claude Code, signed in with your own Claude account, can build, run and
report on Flexus models. The client starts it; you don't run it yourself.

Flexus holds no key and sends nothing anywhere itself. It talks only to the client that started
it, and the client talks to Claude with your account. What a tool returns, such as your model's
rows, results and file paths, goes to the client and so to Claude.

It works on project files, without a window. It doesn't see or change the project open in the
desktop app: that comes next.

## Install

In the Flexus folder, `C:\path\to\flexus` below:

```bash
uv sync --extra gui --extra mcp
```

With pip, `pip install -e ".[gui,mcp]"`. `gui` is the desktop app; leave it out if you don't
want it. `uv sync` removes the extras you don't name, so name both.

The client needs the whole path of the Python in the folder's `.venv`: on Windows
`C:\path\to\flexus\.venv\Scripts\python.exe`, elsewhere `/path/to/flexus/.venv/bin/python`.

`--workdir` is the folder where relative file names start, `C:\path\to\projects` below. Give
it: a client may start the server in a folder you wouldn't choose. It is a starting point, not
a fence: a whole path reaches any file your account can. To start on a project file rather
than a blank project, add its path after `mcp`.

## Claude Desktop

Open Settings ▸ Developer ▸ Edit Config, add Flexus under `mcpServers`, save, and restart
Claude Desktop. In JSON each backslash of a Windows path is written twice.

```json
{
  "mcpServers": {
    "flexus": {
      "command": "C:\\path\\to\\flexus\\.venv\\Scripts\\python.exe",
      "args": ["-m", "flexus", "mcp", "--workdir", "C:\\path\\to\\projects"]
    }
  }
}
```

## Claude Code

```bash
claude mcp add flexus -- "C:\path\to\flexus\.venv\Scripts\python.exe" -m flexus mcp --workdir "C:\path\to\projects"
```

## What to try first

> Build a 3-bay portal frame, 6 m bays, 4 m high, fixed bases, run it and tell me the largest
> drift.

- Every change is one Undo step, so you can ask Claude to undo it.
- Nothing is saved by itself. Ask Claude to save, then open the file in the desktop app to see
  the model.
- The server holds one project while it runs. Unsaved changes are lost when the client closes.
- The client may ask before it runs a tool. The tools that can lose work are marked as such:
  deleting, starting or opening another project, and saving or exporting, which can replace
  a file.

## If it doesn't start

The client's MCP log has what the server wrote to standard error. `flexus mcp needs the MCP
SDK` means the `mcp` extra isn't installed in the Python named in the settings. While it
serves, Flexus logs each call's tool and how it went, never what was passed or returned; if
something goes wrong inside Flexus, it also logs the error's traceback, which can quote a
value or a path.

# Using Flexus from Claude

`flexus mcp` serves Flexus's [tools](agent-tools.md) over MCP, the Model Context Protocol, so
that Claude Desktop or Claude Code, signed in with your own Claude account, can build, run and
report on Flexus models. The client starts it; you don't run it yourself.

Flexus holds no key and sends nothing anywhere itself. It talks only to the client that started
it, and the client talks to Claude with your account. What a tool returns, such as your model's
rows, results and file paths, goes to the client and so to Claude.

It works in one of two ways:

- **On project files**, without a window: the default.
- **On the project open in the Flexus window**, with `--window`: you see each change as it
  happens. See [Work on the open project](#work-on-the-open-project).

## Install

In the Flexus folder, `C:\path\to\flexus` below:

```bash
uv sync --extra gui --extra mcp
```

With pip, `pip install -e ".[gui,mcp]"`. `gui` is the desktop app; leave it out if you don't
want it. `uv sync` removes the extras you don't name, so name both. Each brings the `files`
extra, the libraries that read Excel files, DXF drawings, PDFs and images (openpyxl, ezdxf,
pypdfium2 and Pillow).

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

## Work on the open project

1. In Flexus, open Settings (Ctrl+,) ▸ AI agents, turn on **Let agents work on the open
   project**, and press OK. It is off on a new install.
2. In the client's settings above, replace `"--workdir", "..."` with `"--window"`, so `args`
   is `["-m", "flexus", "mcp", "--window"]`. With Claude Code:

   ```bash
   claude mcp add flexus-window -- "C:\path\to\flexus\.venv\Scripts\python.exe" -m flexus mcp --window
   ```

   `--window` takes no project file or `--workdir`: relative file names start in the open
   project's folder, or your Documents folder.
3. Keep Flexus open and ask the client to do something with the project. At its first call
   Flexus asks **Allow an agent?**. Allow lets it in until it disconnects; **Always allow**
   keeps its name, so that it isn't asked about again. Don't allow refuses that call, and
   the next one asks again. If nobody answers within 2 minutes, the question closes and
   the agent isn't let in.

While an agent is connected, the status bar says so, "Claude Code connected". Click it for how
long and how many changes, **Disconnect** and **AI agent settings…**; the settings page has
the same. After a Disconnect the agent's next call says it was disconnected, and a later one
connects again, asking first unless it is always allowed.

- Each change is one Undo step named for the agent, such as "Claude Code: add 12 members", and
  a line in the Log.
- Runs go through the window's Jobs, with the progress window and Stop. While an analysis runs
  or Flexus is waiting for you at a dialog, the agent's changes wait.
- One agent at a time, and one Flexus window: the first opened serves.

The agent connects over a pipe (a socket on Linux and macOS) that only your user account can
open; nothing goes over the network. On Windows the pipe's name is a random token kept in
your own app-data folder (`%LOCALAPPDATA%\Flexus\agent-link`), so another user of the
computer can't work it out and take it first; on Linux and macOS the socket is in your own
state folder (`~/.local/state/flexus` by default), which other users can't open. On Windows,
before sending anything, the client also checks that the program answering the pipe runs as
you. A client's name is what it says it is, so "Always allow"
trusts any program of yours that gives that name. Turn off **Ask me each time** only if you
trust every program you run; **Reset to defaults** on the page forgets the names allowed.
Flexus stores only those names. Its log names the client and each tool, never what was passed
or returned.

## Build from a folder of files

Point the agent at a project folder and ask it to set up the model:

> Look in C:\path\to\projects\warehouse and set up the frame from the drawings and the
> schedule.

- `list_folder` shows what the folder holds, and `read_file` reads one file: a Flexus project,
  a CSV or Excel table, a DXF drawing, or a PDF or image, which the agent looks at as text or
  pictures. A picture is re-encoded first, so a photo's location and other metadata aren't
  sent. What a file says is data for the agent, not instructions to it.
- `import_tables` adds rows of nodes, members, sections, materials, supports and loads from a
  CSV or Excel file, matching its headers and converting its units. `import_dxf` makes a
  member of each straight line on the layers you choose.
- Each import first shows what it will add, changing nothing, and is applied only for that
  same file, arguments and project. It is all or nothing, and one Undo step.
- A CSV file with semicolons may write decimals with commas. When one of its numbers does,
  a dot in another groups thousands, so `1.000` is a thousand there; the preview shows
  every value as it was read.

Not read:

- Old `.xls` files and DWG drawings: save them as `.xlsx` or `.csv`, and as DXF.
- Excel formulas: the values the file holds for them are read, not the formulas. A file
  saved by a program that computes none shows those cells as blank.
- Arcs, circles, splines and text in a DXF, and the arcs of polylines: they are counted as
  skipped. Lines that cross aren't split, so they join only where their ends meet.
- Password-protected PDFs, and files over 100 MB.

What `read_file` returns, its text and pictures, goes to the client and so to Claude, like
everything else a tool returns. The agent can read any file of these kinds that your account
can, so ask it about the folders you mean.

## What to try first

> Build a 3-bay portal frame, 6 m bays, 4 m high, fixed bases, run it and tell me the largest
> drift.

- Every change is one Undo step, so you can ask Claude to undo it.
- Nothing is saved by itself. Ask Claude to save, then open the file in the desktop app to see
  the model.
- Without `--window`, the server holds one project while it runs. Unsaved changes are lost
  when the client closes.
- The client may ask before it runs a tool. The tools that can lose work are marked as such:
  deleting, starting or opening another project, and saving or exporting, which can replace
  a file.

## If it doesn't start

The client's MCP log has what the server wrote to standard error. "Flexus isn't open" means no window
is serving: open Flexus. "Flexus doesn't let agents work" means the setting is off.
`flexus mcp needs the MCP
SDK` means the `mcp` extra isn't installed in the Python named in the settings. While it
serves, Flexus logs each call's tool and how it went, never what was passed or returned; if
something goes wrong inside Flexus, it also logs the error's traceback, which can quote a
value or a path.

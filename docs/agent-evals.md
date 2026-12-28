# Checks of the agent

Flexus's checks of its agent (evals) are tasks a user might type, each graded by Flexus itself:
it solves the model the agent leaves and reads the numbers (counts, supports, sections,
loads, reactions that balance them, deflections, moments, forces and frequencies). Nothing is
judged from what Claude says, but for one task that asks a question, where the number it gives
must be right. You run them on your computer, with your own sign-in. CI plays recorded runs
again, so its tests never call the API and no key is stored on GitHub.

## The tasks

| Task | What it asks for |
| --- | --- |
| `simple-beam` | A 6 m simply supported steel beam, 150 by 300 mm, under 10 kN/m |
| `cantilever` | A 3 m tube cantilever, 200 by 10 mm, with 20 kN at its tip |
| `portal-two-bay` | A portal frame of two 8 m bays, 5 m tall, with roof load and wind |
| `warren-footbridge` | A 30 m Warren truss footbridge, 3 m wide, under 5 kN/m² |
| `lattice-tower` | A 20 m square lattice tower with 10 kN at its top |
| `beam-frequency` | The first vertical bending frequency of a 10 m beam |
| `dxf-portal` | A portal frame from a DXF elevation and a section schedule (CSV) |
| `spreadsheet-frame` | A space frame from an Excel workbook and a load table (CSV) |

`flexus evals list` lists them; the whole request of each, and its checks, are in
`src/flexus/app/evals/tasks.py`. A task passes when no check fails and every check of the model
was made; its score is the checks passed of those made.

In a live run Flexus sends the task's request followed by:

> This is a check of how well you build models, run with no one to answer questions. Where the
> description leaves something open, choose a sensible value, say what you chose, and carry on
> to the end. Use only the folder {folder} for any files.

`{folder}` is the task's own folder. If a turn ends with no current results of the kind the
task asks for, Flexus says once: "There's no one here to answer questions. Make sensible
choices, finish the task and run the analysis." The agent gets the Assistant's model, system
prompt and tools, so the checks measure what you use. A tool call that names a path outside the
task's folder is refused.

## Running them

```bash
flexus evals run                      # every task
flexus evals run cantilever dxf-portal --model claude-sonnet-5-5 --budget 1
```

`run` needs the `assistant` and `files` extras (`uv sync --extra gui` has both) and signs in as
the [Assistant](agent-assistant.md) does: a key saved in Flexus, `ANTHROPIC_API_KEY` or
`ANTHROPIC_AUTH_TOKEN`, or your `ant auth login` sign-in.

It costs money, on your Claude Console account: the model's tokens at list price, and $0.08 an
hour of session time. Each task has a budget ($2.00, or `--budget`) and a time limit (15
minutes, or `--minutes`). The last step before a budget is reached can take the cost a little
past it. Before anything is sent, `run` says how many tasks, which model and the most it can
cost, and asks; `--yes` skips the question. It prints each tool call's name, and after each
task whether it passed, its cost and time, and what failed. `--show-replies` also prints
Claude's messages, which are never written.

Each task's conversation is deleted from Anthropic when the task ends, however it ends. If that
fails, `run` says so and how to delete it in the Console, where the checks' agent and
environment are called "Flexus checks". Their IDs are kept in `evals/settings.json` in your
Flexus state folder (`%LOCALAPPDATA%\Flexus` on Windows), and the runs in `evals/runs/` there,
or in `--out DIR`: each task's folder with its files, and its recording.

The task folder's full path is part of what Claude is sent, and by default it is in your user
folder, so it holds your user name. `--out` puts it elsewhere.

`run` exits with status 0 if every task passed, 1 if one failed, and 2 if it couldn't run.

## Grading a project built elsewhere

To check what Claude Desktop or Claude Code built with [`flexus mcp`](agent-mcp.md), give it a
task's request, save the project, then:

```bash
flexus evals grade beam.json --task simple-beam
```

Flexus solves the project and makes the checks of the model. A project file holds no results,
so "a current result" isn't checked, and neither is the answer to a question.

## Recordings

A recording is a JSON file of one run: the task's id and version, the model, Flexus's version,
the date (no time), whether it was live, each tool call's name and arguments, whether each
returned an error, the preview tokens that imports gave, the grade (each check's name, result
and sentence), the cost, the seconds, whether the run was nudged, reached its budget or ran out
of time, and for the frequency task the number found in the replies.

It never holds a message of yours or Claude's, a key or token, an account, agent, environment,
session, event or tool-use ID, an email address, your home folder's path or your user name.
The task folder's path is written as `{folder}`, and a path outside it as `{outside}`. Flexus
refuses to write a recording that still holds any of these, and says which kind it found. The
arguments are what Claude chose, such as names of sections or studies, so read a recording
before you share it.

`flexus evals replay RECORDING.json` makes the recording's calls again on a new project, grades
it, and says what differs. CI does the same for the reference solutions in
`tests/agent_eval_references.py` and for each recording in
`tests/data/agent_evals/recorded/`, whose README says how to add one. A recording of another
version of its task is out of date: record it again, or update it.

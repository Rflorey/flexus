# The Assistant

The Assistant is a chat panel in the Flexus window: you describe a structure, or attach files or
a folder, and Claude builds, checks and runs the model with Flexus's own tools
([`agent-tools.md`](agent-tools.md)) on the project open in the window. It is the other way in
from [`flexus mcp`](agent-mcp.md), which uses Claude Desktop or Claude Code and your Claude
plan: the Assistant uses a Claude Console account, which is billed separately.

This page says how to use the panel, and what it does with your account and data. It needs the
`assistant` extra, which `uv sync --extra gui` includes; without it the panel says so.

## The panel

The card at the right has two tabs, **Properties** and **Assistant**; command search (Ctrl+K)
finds **Show Assistant** and **New conversation** too.

- Type what you want and press Enter (Shift+Enter for a new line). Attach files or a folder with
  the paperclip, or drop them on the message box.
- Claude says what it will do, and each thing it did is listed: what it read, each change with
  **Undo**, each run. Undo on a step takes the project back to before it, undoing that change
  and every one after it; Ctrl+Z works as usual, one change at a time.
- A node or member Claude names, such as N13 or B7, is a link that selects it in the model.
- **Stop** stops Claude. **+** starts a new conversation. **⋯** deletes this conversation or
  opens the Assistant's settings.
- **Settings ▸ Assistant** has how you are signed in, with what you can do about it (sign in
  again, use another key, sign out), the model (Claude Opus 5.5,
  Sonnet 5.5 or Haiku 5.5), the budget for each conversation ($0.50 to $100.00), whether to ask
  before a run or a deletion, and Delete all conversations. A new model or budget applies from
  the next conversation.

## Signing in

Either of:

- **Sign in with Claude Console.** Flexus runs `ant auth login`, from Anthropic's `ant` program,
  which signs you in in your browser. If you haven't got `ant`, Flexus offers to install it
  ([below](#the-ant-program)). The sign-in is `ant`'s own, kept in its own folder
  (`%APPDATA%\Anthropic` on Windows). Flexus checks that its files exist, and never opens the one
  that holds the tokens.
- **Use an API key.** The key is checked with one call that costs nothing, then kept in
  Windows Credential Manager (service `Flexus`, user `Anthropic API key`), and nowhere else.

If a sign-in or key stops working, **Settings ▸ Assistant** is where to sign in again or save
another key; the error in the conversation links there.

A key saved in Flexus is used before anything else. Without one, the `ANTHROPIC_API_KEY` or
`ANTHROPIC_AUTH_TOKEN` environment variables are used if set, and then the Console sign-in.

**Sign out** deletes the saved key and stops Flexus using the Console sign-in. It doesn't run
`ant auth logout`, which would sign your other programs out too.

### The `ant` program

On Windows, choose **Install and sign in** in the box that says `ant` isn't on your computer.
Flexus downloads release 2.24.0 (12 MB) from
[Anthropic's releases on GitHub](https://github.com/anthropics/anthropic-cli/releases), puts
`ant.exe` in `%LOCALAPPDATA%\Flexus\anthropic-ant`, and goes on to your browser. It needs no
administrator rights, and changes nothing else: `PATH`, the registry and your other programs stay
as they are. To remove it, delete that folder.

`ant.exe` has no digital signature. So Flexus checks the SHA-256 of the download against the one
that Anthropic published with that release, throws away anything else, and doesn't run its copy if
the file has changed since.

If `ant` is on your `PATH` already, Flexus uses that one. On other systems than Windows, get it
from the releases page. An API key needs no `ant`.

## Cost and budget

Conversations run on Anthropic's Managed Agents (beta). You pay for the model's tokens, at its
list price, and $0.08 an hour while Claude is working. Each conversation shows what it has cost,
and has a budget, $2.00 unless you set another. At the budget Claude pauses: raise it (twice
what it was, or more if more than that is already spent) or end the conversation there. The last
step before the pause can take the cost a little past the budget.

## Asking first

Flexus asks you before Claude runs a study, and before it deletes anything, starts or opens a
project, saves or exports a file: a card in the conversation, which you answer to go on. Each
question can be turned off in Settings. If you don't allow it, Claude is told so. Each change Claude makes is one Undo step.

## What Anthropic receives and keeps

Your messages, Claude's replies, what Claude's tools return (the model's rows and results, and
what it reads from the files and folders you name, pictures too) and the names and paths of
attached files. Attached files aren't uploaded as files: Claude reads them through Flexus.

Anthropic keeps each conversation until it is deleted. **Delete this conversation** and
**Delete all conversations** (in Settings) delete them from Anthropic. A conversation made
with another kind of sign-in than the one in use is kept in the list, to delete once you sign
in with that one. Ending a conversation, or
starting a new one, doesn't. "All" means those made on this computer; others are in the Claude
Console.

The file tools refuse Anthropic's config folder (`ANTHROPIC_CONFIG_DIR`,
`%APPDATA%\Anthropic`, `~/.config/anthropic`), where `ant` keeps its sign-in, and Flexus's own
settings file.

## What is kept on this computer

- Flexus's settings: your choices (model, budget, when to ask), the IDs of the agent and
  environment Flexus made in your account, and the IDs of this computer's conversations, each
  with the kind of sign-in that made it, so that they can be deleted.
- The API key, if you saved one, in Windows Credential Manager.
- Anthropic's `ant` program, if you let Flexus install it, in `%LOCALAPPDATA%\Flexus\anthropic-ant`.

Flexus keeps no transcript. Keys, account and conversation IDs and the text of conversations are
never written to a project file, a log or a crash report: the log says what happened ("Assistant:
started a conversation", "Assistant: add_rows done"), and masks anything that looks like a key
or an ID.

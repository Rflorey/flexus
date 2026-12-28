# The Assistant

The Assistant is a chat panel in the Flexus window: you describe a structure, or attach files or
a folder, and Claude builds, checks and runs the model with Flexus's own tools
([`agent-tools.md`](agent-tools.md)) on the project open in the window. It is the other way in
from [`flexus mcp`](agent-mcp.md), which uses Claude Desktop or Claude Code and your Claude
plan: the Assistant uses a Claude Console account, which is billed separately.

This page describes what the panel does with your account and data. It needs the `assistant`
extra, which `uv sync --extra gui` includes.

## Signing in

Either of:

- **Sign in with Claude Console.** Flexus runs `ant auth login`, from Anthropic's
  [`ant` program](https://github.com/anthropics/anthropic-cli/releases), which signs you in in
  your browser. The sign-in is `ant`'s own, kept in its own folder (`%APPDATA%\Anthropic` on
  Windows). Flexus checks that its files exist, and never opens the one that holds the tokens.
- **Use an API key.** The key is checked with one call that costs nothing, then kept in
  Windows Credential Manager (service `Flexus`, user `Anthropic API key`), and nowhere else.

A key saved in Flexus is used before anything else. Without one, the `ANTHROPIC_API_KEY` or
`ANTHROPIC_AUTH_TOKEN` environment variables are used if set, and then the Console sign-in.

**Sign out** deletes the saved key and stops Flexus using the Console sign-in. It doesn't run
`ant auth logout`, which would sign your other programs out too.

## Cost and budget

Conversations run on Anthropic's Managed Agents (beta). You pay for the model's tokens, at its
list price, and $0.08 an hour while Claude is working. Each conversation shows what it has cost,
and has a budget, $2.00 unless you set another. At the budget Claude pauses: raise it (twice
what it was, or more if more than that is already spent) or end the conversation there. The last
step before the pause can take the cost a little past the budget.

## Asking first

Flexus asks you before Claude runs a study, and before it deletes anything, starts or opens a
project, saves or exports a file. Each question can be turned off in Settings. If you don't
allow it, Claude is told so. Each change Claude makes is one Undo step.

## What Anthropic receives and keeps

Your messages, Claude's replies, what Claude's tools return (the model's rows and results, and
what it reads from the files and folders you name, pictures too) and the names and paths of
attached files. Attached files aren't uploaded as files: Claude reads them through Flexus.

Anthropic keeps each conversation until it is deleted. **Delete this conversation** and
**Delete all conversations** (in Settings) delete them from Anthropic. Ending a conversation, or
starting a new one, doesn't. "All" means those made on this computer; others are in the Claude
Console.

## What is kept on this computer

- Flexus's settings: your choices (model, budget, when to ask), the IDs of the agent and
  environment Flexus made in your account, and the IDs of this computer's conversations, so
  that they can be deleted.
- The API key, if you saved one, in Windows Credential Manager.

Flexus keeps no transcript. Keys, account and conversation IDs and the text of conversations are
never written to a project file, a log or a crash report: the log says what happened ("Assistant:
started a conversation", "Assistant: add_rows done"), and masks anything that looks like a key
or an ID.

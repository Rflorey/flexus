"""The Assistant's engine: Claude, on Anthropic's Managed Agents, working on the open project
with Flexus's own tools, for the window's Assistant panel.

- account: which credential is in use, signing in and out, saving an API key;
- settings: what is kept on this PC;
- provision: the agent and environment, made once per account;
- conversation: one session, its events read and sent in threads of their own;
- chat: the conversation as the panel shows it, with asking first, steps and Undo;
- asking, steps, prompt, errors: the words.

Nothing here imports a UI toolkit. The anthropic and keyring packages (the assistant extra)
are imported only when used, so this package imports without them. Nothing of a conversation
is kept on disk, and nothing is logged but what happened: no key, ID, argument or text.
"""

# Recorded runs of the agent's evals

Each `*.json` here is a run of one task with Claude, which the tests play again and grade,
with no call to the API (see [docs/agent-evals.md](../../../../docs/agent-evals.md)).

To add one:

1. Run `flexus evals run TASK`. It prints where it wrote the recording.
2. Read the recording through. It holds the tool calls and their arguments, which Claude
   chose, so check that nothing in them is personal. Flexus refuses to write one that holds
   what looks like a key, an ID, an email address, your home folder's path or your user
   name, but it can't know every personal detail.
3. Copy it here, named for its task and date, and run the tests.

A recording of an older version of its task fails the tests: record it again, or remove it.

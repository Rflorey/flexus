"""Flexus's tools served over MCP, the Model Context Protocol, for Claude Desktop, Claude Code
and other clients, which sign in with the user's own account: ``flexus mcp``.

flexus.mcp.server makes an MCP server of a flexus.app.agent.Toolbox and serves it over
standard input and output. It needs the MCP SDK, which only the ``mcp`` extra installs, so
this module imports nothing, and only the ``flexus mcp`` command loads the server. Flexus holds
no key and makes no network call: the client is what talks to a model. The setup is in
docs/agent-mcp.md.
"""

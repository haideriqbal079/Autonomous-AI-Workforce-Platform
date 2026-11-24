"""In-repo MCP servers (stdio JSON-RPC) for the initial tool set.

Each module exposes ``SERVER`` (a :class:`ServerSpec`) and a ``main()`` entry
point, so it runs as ``python -m app.mcp_servers.<name>``. Servers are plain
subprocesses: they never share the worker's memory or credentials beyond the
explicitly-passed environment.
"""

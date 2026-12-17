# Tool & MCP Integration Strategy

## Principles

1. **Every tool call is registry-mediated.** Agents ask the shared tool registry for a tool; the registry enforces the agent's allowlist and the tool's `risk_class` before execution. Allowlists are enforced in code, never by prompting.
2. **Every tool call is audited** — server, tool name, redacted args digest, status, duration → `tool_calls` table.
3. **Tool results are untrusted data.** They are wrapped in delimiters and passed as observations; agents are instructed (and state schemas designed) so tool output can never inject new goals into the workflow.

Status: **implemented (Phase 3); `db-readonly` added in Phase 4.**
`web-search`, `filesystem` and `db-readonly` are in-repo stdio servers
(`backend/app/mcp_servers/`); `sandbox-exec` is the built-in execution
boundary, allowlisted like a server but executed by `SandboxClient` in the
worker (never as an MCP server process).

## MCP servers (initial set)

| Server | Provides | Used by | Risk class |
|---|---|---|---|
| `web-search` | Search queries, result snippets, bounded article text for canonical Wikipedia URLs | Research Analyst | auto |
| `filesystem` | Scoped read/write inside the project workspace | Software Engineer, Data Analyst | write: approval_required; read: auto |
| `db-readonly` | Parameterized SELECT against the project's analytics DB | Data Analyst | auto (read-only role) |
| `sandbox-exec` | Run code in the ephemeral Docker sandbox (built-in tool, not a server process) | Software Engineer, QA Engineer, Data Analyst | approval_required (first run per task), then auto within that task; `SANDBOX_EXEC_POLICY=auto` is the development default |

Anything that leaves the system boundary (email, Slack, external APIs, writes outside the workspace) starts as `forbidden` and is promoted deliberately, with a policy entry and audit note — deny by default.

## Architecture in code

- `integrations/mcp_client.py` owns connections to MCP servers: startup/shutdown lifecycle, health checks, retries, and timeouts. One client instance per server, injected into the registry.
- MCP child processes receive only OS runtime variables needed to launch (`PATH`, temp paths, locale, and Windows system paths) plus variables explicitly set in that server's `MCP_SERVERS` configuration. Worker credentials, database URLs, and other inherited secrets are not forwarded.
- `agents/shared/tool_registry.py` exposes `get_tools(agent) -> list[Tool]` filtered by the `mcp_tools` allowlist table + built-in tools (sandbox). Agents receive ready `Tool` objects bound to their identity; they cannot construct raw MCP calls. `forbidden` entries are never handed out (and invoking one fails explicitly), `approval_required` is scoped to the task/run, and every attempt is audited with a **redacted** args digest (`tool_calls` when an `agent_run_id` exists, plus `audit_log`) — raw arguments are never stored. Startup loads the allowlist and caches advertised tool schemas; an unavailable server degrades to "tool missing", never a worker crash.
- `web-search` exposes `search(query, limit)` and `fetch(url)` (Wikipedia API today; swap the provider inside the server). Fetch accepts only HTTPS `en.wikipedia.org/wiki/...` URLs, streams a capped response, and returns plain text. It cannot fetch arbitrary hosts or follow user-controlled redirects. `filesystem` exposes `read_file`/`list_dir`/`write_file`, hard-scoped to `MCP_FILESYSTEM_ROOT` (`MCP_FILESYSTEM_ROOT`, default `data/workspace`): traversal, absolute paths, drive-relative paths and symlink escapes are rejected; reads/writes are byte-capped.
- `db-readonly` exposes `list_tables()`, `sample_table(table, limit)` and `query(sql, params)` over the SQLite analytics DB at `MCP_DB_PATH` (default `data/analytics.db`; absent DB degrades to "not configured"/an empty list, never a crash). It opens the file through SQLite's read-only URI mode (`mode=ro`) and sets `PRAGMA query_only`, rejects comments before parsing, allows one `SELECT`/`WITH` statement per call with at least one trailing semicolon tolerated, quotes table names from `sqlite_master` rather than interpolating model output, caps results at 200 rows and aborts runaway statements with a progress-handler budget. The Data Analyst wraps output as untrusted data.
- The **sandbox is not "just another tool"**: it is a hard execution boundary. `integrations/sandbox.py` enforces a digest-pinned runtime, no network, resource caps, timeouts, and captures stdout/stderr/exit code/files as artifacts. Agents only ever see a client API, never Docker directly. The Data Analyst image is separately built from the same digest-pinned base with pinned primary library versions.
- Adding a capability = add/enable an MCP server + allowlist row + risk classification. No agent code changes — that is the point of the MCP boundary.

## LLM provider strategy (Groq, via `LlmGateway`)

- Single `LlmGateway` (see `docs/ARCHITECTURE.md` §2): provider-agnostic OpenAI-compatible client — **Groq is the initial provider** (`https://api.groq.com/openai/v1`, `GROQ_API_KEY`/`GROQ_BASE_URL`/`GROQ_MODEL` env vars); per-agent model config, JSON/structured-output enforcement for schema-validated steps, retries with backoff, fallback model per agent, hard per-workflow cost caps that fail loudly. OpenRouter/OpenAI can be added later via configuration only — agents never import a provider SDK.
- All calls logged to `llm_calls` with token and cost accounting; gateway exposes spend-per-workflow used by the budget policy.

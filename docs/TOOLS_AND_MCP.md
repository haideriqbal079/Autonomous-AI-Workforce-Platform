# Tool & MCP Integration Strategy

## Principles

1. **Every tool call is registry-mediated.** Agents ask the shared tool registry for a tool; the registry enforces the agent's allowlist and the tool's `risk_class` before execution. Allowlists are enforced in code, never by prompting.
2. **Every tool call is audited** — server, tool name, redacted args digest, status, duration → `tool_calls` table.
3. **Tool results are untrusted data.** They are wrapped in delimiters and passed as observations; agents are instructed (and state schemas designed) so tool output can never inject new goals into the workflow.

## MCP servers (initial set)

| Server | Provides | Used by | Risk class |
|---|---|---|---|
| `web-search` | Search queries, result snippets | Research Analyst | auto |
| `web-fetch` | Fetch page content (sanitized to text) | Research Analyst | auto |
| `filesystem` | Scoped read/write inside the project workspace | Software Engineer, Data Analyst | write: approval_required; read: auto |
| `db-readonly` | Parameterized SELECT against the project's analytics DB | Data Analyst | auto (read-only role) |
| `sandbox-exec` | Run code in the ephemeral Docker sandbox | Software Engineer, QA Engineer, Data Analyst | approval_required (first run per task), then auto within that task |

Anything that leaves the system boundary (email, Slack, external APIs, writes outside the workspace) starts as `forbidden` and is promoted deliberately, with a policy entry and audit note — deny by default.

## Architecture in code

- `integrations/mcp_client.py` owns connections to MCP servers: startup/shutdown lifecycle, health checks, retries, and timeouts. One client instance per server, injected into the registry.
- `agents/shared/tool_registry.py` exposes `get_tools(agent) -> list[Tool]` filtered by the `mcp_tools` allowlist table + built-in tools (sandbox). Agents receive ready `Tool` objects bound to their identity; they cannot construct raw MCP calls.
- The **sandbox is not "just another tool"**: it is a hard execution boundary. `integrations/sandbox.py` enforces image pinning, no network, resource caps, timeouts, and captures stdout/stderr/exit code/files as artifacts. Agents only ever see a client API, never Docker directly.
- Adding a capability = add/enable an MCP server + allowlist row + risk classification. No agent code changes — that is the point of the MCP boundary.

## LLM provider strategy (Groq, via `LlmGateway`)

- Single `LlmGateway` (see `docs/ARCHITECTURE.md` §2): provider-agnostic OpenAI-compatible client — **Groq is the initial provider** (`https://api.groq.com/openai/v1`, `GROQ_API_KEY`/`GROQ_BASE_URL`/`GROQ_MODEL` env vars); per-agent model config, JSON/structured-output enforcement for schema-validated steps, retries with backoff, fallback model per agent, hard per-workflow cost caps that fail loudly. OpenRouter/OpenAI can be added later via configuration only — agents never import a provider SDK.
- All calls logged to `llm_calls` with token and cost accounting; gateway exposes spend-per-workflow used by the budget policy.

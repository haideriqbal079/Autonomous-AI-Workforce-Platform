# AGENTS.md

Project: **Autonomous AI Workforce Platform** — enterprise multi-agent platform (FastAPI + LangGraph backend, React frontend, Postgres/Redis, Docker sandbox, MCP tools, OpenRouter LLM access).

**No application code exists yet.** The system is fully designed in `docs/`:

- `docs/ARCHITECTURE.md` — system topology, stack decisions, agents, workflow, security (read first)
- `docs/DATA_MODEL.md`, `docs/REPO_STRUCTURE.md`, `docs/TOOLS_AND_MCP.md`, `docs/TESTING.md`, `docs/ROADMAP.md`

Rules while the project is in design/early-build phase:

- Implementation follows `docs/ROADMAP.md` phases, in order. Do not build ahead of the current phase or generate the whole application at once.
- Architecture docs are the contract; change them in the same PR as any code that deviates.
- Keep guidance here high-signal only — exact commands and non-obvious conventions get added as scaffolding actually lands and is verified.

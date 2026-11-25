# Repository Structure

Monorepo with three top-level apps (`backend`, `frontend`) plus infra and docs. Backend is a **modular monolith**: `agents/` packages are isolated from each other and depend only on `agents/shared/` — this is what keeps a future split into services possible.

```
backend/
  app/
    main.py                  # FastAPI factory, lifespan (db, redis, gateway init)
    cli.py                   # operational CLI: create users, roles, activation, password reset
    core/                    # config (pydantic-settings), security (JWT, RBAC), logging
    api/                     # routers only: thin controllers
      projects.py workflows.py tasks.py approvals.py agents.py ws.py auth.py
    schemas/                 # Pydantic request/response models (mirrored in frontend TS types)
    db/
      models.py              # SQLAlchemy ORM models
      repositories/          # all DB queries live here; routers/services never write raw SQL
    services/                # domain logic: workflows, approvals, auth/users, security audit, artifacts/diff, tool audit
    mcp_servers/             # in-repo stdio MCP servers (web_search, filesystem)
    agents/
      shared/                # the ONLY cross-agent code: base agent, llm gateway, tool registry,
                             # prompts loader, state schema, message envelope
      orchestrator/          # supervisor graph, planner loop, scheduler (DAG execution)
      project_manager/       # graph + prompt + schemas for one agent
      research_analyst/
      software_engineer/
      data_analyst/
      qa_engineer/
      code_reviewer/
    integrations/
      llm_gateway.py         # LlmGateway: provider-agnostic LLM access — routing, retries, cost accounting
      mcp_client.py          # MCP lifecycle: stdio transport, health, retries, timeouts
      sandbox.py             # Docker sandbox runner client
    workers/
      main.py                # arq worker settings
      tasks.py               # run_workflow, resume_workflow, timeout sweeper
  alembic/                   # migrations (incl. LangGraph checkpoint tables)
  tests/
    unit/                    # pure logic, mocked LLM/tools
    integration/             # testcontainers: postgres, redis, docker sandbox
    evals/                   # agent-quality datasets and harness (see docs/TESTING.md)
  pyproject.toml             # uv-managed; ruff + mypy; single dependency source of truth

frontend/
  src/
    api/                     # typed client generated from OpenAPI spec
    features/                # vertical slices: auth/, projects/, workflows/, tasks/, approvals/, users/
    components/              # shared presentational components only
    hooks/  stores/  routes/
  package.json               # pnpm; vite; vitest; eslint+prettier

infra/
  docker/                    # Dockerfiles: api, worker, frontend, sandbox-runner
  docker-compose.yml         # dev environment (api, worker, postgres, redis, sandbox, frontend)
ops/                         # observability config (OTel collector, Grafana dashboards)
docs/                        # the architecture documents you are reading
```

Boundary rules (enforced in review; candidates for an import-linter config later):

- `agents/<name>/` may import only from `agents/shared/`, `schemas/`, `db/repositories/`, and `integrations/` — never from another agent's package and never from `api/`.
- `api/` routers never contain agent or LLM logic; they delegate to `services/`.
- All LLM access goes through `integrations/llm_gateway.py` (Groq as the initial provider; OpenAI-compatible, provider-agnostic); all tool access through the tool registry. No `httpx` calls to an LLM provider from anywhere else, and no agent imports a provider SDK.
- Frontend mirrors backend response schemas; regenerate the typed API client on schema change rather than hand-editing.

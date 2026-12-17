# Project status

Updated 2026-12-17. This records the state verified in the local development
environment, not a claim that every feature is production-ready.

## Completed and verified

- Python 3.12 backend environment and declared packages are installed. Node.js
  and npm are installed; frontend dependencies are present from the lockfile.
- Docker daemon is running. The Compose PostgreSQL 16 and Redis 7 containers
  are healthy on ports 5432 and 6379. A non-destructive PostgreSQL transaction
  and Redis `PING` both succeeded.
- Alembic migrations apply through `0008_web_fetch_tool`; the head is
  current and `alembic check` reports no new operations. The Alembic URL
  escaping issue with percent-encoded credentials was corrected. Checkpoint
  tables are excluded from application autogeneration and the audit model now
  matches the migration's trace fields.
- API and arq worker run locally. Readiness verifies PostgreSQL, Redis, and the
  worker's expiring arq heartbeat. The live response reported all three as
  healthy. An arq ping job completed successfully.
- Authenticated login, project creation/listing, and MCP inventory requests
  succeeded against the local database. A local admin and one test project
  remain in the local database; they were not removed.
- Added an authenticated `GET /api/agents` catalog backed by the actual agent
  registry. The Workforce page now shows only registered agents and their
  backend-reported model/status. With the LLM key empty, the registry is empty
  and the page explains why.
- The Settings page reports API runtime plus PostgreSQL, Redis, and worker
  readiness. The MCP page is linked from navigation and displays configured
  inventory, without claiming the MCP server processes were health-probed.
- Dashboard project, audit, approval, and cost figures use API responses.
  Permission or service errors leave unavailable KPI values blank instead of
  substituting sample numbers. Hardcoded agent distribution and active/ready
  claims were removed from the main Workforce page.
- `docs/ROADMAP.md` now resolves the Phase 3/Phase 4 sequencing conflict.
- The Windows worker was unable to start MCP stdio children because arq uses a
  selector loop, which does not support asyncio subprocess pipes. Added a
  threaded stdio transport for Windows. The worker now starts `web-search`,
  `filesystem`, and `db-readonly` successfully, and MCP children receive only
  runtime essentials plus explicitly configured variables (no inherited API
  keys, database URLs, or JWT secret).
- Added the documented `web-search/fetch` tool with HTTPS Wikipedia-only URL
  validation, bounded response sizes, and no arbitrary-host redirects. An
  additive Alembic migration seeds it for the Research Analyst. The live
  registry now exposes `search` and `fetch` to that agent.
- Built `ai-workforce-data-sandbox:latest` from the digest-pinned Python base.
  Ran both the default sandbox and Data Analyst image through `SandboxClient`;
  they executed as UID 65534 with the expected NumPy, pandas, and matplotlib
  versions. Sandbox unit tests: **11 passed**.
- Targeted MCP and URL-safety tests: **20 passed**. The MCP stdio handshake
  now runs under the active Windows selector event loop instead of being
  skipped.
- The last complete backend unit run before the latest MCP transport and web
  fetch changes was **320 passed, 1 skipped**; Ruff and mypy passed across 121
  source files. After the latest changes, focused sandbox tests passed (**11**)
  and focused MCP/URL tests passed (**20**); Ruff and mypy passed for changed
  backend modules.
- The last Docker-backed integration run before migration `0008` and the MCP
  changes passed **48 tests**. Coverage includes migrations, readiness,
  authentication/RBAC, workflow lifecycle and dispatch, persistence,
  observability, and datasets. The suite emitted upstream deprecation warnings
  for testcontainers imports, Alembic path configuration, arq close, and
  FastAPI's 422 constant. The new migration was applied locally and
  `alembic check` reports no pending operations.
- Frontend ESLint passed with no remaining lint errors or warnings. Vitest:
  **11 tests passed across 7 files**, including workflow failure display,
  asynchronous task-status refresh, and agent/worker-readiness submission blocking.
  TypeScript check and production Vite build
  passed. Vite
  returned HTTP 200, and its `/api` proxy reached the API with HTTP 200.
- Fixed the approval card buttons, which previously only changed local selection
  state and never called the decision endpoint. Clicking Approve or Reject now
  submits the selected decision directly; the approval inbox polls for server
  state and reloads after decision errors. Regression tests verify submission
  and the plain-language explanation for QA failure escalations. Frontend
  verification after this fix: **11 tests passed**, ESLint passed, and the
  production build passed.
- No LLM key was changed by the assistant. No provider response was received
  and no AI output was fabricated.
- The real worker path was checked against the latest local workflow: the API
  and worker were healthy, but the run terminated before planning because no
  LLM agents were registered while the provider key was empty. The workflow
  was persisted as `failed`, with zero tasks, zero agent runs, zero LLM calls,
  one failure report, and a `research_failed` audit event. This is a verified
  failure path, not a successful AI execution.
- After the user configured the Groq key and both API and worker restarted,
  all six agents registered. A submitted workflow attempted the real provider
  request three times, but the environment could not establish outbound HTTPS
  to Groq (`All connection attempts failed`). It produced one failed LLM-call
  record before planning, zero tasks, and no agent runs. The row was corrected
  from a stale `running` status to terminal `failed` with a report and audit
  event.
- arq does not retry generic exceptions by default. Worker task handling now
  raises bounded `arq.Retry` for transient failures; permanent configuration,
  authentication, and request errors terminate immediately. Added retry
  regression coverage (**6 focused backend unit tests passed**).
- Uvicorn logged WebSocket query strings containing the frontend session token.
  Added a redaction filter for Uvicorn access/error loggers and a regression
  test. Task creation now checks worker readiness as well as agent registration
  so prompts are not queued when no worker heartbeat is available.
- The task list now refreshes asynchronous workflow statuses every five
  seconds. Workflow detail no longer labels a closed terminal event stream
  "Offline", describes planning instead of showing "Pending", and displays
  the persisted failure reason and no-task explanation.
- A private JWT secret was generated in the ignored local `backend/.env`, so
  local API restarts no longer invalidate tokens through an ephemeral secret.
- Live approval workflow check: a plan approval was recorded as approved and
  the worker resumed execution. Implementation and review advanced to QA; QA
  then raised a separate pending failure escalation because it did not verify
  the tool output on normal and empty files. The workflow is therefore still
  `waiting_approval`. This escalation has not been decided automatically.

## Incomplete or blocked

- The selected Groq key is present and the API/worker register all six agents.
  Provider authentication and successful AI execution remain unverified. The
  worker process launched in this managed execution environment cannot make
  outbound HTTPS connections, even though the user's PowerShell TCP test to
  port 443 succeeded. Run the worker in the user's normal PowerShell
  environment to use that network path. No AI output was fabricated.
- A complete provider-backed workflow through PM, specialist execution,
  approval, code review, QA, and revision remains unverified. Existing
  graph/unit and Docker-backed integration tests cover control flow using test
  doubles.
- Wikipedia search/fetch schemas and MCP execution plumbing were verified
  locally, but the external Wikipedia HTTP request was not made in this check.
- MCP inventory reflects configured/enabled server definitions only. It does
  not ping MCP processes or confirm every agent's effective tool allowlist.
- A complete browser-driven login-to-approval workflow was not run. A genuine
  successful LLM workflow remains unverified until the worker can make HTTPS
  requests to the configured provider; no AI response was simulated.
- The integration suite currently reports 82 deprecation warnings from
  dependencies and legacy API constants; tests still pass.
- Phase 5 deployment work remains environment-specific: managed Postgres/Redis,
  object storage for multi-replica artifacts, load balancer and worker scaling,
  disaster-recovery restore drill, and production SLO/load tests require a
  deployment target and infrastructure credentials.

Frontend, backend liveness, lint/build, and the unit suite can run without
Docker. Database-backed API operations and the arq worker need PostgreSQL and
Redis; those services are currently provided by the two Compose containers.

## Current local service state

- Docker Compose services `postgres` and `redis`: running and healthy.
- API: `http://127.0.0.1:8001`.
- Vite frontend: `http://127.0.0.1:5173`.
- arq worker: stopped in this execution environment because its outbound
  network is restricted. Start it from the user's normal PowerShell session.
- `GROQ_API_KEY` is present; its value was not displayed. Outbound HTTPS to
  Groq is unavailable from this environment. The sandbox image
  was built without deleting any Docker images, containers, volumes, or
  database data.

## Local startup commands

Run these from the repository root unless noted. The ignored local `.env` and
`backend/.env` have already been created for this checkout. For a fresh clone,
copy `.env.example` to `.env`, set a local PostgreSQL password, and set the same
connection values in `backend/.env`. Leave the LLM key empty unless you intend
to enable paid provider calls.

Start only the database and queue services (no image build):

```powershell
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d postgres redis
```

The Data Analyst image is already built in this checkout. If it is absent in a
fresh environment, build only that sandbox image with:

```powershell
docker build -f infra/docker/Dockerfile.data-sandbox -t ai-workforce-data-sandbox:latest .
```

Backend terminal:

```powershell
Set-Location backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001 --reload
```

Worker terminal, from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m arq app.workers.main.WorkerSettings
```

Frontend terminal, from `frontend/`:

```powershell
npm ci
.\node_modules\.bin\vite.cmd --host 127.0.0.1
```

Check API liveness and full readiness:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/health
Invoke-RestMethod http://127.0.0.1:8001/api/health/ready
```

Stop the API, worker, and frontend with Ctrl+C in their terminals. To stop the
database containers while preserving their data, use:

```powershell
docker compose --env-file .env -f infra/docker/docker-compose.yml stop postgres redis
```

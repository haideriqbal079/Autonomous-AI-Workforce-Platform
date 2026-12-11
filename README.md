# Autonomous AI Workforce Platform

Enterprise-grade multi-agent AI platform where specialized AI agents (project manager, research analyst, software engineer, data analyst, QA engineer, code reviewer) collaborate under a central orchestrator, with human approval gates at risky steps.

**Status: Phases 0–4 implemented.** A goal becomes a validated PM plan, executes across Research Analyst, Data Analyst (uploaded CSV datasets, pandas sandbox, charts) and sandboxed Software Engineer tasks, passes mandatory Code Reviewer + QA gates (with a bounded revise loop), and completes behind human approval. Every endpoint requires a signed JWT, with role-based access (`admin/manager/developer/viewer`) and ownership scoping. Per-workflow cost rollups, an audit-log viewer and deterministic workflow traces are surfaced through the API and UI. Architecture lives in [`docs/`](docs/) — read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) first; phase status is in [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Stack

FastAPI (async) · SQLAlchemy 2.0 + Alembic · PostgreSQL 16 · Redis 7 · arq workers · React 18 + Vite + TypeScript · Docker · Groq via `LlmGateway` (Phase 1+; OpenRouter/OpenAI addable via config)

## Quickstart (Docker)

```bash
cp .env.example .env      # then edit: set POSTGRES_PASSWORD (required)
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build
```

Create the first administrator before signing in (passwords are read from stdin, never
argv), then log in at http://localhost:3000:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml exec api \
  uv run python -m app.cli create-user --email you@example.com --role admin --password-stdin
```

For staging/production also set `JWT_SECRET` (≥32 chars) in `.env`; the API refuses to
start in production without it. Development generates an ephemeral secret per process,
so tokens become invalid on restart.

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| API | http://localhost:8000 |
| API docs (OpenAPI) | http://localhost:8000/api/docs |

The API runs database migrations automatically on startup. Verify with:

```bash
curl http://localhost:8000/api/health        # liveness
curl http://localhost:8000/api/health/ready  # postgres + redis connectivity
```

## Local development (without Docker)

Prerequisites: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22, and running Postgres + Redis.

**Backend** (from `backend/`):

```bash
uv sync                        # create venv from uv.lock
uv run alembic upgrade head    # apply migrations
uv run python -m app.cli create-user --email you@example.com --role admin --password-stdin
uv run uvicorn app.main:app --reload   # API on :8000
```

**Worker** (from `backend/`):

```bash
uv run arq app.workers.main.WorkerSettings
```

**Frontend** (from `frontend/`):

```bash
npm install
npm run dev        # dev server on :5173, proxies /api to :8000
```

Environment: copy `.env.example` to `backend/.env` (backend) and/or `.env` (compose) — see the comments in that file. Secrets never reach the frontend or the repo.

## Repository layout

See [`docs/REPO_STRUCTURE.md`](docs/REPO_STRUCTURE.md) for the full structure and boundary rules. Short version: `backend/app` (FastAPI modular monolith, agents, integrations, MCP servers), `frontend/src` (React shell), `infra/docker` (compose + Dockerfiles), `docs/` (architecture).

## Commands

| Task | Command (directory noted) |
|---|---|
| Lint backend | `uv run ruff check .` (`backend/`) |
| Typecheck backend | `uv run mypy app` (`backend/`) |
| Unit tests | `uv run pytest tests/unit -q` (`backend/`) |
| Golden-task evals | `uv run pytest tests/evals -q` (`backend/`, needs real LLM credentials; sandboxed cases also need Docker) |
| Integration tests | `uv run pytest tests/integration -q -m integration` (`backend/`, needs Docker) |
| New migration | `uv run alembic revision --autogenerate -m "..."` (`backend/`) |
| User admin CLI | `uv run python -m app.cli --help` (`backend/`) |
| Lint frontend | `npm run lint` (`frontend/`) |
| Build frontend | `npm run build` (`frontend/`) |

CI (`.github/workflows/ci.yml`) runs: ruff → mypy → unit → integration (backend), eslint → build (frontend), matching the gate order in `docs/TESTING.md`.

## Engineering rules (short version)

- Configuration only via environment variables (`app/core/config.py`); never hardcode secrets; never expose env vars to the frontend.
- Routers are thin; business logic in `app/services/`; DB access only in `app/db/repositories/`; all LLM access goes through the gateway (Phase 1).
- Docs are the contract: code changes that deviate from `docs/` update the docs in the same change.

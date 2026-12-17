# Phased Implementation Roadmap

Each phase ends with something demoable end-to-end. No phase starts before the previous one's exit criteria are met. Architecture docs are updated in the same PR as the code that changes them.

## Phase 0 — Foundations
Repo scaffolding: backend FastAPI skeleton + config, Alembic + full documented schema, arq worker skeleton, `docker-compose` (api, worker, postgres, redis), CI pipeline with the documented gate order, React + Vite shell (health + projects views).
*Change note: JWT login moved to Phase 2 (with the approval UI); Phase 0 ships the `users` table and an unauthenticated projects API so the schema contract exists early.*
**Exit**: `docker compose up` → user sees an empty projects list and can create projects; health checks green; CI green.

## Phase 1 — Vertical slice: Orchestrator + one agent
LangGraph supervisor graph with Postgres checkpointer; `LlmGateway` (Groq first; provider-agnostic) with cost accounting; **Research Analyst only**; workflow lifecycle API (`create → run → events via WebSocket → completed`); artifacts written by reference; frontend workflow detail view with live event stream.
**Exit**: a user submits a research goal and watches a real multi-step research workflow complete, resumable across a worker restart (checkpoint proven by killing the worker mid-run).
**Status: LANDED** (sync slice + arq worker; Research Analyst golden eval in `tests/evals/`).

## Phase 2 — Planning + second specialist + approvals
Project Manager agent producing validated task DAGs; DAG scheduler (dependencies, bounded parallelism, retries, replan budget); approval gates via LangGraph `interrupt` + `approvals` API + UI approval inbox; failure → replan → escalate path fully working.
**Exit**: a goal becomes a PM plan (user-editable), executes across Research Analyst tasks, pauses for a human approval, and completes.
**Status: LANDED**. Change notes (vs. the Phase 1 text description): workflows are created in `planning` with **no pre-created task** — the PM owns step 1 and its plan persists the task DAG; plan approval decisions accept an optional user-**edited plan** (`edited_plan`, semantically validated, persisted as a new plan revision); planning-time PM LLM calls are cost-attributed via `llm_calls.workflow_id` (migration `0004`); the per-workflow token cap is one shared counter charged by both PM and task gateways; golden eval for the PM in `tests/evals/test_planning_golden.py`.

## Phase 3 — Builder agents + sandbox + review gates
Docker sandbox runner; Software Engineer producing code artifacts executed in sandbox; QA Engineer running acceptance tests; Code Reviewer as mandatory gate for code tasks; artifact diff viewer in frontend; MCP client + first servers (`web-search`, `filesystem` scoped, `sandbox-exec`).
**Exit**: a small software task (e.g., "build X per this spec") flows PM → Engineer → Reviewer → QA → done, with all generated code executed only in the sandbox.
**Status: IMPLEMENTED (source and unit tests); infrastructure-dependent behavior still requires runtime verification.** Docker sandbox runner (`integrations/sandbox.py`), Software Engineer agent, generalized specialist dispatch, independent Code Reviewer and QA Engineer, mandatory review/QA gates, bounded revision loop, MCP client and allowlist/risk/audit enforcement, first servers (`web-search`, scoped `filesystem`) plus built-in `sandbox-exec`, and artifact diff UI are present. Golden-task evals require real model credentials and sandbox infrastructure. **Next: Phase 5.**

## Phase 4 — Data Analyst + full integration + observability
Data Analyst (uploads, db-readonly MCP, pandas sandbox runs, chart artifacts); OTel tracing + LLM tracing to Langfuse; per-workflow cost dashboards; audit log viewer; RBAC hardening.
**Exit**: an analytics goal produces charts in the UI; every step traceable from the UI to the LLM call.
**Status: IMPLEMENTED (source and unit tests); runtime integration depends on PostgreSQL and Redis.** Authentication/RBAC, ownership scoping, audit security events, admin management, password change, and WebSocket token propagation are implemented. Integration test modules exist but require infrastructure; see `PROJECT_STATUS.md` for current execution evidence.

Data Analyst slice: project-owned CSV uploads (`datasets` table + `POST/GET /api/datasets`, id-derived on-disk names, UTF-8/row/column validation, attach-once at workflow creation), a `plan → inspect → code → execute → report` agent that copies attached files into the sandbox workspace and runs generated pandas/matplotlib programs in the dedicated hardened image (`infra/docker/Dockerfile.data-sandbox`), with every number/chart/execution fact assembled in code from files the program actually wrote. The `db-readonly` stdio MCP server (`list_tables`, `sample_table`, `query`) opens SQLite in `mode=ro` + `PRAGMA query_only`, rejects comments/multiple statements/non-SELECT, and row-caps results; the Data Analyst receives it as untrusted observations. Observability: deterministic `uuid5` trace ids per workflow (`app/core/tracing.py`) stored on `llm_calls`/`tool_calls`/`audit_log`, optional best-effort OTLP and Langfuse export (no prompts/secrets), per-call pricing from `LLM_MODEL_PRICING` (unpriced calls are surfaced, never guessed), and `GET /api/costs`, `GET /api/audit`, `GET /api/workflows/{id}/trace` plus artifact-content serving. Frontend adds dataset upload/selection, chart/artifact viewer, cost dashboard (`#/costs`), audit viewer (`#/audit`) and a workflow trace panel. Migration `0007`; coverage in `tests/unit/test_data_analyst.py`, `test_db_readonly.py`, `test_datasets.py`, `test_observability_primitives.py`, `tests/integration/test_phase4_observability.py`, and the Data Analyst golden eval. **Next: Phase 5 (production hardening).**

## Phase 5 — Production hardening
Production deployment (managed Postgres/Redis, object storage for artifacts, LB, worker autoscaling by queue depth), secrets management, rate limiting, multi-tenancy review, load test (concurrent workflows), disaster-recovery drill (restore Postgres → in-flight workflows resume from checkpoints), nightly eval suite in production config.
**Exit**: deployed to a staging environment with SLOs on workflow success rate and cost per workflow.

## Standing rules during implementation
- One phase (or fewer) per PR series; small PRs.
- Every agent lands with: graph + prompt + schema, unit/graph tests, and at least one golden-task eval case — no agent merges "untested".
- No application code before Phase 0 scaffolding exists; architecture changes go through the docs first.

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
**Status: COMPLETE.** Docker sandbox runner (`integrations/sandbox.py`), Software Engineer agent (sandbox execution + honest execution evidence), generalized specialist dispatch (`shared/tasks.py` + bounded artifact pass-through), Code Reviewer agent (`review.json`, derived verdict, blocking vs non-blocking findings), QA Engineer agent (`qa_report.json`, independent sandboxed test execution with a code-derived `passed`/`failed`/`blocked` verdict), mandatory review/QA gate wiring + bounded revise loop (`orchestrator/gates.py`; blocked gates escalate, never revise code), MCP client (`integrations/mcp_client.py`; stdio lifecycle, health, retries/timeouts) with allowlist/risk/audit enforcement (`agents/shared/tool_registry.py`), first servers (`web-search`, scoped `filesystem`) plus the built-in `sandbox-exec` boundary, and the artifact diff viewer (`GET /api/workflows/{id}/artifacts/{artifact_id}/diff` + UI). The Research Analyst now consults `web-search` as untrusted observations when the allowlist enables it. Golden-task evals cover the three new agents (`tests/evals/`: sandboxed build for the Software Engineer, seeded-bug detection for QA, labeled vulnerable/clean diffs for the Code Reviewer). **Next: Phase 4.**

## Phase 4 — Data Analyst + full integration + observability
Data Analyst (uploads, db-readonly MCP, pandas sandbox runs, chart artifacts); OTel tracing + LLM tracing to Langfuse; per-workflow cost dashboards; audit log viewer; RBAC hardening.
**Exit**: an analytics goal produces charts in the UI; every step traceable from the UI to the LLM call.
**Status: IN PROGRESS — authentication/RBAC slice landed.** Every HTTP and WebSocket endpoint is authenticated (`app/api/deps.py`; WebSocket via `?token=`, closed with 4401/4404). JWT access tokens (HS256, stdlib implementation in `app/core/security.py`) + scrypt password hashing, Redis-backed login throttling that fails open, and a `developer` role added to the RBAC matrix (`app/core/permissions.py`). Ownership scoping gives developers only their own projects/workflows/approvals (foreign resources are 404, not 403); managers decide approvals; admins manage users and cannot deactivate/demote themselves or remove the last active admin. Security events (login outcomes, user/role changes, authorization denials, logouts) go to the append-only `audit_log`. First admin via `python -m app.cli` or the optional non-destructive `BOOTSTRAP_ADMIN_*` startup bootstrap; migration `0006`. Frontend: login screen, session restore, role-aware write/decide affordances, admin user management (`#/users`: create, role change, activate/deactivate, password reset), self-service password change (`#/account`), and token propagation to the event WebSocket. Integration coverage in `tests/integration/test_auth.py`; unit coverage for hashing/tokens/RBAC. **Next: Data Analyst, OTel/Langfuse tracing, cost dashboards, audit viewer.**

## Phase 5 — Production hardening
Production deployment (managed Postgres/Redis, object storage for artifacts, LB, worker autoscaling by queue depth), secrets management, rate limiting, multi-tenancy review, load test (concurrent workflows), disaster-recovery drill (restore Postgres → in-flight workflows resume from checkpoints), nightly eval suite in production config.
**Exit**: deployed to a staging environment with SLOs on workflow success rate and cost per workflow.

## Standing rules during implementation
- One phase (or fewer) per PR series; small PRs.
- Every agent lands with: graph + prompt + schema, unit/graph tests, and at least one golden-task eval case — no agent merges "untested".
- No application code before Phase 0 scaffolding exists; architecture changes go through the docs first.

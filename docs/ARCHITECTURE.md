# System Architecture — Autonomous AI Workforce Platform

Status: **design, pre-implementation**. Nothing here is code yet. When implementation starts, this doc is the contract; deviations must be recorded here.

## 1. Overview

Enterprise multi-agent platform where specialized AI agents collaborate on complex tasks under a central orchestrator, with human approval gates at risky steps.

```
React SPA ──REST + WebSocket──▶ FastAPI (API service)
                                   │  enqueue / read state
                                   ▼
                               Redis (queue, cache, pub/sub)      PostgreSQL (source of truth,
                                   │                               LangGraph checkpoints)
                                   ▼
                          Worker service (LangGraph runtime)
                            │           │            │
                            ▼           ▼            ▼
                      LlmGateway     MCP servers   Docker sandbox
                      (LLM calls)    (tools)       (generated code exec)
```

Three deployable units: **api**, **worker**, plus the frontend static build. Everything else is infrastructure (Postgres, Redis, MCP servers, sandbox runner).

## 2. Stack decisions and rationale

| Decision | Choice | Why (and rejected alternatives) |
|---|---|---|
| Service topology | **Modular monolith** (API + worker), not microservices | Agents share one state schema, one LLM gateway, one tool registry. Microservices would add network + serialization cost to every agent hop with no scaling benefit at this stage. Agent packages are isolated so they *can* be split out later. |
| Orchestration | **LangGraph** with the **Postgres checkpointer** | Workflows are long-running (minutes) and must survive worker restarts. Checkpointing gives durability and native `interrupt()` for human approval gates. Rejected: ad-hoc asyncio state machines (no durability), heavy workflow engines (Airflow/Temporal — overkill, poor LLM-native ergonomics). |
| Background execution | **arq** (async-native, Redis-based) | Long agent tasks must not block API event loop. arq is asyncio-native, matching async FastAPI/LangGraph; Celery would force `asyncio.run()` wrappers everywhere. Revisit only if background feature needs (cron, routing) grow beyond arq. |
| LLM access | **OpenAI-compatible `LlmGateway` module; Groq is the initial provider** (`https://api.groq.com/openai/v1`) | One place for model routing, retries, cost accounting, fallbacks. **Agents never call a provider directly** — they receive a gateway instance. Per-agent model selection is config, not code. Provider (Groq today; OpenRouter/OpenAI later), base URL and model are env-configurable, so switching is configuration, not code. |
| Tool access | **MCP** via a Python MCP client with per-agent allowlists | See `docs/TOOLS_AND_MCP.md`. |
| Code execution | **Docker sandbox runner** | Any code the Software Engineer produces runs in an ephemeral container: no network, CPU/mem/time caps, output captured as artifacts. Never executed in-process. |
| Frontend | **React + Vite + TypeScript** | Vite for build speed; TS mandatory — agent payloads are strongly typed and the frontend mirrors backend Pydantic schemas. |
| Persistence split | **Postgres = source of truth; Redis = ephemeral** | Anything that must survive a crash (workflows, tasks, artifacts, approvals, audit) lives in Postgres. Redis holds only cache, the job queue, locks, and live event pub/sub. Redis can be flushed without data loss. |

## 3. Agents and responsibilities

All agents share one contract: they are **LangGraph nodes/subgraphs** that receive typed state and return typed state deltas. No agent talks to another agent directly.

| Agent | Responsibility | Primary tools | Outputs |
|---|---|---|---|
| Central Orchestrator | Owns the workflow graph: routing, task scheduling, retries, replanning, approval gates, aggregation. Does not do specialist work itself. | — | Workflow state transitions |
| AI Project Manager | Decomposes a user goal into a task DAG with acceptance criteria; replans on failure; decides done/not-done. | none (LLM + plan schema) | Plan (task DAG) |
| AI Research Analyst | Web research, source gathering, synthesis with citations. | MCP web-search, fetch | Research artifact (markdown + sources) |
| AI Software Engineer | Writes/modifies code against a task; produces files, commands, and test code. Only *proposes*; execution happens in the sandbox. | Sandbox, MCP filesystem (scoped to project workspace) | Code artifacts |
| AI Data Analyst | Processes uploaded/queryable datasets; produces analysis and charts. | Sandbox (pandas), MCP db (read-only) | Analysis artifact, CSV/plot outputs |
| AI QA Engineer | Runs generated tests, validates task acceptance criteria, reports pass/fail with evidence. | Sandbox, test runner | QA report artifact |
| AI Code Reviewer | Reviews code diffs for quality, security, and task fit; verdict is a gate. | Static analysis tools, sandbox (read) | Review verdict + findings |

## 4. Communication patterns

Three mechanisms, deliberately few:

1. **Hub-and-spoke control flow.** The Orchestrator is the only router. Agents are invoked as functions of state; they never message each other. This keeps execution auditable, cost-controllable, and replayable.
2. **Blackboard (shared artifact store).** Large payloads (code files, research reports, datasets) are written to Postgres/object storage as **artifacts** and passed between agents **by reference (artifact ID)**, never inline in prompts. This bounds context growth and enables cross-agent review.
3. **Structured message envelope.** Every inter-agent handoff is a Pydantic-validated envelope:

```
TaskMessage:
  task_id, workflow_id, from_agent, to_agent,
  instruction, input_artifact_ids[], constraints{}, budget{max_llm_calls, max_tokens}
```

Context discipline: an agent's prompt gets the task instruction + acceptance criteria + artifact summaries, not full artifact dumps, unless the artifact is small.

## 5. Multi-agent execution workflow

Lifecycle of one workflow:

```
User goal (frontend)
  → Orchestrator: create workflow, invoke PM
  → PM: produce task DAG (JSON schema-validated)          [interrupt: user can edit plan]
  → Orchestrator: execute DAG topologically; parallelize
      independent tasks within a layer (bounded concurrency, default 3)
  → per task:
      route to specialist → agent works (LLM + tools) →
      artifact written →
      if code task: Code Reviewer gate → QA Engineer gate  [interrupt on approval-required actions]
  → on task failure: retry (bounded) → PM replan (bounded, default 2 replans)
      → escalate to human                                   [interrupt]
  → Orchestrator: aggregate artifacts → final report → workflow done
```

LangGraph topology (as implemented, Phase 2):

- One **supervisor graph**: `plan → plan_gate → execute_ready → evaluate → (execute_ready | replan | escalate_gate | finish)`. The plan is persisted (plan artifact + task rows) in `plan`, *before* `plan_gate` calls `interrupt()` for the human approval — gate nodes re-execute on resume, so everything before the interrupt must be idempotent (plan revision / pending-approval lookups). A user-edited plan approved via the approvals API lands as a new plan revision.
- One **subgraph per specialist agent** (own internal loop: act → tool call → observe → conclude).
- Human approval implemented with LangGraph `interrupt()`; the approvals API decides and re-enqueues the worker, which resumes with `Command(resume=decision)`. A redelivered job without a decision leaves the workflow parked (`waiting_approval`).
- Every node transition is checkpointed → any crash resumes from last good state.

Failure and budget policy (defaults, config-driven): 3 task retries, 2 replans, per-workflow token cap enforced at the gateway boundary via one shared per-workflow counter (PM planning calls and task calls charge the same cap) — exhaustion surfaces as a task failure that flows through the same retry → replan → escalation policy, and a workflow-level failure always writes a final report artifact, never silently.

## 6. Security and human approval mechanisms

- **AuthN/AuthZ**: JWT auth (upgradeable to OIDC); RBAC roles `admin | manager | viewer` on projects and workflows.
- **Approval gates**: a policy layer classifies actions (execute generated code, write outside workspace, send anything external, spend above budget) as `auto | approval-required | forbidden`. Approval-required actions raise an interrupt; the decision is persisted in `approvals` with reviewer identity, timestamp, and diff of what is being approved. Default posture: deny-by-default for anything leaving the system.
- **Sandboxing**: generated code always runs in Docker with `--network none`, read-only rootfs except the task workspace, CPU/mem/pids limits, wall-clock timeout, non-root user.
- **Prompt injection defense**: all tool output and web content is treated as untrusted data, never as instructions; agents are prompted accordingly and tool results are delimited in prompts. Agents cannot invoke tools outside their allowlist (enforced in the tool registry, not by prompting).
- **Auditability**: append-only `audit_log` covers agent actions, tool calls, LLM calls (with cost), approvals, and state transitions. Users can see exactly why an output exists.
- **Secrets**: backend-only. Frontend never holds LLM keys; MCP server credentials live in server env/secret store, never in the DB.

## 7. Deployment architecture

- **Dev**: `docker-compose` with `api`, `worker`, `frontend`, `postgres`, `redis`, and a sandbox-runner image. One command up; migrations run on api start.
- **Production**: stateless `api` and `worker` replicas behind a load balancer (workers scaled by queue depth, not request rate); managed Postgres (with the LangGraph checkpoint tables included in migrations) and managed Redis; object storage (S3-compatible) for large artifacts; WebSocket termination at the LB.
- **Observability**: OpenTelemetry traces across api → worker → LLM/tool calls; LLM-specific tracing (prompts, tokens, cost) to Langfuse or LangSmith; Prometheus metrics; structured JSON logs with `workflow_id`/`task_id` correlation.
- **Scaling notes**: agents are I/O-bound (LLM latency) — workers scale horizontally cheaply. The only stateful constraint is checkpoint ordering per workflow (single worker per workflow via Redis lock).

Cross-references: data model → `docs/DATA_MODEL.md`; layout → `docs/REPO_STRUCTURE.md`; tools → `docs/TOOLS_AND_MCP.md`; quality → `docs/TESTING.md`; delivery order → `docs/ROADMAP.md`.

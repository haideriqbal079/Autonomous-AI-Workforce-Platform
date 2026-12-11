# System Architecture — Autonomous AI Workforce Platform

Status: **Phases 0–4 implemented.** This doc is the contract; deviations are recorded here in the same change as the code. See `docs/ROADMAP.md` for phase status.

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

All agents share one contract: they are **LangGraph nodes/subgraphs** that receive typed state and return typed state deltas. No agent talks to another agent directly. Specialists additionally implement the dispatch contract (`app/agents/shared/tasks.py`): the Orchestrator invokes `execute_task(task, context) -> TaskOutcome` — the agent declares its own artifact drafts (`name`, `kind` ∈ `code_file/report/qa_report/review/data/other`, JSON content) and a prompt-safe `summary`; the orchestration store persists the drafts generically as artifact files + rows. Adding a specialist = a registry builder whose agent implements `execute_task` (the Orchestrator holds no agent-specific knowledge).

| Agent | Responsibility | Primary tools | Outputs |
|---|---|---|---|
| Central Orchestrator | Owns the workflow graph: routing, task scheduling, retries, replanning, approval gates, aggregation. Does not do specialist work itself. | — | Workflow state transitions |
| AI Project Manager | Decomposes a user goal into a task DAG with acceptance criteria; replans on failure; decides done/not-done. | none (LLM + plan schema) | Plan (task DAG) |
| AI Research Analyst | Web research, source gathering, synthesis with citations. | MCP web-search (allowlisted; observations are untrusted data) | Research artifact (markdown + sources) |
| AI Software Engineer | Writes/modifies code against a task; produces files, commands, and test code. Only *proposes*; execution happens in the sandbox. | Sandbox, MCP filesystem (scoped to project workspace) | Code artifacts |
| AI Data Analyst | Processes uploaded/queryable datasets; produces analysis and charts. | Sandbox (pandas), MCP db (read-only) | Analysis artifact, CSV/plot outputs |
| AI QA Engineer | Independently verifies an implementation by running its tests inside the sandbox and judging the captured evidence against the acceptance criteria; verifies only, never writes or fixes code. Reports `passed` / `failed` / `blocked`, and never treats the Software Engineer's own results as evidence. | Sandbox (command execution only) | QA report artifact (`qa_report.json`, `kind="qa_report"`) |
| AI Code Reviewer | Independent static review of code produced by another agent: correctness, security, maintainability, quality; blocking vs non-blocking findings with actionable recommendations. Never executes the code and never reviews its own output; the verdict is derived in code from the findings. | none (text review of supplied artifact payloads) | Review artifact (`review.json`, `kind="review"`) |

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

Context discipline: an agent's prompt gets the task instruction + acceptance criteria + artifact summaries, not full artifact dumps, unless the artifact is small. Enforced at dispatch: `input_artifacts()` lists every dependency output by reference (`artifact_id`, `path`, `kind`, `created_by`) and inlines its payload only while the per-artifact (`context_artifact_max_chars`, default 8k) and per-attempt (`context_artifacts_max_chars`, default 24k) caps allow. Consumers must treat missing content as "by reference only" — the Code Reviewer turns that into a blocking coverage finding rather than a silent partial approval.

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

LangGraph topology (as implemented, Phase 3):

- One **supervisor graph**: `plan → plan_gate → execute_ready → evaluate → (execute_ready | replan | escalate_gate | finish)`. The plan is persisted (plan artifact + task rows) in `plan`, *before* `plan_gate` calls `interrupt()` for the human approval — gate nodes re-execute on resume, so everything before the interrupt must be idempotent (plan revision / pending-approval lookups). A user-edited plan approved via the approvals API lands as a new plan revision.
- One **subgraph per specialist agent** (own internal loop: act → tool call → observe → conclude).
- **Generalized task dispatch** (`execute_ready`): a ready task's `assigned_agent` resolves through the agent registry; the node wraps the agent's gateway in a `TrackingGateway` (per-attempt `llm_calls` sink + shared budget) via `with_tracking` and runs the agent's `execute_task(task, context)` where `context` carries the composed instruction (title + description + acceptance criteria), the dependency artifacts' summaries, and the dependency artifacts themselves by reference with a bounded inline payload (see §4). The returned `TaskOutcome`'s drafts are written by the store as artifact files (`artifacts/{agent_run_id}/{name}`) + rows with the draft's `kind`, all linked `role="output"`; the `task_completed` event keeps a single `artifact_id` (the first output). The Research Analyst implements this seam with one `report.json` draft — same Phase 1/2 behavior; new specialists (Software Engineer, Code Reviewer, QA, …) land by registering an agent that implements `execute_task` and widening the PM's `AVAILABLE_SPECIALISTS` allowlist.
- **QA Engineer contract** (`agents/qa_engineer/`, Phase 3): a separate registry agent (`qa_engineer`, own model override) that receives its dependencies' code artifacts and runs the submission's own tests through `SandboxClient` — `plan → execute → report` (2 LLM calls, N sandboxed runs, never the host). `plan` selects verification commands; they are validated in code (argv starting with `python`/`python3`, no `-c` so QA cannot author code, no absolute/parent paths, no shell metacharacters, no package installation, every referenced file must be part of the submission — rejected commands and unknown test files are recorded). `execute` writes the submission into a fresh temporary workspace and records the real exit code, timeout flag, duration and captured output per command; sandbox *infrastructure* failures are collected per command instead of raising, because "could not verify" is a first-class outcome. `report` supplies narrative and criteria judgement, while **test counts (parsed from `unittest` summaries, else command counts), criteria alignment and the verdict are computed in code**: precedence `blocked` (infra error, nothing executed, or criteria not covered) > `failed` (non-zero exit or timeout) > `passed` (every command green *and* every acceptance criterion covered). The Software Engineer's self-reported execution is shown to the model under an `UNVERIFIED CLAIMS` marker and never enters the evidence section. **Enforced:** QA is one of the implementation's two mandatory gates; a `failed` verdict drives the bounded revise loop and a `blocked` verdict escalates to a human (see the gate bullet below).
- **Code Reviewer contract** (`agents/code_reviewer/`, Phase 3): a separate registry agent (`code_reviewer`, own model override) that receives the code artifacts of its dependencies and produces one `review.json` artifact (`kind="review"`). Independence is structural: it has no sandbox handle (it cannot execute or "verify" code), artifacts it authored itself are refused as input, and with no reviewable code it fails the attempt (`ReviewInputError`) instead of returning a vacuous approval. Its graph is `analyze → report`; `analyze` returns findings only (category ∈ correctness/security/maintainability/quality, severity ∈ blocking/non_blocking, file/line, issue, recommendation) grounded in the supplied files — citations of files it was not given are dropped and recorded as `unverified_citations`. `report` returns the narrative frame, while **verdict (`approved` / `approved_with_suggestions` / `changes_requested`), counts, reviewed-file list and the copied sandbox execution evidence are assembled in code** — same anti-fabrication pattern as the Research Analyst's sources and the Software Engineer's execution evidence. Reviewed code is delimited as untrusted data (prompt-injection defense, §6). **Enforced:** the reviewer is one of the implementation's two mandatory gates; `changes_requested` drives the bounded revise loop and a missing/failed review escalates as `blocked` (see the gate bullet below).
- **Data Analyst contract** (`agents/data_analyst/`, Phase 4): a registry agent (`data_analyst`, own model override) that turns project-owned CSV uploads into a generated analysis program run in the dedicated `ai-workforce-data-sandbox:latest` image (pandas/numpy/matplotlib, same no-network/non-root/read-only-rootfs client hardening). Uploads are rows in `datasets` (metadata) plus bytes under `analytics_upload_dir/<project>/<dataset-id>.csv`; the API validates name/UTF-8/CSV shape/size and attaches each dataset to exactly one workflow at creation. The graph is `plan → inspect → code → execute → report`: `inspect` shows bounded CSV previews and (when allowlisted) `db-readonly` `list_tables`/`sample_table` output as **untrusted data**; `execute` writes the program and copies the attached CSVs into a fresh workspace, runs `python <entrypoint>` with the data image, and reads back `result.json`/planned PNG charts before cleanup. **Every number, table, chart and execution fact in `report.json` is assembled in code** from what the program actually wrote; a failing program is reported honestly, while a sandbox infrastructure failure fails the attempt and follows the retry policy. The model never sees or controls the uploaded file bytes in the prompt beyond bounded previews.
- **Mandatory gates + bounded revise loop** (`agents/orchestrator/gates.py`, wired in `check_gates`/`evaluate`): each implementation task's gates are the `code_reviewer` and `qa_engineer` tasks that depend **directly** on it; plan validation guarantees exactly one of each, so parallel implementations keep independent chains. A verdict counts only for the gate task's current attempt and the implementation round it recorded (`implementation_rounds`), so an old approval can never bless newer code. Outcomes per implementation: `in_progress` (gate has not reported), `revision` (review `changes_requested` or QA `failed`, revision budget available), `passed` (both green), `blocked` (verification impossible — failed/missing gate, QA `blocked`, or revision budget exhausted), `task_failed` (the implementation's own retry/replan policy owns it). `revision` re-dispatches the implementation with the bounded findings and its prior artifacts; `blocked` escalates to a human and never triggers a code revision. Revision budget is `max_revisions` (default 2) separate from failure retries.
- Human approval implemented with LangGraph `interrupt()`; the approvals API decides and re-enqueues the worker, which resumes with `Command(resume=decision)`. A redelivered job without a decision leaves the workflow parked (`waiting_approval`).
- Every node transition is checkpointed → any crash resumes from last good state.

Failure and budget policy (defaults, config-driven): 3 task retries, 2 replans, per-workflow token cap enforced at the gateway boundary via one shared per-workflow counter (PM planning calls and task calls charge the same cap) — exhaustion surfaces as a task failure that flows through the same retry → replan → escalation policy, and a workflow-level failure always writes a final report artifact, never silently.

## 6. Security and human approval mechanisms

- **AuthN/AuthZ**: every business HTTP and WebSocket endpoint requires a signed JWT (HS256; upgradeable to OIDC); only health/readiness probes, the OpenAPI docs, and login itself stay public. Login is the only unauthenticated write: `POST /api/auth/login` returns an access token, and the principal is re-read from the `users` row on every request, so deactivation and role changes apply immediately instead of at token expiry. Roles are `admin | manager | developer | viewer` and permissions are fine-grained capabilities (`app/core/permissions.py`: `projects:write`, `workflows:create`, `approvals:decide`, `users:manage`, …). `admin` manages users and sees everything; `manager` runs workflows and decides approvals; `developer` creates projects/workflows but only sees projects it owns; `viewer` is read-only. Unauthorized resources are reported as 404 (no existence leak), permission denials as 403 and audited. The first administrator is created with `python -m app.cli create-user` or the optional non-destructive `BOOTSTRAP_ADMIN_*` startup bootstrap. Passwords use scrypt (self-describing parameters); tokens carry a role claim for convenience only. In development without `JWT_SECRET`, an ephemeral per-process secret is used (tokens die on restart); production refuses to start without a ≥32-char secret. The browser keeps the token in `localStorage` for the SPA session — acceptable for this phase, revisited with OIDC/httpOnly cookies in Phase 5.
- **Approval gates**: a policy layer classifies actions (execute generated code, write outside workspace, send anything external, spend above budget) as `auto | approval-required | forbidden`. Approval-required actions raise an interrupt; the decision is persisted in `approvals` with reviewer identity, timestamp, and diff of what is being approved. Default posture: deny-by-default for anything leaving the system.
- **Sandboxing**: generated code always runs in Docker with `--network none`, read-only rootfs except the task workspace, CPU/mem/pids limits, wall-clock timeout, non-root user. Implemented by `integrations/sandbox.py` (`SandboxClient.run(spec) -> SandboxResult`): pinned image (config), empty container environment (host secrets never enter the sandbox), all capabilities dropped + `no-new-privileges`, output captured byte-capped, container always removed — even on timeout or error. The worker process needs the host Docker socket to launch sandboxes; that socket is a root-equivalent surface mounted **only** on the worker service (never api/frontend). In production, the worker runs on dedicated hosts and the socket is replaced by a remote sandbox-runner endpoint (Phase 5 hardening).
- **Prompt injection defense**: all tool output and web content is treated as untrusted data, never as instructions; agents are prompted accordingly and tool results are delimited (`<tool_output>…</tool_output>` via `wrap_tool_observation`). Agents cannot invoke tools outside their allowlist: `agents/shared/tool_registry.py` filters by `mcp_tools` + agent identity, denies `forbidden` in code, routes `approval_required` through the approval policy, and audits every call (redacted args digest, status, duration) to `tool_calls`/`audit_log`. MCP servers run as child processes; the sandbox is a built-in tool behind `SandboxClient`, never an MCP server process.
- **Auditability**: append-only `audit_log` covers agent actions, tool calls, LLM calls (with cost), approvals, and state transitions. Users can see exactly why an output exists.
- **Secrets**: backend-only. Frontend never holds LLM keys; MCP server credentials live in server env/secret store, never in the DB.

## 7. Deployment architecture

- **Dev**: `docker-compose` with `api`, `worker`, `frontend`, `postgres`, `redis`, and two one-shot sandbox image builds (`sandbox-data` for the Data Analyst; the Software Engineer/QA use the configurable `SANDBOX_IMAGE`). One command up; migrations run on api start. API and worker share the `workforce-data` volume so uploads and artifacts written by one are readable by the other. The worker mounts the host Docker socket (`/var/run/docker.sock`) — it launches hardened containers through it (see §6; worker-only mount).
- **Production**: stateless `api` and `worker` replicas behind a load balancer (workers scaled by queue depth, not request rate); managed Postgres (with the LangGraph checkpoint tables included in migrations) and managed Redis; object storage (S3-compatible) for large artifacts; WebSocket termination at the LB.
- **Observability (Phase 4 implemented)**: every workflow has a deterministic `uuid5` trace id (`app/core/tracing.py`) persisted on `llm_calls`, `tool_calls` and `audit_log`; the UI walks it through `GET /api/workflows/{id}/trace`. Cost accounting is per call from persisted token usage and configured `LLM_MODEL_PRICING` (models without a price are surfaced as `unpriced_calls`, never guessed); `GET /api/costs` serves workspace and per-workflow rollups by model/agent/workflow, and `GET /api/audit` serves the audit trail with ownership scoping. OTLP/JSON and Langfuse export are optional best-effort side channels: when their endpoints/keys are unset nothing is sent, and no prompt content or secrets are ever exported. Structured JSON logs keep `workflow_id`/`task_id` correlation; Prometheus metrics remain Phase 5.
- **Scaling notes**: agents are I/O-bound (LLM latency) — workers scale horizontally cheaply. The only stateful constraint is checkpoint ordering per workflow (single worker per workflow via Redis lock).

Cross-references: data model → `docs/DATA_MODEL.md`; layout → `docs/REPO_STRUCTURE.md`; tools → `docs/TOOLS_AND_MCP.md`; quality → `docs/TESTING.md`; delivery order → `docs/ROADMAP.md`.

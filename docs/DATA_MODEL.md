# Data Model — PostgreSQL + Redis

## Principles

- Postgres is the only source of truth. Every workflow, decision, artifact, and approval must be reconstructable from Postgres alone.
- All tables use `uuid` PKs, `created_at`/`updated_at` (timestamptz), and soft deletes only where required by audit needs.
- Migrations via Alembic; the LangGraph checkpoint tables are created by the library but tracked in the same migration lineage.

## Entity relationships (textual ERD)

```
users 1──n projects 1──n workflows 1──n tasks 1──n task_artifacts
                              │              │
                              │              └──n agent_runs 1──n llm_calls
                              │              └──n tool_calls
                              └──1──n approvals (references task or workflow)
projects 1──n artifacts (task_artifacts references artifacts)
projects 1──n datasets 0..1──1 workflows (attached at workflow creation)
```

## Tables

| Table | Purpose | Key columns / relationships |
|---|---|---|
| `users` | Human identities | `email` (unique), `role` (`admin/manager/developer/viewer`), `hashed_password` (scrypt) or OIDC subject, `is_active` (revocation switch checked on every request), `last_login_at` |
| `projects` | Top-level container | `name`, `owner_id → users` |
| `workflows` | One goal → one workflow run | `project_id → projects`, `goal`, `status` (`planning/running/waiting_approval/completed/failed/cancelled`), `plan_artifact_id → artifacts`, `budget{max_tokens, max_cost_usd}`, `spent{...}` |
| `tasks` | Node of the PM's task DAG | `workflow_id → workflows`, `title`, `description`, `acceptance_criteria`, `assigned_agent` (enum of the 6 specialists), `status` (`pending/ready/running/review/failed/done`), `depends_on uuid[]`, `attempt int`, `max_retries int` |
| `artifacts` | Versioned outputs passed between agents by reference | `workflow_id`, `kind` (`code_file/report/qa_report/review/data/other`), `path` (object-storage or workspace path), `summary` (short, prompt-safe), `version`, `created_by_agent` |
| `task_artifacts` | Join: which artifacts a task consumed/produced | `task_id`, `artifact_id`, `role` (`input/output`) |
| `agent_runs` | One execution of an agent on one task attempt | `task_id`, `agent`, `status`, `started_at`, `finished_at`, `error`, `token_usage`, `cost_usd` |
| `datasets` | Uploaded analytics CSV metadata (Phase 4) | `project_id → projects`, `workflow_id? → workflows` (attach-once), `name` (plain file name, unique per workflow), `content_type`, `size_bytes`, `row_count`, `checksum` (sha256), `storage_path` (id-derived file under `analytics_upload_dir`), `uploaded_by → users?` |
| `llm_calls` | Per-call accounting (cost + audit) | `agent_run_id → agent_runs` (nullable: planning-time PM calls have no agent run), `workflow_id → workflows` (set on every call for complete attribution), `model`, `prompt_tokens`, `completion_tokens`, `cost_usd` (NULL when the model has no configured price), `latency_ms`, `trace_id`/`span_id`/`parent_span_id` |
| `tool_calls` | Every MCP/sandbox invocation | `agent_run_id`, `tool_name`, `args_digest` (redacted), `result_status`, `duration_ms`, `trace_id`/`span_id`/`parent_span_id` |
| `approvals` | Human gate decisions | `workflow_id`, `task_id?`, `action` (what is approved), `payload_ref`, `status` (`pending/approved/rejected`), `requested_at`, `decided_by → users`, `decided_at`, `reason` |
| `audit_log` | Append-only event stream | `workflow_id?`, `actor` (agent or user id), `event_type`, `payload jsonb`, `trace_id?`, `created_at` — no updates ever |
| `mcp_tools` | Registered tools + allowlists | `server`, `tool_name`, `allowed_agents text[]` (agent names), `risk_class` (`auto/approval_required/forbidden`) |

Indexes that matter: `tasks(workflow_id, status, depends_on)` for DAG scheduling; `llm_calls(created_at)` for cost rollups; `llm_calls(workflow_id)`, `tool_calls(trace_id)` and `audit_log(workflow_id, created_at)` for workflow traces; `datasets(project_id)`/`datasets(workflow_id)` for upload and attachment lookups. Dataset uploads are capped (`analytics_max_upload_mb`, default 25 MB; `analytics_max_datasets_per_workflow`, default 10) and must be a non-empty UTF-8 CSV with a header and uniform column counts.

Artifact history: `artifacts.version` is the producing task's attempt (plan artifacts use the plan revision). The diff endpoint compares an artifact with the previous version of the same file name produced by the same task; plan/final-report artifacts fall back to same-name history within the workflow. Older versions are never overwritten, so gate verdicts and the UI can always point at the exact payload they judged.

## Redis usage (ephemeral only)

| Pattern | Key shape | Notes |
|---|---|---|
| Job queue (arq) | arq's own keys | Worker consumes; nothing here is authoritative |
| Workflow events pub/sub | channel `wf:{workflow_id}:events` | API subscribes → streams to frontend WebSocket; replayable from Postgres if missed |
| Distributed lock | `lock:wf:{workflow_id}` | Ensures a single worker executes one workflow at a time (checkpoint consistency) |
| Cache | `cache:*` with TTL | Read-mostly reference data only; safe to flush |

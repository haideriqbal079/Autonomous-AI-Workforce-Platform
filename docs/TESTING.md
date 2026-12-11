# Testing & Evaluation Strategy

Agent systems fail in two distinct ways — *code bugs* and *agent quality regressions* — so testing has two distinct layers.

## 1. Deterministic layers (fast, run on every commit)

- **Unit** (`backend/tests/unit/`, pytest + pytest-asyncio): DAG scheduler, planner output validation, budget policy, allowlist enforcement, approval state machine, repositories, authentication primitives (scrypt/JWT), the RBAC matrix, and ownership checks. Phase 4 adds dataset upload validation, the Data Analyst graph (workspace file hand-off, honest execution evidence, chart/result artifacts), the `db-readonly` server's read-only/caps/statement rules, pricing and deterministic trace ids, and the tracking gateway's cost/trace linkage. The **LLM, MCP and Docker sandbox are always faked** here (`FakeLlm` returning canned structured outputs, in-memory tool registry, an in-memory sandbox that writes the files a real program would).
- **Graph tests**: run LangGraph supervisor and agent subgraphs with `FakeLlm` to verify routing, retries, replan-on-failure, interrupt/resume behavior, and parallel execution of independent tasks. These tests are the safety net for orchestration logic and must not call real models.
- **Integration** (`backend/tests/integration/`, testcontainers): real Postgres (repositories, Alembic migrations up/down, LangGraph checkpoint round-trip) and real Redis (arq job lifecycle, event pub/sub). Auth tests prove anonymous access is rejected, permissions/ownership are enforced server-side, deactivation/role changes apply to issued tokens, and security events reach the audit trail. Docker sandbox tests run one pinned harmless workload to verify caps and output capture. Phase 4 coverage (`tests/integration/test_phase4_observability.py`) proves dataset upload/list/attach-once through the API, that stored bytes use id-derived names, that an unknown project leaves no orphan file, and that seeded `llm_calls`/`audit_log` rows produce the expected cost rollup, audit listing and workflow trace (`datasets` is part of the documented schema). `test_migration_roundtrip.py` exercises `0007` up → down → up with the rest of the chain.
- **Frontend**: vitest unit tests for stores/hooks; Playwright smoke: create project → start workflow → watch progress → approve → complete (against a backend with faked LLM responses).
- **API contract**: FastAPI OpenAPI schema snapshot; frontend typed client is generated from it — a breaking change fails CI.

## 2. Evaluation layer (agent quality, run on demand + nightly)

- **Golden-task datasets** per agent in `backend/tests/evals/`: a fixed task description, optional input artifacts, and graded acceptance criteria (executable checks preferred over LLM-judged).
  - Software Engineer: tasks graded by whether sandboxed tests pass.
  - Research Analyst: citations resolve and claims are supported.
  - QA Engineer: seeded-bug repos where known defects must be found.
  - Code Reviewer: labeled vulnerable/defective diffs where findings must match.
  - Project Manager: plan DAGs validated for coverage of the goal, dependency correctness, and task granularity.
  - Data Analyst: a fixed CSV analysis (total revenue + leading region) where the generated program must run in the real data sandbox, write `result.json` with the correct numbers, produce a decodable PNG chart, and report the captured evidence honestly.
- **Harness**: run an agent (or full workflow) over a dataset, record scores + cost + latency per run to Postgres, and report deltas vs. the last accepted baseline in CI comment. Gate: full-workflow eval must not regress accuracy or cost beyond thresholds.
- **Nightly**: eval suite against the configured production models to catch upstream model drift.

## 3. CI gates (order matters)

`lint (ruff/eslint) → typecheck (mypy/tsc) → unit + graph tests → integration tests → (PR: golden-task evals for touched agents)`

- Integration tests are required before merge; full evals nightly and pre-release.
- Any prompt change is treated like a code change: it must include a new/updated eval case demonstrating the intended improvement.

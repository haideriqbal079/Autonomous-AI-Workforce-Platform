"""Supervisor graph state (docs/ARCHITECTURE.md: plan → execute → gates →
evaluate → (replan | approve | finish) loop)."""

from __future__ import annotations

from typing import Any, TypedDict

from app.agents.project_manager.schemas import TaskPlan


class OrchestratorState(TypedDict, total=False):
    """State carried between supervisor nodes (checkpointed per transition)."""

    # Workflow inputs (rebuilt from workflows.inputs on a lost first checkpoint).
    goal: str
    context: str

    # The current authoritative plan (revision mirrors the plan artifact
    # version; the DB task rows are the execution-side projection).
    plan: TaskPlan
    plan_revision: int

    # Replan counter (bounded, config max_replans).
    replans: int

    # Terminal signals consumed by the runner when the graph reaches END.
    plan_rejected: bool
    escalation_rejected: bool
    failure_note: str | None

    # Evaluate's routing decision ("execute" | "replan" | "escalate" | "finish").
    route: str

    # Review/QA gate state: implementation task id -> checkpoint-safe projection
    # (plain JSON types only; docs/ARCHITECTURE.md §5). Recomputed from the DB on
    # every gate check, so it survives interruption and never carries a runtime
    # object such as a TaskView.
    gates: dict[str, dict[str, Any]]
    # A gate could not be satisfied automatically (missing/unusable/stale
    # verdict, failed gate task, blocked QA, exhausted revision budget).
    gates_blocked: bool

    # Reserved for future phases (aggregated artifacts registry).
    extras: dict[str, Any]

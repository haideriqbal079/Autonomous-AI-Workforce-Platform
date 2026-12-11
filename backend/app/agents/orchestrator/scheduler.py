"""Pure DAG scheduling logic for the orchestrator (docs/ARCHITECTURE.md §5).

No DB, no LLM: the scheduler computes which tasks may run from lightweight
``TaskView`` snapshots. Unit-tested in isolation per docs/TESTING.md
("DAG scheduler").
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from uuid import UUID

DONE = "done"
FAILED = "failed"
PENDING = "pending"
READY = "ready"
RUNNING = "running"
# Replaced by a newer plan revision (replan / edited plan): historical only.
SUPERSEDED = "superseded"

TERMINAL_STATUSES = (DONE, FAILED, SUPERSEDED)


@dataclass(frozen=True)
class TaskView:
    """Scheduler's view of one task row (mirrors ``tasks`` table columns)."""

    id: UUID
    title: str
    description: str
    acceptance_criteria: list[str] = field(default_factory=list)
    assigned_agent: str = "research_analyst"
    status: str = PENDING
    depends_on: list[UUID] = field(default_factory=list)
    attempt: int = 0
    max_retries: int = 3


def ready_tasks(tasks: Sequence[TaskView]) -> list[TaskView]:
    """Tasks whose dependencies are all done and that have not started."""
    done_ids = {task.id for task in tasks if task.status == DONE}
    return [
        task
        for task in tasks
        if task.status == PENDING and all(dep in done_ids for dep in task.depends_on)
    ]


def unfinished_tasks(tasks: Sequence[TaskView]) -> list[TaskView]:
    """Tasks not in a terminal state (done/failed/superseded)."""
    return [task for task in tasks if task.status not in TERMINAL_STATUSES]


def terminally_failed(tasks: Sequence[TaskView]) -> list[TaskView]:
    return [task for task in tasks if task.status == FAILED]


def all_done(tasks: Sequence[TaskView]) -> bool:
    """Every current task reached ``done`` (superseded rows are history from a
    replaced plan revision and never block completion)."""
    current = [task for task in tasks if task.status != SUPERSEDED]
    return bool(current) and all(task.status == DONE for task in current)


def can_retry(task: TaskView) -> bool:
    """True when a failed attempt may be re-dispatched (bounded retries:
    the first attempt plus up to ``max_retries`` more)."""
    return (task.attempt - 1) < task.max_retries


def is_dag_consistent(tasks: Sequence[TaskView]) -> bool:
    """All dependencies reference tasks of the same set and no cycle exists
    (defensive check for rows built from a validated plan)."""
    ids = {task.id for task in tasks}
    if any(dep not in ids for task in tasks for dep in task.depends_on):
        return False
    return _topological_order(tasks) is not None


def _topological_order(tasks: Sequence[TaskView]) -> list[UUID] | None:
    ids = {task.id for task in tasks}
    remaining = {task.id: set(task.depends_on) & ids for task in tasks}
    order: list[UUID] = []
    while remaining:
        runnable = [task_id for task_id, deps in remaining.items() if not deps]
        if not runnable:
            return None  # cycle
        for task_id in runnable:
            order.append(task_id)
            del remaining[task_id]
        for deps in remaining.values():
            deps.difference_update(runnable)
    return order


def execution_order(tasks: Sequence[TaskView]) -> list[TaskView]:
    """All tasks in dependency order (informational; waves are dynamic)."""
    order = _topological_order(tasks)
    if order is None:
        return list(tasks)
    by_id: dict[UUID, TaskView] = {task.id: task for task in tasks}
    return [by_id[task_id] for task_id in order]


def wave_bounded(
    tasks: Sequence[TaskView], limit: int
) -> Callable[[Sequence[TaskView]], list[list[TaskView]]]:
    """Return a helper that splits an independent set into waves of ``limit``
    (bounded parallelism is enforced by a semaphore at runtime; this planner
    documents the split for dry runs and tests)."""

    def split(candidates: Sequence[TaskView] | None = None) -> list[list[TaskView]]:
        items = list(candidates if candidates is not None else tasks)
        return [items[i : i + limit] for i in range(0, len(items), limit)]

    return split

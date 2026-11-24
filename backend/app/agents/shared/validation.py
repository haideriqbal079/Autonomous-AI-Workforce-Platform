"""Semantic validation of PM task plans (TESTING.md: planner output validation).

Beyond the Pydantic schema (per-task shape), a plan must satisfy cross-task
rules: unique keys, resolvable dependencies, acyclicity, and assignment only
to specialists available in this deployment. Used by the PM agent's repair
loop, the plan-edit approval path, and unit tests — the single authority on
plan validity.
"""

from __future__ import annotations

from app.agents.project_manager.schemas import AVAILABLE_SPECIALISTS, TaskPlan

# Mandatory review/QA gate chain (docs/ARCHITECTURE.md §5). Kept as plain
# names here to avoid a shared → orchestrator import; ``orchestrator.gates``
# resolves the association structurally from these same agent names.
IMPLEMENTATION_AGENT = "software_engineer"
REVIEW_AGENT = "code_reviewer"
QA_AGENT = "qa_engineer"


def validate_task_plan(
    plan: TaskPlan, *, allowed_agents: tuple[str, ...] | None = None
) -> list[str]:
    """Return a list of semantic problems (empty list = valid).

    ``allowed_agents`` narrows assignment beyond ``AVAILABLE_SPECIALISTS``
    (None = the schema's default set is the authority).
    """
    errors: list[str] = []
    allowed = allowed_agents or AVAILABLE_SPECIALISTS

    keys = [task.key for task in plan.tasks]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        errors.append(f"duplicate task keys: {duplicates}")

    key_set = set(keys)
    for task in plan.tasks:
        unknown = sorted(set(task.depends_on) - key_set)
        if unknown:
            errors.append(
                f"task {task.key!r} depends on unknown keys: {unknown}"
            )
        if task.key in task.depends_on:
            errors.append(f"task {task.key!r} depends on itself")
        if task.assigned_agent not in allowed:
            errors.append(
                f"task {task.key!r} assigns unavailable agent {task.assigned_agent!r} "
                f"(available: {sorted(allowed)})"
            )

    errors.extend(_gate_chain_errors(plan))

    cycle = _find_cycle(plan)
    if cycle:
        errors.append(f"dependency cycle detected: {' -> '.join(cycle)}")

    if not errors and not keys:
        errors.append("plan has no tasks")
    return errors


def _gate_chain_errors(plan: TaskPlan) -> list[str]:
    """Every implementation needs exactly one review and one QA gate.

    The association is structural (direct ``depends_on`` edge), so several
    implementations keep independent gate chains instead of sharing one global
    verdict (docs/ARCHITECTURE.md §5).
    """
    errors: list[str] = []
    gates = {REVIEW_AGENT: "review", QA_AGENT: "QA"}
    for implementation in plan.tasks:
        if implementation.assigned_agent != IMPLEMENTATION_AGENT:
            continue
        for agent, label in gates.items():
            gate_tasks = [
                task
                for task in plan.tasks
                if task.assigned_agent == agent
                and implementation.key in task.depends_on
            ]
            if len(gate_tasks) != 1:
                errors.append(
                    f"task {implementation.key!r} ({IMPLEMENTATION_AGENT}) needs "
                    f"exactly one {agent} task depending on it for the mandatory "
                    f"{label} gate (found {len(gate_tasks)})"
                )
    for gate in plan.tasks:
        if gate.assigned_agent not in gates:
            continue
        implementations = [
            task
            for task in plan.tasks
            if task.assigned_agent == IMPLEMENTATION_AGENT
            and task.key in gate.depends_on
        ]
        if len(implementations) != 1:
            errors.append(
                f"task {gate.key!r} ({gate.assigned_agent}) must depend on exactly "
                f"one {IMPLEMENTATION_AGENT} task it gates (found "
                f"{len(implementations)})"
            )
    return errors



def _find_cycle(plan: TaskPlan) -> list[str] | None:
    """One dependency cycle as a key path, or None (iterative DFS)."""
    keys = {plan_task.key for plan_task in plan.tasks}
    edges = {
        task.key: [dep for dep in task.depends_on if dep in keys] for task in plan.tasks
    }
    WHITE, GRAY, BLACK = 0, 1, 2
    color = dict.fromkeys(edges, WHITE)
    path: list[str] = []

    for start in edges:
        if color[start] != WHITE:
            continue
        stack = [(start, iter(edges[start]))]
        color[start] = GRAY
        path = [start]
        while stack:
            node, children = stack[-1]
            advanced = False
            for child in children:
                if color[child] == GRAY:
                    # Cycle: from the first occurrence of child in the path.
                    return path[path.index(child):] + [child]
                if color[child] == WHITE:
                    color[child] = GRAY
                    path.append(child)
                    stack.append((child, iter(edges[child])))
                    advanced = True
                    break
            if not advanced:
                color[node] = BLACK
                stack.pop()
                path.pop()
    return None

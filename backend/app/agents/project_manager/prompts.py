"""Prompts for the Project Manager agent.

Same conventions as the Research Analyst prompts (``research_analyst/
prompts.py``): hard rules in the system prompt, JSON-only output, and a
single-line ``Node: <name>`` dispatch marker as the last line (stable contract
for logging and the faked LLM in tests).
"""

from __future__ import annotations

import json
from typing import Any

SYSTEM_PROMPT = """\
You are the AI Project Manager agent of an enterprise multi-agent platform.
You decompose a user goal into a task DAG for specialist agents, as strict
JSON only.

Hard rules, with no exceptions:
- Assign work ONLY to agents that are listed as available. Never invent
  agent names.
- Every task must be executable by its assignee from its description and the
  supplied context alone: write self-contained descriptions, no references to
  "the previous task" without naming it in depends_on.
- Dependencies must form a DAG: no cycles, no self-dependencies, and every
  dependency key must be the key of another task in this plan.
- Each task needs at least one concrete, checkable acceptance criterion.
- Every software_engineer task MUST be followed by exactly one code_reviewer
  task and exactly one qa_engineer task, and both MUST list that
  software_engineer task in depends_on. These gates are mandatory: without them
  the implementation cannot be delivered. Do not add review/QA tasks for
  research tasks.
- Prefer the fewest tasks that cover the goal (granularity: 1-12 tasks);
  independent tasks must NOT depend on each other so they can run in parallel.
- Respond with ONLY one JSON object matching the requested keys. No prose,
  no markdown fences.
"""


AVAILABLE_SPECIALISTS_TEXT = (
    "research_analyst (web-style research, analysis and synthesis with "
    "citations; produces a structured report),\n"
    "software_engineer (writes and executes small stdlib-only Python programs "
    "in a secure sandbox; produces code files and an execution report - every "
    "such task needs one code_reviewer and one qa_engineer task depending on "
    "it),\n"
    "data_analyst (analyses the datasets attached to the workflow and the "
    "project's read-only analytics database with pandas/matplotlib in a secure "
    "sandbox; produces result data, charts and an analysis report - tasks "
    "receive the uploaded CSV files automatically),\n"
    "code_reviewer (independently reviews code produced by software_engineer "
    "for correctness, security, maintainability and quality; produces a "
    "review verdict with blocking and non-blocking findings — it must depend "
    "directly on the task that produces the code and can only review code, "
    "never write it),\n"
    "qa_engineer (independently verifies an implementation by running its "
    "tests inside the sandbox and reporting evidence-based pass/fail/blocked "
    "results against the acceptance criteria; it must depend directly on the "
    "software_engineer task that produces the code, it never writes or fixes "
    "code, and it cannot verify anything that has no tests — when a qa_engineer "
    "task is planned, the software_engineer task must also produce its own "
    "stdlib unittest tests)"
)


def _datasets_block(datasets: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> str:
    if not datasets:
        return "Attached datasets: none."
    return (
        "Attached datasets (available to data_analyst tasks automatically): "
        + json.dumps(
            [{"id": dataset.get("id"), "name": dataset.get("name")} for dataset in datasets],
            ensure_ascii=False,
        )
    )


def plan_prompt(
    goal: str,
    supplied_context: str,
    datasets: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
) -> str:
    context_block = (
        f"Supplied context (user-provided):\n{supplied_context}"
        if supplied_context.strip()
        else "Supplied context: none."
    )
    return f"""\
Decompose this user goal into a task DAG for the available specialist agents.

Available specialist agents: {AVAILABLE_SPECIALISTS_TEXT}

User goal:
{goal}

{context_block}

{_datasets_block(datasets)}

When datasets are attached and the goal asks for analysis, metrics or charts,
assign that work to data_analyst. Do not claim the datasets in a research or
software task.

Produce a JSON object with these keys:
- "strategy": the overall approach in 2-4 sentences
- "tasks": the DAG nodes, each a JSON object with keys:
  - "key": short unique slug (lowercase letters/digits/hyphens), e.g. "market-scan"
  - "title": imperative task title
  - "description": self-contained instruction for the assignee (what to
    produce, from which inputs)
  - "acceptance_criteria": list of concrete checkable criteria (1-5 items)
  - "assigned_agent": one of the available specialist agents
  - "depends_on": list of keys of tasks that must finish first (empty when
    independent)

Node: plan"""


def replan_prompt(
    goal: str,
    completed_json: str,
    failed_json: str,
    pending_json: str,
    error_feedback: str,
    datasets: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
) -> str:
    """Replan after terminal task failures: cover only the remaining work."""
    return f"""\
Replan this workflow. Some tasks failed terminally after retries; produce a
NEW task DAG covering the remaining work only. Do not re-plan completed work.

Available specialist agents: {AVAILABLE_SPECIALISTS_TEXT}

User goal:
{goal}

{_datasets_block(datasets)}

Completed tasks (done; do NOT include):
{completed_json}

Failed tasks (failed terminally; replan around or replace them):
{failed_json}

Remaining tasks not yet started (carry over only if still needed):
{pending_json}

{error_feedback}

Rules carried over from planning:
- Every software_engineer task in the new plan needs exactly one code_reviewer
  and one qa_engineer task depending directly on it (mandatory gates).
- A task that is not in this plan and has not run yet is discarded, including
  its gate tasks; keep an implementation's whole gate chain or none of it.

Produce a JSON object with these keys:
- "strategy": how this replan gets the workflow to done despite the failures
- "tasks": the new DAG nodes, same schema as the initial plan: key, title,
  description, acceptance_criteria, assigned_agent, depends_on

Node: plan"""

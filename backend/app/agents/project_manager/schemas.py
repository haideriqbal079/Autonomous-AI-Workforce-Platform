"""Typed output of the Project Manager agent (docs/ARCHITECTURE.md §3).

A plan is a task DAG: each task carries a stable plan-local ``key`` that other
tasks reference in ``depends_on``. The orchestrator's semantic validation
(``agents/orchestrator/validation.py``) enforces referential integrity, DAG
acyclicity, granularity bounds, and that only specialists available in this
deployment are assigned — the schema alone cannot express those cross-task
rules, so they are validated after every PM call (with one repair retry).
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.agents.shared.tasks import coerce_text_list

# Specialists the PM may assign in this phase. Phase 3+ widens this as
# more agents land (docs/ROADMAP.md) — software_engineer landed in Phase 3.
AVAILABLE_SPECIALISTS: tuple[str, ...] = (
    "research_analyst",
    "software_engineer",
    "data_analyst",
    "code_reviewer",
    "qa_engineer",
)


class PlannedTask(BaseModel):
    """One node of the PM's task DAG (mirrors the ``tasks`` table)."""

    key: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1)
    acceptance_criteria: list[str] = Field(min_length=1)
    assigned_agent: str
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("acceptance_criteria", "depends_on", mode="before")
    @classmethod
    def _string_lists(cls, value: object) -> object:
        return coerce_text_list(value)

    @field_validator("assigned_agent")
    @classmethod
    def _agent_must_be_specialist(cls, value: str) -> str:
        if value not in AVAILABLE_SPECIALISTS:
            raise ValueError(
                f"assigned_agent must be one of {AVAILABLE_SPECIALISTS}, got {value!r}"
            )
        return value


class TaskPlan(BaseModel):
    """The PM's full plan: strategy + the task DAG (1-12 tasks)."""

    strategy: str = Field(min_length=1)
    tasks: list[PlannedTask] = Field(min_length=1, max_length=12)

"""Research API schemas (mirrored by the frontend TS types)."""

from uuid import UUID

from pydantic import BaseModel, Field

from app.agents.research_analyst.schemas import ResearchReport


class ResearchRequest(BaseModel):
    """Submit a research task. Runs synchronously in this Phase 1 slice."""

    project_id: UUID
    question: str = Field(min_length=10, max_length=4000)
    # User-supplied information, cited as the only external evidence. Labels
    # inside it become the report's source list; nothing else ever will.
    context: str = Field(default="", max_length=8000)


class LlmUsage(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    # Sum of the per-call costs computed at tracking time; 0.0 when no model
    # pricing is configured (unknown cost is not displayed as an invented value).
    cost_usd: float = 0.0


def usage_from_records(records) -> LlmUsage:  # type: ignore[no-untyped-def]
    """Aggregate usage from tracking records; failures contribute zero tokens
    (llm_calls rows keep status/error instead of guessed usage)."""
    usage = LlmUsage(
        calls=0, prompt_tokens=0, completion_tokens=0, total_tokens=0, cost_usd=0.0
    )
    for record in records:
        if record.status == "success":
            usage.calls += 1
            usage.prompt_tokens += record.prompt_tokens
            usage.completion_tokens += record.completion_tokens
            usage.total_tokens += record.total_tokens
            usage.cost_usd += float(record.cost_usd or 0.0)
    return usage


class ResearchResult(BaseModel):
    workflow_id: UUID
    task_id: UUID
    agent_run_id: UUID
    report: ResearchReport
    usage: LlmUsage
    duration_ms: int

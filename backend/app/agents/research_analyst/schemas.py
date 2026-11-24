"""Typed outputs of the Research Analyst graph.

Honesty is enforced structurally, not just by prompting:

- ``Finding.basis`` separates what the user supplied from what the model
  produced, so downstream consumers never have to guess.
- ``SuppliedSource.origin`` is a fixed literal — there is no value the model
  could output that would mark an invented source as verified.
- ``Finding.source_ref`` may only point at a user-supplied input label; the
  report node builds ``sources`` in code from those labels, ignoring any
  model-generated source list.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Understanding(BaseModel):
    """Node 1 — what the task actually asks."""

    restated_goal: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    key_questions: list[str] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    supplied_inputs: list[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    title: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    method: Literal["supplied_context_analysis", "model_knowledge_synthesis"]


class ResearchPlan(BaseModel):
    """Node 2 — how the research will be conducted."""

    strategy: str = Field(min_length=1)
    steps: list[PlanStep] = Field(min_length=1)
    planned_queries: list[str] = Field(min_length=1)
    tool_support: Literal["none_available", "web_search"]


class Finding(BaseModel):
    claim: str = Field(min_length=1)
    basis: Literal["supplied_context", "model_analysis"]
    confidence: Literal["low", "medium", "high"]
    source_ref: str | None = None  # label of a user-supplied input ONLY

    @field_validator("source_ref")
    @classmethod
    def _source_ref_requires_supplied_basis(cls, v: str | None, info: object) -> str | None:
        # A model-analysis finding has no citation; only supplied context does.
        basis = getattr(info, "data", {}).get("basis")
        if v is not None and basis != "supplied_context":
            raise ValueError("source_ref is only allowed when basis is 'supplied_context'")
        return v


class AnalyzeOutput(BaseModel):
    """Node 3 output: raw findings plus first-pass gaps/limitations."""

    findings: list[Finding] = Field(min_length=1)
    gaps: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class Analysis(BaseModel):
    """Node 4 — synthesis over findings, with gaps and limits stated."""

    synthesis: str = Field(min_length=1)
    gaps: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ReportDraft(BaseModel):
    """Node 5 LLM output (sources/findings are assembled in code, not by the LLM)."""

    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    methodology_notes: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)


class SuppliedSource(BaseModel):
    """A source consulted during the run.

    ``supplied`` labels come from the user; ``web`` entries are built in code
    from actual search-tool output (the model never writes this list). ``url``
    is only present for web sources, so an invented URL cannot enter the report.
    """

    label: str
    origin: Literal["supplied", "web"]
    url: str | None = None


class ResearchReport(BaseModel):
    """Final structured result of a research run."""

    title: str
    summary: str
    findings: list[Finding]
    synthesis: str
    gaps: list[str]
    limitations: list[str]
    sources: list[SuppliedSource]
    methodology_notes: str

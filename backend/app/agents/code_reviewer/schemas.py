"""Typed outputs of the Code Reviewer graph (docs/ARCHITECTURE.md §3/§5).

The reviewer is an independent agent: it never authors the code it judges and
it never executes anything. Two anti-fabrication rules shape this module:

1. **The verdict is derived in code** from the findings — never taken from the
   model's prose. A review that reports a blocking issue cannot claim
   "approved", and a review with no findings at all is an explicit
   ``approved`` (never implicit).
2. **The reviewed file list comes from the inputs**, not from the model, so the
   artifact cannot claim coverage it was not given.

Findings are categorized (correctness / security / maintainability / quality)
and split into ``blocking`` (must be fixed before the work is accepted) and
``non_blocking`` (actionable suggestions).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.agents.shared.tasks import coerce_text_list, validate_artifact_name

FindingCategory = Literal["correctness", "security", "maintainability", "quality"]
FindingSeverity = Literal["blocking", "non_blocking"]
ReviewVerdict = Literal["approved", "approved_with_suggestions", "changes_requested"]

FINDING_CATEGORIES: tuple[str, ...] = (
    "correctness",
    "security",
    "maintainability",
    "quality",
)
MAX_FINDINGS = 40


class CodeUnderReview(BaseModel):
    """One generated file handed to the reviewer (its content is the evidence)."""

    name: str = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def _plain_name(cls, value: str) -> str:
        return validate_artifact_name(value)


class ReviewFinding(BaseModel):
    """One actionable issue. ``recommendation`` is addressed to the Software
    Engineer — concrete enough to act on, not a full rewrite of the file."""

    category: FindingCategory
    severity: FindingSeverity
    file: str | None = None
    line: int | None = Field(default=None, ge=1)
    issue: str = Field(min_length=1, max_length=2000)
    recommendation: str = Field(min_length=1, max_length=2000)


class ReviewAnalysis(BaseModel):
    """Node 1 output: what the reviewer found (evidence only, no verdict)."""

    findings: list[ReviewFinding] = Field(default_factory=list, max_length=MAX_FINDINGS)
    notes: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("notes", mode="before")
    @classmethod
    def _notes_list(cls, value: object) -> object:
        return coerce_text_list(value)


class ReviewNarrative(BaseModel):
    """Node 2 output: the narrative frame. The verdict stays out of the model's
    hands (see :func:`verdict_for`)."""

    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1)
    residual_risks: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("residual_risks", mode="before")
    @classmethod
    def _risks_list(cls, value: object) -> object:
        return coerce_text_list(value)


def verdict_for(findings: Sequence[ReviewFinding]) -> ReviewVerdict:
    """Deterministic verdict: any blocking finding means changes are required."""
    if any(finding.severity == "blocking" for finding in findings):
        return "changes_requested"
    if findings:
        return "approved_with_suggestions"
    return "approved"


def coverage_findings(unreviewed: Sequence[str]) -> list[ReviewFinding]:
    """Blocking findings for code the reviewer could not actually read.

    A file whose payload was too large to inline is *not* reviewed work; the
    system says so instead of letting a partial review pass as a full one.
    """
    return [
        ReviewFinding(
            category="quality",
            severity="blocking",
            file=name,
            issue=(
                "The file content was not available to the reviewer (it exceeds "
                "the context cap), so its correctness and security were not "
                "assessed."
            ),
            recommendation=(
                "Split the submission into smaller files or review this file "
                "manually before the work is accepted."
            ),
        )
        for name in unreviewed
    ]


def finding_counts(findings: Sequence[ReviewFinding]) -> dict[str, object]:
    """Counts persisted alongside the findings (UI/aggregation friendly)."""
    blocking = sum(1 for finding in findings if finding.severity == "blocking")
    by_category = {
        category: sum(1 for finding in findings if finding.category == category)
        for category in FINDING_CATEGORIES
    }
    return {
        "total": len(findings),
        "blocking": blocking,
        "non_blocking": len(findings) - blocking,
        "by_category": {k: v for k, v in by_category.items() if v},
    }

"""Typed outputs of the Data Analyst graph.

Same anti-fabrication construction as the Software Engineer: the LLM plans and
writes analysis code, but every number, chart and execution fact in the final
report is assembled in code from the real sandbox result and the files the
program actually wrote. The model only supplies the narrative frame.

Charts are persisted as JSON artifacts carrying base64 PNG bytes
(``{"mime_type": "image/png", "data_base64": "..."}``). Artifacts stay
JSON-only on disk (the Phase 1/2 storage contract) while the API can still
serve real image bytes to the UI through the artifact content endpoint.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agents.shared.tasks import coerce_text, coerce_text_list, validate_artifact_name

RESULT_FILE = "result.json"

ChartKind = Literal["bar", "line", "scatter", "pie", "histogram"]


class AnalysisFileSpec(BaseModel):
    """Planned file (graph node 1)."""

    path: str = Field(min_length=1)
    purpose: str = Field(min_length=1)

    @field_validator("purpose", mode="before")
    @classmethod
    def _purpose_text(cls, value: object) -> object:
        return coerce_text(value)

    @field_validator("path")
    @classmethod
    def _plain_path(cls, value: str) -> str:
        return validate_artifact_name(value)


class ChartSpec(BaseModel):
    """One chart the generated program must write to the workspace."""

    filename: str = Field(min_length=1)
    title: str = Field(min_length=1)
    kind: ChartKind = "bar"

    @field_validator("filename")
    @classmethod
    def _plain_png(cls, value: str) -> str:
        name = validate_artifact_name(value)
        if not name.lower().endswith(".png"):
            raise ValueError("chart filename must end with .png")
        return name


class AnalysisPlan(BaseModel):
    """Node 1 — how the task becomes a runnable analysis."""

    approach: str = Field(min_length=1)
    language: Literal["python"] = "python"
    files: list[AnalysisFileSpec] = Field(min_length=1, max_length=4)
    entrypoint: str
    charts: list[ChartSpec] = Field(default_factory=list, max_length=3)

    @field_validator("entrypoint")
    @classmethod
    def _plain_entrypoint(cls, value: str) -> str:
        return validate_artifact_name(value)

    @model_validator(mode="after")
    def _consistent_plan(self) -> AnalysisPlan:
        paths = {spec.path for spec in self.files}
        if self.entrypoint not in paths:
            raise ValueError("entrypoint must be one of the planned file paths")
        chart_names = {chart.filename for chart in self.charts}
        if len(chart_names) != len(self.charts):
            raise ValueError("chart filenames must be unique")
        if chart_names & paths or RESULT_FILE in chart_names:
            raise ValueError("chart filenames must not collide with code or result files")
        return self


class AnalysisCodeFile(BaseModel):
    """Generated file (graph node 2)."""

    path: str = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _plain_path(cls, value: str) -> str:
        return validate_artifact_name(value)


class AnalysisSubmission(BaseModel):
    """The runnable submission: files + which file to execute."""

    files: list[AnalysisCodeFile] = Field(min_length=1, max_length=4)
    entrypoint: str

    @field_validator("entrypoint")
    @classmethod
    def _plain_entrypoint(cls, value: str) -> str:
        return validate_artifact_name(value)

    @model_validator(mode="after")
    def _entrypoint_is_a_file(self) -> AnalysisSubmission:
        if self.entrypoint not in {f.path for f in self.files}:
            raise ValueError("entrypoint must be one of the submitted file paths")
        return self


class AnalysisReportDraft(BaseModel):
    """Node 5 — narrative frame only; evidence is attached in code."""

    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    methodology_notes: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)

    @field_validator("limitations", mode="before")
    @classmethod
    def _limitations_list(cls, value: object) -> object:
        return coerce_text_list(value)

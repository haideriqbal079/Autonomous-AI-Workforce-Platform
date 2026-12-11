"""Typed outputs of the Software Engineer graph.

Anti-fabrication by construction (same pattern as the Research Analyst's
sources): the LLM plans and writes code, but the **execution evidence** in
the final artifact is assembled in code from the real ``SandboxResult`` — the
model never gets the chance to claim a run that did not happen.

File ``path``s are flat single files (no directories): one artifact per file,
kept alignable with the artifact diff viewer that lands in a later milestone.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agents.shared.tasks import coerce_text, coerce_text_list, validate_artifact_name


class CodeFileSpec(BaseModel):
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


class CodePlan(BaseModel):
    """Node 1 — how the task becomes runnable Python."""

    approach: str = Field(min_length=1)
    # The pinned sandbox image (config, default python:3.12-slim) defines the
    # runtime; nothing else is installable (no network in the sandbox).
    language: Literal["python"] = "python"
    files: list[CodeFileSpec] = Field(min_length=1, max_length=8)
    entrypoint: str

    @field_validator("entrypoint")
    @classmethod
    def _plain_entrypoint(cls, value: str) -> str:
        return validate_artifact_name(value)

    @model_validator(mode="after")
    def _entrypoint_is_a_file(self) -> CodePlan:
        if self.entrypoint not in {spec.path for spec in self.files}:
            raise ValueError("entrypoint must be one of the planned file paths")
        return self


class CodeFile(BaseModel):
    """Generated file (graph node 2)."""

    path: str = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _plain_path(cls, value: str) -> str:
        return validate_artifact_name(value)


class CodeSubmission(BaseModel):
    """The runnable submission: files + which file to execute."""

    files: list[CodeFile] = Field(min_length=1, max_length=8)
    entrypoint: str

    @field_validator("entrypoint")
    @classmethod
    def _plain_entrypoint(cls, value: str) -> str:
        return validate_artifact_name(value)

    @model_validator(mode="after")
    def _entrypoint_is_a_file(self) -> CodeSubmission:
        if self.entrypoint not in {f.path for f in self.files}:
            raise ValueError("entrypoint must be one of the submitted file paths")
        return self


class CodeReport(BaseModel):
    """Node 4 — the LLM's narrative frame only (execution evidence is added in
    code from the actual sandbox result; see ``graph.report_node``)."""

    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    methodology_notes: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)

    @field_validator("limitations", mode="before")
    @classmethod
    def _limitations_list(cls, value: object) -> object:
        return coerce_text_list(value)

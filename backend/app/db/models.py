"""ORM models implementing docs/DATA_MODEL.md.

Statuses are validated strings (not PG enums) so migrations stay flexible;
allowed values are enforced at the service layer. Budgets/spend are JSONB
because their shape evolves with the LLM gateway (Phase 1).
"""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

ROLES = ("admin", "manager", "developer", "viewer")
WORKFLOW_STATUSES = ("planning", "running", "waiting_approval", "completed", "failed", "cancelled")
TASK_STATUSES = ("pending", "ready", "running", "review", "failed", "done")
AGENT_NAMES = (
    "orchestrator",
    "project_manager",
    "research_analyst",
    "software_engineer",
    "data_analyst",
    "qa_engineer",
    "code_reviewer",
)
APPROVAL_STATUSES = ("pending", "approved", "rejected")
ARTIFACT_ROLES = ("input", "output")


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255))  # None while auth is JWT/OIDC
    role: Mapped[str] = mapped_column(String(20), default="viewer", nullable=False)
    oidc_subject: Mapped[str | None] = mapped_column(String(255), unique=True)
    # Deactivation is the revocation switch: tokens are checked against the
    # live row on every request, so an inactive user loses access immediately.
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Project(Base, TimestampMixin):
    __tablename__ = "projects"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)

    owner: Mapped[User] = relationship(lazy="raise")
    workflows: Mapped[list["Workflow"]] = relationship(back_populates="project", lazy="raise")


class Workflow(Base, TimestampMixin):
    __tablename__ = "workflows"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="planning", index=True, nullable=False)
    plan_artifact_id: Mapped[UUID | None] = mapped_column(
        # use_alter: circular FK with artifacts.workflow_id — emitted as a
        # post-create ALTER (see migration 0001) so CREATE TABLE order stays
        # acyclic.
        ForeignKey("artifacts.id", ondelete="SET NULL", use_alter=True)
    )
    budget: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    spend: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    # Original run inputs (goal derivation, supplied context) so the worker can
    # rebuild graph input on resume even if the job was lost — the Postgres
    # checkpoint covers everything after the first superstep, this covers the
    # window before it. Never contains secrets.
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    project: Mapped[Project] = relationship(back_populates="workflows", lazy="raise")
    tasks: Mapped[list["Task"]] = relationship(back_populates="workflow", lazy="raise")


class Task(Base, TimestampMixin):
    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    acceptance_criteria: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, nullable=False
    )
    assigned_agent: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    depends_on: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid()), default=list, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    workflow: Mapped[Workflow] = relationship(back_populates="tasks", lazy="raise")

    __table_args__ = (
        # DAG scheduling per DATA_MODEL.md
        Index("ix_tasks_workflow_status", "workflow_id", "status"),
    )


class Dataset(Base, TimestampMixin):
    """An uploaded analytics dataset (Phase 4).

    The CSV bytes live on disk (``analytics_upload_dir``); this row is the
    source of truth for ownership and for the workflow attachment. A dataset is
    created against a project and attached to exactly one workflow at workflow
    creation, so later runs cannot silently reuse a different file's name.
    """

    __tablename__ = "datasets"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    workflow_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workflows.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), default="text/csv", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    row_count: Mapped[int | None] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    uploaded_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    __table_args__ = (
        UniqueConstraint("workflow_id", "name", name="uq_datasets_workflow_name"),
    )


class Artifact(Base, TimestampMixin):
    __tablename__ = "artifacts"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by_agent: Mapped[str | None] = mapped_column(String(40))


class TaskArtifact(Base, TimestampMixin):
    __tablename__ = "task_artifacts"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    artifact_id: Mapped[UUID] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(10), nullable=False)  # input | output


class AgentRun(Base, TimestampMixin):
    __tablename__ = "agent_runs"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    token_usage: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 6))


class LlmCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    agent_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    # Workflow-level attribution: set for every call so planning-time calls
    # (Project Manager, before any task exists) are cost-accounted too.
    workflow_id: Mapped[UUID | None] = mapped_column(Uuid(), index=True)
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # success | error — never guess usage: stays 0/None when the provider
    # fails before returning usage.
    status: Mapped[str] = mapped_column(String(20), default="success", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    # Observability linkage (Phase 4): the UI can walk a workflow's trace to
    # every LLM call without reading logs. The trace id is deterministic per
    # workflow; span/parent ids are generated per call.
    trace_id: Mapped[str | None] = mapped_column(String(32), index=True)
    span_id: Mapped[str | None] = mapped_column(String(16))
    parent_span_id: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    @property
    def total_tokens(self) -> int:
        """Derived usage total (the table stores prompt/completion only)."""
        return (self.prompt_tokens or 0) + (self.completion_tokens or 0)


class ToolCall(Base):
    __tablename__ = "tool_calls"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    agent_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    tool_name: Mapped[str] = mapped_column(String(200), nullable=False)
    args_digest: Mapped[str | None] = mapped_column(Text)
    result_status: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    trace_id: Mapped[str | None] = mapped_column(String(32), index=True)
    span_id: Mapped[str | None] = mapped_column(String(16))
    parent_span_id: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Approval(Base, TimestampMixin):
    __tablename__ = "approvals"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_ref: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID | None] = mapped_column(Uuid(), index=True)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)  # agent name or user id
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(32), index=True)
    span_id: Mapped[str | None] = mapped_column(String(16))
    parent_span_id: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class McpTool(Base, TimestampMixin):
    __tablename__ = "mcp_tools"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    server: Mapped[str] = mapped_column(String(200), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(200), nullable=False)
    allowed_agents: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), default=list, nullable=False
    )
    # auto | approval_required | forbidden
    risk_class: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = (UniqueConstraint("server", "tool_name", name="uq_mcp_tools_server_tool"),)

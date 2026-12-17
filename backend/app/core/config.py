"""Application configuration.

All settings come from environment variables (12-factor). No secrets are ever
hardcoded; see the root ``.env.example`` for the full list.
"""

from functools import lru_cache
from typing import Any

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Autonomous AI Workforce Platform"
    environment: str = "development"  # development | staging | production
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/workforce"
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10

    redis_url: str = "redis://localhost:6379/0"

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ]

    # Agent workspace for artifact files (reports, code, data). Relative to the
    # backend working directory.
    artifacts_dir: str = "data/artifacts"

    # LLM access (LlmGateway; Phase 1). Never logged, never sent to the frontend.
    # Provider defaults to Groq; OpenRouter/OpenAI can be added later via config only.
    llm_provider: str = "groq"
    groq_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 90.0
    llm_max_retries: int = 2
    # Reserved for future providers; not used while llm_provider == "groq".
    openrouter_api_key: str | None = None
    openai_api_key: str | None = None

    # Per-agent model overrides (registry falls back to the provider default
    # model when unset). Add one field per agent as agents land.
    research_analyst_model: str | None = None
    project_manager_model: str | None = None
    software_engineer_model: str | None = None
    data_analyst_model: str | None = None
    code_reviewer_model: str | None = None
    qa_engineer_model: str | None = None

    # Context discipline at dispatch (docs/ARCHITECTURE.md §4): dependency
    # artifacts are always passed by reference; their payload is inlined into
    # the consuming agent's context only when it fits these caps.
    context_artifact_max_chars: int = 8_000
    context_artifacts_max_chars: int = 24_000
    # Artifact content endpoint cap: charts are base64 PNGs inside JSON, so this
    # is larger than the prompt-context caps but still bounded.
    artifact_content_max_bytes: int = 10_000_000

    # Orchestrator policy (docs/ARCHITECTURE.md §5: config-driven defaults).
    # Tasks retry per ``max_task_retries`` attempts before the PM replans;
    # replanning is bounded by ``max_replans`` before escalation to a human.
    max_parallel_tasks: int = 3
    max_task_retries: int = 3
    max_replans: int = 2
    # LangGraph superstep bound for one run (plan + waves + retries + replans).
    # The framework default (25) is too small for a multi-task plan that burns
    # its retry budget; exhausting this is a crash, not a workflow outcome.
    graph_recursion_limit: int = 200
    # Gate-driven revisions of an implementation (review/QA asking for changes)
    # are bounded separately from failure retries: the initial implementation
    # plus at most ``max_revisions`` revised implementations. Exhaustion
    # escalates to a human instead of revising forever.
    max_revisions: int = 2
    # Default per-workflow token cap the gateway enforces (workflows.budget
    # ``max_tokens``); exceeding it fails the workflow WITH a report.
    workflow_max_total_tokens: int = 200_000

    # --- Docker sandbox (Phase 3): untrusted generated code never runs on the host ---
    sandbox_image: str = (
        "python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
    )
    # Data Analyst runs need pandas/matplotlib; built by
    # infra/docker/Dockerfile.data-sandbox (same hardening, richer image).
    sandbox_data_image: str = "ai-workforce-data-sandbox:latest"
    sandbox_cpus: float = 1.0
    sandbox_memory_mb: int = 256
    # pandas/matplotlib are heavier than stdlib scripts; the Data Analyst gets
    # its own caps so a normal analytics run is not killed for memory.
    sandbox_data_memory_mb: int = 1024
    sandbox_data_timeout_seconds: float = 120.0
    sandbox_pids_limit: int = 64
    sandbox_timeout_seconds: float = 60.0
    # Per-stream stdout/stderr capture cap (bytes).
    sandbox_max_output_bytes: int = 100_000
    # docs/TOOLS_AND_MCP.md: the first sandbox execution per task may require a
    # human approval ("approval_required") or run automatically ("auto" — the
    # development default; production posture may pin the stricter value).
    sandbox_exec_policy: str = "auto"

    # --- MCP servers (Phase 3): tool access is registry-mediated -------------
    # First servers are in-repo (web-search, filesystem); sandbox-exec is the
    # built-in execution boundary (docs/TOOLS_AND_MCP.md). ``mcp_servers`` is a
    # JSON object of per-server overrides/additions, e.g.
    # {"web-search": {"enabled": false}}.
    mcp_enabled: bool = True
    mcp_servers: dict[str, Any] = {}
    mcp_timeout_seconds: float = 20.0
    mcp_max_retries: int = 1
    # Filesystem server scope: reads/writes are rejected outside this root.
    mcp_filesystem_root: str = "data/workspace"
    # db-readonly server: SQLite analytics database opened read-only (URI mode).
    # The server also enforces PRAGMA query_only, SELECT/WITH-only statements,
    # a single statement per call and a hard row cap.
    mcp_db_path: str = "data/analytics.db"

    # --- Data Analyst uploads (Phase 4) -------------------------------------
    # Uploaded datasets are stored on disk by id and referenced from Postgres.
    analytics_upload_dir: str = "data/datasets"
    analytics_max_upload_mb: int = 25
    analytics_max_datasets_per_workflow: int = 10

    # --- Observability (Phase 4) --------------------------------------------
    # Lightweight OTLP/JSON span export (no SDK dependency) plus optional
    # Langfuse ingestion for LLM-specific traces. Both are no-ops when the
    # corresponding endpoint/keys are unset.
    otel_traces_enabled: bool = True
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "ai-workforce-platform"
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    # Per-model USD prices per 1M tokens:
    # {"openai/gpt-oss-120b": {"input": 0.15, "output": 0.60}}
    llm_model_pricing: dict[str, Any] = {}

    # --- Authentication & RBAC (Phase 4) ------------------------------------
    # Auth is required on every endpoint in every environment (no bypass flag).
    # Without a configured JWT_SECRET, development uses an ephemeral per-process
    # secret; production refuses to start without one (see core/security.py).
    jwt_secret: SecretStr | None = None
    jwt_issuer: str = "ai-workforce-platform"
    access_token_ttl_minutes: int = 480
    password_min_length: int = 10
    # Optional first-admin bootstrap: when both are set, the API creates the
    # admin at startup if (and only if) the account does not exist yet. Prefer
    # the CLI (``python -m app.cli create-user --role admin``) in production.
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: SecretStr | None = None
    # Login throttling, Redis-backed with graceful degradation (a cache
    # outage must not lock everyone out). Keyed by email+client.
    login_max_attempts: int = 10
    login_window_seconds: int = 300

    @field_validator("log_level", mode="after")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @field_validator("llm_provider", mode="after")
    @classmethod
    def _lower_llm_provider(cls, value: str) -> str:
        return value.lower()

    @field_validator("sandbox_exec_policy", mode="after")
    @classmethod
    def _check_sandbox_exec_policy(cls, value: str) -> str:
        policy = value.lower()
        if policy not in ("auto", "approval_required"):
            raise ValueError("sandbox_exec_policy must be 'auto' or 'approval_required'")
        return policy

    @field_validator(
        "jwt_secret",
        "bootstrap_admin_email",
        "bootstrap_admin_password",
        "otel_exporter_otlp_endpoint",
        "langfuse_public_key",
        "langfuse_secret_key",
        mode="before",
    )
    @classmethod
    def _blank_optional_auth_setting(cls, value: Any) -> Any:
        """Treat an empty env var as unset (compose passes ``${VAR:-}``)."""
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _check_jwt_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("jwt_secret must be at least 32 characters")
        return value

    @model_validator(mode="after")
    def _check_auth_posture(self) -> "Settings":
        """Refuse insecure production authentication configuration at startup."""
        if self.is_production:
            if self.jwt_secret is None:
                raise ValueError("jwt_secret must be set in production")
        if self.bootstrap_admin_password is not None:
            if self.bootstrap_admin_email is None:
                raise ValueError(
                    "bootstrap_admin_email is required when bootstrap_admin_password is set"
                )
            bootstrap_password = self.bootstrap_admin_password.get_secret_value()
            if len(bootstrap_password) < self.password_min_length:
                raise ValueError(
                    "bootstrap_admin_password must be at least password_min_length characters"
                )
            if bootstrap_password.strip() != bootstrap_password:
                raise ValueError(
                    "bootstrap_admin_password must not start or end with whitespace"
                )
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

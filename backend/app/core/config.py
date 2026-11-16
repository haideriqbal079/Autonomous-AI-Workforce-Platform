"""Application configuration.

All settings come from environment variables (12-factor). No secrets are ever
hardcoded; see the root ``.env.example`` for the full list.
"""

from functools import lru_cache

from pydantic import field_validator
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

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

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

    # Orchestrator policy (docs/ARCHITECTURE.md §5: config-driven defaults).
    # Tasks retry per ``max_task_retries`` attempts before the PM replans;
    # replanning is bounded by ``max_replans`` before escalation to a human.
    max_parallel_tasks: int = 3
    max_task_retries: int = 3
    max_replans: int = 2
    # Default per-workflow token cap the gateway enforces (workflows.budget
    # ``max_tokens``); exceeding it fails the workflow WITH a report.
    workflow_max_total_tokens: int = 200_000

    @field_validator("log_level", mode="after")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @field_validator("llm_provider", mode="after")
    @classmethod
    def _lower_llm_provider(cls, value: str) -> str:
        return value.lower()

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

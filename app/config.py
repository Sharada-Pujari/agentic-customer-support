"""Runtime configuration.

Secrets and deployment choices come from the environment. Nothing in this
module embeds an API key or a personal email address.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Northstar Support"
    app_secret: str = "change-me-before-any-shared-deployment"
    database_url: str = "postgresql+psycopg://support:support@localhost:5432/support"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    # openai is the real model path. scripted is an explicit offline adapter.
    llm_backend: str = "openai"
    embedding_backend: str = "openai"
    chroma_persist_dir: str = "./data/chroma"
    chroma_collection: str = "northstar_policies"
    checkpointer_backend: str = "sqlite"
    checkpoint_sqlite_path: str = "./data/checkpoints.sqlite"
    password_iterations: int = 120_000
    max_agent_steps: int = 8
    tool_timeout_seconds: float = 15.0
    tool_max_retries: int = 2
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    refund_window_days: int = 30
    policy_top_k: int = 4
    policy_max_distance: float = 0.55
    session_ttl_hours: int = 24 * 7
    expose_demo_password: bool = True
    ingest_on_startup: bool = True
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "northstar-support"
    api_base_url: str = "http://127.0.0.1:8000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())

    @property
    def llm_ready(self) -> bool:
        if self.llm_backend == "scripted":
            return True
        return self.llm_backend == "openai" and self.openai_configured

    @property
    def embeddings_ready(self) -> bool:
        if self.embedding_backend == "local":
            return True
        return self.embedding_backend == "openai" and self.openai_configured


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    get_settings.cache_clear()

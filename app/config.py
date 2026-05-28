from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "local"
    api_key: str = "dev-api-key"
    strict_runtime: bool = False
    allow_direct_executor_fallback: bool = True
    auto_approve_local_workflows: bool = True
    enable_prompt_classifier: bool = False
    max_concurrent_runs_per_tenant: int = 5

    llm_provider: str = "openai"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:14b"

    database_url: str = "postgresql://postgres:postgres@localhost:5432/agent_replay_lab"
    redis_url: str = "redis://localhost:6379/0"
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "yield-investigations"

    replay_similarity_threshold: float = 0.82
    enable_replay_verifier: bool = False
    cache_ttl_seconds: int = 600
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    otel_exporter_otlp_endpoint: str | None = None
    log_level: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def production_mode(self) -> bool:
        return self.strict_runtime or self.app_env.lower() in {"prod", "production"}


@lru_cache
def get_settings() -> Settings:
    return Settings()

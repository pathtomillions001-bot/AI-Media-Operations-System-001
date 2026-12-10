from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["openai", "ollama"]
FallbackProviderName = Literal["openai", "ollama", "none"]
EnvironmentName = Literal["development", "test", "staging", "production"]


class Settings(BaseSettings):
    """Runtime configuration. Secrets are represented as SecretStr and never logged."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        validate_default=True,
    )

    app_name: str = "Neuro Documentary AI"
    app_version: str = "0.1.0"
    environment: EnvironmentName = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    admin_api_token: SecretStr = Field(default_factory=lambda: SecretStr(""))

    database_url: str = "postgresql+asyncpg://localhost:5432/documentary_ai"
    redis_url: str = "redis://localhost:6379/0"
    database_connect_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    redis_connect_timeout_seconds: float = Field(default=2.0, gt=0, le=30)

    llm_primary_provider: ProviderName = "openai"
    llm_fallback_provider: FallbackProviderName = "ollama"
    llm_fallback_enabled: bool = True
    llm_request_timeout: float = Field(default=30.0, gt=0, le=300)
    llm_max_retries: int = Field(default=1, ge=0, le=5)
    llm_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=30)

    openai_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    openai_model: str = ""
    openai_base_url: str = ""

    ollama_base_url: str = ""
    ollama_model: str = ""
    ollama_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))

    diagnostic_content_logging: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must not contain a wildcard origin")
        return ",".join(origins)

    @model_validator(mode="after")
    def enforce_production_security(self) -> Settings:
        if self.environment == "production":
            token = self.admin_api_token.get_secret_value()
            if len(token) < 32:
                raise ValueError(
                    "ADMIN_API_TOKEN must contain at least 32 characters in production"
                )
        if self.llm_fallback_provider == self.llm_primary_provider:
            raise ValueError("LLM_FALLBACK_PROVIDER must differ from LLM_PRIMARY_PROVIDER")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin for origin in self.cors_origins.split(",") if origin]

    @property
    def fallback_provider(self) -> ProviderName | None:
        if self.llm_fallback_provider == "none":
            return None
        return self.llm_fallback_provider

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

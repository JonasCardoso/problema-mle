"""Application settings loaded from the environment."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.backends import FakeFailureMode


class Settings(BaseSettings):
    """Runtime configuration for the gateway."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    backends: Annotated[list[str], NoDecode]
    request_timeout_seconds: float = Field(gt=0)
    request_deadline_seconds: float = Field(gt=0)
    max_attempts: int = Field(ge=1)
    provider_a_latency_ms: int = Field(ge=0)
    provider_a_failure_mode: FakeFailureMode
    provider_b_latency_ms: int = Field(ge=0)
    provider_b_failure_mode: FakeFailureMode

    @field_validator("backends", mode="before")
    @classmethod
    def parse_backends(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            value = [item.strip() for item in value.split(",")]
        backends = [item for item in value if item]
        if not backends:
            raise ValueError("at least one backend must be configured")
        return backends

    @model_validator(mode="after")
    def validate_deadline(self) -> "Settings":
        if self.request_deadline_seconds < self.request_timeout_seconds:
            raise ValueError(
                "REQUEST_DEADLINE_SECONDS must be greater than or equal to "
                "REQUEST_TIMEOUT_SECONDS"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return one settings instance per process."""
    return Settings()


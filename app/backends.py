"""Backend abstractions and deterministic fake providers."""

import asyncio
import time
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, Field

from app.contracts import BackendFailure, BackendResult, ErrorType, GenerationRequest


class FakeFailureMode(StrEnum):
    NONE = "none"
    RATE_LIMIT = "429"
    SERVER_ERROR = "5xx"
    TIMEOUT = "timeout"


class FakeBackendConfig(BaseModel):
    """Configuration for one fake provider."""

    name: str = Field(min_length=1)
    latency_ms: int = Field(ge=0)
    failure_mode: FakeFailureMode


class LLMBackend(Protocol):
    """Common contract consumed by the gateway executor."""

    name: str

    async def generate(self, request: GenerationRequest) -> BackendResult:
        """Generate a response or raise a classified backend failure."""


class FakeBackend:
    """A deterministic provider used for local development and integration tests."""

    def __init__(self, config: FakeBackendConfig) -> None:
        self.name = config.name
        self._latency_seconds = config.latency_ms / 1000
        self._failure_mode = config.failure_mode

    async def generate(self, request: GenerationRequest) -> BackendResult:
        started = time.perf_counter()
        await asyncio.sleep(self._latency_seconds)

        if self._failure_mode is FakeFailureMode.RATE_LIMIT:
            raise BackendFailure(ErrorType.RATE_LIMIT, "backend rate limit")
        if self._failure_mode is FakeFailureMode.SERVER_ERROR:
            raise BackendFailure(ErrorType.SERVER_ERROR, "backend server error")
        if self._failure_mode is FakeFailureMode.TIMEOUT:
            raise BackendFailure(ErrorType.TIMEOUT, "backend timeout")

        elapsed_ms = (time.perf_counter() - started) * 1000
        return BackendResult(
            backend=self.name,
            text=f"Resposta gerada por {self.name}: {request.prompt}",
            latency_ms=elapsed_ms,
        )


def build_fake_backends(configs: list[FakeBackendConfig]) -> dict[str, LLMBackend]:
    """Build the backend registry while rejecting duplicate names."""
    backends = {}
    for config in configs:
        if config.name in backends:
            raise ValueError(f"duplicate backend name: {config.name}")
        backends[config.name] = FakeBackend(config)
    return backends


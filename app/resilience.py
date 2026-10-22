"""Timeout, retry and fallback execution for routed backend calls."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from app.backends import LLMBackend
from app.contracts import BackendResult, ErrorType, GenerationRequest
from app.errors import decide_failure


class ResilienceError(Exception):
    """Raised when the gateway cannot obtain a response from the backend chain."""

    def __init__(self, error_type: ErrorType, attempts: int) -> None:
        self.error_type = error_type
        self.attempts = attempts
        super().__init__(error_type.value)


@dataclass(frozen=True)
class ExecutionResult:
    """Result plus execution metadata needed by the HTTP layer."""

    result: BackendResult
    attempts: int
    fallback: bool
    latency_ms: float


class ResilienceExecutor:
    """Execute a routed chain within one request-level retry budget."""

    def __init__(
        self,
        timeout_seconds: float,
        deadline_seconds: float,
        max_attempts: int,
        backoff_base_seconds: float,
        jitter_ratio: float,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        random_value: Callable[[], float] = random.random,
        observe_attempt: Callable[[str, float, ErrorType | None], None] | None = None,
        observe_fallback: Callable[[str, str], None] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if deadline_seconds <= 0 or deadline_seconds < timeout_seconds:
            raise ValueError("deadline_seconds must be >= timeout_seconds")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if backoff_base_seconds < 0 or jitter_ratio < 0:
            raise ValueError("backoff and jitter values cannot be negative")

        self.timeout_seconds = timeout_seconds
        self.deadline_seconds = deadline_seconds
        self.max_attempts = max_attempts
        self.backoff_base_seconds = backoff_base_seconds
        self.jitter_ratio = jitter_ratio
        self._sleep = sleep
        self._random_value = random_value
        self._observe_attempt = observe_attempt
        self._observe_fallback = observe_fallback

    async def execute(
        self,
        request: GenerationRequest,
        backends: Sequence[LLMBackend],
    ) -> ExecutionResult:
        if not backends:
            raise ResilienceError(ErrorType.OTHER, attempts=0)

        started = time.perf_counter()
        attempts = 0
        last_error_type = ErrorType.OTHER
        fallback_from: str | None = None

        for backend_index, backend in enumerate(backends):
            if fallback_from is not None:
                self._observe_fallback_result(fallback_from, backend.name)
                fallback_from = None
            retries_for_backend = 0

            while attempts < self.max_attempts:
                remaining = self.deadline_seconds - (time.perf_counter() - started)
                if remaining <= 0:
                    raise ResilienceError(ErrorType.TIMEOUT, attempts)

                attempts += 1
                attempt_started = time.perf_counter()
                try:
                    result = await asyncio.wait_for(
                        backend.generate(request),
                        timeout=min(self.timeout_seconds, remaining),
                    )
                    self._observe_attempt_result(backend.name, attempt_started, None)
                    return ExecutionResult(
                        result=result,
                        attempts=attempts,
                        fallback=backend_index > 0,
                        latency_ms=(time.perf_counter() - started) * 1000,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as error:  # noqa: BLE001 - adapter failures are classified below
                    decision = decide_failure(error)
                    last_error_type = decision.error_type
                    self._observe_attempt_result(backend.name, attempt_started, decision.error_type)

                if (
                    decision.retry_same_backend
                    and retries_for_backend == 0
                    and attempts < self.max_attempts
                ):
                    retries_for_backend += 1
                    delay = self._backoff_delay(retries_for_backend)
                    remaining = self.deadline_seconds - (time.perf_counter() - started)
                    if delay < remaining:
                        await self._sleep(delay)
                    continue
                break

            if not decision.fallback_to_next_backend:
                raise ResilienceError(last_error_type, attempts)
            if backend_index + 1 < len(backends):
                fallback_from = backend.name

        raise ResilienceError(last_error_type, attempts)

    def _backoff_delay(self, retry_number: int) -> float:
        base = self.backoff_base_seconds * (2 ** (retry_number - 1))
        jitter = base * self.jitter_ratio * self._random_value()
        return base + jitter

    def _observe_attempt_result(
        self, backend: str, started: float, error_type: ErrorType | None
    ) -> None:
        if self._observe_attempt is not None:
            self._observe_attempt(backend, time.perf_counter() - started, error_type)

    def _observe_fallback_result(self, from_backend: str, to_backend: str) -> None:
        if self._observe_fallback is not None:
            self._observe_fallback(from_backend, to_backend)

